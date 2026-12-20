#!/usr/bin/env python3
"""Which bytes of what a run was given does a decision test?  Measured.

    witgen.py --source PROG.cbl ... --scan blocked --scan-from found/witnesses.jsonl
    witgen.py --source PROG.cbl ... --scan 12,40    --scan-from found/witnesses.jsonl

No search.  For a decision and a witness whose run comes to it, the run is
made once more, stopped at each thing it asks of the outside.  Then each
byte of each thing it was given before the decision is changed in a copy
that goes on from there, and what the decision compares is looked at
again.  Nothing is assumed about how the program gets a value from its
input to the item it tests: the program is asked.

For each side of what the decision compares the answer is one of three:

  tracks      a change of some input bytes changes it, and the run comes
              to the decision the same way: the item has its value from
              those bytes;
  after       it changes only in runs in which an earlier decision went
              the other way: it is set under that decision (a switch, a
              code), or by a record the run was not given;
  never       no byte tried changes it.

and for the input bytes that turn an earlier decision first, which
decision that is: it stands between the input and this one.

`blocked` takes the decisions that most open outcomes wait for
(blocked.jsonl beside the witnesses); numbers name decisions.  Printed
are decision numbers, lines, sizes and counts: no names and no values.
scan.jsonl in --out has the same with the places.
"""
from __future__ import annotations

import json
import time

from cobulctl import CobulError

COPIES = 1500       # copies for one decision of one witness
PARTS = 2           # tests of a decision that are looked at
LATER = 400         # decisions a copy may make past where the run left the way


def other(b):
    """Another byte of the same kind, so that what is tested of it (is it
    a digit, a letter) is more likely to hold still"""
    if 48 <= b <= 57:
        return 48 + (b - 47) % 10
    if 65 <= b <= 90:
        return 65 + (b - 64) % 26
    if 97 <= b <= 122:
        return 97 + (b - 96) % 26
    return 49 if b != 49 else 50


