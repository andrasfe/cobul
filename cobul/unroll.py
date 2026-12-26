#!/usr/bin/env python3
"""A run followed past the end of what it was given.

follow.py follows one witness's run with every input byte known and
unknown at once.  A READ past the last record of the run is "at end"
there, and the records a gate needs after it do not exist: the search
gives one record per generation and has no way to say what the record
after that has to be.

Here the follower goes on (Unroll, a Follow).  A READ that gave the run
no record is given one that does not exist yet: its status and its
bytes are inputs, with a value beside them like any other, and the
record is in the record area if the status says there is one.  From the
first such READ on, a decision that depends on such inputs is not gone
through as the run went but as the way to the gate says (choose()):

  as the values say (what does not exist yet is like what was before
  it), but not into a way from which the gate's statement is not come
  to, and not once more round a loop that the gate is outside of.

Graph has the statement list as places and ways, a decision costing 1,
PERFORMs gone into or through, the PERFORMs under way gone back out of.
Where the way to go is not the one the values say, the solver is asked
for values of the inputs that do not exist yet with which it is, the
conditions of the path so far kept (repair(): one incremental solver
for the pass); the following goes on with those.  At the gate it is
asked for the gate's outcome: its answer is every record of the
sequence at once.  The run is then followed to its end, which it has to
come to, and the tape is run for real.

A pass that does not have the gate says what was wanted and not to be
had: the gate's outcome at the gate, or a way before it (out of a loop,
on to the gate) at a decision that does not depend on what does not
exist yet.  The ways right under which something is written that such
a decision tests (direct.py's Static.set_arms) are gone toward first in
further passes (unroll()), each as late as it can still be had before
what it is for.

Bounds: RECORDS records that do not exist in a pass (twice as many each
time those were too few, up to MOST), ASKED questions, PASS_SECONDS,
PASSES passes and GATE_SECONDS for one gate from one run.  A decision
that is gone through as the values say costs no question: of a cascade
of tests of the same bytes (an EVALUATE) only the one that is wanted is
asked for.
"""
from __future__ import annotations

import heapq
import itertools
import time

import terms as T
from terms import known
import follow as FL
import solve

INF = 10 ** 9
ROUND = 10 ** 6         # what once more round a loop costs where the ways
#                         are weighed by that first (Graph.cost: fwd=WEIGH)
WEIGH = 2
RECORDS = 24            # records that do not exist, a pass
ROW, PUTS = 2, 8        # (a pass in which more than one is put in, before what
#                         a READ of the run had; and how many at most)
MOST = 4096             # ... where those were too few: twice as many
#                         each time, up to this
ASKED = 600             # questions, a pass
ARRIVALS = 6            # times the gate is come to and not turned, a pass
VAIN = 8                # times a question that had no answer is asked again
#                         in a loop, with no record more
LAPS = 300              # times round a loop when no more records are given
AGAIN = 40              # times round a loop that is to be left and is not
FEW_TIMES = 10          # ... on the first passes of leave()
PASSES = 8              # passes for one gate from one run
GATE_SECONDS = 3.0      # ... and their time, at least
OTHERS = 4              # a pass that fails made again: one choice of its left
LETS = 2                # ... as it was each time, two of them at most
OTHERS_SHARE = 0.25     # ... the part of all passes' time those have, and
OTHERS_LEAST = 1.0      # ... what they have in any case, at least
WRITERS = 4             # ways that write what a decision tests, tried for it
DEEP = 5                # outcomes gone toward in a row, the gate with them
AGAINST = 2             # ways gone that stood against an outcome, turned
OUT = 8                 # ... and after the gate, on the way to the run's end
MADE = 4                # decisions that made what a decision tests what it
#                         is: so many are to go the other way
PASS_SECONDS = 4.0      # one pass, at least


class Graph:
    """The statement list as places and ways between them.  A decision
    costs 1 each way; a PERFORM of paragraphs is one place from which
    one gets inside (to the gate, if it is in there) or through (at the
    cost of the shortest way through)."""

    def __init__(self, p, ends=()):
        self.p = p
        self.succ = []              # place -> [(place, cost)]
        self.arm = {}               # (decision, way) -> place
        self.test = {}              # decision -> the place it is made at
        self.label = {}             # label -> place
        self.ret = {}               # label -> place of the return of its range
        self.call = {}              # place -> (from, thru, place after it)
        self.site = {}              # id of a PERFORM item -> place after it
        self.farm = {}              # id of a file statement -> (ok, at end)
        self.ftest = {}             # ... -> its place
        self.enders = {str(x).upper() for x in ends}
        self.backs = set()          # places gone through only to go round again
        self.fdec = set()           # the decisions that are file statements
        self.order = {}             # id of an item -> its number in the text
        self._labels(p.code)
        self.final = self.new()     # where the program has ended
        self.end = self.over()
        self.start = self.seq(p.code, self.end)
        self._ret, self._tgt, self._busy = {}, {}, set()
        self.held = 0               # places in the tables of cost()
        self.pred = None

    def new(self):
        self.succ.append([])
        return len(self.succ) - 1

    def over(self):
        """A place at which the program ends"""
        n = self.new()
        self.edge(n, self.final)
        return n

    def edge(self, a, b, cost=0):
        self.succ[a].append((b, cost))

    def _labels(self, x):
        """A place for every label; and every item's number in the
        order of the text"""
        if isinstance(x, list):
            for y in x:
                self._labels(y)
        elif isinstance(x, dict):
            self.order[id(x)] = len(self.order)
            if "label" in x:
                self.label.setdefault(x["label"], self.new())
                self.order["label", x["label"]] = self.order[id(x)]
            for k in ("cycle", "exit"):
                if x.get(k) is not None and "perform" in x:
                    self.label.setdefault(x[k], self.new())
            for v in x.values():
                if isinstance(v, (list, dict)):
                    self._labels(v)

    def back(self, to):
        """A place from which `to` is gone to, round a loop again"""
        n = self.new()
        self.backs.add(n)
        self.edge(n, to)
        return n

    def seq(self, items, nxt):
        for x in reversed(items or []):
            nxt = self.node(x, nxt)
        return nxt

    def decision(self, d, yes, no):
        """The place of a decision whose ways go on at `yes` and `no`"""
        e = self.new()
        for way, to in ((True, yes), (False, no)):
            a = self.new()
            self.edge(e, a, 1)
            self.edge(a, to)
            if d is not None and d >= 0:
                self.arm.setdefault((d, way), a)
        if d is not None and d >= 0:
            self.test.setdefault(d, e)
        return e

    def node(self, x, nxt):
        if not isinstance(x, dict):
            return nxt
        if "label" in x:
            n = self.label[x["label"]]
            self.edge(n, nxt)
            return n
        if "ret" in x:
            n = self.new()
            self.edge(n, nxt)           # (not this range's: gone through)
            self.ret[x["ret"]] = n
            return n
        if "body" in x and "stmt" in x:
            b = x["body"]
            if x.get("file"):
                ok = self.seq(x.get("into"), self.seq(x.get("not_on"), nxt))
                on = self.seq(x["on"], nxt) if "on" in x else nxt
                op = self.decision(x.get("id"), on, ok)
                if "on" not in x:
                    self.edge(op, nxt)
                self.farm[id(x)] = (self.succ[op][1][0], self.succ[op][0][0])
                self.ftest[id(x)] = op
                if x.get("id") is not None:
                    self.fdec.add(x["id"])
                return self.seq(b[:-1], op)
            if b and isinstance(b[-1], dict) \
                    and b[-1].get("do") == "cob_stop_run":
                return self.over()
            return self.seq(b, self.seq(x.get("not_on"), nxt))
        if "if" in x:
            return self.decision(x.get("id"), self.seq(x.get("then"), nxt),
                                 self.seq(x.get("else"), nxt))
        if "perform" in x:
            return self.perform(x, nxt)
        if "goto" in x:
            n = self.new()
            to = x["goto"] if isinstance(x["goto"], list) else [x["goto"]]
            for lab in to:
                if lab in self.label:
                    at = self.order.get(("label", lab))
                    here = self.order.get(id(x), 0)
                    self.edge(n, self.back(self.label[lab])
                              if at is not None and at <= here
                              else self.label[lab])
            if "on" in x:
                self.edge(n, nxt)       # (a number that is none of them)
            return n
        if "leave" in x:
            return self.over()
        if "search" in x:
            n = self.new()
            self.edge(n, self.seq(x.get("at_end"), nxt))
            todo = list(x.get("whens") or [])
            while todo:
                w = todo.pop()
                if isinstance(w, dict) and "if" in w:
                    self.edge(n, self.seq(w.get("then"), nxt), 1)
                    todo.extend(w.get("else") or [])
            self.edge(n, nxt)
            return n
        if "call" in x:
            name = x["call"].get("s") if isinstance(x["call"], dict) else None
            if name and str(name).strip().upper() in self.enders:
                return self.over()
            n = self.new()
            self.edge(n, self.seq(x.get("not_on"), nxt))
            return n
        if x.get("do") == "cob_stop_run":
            return self.over()
        n = self.new()
        self.edge(n, nxt)
        return n

    def perform(self, x, nxt):
        if x.get("exit") is not None:
            self.edge(self.label[x["exit"]], nxt)

        def body(after):
            if x.get("cycle") is not None:
                self.edge(self.label[x["cycle"]], after)
            if "from" in x:
                c, r = self.new(), self.new()
                self.edge(r, after)
                self.call[c] = (x["from"], x.get("thru", x["from"]), r)
                self.site[id(x)] = r
                return c
            return self.seq(x.get("body"), after)
        kind = x["perform"]
        if kind == "once":
            return body(nxt)
        if kind == "until":
            def loop(k, after):
                vs = x.get("varying") or []
                if k >= len(vs):
                    return body(after)
                v = vs[k]
                if "until" not in v:
                    return loop(k + 1, after)
                test = self.new()
                if x.get("after"):
                    inner = loop(k + 1, test)       # the body, then the test
                    self.edge(test, self.decision(
                        v.get("id"), after,
                        self.seq(v.get("step"), self.back(inner))))
                    return inner
                inner = loop(k + 1, self.seq(v.get("step"), self.back(test)))
                self.edge(test, self.decision(v.get("id"), after, inner))
                return test
            return loop(0, nxt)
        n = self.new()
        self.edge(n, body(self.back(n)))
        self.edge(n, nxt)
        return n

    # ........................................................ distances
    #
    # The cost of the shortest way from a place to a goal, in a range
    # that is under way (it ends at `thru`: the way does not go through
    # the return of that range, which is the way back to whoever
    # performed it).  One table for each (range, goal, forward only,
    # place to avoid): a place asked for is looked up; one that is not
    # there yet is gone on from, forward, to all the places that are
    # not there either, and the costs of all of those are worked out
    # at once, backward from the goal and from the places that were
    # known.  So each place is gone through once for a table, however
    # many are asked for: a cascade of a thousand tests costs a
    # thousand steps, not a thousand times a thousand.

    def to_ret(self, node, thru, fwd=False):
        """The cost of the shortest way from a place to the return of
        the range that ends at `thru`.  fwd: not round a loop again."""
        if thru is None or thru not in self.ret:
            return INF
        return self.cost(node, thru, None, fwd, None)

    def to_tgt(self, node, thru, tgt, fwd=False, avoid=None):
        """... from a place, in a range that ends at `thru`, to the
        place `tgt` (also inside what is performed on the way).  avoid:
        not through this place."""
        return self.cost(node, thru, tgt, fwd, avoid)

    def can(self, tgt):
        """The places from which `tgt` can be come to at all (every
        return gone through, every PERFORM gone into: more than there
        are)"""
        got = self._tgt.get(("can", tgt))
        if got is None:
            if self.pred is None:
                self.pred = [[] for _ in self.succ]
                for a, out in enumerate(self.succ):
                    for b, _ in out:
                        self.pred[b].append(a)
                for c, (frm, thru, r) in self.call.items():
                    if frm in self.label:
                        self.pred[self.label[frm]].append(c)
                    self.pred[r].append(c)
            got, todo = {tgt}, [tgt]
            while todo:
                for a in self.pred[todo.pop()]:
                    if a not in got:
                        got.add(a)
                        todo.append(a)
            self._tgt["can", tgt] = got
        return got

    def cost(self, node, thru, tgt, fwd, avoid):
        key = (thru, tgt, fwd, avoid)
        table = self._ret.get(key)
        if table is None:
            table = self._ret[key] = {}
        got = table.get(node)
        if got is None:
            if key in self._busy:
                return INF          # (a range that performs itself)
            self._busy.add(key)
            try:
                self.fill(table, node, thru, tgt, fwd, avoid)
            finally:
                self._busy.discard(key)
            got = table[node]
        return got

    def fill(self, table, node, thru, tgt, fwd, avoid):
        """(cost(): the places gone on to from `node` that the table
        does not have, and their costs)"""
        stop = self.ret.get(thru) if thru is not None else None
        goal = stop if tgt is None else tgt
        can = self.can(tgt) if tgt is not None else None
        new, todo, into = {}, [node], {}
        while todo:
            n = todo.pop()
            if n in new or n in table:
                continue
            best = INF
            if n == goal:
                best = 0
            elif n == stop or n == avoid or fwd is True and n in self.backs:
                pass
            else:
                c = self.call.get(n)
                if c is not None:
                    frm, th, r = c
                    out = []
                    if frm in self.label:
                        if tgt is not None and self.label[frm] in can:
                            best = self.to_tgt(self.label[frm], th, tgt,
                                               False, avoid)
                        w = self.to_ret(self.label[frm], th)
                        if w < INF:
                            out = [(r, w)]
                else:
                    out = self.succ[n]
                    if fwd == WEIGH and n in self.backs:
                        # (round a loop again: what it costs is counted
                        # before the decisions)
                        out = [(b, w + ROUND) for b, w in out]
                for b, w in out:
                    if b in table:
                        best = min(best, w + table[b])
                    else:
                        into.setdefault(b, []).append((n, w))
                        todo.append(b)
            new[n] = best
        # backward, from those that have a cost
        heap = [(d, n) for n, d in new.items() if d < INF]
        heapq.heapify(heap)
        while heap:
            d, n = heapq.heappop(heap)
            if d > new[n]:
                continue
            for a, w in into.get(n, ()):
                if d + w < new[a]:
                    new[a] = d + w
                    heapq.heappush(heap, (d + w, a))
        table.update(new)
        self.held += len(new)

    def forget(self, most=2_000_000):
        """(the tables toward a goal are let go of when they have grown
        large; those to the return of a range are for every goal)"""
        if self.held > most and not self._busy:
            self._ret = {k: t for k, t in self._ret.items() if k[1] is None}
            self.held = sum(len(t) for t in self._ret.values())


