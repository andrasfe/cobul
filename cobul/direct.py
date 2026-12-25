#!/usr/bin/env python3
"""Whole runs, changed where a decision turned them away.

witgen.py's first search fuzzes a paragraph and then has to find out
which inputs of the run give the paragraph the values that worked.  This
one never leaves the whole run, and it looks ahead in the program's code
instead of trying values blindly.

1. Every decision of a run reports the two values it compared and the
   items they were in.  When such an item is an input of the run (a field
   of a record the program is called with, or a copy of the entry buffer)
   the input is given a value that may make the decision go the other
   way, and the program is run again from its start.

2. An outcome nobody has taken is a target.  The compiler's account of
   the code (PROG.cobul.code.json) says which decisions enclose it.  In a
   known run the innermost of those that went the wrong way is what
   blocks it.  When that decision tests an item no input fills (a return
   code, a switch), the code also says which earlier decisions have a
   statement under them that writes the item: the last of those the run
   took is changed instead.  A run that gets a step further without
   showing anything new is still kept, for that target only, and the
   next step is taken from it.

Only what a whole run of the real program shows counts.
"""
from __future__ import annotations

import bisect
import collections
import heapq
import itertools
import marshal
import math
import json
import os
import socket
import time
from pathlib import Path

from cobulctl import CobulError
from solve import compiled

OCCURRENCES = 6     # times one decision is flipped in one run
ROUNDS = 6          # times of one decision in a run that are told apart
EXTRA = 600         # runs kept for the round a decision went a way in
BATCH = 48          # runs asked for at a time
DEPTH = 60          # steps towards one target without it being taken
PER_TARGET = 400    # runs for one target in one round
KNOWN = 12          # values of one item that are remembered
KEYS = 8000         # keys of one table that are tried
VARIED = 2          # runs in which each call is given each other result
CACHED = 1500       # runs kept as nodes for the pursuits
LISTED = 150000     # past this the list takes only what aims at something new
ALTS = 2            # reads before the last that an item's bytes may be from
LADDER = 48         # records in one run, one for each WHEN of a row
UNSTICK = 400       # runs that do not end that are given an end, at most
UNSTICK_TRIES = 16  # changes tried for the loop of one such run
PARTIAL = 20000     # events of such a run looked at
PARTIAL_FINE = 6000 # ... more, when it is looked at decision by decision
SOON = 8000         # events a change for such a run gets past the loop
PROBE_ALL = 20000   # an item with no more values than this: all are probed
PROBE_PAIRS = 12000 # trials for two inputs of a probe at once
PROBE_SECS = 2.0    # seconds of trials for one input of a probe, or two
PROBE_CHUNK = 500   # trials asked for at a time
PAIR_SHARE = 0.1    # of the time, for two inputs at once, at most
RANGE_INPUTS = 6    # inputs of a decision whose ranges are worked out
RANGE_CLASSES = 12  # classes of one input that are combined
RANGE_COMBOS = 20000    # combinations of classes tried for one decision
STUCK_SHARE = 0.2   # of the time, for runs that do not end, at most ...
STUCK_ONE = 0.01    # ... and for one of them
STUCK_NEW = 0.04    # ... for one that took something no other run takes
STUCK_RUNS = 100    # ... and no less than so many runs take, here and now
CARRY_SHARE = 0.5   # ... at most, while a later end is being gone on with
CARRY_STRIKES = 2   # times it may be gone on with and get no further
LATER_DEEP = 150    # records put in place of a file's end for one such run
LATER_TRIES = 16    # records tried in one place, changes tried for one of them
LATER_RUNS = 1000   # runs made for that, for one such run
LATER_FEW = 150     # ... for one that takes nothing new before its loop
LATER_ALL = 12000   # ... and for all of them
LADDER_MIN = 4      # WHENs of a row that are open before that is done
JOIN = 64           # decisions one run is changed for at once (together())
JOIN_MIN = 4        # ... and how many there have to be
JOIN_TRIES = 3      # runs an outcome is tried from in that way
SCAN = 40000        # decisions of a run gone back through for what set an item
HOT = 300           # runs whose events are held in memory
ENDED = 6           # ... that took a goal and are given an end, one after another
CUT = 64            # runs that do not end, kept for when nothing is left
UNSEEN = 256        # ... of which it is not known what they did (sight())
SHOWN = 40_000_000  # decisions, of all runs whose decisions are, together
ALIKE = 300000      # decisions that differ in what was reported of them
WRITERS = 6         # decisions that could set an item, tried for one decision
DIGITS = 800        # values one digit from a known one, for one item
PORTIONS = 4        # batches of changes that aim at nothing (vary()) to one try
#                     of each open outcome, since one of them gave something
END_DULL = 8        # runs in a row given an end for nothing: half the time
LATER = 1 << 30     # in the list: after everything that is asked for
FIRST = 99999       # ... and before it: as much as any arm can open
CLASSES = {"NUMERIC": (b"0", b"A"), "ALPHABETIC": (b"A", b"1"),
           "ALPHABETIC-UPPER": (b"A", b"a"), "ALPHABETIC-LOWER": (b"a", b"A")}
MIRROR = {"=": "=", "<>": "<>", "<": ">", ">": "<", "<=": ">=", ">=": "<="}


