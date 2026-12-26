#!/usr/bin/env python3
"""Runs followed over the statement list, their inputs known and unknown
at once; and a search made of that.

    witgen.py --source PROG.cbl ... --method follow
    witgen.py --source PROG.cbl ... --method follow --follow-from found/witnesses.jsonl
    witgen.py --source PROG.cbl ... --follow 20 --follow-from found/witnesses.jsonl

solve.py goes through the whole program with the inputs unknown, every
path at once; that does not fit a large program.  Here one witness's run
is gone through again by the same machine (solve.Machine), and at every
decision it goes the way the witness's own inputs make it go: nothing is
forked.  Every input byte is a variable and has its value in this run
beside it.  What comes out is the condition of every decision of the
run in terms of the input bytes: for decision k, inputs that keep the
decisions before it as they went and turn it are what satisfies

    c1 and c2 and ... and c(k-1) and not ck

The size is that of the run, not of the program.  An item set to a
literal under a simple test is "this if the test held, else that" (both
sides of such a test are run and joined), so a decision on such an item
is one on what the test read.

Asker has the questions of one followed run (the decision by itself;
the decision with the path kept).  Search is --method follow: every
decision of a run with a way no run has gone is asked and its answer
run, and a run that shows something new is followed in its turn.

--follow N is the measurement this began as: the N witnesses that take
most of what is asked for, and for each whether the model made the
run's decisions (it is another reading of the program, and may differ
from it), how long that took, how many decisions depend on inputs and on
what kind, how many could be turned, and how many of the answers, run
for real, turned their decision with those before it as they were.
Numbers and lines only; nothing is added to the witnesses.
"""
from __future__ import annotations

import bisect
import collections
import heapq
import os
import time
import weakref

import accept as A
import files as F
import kept
import solve
import terms as T
from terms import N, known

Split, Unsupported, State = solve.Split, solve.Unsupported, solve.State


def node_value(n, g):
    op, a = n.op, n.a
    if op == "pick":
        return g(a[1]) if g(a[0]) else g(a[2])
    if op == "and":
        return g(a[0]) and g(a[1])
    if op == "or":
        return g(a[0]) or g(a[1])
    if op == "not":
        return not g(a[0])
    if op in ("eq", "="):
        return g(a[0]) == g(a[1])
    if op in ("lt", "<"):
        return g(a[0]) < g(a[1])
    if op == "within":
        return any(p <= g(a[0]) <= q for p, q in a[1])
    if op == "upper":
        return T.upper(g(a[0]))
    if op == "lower":
        return T.lower(g(a[0]))
    if op == "swap":
        return T.swap(g(a[0]), a[1], a[2])
    if op == "digit":
        return g(a[0]) & 15
    if op == "digit_char":
        return 48 + (g(a[0]) & 15)
    if op == "sign_char":
        return (0x70 if g(a[0]) else 0x30) + g(a[1])
    if op == "high":
        return g(a[0]) >> 4
    if op == "nibbles":
        return g(a[0]) << 4 | g(a[1])
    if op == "number":
        r = 0
        for d in a[0]:
            r = r * 10 + g(d)
        return r
    if op == "binary":
        return int.from_bytes(bytes(g(b) for b in a[1]), "big", signed=a[0])
    if op == "minus":
        return -g(a[0])
    if op in ("+", "-", "*", "/", "%"):
        return T.math(op, g(a[0]), g(a[1]))
    if op == "digit_of":
        return T.digit_of(g(a[0]), a[1])
    if op == "byte_of":
        return T.byte_of(g(a[0]), a[1], a[2])
    if op == "opaque":
        o = T.Opaque.made[a[0]]
        return o(bytes(g(x) & 255 for x in o.inputs))[a[1]]
    raise ValueError(op)


class Departed(Exception):
    """The model is at a decision the run did not make there: from here
    on it is not this run that is followed"""


class Concrete(State):
    """The storage of a followed run with every byte as the run has it.
    A statement done on it is done as the runtime does it (solve.py
    asks the runtime where all it needs is known); what it writes is
    kept here and not in the run's storage."""
    __slots__ = ("m", "s", "put")

    def __init__(self, m, s):
        super().__init__(True, s.mem, {}, s.jumped)
        self.m, self.s, self.put = m, s, {}

    def read(self, base, off, size):
        ev, put = self.m.ev, self.put.get(base, {})
        return [put[i] if i in put else ev(b) & 255
                for i, b in enumerate(self.s.read(base, off, size), off)]

    def write(self, base, off, data):
        self.s.read(base, off, len(data))
        put = self.put.setdefault(base, {})
        for i, b in enumerate(data, off):
            if not isinstance(b, int):
                raise Unsupported("not a byte")
            put[i] = b