class Scan:
    def __init__(self, g, log=print):
        self.g, self.log = g, log
        self.lines = {d["id"]: d.get("line") for d in g.table.decisions}
        self.copies = 0

    # ---- a run, stopped at what it asks

    def script(self, wit, results, entry=True):
        g = self.g
        from witgen import ARGS, HANDLE
        blank = {HANDLE: "0"} if g.table.field(HANDLE) else {}
        return [{"cmd": "stops", "events": ["external"],
                 "collect": ["decision", "external"], "args": ARGS,
                 "quiet": {g.program: []}},
                *({"cmd": "set", "name": n,
                   **(v if isinstance(v, dict) else {"value": v})}
                  for n, v in (wit.entry.items() if entry else ())),
                {"cmd": "answers", "results": results, "rules": wit.rules,
                 "calls": "!" + g.program,
                 "otherwise": {"fields": blank} if blank else {},
                 "by_text": g.stand_ins(blank), "ops": g.ops, "ends": g.ends},
                {"cmd": "continue"}]

    def mine(self, events):
        return [e for e in events if e.get("ev") == "decision"
                and e.get("prog") == self.g.program]

    def base(self, wit, dec, way, nth=0):
        """The witness's run as far as the nth time (from 0) decision
        `dec` goes `way`: (the copy, stopped; its decisions; for each
        thing asked: the mark after it and how many decisions were made
        by then; the bytes it gave), or None.  dec None: the whole run,
        for its decisions only."""
        g = self.g
        ans = g.answers(wit)
        c = g.root.rerun(g.m0, max_events=g.max_events,
                         then=self.script(wit, ans))
        c.conn.settimeout(g.timeout)
        trail, asked = [], []
        try:
            stop = c.next_stop()
            while stop is not None:
                trail += self.mine(stop.get("collected", ()))
                e = stop["event"]
                if dec is not None and sum(
                        x["id"] == dec and x["outcome"] == way
                        for x in trail) > nth:
                    break
                if e["ev"] != "external":
                    break
                if g.is_outbound(e) and len(asked) < len(ans):
                    k = len(asked)
                    asked.append({"mark": c.mark() if dec is not None
                                  else None, "decisions": len(trail),
                                  "slots": self.slots(c, e, ans[k])
                                  if dec is not None else [],
                                  "file": e.get("op") == "file"
                                  and e.get("stmt") == "READ"})
                stop = c.cont()
        except (CobulError, OSError):
            pass
        if dec is None:
            g.shut(c)
            return trail
        at = ([i for i, x in enumerate(trail)
               if x["id"] == dec and x["outcome"] == way] + [None] * (nth + 1)
              )[nth]
        if at is None:
            g.shut(c)
            return None
        return c, trail, at, [a for a in asked if a["decisions"] <= at], ans

    def slots(self, c, e, given):
        """What one thing gave, as bytes that can be changed:
        [(how it is named in a result, bytes)]"""
        g, out = self.g, []
        if e.get("op") == "file" and e.get("stmt") == "READ" \
                and str(given.get("status", "00"))[:1] == "0":
            # (the record as the program has it now: all of it)
            ids = g.files.get(e.get("file"), {}).get("records", ())
            fid = max(ids, key=lambda i: g.table.fields[i]["size"],
                      default=None)
            if fid is not None:
                try:
                    got = c.get(f"#{fid}", raw=True, prog=g.program)
                    out.append((f"#{fid}", bytes.fromhex(got[0]["hex"])))
                    return out
                except (CobulError, OSError, KeyError, IndexError):
                    pass
        for name, v in (given.get("fields") or {}).items():
            if isinstance(v, dict) and "hex" in v:
                out.append((name, bytes.fromhex(v["hex"])))
            elif isinstance(v, str) and v:
                out.append((name, v.encode("latin-1", "replace")))
        return out

    @staticmethod
    def given(old, name, data, text):
        """The result with these bytes for that item"""
        fields = dict(old.get("fields") or {})
        fields[name] = data.decode("latin-1") if text else {"hex": data.hex()}
        return {**old, "fields": fields}

    def trial(self, base, k, result):
        """The run again with another result for the k-th thing it
        asked: its decisions from where that was given"""
        c0, trail, at, asked, ans = base
        g = self.g
        self.copies += 1
        wit = self.wit
        try:
            if k == 0:
                c = g.root.rerun(g.m0, max_events=g.max_events,
                                 then=self.script(wit, [result, *ans[1:]]))
                seen = 0
            else:
                c = c0.rerun(asked[k - 1]["mark"], max_events=g.max_events,
                             then=self.script(wit, [result, *ans[k + 1:]],
                                              entry=False))
                seen = asked[k - 1]["decisions"]
        except (CobulError, OSError):
            return None, 0
        c.conn.settimeout(g.timeout)
        got = []
        try:
            stop = c.next_stop()
            while stop is not None:
                got += self.mine(stop.get("collected", ()))
                if seen + len(got) > at + LATER or \
                        stop["event"]["ev"] != "external":
                    break
                if seen + len(got) > at and all(
                        (a["id"], a["outcome"]) == (b["id"], b["outcome"])
                        for a, b in zip(got, trail[seen:at])):
                    break       # it came to the decision the same way
                stop = c.cont()
        except (CobulError, OSError):
            pass
        finally:
            g.shut(c)
        return got, seen

    # ---- one decision of one witness

    @staticmethod
    def sides(e):
        """What a decision compares: {(test, side): value} of the items"""
        out = {}
        for p in (e.get("parts") or [])[:PARTS]:
            for side in ("left", "right"):
                if p.get(side + "_field") or p.get(side + "_from"):
                    out[(p.get("n"), side)] = p.get(side)
        return out

    def decision(self, wit, dec, way, until, nth=0):
        self.wit = wit
        t0, c0 = time.time(), self.copies
        base = self.base(wit, dec, way, nth)
        if base is None:
            return None
        c, trail, at, asked, ans = base
        here = trail[at]
        mine = self.sides(here)
        tracks = {s: {} for s in mine}      # side -> {(thing, item, byte): positions}
        after = {s: set() for s in mine}
        masks, hidden, tried = {}, 0, 0

        def effect(k, name, data, text, some):
            new = bytearray(data)
            for j in some:
                new[j] = other(new[j])
            got, seen = self.trial(base, k, self.given(
                ans[k], name, bytes(new), text))
            if got is None:
                return None
            want = trail[seen:at + 1]
            i = next((n for n, (a, b) in enumerate(zip(got, want))
                      if (a["id"], a["outcome"]) != (b["id"], b["outcome"])
                      or n == len(want) - 1), None)
            if i is None:
                return ("lost", None)           # it ended before
            if i == len(want) - 1 and got[i]["id"] == dec:
                now = self.sides(got[i])
                diff = {s: [n for n, (x, y) in enumerate(zip(
                    str(v), str(now.get(s, "")))) if x != y] or [0]
                    for s, v in mine.items() if now.get(s) != v}
                return ("data", diff) if diff else None
            # an earlier decision went the other way: is this one come to
            # later, and with what?
            later = next((x for x in got[i + 1:] if x["id"] == dec), None)
            now = self.sides(later) if later else {}
            return ("path", (want[i]["id"], {s for s, v in mine.items()
                                             if later and now.get(s) != v},
                             later is not None))

        def split(k, name, data, text, some):
            nonlocal hidden, tried
            if self.copies - c0 >= COPIES or time.time() > until:
                return
            r = effect(k, name, data, text, some)
            if r is None:
                return
            if len(some) > 1:
                h = len(some) // 2
                split(k, name, data, text, some[:h])
                split(k, name, data, text, some[h:])
                return
            tried += 1
            how, what = r
            if how == "data":
                for s, pos in what.items():
                    tracks[s][(k, name, some[0])] = pos
            elif how == "path":
                gate, changed, came = what
                masks[gate] = masks.get(gate, 0) + 1
                for s in changed:
                    after[s].add((k, name, some[0]))
                hidden += not came
            else:
                hidden += 1

        total = 0
        ends = {s: set() for s in mine}     # side -> things whose end changes it
        end_turns = {}

        def status(k):
            """The file at its end where it gave a record, a record
            where it was at its end: that is given too"""
            now = str(ans[k].get("status", "00"))
            new = {a: v for a, v in ans[k].items() if a != "fields"}
            new["status"] = "00" if now[:1] != "0" else "10"
            got, seen = self.trial(base, k, new)
            if got is None:
                return
            want = trail[seen:at + 1]
            i = next((n for n, (a, b) in enumerate(zip(got, want))
                      if (a["id"], a["outcome"]) != (b["id"], b["outcome"])),
                     None)
            if i is None and len(got) >= len(want):
                return                      # nothing changed
            if i is not None:
                end_turns[want[i]["id"]] = end_turns.get(want[i]["id"], 0) + 1
            later = next((x for x in got[(i or 0) + 1:] if x["id"] == dec),
                         None)
            now_ = self.sides(later) if later else {}
            for s_, v in mine.items():
                if later is None or now_.get(s_) != v:
                    ends[s_].add(k)

        try:
            # (what was given last before the decision first)
            for k in reversed(range(len(asked))):
                if asked[k].get("file") and self.copies - c0 < COPIES \
                        and time.time() < until:
                    status(k)
                for name, data in asked[k]["slots"]:
                    total += len(data)
                    text = not isinstance((ans[k].get("fields") or {}).get(
                        name, {}), dict)
                    split(k, name, data, text, list(range(len(data))))
        finally:
            self.g.shut(c)
        f = self.g.table

        def kind(s):
            p = next(x for x in here["parts"] if x.get("n") == s[0])
            x = f.field(p.get(s[1] + "_field") or p.get(s[1] + "_from") or "")
            return (f"{x['type']}({x['size']}) {x.get('storage', '')}".strip()
                    if x else "?") + f" {p.get('op')}"
        return {
            "decision": dec, "line": self.lines.get(dec), "went": way,
            "witness": wit.id, "at": at, "run_decisions": len(trail),
            "asked_before": len(asked), "bytes_given": total,
            "copies": self.copies - c0, "seconds": round(time.time() - t0, 1),
            "cut": self.copies - c0 >= COPIES or time.time() > until,
            "sides": [{
                "test": s[0], "side": s[1], "what": kind(s),
                "tracks": sorted([k, name, j, pos]
                                 for (k, name, j), pos in tracks[s].items()),
                "after": sorted(map(list, after[s] - set(tracks[s]))),
                "ends": sorted(ends[s]),
            } for s in sorted(mine)],
            "end_turns": sorted(([gate, self.lines.get(gate), n]
                                 for gate, n in end_turns.items()),
                                key=lambda x: -x[2]),
            "turn_first": sorted(([gate, self.lines.get(gate), n]
                                  for gate, n in masks.items()),
                                 key=lambda x: -x[2]),
            "hidden": hidden,
        }

    def say(self, r):
        self.log(f"scan: decision {r['decision']} (line {r['line']}) went "
                 f"{'true' if r['went'] else 'false'} at {r['at']} of "
                 f"{r['run_decisions']} decisions of w{r['witness']:04d}: "
                 f"{r['asked_before']} things given before it, "
                 f"{r['bytes_given']} bytes, {r['copies']} copies in "
                 f"{r['seconds']} s" + (" (cut short)" if r["cut"] else ""))
        for s in r["sides"]:
            things = sorted({t[0] for t in s["tracks"]})
            if s["tracks"]:
                how = (f"tracks {len(s['tracks'])} input bytes of "
                       f"{len(things)} things given "
                       f"(the {', '.join(str(k) for k in things[:8])}"
                       f"{' ...' if len(things) > 8 else ''}. asked)")
            elif s["after"]:
                how = (f"changes only after an earlier decision went the "
                       f"other way ({len(s['after'])} input bytes do that)")
            else:
                how = "no byte tried changes it"
            if s.get("ends"):
                how += (f"; it is another, or not come to, when a file "
                        f"that gave a record is at its end or one at its "
                        f"end gives a record ({len(s['ends'])} of the "
                        f"things asked)")
            self.log(f"scan:   test {s['test']} {s['side']} "
                     f"[{s['what']}]: {how}")
        if r["turn_first"]:
            self.log("scan:   input bytes that turn an earlier decision "
                     "first: " + ", ".join(
                         f"decision {d} (line {line}): {n}"
                         for d, line, n in r["turn_first"][:6])
                     + (f"; after {r['hidden']} of them this decision is "
                        f"not come to again" if r["hidden"] else ""))