def limit(m):
    """Which of the limits a pass of the model m came to (terms.py
    raises the same for both)."""
    return "its time was up" if time.time() >= m.by \
        else "its terms were too many"


class Stop(Exception):
    pass


class Unroll(FL.Follow):
    """One witness's run, followed past the records it was given toward
    outcomes in a row: the last is the gate, those before it ways that
    write what the gate (or a decision on the way to it) tests (see the
    module)."""

    asked_most = ASKED

    def __init__(self, program, start, results, entry=(), real=None, *,
                 graph, targets, z3, there=True, records=RECORDS,
                 seconds=PASS_SECONDS, stmts=(), had=(), put=None, let=()):
        self.let = let              # numbers of choices that are left as the
        #                             values say (see unroll(), others)
        self.puts = int(put is not None)    # records put in so far
        self.stmts = list(stmts)    # what each result was for: (file,
        #                             statement), or None for a call
        self.status_of = list(had)  # the status each result had, or None
        self.as_given = True        # (see given())
        self.put = put              # the READ that is given a record that
        #                             does not exist before the one it had
        self.cut = None             # the first result that is not given
        self.graph, self.targets, self.z3 = graph, list(targets), z3
        self.there = there          # is a record that does not exist yet there?
        self.ti = 0                 # the outcome gone toward now
        self.target = self.targets[0]
        self.tnode = graph.test.get(self.target[0])
        self.free0 = None           # the first input that does not exist yet
        self.more = records
        self.out_at = None          # choices made when there were no more
        self.sites = []             # the place after each PERFORM under way
        self._site = None
        self.choices = []           # (number, decision, way gone, way it was,
        #                              asked, the other way's distance)
        self.nq = 0                 # solver questions
        self.t_ask = 0.0
        self.arrivals = 0
        self.had = False            # the gate's outcome is had: now to the end
        self.loops = False          # ... and it does not come to it
        self.again = {}             # (decision, way) not to be had -> times
        self.vain = {}              # decision whose other way was asked for in
        #                             vain -> (records then, times in a row)
        self.laps = {}              # decision -> times, since there are no more
        #                             records to give
        self.had_at = []            # the place in the trail where each of
        #                             the outcomes in the row was had
        self.missed = None          # (choices made, outcome, place in the
        #                              trail, core) come to, not turned
        self.failed = []            # (choices made, decision, way, outcome
        #                              gone toward, place in the trail,
        #                              core) wanted and not to be had
        self.core = []              # the ways gone before that stood against
        #                             what was asked for last, the last first
        self.changed = set()
        self.floor = 0              # so many inputs are what they are
        self.phantoms = []          # (first status byte, first record byte, n)
        self.st_was = {}            # first status byte -> the status it had
        self.why = "the run ended"
        self.until_ = time.time() + seconds
        self.pinned, self.limited, self.zfree = set(), set(), set()
        self.zdone = set()          # inputs whose limits the solver was told
        self.zpin = {}              # input -> (its value, that it has it)
        self.zctx = None
        self.hot = []               # ids of the values worked out that read
        #                             an input that can still be asked for
        self.liked = []             # what is liked, for the solver: (its
        #                             name there, the input it is of, it)
        self.conv = None
        self.zshare = None          # (FL.Reduced: terms made for the solver)
        self.kept = []              # the path's conditions, for the solver
        super().__init__(program, start, results, entry, real)
        self.by = self.until_       # (Follow.along: also up to the records)

    # .................................................. what it is given

    def given(self, m, s, x):
        """What the run was given, as long as it is for the statement
        that asks: once the run is another (a record where there was
        none), what is left was for other statements, and nothing is
        given from there on but records that do not exist yet."""
        if self.there == ROW and self.cut is None and x.get("file") \
                and self.puts < PUTS and self.nres == self.put + self.puts \
                and self.ti + 1 < len(self.targets) and self.stmts[
                    self.put] == (x["file"]["name"], x["stmt"]):
            # (one more is put in: what the first are for is not all
            # had yet)
            self.puts += 1
            self.stmts.insert(self.nres, self.stmts[self.put])
            self.status_of.insert(self.nres, "10")
            self.results = itertools.chain([{"status": "10"}], self.results)
        if self.cut is None and self.nres < len(self.stmts):
            was = self.stmts[self.nres]
            now = (x["file"]["name"], x["stmt"]) if x.get("file") else None
            if was != now and (was is None or now is None
                               or self.free0 is not None):
                self.cut = self.nres
                self.results = iter(())
        file = x.get("file")
        over = self.cut is not None or self.nres >= len(self.status_of)
        st = None if over else self.status_of[self.nres]
        if st is None and file:
            st = FL.F.usual(x["stmt"], x["next"])
        none = bool(file and x["stmt"] == "READ" and str(st)[:1] != "0")
        if self.put is not None:
            # A record that does not exist is put in before the one a
            # READ of the run had (unroll(): what the run was given
            # comes after it, as it was).  Up to there the inputs are
            # what they are, a READ that gave no record too; after it
            # as well, but for the READs that gave none: those are
            # given what does not exist, as at the end of a run.
            if self.nres == self.put:
                self.real = None    # (another run from here on)
            self.as_given = not over and (
                self.nres < self.put
                or self.nres >= self.put + self.puts and not none)
        elif self.as_given and (over or none and self.nres >= self.floor):
            # Up to here the inputs were taken as what they are: the
            # run is the witness's, nothing of it is asked for, and it
            # is followed much faster so.  From the first READ without
            # a record on (or where what it was given ends) they are
            # unknown too; not before what the run is there for was had
            # (floor: a READ may fail early on and the next ones not).
            self.as_given = False
        return super().given(m, s, x)

    def no_record(self, m, s, file, k):
        """A READ that gave the run no record: one that does not exist
        yet (Follow.no_record: its bytes are inputs, and are in the
        record area if the status says there is a record)."""
        st = m.status
        if type(st[0]) is not FL.N:
            return None             # (taken as it is: given())
        if self.more <= 0:
            if self.out_at is None:
                self.out_at = len(self.choices)
            for b in st:
                self.must(T.eq(b, self.conc[b.a[0]]), True)
            return None
        self.more -= 1
        if self.free0 is None:
            self.free0 = st[0].a[0]
            self.base_id = st[0].id
            self.solver = None
            # (what was worked out of this READ's status before it was
            # known to be the first that can be asked for: ev())
            self.hot = [k for k in self.val if k >= self.base_id]
        # (the status the READ had, before anything is asked of it)
        was = (self.conc[st[0].a[0]], self.conc[st[1].a[0]])
        got = super().no_record(m, s, file, k)
        if got is not None:
            self.phantoms.append((st[0].a[0], *got))
            self.st_was[st[0].a[0]] = was
        return got

    # ........................................................ the solver

    def frame(self, pos, thru, s):
        self.sites.append(self._site)
        self._site = None
        try:
            return super().frame(pos, thru, s)
        finally:
            self.sites.pop()

    def once(self, x, s, jumps):
        if "from" in x:
            self._site = self.graph.site.get(id(x))
        return super().once(x, s, jumps)

    def distance(self, node, fwd=False, tnode=None, avoid=None):
        """From a place in the range under way to the outcome gone
        toward (or to `tnode`): in the range, or after the return to
        whoever performed it, and so on outwards.  fwd: not round a loop
        again.  avoid: not through this place."""
        tnode = self.tnode if tnode is None else tnode
        if node is None or tnode is None:
            return INF
        g, best, acc = self.graph, INF, 0
        for level in range(len(self.where) - 1, -1, -1):
            thru = self.where[level]
            best = min(best, acc + g.to_tgt(node, thru, tnode, fwd, avoid))
            if thru is None:
                break
            r = g.to_ret(node, thru, fwd)
            node = self.sites[level] if level < len(self.sites) else None
            if r >= INF or node is None:
                break
            acc += r
        return best

    def ev(self, root):
        """(Follow.ev; the values that an answer of the solver may
        change are noted: only those are worked out again after one)"""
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
            return val[x.id] if type(x) is FL.N else x
        conc, hot, f0, span = self.conc, self.hot, self.free0, self.span
        for i in sorted(seen):
            n = seen[i]
            val[i] = conc[n.a[0]] if n.op == "var" else FL.node_value(n, g)
            if f0 is not None and span(n)[1] >= f0:
                hot.append(i)
        return val[root.id]

    def zs(self):
        if self.conv is None:
            z3 = self.z3
            if self.zctx is None:
                self.zctx = T.workspace(z3)
            # (what was given before the first input that can still be
            # asked for is what it is: a constant to the solver)
            if self.zshare is None:
                self.zshare = {}
            self.conv = FL.Reduced(z3, self.zctx, self, self.free0,
                                   share=self.zshare)
            self.solver = None
        if self.solver is None:
            self.solver = self.z3.Solver(ctx=self.conv.ctx)
            self.solver.set("timeout", 1500)
            self.solver.set("solve_eqs.context_solve", False)
        return self.solver

    def zc(self, c):
        self.conv.add([c])
        return self.conv.one(c, "t")

    def zvar(self, i):
        if i not in self.conv.vars:
            self.conv.add([T.var(i)])
        return self.conv.vars[i]

    def around(self, c):
        """What has to be said with a condition: the inputs of it that
        exist are what they are, those that do not are what such an
        input can be"""
        s, out = self.zs(), []
        f0 = self.free0
        # (the inputs before f0 are constants to the solver: zs())
        for i in sorted(self.free_in(c, f0)):
            if i in self.zfree and i in self.zdone:
                continue
            self.zdone.add(i)
            self.zfree.add(i)
            x = self.lim.get(i)
            if x is not None and id(x) not in self.limited:
                self.limited.add(id(x))
                self.zfree |= self.free_in(x, f0)
                out.append(self.zc(x))
            x = self.soft.get(i) if x is None else None
            if x is not None and id(x) not in self.limited:
                # (digits, in a number: as long as that is to be
                # had.  The same byte may be part of a name where
                # the record is laid out another way)
                self.limited.add(id(x))
                self.zfree |= self.free_in(x, f0)
                b = self.z3.Bool(f"d{i}", self.conv.ctx)
                out.append(self.z3.Implies(b, self.zc(x)))
                self.liked.append((f"d{i}", i, b))
        if out:
            s.add(*out)

    def goes(self, s, own=()):
        """Is what the solver was told to be had?  With what is only
        liked (around()) as far as that goes: where it is not, without
        what is liked of the inputs asked about (own) and what the
        solver says stands against it; then without any of it."""
        liked = self.liked
        for _ in range(3):
            if not liked:
                break
            if str(s.check(*self.kept, *[b for _, _, b in liked])) == "sat":
                # (what was left out is not to be had from here on:
                # the path is one on which it does not hold)
                self.liked = liked
                return True
            core = {str(b) for b in s.unsat_core()}
            fewer = [x for x in liked if x[0] not in core and x[1] not in own]
            if len(fewer) == len(liked):
                return False        # (not for what is liked)
            liked = fewer
            self.nq += 1
        return str(s.check(*self.kept)) == "sat"

    def must(self, c, v=True, n=None):
        if known(c):
            return
        self.pc.append((c, bool(v), n, len(self.trail) - 1))
        if self.free0 is not None and self.top(c) \
                >= self.free0:
            s = self.zs()
            self.around(c)
            b = self.z3.Bool(f"c{len(self.pc) - 1}", self.conv.ctx)
            s.add(self.z3.Implies(b, self.zc(c if v else T.inv(c))))
            self.kept.append(b)

    def against(self, s):
        """The ways gone at decisions before that the solver names
        against what it was asked: [(decision, the other way)], the last
        first"""
        try:
            names = [str(b) for b in s.unsat_core()]
        except self.z3.Z3Exception:
            return []
        out = []
        for i in sorted((int(b[1:]) for b in names if b[:1] == "c"),
                        reverse=True):
            at = self.pc[i][3] if i < len(self.pc) else -1
            n = self.pc[i][2] if i < len(self.pc) else None
            if n is not None and n >= 0 and 0 <= at < len(self.trail):
                x = self.trail[at]
                if x[0] == n and (n, not x[2]) not in out:
                    out.append((n, not x[2]))
        return out

    def repair(self, goal):
        """Inputs that do not exist yet with which `goal` holds and the
        path so far is kept: the values beside them become those.  Only
        the inputs the goal reads are changed where that is enough."""
        self.core = []
        if known(goal):
            return bool(goal)
        if self.ev(goal):
            return True
        if self.free0 is None or self.top(goal) < self.free0:
            return False
        z3, s = self.z3, self.zs()
        t0 = time.time()
        self.nq += 1
        self.around(goal)
        zg = self.zc(goal)
        free = self.free_in(goal, self.free0)
        s.push()
        try:
            s.add(zg)
            s.push()
            # (the other inputs as they are: what says so is made once
            # for a value of an input, not for every question)
            pins, conc, held = [], self.conc, self.zpin
            for i in self.zfree - free:
                p = held.get(i)
                if p is None or p[0] != conc[i]:
                    p = held[i] = (conc[i], self.zvar(i) == conc[i])
                pins.append(p[1])
            s.add(*pins)
            asked = free
            if not self.goes(s, free):
                s.pop()
                self.nq += 1
                if not self.goes(s, free):
                    self.core = self.against(s)
                    return False
                model = s.model()
                asked = self.zfree
            else:
                model = s.model()
                s.pop()
            new = {}
            for i in asked:
                v = model.eval(self.zvar(i), model_completion=True).as_long()
                if v != self.conc[i]:
                    new[i] = v
        finally:
            s.pop()
            self.t_ask += time.time() - t0
        self.conc.update(new)
        self.changed |= set(new)
        if new:
            # (the values that read an input that can still be asked
            # for: ev())
            val = self.val
            for k in self.hot:
                val.pop(k, None)
            self.hot = []
        self.real = None            # (another run than the witness's now)
        return True

    # ....................................................... the choices

    def arrive(self, goal, merged):
        """At the decision of the outcome gone toward: is it had?  After
        the gate's the run is followed to its end, which it has to come
        to (as the run had it from there on: no more records than the
        way to the end wants)."""
        if self.repair(goal):
            if merged:
                self.must(goal, True)
            self.arrivals = 0
            self.had_at.append(len(self.trail))
            if self.ti + 1 >= len(self.targets):
                self.had, self.there = True, False
                self.target, self.tnode = (None, None), self.graph.final
                self.why = "the run ended"
                return True
            self.ti += 1
            self.target = self.targets[self.ti]
            self.tnode = self.graph.test.get(self.target[0])
            return True
        self.arrivals += 1
        self.missed = (len(self.choices), self.target, len(self.trail),
                       self.core)
        if self.arrivals >= ARRIVALS:
            self.why = f"decision {self.target[0]} was come to and not turned"
            raise Stop
        return False

    def choose(self, arm_v, arm_o):
        """Is the way to be gone that the values say?  (None: the
        outcome gone toward is come to by neither; the distances of
        that way and of the other.)

        Toward the gate: as the values say (what does not exist yet is
        like what was before it), but not into a way from which the gate
        is not come to, and not once more round a loop that the gate is
        outside of (by this way the gate is come to only round a loop
        again, by the other without).

        Toward a way that writes what something tests: by the nearer
        way."""
        dv, do = self.distance(arm_v), self.distance(arm_o)
        if dv >= INF and do >= INF:
            return None, dv, do
        if dv >= INF:
            return False, dv, do
        if self.ti + 1 < len(self.targets):
            # Toward a way that writes what something later tests: as
            # late as it can be had (what it writes may be written over
            # before it is tested).  As long as it can still be come to
            # further on, before what is gone toward after it, the way
            # is the one toward that; where it cannot, the nearer way
            # to it.
            # (With a record put in before one the run had there is
            # no later: what follows it is what the run was given, so
            # the way is the nearer one at once.)
            nxt = self.graph.test.get(self.targets[self.ti + 1][0])
            keep = self.as_values(arm_v, arm_o, nxt) \
                if self.put is None else None
            if keep is not None and self.distance(
                    arm_v if keep else arm_o, avoid=nxt) < INF:
                return keep, dv, do
            return do >= dv, dv, do
        return self.as_values(arm_v, arm_o, self.tnode), dv, do

    def as_values(self, arm_v, arm_o, tnode):
        """choose(), toward the place `tnode`"""
        dv = self.distance(arm_v, tnode=tnode)
        do = self.distance(arm_o, tnode=tnode)
        if dv >= INF:
            return None if do >= INF else False
        if self.distance(arm_v, True, tnode) >= INF \
                and self.distance(arm_o, True, tnode) < INF:
            return False
        # Neither way comes to it without going round a loop again (it
        # is outside a loop that both are in, or it is that loop's own
        # test): then not round one loop more than the other way needs.
        rv = self.distance(arm_v, WEIGH, tnode)
        ro = self.distance(arm_o, WEIGH, tnode)
        if ro < INF and rv // ROUND > ro // ROUND:
            return False
        return True

    def steer(self, n, c, s):
        if self.free0 is None or n is None or n < 0:
            return
        if time.time() > self.until_:
            self.why = "its time was up"
            raise Stop
        if n == self.target[0]:
            goal = c if self.target[1] else T.inv(c)
            if self.merging:
                goal = T.both(s.guard, goal)
            if self.arrive(goal, self.merging):
                return
        if self.merging:
            return
        g = self.graph
        v = bool(self.ev(c))
        k = len(self.choices)
        keep, dv, do = self.choose(g.arm.get((n, v)), g.arm.get((n, not v)))
        if known(c) or self.top(c) < self.free0:
            # (nothing to choose: but a way that would have been chosen
            # and is not to be had is what the next pass begins with)
            if keep is False:
                if len(self.failed) < 8:
                    self.failed.append((k, n, not v, self.target,
                                        len(self.trail), []))
                self.again[n, v] = self.again.get((n, v), 0) + 1
                if self.again[n, v] > AGAIN:
                    self.why = f"a loop is not left at decision {n}"
                    self.loops = True
                    raise Stop
            if keep is None or keep is False and dv >= INF:
                self.why = f"decision {self.target[0]} is not come to " \
                    f"from decision {n}"
                raise Stop
            # (it went this way: the times it did not go it, when
            # it was to, are over.  A loop that is gone into once
            # before a record lets it be left is left each time)
            self.again.pop((n, not v), None)
            self.had_after(n, v)
            return
        if self.nq >= self.asked_most:
            self.why = "too many questions"
            raise Stop
        if self.more <= 0:
            self.laps[n] = self.laps.get(n, 0) + 1
            if self.laps[n] > LAPS:
                self.why = f"a loop is not left at decision {n}"
                self.loops = True
                raise Stop
        if keep is None:
            self.why = f"decision {self.target[0]} is not come to from " \
                f"decision {n}"
            raise Stop
        went = v
        if not keep and k in self.let and dv < INF:
            keep = True
        if not keep:
            if self.repair(T.inv(c) if v else c):
                went = not v
            else:
                self.failed.append((k, n, not v, self.target,
                                    len(self.trail), self.core))
                if dv >= INF:
                    self.why = f"no way on at decision {n}"
                    raise Stop
                # (round a loop that is to be left, with no record more
                # than the last time: what was not to be had then is
                # not to be had now, a few times at most)
                last, times = self.vain.get(n, (-1, 0))
                times = times + 1 if last == len(self.phantoms) else 1
                self.vain[n] = len(self.phantoms), times
                if times > VAIN:
                    self.why = f"a loop is not left at decision {n}"
                    self.loops = True
                    raise Stop
        self.again.pop((n, not went), None)
        self.had_after(n, went)
        self.choices.append((k, n, went, v, not keep,
                             do if went == v else dv))

    def had_after(self, n, went):
        """A way that was wanted at a decision and not to be had there
        (failed) is had after all when the decision goes that way the
        next time it is come to: it is not what the pass lacked, and
        the next passes are not for it."""
        if self.failed:
            self.failed = [x for x in self.failed
                           if x[1] != n or x[2] != went]

    def steer_file(self, x, good, exc, s):
        if self.free0 is None:
            return
        n = x.get("id", -1)
        if n is not None and n >= 0 and n == self.target[0] \
                and not known(exc):
            if self.arrive(exc if self.target[1] else T.inv(exc), True):
                return
        if known(good) or self.top(good) < self.free0:
            return
        g = self.graph
        ok, on = g.farm.get(id(x), (None, None))
        k = len(self.choices)
        if self.nq >= self.asked_most:
            self.why = "too many questions"
            raise Stop
        # (there: a record that does not exist yet is there, that is
        # how the values are to begin with; else it is as the run had
        # it, no record, until something on the way wants one)
        is_ok = bool(self.ev(good))
        if self.there and not is_ok and self.repair(good):
            is_ok = True
        keep, dv, do = self.choose(ok if is_ok else on, on if is_ok else ok)
        went = is_ok
        if k in self.let:
            keep = True
        if keep is False:
            goal = (exc if not known(exc) else T.inv(good)) if is_ok else good
            if self.repair(goal):
                went = not is_ok
            else:
                self.failed.append((k, n, not is_ok, self.target,
                                    len(self.trail), self.core))
        self.choices.append((k, n, went, is_ok, keep is False,
                             do if went == is_ok else dv))

    # ........................................................ the answer

    def answer(self):
        """{input byte: value} for child_of: what was changed, and all
        of every record that does not exist yet and is read"""
        new = {i: self.conc[i] for i in self.changed}
        for st, rec, n in self.phantoms:
            for i in (st, st + 1):
                new[i] = self.conc[i]
            if self.conc[st] == 48:
                for i in range(rec, rec + n):
                    new[i] = self.conc[i]
        return new