def as_number(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def step_text(text, by):
    """The text next to this one: one more or less, as a number when it
    is written with digits only, else by its last character."""
    if text.isdecimal():
        n = int(text) + by
        if n < 0:
            return None
        s = str(n).zfill(len(text))
        return s if len(s) == len(text) else None
    raw = bytearray(text.encode("latin-1", "replace"))
    for i in range(len(raw) - 1, -1, -1):
        if 0 <= raw[i] + by <= 255:
            raw[i] += by
            return raw.decode("latin-1")
    return None


def holds(cond, has):
    """Does a condition hold where the items of `has` hold what it says
    (item -> its text or its whole number, None: not known)?  None: that
    does not say it."""
    if not isinstance(cond, dict):
        return None
    for op, sure in (("and", False), ("or", True)):
        if op in cond:
            got = [holds(c, has) for c in cond[op]]
            return sure if sure in got else None if None in got else not sure
    if "not" in cond:
        v = holds(cond["not"], has)
        return None if v is None else not v
    if "cmp" not in cond:
        return None
    a, b = ((has.get(x["f"]) if isinstance(x, dict) and list(x) == ["f"]
             else Static.whole(x) if isinstance(x, dict) and "n" in x
             else x.get("s") if isinstance(x, dict) and "s" in x
             else "" if isinstance(x, dict) and x.get("c") == "space"
             else None) for x in (cond.get("l"), cond.get("r")))
    if a is None or b is None or isinstance(a, str) != isinstance(b, str):
        return None
    if isinstance(a, str):
        n = max(len(a), len(b))
        a, b = a.ljust(n), b.ljust(n)
    return {"=": a == b, "<>": a != b, "<": a < b, "<=": a <= b, ">": a > b,
            ">=": a >= b}.get(cond["cmp"])


class Static:
    """What the code says without being run: which decision encloses
    which, and which items the statements under a decision write."""

    goals = None                # the decisions asked for (witgen.goals_of)

    def __init__(self, code, table, files=(), ends=()):
        self.t = table
        self._same = None       # see rec()
        self.enders = {str(x).upper() for x in ends}    # calls that end the run
        self.performs = []      # (label it is in, place, outermost arm, range)
        self.exits = {}         # label -> arms under which the program ends
                                # while it runs (its own, and of what it performs)
        self.always = set()     # labels the program never comes back from
        self.files = {f["name"]: f for f in files or ()}
        self.status = {}        # file -> (record, from, to) of its status item
        for f in self.files.values():
            r = self.exact(f.get("status"))
            if r is not None:
                self.status[f["name"]] = r[:3]
        self.sets = []          # every write: (range, what a MOVE brings,
        #                         arm it is right under, label, its place)
        self.fixed = {}         # arm -> [(range, the literal a MOVE
        #                         right under it puts there, "init" for an
        #                         INITIALIZE, None for anything else)]
        self._fits = {}         # fits()
        self._site_above = {}
        self._set_at = {}       # decision -> set_at()
        self.copies = []        # (record, from, to) <- (record, from, size, item)
        self.loops = set()      # decisions that end a loop (UNTIL)
        # copies into an element of a table that is chosen at run time:
        # (record, first element from, size, stride, elements,
        #  source record, from, size, source item, target item, arm)
        self.spreads = []
        self.hangs = set()      # decisions that hang on a statement (AT END ...)
        self.parent = {}        # decision -> (decision, outcome) around it
        self.label_of = {}      # decision -> label of its paragraph
        self.fields_of = {}     # decision -> ids of the items it tests
        self.arm_w = {}         # (decision, outcome) -> ranges written under it
        self.arm_p = {}         # ... -> (from, thru) of the PERFORMs under it
        self.own_w = {}         # ... -> ranges written right under it
        self.own_p = {}         # ... -> PERFORMs right under it
        self.label_w = {}       # label -> ranges written by its statements
        self.label_p = {}       # label -> PERFORMs in it
        self.sites = {}         # label -> [(arm it is performed or jumped to
                                #            under, from which label, place)]
        self._above = {}
        self.order = []         # labels in order
        self.defs = []          # (range written, ids of the items read for it)
        self.indexes = set()    # items that are the index of a SEARCH
        self.seq = {}           # decision -> its place among those of its label
        self.leaves = {}        # label -> [(place, arm with a GO TO or an end)]
        self.around = {}        # label -> [(place, arm around a PERFORM of what
        #                         may end the program, in it or in what is
        #                         performed there)]
        self._n = 0
        self._writers, self._by_root, self._copied = {}, None, None
        self._set_under, self._lab_by_root = {}, None
        self._touch = {}
        self._under, self._weight, self._rweight = None, {}, {}
        self.cond = {}          # decision -> its condition, as the code has it
        self.arm_feed = {}      # arm -> line of the statement that read before
        self._recipes = None
        self._copy_at = None
        self._feed = None       # line of the last statement that reads,
                                # calls or performs, in the paragraph so far
        self._range_w = {}
        # places inside a statement (the end of an EVALUATE): a GO TO
        # there leaves nothing
        self.local = set()

        def inner(x):
            if isinstance(x, list):
                for y in x:
                    inner(y)
            elif isinstance(x, dict):
                if "label" in x:
                    self.local.add(x["label"])
                for v in x.values():
                    inner(v)
        for x in code:
            if "stmt" in x:
                inner(x)
        cur = None
        for x in code:
            if "label" in x:
                cur = x["label"]
                self._feed = None
                self.order.append(cur)
                self.label_w.setdefault(cur, set())
                self.label_p.setdefault(cur, set())
            elif "stmt" in x and cur is not None:
                self.statement(x, [], cur, None)
        self.settle()

    def settle(self):
        """After the walk.  A paragraph that nothing performs or jumps
        to is come to from the one before it.  And what ends the program
        in a performed paragraph ends it for whoever performed it: what
        comes after the PERFORM is reached only when that did not
        happen, all the way up."""
        at = {lab: i for i, lab in enumerate(self.order)}
        for i, lab in enumerate(self.order[1:], 1):
            if lab not in self.sites:
                self.sites[lab] = [(None, self.order[i - 1], float("inf"))]

        def labels(rng):
            i, j = at.get(rng[0]), at.get(rng[1])
            if i is None:
                return []
            return self.order[i:j + 1] if j is not None and j >= i \
                else [rng[0]]
        for _ in range(60):
            changed = False
            for label, place, arm, rng in self.performs:
                labs = labels(rng)
                got = set()
                for x in labs:
                    got |= self.exits.get(x, set())
                if any(x in self.always for x in labs):
                    if arm is None:
                        if label not in self.always:
                            self.always.add(label)
                            changed = True
                    else:
                        got.add(arm)
                mine = self.exits.setdefault(label, set())
                if got - mine:
                    mine |= got
                    changed = True
            if not changed:
                break
        skirts = {}             # label -> the arms around such a PERFORM
        for _ in range(60):
            changed = False
            for label, place, arm, rng in self.performs:
                labs = labels(rng)
                if any(self.exits.get(x) for x in labs):
                    got = set().union(*(skirts.get(x, ()) for x in labs))
                    if arm is not None and not any(
                            x in self.always for x in labs):
                        got.add(arm)
                    mine = skirts.setdefault(label, set())
                    if got - mine:
                        mine |= got
                        changed = True
            if not changed:
                break
        for label, place, arm, rng in self.performs:
            got, by = set(), set()
            for x in labels(rng):
                got |= self.exits.get(x, set())
                by |= skirts.get(x, set())
                if x in self.always and arm is not None:
                    got.add(arm)
            have = self.leaves.setdefault(label, [])
            for a in sorted(got):
                have.append((place, a))
            if got and arm is not None:
                by.add(arm)
            self.around.setdefault(label, []).extend(
                (place, a) for a in by - got)

    # ..................................................... the walk

    @staticmethod
    def whole(o):
        """The whole number an operand is, when it is a literal"""
        if isinstance(o, dict) and "n" in o and not o.get("scale"):
            try:
                return int(o["n"])
            except ValueError:
                return None
        return None

    def exact(self, operand):
        """(record, from, to, item) of an operand whose place is known
        without running: an item, an element of a table with literal
        subscripts, some bytes of one with a literal place and length
        (then item is None: bytes as they are); else None"""
        if not isinstance(operand, dict) or "f" not in operand:
            return None
        f = self.t.fields[operand["f"]]
        chain, x = [], f
        while x is not None:
            chain.append(x)
            x = self.t.fields[x["parent"]] if x["parent"] is not None else None
        subs = list(operand.get("subs") or [])
        off, size, k = f["offset"], f["size"], 0
        for a in reversed(chain):
            if "occurs" in a:
                v = self.whole(subs[k]) if k < len(subs) else None
                if v is None or v < 1:
                    return None
                off += (v - 1) * a["size"]
                k += 1
        if "off" in operand:
            at = self.whole(operand["off"])
            n = self.whole(operand["len"]) if operand.get("len") is not None \
                else (size - at + 1 if at else None)
            if at is None or n is None or at < 1 or at - 1 + n > size:
                return None
            return self.rec(chain[-1]["id"]), off + at - 1, off + at - 1 + n, \
                None
        return self.rec(chain[-1]["id"]), off, off + size, f

    def rec(self, r):
        """The record some bytes are in: for a record that is another
        description of one (01 ... REDEFINES ...), the one described.
        What is moved into the one is in the other."""
        if self._same is None:
            self._same = {}
            for f in self.t.fields:
                to = f.get("redefines")
                if isinstance(to, int) and 0 <= to < len(self.t.fields) \
                        and to != f["id"] and f.get("parent") is None:
                    self._same[f["id"]] = to
        seen = 0
        while r in self._same and seen < 20:
            r, seen = self._same[r], seen + 1
        return r

    def ends(self, items):
        """Where statements always jump to at their end: a place inside
        the statement they are in, or True for elsewhere; None: they go
        on."""
        last = items[-1] if items else None
        if isinstance(last, dict) and "stmt" in last:
            last = (last.get("body") or [None])[-1]
        if not isinstance(last, dict):
            return None
        if "leave" in last:
            return True
        if "goto" in last and "on" not in last and "depending" not in last:
            to = last["goto"] if isinstance(last["goto"], list) \
                else [last["goto"]]
            if len(to) == 1:
                return to[0] if to[0] in self.local else True
        return None

    def spread(self, operand):
        """(record, where its first element is, size, stride, how many,
        item) of an operand that is an element of a table with one
        subscript that is not a literal (the others, if any, literal),
        and whole; else None"""
        if not isinstance(operand, dict) or "f" not in operand \
                or "off" in operand or not operand.get("subs"):
            return None
        f = self.t.fields[operand["f"]]
        chain, x = [], f
        while x is not None:
            chain.append(x)
            x = self.t.fields[x["parent"]] if x["parent"] is not None else None
        subs = list(operand["subs"])
        off, k, free = f["offset"], 0, None
        for a in reversed(chain):
            if "occurs" in a:
                if k >= len(subs):
                    return None
                v = self.whole(subs[k])
                if v is None:
                    if free is not None:
                        return None
                    free = (a["size"], int(a["occurs"].get("max") or 1))
                elif v < 1:
                    return None
                else:
                    off += (v - 1) * a["size"]
                k += 1
        if free is None:
            return None
        return self.rec(chain[-1]["id"]), off, f["size"], free[0], free[1], f

    def statement(self, x, stack, label, search):
        """A statement and what hangs on it: the status and the record
        of a file statement, INTO, and the statements after AT END,
        INVALID KEY, ON EXCEPTION ... with the decision that is."""
        # the parts in order.  After a part that is a decision with one
        # side that always jumps (a WHEN of an EVALUATE jumps to its end)
        # what follows is under the other side, as far as the place it
        # jumps to; all the way when it leaves the statement.
        # what is copied after a statement that reads, calls or performs
        # a routine is taken to come from that statement (a routine that
        # reads for whoever performs it, and the MOVEs after the PERFORM)
        if x.get("file") or any(isinstance(b, dict) and (
                "call" in b or "perform" in b and "from" in b)
                for b in x.get("body", [])):
            self._feed = x.get("line")
        cur, pushed = list(stack), []
        for b in x.get("body", []):
            if not isinstance(b, dict):
                continue
            if "label" in b and "stmt" not in b:
                gone = {arm for to, arm in pushed if to == b["label"]}
                pushed = [(to, arm) for to, arm in pushed if arm not in gone]
                cur = [arm for arm in cur if arm not in gone]
                continue
            self.node(b, cur, label, search)
            d = b.get("id") if "if" in b else None
            if isinstance(d, int) and d >= 0:
                yes, no = self.ends(b.get("then")), self.ends(b.get("else"))
                if (yes is None) != (no is None):
                    arm = (d, yes is None)
                    pushed.append((yes if no is None else no, arm))
                    cur = cur + [arm]
        f = self.files.get(x["file"]) if x.get("file") else None
        if f is not None:
            self.wrote(f.get("status"), stack, label)
            for i in f.get("records", ()):
                self.wrote({"f": i}, stack, label)
        for mv in x.get("into") or []:
            self.node(mv, stack, label, search)
            for o in (mv.get("to") or []) if f is not None else []:
                dst = self.exact(o)
                for i in f.get("records", ()) if dst else ():
                    self.copies.append((*dst[:3], i, 0,
                                        self.t.fields[i]["size"], None,
                                        dst[3]["id"] if dst[3] else None,
                                        stack[-1] if stack else None,
                                        self._feed))
                wide = self.spread(o) if not dst else None
                for i in f.get("records", ()) if wide else ():
                    self.spreads.append((*wide[:5], i, 0,
                                         self.t.fields[i]["size"], None,
                                         wide[5]["id"],
                                         stack[-1] if stack else None,
                                         self._feed))
        d = x.get("id")
        if isinstance(d, int) and d >= 0:
            self.decision(d, None, stack, label)
            self.hangs.add(d)
            self.body(x.get("on"), stack + [(d, True)], label, search)
            self.body(x.get("not_on"), stack + [(d, False)], label, search)
        else:
            self.body(x.get("on"), stack, label, search)
            self.body(x.get("not_on"), stack, label, search)

    def ranges(self, operand):
        """Byte range (record, from, to) of an operand that is an item;
        a table item stands for the whole table."""
        if not isinstance(operand, dict) or "f" not in operand:
            return None
        f = self.t.fields[operand["f"]]
        lo, hi = f["offset"], f["offset"] + f["size"]
        x = f
        root = f
        while x is not None:
            if "occurs" in x:
                lo = x["offset"]
                hi = x["offset"] + x["size"] * int(x["occurs"].get("max") or 1)
            root = x
            x = self.t.fields[x["parent"]] if x["parent"] is not None else None
        return root["id"], lo, hi

    def items_in(self, x, out):
        if isinstance(x, list):
            for y in x:
                self.items_in(y, out)
        elif isinstance(x, dict):
            if "f" in x and isinstance(x["f"], int):
                out.add(x["f"])
            for v in x.values():
                self.items_in(v, out)
        return out

    def wrote(self, operand, stack, label, what=None, fixed=None):
        r = self.ranges(operand)
        if r is None:
            return
        self.sets.append((r, what, stack[-1] if stack else None, label,
                          self._n))
        self.label_w[label].add(r)
        for arm in stack:
            self.arm_w.setdefault(arm, set()).add(r)
        if stack:
            self.own_w.setdefault(stack[-1], set()).add(r)
            self.fixed.setdefault(stack[-1], []).append((r, fixed))
            if self._feed is not None:
                self.arm_feed.setdefault(stack[-1], self._feed)

    def decision(self, d, cond, stack, label):
        self.parent[d] = stack[-1] if stack else None
        self.label_of[d] = label
        self._n += 1
        self.seq.setdefault(d, self._n)
        self.cond.setdefault(d, cond)
        self.fields_of.setdefault(d, set()).update(self.items_in(cond, set()))

    def leaving(self, stack, label, end=False):
        """A GO TO or the end of the program under these arms: what
        comes after the outermost of them in the paragraph is reached
        only when that arm is not taken.  end: the program ends there."""
        if stack:
            self._n += 1
            self.leaves.setdefault(label, []).append((self._n, stack[0]))
            if end:
                self.exits.setdefault(label, set()).add(stack[0])
        elif end:
            self.always.add(label)

    def body(self, items, stack, label, search):
        for x in items or []:
            if isinstance(x, dict) and "stmt" in x:
                self.statement(x, stack, label, search)

    def node(self, b, stack, label, search):
        if not isinstance(b, dict):
            return
        if "stmt" in b:
            self.statement(b, stack, label, search)
            return
        if "if" in b:
            d = b.get("id", -1)
            if d is None or d < 0:
                d = search          # a WHEN: the SEARCH's decision
            if d is None:
                return
            self.decision(d, b["if"], stack, label)
            self.body(b.get("then"), stack + [(d, True)], label, search)
            self.body(b.get("else"), stack + [(d, False)], label, search)
        elif "search" in b:
            d = b.get("id")
            self.wrote(b.get("index"), stack, label)
            idx = b.get("index")
            if isinstance(idx, dict) and "f" in idx:
                self.indexes.add(idx["f"])
                r = self.ranges(idx)
                if r is not None:
                    # where it ends up depends on what the WHENs compare
                    self.defs.append((r, self.items_in(b.get("whens"), set())))
            if d is not None:
                self.parent[d] = stack[-1] if stack else None
                self.label_of[d] = label
                self._n += 1
                self.seq.setdefault(d, self._n)
                self.fields_of.setdefault(d, set())
            for w in b.get("whens", []):
                self.node(w, stack, label, d)
            self.body(b.get("at_end"), stack + ([(d, False)] if d is not None
                                                else []), label, search)
        elif "perform" in b:
            inner = stack
            for v in b.get("varying") or []:
                if "name" in v:
                    self.wrote(v["name"], stack, label)
                for s in v.get("step") or []:
                    self.node(s, stack, label, search)
                if "id" in v and "until" in v:
                    self.decision(v["id"], v["until"], stack, label)
                    self.loops.add(v["id"])
                    inner = stack + [(v["id"], False)]
            if "from" in b:
                rng = (b["from"], b.get("thru", b["from"]))
                self.label_p[label].add(rng)
                for arm in inner:
                    self.arm_p.setdefault(arm, set()).add(rng)
                if inner:
                    self.own_p.setdefault(inner[-1], set()).add(rng)
                self._n += 1
                self.performs.append((label, self._n,
                                      inner[0] if inner else None, rng))
                self.sites.setdefault(b["from"], []).append(
                    (inner[-1] if inner else None, label, self._n))
            self.body(b.get("body"), inner, label, search)
        elif "goto" in b:
            out = [to for to in (b["goto"] if isinstance(b["goto"], list)
                                 else [b["goto"]]) if to not in self.local]
            for to in out:
                self.sites.setdefault(to, []).append(
                    (stack[-1] if stack else None, label, self._n + 1))
            if out:
                self.leaving(stack, label)
        elif b.get("op") in ("move", "compute", "arith"):
            reads = self.items_in(b.get("from"), set())
            src = self.exact(b.get("from")) if b["op"] == "move" else None
            for o in b.get("to") or []:
                dst = self.exact(o)
                if src and dst:
                    self.copies.append((*dst[:3], src[0], src[1],
                                        src[2] - src[1],
                                        src[3]["id"] if src[3] else None,
                                        dst[3]["id"] if dst[3] else None,
                                        stack[-1] if stack else None,
                                        self._feed))
                wide = self.spread(o) if src and not dst else None
                if wide:
                    self.spreads.append((*wide[:5], src[0], src[1],
                                         src[2] - src[1],
                                         src[3]["id"] if src[3] else None,
                                         wide[5]["id"],
                                         stack[-1] if stack else None,
                                         self._feed))
                self.wrote(o, stack, label, repr(b.get("from"))
                           if b["op"] == "move" else None,
                           b.get("from") if b["op"] == "move" else None)
                r = self.ranges(o)
                if r is not None:
                    self.defs.append((r, reads | self.items_in(
                        o.get("subs") if isinstance(o, dict) else None, set())))
        elif "init" in b:
            self.wrote(b["init"], stack, label, fixed="init")
        elif "call" in b:
            for a in b.get("args") or []:
                if isinstance(a, dict) and a.get("by") == "reference":
                    self.wrote(a.get("v"), stack, label)
            self.body(b.get("on"), stack, label, search)
            self.body(b.get("not_on"), stack, label, search)
            name = b["call"].get("s") if isinstance(b["call"], dict) else None
            if name and str(name).upper() in self.enders:
                self.leaving(stack, label, end=True)    # an abend routine
        elif "leave" in b or b.get("do") == "cob_stop_run":
            self.leaving(stack, label, end=True)    # GOBACK, STOP RUN
            return
        else:
            # a call of the runtime (STRING, INSPECT ...): whatever it
            # names may be written
            for fid in self.items_in(b, set()):
                self.wrote({"f": fid}, stack, label)

    # .................................................... questions

    def range_writes(self, rng, busy=()):
        """Everything a performed range may write."""
        if rng in self._range_w:
            return self._range_w[rng]
        if rng in busy:
            return set()
        out = set()
        try:
            i, j = self.order.index(rng[0]), self.order.index(rng[1])
        except ValueError:
            return out
        for lab in self.order[i:j + 1]:
            out |= self.label_w.get(lab, set())
            for r in self.label_p.get(lab, ()):
                out |= self.range_writes(r, (*busy, rng))
        if not busy:
            self._range_w[rng] = out
        return out

    def writes(self, arm):
        out = set(self.arm_w.get(arm, ()))
        for r in self.arm_p.get(arm, ()):
            out |= self.range_writes(r)
        return out

    def touches(self, arm, ranges, own=False):
        """Is one of the ranges written under an arm?  own: by a
        statement right under it, or performed from right under it, not
        under a decision inside it."""
        key = (arm, own, tuple(ranges))
        got = self._touch.get(key)
        if got is None:
            if len(self._touch) > 400000:
                self._touch.clear()
            got = self._touch[key] = self.touches_(arm, ranges, own)
        return got

    def touches_(self, arm, ranges, own):
        if own:
            got = set(self.own_w.get(arm, ()))
            for r in self.own_p.get(arm, ()):
                got |= self.range_writes(r)
        else:
            got = self.writes(arm)
        for root, lo, hi in got:
            for r2, lo2, hi2 in ranges:
                if root == r2 and lo < hi2 and lo2 < hi:
                    return True
        return False

    def feeders(self, fids, depth=4):
        """The items whose values go into these items, by any statement
        of the program, nearest first: [(steps away, item id)]."""
        seen = {f: 0 for f in fids}
        ranges = {f: self.ranges({"f": f}) for f in fids}
        layer = list(fids)
        for step in range(1, depth + 1):
            nxt = []
            for wr, reads in self.defs:
                if not any(r is not None and r[0] == wr[0] and r[1] < wr[2]
                           and wr[1] < r[2]
                           for r in (ranges[f] for f in layer)):
                    continue
                for f in reads:
                    if f not in seen:
                        seen[f] = step
                        ranges[f] = self.ranges({"f": f})
                        nxt.append(f)
            if not nxt:
                break
            layer = nxt
        return sorted((s, f) for f, s in seen.items() if s > 0)

    def bytewise(self, sfid, dfid):
        """Does a MOVE between these items copy the bytes as they are?"""
        if sfid is None or dfid is None:
            return True
        a, b = self.t.fields[sfid], self.t.fields[dfid]
        if a["type"] != "numeric" and b["type"] != "numeric":
            return True
        return all(a.get(k) == b.get(k) for k in
                   ("type", "size", "scale", "usage", "signed", "digits"))

    def origins(self, root, lo, n, taken=None, depth=3):
        """What some bytes may be a copy of, by the MOVEs and READ ...
        INTOs of the program, nearest first: [(record, from, size, item,
        sure, nth, feed, under)].  under: ((decision, outcome) the copy
        is made under, (record, from, to) it is made into), or None.
        feed: the line of the statement that read,
        called or performed just before the copy was made (None: none in
        its paragraph).  item: the one the whole of it is, when the MOVE
        converts; else None, and the bytes are the same.  taken: the
        decisions a run took before, as (decision, outcome); a MOVE under
        a decision that did not go that way is left out, and sure says
        the run went through every decision the MOVEs are under.  nth:
        the bytes are in the nth element of a table that is filled by a
        MOVE with a subscript chosen at run time (a table loaded from a
        file, record after record): then it is the nth time the source
        was filled that counts, not the last."""
        out, seen = [], {(root, lo, n)}
        layer = [(root, lo, n, True, None, None)]
        for _ in range(depth):
            nxt = []
            for r, a, k, sure, nth, under in layer:
                found = []
                for (dr, d0, d1, sr, s0, size, sfid, dfid, arm,
                     feed) in self.copies:
                    if dr == r and d0 <= a and a + k <= d1:
                        found.append((a - d0, d1 - d0, sr, s0, size, sfid,
                                      dfid, arm, nth, feed))
                for (dr, d0, dsize, stride, many, sr, s0, size, sfid, dfid,
                     arm, feed) in self.spreads:
                    if dr != r or a < d0 or a + k > d0 + stride * many \
                            or nth is not None:
                        continue
                    at = (a - d0) % stride
                    if at + k <= dsize:
                        found.append((at, dsize, sr, s0, size, sfid, dfid,
                                      arm, (a - d0) // stride + 1, feed))
                for (at, dsize, sr, s0, size, sfid, dfid, arm, which,
                     feed) in found:
                    if arm is not None and taken is not None \
                            and arm not in taken:
                        continue
                    now = sure and arm is not None and taken is not None
                    if self.bytewise(sfid, dfid):
                        if at + k > size:
                            continue
                        new, item = (sr, s0 + at, k), None
                    elif at == 0 and k == dsize:
                        new, item = (sr, s0, size), sfid
                    else:
                        continue
                    # (the decision the copy is made under tells when
                    # it was made: of several on the way, the one that
                    # takes from the record)
                    deep = (arm, (r, a, a + k)) if arm is not None else under
                    if (*new, which, feed) not in seen:
                        seen.add((*new, which, feed))
                        nxt.append((*new, now, which, deep))
                        out.append((*new, item, now, which, feed, deep))
            layer = nxt
            if not layer:
                break
        return out

    def equal(self, cond):
        """What a condition asks for when it is true, when it is "item =
        literal" or several of those joined by AND: [(record, from, to,
        bytes)]; None for any other condition."""
        if not isinstance(cond, dict):
            return None
        if "and" in cond:
            out = []
            for c in cond["and"]:
                got = self.equal(c)
                if got is None:
                    return None
                out += got
            return out
        if cond.get("cmp") != "=":
            return None
        for a, b in ((cond.get("l"), cond.get("r")),
                     (cond.get("r"), cond.get("l"))):
            place = self.exact(a)
            if place is None or not isinstance(b, dict) \
                    or not isinstance(b.get("s"), str):
                continue
            if place[3] is not None and place[3]["type"] == "numeric":
                continue
            size = place[2] - place[1]
            data = b["s"].encode("latin-1", "replace")[:size].ljust(size, b" ")
            return [(place[0], place[1], place[2], data)]
        return None

    def needs(self, arm):
        """What has to be where for an arm to be taken, as far as the
        code says it plainly: the arm's own test and the tests around it
        that have to be true, each "item = literal".  None when the arm
        is not the true side of such a test."""
        out, a, first, n = [], arm, True, 0
        while a is not None and n < 4000:
            d, o = a
            got = self.equal(self.cond.get(d)) if o else None
            if first and got is None:
                return None
            out += got or []
            first = False
            a = self.parent.get(d)
            n += 1
        return out

    def recipes(self):
        """Items that are set under a test of what a record says (WHEN
        'LIMIT' MOVE IN-NUM TO P-LIMIT; WHEN 'FLAG' IF IN-TEXT = 'Y' SET
        ...): {record of the item: [(from, to, what the record has to
        say, where in the record the value is taken from or None for a
        fixed value, the line of the statement that read)]}"""
        if self._recipes is None:
            self._recipes = {}
            seen = set()
            for c in self.copies:
                dr, d0, d1, sr, s0, size, sfid, dfid, arm, feed = c
                need = self.needs(arm) if arm is not None else None
                if need:
                    seen.add((arm, dr, d0, d1))
                    self._recipes.setdefault(dr, []).append(
                        (d0, d1, need, (sr, s0, size, sfid, dfid), feed, arm))
            # (an item given a fixed value under a test of what a record
            # says: WHEN 'FLAG' IF IN-TEXT = 'Y' SET FLAG-ON TO TRUE.  The
            # statement that read is the one before the tests: that of
            # the arm, or of an arm around it)
            def feed_of(arm):
                a, n = arm, 0
                while a is not None and n < 4000:
                    if a in self.arm_feed:
                        return self.arm_feed[a]
                    a = self.parent.get(a[0])
                    n += 1
                return None
            feeds = {}
            for arm, wrote in self.own_w.items():
                need = None
                for root, lo, hi in wrote:
                    if (arm, root, lo, hi) in seen:
                        continue
                    if need is None:
                        need = self.needs(arm) or ()
                    if not need:
                        break
                    if arm not in feeds:
                        feeds[arm] = feed_of(arm)
                    self._recipes.setdefault(root, []).append(
                        (lo, hi, need, None, feeds[arm], arm))
        return self._recipes

    def weight(self, arm):
        """How many decisions an arm opens: those under it, and those
        of the paragraphs performed under it, and of those they perform.
        A WHEN that moves one value opens none; an IF that performs the
        next part of the program opens all of that."""
        if self._under is None:
            self._under = {}
            # (only the decisions that are asked for are counted: an arm
            # that leads to none of them opens nothing)
            asked = self.goals
            for d in self.parent:
                if asked is not None and d not in asked:
                    continue
                a = self.parent.get(d)
                n = 0
                while a is not None and n < 4000:
                    self._under[a] = self._under.get(a, 0) + 1
                    a = self.parent.get(a[0])
                    n += 1
            self._in_label = {}
            for d, lab in self.label_of.items():
                if asked is None or d in asked:
                    self._in_label[lab] = self._in_label.get(lab, 0) + 1
            self._at = {lab: i for i, lab in enumerate(self.order)}
        got = self._weight.get(arm)
        if got is None:
            got = self._under.get(arm, 0)
            for rng in self.arm_p.get(arm, ()):
                got += self.range_weight(rng, ())
            got = self._weight[arm] = min(got, 99999)
        return got

    def range_weight(self, rng, busy):
        """The decisions of a performed range, and of what it performs"""
        if rng in self._rweight:
            return self._rweight[rng]
        if rng in busy or len(busy) > 40:
            return 0
        i, j = self._at.get(rng[0]), self._at.get(rng[1])
        labs = [] if i is None else self.order[i:j + 1] \
            if j is not None and j >= i else [rng[0]]
        n = 0
        for lab in labs:
            n += self._in_label.get(lab, 0)
            for r in self.label_p.get(lab, ()):
                n += self.range_weight(r, (*busy, rng))
        n = min(n, 99999)
        if not busy:
            self._rweight[rng] = n
        return n

    def writers(self, d):
        """The arms right under which something a decision tests is
        written: those that copy something into it first (they bring a
        value in), then those that put a literal there."""
        got = self._writers.get(d)
        if got is None:
            got = self._writers[d] = [arm for arm in self.writing(
                r for r in (self.ranges({"f": fid})
                            for fid in self.fields_of.get(d, ())) if r)
                if arm[0] != d]
        return got

    def writing(self, places):
        """The arms right under which something is written into one of
        the places (root, from, to), in the order of writers()"""
        if self._by_root is None:
            self._by_root = {}
            for arm, wrote in self.own_w.items():
                for root, lo, hi in wrote:
                    self._by_root.setdefault(root, []).append((lo, hi, arm))
            self._copied = {(c[0], c[8]) for c in self.copies if c[8]}
        first, then = {}, {}
        for root, lo, hi in places:
            for lo2, hi2, arm in self._by_root.get(root, ()):
                if lo < hi2 and lo2 < hi and arm not in first \
                        and arm not in then:
                    (first if (root, arm) in self._copied
                     else then)[arm] = None
        return [*first, *then]

    def copies_in(self, arm, place):
        """Is something copied into the place right under the arm, not
        a fixed value put there?  (after writing())"""
        return (place[0], arm) in self._copied

    def set_under(self, d):
        """The decisions right under an arm of which something a
        decision tests is written (set_arms())."""
        return {a[0] for a in self.set_arms(d)}

    def set_arms(self, d):
        """The arms right under which something a decision tests is
        written: by a statement there (writers(), those first), or in
        what is performed from there.  Which way the decision of such
        an arm goes says what the decision tests later."""
        got = self._set_under.get(d)
        if got is None:
            got = list(self.writers(d))
            have = set(got)
            ranges = [r for r in (self.ranges({"f": fid})
                                  for fid in self.fields_of.get(d, ())) if r]
            if self._lab_by_root is None:
                # label -> its place; root -> (from, to, label that
                # writes it); label -> the labels that perform it
                self._lab_at = {lab: i for i, lab in enumerate(self.order)}
                self._lab_by_root, self._performers = {}, {}
                for lab, wrote in self.label_w.items():
                    for root, lo, hi in wrote:
                        self._lab_by_root.setdefault(root, []).append(
                            (lo, hi, lab))
                for lab, rngs in self.label_p.items():
                    for frm, thru in rngs:
                        i, j = self._lab_at.get(frm), self._lab_at.get(thru)
                        if i is not None and j is not None:
                            for inner in self.order[i:j + 1]:
                                self._performers.setdefault(
                                    inner, set()).add(lab)
            # the paragraphs that write it, and those that perform them
            labs = set()
            for root, lo, hi in ranges:
                for lo2, hi2, lab in self._lab_by_root.get(root, ()):
                    if lo < hi2 and lo2 < hi:
                        labs.add(lab)
            todo = list(labs)
            while todo:
                for up in self._performers.get(todo.pop(), ()):
                    if up not in labs:
                        labs.add(up)
                        todo.append(up)
            at = sorted(self._lab_at[x] for x in labs if x in self._lab_at)
            for arm, rngs in sorted(self.own_p.items()):
                if arm[0] == d or arm in have:
                    continue
                for frm, thru in rngs:
                    i, j = self._lab_at.get(frm), self._lab_at.get(thru)
                    if i is None or j is None:
                        continue
                    k = bisect.bisect_left(at, i)
                    if k < len(at) and at[k] <= j:
                        got.append(arm)
                        have.add(arm)
                        break
            self._set_under[d] = got
        return got

    def fits(self, d, way, arm):
        """Can what is written right under an arm make a decision go
        that way?  True: a value is brought in there, or a fixed one is
        put there that does; False: only fixed ones that do not; None:
        it is not known (it is worked out, or it is written by what is
        performed from there)."""
        key = d, way, arm
        if key in self._fits:
            return self._fits[key]
        rs = {f: r for f in self.fields_of.get(d, ())
              if (r := self.ranges({"f": f}))}
        got, seen = False, False
        if self.copied_under(arm, list(rs.values())):
            got = True
        else:
            for (root, lo, hi), what in self.fixed.get(arm, ()):
                has = {}
                for f, (r2, l2, h2) in rs.items():
                    if r2 == root and l2 < hi and lo < h2:
                        seen = True
                        has[f] = self.put(f, what, l2 - lo, hi - lo) \
                            if lo <= l2 and h2 <= hi else None
                if has:
                    v = holds(self.cond.get(d), has)
                    if v is way:
                        got = True
                        break
                    if v is None:
                        got = None
            if not seen:
                got = None
        self._fits[key] = got
        return got

    def put(self, fid, what, at, size):
        """What an item holds (its text or its number) after a fixed
        value is put into the `size` bytes it is in at `at`, or None"""
        f = self.t.fields[fid]
        number = f["type"] == "numeric"
        if what == "init":
            return 0 if number else " " * f["size"]
        if not isinstance(what, dict):
            return None
        if what.get("c") == "space":
            return None if number else " " * f["size"]
        if number:
            return self.whole(what) if at == 0 and size == f["size"] else None
        if isinstance(what.get("s"), str):
            return what["s"].ljust(size)[at:at + f["size"]]
        return None

    def set_at(self, d):
        """Where something a decision tests is written, all over the
        program: [(what a MOVE brings or None, the arm it is right
        under or None, its label, the arms it is come to under)]"""
        got = self._set_at.get(d)
        if got is None:
            rs = [r for r in (self.ranges({"f": f})
                              for f in self.fields_of.get(d, ())) if r]
            got = self._set_at[d] = []
            for (root, lo, hi), what, arm, label, n in self.sets:
                if any(root == r and lo < h2 and l2 < hi
                       for r, l2, h2 in rs):
                    at = self._site_above.get((arm, label, n))
                    if at is None:
                        at = self._site_above[arm, label, n] = self.above_(
                            None, (arm, label, n))
                    got.append((what, arm, label, at))
        return got

    def within(self, d, arm):
        """Is a decision somewhere under an arm (in its paragraph)?"""
        a, n = self.parent.get(d), 0
        while a is not None and n < 4000:
            if a == arm:
                return True
            a = self.parent.get(a[0])
            n += 1
        return False

    def brings(self, arm):
        """Is something given a copy of something right under an arm?"""
        if self._copy_at is None:
            self.copied_under(arm, ())
        return arm in self._copy_at

    def copied_under(self, arm, ranges):
        """Is one of the ranges given a copy of something right under
        an arm?"""
        if self._copy_at is None:
            self._copy_at = {}
            for c in [*self.copies, *self.spreads]:
                under = c[8] if len(c) == 10 else c[10]
                if under is not None:
                    hi = c[2] if len(c) == 10 else c[1] + c[3] * c[4]
                    self._copy_at.setdefault(under, []).append(
                        (c[0], c[1], hi))
        for root, lo, hi in self._copy_at.get(arm, ()):
            for r2, lo2, hi2 in ranges:
                if root == r2 and lo < hi2 and lo2 < hi:
                    return True
        return False

    def looked_up(self, d):
        """Does a decision test something that depends on which element
        a SEARCH found?"""
        fids = set(self.fields_of.get(d, ()))
        return bool((fids | {f for _, f in self.feeders(fids)}) & self.indexes)

    def above(self, d):
        """The arms a decision is reached under, innermost first: those
        around it; the other side of every earlier decision of its
        paragraph that has a GO TO under it; beyond its paragraph, those
        around the places it is performed from."""
        got = self._above.get(d)
        if got is None:
            got = self._above[d] = self.above_(d)
        return got

    def above_(self, d, site=None):
        """See above().  The arms around it; then, paragraph by
        paragraph outwards: the other side of every decision before it
        that has a GO TO or the end of the program under it (also in a
        paragraph performed before it), and the arms around the places
        the paragraph is performed or jumped to from.  site: the arm,
        the label and the place of a statement, in place of a decision."""
        out, seen, late = [], set(), []

        def add(arm):
            # (a WHEN is under the other side of every WHEN before it:
            # a long EVALUATE makes a long list)
            if arm not in seen and len(out) < 4000:
                seen.add(arm)
                out.append(arm)

        def climb(arm):
            top = None
            while arm is not None:
                add(arm)
                top = arm[0]
                arm = self.parent.get(top)
            return top
        arm, label, n = site or (self.parent.get(d), self.label_of.get(d), 0)
        top = climb(arm)
        if top is None:
            top = d
        todo = collections.deque([(label, self.seq.get(top, n), top)])
        places = set()
        while todo and len(places) < 400:
            lab, place, top = todo.popleft()
            if lab is None or (lab, place) in places:
                continue
            places.add((lab, place))
            # what leaves the paragraph, or ends the program, before
            # (what is performed and may end the program is in the way of
            # who performs it only: a routine for errors, performed when
            # there is one.  Not to perform it is what is needed, unless
            # this is under the same arm; to come back from it does as
            # well, and comes last of all.)
            by = self.around.get(lab, ())
            some = {n for n, _ in by}
            for n, first, (a, o) in sorted(
                    [(n, 1, x) for n, x in by]
                    + [(n, 0, x) for n, x in self.leaves.get(lab, ())],
                    reverse=True):
                if n < place and a != top and a != d:
                    if not first and n in some:
                        late.append((a, not o))
                    elif not first or (a, o) not in seen:
                        add((a, not o))
            # where the paragraph is come to from
            for arm, from_label, n in self.sites.get(lab, ()):
                t2 = climb(arm)
                todo.append((from_label,
                             self.seq.get(t2, n) if t2 is not None else n, t2))
        for arm in late:
            add(arm)
        return out


def parts_sig(e):
    """Which parts of a decision's condition were looked at and how
    each came out: "1T2F" (as witgen.parts_sig)"""
    return "".join(f"{p['n']}{'T' if p['result'] else 'F'}"
                   for p in e.get("parts", ()))


class Node:
    """A run that is known: its inputs, its decisions in order, what
    it asked of the outside (externals: as witgen's externals_of has
    them) and how many of those came before each decision."""
    __slots__ = ("wit", "trail", "_events", "ext", "externals", "lines",
                 "last", "froms", "fill", "occ", "owner")

    def __init__(self, wit, events, ext=None, externals=None, lines=None,
                 owner=None):
        self.wit = wit
        self._events = events
        self.owner = owner
        ways = {}                       # one pair for all the same
        self.trail = [ways.setdefault(x, x) for x in
                      ((e["id"], e["outcome"]) for e in events)]
        self.last = {}                  # decision -> where it was last taken
        for i, (d, _) in enumerate(self.trail):
            self.last[d] = i
        self.ext = ext or [0] * len(events)
        self.externals = externals or []
        self.lines = lines or []        # line of each external
        # ... and the line its routine was performed from
        self.froms = [x.get("_from") for x in self.externals]
        self.fill = None                # see Direct.filled
        self.occ = None                 # (decision, outcome) -> its times

    @property
    def events(self):
        """The decisions as the run reported them, with what each
        compared.  Kept for the runs that were last worked on only (a
        long run has tens of thousands); read or made again for the
        others, see Direct.events_of."""
        if self._events is None:
            self._events = self.owner.events_of(self)
        elif self.owner is not None:
            self.owner.touch(self)
        return self._events

    def times(self, arm):
        """The places in the run at which a decision went that way"""
        if self.occ is None:
            self.occ = {}
            for i, x in enumerate(self.trail):
                self.occ.setdefault(x, []).append(i)
        return self.occ.get(arm, ())

    def before(self, arm, at):
        """The last time before `at` a decision went that way, or None"""
        got = self.times(arm)
        j = bisect.bisect_left(got, at) if at is not None else len(got)
        return got[j - 1] if j else None


class Src:
    """Where a run's input has the bytes of an item.

    entry: in a record the program is started with (item, size, off).
    res: in what the k-th thing it asked of the outside gave back;
    pieces: (item, offset in it, offset in these bytes, length, size of
    the item).  status: the status of the k-th, a file statement.
    n: how many bytes; f: the item a value is made into bytes for."""
    __slots__ = ("kind", "n", "f", "item", "size", "off", "k", "pieces",
                 "node", "fixed", "tag", "alts", "lag", "place", "parts",
                 "weak")

    def __init__(self, kind, n, f, item=None, size=0, off=0, k=None,
                 pieces=(), node=None, fixed=(), tag=None, alts=(),
                 parts=()):
        # parts: no record sets the item, but records set items inside
        # it: ((offset, length, the item there or None, a byname Src) ...)
        self.parts = tuple(parts)
        self.weak = False           # see Direct.sources_of
        self.kind, self.n, self.f = kind, n, f
        self.item, self.size, self.off = item, size, off
        self.k, self.pieces, self.node = k, tuple(pieces), node
        # res: the times the same bytes were filled before the k-th
        # thing asked ((k, pieces) ...), see Direct.outside(); lag: which
        # of those this one is (0: the last), place: what it is one for
        self.alts, self.lag, self.place = tuple(alts), None, None
        # byname: a record put in front of the k-th thing asked, that
        # says what `fixed` has ((pieces, bytes) ...) and has the value
        # at `pieces`
        self.fixed, self.tag = tuple(fixed), tag

    def key(self):
        return (self.kind, self.item, self.off, self.n, self.k, self.pieces,
                self.tag)

    def __eq__(self, other):
        return isinstance(other, Src) and self.key() == other.key()

    def __hash__(self):
        return hash(self.key())


class Direct:
    def __init__(self, g):
        self.g, self.t = g, g.table
        code = compiled(g.cwd, g.program)
        self.static = Static(code["code"], self.t, code.get("files"),
                             getattr(g, "ends", ()) or ())
        self.static.goals = getattr(g, "goals", None)
        self.places = {}            # name of an item -> where it is
        self.lines = {d["id"]: d.get("line") for d in self.t.decisions}
        self.buf_at = None          # record -> [(offset, size, place in buffer)]
        # records the program is called with that the driver holds: their
        # bytes are inputs as they stand
        self.params = {}
        if g.driver.program != g.program:
            for f in self.t.fields:
                if f["parent"] is None and f.get("storage") == "LINKAGE":
                    d = g.driver.field(f["name"])
                    if d:
                        self.params[f["id"]] = (f["name"], d["size"])
        self.enc = {}
        self.known = {}             # item -> values it was compared with
        for f in self.t.fields:
            for c in f.get("conditions") or []:
                for v in c.get("values") or []:
                    for key in ("value", "from", "to"):
                        if key in v and isinstance(v[key], (str, int, float)):
                            seen = self.known.setdefault(f["name"], [])
                            if str(v[key]) not in seen and len(seen) < KNOWN * 2:
                                seen.append(str(v[key]))
        self.shaped = {}            # length -> values of that length compared anywhere
        self.tried = set()
        self.shown = {}             # inputs (key) -> (outcomes, decisions in order)
        self.long = 0               # ... how many decisions, all together
        self.same = {}              # what they are made of, each once
        self.heap, self.count = [], 0
        self.pending = collections.deque()  # changes made, not yet run
        self.cache = collections.OrderedDict()  # inputs (key) -> node
        self.hot = collections.OrderedDict()    # runs whose events are held
        self.alike = {}         # a decision as reported -> the one kept
        self._bring = {}
        self.like = {}              # decision -> what it is like (blockers)
        self.items = None           # (record, from, size) -> the item there
        self.tries = {}             # outcome -> times the list tried for it
        self.unstuck = 0            # runs that did not end and were looked at
        self.stuck_seen = {}        # (witness, loop tests) -> what ended it
        self.notes = None           # diagnose(): what unstick() did
        # decision -> its probe (-fcobul-probes), as the table has it
        self.probe_of = {x["id"]: x for x in self.t.decisions
                         if x.get("probe") is not None}
        self.probed_seen = set()
        self.stuck_secs = 0.0       # time given to runs that do not end
        self.once_more = False      # such a run is made once more (again_for)
        self.patience = 4           # ... with so many times the time for one
        self.cut = {}               # those let go of for their time alone
        self.unended = []           # sweep()'s runs that do not end and were
        #                             not looked at yet: [(what they take that
        #                             no run that ends does, witness, why, the
        #                             outcome aimed at, their decisions)]
        self.gone_so = set()        # the decisions of those looked at
        self.joined = set()         # runs together() was at
        self.join_tries = {}        # outcome -> runs it was tried from there
        self.portions = 0           # of changes that aim at nothing (vary())
        #                             since one took what is asked for
        self.end_dull = 0           # end_one()s in a row that gave nothing
        self.list_secs = self.end_secs = 0.0   # sweep()'s time, without that
        #                             for these, and that for these
        self.longest = 0            # events of the longest run that ended
        self.hurried = False        # ... as this one was, in a part of it
        self.stuck_one = None       # (the time of one such run, its latest end)
        self.failed = {}            # pursuits that took nothing (turns())
        self.wanted = None          # weigh(): gives what the open outcomes
        self.worth, self.worth_at = {}, None    # are worth; as it was last
        self.strays = {}            # what only runs that do not end take ->
        #                             one of them (stray())
        self.led = set()            # ... those looked at (follow.py's led_out)
        self.unseen = {}            # runs that do not end, and nothing is
        #                             known of what they did: (goal, run)
        self.partial_of = None      # (the last run partial() looked at, it)
        self.far = ()               # the trail of the run unstick() was at
        self.pair_secs = 0.0        # time given to two inputs at once
        self.range_secs = 0.0       # time given to ranges (ranged)
        self.range_seen = {}        # (decision, way) -> times worked out
        self.ranges = {}            # (decision, way) -> boxes of inputs
        self.carry = {}             # loop -> a later end to go on with
        self.carry_dead = {}        # loop -> times it got no further
        self.root_sig = None        # the loop of the run looked at now
        self.stuck_most = 0.0       # until when one that took something new may go on
        self.probe_secs = 0.0       # time given to probes
        self.seconds = 1.0          # the time of the search (run())
        self.probe_bad = set()      # decisions whose probe fails as it is
        self.probe_misses = {}      # (decision, input) -> probes with no hit
        self.probed_all = set()     # (decision, input) given every value
        self.later_left = 0         # runs left for the later end of one run
        self.soon = None            # events a change for a run that does not end gets
        self.stuck_how = {}         # (loop tests, decision) -> the change that ended one
        self.later_runs = 0         # runs made for later ends
        self.laddered = set()       # (run, first decision of a row): done
        self.began = {}             # outcome -> runs its pursuits began from
        self.lags = {}              # (decision, record, from, size) ->
        #                             {which read before it: times shown}
        self.trace = None           # explain(): the steps of a pursuit
        self.aim = None             # the outcome a pursuit is for
        self.effort = 0             # goals a pursuit may still look at
        self.visiting = set()
        self.verbose = False
        self.rounds = set()         # (decision, outcome, which time in the run)
        self.partways = set()       # (decision, how its parts came out)
        self.extra = 0
        self.columns = {}           # table item -> its values
        self.swept = set()          # (target, table) that had every key
        self.nodes = []             # the witnesses, as nodes
        self.went = {}              # (decision, how it last went) -> nodes
        self.expanded = 0
        self.stats = dict(candidates=0, runs=0, kept=0, no_source=0,
                          pursuits=0, steps=0, taken=0, realigned=0)
        g.stats.setdefault("by_direct", 0)

    # ------------------------------------------------------- inputs

    def locate(self, name):
        """(field, root record, offset in the record) of an operand"""
        base, _, subs = name.partition("(")
        f = self.t.field(base.strip())
        if f is None:
            return None
        try:
            subs = [int(x) for x in subs.rstrip(")").split(",")] if subs else []
        except ValueError:
            return None
        chain, x = [], f
        while x is not None:
            chain.append(x)
            x = self.t.fields[x["parent"]] if x["parent"] is not None else None
        chain.reverse()
        off, k = f["offset"], 0
        for a in chain:
            if "occurs" in a:
                if k >= len(subs):
                    return None
                off += (subs[k] - 1) * a["size"]
                k += 1
        return f, chain[0], off

    def source(self, name, node=None, at=None, part=None):
        """The first of sources(), or None"""
        got = self.sources(name, node, at, part)
        return got[0] if got else None

    def sources(self, name, node=None, at=None, part=None):
        """Where the run's input may have the bytes of this item: Srcs,
        the likeliest first.  In a record the program is started with;
        or, in the run `node` before its decision number `at`: in what a
        READ, a CALL or a command gave back, or in the status of a file
        statement.  First what the program's MOVEs say it is a copy of,
        when the run went the way those MOVEs are on; then the item
        itself; then other copies.  part = (offset, length): those bytes
        of it only."""
        loc = self.locate(name)
        if loc is None:
            return []
        f, root, off = loc
        n, skip = f["size"], 0
        if part is not None:
            skip, n = part
            if skip < 0 or n < 1 or skip + n > f["size"]:
                return []
            off += skip
            # the bytes as they are: no item to make a value into
            f = {"id": None, "size": n, "type": "alphanumeric",
                 "name": f"{name}({skip + 1}:{n})"}
        if root["id"] in self.params:
            item, size = self.params[root["id"]]
            return [Src("entry", n, f, item=item, size=size, off=off)]
        out = self.sources_of(f, root, off, n, node, at)
        if not out and part is None and f.get("type") == "group" \
                and node is not None and node.externals:
            # nothing has the item whole.  Its parts may each be had
            # (a key filled with one MOVE a part, each from another
            # place): one Src that gives each part its bytes
            parts = []
            for x in self.t.elementary(f["id"]):
                if self.t.dims(x) or x.get("name") in (None, "FILLER"):
                    continue
                got = self.sources_of(x, root, off + x["offset"] - f["offset"],
                                      x["size"], node, at)
                if got:
                    # a record that sets the part by name first: what the
                    # last read gave is where the part is only when the
                    # run copied it from there, and a part set by name
                    # was not (a harness that reads every input through
                    # one record, and hands each item its value by name)
                    best = next((s for s in got if s.kind == "byname"), got[0])
                    parts.append((x["offset"] - f["offset"], x["size"], x,
                                  best))
            if parts:
                out = [Src("parts", n, f, node=node, parts=parts,
                           k=min((x[3].k for x in parts
                                  if x[3].k is not None), default=None),
                           tag=tuple(x[3].key() for x in parts))]
        return out

    def sources_of(self, f, root, off, n, node, at):
        """sources() of some bytes of a record, f: the item a value is
        made into bytes for"""
        out, weak = [], []

        def add(src):
            if src is None:
                return
            if src.weak:
                if src not in weak:
                    weak.append(src)
            elif src not in out:
                out.append(src)

        def of(r, lo, k, fid, nth=None, feed=None, under=None):
            got = of_(r, lo, k, fid, nth, feed, under)
            if got is None and under is not None:
                # The copy was made, and an arm the run took since is
                # one under which the item is written.  Whether it was
                # written before this decision the code does not say (a
                # loop that looks at what it read last and reads the
                # next at its end): a place to try after the others.
                got = of_(r, lo, k, fid, nth, feed, under, True)
                if got is not None:
                    got.weak = True
            return got

        def of_(r, lo, k, fid, nth=None, feed=None, under=None, anyway=False):
            enc = self.t.fields[fid] if fid is not None else f
            # a copy made under a decision was made when the decision
            # last went that way.  What it took was read before then
            # (WHEN name ... MOVE what was read) or, when the statement
            # that reads comes after the decision, right after it (IF
            # ... PERFORM the-routine-that-reads, MOVE what it read).
            when, since = at, None
            if under is not None and node is not None:
                arm, into = under
                j = node.before(arm, at)
                if j is not None:
                    # ... and it is where the bytes come from only as
                    # long as nothing else has written there since (a
                    # literal moved in when there was no more to read)
                    st, end = self.static, len(node.trail) if at is None \
                        else at
                    for i in range(j + 1, min(end, j + 1 + SCAN)):
                        x = node.trail[i]
                        if x != arm and not anyway \
                                and st.touches(x, (into,), own=True):
                            return None
                    line = self.lines.get(arm[0])
                    if feed is not None and line is not None and feed > line:
                        since = node.ext[j]
                    else:
                        when = j
            if nth is None and r in self.params:
                item, size = self.params[r]
                return Src("entry", k, enc, item=item, size=size, off=lo)
            held = self.held_at(r, lo, k) if nth is None else None
            if held is not None:
                return Src("entry", k, enc, item=self.g.buffer,
                           size=self.g.bufsize, off=held)
            if node is not None and node.externals:
                return self.outside(r, lo, k, enc, node, when, nth, feed,
                                    since)
            return None

        taken = set(node.trail[:at]) if node is not None and at is not None \
            else None
        here = (self.static.rec(root["id"]), off, n)
        origins = self.static.origins(*here, taken)
        for r, lo, k, fid, sure, nth, feed, under in origins:
            if sure:
                add(of(r, lo, k, fid, nth, feed, under))
        add(of(*here, None))
        for r, lo, k, fid, sure, nth, feed, under in origins:
            if not sure:
                add(of(r, lo, k, fid, nth, feed, under))
        if node is not None and node.externals:
            # a record that sets the item; or what the run copied it
            # from (IF ... MOVE one thing ELSE MOVE another, and what
            # was moved is set by name); or, when no record sets all of
            # it, the records that set the items inside it
            places = [(here[0], off, n, f, at)]
            for r, lo, k, fid, sure, nth, feed, under in origins:
                if fid is None and k != n:
                    continue
                enc = self.t.fields[fid] if fid is not None else f
                # (set before it was copied, not before it is tested: a
                # loop that asks for the next record until there is none
                # has set the item anew by then, and copied nothing)
                when = self.copied_at(node, at, nth, feed, under)
                if when is not None:
                    places.append((r, lo, k, enc, when))
                if nth is None:
                    places.append((r, lo, k, enc, at))
            whole = False
            for r, lo, k, enc, when in places[:8]:
                for src in self.by_name(r, lo, k, enc, node, when):
                    whole = True
                    add(src)
            if not whole:
                for r, lo, k, enc, when in places[:8]:
                    if enc is f:
                        add(self.by_parts(r, lo, k, f, node, when))
        if at is not None and any(s.alts for s in out):
            # the reads before the one taken, each a place of its own;
            # first the one that runs have shown to be where this
            # decision has the item from
            place = (node.trail[at][0], root["id"], off, n)
            seen, all_ = self.lags.get(place, {}), []
            for src in out:
                group = [src]
                if src.kind == "res" and src.alts:
                    src.lag, src.place = 0, (*place, len(all_))
                    for i, (k, got) in enumerate(src.alts):
                        s2 = Src("res", src.n, src.f, k=k, pieces=got,
                                 node=node)
                        s2.lag, s2.place = i + 1, src.place
                        group.append(s2)
                    group.sort(key=lambda s: -seen.get(s.lag, 0))
                all_ += [s for s in group if s not in all_]
            out = all_
        return out + [s for s in weak if s not in out]

    def copied_at(self, node, at, nth, feed, under):
        """The decision of a run before which the bytes were that a copy
        took, for what Static.origins() says of the copy: the last one
        that went the way it is made under, or the nth for the nth
        element of a table.  None where that is not known: the copy is
        under no decision, or what is asked just before it is asked
        after that decision."""
        if under is None:
            return None
        line = self.lines.get(under[0][0])
        if feed is not None and line is not None and feed > line:
            return None
        got = node.times(under[0])
        k = bisect.bisect_left(got, at) if at is not None else len(got)
        if nth is not None and nth > k:
            return None
        return got[(k if nth is None else nth) - 1] if k else None

    def pieces_at(self, node, k, r, lo, n):
        """The bytes (record, from, size), or what they are a copy of,
        as pieces of what the k-th thing a run asked can fill"""
        for r2, lo2, n2 in ((r, lo, n), *(
                x[:3] for x in self.static.origins(r, lo, n) if x[3] is None)):
            ks, rows = self.filled(node).get(r2, ((), ()))
            j = bisect.bisect_left(ks, k)
            if j < len(ks) and ks[j] == k:
                got = []
                for po, pn, fid in rows[j][2]:
                    a, b = max(po, lo2), min(po + pn, lo2 + n2)
                    if a < b:
                        got.append((fid, a - po, a - lo2, b - a, pn))
                if got:
                    return got
        return []

    def by_name(self, r, lo, n, f, node, at):
        """An item that a routine sets from a record that names it
        (Static.recipes): a record put in front of what the routine read
        last before the decision, that says the name and has the value.
        Srcs, two at most."""
        out = []
        upto = len(node.externals) if at is None else node.ext[at]
        for d0, d1, need, taken, feed, arm in self.static.recipes().get(r, ()):
            if not (d0 <= lo and lo + n <= d1) or feed is None:
                continue
            value, enc = None, f
            if taken is not None:
                sr, s0, size, sfid, dfid = taken
                if self.static.bytewise(sfid, dfid):
                    if lo - d0 + n > size:
                        continue
                    value = (sr, s0 + lo - d0, n)
                elif lo == d0 and lo + n == d1 and sfid is not None:
                    value, enc = (sr, s0, size), self.t.fields[sfid]
                else:
                    continue
            # what the routine read last before the decision
            k = next((j for j in range(upto - 1, max(upto - 4000, -1), -1)
                      if node.lines[j] == feed
                      or node.froms[j] and node.froms[j][-1] == feed), None)
            if k is None:
                continue
            pieces = self.pieces_at(node, k, *value) if value else []
            fixed = []
            for rr, a, b, data in need:
                got = self.pieces_at(node, k, rr, a, b - a)
                if got:
                    fixed.append((tuple(got), data))
            if not fixed or value and not pieces:
                continue        # the record does not say that: no recipe
            out.append(Src("byname", value[2] if value else n, enc, k=k,
                           pieces=pieces, node=node, fixed=fixed,
                           tag=(feed, arm)))
            if len(out) >= 2:
                break
        return out

    def by_parts(self, r, lo, n, f, node, at):
        """Some bytes that no record sets whole (by_name) but in which
        items are that records set, each its own (the parts of a code;
        the test is on the whole code): one Src that puts in a record
        for each.  None when there are none."""
        spans = []
        for d0, d1, need, taken, feed, arm in self.static.recipes().get(r, ()):
            if lo <= d0 and d1 <= lo + n and (d0, d1) != (lo, lo + n) \
                    and feed is not None and (d0, d1) not in spans:
                spans.append((d0, d1))
        parts = []
        for d0, d1 in sorted(spans, key=lambda s: (s[0] - s[1], s[0])):
            if any(a < d1 - lo and d0 - lo < a + m for a, m, _, _ in parts):
                continue        # (the larger item was taken already)
            pf = {"id": None, "size": d1 - d0, "type": "alphanumeric",
                  "name": f"{f.get('name', '')}({d0 - lo + 1}:{d1 - d0})"}
            got = self.by_name(r, d0, d1 - d0, pf, node, at)
            if got:
                # (a record whose MOVE converts gives the item there a
                # value, not bytes: the item says how the bytes read)
                parts.append((d0 - lo, d1 - d0, None if got[0].f is pf
                              else self.item_at(r, d0, d1 - d0), got[0]))
        if not parts:
            return None
        parts.sort(key=lambda x: x[0])
        return Src("parts", n, f, k=min(x[3].k for x in parts), node=node,
                   parts=parts, tag=tuple(x[3].key() for x in parts))

    def item_at(self, r, lo, n):
        """The plain item that is these bytes of a record, or None"""
        if self.items is None:
            self.items = {}
            for x in self.t.fields:
                if x.get("type") == "group" or self.t.dims(x):
                    continue
                root = x
                while root["parent"] is not None:
                    root = self.t.fields[root["parent"]]
                self.items.setdefault((self.static.rec(root["id"]), x["offset"],
                                       x["size"]), x)
        return self.items.get((r, lo, n))

    def held_at(self, r, lo, k):
        """Where the buffer the program is started with has these bytes
        (witgen's bufmap, found by trying), or None"""
        if self.buf_at is None:
            self.buf_at = {}
            for fid, (boff, bsize) in self.g.bufmap.items():
                x = self.t.fields[fid]
                if self.t.dims(x):
                    continue
                root = x
                while root["parent"] is not None:
                    root = self.t.fields[root["parent"]]
                self.buf_at.setdefault(root["id"], []).append(
                    (x["offset"], min(x["size"], bsize), boff))
        for o, size, boff in self.buf_at.get(r, ()):
            if o <= lo and lo + k <= o + size:
                return boff + lo - o
        return None

    def place_of(self, name):
        """[(record, offset, size, item)] of the plain items under an
        item that something outside can fill"""
        if name not in self.places:
            out = []
            f = self.t.field(name) if name else None
            for x in ([] if f is None else [f] if f["type"] != "group"
                      else self.t.elementary(f["id"])):
                if self.t.dims(x):
                    continue
                root = x
                while root["parent"] is not None:
                    root = self.t.fields[root["parent"]]
                out.append((root["id"], x["offset"], x["size"], x))
            self.places[name] = out
        return self.places[name]

    def outside(self, r, lo, n, enc, node, at, nth=None, feed=None,
                since=None):
        """The bytes (record, from, size) as what the run got from
        outside before its decision `at`: the last time something that
        fills them was asked; with nth, the nth time something filled
        them (the nth record that was read).  feed: the line of the
        statement the bytes were copied after; what was asked there, or
        by a routine performed from there, comes first (a routine that
        reads for whoever performs it fills the same record for all)."""
        upto = len(node.externals) if at is None else node.ext[at]
        for name, st in self.static.status.items():
            if st == (r, lo, lo + n):
                for k in range(upto - 1, -1, -1):
                    x = node.externals[k]
                    if x["_op"] == "file" and x["_name"] == name:
                        return Src("status", n, enc, k=k, node=node)
                return None
        ks, rows = self.filled(node).get(r, ((), ()))
        hi = bisect.bisect_left(ks, upto)

        def pieces(row):
            out = []
            for po, pn, fid in row[2]:
                a, b = max(po, lo), min(po + pn, lo + n)
                if a < b:
                    out.append((fid, a - po, a - lo, b - a, pn))
            return out

        def there(k):
            return feed is not None and (
                node.lines[k] == feed
                or bool(node.froms[k]) and node.froms[k][-1] == feed)
        if nth is not None:
            # the nth time it was filled: with what was asked at `feed`
            # when anything was, else with anything
            for only in ((True, False) if feed is not None else (False,)):
                seen = 0
                for row in rows[:hi]:
                    if not row[1] or only and not there(row[0]):
                        continue
                    got = pieces(row)
                    if got:
                        seen += 1
                        if seen == nth:
                            return Src("res", n, enc, k=row[0], pieces=got,
                                       node=node)
                if seen:
                    return None
            return None
        def before(j):
            """The times the bytes were filled before the j-th row"""
            out = []
            for i in range(j - 1, max(j - 400, -1), -1):
                got = pieces(rows[i])
                if got:
                    out.append((rows[i][0], got))
                    if len(out) >= ALTS:
                        break
            return out
        if since is not None and feed is not None:
            # the first time at `feed` from the since-th thing asked on
            j0 = bisect.bisect_left(ks, since)
            for j, row in enumerate(rows[j0:hi], j0):
                got = pieces(row)
                if got and there(row[0]):
                    return Src("res", n, enc, k=row[0], pieces=got, node=node,
                               alts=before(j))
        # the last time: at `feed` if there was one, else the last at all.
        # And the times before that one (alts): what is read may wait
        # in another record until it is used while more is read ahead
        # (a routine that looks at the next record to see whether it
        # belongs to this one, and keeps it for whoever asks next), so
        # that the last thing read is not what the item was copied from.
        # Which it is the runs tell: Direct.lags.
        times = []
        for j in range(hi - 1, max(hi - 4000, -1), -1):
            got = pieces(rows[j])
            if got:
                times.append((rows[j][0], got))
                if len(times) > ALTS and (feed is None or any(
                        there(k) for k, _ in times)):
                    break
        if not times:
            return None
        first = next((i for i, (k, _) in enumerate(times) if there(k)), 0) \
            if feed is not None else 0
        return Src("res", n, enc, k=times[first][0], pieces=times[first][1],
                   node=node, alts=(times[first + 1:first + 1 + ALTS]
                                    + times[:first][-1:]))

    def filled(self, node):
        """What each thing a run asked of the outside can fill, by
        record: {record: ([k ...], [(k, was something given?, [(offset,
        size, item)])])}, in the order they were asked"""
        if node.fill is None:
            idx = {}
            for k, x in enumerate(node.externals):
                per = {}
                for iname in x.get("arg_fields") or ():
                    for pr, po, pn, pf in self.place_of(iname):
                        per.setdefault(pr, []).append((po, pn, pf["id"]))
                st = str((x.get("result") or {}).get("status", "00"))
                ok = x["_op"] != "file" or st[:1] == "0"
                for pr, layout in per.items():
                    ks, rows = idx.setdefault(pr, ([], []))
                    ks.append(k)
                    rows.append((k, ok, layout))
            node.fill = idx
        return node.fill

    @staticmethod
    def padded(w, externals, k):
        """A copy of a witness that has a result for everything up to
        the k-th thing asked of the outside"""
        w2 = w.clone()
        while len(w2.results) <= k:
            x = externals[len(w2.results)] if len(w2.results) < len(externals) \
                else {}
            w2.results.append({} if not x else {
                "_cmd": x["_cmd"],
                **({"_op": x["_op"]} if x["_op"] != "call" else {}),
                **({"_from": x["_from"]} if x.get("_from") else {})})
        return w2

    def with_result(self, w, node, k, r):
        """A witness in which the k-th thing asked gives r as well"""
        w2 = self.padded(w, node.externals, k)
        old = dict(w2.results[k])
        new = {**old, **r}
        if "value" in r:
            new.pop("hex", None)
        if "fields" in r:
            new["fields"] = {**old.get("fields", {}), **r["fields"]}
        x = node.externals[k] if k < len(node.externals) else {}
        was = str(old.get("status") or (x.get("result") or {})
                  .get("status") or "")
        if x.get("_op") == "file" and str(r.get("status", ""))[:1] == "0" \
                and was[:1] not in ("0", "") and not new.get("fields"):
            # a read that gave nothing now gives a record: an empty one.
            # (With no fields said, the record would be as the read
            # before left it: the same record once more, and a routine
            # that reads until the kind changes would never end.)
            got = self.blank(x)
            if got:
                new["fields"] = got
        if w2.rules and "fields" in r and x.get("_op") == "file":
            # The witness has a rule for this statement (what it gives
            # has, in some bytes, what the program wants then), and the
            # bytes the rule gives are changed here: this record is
            # given as it is, one the program does not want.
            had = old.get("fields", {})
            for rule in w2.rules:
                if rule["file"] != x.get("_name") \
                        or rule.get("stmt") != x["_cmd"].split(" ")[1]:
                    continue
                for name, spec in rule["fields"].items():
                    a, b = (v.get("hex") if isinstance(v, dict) else None
                            for v in (had.get(name), r["fields"].get(name)))
                    if not isinstance(spec, dict) or b is None:
                        continue
                    lo = 2 * int(spec.get("at") or 0)
                    hi = lo + 2 * int(spec["len"]) if spec.get("len") \
                        else len(b)
                    if (a or "00" * (len(b) // 2))[lo:hi] != b[lo:hi]:
                        new["free"] = True
        w2.results[k] = new
        w2.base = (k, old)          # see realign
        if str(new.get("status", ""))[:1] == "0":
            self.no_gap(w2, node, k)
        return w2

    def blank(self, x):
        """An empty record for a file statement of a run: every item it
        can fill, zeros; None when that is too much to say"""
        out, total = {}, 0
        for iname in x.get("arg_fields") or ():
            for _, _, pn, pf in self.place_of(iname):
                total += pn
                out[f"#{pf['id']}"] = {"hex": "00" * pn}
        return out if out and total <= 8192 else None

    def no_gap(self, w2, node, k):
        """A witness that gives the k-th thing asked a record: the same
        statement on the same file must not have said "no more" before
        (a file does not go on after its end, and a program that
        remembers the end would not look at the record).  Every earlier
        end becomes an empty record.  In place."""
        ext = node.externals
        if k >= len(ext) or ext[k].get("_op") != "file":
            return w2
        cmd = ext[k]["_cmd"]
        for j in range(min(k, len(ext))):
            x = ext[j]
            if x["_cmd"] != cmd:
                continue
            r = w2.results[j] if j < len(w2.results) else {}
            st = str(r.get("status") or (x.get("result") or {})
                     .get("status") or "")
            if st[:1] != "1":
                continue
            new = {**r, "_cmd": cmd, "_op": "file", "status": "00"}
            if x.get("_from"):
                new["_from"] = x["_from"]
            if not new.get("fields"):
                got = self.blank(x)
                if got:
                    new["fields"] = got
            while len(w2.results) <= j:
                w2.results.append({})
            w2.results[j] = new
        return w2

    def given(self, w, node, k, fid, size):
        """The bytes a result gives an item, as far as the witness or
        the run says; zeros otherwise"""
        for results in (w.results, [x.get("result", {})
                                    for x in node.externals]):
            if k < len(results):
                v = (results[k].get("fields") or {}).get(f"#{fid}")
                if isinstance(v, dict) and "hex" in v:
                    return bytes.fromhex(v["hex"]).ljust(size, b"\0")[:size]
                if isinstance(v, str) and len(v) == size:
                    return v.encode("latin-1", "replace")
        return b"\0" * size

    def bytes_of(self, w, src):
        """What the input has there now"""
        if src.kind == "entry":
            return bytes(self.record(w, src.item, src.size)
                         [src.off:src.off + src.n])
        if src.kind == "status":
            r = w.results[src.k] if src.k < len(w.results) else {}
            return str(r.get("status") or src.node.externals[src.k]
                       .get("result", {}).get("status") or "00").encode()
        if src.kind in ("byname", "parts"):
            return b"\0" * src.n       # there is no such record yet
        out = bytearray(src.n)
        for fid, fo, do, ln, size in src.pieces:
            out[do:do + ln] = self.given(w, src.node, src.k, fid, size)[fo:fo + ln]
        return bytes(out)

    def encode(self, f, text):
        """The bytes the item holds after MOVE text TO it; None when
        the runtime will not have it."""
        if f.get("id") is None:
            return None
        key = (f["id"], text)
        if key not in self.enc:
            g = self.g
            n = self.t.dims(f)
            ref = f"#{f['id']}" + (f"({','.join(['1'] * n)})" if n else "")
            data = None
            if g.scratch is not None:
                with g.lock:
                    try:
                        g.scratch.set(ref, text, prog=g.program)
                        got = g.scratch.get(ref, raw=True, prog=g.program)
                        data = bytes.fromhex(got[0]["hex"])
                    except (CobulError, KeyError, IndexError, ValueError):
                        data = None
            self.enc[key] = data
        return self.enc[key]

    @staticmethod
    def record(w, item, size):
        v = w.entry.get(item)
        if v is None:
            return bytearray(size)
        if isinstance(v, dict):
            return bytearray(bytes.fromhex(v["hex"]).ljust(size, b"\0")[:size])
        return bytearray(v.encode("latin-1").ljust(size, b" ")[:size])

    def with_bytes(self, w, src, data):
        n = src.n
        data = bytes(data[:n]).ljust(n, b" ")
        if src.kind == "entry":
            rec = self.record(w, src.item, src.size)
            rec[src.off:src.off + n] = data
            w2 = w.clone()
            w2.entry[src.item] = rec.decode("latin-1")
            g = self.g
            if src.item == g.buffer and g.buflen:
                # the program has to be told the buffer is that long: a
                # length that ends before these bytes keeps them from it
                try:
                    told = int(w2.entry.get(g.buflen) or 0)
                except (TypeError, ValueError):
                    told = 0
                if told < src.off + n:
                    w2.entry[g.buflen] = str(g.bufsize)
            return w2
        node, k = src.node, src.k
        if src.kind == "status":
            return self.with_result(w, node, k,
                                    {"status": data.decode("latin-1")})
        if src.kind == "parts":
            # each part where it is had from.  First what is there
            # already, then the records that are put in, the last place
            # first: so the places of the others stay where they are
            w2 = w
            for o, m, item, sub in sorted(src.parts, key=lambda x: (
                    x[3].kind in ("byname", "parts"), -(x[3].k or 0))):
                some = data[o:o + m]
                if item is not None and sub.f is not item \
                        and sub.f.get("id") is not None and not (
                            sub.f["type"] != "numeric" and sub.n == m):
                    # it is had from an item that a MOVE converts: that
                    # one gets the value these bytes read as
                    text = some.decode("latin-1")
                    if item["type"] == "numeric" or sub.f["type"] == "numeric":
                        if not text.isdecimal():
                            continue    # (no number says that)
                        text = str(int(text))
                    some = self.encode(sub.f, text)
                    if some is None:
                        continue
                w2 = self.with_bytes(w2, sub, some)
            return w2
        if src.kind == "byname":
            # one more record, in front of the k-th thing asked
            fields = {}
            # (it says what the last record of the same name said, but
            # the bytes that are changed: a record that changes one part
            # of an item sets all of it, and the other parts keep their
            # value; else they would be zeros)
            last = None
            for j in range(min(k, len(w.results)) - 1, -1, -1):
                if all(self.given(w, node, j, fid, size)[fo:fo + ln]
                       == bytes(some[do:do + ln]).ljust(ln, b" ")
                       for pieces, some in src.fixed
                       for fid, fo, do, ln, size in pieces):
                    last = j
                    break
            if last is not None:
                for fid, fo, do, ln, size in src.pieces:
                    fields.setdefault(fid, bytearray(
                        self.given(w, node, last, fid, size)))

            def put(pieces, some):
                for fid, fo, do, ln, size in pieces:
                    buf = fields.setdefault(fid, bytearray(size))
                    buf[fo:fo + ln] = bytes(some[do:do + ln]).ljust(ln, b" ")
            for pieces, some in src.fixed:
                put(pieces, some)
            put(src.pieces, data)
            x = node.externals[k]
            w2 = self.padded(w, node.externals, k)
            self.no_gap(w2, node, k)
            w2.results.insert(k, {
                "status": "00", "_cmd": x["_cmd"], "_name": x.get("_name"),
                **({"_op": x["_op"]} if x["_op"] != "call" else {}),
                **({"_from": x["_from"]} if x.get("_from") else {}),
                "fields": {f"#{fid}": {"hex": bytes(buf).hex()}
                           for fid, buf in fields.items()}})
            return w2
        w2 = w
        for fid, fo, do, ln, size in src.pieces:
            new = data[do:do + ln]
            cur = self.given(w2, node, k, fid, size) if w.rules \
                or ln != size else None
            if ln != size:
                # part of an item: the rest of it as it is
                new = cur[:fo] + new + cur[fo + ln:]
            w2 = self.g.apply_source(w2, ("res", k, fid), "hex", new.hex(),
                                     node.externals)
            if w.rules and k < len(w2.results) and k < len(node.externals):
                # (bytes a rule of the witness gives are changed: this
                # record is given as it is, see with_result)
                x = node.externals[k]
                for rule in w.rules:
                    spec = rule["fields"].get(f"#{fid}")
                    if rule["file"] != x.get("_name") or not spec \
                            or x.get("_op") != "file" \
                            or rule.get("stmt") != x["_cmd"].split(" ")[1]:
                        continue
                    lo = int(spec.get("at") or 0)
                    hi = lo + int(spec.get("len") or size)
                    if bytes(cur[lo:hi]) != bytes(new[lo:hi]):
                        w2.results[k]["free"] = True
        if w2 is not w:
            was = self.padded(w, node.externals, k).results[k]
            w2.base = (k, dict(was))    # see realign
            self.no_gap(w2, node, k)
        return w2

    # ------------------------------------------------------ changes

    def values(self, op, result, other, f):
        """What to give an item so that `item op other` is no longer
        `result`: [("value", text) | ("raw", bytes)]"""
        want = not result
        n = f["size"]
        if op in CLASSES:
            yes, no = CLASSES[op]
            if op == "NUMERIC" and want:
                return [("value", "0"), ("raw", b"0" * n)]
            return [("raw", (yes if want else no) * n)]
        if other is None:
            return []
        num = as_number(other) if f["type"] == "numeric" else None
        if num is not None:
            unit = 10.0 ** -max(int(f.get("scale") or 0), 0)
            digits = max(int(f.get("scale") or 0), 0)

            def fmt(x):
                return f"{x:.{digits}f}"
            same, more, less = fmt(num), fmt(num + unit), fmt(num - unit)
        else:
            same, more, less = other, step_text(other, 1), step_text(other, -1)
        table = {
            ("=", True): [same], ("=", False): [more, less],
            ("<>", True): [more, less], ("<>", False): [same],
            ("<", True): [less], ("<", False): [same, more],
            (">", True): [more], (">", False): [same, less],
            ("<=", True): [same, less], ("<=", False): [more],
            (">=", True): [same, more], (">=", False): [less],
        }
        return [("value", v) for v in table.get((op, want), []) if v is not None]

    def fills(self, f):
        """Values that say nothing of what an item was compared with:
        the plainest ones of each class."""
        n = f["size"]
        out = [("raw", b"1" * n), ("raw", b"0" * n), ("raw", b" " * n),
               ("raw", b"A" * n)]
        if f["type"] == "numeric":
            out = [("value", "1"), ("value", "0")] + out[:1] + out[3:]
        return out

    @staticmethod
    def operand(part, side):
        """(what it is called here, the item, (offset, length) or None)
        of one side of a part of a condition: an item, or some bytes of
        one (reference modification)"""
        name = part.get(side + "_field")
        if name:
            return name, name, None
        name, at = part.get(side + "_from"), part.get(side + "_at")
        if name and isinstance(at, list) and len(at) == 2:
            return f"{name}({at[0] + 1}:{at[1]})", name, tuple(at)
        return None, None, None

    def learn(self, events):
        """What each item is compared with, anywhere: a value that one
        decision asks of an item is often what another one needs."""
        for e in events:
            for part in e.get("parts", []):
                for side, other in (("left", "right"), ("right", "left")):
                    name, v = self.operand(part, side)[0], part.get(other)
                    if name and isinstance(v, str) \
                            and not self.operand(part, other)[0]:
                        seen = self.known.setdefault(
                            name if ":" in name else name.partition("(")[0],
                            [])
                        if v not in seen and len(seen) < KNOWN * 2:
                            seen.append(v)
                        # ... and what items of that length are compared
                        # with: a date for one item is a date for another
                        if len(v) >= 4 and v.strip(" \0"):
                            alike = self.shaped.setdefault(len(v), [])
                            if v not in alike and len(alike) < KNOWN:
                                alike.append(v)

    def changes(self, node, at, pinned=()):
        """Witnesses like a run's in which its decision number `at` may
        go the other way: (witness, what was done, the item changed, rank).

        A condition of several parts over one item (IF X = ZERO OR X NOT
        NUMERIC) goes the other way only for a value that suits all of
        them.  So each item the decision names is tried with every value
        that any of its parts suggests, either way, with the values it
        is compared with elsewhere, and with the plain fills; which of
        them takes the branch the run tells.  Rank 0: a value the program
        itself compares the item with; 1: one next to such a value; 2: a
        fill.  Items in `pinned` are left as they are.

        A decision that hangs on a statement (AT END, INVALID KEY, ON
        EXCEPTION) has no items: the statement is given each other
        result.  So is a file statement whose status the decision
        tests."""
        w, e = node.wit, node.events[at]
        per = {}                    # item -> (source, [(rank, kind, value)])
        results = []                # (k, result) of things asked of the outside
        k = node.ext[at] - 1
        if not e.get("parts") and 0 <= k < len(node.externals) \
                and "@result" not in pinned \
                and node.lines[k] == e.get("at", {}).get("line"):
            x = node.externals[k]
            # (for a file first the plainest: there was a record, with
            # nothing in it that the program then goes on from)
            results += [(k, r) for r in (
                *([{"status": "00"}] if x["_op"] == "file" else []),
                *self.g.results_to_try(x["_cmd"], x.get("arg_fields") or []))]
        for part in e.get("parts", []):
            op = part["op"]
            for side, other in (("left", "right"), ("right", "left")):
                name, item, some = self.operand(part, side)
                if not name or name in pinned:
                    continue
                if name not in per:
                    srcs, groups = [], set()
                    for s in self.sources(item, node, at, some):
                        groups.add(s.place or len(srcs))
                        if len(groups) > 2:
                            break
                        srcs.append(s)
                    if not srcs:
                        self.stats["no_source"] += 1
                    for src in srcs:
                        if src.kind == "status":
                            x = node.externals[src.k]
                            results += [(src.k, r) for r in
                                        self.g.results_to_try(
                                            x["_cmd"], x.get("arg_fields") or [])
                                        if set(r) == {"status"}]
                    per[name] = (srcs, [])
                srcs, vals = per[name]
                if not srcs:
                    continue
                src = srcs[0]
                rel = op if side == "left" else MIRROR.get(op, op)
                exact = part.get(other)
                # first what flips this part, then what keeps it
                for result in (part["result"], not part["result"]):
                    for kind, v in self.values(rel, result, exact, src.f):
                        rank = 0 if kind == "value" and (
                            v == exact or as_number(v) is not None
                            and as_number(v) == as_number(exact)) else 1
                        if not any(x[1:] == (kind, v) for x in vals):
                            vals.append((rank, kind, v))
        out = []
        for k, r in results:
            what = list(r.get("fields", r).items())[-1]
            out.append((self.with_result(w, node, k, r),
                        f"{node.externals[k]['_cmd'].split('(')[0].strip()} "
                        f"({what[0]} {what[1]!r})", "@result", 0))
        for name, (srcs, vals) in per.items():
            if not srcs:
                continue
            f = srcs[0].f
            base = name.partition("(")[0] if f.get("id") is not None else name
            for v in self.known.get(base, ()):
                if not any(x[1:] == ("value", v) for x in vals):
                    vals.append((0, "value", v))
            for v in self.shaped.get(f["size"], ()):
                if not any(x[1:] == ("raw", v.encode("latin-1", "replace"))
                           for x in vals):
                    vals.append((2, "raw", v.encode("latin-1", "replace")))
            for kind, v in self.fills(f):
                if not any(x[1:] == (kind, v) for x in vals):
                    vals.append((2, kind, v))
            first = {}
            for src in srcs:
                first.setdefault(src.place, src)
            for rank, kind, v in vals:
                for i, src in enumerate(srcs):
                    other = src.place is not None \
                        and first[src.place] is not src
                    if other and rank > 1:
                        continue    # (the fills only where it is likeliest)
                    if kind == "raw":
                        data = v
                    else:
                        data = self.encode(src.f, v)
                        if data is None:
                            data = v.encode("latin-1", "replace")
                    w2 = self.with_bytes(w, src, data)
                    if src.place is not None:
                        # (which read it is from the run will show)
                        w2.made = (src.place[:4], src.lag, at, e["id"],
                                   e["outcome"], parts_sig(e), node)
                    out.append((w2,
                                f"{name} {'=' if kind == 'value' else 'bytes'} "
                                f"{v!r}" + (
                                    " (a record that sets it)"
                                    if src.kind == "byname" else
                                    " (part by part)"
                                    if src.kind == "parts" else
                                    f" (in what was read {src.lag} before)"
                                    if src.lag else
                                    " (where it is copied from)" if i else ""),
                                name, rank + i))
        return out

    # ------------------------------------------------- known runs

    # ............................ results put back where they belong

    def realign(self, w, externals):
        """A witness's results are taken in order: the k-th thing the
        run asks gets the k-th.  A change that makes the run ask one
        thing more early on (one more record of the first file) moves
        everything it asks later one place on, and none of what was
        prepared for later is given.  So: the results put to the calls
        they were recorded for, by the calls the run really made.  None
        when they are there already."""
        old = w.results
        # a call is told by where it is made and, for a routine that
        # reads for whoever performs it, by where that was performed from

        def name(x):
            return (x["_cmd"], tuple(x.get("_from") or ()) or None) \
                if x.get("_cmd") else None

        def same(a, b):
            return a is None or b is None or a[0] == b[0] and (
                a[1] is None or b[1] is None or a[1] == b[1])
        cmds = [name(x) for x in externals]
        base = getattr(w, "base", None)
        if base is not None and (not base[1].get("_cmd") or not any(
                a != "fields" and a[0] != "_" or a == "fields" and v
                for a, v in base[1].items())):
            base = None             # nothing was given there before
        if all(same(name(r), cmds[k]) for k, r in enumerate(old[:len(cmds)])) \
                and (base is None or len(cmds) <= len(old)):
            return None
        out, i = [], 0
        for j, x in enumerate(externals):
            c = cmds[j]
            if i < len(old):
                r = old[i]
                rc = name(r)
                if same(rc, c):
                    out.append(r)
                    i += 1
                    continue
                # a call that is new here, or a recorded one that is
                # gone?  Whichever comes back sooner tells.
                da = next((n for n in range(1, 60) if i + n < len(old)
                           and name(old[i + n]) is not None
                           and same(name(old[i + n]), c)), None)
                db = next((n for n in range(1, 60) if j + n < len(cmds)
                           and same(cmds[j + n], rc)), None)
                if da is not None and (db is None or da < db):
                    i += da
                    out.append(old[i])
                    i += 1
                    continue
            elif base is None:
                break
            if base is not None and j > base[0] \
                    and same(name(base[1]), c):
                # the first new call of the kind that was changed gets
                # what that one was given before: the change put a
                # record in front of it (a record that says "set this
                # item" before the record the routine then goes on to)
                out.append(dict(base[1]))
                base = None
            else:
                out.append({"_cmd": x["_cmd"],
                            **({"_op": x["_op"]} if x["_op"] != "call" else {}),
                            **({"_from": x["_from"]} if x.get("_from") else {})})
        if out == old[:len(out)]:
            return None
        # is any call of this run given something else by that?  (A
        # recorded result that only moves beyond the run's last call,
        # or says what the call was given anyway, makes the same run.)
        for r, x in zip(out, externals):
            got = x.get("result") or {}
            for a, v in r.items():
                if a[0] == "_":
                    continue
                if a == "fields":
                    have = got.get("fields") or {}
                    if any(have.get(n) != val for n, val in v.items()):
                        return out + old[i:]
                elif got.get(a) != v:
                    return out + old[i:]
        return None

    def plays(self, wits, unstick=True, most=None):
        """Whole runs of witnesses (their digests, in order).  Where a
        run's calls are not the ones its results were recorded for, the
        results are put back (realign) and the run is made again; the
        witness then has them that way."""
        g = self.g
        wits = list(wits)
        digests = g.plays(wits, most)
        self.longest = max([self.longest, *(
            dg.get("events") or 0 for dg in digests)])
        for _ in range(2):
            moved = []
            for i, (w, dg) in enumerate(zip(wits, digests)):
                if not dg.get("externals"):
                    continue
                fixed = self.realign(w, dg["externals"])
                if fixed is not None:
                    w.results = fixed
                    moved.append(i)
            if not moved:
                break
            self.stats["realigned"] += len(moved)
            self.stats["runs"] += len(moved)
            for i, dg in zip(moved, g.plays([wits[i] for i in moved], most)):
                digests[i] = dg
        # a run that does not end: given what ends the loop it is in
        # (the witness then has those results)
        for i, (w, dg) in enumerate(zip(wits, digests)):
            # (while a later end is being gone on with, more of the
            # time: that is one piece of work, done in parts)
            share = (CARRY_SHARE if self.carry else STUCK_SHARE) * self.seconds
            if self.once_more:
                # (nothing else is left to do: see again_for())
                share = float("inf")
            if not unstick or dg.get("end"):
                continue
            if self.unstuck >= UNSTICK or time.time() >= g.deadline \
                    or self.stuck_secs >= share:
                self.stray(w, dg.get("trail", ()))
                # (such runs had their share: it has its turn when
                # nothing else is left to do, see longer())
                if self.unstuck < UNSTICK and len(self.cut) < CUT:
                    self.cut.setdefault(w.key(), w.clone())
            else:
                # (runs that do not end get a share of the time, and each
                # of them a little of it: in a large program what is done
                # for them would take all of it)
                t0 = time.time()
                left = t0 + share - self.stuck_secs
                # (one that took something new before its loop may have
                # more: see later())
                # (a run may take a hundredth of a second or whole ones,
                # by the program and by what else the machine does: what
                # is too short for some tries is time spent for nothing)
                few = STUCK_RUNS * g.run_cost
                self.stuck_most = min(g.deadline, left, t0 + max(
                    STUCK_NEW * self.seconds, 8.0, 2 * few))
                one = max(STUCK_ONE * self.seconds, 2.0, few) * (
                    self.patience if self.once_more else 1)
                was, g.deadline = g.deadline, min(g.deadline, t0 + one, left)
                # (its time is for the changes that are tried: the run is
                # first made again as far as it gets, which may take as
                # long as that by itself; see unstick())
                self.stuck_one = (one, min(was, left))
                asked, got, self.hurried = w.clone(), None, False
                asked.goal = getattr(w, "goal", None)
                self.far = dg.get("trail", ())
                try:
                    got = self.unstick(w, dg)
                finally:
                    # (or it left a later end to go on with: the next run
                    # in that loop does so, and there may be none)
                    if got is None and (self.hurried or self.carry
                                        or time.time() >= g.deadline):
                        self.cut.setdefault(asked.key(), asked)
                    g.deadline, self.stuck_one = was, None
                    self.stuck_secs += time.time() - t0
                if got is not None:
                    w.results, digests[i] = got[0].results, got[1]
                    w.rules = list(got[0].rules)
                else:
                    self.stray(asked, self.far)
        return digests

    def stray(self, w, trail):
        """A run that does not end and that nothing here ended: kept, if
        it takes an outcome that no run that ends does (follow.py's
        led_out() asks for its way out)"""
        g, goal = self.g, getattr(w, "goal", None)
        if not trail:
            # (a run tells what it did when it ends.  One that is
            # stopped at its limit told nothing, which is not the same
            # as having done nothing: it is made again as far as it gets
            # when it has its turn, those first that were made for what
            # most waits behind)
            key = w.key()
            if goal not in g.covered and key not in self.unseen:
                # (an outcome that hundreds of runs are made for leaves
                # room for the others: of the one with most, the first
                # is let go of)
                if len(self.unseen) >= UNSEEN:
                    many = collections.Counter(
                        x for x, _ in self.unseen.values())
                    most = max(many.values())
                    del self.unseen[next(
                        k for k, (x, _) in self.unseen.items()
                        if many[x] == most)]
                self.unseen[key] = goal, w.clone()
            return
        new = frozenset(x for x in set(map(tuple, trail))
                        if x not in g.covered and g.is_goal(x[0]))
        if new and new not in self.strays and new not in self.led:
            self.strays[new] = w2 = w.clone()
            w2.goal = goal

    def sight(self, worth):
        """One of the runs of which it is not known what they did before
        they were stopped: looked at as far as it gets, and kept if it
        takes what no run that ends does (stray()).  worth: outcome ->
        what it is worth; first the run made for the best of them.  (Of
        two alike the last made: it is a step further)"""
        g = self.g
        rows = [(k, goal) for k, (goal, _) in self.unseen.items()
                if goal not in g.covered]
        if not rows:
            self.unseen.clear()
            return
        i = max(range(len(rows)),
                key=lambda i: (worth.get(rows[i][1], 0), i))
        goal, w = self.unseen.pop(rows[i][0])
        w.goal = goal
        r = self.partial(w)
        self.stats["sighted"] = self.stats.get("sighted", 0) + 1
        self.stray(w, [(e["id"], e["outcome"]) for e in r.events
                       if e.get("ev") == "decision"
                       and e.get("prog") == g.program])

    def again_for(self, wits):
        """plays(), for runs that did not end and were let go of for
        their time, when nothing else is left to do: what was looked at
        and not ended is forgotten, and they have the time that is
        left, not a share of it."""
        # (also of the runs that were made from them, one loop on)
        for k in [k for k, v in self.stuck_seen.items() if v is None]:
            del self.stuck_seen[k]
        self.once_more = True
        try:
            return self.plays(wits)
        finally:
            self.once_more = False

    def longer(self):
        """Runs that do not end and were let go of for their time alone,
        when nothing else is left to do: each once more, with more of it
        (and again, with more yet, as long as there is time).  Was there
        anything to do?"""
        g = self.g
        cut, self.cut = list(self.cut.values()), {}
        for k, w in enumerate(cut):
            if time.time() >= g.deadline:
                self.cut.update((x.key(), x) for x in cut[k:])
                break
            dg = self.again_for([w])[0]
            self.stats["longer"] = self.stats.get("longer", 0) + 1
            if dg.get("end"):
                self.remember(w, dg)
                if g.shows_new(dg) and g.consider(
                        w, dg, "a run that does not end, given more time",
                        how="direct") is not None:
                    self.stats["kept"] += 1
        self.patience *= 2
        return bool(cut)

    def replayed(self, depth):
        """The run that does not end was made again as far as it gets:
        its time (plays()) is for what is tried from here on.  That is
        the time for one loop: a run that was got out of a loop and
        does not end in the next (depth) has it again, as long as there
        is time for such runs at all.  How many loops a program has one
        after another says nothing about how long each takes to end."""
        if self.stuck_one:
            one, most = self.stuck_one
            end = time.time() + one
            if depth:               # (more, never less: a later end
                #                     may have been given longer)
                end = max(end, self.g.deadline)
            self.g.deadline = min(most, end)

    def unstick(self, w, dg, depth=0, r=None, gain=None, ended=(), floor=0,
                put=False, again=False):
        """A run that does not end goes round a loop that waits for an
        input to say there is no more (an end of file, a code, a status)
        while what it is given says go on: a routine called with nothing
        on the tape for it, a harness that answers "fine" once its input
        is used up.  The loop's test is the decision the run repeats at
        its end, always the same way.  It is made to go the other way at
        the first turn past what the witness gives (a change for that
        decision, as for any other).

        A change that ends the loop and leaves the run in the next one
        (one loop after another) is gone on from in the same way.  A
        loop that was ended so and is gone into again (a loop inside a
        loop) is not ended once more: the decision that leads into it
        is made to go the other way, which is the end of the loop around
        it.  Where no change ends a loop, it may wait for what a file
        that was at its end before would have given: see later().
        (witness, digest) of a run that ends, or None."""
        g, st = self.g, self.static
        trail = [tuple(x) for x in dg.get("trail", ())]
        if r is None and len(trail) < 50:
            # (a copy that reaches the event limit says nothing: the run
            # once more, as far as it gets)
            key0 = ("partial", w.key())
            if key0 in self.stuck_seen:
                return None
            self.stuck_seen[key0] = None
            r = self.partial(w)
            self.replayed(depth)
            trail = [(e["id"], e["outcome"]) for e in r.events
                     if e.get("ev") == "decision" and e.get("prog") == g.program]
        if not depth:
            self.far = trail
        tail = trail[-4000:]
        if len(tail) < 50:
            return None
        count, ways = {}, {}
        for x, o in tail:
            count[x] = count.get(x, 0) + 1
            ways.setdefault(x, set()).add(o)
        guards = sorted((x for x in count if len(ways[x]) == 1
                         and count[x] >= 10),
                        key=lambda x: (x not in st.loops, -count[x]))[:8]
        note = self.notes.append if self.notes is not None else (lambda s: 0)
        note("the run does not end; it repeats at its end: " + ", ".join(
            f"decision {x} (line {self.lines.get(x)}) {next(iter(ways[x]))} "
            f"x{count[x]}{' (a loop test)' if x in st.loops else ''}"
            for x in sorted(count, key=lambda x: -count[x])[:12]))
        if not guards:
            note("no decision there always goes one way: no loop test")
        key = (w.key(), tuple(guards))
        if key in self.stuck_seen and not again:
            note(f"{'  ' * depth}(a run that was looked at before)")
            return self.stuck_seen[key]
        self.stuck_seen[key] = None
        self.stats["later_deep"] = max(self.stats.get("later_deep", 0), depth)
        if not depth:
            self.unstuck += 1
            self.later_left = min(LATER_RUNS, LATER_ALL - self.later_runs)
            self.root_sig = tuple(guards)
            got = self.carried()
            if got is not None:
                self.stats["unstuck"] = self.stats.get("unstuck", 0) + 1
                self.stuck_seen[key] = got
                return got
        if r is None:
            r = self.play(w)
            if not r.events:
                r = self.partial(w)
            self.replayed(depth)
        node = self.as_node(w, r.events, r.externals)
        given = len(w.results)
        if depth < LATER_DEEP and time.time() < g.deadline:
            got = self.ruled(w, node, depth, note)
            if got is not None:
                self.stats["unstuck"] = self.stats.get("unstuck", 0) + 1
                self.stuck_seen[key] = got
                return got
        # The changes tried for this run are runs that end soon after
        # the loop or not at all: they get as many events as the run
        # made up to the loop twice over, and some.  (One that is gone
        # on from is run in full first: see ends().)
        # (the loop begins after the last decision that is not one of
        # those the run repeats)
        n, begin = 0, next((i + 1 for i in range(len(trail) - 1, -1, -1)
                            if count.get(trail[i][0], 0) < 10), 0)
        for i, e in enumerate(r.events):
            if e.get("ev") == "decision" and e.get("prog") == g.program:
                if n == begin:
                    self.soon = min(g.max_events, 2 * i + SOON)
                    break
                n += 1
        else:
            self.soon = g.max_events
        soon = self.soon
        # A loop that asks for nothing cannot be ended by what it is
        # given in it.  When a file was at its end before, the loop's
        # tests get the first part of this run's time and the later end
        # the rest: in a large program the tests alone would take it all.
        quiet = bool(node.ext) and node.ext[-1] == node.ext[
            min(begin, len(node.ext) - 1)]
        until = g.deadline
        if quiet and not depth and any(
                x.get("_op") == "file" and str((x.get("result") or {}).get(
                    "status", ""))[:1] == "1" for x in node.externals):
            now = time.time()
            until = now + 0.4 * max(g.deadline - now, 0.0)
        turns = []                  # (decision, time, it leads into a loop)
        for x in guards:
            o = next(iter(ways[x]))
            times = [i for i, y in enumerate(node.trail) if y == (x, o)]
            if not times:
                continue
            if x in ended:
                # (ended before, and gone into again: what leads into
                # it, the last time, the other way)
                for a, way in st.above(x)[:2]:
                    i = next((i for i in range(len(node.trail) - 1, -1, -1)
                              if node.trail[i] == (a, way)), None)
                    if i is not None:
                        turns.append((a, i, True))
                continue
            if depth:
                # (a record was put last, where the file was at its end:
                # the turn after it too, first.  That record may say
                # what ends the loop.)
                i = next((i for i in times if node.ext[i] == given), None)
                if i is not None:
                    turns.append((x, i, False))
                if put:
                    # (and only that turn: what is past it was tried
                    # for the run the record was put into)
                    continue
            # the first turn past what the witness gives that something
            # read can change (the test before the loop's first read
            # has nothing behind it), else the first
            # (the first in this loop: what every loop asks, a routine
            # that reads for all of them, was asked long before it too,
            # and a run that is ended there is another run)
            here = next((i for i in times if i >= begin), times[-1])
            past, seen = [], set()
            for i in times:
                if node.ext[i] > given and node.ext[i] not in seen:
                    seen.add(node.ext[i])
                    past.append(i)
                    if len(past) == 3:
                        break
            turns.append((x, next((i for i in past if self.has_source(node, i)),
                                  past[0] if past else here), False))
        # (not before the turn the run was changed at last: that would
        # be another run, not this one with an end)
        turns = [t for t in turns if t[1] >= floor]
        for x, at, into in turns:
            if time.time() >= min(g.deadline, until):
                self.hurried = True
                break
            made = self.changes(node, at)[:UNSTICK_TRIES]
            # (what ended a run in this loop before, first and alone)
            was = self.stuck_how.get((tuple(guards), x))
            made.sort(key=lambda c: c[1] != was)
            hows = {id(w2): how for w2, how, _, _ in made}
            cands = [w2 for w2, _, _, _ in made]
            e = node.events[at]
            srcs = []
            for part in e.get("parts", ()):
                name, item, some = self.operand(part, "left")
                if name:
                    srcs += [f"{s.kind} k={s.k}"
                             for s in self.sources(item, node, at, some)]
            srcs = srcs[:4]
            note(f"{'  ' * depth}  loop test {x} (line {self.lines.get(x)}) "
                 f"at {at}, after {node.ext[at]} things asked: {len(cands)} "
                 f"changes; it tests {json.dumps(e.get('parts'))[:200]}; had "
                 f"from {', '.join(srcs) or 'nothing known'}")
            if not cands or depth and self.later_left <= 0:
                continue
            self.stats["runs"] += len(cands)
            if depth:
                self.later_left -= len(cands)
                self.later_runs += len(cands)
            for w2 in cands:
                # (no results after the last that says something: those
                # are what nothing given gives anyway)
                while w2.results and not any(
                        a[0] != "_" for a in w2.results[-1]):
                    w2.results.pop()
            # A change is this run with an end when the run is as it
            # was until it reads what the change gives (not before the
            # last change made for it), and it still takes what this run
            # took up to the loop that no other run does.  A change of
            # something read earlier, that ends the loop by taking the
            # run elsewhere, is another run.
            had = node.wit.results
            need = {y for y in node.trail[:at] if y not in g.covered}

            def read_of(w2):
                """when the run reads what a change gives first"""
                kc = next((i for i, (p, q) in enumerate(zip(w2.results, had))
                           if p != q), min(len(w2.results), len(had)))
                return next((i for i, n in enumerate(node.ext) if n > kc),
                            len(node.trail))

            def ends(w2, dg2, read):
                """is this the run with an end?"""
                same = [tuple(y) for y in dg2.get("trail", ())[:read]] \
                    == node.trail[:read]
                kept = need <= {tuple(y) for y in dg2["cov"]}
                note(f"{'  ' * depth}    a change: ends" + (
                    "" if same else ", and the run differs before it reads "
                    "what was changed") + (
                    "" if kept else ", and does not take what the run took"))
                if same and kept:
                    self.stats["unstuck"] = self.stats.get("unstuck", 0) + 1
                    self.stuck_how[(tuple(guards), x)] = hows.get(id(w2))
                    self.stuck_seen[key] = (w2, dg2)
                return same and kept
            on = []
            # (what ended a run in this loop before is run alone first:
            # the others are mostly runs that do not end, the dearest)
            first = [c for c in cands if hows[id(c)] == was]
            for part in (first, [c for c in cands if hows[id(c)] != was]):
                done = None
                for w2, dg2 in zip(part, g.plays(part, soon)):
                    read = read_of(w2)
                    if read < floor:
                        note(f"{'  ' * depth}    a change: of what was read "
                             f"before the last change")
                    elif not dg2.get("end"):
                        note(f"{'  ' * depth}    a change: does not end")
                        on.append((w2, read))
                    elif done is None and ends(w2, dg2, read):
                        done = w2, dg2
                if done is not None:
                    return done
            # a change with which the run goes on as far, leaves the
            # loop (its test comes out the other way, or it is not gone
            # into) and still does not end: it is in another loop now
            went = 0
            loops = [(y, next(iter(ways[y]))) for y in guards if y in st.loops]
            # (in a row of records put one after another, two of them:
            # each is a run looked at decision by decision)
            for w2, read in on[:2 if put else 6]:
                if depth >= LATER_DEEP or time.time() >= g.deadline \
                        or self.later_left <= 0 or went:
                    break       # (one is gone on from: they are alike)
                self.later_left -= 5
                r2 = self.partial(w2)
                t2 = [(e["id"], e["outcome"]) for e in r2.events
                      if e.get("ev") == "decision" and e.get("prog") == g.program]
                if t2[:read] != node.trail[:read] or not need <= set(t2):
                    continue
                after = set(t2[read:])
                left = [y for y, o in loops if (y, not o) in after]
                if into:
                    if len(t2) <= at or t2[at] == node.trail[at]:
                        continue
                elif loops and not left:
                    continue
                elif not loops:
                    c2 = {}
                    for y, o in t2[-4000:]:
                        c2.setdefault(y, set()).add(o)
                    if all(len(c2.get(y, (0, 1))) == 1 for y in guards):
                        continue    # (all it repeated it repeats still)
                went += 1
                if soon < g.max_events:
                    # (it got few events: does it end, given all?)
                    dg3 = g.plays([w2])[0]
                    if dg3.get("end"):
                        if ends(w2, dg3, read):
                            return w2, dg3
                        continue
                note(f"{'  ' * depth}    with one of them the run goes on "
                     f"and does not end elsewhere")
                got = self.unstick(w2, {"end": False, "trail": t2}, depth + 1,
                                   r2, None, (*ended, *left), read)
                if got is not None:
                    self.stuck_seen[key] = got
                    return got
        got = self.later(w, node, depth, gain, guards, ways)
        if got is not None:
            self.stats["unstuck"] = self.stats.get("unstuck", 0) + 1
            self.stuck_seen[key] = got
        elif time.time() >= g.deadline:
            # (its time was up: that is not "nothing ends it".  The
            # next run that does not end in this loop is looked at as
            # this one was, not let go of as one seen before.)
            self.stuck_seen.pop(key, None)
            self.stuck_seen.pop(("partial", w.key()), None)
        return got

    def rule_of(self, node, before=None):
        """A run that does not end, and near its end compares an item of
        what a file statement gave with an item the program holds, that
        nothing it was given says (the name of the card it wants now),
        and finds them different: a program that reads until it finds
        the record it wants.  The rule for "answers": what that statement
        gives has there what the program holds then.  None when the run
        shows no such comparison.  before: not near its end but before
        this event (follow.py: where a run that goes on found the end
        of its input)."""
        seen, done = 0, set()
        for at in range((len(node.events) if before is None
                         else before) - 1, -1, -1):
            e = node.events[at]
            if e.get("ev") != "decision" or e.get("prog") != self.g.program:
                continue
            seen += 1
            if seen > 3000:
                break
            for part in e.get("parts", ()):
                if (part.get("op"), part.get("result")) not in (
                        ("=", False), ("<>", True)):
                    continue
                # (a comparison is looked at the last time it was made,
                # not every turn of the loop)
                if (e["id"], part.get("n")) in done:
                    continue
                done.add((e["id"], part.get("n")))
                sides = [self.operand(part, side)
                         for side in ("left", "right")]
                if not all(x[0] for x in sides):
                    continue
                for (_, item, some), (_, own, osome) in (sides, sides[::-1]):
                    held = self.locate(own)
                    if osome is not None or held is None                             or self.t.dims(held[0])                             or self.sources(own, node, at):
                        continue    # (the other has to be the program's)
                    for src in self.sources(item, node, at, some):
                        if src.kind != "res" or len(src.pieces) != 1                                 or src.k is None                                 or src.k >= len(node.externals):
                            continue
                        x = node.externals[src.k]
                        fid, fo, do, ln, _ = src.pieces[0]
                        if x.get("_op") != "file" or do or fid is None:
                            continue
                        return {"file": x["_name"],
                                "stmt": x["_cmd"].split(" ")[1],
                                "fields": {f"#{fid}": {
                                    "same": f"#{held[0]['id']}",
                                    "at": fo, "len": ln}}}
        return None

    def ruled(self, w, node, depth, note):
        """unstick(): the run with the rule its end shows (rule_of), when
        it has none yet for that statement.  With the rule every such
        search finds its record, in one run, where a record at a time
        would take a run for each.  (witness, digest) when the run ends
        or gets further and is then given an end; else None."""
        g = self.g
        rule = self.rule_of(node)
        if rule is None or any(
                r["file"] == rule["file"] and r.get("stmt") == rule["stmt"]
                for r in w.rules):
            return None
        w2 = w.clone(w.origin)
        w2.rules = [*w.rules, rule]
        for r in w2.results:
            # (where the witness says the file was at its end, the rule
            # gives a record: the end is what kept the program waiting)
            if r.get("_op") == "file" and r.get("_name") == rule["file"] \
                    and r.get("_cmd", "").split(" ")[1:2] == [rule["stmt"]] \
                    and str(r.get("status", ""))[:1] == "1" \
                    and not r.get("fields"):
                del r["status"]
        self.stats["rules"] = self.stats.get("rules", 0) + 1
        self.stats["runs"] += 1
        dg = self.plays([w2], unstick=False)[0]
        note(f"{'  ' * depth}  a rule: what {rule['file']} gives has what "
             f"the program wants then: the run "
             + ("ends" if dg.get("end") else "does not end"))
        if dg.get("end"):
            return w2, dg
        r2 = self.partial(w2)
        if len(r2.externals) <= len(node.externals):
            return None             # (no further than without)
        t2 = [(e["id"], e["outcome"]) for e in r2.events
              if e.get("ev") == "decision" and e.get("prog") == g.program]
        note(f"{'  ' * depth}  with it the run gets further: "
             f"{len(r2.externals)} things asked ({len(node.externals)})")
        return self.unstick(w2, {"end": False, "trail": t2}, depth + 1, r2)

    def carried(self):
        """A later end that the time was up for, for a run in this loop
        (see judge()): it is gone on with where it was, before anything
        is done for the run at hand.  A file may need a hundred records
        before a run ends, and no one run that does not end has the time
        for that; each gives its time to the same piece of work.  The run
        that ends is then another run than the one at hand, that gets
        through the same loop: what is past the loop is as near for the
        one as for the other."""
        g = self.g
        sig = self.root_sig
        had = self.carry.get(sig)
        if had is None:
            return None
        note = self.notes.append if self.notes is not None else (lambda s: 0)
        c, trail, gain, depth = had
        if self.stuck_most > g.deadline:
            g.deadline = self.stuck_most        # (plays() puts it back)
        self.stats["carried"] = self.stats.get("carried", 0) + 1
        note(f"a later end is gone on with: {depth} records were put before")
        t0 = time.time()
        got = self.unstick(c, {"end": False, "trail": trail}, depth, None,
                           gain, put=True, again=True)
        now = self.carry.get(sig)
        note(f"that took {time.time() - t0:.0f}s: " + (
            "a run ends" if got is not None else "no more to try"
            if now is None else f"{now[3]} records are put now"))
        if got is not None:
            self.carry.pop(sig, None)
        elif now is not None and now[3] <= depth:
            # (no further than before: not for ever)
            n = self.carry_dead[sig] = self.carry_dead.get(sig, 0) + 1
            if n >= CARRY_STRIKES:
                self.carry.pop(sig, None)
        return got

    def has_source(self, node, at):
        """Is anything a run's decision tests had from what the run was
        given (so that a change for it can be made)?"""
        for part in node.events[at].get("parts", ()):
            for side in ("left", "right"):
                name, item, some = self.operand(part, side)
                if name and self.sources(item, node, at, some):
                    return True
        return False

    def partial(self, w):
        """A run that does not end, as far as it gets.  It is looked at
        where it asks for something; when the loop it is in asks for
        nothing, what it did there is not seen that way, and it is
        looked at decision by decision."""
        key = w.key()
        if self.partial_of is None or self.partial_of[0] != key:
            self.partial_of = None
            self.partial_of = key, self.partly(w)
        return self.partial_of[1]

    def partly(self, w):
        """(partial(): the run made)"""
        g = self.g
        most = min(g.max_events, PARTIAL)
        r = g.play_partial(w, most)
        if r.end is None and r.error is None and len(r.events) < most // 2:
            # (it went on for as long again without asking: some of
            # that decision by decision; more when it shows no loop yet)
            for more in (PARTIAL_FINE // 4, PARTIAL_FINE):
                r2 = g.play_partial(w, min(g.max_events, len(r.events) + more),
                                    fine=True)
                if len(r2.events) <= len(r.events):
                    break
                count, ways = {}, {}
                for e in r2.events[-more:]:
                    if e.get("ev") == "decision" and e.get("prog") == g.program:
                        count[e["id"]] = count.get(e["id"], 0) + 1
                        ways.setdefault(e["id"], set()).add(e["outcome"])
                if any(n >= 20 and len(ways[x]) == 1
                       for x, n in count.items()):
                    return r2
            else:
                return r2
        return r

    def later(self, w, node, depth, gain, guards, ways):
        """A run that goes round a loop and is asked for nothing there:
        a file it takes its orders from (a deck of cards, a list of
        answers) was at its end before, the program goes on with what is
        usual, and what the loop waits for only that file can give.  The
        end of the tape is the end of the file, so every run that gets
        that far has it so.

        The file is given its end later: a record in place of the end,
        such that the run still gets as far (it comes to the loop, and
        takes what it took before it that no other run does); then the
        next, until a record is read in the loop and a run ends.  A
        record with which the run goes elsewhere is changed as for any
        outcome a run does not come to (the decision that keeps it from
        there, the other way).  (witness, digest) of a run that ends
        having got as far, or None."""
        g = self.g
        note = self.notes.append if self.notes is not None else (lambda s: 0)
        if gain is None:
            # What tells that a run still gets as far: it comes to the
            # loop (its test, or what it repeats), and it takes one of
            # the last things this run took before the loop that no
            # other run takes.  (Not all it took: what it took because
            # the file was at its end, it takes no more.)
            count = {}
            for x, _ in node.trail[-4000:]:
                count[x] = count.get(x, 0) + 1
            start = next((i + 1 for i in range(len(node.trail) - 1, -1, -1)
                          if count.get(node.trail[i][0], 0) < 10), 0)
            seen = set()
            new = [x for x in node.trail[:start] if x not in g.covered
                   and not (x in seen or seen.add(x))][-3:]
            loop = [(y, next(iter(ways[y]))) for y in guards
                    if y in self.static.loops] \
                or [(y, next(iter(ways[y]))) for y in guards[:2]]
            gain = (loop, new)
            if not new and not depth:
                # (a run with an end, to go on from: worth less)
                self.later_left = min(self.later_left, LATER_FEW)
            elif new and not depth and self.stuck_most > g.deadline:
                g.deadline = self.stuck_most    # (plays() puts it back)
        if not gain[0] or depth >= LATER_DEEP or self.later_left <= 0:
            note(f"{'  ' * depth}no later end is tried: "
                 + ("the loop is not known" if not gain[0]
                    else "enough was tried"))
            return None
        # the first time each file said it was at its end, the last first
        ends = {}
        for k, x in enumerate(node.externals):
            if x.get("_op") == "file" and str((x.get("result") or {}).get(
                    "status", ""))[:1] == "1":
                ends.setdefault(x["_cmd"].split(" ")[0].partition(":")[2], k)
        if not ends:
            note(f"{'  ' * depth}no file of the run was at its end")
        for k in sorted(ends.values(), reverse=True)[:2]:
            x = node.externals[k]
            # an empty record, the record the file gave last before,
            # and records with what the program compares their items with
            last = next((y["result"] for y in reversed(node.externals[:k])
                         if y.get("_cmd") == x["_cmd"]
                         and (y.get("result") or {}).get("fields")
                         and str(y["result"].get("status", "00"))[:1] == "0"),
                        None)
            rs = [{"status": "00"}] + (
                [{"status": "00", "fields": dict(last["fields"])}]
                if last else []) + [
                r for r in g.results_to_try(x["_cmd"], x.get("arg_fields") or [])
                if str(r.get("status")) == "00" and r.get("fields")]
            note(f"{'  ' * depth}no change ends it; thing asked {k} "
                 f"({x['_cmd'].strip()}) said the file was at its end: "
                 f"{len(rs[:LATER_TRIES])} records in its place")
            # (from the witness as its run gave it: a result for each
            # thing asked, in order)
            got = self.judge([self.with_result(node.wit, node, k, r)
                              for r in rs[:LATER_TRIES]], gain, depth, 2, k)
            if got is not None:
                return got
        return None

    def judge(self, cands, gain, depth, nest, k):
        """later(): the runs of witnesses with a record where a file was
        at its end.  One that ends having got as far is the answer; one
        that gets as far and still does not end is given a later end in
        turn; one that goes elsewhere is changed, `nest` times at
        most."""
        g = self.g
        note = self.notes.append if self.notes is not None else (lambda s: 0)
        if not cands or self.later_left <= 0 or time.time() >= g.deadline:
            return None
        self.later_left -= len(cands)
        self.later_runs += len(cands)
        self.stats["runs"] += len(cands)
        loop, new = gain

        def on(took):
            """does a run that took these get as far?"""
            return any(d == y for d, _ in took for y, _ in loop) and (
                not new or any(y in took for y in new))
        ended, stuck = [], []
        soon = self.soon

        def trail_of(r):
            return [(e["id"], e["outcome"]) for e in r.events
                    if e.get("ev") == "decision" and e.get("prog") == g.program]

        def goes_round(trail):
            """is the end of what was seen of a run a loop?"""
            count, ways = {}, {}
            for x, o in trail[-600:]:
                count[x] = count.get(x, 0) + 1
                ways.setdefault(x, set()).add(o)
            return any(n >= 20 and len(ways[x]) == 1
                       for x, n in count.items())

        def go_on(c, r, trail):
            """a run that gets as far and does not end: the next later end
            (the first such is gone on from, and no other: they are
            alike, and each would be gone on from in turn)"""
            sig = self.root_sig
            keep = self.carry_dead.get(sig, 0) < CARRY_STRIKES
            if keep:
                self.carry[sig] = (c, trail, gain, depth + 1)
            got = self.unstick(c, {"end": False, "trail": trail}, depth + 1,
                               r, gain, put=True)
            if keep and (got is not None or (
                    time.time() < g.deadline and self.later_left > 0
                    and depth + 1 < LATER_DEEP
                    and (self.carry.get(sig) or (None,))[0] is c)):
                # (a run ends; or nothing more is to be tried from here,
                # and not for want of time: nothing to go on with)
                self.carry.pop(sig, None)
            return got
        if len(cands) <= 2:
            # A record or two in place of an end: each is looked at once,
            # as far as it gets (that says whether it ends, and where it
            # is when it does not), instead of run whole, looked at, and
            # run whole again: in a large program each of those is slow.
            for c in cands:
                if time.time() >= g.deadline:
                    break
                self.later_left -= 5
                r = self.partial(c)
                fixed = self.realign(c, r.externals) if r.externals else None
                if fixed is not None:
                    c.results = fixed
                    r = self.partial(c)
                trail = trail_of(r)
                if r.end is not None:
                    dg = g.digest(r, closed=set())
                    ended.append((on({tuple(x) for x in dg["cov"]}), c, dg))
                    continue
                stuck.append(c)
                if not on(set(trail)):
                    continue
                if not goes_round(trail):
                    # (it was not seen to its end, nor going round: whole)
                    dg = self.plays([c], unstick=False)[0]
                    if dg.get("end"):
                        ended.append((on({tuple(x) for x in dg["cov"]}),
                                      c, dg))
                        continue
                note(f"{'  ' * depth}  a record with which the run gets as "
                     f"far and does not end: {len(r.externals)} things "
                     f"asked, {len(trail)} decisions")
                best = next((x for x in ended if x[0]), None)
                if best is not None:
                    return best[1], best[2]
                return go_on(c, r, trail)
            note(f"{'  ' * depth}  {len(ended)} end ("
                 f"{sum(1 for n, _, _ in ended if n)} of them having got as "
                 f"far), {len(stuck)} do not end")
            best = next((x for x in ended if x[0]), None)
            if best is not None:
                return best[1], best[2]
        else:
            for c, dg in zip(cands, self.plays(cands, unstick=False,
                                               most=soon)):
                if dg.get("end"):
                    ended.append((on({tuple(x) for x in dg["cov"]}), c, dg))
                else:
                    stuck.append(c)
            note(f"{'  ' * depth}  {len(ended)} end ("
                 f"{sum(1 for n, _, _ in ended if n)} of them having got as "
                 f"far), {len(stuck)} do not end")
            best = next((x for x in ended if x[0]), None)
            if best is not None:
                return best[1], best[2]
            for c in stuck[:3]:
                if time.time() >= g.deadline:
                    break
                self.later_left -= 5
                r = self.partial(c)
                trail = trail_of(r)
                if not on(set(trail)):
                    continue
                if soon and soon < g.max_events and not goes_round(trail):
                    # (it got few events: does it end, given all?)
                    dg = self.plays([c], unstick=False)[0]
                    if dg.get("end"):
                        if on({tuple(x) for x in dg["cov"]}):
                            return c, dg
                        continue
                return go_on(c, r, trail)
        if nest:
            for _, c, dg in ended[:2]:
                node = self.played(c)
                if node is None:
                    continue
                # (towards the last new thing the run took, when this
                # one takes none of them; else towards the loop)
                has = set(node.trail)
                target = new[-1] if new and not any(y in has for y in new) \
                    else loop[0]
                b = self.block(node.trail, target, node.last)
                if not b:
                    continue
                more = []
                for w2, _, _, _ in self.changes(node, b[1])[:LATER_TRIES]:
                    # (this run ended before it asked for all that the
                    # witness has; what comes after the record is still
                    # there for the run that goes on)
                    if w2.results[:k + 1] != node.wit.results[:k + 1]:
                        w2.results = w2.results[:k + 1] + [
                            dict(x) for x in c.results[k + 1:]]
                    # (and the read after the record gets no record of
                    # its own: the file's end is there now)
                    w2.base = None
                    more.append(w2)
                got = self.judge(more, gain, depth, nest - 1, k)
                if got is not None:
                    return got
        return None

    def play(self, w):
        """One whole run, with all its events; results put back where
        they belong as in plays()"""
        g = self.g
        _, r = g.play(w, closed=set())
        for _ in range(2):
            fixed = self.realign(w, r.externals) if r.externals else None
            if fixed is None:
                break
            w.results = fixed
            self.stats["realigned"] += 1
            _, r = g.play(w, closed=set())
        return r

    def shared(self, e):
        """A decision as a run reported it, the same one for all that are
        alike: most are, in a loop and from run to run, and a long run has
        a hundred thousand (they are only read)."""
        e.pop("seq", None)
        key = marshal.dumps(e, 2)
        got = self.alike.get(key)
        if got is None:
            if len(self.alike) >= ALIKE:
                self.alike.clear()
            got = self.alike[key] = e
        return got

    def as_node(self, w, events, externals=None):
        """A run as a node, from all its events"""
        g, shared = self.g, self.shared
        decisions, ext, lines = [], [], []
        for e in events:
            if e.get("ev") == "external" and g.is_outbound(e):
                lines.append(e.get("at", {}).get("line"))
            elif e.get("ev") == "decision" and e.get("prog") == g.program:
                decisions.append(shared(e))
                ext.append(len(lines))
        if externals is None:
            externals = g.externals_of(w, events)
        if w.id is None:
            # (a witness that is kept has its results as its run gave
            # them, one for each thing asked, in order: witgen's
            # consider().  A run that is only gone on from gets the
            # same: what was prepared for a call that was not made, or
            # stands at another call's place, would be taken for what
            # this call was given)
            had = w
            w = had.clone()
            w.parents = list(had.parents)
            w.results = [{**x["result"], "_cmd": x["_cmd"],
                          "_name": x["_name"],
                          **({"_op": x["_op"]} if x["_op"] != "call" else {}),
                          **({"_from": x["_from"]} if x.get("_from") else {})}
                         for x in externals]
        self.learn(decisions)
        node = Node(w, decisions, ext, externals, lines, owner=self)
        self.touch(node)
        return node

    def touch(self, node):
        """A run whose events are wanted now; those of the runs not
        wanted for longest are let go."""
        self.hot[id(node)] = node
        self.hot.move_to_end(id(node))
        while len(self.hot) > HOT:
            _, old = self.hot.popitem(last=False)
            old._events = None

    def events_of(self, node):
        """The decisions of a run again: from its trace when it is a
        witness, else by making the run once more"""
        g, w = self.g, node.wit
        events = None
        if w.id is not None:
            try:
                events = g.trace_of(w)
            except OSError:
                events = None
        if events is None:
            events = self.play(w).events
        out = [self.shared(e) for e in events if e.get("ev") == "decision"
               and e.get("prog") == g.program]
        if len(out) != len(node.trail):
            out = out[:len(node.trail)] + [
                {"id": d, "outcome": o, "at": {}, "parts": []}
                for d, o in node.trail[len(out):]]
        node._events = out
        self.touch(node)
        return out

    def node_of(self, w):
        """A witness as a node: its decisions from its trace."""
        g = self.g
        try:
            events = g.trace_of(w)
        except OSError:
            events = []
        return self.as_node(w, events)

    def played(self, w):
        """Any inputs as a node: run once more, to see what is compared."""
        key = w.key()
        got = self.cache.get(key)
        if got is not None:
            self.cache.move_to_end(key)
            return got
        r = self.play(w)
        if r.end is None:
            return None
        node = self.as_node(w, r.events, r.externals)
        # (a pursuit comes to the same runs again and again)
        self.cache[key] = self.cache[w.key()] = node
        while len(self.cache) > CACHED:
            self.cache.popitem(last=False)
        return node

    def expand(self, node):
        """Every decision of this run goes on the list: what could be
        changed for it is worked out when its turn comes (most of them
        never get one in a large program, and working it all out at
        once was most of the time)."""
        g, w = self.g, node.wit
        seen = {}
        wid = w.id if w.id is not None else -1
        why = "w%04d" % wid if wid >= 0 else "a run"
        # (of the runs that come to a decision the shorter ones are the
        # cheaper to change: a long run is made again for every value)
        cost = len(node.trail) // 512
        full = len(self.heap) > LISTED
        for i, (d, o) in enumerate(node.trail):
            k = seen.get(d, 0)
            seen[d] = k + 1
            if k >= OCCURRENCES:
                continue
            target = (d, not o)
            took = target in g.covered
            if took and full:
                continue        # the list is long enough without those
            self.count += 1
            # (first what was tried least: an outcome that a hundred
            # runs come near and none takes is not tried from each of
            # them before the next outcome is tried once.  Of those,
            # first what opens most of the program: a WHEN that sets one
            # item waits for an IF that performs the next part)
            wt = self.weigh(target)
            # (what is not asked for and leads to nothing that is waits
            # until what does has had its turns)
            late = 0 if wt or g.is_goal(d) else LATER
            heapq.heappush(self.heap, (
                1 if took else 0,
                0 if took else late + self.tries.get(target, 0) // self.span(wt),
                -wt, cost, -wid, self.count, target, (node, i), why))

    def flips(self, node, j):
        """What gives a run's decision number j the input that makes it
        go the other way, as far as its parts tell: [(Src, bytes)].  Each
        part that came out as the decision did is given the first value
        that turns it (all of an AND that holds need not be turned, but
        may be).  None where a part has no input, or two have the same."""
        out, names, o = [], set(), node.trail[j][1]
        for part in node.events[j].get("parts", ()):
            if part.get("result") != o:
                continue
            for side, other in (("left", "right"), ("right", "left")):
                name, item, some = self.operand(part, side)
                if not name:
                    continue
                if name in names:
                    return None
                srcs = self.sources(item, node, j, some)
                src = next((x for x in srcs if x.kind == "byname"),
                           srcs[0] if srcs else None)
                if src is None or src.kind == "status":
                    continue
                op = part["op"]
                vals = self.values(op if side == "left" else
                                   MIRROR.get(op, op), part["result"],
                                   part.get(other), src.f)
                if not vals:
                    continue
                kind, v = vals[0]
                data = v if kind == "raw" else self.encode(src.f, v)
                if data is None:
                    data = v.encode("latin-1", "replace")
                names.add(name)
                out.append((src, data))
                break
            else:
                return None
        return out or None

    def together(self, node):
        """A run with many decisions that no run has had the other way,
        each on something of its own (the fields of a record, checked one
        after the other): a run for each of them is hundreds, and each
        shows one thing.  So, once for a run: one run with the input that
        each of them asks for, JOIN at a time.  Where one of them sends
        the run another way those after it are not come to: parted().
        [(witness, what was done, the first outcome it is for)]"""
        g, key = self.g, node.wit.key()
        if key in self.joined:
            return []
        self.joined.add(key)
        rows, seen, used = [], set(), set()
        for j, (d, o) in enumerate(node.trail):
            target = (d, not o)
            if target in seen or target in g.covered:
                continue
            seen.add(target)
            if self.join_tries.get(target, 0) >= JOIN_TRIES or not (
                    g.is_goal(d) or self.weigh(target) > 1):
                continue
            got = self.flips(node, j)
            if got is None:
                continue
            keys = {(x.kind, x.item, x.k, x.off, x.pieces, x.fixed)
                    for x, _ in got}
            if keys & used:
                continue
            used |= keys
            rows.append((target, got))
        if len(rows) < JOIN_MIN:
            return []
        for target, _ in rows:
            self.join_tries[target] = self.join_tries.get(target, 0) + 1
        return [self.joint(node, rows[a:a + JOIN])
                for a in range(0, len(rows), JOIN)]

    def joint(self, node, rows):
        """(together(): the run with what these outcomes ask for)"""
        w2 = node.wit
        # (first what is changed in place, then the records that are put
        # in, the last place first: the places of the others stay)
        for src, data in sorted(
                (x for _, got in rows for x in got), key=lambda x: (
                    x[0].kind in ("byname", "parts"), -(x[0].k or 0))):
            w2 = self.with_bytes(w2, src, data)
        if w2 is node.wit:
            w2 = w2.clone()
        w2.base = None
        w2.group = node, rows
        return w2, f"the input {len(rows)} of its decisions ask for", rows[0][0]

    def parted(self, w2):
        """A run of together() was made.  Those of its outcomes that are
        still to be had: in one run once more if it had some of them (the
        last it had sent it another way), else half of them in each."""
        node, rows = w2.group
        left = [x for x in rows if x[0] not in self.g.covered]
        if len(left) < JOIN_MIN:
            return []
        if len(rows) - len(left) >= JOIN_MIN:
            return [self.joint(node, left)]
        half = len(left) // 2
        return [self.joint(node, x) for x in (left[:half], left[half:])
                if len(x) > 1]

    def ladder(self, node, i):
        """A row of tests of one thing that was read against one value
        after the other (EVALUATE what-was-read WHEN this WHEN that ...,
        a hundred of them, in a routine that reads record after record):
        each WHEN is taken by a record that says its value, and one run
        can have a record for each.  So, once for a run and a row: the
        record that was read, again and again in front of itself, each
        time with the value of another WHEN nobody has taken.  [(witness,
        what was done)]; empty when the decision is not in such a row."""
        g, trail = self.g, node.trail

        def test(j):
            """(what is tested, the value) of a decision that is one
            comparison of something with a literal for equality and came
            out false"""
            if not 0 <= j < len(trail) or trail[j][1]:
                return None
            parts = node.events[j].get("parts", ())
            if len(parts) != 1 or parts[0].get("op") != "=":
                return None
            name, item, some = self.operand(parts[0], "left")
            v = parts[0].get("right")
            if not name or not isinstance(v, str) \
                    or self.operand(parts[0], "right")[0]:
                return None
            return name, item, some, v
        here = test(i)
        if here is None:
            return []
        lo = hi = i
        while (test(lo - 1) or (None,))[0] == here[0]:
            lo -= 1
        while (test(hi + 1) or (None,))[0] == here[0]:
            hi += 1
        if (node.wit.key(), trail[lo][0]) in self.laddered:
            return []
        todo, seen = [], set()
        for j in range(lo, hi + 1):
            d = trail[j][0]
            if (d, True) not in g.covered and d not in seen:
                seen.add(d)
                todo.append(test(j)[3])
        if len(todo) < LADDER_MIN:
            return []
        self.laddered.add((node.wit.key(), trail[lo][0]))
        src = next((s for s in self.sources(here[1], node, lo, here[2])
                    if s.kind == "res"), None)
        if src is None:
            return []
        out = []
        for a in range(0, len(todo), LADDER):
            w2 = node.wit
            for v in todo[a:a + LADDER]:
                data = self.encode(src.f, v)
                if data is None:
                    data = v.encode("latin-1", "replace")
                # the record once more, in front of itself, with that value
                w2 = self.padded(w2, node.externals, src.k)
                w2.results.insert(src.k, json.loads(json.dumps(
                    w2.results[src.k])))
                w2 = self.with_bytes(w2, src, data)
                w2.base = None
            out.append((w2, f"{len(todo[a:a + LADDER])} records, one for "
                            f"each of as many values of {here[0]}"))
        return out

    def weigh(self, target):
        """What an outcome opens: the decisions under it (Static.weight),
        or, where a search at work beside this one says so (`wanted`:
        follow.py's), what waits for it in any other way: a WHEN that
        sets the flag a loop ends by opens nothing, and all that comes
        after the loop waits for it."""
        if self.wanted is not None and self.worth_at != len(self.g.covered):
            self.worth_at = len(self.g.covered)
            self.worth = self.wanted()
        n = self.worth.get(target, 0)
        return max(self.static.weight(target), n if n > 1 else 0)

    @staticmethod
    def span(weight):
        """How many times an outcome is tried in one turn of the list:
        once for one that opens nothing more, a dozen times for one that
        thousands of others wait behind.  (It is tried from another run
        each time, and the run it can be had from may be the tenth.)"""
        return 1 + int(math.log2(1 + max(weight, 0)))

    def vary(self, node):
        """Each thing a witness asked of the outside with each other
        result, and more rounds of what it asked again and again: more
        records of a file (witgen's results_to_try and more_rounds, with
        its count of how often each was tried).  On the list as one
        thing; the changes are made when its turn comes (varied())."""
        if node.wit.id is None or not node.externals:
            return
        self.count += 1
        # (first in line: what the outside gives is the program's input,
        # and no file, one record and many is where tests begin.  It is
        # as much as an arm that opens the whole program.)
        heapq.heappush(self.heap, (0, 0, -FIRST, len(node.trail) // 512,
                                   -node.wit.id, self.count, None,
                                   (node, None), "w%04d" % node.wit.id))

    def varied(self, node):
        """See vary(): [(witness, what was done)]"""
        g, w = self.g, node.wit
        cands = []
        for k, x in enumerate(node.externals):
            # (a routine that reads for whoever performs it is a call
            # of its own for each place it is performed from)
            call = (x["_cmd"].split(" ")[0], tuple(x.get("_from") or ()))
            for r in g.results_to_try(x["_cmd"], x.get("arg_fields") or []):
                key = (call, json.dumps(r, sort_keys=True))
                if g.varied.get(key, 0) >= VARIED:
                    continue
                g.varied[key] = g.varied.get(key, 0) + 1
                what = list(r.get("fields", r).items())[-1]
                cands.append((self.with_result(w, node, k, r),
                              f"w{w.id:04d} with "
                              f"{x['_cmd'].split('(')[0].strip()} "
                              f"({what[0]} {what[1]!r})"))
        return cands + g.more_rounds(w)

    def absorb(self, until=None):
        """The witnesses found since are looked at, until a time (one at
        least; the others the next time).  Is there none left?"""
        g, first = self.g, True
        while self.expanded < len(g.witnesses):
            if until is not None and not first and time.time() >= until:
                return False
            first = False
            node = self.node_of(g.witnesses[self.expanded])
            self.rounds |= self.in_rounds(node.trail)
            self.partways |= {(e["id"], parts_sig(e)) for e in node.events}
            self.keep(node)
            self.expand(node)
            self.vary(node)
            self.expanded += 1
        return True

    def in_time(self, until):
        """How many runs are asked for at a time: BATCH, and where runs
        take long no more than end by then, one for each worker at least"""
        g = self.g
        if not g.run_cost:
            return BATCH
        return max(g.threads, min(BATCH, int(
            (until - time.time()) / g.run_cost)))

    def sweep(self, only_new=False, seconds=None):
        """Run what is on the list; with only_new, only the changes
        that aim at an outcome nobody has taken; with seconds, for that
        long at most.  True when something on the list aims at an
        outcome nobody has taken still."""
        g = self.g
        until = g.deadline if seconds is None \
            else min(g.deadline, time.time() + seconds)
        at = time.time()
        while time.time() < until:
            # (to end a run that does not end takes as long as hundreds of
            # those that do: such runs wait until the others had as much
            # time as all of them; and half as much each time so many of
            # them in a row gave nothing)
            self.list_secs += time.time() - at
            at = time.time()
            if self.unended and self.end_secs * (
                    1 << min(self.end_dull // END_DULL, 3)) <= self.list_secs:
                self.end_one()
                at = time.time()
                continue
            # (to look at a run with many decisions may take as long as to
            # make it: half of the time is for those there are, and half
            # for new ones)
            now = time.time()
            every = self.absorb(now + (until - now) / 2)
            if not self.open_targets():
                return False        # every outcome is taken or out of reach
            batch, most = [], self.in_time(until)
            while len(batch) < most:
                if self.pending:
                    batch.append(self.pending.popleft())
                    continue
                if not self.heap:
                    break
                prio, tries, wt, cost, _, _, target, what, why = \
                    heapq.heappop(self.heap)
                if prio == 0 and target is not None and target in g.covered:
                    if len(self.heap) < LISTED:
                        self.count += 1
                        heapq.heappush(self.heap, (1, 0, wt, cost, 0,
                                                   self.count, target, what,
                                                   why))
                    continue
                if prio == 1 and (only_new or batch and batch[0][0] == 0):
                    self.count += 1
                    heapq.heappush(self.heap, (prio, tries, wt, cost, 0,
                                               self.count, target, what, why))
                    break
                node, i = what
                if prio == 0 and target is not None:
                    done = self.tries.get(target, 0)
                    if done // self.span(-wt) > tries:
                        # tried from another run meanwhile: back in line
                        self.count += 1
                        heapq.heappush(self.heap, (
                            prio, done // self.span(-wt), wt, cost, 0,
                            self.count, target, what, why))
                        continue
                    self.tries[target] = done + 1
                if i is None and self.portions // PORTIONS > tries:
                    # (so many of them that gave nothing, and every outcome
                    # has one try more first: a hundred new witnesses have
                    # thousands)
                    self.count += 1
                    heapq.heappush(self.heap, (
                        prio, self.portions // PORTIONS, wt, cost, 0,
                        self.count, target, what, why))
                    continue
                if i is None:
                    # other results for what a witness asked, more rounds
                    # (a batch of them: a run that asks for hundreds of
                    # things has thousands, and what aims at something is
                    # not to wait for all of those)
                    self.portions += 1
                    rows = node if isinstance(node, list) \
                        else self.varied(node)
                    if len(rows) > BATCH:
                        self.count += 1
                        heapq.heappush(self.heap, (
                            prio, tries + 1, wt, cost, 0, self.count, None,
                            (rows[BATCH:], None), why))
                    for w2, how in rows[:BATCH]:
                        key = w2.key()
                        if key not in self.tried:
                            self.tried.add(key)
                            self.stats["candidates"] += 1
                            self.pending.append((prio, None, w2, how))
                    continue
                # a decision of a run: what could be changed for it
                rows = self.together(node) if prio == 0 else []
                if rows:
                    # (this one may be had with the others: later)
                    self.count += 1
                    heapq.heappush(self.heap, (
                        prio, tries, wt, cost, 0, self.count, target, what,
                        why))
                    self.join(rows, why)
                    if self.pending:
                        continue
                e = node.events[i]
                rows = self.ladder(node, i) if prio == 0 else []
                for w2, how in rows:
                    key = w2.key()
                    if key not in self.tried:
                        self.tried.add(key)
                        self.stats["candidates"] += 1
                        self.stats["ladders"] = self.stats.get("ladders", 0) + 1
                        self.pending.append((
                            prio, target, w2, f"{why} with {how}, for "
                            f"decision {e['id']} at line {e['at']['line']}"))
                for w2, how, _, _ in ([] if rows else self.changes(node, i)):
                    key = w2.key()
                    if key in self.tried:
                        continue
                    self.tried.add(key)
                    self.stats["candidates"] += 1
                    self.pending.append((
                        prio, target, w2, f"{why} with {how}, for decision "
                        f"{e['id']} at line {e['at']['line']}"))
            if not batch:
                if self.unended:
                    self.end_one()
                    at = time.time()
                    continue
                if every:
                    return False
                continue
            self.stats["runs"] += len(batch)
            digests = self.plays([w2 for _, _, w2, _ in batch],
                                 unstick=False, most=self.most())
            for (_, target, w2, why), dg in zip(batch, digests):
                self.remember(w2, dg)
                if not dg["end"]:
                    self.waits(w2, dg, why, target)
                if dg["end"] and g.shows_new(dg):
                    if target is None and any(
                            g.is_goal(x[0]) and x not in g.covered
                            for x in map(tuple, dg["cov"])):
                        self.portions = 0
                    if g.consider(w2, dg, why, how="direct") is not None:
                        self.stats["kept"] += 1
                self.step_stone(w2, dg)
                if getattr(w2, "group", None) is not None:
                    self.join(self.parted(w2), why.partition(" with ")[0])
        return bool(self.pending or self.unended) \
            or self.expanded < len(g.witnesses) \
            or bool(self.heap) and self.heap[0][0] == 0

    def join(self, rows, why):
        """(runs of together() are the next to be made)"""
        for w2, how, target in reversed(rows):
            if w2.key() not in self.tried:
                self.tried.add(w2.key())
                self.stats["joined"] = self.stats.get("joined", 0) + 1
                self.pending.appendleft((0, target, w2, f"{why} with {how}"))

    def end_one(self):
        """One of the sweep's runs that do not end, given an end: the
        one that takes most of what is open.  Of those one that went as
        none that was looked at did (another status that a program does
        not ask about makes the same run once more), then one that aims
        at something, then the first."""
        g = self.g
        t0 = time.time()

        def worth(k):
            new, _, _, target, went = self.unended[k]
            return (len(new - g.covered), went not in self.gone_so,
                    target is not None and target not in g.covered, -k)
        _, w, why, _, went = self.unended.pop(
            max(range(len(self.unended)), key=worth))
        self.gone_so.add(went)
        dg = self.plays([w])[0]
        self.end_secs += time.time() - t0
        self.stats["runs"] += 1
        self.remember(w, dg)
        self.end_dull += 1
        if dg["end"] and g.shows_new(dg) \
                and g.consider(w, dg, why, how="direct") is not None:
            self.stats["kept"] += 1
            self.end_dull = 0
        self.step_stone(w, dg)

    def remember(self, w, dg):
        # (a decision a hundred thousand runs came to is one object, not
        # one for each of them)
        one = self.same.setdefault
        self.shown[w.key()] = got = (
            frozenset(one(x, x) for x in map(tuple, dg["cov"]))
            if dg["end"] else None,
            tuple([one(x, x) for x in map(tuple, dg.get("trail", ()))]),
            tuple([one(x, x) for x in dg.get("sigs", ())]))
        self.long += len(got[1]) + len(got[2])
        made = getattr(w, "made", None)
        if made is not None:
            # a value put where an item may be from: when the run is the
            # same up to the decision and the decision's condition comes
            # out differently, that is where it is from
            w.made = None
            place, lag, at, d, o, sig, node = made
            _, trail, sigs = got
            if len(trail) > at and trail[at][0] == d and (
                    trail[at][1] != o or at < len(sigs) and sigs[at] != sig) \
                    and trail[:at] == tuple(node.trail[:at]):
                seen = self.lags.setdefault(place, {})
                seen[lag] = seen.get(lag, 0) + 1

    def in_parts(self, trail, sigs):
        """The ways the parts of each decision's condition came out in
        a run that no run has shown yet: {(decision, "1T2F")}"""
        return {(d, s) for (d, _), s in zip(trail, sigs) if s} - self.partways

    def in_rounds(self, trail):
        """The decisions of a run with the time each was taken: the
        second element of a table found valid is not the first found
        valid.  Returns what no run has shown yet."""
        count, went, out = {}, {}, set()
        for d, o in trail:
            k = count.get(d, 0)
            count[d] = k + 1
            if k < ROUNDS:
                out.add((d, o, k))
            if k < 3:
                # ... and how it went the times before: a record after
                # one that was different is not a second record alike
                went[d] = went.get(d, ()) + (o,)
                if k:
                    out.add((d, went[d]))
        return out - self.rounds

    def step_stone(self, w, dg):
        """A run that shows nothing new but takes a decision a way at a
        time in the run no other did (in a loop: for another element)
        is kept to go on from, though not as a witness."""
        if not dg["end"]:
            return
        trail = [tuple(x) for x in dg.get("trail", ())]
        new = self.in_rounds(trail)
        # ... or gets further into a condition than any did: past the
        # first part of four that all have to hold
        ways = self.in_parts(trail, dg.get("sigs", ()))
        if not new and not ways:
            return
        self.rounds |= new
        self.partways |= ways
        if self.extra >= EXTRA or w.id is not None:
            return
        node = self.played(w)
        if node is not None:
            self.extra += 1
            self.keep(node)
            self.expand(node)

    def most(self):
        """The events a run is given that may be one that does not end:
        one much longer than any that ended does not, or waits as those
        do, and is made in full when it is given an end"""
        return min(self.g.max_events, 4 * self.longest + SOON) \
            if self.longest else None

    def waits(self, w, dg, why, target):
        """(a run that does not end: for end_one())"""
        trail = tuple(map(tuple, dg.get("trail", ())))
        w.goal = target
        self.unended.append((frozenset(
            x for x in set(trail) if x not in self.g.covered
            and self.g.is_goal(x[0])), w, why, target, hash(trail)))

    def tell(self, cands, why, goal=None):
        """What each change shows: [(witness, how, outcomes, decisions
        in order)], from memory when it was run before.  Of those that
        do not end first the ones that took the goal are given an end,
        then those that took something no run did, for a part of the
        time there is; the others wait (end_one())."""
        g = self.g
        while self.long > SHOWN and len(self.shown) > 1:
            # (the half that was run first is let go of)
            for key in list(self.shown)[:len(self.shown) // 2]:
                del self.shown[key]
            self.long = sum(len(got[1]) + len(got[2])
                            for got in self.shown.values())
        new = [(w2, how) for w2, how in cands if w2.key() not in self.shown]
        late = []
        for k in range(0, len(new), BATCH):
            part = new[k:k + BATCH]
            if self.left <= 0 or time.time() >= g.deadline:
                break
            self.left -= len(part)
            self.stats["runs"] += len(part)
            keys = [w2.key() for w2, _ in part]
            for w2, _ in part:
                w2.goal = goal
            for (w2, how), dg, key in zip(part, self.plays(
                    [w2 for w2, _ in part], unstick=False,
                    most=self.most()), keys):
                self.told(w2, how, dg, key, why)
                if not dg["end"]:
                    seen = set(map(tuple, dg.get("trail", ())))
                    late.append((goal in seen, sum(
                        1 for x in seen if x not in g.covered
                        and g.is_goal(x[0])), -len(late), w2, how, dg, key))
        late.sort(key=lambda x: x[:3], reverse=True)
        began, took = time.time(), 0
        for hit, _, _, w2, how, dg, key in late:
            if took >= ENDED or time.time() - began \
                    > (g.deadline - began) / 4:
                self.waits(w2, dg, f"{why}: {how}", goal)
                continue
            self.stats["runs"] += 1
            dg = self.plays([w2])[0]
            self.told(w2, how, dg, key, why)
            took += bool(hit and dg["end"])
        out = []
        for w2, how in cands:
            got = self.shown.get(w2.key())
            if got is not None and got[0] is not None:
                out.append((w2, how, got[0], got[1]))
        return out

    def told(self, w2, how, dg, key, why):
        """(tell(): what a run showed; key: its key as it was asked for,
        before its results were put back)"""
        g = self.g
        self.tried.add(w2.key())
        self.remember(w2, dg)
        self.shown[key] = self.shown[w2.key()]
        if dg["end"] and g.shows_new(dg) and g.consider(
                w2, dg, f"{why}: {how}", how="direct") is not None:
            self.stats["kept"] += 1

    # ------------------------------------------------- one target

    def keep(self, node):
        """A run to go on from: among the nodes, and found by the way
        each of its decisions last went"""
        self.nodes.append(node)
        for d, i in node.last.items():
            self.went.setdefault((d, node.trail[i][1]), []).append(node)

    def near(self, target, most=400):
        """The runs nearest to an outcome: (level, [nodes]), see
        block(); (None, []) when no run comes to a decision around it.
        Found by the index, not by going through all runs."""
        d, want = target
        got = self.went.get((d, not want))
        if got:
            return 0, got[:most]
        for level, (a, o) in enumerate(self.static.above(d), 1):
            got = self.went.get((a, not o))
            if got:
                return level, got[:most]
        return None, []

    def inside(self, target, level):
        """Runs that are further in than those near() gives: they took
        an arm around the outcome the right way, nearer to it than any
        arm a run took the wrong way, and came to no decision further
        in.  Nothing around the outcome keeps them from it: they end
        before they get there (a check that every step makes, and that
        fails here; a routine that does not come back).  (how far in
        the arm is, the arm, one run for each decision such runs end at:
        three at most)"""
        d, _ = target
        for k, (a, o) in enumerate(self.static.above(d), 1):
            # (as far in as the arm runs took the wrong way, too: those
            # that took it the right way are past it)
            if level is not None and k > level:
                break
            got = self.went.get((a, o))
            if got:
                ends = {}
                for node in got[:400]:
                    if node.trail:
                        ends.setdefault(node.trail[-1], []).append(node)
                # (the ends most runs have first, of each the run that
                # got furthest)
                return k, (a, o), [max(nodes, key=lambda n: len(n.trail))
                                   for _, nodes in sorted(
                                       ends.items(),
                                       key=lambda x: -len(x[1]))[:3]]
        return None, None, []

    def undoes(self, trail, j, keep):
        """Would turning the decision a run took at `j` undo something
        that is kept: a later time of a decision that is under the way
        it went?"""
        arm, count, st = trail[j], {}, self.static
        for i, (x, _) in enumerate(trail):
            n = count.get(x, 0)
            count[x] = n + 1
            if i > j and (x, n) in keep and st.within(x, arm):
                return True
        return False

    def block(self, trail, target, last=None, keep=()):
        """What keeps a run from a target: (level, place in the run of
        the decision to change).  Level 0: the target's own decision,
        which went the other way; n: the nth arm around it."""
        d, want = target
        if last is None:
            last = {}
            for i, (x, o) in enumerate(trail):
                last[x] = i
        if d in last:
            # (not when turning it there would undo what is kept: the
            # WHEN of this item in the record that sets another one.
            # Then the decision has to be come to once more.)
            if not keep or not self.undoes(trail, last[d], keep):
                return 0, last[d]
        for level, (a, o) in enumerate(self.static.above(d), 1):
            if a in last and trail[last[a]][1] != o:
                # (keep: times of decisions that a pursuit made go the
                # way they went, on purpose: a record that sets one
                # item is not to be made into the one that sets another)
                if keep and (a, sum(1 for x in trail[:last[a]]
                                    if x[0] == a)) in keep:
                    continue
                return level, last[a]
        return None

    def culprits(self, trail, at, event=None, wide=False):
        """Earlier decisions of the run under which the item tested at
        `at` is written: the nearest first.  Those the run took (it must
        not be written), then those it did not (it must be).  event:
        the decision as the run reported it; the items of the parts of
        its condition that were looked at are the ones that count (of
        A = 1 AND B = 2, with A not 1, B was not looked at).  A decision
        the run took under which the item is given a copy of something
        is left alone: that is where its value comes in."""
        st = self.static
        d = trail[at][0]
        fids = set()
        for part in (event or {}).get("parts", ()):
            for side in ("left", "right"):
                loc = self.locate(self.operand(part, side)[1] or "")
                if loc is not None:
                    fids.add(loc[0]["id"])
        ranges = [r for r in (st.ranges({"f": fid}) for fid in
                              (fids or st.fields_of.get(d, ()))) if r]
        if not ranges:
            return []
        took, other, far, seen = [], [], [], {}
        around = {a for a, _ in st.above(d)}
        # (on a long run this is gone through for many decisions: what
        # an arm writes is asked once for each arm, and the run is not
        # gone through again for each of its decisions)
        key = tuple(ranges)
        kind = {}                   # (decision, outcome) -> what it is here

        def what(x, o):
            got = kind.get((x, o))
            if got is None:
                if st.touches((x, o), key):
                    got = "copy" if st.copied_under((x, o), key) else \
                        "took" if st.touches((x, o), key, own=True) else "far"
                elif st.touches((x, not o), key):
                    got = "other" if st.touches((x, not o), key, own=True) \
                        else "far"
                else:
                    got = "no"
                kind[(x, o)] = got
            return got
        later = {}                  # decision -> its next time after j
        brought = []                # times a value came in, latest first
        for j in range(at - 1, max(at - SCAN, -1), -1):
            x, o = trail[j]
            nxt = later.get(x)      # None: this is its last time before `at`
            later[x] = j
            if st.brings((x, o)):
                brought.append(j)
            if x == d or seen.get(x, 0) >= 3:
                continue
            if nxt is None and x in around:
                continue        # the decision is under this arm right now
            # (in a loop the same decision sets the item round after
            # round: the last three times are looked at)
            got = what(x, o)
            if got in ("no", "copy"):
                continue        # (copy: its value comes in there)
            # turning it must not undo where another value comes in: a
            # WHEN before the WHEN of the record that sets another item
            # (the record would be made into one for this item)
            end = at if nxt is None else nxt
            if any(j < k < end and st.within(trail[k][0], (x, o))
                   for k in brought[-40:]):
                continue
            seen[x] = seen.get(x, 0) + 1
            (took if got == "took" else other if got == "other"
             else far).append(j)
            if len(took) >= 4 and len(other) >= 6:
                break
        # the decisions the writing statement is right under; with
        # wide, those it is only somewhere inside of, and few of them
        return far[:2] if wide else took[:4] + other[:6]

    def one(self, w, why):
        """One more whole run: (node, digest); what it shows that is new
        is kept."""
        g = self.g
        if self.left <= 0 or time.time() >= g.deadline:
            return None, None
        self.left -= 1
        self.stats["runs"] += 1
        r = self.play(w)
        if r.end is None:
            return None, None
        dg = g.digest(r, closed=set())
        if g.shows_new(dg) and g.consider(w, dg, why, how="direct") is not None:
            self.stats["kept"] += 1
        return self.as_node(w, r.events, r.externals), dg

    def many(self, cands, want, why):
        """Runs of several changes at once; the first that takes the
        outcome `want`, as a node."""
        g = self.g
        hit = None
        for k in range(0, len(cands), BATCH):
            part = [c for c in cands[k:k + BATCH]]
            if self.left <= 0 or time.time() >= g.deadline:
                break
            self.left -= len(part)
            self.stats["runs"] += len(part)
            digests = self.plays([w2 for w2, _ in part])
            for (w2, how), dg in zip(part, digests):
                if not dg["end"]:
                    continue
                if g.shows_new(dg) and g.consider(
                        w2, dg, f"{why}: {how}", how="direct") is not None:
                    self.stats["kept"] += 1
                if hit is None and want in {tuple(x) for x in dg["cov"]}:
                    hit = w2
            if hit is not None:
                break
        return self.played(hit) if hit is not None else None

    # .................................... a number worked towards

    def number_in(self, w, src):
        """The number an input item holds now, as far as it is one"""
        f = src.f
        raw = self.bytes_of(w, src)
        text = raw.decode("latin-1").replace("\0", "0").strip() or "0"
        if not text.isdecimal():
            return None
        scale = max(int(f.get("scale") or 0), 0)
        return int(text) / (10 ** scale) if scale else int(text)

    def with_number(self, w, src, v):
        f = src.f
        scale = max(int(f.get("scale") or 0), 0)
        if v < 0 and not f.get("signed"):
            return None
        text = f"{v:.{scale}f}"
        data = self.encode(f, text)
        if data is None:
            return None
        return self.with_bytes(w, src, data)

    @staticmethod
    def gap(node, d, n):
        """How far the two sides of a comparison are apart in a run (at
        its last time there), or None"""
        for e in reversed(node.events):
            if e["id"] != d:
                continue
            for p in e.get("parts", []):
                if p["n"] == n:
                    a, b = as_number(p.get("left")), as_number(p.get("right"))
                    return None if a is None or b is None else a - b
            return None
        return None

    def number_inputs(self, node, at, part):
        """The inputs that go into what a part of a decision compares,
        as the code says (the items that feed it, and where the run had
        those from)"""
        st = self.static
        names = [part.get("left_field"), part.get("right_field")]
        fids = [loc[0]["id"] for loc in (self.locate(x) for x in names if x)
                if loc]
        inputs = []
        for _, fid in st.feeders(fids):
            f = self.t.fields[fid]
            if self.t.dims(f):
                continue
            parts = self.t.elementary(fid) if f["type"] == "group" else [f]
            for x in parts:
                if self.t.dims(x):
                    continue
                # (and the times before the last it was filled: in a
                # loop that adds up what it reads, the last turn may be
                # the one that ended it and added nothing)
                for src in self.sources(x["name"], node, at)[:3]:
                    if src not in inputs:
                        inputs.append(src)
        return inputs

    @staticmethod
    def numbers_to_probe(v, f):
        """Numbers to try for an item that holds v: steps of every size
        either way, round numbers of every size, the ends"""
        scale = max(int(f.get("scale") or 0), 0)
        unit = 10.0 ** -scale
        whole = max(int(f.get("digits") or f["size"]) - scale, 1)
        top = 10 ** whole - unit
        out = {0.0, top, v}
        for k in range(-scale, whole):
            for m in (1, 2, 3, 5, 7, 9):
                x = m * 10.0 ** k
                out |= {x, v + x, v - x}
        out = {round(x, scale) for x in out
               if (x >= 0 or f.get("signed")) and abs(x) <= top}
        return sorted(out, key=lambda x: (abs(x - v), x))

    @staticmethod
    def all_numbers(v, f):
        """Every value an item can have, when there are few enough to try
        them all (a check digit is no slope); else none"""
        scale = max(int(f.get("scale") or 0), 0)
        whole = max(int(f.get("digits") or f["size"]) - scale, 1)
        n = 10 ** (whole + scale)
        if n > PROBE_ALL:
            return []
        unit = 10.0 ** -scale
        out = [round(i * unit, scale) for i in range(n)]
        if f.get("signed"):
            out += [-x for x in out if x]
        return sorted(out, key=lambda x: (abs(x - v), x))

    def probed(self, node, at, why):
        t0 = time.time()
        try:
            return self.probed_(node, at, why)
        finally:
            self.probe_secs += time.time() - t0

    def probed_(self, node, at, why):
        """The decision's probe (-fcobul-probes): the code that leads to
        it from where a copy of the run can be stopped, compiled again,
        that the runtime runs with values of its own in such a copy and
        then puts everything back.  Each input that goes into what the
        decision compares is given many values there (a ladder of steps
        and round numbers, and between the two nearest that differ, the
        values in between, halving), all without running the program;
        those with which the decision goes the other way, and every test
        on the way to it goes as it went, are then run whole."""
        g = self.g
        d, o = node.trail[at]
        want = (d, not o)
        info = self.probe_of.get(d)
        if d in self.probe_bad:
            return None             # (its probe failed as it is, before)
        if info is None or (node.wit.key(), at) in self.probed_seen \
                or self.left <= 0 or time.time() >= g.deadline:
            return None
        self.probed_seen.add((node.wit.key(), at))
        inputs, compared = [], set()
        found = []
        for part in node.events[at].get("parts", []):
            for side in ("left", "right"):
                if isinstance(part.get(side), str):
                    compared.add(part[side])
            if info.get("probe_inputs") is None:
                found += self.number_inputs(node, at, part)
        # What the probe is given, as the compiler says: the items its
        # way reads before it writes them.  (Without that list: what the
        # code says feeds the items compared.)
        for fid in info.get("probe_inputs") or ():
            f = self.t.fields[fid]
            if self.t.dims(f):
                continue
            for x in (self.t.elementary(fid) if f["type"] == "group" else [f]):
                if not self.t.dims(x):
                    found += self.sources(x["name"], node, at)[:12]
        if not found:
            return None
        nth = sum(1 for x, _ in node.trail[:at + 1] if x == d)
        c = g.probe_copy(node.wit, d, nth)
        self.stats["probe_copies"] = self.stats.get("probe_copies", 0) + 1
        if c is None:
            # (why not, counted: the log's direct line says it)
            why_not = self.stats.setdefault("probe_none", {})
            why_not[g.probe_why] = why_not.get(g.probe_why, 0) + 1
            if str(g.probe_why).startswith("the probe fails"):
                self.probe_bad.add(d)
            return None
        cands = []
        try:
            n = info["probe"]
            saves = info.get("probe_saves")
            # An item may be had from several places (the same routine
            # looks at one date after another, each copied from another
            # place; what the program was called with and what a screen
            # gave).  Where the copy is stopped the item has its value:
            # a place that holds another value now is not where it has
            # it from.  Eight places for an item, those first.
            pool = []
            for src in self.same_now(c, node, found):
                if sum(1 for x in pool
                       if x.f["name"] == src.f["name"]) < 8 \
                        and src not in pool:
                    pool.append(src)
            for src in pool:
                # (an input that was tried for this decision twice to no
                # avail is not tried again)
                if self.probe_misses.get((d, src.f["name"]), 0) < 2:
                    inputs.append(src)
            base = c.probe(n, [[]], brief=True,
                           bases=saves)[0].get("decisions", [])
            way = [(x["id"], x["outcome"]) for x in base if x["id"] != d]

            def judge(rs):
                """for each trial: True (it goes the other way and the
                way is the same), False, or None (the way is not)"""
                out = []
                for r in rs:
                    ds = r.get("decisions") or []
                    if [(x["id"], x["outcome"]) for x in ds
                            if x["id"] != d] != way:
                        out.append(None)
                        continue
                    got = next((x["outcome"] for x in ds if x["id"] == d),
                               None)
                    out.append(None if got is None else got != o)
                return out
            # (the probe is told the item, not where it is had from: it
            # is asked once for an item, and what it finds is put in
            # each place)
            first, others = [], {}
            for src in inputs:
                name = src.f["name"]
                if name in others:
                    others[name].append(src)
                else:
                    others[name] = []
                    first.append(src)
            for src in first[:16]:
                f = src.f
                rest = others[f["name"]]
                if f.get("type") != "numeric":
                    got = self.probed_text(c, n, judge, node, src, compared,
                                           d, saves)
                    cands += got
                    for _, how, data in got:
                        cands += [(self.with_bytes(node.wit, s2, data), how)
                                  for s2 in rest]
                    continue
                v = self.number_in(node.wit, src)
                if v is None:
                    continue
                scale = max(int(f.get("scale") or 0), 0)
                unit = 10.0 ** -scale

                def trial(x):
                    return [{"name": f["name"], "value": f"{x:.{scale}f}"}]
                xs = self.numbers_to_probe(v, f)
                rs = judge(self.trials(c, n, [trial(x) for x in xs], saves))
                hits = [x for x, r in zip(xs, rs) if r]
                if not hits and (d, f["name"]) not in self.probed_all:
                    # (then every value, once for a decision and input)
                    self.probed_all.add((d, f["name"]))
                    more = [x for x in self.all_numbers(v, f)
                            if x not in set(xs)]
                    if more:
                        rs2 = judge(self.trials(c, n, [trial(x) for x in more],
                                                saves))
                        xs, rs = xs + more, rs + rs2
                        hits = [x for x, r in zip(xs, rs) if r]
                if not hits:
                    key = (d, f["name"])
                    self.probe_misses[key] = self.probe_misses.get(key, 0) + 1
                    continue
                # the nearest: between the nearest hit and the nearest
                # value that is no hit on the same side, halving
                best = hits[0]
                side = [x for x, r in zip(xs, rs) if r is False
                        and (x - v) * (best - v) >= 0
                        and abs(x - v) < abs(best - v)]
                lo = max(side, key=lambda x: abs(x - v)) if side else v
                hi = best
                for _ in range(40):
                    if abs(hi - lo) <= unit:
                        break
                    mid = round((lo + hi) / 2, scale)
                    if mid in (lo, hi):
                        break
                    r = judge(c.probe(n, [trial(mid)], brief=True,
                                      bases=saves))[0]
                    if r:
                        hi = mid
                    else:
                        lo = mid
                for x in dict.fromkeys([hi, best, *hits[:2]]):
                    for s2 in (src, *rest):
                        w2 = self.with_number(node.wit, s2, x)
                        if w2 is not None:
                            cands.append((w2, f"{f['name']} = {x:g} (probe)"))
            cands = [(w2, how) for w2, how, *_ in cands if w2 is not None]
            if cands:
                # (what one input alone turns is run whole at once)
                self.stats["probe_cands"] = \
                    self.stats.get("probe_cands", 0) + len(cands)
                hit = self.many(cands, want, why)
                if hit is not None:
                    self.stats["probe_hits"] = \
                        self.stats.get("probe_hits", 0) + 1
                    if (d, not o) not in self.ranges \
                            and self.range_secs < 0.1 * self.seconds:
                        # (its ranges all the same, for ranges.jsonl)
                        t1 = time.time()
                        self.ranged(c, n, d, o, way, pool, compared, saves,
                                    node,
                                    prefer=self.named_in(node.events[at]))
                        self.range_secs += time.time() - t1
                    return hit
                cands = []
            # The decision as a function of all its inputs: the ranges
            # of each for which it goes the other way (ranged), for what
            # no one input turns.
            t1 = time.time()
            if self.range_secs < 0.25 * self.seconds \
                    and self.range_seen.get((d, o), 0) < 3:
                self.range_seen[(d, o)] = self.range_seen.get((d, o), 0) + 1
                res = self.ranged(c, n, d, o, way, pool, compared, saves,
                                  node, raw=True,
                                  prefer=self.named_in(node.events[at]))
                self.range_secs += time.time() - t1
                allowed, turn = {}, 0
                for again in range(5):
                    found = self.range_cands(res, node, allowed, turn) \
                        if res else []
                    if not found:
                        break
                    self.stats["probe_cands"] = \
                        self.stats.get("probe_cands", 0) + len(found)
                    hit = self.many(found, want, why)
                    if hit is not None:
                        self.stats["probe_hits"] = \
                            self.stats.get("probe_hits", 0) + 1
                        self.stats["range_runs"] = \
                            self.stats.get("range_runs", 0) + 1
                        if again:
                            self.stats["range_refined"] = \
                                self.stats.get("range_refined", 0) + 1
                        return hit
                    if again == 4 or time.time() >= g.deadline:
                        break
                    # The run left the way before this decision: an
                    # earlier one that the same inputs go into went the
                    # other way.  Its ranges, with which it goes as it
                    # went, cut this one's: a value in both.
                    t1 = time.time()
                    more = self.kept_by(node, at, found[0][0])
                    self.range_secs += time.time() - t1
                    if os.environ.get("COBUL_PROBE_LOG"):
                        g.log(f"refine: {want} round {again}: tried "
                              f"{[h for _, h in found][:3]}; kept_by gives "
                              f"{sorted(more) if more else more}; places "
                              f"{[(nm, [self.place(x) for x in res['places'][nm]][:3]) for nm in res['deps']]}")
                    if not more:
                        # (no earlier decision is in the way: the run
                        # came to this one and it did not turn, so the
                        # items did not get what was put.  Other values
                        # of the same classes.)
                        turn += 1
                        if turn > 2:
                            break
                        continue
                    for where_, test in more.items():
                        allowed.setdefault(where_, []).append(test)
            if not cands and len({x.f["name"] for x in pool}) >= 2:
                t1 = time.time()
                if self.pair_secs < PAIR_SHARE * self.seconds:
                    cands += self.probed_pairs(c, n, judge, node, pool,
                                               compared, d, saves)
                self.pair_secs += time.time() - t1
        except (CobulError, OSError, socket.timeout):
            pass
        finally:
            g.shut(c)
        if not cands:
            return None
        self.stats["probe_cands"] = self.stats.get("probe_cands", 0) + len(cands)
        hit = self.many(cands, want, why)
        if os.environ.get("COBUL_PROBE_LOG"):
            g.log(f"probe: {want} at {at}: {[h for _, h in cands][:4]} -> "
                  f"{'taken' if hit is not None else 'not'}")
        if hit is not None:
            self.stats["probe_hits"] = self.stats.get("probe_hits", 0) + 1
        return hit

    def trials(self, c, n, trials, saves, secs=PROBE_SECS, brief=True):
        """The results of a probe's trials, asked for some at a time and
        for no longer than `secs`: a probe is mostly a few statements,
        but it may be much of a long paragraph, or a loop.  A trial that
        was not made has no result ({}: the way is not the same)."""
        out, t0 = [], time.time()
        for i in range(0, len(trials), PROBE_CHUNK):
            if out and time.time() - t0 > secs:
                self.stats["probe_cut"] = self.stats.get("probe_cut", 0) + 1
                break
            out += c.probe(n, trials[i:i + PROBE_CHUNK], brief=brief,
                           bases=saves)
        self.stats["probe_trials"] = self.stats.get("probe_trials", 0) \
            + len(out)
        return out + [{}] * (len(trials) - len(out))

    def named_in(self, e):
        """the items a decision's condition names in a run's event, and
        the items inside them"""
        out = []
        for part in e.get("parts", ()):
            for side in ("left", "right"):
                name = self.operand(part, side)[1]
                f = self.t.field(name.partition("(")[0]) if name else None
                if f is None:
                    continue
                out.append(f["name"])
                if f["type"] == "group":
                    out += [x["name"] for x in self.t.elementary(f["id"])]
        return out

    def ranged(self, c, n, d, o, way, pool, compared, saves, node,
               keep=False, raw=False, prefer=()):
        """A decision as a function of its inputs, and the ranges of each
        input for which it goes the other way.

        The decision's probe is that function: the code that leads to
        the decision, compiled, run in microseconds with any values.
        For each input (the others as they are) every value it can have
        is tried when there are few (an item of some digits, a code of a
        character or two), else values of every size, and where two that
        follow each other give something else, the values between them,
        halving, until the place is found where it changes.  What a
        value "gives" is which comparisons of the decision's condition
        hold with it and which way the decision goes: values that give
        the same are one class, a range of the input.  A second look,
        with the other inputs in another of their classes, finds the
        comparisons the first values kept the program from making.

        Then one value of each class of each input, in every
        combination: those with which the decision goes the other way
        (and the tests on the way go as they went) are its solutions,
        each a box: a range for every input.  [(witness, how)] for some
        of them, and self.ranges has the boxes.  keep: the boxes with
        which it goes as it went.  raw: what was found, for
        range_cands()."""
        places = {}
        for src in pool:
            if src.f.get("id") is not None and not self.t.dims(src.f):
                places.setdefault(src.f["name"], []).append(src)
        # (what the condition names first: a paragraph may be given
        # many items that this decision has nothing to do with)
        names = sorted(places, key=lambda nm: nm not in prefer)[
            :RANGE_INPUTS * 2]
        if not names:
            return None if raw else []
        fs = {nm: places[nm][0].f for nm in names}

        def text(nm, x):
            f = fs[nm]
            if f.get("type") == "numeric":
                return f"{x:.{max(int(f.get('scale') or 0), 0)}f}"
            return x

        def sig(r):
            """what a trial gives: which way the decision goes, which of
            its comparisons hold, and which way the tests before it in
            the probe went.  None when the probe does not come to the
            decision.  (A test before it that goes another way and
            still lets the probe come to the decision is no obstacle:
            what is asked of a date may be that it passes one check
            differently and the next one too.)"""
            ds = r.get("decisions") or []
            e = next((x for x in ds if x["id"] == d), None)
            if e is None:
                return None
            return (e["outcome"], tuple((p_.get("n"), p_.get("result"))
                                        for p_ in e.get("parts", ())),
                    tuple((x["id"], x["outcome"]) for x in ds
                          if x["id"] != d))

        shift = {}                  # values the others have, see below

        def ask(sets):
            """the signatures of trials, each {item: value}"""
            return [sig(r) for r in self.trials(c, n, [
                [{"name": nm, "value": text(nm, x)}
                 for nm, x in {**shift, **t}.items()]
                for t in sets], saves, brief=False)]

        # the values each input is tried with, in order, and what it has
        now, dom, whole, near = {}, {}, {}, {}
        for nm in names:
            f, src = fs[nm], places[nm][0]
            if f.get("type") == "numeric":
                v = self.number_in(node.wit, src)
                raw = self.bytes_of(node.wit, src)
                unset = v is None or not raw.strip(b" ").isdigit()
                if v is None:
                    v = 0
                xs = self.all_numbers(v, f)
                whole[nm] = bool(xs)
                if not xs:
                    known = [x for x in (as_number(k) for k in (
                        *self.known.get(nm.partition("(")[0], ()),
                        *compared)) if x is not None]
                    scale = max(int(f.get("scale") or 0), 0)
                    top = 10 ** max(int(f.get("digits") or f["size"])
                                    - scale, 1)
                    xs = self.numbers_to_probe(v, f) + [
                        round(x + e, scale) for x in known
                        for e in (0, 10.0 ** -scale, -(10.0 ** -scale))
                        if 0 <= x + e < top]
                # (bytes that are no number: any number is a change)
                near[nm] = v
                now[nm], dom[nm] = None if unset else v, sorted(set(xs))
            else:
                raw = self.bytes_of(node.wit, src).decode("latin-1")
                size = f["size"]
                if size <= 2:
                    chars = [chr(x) for x in range(32, 127)]
                    xs = chars if size == 1 else [a + b for a in chars
                                                  for b in chars]
                    whole[nm] = True
                else:
                    xs = [x for x in dict.fromkeys(
                        [*self.known.get(nm.partition("(")[0], ()),
                         *sorted(compared), *self.shaped.get(size, ()),
                         " " * size])
                        if isinstance(x, str) and len(x) <= size][:80]
                    whole[nm] = False
                now[nm], dom[nm] = raw, xs
        t_end = time.time() + 3 * PROBE_SECS

        def classes_of(nm, others):
            """the classes of one input, the others as said:
            [(first value, last value, what they give, [values])]"""
            xs = dom[nm]
            got = ask([{**others, nm: x} for x in xs])
            numeric = fs[nm].get("type") == "numeric"
            if numeric and not whole[nm]:
                # between two values that give something else: where
                # it changes
                scale = max(int(fs[nm].get("scale") or 0), 0)
                unit = 10.0 ** -scale
                more = []
                gaps = [i for i in range(len(xs) - 1)
                        if got[i] != got[i + 1]
                        and xs[i + 1] - xs[i] > unit][:8]
                for i in gaps:
                    lo, hi, glo = xs[i], xs[i + 1], got[i]
                    for _ in range(48):
                        if hi - lo <= unit or time.time() >= t_end:
                            break
                        mid = round((lo + hi) / 2, scale)
                        if mid in (lo, hi):
                            break
                        g2 = ask([{**others, nm: mid}])[0]
                        more.append((mid, g2))
                        if g2 == glo:
                            lo = mid
                        else:
                            hi = mid
                both = sorted(set(zip(xs, got)) | set(more),
                              key=lambda t: t[0])
                xs, got = [t[0] for t in both], [t[1] for t in both]
            out = []
            if numeric or whole[nm] and fs[nm]["size"] == 1:
                for x, g_ in zip(xs, got):      # runs of the same
                    if out and out[-1][2] == g_:
                        out[-1][1] = x
                        out[-1][3].append(x)
                    else:
                        out.append([x, x, g_, [x]])
            else:
                by = {}
                for x, g_ in zip(xs, got):      # (no order to speak of)
                    by.setdefault(g_, []).append(x)
                out = [[v[0], v[-1], g_, v] for g_, v in by.items()]
            return out

        base = ask([{}])[0]
        if base is None:
            return None if raw else []
        def solve(seeded=()):
            """the inputs that matter and the combinations of their
            classes with which the decision goes the way wanted"""
            first = {nm: classes_of(nm, {}) for nm in names
                     if time.time() < t_end}
            # the inputs that the decision depends on, as far as is seen
            deps = [nm for nm, cl in first.items()
                    if len({x[2] for x in cl}) > 1][:RANGE_INPUTS]
            if seeded:
                deps = [nm for nm in dict.fromkeys([*seeded, *deps])
                        if nm in first][:RANGE_INPUTS]
            if not deps and time.time() < t_end:
                # No input alone changes anything: what the decision asks
                # may be asked of several at once (a date in three parts
                # that has to be a number: no part makes it one).  A few
                # values of each, in every combination; from one with which
                # something changes, the inputs are looked at again.
                some = names[:RANGE_INPUTS]
                grid = {}
                for nm in some:
                    if fs[nm].get("type") == "numeric":
                        xs = [x for x in (0, 1, dom[nm][-1] if dom[nm] else 0)]
                    else:
                        size = fs[nm]["size"]
                        xs = [" ", "0" * size, "9" * size, "A" * size]
                    xs += [x for x in dom[nm][:2]]
                    grid[nm] = list(dict.fromkeys(xs))[:5]
                while math.prod(len(v) for v in grid.values()) > RANGE_COMBOS:
                    nm = max(grid, key=lambda k: len(grid[k]))
                    grid[nm] = grid[nm][:-1]
                tries = [dict(zip(some, combo))
                         for combo in itertools.product(*(grid[nm] for nm in some))]
                got = ask(tries)
                seed = next((t for t, g_ in zip(tries, got)
                             if g_ is not None and (g_[0] == o) == keep), None) \
                    or next((t for t, g_ in zip(tries, got)
                             if g_ is not None and g_ != base), None)
                if seed is not None:
                    self.stats["range_seeds"] = \
                        self.stats.get("range_seeds", 0) + 1
                    shift.update(seed)
                    first = {nm: classes_of(nm, {}) for nm in names
                             if time.time() < t_end}
                    deps = [nm for nm, cl in first.items()
                            if len({x[2] for x in cl}) > 1][:RANGE_INPUTS]
                    # (those of the seed all the same: each has to have a
                    # value of its class, which it may not have now)
                    deps = [nm for nm in dict.fromkeys([*some, *deps])
                            if nm in first][:RANGE_INPUTS]
            if not deps:
                return [], []

            def rep(nm, cl):
                """one value of a class: the one the others were looked at
                with, else the one it has now, else the nearest to it (a
                number), else the first"""
                vals = cl[3]
                if nm in shift and shift[nm] in vals:
                    return shift[nm]
                if now[nm] in vals:
                    return now[nm]
                if fs[nm].get("type") == "numeric":
                    return min(vals, key=lambda x: abs(x - near[nm]))
                return vals[0]
            classes = dict(first)
            for _ in range(3):
                # once more, the inputs that matter in another of their
                # classes: what they kept from being compared shows (the
                # second half of an AND, when the first held for no value
                # so far), and with it more inputs that matter
                if time.time() >= t_end:
                    break
                other = {nm: rep(nm, next((x for x in classes[nm]
                                           if x[2] != base and x[2] is not None),
                                          classes[nm][0])) for nm in deps}
                grew = False
                for nm in classes:
                    if time.time() >= t_end:
                        break
                    again = classes_of(nm, {k: v for k, v in other.items()
                                            if k != nm})
                    if len({x[2] for x in again}) < 2:
                        continue
                    # the two cut together: a class is values that give the
                    # same both times
                    key1 = {x: i for i, cl in enumerate(classes[nm])
                            for x in cl[3]}
                    key2 = {x: i for i, cl in enumerate(again) for x in cl[3]}
                    merged = {}
                    for x in sorted(set(key1) | set(key2), key=lambda v: (
                            isinstance(v, str), v)):
                        merged.setdefault((key1.get(x), key2.get(x)), []).append(x)
                    if len(merged) > len(classes[nm]):
                        grew = True
                        classes[nm] = [[v[0], v[-1], classes[nm][k[0]][2]
                                        if k[0] is not None else None, v]
                                       for k, v in merged.items()]
                        if nm not in deps and len(deps) < RANGE_INPUTS:
                            deps.append(nm)
                if not grew:
                    break
            # one value of each class, in every combination
            reps = {}
            for nm in deps:
                cl = sorted(classes[nm], key=lambda x: (
                    x[2] == base, now[nm] in x[3]))[:RANGE_CLASSES]
                reps[nm] = [(rep(nm, x), x) for x in cl]
            while math.prod(len(v) for v in reps.values()) > RANGE_COMBOS:
                nm = max(reps, key=lambda k: len(reps[k]))
                reps[nm] = reps[nm][:max(len(reps[nm]) // 2, 1)]
            combos = list(itertools.product(*(reps[nm] for nm in deps)))
            got = ask([{nm: r for nm, (r, _) in zip(deps, combo)}
                       for combo in combos])
            return deps, [combo for combo, g_ in zip(combos, got)
                          if g_ is not None and (g_[0] == o) == keep]

        def descend():
            """No combination of classes turns the decision, as far as
            the inputs were looked at one at a time from where they are:
            a number compared with a limit that three inputs make up.
            How far the two sides of a comparison are apart says which
            way to go: each input in turn is given the value with which
            they are nearest, the others as they are then, until the
            decision goes the other way.  {input: value} or None."""
            parts0 = dict(base[1])

            def far(r):
                e = next((x for x in r.get("decisions") or ()
                          if x["id"] == d), None)
                total, seen = 0.0, False
                for p_ in (e or {}).get("parts", ()):
                    lv, rv = as_number(p_.get("left")), as_number(
                        p_.get("right"))
                    if lv is None or rv is None:
                        continue
                    seen = True
                    if p_.get("result") == parts0.get(p_.get("n")):
                        total += abs(lv - rv)
                return total if seen else None
            cur = dict(shift)
            for _ in range(3):
                moved = False
                for nm in names[:RANGE_INPUTS]:
                    if time.time() >= t_end:
                        return None
                    xs = dom[nm]
                    if len(xs) > 2000:
                        xs = xs[::max(len(xs) // 2000, 1)] + xs[-1:]
                    rs = self.trials(c, n, [
                        [{"name": k, "value": text(k, v)}
                         for k, v in {**cur, nm: x}.items()]
                        for x in xs], saves, brief=False)
                    best = None
                    for x, r in zip(xs, rs):
                        g_ = sig(r)
                        if g_ is None:
                            continue
                        if g_[0] != o:
                            cur[nm] = x
                            return cur
                        gap = far(r)
                        if gap is not None and (best is None
                                                or gap < best[0]):
                            best = (gap, x)
                    if best is not None and best[1] != cur.get(nm):
                        cur[nm] = best[1]
                        moved = True
                if not moved:
                    return None
            return None

        deps, hits = solve()
        if not hits and not keep and time.time() < t_end + PROBE_SECS:
            t_end = time.time() + 3 * PROBE_SECS
            found = descend()
            if found:
                self.stats["range_descents"] = \
                    self.stats.get("range_descents", 0) + 1
                shift.clear()
                shift.update(found)
                t_end = time.time() + 3 * PROBE_SECS
                deps, hits = solve(tuple(found))
        self.stats["ranged"] = self.stats.get("ranged", 0) + 1
        if not hits:
            return None if raw else []
        if not keep:
            self.stats["range_hits"] = self.stats.get("range_hits", 0) + 1
        # those that change fewest inputs first; the box of each
        hits.sort(key=lambda combo: sum(
            1 for nm, (r, _) in zip(deps, combo) if r != now[nm]))
        boxes = self.ranges.setdefault((d, o if keep else not o), [])
        for combo in hits[:4]:
            box = {}
            for nm, (r, cl) in zip(deps, combo):
                if fs[nm].get("type") == "numeric":
                    box[nm] = {"from": cl[0], "to": cl[1], "all": whole[nm]}
                else:
                    box[nm] = {"values": cl[3][:8]}
            if box not in boxes and len(boxes) < 8:
                boxes.append(box)
        res = {"deps": deps, "places": places, "fs": fs, "now": now,
               "hits": hits, "whole": whole, "near": near}
        return res if raw else self.range_cands(res, node)

    @staticmethod
    def place(src):
        """the bytes of the input a place is, however the item is called
        that is had from them; None when that cannot be said"""
        if src.kind == "entry":
            return ("entry", src.item, src.off, src.n)
        if src.kind == "res" and len(src.pieces) == 1:
            return ("res", src.k, src.pieces[0][0], src.pieces[0][1],
                    src.pieces[0][3])
        return None

    def range_cands(self, res, node, allowed=None, turn=0):
        """ranged(): witnesses for some of the boxes found, each input
        put where it is had from.  allowed: {place: [what a value there
        has to be for decisions before this one to go as they went]}
        (kept_by): the value of a class that is one of those.  turn: 0,
        the value of each class that is nearest to what the input has;
        1 and 2, another one (from the middle of the class, its last):
        what brings a value from the tape to the item may not take every
        value the same way."""
        deps, places, fs, now, hits = (res[k] for k in (
            "deps", "places", "fs", "now", "hits"))

        def text(nm, x):
            if fs[nm].get("type") == "numeric":
                return f"{x:.{max(int(fs[nm].get('scale') or 0), 0)}f}"
            return x
        out = []
        # (those that change least, and two from elsewhere among them:
        # the whole run has more to say about a value than the probe)
        some = [hits[0], *hits[1:2], hits[len(hits) // 2], hits[-1]]
        if allowed:
            some = hits[:40]
        for combo in [x for i, x in enumerate(some) if x not in some[:i]]:
            # (each input where it is had from: the first place of each,
            # the second of each ...)
            for i in range(min(4, max(len(places[nm]) for nm in deps))):
                w2, changed = node.wit, []
                for nm, (r, cl) in zip(deps, combo):
                    src = places[nm][min(i, len(places[nm]) - 1)]
                    tests = (allowed or {}).get(self.place(src), ())
                    v = r
                    if any(not t(v) for t in tests) or turn and v != now[nm]:
                        ok = [x for x in cl[3] if all(t(x) for t in tests)]
                        if not ok:
                            w2 = None
                            break
                        if turn:
                            v = ok[len(ok) // 2] if turn == 1 else ok[-1]
                        else:
                            v = min(ok, key=lambda x: abs(
                                x - res["near"][nm])) \
                                if fs[nm].get("type") == "numeric" else ok[0]
                    if v == now[nm]:
                        continue
                    changed.append((nm, v))
                    if fs[nm].get("type") == "numeric":
                        w2 = self.with_number(w2, src, v)
                    else:
                        data = self.encode(fs[nm], v)
                        if data is None:
                            data = v.encode("latin-1", "replace").ljust(
                                fs[nm]["size"])
                        w2 = self.with_bytes(w2, src, data)
                    if w2 is None:
                        break
                if w2 is not None and changed:
                    how = " and ".join(f"{nm} = {text(nm, v)!r}"
                                       for nm, v in changed) + " (ranges)"
                    if all(w2.key() != x.key() for x, _ in out):
                        out.append((w2, how))
            if len(out) >= 16:
                break
        return out

    def inputs_at(self, node, at, info):
        """probed(): where the inputs of a decision's probe may be had
        from in a run (as the compiler says them: the items its way
        reads before it writes them)"""
        found = []
        for fid in info.get("probe_inputs") or ():
            f = self.t.fields[fid]
            if self.t.dims(f):
                continue
            for x in (self.t.elementary(fid) if f["type"] == "group" else [f]):
                if not self.t.dims(x):
                    found += self.sources(x["name"], node, at)[:12]
        return found

    def kept_by(self, node, at, w2):
        """ranged(): a value from a decision's box was run whole and the
        run left the way before the decision: at an earlier decision
        that the same input goes into.  The ranges of that one's inputs
        with which it goes as it went ({place: test of a value}), for a
        value that is in both; None when it cannot be said."""
        g = self.g
        self.stats["runs"] += 1
        dg = self.plays([w2], unstick=False)[0]
        t2 = [tuple(x) for x in dg.get("trail", ())]
        k = next((i for i, (p_, q) in enumerate(zip(t2, node.trail))
                  if p_ != q), None)
        if os.environ.get("COBUL_PROBE_LOG"):
            g.log(f"kept_by: at {at}, differs at {k}: "
                  f"{node.trail[k] if k is not None and k < len(node.trail) else None} "
                  f"line {self.lines.get(node.trail[k][0]) if k is not None and k < len(node.trail) else None}"
                  f" end {dg.get('end')} len {len(t2)}/{len(node.trail)}")
        if k is None or k >= at:
            return None
        e, oe = node.trail[k]
        info = self.probe_of.get(e)
        if info is None or e in self.probe_bad:
            return None
        found = self.inputs_at(node, k, info)
        if not found:
            return None
        c2 = g.probe_copy(node.wit, e, sum(1 for x, _ in node.trail[:k + 1]
                                           if x == e))
        self.stats["probe_copies"] = self.stats.get("probe_copies", 0) + 1
        if c2 is None:
            return None
        try:
            pool = []
            for src in self.same_now(c2, node, found):
                if sum(1 for x in pool
                       if x.f["name"] == src.f["name"]) < 8 \
                        and src not in pool:
                    pool.append(src)
            saves = info.get("probe_saves")
            base = c2.probe(info["probe"], [[]], brief=True,
                            bases=saves)[0].get("decisions", [])
            way = [(x["id"], x["outcome"]) for x in base if x["id"] != e]
            res = self.ranged(c2, info["probe"], e, oe, way, pool, set(),
                              saves, node, keep=True, raw=True,
                              prefer=self.named_in(node.events[k]))
        except (CobulError, OSError, socket.timeout):
            return None
        finally:
            g.shut(c2)
        if not res:
            return None
        self.stats["range_kept"] = self.stats.get("range_kept", 0) + 1
        out = {}
        for j, nm in enumerate(res["deps"]):
            if res["fs"][nm].get("type") == "numeric":
                spans = sorted({(combo[j][1][0], combo[j][1][1])
                                for combo in res["hits"]})

                def test(x, spans=spans):
                    return isinstance(x, (int, float)) and any(
                        lo <= x <= hi for lo, hi in spans)
            else:
                vals = {x for combo in res["hits"] for x in combo[j][1][3]}

                def test(x, vals=vals):
                    return x in vals
            for src in res["places"][nm]:
                if self.place(src) is not None:
                    out[self.place(src)] = test
        return out or None

    def same_now(self, c, node, srcs):
        """probed(): the places an item may be had from, those that hold
        what the item holds now (in the copy, stopped where the probe
        begins) first, then those that cannot be compared; the others
        only when none is left."""
        now, seen = {}, {}
        ids = {s.f["id"]: s.f["name"] for s in srcs
               if s.f.get("id") is not None}
        try:
            # (one question for all of them; by number, a name may be
            # that of several items)
            for x in c.get(*ids, raw=True) if ids else ():
                name = ids.get(x.get("id"))
                seen[name] = seen.get(name, 0) + 1
                if name and x.get("hex") is not None:
                    now[name] = bytes.fromhex(x["hex"])
        except CobulError:
            return list(srcs)
        for name, n in seen.items():
            if n != 1:
                now.pop(name, None)     # (a table: no one value)

        def alike(a, b):
            if a == b:
                return True
            x = a.replace(b"\0", b"0").strip() or b"0"
            y = b.replace(b"\0", b"0").strip() or b"0"
            return x.isdigit() and y.isdigit() and int(x) == int(y)
        out = []
        for name in dict.fromkeys(s.f["name"] for s in srcs):
            same, unknown, other = [], [], []
            for s in srcs:
                if s.f["name"] != name:
                    continue
                have = now.get(name)
                if have is None or s.kind in ("byname", "parts", "status") \
                        or s.f.get("usage", "DISPLAY") != "DISPLAY":
                    unknown.append(s)
                elif alike(self.bytes_of(node.wit, s), have):
                    same.append(s)
                else:
                    other.append(s)
            out += same + unknown if same or unknown else other
        return out

    def pair_values(self, node, src, compared):
        """probed_pairs(): the values one input is given: for a number of
        one or two digits and a code of one character all there are,
        else the values the program compares it with and some around
        the one it has.  [(what the probe is told, what is put in the
        witness: a number or bytes)]"""
        f = src.f
        size = f["size"]
        base = f["name"].partition("(")[0]
        known = [*self.known.get(base, ()), *sorted(compared)]
        if f.get("type") == "numeric":
            v = self.number_in(node.wit, src)
            if v is None:
                return []
            scale = max(int(f.get("scale") or 0), 0)
            digits = int(f.get("digits") or size)
            xs = [x for x in (as_number(k) for k in known) if x is not None]
            if digits <= 2 and not scale:
                xs += list(range(10 ** digits))
            else:
                xs += self.numbers_to_probe(v, f)[:40]
            top = 10 ** max(digits - scale, 1)
            xs = [round(x, scale) for x in xs if 0 <= x < top or (
                f.get("signed") and -top < x < 0)]
            return [(f"{x:.{scale}f}", x) for x in dict.fromkeys(xs)]
        if size == 1:
            xs = [chr(x) for x in range(32, 127)]
        else:
            xs = [x for x in dict.fromkeys(
                [*known, *self.shaped.get(size, ())])
                if isinstance(x, str) and len(x) <= size][:60]
        out = []
        for x in xs:
            data = self.encode(f, x)
            if data is None:
                data = x.encode("latin-1", "replace").ljust(size)
            out.append((x, bytes(data)))
        return out

    def probed_pairs(self, c, n, judge, node, srcs, compared, d, saves=None):
        """probed() for a decision that no one input turns: two of them
        at once (a month and a day that are no date together, a code and
        a key that go together).  Every pair of values of the two is
        tried in the probe: for two small items that is all there are,
        in the time of a few whole runs."""
        # (an item may be had from several places, a record and what
        # the program was called with: the probe is told the item, and
        # what it finds is put where the item is had from, each place)
        places = {}
        for src in srcs:
            places.setdefault(src.f["name"], []).append(src)
        vals = [(ss, xs) for ss, xs in (
            (ss, self.pair_values(node, ss[0], compared))
            for ss in list(places.values())[:6]) if xs]
        out = []
        until = time.time() + 3 * PROBE_SECS
        for i, (sa, xa) in enumerate(vals):
            for sb, xb in vals[i + 1:]:
                a, b = sa[0], sb[0]
                key = (d, a.f["name"], b.f["name"])
                if self.probe_misses.get(key, 0) >= 2:
                    continue
                xa2, xb2 = xa, xb
                while len(xa2) * len(xb2) > PROBE_PAIRS:
                    if len(xa2) >= len(xb2):
                        xa2 = xa2[:len(xa2) // 2]
                    else:
                        xb2 = xb2[:len(xb2) // 2]
                # (the values that come first for each, first: those are
                # what the program compares the items with)
                both = [xy for _, xy in sorted(
                    ((i + j, (x, y)) for i, x in enumerate(xa2)
                     for j, y in enumerate(xb2)), key=lambda t: t[0])]
                rs = judge(self.trials(c, n, [
                    [{"name": a.f["name"], "value": x[0]},
                     {"name": b.f["name"], "value": y[0]}]
                    for x, y in both], saves,
                    min(PROBE_SECS, max(until - time.time(), 0.2))))
                hits = [xy for xy, r in zip(both, rs) if r]
                if time.time() >= until:
                    # (the time for pairs is up: the others another time)
                    if not hits:
                        return out
                if not hits:
                    self.probe_misses[key] = self.probe_misses.get(key, 0) + 1
                    continue
                self.stats["probe_pairs"] = self.stats.get("probe_pairs", 0) + 1
                # (two of them, from both ends: the whole run has more
                # to say about a value than the probe)
                some = list(dict.fromkeys([hits[0], hits[-1]]))
                # (two items a decision tests together are mostly had
                # from the same record: those places first; then the
                # first of the one with the first of the other)
                where = list(dict.fromkeys(
                    [*((p, q) for p in sa for q in sb
                       if p.kind == q.kind and p.k == q.k
                       and getattr(p, "item", None) == getattr(q, "item", None)),
                     *zip(sa, sb),
                     *((p, q) for p in sa[:3] for q in sb[:3])]))
                for pa, pb in where[:10]:
                    for x, y in some:
                        w2 = node.wit
                        for src, (_, v) in ((pa, x), (pb, y)):
                            if w2 is not None:
                                w2 = self.with_bytes(w2, src, v) \
                                    if isinstance(v, bytes) \
                                    else self.with_number(w2, src, v)
                        if w2 is not None:
                            out.append((w2, f"{a.f['name']} = {x[0]!r} and "
                                            f"{b.f['name']} = {y[0]!r} "
                                            f"(probe)"))
                if out:
                    return out
        return out

    def probed_text(self, c, n, judge, node, src, compared, d, saves=None):
        """probed() for an item of text: every value of a code of one or
        two characters, else the values the program compares it with
        anywhere and those the decision compares"""
        f = src.f
        size = f["size"]
        if size <= 2:
            chars = [chr(x) for x in range(32, 127)]
            xs = chars if size == 1 else [a + b for a in chars for b in chars]
        else:
            base = f["name"].partition("(")[0]
            xs = list(dict.fromkeys(
                [*self.known.get(base, ()), *sorted(compared),
                 *self.shaped.get(size, ())]))
            xs = [x for x in xs if isinstance(x, str) and len(x) <= size]
        if not xs:
            return []
        if size <= 2 and (d, f["name"]) in self.probed_all:
            return []
        if size <= 2:
            self.probed_all.add((d, f["name"]))
        rs = judge(self.trials(c, n, [[{"name": f["name"], "value": x}]
                                      for x in xs], saves))
        out = []
        for x in [x for x, r in zip(xs, rs) if r][:3]:
            data = self.encode(f, x)
            if data is None:
                data = x.encode("latin-1", "replace").ljust(size)
            out.append((self.with_bytes(node.wit, src, data),
                        f"{f['name']} = {x!r} (probe)", data))
        return out

    def numeric(self, node, at, why):
        """The decision compares a number that is worked out.  The code
        says which inputs go into it: each is moved, a step at first and
        then as far as the effect of the step says, until the comparison
        goes the other way."""
        e = node.events[at]
        d, o = node.trail[at]
        want = (d, not o)
        st = self.static
        for part in e.get("parts", []):
            g0 = self.gap(node, d, part["n"])
            if g0 is None:
                continue
            names = [part.get("left_field"), part.get("right_field")]
            fids = [loc[0]["id"] for loc in (self.locate(x) for x in names if x)
                    if loc]
            inputs = []
            for _, fid in st.feeders(fids):
                f = self.t.fields[fid]
                if self.t.dims(f):
                    continue
                parts = self.t.elementary(fid) if f["type"] == "group" else [f]
                for x in parts:
                    if self.t.dims(x):
                        continue
                    # (and the times before the last it was filled: in a
                    # loop that adds up what it reads, the last turn may
                    # be the one that ended it and added nothing)
                    for src in self.sources(x["name"], node, at)[:3]:
                        if src not in inputs:
                            inputs.append(src)
            cur, gap = node, g0
            for src in inputs[:16]:
                v = self.number_in(cur.wit, src)
                if v is None:
                    continue
                f = src.f
                unit = 10.0 ** -max(int(f.get("scale") or 0), 0)
                whole = max(int(f.get("digits") or f["size"])
                            - max(int(f.get("scale") or 0), 0), 1)
                found = None
                # a step of one, of ten, of a hundred ...: a year of 1111
                # is no date, one of 2111 is
                for k in range(min(whole, 6)):
                    for sign in (1, -1):
                        step = sign * unit * 10 ** k
                        w2 = self.with_number(cur.wit, src, v + step)
                        if w2 is None:
                            continue
                        n2, dg = self.one(w2, why)
                        if n2 is None:
                            continue
                        if want in n2.trail:
                            return n2
                        g2 = self.gap(n2, d, part["n"])
                        if g2 is not None and g2 != gap:
                            found = (step, g2, n2)
                            break
                    if found:
                        break
                if not found:
                    continue
                step, g2, n2 = found
                # the step moved the gap by so much: the rest at once, and
                # a little either side of that
                per = (g2 - gap) / step
                need = -gap / per
                tries = []
                for extra in (0, 1, -1, 2, -2, 5, -5, 50, -50):
                    x = v + (round(need / unit) + extra) * unit
                    if x not in tries:
                        tries.append(x)
                cands = [(w3, f"{f['name']} = {x:g}") for x, w3 in
                         ((x, self.with_number(cur.wit, src, x))
                          for x in tries) if w3 is not None]
                hit = self.many(cands, want, why)
                if hit is not None:
                    return hit
                if abs(g2) < abs(gap):
                    cur, gap = n2, g2     # nearer: go on from there
        return None

    def keys(self, node, at):
        """The decision depends on which element of a table a SEARCH
        found.  The input that was looked up is given every key the
        table has: [(witness, what was done)]."""
        g = self.g
        out, seen = [], set()
        for e in reversed(node.events[:at + 1]):
            if e.get("stmt") != "WHEN":
                continue
            for part in e.get("parts", []):
                for side, other in (("left", "right"), ("right", "left")):
                    name, key = part.get(side + "_field"), part.get(other + "_field")
                    if not name or not key or "(" not in key or "(" in name:
                        continue
                    base = key.partition("(")[0]
                    src = self.source(name, node, at)
                    if src is None or (name, base) in seen \
                            or self.source(key, node, at) is not None:
                        continue
                    seen.add((name, base))
                    vals = self.column(base)
                    for v in vals:
                        data = v.encode("latin-1", "replace")
                        out.append((self.with_bytes(node.wit, src, data),
                                    f"{name} = {v!r}, a key of {base}"))
        return out

    def digits(self, node, at, pinned):
        """The decision's own inputs with one digit changed.

        Programs take numbers apart (the year of a date, its last two
        digits, a code less ten), and a row of tests on one item (IF it
        is in this range ... IF in that one ...) leaves values that suit
        all of them only far from every value they name.  So each value
        the program compares the item with anywhere, and the one it has,
        is tried with 1, 10, 100 ... more and less: the nearest values
        that differ in one part only.  [(item, [(witness, what)])]"""
        out, seen = [], set()
        for part in node.events[at].get("parts", []):
            for side in ("left", "right"):
                name = part.get(side + "_field")
                if not name or name in pinned or name in seen:
                    continue
                seen.add(name)
                src = self.source(name, node, at)
                if src is None or src.kind == "status":
                    continue
                f = src.f
                numeric = f["type"] == "numeric"
                scale = max(int(f.get("scale") or 0), 0) if numeric else 0
                bases = []
                cur = self.number_in(node.wit, src)
                if cur is not None:
                    bases.append(round(cur * 10 ** scale))
                for v in self.known.get(name.partition("(")[0], ()):
                    x = as_number(v)
                    if x is not None and x >= 0:
                        x = round(x * 10 ** scale)
                        if x not in bases:
                            bases.append(x)
                if not bases:
                    continue
                width = min(f["size"] if not numeric else
                            max(len(str(b)) for b in bases) + 1, 18)
                cands, done = [], set(bases)
                for b in bases:
                    for k in range(width):
                        for v in (b + 10 ** k, b - 10 ** k):
                            if v < 0 or v in done or len(str(v)) > width:
                                continue
                            done.add(v)
                            if numeric:
                                w2 = self.with_number(
                                    node.wit, src, v / 10 ** scale if scale else v)
                            else:
                                w2 = self.with_bytes(
                                    node.wit, src,
                                    str(v).zfill(f["size"]).encode())
                            if w2 is not None:
                                cands.append((w2, f"{name} = {v}, one digit "
                                              f"from {b}"))
                if cands:
                    out.append((name, cands[:DIGITS]))
        return out

    def column(self, base):
        """Every value an item of a table has, as the program starts"""
        if base not in self.columns:
            g = self.g
            vals = []
            if g.scratch is not None:
                with g.lock:
                    try:
                        got = g.scratch.get(base, prog=g.program)
                        seen = set()
                        for x in got:
                            v = x.get("value")
                            if isinstance(v, str) and v not in seen:
                                seen.add(v)
                                vals.append(v)
                    except (CobulError, OSError, KeyError, ValueError):
                        vals = []
            self.columns[base] = vals[:KEYS]
        return self.columns[base]

    # ........................................ towards one outcome

    def bringers(self, node, at):
        """The times before `at` at which a run took a decision under
        which something is given a copy of something (a WHEN of a
        routine that sets items by name): {(decision, which time)}"""
        key = (id(node), at)
        got = self._bring.get(key)
        if got is None:
            st, count, got = self.static, {}, set()
            for x, o in node.trail[:at]:
                n = count.get(x, 0)
                count[x] = n + 1
                if st.brings((x, o)):
                    got.add((x, n))
            if len(self._bring) > 2000:
                self._bring.clear()
            got = self._bring[key] = frozenset(got)
        return got

    def bound(self, node, before):
        """The place in a run that `before` names: (decision, how many
        times it was taken before the time that is meant); the end of
        the run when it is not taken that often.  None for None."""
        if before is None:
            return None
        d, nth = before
        got = sorted([*node.times((d, True)), *node.times((d, False))])
        return got[nth] if len(got) > nth else len(node.trail)

    def achieve(self, node, goal, pinned, depth, why, at=None, before=None,
                keep=frozenset()):
        """Runs like this one in which a decision goes a given way, one
        after the other: whoever asks takes the next when the first is
        no use for what it wanted the decision for.

        The decision is not reached: the innermost decision around it
        that went the wrong way is made to go the other way first.  It
        is reached: its own items are given other values.  A value that
        changes the run without taking the outcome (another check now
        fails, a flag is no longer set) is not thrown away: the same
        goal is pursued in that run, with the item left as it now is.
        Then the inputs a computed number is made of are moved.  Last,
        the earlier decisions that set what this one tests are made to
        go the other way, the nearest first.  And when what would set
        it is under a decision the run did not come to before (a routine
        that sets items by name from what it reads), that decision is
        made to go that way first, before this one.  at: the time the
        decision is taken that is meant (in a loop), else the last.
        before: it has to go that way before another decision's time,
        see bound()."""
        g = self.g
        d, want = goal
        if self.verbose:
            print("  " * (40 - depth), "achieve", goal, "at", at,
                  "before", before, "pinned", sorted(pinned),
                  "left", self.left, flush=True)
        lim = self.bound(node, before)
        if at is None and node.before(goal, lim) is not None:
            yield node
            return
        tr = self.trace is not None
        if tr:
            self.say(depth, f"goal: decision {d} (line {self.lines.get(d)}) "
                     f"{'true' if want else 'false'}"
                     + (f" at {at}" if at is not None else "")
                     + (f", before decision {before[0]}'s time {before[1]}"
                        if before else ""))
        if at is None and any(x == d for x, _ in keep):
            # (the decision was made to go one way for this very
            # purpose: it is not turned back on the way there)
            if tr:
                self.say(depth, "  given up: it is kept as it went")
            return
        if depth <= 0 or self.left <= 0 or time.time() >= g.deadline \
                or self.aim in g.covered:
            if tr:
                self.say(depth, "  given up: " + (
                    "too deep" if depth <= 0 else "no runs left for it"
                    if self.left <= 0 else "no time left"
                    if time.time() >= g.deadline else "taken meanwhile"))
            return
        if at is None:
            b = self.block(node.trail, goal, node.last, keep) if lim is None \
                else self.block(node.trail[:lim], goal, None, keep)
            if b is None:
                if tr:
                    self.say(depth, "  no decision of the run is known to "
                             "lead to it")
                return
            level, at = b
            if level > 0:
                x, o = node.trail[at]
                if tr:
                    self.say(depth, f"  not come to: first decision {x} (line "
                             f"{self.lines.get(x)}) the other way, {level} "
                             f"levels above it")
                for n2 in itertools.islice(self.achieve(
                        node, (x, not o), pinned, depth - 1, why, at=at,
                        keep=keep), 3):
                    if n2 is not node:
                        yield from self.achieve(n2, goal, pinned, depth - 1,
                                                why, before=before, keep=keep)
                return
        key = (goal, at, before, node.wit.key(), frozenset(pinned), keep)
        if key in self.visiting or self.effort <= 0:
            if tr:
                self.say(depth, "  given up: " + (
                    "being worked on already (a circle)"
                    if key in self.visiting else "no effort left for it"))
            return
        if tr:
            self.say(depth, "  " + self.shape(node, at))
        # (a guard against going round in a circle, for as long as
        # this goal is being worked on; and a count of the goals
        # looked at, since those whose runs are known cost no run)
        self.effort -= 1
        self.visiting.add(key)
        try:
            base = tuple(node.trail)
            nth = sum(1 for x in node.trail[:at] if x[0] == d)

            def took(trail):
                """Did that time of the decision go the wanted way?"""
                times = [o for x, o in trail if x == d]
                return len(times) > nth and times[nth] == want

            def place(trail):
                times = [i for i, x in enumerate(trail) if x[0] == d]
                return times[nth] if len(times) > nth else None

            cands = self.changes(node, at, pinned)
            told = self.tell([(w2, how) for w2, how, _, _ in cands], why,
                             goal)
            by_key = {w2.key(): (cov, trail) for w2, _, cov, trail in told}
            hits, moved, inner = [], [], []
            sig0 = parts_sig(node.events[at])
            for w2, how, item, rank in cands:
                got = by_key.get(w2.key())
                if got is None:
                    continue
                cov, trail = got
                if took(trail):
                    hits.append((rank, len(hits), w2))
                    continue
                k = place(trail) if tuple(trail[:at]) == base[:at] else None
                sigs = self.shown[w2.key()][2]
                if k is not None and k < len(sigs) and sigs[k] != sig0:
                    # the same decision, the same way, but its condition came
                    # out differently: one part of several is as wanted now
                    inner.append((-len(sigs[k]), rank, len(inner), w2, item,
                                  k, sigs[k]))
                elif trail != base:
                    lv = (self.block(list(trail), goal) or (99, 0))[0]
                    moved.append((rank, lv, len(moved), w2, item))
            if tr:
                same = sum(1 for w2, _, _, _ in cands
                           if w2.key() in by_key
                           and by_key[w2.key()][1] == base)
                self.say(depth, f"  {len(cands)} values for what it tests: "
                         f"{len(by_key)} run, {len(hits)} took it, "
                         f"{len(inner)} changed its condition, {len(moved)} "
                         f"changed the run elsewhere, {same} changed nothing")
            for _, _, w2 in sorted(hits, key=lambda x: x[:2])[:6]:
                n2 = self.played(w2)
                if n2 is not None:
                    yield n2
            seen_sig = set()
            for _, _, _, w2, item, k, sig in sorted(
                    inner, key=lambda x: x[:3]):
                if sig in seen_sig or len(seen_sig) >= 3:
                    continue
                seen_sig.add(sig)
                n2 = self.played(w2)
                if n2 is None:
                    continue
                self.stats["steps"] += 1
                yield from itertools.islice(self.achieve(
                    n2, goal, {*pinned, item}, depth - 1, why, at=k), 2)
            n2 = self.probed(node, at, why) or self.numeric(node, at, why)
            if n2 is not None and took(n2.trail):
                yield n2

            def all_of(cands):
                """Many values of one kind, on their own account: the
                first runs that take the outcome"""
                cands = [(w2, how) for w2, how in cands
                         if w2.key() not in self.shown]
                if not cands:
                    return
                room, self.left = self.left, len(cands)
                told = self.tell(cands, why, goal)
                self.left = room
                for w2, how, cov, trail in [x for x in told if took(x[3])][:2]:
                    n2 = self.played(w2)
                    if n2 is not None:
                        yield n2

            # its own inputs, one digit from what the program names: once
            # for each item and outcome all this is for
            for name, cands in self.digits(node, at, pinned):
                if (self.aim, goal, name) not in self.swept:
                    self.swept.add((self.aim, goal, name))
                    yield from all_of(cands)
            for _, _, _, w2, item in sorted(moved, key=lambda x: x[:3])[:5]:
                n2 = self.played(w2)
                if n2 is None:
                    continue
                self.stats["steps"] += 1
                k = place(n2.trail)
                for r in itertools.islice(self.achieve(
                        n2, goal, {*pinned, item}, depth - 1, why, at=k), 2):
                    yield r
            def kept(n2, arm):
                """keep, and the time in a run at which an arm was made
                to be taken before this decision"""
                j = n2.before(arm, self.bound(n2, (d, nth)))
                if j is None:
                    return keep
                return keep | {(arm[0], sum(1 for x in n2.trail[:j]
                                            if x[0] == arm[0]))}

            def by(found, other):
                """Go on from the runs in which an earlier decision was
                turned for this one"""
                # (a decision turned so that the item is a copy of
                # something else: what the item was left as before says
                # nothing of what it is now, it may be given a value again)
                free = pinned
                if self.static.brings(other):
                    free = frozenset(pinned) - {
                        self.operand(part, side)[0]
                        for part in node.events[at].get("parts", ())
                        for side in ("left", "right")}
                for n2 in found:
                    if n2 is node:
                        continue
                    self.stats["steps"] += 1
                    if took(n2.trail):
                        yield n2
                        continue
                    # what set the item is changed, the decision still
                    # goes the old way: something else sets it now, or
                    # it has the item and not yet the value
                    k = place(n2.trail)
                    if k is not None:
                        yield from itertools.islice(self.achieve(
                            n2, goal, free, depth - 1, why, at=k,
                            keep=kept(n2, other)), 2)
                    elif n2.before(other, None) is not None:
                        # the other thing is moved now, and with what
                        # it holds the run no longer comes here (it has
                        # no value that passes an earlier test yet): back
                        # to this decision first, with that kept
                        yield from itertools.islice(self.achieve(
                            n2, goal, free, depth - 1, why,
                            keep=kept(n2, other)), 2)
            near = self.culprits(node.trail, at, node.events[at])
            if self.verbose:
                print("  " * (40 - depth), "   set by:",
                      [(j, node.trail[j]) for j in near], flush=True)
            if tr:
                self.say(depth, "  set in this run by: " + (", ".join(
                    f"decision {node.trail[j][0]} (line "
                    f"{self.lines.get(node.trail[j][0])}) at {j}"
                    for j in near[:8]) or "nothing known"))
            room = self.left
            half = self.left = max(room // 2, 1)
            for j in near:
                x, o = node.trail[j]
                yield from by(itertools.islice(self.achieve(
                    node, (x, not o), pinned, depth - 1, why, at=j,
                    keep=keep), 4), (x, not o))
            self.left = room - (half - max(self.left, 0))
            # from here on what brings a value in is left as it is: the
            # records that set items are not made into others
            # (but a decision that gave this very item its copy may go
            # the other way: IF ... MOVE one thing ELSE MOVE another, and
            # only the other thing can be had)
            own = {a[0] for a in self.static.writers(d)}
            keep = keep | {b for b in self.bringers(node, at)
                           if b[0] not in own}
            # what would set what it tests is under a decision the run
            # did not come to before this one: there first, then here
            mine, asked = (d, nth), 0
            if tr:
                ws = self.static.writers(d)
                self.say(depth, f"  could be set under {len(ws)} outcomes: "
                         + ", ".join(
                             f"{a[0]} (line {self.lines.get(a[0])}) "
                             f"{'T' if a[1] else 'F'}"
                             + ("" if node.before(a, at) is None else " taken")
                             + (" copy" if self.static.brings(a) else "")
                             for a in ws[:8]))
            for arm in self.static.writers(d):
                if asked >= WRITERS:
                    break
                if node.before(arm, at) is not None:
                    continue        # taken already: seen above
                asked += 1
                yield from by(itertools.islice(self.achieve(
                    node, arm, pinned, depth - 1, why, before=mine,
                    keep=keep), 2), arm)
            # ... and the decisions it is only somewhere inside of
            for j in self.culprits(node.trail, at, node.events[at],
                                   wide=True):
                x, o = node.trail[j]
                yield from by(itertools.islice(self.achieve(
                    node, (x, not o), pinned, depth - 1, why, at=j,
                    keep=keep), 2), (x, not o))
            # which element of a table a SEARCH found: every key there is,
            # once for the outcome all this is for
            if (self.aim, goal) not in self.swept and self.static.looked_up(d):
                self.swept.add((self.aim, goal))
                yield from all_of(self.keys(node, at))
        finally:
            self.visiting.discard(key)

    def again(self, node, at, why):
        """Once more round a loop that a run left at its decision
        number `at`.  A loop mostly ends on what the last READ or CALL
        in it gave back (no more records): each thing the run asked of
        the outside in the loop's last round is given each other result.
        The runs in which the loop went on, as nodes."""
        a, o = node.trail[at]
        before = [i for i in range(at) if node.trail[i][0] == a]
        lo = node.ext[before[-1]] if before else 0
        cands = []
        for k in range(lo, min(node.ext[at], len(node.externals))):
            x = node.externals[k]
            more = [{"status": "00"}] if x["_op"] == "file" else []
            for r in more + self.g.results_to_try(
                    x["_cmd"], x.get("arg_fields") or []):
                what = list(r.get("fields", r).items())[-1]
                cands.append((self.with_result(node.wit, node, k, r),
                              f"{x['_cmd'].split('(')[0].strip()} "
                              f"({what[0]} {what[1]!r}), for one more round"))
        nth = len(before)
        out = []
        for w2, how, cov, trail in self.tell(cands, why):
            times = [x[1] for x in trail if x[0] == a]
            if len(times) > nth and times[nth] != o and len(out) < 2:
                n2 = self.played(w2)
                if n2 is not None:
                    out.append(n2)
        return out

    def handles(self, node, at):
        """How many of the items that a run's decision `at` tests, or
        that the earlier decisions which set them test, are inputs of
        that run"""
        n = 0
        for j in [at, *self.culprits(node.trail, at)[:6]]:
            seen = set()
            for part in node.events[j].get("parts", []):
                for side in ("left", "right"):
                    name, item, some = self.operand(part, side)
                    if name and name not in seen:
                        seen.add(name)
                        n += self.source(item, node, j, some) is not None
        return n

    def pursue(self, target, budget):
        """Towards one outcome, from the known runs nearest to it.  True
        when it was taken.

        In a loop a decision is taken many times.  The outcome may be
        had by changing any of those times, or by getting the decision
        looked at once more: by making an arm around it go the right way
        at a time when it did not."""
        g = self.g
        self.left = budget
        self.effort = budget * 6
        self.visiting = set()
        d, want = target
        why = f"towards decision {d} {'true' if want else 'false'}"
        near = []
        # (the runs at the nearest level, and those one level further)
        level, some = self.near(target)
        pool = list(some)
        if level is not None:
            # ... and a few that went wrong at each decision further up:
            # in a row of tests that each end the paragraph (IF it is of
            # this year, do that and leave), the last one's other way is
            # one value away from the run that took the first
            for far, (a, o) in enumerate(self.static.above(d)[level:level + 60]):
                pool += [n for n in self.went.get((a, not o), ())[
                    :200 if far < 2 else 2] if n not in pool]
        for node in pool:
            b = self.block(node.trail, target, node.last)
            if b is not None:
                near.append((b[0], -(node.wit.id if node.wit.id is not None
                                     else len(near)), node))
        # (runs that are further in and end before they get there: see
        # inside())
        depth, arm, ends = self.inside(target, level)
        # (not those that an arm still nearer keeps out: they are among
        # the others.  One that last left a loop around all this is
        # none of those: it was in.)
        ends = [n for n in ends if (self.block(n.trail, target, n.last)
                                    or (depth + 1,))[0] > depth]
        if os.environ.get("COBUL_INSIDE_ONLY") and ends:
            near = []               # (for the tests: from those alone)
        if not near and not ends:
            return False
        self.stats["pursuits"] += 1
        self.aim = target
        near.sort(key=lambda x: x[:2])
        # the nearest runs, and one for each decision that blocks it in
        # some run: what is easy from one of them is hard from another
        todo, kinds = [node for _, _, node in near[:2]], set()
        for _, _, node in near:
            b = self.block(node.trail, target, node.last)
            kind = node.trail[b[1]]
            if kind not in kinds and len(kinds) < 40:
                kinds.add(kind)
                if node not in todo:
                    todo.append(node)
        # ... and the runs in which most of what the blocking decision
        # tests, or of what the decisions that set it test, is an input:
        # the same paragraph is come to with a screen read and without
        best = {}
        for level, _, node in near[:40]:
            b = self.block(node.trail, target, node.last)
            n = self.handles(node, b[1])
            key = (node.trail[b[1]], n)
            if n and key not in best:
                best[key] = (level, -n, len(best), node)
        for _, _, _, node in sorted(best.values(), key=lambda x: x[:3])[:4]:
            if node not in todo:
                todo.insert(min(len(todo), 1), node)
        # a pursuit that failed starts the next time from the runs it
        # did not get to: what the first of them used up the others
        # did not have
        began = self.began.setdefault(target, set())
        todo = [n for n in todo if n.wit.key() not in began] \
            + [n for n in todo if n.wit.key() in began]
        if ends:
            # (first: they are nearer than any of the others)
            self.stats["inside"] = self.stats.get("inside", 0) + 1
            todo = [n for n in ends if n.wit.key() not in began] + todo \
                + [n for n in ends if n.wit.key() in began]
        done = 0
        while todo and done < 14 and target not in g.covered \
                and self.left > 0 and time.time() < g.deadline:
            node = todo.pop(0)
            began.add(node.wit.key())
            done += 1
            points = []
            own = [i for i, x in enumerate(node.trail) if x == (d, not want)]
            if any(node is n for n in ends):
                # The run ends before it comes to anything around the
                # outcome: the decisions it made on its way out, the
                # other way.  (Each may have gone both ways in other
                # runs: here is where it has to.)
                # (those right after the arm it took, then its last: what
                # takes it away comes after the arm, and what a program
                # does last of all is often the same for every run)
                i0 = max((i for i, x in enumerate(node.trail) if x == arm),
                         default=-1)
                rest = list(enumerate(node.trail))[i0 + 1:]
                points = [((x, not o), i) for i, (x, o) in dict.fromkeys(
                    [*rest[:6], *reversed(rest[-6:])])]
            elif not own:
                points.append((target, None))
            for i in reversed(own[-3:]):
                points.append((target, i))
            for a, o in self.static.above(d)[:2]:
                wrong = [i for i, x in enumerate(node.trail) if x == (a, not o)]
                for i in wrong[-4:]:
                    points.append(((a, o), i))
            # once more round a loop it is in: what the decision tests may
            # be set in one round and looked at in the next (a switch that
            # says "not the first record any more")
            rounds = set()
            for a, o in self.static.above(d):
                if a in self.static.loops:
                    ends = [i for i, x in enumerate(node.trail)
                            if x == (a, not o)]
                    if ends and ((a, o), ends[-1]) not in points:
                        points.append(((a, o), ends[-1]))
                        rounds.add(ends[-1])
            # each way in gets a little first, so that the first cannot
            # use up what the others need; then, when none got anywhere,
            # each gets a share of all that is left
            fresh = []
            for deep in (False, True):
                share = max(self.left // max(len(points) * (1 if deep else 3),
                                             1), 30)
                for goal, at in points:
                    room = self.left
                    if at in rounds:
                        # the cheap way to one more round first
                        got = [] if deep else self.again(node, at, why)
                        if self.verbose:
                            print("  again at", at, "->", len(got), "runs",
                                  "left", self.left, flush=True)
                        fresh += got
                        if got or target in g.covered:
                            continue
                    room = self.left
                    self.left = min(room, share)
                    for r in itertools.islice(self.achieve(
                            node, goal, frozenset(), 40, why, at=at), 3):
                        if target in g.covered:
                            break
                        # a run that got an arm around the target right,
                        # or changed how the target's decision is come
                        # to, is a place to go on from
                        if r is not node \
                                and tuple(r.trail) != tuple(node.trail):
                            fresh.append(r)
                    self.left = room - (min(room, share) - max(self.left, 0))
                    if target in g.covered or self.left <= 0 \
                            or time.time() >= g.deadline:
                        break
                if fresh or target in g.covered or self.left <= 0 \
                        or time.time() >= g.deadline:
                    break
            if not fresh and target not in g.covered \
                    and time.time() < g.deadline:
                # nothing got on from this run.  The decision it is
                # stopped at, with one digit changed in what it tests:
                # in a row of tests on one number (IF it is of this
                # year, do that and leave) the values that pass them all
                # are far from every value they name, and the steps
                # above go from one test to the next and never there.
                # Once for the outcome and the decision.
                b = self.block(node.trail, target, node.last)
                if b is not None and b[0] > 0:
                    x, o = node.trail[b[1]]
                    for name, cands in self.digits(node, b[1], frozenset()):
                        if (target, (x, not o), name) in self.swept:
                            continue
                        self.swept.add((target, (x, not o), name))
                        cands = [c for c in cands
                                 if c[0].key() not in self.shown]
                        room, self.left = self.left, len(cands)
                        self.tell(cands, why)
                        self.left = room
                        if target in g.covered:
                            break
            # what was just made on purpose is gone on from first
            if self.verbose:
                print("  node done:", len(fresh), "to go on from; left",
                      self.left, "effort", self.effort, flush=True)
            todo[:0] = fresh
        self.aim = None
        self.absorb(g.deadline)
        if target in g.covered:
            self.stats["taken"] += 1
        return target in g.covered

    def blockers(self):
        """Why the outcomes that are left are left: for each, the kind
        of thing the nearest run is stopped by.  Counted in the log and
        written to blocked.jsonl, for whoever improves the search."""
        g, st = self.g, self.static
        kinds, rows, at_one, seen = {}, [], {}, {}
        # (it is a summary: not for long)
        until = time.time() + min(60.0, 0.03 * self.seconds)
        for target in self.open_targets():
            best = None
            level, some = self.near(target, 1)
            if some:
                b = self.block(some[0].trail, target, some[0].last)
                best = (b[0], b[1], some[0])
            if best is None:
                kind, row = "no run comes to a decision around it", {}
            else:
                level, at, node = best
                # (thousands of them may wait at the same decision of
                # the same run: looked at once)
                got = seen.get((id(node), at))
                if got is None and time.time() < until:
                    got = seen[(id(node), at)] = self.stopped_by(node, at)
                kind, row = got or ("not looked at", {})
                row = {"level": level, **row}
                if "at_decision" in row:
                    k2 = (row["at_decision"], row.get("line"))
                    at_one[k2] = at_one.get(k2, 0) + 1
            kinds[kind] = kinds.get(kind, 0) + 1
            rows.append({"decision": target[0], "outcome": target[1],
                         "blocked_by": kind, **row})
        with open(g.out / "blocked.jsonl", "w") as f:
            for row in rows:
                f.write(json.dumps(row) + "\n")
        if rows:
            g.log(f"direct: {len(rows)} outcomes left open; what stops the "
                  f"nearest run (details in blocked.jsonl):")
            for kind, n in sorted(kinds.items(), key=lambda x: -x[1]):
                g.log(f"direct:   {n:5d}  {kind}")
            for (d, line), n in sorted(at_one.items(), key=lambda x: -x[1])[:5]:
                if n >= 10:
                    g.log(f"direct:   {n:5d}  of them wait for decision {d} "
                          f"(line {line}) to go the other way")
                    g.log(f"direct:          {self.like.get(d, '')}")
            # ... and when runs did get past the decision most wait
            # for: where those runs end.  (What is behind it is still
            # counted to it when nothing says which later decision keeps
            # a run from going on: a paragraph left, the program ended.)
            for (d, line), n in sorted(at_one.items(), key=lambda x: -x[1])[:1]:
                past = [x for o in (True, False) for x in self.went.get((d, o), ())]
                both = {o for o in (True, False) if (d, o) in g.covered}
                if n >= 10 and len(both) == 2:
                    ends = {}
                    for node in past:
                        if node.trail:
                            ends[node.trail[-1]] = ends.get(node.trail[-1], 0) + 1
                    g.log(f"direct:          decision {d} has gone both ways; "
                          f"the runs that come to it end at: " + ", ".join(
                              f"decision {x} (line {self.lines.get(x)}) "
                              f"{'true' if o else 'false'} ({k} runs)"
                              for (x, o), k in sorted(
                                  ends.items(), key=lambda v: -v[1])[:6]))
                    # ... and what the decisions are like at which the
                    # runs that got past it end (the next ones to turn)
                    shown = 0
                    for (x, o), k in sorted(ends.items(), key=lambda v: -v[1]):
                        if x == d or (x, not o) in g.covered or shown >= 3:
                            continue
                        node = next(n for n in past if n.trail
                                    and n.trail[-1] == (x, o))
                        shown += 1
                        try:
                            g.log(f"direct:          decision {x} (line "
                                  f"{self.lines.get(x)}): "
                                  + self.shape(node, len(node.trail) - 1))
                            self.explain((x, not o), 25)
                        except Exception as err:
                            g.log(f"direct: its steps are not said: "
                                  f"{type(err).__name__}: {err}")
            # the one most of them wait for, once more, with its steps
            # (COBUL_DIRECT_LOG: the three most waited for, however few)
            every = bool(os.environ.get("COBUL_DIRECT_LOG"))
            top = sorted(at_one.items(), key=lambda x: -x[1])[:3 if every
                                                               else 1]
            for (d, line), n in top:
                if n >= 10 or every:
                    for o in (True, False):
                        if (d, o) not in g.covered and (
                                d, o) not in (g.unreachable or ()):
                            try:
                                self.explain((d, o))
                            except Exception as x:
                                g.log(f"direct: its steps are not said: "
                                      f"{type(x).__name__}: {x}")

    def stopped_by(self, node, at):
        """(the kind of thing a run's decision is stopped by, details)"""
        st = self.static
        e = node.events[at]
        names, inputs, tables = [], 0, 0
        for part in e.get("parts", []):
            for side in ("left", "right"):
                name, item, some = self.operand(part, side)
                if name and name not in names:
                    names.append(name)
                    inputs += bool(self.sources(item, node, at, some))
                    tables += "(" in name and ":" not in name
        fids = set(st.fields_of.get(e["id"], ()))
        if not e.get("parts"):
            kind = "the condition of a statement (AT END, INVALID " \
                   "KEY ...) or one with nothing to compare"
        elif inputs:
            kind = "an input: no value tried was the one"
        elif tables:
            kind = "an element of a table that is not traced to an input"
        elif self.culprits(node.trail, at, e) or st.writers(e["id"]):
            kind = "an item that other decisions set (a switch, a code, " \
                   "an item set by name)"
        elif any(self.source(self.t.fields[f]["name"], node, at)
                 for _, f in st.feeders(fids)):
            kind = "a value worked out from inputs"
        else:
            kind = "an item of unknown origin"
        ws = st.writers(e["id"])
        try:
            self.like[e["id"]] = self.shape(node, at)
        except Exception as x:      # (a description: not worth a failure)
            self.like[e["id"]] = f"not described ({type(x).__name__}: {x})"
        return kind, {"at_decision": e["id"],
                      "line": e.get("at", {}).get("line"), "items": names,
                      "writers": len(ws), "like": self.like[e["id"]]}

    def shape(self, node, at):
        """What a decision of a run is like, without its names: for
        whoever improves the search from a log that cannot be shown."""
        st = self.static
        e = node.events[at]
        tests = []
        for part in e.get("parts", []):
            sides = []
            for side in ("left", "right"):
                name, item, some = self.operand(part, side)
                if not name:
                    v = part.get(side)
                    sides.append("-" if v is None else
                                 f"literal({len(str(v))})")
                    continue
                loc = self.locate(item)
                f = loc[0] if loc else {}
                srcs = self.sources(item, node, at, some)
                recs = [x for x in st.recipes().get(loc[1]["id"], ())
                        if x[0] <= loc[2] and loc[2] + f.get("size", 0) <= x[1]
                        ] if loc else []
                kinds = {}
                for s in srcs:
                    kinds[s.kind] = kinds.get(s.kind, 0) + 1
                sides.append(
                    f"{f.get('type', '?')}({f.get('size', '?')})"
                    + ("[part]" if some else "")
                    + (f" in {loc[1].get('storage', '?')}" if loc else "")
                    + (f" level {f.get('level')}" if f.get("level") else "")
                    + f" sources {kinds or 'none'}"
                    + (f" recipes {len(recs)} ({sum(1 for x in recs if x[3])}"
                       f" with a value, {sum(1 for x in recs if x[4] is not None)}"
                       f" after a read)" if recs else ""))
            tests.append(f"[{sides[0]}] {part.get('op')} [{sides[1]}] "
                         f"is {part.get('result')}")
        if not tests:
            tests = [f"a statement's condition ({e.get('stmt', '?')})"]
        ws = st.writers(e["id"])
        return ("; ".join(tests) + f" | set in this run by "
                f"{len(self.culprits(node.trail, at, e))} decisions, could be "
                f"under {len(ws)} ({sum(1 for a in ws if st.brings(a))} with "
                f"a copy, {sum(1 for a in ws if node.before(a, at) is not None)}"
                f" taken before) | the run: {len(node.externals)} things "
                f"asked, {len(node.trail)} decisions, this one at {at}")

    def say(self, depth, text):
        if self.trace is not None and len(self.trace) < 400:
            self.trace.append("  " * max(0, 40 - depth) + text)

    def diagnose(self, w, target, most=60, say=print):
        """Why a witness's run does not take an outcome, for whoever
        improves the search: the time of the decision that is used, where
        the run had what it tests from, and every change the search
        would make for it, with where its run first differs."""
        g = self.g
        d, want = target
        # (the time runs that do not end get: as in a search of 25 minutes)
        self.seconds = max(self.seconds, 1500.0)
        r = self.play(w)
        node = self.as_node(w, r.events, r.externals)
        at = next((i for i in range(len(node.trail) - 1, -1, -1)
                   if node.trail[i] == (d, not want)), None)
        say(f"run: {len(node.trail)} decisions, {len(node.externals)} things "
            f"asked; {(d, want) in set(node.trail) and 'takes it' or 'does not take it'}")
        for k, x in enumerate(node.externals):
            res = x.get("result") or {}
            say(f"  asked {k}: {x.get('_cmd', '').strip()}"
                + (f" from {x['_from']}" if x.get("_from") else "")
                + f" -> status {res.get('status', '-')}, gives "
                + (", ".join(self.t.fields[int(f[1:])]["name"]
                             if f.startswith("#") and f[1:].isdecimal() else f
                             for f in (res.get("fields") or {})) or "nothing"))
        if at is None:
            b = self.block(node.trail, target, node.last)
            if b is None:
                say(f"decision {d} is not come to, and no decision of the "
                    f"run is known to lead to it")
                return
            x, o = node.trail[b[1]]
            say(f"decision {d} is not come to: decision {x} (line "
                f"{self.lines.get(x)}) went {o} at {b[1]}, {b[0]} levels "
                f"above it; that one instead")
            at, d, want = b[1], x, not o
        e = node.events[at]
        say(f"decision {d} (line {self.lines.get(d)}) at {at}: "
            + json.dumps(e.get("parts"))[:400])

        def field(fid):
            f = self.t.fields[fid] if fid is not None else None
            return f["name"] if f else "?"
        for part in e.get("parts", []):
            for side in ("left", "right"):
                name, item, some = self.operand(part, side)
                if not name:
                    continue
                srcs = self.sources(item, node, at, some)
                say(f"  {name}: {len(srcs)} places it is had from")
                for s in srcs[:8]:
                    x = node.externals[s.k] if s.k is not None \
                        and s.k < len(node.externals) else {}
                    say(f"    {s.kind} k={s.k} ({x.get('_cmd', '-').strip()}"
                        f"{' from ' + str(x['_from']) if x.get('_from') else ''})"
                        f" lag={s.lag} "
                        + ", ".join(f"{field(fid)}[{fo}:{fo + ln}]"
                                    for fid, fo, do, ln, size in s.pieces)
                        + ("" if not s.fixed else " | record says " + ", ".join(
                            f"{field(p[0][0])}={v!r}" for p, v in s.fixed))
                        + ("" if not s.parts else f" | {len(s.parts)} parts"))
        cands = self.changes(node, at)
        say(f"changes: {len(cands)} (the first {min(most, len(cands))} run)")
        base = list(node.trail)
        wits = [w2 for w2, _, _, _ in cands[:most]]
        self.notes = []
        digests = self.plays(wits)
        notes, self.notes = self.notes, None
        shown = 0
        for (w2, how, item, rank), dg in zip(cands[:most], digests):
            trail = [tuple(x) for x in dg.get("trail", ())]
            if not dg.get("end"):
                verdict = "the run does not end"
            elif (d, want) in set(trail):
                verdict = "TAKES IT"
            else:
                j = next((i for i, (a, b) in enumerate(zip(base, trail))
                          if a != b), min(len(base), len(trail)))
                if j >= len(base) and j >= len(trail):
                    verdict = "changes nothing"
                elif j <= at:
                    x = trail[j] if j < len(trail) else None
                    verdict = (f"differs first at {j}: decision "
                               f"{base[j][0] if j < len(base) else '-'} (line "
                               f"{self.lines.get(base[j][0]) if j < len(base) else '-'})"
                               f" went {x[1] if x else 'nowhere'} instead of "
                               f"{base[j][1] if j < len(base) else '-'}")
                else:
                    verdict = f"same up to the decision, which still goes {not want}"
                # where the run went then: whether it came to the
                # decision at all, what the decision tested there, and
                # the last it did
                came = [o for x, o in trail if x == d]
                verdict += (f"; the run: {len(trail)} decisions, "
                            f"{len(dg.get('externals', ()))} things asked; ")
                if came:
                    verdict += (f"comes to the decision {len(came)} times, "
                                f"going {sorted(set(came))}")
                    if shown < 2:
                        shown += 1
                        _, r2 = g.play(w2)
                        e2 = next((e for e in reversed(r2.events)
                                   if e.get("ev") == "decision"
                                   and e.get("id") == d), None)
                        if e2 is not None:
                            verdict += (", testing "
                                        + json.dumps(e2.get("parts"))[:240])
                else:
                    verdict += "never comes to the decision"
                verdict += "; its last decisions: " + ", ".join(
                    f"{x} (line {self.lines.get(x)}) {o}"
                    for x, o in trail[-3:])
            say(f"  {how[:90]} -> {verdict}")
        if notes:
            say("runs that did not end, and what was done:")
            # (the same line again and again once, with how often)
            lines = []
            for line in notes:
                if lines and lines[-1][0] == line:
                    lines[-1][1] += 1
                else:
                    lines.append([line, 1])
            for line, n in lines[:70]:
                say("  " + line[:300] + (f"  (x{n})" if n > 1 else ""))

    def explain(self, target, seconds=40):
        """One pursuit of an outcome once more, with what was done on
        the way in the log (no names: decisions by number and line).
        It is for the log only, after the search: a small part of the
        time that had."""
        g = self.g
        was = g.deadline
        g.deadline = time.time() + min(seconds, max(0.02 * self.seconds, 2.0))
        self.trace = []
        try:
            r0 = self.stats["runs"]
            ok = self.pursue(target, PER_TARGET)
            lines = self.trace
        finally:
            self.trace = None
            g.deadline = was
        g.log(f"direct: decision {target[0]} (line "
              f"{self.lines.get(target[0])}) to go "
              f"{'true' if target[1] else 'false'}, once more: "
              f"{'taken' if ok else 'not taken'}, "
              f"{self.stats['runs'] - r0} runs")
        # (the same lines again and again say nothing more)
        seen, shown = {}, 0
        for line in lines:
            key = line.strip()
            seen[key] = seen.get(key, 0) + 1
            if seen[key] == 1 and shown < 70:
                shown += 1
                g.log("direct:  " + line[:600])
        again = sum(n - 1 for n in seen.values())
        if again or len(seen) > shown:
            g.log(f"direct:  ... {len(seen) - shown} more steps, "
                  f"{again} repeats of steps above")

    def pursuits(self, failed, seconds):
        """Pursuits for a while: the outcomes nearest to a known run
        first, of those the ones that open most, those that failed
        before last.  (was one taken?, were all of them tried?)"""
        g = self.g
        until = min(g.deadline, time.time() + seconds)
        ranked = []
        for t in self.open_targets():
            lv = self.near(t, 1)[0]
            if lv is not None:
                # (what opens nothing more is left to the list, which
                # turns such decisions one by one anyway)
                wt = self.weigh(t)
                ranked.append((failed.get(t, 0), 0 if wt else 1, lv, -wt, t))
        ranked.sort()
        got, done = False, True
        for fails, _, _, _, t in ranked:
            if time.time() >= until:
                done = False        # the time was up before all were tried
                break
            if t in g.covered:
                continue
            # what is behind a decision whose own pursuit failed waits
            # for it: thousands of outcomes may be behind one decision,
            # and each would fail at it once more, at the cost of a pursuit
            firsts = self.firsts(t)
            if firsts and all(x != t and x not in g.covered
                              and failed.get(x, 0) > fails for x in firsts):
                failed[t] = fails + 1
                self.stats["waiting"] = self.stats.get("waiting", 0) + 1
                continue
            t0, r0 = time.time(), self.stats["runs"]
            # (once more goes further: the runs it made before cost
            # nothing now, and what it gave up for want of effort is
            # where it has to go on.  And it has more time then: runs
            # that do not end take a hundred times that of others, and
            # one pursuit with so many of them had the rest of the round)
            was, g.deadline = g.deadline, min(
                g.deadline, t0 + seconds / 2 * (1 + min(fails, 15)))
            try:
                ok = self.pursue(t, PER_TARGET * (1 + min(fails, 3)))
            finally:
                g.deadline = was
            if os.environ.get("COBUL_DIRECT_LOG"):
                g.log(f"direct: pursuit of {t}: {'taken' if ok else 'not'} "
                      f"in {time.time() - t0:.1f}s, "
                      f"{self.stats['runs'] - r0} runs")
            if ok:
                got = True
            else:
                failed[t] = fails + 1
        return got, done

    def firsts(self, target):
        """The outcomes that have to be taken first for this one, in the
        runs nearest to it: the decisions around it that went the other
        way there.  Empty when a run comes to its own decision."""
        out = set()
        for node in self.near(target, 5)[1]:
            b = self.block(node.trail, target, node.last)
            if b is None:
                continue
            if b[0] == 0:
                return set()
            x, o = node.trail[b[1]]
            out.add((x, not o))
        return out

    def open_targets(self):
        g = self.g
        never = g.unreachable or ()
        out = []
        for d in self.t.decisions:
            if not g.is_goal(d["id"]):
                continue        # (run and turned, not aimed at)
            for o in (True, False):
                if (d["id"], o) not in g.covered and (d["id"], o) not in never:
                    out.append((d["id"], o))
        return out

    # --------------------------------------------------------- loop

    def steered(self, seconds):
        """Runs that choose each record when it is read (steer.py), for
        as long as they show something new: each is a witness as any
        other, run whole and kept when it does."""
        from steer import Steer
        from witgen import Witness
        g = self.g
        st, until, idle = Steer(self), time.time() + seconds, 0
        while time.time() < until and idle < 3:
            results, ended = st.run(until)
            self.stats["steer_runs"] = self.stats.get("steer_runs", 0) + 1
            kept = None
            if ended:
                w = Witness(origin="each record chosen as it was read")
                w.results = results
                self.stats["runs"] += 1
                dg = self.plays([w])[0]
                if dg.get("end") and g.shows_new(dg):
                    kept = g.consider(w, dg, w.origin, how="direct")
            if kept is None:
                idle += 1
            else:
                idle = 0
                self.stats["steer_kept"] = self.stats.get("steer_kept", 0) + 1
        self.stats["steer_copies"] = st.copies

    def run(self, seconds):
        if self.begin(seconds):
            self.turns()
            self.end()

    def begin(self, seconds):
        """The first run, with nothing set.  Is there a run to go on
        from?"""
        g = self.g
        g.deadline = g.t0 + seconds
        self.seconds = max(float(seconds), 1.0)
        self.left = 0
        from witgen import Witness
        zero = Witness(origin="nothing set")
        _, r = g.play(zero)
        if r.end is None:
            g.first_run(seconds)        # (the solver's, when there is one)
        g.consider(zero, r, "nothing set", how="direct")
        if not g.witnesses and r.end is None:
            # (it is given an end as any other run that does not end)
            if os.environ.get("COBUL_DIRECT_LOG"):
                self.notes = []
            dg = self.plays([zero])[0]
            if self.notes is not None:
                for line in self.notes[:80]:
                    g.log("note: " + line[:300])
                self.notes = None
            if dg.get("end"):
                g.consider(zero, dg, "nothing set, and what ends its loop",
                           how="direct")
        if os.environ.get("COBUL_STEER") and g.files \
                and "accept" not in g.ops:
            self.steered(min(seconds * 0.15, 240.0))
        if not g.witnesses:
            g.log(f"direct: the run with nothing set does not end "
                  f"({r.error or 'too many events'}), and no other is known")
            return False
        return True

    def turns(self):
        """The search, until g.deadline or until nothing is left to do.
        (It may be called again, with a later deadline: what it tried
        is kept, and witnesses another search found since are gone on
        from as its own.)"""
        g = self.g
        # In turns: the list for a while (first what opens most), then
        # pursuits for a while (the nearest, and of those what opens
        # most).  A program may have thousands of decisions that are
        # each turned by one value (a routine that sets items by name:
        # a WHEN for each) and get on only by pursuits: neither waits
        # for the other to be done.
        failed = self.failed
        turn = max(10.0, min(120.0, self.seconds / 25))
        idle = 0
        while time.time() < g.deadline and self.open_targets():
            before = len(g.covered)
            more = self.sweep(only_new=True, seconds=turn)
            took, all_of_them = self.pursuits(failed, turn)
            if len(g.covered) > before:
                idle = 0
                continue
            if more or not all_of_them:
                continue            # neither is done with
            # neither got anything: what is left on the list (changes
            # for outcomes that are taken already may show others)
            self.sweep(seconds=turn)
            if len(g.covered) > before:
                idle = 0
                continue
            # the list is empty and every pursuit was tried and failed,
            # twice over: that is all there is to do
            idle += 1
            if idle >= 2 and not self.heap and not self.pending:
                if not self.longer():
                    break
                if len(g.covered) > before:
                    idle = 0

    def end(self):
        """What the search has to say when it is over"""
        g = self.g
        wrong = sorted(set(g.unreachable or ()) & g.covered)
        if wrong:
            g.log(f"unreachable: WRONG, so nothing of it is believed: taken "
                  f"although shown impossible: {wrong[:8]}")
            g.unreachable = None
        self.stats["stuck_s"] = round(self.stuck_secs)
        self.stats["pair_s"] = round(self.pair_secs)
        self.stats["range_s"] = round(self.range_secs)
        if self.ranges:
            # the ranges of the inputs of each decision that were worked
            # out: for whoever wants values at their ends
            with open(g.out / "ranges.jsonl", "w") as f:
                for (dec, way_), boxes in sorted(self.ranges.items()):
                    f.write(json.dumps({
                        "decision": dec, "outcome": way_,
                        "line": self.lines.get(dec), "boxes": boxes}) + "\n")
        self.stats["probe_s"] = round(self.probe_secs)
        g.log(f"direct: {self.stats}")
        try:
            self.blockers()
        except Exception as e:      # (a summary: never in the way of the result)
            g.log(f"direct: what stops the rest is not said: "
                  f"{type(e).__name__}: {e}")
