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
import time

import terms as T
from terms import known
import follow as FL
import solve

INF = 10 ** 9
RECORDS = 24            # records that do not exist, a pass
MOST = 4096             # ... where those were too few: twice as many
#                         each time, up to this
ASKED = 600             # questions, a pass
ARRIVALS = 6            # times the gate is come to and not turned, a pass
AGAIN = 40              # times round a loop that is to be left and is not
PASSES = 8              # passes for one gate from one run
GATE_SECONDS = 3.0      # ... and their time, at least
WRITERS = 4             # ways that write what a decision tests, tried for it
DEEP = 5                # outcomes gone toward in a row, the gate with them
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
            elif n == stop or n == avoid or fwd and n in self.backs:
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


class Stop(Exception):
    pass


class Unroll(FL.Follow):
    """One witness's run, followed past the records it was given toward
    outcomes in a row: the last is the gate, those before it ways that
    write what the gate (or a decision on the way to it) tests (see the
    module)."""

    def __init__(self, program, start, results, entry=(), real=None, *,
                 graph, targets, z3, there=True, records=RECORDS,
                 seconds=PASS_SECONDS, stmts=(), had=(), put=None):
        self.stmts = stmts          # what each result was for: (file,
        #                             statement), or None for a call
        self.status_of = had        # the status each result had, or None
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
        self.missed = None          # (choices made, outcome) come to, not turned
        self.failed = []            # (choices made, decision, way, outcome
        #                              gone toward) wanted and not to be had
        self.changed = set()
        self.phantoms = []          # (first status byte, first record byte, n)
        self.why = "the run ended"
        self.until_ = time.time() + seconds
        self.pinned, self.limited, self.zfree = set(), set(), set()
        self.conv = None
        self.kept = []              # the path's conditions, for the solver
        super().__init__(program, start, results, entry, real)
        self.by = self.until_       # (Follow.along: also up to the records)

    # .................................................. what it is given

    def given(self, m, s, x):
        """What the run was given, as long as it is for the statement
        that asks: once the run is another (a record where there was
        none), what is left was for other statements, and nothing is
        given from there on but records that do not exist yet."""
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
                self.nres < self.put or self.nres > self.put and not none)
        elif self.as_given and (over or none):
            # Up to here the inputs were taken as what they are: the
            # run is the witness's, nothing of it is asked for, and it
            # is followed much faster so.  From the first READ without
            # a record on (or where what it was given ends) they are
            # unknown too.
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
        got = super().no_record(m, s, file, k)
        if got is not None:
            self.phantoms.append((st[0].a[0], *got))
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

    def zs(self):
        if self.conv is None:
            z3 = self.z3
            self.conv = T.ToZ3(z3, z3.Context())
            self.solver = z3.Solver(ctx=self.conv.ctx)
            self.solver.set("timeout", 1500)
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
        for i in self.inputs_of(c):
            if i < self.free0:
                if i not in self.pinned:
                    self.pinned.add(i)
                    out.append(self.zvar(i) == self.conc[i])
            else:
                self.zfree.add(i)
                x = self.lim.get(i)
                if x is None:
                    x = self.soft.get(i)    # (digits, in a number)
                if x is not None and id(x) not in self.limited:
                    self.limited.add(id(x))
                    for j in self.inputs_of(x):
                        self.zfree.add(j)
                    out.append(self.zc(x))
        if out:
            s.add(*out)

    def must(self, c, v=True, n=None):
        if known(c):
            return
        self.pc.append((c, bool(v), n, len(self.trail) - 1))
        if self.free0 is not None and max(self.inputs_of(c), default=-1) \
                >= self.free0:
            s = self.zs()
            self.around(c)
            b = self.z3.Bool(f"c{len(self.pc) - 1}", self.conv.ctx)
            s.add(self.z3.Implies(b, self.zc(c if v else T.inv(c))))
            self.kept.append(b)

    def repair(self, goal):
        """Inputs that do not exist yet with which `goal` holds and the
        path so far is kept: the values beside them become those.  Only
        the inputs the goal reads are changed where that is enough."""
        if known(goal):
            return bool(goal)
        if self.ev(goal):
            return True
        own = self.inputs_of(goal)
        if self.free0 is None or max(own, default=-1) < self.free0:
            return False
        z3, s = self.z3, self.zs()
        t0 = time.time()
        self.nq += 1
        self.around(goal)
        zg = self.zc(goal)
        free = {i for i in own if i >= self.free0}
        s.push()
        try:
            s.add(zg)
            s.push()
            s.add(*[self.zvar(i) == self.conc[i] for i in self.zfree - free])
            r = str(s.check(*self.kept))
            if r != "sat":
                s.pop()
                self.nq += 1
                r = str(s.check(*self.kept))
                if r != "sat":
                    return False
                model = s.model()
            else:
                model = s.model()
                s.pop()
            new = {}
            for i in self.zfree:
                v = model.eval(self.zvar(i), model_completion=True).as_long()
                if v != self.conc[i]:
                    new[i] = v
        finally:
            s.pop()
            self.t_ask += time.time() - t0
        self.conc.update(new)
        self.changed |= set(new)
        base = self.base_id
        self.val = {k: v for k, v in self.val.items() if k < base}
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
        self.missed = (len(self.choices), self.target)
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
        if known(c) or max(self.inputs_of(c), default=-1) < self.free0:
            # (nothing to choose: but a way that would have been chosen
            # and is not to be had is what the next pass begins with)
            if keep is False:
                if len(self.failed) < 8:
                    self.failed.append((k, n, not v, self.target))
                self.again[n, v] = self.again.get((n, v), 0) + 1
                if self.again[n, v] > AGAIN:
                    self.why = f"a loop is not left at decision {n}"
                    self.loops = True
                    raise Stop
            if keep is None or keep is False and dv >= INF:
                self.why = f"decision {self.target[0]} is not come to " \
                    f"from decision {n}"
                raise Stop
            return
        if self.nq >= ASKED:
            self.why = "too many questions"
            raise Stop
        if keep is None:
            self.why = f"decision {self.target[0]} is not come to from " \
                f"decision {n}"
            raise Stop
        went = v
        if not keep:
            if self.repair(T.inv(c) if v else c):
                went = not v
            else:
                self.failed.append((k, n, not v, self.target))
                if dv >= INF:
                    self.why = f"no way on at decision {n}"
                    raise Stop
        self.choices.append((k, n, went, v, not keep,
                             do if went == v else dv))

    def steer_file(self, x, good, exc, s):
        if self.free0 is None:
            return
        n = x.get("id", -1)
        if n is not None and n >= 0 and n == self.target[0] \
                and not known(exc):
            if self.arrive(exc if self.target[1] else T.inv(exc), True):
                return
        if known(good) or max(self.inputs_of(good), default=-1) < self.free0:
            return
        g = self.graph
        ok, on = g.farm.get(id(x), (None, None))
        k = len(self.choices)
        if self.nq >= ASKED:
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
        if keep is False:
            goal = (exc if not known(exc) else T.inv(good)) if is_ok else good
            if self.repair(goal):
                went = not is_ok
            else:
                self.failed.append((k, n, not is_ok, self.target))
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