AHEAD = 24              # decisions of the run looked ahead among, for the
#                         one the model has come to (Relight)
NEAR = 3                # ... first
WINDOW = 4              # records that do not exist whose bytes can still be
#                         asked for, at least (at most twice as many); the
#                         ones before them are what they are
LIT = 20000             # questions, for a run given input to its end
LOST = 40               # ... of its own decisions not had, in a row: its end
IDLE = 512              # ... records read without coming to its next one
ARMS = 64               # ways that write what a decision tests (Leave)
WANTS = 24              # decisions wanted another way at a time
COUNTS = 20000          # rounds of a loop that nothing but its step ends
BACK = 3                # ... and records it was given taken back for that
LEFT = 400              # records for a run that is led to its end
STAYS = 3               # times a loop is not left before the READ in it
#                         is let find the end, where that writes what the
#                         loop tests


class Relight(Unroll):
    """A run that goes on long after its input ended, followed with a
    record at every READ from there on, toward its own decisions.

    Such a run asks for a record again and again and gets none; what it
    does then reads no input.  Which records it wants is in what it
    does with them: a request compares the record with what it is
    looking for, tests what kind it is, takes a status from it, each
    request in its own way.  Here every READ that gave nothing gives a
    record that does not exist, and the run is steered so that the
    decisions it made after the end of its input (targets, in order)
    go as it made them:

    - one of those, the next (or one of the few after it: the run with
      records leaves out what it did because there was none), is asked
      to go as it went;
    - any other decision is on the way to the next of those: it goes
      as the values say unless that one is not come to so (choose());
    - where a decision that reads no input does not go the way it was
      to (a loop that is left when something was found, and a flag
      says so), the ways that write what it tests (direct.py's
      Static.set_arms) are gone toward from then on, the nearest
      first, before it is come to again.

    A record is asked for by itself: when WINDOW more have come after
    it its bytes are what they are (the solver begins again with what
    is left), so a thousand records are a thousand small questions.

    The model need not manage all of it.  What it has when it stops is
    a tape with input for as far as it got; the run of that tape says
    whether it is the run with more of its input, and from where it
    got to it is gone on with (Search.relit)."""
    asked_most = LIT

    def __init__(self, *a, is_goal, static=None, **k):
        self.is_goal = is_goal
        self.off = 0                # the run's own decisions not had as it made them
        self.notes = {}             # (how, decision) -> times, for the log
        self.idle = 0               # records read since the last of them
        self.row = 0                # ... in a row
        self.static = static        # direct.py's Static, or None
        self.balked = {}             # decision that reads no input and did
        #                             not go the way it was to -> times
        self.writers = {}           # ... -> [(the place of an arm that
        #                             writes what it tests, its own place)]
        self.balk_at = {}           # ... -> the records given when it last
        #                             did not
        self.enders = {}            # ... -> the places of the READs' "no
        #                             record" that write what it tests
        self.at_loop = None         # (the decision of a loop that was not
        #                             left, the arms that write what it tests)
        self.starts = []            # (first status byte, conditions so far) of
        #                             each record that does not exist
        self.first0 = None          # the first input that does not exist
        self.begun = 0              # ... the first the solver knows of
        super().__init__(*a, **k)
        # (each decision goes one way here, and is steered by itself:
        # both sides of a decision run and joined make every item
        # written under it "this if ..., else what it was", round after
        # round, and a routine with an EVALUATE of many names makes
        # terms of tens of thousands of nodes for each record)
        self.n_late, self.t_late = 0, 0.0   # late(): times, seconds
        self.firm = 0               # records read when it last had one of the
        #                             run's own decisions as the run made it
        self.merge = False
        self.ways = {}              # decision -> the ways the run made it
        #                             after the end of its input
        for n, o in self.targets:
            self.ways.setdefault(n, set()).add(o)
        self.aim()

    def aim(self):
        self.idle = 0
        if self.ti < len(self.targets):
            self.target = self.targets[self.ti]
            self.tnode = self.graph.test.get(self.target[0])
        else:
            # (all it did is done: to the end, with no more records)
            self.had, self.there = True, False
            self.target, self.tnode = (None, None), self.graph.final
            self.why = "the run ended"

    def no_record(self, m, s, file, k):
        got = super().no_record(m, s, file, k)
        if got is not None:
            self.idle += 1
            if self.idle > IDLE:
                self.why = "records are read and the run's next decision " \
                    "is not come to"
                raise Stop
            if self.first0 is None:
                self.first0 = self.free0
            self.starts.append((m.status[0].a[0], len(self.pc)))
            if len(self.starts) - self.begun >= 2 * WINDOW:
                # (not at every record: the solver is told again what
                # the path says of the records it is left with)
                self.begun = len(self.starts) - WINDOW
                if self.starts[-WINDOW][0] > self.free0:
                    # what was given before it is what it is from here on
                    self.renew()
        return got

    def against(self, s):
        return []                   # (its conditions have other names)

    def renew(self):
        """A solver of its own for the records from the begun-th on:
        told what the path says of them (what the conditions are to it
        is kept).  What was given before them is what it is."""
        first, pc = self.starts[self.begun]
        self.free0 = first
        self.solver = self.conv = None
        self.kept, self.liked = [], []
        self.pinned, self.limited, self.zfree = set(), set(), set()
        self.zdone, self.zpin = set(), {}
        for c, v, _, _ in self.pc[pc:]:
            if self.top(c) >= first:
                self.say(c, v)

    def late(self, goal):
        """repair(), for a goal that reads a record that does not exist
        from before those the solver knows of: something a request was
        answered with, kept, and tested later.  A solver of its own for
        the inputs the goal reads there: told all the path says of
        those, every other input being what it is.  (So what holds of
        the path so far still holds: a condition that reads none of
        them is not touched.)"""
        if self.first0 is None or known(goal) \
                or self.top(goal) < self.first0:
            return False
        free = self.free_in(goal, self.first0)
        if not free or min(free) >= self.free0:
            return False
        if self.nq >= self.asked_most:
            return False
        z3 = self.z3
        self.zs()
        # (only those inputs are other than they are: all else is a
        # constant to this solver)
        lo = min(free)
        conv = FL.Reduced(z3, self.zctx, self, lo, max(free), among=free)
        sv = z3.Solver(ctx=conv.ctx)
        sv.set("timeout", 1500)
        sv.set("solve_eqs.context_solve", False)
        t0 = time.time()
        self.nq += 1
        self.n_late += 1

        def zc(c):
            conv.add([c])
            return conv.one(c, "t")
        said = [zc(goal)]
        hi = max(free)
        # (a condition that reads one of them was made after the record
        # it is of was read)
        since = max((k for at, k in self.starts if at <= lo), default=0)
        for c, v, _, _ in self.pc[since:]:
            if self.top(c) >= lo and self.free_in(c, lo, hi, among=free):
                said.append(zc(c if v else T.inv(c)))
        for i in free:
            x = self.lim.get(i)
            if x is not None:
                said.append(zc(x))
        sv.add(*said)
        ok = str(sv.check()) == "sat"
        if ok:
            model, new = sv.model(), {}
            for i in free:
                if i not in conv.vars:
                    continue
                v = model.eval(conv.vars[i], model_completion=True).as_long()
                if v != self.conc[i]:
                    new[i] = v
            self.conc.update(new)
            self.changed |= set(new)
            base = self.base_id
            self.val = {k: v for k, v in self.val.items() if k < base}
            self.real = None
            # (the solver of the last records took the old values for
            # what they were)
            self.renew()
        self.t_ask += time.time() - t0
        self.t_late += time.time() - t0
        return ok

    def say(self, c, v):
        """(a condition of the path, to the solver)"""
        sv = self.zs()
        self.around(c)
        b = self.z3.Bool(f"c{len(self.kept)}", self.conv.ctx)
        sv.add(self.z3.Implies(b, self.zc(c if v else T.inv(c))))
        self.kept.append(b)

    def choose(self, arm_v, arm_o):
        dv, do = self.distance(arm_v), self.distance(arm_o)
        if dv >= INF and do >= INF:
            return None, dv, do
        if dv >= INF:
            return False, dv, do
        return self.as_values(arm_v, arm_o, self.tnode), dv, do

    def steer(self, n, c, s):
        if self.free0 is None or n is None or n < 0:
            return
        if time.time() > self.until_:
            self.why = "its time was up"
            raise Stop
        g, t, ti = self.graph, self.targets, self.ti
        v = bool(self.ev(c))
        av, ao = g.arm.get((n, v)), g.arm.get((n, not v))
        if self.is_goal(n) and n not in g.fdec and ti < len(t):
            # One of the run's own.  The one it made next: as it went.
            # The run with records leaves some out (what it did because
            # there was no record), so one of the few after that as
            # well; and, where the next cannot be come to any more, the
            # next time the run made this one.
            q = next((i for i in range(ti, min(ti + NEAR, len(t)))
                      if t[i][0] == n), None)
            if q is None and self.distance(av) >= INF \
                    and self.distance(ao) >= INF:
                q = next((i for i in range(ti + NEAR, min(ti + AHEAD, len(t)))
                          if t[i][0] == n), None)
            if q is not None:
                want, self.ti = t[q][1], q + 1
                self.aim()
                goal = c if want else T.inv(c)
                if self.merging:
                    goal = T.both(s.guard, goal)
                if known(goal) or self.top(goal) < self.free0:
                    # (nothing to ask.  Not as it went, with a record
                    # where there was none: what it tests is written
                    # another way now, and that is as it should be)
                    if v == want or self.late(goal):
                        self.row, self.firm = 0, len(self.phantoms)
                    else:
                        self.note("reads no input and goes another way", n)
                    return
                if self.repair(goal) or self.late(goal):
                    self.row, self.firm = 0, len(self.phantoms)
                    if self.merging:
                        self.must(goal, True)
                else:
                    self.off += 1
                    self.note("asked for and not to be had", n)
                    self.not_had()
                return
        if self.merging or self.ti >= len(t) and self.had:
            if not self.merging:
                super().steer(n, c, s)
            return
        # Code on the way to the run's next own decision: what the run
        # did not do when it had no record.
        dv, do = self.distance(av), self.distance(ao)
        if dv >= INF and do >= INF:
            # (that one is not come to from here: the first after it
            # that is)
            for i in range(ti + 1, min(ti + AHEAD, len(t))):
                tn = g.test.get(t[i][0])
                if self.distance(av, tnode=tn) < INF \
                        or self.distance(ao, tnode=tn) < INF:
                    self.ti = i
                    self.aim()
                    dv, do = self.distance(av), self.distance(ao)
                    break
            else:
                self.off += 1
                self.note("the run's next decisions are not come to from", n)
                self.not_had()
                return
        free = not known(c) and self.top(c) >= self.free0
        keep = self.as_values(av, ao, self.tnode)
        # One of the run's own that is not where the run was next (the
        # model is not always where it is taken to be: the run with
        # records does more, and less).  What the run always made one
        # way after the end of its input is made that way where the
        # way on has nothing against it: not as bytes that do not
        # exist happen to say.
        same = self.ways.get(n, ()) if self.is_goal(n) else ()
        same = next(iter(same)) if len(same) == 1 else None
        if keep and same is not None and v != same:
            if free:
                keep = False
            elif not self.late(c if same else T.inv(c)):
                self.note("reads no input and goes another way", n)
            else:
                return
        if not free:
            # (nothing to choose.  A way that was to be gone and is not:
            # what writes the things it tests is gone toward from now
            # on, before it is come to again)
            if keep is False and self.late(T.inv(c) if v else c):
                self.balked.pop(n, None)
                return
            if keep is False:
                # (a round in which no record was read is not one that
                # a record could have ended: a loop that counts)
                if self.balk_at.get(n) == len(self.phantoms):
                    return
                self.balk_at[n] = len(self.phantoms)
                self.balked[n] = self.balked.get(n, 0) + 1
                if self.balked[n] > AGAIN:
                    self.why = f"a loop is not left at decision {n}"
                    self.loops = True
                    self.at_loop = (n, [a for a in self.static.set_arms(n)[:8]]
                                    if self.static is not None else [])
                    raise Stop
                if n not in self.writers and self.static is not None:
                    arms = [a for a in self.static.set_arms(n)[:8]
                            if a in g.arm]
                    self.writers[n] = [(g.arm[a], g.test.get(n))
                                       for a in arms if a[0] not in g.fdec]
                    # (a READ's "no record" may be what writes it: a
                    # loop over a file, left at its end)
                    self.enders[n] = {g.arm[a] for a in arms
                                      if a[0] in g.fdec}
            else:
                self.balked.pop(n, None)
            return
        # Toward a way that writes what a decision further on tests,
        # where that one did not go the way it was to (the nearest such
        # way, if the run's next own decision is still come to by it);
        # else as the values say, unless that one is not come to so.
        # (a writer is gone toward for a decision that has not gone its
        # way yet, and no longer once it has: else every record after
        # that is one more for what was wanted once)
        best = None
        for wn, arms in self.writers.items():
            if wn not in self.balked:
                continue
            for arm, back in arms:
                for mine, d_t, other in ((av, dv, False), (ao, do, True)):
                    if d_t >= INF:
                        continue
                    d = 0 if mine is arm else \
                        self.distance(mine, True, tnode=arm)
                    if d < INF and (best is None or d < best[0]):
                        best = (d, other)
        if keep and best is not None and same is None:
            # (only where the way on has nothing against it: a way
            # that the next decision of the run is not come to
            # forward by is not gone for what it writes)
            if keep == best[1]:
                self.note("goes toward what writes what a decision tests", n)
            keep = not best[1]
        if self.nq >= self.asked_most:
            self.why = "too many questions"
            raise Stop
        k = len(self.choices)
        went = v
        if not keep:
            if self.repair(T.inv(c) if v else c):
                went = not v
            elif best is not None and dv < INF:
                pass                # (a writer not to be had here: as it is)
            else:
                self.off += 1
                self.note("on the way, its other way not to be had", n)
                self.not_had()
        if went != v or keep:
            # (it went the way it was to: a loop that has to be gone
            # into once before a record lets it be left is left)
            self.balked.pop(n, None)
        self.choices.append((k, n, went, v, not keep,
                             do if went == v else dv))

    def perform(self, x, s, jumps):
        if x.get("perform") == "until":
            # (a loop gone into anew is not one that was not left)
            for v in x.get("varying") or ():
                self.balked.pop(v.get("id"), None)
                self.balk_at.pop(v.get("id"), None)
        return super().perform(x, s, jumps)

    def note(self, how, n):
        """(counted for the log: what did not go as it was to, where)"""
        self.notes[how, n] = self.notes.get((how, n), 0) + 1

    def not_had(self):
        """One of the run's own decisions was not had as it made it.
        (That alone is no end: with a record where there was none some
        go another way, the ones that test whether there was one.)  So
        many in a row are: the model is somewhere the run was not."""
        self.row += 1
        if self.row > LOST:
            self.why = "the run's own decisions are not had as it made them"
            raise Stop

    def steer_file(self, x, good, exc, s):
        # A loop that is not left though it is given records, and whose
        # test reads what this READ writes when it finds no record: it
        # is a loop over the file, and the end of the file is its end.
        end = self.graph.farm.get(id(x), (None, None))[1]
        over = end is not None and any(
            k >= STAYS and end in self.enders.get(n, ())
            for n, k in self.balked.items())
        there = self.there
        if over:
            self.there = False
        try:
            super().steer_file(x, good, exc, s)
        finally:
            self.there = there
        if self.free0 is not None and self.there and not known(good) \
                and self.top(good) >= self.free0 \
                and self.ev(good):
            # (the record is there, and stays: what is asked for later
            # is not had by taking it away again)
            self.must(good, True)