class Follow(solve.Machine):
    # (a run is followed for as many rounds of a loop as it makes: what
    # ends the following is its time)
    rounds = 10_000_000

    def __init__(self, program, start, results, entry=(), real=None):
        """entry: the items a run may be started with, as inputs:
        (name, item, offset in it, size, given as a text); their bytes
        are in `start`.  real: the decisions of the run itself, in
        order, (decision, way)."""
        super().__init__(program, start, outside=None,
                         deadline=time.time() + 120)
        del self.outside        # (the method: see there)
        self.real = real
        self.righted = 0        # statements done as the runtime does them
        self.turned = 0         # decisions that went as the run, not the model
        self.by = None          # the time by which the run is to be followed
        self.results = iter(results)
        self.conc = {}          # input byte -> its value in this run
        self.val = {}           # node id -> value in this run
        self.what = []          # input byte -> (result number, field, byte)
        self.pc = []            # (condition, how it went, decision or None)
        self.nres = 0
        self.vars_of = {}
        self.spans = {}         # node id -> (first, last input byte it reads)
        self.goals = []         # (conditions before it, what to make true,
        #                          decision, way, place in the trail or None)
        self.merging = 0        # inside a decision both sides of which are run
        self.wrong = set()      # decisions that went as the run, not the model
        self.merge = not os.environ.get("FOLLOW_NO_MERGE")
        self.joined = {}        # statement -> times both its sides were run
        #                          and joined, on a condition not known
        self.split = False
        self._simple = {}
        self.lim = {}           # input byte -> what it can be
        self.soft = {}          # ... -> what it is, as long as that is
        #                          enough (a digit, in a number: numerals())
        self._digits = {}
        self.absent = {}        # first status byte of a READ without a
        #                          record -> first byte of the record
        self.entry_at = {}      # name set at the start -> its first byte
        self.texts = set()      # ... those given as a text of their bytes
        self.origins = {}       # record -> what was written there, in
        #                          order: (decisions made before, writes made
        #                          before, from, to, the places it is copied
        #                          or worked out from: record, from, to, and
        #                          whether these are the same bytes)
        self.test_at = {}       # place in the trail -> (decision, what was
        #                          tested there), of those that test an
        #                          element of a table or a part of an item
        self.chosen = {}        # (a statement: does it name such a one?)
        self.moving, self.writes = (), 0
        # (not the method itself: the run would refer to itself by it,
        # and all its terms, gigabytes with a large program, would be
        # there until the next full collection of garbage)
        me = weakref.ref(self)

        def wrote(s, base, off, size):
            m = me()
            if m is not None:
                m.logged(s, base, off, size)
        self.s0.wrote = wrote
        first = {}              # (two of them may be the same bytes)
        for name, base, off, size, text in entry:
            had = first.setdefault(base, list(self.s0.read(
                base, 0, len(self.s0.mem[base]))))
            d = [b if isinstance(b, int) else 0 for b in had[off:off + size]]
            self.entry_at[name] = len(self.what)
            self.s0.write(base, off, self.fresh((-1, name), d))
            if text:
                self.texts.add(name)

    def outside(self, m, s, x):
        """What the run is given (a method, not one held by the run
        itself: see s0.wrote)"""
        return self.given(m, s, x)

    # where what an item holds comes from

    def logged(self, s, base, off, size):
        if not self.merging or self.ev(s.guard):
            self.origins.setdefault(base, []).append(
                (len(self.trail), self.writes, off, off + size, self.moving))
            self.writes += 1

    def places_in(self, x, out, s):
        """The places a statement reads, as they are at this time: of a
        table the element that is chosen (all of it where that can not
        be told)"""
        if isinstance(x, list):
            for y in x:
                self.places_in(y, out, s)
        elif isinstance(x, dict):
            if isinstance(x.get("f"), int):
                out.append(self.place_now(x, s))
            for k, y in x.items():
                if k != "f" and isinstance(y, (list, dict)):
                    self.places_in(y, out, s)
        return out

    def place_now(self, x, s):
        """(record, from, to) of an item, as the run has it here"""
        f = self.p.fields[x["f"]]
        base, off, size = self.p.root[f["id"]], f["offset"], f["size"]
        if "subs" in x or "off" in x:
            try:
                base, off, size, _ = self.place(x, Concrete(self, s))
                return base, off, off + size
            except (Unsupported, Split):
                size += sum((most - 1) * stride for stride, most
                            in self.p.tables[f["id"]] or ())
        return base, off, off + size

    def chooses(self, x):
        """Does a condition name an element of a table, or a part of an
        item?"""
        got = self.chosen.get(id(x))
        if got is None:
            got, todo = False, [x]
            while todo and not got:
                y = todo.pop()
                if isinstance(y, dict):
                    got = isinstance(y.get("f"), int) \
                        and ("subs" in y or "off" in y)
                    todo.extend(y.values())
                elif isinstance(y, list):
                    todo.extend(y)
            self.chosen[id(x)] = got
        return got

    def tests_at(self, j, tests, d=None):
        """The places tested by the decision at place j of the trail (d:
        which one it is, where the trail may end before it: the model of
        a run may, and one that was stopped there does)"""
        if d is None:
            d = self.trail[j][0]
        n, got = self.test_at.get(j, (None, None))
        return got if n == d else tests(d)

    @staticmethod
    def copied(src, a, lo, hi):
        """Where some bytes come from that a statement wrote: src, what
        logged() has of it; a, where it began to write.  Of what was
        copied as it is only those bytes, not all that was copied with
        them."""
        for base, b0, b1, same in src:
            if not same:
                yield base, b0, b1
                continue
            b, e = b0 + max(lo - a, 0), min(b0 + hi - a, b1)
            if b < e:
                yield base, b, e

    def came_from(self, places, t, tests, most):
        """What the items held when the decision at place t of the trail
        was made: which decisions before it made it that?  [their places
        in the trail], those that depend on an input, at most so many.

        What is in an item was written there at some time of the run: a
        MOVE brought it from another item, which had it from its last
        write before; and in the end it was put there by a statement,
        which was come to by the ways the decisions right before it
        went.  One of these that tests what the program had set itself
        says nothing of the input: what it tests came from somewhere in
        its turn.  tests: decision -> the places it tests."""
        out, had, seen = [], set(), set()
        # (a place, and before what: a decision or a write)
        todo = collections.deque((p[:3], (t + 1,)) for p in places)
        steps = 0
        while todo and len(out) < most and steps < ORIGINS:
            steps += 1
            (base, lo, hi), before = todo.popleft()
            log = self.origins.get(base, ())
            # (the last one written before, and what of the item an
            # earlier one wrote)
            i = bisect.bisect_left(log, before)
            left, looked = hi - lo, 0
            while i and left > 0 and looked < ORIGINS:
                i, looked = i - 1, looked + 1
                n, nth, a, b, src = log[i]
                if a >= hi or b <= lo:
                    continue
                left -= min(b, hi) - max(a, lo)
                if (base, i) in seen:
                    continue
                seen.add((base, i))
                todo.extend((p, (n, nth))
                            for p in self.copied(src, a, lo, hi))
                for j in range(n - 1, max(n - 1 - RIGHT_BEFORE, -1), -1):
                    if j in had:
                        continue
                    had.add(j)
                    d, c, _ = self.trail[j]
                    if not known(c):
                        out.append(j)
                    else:
                        todo.extend((p, (j + 1,))
                                    for p in self.tests_at(j, tests))
        return out[:most]

    def made_under(self, places, t, tests, above, most):
        """What the items held when the decision at place t of the trail
        was made: why was it that?  Gives, the nearest first,

          (j, None, j)   the decision at place j of the trail stands
                         around what wrote it: had it gone the other way,
                         that would not have been written then
          (j, place, n)  the place it came from, where it was before a
                         statement copied it (or the place asked about):
                         had something else been written there, before
                         place n (where it was copied, that is not the
                         last time before it was tested), the decision at
                         place j might have gone the other way

        and the same of what such a decision tests in its turn, if that
        depends on no input (then j is that decision's place).

        As came_from(), but only for the decisions that stand around
        what wrote it, not all right before it, and those that depend on
        no input too.  above: decision -> the ways it is come to under
        (Static.above).  most: decisions; where what is asked about was
        copied from is gone back to however many there are.  One that
        tests what is asked about itself (is there a message yet?) is
        gone past: it went as what was written before it said."""
        out, had, seen = [], set(), set()
        asked = set(tests(self.trail[t][0])) if t < len(self.trail) \
            else set(places)
        todo = collections.deque((p[:3], (t + 1,), t) for p in places)
        steps = 0
        while todo and steps < ORIGINS:
            steps += 1
            place, before, at = todo.popleft()
            if len(had) >= most and at != t:
                continue
            base, lo, hi = place
            out.append((at, place, min(before[0], at)))
            log = self.origins.get(base, ())
            i = bisect.bisect_left(log, before)
            left, looked = hi - lo, 0
            while i and left > 0 and looked < ORIGINS:
                i, looked = i - 1, looked + 1
                n, nth, a, b, src = log[i]
                if a >= hi or b <= lo:
                    continue
                left -= min(b, hi) - max(a, lo)
                if (base, i) in seen:
                    continue
                seen.add((base, i))
                todo.extend((p, (n, nth), at)
                            for p in self.copied(src, a, lo, hi))
                if not n:
                    continue
                if len(had) >= most:
                    continue
                over, near = above(self.trail[n - 1][0]), [n - 1]
                for j in range(n - 2, max(n - 2 - AROUND, -1), -1):
                    if (self.trail[j][0], self.trail[j][2]) in over:
                        near.append(j)
                for j in near:
                    if j in had:
                        continue
                    had.add(j)
                    d, c, _ = self.trail[j]
                    mine = tests(d)
                    if not asked.isdisjoint(mine):
                        continue
                    out.append((j, None, j))
                    if known(c):
                        todo.extend((p, (j + 1,), j)
                                    for p in self.tests_at(j, tests))
        return out

    # concrete beside symbolic
    def ev(self, root):
        if known(root):
            return root
        val = self.val
        if root.id in val:
            return val[root.id]
        seen, stack = {}, [root]
        while stack:
            n = stack.pop()
            if n.id in seen or n.id in val:
                continue
            seen[n.id] = n
            stack.extend(T._args(n))

        def g(x):
            return val[x.id] if type(x) is N else x
        for i in sorted(seen):
            n = seen[i]
            val[i] = self.conc[n.a[0]] if n.op == "var" else node_value(n, g)
        return val[root.id]

    # are the inputs taken as what they are, and not as unknown too?
    # (unroll.py: up to the first record that does not exist)
    as_given = False

    def fresh(self, what, data):
        out = []
        for i, b in enumerate(data):
            k = len(self.what)
            self.what.append((*what, i))
            self.conc[k] = b
            out.append(b if self.as_given else T.var(k))
        return out

    def must(self, c, v=True, n=None):
        if not known(c):
            self.pc.append((c, bool(v), n, len(self.trail) - 1))

    def digit_places(self, f):
        """Where the numbers of the item f are that hold digits and
        nothing else, the unsigned ones in DISPLAY: (from, size),
        counted from the first byte of f.  (Not those of a table: it
        is one item for all its elements.)"""
        got = self._digits.get(f["id"])
        if got is None:
            p, got = self.p, []
            for g in (f, *p.below(f)):
                a = p.attrs[g["id"]]
                if a[0] == solve.DISPLAY and not a[3] & solve.SIGNED \
                        and not p.tables.get(g["id"]):
                    got.append((g["offset"] - f["offset"], g["size"]))
            self._digits[f["id"]] = got
        return got

    def numerals(self, f, bs):
        """What was given for the item f: the bytes of its numbers are
        digits in an answer, as long as there is an answer with that
        (Asker).  A file's records are written by programs that put
        numbers there, and an answer with other bytes in a number is one
        the program's arithmetic and the model's may not agree on."""
        for at, n in self.digit_places(f):
            for b in bs[max(at, 0):at + n]:
                if type(b) is N:
                    self.soft[b.a[0]] = T.within(b, ((48, 57),))

    # what the run was given
    def given(self, m, s, x):
        p = self.p
        file = x.get("file")
        given = dict(next(self.results, {} if file or "accept" in x
                          else {solve.HANDLE: "0"}))
        k = self.nres
        self.nres += 1
        if "accept" in x:
            at, off, size, _ = m.place(x["to"], s)
            f, v = p.fields[x["to"]["f"]], given.pop("value", None)
            v = {"hex": given.pop("hex")} if "hex" in given else v
            if v is None and x["accept"] in A.CLOCK:
                v = A.now(x["accept"])
            if v is not None:
                d = solve.bytes_of(p, {**f, "size": size}, v)
                bs = self.fresh((k, f["id"]), d)
                s.write(at, off, bs)
                self.numerals(f, bs)
        rc = given.pop("return_code", 0)
        if file:
            st = given.pop("status", F.usual(x["stmt"], x["next"]))
            m.status = self.fresh((k, "status"), st.encode("latin-1"))
            ok = T.some(T.both(T.eq(m.status[0], ord(v[0])),
                               T.eq(m.status[1], ord(v[1])))
                        for v in F.statuses(x["stmt"], x["next"],
                                            file["organization"],
                                            file.get("asks_key")))
            for b in m.status:
                if type(b) is N:
                    self.lim[b.a[0]] = ok
            given.pop("record", None)
        f = p.return_code
        if f is not None and not file and "accept" not in x:
            s.write(p.root[f["id"]], f["offset"],
                    solve.bytes_of(p, f, str(rc)))
        had = set()
        for name, v in given.items():
            f = p.fields[int(name[1:])] if name[:1] == "#" \
                else p.by_name.get(name)
            if f:
                d = solve.bytes_of(p, f, v)
                bs = self.fresh((k, f["id"]), d)
                s.write(p.root[f["id"]], f["offset"], bs)
                self.numerals(f, bs)
                had.add(f["id"])
        if not file and "accept" not in x:
            # What the CALL or command could have set and the run was
            # given nothing for is input too: it holds what it held, and
            # may hold something else (a response, a code, a row).
            try:
                called = m.called(x, s)
                items = solve.returned_items(p, x, called)
            except (Unsupported, Split, KeyError, TypeError):
                items = []
            for opt, f in items:
                if f["id"] in had or f["id"] not in p.root \
                        or f["name"] == solve.HANDLE or f["size"] > WIDE:
                    continue
                had.add(f["id"])
                base, off = p.root[f["id"]], f["offset"]
                try:
                    d = [self.ev(b) & 255 for b in s.read(base, off, f["size"])]
                except Unsupported:
                    continue
                bs = self.fresh((k, f["id"]), d)
                s.write(base, off, bs)
                self.numerals(f, bs)
                if opt == "RESP" and f["size"] == 4:
                    ok = T.both(T.every(T.eq(b, 0) for b in bs[:3]),
                                T.inv(T.lt(128, bs[3])))
                    for b in bs:
                        if type(b) is N:
                            self.lim[b.a[0]] = ok
        if file and x["stmt"] == "READ" and file["area"] is not None \
                and self.ev(m.status[0]) == 48 \
                and f"#{file['area']}" not in given:
            base = file["area"]
            size = min(file["max"], p.sizes[base]) or p.sizes[base]
            d = [self.ev(b) & 255 for b in s.read(base, 0, size)]
            bs = self.fresh((k, base), d)
            s.write(base, 0, bs)
            for rid in file["records"]:
                self.numerals(p.fields[rid], bs)
        elif file and x["stmt"] == "READ" and file["area"] is not None \
                and self.ev(m.status[0]) != 48 \
                and f"#{file['area']}" not in given:
            self.no_record(m, s, file, k)
        if file and file["status"] is not None:
            at, off, size, _ = m.place(file["status"], s)
            s.write(at, off, m.status[:size])
        return s

    def no_record(self, m, s, file, k):
        """A READ that gave the run no record.  The record it did not
        get is input too: there if the status says so (Search.longer
        gives it; unroll.py goes on with it).  It is what the record
        area held, but its numbers hold digits, as those of a record
        that was written do: zeros where they did not.  Gives (its
        first byte, its size) or None."""
        p = self.p
        if type(m.status[0]) is not N:
            return None             # (taken as it is: no record, as_given)
        base = file["area"]
        size = min(file["max"], p.sizes[base]) or p.sizes[base]
        old = s.read(base, 0, size)
        try:
            d = [self.ev(b) & 255 for b in old]
        except Unsupported:
            return None
        for rid in file["records"]:
            for at, n in self.digit_places(p.fields[rid]):
                for i in range(max(at, 0), min(at + n, size)):
                    if not 48 <= d[i] <= 57:
                        d[i] = 48
        bs = self.fresh((k, base), d)
        for rid in file["records"]:
            self.numerals(p.fields[rid], bs)
        there = T.eq(m.status[0], 48)
        s.write(base, 0, [T.pick(there, b, o) for b, o in zip(bs, old)])
        self.absent[m.status[0].a[0]] = bs[0].a[0]
        return bs[0].a[0], size

    def steer(self, n, c, s):
        """(unroll.py: the way to go at a decision that depends on
        inputs that do not exist yet)"""

    def steer_file(self, x, good, exc, s):
        """(unroll.py: the same, at a file statement)"""

    def plain(self, items, depth=0):
        """Only moves, arithmetic and tests of them: both sides of a
        decision over such code are run, and joined (a flag set there is
        then "this if the condition held, else that")"""
        key = id(items)
        r = self._simple.get(key)
        if r is None:
            r = self._simple[key] = self.plain_(items, depth)
        return r

    def plain_(self, items, depth):
        if depth > 40:
            return False
        for x in items:
            if "body" in x and "stmt" in x:
                if x.get("file") or "on" in x or "not_on" in x \
                        or not self.plain(x["body"], depth + 1):
                    return False
            elif "if" in x:
                if not (self.plain(x["then"], depth + 1)
                        and self.plain(x["else"], depth + 1)):
                    return False
            elif x.get("op") in ("move", "arith", "compute", "assign") \
                    or "init" in x:
                pass
            elif "do" in x and x["do"] != "cob_stop_run":
                pass
            else:
                return False
        return True

    def decide(self, x, s, jumps):
        if self.merge and (self.merging or (
                self.plain(x["then"]) and self.plain(x["else"])
                and self.joined.get(id(x), 0) < MERGES)):
            guard = s.guard
            self.merging += 1
            if self.merging == 1:
                self.split = False
            try:
                out = super().decide(x, s, jumps)
            finally:
                self.merging -= 1
            if not self.merging and self.split:
                # (what it writes is "this if the condition held, else
                # that" of what was there: in a loop, one inside the
                # other, round after round)
                self.joined[id(x)] = self.joined.get(id(x), 0) + 1
            return self.one(out, guard)
        return super().decide(x, s, jumps)

    def one(self, s, guard):
        """Both sides of a test were run and joined: it is the one path
        again that it was before (what tells the sides apart is in the
        items now, not in which path this is).  Else every loop after it
        would be one whose end depends on inputs, and be run a few times
        only."""
        if s is not None and not self.merging:
            s.guard = guard
        return s

    def decision(self, n, x, s):
        try:
            c = self.condition(x, s)
        except Unsupported as e:
            self.give_up(s, f"line {self.line}: {e}")
            return None, None
        ok = n is not None and n >= 0
        if ok and self.chooses(x):
            self.test_at[len(self.trail)] = n, self.places_in(x, [], s)
        self.steer(n, c, s)
        if self.merging:
            # both ways, as the machine of solve.py does
            self.split = self.split or not known(c)
            reached = bool(self.ev(s.guard))
            v = bool(self.ev(c))
            if ok and reached:
                self.along(n)
                v = v != self.other(n, v)
                self.trail.append((n, c, v))
            if ok:
                for want in (True, False):
                    if reached and want == v:
                        continue
                    goal = T.both(s.guard, c if want else T.inv(c))
                    if not known(goal):
                        self.goals.append((len(self.pc), goal, n, want,
                                           len(self.trail) - 1
                                           if reached else None))
            yes, no = T.both(s.guard, c), T.both(s.guard, T.inv(c))
            if no is False:
                return s, None
            if yes is False:
                return None, s
            return s.fork(yes), s.fork(no)
        v = bool(self.ev(c))
        if ok:
            self.along(n)
            if self.other(n, v):
                # (nothing is asked of a condition the model has wrong)
                self.trail.append((n, c, not v))
                return (None, s) if v else (s, None)
            self.trail.append((n, c, v))
            if not known(c):
                self.goals.append((len(self.pc), T.inv(c) if v else c, n,
                                   not v, len(self.trail) - 1))
        self.must(c, v, n)
        return (s, None) if v else (None, s)

    def times_of(self, n, s):
        """A count that depends on inputs: the run made so many rounds,
        and so does this; that it is so many is a condition of the
        path, as a subscript's value is (act())."""
        v = self.ev(n)
        self.must(T.equal(n, v))
        why = f"line {self.line}: PERFORM TIMES of an input, taken as it is"
        self.unknown[why] = self.unknown.get(why, 0) + 1
        return v

    def settle(self, s):
        """(Nothing to do: the path of a followed run has no choices
        open.  solve.py's goes through all of storage at every round of
        a loop.)"""

    def along(self, n):
        """The next decision of the model: is it the run's next?  Where
        it is not, the model has left the run (it reads a statement
        another way, or has no reading of one), and what it would do
        from here on is not what the run did: it might go round a loop
        the run left long ago.  The following ends there."""
        k = len(self.trail)
        if self.real is not None and (
                k >= len(self.real) or self.real[k][0] != n):
            raise Departed
        if self.by is not None and not k & 255 \
                and time.time() > self.by:
            # (what it has by now is asked; the rest of the run is not)
            self.unknown["its time was up"] = 1
            raise Departed

    def other(self, n, v):
        """Did the run itself go the other way at this decision?  The
        model is another reading of the program than the runtime's, and
        where the two differ the run is right: it is followed, not the
        model."""
        k = len(self.trail)
        if self.real is None or k >= len(self.real) \
                or self.real[k] != (n, not v):
            return False
        self.turned += 1
        self.wrong.add(n)
        why = f"line {self.line}: a decision that went as the run, not as " \
            "the model"
        self.unknown[why] = self.unknown.get(why, 0) + 1
        return True

    def act(self, fn, x, s):
        try:
            return fn(s)
        except Split as e:
            v = self.ev(e.node)
            self.must(T.equal(e.node, v))       # concretised: a subscript
            if v not in e.cases:
                # (a subscript outside its table: the run did go on with
                # it, and so does this, with the place it comes to)
                why = f"line {self.line}: a subscript outside its table"
                self.unknown[why] = self.unknown.get(why, 0) + 1
            old = s.known
            s.known = {**old, e.node.id: v}
            t = self.act(fn, x, s)
            if t is not None:
                t.known = old
            return t
        except Unsupported as e:
            if str(e) in (solve.WRITE_OUTSIDE, "outside an item") \
                    and isinstance(x, dict) and x.get("op") in (
                        "move", "arith", "compute", "assign"):
                # The compiled program writes there all the same (a
                # subscript of 0, or past the table's end, is not
                # looked at): storage that is no item of this one's.
                # The run went on, and what its items hold is as it
                # was; what was written before in the statement stays.
                why = f"line {self.line}: a write outside an item"
                self.unknown[why] = self.unknown.get(why, 0) + 1
                return s
            self.give_up(s, f"line {self.line}: {e}")
            return None

    def operand(self, x, s):
        """An operand at a place outside its item (a subscript before
        the first element of a table, or past its last): the compiled
        program reads what is there all the same, storage that is no
        item of this one's, and goes on.  What it read is not known
        here: it is taken as empty, the fault is noted, and the run is
        followed on (its decisions are the run's: Follow.other)."""
        try:
            return super().operand(x, s)
        except Unsupported as e:
            if str(e) != "outside an item" or not isinstance(x, dict) \
                    or "f" not in x:
                raise
            _, _, size, attr = self.place(x, s)
            why = f"line {self.line}: a read outside an item"
            self.unknown[why] = self.unknown.get(why, 0) + 1
            return solve.Operand([0] * max(size, 0), attr, bool(x.get("all")))

    def move(self, src, dst, s):
        """A MOVE to a place outside its item (an element before the
        first of a table, or past its last): the compiled program
        writes there all the same, into storage that is no item of
        this one's, and goes on.  What the items hold is as it was."""
        base, off, size, _ = self.place(dst, s)
        try:
            s.read(base, off, size)
        except Unsupported:
            why = f"line {self.line}: a write outside an item"
            self.unknown[why] = self.unknown.get(why, 0) + 1
            return s
        same = self.as_it_is(src, dst)
        self.moving = tuple((*p, same) for p in self.places_in(src, [], s))
        try:
            return super().move(src, dst, s)
        finally:
            self.moving = ()

    def as_it_is(self, src, dst):
        """Does a MOVE between them copy the bytes, from the first on?"""
        if "f" not in src or "f" not in dst or src.get("all"):
            return False
        a, b = self.p.fields[src["f"]], self.p.fields[dst["f"]]
        plain = ("group", "alphanumeric")
        return (a["type"] in plain or "off" in src) \
            and (b["type"] in plain and not self.p.attrs[b["id"]][3]
                 & solve.JUSTIFIED or "off" in dst) \
            or "off" not in src and "off" not in dst and a["type"] != "group" \
            and a["size"] == b["size"] and tuple(self.p.attrs[a["id"]]) \
            == tuple(self.p.attrs[b["id"]])

    def learn(self, x, s, held):
        pass

    def simple(self, x, s, jumps):
        """A statement that only moves or works out: done by the model,
        which gives what it writes in terms of the inputs, and done by
        the runtime on the bytes the run has.  Where the two do not
        write the same (a number that is no number: every routine of
        the runtime has its own reading of one), the runtime is right
        and its bytes are what the items hold; what is written then
        does not depend on the inputs any more."""
        if x.get("op") not in ("move", "arith", "compute", "assign") \
                or not self.ev(s.guard):
            return super().simple(x, s, jumps)
        if x["op"] != "move":
            # (a sum comes from what is added, and from what was there)
            self.moving = tuple((*p, False)
                                for p in self.places_in(x, [], s))
            try:
                return self.simple_(x, s, jumps)
            finally:
                self.moving = ()
        return self.simple_(x, s, jumps)

    def simple_(self, x, s, jumps):
        it = Concrete(self, s)
        try:
            if x.get("arith") and not any(
                    (o or {}).get("i", 0) for o in x["opts"] or ()) \
                    and self.fits_int(x["from"], it):
                # (a whole number added: the compiled program does not
                # do that as the runtime's arithmetic would)
                it = None
            else:
                solve.Machine.simple(self, x, it, jumps)
        except (Unsupported, Split):
            it = None
        s = super().simple(x, s, jumps)
        if it is None or s is None:
            return s
        for base, put in it.put.items():
            at = sorted(put)
            had = s.read(base, at[0], at[-1] - at[0] + 1)
            if any(self.ev(had[i - at[0]]) & 255 != put[i] for i in at):
                for i in at:
                    had[i - at[0]] = put[i]
                s.write(base, at[0], had)
                self.righted += 1
                why = f"line {self.line}: a statement the runtime does " \
                    "another way"
                self.unknown[why] = self.unknown.get(why, 0) + 1
        return s

    def file(self, x, s, jumps):
        f, b = self.p.files[x["file"]], x["body"]
        do = b[-1] if b else {}
        if do.get("do") not in F.STATEMENTS or f["organization"] == "sort":
            self.give_up(s, f"{x['stmt']}")
            return None
        s = self.body(b[:-1], s, jumps)
        if s is None:
            return None
        stmt, next_ = F.STATEMENTS[do["do"]]
        self.line = x["line"]
        s = self.outside(self, s, {
            "file": f, "stmt": stmt, "next": next_,
            "key": do["args"][1] if do["do"] == "cob_read" else None})
        st = self.status
        good = T.eq(st[0], 48)
        here = {5: 49, 7: 50}.get(x.get("handler"))
        exc = T.eq(st[0], here) if here else False
        self.steer_file(x, good, exc, s)
        if x.get("id", -1) >= 0:
            v = bool(self.ev(exc))
            self.along(x["id"])
            self.trail.append((x["id"], exc, v))
            if not known(exc):
                self.goals.append((len(self.pc), T.inv(exc) if v else exc,
                                   x["id"], not v, len(self.trail) - 1))
        if x.get("only_not") or "on" not in x:
            exc = False
        simple = f["handler"] is None and f["status"] is not None
        if simple and "on" not in x and "into" not in x:
            return s
        if self.merge and simple and all(
                self.plain(x.get(a, [])) for a in ("on", "into", "not_on")):
            # what AT END does is "this if the file ended, else that"
            guard = s.guard
            self.merging += 1
            try:
                out, parts = None, []
                bad = T.both(T.inv(good), T.inv(exc))
                for c in (good, exc, bad):
                    g = T.both(s.guard, c)
                    parts.append(None if g is False else s.fork(g))
                ok, at_end, wrong = parts
                if ok is not None:
                    ok = self.body(x.get("into", []), ok, jumps)
                if ok is not None:
                    ok = self.body(x.get("not_on", []), ok, jumps)
                if at_end is not None:
                    at_end = self.body(x["on"], at_end, jumps)
                for t in (ok, at_end, wrong):
                    out = solve.join(out, t)
            finally:
                self.merging -= 1
            return self.one(out, guard)
        self.settled(f, s, good)
        if self.ev(good):
            self.must(good, True)
            if x.get("id", -1) >= 0:
                self.must(exc, False, x["id"])
            s = self.body(x.get("into", []), s, jumps)
            if s is not None:
                s = self.body(x.get("not_on", []), s, jumps)
            return s
        if self.ev(exc):
            self.must(exc, True)
            return self.body(x["on"], s, jumps)
        self.must(T.both(T.inv(good), T.inv(exc)), True)
        if f["handler"] is not None:
            return self.frame(self.p.at[f["handler"]], f["handler"], s)
        if f["status"] is None:
            self.ended.append(s.guard)
            return None
        return s

    def settled(self, f, s, good):
        """The record area after a READ that, on this path, gave a record
        or did not.  no_record() has in it "the record if there is one,
        else what was there", and what was there is the same of the READ
        before: after a hundred READs each test of one byte would be a
        hundred of those, one in the other.  Which it is the path says
        (must()), so from here on only that is there."""
        base = f["area"]
        if base is None or known(good):
            return
        size = min(f["max"], self.p.sizes[base]) or self.p.sizes[base]
        side, was = 1 if self.ev(good) else 2, s.read(base, 0, size)
        now = [b.a[side] if type(b) is N and b.op == "pick"
               and b.a[0] is good else b for b in was]
        if any(a is not b for a, b in zip(was, now)):
            s.write(base, 0, now)

    def live(self, root):
        """The input bytes the value of a term comes from in this run:
        of "this if c, else that" those of c and of the side taken, of
        two that must both hold and of which one does not, those of
        that one"""
        if known(root):
            return set()
        self.ev(root)
        val = self.val

        def g(x):
            return val[x.id] if type(x) is N else x
        out, seen, stack = set(), set(), [root]
        while stack:
            n = stack.pop()
            if type(n) is not N or n.id in seen:
                continue
            seen.add(n.id)
            op, a = n.op, n.a
            if op == "var":
                out.add(a[0])
            elif op == "pick":
                stack += [a[0], a[1] if g(a[0]) else a[2]]
            elif op in ("and", "or"):
                x, y = bool(g(a[0])), bool(g(a[1]))
                if x != y:
                    stack.append(a[0] if x == (op == "or") else a[1])
                else:
                    stack += [a[0], a[1]]
            else:
                stack.extend(T._args(n))
        return out

    # which input bytes a term depends on
    def inputs_of(self, c):
        got = self.vars_of.get(c.id)
        if got is None:
            got = self.vars_of[c.id] = frozenset(
                n.a[0] for n in T.cone([c]) if n.op == "var")
        return got

    def span(self, root):
        """(the first, the last) input byte a term reads; (FAR, -1)
        where it reads none.  Worked out once for every node, from
        those of its arguments: a term that is a thousand records deep
        is not gone through again for each condition made of it."""
        sp = self.spans
        got = sp.get(root.id)
        if got is not None:
            return got
        stack = [root]
        while stack:
            n = stack[-1]
            if n.id in sp:
                stack.pop()
                continue
            if n.op == "var":
                sp[n.id] = (n.a[0], n.a[0])
                stack.pop()
                continue
            lo, hi, ready = FAR, -1, True
            for x in T._args(n):
                at = sp.get(x.id)
                if at is None:
                    stack.append(x)
                    ready = False
                elif ready:
                    if at[0] < lo:
                        lo = at[0]
                    if at[1] > hi:
                        hi = at[1]
            if ready:
                sp[n.id] = (lo, hi)
                stack.pop()
        return sp[root.id]

    def top(self, c):
        """The last input byte a term reads, or -1: max(inputs_of(c),
        default=-1)"""
        return -1 if known(c) else self.span(c)[1]

    def free_in(self, root, lo, hi=None, among=None):
        """The input bytes from lo to hi (and in `among`, if given)
        that a term reads.  What reads none of them is not gone into."""
        hi = FAR if hi is None else hi
        out, seen, stack = set(), set(), [root]
        span = self.span
        while stack:
            n = stack.pop()
            if type(n) is not N or n.id in seen:
                continue
            seen.add(n.id)
            if n.op == "var":
                i = n.a[0]
                if lo <= i <= hi and (among is None or i in among):
                    out.add(i)
                continue
            a, b = span(n)
            if b < lo or a > hi:
                continue
            stack.extend(T._args(n))
        return out


FAR = 1 << 60


class Reduced(T.ToZ3):
    """Nodes as Z3 expressions for a question in which only some of the
    input bytes may be other than they are in the run: those from `lo`
    on (to `hi`; only those in `among`, if given).  What reads none of
    them is its value in the run, a constant, and is not gone into: the
    solver is given what the question is about, not the whole run with
    every other byte of it held by an equation."""

    def __init__(self, z3, ctx, m, lo, hi=None, among=None, share=None):
        super().__init__(z3, ctx)
        # (the run may have this one: neither keeps the other)
        self.m_, self.lo, self.among = weakref.ref(m), lo, among
        self.hi = FAR if hi is None else hi
        # share: what was made of the terms that read changeable bytes
        # only, by every converter of this context that was given it
        # (each a `lo` of its own, no `hi`, no `among`): a term all of
        # whose bytes are from this one's `lo` on is to it what it was
        # to the one that made it, and is not made again.
        self.share = share if hi is None and among is None else None

    @property
    def m(self):
        return self.m_()

    def add(self, roots):
        z, m, lo, hi, among = self.z, self.m, self.lo, self.hi, self.among
        span, seen, share, chain = m.span, {}, self.share, self.chain
        stack = [r for r in roots if type(r) is N]
        made = []
        while stack:
            n = stack.pop()
            k = n.id
            if k in z or k in seen or k in chain:
                continue
            a, b = span(n)
            if b < lo or a > hi or n.op == "var" and among is not None \
                    and n.a[0] not in among:
                v = m.ev(n)
                z[k] = self.one(v & 255 if n.kind == "b" else v, n.kind)
            elif share is not None and a >= lo and k in share:
                z[k] = share[k]
                if n.op == "var":
                    self.vars[n.a[0]] = share[k]
            else:
                if share is not None and a >= lo:
                    made.append(k)
                seen[k] = n
                stack.extend(T._args(n))
        r = super().add(roots, [seen[k] for k in sorted(seen)])
        for k in made:
            if k in z:              # (not a chain that is not made yet)
                share[k] = z[k]
        return r


class Computed:
    """What a question reads that has no formula (terms.Opaque: NUMVAL-C,
    a MOVE to an edited item): the runtime computes it.  To the solver its
    result is any bytes at all until it is told: results of inputs that
    are usual for it, first, and after each answer the true result of the
    inputs of that answer, where the solver took another (wrong())."""

    def __init__(self, z3, conv, roots):
        self.z3, self.conv = z3, conv
        # (none where the solver was given none: what it is not given
        # it cannot take for another)
        self.ops = sorted({n.a[0] for n in T.cone(roots)
                           if n.op == "opaque"}) if conv.opaque else []

    def same(self, i, data):
        o, conv, z3 = T.Opaque.made[i], self.conv, self.z3
        conv.add([x for x in o.inputs if type(x) is N])
        return z3.And(*[conv.one(x, "b") == d for x, d in zip(
            o.inputs, data) if type(x) is N], z3.BoolVal(True, conv.ctx))

    def told(self, i, data):
        o, z3 = T.Opaque.made[i], self.z3
        res = o(data)
        return z3.Implies(self.same(i, data), z3.And(
            *[z == res[j] for j, z in self.conv.opaque.get(i, {}).items()],
            z3.BoolVal(True, self.conv.ctx)))

    def usual(self):
        """(what is told before anything is asked)"""
        out = []
        for i in self.ops:
            o = T.Opaque.made[i]
            for data in dict.fromkeys([*solve.typical(o.what, o),
                                       *list(o.results)[-30:]]):
                if len(data) == len(o.inputs) and all(
                        type(x) is N or x & 255 == d
                        for x, d in zip(o.inputs, data)):
                    out.append(self.told(i, data))
        return out

    def wrong(self, model, m, new):
        """What the solver is to be told after an answer: nothing where
        every result it took is the true one."""
        if not self.ops:
            return []
        out, conc, val = [], m.conc, m.val
        m.conc, m.val = dict(conc), {}
        m.conc.update(new)
        try:
            for i in self.ops:
                o = T.Opaque.made[i]
                if o.unused is True or type(o.unused) is N \
                        and m.ev(o.unused):
                    # (there is a formula for these inputs: no one looks
                    # at the result, whatever the solver took for it)
                    continue
                outs = self.conv.opaque.get(i, {})
                data = bytes((m.ev(x) if type(x) is N else x) & 255
                             for x in o.inputs)
                took = {j: model.eval(z, model_completion=True).as_long()
                        for j, z in outs.items()}
                res = o(data)
                if all(res[j] == v for j, v in took.items()):
                    continue
                out.append(self.told(i, data))
                if o.back:
                    # (the result it would like: what could give that?)
                    d = o.back(bytes(took.get(j, 0) for j in range(o.n)),
                               data)
                    if d is not None and all(type(x) is N or x & 255 == y
                                             for x, y in zip(o.inputs, d)):
                        out.append(self.told(i, d))
        finally:
            m.conc, m.val = conc, val
        return out


