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
   type and 88-levels.  A value the paragraph compares is often a copy
   it made itself (MOVE the input to a work field, then test the work
   field): setting the work field at the start does nothing.  So each
   item is once given a text with a different character in every place,
   and where that text turns up in a compared value shows which places
   of which item the value is made of.  The other way of the decision is
   then tried through those items.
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
import time
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal, InvalidOperation
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cobulctl import CobulError, Controller, Session  # noqa: E402

FILE_STATUSES = ["00", "10", "23", "35", "22", "30"]
RETURN_CODES = [0, 4, 8, 12, 16]
CLASS_TESTS = {"NUMERIC", "ALPHABETIC", "ALPHABETIC-UPPER", "ALPHABETIC-LOWER"}
MANY_PARTS = 8          # parts of one decision tried the other way


class Table:
    """<program>.cobul.json: fields, paragraphs and decisions."""

    def __init__(self, path):
        data = json.loads(Path(path).read_text())
        self.program = data["program"]
        self.fields = data["fields"]
        self.paragraphs = data["paragraphs"]
        self.decisions = data.get("decisions", [])
        self.sources = data.get("sources", [])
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
        if name[:1] == "#" and name[1:].isdecimal():
            return self.fields[int(name[1:])]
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

    def symbols(self, para_names, reads_only=False) -> list[dict]:
        """The elementary data items the paragraphs use: read ones first."""
        reads, writes = [], []
        for name in para_names:
            p = self.para_by_name.get(name)
            if not p:
                continue
            reads += p.get("reads", [])
            if not reads_only:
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


ORDERED = {"<", "<=", ">", ">="}


def text_values(other: str, op: str) -> list[str]:
    """Texts around the text a decision compared with: the text itself,
    something else, and where the order matters the texts just above and
    just below it ('13' and '11' for '12')."""
    out = [other, "X" if other.strip() != "X" else "Y"]
    if op in ORDERED:
        body = other.rstrip(" \x00")
        if body.isdecimal():
            for v in (int(body) + 1, int(body) - 1):
                if v >= 0 and len(str(v)) <= len(body):
                    out.append(str(v).zfill(len(body)))
        elif body:
            last = ord(body[-1])
            out += [body[:-1] + chr(c) for c in (last + 1, last - 1)
                    if 0x20 <= c <= 0x7e]
    return out


def flip_values(f, other: str, op: str = "=") -> list[tuple]:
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
    return [("value", v) for v in text_values(other, op)]


LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
DIGITS = "1234567890"