class Leave(Unroll):
    """A run that does not end, followed past its input to its end.

    It goes round a loop that waits to be told that there is no more,
    and what it is given when its input is used up says "fine" each
    time.  Every READ that gave nothing gives a record that does not
    exist, the values say the way as long as the run comes nearer to
    its end so, and what is not had says itself what it lacks (want()):

    - the test of a loop that is to be left and is not, for it reads
      nothing that can be asked for (a flag): the ways under which
      something is written that it tests are gone toward from then on;
    - such a way, at its own decision, when that reads nothing that can
      be asked for either (a status that was not given yet): the ways
      that write what that one tests, in the same way;
    - a way that was asked for and is not to be had: the ways gone
      before it that the solver names against it, the other way, the
      next time they are come to.

    What was wanted last is gone toward first, and is forgotten, with
    all that was wanted for it, once it is had.  So one pass finds the
    way out of a loop in as many rounds as things have to be told, and
    of the loops around it and after it."""
    asked_most = LIT

    def __init__(self, *a, static, first=(), new=(), again=AGAIN,
                 on=False, **k):
        self.static = static
        self.patience = again          # times a way is wanted and not had
        self.onward = on                # toward(): on to what a way waits for
        self.first = set(first)     # outcomes to be had on the way
        self.new = new              # outcomes no run has taken
        self.wants = {}             # decision -> the way wanted, for which
        #                             decision, times not had; the last last
        self.arms = {}              # decision -> the ways that write what it
        #                             tests: [(way, its place)]
        self.gone = {}              # (decision, such a way) -> times it was
        #                             gone, or gone toward, and gave nothing
        self.aimed = {}             # decision -> the way gone toward for it
        self.idle = {}              # decision of a loop no way ends -> rounds
        self.stood = {}             # (loop, way in it) -> in_here()
        self.past = None            # along(): (what it had been given when
        #                             what is known of the run ended, how
        #                             many decisions it has from there)
        self.ready = set()          # decisions wanted for which a way that
        #                             can make them go so was gone since
        super().__init__(*a, targets=[(None, None)], **k)
        self.merge = False          # (each decision is steered: Relight)
        self.had, self.why = True, "the run ended"
        self.target, self.tnode = (None, None), self.graph.final

    def along(self, n):
        """The run was stopped, and what is known of it ends there: that
        it does not go on so is not said by that (Follow.along).  It is
        followed on, for as long again without being given anything."""
        k = len(self.trail)
        if self.real is not None and k >= len(self.real):
            self.past, self.real = (self.nres, 2 * k + LEFT), None
        if self.past is not None and k > self.past[1]:
            if self.nres == self.past[0]:
                raise FL.Departed("it asks for nothing more")
            self.past = self.nres, 2 * k + LEFT
        super().along(n)

    def arms_of(self, n):
        got = self.arms.get(n)
        if got is None:
            # (those right under which it is written, then those that
            # perform something that writes it)
            arm, right = self.graph.arm, set(self.static.writers(n))
            got = self.arms[n] = [
                (a, arm[a], a not in right) for a in self.static.set_arms(n)
                if a in arm and a[0] != n][:ARMS]
        return got

    def want(self, n, way, of=None):
        """The decision n is to go `way` and did not (of: for which)"""
        was = self.wants.get(n)
        arms = self.arms_of(n)
        if of is None and not arms:
            # (a loop that nothing but its own step ends: it counts)
            self.idle[n] = self.idle.get(n, 0) + 1
            if self.idle[n] > COUNTS:
                self.stay(n)
            return
        times = was[2] + 1 if was is not None and was[0] == way else 1
        if of is None or was is None:
            if times > self.patience:
                self.stay(n)
        elif times > self.patience:
            return
        if was is None and len(self.wants) >= WANTS:
            return
        self.ready.discard(n)
        arm = self.aimed.pop(n, None)
        if arm is not None:
            self.gone[n, arm] = self.gone.get((n, arm), 0) + 1
        # (after all others, with what is wanted for it after it: that
        # is to be had before it)
        self.wants[n] = (way, was[1] if was is not None else of, times)
        for x in [n, *self.under(n)]:
            self.wants[x] = self.wants.pop(x)

    def under(self, n):
        """What is wanted for the decision n, or for that, and so on"""
        got = []
        for x, w in self.wants.items():
            y = w[1]
            for _ in self.wants:
                if y == n:
                    got.append(x)
                    break
                y = self.wants[y][1] if y in self.wants else None
        return got

    def stay(self, n):
        self.why = f"a loop is not left at decision {n}"
        self.loops = True
        raise Stop

    def is_had(self, n):
        """(what was wanted for it is not wanted any more)"""
        self.idle.pop(n, None)
        for x in [*self.under(n), n]:
            self.wants.pop(x, None)
            self.ready.discard(x)

    def toward(self, here, there):
        """Of two places to go on at, the one from which something
        wanted is written soonest: (is it the second, for which
        decision, the way that writes it), or None.  What was wanted
        last comes first; of the ways that write it those that can make
        it go as wanted (Static.fits), gone least often, that no run has
        gone, and the nearest.  Once such a way was gone: the decision
        itself, before something else is written there.  With `on`: where
        that way is wanted itself, for whichever decision, what writes
        what its own decision tests comes before it."""
        for n in reversed(self.wants):
            got, seen = None, set()
            while n is not None and n not in seen:
                seen.add(n)
                best = self.nearest(n, here, there)
                if best is None:
                    break
                got = best[1], n, best[2]
                if best[2] is None:
                    break
                d, way = best[2]
                n = d if self.onward and self.wants.get(d, (None,))[0] is way \
                    else None
            if got is not None:
                if got[2] is not None:
                    self.aimed[got[1]] = got[2]
                return got
        return None

    def in_here(self, n, here, there):
        """Is a loop to be stayed in for now, for something wanted is
        written in it?  (Not more than a few times for the same.)"""
        best = self.toward(here, there)
        if best is None or best[0] or best[2] is None:
            return False
        key = n, best[2]
        self.stood[key] = k = self.stood.get(key, 0) + 1
        if k % (STAYS + 1):
            return True
        self.gone[best[1], best[2]] = self.gone.get(best[1:], 0) + 1
        return False

    def nearest(self, n, here, there):
        """toward(), for one decision: (how good, is it the second of
        the two places, the way that writes what it tests), or None;
        that way is None where the decision itself is gone toward"""
        best, way = None, self.wants[n][0]
        if n in self.ready:
            place = self.graph.test.get(n)
            for fwd in (True, False):       # (round a loop again: if it must)
                ds = [INF if a is None or place is None else
                      self.distance(a, fwd, tnode=place)
                      for a in (here, there)]
                if min(ds) < INF:
                    return min(ds), ds[1] < ds[0], None
        for arm, place, far in self.arms_of(n):
            fits = self.static.fits(n, way, arm)
            for other, a in ((False, here), (True, there)):
                if a is None:
                    continue
                d = 0 if a == place else \
                    1 + self.distance(a, True, tnode=place)
                if d < INF:
                    k = (fits is False, self.gone.get((n, arm), 0),
                         not fits, far, arm not in self.new, d, other)
                    if best is None or k < best[0]:
                        best = k, other, arm
        return best

    def go(self, n, v, free, goal, other):
        """At a decision with something said about the way to go: the
        way it goes.  goal: what makes it go the other way."""
        w = self.wants.get(n)
        if w is not None:
            if v == w[0] or free and self.ask(goal, n):
                self.is_had(n)
                return w[0]
            self.want(n, w[0])
            return v
        if not free:
            return v
        if other and self.ask(goal, n):
            return not v
        return v

    def ask(self, goal, n):
        """repair(); where it is not to be had, what stands against it
        is wanted the other way"""
        if self.nq >= self.asked_most:
            self.why = "too many questions"
            raise Stop
        if self.repair(goal):
            return True
        for d, way in reversed(self.core[:AGAINST]):
            if d != n and d not in self.wants:
                self.want(d, way, n)
        return False

    def passed(self, n, went):
        """(a way that writes something wanted was gone)"""
        for x, w in self.wants.items():
            for arm, _, far in self.arms_of(x):
                if arm == (n, went):
                    self.aimed[x] = arm
                    fits = self.static.fits(x, w[0], arm)
                    if fits or fits is None and not far:
                        self.ready.add(x)
        self.first.discard((n, went))

    def steer(self, n, c, s):
        if self.free0 is None or n is None or n < 0 or self.merging:
            return
        if time.time() > self.until_:
            self.why = "its time was up"
            raise Stop
        g, v = self.graph, bool(self.ev(c))
        av, ao = g.arm.get((n, v)), g.arm.get((n, not v))
        free = not known(c) and self.top(c) >= self.free0
        keep = self.as_values(av, ao, self.tnode)
        if keep is None:
            self.why = f"the end is not come to from decision {n}"
            raise Stop
        k, goal = len(self.choices), T.inv(c) if v else c
        if keep is False:
            # (the test of a loop, or a way from which there is no end)
            if n not in self.wants and self.in_here(n, av, ao):
                went = v
            elif free and self.ask(goal, n):
                self.is_had(n)
                went = not v
            else:
                self.want(n, not v)
                went = v
        else:
            best = self.toward(av, ao) if n not in self.wants else None
            other = best[0] if best is not None else \
                (n, not v) in self.first and (n, v) not in self.first
            went = self.go(n, v, free, goal, other)
            if best is not None and best[2] == (n, not v) and went == v \
                    and n not in self.wants and len(self.wants) < WANTS:
                # (that way itself is what is wanted, and nothing can
                # be asked, or what was asked is not to be had: what
                # writes what it tests)
                self.want(n, not v, best[1])
        self.passed(n, went)
        if free:
            self.choices.append((k, n, went, v, went != v, 0))

    def steer_file(self, x, good, exc, s):
        if self.free0 is None or known(good) or self.top(good) < self.free0:
            return
        n, g = x.get("id", -1), self.graph
        ok, on = g.farm.get(id(x), (None, None))
        is_ok = bool(self.ev(good))
        # (a record is there, if records are given at all or something
        # is wanted; none, where that is what writes what is wanted
        # and other ways did not give it)
        to = self.there or bool(self.wants)
        w = self.wants.get(n)
        if w is not None:
            to = not w[0]
        for y, (_, _, times) in reversed(self.wants.items()):
            arms = self.arms_of(y)
            if any(a[0] == (n, True) for a in arms):
                to = times < STAYS and any(a[0][0] != n for a in arms)
                break
        if self.distance(ok if to else on) >= INF:
            to = not to
        k = len(self.choices)
        if to != is_ok:
            goal = good if to else exc if not known(exc) else T.inv(good)
            if self.ask(goal, n):
                is_ok = to
        if n is not None and n >= 0:
            if w is not None and is_ok != w[0]:
                self.is_had(n)
            self.passed(n, not is_ok)
        self.choices.append((k, n, is_ok, to, True, 0))
        if is_ok:
            # (the record is there, and stays: Relight)
            self.must(good, True)

    def against(self, s):
        return Unroll.against(self, s)