TOLD = 16           # times a question is asked again for what it computes
HIST = {}
LET_GO = 3          # times the earlier conditions in the way are let go
FEW = 64            # earlier conditions a question is asked with at first
LAZY = 6            # times those that its answer breaks are added
WIDE = 4096         # bytes of an item a CALL could have set, at most
ROUTES = 0.05       # of the time, for what has to be gone first (routes.py)
STALE = 4           # an outcome that had no answer so often comes last
DEPTH = 12          # runs gone on from in a row that showed nothing new
SHARE = 0.25        # ... and of the time, for all of them
GROWN = 2           # ... none with more than so many times what it was given
PURSUE = 4          # ... and of the runs made from one run
# outcomes a run is followed past its records for, each time it is
# followed (0: not at all), and the share of the time for that
U_EACH = int(os.environ.get("FOLLOW_PAST", 3))
U_SHARE = 0.3
LED_SHARE = 0.2     # ... for the way out of loops that runs stay in
LED_ON = 3          # times such a run is gone on with that does not end yet
LED_FOR = 3         # outcomes it took that it is led out for, one by one
LED_TRIES = 4       # times it has more time for that
DEAD = 4            # ways looked at for one that can not be gone, those
#                     that so many decisions at least wait behind
NO_ROUTE = 64       # what such a way costs, in ways no run has gone
U_SHORT = 3         # runs gone on from for an outcome, before the one
#                     that was just followed (Search.from_which)
U_ASKED = 3         # runs an outcome was asked on
# a run that makes so many decisions after its input ended, and a
# quarter of all it makes, is given more input (Search.lengthened): up
# to so many records
DARK = 40
LONGER = 4096
FILLERS = 6         # ... records the run had before, tried as what they hold
U_PUTS = 2          # READs of a run before which a record is put in, for
#                     one outcome
U_LATE = 0.3        # part of the time after
#                                     which those not asked so often are too
# times both sides of one statement are run and joined in a run; after
# that it is gone through as the run went
MERGES = int(os.environ.get("FOLLOW_MERGES", 32))
# decisions that say what an outcome's decision tests, asked for it on
# a run where that read no input (Search.written), and of all outcomes
WRITERS = 3
WRITTEN = 32
# ... of them those that made what it tests what it is on this run
# (Follow.came_from): how many, how many decisions right before a
# statement are taken as the ones that led to it, and how many writes
# are looked at
MADE_IT = 6
RIGHT_BEFORE = 3
ORIGINS = 400
# is a record put in before the one a decision read, where what an
# outcome tests is written under a way the run did not go
# (Search.put_in)?  (1: only under a way the run had no record for)
PUT_IN = int(os.environ.get("FOLLOW_PUT_IN", 2))
# (the READs after the record put in that gave the run none: 0 as
# unrolls() has them, more records each pass; 1 as many as a first
# pass gives; 2 none)
PUT_ONLY = int(os.environ.get("FOLLOW_PUT_ONLY", 1))
# decisions of a run that made what an outcome tests what it is and read
# no input themselves: so many of them are to go the other way, on a
# record put in for what they test (Search.unmade; 0: none)
UNMADE = int(os.environ.get("FOLLOW_UNMADE", 6))
UNMADE_SHARE = 0.15     # ... of the time, for those
WEIGHTY = 4             # outcomes that more than so many wait behind come before
WEIGHTIEST = 4          # ... all others of a run (weighty()): so many of them
UNMADE_EACH = 16        # ... records put in for one outcome on one run
UNMADE_PASSES = 2       # ... and passes for one of them
AROUND = 64         # ... decisions of a run looked back at for those that
#                     stand around what wrote it (Follow.made_under)
# (measurement: 0 looks at the twelve arms nearest above a writer only,
# as it was)
ABOVE_ALL = int(os.environ.get("FOLLOW_ABOVE_ALL", 1))
# (measurement: is a run that went a way which writes what an open
# outcome on it tests, and that no run followed went, followed before
# others that are alike?  Search.writes_new)
PICK_WRITTEN = int(os.environ.get("FOLLOW_PICK_WRITTEN", 0))
UNENDED = 64        # runs that did not end, made again when nothing is left
ENDS_SHARE = 0.3    # of the time, to end such runs as they are made, at most
OWED = 32           # runs whose records to be put in had no time, kept for later
BATCH = 32          # answers of one run that are run at a time
ONE = 10.0          # seconds one run is followed for, at least


class Asker:
    """The questions of one followed run: for a decision on it, inputs
    with which it goes the other way.

    quick(): the decision by itself.  Only the bytes its value comes
    from in this run change (live()), or all it reads; the earlier
    conditions are not looked at, so the run of the answer may be
    another before it comes there.  It is a small question, and a run
    is cheap: this first, and exact() where the run did not take the
    outcome.

    exact(): with the path kept.
    1. Only the live bytes change: the others are as they were, so only
       the earlier conditions that read one of those can come out
       another way, and only they are asked for.
    2. All the bytes it reads change.  Where that has no answer, the
       solver says which earlier conditions are in its way (the
       unsatisfiable core), and the path is kept only up to the first
       of them: an input that turns the decision turns that one too
       (a flag tested again and again), so the run of such an answer is
       another from there on, and may or may not come to the decision.
    """

    def __init__(self, m, z3, seconds=2.0):
        self.m, self.z3, self.seconds = m, z3, seconds
        self.conv = T.ToZ3(z3, T.workspace(z3))
        self.ctx = self.conv.ctx
        self.stats = {"sat": 0, "unsat": 0, "unknown": 0, "quick": 0,
                      "live": 0, "pinned": 0, "let_go": 0}
        self.times, self.sizes = [], []
        self.prefix = [(d if w else T.inv(d)) for d, w, _, _ in m.pc]
        self._dead = (None, None)
        self._convs = {}            # the bytes that may change -> Reduced
        self._ties = {}             # see tied()
        self.digits = True          # numbers hold digits (Follow.numerals)
        self.softened = False       # ... and a question said so

    def before(self, k, free):
        """The first k conditions of the path that read one of the
        input bytes `free`, by number.  (Whether a node reads one is
        worked out once for a set of bytes, from its arguments, and
        only as far in as it can read one of them: Follow.span.)"""
        if not k or not free:
            return []
        m, prefix = self.m, self.prefix
        lo, hi = min(free), max(free)
        key = (len(free), lo, hi, hash(frozenset(free)))
        if self._dead[0] != key:
            self._dead = (key, {})
        memo = self._dead[1]        # node -> does it read one of them?
        span, args, out = m.span, T._args, []
        for i in range(k):
            d = prefix[i]
            if type(d) is not N:
                continue
            got = memo.get(d.id)
            if got is None:
                stack = [d]
                while stack:
                    n = stack[-1]
                    if n.id in memo:
                        stack.pop()
                        continue
                    if n.op == "var":
                        memo[n.id] = n.a[0] in free
                        stack.pop()
                        continue
                    a, b = span(n)
                    if b < lo or a > hi:
                        memo[n.id] = False
                        stack.pop()
                        continue
                    hit, wait, at = False, False, len(stack) - 1
                    for x in args(n):
                        r = memo.get(x.id)
                        if r:
                            hit = True
                            break
                        if r is None:
                            stack.append(x)
                            wait = True
                    if hit:
                        memo[n.id] = True
                        del stack[at:]
                    elif not wait:
                        memo[n.id] = False
                        stack.pop()
                got = memo[d.id]
            if got:
                out.append(i)
        return out

    def own(self, goal):
        """(all the input bytes a goal reads)"""
        return self.tied(set(self.m.inputs_of(goal)))

    def tied(self, free):
        """These bytes, and the others that what they can be is said of
        together: INVALID KEY reads the first byte of a status, and a
        READ that gave 00 can give 23 but not 20."""
        lim, more = self.m.lim, set()
        for i in free or ():
            x = lim.get(i)
            if x is not None:
                got = self._ties.get(id(x))
                if got is None:
                    got = self._ties[id(x)] = {
                        n.a[0] for n in T.cone([x]) if n.op == "var"}
                more |= got
        return free if more <= set(free or ()) else set(free) | more

    def only(self, goal, free):
        """Does the goal read no input byte but those of `free`?"""
        seen, stack = set(), [goal]
        while stack:
            n = stack.pop()
            if type(n) is not N or n.id in seen:
                continue
            seen.add(n.id)
            if n.op == "var":
                if n.a[0] not in free:
                    return False
            else:
                stack.extend(T._args(n))
        return True

    def z(self, c):
        self.conv.add([c])
        return self.conv.one(c, "t")

    def zvar(self, i):
        if i not in self.conv.vars:
            self.conv.add([T.var(i)])
        return self.conv.vars[i]

    def answer(self, s, free):
        m, model, new = self.m, s.model(), {}
        for i in free:
            v = model.eval(self.zvar(i), model_completion=True).as_long()
            if v != m.conc[i]:
                new[i] = v
        return new

    def asked(self, s, free, roots, on=()):
        """A question, and again with what the runtime computes for its
        answer, until that is what the answer took: (sat or not, {input
        byte: value})"""
        c, first = Computed(self.z3, self.conv, roots), True
        for _ in range(TOLD):
            r = str(s.check(*on))
            if r != "sat":
                return r, None
            new = self.answer(s, free)
            say = c.wrong(s.model(), self.m, new)
            if not say:
                return r, new
            if first:
                # (inputs for which there is a formula: nothing the
                # solver takes for the result can be wrong then)
                easy = [T.Opaque.made[i].unused for i in c.ops]
                easy = [x for x in easy if type(x) is N]
                if easy:
                    s.push()
                    s.add(*[self.z(x) for x in easy])
                    if str(s.check(*on)) == "sat":
                        new2 = self.answer(s, free)
                        if not c.wrong(s.model(), self.m, new2):
                            s.pop()
                            return "sat", new2
                    s.pop()
            s.add(*say, *(c.usual() if first else ()))
            first = False
        return "unknown", None

    def solver(self):
        s = self.z3.Solver(ctx=self.ctx)
        s.set("timeout", int(self.seconds * 1000))
        # (equalities under choices are not solved for before the
        # search: on a term that is a choice inside a choice, a
        # thousand deep, that step alone takes minutes, and the time
        # above does not end it)
        s.set("solve_eqs.context_solve", False)
        return s

    def around(self, k, own, free):
        """(the earlier conditions that read a byte that may change,
        what those bytes can be, the bytes that stay)"""
        m = self.m
        idx = self.before(k, free)
        lims = {}
        for i in free:
            x = m.lim.get(i)
            if x is not None:
                lims[id(x)] = x
            x = m.soft.get(i) if self.digits else None
            if x is not None:
                lims[id(x)] = x
                self.softened = True
        self.sizes.append((len(idx), len(free)))
        # (the bytes that stay are what they are: constants to the
        # solver, in what is said from here on; see Reduced)
        key = (len(free), min(free, default=FAR), max(free, default=-1),
               hash(frozenset(free)))
        self.conv = self._convs.pop(key, None)
        if self.conv is None:
            self.conv = Reduced(self.z3, self.ctx, m, key[1], key[2], free)
            if len(self._convs) >= 8:
                del self._convs[next(iter(self._convs))]
        # (kept for the next question about the same bytes: what was
        # said of them to the solver need not be made again)
        self._convs[key] = self.conv
        return idx, [self.z(x) for x in lims.values()], []

    def quick(self, goal):
        """(sat or not, {input byte: value})"""
        m, z3 = self.m, self.z3
        t0 = time.time()
        live = self.tied(m.live(goal))
        # (all it reads is gone through only where the bytes its value
        # comes from are not enough: a term may read the whole run)
        own = live if live and self.only(goal, live) else None
        r, new = "unsat", None
        # (with digits in the numbers; with any bytes where that has no
        # answer: a test of what a number holds wants them)
        for self.digits in (True, False):
            self.softened = False
            for free in ([live, None] if live and own is not live else [None]):
                if free is None:
                    own = free = self.own(goal) if own is None else own
                _, lims, pins = self.around(0, own, free)
                s = self.solver()
                s.add(z3.And(self.z(goal), *lims, *pins))
                r, new = self.asked(s, free, [goal])
                if r == "sat":
                    self.stats["quick"] += 1
                    break
            if r == "sat" or not self.softened:
                break
        self.digits = True
        self.times.append(time.time() - t0)
        return r, new

    def exact(self, k, goal):
        """(sat or not, {input byte: value}, whether earlier conditions
        were let go)"""
        t0 = time.time()
        for self.digits in (True, False):
            self.softened = False
            got = self.exact_(k, goal)
            if got[0] == "sat" or not self.softened:
                break
        self.digits = True
        self.times.append(time.time() - t0)
        self.stats[got[0]] += 1
        return got

    def exact_(self, k, goal):
        m, z3 = self.m, self.z3
        z, prefix = self.z, self.prefix
        live = self.tied(m.live(goal))
        own = live if live and self.only(goal, live) else None
        if live and own is not live:
            idx, lims, pins = self.around(k, own, live)
            s = self.solver()
            s.add(z3.And(z(goal), *lims, *pins))

            def say(more):
                s.add(z3.And(*[z(prefix[i]) for i in more],
                             z3.BoolVal(True, self.ctx)))
            got, new = self.lazily(s, live, goal, idx, say)
            if got == "sat":
                self.stats["live"] += 1
                return "sat", new, False
        own = self.own(goal) if own is None else own
        idx, lims, pins = self.around(k, own, own)
        s = self.solver()
        s.add(z3.And(z(goal), *lims, *pins))
        on = {}

        def say(more):
            for i in more:
                b = z3.Bool(f"p{i}", self.ctx)
                s.add(z3.Implies(b, z(prefix[i])))
                on[i] = b
        r = "unsat"
        for n_ in range(LET_GO + 1):
            r, new = self.lazily(s, own, goal, idx, say, on)
            if r == "sat":
                self.stats["let_go" if n_ else "pinned"] += 1
                return r, new, n_ > 0
            core = [int(str(b)[1:]) for b in s.unsat_core()] \
                if r == "unsat" else []
            if not core:
                break               # (not by its own bytes, or not known)
            # the path is kept up to the first decision that has to go
            # another way: what comes after it is another run's
            cut = min(core)
            for i in [i for i in on if i >= cut]:
                del on[i]
            idx = [i for i in idx if i < cut]
        return r, None, False

    def lazily(self, s, free, goal, idx, say, on=None):
        """The question of s with the earlier conditions `idx` as well:
        (sat or not, {input byte: value}).  The path to a decision may
        have thousands of conditions on the bytes that may change, and
        few of them are in the way of an answer.  So it is asked with
        some of them, and the ones its answer breaks (broken()) are said
        too, by say(numbers), until there is none, or no answer.  on:
        those said so far, where they are asked for one by one."""
        said = set() if on is None else set(on)
        rest = [i for i in idx if i not in said]
        # (the nearest first: they are about what the decision tests)
        more, turn = rest if len(rest) <= FEW else rest[-FEW:], 0
        while True:
            say(more)
            said.update(more)
            r, new = self.asked(s, free, [goal, *[
                self.prefix[i] for i in sorted(said)]],
                on.values() if on is not None else ())
            if r != "sat" or len(said) >= len(idx):
                return r, new
            more = self.broken([i for i in idx if i not in said], new)
            if not more:
                return r, new
            turn += 1
            if turn >= LAZY:
                more = [i for i in idx if i not in said]

    def broken(self, idx, new):
        """Which of these conditions of the path do not hold with these
        inputs?  Worked out only as far as a condition reads a byte that
        changed: the rest is as it was in the run."""
        if not new:
            return []
        m, prefix = self.m, self.prefix
        lo, hi = min(new), max(new)
        span, old, val, seen = m.span, m.ev, {}, {}
        stack = [prefix[i] for i in idx if type(prefix[i]) is N]
        while stack:
            n = stack.pop()
            k = n.id
            if k in seen or k in val:
                continue
            a, b = span(n)
            if b < lo or a > hi:
                val[k] = old(n)
            elif n.op == "var":
                i = n.a[0]
                val[k] = new[i] if i in new else m.conc[i]
            else:
                seen[k] = n
                stack.extend(T._args(n))

        def g(x):
            return val[x.id] if type(x) is N else x
        for k in sorted(seen):
            val[k] = node_value(seen[k], g)
        return [i for i in idx if type(prefix[i]) is N
                and not val[prefix[i].id]]

    def goals(self, wanted=None, tries=6, first=None):
        """The decisions to ask: (conditions before it, what to make
        true, decision, way, place in the trail or None).  wanted: only
        these (decision, way), each up to `tries` times in the run;
        first: the decisions this gives most for come before the
        others."""
        goals, asked, out = self.m.goals, {}, []
        if first is not None:
            goals = sorted(goals, key=lambda x: -first(x[2]))
        for g in goals:
            key = (g[2], g[3])
            if wanted is not None:
                if key not in wanted or asked.get(key, 0) >= tries:
                    continue
                asked[key] = asked.get(key, 0) + 1
            out.append(g)
        return out


def flips(m, z3, seconds=2.0, log=print, wanted=None, tries=6, until=None,
          first=None):
    """Every decision of the run that depends on an input, asked with
    the path kept (Asker.exact).  Gives (counts, the time of each
    question, its size, [(place in the trail or None, decision, way,
    {input byte: value}, whether earlier conditions were let go)])."""
    ak = Asker(m, z3, seconds)
    seen, out = set(), []
    for k, goal, n, want, ti in ak.goals(wanted, tries, first):
        if until is not None and time.time() > until:
            break               # (the time for this run is up)
        key = (n, want)
        if key in seen and not os.environ.get("FOLLOW_ALL"):
            continue
        r, new, loose = ak.exact(k, goal)
        if r != "sat":
            HIST[key] = HIST.get(key, 0) + 1
        else:
            seen.add(key)
            out.append((ti, n, want, new, loose))
    return ak.stats, ak.times, ak.sizes, out


class Asked(Follow):
    """A run gone through with its inputs as they are, nothing of it
    asked: only where among its decisions each thing it was given was
    asked for (asked_at)."""
    as_given = True

    def __init__(self, *a, **k):
        self.asked_at = []
        super().__init__(*a, **k)

    def given(self, m, s, x):
        self.asked_at.append(len(self.trail))
        return super().given(m, s, x)


def child_of(p, m, w, new):
    """The witness with these input bytes changed"""
    w2 = w.clone(origin="follow")
    w2.results = [{a: v for a, v in r.items() if a != "_cmd"}
                  for r in w2.results]
    started, told = {}, set()
    for i, b in new.items():
        r, fid, j = m.what[i]
        if r < 0:
            started.setdefault(fid, {})[j] = b
            continue
        while len(w2.results) <= r:
            w2.results.append({})
        res = w2.results[r]
        told.add(r)
        if fid == "status":
            st = bytearray(bytes(m.conc[q] for q in range(i - j, i - j + 2)))
            st = bytearray(res.get("status", st.decode("latin-1"))
                           .encode("latin-1"))
            st[j] = b
            res["status"] = st.decode("latin-1")
            continue
        fs = res["fields"] = dict(res.get("fields", {}))
        key = f"#{fid}"
        if key not in fs and p.fields[fid]["name"] in fs:
            key = p.fields[fid]["name"]
        old = fs.get(key)
        if old is None:
            n = sum(1 for q in m.what if q[0] == r and q[1] == fid)
            d = bytearray(m.conc[q] for q in range(i - j, i - j + n))
        else:
            d = bytearray(solve.bytes_of(p, p.fields[fid], old))
        d[j] = b
        fs[key] = {"hex": bytes(d).hex()}
    # (what a file statement gives says its status too, the one the model
    # took it to have: without one it is what the statement usually has)
    for i, (r, fid, j) in enumerate(m.what):
        if fid == "status" and not j and r in told \
                and "status" not in w2.results[r]:
            w2.results[r]["status"] = bytes(
                new.get(q, m.conc[q]) for q in (i, i + 1)).decode("latin-1")
    # The record a READ did not get (Follow.no_record) is in the record
    # area if the status says there is a record, and only then.  A tape
    # is taken as it is, whatever its status says: so the record is
    # given, all of it, where the status is one now, and not where it
    # is not.
    for st, rec in getattr(m, "absent", {}).items():
        r, fid, _ = m.what[rec]
        if r >= len(w2.results):
            continue
        res = w2.results[r]
        there = str(res.get("status", chr(new.get(st, m.conc[st]))))[:1] \
            == "0"
        fs = dict(res.get("fields", {}))
        if there and f"#{fid}" not in fs:
            n = sum(1 for q in m.what if q[0] == r and q[1] == fid)
            fs[f"#{fid}"] = {"hex": bytes(
                new.get(q, m.conc[q]) for q in range(rec, rec + n)).hex()}
        elif not there:
            fs.pop(f"#{fid}", None)
        if fs:
            res["fields"] = fs
        else:
            res.pop("fields", None)
    for name, changed in started.items():
        at = m.entry_at[name]
        n = sum(1 for q in m.what if q[0] < 0 and q[1] == name)
        d = bytearray(m.conc[q] for q in range(at, at + n))
        for j, b in changed.items():
            d[j] = b
        if name in m.texts:
            # (a buffer: a text of its bytes, and it may be longer than
            # the item the program has it as)
            old = w2.entry.get(name)
            w2.entry[name] = bytes(d).decode("latin-1") + (
                old[n:] if isinstance(old, str) else "")
        else:
            w2.entry[name] = {"hex": bytes(d).hex()}
    return w2