def wanted(spec, where, rows):
    """The decisions asked for: numbers, or `blocked[:N]`: those that
    most open outcomes wait for (blocked.jsonl beside the witnesses)"""
    if spec.startswith("last"):
        return []
    if not spec.startswith("blocked"):
        return [int(x) for x in spec.replace(";", ",").split(",") if x.strip()]
    n = int(spec.partition(":")[2] or 12)
    count = {}
    try:
        for line in open(where / "blocked.jsonl"):
            d = json.loads(line).get("at_decision")
            if d is not None:
                count[d] = count.get(d, 0) + 1
    except OSError:
        pass
    return [d for d, _ in sorted(count.items(), key=lambda x: -x[1])][:n]


def run(g, spec, source, seconds, log=print):
    from pathlib import Path
    from witgen import Witness
    rows = [json.loads(x) for x in open(source)]
    decisions = wanted(spec, Path(source).parent, rows)
    sc, out = Scan(g, log), []
    if spec.startswith("last"):
        return last(g, sc, spec, rows, seconds, log)
    if not decisions:
        log("scan: no decision to look at")
        return 1
    each = max(seconds / (2 * len(decisions)), 10)
    for dec in decisions:
        found = False
        for way in (True, False):
            # the shortest run that comes to it and goes that way
            some = sorted((x for x in rows
                           if [dec, way] in x.get("outcomes", [])),
                          key=lambda x: len(x.get("results") or ()))
            for row in some[:3]:
                w = Witness(row.get("entry"), row.get("results"),
                            row.get("origin", ""))
                w.rules, w.id = row.get("rules") or [], row.get("id", 0)
                r = sc.decision(w, dec, way, time.time() + each)
                if r is not None:
                    sc.say(r)
                    out.append(r)
                    found = True
                    break
        if not found:
            log(f"scan: decision {dec} (line {sc.lines.get(dec)}): no "
                f"witness comes to it")
    with open(Path(g.out) / "scan.jsonl", "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    sides = [s for r in out for s in r["sides"]]
    log(f"scan: {len(out)} looks at {len({r['decision'] for r in out})} "
        f"decisions, {sc.copies} copies; of {len(sides)} things compared: "
        f"{sum(bool(s['tracks']) for s in sides)} track input bytes, "
        f"{sum(not s['tracks'] and bool(s['after']) for s in sides)} change "
        f"only after an earlier decision went the other way, "
        f"{sum(not s['tracks'] and not s['after'] for s in sides)} are "
        f"changed by no byte tried")
    return 0


def last(g, sc, spec, rows, seconds, log):
    """`last[:N]`: the last N decisions (8) of the run that takes most of
    what is asked for, each where it is made last: what the run ends
    on, and whether that is something it was given."""
    from pathlib import Path
    from witgen import Witness
    n = int(spec.partition(":")[2] or 8)

    def worth(row):
        return (sum(g.is_goal(d) for d, _ in row.get("outcomes", ())),
                -len(row.get("results") or ()))
    out = []
    for row in sorted(rows, key=worth, reverse=True)[:2]:
        w = Witness(row.get("entry"), row.get("results"),
                    row.get("origin", ""))
        w.rules, w.id = row.get("rules") or [], row.get("id", 0)
        sc.wit = w
        trail = sc.base(w, None, None)
        log(f"scan: w{w.id:04d} takes {worth(row)[0]} outcomes that are "
            f"asked for, in {len(trail)} decisions, "
            f"{len(row.get('results') or ())} things asked")
        seen, each = [], max(seconds / (2 * n), 10)
        for i in range(len(trail) - 1, -1, -1):
            x = (trail[i]["id"], trail[i]["outcome"])
            if x in seen:
                continue
            seen.append(x)
            nth = sum((e["id"], e["outcome"]) == x for e in trail[:i])
            r = sc.decision(w, x[0], x[1], time.time() + each, nth)
            if r is not None:
                sc.say(r)
                out.append(r)
            if len(seen) >= n:
                break
    with open(Path(g.out) / "scan.jsonl", "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    return 0