def leave(search, w, f, real, new, log=None, until=None, first=(),
          floor=0, goal=None):
    """The run of w (f: as it was given; real: its decisions), which
    does not end, led to its end (Leave): the witness to run, or None.
    new: the outcomes no run has taken; first: those it is to take on
    its way past its input, if it can.

    Where the run asks for nothing more in its loop, what it was given
    last may be why (a record that says there are none after it): it is
    led on from before that record then, or from before the one before.

    goal: what the run is there for; floor: how many things it had been
    given when it took that.  An end without it is none (the nearest end
    of a program is often one before the loop), what it was given up to
    there is not taken back, and where the run is not led out from where
    it got to, it is from right after it."""
    f = bare(f)
    if search.static is None:
        return None
    end = time.time() + 3 * search.slow * max(PASS_SECONDS,
                                              search.seconds / 100)
    end = end if until is None else min(end, until - 0.5)
    whole = f
    for _ in range(BACK + 1):
        w2, deaf = leave_(search, w, f, real, new, log, end, first, floor,
                          goal)
        if w2 is not None:
            return w2
        at = [i for i, r in enumerate(f.results) if r.get("_op") == "file"
              and " READ" in r.get("_cmd", "")
              and str(r.get("status", "00"))[:1] == "0"]
        if not deaf or not at or at[-1] < floor:
            break
        f2 = f.clone()
        f2.id, f2.results, f, real = f.id, f.results[:at[-1]], f2, None
    if goal is None or not 0 < floor < len(f.results):
        return None
    f = whole.clone()
    f.id, f.results = whole.id, whole.results[:floor]
    return leave_(search, w, f, None, new, log, end, (), floor, goal)[0]


