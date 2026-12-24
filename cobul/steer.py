#!/usr/bin/env python3
"""A run that chooses each record when it is read.

The search (direct.py) decides what a program is given before a run and
pays a whole run for each try.  Here the run is stopped where it asks
for a record; from a mark there, copies that live for a few thousand
events try records, and what they do until the program asks again says
which to give:

* two records of markers (every byte another one) show which compared
  items hold which bytes of the record, however the program gets them
  there (a READ INTO, a MOVE of the record to an area, a group): where
  an item's value is those markers, there it is had from;
* the record the copies went furthest with is given the value an item
  of it was compared with (what the program holds then: the name of the
  card it wants, a code it tests for), and the markers are asked again
  for what that record is compared with next;
* of the records tried, the one whose copy took most outcomes no run has
  taken is given to the run itself; when none took any, the one that
  did what this run has done least.  A loop that reads until a record
  says something gets a record that says it once it has gone round
  often enough; no shape of program is looked for.

What the run was given is a witness as any other: the search runs it
whole and keeps it when it shows something new.
"""
from __future__ import annotations

import time

from cobulctl import CobulError

BUDGET = 6000       # events a copy may make before it is given up
DEPTH = 6           # values put into one record, one after the other
TRIES = 8           # records tried at a time
OPS = 4000          # things one run may ask


