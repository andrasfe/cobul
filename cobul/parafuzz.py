#!/usr/bin/env python3
"""Fuzz the inputs of a paragraph of a program compiled with cobul.

For one paragraph of a running program this finds combinations of values
that take the paragraph through its different branches, and records each
one.  The inputs it varies are

* the data items the paragraph uses (and those of the paragraphs it
  performs): the compiler lists them in <program>.cobul.json;
* the results of the external operations the paragraph does: file status,
  CALL results and return code, ACCEPT values.

How a paragraph is explored:

1. The program runs for real until control is about to enter the
   paragraph.  That stop is marked (SPEC.md stage 2).
2. Trial zero is a copy with nothing set: the values a real run holds.
3. Every trial is a copy from the mark: set some values, let the paragraph
   run to its end (`finish`), supplying external results on the way, and
   collect the decisions it took with the values they compared.
4. New trials are derived from the trials kept so far: the values a
   decision compared a field with (to make it go the other way), other
   results for each external operation, and values shaped by each field's
   type and 88-levels.
5. A trial is kept when it took the paragraph somewhere new: a decision
   outcome, or a way of ending, that no kept trial shows.  Only what the
   run itself reports counts.

Each kept trial is one JSON line: the values set, the results supplied,
the decisions taken with the values compared, what changed, and how the
paragraph ended (which paragraph comes next).

A copy is an edited run: a record shows what the paragraph does from those
values, not that the program can arrive there with them.  Only the record
with "origin": "real" is a state a real run reached.

    parafuzz.py --para 1000-READ --out found.jsonl -- ./PROG [args]
    parafuzz.py --all --budget 200 -- ./PROG

The program must be compiled with `cobc -fcobul -fcobul-decisions`.
"""
from __future__ import annotations

import argparse
import json
import os
import random
import re
import signal
import socket
import subprocess
import sys
from collections import deque
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cobulctl import CobulError, Controller, Session  # noqa: E402

FILE_STATUSES = ["00", "10", "23", "35", "22", "30"]
RETURN_CODES = [0, 4, 8, 12, 16]
CLASS_TESTS = {"NUMERIC", "ALPHABETIC", "ALPHABETIC-UPPER", "ALPHABETIC-LOWER"}


class Table:
    """<program>.cobul.json: fields, paragraphs and decisions."""

    def __init__(self, path):
        data = json.loads(Path(path).read_text())
        self.program = data["program"]
        self.fields = data["fields"]
        self.paragraphs = data["paragraphs"]
        self.decisions = data.get("decisions", [])
        self.para_by_name = {p["name"]: p for p in self.paragraphs if p["name"]}
        self.children = {}
        for f in self.fields:
            self.children.setdefault(f["parent"], []).append(f["id"])
        self.by_name = {}
        for f in self.fields:
            self.by_name.setdefault(f["name"].upper(), []).append(f)

    def dims(self, f) -> int:
        """How many subscripts the field needs."""
        n = 0
        while f is not None:
            if "occurs" in f:
                n += 1
            f = self.fields[f["parent"]] if f["parent"] is not None else None
        return n

    def name_of(self, f) -> str:
        """The field as it is named in records: first occurrence of a
        table item."""
        n = self.dims(f)
        return f["name"] + (f"({','.join(['1'] * n)})" if n else "")

    def ref_of(self, name: str) -> str:
        """A reference the program resolves without ambiguity."""
        base, _, subs = name.partition("(")
        found = self.by_name.get(base.upper(), [])
        if len(found) == 1:
            return f"#{found[0]['id']}" + (f"({subs}" if subs else "")
        return name

    def field(self, name: str):
        found = self.by_name.get(name.partition("(")[0].upper(), [])
        return found[0] if found else None

    def elementary(self, fid: int) -> list[dict]:
        f = self.fields[fid]
        kids = self.children.get(fid, [])
        if not kids:
            return [] if f["name"] == "FILLER" else [f]
        out = []
        for k in kids:
            out += self.elementary(k)
        return out

    def symbols(self, para_names) -> list[dict]:
        """The elementary data items the paragraphs use: read ones first."""
        reads, writes = [], []
        for name in para_names:
            p = self.para_by_name.get(name)
            if not p:
                continue
            reads += p.get("reads", [])
            writes += p.get("writes", [])
        seen, out = set(), []
        for fid in reads + writes:
            for f in self.elementary(fid):
                if f["id"] not in seen and f["type"] not in ("pointer", "index"):
                    seen.add(f["id"])
                    out.append(f)
        return out

    def own_decisions(self, para: str) -> list[dict]:
        idx = self.para_by_name[para]["id"]
        return [d for d in self.decisions if d.get("para") == idx]