def leave_(search, w, f, real, new, log, end, first, floor=0, goal=None):
    """leave(), with what the run was given as it is: (the witness or
    None, does the run ask for nothing more in its loop?)"""
    g, p, st = search.g, search.p, search.ustats
    results, start, entry = search.given_to(w, f)
    if start is None:
        return None, False
    stmts = [(r["_name"], r["_cmd"].partition(":")[2].split(" ")[1])
             if r.get("_op") == "file" and r.get("_cmd") else None
             for r in f.results]
    graph = search.graph
    graph.forget()
    had = [r.get("status") for r in f.results]
    one = search.slow * max(PASS_SECONDS, search.seconds / 100)
    # (each way to go about it for a few rounds first: one that gets
    # out does so soon, one that does not goes round for good)
    modes = [(True, first), (False, first), (True, ())] if first else \
        [(True, ()), (False, ())]
    modes = [(there, first_, on) for there, first_ in modes
             for on in (False, True)]
    for again, part in ((FEW_TIMES, 0.25), (AGAIN, 1.0)):
        dead = []
        for mode in modes:
            there, first_, on = mode
            if time.time() > end:
                return None, False
            T.reset()
            t0 = time.time()
            try:
                m = Leave(p, {k: list(v) for k, v in start.items()}, results,
                          entry, real, graph=graph, z3=search.z3, there=there,
                          records=LEFT, seconds=one * part, stmts=stmts,
                          had=had, static=search.static, first=first_,
                          new=new, again=again, on=on)
                m.floor = floor
            except solve.Unsupported:
                return None, False
            try:
                solve.deep(m.run, by=m.by)
            except Stop:
                pass
            except TimeoutError:
                m.why = limit(m)
            except Exception as e:      # noqa: BLE001
                m.why = f"{type(e).__name__}: {e}"
            got = m.why == "the run ended" and not m.loops and m.changed
            if got and goal is not None and not any(
                    (n, bool(v)) == goal for n, _, v in m.trail):
                got, m.why = False, "the run ended without what it is for"
            st["led_passes"] += 1
            st["questions"] += m.nq
            if log:
                log(f"unroll: w{w.id or 0:04d} led out"
                    + (", records there" if there else "")
                    + (", on to what a way waits for" if on else "") + ": "
                    + ("an answer; " if got else "") + m.why
                    + f"; {len(m.phantoms)} records that do not exist, "
                    f"{len(m.choices)} choices "
                    f"({sum(1 for c in m.choices if c[4])} asked), {m.nq} "
                    f"questions, wanted {dict(list(m.wants.items())[-6:])}, "
                    f"{time.time() - t0:.2f} s")
            if got:
                return FL.child_of(p, m, given_as(m, f, None),
                                   m.answer()), False
            if not m.phantoms and not m.why.startswith("the run ended"):
                return None, True
            if m.why.startswith("the run ended") or not m.wants:
                dead.append(mode)       # (more time gives no more)
        modes = [x for x in modes if x not in dead]
    return None, False