def start_storage(g, p, w=None):
    """The program's storage as it is when it is entered, or None.  w: a
    witness that starts with items set, as it is then"""
    from witgen import ENTRY, Witness
    c, _ = g.play(w or Witness(), until=(ENTRY, (0, 0)))
    if c is None:
        return None
    try:
        return solve.start_of(p, lambda fid: bytes.fromhex(
            c.get(f"#{fid}", raw=True, prog=g.program)[0].get("hex") or ""))
    finally:
        g.shut(c)


def started_with(g, p, w):
    """The items a run may be started with, as the program has them:
    [(name, item, offset in it, size, whether it is given as a text)].
    Those the witness sets and those it leaves as they are: the buffer
    (the program's item of that name; under CICS, DFHCOMMAREA), its
    length and the other items named for the start."""
    out, seen = [], set()
    for name in (*w.entry, g.buffer, g.buflen, *g.entry_scalars):
        if not name or name in seen:
            continue
        seen.add(name)
        f = p.by_name.get(name)
        size, text = None, False
        if name == g.buffer:
            f, text = f or p.by_name.get("DFHCOMMAREA"), True
            v = w.entry.get(name)
            size = len(v) if isinstance(v, str) else g.bufsize
        if f is None or f["id"] not in p.root:
            continue
        size = min(f["size"], size or f["size"])
        if size > 0:
            out.append((name, p.root[f["id"]], f["offset"], size, text))
    return out


def as_given(dg):
    """What a run was given, as the run itself says it: where a rule
    gave a record, the record it gave"""
    return [{**x["result"], "_cmd": x["_cmd"], "_name": x["_name"],
             **({"_op": x["_op"]} if x["_op"] != "call" else {})}
            for x in dg["externals"]]


def the_solver():
    try:
        import z3
    except ImportError:
        import sys
        sys.path.append(str(solve.Z3_HERE))
        import z3
    return z3