def step_of(f) -> Decimal:
    return Decimal(1).scaleb(-int(f.get("scale", 0) or 0))


def number_text(value: Decimal, f) -> str:
    scale = max(int(f.get("scale", 0) or 0), 0)
    return f"{value:.{scale}f}"


def typed_values(f) -> list[tuple]:
    """Values shaped by the field's type: (kind, payload) with kind
    "value", "hex" or "cond" (an 88-level name set to true)."""
    out = [("cond", c["name"]) for c in f.get("conditions", [])]
    if f["type"] == "numeric":
        digits, scale = f.get("digits"), int(f.get("scale", 0) or 0)
        out += [("value", "0"), ("value", "1")]
        if digits:
            whole = "9" * max(digits - scale, 0) or "0"
            top = whole + ("." + "9" * scale if scale > 0 else "")
            out.append(("value", top))
            if f.get("signed"):
                out += [("value", "-1"), ("value", "-" + top)]
        else:                                   # COMP-1, COMP-2
            out += [("value", "-1"), ("value", "1.5")]
    else:
        size = f["size"]
        out += [("value", " "), ("value", "A"), ("value", "0"),
                ("value", "9" * size), ("value", "Z" * size)]
        if size <= 64:
            out += [("hex", "00" * size), ("hex", "FF" * size)]
    return out


def flip_values(f, other: str) -> list[tuple]:
    """Values for field f around the value a decision compared it with."""
    if f["type"] == "numeric":
        try:
            v = Decimal(other.strip())
        except (InvalidOperation, AttributeError):
            return []
        u = step_of(f)
        return [("value", number_text(x, f)) for x in (v, v + u, v - u)]
    if other is None:
        return []
    return [("value", other), ("value", "X" if other.strip() != "X" else "Y")]


class Trial:
    def __init__(self, sets, plan):
        self.sets = sets            # name -> (kind, payload)
        self.plan = plan            # slot -> result of an external operation
        self.external = []          # what was met, and what was answered
        self.decisions = []
        self.paragraphs = []
        self.changes = {}
        self.end = {}
        self.ok = False
        self.refused = []
        self.why = ""
        self.origin = "fuzzed"

    def outcomes(self, program=None, ids=None) -> set:
        return {(d["id"], d["outcome"]) for d in self.decisions
                if (program is None or d["prog"] == program)
                and (ids is None or d["id"] in ids)}

    def signature(self):
        """Where the trial took the paragraph: the decisions with their
        parts, and how it ended.  The order and number of repetitions
        are left out, so a loop does not make every count a new path."""
        decided = frozenset(
            (d["prog"], d["id"], d["outcome"],
             tuple((p["n"], p["result"]) for p in d.get("parts", [])))
            for d in self.decisions)
        return decided, self.end.get("kind"), self.end.get("next"), \
            self.end.get("how")

    def record(self, program, para, arrival, new) -> dict:
        return {
            "program": program, "paragraph": para, "arrival": arrival,
            "origin": self.origin, "ok": self.ok, "derived": self.why,
            "set": {n: ({"hex": v} if k == "hex" else True if k == "cond" else v)
                    for n, (k, v) in self.sets.items()},
            "supplied": self.external,
            "decisions": [
                {k: d[k] for k in ("id", "stmt", "at", "outcome", "parts")
                 if k in d} for d in self.decisions],
            "paragraphs": self.paragraphs,
            "changed": self.changes,
            "end": self.end,
            "new_outcomes": sorted(new),
        }