def bare(f):
    """f, its READs that got no record without one.  (A tape may say
    "no record" and have one all the same, left from the run it was
    made of: a status that was turned.  Such a READ is one that got
    none, and is given one that does not exist like any other.)"""
    out = None
    for i, r in enumerate(f.results):
        if r.get("_op") == "file" and " READ" in r.get("_cmd", "") \
                and r.get("fields") and str(r.get("status", "00"))[:1] != "0":
            if out is None:
                out = f.clone()
                out.id, out.results = f.id, list(f.results)
            out.results[i] = {k: v for k, v in r.items() if k != "fields"}
    return f if out is None else out


def relight(search, w, f, real, at, until=None):
    """The run of w (f: as it was given; real: its decisions; at: how
    many of them it had made when it found the end of its input) with a
    record at every READ from there on (Relight).  Gives (the witness
    to run, the machine), or None."""
    g, p = search.g, search.p
    f = bare(f)
    results, start, entry = search.given_to(w, f)
    if start is None:
        return None
    if search.graph is None:
        search.graph = Graph(p, g.ends)
    graph = search.graph
    path = [x for x in real[at:] if g.is_goal(x[0])
            and x[0] not in graph.fdec and x[0] in graph.test]
    if not path:
        return None
    graph.forget()
    stmts = [(r["_name"], r["_cmd"].partition(":")[2].split(" ")[1])
             if r.get("_op") == "file" and r.get("_cmd") else None
             for r in f.results]
    T.reset()
    try:
        m = Relight(p, {k: list(v) for k, v in start.items()}, results,
                    entry, real, graph=graph, targets=path, z3=search.z3,
                    there=True, records=LIT,
                    seconds=max(PASS_SECONDS, search.seconds / 30),
                    stmts=stmts, had=[r.get("status") for r in f.results],
                    is_goal=g.is_goal, static=search.static)
    except solve.Unsupported:
        return None
    try:
        solve.deep(m.run, by=m.by)
    except Stop:
        pass
    except TimeoutError:
        m.why = limit(m)
    except Exception as e:          # noqa: BLE001
        m.why = f"{type(e).__name__}: {e}"
    if not m.phantoms or not m.changed:
        return None
    if m.why != "the run ended":
        # The model stopped on its way.  The records it read after the
        # last decision of the run's own that it had as the run made
        # it are not given: nothing was asked of them yet, they hold
        # what no program wrote, and the run that reads them goes
        # where the run never went.  The READ finds the end there, as
        # it did in the run, and the run goes on as it did.
        for st, _, _ in m.phantoms[m.firm:]:
            m.conc[st], m.conc[st + 1] = m.st_was[st]
        m.dropped = len(m.phantoms) - m.firm
        if not m.firm:
            return None
    f2 = f
    if m.cut is not None:
        f2 = f.clone()
        f2.id, f2.results = f.id, f.results[:m.cut]
    return FL.child_of(p, m, f2, m.answer()), m


def given_as(m, f, put):
    """What the run was given, as a pass took it: with the record put
    in, and without what was for other statements"""
    if m.cut is None and put is None:
        return f
    f2 = f.clone()
    f2.id = f.id
    if put is not None:
        f2.results = f.results[:put] + [{} for _ in range(m.puts)] \
            + f.results[put:]
    if m.cut is not None:
        f2.results = f2.results[:m.cut]
    return f2