class Steer:
    def __init__(self, direct):
        self.d, self.g = direct, direct.g
        self.maps = {}          # (file, line) -> {item: (offset, length)}
        self.copies = 0
        self.runs = 0

    # ---- records

    def area(self, file):
        """(item id, size) of the record a READ of the file fills: its
        longest record"""
        ids = self.g.files.get(file, {}).get("records", ())
        best = max(ids, key=lambda i: self.g.table.fields[i]["size"],
                   default=None)
        return (best, self.g.table.fields[best]["size"]) \
            if best is not None else (None, 0)

    @staticmethod
    def result(fid, rec):
        return {"status": "00", "fields": {f"#{fid}": {"hex": bytes(rec).hex()}}}

    # ---- copies

    def child(self, s, m, result):
        """What a copy from the mark does with this result until the
        program asks again: (its decisions, how it stopped: the event,
        or None when it did not stop)"""
        self.copies += 1
        c = None
        try:
            c = s.rerun(m, max_events=BUDGET)
            c.conn.settimeout(self.g.timeout)
            c.stops(events=["external_pending"], collect=["decision"])
            stop = c.supply(**result)
            if stop is None:
                return [], None
            return [e for e in stop.get("collected", ())
                    if e.get("prog") == self.g.program], stop["event"]["ev"]
        except (CobulError, OSError):
            return [], None
        finally:
            if c is not None:
                self.g.shut(c)

    def learn(self, s, m, site, fid, n, base, mask):
        """Which compared items hold which bytes of the record: two
        records of markers (the bytes that are settled as they are)."""
        a = bytearray(33 + i % 90 for i in range(n))
        b = bytearray(33 + (i // 90) % 90 for i in range(n))
        for i in mask:
            a[i] = b[i] = base[i]
        plain = bytes(33 + i % 90 for i in range(n))
        ea, _ = self.child(s, m, self.result(fid, a))
        eb, _ = self.child(s, m, self.result(fid, b))
        got = self.maps.setdefault(site, {})
        for x, y in zip(ea, eb):
            if (x["id"], x["outcome"]) != (y["id"], y["outcome"]):
                break
            for p, q in zip(x.get("parts", ()), y.get("parts", ())):
                for side in ("left", "right"):
                    name = self.named(p, side)
                    va, vb = p.get(side), q.get(side)
                    if not name or name in got or not isinstance(va, str) \
                            or not isinstance(vb, str) or not va \
                            or len(va) != len(vb):
                        continue
                    offs = [(ord(ca) - 33) + 90 * (ord(cb) - 33)
                            for ca, cb in zip(va, vb)]
                    if all(0 <= o < n for o in offs) and all(
                            offs[i] == offs[0] + i
                            for i in range(len(offs))) \
                            and plain[offs[0]:offs[0] + len(va)].decode(
                                "latin-1") == va:
                        got[name] = (offs[0], len(va))

    @staticmethod
    def named(part, side):
        """what one side of a comparison is: an item, or some bytes of
        one (reference modification), as something to look up; None for
        a literal"""
        name = part.get(side + "_field")
        if name:
            return name
        name, at = part.get(side + "_from"), part.get(side + "_at")
        if name and isinstance(at, list) and len(at) == 2:
            return f"{name}({at[0] + 1}:{at[1]})"
        return None

    # ---- one run

    def score(self, ev, how, counts):
        if how is None:
            return -1000.0          # (it did not come to ask again)
        new, rare, seen = 0, 0.0, set()
        for e in ev:
            k = (e["id"], e["outcome"])
            if k in seen:
                continue
            seen.add(k)
            if k not in self.g.covered and k not in counts:
                new += 1
            rare += 1.0 / (1 + counts.get(k, 0))
        return new * 100.0 + rare

    def choose(self, s, m, e, counts):
        """The record to give a READ: see the module."""
        fid, n = self.area(e["file"])
        if fid is None or not n:
            return {"status": "00"}
        site = (e["file"], e["at"]["line"])
        first = site not in self.maps
        if first:
            self.learn(s, m, site, fid, n, bytes(n), ())
        fmap = self.maps[site]
        base = bytearray(n)
        cands = [(self.result(fid, base), base), ({"status": "10"}, None)]
        best = None
        for depth in range(DEPTH):
            scored = []
            for res, rec in cands:
                ev, how = self.child(s, m, res)
                scored.append((self.score(ev, how, counts), res, rec, ev))
            scored.sort(key=lambda x: -x[0])
            if best is not None and scored[0][0] <= best[0]:
                break
            best = scored[0]
            if best[2] is None:
                break
            if depth or not first:
                # (what the rest of this record is compared with)
                self.learn(s, m, site, fid, n, best[2],
                           {i for i, x in enumerate(best[2]) if x})
            cands, seen = [], set()
            for x in best[3]:
                for p in x.get("parts", ()):
                    for side, other in (("left", "right"), ("right", "left")):
                        name, v = self.named(p, side), p.get(other)
                        if name not in fmap or not isinstance(v, str) \
                                or self.named(p, other) in fmap:
                            continue
                        o, ln = fmap[name]
                        vals = [v]
                        if v.isdecimal() and p.get("op") in ("<", ">", "<=",
                                                             ">="):
                            # (a number it is compared with: either side)
                            vals += [str(int(v) + 1).zfill(len(v))[-len(v):],
                                     str(max(int(v) - 1, 0)).zfill(len(v))]
                        for val in vals:
                            rec = bytearray(best[2])
                            rec[o:o + ln] = val.encode(
                                "latin-1", "replace")[:ln].ljust(ln)
                            if bytes(rec) not in seen and rec != best[2]:
                                seen.add(bytes(rec))
                                cands.append((self.result(fid, rec), rec))
            cands = cands[:TRIES]
            if not cands:
                break
        return best[1]

    def run(self, until):
        """One run: (what it was given, in order, as a witness's
        results; did it end)"""
        g = self.g
        self.runs += 1
        s = g.root.rerun(g.m0, max_events=g.max_events)
        s.conn.settimeout(g.timeout)
        results, counts, ended = [], {}, False
        try:
            s.stops(events=["external_pending"],
                    collect=["decision", "external"])
            blank = {}
            s.cmd("answers", results=[], calls="!" + g.program,
                  otherwise={"fields": blank} if blank else {},
                  by_text=g.stand_ins(blank), ops="call", ends=g.ends)
            stop = s.cont()
            ops = 0
            while stop is not None:
                for e in stop.get("collected", ()):
                    if e.get("ev") == "decision" \
                            and e.get("prog") == g.program:
                        k = (e["id"], e["outcome"])
                        counts[k] = counts.get(k, 0) + 1
                    elif e.get("ev") == "external" and g.is_outbound(e) \
                            and e.get("op") != "file":
                        # (a CALL the program was answered by itself)
                        results.append({"_cmd": g.cmd_text(e),
                                        "_name": e.get("name")})
                e = stop["event"]
                if e["ev"] != "external_pending":
                    ended = e["ev"] == "prog_exit"
                    break
                ops += 1
                if ops > OPS or time.time() >= until:
                    break
                if e.get("op") != "file":
                    stop = s.cont()         # (it happens, or is answered)
                    continue
                if e.get("stmt") == "READ":
                    m = s.mark()
                    try:
                        res = self.choose(s, m, e, counts)
                    finally:
                        s.drop(mark=m)
                else:
                    res = {"status": "00"}
                results.append({**res, "_cmd": g.cmd_text(e),
                                "_name": e["file"], "_op": "file"})
                stop = s.supply(**res)
        except (CobulError, OSError):
            ended = False
        finally:
            g.shut(s)
        return results, ended