class Explorer:
    """Trials from one mark, for one arrival at one paragraph."""

    def __init__(self, session: Session, mark: int, table: Table, para: str,
                 *, budget, timeout, max_events, supply_calls, rng):
        self.s = session
        self.mark = mark
        self.table = table
        self.para = para
        self.budget = budget
        self.timeout = timeout
        self.max_events = max_events
        self.supply_calls = supply_calls
        self.rng = rng
        self.trials = 0
        self.tried = set()
        self.literals = {}          # field name -> values it was compared with
        self.statuses = list(FILE_STATUSES)

    # ---- one trial

    def default_result(self, desc):
        if desc["op"] == "file":
            return {"status": "00"}     # a real one would end the copy
        if desc["op"] == "call" and self.supply_calls:
            return {}
        return None                     # let it happen

    def apply_sets(self, copy: Session, sets: dict, t: Trial):
        """Give the copy the values of a trial."""
        for name, (kind, value) in sets.items():
            try:
                if kind == "cond":
                    copy.set(value, True)
                elif kind == "hex":
                    copy.set(self.table.ref_of(name), hex=value)
                else:
                    copy.set(self.table.ref_of(name), value)
            except CobulError as exc:
                t.refused.append(f"{name}: {exc}")

    def run(self, sets: dict, plan: dict, why="") -> Trial:
        self.trials += 1
        t = Trial(dict(sets), dict(plan))
        t.why = why
        copy = self.s.rerun(self.mark, max_events=self.max_events)
        copy.conn.settimeout(self.timeout)
        try:
            copy.cmd("stops", events=["external_pending"],
                     collect=["decision", "external", "boundary"])
            self.apply_sets(copy, sets, t)
            stop = copy.finish()
            collected = []
            slot = 0
            while stop is not None:
                collected += stop.get("collected", [])
                e = stop["event"]
                if e["ev"] != "external_pending":
                    break
                desc = {k: e[k] for k in ("op", "file", "stmt", "name",
                                          "arg_fields", "source", "field")
                        if k in e}
                result = plan.get(slot, self.default_result(desc))
                try:
                    stop = copy.cont() if result is None \
                        else copy.supply(**result)
                except CobulError as exc:
                    if copy.ended:
                        raise
                    t.refused.append(f"external {slot}: {exc}")
                    result = self.default_result(desc)
                    stop = copy.cont() if result is None \
                        else copy.supply(**result)
                t.external.append({"slot": slot, **desc,
                                   "result": "real" if result is None else result})
                slot += 1
            for e in collected:
                if e["ev"] == "decision":
                    t.decisions.append(e)
                elif e["ev"] == "boundary" and e["kind"] != "return":
                    t.paragraphs.append(e["to"]["para"])
            if stop is None:
                t.end = {"kind": "ended"}       # e.g. the event limit
            else:
                e = stop["event"]
                if e["ev"] == "prog_exit":
                    t.end = {"kind": "prog_exit", "how": e["how"],
                             "at": e["from"]}
                    t.ok = e["how"] not in ("abend", "blocked_io")
                else:
                    t.end = {"kind": e["kind"], "next": e["to"]["para"],
                             "line": e["to"]["line"]}
                    t.ok = True
                t.changes = {f["name"]: f["value"] for f in copy.changes()}
                copy.drop()
        except (socket.timeout, TimeoutError):
            # a loop with no paragraph boundary makes no events to limit
            t.end = {"kind": "timeout"}
            try:
                os.kill(copy.hello["pid"], signal.SIGKILL)
            except OSError:
                pass
        except (CobulError, OSError) as exc:
            t.end = {"kind": "ended", "error": str(exc)}
        finally:
            copy.close()
        self.learn(t)
        return t

    def learn(self, t: Trial):
        """Values the program compared fields with are candidates."""
        for d in t.decisions:
            for p in d.get("parts", []):
                for side, other in (("left", "right"), ("right", "left")):
                    name = p.get(side + "_field")
                    value = p.get(other)
                    if name and isinstance(value, str):
                        self.literals.setdefault(name, set()).add(value)
                    if isinstance(value, str) and re.fullmatch(r"\d\d", value) \
                            and value not in self.statuses:
                        self.statuses.append(value)

    # ---- deriving trials

    def directed(self, t: Trial):
        """Make a decision of t go the other way: set the field it
        compared to the value it was compared with, and its neighbours."""
        for d in t.decisions:
            for p in d.get("parts", []):
                pairs = [(p.get("left_field"), p.get("right")),
                         (p.get("right_field"), p.get("left"))]
                for name, other in pairs:
                    f = self.table.field(name) if name else None
                    if not f:
                        continue
                    if p["op"] in CLASS_TESTS:
                        # the whole item of one class: "0" alone would
                        # be a digit followed by spaces
                        values = [("value", "0" * f["size"]),
                                  ("value", "A" * f["size"]),
                                  ("value", "a" * f["size"])] \
                            if f["type"] != "numeric" \
                            else [("value", "0"), ("hex", "41" * f["size"])]
                    else:
                        values = flip_values(f, other)
                    for v in values:
                        yield ({**t.sets, name: v}, t.plan,
                               f"decision {d['id']} part {p['n']}: {name}")

    def typed_for(self, name) -> list[tuple]:
        f = self.table.field(name) if name else None
        return typed_values(f) if f else [("value", "0"), ("value", " ")]

    def external_results(self, desc) -> list[dict]:
        if desc["op"] == "file":
            return [{"status": st} for st in self.statuses]
        if desc["op"] == "call":
            out = [{"return_code": rc} for rc in RETURN_CODES]
            for name in desc.get("arg_fields", []):
                if not name:
                    continue
                for kind, v in self.typed_for(name):
                    value = {"hex": v} if kind == "hex" else \
                        True if kind == "cond" else v
                    key = v if kind == "cond" else name
                    out.append({"fields": {key: value}})
            return out
        return [{"value": v} for kind, v in self.typed_for(desc.get("field"))
                if kind == "value"]

    def external(self, t: Trial):
        """Other results for each external operation t met."""
        for x in t.external:
            for result in self.external_results(x):
                if result != x["result"]:
                    yield (t.sets, {**t.plan, x["slot"]: result},
                           f"external {x['slot']} "
                           f"({x.get('stmt') or x.get('name') or x.get('source')})")

    def typed(self, t: Trial, symbols):
        """One symbol of the paragraph set to a value of its type."""
        for f in symbols:
            name = self.table.name_of(f)
            values = [("value", v) for v in sorted(self.literals.get(name, ()))]
            for v in values + typed_values(f) + self.borrowed(f, name):
                yield ({**t.sets, name: v}, t.plan, f"value of {name}")

    def borrowed(self, f, name, most=6) -> list[tuple]:
        """Values other items of the same length were compared with: the
        item may be moved to one of them before the comparison."""
        if f["type"] == "numeric":
            return []
        found = sorted({v for other, values in self.literals.items()
                        if other != name for v in values
                        if len(v) == f["size"] and v.strip(" \x00")})
        return [("value", v) for v in found[:most]]

    # ---- the search

    def explore(self):
        """Yields (trial, new outcomes) for every trial worth keeping."""
        seen = set()
        covered = set()
        kept = []
        first = deque()         # directed and external variants
        later = deque()         # values by type
        paragraphs = {self.para}

        def consider(t):
            sig = t.signature()
            if sig in seen:
                return None
            seen.add(sig)
            new = t.outcomes() - covered
            covered.update(new)
            kept.append(t)
            paragraphs.update(p for p in t.paragraphs if p)
            first.append(self.directed(t))
            first.append(self.external(t))
            later.append(self.typed(t, self.table.symbols(sorted(paragraphs))))
            return new

        zero = self.run({}, {}, "the values the run holds here")
        zero.origin = "real"
        yield zero, consider(zero)

        while self.trials < self.budget and (first or later):
            source = first if first else later
            gen = source[0]
            item = next(gen, None)
            if item is None:
                source.popleft()
                continue
            if source is later:
                # a turn for the values of each kept trial, so that a
                # paragraph with many symbols does not spend the whole
                # budget on the first one
                later.rotate(-1)
            sets, plan, why = item
            key = (tuple(sorted(sets.items())),
                   json.dumps(plan, sort_keys=True))
            if key in self.tried:
                continue
            self.tried.add(key)
            t = self.run(sets, plan, why)
            new = consider(t)
            if new is not None:
                yield t, new

        # what is left of the budget: two symbols at once
        symbols = self.table.symbols(sorted(paragraphs))
        while self.trials < self.budget and len(symbols) >= 2 and kept:
            base = self.rng.choice(kept)
            sets = dict(base.sets)
            for f in self.rng.sample(symbols, 2):
                name = self.table.name_of(f)
                pool = [("value", v) for v in sorted(self.literals.get(name, ()))] \
                    + typed_values(f)
                sets[name] = self.rng.choice(pool)
            key = (tuple(sorted(sets.items())),
                   json.dumps(base.plan, sort_keys=True))
            if key in self.tried:
                self.trials += 1        # do not spin on a small space
                continue
            self.tried.add(key)
            t = self.run(sets, base.plan, "two values at once")
            new = consider(t)
            if new is not None:
                yield t, new