def unroll(search, w, f, real, target, log=None, until=None, put=None,
           first=(), only=False, passes=None, step=False, before=(),
           again=True):
    """The run of w followed toward `target` (decision, way) past its
    records.  Gives the witness to run, or None; search.ustats counts.

    first: ways to go toward before the target, known beforehand (the
    arms that write what it tests, in the order they are to be had:
    Search.written): the pass with those is made before any other.
    only: the READs after the record put in that gave the run no record
    are given as many records as a first pass gives, and no more (1);
    none at all (2).
    passes: at most so many (PASSES).
    again: may one that fails be made again, but for a choice of its?
    step: only the ways of `first` are gone toward, and where they are
    all had and the target is not, that is an answer too, if there is
    no other (the witness has `step` set then): one record gives one of
    the things the target wants, and the next is asked for on the run
    that has this one.

    before: outcomes that are to be had before the target is gone
    toward (what the run is made for, where the target is the way out
    of a loop).

    put: the number, among the things the run was given, of a READ.  A
    record that does not exist is put in before the one that READ had,
    and the run is followed from there toward the target with what it
    was given after it as it was: a program asks for a record of
    another kind in the middle of what it reads, not only at the end.
    Where one thing has to be set before another is copied, a row of
    them is (there: ROW), until the ways gone toward before the target
    are had: the one that brings the thing, and the one that sets it.

    The first pass goes toward the gate alone.  A pass that does not
    have it says what was wanted and not to be had: the gate's outcome
    at the gate, or a way at a decision before it (out of a loop, on to
    the gate) that does not depend on what does not exist yet.  The
    ways right under which something is written that such a decision
    tests (Static.set_arms) are then gone toward first, one in each
    further pass, and after it toward what was gone toward before.

    A run that has the gate's outcome and does not come to its end (a
    loop after it that waits for an input to say there is no more) is
    no answer: the way out is wanted after the gate, and what writes
    what the loop tests is gone toward there."""
    g, p = search.g, search.p
    st = search.ustats
    f = bare(f)
    results, start, entry = search.given_to(w, f)
    if start is None:
        return None
    stmts = [(r["_name"], r["_cmd"].partition(":")[2].split(" ")[1])
             if r.get("_op") == "file" and r.get("_cmd") else None
             for r in f.results]
    graph, sx = search.graph, search.static
    if graph.test.get(target[0]) is None:
        return None
    graph.forget()
    had = [r.get("status") for r in f.results]
    # (first as the run had it: no record where it had none, but for
    # those the way to the gate wants; then with records there)
    modes = sorted((False, True), key=lambda t: -search.umode.get(t, 0))
    if put is not None:
        # (the READ is asked once more, before what it had, and the
        # record it is given then is there)
        results = results[:put] + [{"status": "10"}] + results[put:]
        stmts = stmts[:put] + [stmts[put]] + stmts[put:]
        had = had[:put] + ["10"] + had[put:]
        modes = [True]
    # (the passes to make, those of the first list first)
    some = 1 if only == 2 else RECORDS
    base = [*before, target]
    qs = [[(t, base, some) for t in modes], [], [], [], []]
    seen, n_pass = {tuple(base)}, 0
    # What a pass turned on its way was the nearest way to what it went
    # toward, and may be what kept it from what came after: a record
    # made to say that it is the last leaves a routine at once, and
    # nothing is read after it.  Such a pass is made again with one of
    # the choices it turned left as it was, the last first, and that
    # one again with another: the ways that are nearest but for one
    # place, then but for two.
    others, n_other = [], 0
    why, ways, grown = {}, search.uways, set()
    turned = set()      # (decision, outcome, what stood against it there)
    for chain in reversed(first):
        new = [*chain, target]
        if all(graph.test.get(a[0]) is not None for a in new) \
                and len(new) <= DEEP and (True, *new) not in seen:
            seen.add((True, *new))
            for arm, nxt in zip(new, new[1:]):
                why.setdefault(arm, nxt[0])
            qs[0].insert(0, (True, new, some))
    if step:
        qs[0] = [q for q in qs[0] if len(q[1]) > 1]
    part = None
    began = time.time()
    # (a pass follows the run up to its records first: in a large
    # program that alone takes a while, so the times are a part of the
    # search's where that is more)
    one = max(PASS_SECONDS, search.seconds / 200)
    most = max(GATE_SECONDS, search.seconds / 100)
    least = max(OTHERS_LEAST, search.seconds / 100)

    def spare():
        """(passes made again have a part of the time and no more: an
        outcome has sixteen of them for each place, and in a program
        with many open those of the first few would be all that is
        done.  In a small one all passes take less than a second, and a
        part of that is nothing: so much they have in any case)"""
        return again and st["t_other"] <= OTHERS_SHARE * st["t_all"] + least

    while (any(qs) and n_pass - n_other < (passes or PASSES)
           or others and n_other < 2 * (passes or PASSES) and spare()) \
            and time.time() < began + most:
        if until is not None and time.time() > until - 0.5:
            break
        if others and n_other < 2 * (passes or PASSES) and spare() and (
                n_other < n_pass - n_other or not any(qs)
                or n_pass - n_other >= (passes or PASSES)):
            there, targets, records, let = others.pop(0)
            n_other += 1
        else:
            there, targets, records = next(q for q in qs if q).pop(0)
            let = ()
        n_pass += 1
        T.reset()
        t0 = time.time()
        try:
            m = Unroll(p, {k: list(v) for k, v in start.items()}, results,
                       entry, real, graph=graph, targets=targets,
                       z3=search.z3, there=there, records=records,
                       seconds=one, stmts=stmts, had=had, put=put, let=let)
        except solve.Unsupported:
            return None
        try:
            solve.deep(m.run, by=m.by)
        except Stop:
            pass
        except TimeoutError:
            m.why = limit(m)
        except Exception as e:      # noqa: BLE001
            m.why = f"{type(e).__name__}: {e}"
        # (an answer: the gate's outcome is had, and the run is not
        # seen to go round a loop without end after it)
        got = m.had and not m.loops
        st["passes"] += 1
        # (how the pass ended, without its numbers: counted for the log)
        kind = "an answer" if got else "".join(
            "N" if c.isdecimal() else c for c in m.why.split(":")[0])
        while "NN" in kind:
            kind = kind.replace("NN", "N")
        search.uwhy[kind] = search.uwhy.get(kind, 0) + 1
        if m.free0 is None:
            search.uwhy["(no record that does not exist was come to)"] = \
                search.uwhy.get(
                    "(no record that does not exist was come to)", 0) + 1
        st["questions"] += m.nq
        took = time.time() - t0
        st["t_pass"] += took
        # (t_pass is what counts for the search's share: some have their
        # own and take it out again.  t_all is all of it)
        st["t_all"] += took
        if let:
            st["others"] += 1
            st["t_other"] += took
        st["t_ask"] += m.t_ask
        st["choices"] += len(m.choices)
        if log:
            log(f"unroll: w{w.id or 0:04d} -> {target[0]} "
                f"{'true' if target[1] else 'false'}: pass {n_pass}"
                + (", a row of records put in" if there == ROW else
                   ", records there" if there else ", as the run")
                + (f" by way of {targets[:-1]}" if len(targets) > 1 else "")
                + (f", choices {let} left as they were" if let else "")
                + ": " + ("an answer; " if got else "") + m.why + "; "
                f"{len(m.phantoms)} records that do not exist, "
                f"{len(m.choices)} choices "
                f"({sum(1 for c in m.choices if c[4])} asked), "
                f"{m.nq} questions, {time.time() - t0:.2f} s")
        if step and not got and m.changed \
                and 0 < m.ti == len(targets) - 1 \
                and (part is None or part.loops and not m.loops):
            part = FL.child_of(p, m, given_as(m, f, put), m.answer())
            part.step, part.loops = targets[-2], m.loops
        if not got and len(let) < LETS:
            others += [(there, targets, records, (*let, k)) for k in [
                c[0] for c in m.choices if c[2] != c[3]
                and c[0] > max(let, default=-1)][:-OTHERS - 1:-1]]
        if got:
            if not m.changed:
                return None
            st["answers"] += 1
            search.umode[there] = search.umode.get(there, 0) + 1
            for arm in targets[:-1]:
                # (what gave it is tried first the next time)
                if arm not in why:
                    continue
                had = ways.setdefault(why[arm], [])
                if arm in had:
                    had.remove(arm)
                had.insert(0, arm)
            return FL.child_of(p, m, given_as(m, f, put), m.answer())
        if m.had and m.loops and m.changed:
            # (the outcome is had, and the run stays in a loop after
            # it: one to be led to its end, if that was not tried)
            d, key = search.direct, frozenset([target])
            if d is not None and key not in d.led:
                w2 = FL.child_of(p, m, given_as(m, f, put), m.answer())
                d.strays.setdefault(key, w2)
                return part
        if m.free0 is None or sx is None:
            return part             # (no READ without a record on it)
        # What was wanted and not to be had, in the order of the run: a
        # way before the gate (out of a loop, on to the gate), the
        # gate's outcome at the gate.  The first is what the next
        # passes are for; then the second.
        events = [(k, n, t, (n, way), j, core)
                  for k, n, way, t, j, core in m.failed]
        if m.missed is not None:
            events.append((m.missed[0], m.missed[1][0], m.missed[1], None,
                           m.missed[2], m.missed[3]))
        events.sort(key=lambda x: x[0])
        if m.had:
            # (round a loop after the gate: what was wanted there the
            # last time, when the run was in it for good)
            events = [e for i, e in enumerate(events) if e[2][0] is not None
                      or not any(y[1] == e[1] and y[2][0] is None
                                 for y in events[i + 1:])]
        events = events[:2]
        if m.more <= 0 and records < MOST and not only \
                and (there, records, *targets) not in grown:
            # (it had no more records to give: once more with twice as
            # many; after what else there is to try, unless nothing else
            # was in the way before they were out)
            grown.add((there, records, *targets))
            qs[1 if m.out_at is not None and not any(
                e[0] < m.out_at for e in events) else 4].append(
                    (there, targets, min(records * 2, MOST)))
        for i, (k, n, toward, want, j_, core) in enumerate(events):
            out = toward[0] is None     # (all are had: to the run's end)
            at = targets.index(toward) if toward in targets \
                else len(targets) if out else len(targets) - 1
            # (the way that was not to be had is gone toward after the
            # way that writes what it tests: that one is to be had
            # before it, as late as it can)
            then = [want] if want is not None and want[0] is not None \
                and (out or want not in targets) else []
            most_ = DEEP + OUT if out or before else DEEP
            # (what made it what it is on this pass: those decisions the
            # other way.  One that read something that does not exist yet
            # can be asked to; one that read none, after a way that
            # writes what it tests)
            made = []
            for j, place, when in m.made_under(
                    m.tests_at(j_, search.tested, n), j_, search.tested,
                    search.above_of, MADE) if FL.UNMADE else ():
                d, c, went = m.trail[j] if j < j_ else (n, None, None)
                turn = [(d, not went)] if j < j_ else []
                if turn and (d == n or turn[0] in targets and not out
                             or graph.test.get(d) is None):
                    continue
                if place is None:
                    if not known(c):
                        made.append((at, [], turn))
                    continue
                # (a place that was copied from: before the copy was
                # made, and so before those ways of the row that were
                # gone by then right before it)
                early = min(at, sum(p < when - 1 for p in m.had_at)) \
                    if when < j else at
                made += [(early, [arm], turn) for arm in sx.writing((place,))[
                    :WRITERS] if (out or arm not in targets) and arm[0] != d
                    and graph.test.get(arm[0]) is not None]
            # (what stood against it, as the solver says: the last of
            # those decisions the other way, before anything else.  A
            # record whose kind was let be what it was is one of the
            # kind that the outcome wants.  Where that was done for the
            # same and it is not to be had all the same, once more is
            # no better than the rest: it comes after that)
            stand = [x for x in core if graph.test.get(x[0]) is not None
                     and (x[0] != n or then)][:AGAINST]
            for x in reversed(stand):
                new = targets[:at] + [x] + then + targets[at:]
                if (there, *new) not in seen and len(new) <= most_ + OUT:
                    seen.add((there, *new))
                    if (n, toward, x) in turned:
                        qs[3].append((there, new, records))
                    else:
                        turned.add((n, toward, x))
                        qs[0].insert(0, (there, new, records))
            for early, first, lead in made:
                new = targets[:early] + first + targets[early:at] + lead \
                    + then + targets[at:]
                lead = first + lead
                mode = ROW if put is not None and early < at else there
                if (mode, *new) not in seen and len(new) <= most_:
                    seen.add((mode, *new))
                    qs[1 if len(lead) == 1 else 3].append(
                        (mode, new, records))
            known_ = [a for a in ways.get(n, ())]
            # (those that put a fixed value there that does not make it
            # go so come last)
            way = (want or toward)[1]
            arms_ = sorted(sx.set_arms(n), key=lambda a:
                           sx.fits(n, way, a) is False)
            for arm in known_ + [a for a in arms_[:WRITERS]
                                 if a not in known_]:
                if arm in targets and not out \
                        or graph.test.get(arm[0]) is None:
                    continue
                for j, mid in enumerate([then, []] if then else [[]]):
                    new = targets[:at] + [arm] + mid + targets[at:]
                    if (there, *new) not in seen and len(new) <= most_:
                        seen.add((there, *new))
                        why.setdefault(arm, n)
                        qs[1 if arm in known_ and not j else 2 if i == 0
                           and there and not j else 3].append(
                               (there, new, records))
    return part