def unroll(search, w, f, real, target, log=None, until=None, put=None):
    """The run of w followed toward `target` (decision, way) past its
    records.  Gives the witness to run, or None; search.ustats counts.

    put: the number, among the things the run was given, of a READ.  A
    record that does not exist is put in before the one that READ had,
    and the run is followed from there toward the target with what it
    was given after it as it was: a program asks for a record of
    another kind in the middle of what it reads, not only at the end.

    The first pass goes toward the gate alone.  A pass that does not
    have it says what was wanted and not to be had: the gate's outcome
    at the gate, or a way at a decision before it (out of a loop, on to
    the gate) that does not depend on what does not exist yet.  The
    ways right under which something is written that such a decision
    tests (Static.set_arms) are then gone toward first, one in each
    further pass, and after it toward what was gone toward before."""
    g, p = search.g, search.p
    st = search.ustats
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
    qs = [[(t, [target], RECORDS) for t in modes], [], [], [], []]
    seen, n_pass = {(target,)}, 0
    why, ways, grown = {}, search.uways, set()
    began = time.time()
    # (a pass follows the run up to its records first: in a large
    # program that alone takes a while, so the times are a part of the
    # search's where that is more)
    one = max(PASS_SECONDS, search.seconds / 200)
    most = max(GATE_SECONDS, search.seconds / 100)
    while any(qs) and n_pass < PASSES and time.time() < began + most:
        if until is not None and time.time() > until - 0.5:
            break
        there, targets, records = next(q for q in qs if q).pop(0)
        n_pass += 1
        T.reset()
        t0 = time.time()
        try:
            m = Unroll(p, {k: list(v) for k, v in start.items()}, results,
                       entry, real, graph=graph, targets=targets,
                       z3=search.z3, there=there, records=records,
                       seconds=one, stmts=stmts, had=had, put=put)
        except solve.Unsupported:
            return None
        try:
            solve.deep(m.run)
        except Stop:
            pass
        except Exception as e:      # noqa: BLE001
            m.why = f"{type(e).__name__}: {e}"
        # (an answer: the gate's outcome is had, and the run is not
        # seen to go round a loop without end after it)
        got = m.had and not m.loops
        st["passes"] += 1
        # (how the pass ended, without its numbers: counted for the log)
        kind = "an answer" if got else "".join(
            "N" if c.isdigit() else c for c in m.why.split(":")[0])
        while "NN" in kind:
            kind = kind.replace("NN", "N")
        search.uwhy[kind] = search.uwhy.get(kind, 0) + 1
        if m.free0 is None:
            search.uwhy["(no record that does not exist was come to)"] = \
                search.uwhy.get(
                    "(no record that does not exist was come to)", 0) + 1
        st["questions"] += m.nq
        st["t_pass"] += time.time() - t0
        st["t_ask"] += m.t_ask
        st["choices"] += len(m.choices)
        if log:
            log(f"unroll: w{w.id or 0:04d} -> {target[0]} "
                f"{'true' if target[1] else 'false'}: pass {n_pass}"
                + (", records there" if there else ", as the run")
                + (f" by way of {targets[:-1]}" if len(targets) > 1 else "")
                + ": " + ("an answer; " if got else "") + m.why + "; "
                f"{len(m.phantoms)} records that do not exist, "
                f"{len(m.choices)} choices "
                f"({sum(1 for c in m.choices if c[4])} asked), "
                f"{m.nq} questions, {time.time() - t0:.2f} s")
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
            f2 = f
            if m.cut is not None or put is not None:
                f2 = f.clone()
                f2.id = f.id
                if put is not None:
                    f2.results = f.results[:put] + [{}] + f.results[put:]
                if m.cut is not None:
                    f2.results = f2.results[:m.cut]
            return FL.child_of(p, m, f2, m.answer())
        if m.free0 is None or sx is None:
            return None             # (no READ without a record on it)
        # What was wanted and not to be had, in the order of the run: a
        # way before the gate (out of a loop, on to the gate), the
        # gate's outcome at the gate.  The first is what the next
        # passes are for; then the second.
        events = [(k, n, t, (n, way)) for k, n, way, t in m.failed]
        if m.missed is not None:
            events.append((m.missed[0], m.missed[1][0], m.missed[1], None))
        events.sort(key=lambda x: x[0])
        events = events[:2]
        if m.more <= 0 and records < MOST \
                and (there, records, *targets) not in grown:
            # (it had no more records to give: once more with twice as
            # many; after what else there is to try, unless nothing else
            # was in the way before they were out)
            grown.add((there, records, *targets))
            qs[1 if m.out_at is not None and not any(
                e[0] < m.out_at for e in events) else 4].append(
                    (there, targets, min(records * 2, MOST)))
        for i, (k, n, toward, want) in enumerate(events):
            at = targets.index(toward) if toward in targets \
                else len(targets) - 1
            # (the way that was not to be had is gone toward after the
            # way that writes what it tests: that one is to be had
            # before it, as late as it can)
            then = [want] if want is not None and want not in targets \
                and want[0] is not None else []
            known_ = [a for a in ways.get(n, ())]
            for arm in known_ + [a for a in sx.set_arms(n)[:WRITERS]
                                 if a not in known_]:
                if arm in targets or graph.test.get(arm[0]) is None:
                    continue
                for j, mid in enumerate([then, []] if then else [[]]):
                    new = targets[:at] + [arm] + mid + targets[at:]
                    if (there, *new) not in seen and len(new) <= DEEP:
                        seen.add((there, *new))
                        why.setdefault(arm, n)
                        qs[1 if arm in known_ and not j else 2 if i == 0
                           and there and not j else 3].append(
                               (there, new, records))
    return None