def fuzz_paragraph(argv, para, *, cwd=None, env=None, budget=300, arrivals=1,
                   seed=1, timeout=5.0, max_events=20000, supply_calls=False,
                   out=None) -> dict:
    """Fuzz one paragraph.  Writes the kept trials to `out` (an open
    file) as JSON lines and returns a summary."""
    rng = random.Random(seed)
    records = []
    summary = {"paragraph": para, "reached": False, "arrivals": 0,
               "trials": 0, "kept": 0}
    with Controller() as ctl:
        s = ctl.start(argv, cwd=cwd, env=env, stdout=subprocess.DEVNULL,
                      stderr=subprocess.DEVNULL)
        table = Table(s.hello["fields"])
        if para not in table.para_by_name:
            s.kill()
            raise SystemExit(f"{table.program} has no paragraph {para}")
        own = table.own_decisions(para)
        own_ids = {d["id"] for d in own}
        covered = set()
        last_seen = {}
        summary["program"] = table.program
        s.stops(events=["boundary"], paras=[para])
        stop = s.stop
        while stop is not None and summary["arrivals"] < arrivals:
            e = stop["event"]
            arrived = (e["ev"] == "prog_enter" and e["to"]["para"] == para) \
                or (e["ev"] == "boundary" and e["kind"] != "return"
                    and e["to"]["para"] == para)
            if not arrived:
                if e["ev"] == "prog_exit":
                    break
                stop = s.cont()
                continue
            summary["reached"] = True
            arrival = summary["arrivals"]
            summary["arrivals"] += 1
            mark = s.mark()
            ex = Explorer(s, mark, table, para, budget=budget,
                          timeout=timeout, max_events=max_events,
                          supply_calls=supply_calls, rng=rng)
            for t, new in ex.explore():
                rec = t.record(table.program, para, arrival, new)
                records.append(rec)
                if out:
                    out.write(json.dumps(rec) + "\n")
                covered |= t.outcomes(table.program, own_ids)
                for d in t.decisions:
                    if d["prog"] == table.program and d["id"] in own_ids:
                        last_seen[d["id"]] = d.get("parts", [])
            summary["trials"] += ex.trials
            s.drop(mark)
            stop = s.cont()
        s.kill()
    summary["kept"] = len(records)
    summary["own_decisions"] = len(own)
    summary["outcomes_covered"] = len(covered)
    summary["outcomes_possible"] = 2 * len(own)
    summary["not_covered"] = [
        {"id": d["id"], "stmt": d["stmt"], "line": d["line"],
         "outcome": outcome,
         "last_compared": last_seen.get(d["id"], "never evaluated")}
        for d in own for outcome in (True, False)
        if (d["id"], outcome) not in covered]
    summary["records"] = records
    return summary


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description=__doc__.split("\n")[0],
        usage="parafuzz.py [options] -- PROGRAM [ARGS]")
    ap.add_argument("--para", action="append", default=[],
                    help="paragraph to fuzz (may be repeated)")
    ap.add_argument("--all", action="store_true",
                    help="every named paragraph of the program")
    ap.add_argument("--budget", type=int, default=300,
                    help="trials per arrival at a paragraph (default 300)")
    ap.add_argument("--arrivals", type=int, default=1,
                    help="how many arrivals at the paragraph to fuzz from")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=5.0,
                    help="seconds a trial may take")
    ap.add_argument("--supply-calls", action="store_true",
                    help="do not really CALL other programs in trials")
    ap.add_argument("--out", help="write the kept trials here, as JSON lines")
    ap.add_argument("program", nargs=argparse.REMAINDER)
    args = ap.parse_args(argv)
    prog = [a for a in args.program if a != "--"]
    if not prog:
        ap.error("no program given")
    paras = list(args.para)
    if args.all:
        table = Path(prog[0]).resolve().parent.glob("*.cobul.json")
        for path in table:
            t = Table(path)
            if t.program.upper() == Path(prog[0]).name.upper():
                paras = [p["name"] for p in t.paragraphs if p["name"]]
    if not paras:
        ap.error("give --para NAME or --all")
    out = open(args.out, "w") if args.out else None
    try:
        for para in paras:
            r = fuzz_paragraph(prog, para, budget=args.budget,
                               arrivals=args.arrivals, seed=args.seed,
                               timeout=args.timeout,
                               supply_calls=args.supply_calls, out=out)
            if not r["reached"]:
                print(f"{para}: the run does not reach it")
                continue
            print(f"{para}: {r['trials']} trials, {r['kept']} kept, "
                  f"{r['outcomes_covered']} of {r['outcomes_possible']} "
                  f"outcomes of its {r['own_decisions']} decisions")
            for u in r["not_covered"]:
                print(f"   not covered: {u['stmt']} at line {u['line']} "
                      f"{'true' if u['outcome'] else 'false'}; last compared: "
                      f"{json.dumps(u['last_compared'])}")
    finally:
        if out:
            out.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