class Search:
    """--method follow: a search made of the above.

    A run that ended is followed; for every decision on it whose other
    way no run has gone yet, the inputs that turn it there are asked
    for (flips()), and the run with those inputs is made.  A run that
    shows something new is a witness, and is followed in its turn: so
    one decision at a time, each from a run that came to it.  The run
    followed next is the one with most such decisions on it, those that
    are asked for (--goal-lines, --skip-paragraphs) before the others.
    """

    def __init__(self, g):
        self.g = g
        self.p = solve.Program(g.cwd, g.program, g.ends)
        self.stats = dict(followed=0, strayed=0, not_followed=0, asked=0,
                          answers=0, runs=0, kept=0, pursued=0, t_follow=0.0,
                          t_ask=0.0, t_on=0.0,
                          t_run=0.0)
        g.stats.setdefault("by_follow", 0)
        HIST.clear()
        self.passed = {}            # outcome -> runs it was not asked on
        self.unended = []           # runs of answers that did not end:
        #                             (witness, decision, way, run it is from)
        self.end_secs = 0.0         # kid_runs(): time to end such runs
        self.owed = []              # put_in(): what a turn had no time for
        self.ufirst = set()         # ... and what had its first pass
        self.vain = set()           # what the run followed was asked for and
        #                             no answer took (written())
        self.tests = {}             # decision -> the places it tests
        self.sought = {}            # (outcome, a decision that made what it
        #                             tests what it is, way) -> times asked
        self.unset = {}             # outcome -> runs on which what sets what
        #                             it tests was asked, and gave nothing
        self.told = {}              # outcome -> what became of it (tell())
        self.behind = {}            # decision no run comes to -> the way
        #                             it waits behind (above_open()), or None
        self.behind_at = -1         # ... worked out with so many outcomes
        self.ways, self.ways_at = {}, -1    # see led_through()
        self.routes, self.t_routes = None, 0.0      # see first_of()
        self.ways_to, self.ways_due = {}, 0.0       # see above_open()
        self.dead = {}              # nearest_ways(): way -> what it costs
        self.request_ranges = {}    # see routes.Routes: set by the search
        #                             that asks for what such code answers
        self.first = {}             # open outcome -> (cost, the way to go
        #                             first or None, times that had failed)
        self.led = 0, 0             # outcomes with such a way, and the ways
        self.led_apart = False      # led_out() has turns of its own
        self.led_own = set()        # paths led_lit() was at
        self.gains = []             # [(seconds, outcomes asked for left)]
        self.static = None          # direct.py's Static
        self.map = None             # context.Map, where runs tell of it
        self.followed_as = None     # the digest of the run followed last
        # runs followed past their records (unroll.py)
        self.graph = None
        self.ustats = dict(t_unmade=0.0, t_led=0.0, led=0, led_runs=0, led_passes=0,
                           led_kept=0, passes=0, questions=0, answers=0,
                           runs=0, kept=0,
                           took=0, choices=0, t_pass=0.0, t_ask=0.0,
                           t_run=0.0, gates=0, puts=0, put_kept=0,
                           t_all=0.0, others=0, t_other=0.0,
                           firsts=0, t_first=0.0)
        self.asked_on = {}          # outcome -> runs it was asked on
        self.ugiven = {}            # tape -> (the run as it was given, its trail)
        self.umode = {}             # records there or not -> answers
        self.uways = {}             # decision -> the ways that gave what it
        #                             lacked (unroll.py), the last first
        self.utried = {}            # outcome -> times a run was unrolled for it
        self.udone = set()          # (tape, outcome) that were
        self.uwhy = {}              # how a pass ended -> times
        self.lwhy = {}              # how a run given the records it asks
        #                             for ended (relit()) -> times
        self.lnotes = {}            # (how a decision of such a model did not
        #                             go as it was to, the decision) -> times
        self.lit_seen = set()       # decisions of the program that runs
        #                             given records make where they have input
        self.lgone = {}             # decision the run came to and its run
        #                             with those records did not -> times
        self.lstats = {"tried": 0, "records": 0, "questions": 0,
                       "own": 0, "of": 0, "off": 0, "taken": 0, "end": 0,
                       "lost": 0, "no_end": 0}
        self.lit = {}               # tape -> (the witness with more input,
        #                             its run), or None (lengthened())
        self.over = {}          # decision -> above_of()
        self.unput = {}         # outcome, ways -> times put in: unmade()
        self.to_put = []            # (outcome, READ, arms): see put_in()
        self.to_unmake = []         # ... of unmade()
        self.gone = set()           # the ways the runs followed went
        self.gone_on = {}           # search -> the runs it went on from
        self.before = {}            # search -> {run_id(): rounds before this
        #                             one that went on from it} (kept.py)
        self.mute = {}              # search -> {open outcome: runs it went on
        #                             from that had nothing to ask about it}
        self.mute_at = {}           # ... -> {(open outcome, arm something
        #                             it tests was last written under): runs}
        self.set_of = {}            # decision -> Static.set_arms, as a set
        self.asked_at = {}          # tape -> where among its decisions the
        #                             run asked for each thing it was given
        self.done = set()           # the tapes that were run
        self.paths = set()          # the paths gone on from without a gain
        self.every = {(d["id"], o) for d in self.p.decisions
                      for o in (True, False)}
        self.line = {d["id"]: d.get("line") for d in self.p.decisions}

    def open(self):
        g = self.g
        return self.every - g.covered - g.impossible()

    def tell(self, key, what, n=1):
        """(counted for the outcome: see waits())"""
        t = self.told.setdefault(key, {})
        t[what] = t.get(what, 0) + n

    def parted(self, key, real, trail):
        """An answer that keeps the path was run, and its outcome was not
        taken: the first decision that went another way than on the run
        it was made from is counted (stalls.py says what it is like).
        The model and the run differ there or before."""
        at = next((b[0] for a, b in zip(real, trail) if tuple(a) != b), None)
        self.tell(key, f"off:{'' if at is None else at}")

    def met(self, m, real, open_):
        """The open outcomes whose decision the followed run came to:
        was there something to ask?  Not where the condition read no
        input in this run (what it tests was set by the program), where
        the run went another way than the model, and where the model
        was not: it left the run before."""
        can = {(x[2], x[3]) for x in m.goals}
        there = {n for n, _, _ in m.trail}
        for n, v in set(real):
            key = (n, not v)
            if key not in open_ or (n, v) in open_:
                continue
            self.tell(key, "on")
            if key not in can:
                self.tell(key, "wrong" if n in m.wrong else
                          "fixed" if n in there else "left")
                # (nothing to ask of it on this run: as one that had
                # no answer, for which run is followed next)
                HIST[key] = HIST.get(key, 0) + 1

    def waits(self, most=25):
        """What the open outcomes wait for, as lines.

        An outcome on a decision that no run comes to waits for a way
        to it: the nearest way above it (Static.above: the arms around
        it, the other side of what leaves its paragraph before it, the
        arms around the places its paragraph is performed from) that no
        run has gone, on a decision that runs do come to.  Many
        outcomes may wait behind one such way, and what became of it
        here says what the search lacks."""
        g, sx = self.g, self.static
        left = sorted(x for x in self.open() if g.is_goal(x[0]))
        if not left or sx is None:
            return []
        come = {d for d, _ in g.covered}
        behind, nothing, gone = {}, 0, 0
        for d, o in left:
            if d in come:
                behind.setdefault((d, o), [0, 0])[0] += 1
                continue
            arms = [a for a in sx.above(d) if a[0] in come]
            arm = next((a for a in arms if a not in g.covered), None)
            if arm is not None:
                behind.setdefault(arm, [0, 0])[1] += 1
            elif arms:
                gone += 1
            else:
                nothing += 1
        out = [f"open outcomes      {len(left)} asked for: "
               f"{sum(v[0] for v in behind.values())} on decisions that runs "
               f"come to, {sum(v[1] for v in behind.values())} behind "
               f"{sum(1 for v in behind.values() if v[1])} ways no run has "
               f"gone, {gone} under ways that were all gone (not together), "
               f"{nothing} with nothing above them come to"]
        rows = sorted(behind.items(), key=lambda x: (-x[1][1], -x[1][0], x[0]))
        for (d, o), (mine, more) in rows[:most]:
            t = self.told.get((d, o), {})
            said = [f"on {t['on']} runs followed"] if t.get("on") else \
                ["on no run followed"]
            for k, text in (("fixed", "{} times its condition read no input"),
                            ("wrong", "{} times the run went another way "
                                      "than the model"),
                            ("left", "{} times the model was not there"),
                            ("set", "what sets it asked {} times"),
                            ("set_ran", "{} such answers run"),
                            ("set_took", "{} of them took it"),
                            ("put", "a record put in before the one that "
                                    "says what sets it {} times"),
                            ("put_ran", "{} such answers run"),
                            ("put_took", "{} of them took it"),
                            ("asked", "asked {} times"),
                            ("none", "{} without an answer"),
                            ("same", "{} with an answer that was run before"),
                            ("ran", "{} answers run"),
                            ("turned", "{} of them took it"),
                            ("before", "{} came to it and went as before"),
                            ("other", "{} did not come to it")):
                if t.get(k):
                    said.append(text.format(t[k]))
            out.append(f"  decision {d} (line {self.line.get(d)}) "
                       f"{'true' if o else 'false'}: "
                       + (f"{more} behind it"
                          + ("" if mine else ", itself not asked for") + "; "
                          if more else "") + ", ".join(said))
        if len(rows) > most:
            out.append(f"  ... and {len(rows) - most} more, "
                       f"{sum(v[1] for _, v in rows[most:])} behind them")
        if self.led[0]:
            out.append(f"  {self.led[0]} of them need another way gone first "
                       f"({self.led[1]} such ways; worked out in "
                       f"{self.t_routes:.0f} s)")
        return out

    def lengthened(self, w, dg):
        """A run whose input ended long before the run did, with more
        of it: (the witness to follow, its run).

        A program may go on for long after a READ told it that there is
        no more: one that asks for what each of its steps is given
        from one file, and takes "no more" as "nothing special".  All
        it does from there on reads no input, so nothing can be asked
        of it, and a record more shows nothing new by itself.  Such a
        run is given records at that READ, each as the record area
        was (a status that says there is one, and nothing else: the
        record before it once more), 1, 2, 4, ... of them as long as
        the part of the run after the end of its input gets shorter;
        the run with the shortest such part is the one followed, its
        records being inputs of their own from then on.  A run that
        ends soon after its input (a loop over a file, and what is
        done at the end) is left as it is: there a record more is
        another round of the loop, not less of the run without input."""
        g = self.g
        key = w.key()
        if key in self.lit:
            return self.lit[key] or (w, dg)
        self.lit[key] = None

        def dark(d):
            """(the place of the first READ that got no record, of a
            file that gave none after it; how many decisions the run
            made after it)"""
            at = d.get("asked_at") or ()

            def got(x):
                return str((x.get("result") or {}).get("status", "00")
                           )[:1] == "0"
            reads = [(i, x) for i, x in enumerate(d.get("externals", ()))
                     if x.get("_op") == "file"
                     and " READ" in x.get("_cmd", "")]
            last = {}               # (file: its last READ that got a record)
            for i, x in reads:
                if got(x):
                    last[x.get("_name")] = i
            for i, x in reads:
                if i < len(at) and not got(x) \
                        and i > last.get(x.get("_name"), -1):
                    # (the decisions that are asked for: a run may go
                    # on for long in code that is not counted, and that
                    # is not the program going on without input)
                    return i, sum(1 for n, _ in list(
                        d.get("trail", ()))[at[i]:] if g.is_goal(n))
            return None, 0
        def long(left, d):
            return left >= DARK and left * 4 >= sum(
                1 for n, _ in d.get("trail", ()) if g.is_goal(n))
        j, left = dark(dg)
        if j is None:
            # (no READ was told that there is no more: a record may have
            # said so, and the program asks for none after it.  Without
            # that record the READ is told, and the rest is as above)
            cut = self.unsaid(w, dg, long)
            if cut is None:
                return w, dg
            asked, was, (w, dg) = w, dg, cut
            j, left = dark(dg)
            if j is not None and long(left, dg):
                w2, dg2 = self.lengthened(w, dg)
                if w2 is not w:
                    self.lit[key] = w2, dg2
                    return w2, dg2
            return asked, was
        if not long(left, dg):
            return w, dg
        base = as_given(dg)
        took = {x for x in dg.get("cov", ()) if g.is_goal(x[0])}

        # A program that reads until it finds the record it wants (the
        # one for the step it is at) goes past any other: a record more
        # is then one more it does not want.  Where the run compared an
        # item of what that READ gave with one the program holds, and
        # found them different, before it found the end, the records it
        # is given have there what the program holds then (direct.py's
        # rule_of, the runtime's "rules"): each is the one wanted.
        def wanted(w1, j1):
            """(the rule the run of w1 shows before the j1-th thing it
            asked for, or None)"""
            try:
                r = self.direct.play(w1)
                node = self.direct.as_node(w1, r.events, r.externals)
                k = -1
                for i, e in enumerate(r.events):
                    if e.get("ev") == "external" and g.is_outbound(e):
                        k += 1
                        if k == j1:
                            return self.direct.rule_of(node, i)
            except Exception:       # noqa: BLE001
                pass
            return None
        rule = wanted(w.clone(w.origin), j)
        if rule is None:
            # (a run that found the end at its first READ compared
            # nothing yet: with one record it does)
            w1 = w.clone(w.origin)
            w1.results = base[:j] + [{"status": "00"}] + base[j:]
            rule = wanted(w1, j + 1)
        if rule is not None and any(
                x["file"] == rule["file"] and x.get("stmt") == rule["stmt"]
                for x in w.rules):
            rule = None

        def tried(filler, n, ruled=False):
            """(the witness with n records more, its run, the outcomes
            asked for that it does not take any more, what is left of
            the run after the end of its input); None: it does not end"""
            w2 = w.clone(origin=f"w{w.id or 0:04d} with {n} more records "
                         f"where its input ended")
            w2.results = base[:j] + [dict(filler) for _ in range(n)] + base[j:]
            if ruled:
                w2.rules = [*w.rules, rule]
                # (what the run was given before is given as it is: the
                # rule is for the records it did not have)
                for i in range(j):
                    r = w2.results[i]
                    if r.get("_cmd") == base[j].get("_cmd"):
                        w2.results[i] = {**r, "free": True}
            dg2 = self.plays([w2])[0]
            self.stats["runs"] += 1
            if not dg2.get("end"):
                return None
            lost = len(took - set(dg2.get("cov", ())))
            return w2, dg2, lost, dark(dg2)[1]
        # What such a record holds is found by trying: the record area
        # as it was (the record before it once more), one of each byte
        # that a blank or an empty record is made of, and the records
        # the run was given at that READ before.  The one with which
        # the run takes what it took, and has least left of itself
        # after its input, is the one it is given more of.
        f = self.p.files.get(dg["externals"][j].get("_name"))
        fillers = [{"status": "00"}]
        if f is not None and f.get("area") is not None:
            area = f["area"]
            size = min(f["max"], self.p.sizes[area]) or self.p.sizes[area]
            key = f"#{area}"
            fillers += [{"status": "00", "fields": {key: {"hex": b * size}}}
                        for b in ("30", "20", "00")]
            seen = set()
            for r in reversed(base[:j]):
                v = (r.get("fields") or {}).get(key)
                if r.get("_cmd") == base[j].get("_cmd") and isinstance(
                        v, dict) and v.get("hex") not in seen \
                        and len(seen) < FILLERS:
                    seen.add(v["hex"])
                    fillers.append({"status": "00", "fields": {key: v}})
        # (it is the run with input to its end if it takes nearly all
        # the run took: not what it took because its input ended)
        few = max(3, len(took) // 10)
        # First with the records the run itself asks for, one by one
        # (unroll.Relight); then, where that did not get far, with
        # records that are all alike.
        lit = self.relit(w, dg, j, left, took, few, dark)
        if lit is not None and lit[3] * 2 < left:
            return self.lit_as(w, lit)
        best, how = None, None
        for ruled in ((True, False) if rule is not None else (False,)):
            for filler in fillers:
                if time.time() > g.deadline:
                    break
                got = tried(filler, 1, ruled)
                if got is not None and got[3] < left and got[2] <= few and (
                        best is None or got[2:] < best[2:]):
                    best, how = got, (filler, ruled)
        if best is None:
            return self.lit_as(w, lit) if lit is not None else (w, dg)
        n = 2
        while n <= LONGER and best[3] and time.time() < g.deadline:
            got = tried(how[0], n, how[1])
            if got is None or got[2] > few or got[3] >= best[3]:
                break
            best = got
            n *= 2
        if how[1]:
            best = self.as_before(w, base, j, rule, best, tried, took,
                                  dark) or best
        if lit is not None and lit[3] <= best[3]:
            best = lit
        return self.lit_as(w, best)

    def unsaid(self, w, dg, long):
        """lengthened(): the run of w without the last record it read,
        and that run, where w's goes on for long after that record
        (long(decisions after it, run)) and asks for no other; else
        None"""
        g = self.g
        at, ex = dg.get("asked_at") or (), dg.get("externals", ())
        got = [i for i, x in enumerate(ex) if x.get("_op") == "file"
               and " READ" in x.get("_cmd", "")
               and str((x.get("result") or {}).get("status", "00"))[:1] == "0"]
        if not got or got[-1] >= len(at) or not long(sum(
                1 for n, _ in list(dg.get("trail", ()))[at[got[-1]]:]
                if g.is_goal(n)), dg):
            return None
        w2 = w.clone(origin=f"w{w.id or 0:04d} without the last record it "
                     f"read")
        w2.results = as_given(dg)[:got[-1]]
        w2.depth = 0
        dg2 = self.plays([w2])[0]
        self.stats["runs"] += 1
        return (w2, dg2) if dg2.get("end") else None

    def relit(self, w, dg, j, left, took, few, dark, again=12):
        """lengthened(): the run with the records it asks for after the
        end of its input, as far as the model gets (unroll.relight).
        (witness, run, outcomes asked for that it takes no more, what
        is left of the run after its input) or None."""
        import unroll as U
        g = self.g
        # (a share of the search's time, and early: what a run with
        # input to its end shows is what the rest of the search asks
        # about)
        if self.stats.get("t_lit", 0.0) > 0.3 * self.seconds + 2 * max(
                U.PASS_SECONDS, self.seconds / 30):
            return None
        f = w.clone()
        f.id, f.results, f.rules = w.id, as_given(dg), []
        real = [tuple(x) for x in dg.get("trail", ())]
        # (not where all this run decides after the end of its input
        # is decided by a run that was given records already: that
        # one is asked about them)
        after = {n for n, _ in real[dg["asked_at"][j]:] if g.is_goal(n)}
        if after <= self.lit_seen:
            return None
        t0 = time.time()
        try:
            got = U.relight(self, w, f, real, dg["asked_at"][j])
        finally:
            self.stats["t_lit"] = self.stats.get("t_lit", 0.0) \
                + time.time() - t0
        if got is None:
            return None
        w2, m = got
        w2.origin = f"w{w.id or 0:04d} with the records it asks for after " \
            f"the end of its input"
        dg2 = self.plays([w2])[0]
        self.stats["runs"] += 1
        lost = len(took - set(dg2.get("cov", ()))) if dg2.get("end") else -1
        left2 = dark(dg2)[1] if dg2.get("end") else -1

        def fed(d):
            """(the READs of a run that got a record)"""
            return sum(1 for x in d.get("externals", ())
                       if x.get("_op") == "file"
                       and " READ" in x.get("_cmd", "")
                       and str((x.get("result") or {}).get("status", "00")
                               )[:1] == "0")
        def lit(d, tr):
            """(how many decisions that are asked for a run makes
            before the end of its input)"""
            k, at = dark(d)[0], d.get("asked_at") or []
            return sum(1 for n, _ in tr[:at[k] if k is not None
                                        and k < len(at) else len(tr)]
                       if g.is_goal(n))
        # (more of its input: more records taken, and more of what is
        # asked for decided while it has input: records the run reads
        # past are no input of what it decides.  What is left of the
        # run after them need not be less: a request that gets its
        # record decides more than one that gets none.)
        more = dg2.get("end") and fed(dg2) > fed(dg) and lit(
            dg2, [tuple(x) for x in dg2.get("trail", ())]) > lit(dg, real)
        # (A run with more of its input: it takes more records, and it
        # ends.  It need not come to all the run came to: what the run
        # did because there was no record it does no more, and a run
        # that ended for want of a record gets further.  Which of the
        # run's decisions it does not come to is said in the log.)
        came = {n for n, _ in took}
        ls = self.lstats
        kind = str(m.why).split(":")[0]
        if m.at_loop is not None:
            n, arms = m.at_loop
            kind += f" (line {self.line.get(n)}; what it tests is written " \
                f"under " + (", ".join(
                    f"{d} {'true' if o else 'false'} (line {self.line.get(d)})"
                    for d, o in arms) or "no decision") + ")"
        self.lwhy[kind] = self.lwhy.get(kind, 0) + 1
        if dg2.get("end"):
            for n in came - {n for n, _ in dg2.get("cov", ())}:
                self.lgone[n] = self.lgone.get(n, 0) + 1
        for key, k in m.notes.items():
            self.lnotes[key] = self.lnotes.get(key, 0) + k
        ls["tried"] += 1
        ls["records"] += len(m.phantoms)
        ls["questions"] += m.nq
        ls["own"] += m.ti
        ls["of"] += len(m.targets)
        ls["off"] += m.off
        if not dg2.get("end"):
            ls["no_end"] += 1
        elif not more:
            pass
        else:
            ls["taken"] += 1
            ls["end"] += left2 < DARK
        if os.environ.get("FOLLOW_TRACE"):
            got_, was = [tuple(x) for x in dg2.get("trail", ())], \
                [(n, v) for n, _, v in m.trail]
            k = next((i for i, (a, b) in enumerate(zip(got_, was))
                      if a != b), min(len(got_), len(was)))
            g.log(f"follow: w{w.id or 0:04d}: the model made {len(was)} "
                  f"decisions, the run of its records {len(got_)}; other "
                  f"from {k}"
                  + (f" (decision {got_[k][0]}, line "
                     f"{self.line.get(got_[k][0])}, the run "
                     f"{got_[k][1]}; the model decision {was[k][0]}, line "
                     f"{self.line.get(was[k][0])}, {was[k][1]})"
                     if k < len(got_) and k < len(was) else ""))
            if dg2.get("end") and lost:
                g.log(f"follow: w{w.id or 0:04d}: it takes no more: " + ", ".join(
                    f"{d} {o} (line {self.line.get(d)})" for d, o in sorted(
                        took - set(dg2.get("cov", ())))[:16]))
            g.log(f"follow: w{w.id or 0:04d}: {left} decisions after the end "
                  f"of its input; followed with {len(m.phantoms)} records "
                  f"that do not exist, {getattr(m, 'dropped', 0)} of them "
                  f"not given (read after the last decision it had as the "
                  f"run made it) ({m.nq} questions, {m.n_late} of them "
                  f"of records the solver had let go in {m.t_late:.1f} s; "
                  f"{time.time() - t0:.1f} s, {m.why}; {m.ti} of "
                  f"{len(m.targets)} of its own decisions, {m.off} not as "
                  f"it made them): its run "
                  + (f"has {left2} left, takes {lost} of {len(took)} "
                     f"outcomes no more" if dg2.get("end")
                     else "does not end"))
        if not more:
            return None
        # (what it decides where it has input: from where the run's
        # input ended to where its own does)
        j2, at2 = dark(dg2)[0], dg2.get("asked_at") or []
        trail2 = [tuple(x) for x in dg2.get("trail", ())]
        upto = at2[j2] if j2 is not None and j2 < len(at2) else len(trail2)
        self.lit_seen |= {n for n, _ in trail2[dg["asked_at"][j]:upto]
                          if g.is_goal(n)}
        if left2 >= DARK and again > 0 and time.time() < g.deadline \
                and str(m.why) in ("its time was up", "too many questions"):
            # (the model did not get to the run's end: on from where
            # it got to, with the records it has by now)
            w3 = w2.clone(w2.origin)
            w3.id, w3.results, w3.rules = w.id, as_given(dg2), []
            on = self.relit(w3, dg2, dark(dg2)[0], left2, took, few, dark,
                            again - 1)
            if on is not None:
                return on
        return w2, dg2, lost, left2

    def lit_as(self, w, best):
        """lengthened(): the run with more input, as the one that is
        followed in the place of w"""
        g = self.g
        w2, dg2 = best[0], best[1]
        if w2 is w:
            return w, dg2
        self.stats["lit"] = self.stats.get("lit", 0) + 1
        # (what a rule gave is in the tape as any other record)
        w2.results, w2.rules = as_given(dg2), list(w.rules)
        if g.shows_new(dg2):
            kept = g.consider(w2, dg2, w2.origin, how="follow")
            if kept is not None:
                self.stats["kept"] += 1
        # (followed in the place of w: what w takes it need not take)
        w2.id = w2.id if w2.id is not None else w.id
        w2.depth = 0
        w2.trail = [tuple(x) for x in dg2.get("trail", ())]
        w2.flipset = self.flipped(w2)
        self.lit[w.key()] = self.lit[w2.key()] = (w2, dg2)
        return w2, dg2

    def as_before(self, w, base, j, rule, best, tried, took, dark):
        """lengthened(): the records a rule gave, each holding what the
        last record of the run with the same wanted item held.  A
        program that looks for the record of the step it is at has
        been given such records before its input ended, and what they
        held besides the item it looked for is what such a record
        holds: more likely than a record of zeros to take the run where
        it went.  Kept if the run with them takes no less of what the
        run took and has no more left after its input."""
        g, p = self.g, self.p
        f = p.files.get(base[j].get("_name"))
        if f is None or f.get("area") is None or len(rule["fields"]) != 1:
            return None
        (name, spec), = rule["fields"].items()
        if name[:1] != "#" or not isinstance(spec, dict):
            return None
        fld, key = p.fields[int(name[1:])], f"#{f['area']}"
        lo = spec.get("at") or 0
        n = spec.get("len") or fld["size"] - lo
        at = fld["offset"] + lo
        last = {}
        for r in base[:j]:
            v = (r.get("fields") or {}).get(key)
            if r.get("_cmd") == base[j].get("_cmd") and isinstance(v, dict) \
                    and str(r.get("status", "00"))[:1] == "0":
                rec = bytes.fromhex(v["hex"])
                if len(rec) >= at + n:
                    last[rec[at:at + n]] = v
        if not last:
            return None
        given, changed = [], 0
        for i, r in enumerate(as_given(best[1])):
            v = (r.get("fields") or {}).get(name)
            if i >= j and r.get("_cmd") == base[j].get("_cmd") \
                    and isinstance(v, dict):
                had = last.get(bytes.fromhex(v["hex"])[lo:lo + n])
                if had is not None:
                    r = {**r, "fields": {key: had}}
                    changed += 1
            given.append(r)
        if not changed:
            return None
        w3 = w.clone(origin=best[0].origin)
        w3.results = given
        dg3 = self.plays([w3])[0]
        self.stats["runs"] += 1
        if not dg3.get("end"):
            return None
        lost = len(took - set(dg3.get("cov", ())))
        left = dark(dg3)[1]
        if lost > best[2] or left > best[3]:
            return None
        return w3, dg3, lost, left

    def followed(self, w):
        """(the machine after the run of w, w as its run was given it,
        its decisions), or None"""
        g, p = self.g, self.p
        t0 = time.time()
        dg = self.plays([w])[0]
        if dg.get("end") and not w.depth:
            w, dg = self.lengthened(w, dg)
        self.stats["t_run"] += time.time() - t0
        if not dg.get("end"):
            return None
        f = w.clone()
        f.id, f.results, f.rules = w.id, as_given(dg), []
        results, start, entry = self.given_to(w, f)
        if start is None:
            return None
        T.reset()
        t0 = time.time()
        real = [tuple(x) for x in dg.get("trail", ())]
        try:
            m = Follow(p, {k: list(v) for k, v in start.items()}, results,
                       entry, real)
        except Unsupported:
            return None
        m.by = t0 + max(self.seconds / 20, ONE)
        try:
            solve.deep(m.run, by=m.by)
        except Departed:
            pass
        except TimeoutError:
            m.unknown["its time was up" if time.time() >= m.by
                      else "its terms were too many"] = 1
        except Exception as e:      # noqa: BLE001
            g.log(f"follow: w{w.id or 0:04d} not followed to its end: "
                  f"{type(e).__name__}: {e}")
        self.stats["t_follow"] += time.time() - t0
        self.stats["followed"] += 1
        self.followed_as = dg
        got = [(n, v) for n, _, v in m.trail]
        if got != real:
            # (the model is another reading of the program: its answers
            # past this are for a run that is not this one)
            self.stats["strayed"] += 1
            k = next((i for i, (a, b) in enumerate(zip(got, real))
                      if a != b), min(len(got), len(real)))
            at = real[k][0] if k < len(real) else None
            if self.stats["strayed"] <= 20:
                g.log(f"follow: w{w.id or 0:04d}: the model made {len(got)} "
                      f"decisions, the run {len(real)}; other from {k}"
                      + (f" (decision {at}, line {self.line.get(at)})"
                         if at is not None else "")
                      + "".join(f"; not followed: {why} ({n})" for why, n in
                                sorted(m.unknown.items(),
                                       key=lambda x: -x[1])[:2]))
        return m, f, real

    def given_to(self, w, f):
        """(the results of the run as the machine takes them, the
        storage it starts with or None, the items it is started with)"""
        g, p = self.g, self.p
        results = [{**r.get("fields", {}),
                    "return_code": r.get("return_code", 0),
                    **{k: r[k] for k in ("status", "value", "hex") if k in r}}
                   for r in g.answers(f)]
        # (what it was started with is input as what it read is)
        start, entry = self.start, started_with(g, p, f)
        if w.entry:
            start = start_storage(g, p, f)
        return results, start, entry

    def above_open(self, d, come=None):
        """The way that a decision no run comes to waits behind: the
        first that no run has gone on the cheapest way through the
        program to it (routes.py), where that is a way of a decision runs
        do come to (waits()); else the nearest such way above it; None
        where there is none."""
        g = self.g
        if self.behind_at != len(g.covered):
            self.behind, self.behind_at = {}, len(g.covered)
            t0 = time.time()
            if t0 >= self.ways_due:
                self.ways_to = self.nearest_ways(t0)
                now = time.time()
                self.t_routes += now - t0
                # (a small part of the time in a large program)
                self.ways_due = now + 20 * (now - t0)
        if d not in self.behind:
            if come is None:
                come = {a for a, _ in g.covered}
            a = self.ways_to.get(d)
            if a is None or a[0] not in come or a in g.covered:
                a = next((a for a in self.static.above(d)
                          if a[0] in come and a not in g.covered), None) \
                    if self.static is not None else None
            self.behind[d] = a
        return self.behind[d]

    def nearest_ways(self, t0):
        """Routes.nearest(), which does not look at what a way needs.
        Where first_of() finds that one many decisions would wait behind
        can not be gone (nothing in the program gives what it needs),
        those wait for another: it is made dear, and they are looked at
        again."""
        g, routes = self.g, self.routes_of()
        vain = {k: v // STALE for k, v in HIST.items() if v >= STALE}
        for _ in range(DEAD):
            got = routes.nearest(g.covered, {**vain, **self.dead})
            until = time.time() + max(1.0, 4 * (time.time() - t0))
            most = collections.Counter(
                a for d, a in got.items() if a is not None
                and a not in self.dead and d != a[0])
            new = [a for a, n in most.most_common(DEAD) if n >= DEAD
                   and self.first_of(a, until) is None
                   and self.first.get(a, (0,))[0] == -1]
            if not new:
                break
            self.dead.update(dict.fromkeys(new, NO_ROUTE))
        return got

    def routes_of(self):
        """routes.py for the program"""
        if self.routes is None:
            import routes
            g = self.g
            self.routes = routes.Routes(
                self.p, g.ends, self.start,
                {x[1] for w in g.witnesses for x in started_with(
                    g, self.p, w)}, self.request_ranges)
        return self.routes

    def from_which(self, x):
        """The runs to follow past their records toward the outcome x.

        Those that come to the decision it waits at: its own, or that
        of the nearest way above it that no run has gone (waits()).
        Of them the ones that come to it last before they end: what
        such a run still asks for after its records is then asked for
        near that decision.  Of two alike the one that was given less;
        not two that end at the same decision.  Where no run comes to
        it, the runs that were given least: with them most of what the
        outcome needs is still to come."""
        g = self.g
        d = x[0]
        if (d, True) not in g.covered and (d, False) not in g.covered:
            arm = self.above_open(d)
            d = arm[0] if arm is not None else None
        rows = []
        for v in g.witnesses:
            if getattr(v, "lastat", None) is None:
                # (where each decision is last come to in the run, and
                # whether a READ of it gave no record)
                v.lastat = {n: i for i, (n, _) in enumerate(v.trail)}
                v.no_record = any(
                    " READ" in r.get("_cmd", " READ")
                    and str(r.get("status", "10"))[:1] != "0"
                    for r in v.results)
            at = v.lastat.get(d) if d is not None else None
            # (one that had a record at every READ can still be given
            # one more in between, if it comes to the decision: puts())
            if v.trail and (v.no_record or at is not None):
                rows.append((at is None,
                             len(v.trail) - at if at is not None else 0,
                             len(v.results), len(rows), v))
        rows.sort(key=lambda r: r[:4])
        out, ends = [], set()
        for r in rows:
            v = r[4]
            if v.trail[-1][0] not in ends or r[0]:
                ends.add(v.trail[-1][0])
                out.append(v)
                if len(out) >= U_SHORT:
                    break
        return out

    def puts(self, w, f, real, x):
        """The READs of a run before which a record that does not exist
        is put in, toward the outcome x: the ones nearest before the
        last time the run came to the decision x waits at (its own, or
        that of the way it waits behind), the nearest first.  Where
        among its decisions the run asked for each thing it was given
        is seen by going through it once with its inputs as they are
        (Asked)."""
        d = x[0]
        if (d, True) not in self.g.covered and (d, False) not in self.g.covered:
            arm = self.above_open(d)
            d = arm[0] if arm is not None else None
        t = next((i for i in range(len(real) - 1, -1, -1)
                  if real[i][0] == d), None) if d is not None else None
        if t is None:
            return []
        key = w.key()
        if key not in self.asked_at:
            self.asked_at[key] = None
            results, start, entry = self.given_to(w, f)
            if start is not None:
                T.reset()
                try:
                    m = Asked(self.p, {k: list(v) for k, v in start.items()},
                              results, entry, real)
                    m.by = time.time() + max(self.seconds / 100, ONE)
                    try:
                        solve.deep(m.run, by=m.by)
                    except (Departed, TimeoutError):
                        pass
                    self.asked_at[key] = m.asked_at
                except Exception as e:   # noqa: BLE001
                    if os.environ.get("FOLLOW_TRACE"):
                        self.g.log(f"unroll: the run of w{w.id or 0:04d} "
                                   f"was not gone through: "
                                   f"{type(e).__name__}: {e}")
        at = self.asked_at[key]
        if not at:
            return []
        out = [k for k in range(min(len(at), len(f.results)) - 1, -1, -1)
               if at[k] <= t and " READ" in f.results[k].get("_cmd", "")]
        return out[:U_PUTS]

    def unrolls(self, w, f, real, until):
        """The run of w followed past its records toward the outcomes
        no run has taken (unroll.py): those it was followed for least
        often first, a few of them each time."""
        import unroll as U
        g, st = self.g, self.ustats
        if self.graph is None:
            self.graph = U.Graph(self.p, g.ends)
        idle = w is None            # (nothing else to do: see turns())
        spent = self.own_time()
        if not idle and st["t_pass"] + st["t_run"] > U_SHARE * spent + 1.0:
            return False
        # (the outcomes that run after run was asked for and did not
        # give; all that are open, once a part of the time is gone)
        late = idle or spent > U_LATE * self.seconds
        goals = [x for x in self.open() if g.is_goal(x[0])
                 and x[0] in self.graph.test
                 and (late or self.asked_on.get(x, 0) >= U_ASKED)]
        # An outcome on a decision no run comes to waits behind a way
        # that no run has gone (waits()), and many may wait behind one:
        # that way is gone toward, so many more times the more wait
        # behind it, and what waits behind it after that.
        come = {d for d, _ in g.covered}
        wait = {}
        for x in goals:
            if x[0] not in come:
                arm = self.above_open(x[0], come)
                if arm is not None:
                    wait[arm] = wait.get(arm, 0) + 1
        goals += [a for a in wait if a not in goals
                  and a[0] in self.graph.test]
        goals.sort(key=lambda x: (
            self.utried.get(x, 0) - wait.get(x, 0).bit_length()
            if x[0] in come else self.utried.get(x, 0) + 2,
            -self.asked_on.get(x, 0), x))
        log = g.log if os.environ.get("FOLLOW_TRACE") else None
        n = 0
        for x in goals:
            if time.time() > until - 1 or not idle and (
                    n >= U_EACH or st["t_pass"] + st["t_run"]
                    > U_SHARE * self.own_time() + 1):
                break
            if idle and self.new:
                break
            if x in g.covered:
                continue
            w1 = next((v for v in (*self.from_which(x),
                                   *([] if idle else [w]))
                       if (v.key(), x) not in self.udone), None)
            if w1 is None:
                continue
            n += 1
            self.udone.add((w1.key(), x))
            self.utried[x] = self.utried.get(x, 0) + 1
            st["gates"] += 1
            if w1 is w:
                f1, real1 = f, real
            else:
                if w1.key() not in self.ugiven:
                    dg1 = self.plays([w1])[0]
                    f1 = w1.clone()
                    f1.id, f1.results, f1.rules = w1.id, as_given(dg1), []
                    self.ugiven[w1.key()] = (
                        f1, [tuple(y) for y in dg1.get("trail", ())])
                f1, real1 = self.ugiven[w1.key()]
            # (past the end of what it was given; then with a record
            # put in before one it had, at the READs nearest before the
            # decision the outcome waits at)
            ended = any(" READ" in r.get("_cmd", "") and
                        str(r.get("status", "10"))[:1] != "0"
                        for r in f1.results)
            for put in (*([None] if ended else []),
                        *self.puts(w1, f1, real1, x)):
                if put is not None and (
                        x in g.covered or time.time() > until - 1):
                    break
                w2 = U.unroll(self, w1, f1, real1, x, log, until, put)
                if put is not None:
                    st["puts"] += 1
                self.ran_past(w1, x, put, w2, log)
        return bool(self.new)

    def ran_past(self, w1, x, put, w2, log):
        """(unrolls(), put_in(): the answer of a run followed past its
        records toward the outcome x is run.  Did it take the outcome?)"""
        g, st = self.g, self.ustats
        if w2 is None or w2.key() in self.done:
            return False
        self.done.add(w2.key())
        t0 = time.time()
        w2.goal = x
        dg = self.plays([w2])[0]
        st["t_run"] += time.time() - t0
        st["runs"] += 1
        trail = [tuple(y) for y in dg.get("trail", ())]
        st["took"] += x in trail
        step = getattr(w2, "step", None)
        if log:
            log(f"unroll: the answer's run: {len(trail)} decisions, "
                f"{len(dg.get('externals', ()))} results; the "
                f"outcome {'taken' if x in trail else 'not taken'}")
        if dg.get("end") and g.shows_new(dg) and g.consider(
                w2, dg, ("followed past its records" if put is None
                         else f"a record put in before what READ "
                         f"{put} had") + f" toward decision "
                f"{x[0]} (line {self.line.get(x[0])}) "
                f"{'true' if x[1] else 'false'} from the run of "
                f"w{w1.id or 0:04d}", how="follow") is not None:
            st["kept"] += 1
            st["put_kept"] += put is not None
            w2.depth = 0
            w2.flipset = self.flipped(w2)
            self.new.append(w2)
        elif step in trail and w1.depth < DEPTH and dg.get("end") \
                and any(d == x[0] for d, _ in trail) \
                and hash(tuple(trail)) not in self.paths:
            # (it has one of the things the outcome wants: it is gone on
            # from, as in written())
            self.paths.add(hash(tuple(trail)))
            self.stats["pursued"] += 1
            w2.trail, w2.depth, w2.toward = trail, w1.depth + 1, x
            w2.flipset = self.flipped(w2)
            self.new.append(w2)
        return x in trail

    def led_out(self, until, idle=False):
        """Runs that do not end and take what no run that ends does
        (direct.py's strays, whichever search made them): followed past
        their input toward the way out of the loop they stay in, and to
        the end of the program (unroll.py).  A loop that asks a routine
        for the next thing until it is told that there is no more, one
        such loop in another: what tells it so is asked for, with
        everything that is on the way to it.  That is the way on for
        all that comes after the loop, and nothing else gives it.  Is
        there a run to follow now?"""
        import unroll as U
        g, d, st = self.g, self.direct, self.ustats
        if self.graph is None:
            self.graph = U.Graph(self.p, g.ends)
        log = g.log if os.environ.get("FOLLOW_TRACE") else None
        none = not g.witnesses      # (does no run end yet?  Then one that
        #                             does is all that is wanted here)
        worth = self.wanted() if d.strays or d.unseen else {}
        while (d.strays or d.unseen) and time.time() < until - 1 and (
                idle or st["t_led"] <= LED_SHARE * self.own_time() + 1.0) \
                and not (none and g.witnesses):
            t0 = time.time()
            if d.unseen:
                # (first it is seen what it did)
                d.sight(worth)
                if not d.strays:
                    st["t_led"] += time.time() - t0
                    continue
            # (the one that has most of what is open, and of what waits
            # behind that)
            key = max(d.strays, key=lambda k: (sum(
                worth.get(x, 1) for x in k - g.covered) >> 2 * getattr(
                    d.strays[k], "tries", 0), -len(k)))
            w = d.strays.pop(key)
            d.led.add(key)
            if not key - g.covered:
                continue
            st["led"] += 1
            # (one has a pass's time, and twice that each time it is
            # tried again; all there is, as long as no run ends)
            tries = getattr(w, "tries", 0)
            by = until if not g.witnesses else min(until, t0 + (
                U.PASS_SECONDS + self.seconds / 100) * (1 << tries))
            w2 = w
            for _ in range(LED_ON):
                w2 = self.led_on(w2, key, by, log, worth)
                if w2 is None or not w2.stays:
                    break
            if w2 is None and time.time() > by - 1 and (
                    by == until or tries < LED_TRIES):
                # (it was out of time, not of ways: again the next time)
                w.tries = tries + (by < until)
                d.strays[key] = w
                d.led.discard(key)
            left = key - g.covered
            if w2 is not None and not w2.stays and left < key \
                    and left not in d.led:
                # (it was led out from where it took the best of it: once
                # more for what it took after that)
                d.strays.setdefault(left, w)
            st["t_led"] += time.time() - t0
        return bool(self.new)

    def led_on(self, w, key, until, log, worth, lit=False):
        """(led_out(): one run led to its end.  The run made of it:
        w.stays, if it does not end either.  What it is there for is what
        it was made for, or of what it took and no other run did the
        outcome that is worth most, the first of them)"""
        import unroll as U
        g, d, st = self.g, self.direct, self.ustats
        r = d.partial(w)
        node = d.as_node(w, r.events, r.externals)
        trail, ext = node.trail, node.ext
        # (what it was given, up to the first thing there was none for
        # after the last there was)
        res = node.wit.results
        last = max((i for i, x in enumerate(res) if x.get("fields")
                    and str(x.get("status", "00"))[:1] == "0"), default=-1)
        f = node.wit.clone()
        # (with the values its rules gave, not with the rules: they would
        # change the records that lead it out)
        f.id, f.results, f.rules = w.id, res[:last + 2], []
        w1 = w.clone(w.origin)
        w1.id = w.id
        # (what it took that no other run does, in the order it did:
        # what of that comes after its input ended is asked for again)
        first = {}
        for i, x in enumerate(trail):
            if x in key and x not in g.covered:
                first.setdefault(x, i)
        want = [x for x, i in sorted(first.items(), key=lambda y: y[1])
                if ext[i] > last + 1 and x[0] in self.graph.test]
        goals = sorted(first, key=lambda x: (
            x != getattr(w, "goal", None), -worth.get(x, 1), first[x]))
        # (one for each place in what it was given: those taken at the
        # same place go together)
        at = {}
        for x in goals:
            at.setdefault(ext[first[x]], x)
        w2 = None
        # (as long as no run is known that ends, any end will do)
        for floor, goal in (list(at.items())[:LED_FOR] if g.witnesses
                            else [(0, None)]):
            w2 = U.leave(self, w1, f, trail, set(self.open()), log, until,
                         want, floor, goal)
            if w2 is not None and w2.key() not in self.done \
                    or time.time() > until - 1:
                break
        if w2 is None and g.witnesses and not lit:
            return self.led_lit(w, w1, res, trail, ext, [
                (first[x], x) for x in goals], until, log, worth)
        if w2 is None or w2.key() in self.done:
            return None
        self.done.add(w2.key())
        dg = d.plays([w2], unstick=False)[0]
        st["led_runs"] += 1
        w2.stays = not dg.get("end")
        if log:
            log(f"unroll: led out: the run "
                f"{'does not end' if w2.stays else 'ends'}, "
                f"{len(dg.get('trail', ()))} decisions")
        if not w2.stays:
            if not g.shows_new(dg) or g.consider(
                    w2, dg, f"a run from w{w.id or 0:04d} that did not end, "
                    f"led to its end", how="follow") is None:
                return None
            st["led_kept"] += 1
            w2.depth = 0
            w2.flipset = self.flipped(w2)
            self.new.append(w2)
        return w2

    def led_lit(self, w, w1, res, trail, ext, goals, until, log, worth):
        """(led_on(): a run that found the end of its input early, went on
        long after it, took something there, and does not end: what would
        end it comes from the input that is at its end, and a program does
        not read on after that.  It is given the records it asks for from
        there on, along its own path to what it took (unroll.relight), and
        is led out from there.  res: all it was given; goals: [(place in
        the trail, outcome)])"""
        import unroll as U
        g, d, st = self.g, self.direct, self.ustats
        reads = [(i, x) for i, x in enumerate(res)
                 if x.get("_op") == "file" and " READ" in x.get("_cmd", "")]
        gave = {x.get("_name"): i for i, x in reads
                if str(x.get("status", "00"))[:1] == "0"}
        j = next((i for i, x in reads if str(x.get("status", ""))[:1] == "1"
                  and i > gave.get(x.get("_name"), -1)), None)
        at = None if j is None else next(
            (i for i, k in enumerate(ext) if k > j), None)
        if at is None:
            return None
        graph = self.graph
        for e, x in [y for y in goals if y[0] >= at][:LED_FOR]:
            # (to the next decision after it that can be gone toward)
            while e + 1 < len(trail):
                e += 1
                n = trail[e][0]
                if g.is_goal(n) and n in graph.test and n not in graph.fdec:
                    break
            own = hash((at, tuple(trail[:e + 1])))
            if own in self.led_own or time.time() > until - 1:
                continue
            self.led_own.add(own)
            t0 = time.time()
            f = w1.clone()
            f.id, f.results, f.rules = w.id, res[:ext[e]], []
            got = U.relight(self, w1, f, trail[:e + 1], at)
            if log:
                log(f"unroll: led out: {x} was taken after the end of the "
                    f"input at READ {j}: " + (
                        "nothing" if got is None else
                        f"{len(got[1].phantoms)} records, {got[1].ti} of "
                        f"{len(got[1].targets)} of its own decisions, "
                        f"{got[1].why}") + f"; {time.time() - t0:.1f} s")
            if got is None or got[0].key() in self.done:
                continue
            w2 = got[0]
            self.done.add(w2.key())
            w2.goal, w2.origin = x, f"w{w.id or 0:04d} with the records it " \
                f"asks for after the end of its input"
            dg = d.plays([w2], unstick=False)[0]
            st["led_lit"] = st.get("led_lit", 0) + 1
            w2.stays = not dg.get("end")
            if not w2.stays:
                if g.shows_new(dg) and g.consider(
                        w2, dg, w2.origin, how="follow") is not None:
                    w2.depth = 0
                    w2.flipset = self.flipped(w2)
                    self.new.append(w2)
                    return w2
                continue
            took = [(y["id"], y["outcome"]) for y in d.partial(w2).events
                    if y.get("ev") == "decision"
                    and y.get("prog") == g.program]
            new = frozenset(y for y in set(took)
                            if y not in g.covered and g.is_goal(y[0]))
            if log:
                log(f"unroll: led out: with them it takes {len(new)} that no "
                    f"run that ends does, {'' if x in new else 'not '}what it "
                    f"is for")
            if new:
                w3 = self.led_on(w2, new, until, log, worth, True)
                if w3 is not None:
                    return w3
        return None

    def read_by(self, m, f, c):
        """The READ that gave the record a condition of the followed
        run read (the last of them, where it read several): its number
        among the things the run was given, or None."""
        r = max((m.what[i][0] for i in m.inputs_of(c)), default=-1)
        if 0 <= r < len(f.results):
            had = f.results[r]
            if " READ" in had.get("_cmd", "") \
                    and str(had.get("status", "00"))[:1] == "0":
                return r
        return None

    def tested(self, d):
        """The places a decision tests"""
        got = self.tests.get(d)
        if got is None:
            sx = self.static
            got = self.tests[d] = [r for r in (
                sx.ranges({"f": f}) for f in sx.fields_of.get(d, ())) if r]
        return got

    def nearest_to(self, d, at, known_):
        """The way to a decision a run did not come to: at the nearest
        decision around it that the run did come to and went the other
        way at.  (However many are around it that the run did not come
        to: a WHEN is under the other side of every WHEN before it.
        known_: those found for the run so far.)"""
        if d not in known_:
            above = self.static.above(d)
            known_[d] = next(((a, way) for a, way in (
                above if ABOVE_ALL else above[:12])
                if (a, not way) in at), None)
        return known_[d]

    def unmade(self, m, f, key, real, t, by, at, nearest):
        """written(): what the outcome `key` tests was made what it is
        under a decision that read no input either: a field that was
        never given is blank, and the message about it is there before
        the one that is wanted.  Nothing can be asked of such a
        decision.  It goes the other way after a record that gives what
        it tests: that record is put in before it, and the way it is
        to go is had on the way to the outcome.  t: the place of the
        outcome's decision in the run.  Gives what put_at() gives."""
        ways, where, fixed = {}, {}, {}
        for j, place, n in m.made_under(
                m.tests_at(t, self.tested, key[0]), t, self.tested,
                self.above_of, UNMADE):
            if place is None:
                continue
            d, way = real[j]
            where[-1 - n] = (n,)
            for arm in self.static.writing((place,)):
                a = arm if arm[0] in by else None \
                    if (arm[0], True) in at or (arm[0], False) in at \
                    else self.nearest_to(arm[0], at, nearest)
                if a is not None and arm[0] != d:
                    chain = (arm,) if j == t else (arm, (d, not way))
                    ways.setdefault(a, []).append((chain, -1 - n))
                    fixed[chain] = fixed.get(chain, True) \
                        and not self.static.copies_in(arm, place)
        out = []
        for a, those in ways.items():
            for one in those:
                out += self.put_at(m, f, key, {a: one}, by, where)
        # (those put in least often for the outcome first: runs that are
        # alike have the same ones)
        # (... and those that bring a value in before those that clear it)
        out.sort(key=lambda x: (self.unput.get(x[2], 0), fixed[x[2]]))
        return out[:UNMADE_EACH]

    def above_of(self, d):
        """The ways a decision is come to under (Static.above), as a set"""
        got = self.over.get(d)
        if got is None:
            got = self.over[d] = frozenset(self.static.above(d))
        return got

    def put_at(self, m, f, key, ways, by, where):
        """written(): the READs before which a record is put in for the
        outcome `key` (put_in()), as (outcome, READ, arms to go toward).

        ways: the ways the run did not go that lead to an arm which
        writes what the outcome waits for (the arm itself, or the
        nearest way above it that the run came to), each with the arms
        to be had from there and the decision the last write is for.
        The run came to the decision of such a way, time after time,
        on what a READ gave it, and went the other way.  Changing that
        record takes from the run what the record gave it; a record
        put in before it is read by the same READ and comes to that
        decision in its place, and the run has both.  The time that is
        nearest before the decision the write is for is the place
        (what is written there is still as it was written when it is
        tested); of the ways, the few that are nearest so."""
        out = []
        for (a, way), (chain, anchor) in ways.items():
            marks, best = where.get(anchor, ()), None
            for x in by.get(a, ()):
                i = bisect.bisect_right(marks, x[4])
                if x[3] == way and i < len(marks) and (
                        best is None or marks[i] - x[4] < best[0]):
                    best = (marks[i] - x[4], x)
            r = self.read_by(m, f, best[1][1]) if best is not None else None
            if r is not None:
                out.append((best[0], len(out), key, r, chain))
        return [x[2:] for x in sorted(out)[:WRITERS]]

    def kid_runs(self, wits):
        """The runs of a run's answers.  One that does not end is given
        an end (direct.py's plays()) as long as such runs had no more
        than a part of this search's time: each takes as long as many
        questions, and those let go of have what is left at the end
        (retried())."""
        d = self.direct
        may = self.end_secs <= ENDS_SHARE * self.own_time()
        had = d.stuck_secs
        out = self.plays(wits, unstick=may)
        self.end_secs += d.stuck_secs - had
        if not may:
            for w, dg in zip(wits, out):
                if not dg.get("end"):
                    d.stray(w, dg.get("trail", ()))
        return out

    def pay(self, until):
        """The records that were to be put in runs followed before, and
        that their turns had no time for (put_in())"""
        rows, self.owed = self.owed, []
        for k, (w, f, real, puts, unmake) in enumerate(rows):
            if time.time() > until - 1:
                self.owed += rows[k:]
                break
            if f is None:
                # (of the round before: the run as it was given, and
                # its decisions, as followed() has them)
                dg = self.plays([w])[0]
                if not dg.get("end"):
                    continue
                # (the witness it is, if it is one)
                w.id = next((v.id for v in self.g.witnesses
                             if v.key() == w.key()), None)
                f = w.clone()
                f.id, f.results, f.rules = w.id, as_given(dg), []
                real = [tuple(x) for x in dg.get("trail", ())]
            self.put_in(w, f, real, puts, until, unmake)

    def put_in(self, w, f, real, puts, until, unmake=False):
        """written(): what an outcome tests is written under a way the
        run did not go.  Its decision, or the nearest above it that the
        run came to, went the other way on what a READ gave it, and
        changing that record takes from the run a record it had (what
        it did with it is not done any more).  So a record that does
        not exist is put in before it (unroll.unroll, put): it is read
        by the same READ and comes to that decision in the other's
        place, and it is asked to go toward the arm that writes, and
        then to the outcome; what the run was given comes after it, as
        it was.  puts: (outcome, the READ, the arms to go toward).
        unmake: those of unmade(), which know what the record is for:
        fewer passes each, and a time of their own.

        Each of them has its first pass (the one toward the arms)
        before any has all its passes: a run may give dozens of them,
        in a large program all the passes of one take what there is for
        a turn, and one that gives something often does so at once.
        What there was no time for is kept, for the next turn and for
        the next round (kept.py)."""
        import unroll as U
        g, st = self.g, self.ustats
        if not puts:
            return
        if self.graph is None:
            self.graph = U.Graph(self.p, g.ends)
        log = g.log if os.environ.get("FOLLOW_TRACE") else None
        worth = self.wanted()
        for key, put, chain in () if unmake else puts:
            row = w.key(), key, put, chain
            if time.time() > until - 1 or st["t_pass"] + st["t_run"] \
                    > U_SHARE * self.own_time() + 1:
                break
            if key in g.covered or row in self.udone or row in self.ufirst \
                    or key[0] not in self.graph.test:
                continue
            self.ufirst.add(row)
            t0 = time.time()
            w2 = U.unroll(self, w, f, real, key, log, until, put, [chain],
                          only=PUT_ONLY, passes=1, again=False)
            if w2 is not None:
                self.tell(key, "put_ran")
            if self.ran_past(w, key, put, w2, log):
                self.tell(key, "put_took")
            st["firsts"] += 1
            st["t_first"] += time.time() - t0
        for i, (key, put, chain) in enumerate(puts):
            # (of the time that runs followed past their records have;
            # more of it for what a part of the program waits behind)
            share = UNMADE_SHARE * (
                2 if worth.get(key, 0) > WEIGHTY else 1)
            if time.time() > until - 1 or (
                    st["t_unmade"] > share * self.own_time() + 1
                    if unmake else st["t_pass"] + st["t_run"]
                    > U_SHARE * self.own_time() + 1):
                # (the run is not followed again: later, then)
                self.owed.append((w, f, real, puts[i:], unmake))
                del self.owed[:-OWED]
                break
            if key in g.covered or (w.key(), key, put, chain) in self.udone \
                    or key[0] not in self.graph.test:
                continue
            self.udone.add((w.key(), key, put, chain))
            if unmake and len(chain) > 1:
                # (what comes of it is gone on from, for whichever
                # outcome: once for all that want the same)
                if (w.key(), None, put, chain) in self.udone:
                    continue
                self.udone.add((w.key(), None, put, chain))
            self.tell(key, "put")
            st["gates"] += 1
            st["puts"] += 1
            had = st["t_pass"] + st["t_run"]
            if unmake:
                for k in (key, chain):
                    self.unput[k] = self.unput.get(k, 0) + 1
            w2 = U.unroll(self, w, f, real, key, log, until, put, [chain],
                          only=PUT_ONLY,
                          passes=UNMADE_PASSES if unmake else None,
                          step=unmake)
            if w2 is not None:
                self.tell(key, "put_ran")
            if self.ran_past(w, key, put, w2, log):
                self.tell(key, "put_took")
            if unmake:
                # (not of the time the others have)
                took = st["t_pass"] + st["t_run"] - had
                st["t_unmade"] += took
                st["t_pass"] -= took

    def ask(self, w, f, m, answers, until=None):
        """The answers for the run of w (f: as it was given) are run:
        those that show something new are witnesses.  Gives the
        (decision, way) that a run of them took."""
        g, p = self.g, self.p
        kids, taken = [], set()
        for (k, goal, n, want, ti), (r, new, loose) in answers:
            self.tell((n, want), "asked")
            if r != "sat":
                HIST[n, want] = HIST.get((n, want), 0) + 1
                self.tell((n, want), "none")
                continue
            self.stats["answers"] += 1
            w2 = child_of(p, m, f, new)
            key = w2.key()
            if key not in self.done:
                self.done.add(key)
                w2.goal = n, want
                kids.append((w2, n, want, loose))
            else:
                self.tell((n, want), "same")
        # (a run may have thousands of answers, and a run that shows
        # something new takes its time to be kept: so many at a time,
        # as long as there is time)
        digests, more = [], 0
        for i in range(0, len(kids), BATCH):
            if until is not None and time.time() > until:
                for k in kids[i:]:
                    self.done.discard(k[0].key())
                break
            t0 = time.time()
            digests += self.kid_runs([k[0] for k in kids[i:i + BATCH]])
            self.stats["t_run"] += time.time() - t0
            more = self.answered(w, f, kids[i:len(digests)],
                                 digests[i:], taken, more)
        self.stats["runs"] += len(digests)
        return taken

    def answered(self, w, f, kids, digests, taken, more):
        """(ask(): what the runs of these answers showed)"""
        g = self.g
        for (w2, n, want, loose), dg in zip(kids, digests):
            if not dg.get("end") and len(self.unended) < UNENDED:
                self.unended.append((w2, n, want, w.id))
            trail = [tuple(x) for x in dg.get("trail", ())]
            taken |= set(trail)
            self.tell((n, want), "ran")
            self.tell((n, want), "turned" if (n, want) in trail else
                      "before" if (n, not want) in trail else "other")
            if not loose and (n, want) not in trail:
                self.parted((n, want), w.trail or (), trail)
            kept = None
            if dg.get("end") and g.shows_new(dg):
                kept = g.consider(
                    w2, dg, f"decision {n} (line {self.line.get(n)}) "
                    f"made to go {'true' if want else 'false'} in the "
                    f"run of w{w.id or 0:04d}", how="follow")
            if kept is not None:
                self.stats["kept"] += 1
                w2.depth = 0
            elif dg.get("end") and (n, not want) in trail \
                    and (n, want) not in trail and g.is_goal(n) \
                    and w.depth < DEPTH and more < PURSUE \
                    and len(dg["externals"]) <= GROWN * len(f.results) + 16 \
                    and hash(tuple(trail)) not in self.paths:
                # It came to the decision and went as before, on another
                # path: what the decision waits for may be several steps
                # away (one more record each time), and no step need
                # show anything new.  Gone on from, so many times.
                self.paths.add(hash(tuple(trail)))
                self.stats["pursued"] += 1
                more += 1
                w2.trail, w2.depth = trail, w.depth + 1
            else:
                if (n, want) not in trail:
                    HIST[n, want] = HIST.get((n, want), 0) + 1
                continue
            w2.flipset = self.flipped(w2)
            self.new.append(w2)
        return more

    def written(self, w, f, m, real, open_, until, ways=()):
        """The outcomes this run came to and had nothing to ask for:
        what the decision tests read no input on the run, the program
        had set it.  It is set under other decisions (Static.set_under:
        a flag moved to, a code moved in before a routine is performed,
        a count added to), and which way those went said what it was.
        The ones that depend on an input and are before the outcome's
        decision on this run are asked to go the other way, the nearest
        first, with the path up to them kept: whether or not both their
        ways were gone by some run.

        A run of such an answer that takes the outcome is a witness.
        One that comes to the decision and goes as before is gone on
        from, as the runs of other answers are: what is tested may be
        a step nearer (a count), or depend on an input now."""
        g, p, sx = self.g, self.p, self.static
        if sx is None:
            return
        # (one that was asked for on this run and that no answer took
        # is as one that reads no input: the input is what a merged IF
        # chose by, which says as well that the loop is over, say, and
        # what is tested was written the time before)
        can = {(x[2], x[3]) for x in m.goals} - self.vain
        # (place in the trail -> what makes that decision go the other way)
        turn = {x[4]: x for x in m.goals if x[4] is not None}
        at, by, where = {}, {}, {}
        for i, x in enumerate(real):
            at.setdefault(x, i)
            where.setdefault(x[0], []).append(i)
        for x in m.goals:
            if x[4] is not None:
                by.setdefault(x[2], []).append(x)
        # (those asked for, and the ways such outcomes wait behind)
        dull = [(n, not v) for n, v in at
                if (n, not v) in open_ and (n, not v) not in at
                and (n, not v) not in can
                and (g.is_goal(n) or (n, not v) in ways)]
        # (a run that was made as a step toward an outcome is asked for
        # that one, however often that was in vain; the others were
        # asked for on the run it was made from)
        toward_ = getattr(w, "toward", None)
        if toward_ in dull:
            dull = [toward_]
        # (first what was asked for least, and what many wait behind so
        # many more times: unrolls() has them so too)
        worth = self.wanted()
        dull.sort(key=lambda k: (not g.is_goal(k[0]),
                                 self.told.get(k, {}).get("set", 0)
                                 - int(worth.get(k, 1)).bit_length(), k))
        ak, kids, done = Asker(m, self.z3, 0.5), [], set()
        tried, nearest, fresh = [], {}, set()
        for key in dull:
            if time.time() > until or len(ak.times) >= WRITTEN:
                break
            # (one that it gave nothing for on run after run: on fewer
            # and fewer of them, as the outcomes without an answer)
            n = self.unset.get(key, 0)
            c = self.passed["set", key] = self.passed.get(("set", key), 0) + 1
            if n >= STALE and c % (1 << min(n // STALE, 6)) \
                    and key != toward_:
                continue
            self.passed["set", key] = 0
            tried.append(key)
            t = at[key[0], not key[1]]
            # (what such a decision tests may have been set in its turn:
            # where nothing can be asked of it on this run either, the
            # ones before it)
            # (each arm with the arms to go toward from it, in the order
            # they are to be had, the one that writes what the outcome's
            # decision tests last; and the decision what it writes is
            # for: the outcome's, or the one before it on this run)
            via = {}
            for arm in sx.set_arms(key[0]):
                via.setdefault(arm, ((arm,), key[0]))
            for arm in list(via):
                d = arm[0]
                if d not in by and ((d, True) in at or (d, False) in at):
                    for arm2 in sx.set_arms(d):
                        via.setdefault(arm2, ((arm2, *via[arm][0]), d))
            under = {arm[0] for arm in via}
            # (and one that the run did not come to at all: the way to
            # it, at the nearest decision around it that the run did
            # come to and went the other way at)
            toward = {}
            for arm in via:
                d = arm[0]
                if (d, True) in at or (d, False) in at:
                    continue
                a = self.nearest_to(d, at, nearest)
                if a is not None:
                    toward.setdefault(a, via[arm])
            made = [turn[j] for j in m.came_from(
                m.tests_at(t, self.tested, key[0]), t, self.tested, MADE_IT)
                    if j in turn]
            if PUT_IN and UNMADE:
                self.to_unmake += self.unmade(m, f, key, real, t, by, at,
                                              nearest)
            if PUT_IN:
                # (a record put in: toward an arm the run had no record
                # for, and beside the record with which it went the
                # other way at an arm's decision)
                ways = dict(toward)
                if PUT_IN > 1:
                    for arm in via:
                        if arm[0] in by:
                            ways.setdefault(arm, via[arm])
                self.to_put += self.put_at(m, f, key, ways, by, where)
            cands = sorted(
                [x for d in under for x in by.get(d, ()) if x[4] < t]
                + [x for a, way in toward for x in by.get(a, ())
                   if x[3] == way and x[4] < t],
                key=lambda x: -x[4])
            # (those asked least often for this outcome so far, on
            # whatever run, first: runs that are alike have the same ones.
            # One that was asked again and again: on fewer and fewer)
            rows, near = [], set()
            for i, x in enumerate(made + cands):
                if i >= len(made):
                    if (x[2], x[3]) in near:
                        continue
                    near.add((x[2], x[3]))
                # (a question that was not settled in its time takes the
                # most of it, for whichever outcome it is asked)
                rows.append((self.sought.get((key, x[2], x[3]), 0) + STALE
                             * self.sought.get((None, x[2], x[3]), 0), i, x))
            rows.sort(key=lambda r: r[:2])
            if rows and not rows[0][0]:
                fresh.add(key)
            for n, _, x in rows[:WRITERS + MADE_IT]:
                if len(ak.times) >= WRITTEN:
                    break
                if n >= STALE and self.stats["followed"] % (
                        1 << min(n // STALE, 6)):
                    continue
                who = key, x[2], x[3]
                self.sought[who] = self.sought.get(who, 0) + 1
                self.tell(key, "set")
                if (x[0], x[2], x[3]) in done:
                    continue        # (asked for another outcome)
                done.add((x[0], x[2], x[3]))
                r, new, _ = ak.exact(x[0], x[1])
                if r == "unknown":
                    who = None, x[2], x[3]
                    self.sought[who] = self.sought.get(who, 0) + 1
                if r != "sat" or not new:
                    continue
                w2 = child_of(p, m, f, new)
                if w2.key() not in self.done:
                    self.done.add(w2.key())
                    w2.goal = key
                    kids.append((w2, key, x))
        self.stats["asked"] += len(ak.times)
        self.stats["t_ask"] += sum(ak.times)
        more, gave = 0, set()
        for i in range(0, len(kids), BATCH):
            if time.time() > until:
                for k in kids[i:]:
                    self.done.discard(k[0].key())
                break
            t0 = time.time()
            part = kids[i:i + BATCH]
            digests = self.kid_runs([k[0] for k in part])
            self.stats["t_run"] += time.time() - t0
            self.stats["runs"] += len(part)
            for (w2, key, x), dg in zip(part, digests):
                if not dg.get("end"):
                    if len(self.unended) < UNENDED:
                        self.unended.append((w2, x[2], x[3], w.id))
                    continue
                trail = [tuple(y) for y in dg.get("trail", ())]
                self.tell(key, "set_ran")
                if key in trail:
                    self.tell(key, "set_took")
                if g.shows_new(dg):
                    if g.consider(
                            w2, dg, f"decision {x[2]} (line "
                            f"{self.line.get(x[2])}) made to go "
                            f"{'true' if x[3] else 'false'} in the run of "
                            f"w{w.id or 0:04d}: under it what decision "
                            f"{key[0]} (line {self.line.get(key[0])}) tests "
                            f"is set", how="follow") is None:
                        continue
                    self.stats["kept"] += 1
                    w2.depth = 0
                    gave.add(key)
                elif (key[0], not key[1]) in trail and w.depth < DEPTH \
                        and more < PURSUE and (x[2], x[3]) in trail \
                        and len(dg["externals"]) <= GROWN * len(f.results) \
                        + 16 and hash(tuple(trail)) not in self.paths:
                    self.paths.add(hash(tuple(trail)))
                    self.stats["pursued"] += 1
                    more += 1
                    w2.trail, w2.depth, w2.toward = trail, w.depth + 1, key
                    gave.add(key)   # (a step: it is gone on from)
                else:
                    continue
                w2.flipset = self.flipped(w2)
                self.new.append(w2)
        for key in tried:
            if key not in gave and key not in fresh:
                self.unset[key] = self.unset.get(key, 0) + 1

    def asks(self, w, f, m, ak, goals, stop, until):
        """These decisions of the run of w are asked to go the other
        way, until `stop`: each by itself first; with the path kept
        where the run of that answer did not take the outcome."""
        quick = []
        for x in goals:
            if time.time() > stop:
                break
            quick.append((x, ak.quick(x[1]) + (False,)))
        taken = self.ask(w, f, m, quick, until)
        exact, got_ = [], set()
        for x in goals:
            key = (x[2], x[3])
            if key in taken or key in got_ or time.time() > stop:
                continue
            ans = ak.exact(x[0], x[1])
            if ans[0] == "sat":
                got_.add(key)
            exact.append((x, ans))
        taken |= self.ask(w, f, m, exact, until)
        self.vain |= {(x[2], x[3]) for x, _ in exact} - taken

    def weighty(self, real, could, worth, most):
        """The outcomes a run came to and has nothing to be asked for
        (could: those it has), that are worth more than `most`: those
        worth most, a few"""
        seen = set(real)
        out = [k for k, n in worth.items()
               if n > max(most, WEIGHTY) and (k[0], not k[1]) in seen
               and k not in seen and k not in could]
        out.sort(key=lambda k: (-worth[k], k))
        return out[:WEIGHTIEST]

    def led_through(self, open_):
        """The ways no run has gone that outcomes asked for wait behind
        (above_open()), and how many wait behind each."""
        g = self.g
        if self.static is None:
            return {}
        if self.ways_at != len(g.covered):
            come, ways = {d for d, _ in g.covered}, {}
            for d, _ in open_:
                if d not in come and g.is_goal(d):
                    a = self.above_open(d, come)
                    if a is not None:
                        ways[a] = ways.get(a, 0) + 1
            self.ways = ways
            self.ways_at = len(g.covered)
        return self.ways

    def first_of(self, x, until):
        """The way that has to be gone before the open outcome x can be,
        where routes.py finds one (else None): a routine is told by its
        caller what to do, and the only caller that tells it that is
        under a way no run has gone.  What was found holds until that
        way is gone, or was asked for in vain some more times."""
        g = self.g
        got = self.first.get(x)
        if got is not None:
            cost, a, was = got
            if a is None or a not in g.covered and was == \
                    HIST.get(a, 0) // STALE:
                return a
        if time.time() > until:
            return None
        self.routes_of()
        t0 = time.time()
        # (the way itself is no part of the route to its decision)
        r = self.routes.first_for(x, g.covered, {
            k: v // STALE for k, v in HIST.items() if v >= STALE})
        self.t_routes += time.time() - t0
        cost, a = (-1, None) if r is None else r
        self.first[x] = cost, a, HIST.get(a, 0) // STALE
        return a

    def wanted(self):
        """What is asked for: {open outcome: what it is worth}.  An
        outcome that counts is worth one; so is each that waits behind
        a way no run has gone, to that way, whether or not the way
        counts itself; and what a way is worth is what the first way on
        the route to it is worth too (first_of()).  And where an outcome
        tests something the program sets (a flag that ends a loop), the
        ways no run has gone under which it is set so have a part of its
        worth each: such a way opens nothing itself, and all of it waits
        for one of them."""
        g, open_ = self.g, self.open()
        out = {x: 1 for x in open_ if g.is_goal(x[0])}
        if not out:
            return out
        if not self.gains or self.gains[-1][1] != len(out):
            self.gains.append((time.time() - g.t0, len(out)))
        for a, n in self.led_through(open_).items():
            if a in open_:
                out[a] = out.get(a, 0) + n
        come = {d for d, _ in g.covered}
        # (a small part of the time: what is not worked out now is later)
        now = time.time()
        until = now + min(2.0, ROUTES * (now - g.t0 + 20) - self.t_routes)
        seen = set()
        todo = [(-n, a) for a, n in out.items() if a[0] in come]
        heapq.heapify(todo)
        while todo:
            n, x = heapq.heappop(todo)
            a = self.first_of(x, until)
            if a is None or a == x or (x, a) in seen or a not in open_ \
                    or a[0] not in come or len(seen) > 20000:
                continue
            seen.add((x, a))
            out[a] = out.get(a, 0) - n
            heapq.heappush(todo, (n, a))
        self.led = len({x for x, _ in seen}), len({a for _, a in seen})
        sx = self.static
        if sx is None:
            return out
        todo = [(-n, x) for x, n in out.items() if n > WEIGHTY]
        heapq.heapify(todo)
        while todo and len(seen) <= 20000:
            n, x = heapq.heappop(todo)
            ways = [a for a in sx.set_arms(x[0]) if a in open_ and a != x
                    and a[0] in come and sx.fits(x[0], x[1], a) is not False]
            part = -n // max(len(ways), 1)
            for a in ways:
                if part > WEIGHTY and (x, a) not in seen:
                    seen.add((x, a))
                    out[a] = out.get(a, 0) + part
                    heapq.heappush(todo, (-part, a))
        return out

    def retried(self, until):
        """(turns(): the runs that did not end, once more.  Is there a
        run to follow now?)"""
        g = self.g
        rows, self.unended = self.unended, []
        was = g.deadline
        g.deadline = until
        try:
            for k, (w2, n, want, wid) in enumerate(rows):
                if time.time() > until - 1:
                    self.unended += rows[k:]
                    break
                t0 = time.time()
                dg = self.again_for([w2])[0]
                self.stats["t_run"] += time.time() - t0
                self.stats["runs"] += 1
                if dg.get("end") and g.shows_new(dg) and g.consider(
                        w2, dg, f"decision {n} (line {self.line.get(n)}) "
                        f"made to go {'true' if want else 'false'} in the "
                        f"run of w{wid or 0:04d}", how="follow") is not None:
                    self.stats["kept"] += 1
                    w2.depth = 0
                    w2.flipset = self.flipped(w2)
                    self.new.append(w2)
        finally:
            g.deadline = was
        if not self.new:
            return False
        self.queue.extend(self.new)
        self.new = []
        self.queued = len(g.witnesses)
        return True

    def longer(self, w, f, m):
        """The runs of w with a record where a READ gave none (the file
        at its end, or another status): no decision need test that, so
        no decision's answer gives it, and what a program does with a
        record it does only when there is one.  The first such READ of
        each statement, and the last."""
        g, p = self.g, self.p
        at = {}
        for i, (r, fid, j) in enumerate(m.what):
            if fid == "status" and j == 0 and m.conc[i] != 48 \
                    and r < len(f.results) \
                    and " READ" in f.results[r].get("_cmd", ""):
                at.setdefault(f.results[r]["_cmd"], []).append(i)
        kids = []
        for cmd, where in at.items():
            for i in {where[0], where[-1]}:
                rec = m.absent.get(i)
                w2 = child_of(p, m, f, {i: 48, i + 1: 48, **(
                    {rec: m.conc[rec]} if rec is not None else {})})
                key = w2.key()
                if key not in self.done:
                    self.done.add(key)
                    kids.append(w2)
        t0 = time.time()
        digests = self.kid_runs(kids)
        self.stats["t_run"] += time.time() - t0
        self.stats["runs"] += len(kids)
        for w2, dg in zip(kids, digests):
            if not dg.get("end"):
                continue
            if g.shows_new(dg) and g.consider(
                    w2, dg, f"a record where a READ gave none in the run of "
                    f"w{w.id or 0:04d}", how="follow") is not None:
                self.stats["kept"] += 1
                w2.depth = 0
            elif w.depth < DEPTH and len(
                    dg["externals"]) <= GROWN * len(f.results) + 16:
                # (the same decisions, now on what the record holds)
                self.stats["pursued"] += 1
                w2.trail = [tuple(x) for x in dg.get("trail", ())]
                w2.depth = w.depth + 1
            else:
                continue
            w2.flipset = self.flipped(w2)
            self.new.append(w2)

    def flipped(self, w):
        return {(n, not v) for n, v in w.trail}

    def rounds(self, by, w):
        """In how many of the rounds before this one the search `by` went
        on from the run of w: what it is worth is halved for each (a
        round that begins with what the one before left would go on
        from the same runs in the same order, and find as much)."""
        was = self.before.get(by)
        return min(was.get(kept.run_id(w), 0), 30) if was else 0

    def last_wrote(self, w, ds):
        """decision -> the arms under which something it tests was last
        written when the run of w came to it (None: under none), for
        the decisions ds: by its trail, nothing is followed.  Runs that
        are alike in this are alike in what the decision tests: a thing
        the program fills there, or one it was given."""
        had = w.__dict__.setdefault("last_wrote", {})
        if all(d in had for d in ds):
            return had
        if self.static is None:
            had.update((d, {None}) for d in ds if d not in had)
            return had
        # (all that are open: the way is gone along once)
        need = {d["id"] for d in self.g.table.decisions if not (
            (d["id"], True) in self.g.covered
            and (d["id"], False) in self.g.covered)}.union(ds) - set(had)
        of = {}
        for d in need:
            had[d] = set()
            for a in self.static.set_arms(d):
                of.setdefault(tuple(a), []).append(d)
        last = {}
        for x in w.trail:
            if x[0] in need:
                had[x[0]].add(last.get(x[0]))
            for d in of.get(x, ()):
                last[d] = x
        return had

    def went_on(self, by, w, keys, none=()):
        """The search `by` went on from the run of w, where these open
        outcomes could be taken; about `none` of them it could ask
        nothing: they read no input there."""
        mute, at = self.mute.setdefault(by, {}), \
            self.mute_at.setdefault(by, {})
        arms = self.last_wrote(w, {k[0] for k in keys})
        for k in none:
            mute[k] = mute.get(k, 0) + 1
        for k in keys:
            for a in arms.get(k[0]) or (None,):
                at[k, a] = at.get((k, a), 0) + (k in none)

    def worth_on(self, by, w, worth, keys):
        """What the open outcomes `keys` that the run of w comes to are
        worth together (worth: of each).  An outcome is worth the less
        the more often it had no answer (a way that hundreds wait behind
        is asked on more runs than one outcome is before others are),
        and the more runs were gone on from on which it read no input.
        But that is told of runs that are alike (last_wrote()): on one
        where something else wrote last what it tests it is worth what
        it is, or the hundreds that are alike are taken before the one
        that is not."""
        at, total = self.mute_at.get(by) or {}, 0.0
        keys = [k for k in keys if worth.get(k)]
        arms = self.last_wrote(w, {k[0] for k in keys})
        for k in keys:
            was = [at.get((k, a)) for a in arms.get(k[0]) or (None,)]
            total += worth[k] if None in was else \
                (worth[k] >> min(HIST.get(k, 0) // STALE, 30)) \
                / (1 + min(was))
        return total

    def pick(self, queue, open_):
        """The run to follow next.  Of the witnesses: the one with most
        decisions on it that have a way no run went, those asked for
        first, those that had no answer on other runs last (a decision
        that cannot be turned on one run may well be on another: none
        is left out); of two alike, the shorter.  The runs gone on from
        that showed nothing new have a share of the time and no more
        (SHARE): the last made first, since each is a step further, but
        a chain of them does not hold up the witnesses, and least of all
        one that comes to what most of the program waits behind."""
        g = self.g
        stale = {k for k, n in HIST.items() if n >= STALE}
        goal = {x for x in open_ if g.is_goal(x[0])}
        worth = self.wanted()
        fresh, best, top = open_ - stale, None, (0, 0, 0, 0)
        for w in queue:
            if w.depth:
                continue
            fl = w.flipset
            if not hasattr(w, "rounds"):
                w.rounds = self.rounds("follow", w)
            score = (self.worth_on("follow", w, worth, fl) / (1 << w.rounds),
                     self.writes_new(w, fl & goal) if PICK_WRITTEN else 0,
                     len(fl & fresh), len(fl & open_))
            if score > (0, 0, 0, 0) and (score > top or score == top and len(
                    w.trail) <= len(best.trail)):
                best, top = w, score
        on = next((w for w in reversed(queue)
                   if w.depth and w.flipset & open_), None)
        if on is None or best is None:
            return best or on

        def most(w):
            return max((worth.get(x, 0) for x in w.flipset & fresh
                        if x in goal), default=0)
        # (not before a witness that comes to the outcome so many wait
        # behind, where the run gone on from comes to none like it)
        if self.stats["t_on"] < SHARE * self.own_time() \
                and most(best) <= max(most(on), WEIGHTY):
            return on
        return best

    def writes_new(self, w, keys):
        """(pick(), a measurement: FOLLOW_PICK_WRITTEN)  How many of
        these open outcomes test something that is written under a way
        the run of w went and no run followed so far did: on such a
        run what the outcome's decision tests may read input, where on
        the runs followed it did not."""
        if self.static is None:
            return 0
        arms = getattr(w, "arms", None)
        if arms is None:
            arms = w.arms = frozenset(w.trail)
        novel = arms - self.gone
        if not novel:
            return 0
        n = 0
        for d, _ in keys:
            sa = self.set_of.get(d)
            if sa is None:
                sa = self.set_of[d] = frozenset(self.static.set_arms(d))
            n += not sa.isdisjoint(novel)
        return n

    def run(self, seconds, source=None):
        if self.begin(seconds, source):
            self.turns(self.g.t0 + seconds)
            self.end()

    slow = 1                    # times the time a run is led to its end in

    def begin(self, seconds, source=None, direct=None):
        """The storage the program starts with, the witnesses to go on
        from (those of `source`, and the run with nothing set when
        there is none).  direct: the search of direct.py that makes the
        runs, when there is one at work already.  Is there a run to go
        on from?"""
        import json
        from direct import Direct
        from witgen import Witness
        g, p, log = self.g, self.p, self.g.log
        self.z3 = the_solver()
        self.seconds = max(float(seconds), 1.0)
        g.deadline = g.t0 + seconds
        self.start = start_storage(g, p)
        if self.start is None:
            log("follow: the program does not start")
            return False
        # (runs are made as direct.py makes them: one that does not end
        # is given what ends the loop it is in)
        dr = direct or Direct(g)
        dr.seconds = self.seconds
        self.plays = dr.plays
        self.direct = dr
        dr.wanted = self.wanted     # (the same worth for both: weigh())
        self.again_for = dr.again_for
        self.static = dr.static
        if source:
            rows = [json.loads(x) for x in open(source)]
            rows.sort(key=lambda r: -len(r.get("outcomes", ())))
            wits = [Witness(r.get("entry"), r.get("results"),
                            r.get("origin", ""), r.get("rules"))
                    for r in rows]
            for i in range(0, len(wits), 64):
                part = wits[i:i + 64]
                for w, dg in zip(part, self.plays(part)):
                    if dg.get("end"):
                        g.consider(w, dg, w.origin or "given", how="follow")
            log(f"follow: {len(rows)} witnesses given, {len(g.witnesses)} "
                f"kept: {len(g.covered)} outcomes")
        if not g.witnesses and not dr.strays:
            zero = Witness(origin="nothing set")
            dg = self.plays([zero])[0]
            if dg.get("end"):
                g.consider(zero, dg, "nothing set", how="follow")
        self.queue, self.new = [], []
        self.took, self.turn_at = 0.0, None     # own_time()
        if not g.witnesses and dr.strays:
            # (a loop that waits for an input to say that there is no
            # more: the first run is one that is told so)
            # (as long as there is no run that ends there is nothing
            # else to do with the time: each try has four times that of
            # the one before)
            while True:
                strays = dict(dr.strays)
                self.led_out(g.t0 + seconds, True)
                if g.witnesses or self.slow > 1000 \
                        or time.time() > g.t0 + seconds - 1:
                    break
                dr.strays.update(strays)
                dr.led.difference_update(strays)
                self.slow *= 4
            self.new, self.slow = [], 1
            # (what the first took is not taken from the others)
            self.ustats["t_led"] = 0.0
        if not g.witnesses:
            log("follow: the run with nothing set does not end, and no "
                "other is known")
            return False
        self.queued = 0             # witnesses of g that are in the queue
        return True

    def own_time(self):
        """The time this search had so far.  (Not the time since it
        began: where it takes turns with others, a share of that is all
        that it has itself.)"""
        return self.took + (0.0 if self.turn_at is None
                            else time.time() - self.turn_at)

    def turns(self, until):
        """The search, until then or until no run is left to follow.
        (It may be called again: the witnesses another search found
        since are followed as its own.)"""
        self.turn_at, was = time.time(), self.g.deadline
        try:
            self.turns_(until)
        finally:
            self.took, self.turn_at = self.own_time(), None
            self.g.deadline = was

    def leads(self, until):
        """led_out() as a search with turns of its own: what it finds is
        what it is paid for (units.py), and the runs followed here do not
        wait for it"""
        self.take_in()
        self.led_out(until, True)
        self.queue.extend(self.new)
        self.new, self.queued = [], len(self.g.witnesses)

    def take_in(self):
        """The witnesses that other searches found are to be followed"""
        for w in self.g.witnesses[self.queued:]:
            if not hasattr(w, "flipset"):
                w.flipset, w.depth = self.flipped(w), 0
                self.queue.append(w)
        self.queued = len(self.g.witnesses)

    def turns_(self, end):
        g, p, log, z3 = self.g, self.p, self.g.log, self.z3
        queue = self.queue
        self.take_in()
        share, was = max(self.seconds / 20, 5.0), g.deadline
        while time.time() < end:
            until, g.deadline = end, was
            open_ = self.open()
            if not any(g.is_goal(d) for d, _ in open_):
                break
            if not self.led_apart and self.led_out(until):
                self.queue.extend(self.new)
                self.new = []
                self.queued = len(g.witnesses)
                continue
            if self.owed:
                self.pay(until)
                if self.new:
                    self.queue.extend(self.new)
                    self.new = []
                    self.queued = len(g.witnesses)
                    continue
            w = self.pick(queue, open_)
            if w is None:
                # Nothing is left to follow.  A run of an answer that
                # did not end was let go of for its time (a loop that
                # waits for an input to say there is no more, ended by
                # what direct.py gives it): with the time that is left
                # it is made once more.
                if self.unended and self.retried(until):
                    continue
                # (half of the time that is left: the other half is for
                # what comes after this)
                now = time.time()
                if (self.direct.strays or self.direct.unseen) \
                        and self.led_out(now + (until - now) / 2, True):
                    self.queue.extend(self.new)
                    self.new = []
                    self.queued = len(g.witnesses)
                    continue
                # Then the runs are followed past their records, for
                # every outcome that is open, until one gives a run to
                # go on from.
                if U_EACH and g.witnesses and self.unrolls(
                        None, None, None, until):
                    self.queue.extend(self.new)
                    self.new = []
                    self.queued = len(g.witnesses)
                    continue
                break
            queue.remove(w)
            # (a run that was left for an error may have asked for some)
            self.to_put, self.to_unmake, self.vain = [], [], set()
            if not w.depth:
                self.gone_on.setdefault("follow", set()).add(kept.run_id(w))
            t_run = time.time()
            got = self.followed(w)
            if got is None:
                self.stats["not_followed"] += 1
                continue
            m, f, real = got
            # (what is asked of a run needs the run followed, and that
            # may take a turn's time by itself: one of a hundred thousand
            # decisions.  There is as much time then to ask as following
            # it took; who shares out the turns counts what one has more)
            until = max(end, min(g.t0 + self.seconds,
                                 2 * time.time() - t_run))
            g.deadline = max(was, until)
            self.gone |= set(real)
            had = dict(self.stats)
            self.met(m, real, open_)
            self.longer(w, f, m)
            ak = Asker(m, z3)
            # (an outcome that had no answer on run after run is asked
            # on fewer and fewer of them)
            due, could = set(), {(x[2], x[3]) for x in m.goals}
            here = self.flipped(w) & open_
            self.went_on("follow", w, here, here - could)
            for key in could & open_:
                self.asked_on[key] = self.asked_on.get(key, 0) + 1
                n = HIST.get(key, 0)
                c = self.passed[key] = self.passed.get(key, 0) + 1
                if n < STALE or c % (1 << min(n // STALE, 6)) == 0:
                    due.add(key)
                    self.passed[key] = 0
            # What is asked for first, and the ways that are not asked
            # for themselves but that outcomes asked for wait behind
            # (code that was put around the program: the way to the
            # program's own leads through it).  Then what sets what
            # such an outcome tests; the other ways last, with a part
            # of the run's time: they are turned as any other, but
            # they are not what the search is for.
            ways = self.led_through(open_)
            goals = ak.goals(due, 3)
            rest = [x for x in goals
                    if not g.is_goal(x[2]) and (x[2], x[3]) not in ways]
            # (of those, first the ways that most wait behind: a run may
            # have hundreds to turn, and its time ends)
            worth = self.wanted()
            goals = sorted((x for x in goals if g.is_goal(x[2])
                            or (x[2], x[3]) in ways),
                           key=lambda x: (-worth.get((x[2], x[3]), 0),
                                          not g.is_goal(x[2])))
            stop = min(until, time.time() + max(share, until - end))
            # Before all that: the outcomes that more wait behind than
            # behind any the run can be asked for, where the run came to
            # them and the program had set what they test.  A run has
            # hundreds to turn, its time ends, and the one that opens a
            # part of the program would be the one there was no time for.
            # (some of the time is kept for the records put in for them)
            most = max((worth.get((x[2], x[3]), 0) for x in goals), default=0)
            first = self.weighty(real, could, worth, most)
            asked_by = until
            if first:
                self.written(w, f, m, real, set(first), min(
                    until, time.time() + share / 4), ways)
                if self.to_unmake or self.to_put:
                    asked_by -= max(0.0, until - time.time()) / 4
            self.asks(w, f, m, ak, goals, min(stop, asked_by), asked_by)
            self.written(w, f, m, real, self.open() - set(first), asked_by,
                         ways)
            if rest:
                self.asks(w, f, m, ak, rest,
                          min(asked_by, time.time() + share / 4), asked_by)
            self.stats["asked"] += len(ak.times)
            self.stats["t_ask"] += sum(ak.times)
            log(f"follow: {'w%04d' % w.id if w.id is not None else 'a run'}"
                f"{' (%d on from a witness)' % w.depth if w.depth else ''}: "
                f"{len(real)} decisions, {len(m.what)} input bytes; "
                f"{len(goals)} to turn, {len(ak.times)} questions, "
                f"{time.time() - t_run:.1f} s in all"
                + (", its time was up" if time.time() > stop else "") + "; "
                f"{self.stats['runs'] - had['runs']} runs made, "
                f"{self.stats['kept'] - had['kept']} kept, "
                f"{len(self.new)} to go on from; {len(g.covered)} outcomes")
            if w.depth:
                self.stats["t_on"] += time.time() - t_run
            if self.to_unmake:
                # (one for each outcome, then the next for each: the
                # time is for all of them.  First those that had least)
                nth, puts, worth = {}, [], self.wanted()
                for x in self.to_unmake:
                    nth[x[0]] = nth.get(x[0], -1) + 1
                    puts.append((nth[x[0]], x[0] != getattr(
                        w, "toward", None), self.unput.get(x[0], 0) - int(
                            worth.get(x[0], 1)).bit_length(), x))
                puts.sort(key=lambda x: x[:3])
                self.to_unmake = []
                self.put_in(w, f, real, [x[3] for x in puts], until,
                            unmake=True)
            puts, self.to_put = self.to_put, []
            if puts or U_EACH and not w.depth:
                del m, ak               # (their terms are gone after this)
                self.put_in(w, f, real, puts, until)
            if U_EACH and not w.depth:
                self.unrolls(w, f, real, until)
            self.queue.extend(self.new)
            self.new = []
            self.queued = len(g.witnesses)

    def end(self):
        g, log = self.g, self.g.log
        left = self.open()
        if os.environ.get("FOLLOW_TRACE"):
            on = {}
            for w in g.witnesses:
                for n, v in set(w.trail):
                    on[n] = on.get(n, 0) + 1
            for n, o in sorted(left):
                if g.is_goal(n):
                    log(f"trace: open {n} {o} line {self.line.get(n)}: on "
                        f"{on.get(n, 0)} runs, no answer {HIST.get((n, o), 0)}"
                        f" times")
        ls = self.lstats
        if ls["tried"]:
            log(f"follow: {ls['tried']} times a run was given the records it "
                f"asks for after the end of its input: {ls['records']} "
                f"records that do not exist, {ls['questions']} questions, "
                f"{self.stats.get('t_lit', 0.0):.1f} s; {ls['own']} of "
                f"{ls['of']} of its decisions come to, {ls['off']} not had "
                f"as it made them; its run taken {ls['taken']} times "
                f"({ls['end']} with input to its end), "
                f"{ls['tried'] - ls['taken'] - ls['no_end']} times it took "
                f"no more records than the run, {ls['no_end']} times it "
                f"did not end")
            log("follow: the model of such a run ended: " + "; ".join(
                f"{n} {why}" for why, n in sorted(
                    self.lwhy.items(), key=lambda x: -x[1])[:8]))
            if self.lnotes:
                hows = {}
                for (how, n), k in self.lnotes.items():
                    hows.setdefault(how, []).append((k, n))
                for how, at in sorted(hows.items(),
                                      key=lambda x: -sum(k for k, _ in x[1])):
                    log(f"follow: in such models {sum(k for k, _ in at)} "
                        f"times a decision {how}: " + ", ".join(
                            f"{n} (line {self.line.get(n)}) {k}"
                            for k, n in sorted(at, reverse=True)[:8])
                        + f"; {len(at)} decisions")
            if self.lgone:
                log("follow: decisions the run came to and its run with "
                    "those records did not: " + ", ".join(
                        f"{n} (line {self.line.get(n)}) {k} times"
                        for n, k in sorted(self.lgone.items(),
                                           key=lambda x: -x[1])[:10])
                    + f"; {len(self.lgone)} in all")
        u = self.ustats
        if u["passes"]:
            log(f"unroll: {u['gates']} times a run was followed past its "
                f"records toward an outcome, {u['passes']} passes, "
                f"{u['choices']} choices, {u['questions']} questions "
                f"({u['t_ask']:.1f} s), {u['answers']} answers, "
                f"{u['runs']} run ({u['t_run']:.1f} s), {u['took']} took "
                f"the outcome, {u['kept']} kept; {u['puts']} times with a "
                f"record put in before one the run had, {u['put_kept']} "
                f"kept; {u['t_pass']:.1f} s")
            log(f"unroll: {u['others']} of the passes were made again with "
                f"a choice left as it was: {u['t_other']:.1f} of "
                f"{u['t_all']:.1f} s")
            log(f"unroll: {u['firsts']} times only the first pass with a "
                f"record put in was made, before the others: "
                f"{u['t_first']:.1f} s")
            log(f"unroll: {u['led']} runs that did not end were led out of "
                f"the loop they stayed in: {u['led_runs']} run, "
                f"{u['led_kept']} kept; {u['t_led']:.1f} s; "
                f"{self.direct.stats.get('sighted', 0)} looked at that were "
                f"stopped, {len(self.direct.strays)} more not led out, "
                f"{len(self.direct.unseen)} not looked at")
            log("unroll: the passes ended: " + "; ".join(
                f"{n} {why}" for why, n in sorted(
                    self.uwhy.items(), key=lambda x: -x[1])[:10]))
        log(f"follow: {self.stats['followed']} runs followed "
            f"({self.stats['strayed']} not as the run went, "
            f"{self.stats['not_followed']} not followed), "
            f"{self.stats['asked']} decisions asked, {self.stats['answers']} "
            f"answers, {self.stats['runs']} of them run, "
            f"{self.stats['kept']} kept, {self.stats['pursued']} gone on "
            f"from with nothing new; following "
            f"{self.stats['t_follow']:.1f} s, asking "
            f"{self.stats['t_ask']:.1f} s, running "
            f"{self.stats['t_run']:.1f} s; {len(left)} outcomes open, "
            f"{sum(g.is_goal(d) for d, _ in left)} of those asked for"
            + (f"; {self.stats['lit']} runs were given more input where "
               f"theirs ended long before they did"
               if self.stats.get("lit") else ""))
        g.waits = self.waits()
        if self.static is not None and getattr(g, "out", None):
            import stalls
            try:
                stalls.write(self)
            except Exception as e:      # noqa: BLE001
                # (a report: what was found is worth more)
                log(f"follow: no stall report: {type(e).__name__}: {e}")
        for x in g.waits:
            log("follow: " + x.strip())
        log(f"follow: {self.stats['followed']} runs followed "
            f"({self.stats['strayed']} not as the run went, "
            f"{self.stats['not_followed']} not followed), "
            f"{self.stats['asked']} decisions asked, {self.stats['answers']} "
            f"answers, {self.stats['runs']} of them run, "
            f"{self.stats['kept']} kept, {self.stats['pursued']} gone on "
            f"from with nothing new; following "
            f"{self.stats['t_follow']:.1f} s, asking "
            f"{self.stats['t_ask']:.1f} s, running "
            f"{self.stats['t_run']:.1f} s; {len(left)} outcomes open, "
            f"{sum(g.is_goal(d) for d, _ in left)} of those asked for"
            + (f"; {self.stats['lit']} runs were given more input where "
               f"theirs ended long before they did"
               if self.stats.get("lit") else ""))


def run(g, count, source, seconds, log=print):
    """--follow: see the module"""
    import json
    from witgen import Witness
    z3 = the_solver()
    rows = [json.loads(x) for x in open(source)]

    def worth(row):
        return (sum(g.is_goal(d) for d, _ in row.get("outcomes", ())),
                len(row.get("outcomes", ())))
    rows.sort(key=worth, reverse=True)
    p = solve.Program(g.cwd, g.program, g.ends)
    start = start_storage(g, p)
    if start is None:
        log("follow: the program does not start")
        return 1
    COPY = {"var", "eq", "lt", "within", "and", "or", "not", "upper",
            "lower", "swap"}
    agree = asked = sat = ok = bad = took = lacked = 0
    t_all, until, done = 0.0, time.time() + seconds, 0
    for row in rows[:count]:
        if time.time() > until:
            break
        w = Witness(row.get("entry"), row.get("results"),
                    row.get("origin", ""))
        w.rules, w.id = row.get("rules") or [], row.get("id", 0)
        if w.entry:
            log(f"follow: w{w.id:04d}: started with items set: not followed")
            continue
        dg = g.plays([w])[0]
        real = [tuple(x) for x in dg.get("trail", ())]
        # what the run was given, as the run itself says it: where a rule
        # gave a record, the record it gave
        w.results, w.rules = as_given(dg), []
        results = [{**r.get("fields", {}),
                    "return_code": r.get("return_code", 0),
                    **{k: r[k] for k in ("status", "value", "hex") if k in r}}
                   for r in g.answers(w)]
        T.reset()
        t0 = time.time()
        m = Follow(p, {k: list(v) for k, v in start.items()}, results,
                   real=None if os.environ.get("FOLLOW_ALONE") else real)
        try:
            solve.deep(m.run)
            err = None
        except Departed:
            err = None
        except Exception as e:      # noqa: BLE001
            err = f"{type(e).__name__}: {e}"
        t_follow = time.time() - t0
        t_all += t_follow
        done += 1
        got = [(n, v) for n, c_, v in m.trail]
        k = next((i for i, (a, b) in enumerate(zip(got, real)) if a != b),
                 None if len(got) == len(real) else min(len(got), len(real)))
        agree += k is None
        kinds = {"copies of input bytes": 0, "converted or computed": 0,
                 "set under an earlier decision": 0, "no input": 0}
        for n_, c_, v_ in m.trail:
            if known(c_):
                kinds["no input"] += 1
                continue
            ops = {x.op for x in T.cone([c_])}
            kinds["set under an earlier decision" if "pick" in ops
                  else "copies of input bytes" if ops <= COPY
                  else "converted or computed"] += 1
        log(f"follow: w{w.id:04d}: {m.steps} statements, {len(real)} "
            f"decisions, the model made {len(got)}: "
            + ("all as the run" if k is None else
               f"first other at {k} (decision "
               f"{real[k][0] if k < len(real) else None}, line "
               f"{p.decisions[real[k][0]]['line'] if k < len(real) else None})")
            + f"; {len(m.what)} input bytes, {len(T._made)} terms, "
            f"{t_follow:.2f} s" + (f"; ERROR {err}" if err else ""))
        log(f"follow:    its decisions test: {kinds}")
        for why, n in sorted(m.unknown.items(), key=lambda x: -x[1])[:6]:
            log(f"follow:    not followed: {why} ({n})")
        t0 = time.time()
        # (a run may have its share of what is left, and a tenth of all)
        share = min((until - time.time()) / max(count - done + 1, 1) * 2,
                    seconds / 10)
        stats, times, sizes, out = flips(m, z3, seconds=2.0, log=log,
                                         until=time.time() + max(share, 5))
        asked += len(times)
        sat += stats["sat"]
        if times:
            ts = sorted(times)
            log(f"follow:    {len(times)} decisions asked in "
                f"{time.time() - t0:.2f} s: {stats}; one takes "
                f"{ts[len(ts) // 2] * 1000:.1f} ms (the longest "
                f"{ts[-1] * 1000:.0f}); conditions asked with: up to "
                f"{max(x for x, _ in sizes)}, input bytes: up to "
                f"{max(y for _, y in sizes)}")
        o = b_ = 0
        for ti, n, want, new, second in out[:40]:
            if time.time() > until:
                break
            w2 = child_of(p, m, w, new)
            try:
                t2 = [tuple(x) for x in g.plays([w2])[0].get("trail", ())]
            except Exception:       # noqa: BLE001
                continue
            if second or ti is None:
                good = (n, want) in t2
            else:
                good = t2[:ti] == real[:ti] and t2[ti:ti + 1] == [(n, want)]
            if (n, want) not in real:
                lacked += 1
                took += (n, want) in t2
            o += good
            b_ += not good
            if not good and b_ <= 3:
                d0 = next((i for i, (x, y) in enumerate(zip(t2, real))
                           if x != y), min(len(t2), len(real)))
                log(f"follow:    the answer for decision {n} (line "
                    f"{p.decisions[n]['line']}) to go "
                    f"{'true' if want else 'false'} at {ti} did not hold: "
                    f"the run with it is another from {d0} on"
                    + (f" (decision {real[d0][0]}, line "
                       f"{p.decisions[real[d0][0]]['line']})"
                       if d0 < len(real) else "")
                    + f"; {len(new)} input bytes changed")
        ok += o
        bad += b_
        log(f"follow:    {o + b_} answers run: {o} turned their decision "
            f"with those before it as they were, {b_} did not")
    log(f"follow: {done} runs followed in {t_all:.1f} s: {agree} with every "
        f"decision as the run made it; {asked} decisions asked, {sat} with "
        f"an answer; of {ok + bad} answers run, {ok} held; of {lacked} "
        f"outcomes a run did not have, {took} were taken by the answer's "
        f"run")
    return 0