def tracers(f) -> list[tuple]:
    """Texts with a different character in every place, to see where the
    paragraph copies the item to: digits (they pass a numeric test) and
    letters."""
    if f["type"] == "numeric":
        return []           # a number is found again whole, by its value
    n = f["size"]
    return [("value", (DIGITS * (n // 10 + 1))[:n]),
            ("value", (LETTERS * (n // 26 + 1))[:n])]


def runs_of(value: str, text: str, least=2) -> list[tuple]:
    """Where pieces of text turn up in value: (place in value, place in
    text, length), longest first match at each place."""
    out, i = [], 0
    while i < len(value):
        best = (0, 0)
        j = text.find(value[i])
        while j >= 0:
            n = 1
            while i + n < len(value) and j + n < len(text) \
                    and value[i + n] == text[j + n]:
                n += 1
            if n > best[0]:
                best = (n, j)
            j = text.find(value[i], j + 1)
        if best[0] >= least:
            out.append((i, best[1], best[0]))
            i += best[0]
        else:
            i += 1
    return out


def same_number(a: str, b: str) -> bool:
    try:
        return Decimal(a.strip()) == Decimal(b.strip())
    except (InvalidOperation, ValueError):
        return False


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
        self.focus = None           # (item varied, tracer text?, trial built on)
        self._compared = None

    def compared(self) -> dict:
        """place -> value, for every value the trial compared."""
        if self._compared is None:
            self._compared = {place: v for place, _, _, _, v
                              in Explorer.places(self)}
        return self._compared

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


def command_text(e):
    """The leading literal arguments of a CALL: what a command is"""
    words = []
    for a, f in zip(e.get("args", []), e.get("arg_fields", [])):
        if isinstance(a, dict):         # the event after the call
            a = a.get("before")
        if f is not None or not isinstance(a, str):
            break
        words.append(a)
        if a.rstrip().endswith("."):
            break
    return " ".join(words)


class Explorer:
    """Trials from one mark, for one arrival at one paragraph."""

    want_changes = True     # ask each trial what it changed (for the record)
    deadline = None         # time.time() after which no more trials are made

    def __init__(self, session: Session, mark: int, table: Table, para: str,
                 *, budget, timeout, max_events, supply_calls, rng,
                 threads=1, pool=None):
        self.s = session
        self.mark = mark
        self.table = table
        self.para = para
        self.budget = budget
        self.timeout = timeout
        self.max_events = max_events
        self.supply_calls = supply_calls
        self.rng = rng
        # trials made at the same time: each is a copy, a process of its
        # own, so this is as many processors at work
        self.threads = max(int(threads), 1)
        self.pool = pool if self.threads > 1 else None
        if self.threads > 1 and pool is None:
            self.pool = ThreadPoolExecutor(self.threads)
        self.trials = 0
        self.tried = set()
        self.literals = {}          # field name -> values it was compared with
        self.statuses = list(FILE_STATUSES)
        self.made_of = {}           # compared value -> the items it copies
        self.fresh_copies = []      # places whose items were just found
        self.base = {}              # item -> the bytes the run holds there

    # ---- one trial

    def default_result(self, desc):
        if desc["op"] == "file":
            return {"status": "00"}     # a real one would end the copy
        if desc["op"] == "call" and self.supply_calls:
            return {}
        return None                     # let it happen

    def result_for(self, slot, desc, t: Trial):
        """What the slot-th external operation of a trial is answered:
        None lets it happen."""
        return t.plan.get(slot, self.default_result(desc))

    def set_commands(self, sets: dict) -> list[tuple]:
        """The values of a trial as commands for the copy: (what it is
        for, command)."""
        out = []
        for name, (kind, value) in sets.items():
            if kind == "cond":
                cmd = {"cmd": "set", "name": value, "value": True}
            elif kind == "hex":
                cmd = {"cmd": "set", "name": self.table.ref_of(name),
                       "hex": value}
            else:
                cmd = {"cmd": "set", "name": self.table.ref_of(name),
                       "value": value}
            out.append((name, cmd))
        return out

    def run(self, sets: dict, plan: dict, why="", focus=None) -> Trial:
        return self.run_many([(sets, plan, why, focus)])[0]

    def run_many(self, items) -> list[Trial]:
        """Trials (sets, plan, why, focus), each in a copy of its own:
        at the same time when there are threads for it."""
        items = list(items)
        self.trials += len(items)
        if self.pool is None or len(items) < 2:
            done = [self.attempt(*item) for item in items]
        else:
            done = list(self.pool.map(lambda item: self.attempt(*item), items))
        for t in done:
            self.learn(t)
            self.trace(t)
        return done

    def attempt(self, sets: dict, plan: dict, why="", focus=None) -> Trial:
        """One trial.  Touches nothing the explorer keeps, so several can
        run at once."""
        t = Trial(dict(sets), dict(plan))
        t.why = why
        t.focus = focus
        # the copy is told all of it in the one message that starts it:
        # where to stop, the values, and to run the paragraph to its end
        todo = self.set_commands(sets)
        copy = self.s.rerun(self.mark, max_events=self.max_events, then=[
            {"cmd": "stops", "events": ["external_pending"],
             "collect": ["decision", "external", "boundary"], "quiet": {}},
            *(cmd for _, cmd in todo), {"cmd": "finish"}])
        copy.conn.settimeout(self.timeout)
        try:
            stop = copy._next_stop()
            for err in (stop or {}).get("script_errors", []):
                if 1 <= err["cmd"] <= len(todo):
                    t.refused.append(f"{todo[err['cmd'] - 1][0]}: {err['error']}")
            collected = []
            slot = 0
            while stop is not None:
                collected += stop.get("collected", [])
                e = stop["event"]
                if e["ev"] != "external_pending":
                    break
                desc = {k: e[k] for k in ("op", "file", "stmt", "next", "name",
                                          "arg_fields", "source", "field")
                        if k in e}
                desc["line"] = e["at"]["line"]
                if e["op"] == "call":
                    desc["text"] = command_text(e)
                result = self.result_for(slot, desc, t)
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
                if self.want_changes:
                    t.changes = {f["name"]: f["value"] for f in copy.changes()}
                copy.drop(wait=False)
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
        return t

    def learn(self, t: Trial):
        """Values the program compared fields with are candidates."""
        for d in t.decisions:
            for p in d.get("parts", []):
                for side, other in (("left", "right"), ("right", "left")):
                    # the item itself, or the item the operand is a part
                    # or a function of
                    name = p.get(side + "_field") or p.get(side + "_from")
                    value = p.get(other)
                    if name and isinstance(value, str):
                        self.literals.setdefault(name, set()).add(value)
                    if isinstance(value, str) and re.fullmatch(r"\d\d", value) \
                            and value not in self.statuses:
                        self.statuses.append(value)

    # ---- where compared values come from

    @staticmethod
    def places(t: Trial, valued=True):
        """Every value a trial compared: (place, decision, part, side,
        value) with place = (decision, which time it was taken, part,
        side).  valued=False: the sides with no value to show as well."""
        times = {}
        for d in t.decisions:
            k = times[d["id"]] = times.get(d["id"], -1) + 1
            for p in d.get("parts", []):
                for side in ("left", "right"):
                    v = p.get(side)
                    if (isinstance(v, str) and v) or not valued:
                        yield (d["id"], k, p["n"], side), d, p, side, v

    def trace(self, t: Trial):
        """Which compared values are copies of the item the trial varied:
        the value differs from trial zero's and holds the item's text."""
        if not t.focus:
            return
        name, tracer, parent = t.focus
        kind, x = t.sets.get(name, (None, None))
        f = self.table.field(name)
        if kind != "value" or not f or not x.strip() or parent is None:
            return
        before = parent.compared()
        others = [v for n, (k, v) in t.sets.items() if n != name and k == "value"]
        for place, d, p, side, v in self.places(t):
            if p.get(side + "_field") == name or before.get(place) == v:
                continue
            got = None
            if f["type"] == "numeric" or x.strip().isdecimal():
                if same_number(v, x) and (len(x.strip()) > 1 or tracer):
                    # a number shows without its leading zeros
                    n = len(x.strip()) if f["type"] != "numeric" else 0
                    got = [(0, 0, n)]
            if got is None and f["type"] != "numeric":
                if v.rstrip(" \x00") == x.rstrip() and \
                        (len(x.rstrip()) > 1 or tracer):
                    got = [(0, 0, len(x.rstrip()))]
                elif tracer:
                    got = runs_of(v, x, least=min(2, f["size"]))
            if not got:
                continue
            at, frm, n = got[0]
            piece = x[frm:frm + n] if n else x.strip()
            if any(piece in o for o in others):
                continue        # another value of the trial has that text too
            known = self.made_of.setdefault(place, {})
            if name not in known:
                known[name] = got[0]
                self.fresh_copies.append(place)

    def base_text(self, name) -> str:
        """The bytes the run holds in an item where the paragraph starts."""
        if name not in self.base:
            try:
                # not while a trial is being started from this session
                with self.s.controller.lock:
                    got = self.s.get(self.table.ref_of(name), raw=True)
                self.base[name] = bytes.fromhex(got[0]["hex"]).decode("latin-1")
            except (CobulError, KeyError, IndexError, ValueError):
                self.base[name] = None
        return self.base[name]

    def through(self, t: Trial, place, text: str):
        """Sets that give a compared value the text, through the items
        it is a copy of: all of them, and each one alone."""
        known = self.made_of.get(place, {})

        def with_items(names):
            sets = dict(t.sets)
            for name in names:
                at, frm, n = known[name]
                f = self.table.field(name)
                part = n and (frm or n < f["size"])
                if f["type"] == "numeric" and not part:
                    if not text.strip().lstrip("-").replace(".", "", 1).isdecimal():
                        return None
                    sets[name] = ("value", text.strip())
                    continue
                piece = text[at:at + n] if n else text
                if n and text.strip().isdecimal() and not at and len(text.strip()) <= n:
                    piece = text.strip().zfill(n)       # a number, as digits
                if piece and len(piece) < n:
                    # the whole part: spaces, or the same figurative value
                    blank = not piece.strip(" \x00")
                    piece += (piece[-1] if blank else " ") * (n - len(piece))
                room = f["size"] - frm
                if len(piece) > room and not piece[room:].strip(" \x00"):
                    piece = piece[:room]    # only padding does not fit
                if not piece or len(piece) > room:
                    return None
                kind, cur = t.sets.get(name, (None, None))
                if kind == "hex":
                    cur = bytes.fromhex(cur).decode("latin-1")
                elif kind != "value":
                    cur = self.base_text(name)
                cur = (cur or "").ljust(f["size"])[:f["size"]]
                new = cur[:frm] + piece + cur[frm + len(piece):]
                if all(" " <= ch <= "~" for ch in new) \
                        and f["type"] != "numeric":
                    sets[name] = ("value", new.rstrip() or " ")
                else:
                    sets[name] = ("hex", new.encode("latin-1").hex().upper())
            return sets

        names = list(known)
        for group in [names] + ([[x] for x in names] if len(names) > 1 else []):
            sets = with_items(group)
            if sets is not None and sets != t.sets:
                yield sets, group

    # ---- deriving trials

    @staticmethod
    def deciding(t: Trial) -> set:
        """The part each decision of a trial stopped at: with AND and OR
        the parts after the one that settles the condition are not
        evaluated, so the last one shown is the one to change."""
        times, out = {}, set()
        for d in t.decisions:
            k = times[d["id"]] = times.get(d["id"], -1) + 1
            if d.get("parts"):
                p = d["parts"][-1]
                out.add((d["id"], k, p["n"], p.get("result")))
        return out

    def is_input(self, name) -> bool:
        """Is an item known to be an input of the whole run?  Where two
        items are compared, such a one is changed first."""
        return False

    def sides(self, t: Trial):
        """The places of a trial, the two sides of a comparison in the
        order they are to be changed."""
        both = []
        for x in self.places(t, valued=False):
            both.append(x)
            if x[3] == "right":
                names = [y[2].get(y[3] + "_field") or y[2].get(y[3] + "_from")
                         for y in both]
                if len(both) == 2 and names[1] and self.is_input(names[1]) \
                        and not (names[0] and self.is_input(names[0])):
                    both.reverse()
                yield from both
                both = []
        yield from both

    def directed(self, t: Trial, only=None, frontier=False):
        """Make a decision of t go the other way: set the field it
        compared to the value it was compared with, and its neighbours.
        The same through the items the compared value is a copy of
        (only=place: just that).  frontier=True: only the part each
        decision stopped at, and only where that is not the part the
        trial t was built on stopped at.  A condition of forty parts
        joined by AND is passed one part at a time; these are the trials
        that take the next step."""
        before = set()
        if frontier and t.focus and t.focus[2] is not None:
            before = self.deciding(t.focus[2])
        for place, d, p, side, _ in self.sides(t):
            parts = d.get("parts", [])
            if frontier:
                if p is not parts[-1] or \
                        (place[0], place[1], p["n"], p.get("result")) in before:
                    continue
            elif len(parts) > MANY_PARTS:
                # a condition name with a long list of values: a few of
                # them, spread over the list
                step = len(parts) / MANY_PARTS
                if parts.index(p) not in {int(i * step) for i in range(MANY_PARTS)} \
                        and p is not parts[-1]:
                    continue
            other = p.get("right" if side == "left" else "left")
            name = p.get(side + "_field")
            f = self.table.field(name) if name else None
            if f and only is None:
                if p["op"] in CLASS_TESTS:
                    # the whole item of one class: "0" alone would
                    # be a digit followed by spaces
                    values = [("value", "0" * f["size"]),
                              ("value", "A" * f["size"]),
                              ("value", "a" * f["size"])] \
                        if f["type"] != "numeric" \
                        else [("value", "0"), ("hex", "41" * f["size"])]
                else:
                    values = flip_values(f, other, p["op"])
                for v in values:
                    yield ({**t.sets, name: v}, t.plan,
                           f"decision {d['id']} part {p['n']}: {name}",
                           (name, False, t))
            made = p.get(side + "_from")
            if made and self.table.field(made):
                # the program says which item the operand is made from:
                # which characters of it, or (a function) the whole item
                at = p.get(side + "_at")
                self.made_of.setdefault(place, {}).setdefault(
                    made, (0, at[0], at[1]) if at else (0, 0, 0))
            known = self.made_of.get(place)
            if not known or (only is not None and only != place):
                continue
            size = max(at + (n or self.table.field(nm)["size"])
                       for nm, (at, _, n) in known.items())
            if p["op"] in CLASS_TESTS:
                texts = ["0" * size, "A" * size, "a" * size]
            elif f and f["type"] == "numeric":
                texts = [v for _, v in flip_values(f, other)]
            elif isinstance(other, str):
                texts = text_values(other, p["op"])
            else:
                texts = []
            for text in texts:
                for sets, group in self.through(t, place, text):
                    yield (sets, t.plan,
                           f"decision {d['id']} part {p['n']}: "
                           f"{name or 'the value compared'} through "
                           f"{', '.join(group)}", (group[0], False, t))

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
                           f"({x.get('stmt') or x.get('name') or x.get('source')})",
                           None)

    def typed(self, t: Trial, symbols):
        """One symbol of the paragraph set to a value of its type."""
        for f in symbols:
            name = self.table.name_of(f)
            values = [("value", v) for v in sorted(self.literals.get(name, ()))]
            for v in values + typed_values(f) + self.borrowed(f, name):
                yield ({**t.sets, name: v}, t.plan, f"value of {name}",
                       (name, False, t))

    def tracing(self, t: Trial, symbols):
        """Each item the paragraph reads, given a text that shows where
        the paragraph copies it to."""
        for f in symbols:
            name = self.table.name_of(f)
            for v in tracers(f):
                yield ({**t.sets, name: v}, t.plan, f"where {name} goes",
                       (name, True, t))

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
        hot = deque()           # the next step of a condition part by part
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
            hot.appendleft(self.directed(t, frontier=True))
            first.append(self.directed(t))
            first.append(self.external(t))
            later.append(self.typed(t, self.table.symbols(sorted(paragraphs, key=str))))
            return new

        zero = self.run({}, {}, "the values the run holds here")
        zero.origin = "real"
        yield zero, consider(zero)
        later.appendleft(self.tracing(
            zero, self.table.symbols(sorted(paragraphs, key=str), reads_only=True)))

        def again(place):
            """The other way of a decision, for every kept trial, through
            the items its compared value was just found to copy."""
            for t in list(kept):
                yield from self.directed(t, only=place)

        turn = 0

        def take():
            """The next trial to make, or None when nothing is left."""
            nonlocal turn
            while hot or first or later:
                # the next step of a condition first; then two trials
                # that change a decision or a result for each one that
                # gives an item a value of its type, so that neither
                # kind waits for the other to run out
                if hot:
                    source = hot
                else:
                    turn += 1
                    source = later if later and (not first or turn % 3 == 0) \
                        else first
                gen = source[0]
                item = next(gen, None)
                if item is None:
                    source.popleft()
                    continue
                if source is later:
                    # a turn for the values of each kept trial, so that
                    # a paragraph with many symbols does not spend the
                    # whole budget on the first one
                    later.rotate(-1)
                key = (tuple(sorted(item[0].items())),
                       json.dumps(item[1], sort_keys=True))
                if key in self.tried:
                    continue
                self.tried.add(key)
                return item
            return None

        # With several threads, that many trials are taken before any of
        # them has run: each is a copy of its own.  Their results are
        # looked at in the order they were taken.
        def in_time():
            return self.deadline is None or time.time() < self.deadline

        while self.trials < self.budget and in_time():
            batch = []
            while len(batch) < min(self.threads, self.budget - self.trials):
                item = take()
                if item is None:
                    break
                batch.append(item)
            if not batch:
                break
            for t in self.run_many(batch):
                new = consider(t)
                while self.fresh_copies:
                    first.appendleft(again(self.fresh_copies.pop()))
                if new is not None:
                    yield t, new

        # what is left of the budget: two symbols at once
        symbols = self.table.symbols(sorted(paragraphs, key=str))
        while self.trials < self.budget and len(symbols) >= 2 and kept \
                and in_time():
            batch = []
            for _ in range(min(self.threads, self.budget - self.trials)):
                base = self.rng.choice(kept)
                sets = dict(base.sets)
                for f in self.rng.sample(symbols, 2):
                    name = self.table.name_of(f)
                    pool = [("value", v)
                            for v in sorted(self.literals.get(name, ()))] \
                        + typed_values(f)
                    sets[name] = self.rng.choice(pool)
                key = (tuple(sorted(sets.items())),
                       json.dumps(base.plan, sort_keys=True))
                if key in self.tried:
                    self.trials += 1        # do not spin on a small space
                    continue
                self.tried.add(key)
                batch.append((sets, base.plan, "two values at once", None))
            for t in self.run_many(batch):
                new = consider(t)
                if new is not None:
                    yield t, new


def fuzz_paragraph(argv, para, *, cwd=None, env=None, budget=300, arrivals=1,
                   seed=1, timeout=5.0, max_events=20000, supply_calls=False,
                   out=None, threads=1) -> dict:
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
                          supply_calls=supply_calls, rng=rng, threads=threads)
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
    ap.add_argument("--threads", type=int, default=1,
                    help="trials made at the same time (default 1)")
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
                               supply_calls=args.supply_calls, out=out,
                               threads=args.threads)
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
