"""A measurement, not a search: runs followed with what each call into
code that is not counted ANSWERS as their inputs.

--skip-paragraphs / --goal-lines say which code is the program's own
(counted).  A request is one PERFORM, in counted code, of a range that
is not: nothing else is known of what such a routine is.  Inside it
the run's inputs are taken as what they are (no terms, no conditions).
When it returns, every item it may write (direct.py's
Static.range_writes) that counted paragraphs read is an input of its
own, with the value the run has there: what this request answered.
The counted decisions of the run are then conditions on answers, and
are asked as follow.py asks (flips()).

No tape is made of the answers here.  The measurement says, for a few
witnesses: how many of the open counted outcomes can be asked, and
how many have an answer, with tape bytes as the inputs (follow.py as
it is) and with answers as the inputs; and what following and asking
cost.  Where a run goes on long after its input ended the first
number is small whatever is done, and the second says what a search
that asks in terms of requests would have to work with.

    witgen.py ... --answers N [--from WITNESSES.jsonl]

--method requests is the search made of this (requests()): see there.
An answer is made a tape by going through the routine of its request
by itself (Routine, realize(), Chain).
"""
from __future__ import annotations

import time

import follow as FL
import kept
import solve
import terms as T
import unroll as U

TRIES = 3               # times an outcome's answer is made a tape
PARTS = 12              # requests an answer may name, at most
LEAST = 0.15            # of a turn's time, for the search that finds less
# is an answer made a tape by going through the routine of its request
# by itself (realize())?  (False: as it was before that, by gives(),
# put_toward() and the records kept for the arms they were made for)
GATE = True
PATHS = 48              # times the routine of one request is gone through
#                         for one answer
STEPS = 100_000         # ... statements, each time
GATE_SECONDS = 4.0      # ... and the time for all of them
SOLVED = 3              # tapes of one answer of one request that are run
# outcomes whose answers are put in one tape, the first time: twice as many
# after a run that took them all, half as many after one that took less than
# half; and at most
TOGETHER = 8
AT_ONCE = 64
VAIN = 3                # ... and those one after the other that are not had
EACH = 0.25, 4.0        # seconds for one more answer in a tape: as many as a
#                         run takes, at least and at most
FIRST = 1.0             # ... for the first (what takes longer is asked for by
#                         itself after that)
BACK = 2                # requests before the one asked that are gone
#                         through with it
# are the requests of a run after the end of its input given records
# one after the other, each by its routine (Chain)?  (False: the whole
# run is, by unroll.Relight: Search.lengthened)
CHAIN = True
TO_THE_END = 10.0       # a run that is followed is asked about at least so
#                         long, whatever its turn has left (see go())
CHAIN_SECONDS = 20.0    # the time for the requests of one run, at most
#                         (a fifteenth of the search's, where that is more)
LIKED = 48              # times the solver is asked what stands against
#                         the inputs being what they are, for one answer
FAR = 10 ** 9
HERE = "the place in the tape"      # (in a Routine's storage)


class Answers(FL.Follow):
    iface: dict = {}                # (from, thru) -> [(record, from, to)]
    fids: dict = {}                 # ... -> the items those are
    iface_all: dict = {}            # ... -> all it may write that counted
    #                                 paragraphs read: [(record, from, to)]

    def __init__(self, *a, **k):
        self.inreq, self.nreq = 0, 0
        self.req_of = []            # request -> (its range, decisions so far)
        self.req_at = []            # ... -> (decisions before it, after it)
        self.req_in = []            # ... -> (its PERFORM, storage when it was
        #                             performed, results given before it,
        #                             ... and when it returned, storage
        #                             when it returned)
        self.req_ans = []           # ... -> [(first byte of an answer, its
        #                             record, from, size)]
        self.req_mem = {}           # (see had())
        self.t_req = 0.0
        self.given_bytes = 0
        self.other_bytes = 0        # ... of them, other than before it
        super().__init__(*a, **k)

    def once(self, x, s, jumps):
        rng = (x["from"], x.get("thru") or x["from"]) if "from" in x else None
        if rng is None or self.inreq or rng not in self.iface:
            return super().once(x, s, jumps)
        was = self.as_given
        self.inreq, self.as_given = 1, True
        n0 = len(self.trail)
        t0 = time.time()
        # (the storage as it is now is kept: what is written from here
        # on is written to a copy, State.fork)
        self.req_in.append((x, s.fork(s.guard) if GATE else None, self.nres))
        try:
            s = super().once(x, s, jumps)
        finally:
            self.inreq, self.as_given = 0, was
            self.t_req += time.time() - t0
            self.req_in[-1] += (self.nres, s.fork(s.guard)
                                if GATE and s is not None else None)
        k = self.nreq
        self.nreq += 1
        self.req_of.append((rng, len(self.trail)))
        self.req_at.append((n0, len(self.trail)))
        self.req_ans.append([])
        if s is not None and not was:
            for (base, lo, hi), fid in zip(self.iface[rng], self.fids[rng]):
                try:
                    cur = s.read(base, lo, hi - lo)
                    vals = [b if isinstance(b, int) else self.ev(b)
                            for b in cur]
                except (KeyError, solve.Unsupported):
                    continue        # (not in this run's storage)
                if GATE:
                    try:
                        was = self.req_in[k][1].read(base, lo, hi - lo)
                        self.other_bytes += sum(
                            1 for a, b in zip(was, vals)
                            if (a if isinstance(a, int) else self.ev(a)) != b)
                    except (KeyError, solve.Unsupported):
                        pass
                self.req_ans[k].append((len(self.what), base, lo, len(vals)))
                new = self.fresh((("ans", k), (base, lo)), vals)
                s.write(base, lo, new)
                self.given_bytes += len(new)
                # (a number holds digits, as what a record gives does)
                self.numerals(self.p.fields[fid], new)
        return s


class Routine(FL.Follow):
    """One request by itself: its routine gone through from the storage
    the run had when it performed it, with a tape of its own from there
    on.  Of that tape the results from `lo` to `hi` are its inputs,
    every byte of them: the status and the record of a READ, what a
    CALL or an ACCEPT gives; one that has nothing is a record that does
    not exist (Follow.no_record).  The others are what they are.

    every: every way through the routine at once, as solve.py goes
    (both sides of a decision, a file statement's three, joined again;
    a loop whose end depends on an input as often as solve.py lets it).
    Else it goes as the values of its inputs say, like any followed
    run.  Nothing of the routine is taken to be known but its
    statements: where it is in the tape is kept in storage with the
    rest (HERE), so that two ways that have read more and less are
    given what the tape has for each."""

    def __init__(self, program, start, results, first, lo, hi, every):
        start[HERE] = [0]
        super().__init__(program, start, ())
        self.tape_ = results        # the tape from the request's first on
        self.first_ = first         # ... the number of that result in it
        self.open_at = (lo, hi)
        self.every_way = every
        self.merging = 1 if every else 0
        self.given_as = {}          # (result, what of it) -> its bytes
        self.loose = set()          # the input bytes that are not given
        self.reads_ = []            # (on which ways, which result, the first
        #                             byte of its status) of each READ
        self.blank = False          # see given_at()

    def item(self, x, s, jumps):
        if self.steps >= STEPS:
            raise U.Stop
        return super().item(x, s, jumps)

    def fresh(self, what, data):
        # (a result is the same bytes whichever way comes to it)
        got = self.given_as.get(what)
        if got is None or len(got) != len(data):
            k = len(self.what)
            got = self.given_as[what] = super().fresh(what, data)
            if not self.as_given:
                self.loose.update(range(k, k + len(data)))
        return got

    def given(self, m, s, x):
        at = s.read(HERE, 0, 1)[0]
        if isinstance(at, int):
            return self.given_at(at, m, s, x)
        # ways that have read more and less: each is given its own
        out, st = None, None
        ways = solve.leaves(at)
        if ways is None:
            raise solve.Unsupported("the place in the tape")
        for v in sorted(ways):
            here = T.eq(at, v)
            g = T.both(s.guard, here)
            if g is False:
                continue
            t = self.given_at(v, m, s.fork(g), x)
            st = m.status if st is None or m.status is None else [
                T.pick(here, a, b) for a, b in zip(m.status, st)]
            out = solve.join(out, t)
        m.status = st
        return out

    def given_at(self, v, m, s, x):
        self.results = iter(self.tape_[v:v + 1])
        self.nres = self.first_ + v
        self.as_given = not self.open_at[0] <= v < self.open_at[1]
        on = s.guard
        f = x.get("file")
        if self.blank and not self.as_given and f and x["stmt"] == "READ" \
                and f["area"] is not None and v < len(self.tape_) \
                and f"#{f['area']}" not in self.tape_[v]:
            # (a record that does not exist, and of which nothing is
            # said: blank, not what the last record read was)
            size = min(f["max"], self.p.sizes[f["area"]]) \
                or self.p.sizes[f["area"]]
            self.tape_[v] = {**self.tape_[v],
                             f"#{f['area']}": {"hex": "20" * size}}
        s = super().given(m, s, x)
        if x.get("file") and x["stmt"] == "READ":
            self.reads_.append((on, v, m.status[0]))
        s.write(HERE, 0, [v + 1])
        return s

    def file(self, x, s, jumps):
        if self.every_way:
            return solve.Machine.file(self, x, s, jumps)
        return super().file(x, s, jumps)

    def settle(self, s):
        if self.every_way:
            solve.Machine.settle(self, s)


def with_answers(ma, roots, over):
    """What terms of a followed run are worth when some of its input
    bytes are other than they were (over: byte -> value): {node:
    value}, of the roots and of what in them reads one of those."""
    lo, hi = min(over), max(over)
    val, seen, stack = {}, {}, [r for r in roots if type(r) is T.N]
    while stack:
        n = stack.pop()
        if n.id in seen or n.id in val:
            continue
        if n.op == "var":
            if n.a[0] not in over:
                val[n.id] = ma.conc[n.a[0]]
                continue
        else:
            a, b = ma.span(n)
            if b < lo or a > hi:
                val[n.id] = ma.ev(n)
                continue
        seen[n.id] = n
        stack.extend(T._args(n))

    def g(x):
        return val[x.id] if type(x) is T.N else x
    for i in sorted(seen):
        n = seen[i]
        val[i] = over[n.a[0]] if n.op == "var" else FL.node_value(n, g)
    return val


def moved(at, n):
    """A place in the tape (a number, or one of several: Routine) n
    results further on"""
    if isinstance(at, int):
        return at + n
    c, x, y = at.a
    return T.pick(c, moved(x, n), moved(y, n))


def had(ma, state):
    """The storage of a followed run at some time, as the run had it
    (every byte a number).  What is the same in two such is the same
    list: see between()."""
    out, done = {}, ma.req_mem
    for base, m in state.mem.items():
        got = done.get(id(m))
        if got is None:
            got = done[id(m)] = (m, m if all(
                type(b) is int for b in m) else [
                b if type(b) is int else ma.ev(b) & 255 for b in m])
        out[base] = got[1]
    return out


def between(was, now):
    """What is other in storage than it was: [(record, from, bytes)]"""
    out = []
    for base, b in now.items():
        a = was.get(base)
        if a is None or a is b or a == b:
            continue
        i, n = 0, len(b)
        while i < n:
            if a[i] == b[i]:
                i += 1
                continue
            j = i
            while j < n and a[j] != b[j]:
                j += 1
            out.append((base, i, b[i:j]))
            i = j
    return out


def gone_through(search, steps, mem, tape, first, lo, hi, every, by,
                 blank=False):
    """Requests of a run that follow each other, gone through by
    themselves (Routine) from the storage `mem` with the tape from
    result `first` on.  steps: for each (its PERFORM, what the run had
    in storage when it performed it that it did not have when the
    request before returned: [(record, from, bytes)], how many results
    the run was given between the two, the answers of the request:
    [(first byte, record, from, size)]); blank: see Routine.given_at.
    Gives (the machine, the state
    the last returns with or None, how it ended where it did not
    return, for each request {byte of an answer: what it returns
    there}, for each where in the tape it returned)."""
    from witgen import Witness
    g, p = search.g, search.p
    w = Witness()
    w.results = tape[first:]
    # (the tape as the machine takes it: Search.given_to)
    mr = Routine(p, dict(mem), [
        {**r.get("fields", {}), "return_code": r.get("return_code", 0),
         **{a: r[a] for a in ("status", "value", "hex") if a in r}}
        for r in g.answers(w)], first, lo, hi, every)
    mr.deadline, mr.blank = by, blank
    out, why, rets, ends = mr.s0, None, [], []
    try:
        for x, wrote, skip, ans in steps:
            for base, at, bs in wrote:
                out.write(base, at, bs)
            if skip:
                out.write(HERE, 0, [moved(out.read(HERE, 0, 1)[0], skip)])
            out = mr.once(x, out, {})
            if out is None:
                break
            got = {}
            for i0, base, at, size in ans:
                try:
                    for j, b in enumerate(out.read(base, at, size)):
                        got[i0 + j] = b
                except (KeyError, solve.Unsupported):
                    pass
            rets.append(got)
            ends.append(out.read(HERE, 0, 1)[0])
    except (U.Stop, TimeoutError):
        out, why = None, "gate_long"
    except (FL.Departed, solve.Unsupported, solve.Split, KeyError,
            IndexError):
        out, why = None, "gate_not_followed"
    if out is not None and any(a.endswith("loop") for a in mr.unknown):
        why = "gate_loops"          # (some ways were left: solve.LOOPS)
    return mr, out, why, rets, ends


class Told(T.ToZ3):
    """(T.ToZ3 that keeps what it was told)"""

    def __init__(self, z3, ctx):
        super().__init__(z3, ctx)
        self.told = []

    def add(self, roots):
        self.told += [r for r in roots if type(r) is T.N]
        return super().add(roots)


def solved(z3, mr, out, hard, note=lambda *a: None, by=None):
    """Inputs of a routine gone through with which it returns and what
    is wanted holds: {input byte: value}, or None.  hard(to Z3): what
    is wanted, as Z3 conditions, and what is wanted as far as it goes.
    The inputs are what they are as far as that goes (the solver says
    which records stand against it, then which bytes of those: only
    they change; then which statuses); then what is only wanted as
    far as it goes is let go; and numbers hold digits as far as that
    goes (Follow.numerals).  by: the time it is to be had by."""
    conds = [out.guard] + [c if v else T.inv(c) for c, v, *_ in mr.pc]
    if any(c is False for c in conds):
        return None
    free = sorted(mr.loose)
    lims = {}
    for i in free:
        c = mr.lim.get(i)
        if c is not None:
            lims[id(c)] = c
    conv = Told(z3, T.workspace(z3))
    ctx = conv.ctx
    roots = [c for c in (*conds, *lims.values()) if type(c) is T.N]
    conv.add(roots)
    sv = z3.Solver(ctx=ctx)
    sv.set("timeout", 2000)
    sv.set("solve_eqs.context_solve", False)
    sv.set("core.minimize", True)
    must, may = hard(conv)
    for c in (*must, *[conv.one(c, "t") for c in roots]):
        sv.add(c)

    def zv(i):
        if i not in conv.vars:
            conv.add([T.var(i)])
        return conv.vars[i]
    # An input byte that the routine reads as a digit holds a digit,
    # as far as that goes (and the one it reads the sign of a number
    # from, a digit or a digit with the sign): the runtime reads
    # nothing else as the model does.  (Follow.numerals says so of
    # the numbers of a record; this of a record that is moved to
    # where its numbers are.)
    digits, signs = set(), set()
    for n in T.cone(conv.told):
        x = n.a[0] if n.op in ("digit", "within") else None
        if type(x) is T.N and x.op == "var" and x.a[0] in mr.loose:
            if n.op == "digit":
                digits.add(x.a[0])
            elif n.a[1] == ((0x70, 0x79),):
                signs.add(x.a[0])
    for i in digits | signs:
        if i not in mr.soft:
            mr.soft[i] = T.within(T.var(i), ((48, 57), (0x70, 0x79))
                                  if i in signs else ((48, 57),))
    slots, liked = {}, {}
    for i, c in enumerate(may):
        b = liked[f"k{i}"] = z3.Bool(f"k{i}", ctx)
        sv.add(z3.Implies(b, c))
    for i in free:
        r, what = mr.what[i][:2]
        slots.setdefault(("s" if what == "status" else "u") + str(r),
                         []).append(i)
    for a, ids in slots.items():
        b = liked[a] = z3.Bool(a, ctx)
        sv.add(z3.Implies(b, z3.And(*[zv(i) == mr.conc[i] for i in ids],
                                    z3.BoolVal(True, ctx))))
        soft = {id(c): c for c in (mr.soft.get(i) for i in ids)
                if c is not None}
        if soft:
            conv.add(list(soft.values()))
            b = liked["d" + a[1:]] = z3.Bool("d" + a[1:], ctx)
            sv.add(z3.Implies(b, z3.And(*[conv.one(c, "t")
                                          for c in soft.values()],
                                        z3.BoolVal(True, ctx))))
    comp, first = FL.Computed(z3, conv, [*conv.told, *roots]), True
    for _ in range(FL.TOLD):
        new = asked_for(z3, mr, sv, liked, slots, zv, note, by)
        if new is None:
            return None
        say = comp.wrong(sv.model(), mr, new)
        if not say:
            return new
        # (what the runtime computes for that answer is another result
        # than the solver took: it is told, and asked again)
        note("gate_computed")
        sv.add(*say, *(comp.usual() if first else ()))
        first = False
    return None


def asked_for(z3, mr, sv, liked, slots, zv, note, by=None):
    """(solved(): the question, and what is let go until it has an
    answer: half the time it has for what stands against it one by
    one, and then more at once)"""
    ctx, free = sv.ctx, sorted(mr.loose)
    r, now = "unsat", time.time()
    by = now + LIKED if by is None else by
    if now > by:
        note("gate_out_of_time")
        return None

    def in_time():
        sv.set("timeout", max(50, min(2000, int((by - time.time()) * 1000))))
    for i in range(LIKED):
        if i and time.time() > (now + by) / 2:
            break
        note("gate_asked")
        in_time()
        r = str(sv.check(*liked.values()))
        if r != "unsat":
            break
        core = {str(b) for b in sv.unsat_core()}
        if not core:
            return None             # (not to be had at all)
        # (what is let go first: the bytes of records, then statuses,
        # then what is wanted as far as it goes, then the digits)
        for kind in ("ub", "s", "k", "d"):
            some = [a for a in core if a[0] in kind]
            if some:
                break
        for a in some:
            del liked[a]
            if a[0] == "u":
                for i in slots[a]:
                    b = liked[f"b{i}"] = z3.Bool(f"b{i}", ctx)
                    sv.add(z3.Implies(b, zv(i) == mr.conc[i]))
    if r == "unsat":
        # (too many times: the records that stood against it may hold
        # anything, then all records, then nothing of this is said)
        note("gate_liked_out")
        for keep in ("usdk", "sd", ""):
            note("gate_asked")
            in_time()
            r = str(sv.check(*[b for a, b in liked.items() if a[0] in keep]))
            if r != "unsat":
                break
    if r != "sat":
        if r != "unsat":
            note("gate_solver_time")    # (2 s were not enough for it)
        return None
    model, new = sv.model(), {}
    for i in free:
        v = model.eval(zv(i))
        if z3.is_bv_value(v) and v.as_long() != mr.conc[i]:
            new[i] = v.as_long()
    return new


def realize(search, ma, f, tape, k, wants, until, note=lambda *a: None,
            kept=(), grown=0):
    """The value gate: tapes on which request k of a followed run
    returns what is wanted, one after the other as they are found.

    ma: the run followed with answers as inputs (Answers); f: the run
    as it was given; tape: its results, or those results as an earlier
    call left them; wants: conditions on the answers of request k (ma's
    bytes of them), every other input of ma being what it was; kept:
    such conditions that are to hold as far as that goes (those of the
    run before a decision: with another answer it may go another way
    before it comes there, as an answer of Asker.exact may); grown: the
    results that calls for this same request put in before.

    Only the routine of the request is gone through (Routine), from the
    storage the run had when it performed it, and what it returns in
    the items of the answers are terms over its inputs.  They are put
    in the place of the answers in what is wanted, and the solver is
    asked for inputs with which that holds and the routine returns
    (solved()).  Its answer is a tape: the results the routine reads
    changed, the others as they were.

    First the routine goes as the run went, with all it was given as
    inputs: the same way with other bytes.  Then every way at once
    (see Routine), with a few results of the tape as inputs and the
    rest as it is: the n results from result c of the request on
    themselves, or n results that do not exist put in before result c
    (records more; what was there comes after them as it was), for
    n = 1, 2, 4, 8 and every c the request came to, the last first
    (most of what the run did kept).  Which way the routine goes then,
    how many of the results it reads and what they hold is the solver's
    answer; what is put in and not read is not in the tape.  So few
    records before many, and nothing is taken to be known of the
    routine: not that it reads, not how many records, not which of
    them it returns.

    A routine may return what it holds from before: a record that an
    earlier request read and kept.  So the same is done from the
    request before this one, and the one before that (BACK of them):
    those requests are gone through one after the other, each from the
    storage the one before it returns with, but for what the run had
    changed between the two (the program's own code: between()), which
    is what the run had; the earlier ones are to return what they
    returned in the run as far as that goes, so that the program's own
    code between them goes as it went.  The results that are inputs
    are among those of the first of them.

    The model is another reading of the program: whether a tape does
    what is wanted is for its real run to say.

    Bounds: PATHS times through the routines, of STEPS statements
    each, GATE_SECONDS for one call, BACK requests before the one
    asked; a loop of a routine whose end depends on the inputs is gone
    round as often as solve.py goes (LOOPS).  note() is told when one
    is come to (gate_out_of_paths, gate_long, gate_out_of_time,
    gate_loops)."""
    g, p, z3 = search.g, search.p, search.z3
    wants = [c for c in wants if c is not True]
    if None in ma.req_in[k][1:5:3] or not ma.req_ans[k] or not wants \
            or any(type(c) is not T.N for c in wants):
        return
    mine = {i0 + j for i0, _, _, size in ma.req_ans[k] for j in range(size)}
    kept = [c for c in kept if type(c) is T.N]
    read = set()                    # the bytes of the answers that are asked
    for c in (*wants, *kept):
        read |= ma.inputs_of(c) & mine
    if not read:
        return
    lo, hi = min(read), max(read)
    t_end = min(until, time.time() + GATE_SECONDS)
    left, seen = PATHS, set()
    def storage(j, after=0):
        return had(ma, ma.req_in[j][4 if after else 1])

    def steps(j):
        out = [(ma.req_in[j][0], (), 0, ma.req_ans[j])]
        for i in range(j + 1, k + 1):
            out.append((ma.req_in[i][0], between(storage(i - 1, 1),
                                                 storage(i)),
                        ma.req_in[i][2] - ma.req_in[i - 1][3],
                        ma.req_ans[i]))
        return out

    def tapes():
        back = [k]
        while len(back) <= BACK and back[-1] > 0 \
                and None not in ma.req_in[back[-1] - 1][1:5:3]:
            back.append(back[-1] - 1)
        def of(j):
            first, last = ma.req_in[j][2:4]
            return first, last - first + (grown if j == k else 0)

        def put(j, n, c):
            at = of(j)[0] + c
            return (j, tape[:at] + [{}] * n + tape[at:], c, c + n, True,
                    (k - j, n, of(j)[1] - c, True))
        # (what did for the last request of that routine is tried first)
        way = did.get(rng)
        if way and k - way[0] in back and 0 <= of(k - way[0])[1] - way[2]:
            j, n, c = k - way[0], way[1], of(k - way[0])[1] - way[2]
            if way[3]:
                yield put(j, n, c)
            elif c + n <= of(j)[1]:
                yield j, tape, c, c + n, True, way
        # (to hold all it was given for unknown is little where it was
        # given a record or two; of many, the time was up before)
        if rng not in slow:
            for j in back:
                yield j, tape, 0, FAR, False, None
        for n in (1, 2, 4, 8):
            for j in back:
                size = of(j)[1]
                for c in range(size - 1, -1, -1):
                    if c + n <= size and way != (k - j, n, size - c, False):
                        yield (j, tape, c, c + n, True,
                               (k - j, n, size - c, False))
                    if way != (k - j, n, size - c, True):
                        yield put(j, n, c)
        if rng in slow:
            for j in back:
                yield j, tape, 0, FAR, False, None

    rng = ma.req_of[k][0]
    slow = search.__dict__.setdefault("slow_ranges", set())
    did = search.__dict__.setdefault("did_ways", {})
    for j, res, c, to, every, way in tapes():
        if left <= 0 or time.time() > t_end:
            note("gate_out_of_paths" if left <= 0 else "gate_out_of_time")
            break
        left -= 1
        note("gate_paths")
        first = ma.req_in[j][2]
        by, now = t_end, time.time()
        if to == FAR and rng not in slow:
            by = now + (t_end - now) / 4
        mr, out, why, rets, ends = gone_through(
            search, steps(j), storage(j), res, first, c, to, every, by)
        if why:
            note(why)
        if to == FAR and time.time() > by:
            slow.add(rng)
        if out is None or not mr.loose \
                or any(i not in rets[-1] for i in read):
            continue
        # (the requests before it: what they returned in the run)
        same = [(b, ma.conc[i]) for got in rets[:-1] for i, b in got.items()
                if type(b) is T.N]

        def hard(conv, rets=rets[-1], same=same):
            conv.add([b for b, _ in same])
            must, may = wanted(z3, ma, conv, rets, wants, kept)
            return must, may + [conv.one(b, "b") == v for b, v in same]
        new = solved(z3, mr, out, hard, note, by)
        if to == FAR and time.time() > by:
            slow.add(rng)
        if new is None or not new and res is tape:
            continue
        # (is it so, as the model works it out?)
        mr.conc.update(new)
        mr.val = {}
        val = with_answers(ma, wants, {
            i: b if isinstance(b, int) else mr.ev(b) & 255
            for i, b in rets[-1].items() if i in read})
        if not all(val[c.id] for c in wants) \
                or out.guard is not True and not mr.ev(out.guard):
            note("gate_not_so")
            continue
        w = f.clone()
        w.id, w.results = f.id, res
        res2 = FL.child_of(p, mr, w, new).results
        at = ends[0] if isinstance(ends[0], int) else mr.ev(ends[0])
        if res is not tape:
            # (what was put in and is not read is not there)
            del res2[first + max(at, c):first + to]
        key = repr(res2[first:])
        if key in seen:
            continue
        seen.add(key)
        note("gate_sat")
        if way:
            did[rng] = way
        if j < k:
            note("gate_back")
        yield res2


class Chain:
    """The requests of a followed run from the first that got no record
    on, each given records by its own routine, one after the other.

    A run whose input ended goes on asking; a routine may hold in its
    own storage that there is no more, so that a later request can be
    given a record only if every request since the end was given one.
    Here each of them is gone through by itself (Routine, every way at
    once) from the storage the one before it left, but for what the
    run had changed between the two (the program's own code: it goes
    as it went, see below), with n results that do not exist as its
    inputs and nothing after them, n = 1, 2, 4, 8 (a record of them
    of which nothing is said is blank).  The first of them has before
    those what the run gave it up to its first READ without a record,
    as it is.  The solver is asked for inputs with which

      every READ it makes is given a record, and none is made past
      the n; and
      it returns what it returned in the run, in everything it may
      write that the program's own code reads (Answers.iface_all): so
      that code goes as it went, and need not be gone through again;

    or, for a request of `targets`, with which it returns what is
    wanted of it (as realize()).  What it then holds is worked out
    with those inputs and is what the next request begins with: the
    records are made one request at a time, and a record read by one
    request for the next is what the first left it as.  Results that
    did for a routine are tried as they are for the next request of
    that routine before the solver is asked: gone through once, with
    nothing unknown.

    Where a request cannot be made to return the same (the program's
    own code sees the end of the input in what it returns; or what an
    earlier request left stands against it), the chain ends there
    (why, dead), and the tape is the run's from there on.  Asked to go
    on (made(loose)), the request is to return the same as far as that
    goes, and what cannot be kept is let go (let), for its routine from
    then on.  The program's own code may then go another way than in
    the run, so that the storage the next request is thought to begin
    with is a guess: the real run says what the tape does, and what
    asks after the end of the input in that run is a chain of its own.

    Bounds: CHAIN_SECONDS for one call of made(), and what a Routine
    has (see realize())."""

    def __init__(self, search, ma, f, note=lambda *a: None):
        self.search, self.ma, self.f, self.note = search, ma, f, note
        self.tape = [{a: v for a, v in r.items() if a != "_cmd"}
                     for r in f.results]
        self.first = None           # the first request that got no record
        for j, q in enumerate(ma.req_in):
            if any(r.get("_op") == "file" and " READ" in r.get("_cmd", "")
                   and str(r.get("status", "00"))[:1] != "0"
                   for r in f.results[q[2]:q[3]]):
                self.first = j
                break
        self.lit = []               # request (from the first on) -> (its
        #                             results, storage when it returns)
        self.did = {}               # range performed -> results that did
        self.took = {}              # ... -> how many it was given
        self.put = {}               # ... -> how one more thing was had
        self.let = {}               # ... -> the bytes it returns that could
        #                             not be what they were: {(item, byte)}
        self.did_let = {}           # ... -> results that did but for those
        self.why = None             # why it ended
        self.dead = None            # the request it cannot go on from
        self.stats = dict(asked=0, again=0, seconds=0.0, steps=0)

    def step(self, i, mem, target, by, plain=True, loose=False, begun=()):
        """Request i from the storage `mem`: (its results, storage
        when it returns), or None.  plain: every request before it
        was given what makes it return what it returned (what does for
        it then is kept for the next of its routine).  loose: what it
        returned is wanted as far as that goes.  begun: the results that
        did for a part of the target: they are changed, or have one or
        two more put in, before any of them or after the last."""
        from witgen import Witness
        search, ma, note = self.search, self.ma, self.note
        z3, p = search.z3, search.p
        x = ma.req_in[i][0]
        real = had(ma, ma.req_in[i][4])
        wide = Answers.iface_all.get(ma.req_of[i][0], ())
        # (what the first of them was given before the input ended)
        given = []
        if i == self.first:
            for r in self.f.results[ma.req_in[i][2]:ma.req_in[i][3]]:
                if r.get("_op") == "file" and " READ" in r.get("_cmd", "") \
                        and str(r.get("status", "00"))[:1] != "0":
                    break
                given.append({a: v for a, v in r.items() if a != "_cmd"})
        d = len(given)
        rng = ma.req_of[i][0]
        let = self.let.setdefault(rng, set()) if loose else ()

        def other(mem2):
            """the bytes it returns that are not what they were"""
            return {(base, j) for base, lo, hi in wide
                    for j in range(lo, hi) if mem2[base][j] != real[base][j]}
        if target is None and not d:
            for res in (self.did_let if loose else self.did).get(rng, ()):
                mr, out, _, _, ends = gone_through(
                    search, [(x, (), 0, ())], mem, res, 0, 0, 0, False, by)
                if out is not None and ends[0] == len(res) and (
                        other(out.mem) <= let if loose else all(
                            out.mem[base][lo:hi] == real[base][lo:hi]
                            for base, lo, hi in wide)):
                    self.stats["again"] += 1
                    return res, {a: m for a, m in out.mem.items()
                                 if a != HERE}
        ans = ma.req_ans[i] if target else ()
        why = "its routine does not return"
        # (as many as did for its routine the last time first)
        last = self.took.get(rng, 1)
        begun, ways = list(begun)[d:], [(last, 0)] + [
            (m, 0) for m in (1, 2, 4, 8) if m != last]
        if begun:
            # (how many, and before how many of them: as it was done for
            # its routine the last time first)
            ways = [(0, len(begun))] + [
                (m, a) for m in (1, 2) for a in range(len(begun) + 1)]
            ways.sort(key=lambda x: x != self.put.get(rng))
        for way in ways:
            if time.time() > by:
                why = "its time was up"
                break
            n, at = way[0], len(begun) - way[1]
            res = given + begun[:at] + [
                {"status": "00"} for _ in range(n)] + begun[at:]
            mr, out, bound, rets, ends = gone_through(
                search, [(x, (), 0, ans)], mem, res, 0, d + at,
                d + at + (n or len(begun)), True, by, True)
            if bound:
                note(bound)
            if out is None:
                continue
            # (every READ is given a record, and none is made past them)
            reads = [(on, st if v < len(res) else None)
                     for on, v, st in mr.reads_ if on is not False]
            if any(on is True and (st is None or isinstance(st, int)
                                   and st != 48) for on, st in reads):
                why = "it reads more records than it is given (8)"
                continue
            same = []
            if not target:
                bad = None
                for base, lo, hi in wide:
                    for j, (b, v) in enumerate(zip(
                            out.read(base, lo, hi - lo), real[base][lo:hi])):
                        if type(b) is T.N:
                            same.append((b, v))
                        elif b != v:
                            bad = bad or (base, lo + j)
                if bad and not loose:
                    why = f"{self.named(bad)} is not what it was, " \
                        f"whatever it is given"
                    continue

            def hard(conv, reads=reads, same=same, rets=rets):
                conv.add([c for c in (*[on for on, _ in reads],
                                      *[st for _, st in reads],
                                      *[b for b, _ in same])
                          if type(c) is T.N])
                given = [z3.Implies(conv.one(on, "t"),
                                    conv.one(st, "b") == 48 if st is not None
                                    else z3.BoolVal(False, conv.ctx))
                         for on, st in reads]
                if loose:
                    return given, [conv.one(b, "b") == v for b, v in same]
                if not target:
                    return given + [conv.one(b, "b") == v
                                    for b, v in same], []
                must, may = wanted(z3, ma, conv, rets[-1], *target)
                return must, may + given
            self.stats["asked"] += 1
            new = solved(z3, mr, out, hard, note, by)
            if new is None:
                why = "no records make it return what it returned" \
                    if not target else "no records make it return what " \
                    "is wanted"
                continue
            mr.conc.update(new)
            mr.val = {}
            after = {}
            for base, m in out.mem.items():
                if base != HERE:
                    after[base] = m if m is mem.get(base) else [
                        b if type(b) is int else mr.ev(b) & 255 for b in m]
            # (is it so, as the model works it out?)
            if target:
                val = with_answers(ma, target[0], {
                    j: b if isinstance(b, int) else mr.ev(b) & 255
                    for j, b in rets[-1].items()}) if rets[-1] else {}
                so = all(val.get(c.id) for c in target[0])
            elif loose:
                so = True
            else:
                so = all(after[base][lo:hi] == real[base][lo:hi]
                         for base, lo, hi in wide)
            if not so or out.guard is not True and not mr.ev(out.guard):
                note("gate_not_so")
                why = "what the solver gave does not make it so"
                continue
            w = Witness()
            w.results = res
            at = ends[0] if isinstance(ends[0], int) else mr.ev(ends[0])
            if begun:
                self.put[rng] = way
            res = FL.child_of(p, mr, w, new).results[:at]
            for v, r in enumerate(res):
                # (what was blank and stayed so is said too: a record
                # nobody says anything of is what the last one was)
                if v >= d and not r.get("fields") \
                        and str(r.get("status", "00"))[:1] == "0":
                    blank = {a: b for a, b in mr.tape_[v].items()
                             if a[:1] == "#"}
                    if blank:
                        r["fields"] = blank
            if loose:
                let |= other(after)
                self.took[rng] = n
                self.did_let[rng] = [res] + [
                    r for r in self.did_let.get(rng, ()) if r != res][:2]
            elif not target and not d and plain:
                self.took[rng] = n
                self.did[rng] = [res] + [
                    r for r in self.did.get(rng, ()) if r != res][:2]
            return res, after
        self.why = f"request {i} (PERFORM of {ma.req_of[i][0][0]}): {why}"
        return None

    def named(self, at):
        p = self.search.p
        best = None
        for f in p.fields:
            if p.root.get(f["id"]) == at[0] and f["offset"] <= at[1] \
                    < f["offset"] + f["size"] and (
                        best is None or f["size"] <= best["size"]):
                best = f
        return best["name"] if best else f"byte {at[1]} of item {at[0]}"

    def made(self, targets, until, loose=False, many=None, each=1.0,
             took=None):
        """The run's tape with the requests from the first without a
        record on given records, up to the last of `targets` (request
        -> (what is wanted, what is wanted as far as it goes)), or to
        the end of the run; None where a request of `targets` is not
        come to.  (How many requests were given records.)  loose: a
        request that cannot return what it returned is no end.  many:
        request -> [(a name, what is wanted)], had one after the other
        as far as that goes, those after the first of all in `each`
        seconds (FIRST); the names of those that are had are put in `took`."""
        ma, tape = self.ma, self.tape
        many, lost = many or {}, set()
        if self.first is None or targets and (
                min(targets) < self.first or self.dead is not None
                and max(targets) > self.dead):
            return None, 0
        t0 = time.time()
        # (a long search has runs with many requests after their input)
        by = min(until, t0 + max(CHAIN_SECONDS, self.search.seconds / 15))
        last = max(targets or many) if targets or many \
            else len(ma.req_in) - 1
        out, prev, plain, n = tape[:ma.req_in[self.first][2]], None, True, 0
        self.why = None
        for i in range(self.first, last + 1):
            q = ma.req_in[i]
            got = None
            if None in (q[1], q[4]):
                self.why = f"request {i}: the run was not followed " \
                    f"through it"
            elif plain and i not in targets and i not in many \
                    and i - self.first < len(self.lit):
                got = self.lit[i - self.first]
            else:
                mem = had(ma, q[1])
                if prev is not None:
                    mem, was = dict(prev), had(ma, ma.req_in[i - 1][4])
                    for base, at, bs in between(was, had(ma, q[1])):
                        if mem[base] is prev[base]:
                            mem[base] = list(mem[base])
                        mem[base][at:at + len(bs)] = bs
                self.stats["steps"] += 1
                wants, vain = [], 0
                for x, w in many.get(i, ()):
                    if vain == (VAIN if took else 1) or x in lost:
                        lost.add(x)
                        continue
                    new = self.step(i, mem, (wants + w, []), min(
                        by, time.time() + (
                            each if took else max(each, FIRST))), plain,
                        begun=got[0] if got else ())
                    if new is None:
                        vain += 1
                        lost.add(x)
                        took.discard(x)
                    else:
                        got, vain = new, 0
                        wants += w
                        took.add(x)
                if got is not None:
                    plain = False
                elif loose and (i == self.dead
                              or self.let.get(ma.req_of[i][0])):
                    plain = False
                    got = self.step(i, mem, None, by, False, True)
                else:
                    got = self.step(i, mem, targets.get(i), by, plain)
                    if got is None and loose and time.time() < by:
                        plain = False
                        got = self.step(i, mem, None, by, False, True)
                if got is not None:
                    self.why = None
                if plain and i not in targets:
                    if got is not None:
                        self.lit.append(got)
                    elif time.time() < by:
                        self.dead = i
            if got is None:
                self.stats["seconds"] += time.time() - t0
                if time.time() > by:
                    self.note("chain_out_of_time")
                return (None if targets else out + tape[q[2]:]), n
            plain = plain and i not in targets
            n += 1
            prev = got[1]
            out += got[0]
            out += tape[q[3]:ma.req_in[i + 1][2] if i < last else len(tape)]
        self.stats["seconds"] += time.time() - t0
        return out, n


def wanted(z3, ma, conv, rets, wants, kept):
    """What is wanted of a request, for the solver: the conditions
    `wants` and (as far as that goes) `kept` on its answers in a
    followed run, with what its routine returns (rets: byte of an
    answer -> what it returns there) in the place of the answers.  The
    other inputs of the run are what they were: constants, see
    Reduced."""
    read = set()
    for c in (*wants, *kept):
        read |= ma.inputs_of(c) & set(rets)
    wc = FL.Reduced(z3, conv.ctx, ma, min(read, default=1),
                    max(read, default=0), read)
    for i in read:
        if type(rets[i]) is T.N:
            conv.add([rets[i]])
        wc.z[T.var(i).id] = conv.one(rets[i], "b")
    return wc.add(wants), wc.add(kept)


class Bytes(FL.Follow):
    """The run with its bytes as inputs; what the items of each
    request are when it returns is kept (terms over those bytes)."""

    def __init__(self, *a, **k):
        self.inreq, self.nreq, self.snap = 0, 0, {}
        super().__init__(*a, **k)

    def once(self, x, s, jumps):
        rng = (x["from"], x.get("thru") or x["from"]) if "from" in x else None
        if rng is None or self.inreq or rng not in Answers.iface:
            return super().once(x, s, jumps)
        self.inreq = 1
        try:
            s = super().once(x, s, jumps)
        finally:
            self.inreq = 0
        k = self.nreq
        self.nreq += 1
        if s is not None:
            for base, lo, hi in Answers.iface[rng]:
                try:
                    self.snap[k, base, lo] = list(s.read(base, lo, hi - lo))
                except (KeyError, solve.Unsupported):
                    pass
        return s


def interface(search, on=None):
    """Answers.iface: for every range that is not counted and is
    performed from counted code, the parts of storage it may write that
    counted paragraphs read.  Gives how many items each kind of request
    may set.

    on: decisions (those a run comes to).  Then nothing is set: what
    is given is, for each such range, how many bytes it would be with
    only the open outcomes of those decisions looked at (a
    measurement: see requests())."""
    g, p = search.g, search.p
    sx, t = search.static, g.table
    para = {x["label"]: x.get("para", -1) for x in p.code if "label" in x}
    has, goal = set(), set()
    for d in t.decisions:
        if d.get("para") is not None:
            has.add(d["para"])
            if g.is_goal(d["id"]):
                goal.add(d["para"])

    def counted(lab):
        k = para.get(lab, -1)
        return k not in has or k in goal
    read = set()
    for q in t.paragraphs:
        if q["id"] not in has or q["id"] in goal:
            read |= set(q.get("reads") or ())
    # (of those, what the counted decisions with an open outcome test,
    # and what goes into that: a routine may set hundreds of items a
    # request, and an answer is asked for only where one is waited for)
    every = set(read)
    tested = set()
    for d, _ in search.open():
        if g.is_goal(d) and (on is None or d in on):
            tested |= set(sx.fields_of.get(d, ()))
    if tested or on is not None:
        read &= tested | {f for _, f in sx.feeders(tested)}
    # (where an item is in storage: a record that redefines another,
    # and the records of one file, are one place)
    def place(root):
        return p.root.get(root, root)
    want, wide = [], []
    for f in every:
        r = sx.ranges({"f": f})
        for x in ([r] if r and isinstance(r[0], int) else r or []):
            if place(x[0]) in p.sizes and x[2] <= p.sizes[place(x[0])]:
                wide.append((place(x[0]), x[1], x[2]))
                if f in read:
                    want.append((place(x[0]), x[1], x[2], f))
    iface, sizes, fids, iface_all = {}, [], {}, {}
    for label, _, _, rng in sx.performs:
        if not counted(label) or counted(rng[0]) or rng in iface:
            continue
        w = sx.range_writes(rng)
        got = sorted({(root, lo, hi, f) for root, lo, hi, f in want
                      if any(root == place(r2) and lo < h2 and l2 < hi
                             for r2, l2, h2 in w)})
        iface[rng] = [x[:3] for x in got]
        fids[rng] = [x[3] for x in got]
        sizes.append(len(got))
        # (all of them, whether an open decision tests them or not, as
        # parts of storage that do not overlap)
        all_ = []
        for root, lo, hi in sorted(x for x in set(wide) if any(
                x[0] == place(r2) and x[1] < h2 and l2 < x[2]
                for r2, l2, h2 in w)):
            if all_ and all_[-1][0] == root and lo <= all_[-1][2]:
                all_[-1][2] = max(all_[-1][2], hi)
            else:
                all_.append([root, lo, hi])
        iface_all[rng] = [tuple(x) for x in all_]
    if on is not None:
        return {rng: sum(hi - lo for _, lo, hi in x)
                for rng, x in iface.items()}
    Answers.iface, Answers.fids, Answers.iface_all = iface, fids, iface_all
    return sizes


def measure(search, seconds, source, n):
    """--answers N: see the module's text."""
    g, p, log = search.g, search.p, search.g.log
    if not search.begin(seconds, source):
        return 1
    sizes = interface(search)
    if not sizes:
        log("answers: no code that is not counted is performed from code "
            "that is (--skip-paragraphs, --goal-lines): nothing to measure")
        return 0
    sizes.sort()
    log(f"answers: {len(sizes)} kinds of request (a PERFORM, in counted "
        f"code, of a range that is not counted); the items one may set "
        f"that counted code reads: least {sizes[0]}, median "
        f"{sizes[len(sizes) // 2]}, most {sizes[-1]}")
    open_ = {x for x in search.open() if g.is_goal(x[0])}
    # the witnesses that decide most after the end of their input
    rows = []
    for w in g.witnesses[:max(4 * n, 40)]:
        dg = search.plays([w])[0]
        if not dg.get("end"):
            continue
        at = dg.get("asked_at") or ()
        tail = own_tail = 0
        for i, x in enumerate(dg.get("externals", ())):
            if i < len(at) and x.get("_op") == "file" \
                    and " READ" in x.get("_cmd", "") and str(
                        (x.get("result") or {}).get("status", "00")
                    )[:1] != "0":
                rest = list(dg.get("trail", ()))[at[i]:]
                tail = len(rest)
                own_tail = sum(1 for d, _ in rest if g.is_goal(d))
                break
        rows.append((own_tail, tail, len(rows), w, dg))
    # (those that decide most of the program's own after it)
    rows.sort(key=lambda r: (-r[0], r[2]))
    for _, tail, _, w, dg in rows[:n]:
        if time.time() > g.deadline:
            break
        real = [tuple(x) for x in dg.get("trail", ())]
        f = w.clone()
        f.id, f.results, f.rules = w.id, FL.as_given(dg), []
        results, start, entry = search.given_to(w, f)
        if start is None:
            continue
        own = sum(1 for d, _ in real if g.is_goal(d))
        on = {d for d, _ in real}
        here = {x for x in open_ if x[0] in on}
        log(f"answers: w{w.id or 0:04d}: {len(real)} decisions, {own} of "
            f"them counted, {tail} after the end of its input, "
            f"{sum(1 for r in f.results if r.get('fields'))} records; "
            f"{len(here)} open counted outcomes are on decisions it comes to")
        for cls, what in ((FL.Follow, "tape bytes"), (Answers, "answers")):
            T.reset()
            t0 = time.time()
            m = cls(p, {k: list(v) for k, v in start.items()}, list(results),
                    entry, real)
            m.by = t0 + max(60.0, seconds / 10)
            why = ""
            try:
                solve.deep(m.run, by=m.by)
            except FL.Departed:
                why = " (it left the run)"
            except Exception as e:      # noqa: BLE001
                import traceback
                at = traceback.extract_tb(e.__traceback__)[-1]
                why = f" ({type(e).__name__} at " \
                    f"{at.filename.rsplit('/', 1)[-1]}:{at.lineno})"
            t1 = time.time()
            got = [(d, v) for d, _, v in m.trail]
            try:
                _, _, _, out = FL.flips(m, search.z3, 2.0, lambda *a: None,
                                        open_)
            except Exception as e:      # noqa: BLE001
                out, why = [], why + f" (asking: {type(e).__name__})"
            t2 = time.time()
            asked = {(x[2], x[3]) for x in m.goals} & open_
            log(f"answers:   with {what} as inputs: followed in "
                f"{t1 - t0:.1f} s{why}"
                + (f" ({m.t_req:.1f} s of it inside {m.nreq} requests, "
                   f"{m.given_bytes} bytes of answers)"
                   if cls is Answers else "")
                + f", as the run went: {got == real}; {len(m.what)} input "
                f"bytes, {len(m.pc)} conditions; of {len(open_)} open "
                f"counted outcomes {len(asked)} can be asked, "
                f"{len({(x[1], x[2]) for x in out})} have an answer "
                f"({t2 - t1:.1f} s asking)")
    return 0


def followed(search, cls, w, dg):
    """(the machine of the run of w, w as it was given, its decisions)"""
    p = search.p
    real = [tuple(x) for x in dg.get("trail", ())]
    f = w.clone()
    f.id, f.results, f.rules = w.id, FL.as_given(dg), []
    results, start, entry = search.given_to(w, f)
    if start is None:
        return None, f, real
    T.reset()
    m = cls(p, {k: list(v) for k, v in start.items()}, list(results),
            entry, real)
    m.by = time.time() + max(60.0, search.seconds / 20)
    try:
        solve.deep(m.run, by=m.by)
    except (FL.Departed, TimeoutError):
        pass
    except Exception:               # noqa: BLE001
        return None, f, real
    return m, f, real


def fewer(m, ti, d, way, new):
    """An answer in terms of requests with as few requests changed as
    still make the decision go that way: the solver changes every byte
    it may (all the requests a count comes from), and each request
    changed is a record to make.  The requests of the answer are given
    back what they had, one after the other, the first of the run
    first, where the condition still holds without them."""
    goal = next((x[1] for x in m.goals if x[2] == d and x[3] == way
                 and x[4] == ti), None)
    by = {}
    for i in new:
        if not isinstance(m.what[i][0], tuple):
            return new              # (a byte of the tape, no request's)
        by.setdefault(m.what[i][0][1], []).append(i)
    if goal is None or len(by) < 2:
        return new
    had, keep = dict(m.conc), dict(new)

    def holds(a):
        m.conc = {**had, **a}
        m.val = {}
        try:
            return bool(m.ev(goal))
        finally:
            m.conc, m.val = had, {}
    if not holds(keep):
        return new
    for k in sorted(by):
        less = {i: v for i, v in keep.items() if i not in by[k]}
        if less and holds(less):
            keep = less
    return keep


def put_toward(search, w, f, real, put, targets):
    """unroll.unroll(put=...) with one pass, and the way of that pass
    given: toward an arm of the request's routine right under which the
    item wanted is written, and then on as the run went.  The answer in
    terms of requests said which request is to write it; the arm says
    how."""
    p = search.p
    f = U.bare(f)
    results, start, entry = search.given_to(w, f)
    if start is None:
        return None
    stmts = [(r["_name"], r["_cmd"].partition(":")[2].split(" ")[1])
             if r.get("_op") == "file" and r.get("_cmd") else None
             for r in f.results]
    graph = search.graph
    if any(graph.test.get(x[0]) is None for x in targets):
        return None
    graph.forget()
    had = [r.get("status") for r in f.results]
    results = results[:put] + [{"status": "10"}] + results[put:]
    stmts = stmts[:put] + [stmts[put]] + stmts[put:]
    had = had[:put] + ["10"] + had[put:]
    T.reset()
    try:
        m = U.Unroll(p, {k: list(v) for k, v in start.items()}, results,
                     entry, real, graph=graph, targets=list(targets),
                     z3=search.z3, there=True, records=U.RECORDS,
                     seconds=U.PASS_SECONDS, stmts=stmts, had=had, put=put)
    except solve.Unsupported:
        return None
    try:
        solve.deep(m.run, by=m.by)
    except U.Stop:
        pass
    except Exception as e:          # noqa: BLE001
        m.why = f"{type(e).__name__}: {e}"
    if not (m.had and not m.loops) or not m.changed:
        return None
    f2 = f.clone()
    f2.id = f.id
    f2.results = f.results[:put] + [{}] + f.results[put:]
    if m.cut is not None:
        f2.results = f2.results[:m.cut]
    return FL.child_of(p, m, f2, m.answer())


def requests(search, seconds, source=None):
    """--method requests: a search with REQUESTS as the inputs of the
    program's own code, taking turns with follow.py's own.

    Where --skip-paragraphs / --goal-lines leave code that is not
    counted, a counted decision is asked in terms of what the requests
    before it answered (Answers): that says which request is to give
    which item which value, also where the run had no input any more
    and nothing can be asked of its bytes.  The answer is then made a
    tape.

    With GATE, by the value gate (realize()): the routine of the
    request is gone through by itself, from the storage the run had
    when it performed it, with the tape from there on as its inputs,
    and the solver is asked for inputs with which it returns what the
    decision wants.  With CHAIN too, a request after the end of the
    run's input is first given what comes before it: every request
    from the end of the input on is given records, one after the
    other, each by its own routine (Chain), and no run is given the
    records it asks for by Search.lengthened.

    Without GATE, as it was before that, request by request:

    - the item is, in this run, bytes of the tape as they are: those
      bytes are asked for the value, by themselves (no path);
    - else (the request did not write it, or wrote what the program
      holds) a record that does not exist is put in at the last READ
      the request made, toward the arm of the routine right under which
      the item is written (unroll.Unroll, one pass), and what that
      record holds is asked as above of the run that has it;
    - a record that worked is kept for its arm, and put in as it was
      with the bytes wanted the next time (no question; the real run
      says whether it is so);

    and a run is first given the records it asks for after the end of
    its input (Search.lengthened): a request that got no record has no
    READ to put one in at.

    Every tape is run for real; a run that shows something new is a
    witness and is followed in its turn (most open outcomes first).
    With no code that is not counted the search is follow.py's; else
    the two take turns, each with the witnesses of both (see below)."""
    g, p, log = search.g, search.p, search.g.log
    if not search.begin(seconds, source):
        return
    t_begin = time.time()
    until = g.t0 + seconds
    sizes = interface(search)
    if not sizes:
        log("requests: no code that is not counted is performed from code "
            "that is: the search is follow.py's")
        search.turns(until)
        search.end()
        return
    sizes.sort()
    nb = sorted(sum(hi - lo for _, lo, hi in x)
                for x in Answers.iface.values())
    wb = sorted(sum(hi - lo for _, lo, hi in x)
                for x in Answers.iface_all.values())
    log(f"requests: {len(sizes)} kinds of request; the items one may "
        f"set that open decisions test: least {sizes[0]}, median "
        f"{sizes[len(sizes) // 2]}, most {sizes[-1]} ({nb[0]}, "
        f"{nb[len(nb) // 2]}, {nb[-1]} bytes); all it may set that counted "
        f"code reads: {wb[0]}, {wb[len(wb) // 2]}, {wb[-1]} bytes")
    whole = search.lengthened
    if GATE and CHAIN:
        # (in follow.py's turns too, a run whose requests were given
        # records one after the other is that run; one that was not
        # looked at here yet is given the records it asks for all at
        # once, as without the chain: see lights())
        search.lengthened = lambda w, dg: search.lit.get(w.key()) \
            or whole(w, dg)
    go, say = _requests(search, t_begin, whole)

    def count():
        return sum(1 for x in g.covered if g.is_goal(x[0]))

    def mine(stop):
        try:
            go(stop)
        except Exception as e:      # noqa: BLE001
            # (an experiment: what it could not do is said, and the
            # search goes on as follow.py's)
            import traceback
            at = traceback.extract_tb(e.__traceback__)[-1]
            log(f"requests: stopped by {type(e).__name__} at "
                f"{at.filename.rsplit('/', 1)[-1]}:{at.lineno}; the search "
                f"goes on as follow.py's")
            dead.append(1)
    # The two searches take turns, each with the witnesses of both: a
    # run this one cannot ask anything of (it comes to nothing that is
    # counted) may lead follow.py to one it can, and a request made to
    # answer gives follow.py a run whose decisions read input.  The
    # time of a turn goes by what each found in its turns so far, the
    # last ones counting most (LEAST of it at least); one that had
    # nothing to do leaves its time to the other.
    steps = (mine, search.turns)
    found, spent, dead = [0.0, 0.0], [1.0, 1.0], []
    part = max(seconds / 10, 4.0)
    while time.time() < until:
        c0, w0, early = count(), len(g.witnesses), 0
        for i in (0, 1):
            now = time.time()
            if now >= until or (i == 0 and dead):
                early += 1
                continue
            rate = [(found[j] + 1) / spent[j] for j in (0, 1)]
            share = 1.0 if dead else min(1 - LEAST, max(
                LEAST, rate[i] / (rate[0] + rate[1])))
            stop = min(until, now + part * share)
            c1 = count()
            steps[i](stop)
            used = time.time() - now
            found[i] = found[i] / 2 + count() - c1
            spent[i] = spent[i] / 2 + max(used, 0.01)
            early += time.time() < stop - 0.5
        if not any(g.is_goal(d) for d, _ in search.open()):
            break
        if early == 2 and count() == c0 and len(g.witnesses) == w0:
            break                   # (neither has a run to go on from)
    say()
    search.end()


def _requests(search, t_begin, whole=None):
    """(a turn of the search of requests, until a time; what it did).
    whole: Search.lengthened as it is by itself."""
    g, p, log = search.g, search.p, search.g.log
    sx, z3 = search.static, search.z3
    if search.graph is None:
        search.graph = U.Graph(p, g.ends)
    graph = search.graph
    # (what waits for such an answer waits at the decision that tests it,
    # not at one inside the code that gives it: that is not asked for)
    search.request_ranges = {rng: [(p.root.get(r, r), lo, hi)
                                   for r, lo, hi in sx.range_writes(rng)]
                             for rng in Answers.iface}
    search.routes = None
    search.first.clear()

    def count():
        return sum(1 for x in g.covered if g.is_goal(x[0]))
    tm = dict(lit=0.0, follow_a=0.0, ask_a=0.0, follow_b=0.0, give=0.0,
              run=0.0, put=0.0, gate=0.0, chain=0.0)
    n = dict(followed=0, asked=0, answers=0, parts=0, from_tape=0,
             to_put=0, tapes=0, took=0, kept=0, puts=0, put_ok=0, runs=0,
             as_before=0, as_before_took=0, not_followed=0,
             chain_requests=0)

    def note(what):
        n[what] = n.get(what, 0) + 1
    tries, templ, shapes = {}, {}, {}
    # (open outcome -> runs taken for it that had nothing to ask about it,
    # or no answer that is a tape: pick())
    gone_on = search.gone_on.setdefault("requests", set())
    loose_arms = sorted(a for a in set(sx.own_w) | set(sx.own_p)
                        if not g.is_goal(a[0]) and a[0] in graph.test)

    def play(w2):
        t0 = time.time()
        dg2 = search.plays([w2])[0]
        tm["run"] += time.time() - t0
        n["runs"] += 1
        return dg2

    done, lit_ = set(), {}          # (lit_: runs made here -> their digest)
    pend, seen = [], [0]            # witnesses not gone on from yet
    first = []                      # ... those to go on from at once
    vain = [0, 0]                   # runs lengthened in a row that showed
    #                                 nothing new, runs not lengthened since

    def keep(w2, dg2, why):
        if dg2.get("end") and g.shows_new(dg2) and g.consider(
                w2, dg2, why, how="follow") is not None:
            n["kept"] += 1
            lit_[w2.key()] = dg2

    size = {False: TOGETHER, True: TOGETHER}    # answers in one tape (see
    #             through()): before the end of a run's input, and after it

    def pick(op):
        """The run to go on from: of the witnesses (those of follow.py
        too) the one with most open outcomes that are asked for on the
        decisions it comes to, those that had no answer on other runs
        last."""
        for w in g.witnesses[seen[0]:]:
            pend.append((w, w.key(), search.flipped(w),
                         search.rounds("requests", w)))
        seen[0] = len(g.witnesses)
        pend[:] = [r for r in pend if r[1] not in done]
        worth = search.wanted()
        best, top = None, (0, 0)
        for r in pend:
            score = (search.worth_on("requests", r[0], worth, r[2])
                     / (1 << r[3]),
                     len(r[2] & op))
            if score > top:
                best, top = r, score
        return best

    def goals():
        # (with the ways that outcomes asked for wait behind)
        return set(search.wanted())

    def gives(mb, ak, parts):
        """For each (request, record, from, the bytes wanted): the
        bytes of the tape to change, or None: it is not of the tape"""
        out = []
        for k, base, lo, val in parts:
            terms = mb.snap.get((k, base, lo))
            if terms is None or len(terms) < len(val):
                out.append(None)
                continue
            # (what the item is in this run: of "this if c, else that"
            # the side the run took; the bytes that one comes from are
            # the ones to change, and no status)
            leaves = []
            for t in terms[:len(val)]:
                while type(t) is T.N and t.op == "pick":
                    t = t.a[1] if mb.ev(t.a[0]) else t.a[2]
                leaves.append(t)

            def place(t):
                # (a byte of the tape as it is; or the digit of one, as
                # a digit: the same byte, where a digit is wanted)
                if type(t) is T.N and t.op == "digit_char" \
                        and type(t.a[0]) is T.N and t.a[0].op == "digit":
                    t = t.a[0].a[0]
                return mb.what[t.a[0]] if type(t) is T.N \
                    and t.op == "var" else None
            sh = [place(t) for t in leaves]
            shapes[k, base, lo] = sh if all(sh) else None
            goal = T.every([T.eq(t, v) for t, v in zip(leaves, val)])
            if goal is True:
                out.append({})
                continue
            if T.known(goal) or any(T.known(t) and t != v
                                    for t, v in zip(leaves, val)):
                out.append(None)
                continue
            own = set(mb.inputs_of(goal))
            free = {i for i in own if mb.what[i][1] != "status"}
            new = None
            for ak.digits in (True, False):
                ak.softened = False
                _, lims, pins = ak.around(0, own, free)
                sv = ak.solver()
                sv.add(z3.And(ak.z(goal), *lims, *pins))
                if str(sv.check()) == "sat":
                    new = ak.answer(sv, free)
                    break
                if not ak.softened:
                    break
            ak.digits = True
            out.append(new)
        return out

    def lights(w, dg, f, ma, real, chain, until, was_lit):
        """The requests of a followed run after the end of its input
        are all given records (Chain); what the run does then is for
        its real run to say, and is kept if it shows something new.
        Where the chain cannot go on (a request cannot return what it
        returned once it is given a record: the program's own code
        sees the end of the input), the requests are let return
        something else (Chain.made, loose), and that run is gone on
        from next; or, where that gives none, the whole run is given the
        records it asks for, as without the chain (Search.lengthened)."""
        if chain is None or chain.first is None or time.time() > until:
            return
        # (it takes many times what it takes to ask about a run: where
        # it showed nothing new on run after run, more and more of them
        # are asked about without it)
        if vain[1] < (1 << min(vain[0] // 2, 4)) - 1:
            vain[1] += 1
            note("not_lengthened")
            return
        vain[1], had = 0, n["kept"]
        dark = len(ma.req_in) - chain.first
        t0 = time.time()
        res, lit = chain.made({}, until)
        t1 = time.time()
        tm["chain"] += t1 - t0
        n["chain_requests"] += lit
        n["chain_lit"] = n.get("chain_lit", 0) + lit
        n["chain_dark"] = n.get("chain_dark", 0) + dark
        n["chain_steps"] = n.get("chain_steps", 0) + chain.stats["steps"]
        tm["chain_steps"] = tm.get("chain_steps", 0.0) \
            + chain.stats["seconds"]
        w2 = f.clone(origin="follow")
        w2.results = res
        dg2 = play(w2)
        own = [tuple(x) for x in dg2.get("trail", ()) if g.is_goal(x[0])]
        was = [x for x in real if g.is_goal(x[0])]
        same = next((i for i, (a, b) in enumerate(zip(own, was)) if a != b),
                    min(len(own), len(was)))
        log(f"requests: w{w.id or 0:04d}: {lit} of its {dark} requests after "
            f"the end of its input given records one after the other"
            + (f"; it ended at {chain.why}" if chain.why else "")
            + f"; so far {chain.stats['steps']} times a request of this run "
            f"was gone through for it, in {chain.stats['seconds']:.2f} s "
            f"({chain.stats['steps'] / max(chain.stats['seconds'], 1e-6):.0f}"
            f" a second; {chain.stats['asked']} questions, "
            f"{chain.stats['again']} given what did for the request before "
            f"of that routine)"
            + f"; its run: {'ended' if dg2.get('end') else 'did not end'}, "
            f"{len(dg2.get('externals', ()))} results, the first {same} of "
            f"its {len(own)} counted decisions as they were ({len(was)})")
        keep(w2, dg2, f"w{w.id or 0:04d} with records for its requests "
             f"after the end of its input")
        vain[0] = 0 if n["kept"] > had else vain[0] + 1
        if lit == dark and dg2.get("end") and not was_lit:
            search.lit[w.key()] = (w2, dg2)
        if chain.dead is not None and time.time() < until:
            # (the program's own code sees that there is more: the run
            # goes another way from there, and is gone on from)
            t0, had = time.time(), n["kept"]
            res, more = chain.made({}, until, True)
            tm["chain"] += time.time() - t0
            if more > lit:
                n["chain_let"] = n.get("chain_let", 0) + more - lit
                w3 = f.clone(origin="follow")
                w3.results = res
                if w3.key() not in done:
                    dg3 = play(w3)
                    keep(w3, dg3, f"w{w.id or 0:04d} with records for its "
                         f"requests after the end of its input, whatever "
                         f"they return")
                    if dg3.get("end"):
                        log(f"requests: w{w.id or 0:04d}: {more} of its "
                            f"{dark} with what they return let go where it "
                            f"cannot be the same"
                            + (f"; it ended at {chain.why}" if chain.why
                               else "")
                            + f"; {n['kept'] - had} kept")
                        vain[0] = 0 if n["kept"] > had else vain[0]
                        lit_[w3.key()] = dg3
                        first.append((w3, w3.key(), None))
                        return
        if chain.dead is not None and whole is not None and not was_lit \
                and time.time() < until:
            note("chain_dead")
            t0 = time.time()
            w3, dg3 = whole(w, dg)
            tm["lit"] += time.time() - t0
            if w3.key() not in done:
                lit_[w3.key()] = dg3
                first.append((w3, w3.key(), None))

    def through(w, f, ma, plan, at_, where, until, chain=None, own=None):
        """The answers of a followed run made tapes by realize(): each
        request an answer names is to return what makes the decision go
        the way that is open.  Where it names one request, what is
        wanted is the decision's condition itself and the conditions of
        the run before it that read what that request answered, so any
        values the routine can return and the decision takes will do.
        Where it names several, each is to return the values of the
        answer, the last request first (what is before a request is
        where it was), each on the tape the one after it was given.
        Every tape is run for real, up to SOLVED of one answer.  An
        answer that has no tape so, of requests after the end of the
        run's input, is given to the chain (Chain): the requests from
        the end of the input up to it are given records first.

        own: the bytes of an answer that no request gave: what a file
        statement of the program's own code returned, for one (a READ
        with INVALID KEY in a program that asks routines for the rest).
        They are changed in the tape itself; the requests the answer
        names, if any, are asked for on that tape."""
        own = own or {}
        base = [{a: v for a, v in r.items() if a != "_cmd"}
                for r in f.results]
        aka = FL.Asker(ma, z3, 1.0)
        hit0 = {a: n.get(a, 0) for a in (
            "gate_out_of_paths", "gate_long", "gate_out_of_time",
            "gate_loops", "gate_liked_out", "gate_solver_time",
            "chain_out_of_time")}

        def several(asks, res):
            for k in sorted(asks, reverse=True):
                res = next(realize(search, ma, f, res, k, asks[k][0], until,
                                   note, asks[k][1]), None)
                if res is None:
                    return
            yield res

        def asked_of(parts, ks):
            return {k: ([T.eq(T.var(i), v) for q, at, lo, val in parts
                         if q == k for i, v in zip(where[q, at, lo], val)],
                        []) for k in ks}

        def bytes_of(k):
            return {i0 + j for i0, _, _, size in ma.req_ans[k]
                    for j in range(size)}

        def goal_of(x):
            return next(y[:2] for y in ma.goals if y[2:4] == x
                        and y[4] == at_[x])

        def is_dark(ks):
            """(a request after the end of the run's input: the chain
            first, its routine may hold that there is no more)"""
            return chain is not None and chain.first is not None \
                and min(ks, default=-1) >= chain.first

        def put_in(asks, each, took):
            """The run's tape with what is wanted of each request, one
            after the other (as Chain.made(many) of those after the end
            of the input)."""
            res, lost = base, set()
            for k in sorted(asks, reverse=True):
                wants, was, back, vain = [], len(res), n.get("gate_back", 0), 0
                for x, w in asks[k]:
                    # (where one had to go back to an earlier request this
                    # one is not where it was any more)
                    if x in lost or vain == (VAIN if took else 1) \
                            or n.get("gate_back", 0) > back:
                        got = None
                    else:
                        got = next(realize(
                            search, ma, f, res, k, wants + w,
                            min(until, time.time() + (
                                each if took else max(each, FIRST))),
                            note, grown=len(res) - was), None)
                        vain = vain + 1 if got is None else 0
                    if got is None:
                        lost.add(x)
                        took.discard(x)
                    else:
                        res = got
                        wants += w
                        took.add(x)
            return res

        def together(pack, kind):
            """Answers that are not in each other's way in one tape: a
            run may take a second, and what a request gives has many
            items that are tested one by one.  They are put in one after
            the other, each on the tape the ones before it left and with
            what those want wanted again: to ask for all at once is to
            look for as many records at once as there are items, where a
            record holds one.  None may take longer than the run it
            saves.  kind: are they after the end of the input, and the
            chain's?  What is returned is how many of them the run
            took."""
            asks, had = {}, set()       # request -> what is wanted of it
            for x, parts in pack:
                ks = {q[0] for q in parts}
                for k in ks:
                    asks.setdefault(k, []).append((
                        x, [goal_of(x)[1]] if len(ks) == 1
                        else asked_of(parts, [k])[k][0]))
            t0 = time.time()
            each = min(max(tm["run"] / max(n["runs"], 1), EACH[0]), EACH[1])
            if kind:
                note("chain")
                res, lit = chain.made({}, until, many=asks, each=each,
                                      took=had)
                n["chain_requests"] += lit
                note("chain_sat" if had else "chain_none")
                tm["chain"] += time.time() - t0
            else:
                res = put_in(asks, each, had)
                tm["gate"] += time.time() - t0
            if not had:
                return 0
            w2 = f.clone(origin="follow")
            w2.results = res
            dg2 = play(w2)
            trail = set(map(tuple, dg2.get("trail", ())))
            hit = sum(x in trail for x in had)
            for a, v in (("packs", 1), ("packed", len(had)),
                         ("pack_took", hit)):
                n[a] = n.get(a, 0) + v
            keep(w2, dg2, f"{len(had)} open outcomes at once, by what "
                 f"requests give (the routine of each gone through by "
                 f"itself), from the run of w{w.id or 0:04d}")
            return hit

        def alone(d, way, parts):
            # (a time it has no tape counts half: the run may be one
            # that has nothing for it, and another has)
            tries[d, way] = tries.get((d, way), 0) + 0.5
            n["parts"] += len(parts)
            ks = sorted({x[0] for x in parts}, reverse=True)
            mine = own.get((d, way))
            if mine:
                w2 = FL.child_of(p, ma, f, mine)
                asks = asked_of(parts, ks)
                tapes = several(asks, w2.results) if ks \
                    else iter([w2.results])
            elif len(ks) == 1:
                kpc, goal = goal_of((d, way))
                asks = {ks[0]: ([goal], [aka.prefix[i] for i in aka.before(
                    kpc, bytes_of(ks[0]))])}
                tapes = realize(search, ma, f, base, ks[0], asks[ks[0]][0],
                                until, note, asks[ks[0]][1])
            else:
                asks = asked_of(parts, ks)
                tapes = several(asks, base)
            note("gate" if ks else "of_own")
            dark = is_dark(ks) and not mine
            for ran in range(SOLVED):
                t0 = time.time()
                res = None
                if dark and not ran:
                    note("chain")
                    res, lit = chain.made(asks, until)
                    tm["chain"] += time.time() - t0
                    t0 = time.time()
                    n["chain_requests"] += lit
                    note("chain_sat" if res else "chain_none")
                if res is None:
                    res = next(tapes, None)
                tm["gate"] += time.time() - t0
                if res is None:
                    if not ran:
                        note("gate_none")
                        search.went_on("requests", w, [(d, way)], [(d, way)])
                    break
                if not ran:
                    tries[d, way] += 0.5
                w2 = f.clone(origin="follow")
                w2.results = res
                dg2 = play(w2)
                n["tapes"] += 1
                hit = (d, way) in set(map(tuple, dg2.get("trail", ())))
                n["took"] += hit
                keep(w2, dg2, f"decision {d} (line {search.line.get(d)}) made "
                     f"to go {'true' if way else 'false'} by what " + (
                         f"{len(ks)} requests give (the routine of each "
                         f"gone through by itself)" if ks else
                         "a statement of its own gives") +
                     f", from the run of w{w.id or 0:04d}")
                if hit or (d, way) in g.covered:
                    break
        # (the ways most wait behind first; of those that count alone the
        # ones that name fewest requests.  The first of them is taken
        # with as many of the others as go with it, and if it is not had
        # so it is asked for by itself, with all the time there is, before
        # the next: many small ones are not to take the time of one that
        # much waits behind.)
        worth = search.wanted()
        rows = sorted(plan.items(), key=lambda x: (
            -worth.get(x[0], 0), len(x[1])))
        asked = set()
        for kind in size:
            size[kind] = max(size[kind], 2)
        for i, (x, parts) in enumerate(rows):
            if x in g.covered or time.time() > until:
                continue
            kind = is_dark({q[0] for q in parts})
            pack, vals = [], {}
            for y, ps in rows[i:] if x not in asked and size[kind] > 1 \
                    and x not in own else ():
                of = {q[0] for q in ps}
                if y in g.covered or y in asked or y in own \
                        or is_dark(of) != kind \
                        or kind and chain.dead is not None \
                        and max(of) > chain.dead:
                    continue
                mine = {(k, at, lo + j): v for k, at, lo, val in ps
                        for j, v in enumerate(val)}
                if all(vals.get(b, v) == v for b, v in mine.items()):
                    vals.update(mine)
                    pack.append((y, ps))
                    if len(pack) == size[kind]:
                        break
            if len(pack) > 1:
                asked.update(y for y, _ in pack)
                hit = together(pack, kind)
                if hit == len(pack):
                    size[kind] = min(2 * hit, AT_ONCE)
                elif hit < len(pack) / 2:
                    size[kind] //= 2
            if x not in g.covered:
                alone(*x, parts)
        hit = [f"{n.get(a, 0) - v} times {text}" for a, text, v in (
            ("gate_out_of_paths", f"a routine was gone through {PATHS} "
             f"times for one answer", hit0["gate_out_of_paths"]),
            ("gate_long", f"it did not return in {STEPS} statements",
             hit0["gate_long"]),
            ("gate_out_of_time", f"{GATE_SECONDS:.0f} s were not enough "
             f"for one answer", hit0["gate_out_of_time"]),
            ("gate_loops", "ways were left where a loop went on",
             hit0["gate_loops"]),
            ("gate_liked_out", f"the solver was asked {LIKED} times what "
             f"stands against the inputs being what they are",
             hit0["gate_liked_out"]),
            ("gate_solver_time", "the solver had no answer in 2 s",
             hit0["gate_solver_time"]),
            ("chain_out_of_time", f"the time for the requests after the "
             f"end of a run's input was up "
             f"({max(CHAIN_SECONDS, search.seconds / 15):.0f} s, or the "
             f"turn's)", hit0["chain_out_of_time"]))
            if n.get(a, 0) > v]
        if hit:
            log(f"requests: w{w.id or 0:04d}: bounds come to: "
                + ", ".join(hit))

    def go(until):
        turn, end = until, max(until, g.t0 + search.seconds)
        while time.time() < turn:
            until = turn
            op = goals()
            r = first.pop() if first and op else pick(op) if op else None
            if r is None:
                return
            w, key, flips = r[:3]
            done.add(key)
            gone_on.add(kept.run_id(w))
            lit = key in lit_
            dg = lit_.pop(key, None)
            if dg is None:
                dg = play(w)
                if not dg.get("end"):
                    continue
            if not lit and not (GATE and CHAIN):
                # (a request that got no record has no READ to put one in at)
                t0 = time.time()
                w, dg = search.lengthened(w, dg)
                tm["lit"] += time.time() - t0
                done.add(w.key())
            n["followed"] += 1
            # requests as inputs
            t0 = time.time()
            ma, f, real = followed(search, Answers, w, dg)
            if ma is None:
                n["not_followed"] += 1
                continue
            # (to follow a long run may take the whole turn, and is the
            # same work again if nothing is asked about it then)
            until = max(until, min(end, time.time() + TO_THE_END))
            worth = {}
            for (d, _), v in search.wanted().items():
                worth[d] = max(v, worth.get(d, 0))
            chain = Chain(search, ma, f, note) if GATE and CHAIN else None
            n["requests"] = n.get("requests", 0) + ma.nreq
            n["answer_bytes"] = n.get("answer_bytes", 0) + ma.given_bytes
            n["answer_bytes_other"] = n.get("answer_bytes_other", 0) \
                + ma.other_bytes
            less = interface(search, {d for d, _ in real})
            n["answer_bytes_less"] = n.get("answer_bytes_less", 0) + sum(
                less.get(q[0], 0) for q in ma.req_of)
            t1 = time.time()
            try:
                _, _, _, out_a = FL.flips(ma, z3, 2.0, lambda *a: None, op,
                                          until=until,
                                          first=lambda d: worth.get(d, 0))
            except Exception:           # noqa: BLE001
                out_a = []
            out_a = [(ti, d, way, fewer(ma, ti, d, way, new))
                     for ti, d, way, new, _ in out_a]
            tm["follow_a"] += t1 - t0
            tm["ask_a"] += time.time() - t1
            could = {(x[2], x[3]) for x in ma.goals}
            n["asked"] += len(could & op)
            here = (flips or search.flipped(w)) & op
            none = here - could
            search.went_on("requests", w, here, none)
            for k in none:
                search.tell(k, "q_none")
            n["answers"] += len(out_a)
            at, spans = dg.get("asked_at") or (), list(ma.req_at)
            where = {}                  # (request, record, from) -> its bytes
            for i, q in enumerate(ma.what):
                if q[0] and isinstance(q[0], tuple) and q[0][0] == "ans":
                    where.setdefault((q[0][1], *q[1]), []).append(i)
            plan, at_, own = {}, {}, {}
            for ti, d, way, new in out_a:
                if tries.get((d, way), 0) >= TRIES:
                    continue
                # (bytes of the tape itself, read by the program's own code)
                mine = {i: v for i, v in new.items()
                        if not (isinstance(ma.what[i][0], tuple)
                                and ma.what[i][0][0] == "ans")}
                if mine:
                    n["answers_of_bytes"] = n.get("answers_of_bytes", 0) + 1
                    if not GATE:
                        continue
                keys = sorted({(ma.what[i][0][1], *ma.what[i][1])
                               for i in new if i not in mine}, reverse=True)
                if not keys and not mine:
                    # (an answer that changes nothing no request gave:
                    # the model has the decision another way than the
                    # run; nothing to make a tape of)
                    n["answers_of_nothing"] = n.get(
                        "answers_of_nothing", 0) + 1
                    # (either it goes that way as the run is, or the
                    # solver and the model work it out differently:
                    # that one is an error, and is said)
                    goal = next((x[1] for x in ma.goals if x[2] == d
                                 and x[3] == way and x[4] == ti), None)
                    try:
                        so = "nothing is known of it" if goal is None else \
                            "in the model it goes that way as it is" \
                            if ma.ev(goal) else \
                            "the solver says it goes that way as it is, " \
                            "the model that it does not"
                    except Exception as e:      # noqa: BLE001
                        so = f"not worked out ({type(e).__name__})"
                    log(f"requests: w{w.id or 0:04d}: decision {d} (line "
                        f"{search.line.get(d)}) "
                        f"{'true' if way else 'false'}: an answer that "
                        f"changes nothing; {so}")
                    continue
                if len(keys) > PARTS:
                    continue
                if mine:
                    own[d, way] = mine
                plan[d, way] = [(k, base, lo, [new.get(i, ma.conc[i])
                                               for i in where[k, base, lo]])
                                for k, base, lo in keys]
                at_[d, way] = ti
            if not plan:
                lights(w, dg, f, ma, real, chain, until, lit)
                continue
            # (an answer that is had is made a run, or it was for nothing)
            until = max(until, min(end, time.time() + TO_THE_END))
            if GATE:
                # (nothing is followed again: the routine of a request
                # is gone through from what the run had when it began)
                through(w, f, ma, plan, at_, where, until, chain, own)
                lights(w, dg, f, ma, real, chain, until, lit)
                log(f"requests: w{w.id or 0:04d} followed: {count()} counted "
                    f"outcomes at {time.time() - t_begin:.1f} s; {len(pend)} "
                    f"runs not gone on from yet")
                continue
            # bytes as inputs, nothing asked
            t0 = time.time()
            mb, f, real = followed(search, Bytes, w, dg)
            tm["follow_b"] += time.time() - t0
            if mb is None:
                continue
            t0 = time.time()
            ak = FL.Asker(mb, z3, 1.0)
            how = {x: gives(mb, ak, parts) for x, parts in plan.items()}
            tm["give"] += time.time() - t0

            def reads_of(k, f=f, at=at, spans=spans):
                a, b = spans[k]
                return [j for j in range(len(f.results) - 1, -1, -1)
                        if j < len(at) and a <= at[j] <= b
                        and " READ" in f.results[j].get("_cmd", "")]

            def arms_of(base, lo, size):
                return [a for a in loose_arms
                        if sx.touches(a, [(base, lo, lo + size)], True)]

            # the answers made tapes
            for (d, way), parts in sorted(plan.items(),
                                          key=lambda x: len(x[1])):
                if (d, way) in g.covered or time.time() > until:
                    continue
                tries[d, way] = tries.get((d, way), 0) + 1
                got = how[d, way]
                n["parts"] += len(parts)
                n["from_tape"] += sum(1 for x in got if x is not None)
                n["to_put"] += sum(1 for x in got if x is None)
                wc, dgc, fc, realc, mc = w, dg, f, real, mb
                if any(x is None for x in got):
                    # The records that made a request give an item before
                    # (templ: arm -> the record, the places in it the item
                    # comes from) are put in as they were, with the bytes
                    # wanted now: no question and nothing followed; the
                    # real run says whether it is so.
                    made, base_new = [], {}
                    for (k, base, lo, val), x in zip(parts, got):
                        if x is not None:
                            base_new.update(x)
                            continue
                        rs = reads_of(k)[:1]
                        t = next((templ[a] for a in arms_of(base, lo, len(val))
                                  if a in templ), None) if rs else None
                        if t is None or len(t[2]) < len(val):
                            made = None
                            break
                        rec = bytearray(bytes.fromhex(t[1]))
                        for j, v in zip(t[2], val):
                            rec[j] = v & 255
                        made.append((rs[0], {**{a: b for a, b in f.results[
                            rs[0]].items() if a[:1] == "_"}, "status": "00",
                            "fields": {t[0]: {"hex": rec.hex()}}}))
                    if made:
                        w2 = FL.child_of(p, mb, f, base_new) if base_new \
                            else f.clone(origin="follow")
                        res = list(w2.results)
                        for put, r in sorted(made, key=lambda x: -x[0]):
                            res.insert(put, r)
                        w2.results = res
                        dg2 = play(w2)
                        n["as_before"] += 1
                        hit = (d, way) in set(map(tuple, dg2.get("trail", ())))
                        n["as_before_took"] += hit
                        keep(w2, dg2, f"decision {d} (line "
                             f"{search.line.get(d)}) made to go "
                             f"{'true' if way else 'false'} by what "
                             f"{len(parts)} requests give (records as they "
                             f"were made before), from the run of "
                             f"w{w.id or 0:04d}")
                        if hit:
                            n["took"] += 1
                            continue
                if any(x is None for x in got):
                    # records put in, the last request first (what is
                    # before it stays where it is)
                    ok, learn = True, []
                    for (k, base, lo, val), x in zip(parts, got):
                        if x is not None:
                            continue
                        # (the last request first: what is before a put
                        # is where it was in the run gone on from)
                        rs = reads_of(k)[:1]
                        arms = arms_of(base, lo, len(val))[:2] if rs else []
                        w2 = None
                        # (toward the arm, and then on to the first counted
                        # decision the run made after the request, as the
                        # run made it: the run is to go on as it went)
                        nxt = next((realc[i] for i in range(
                            spans[k][1], len(realc))
                            if g.is_goal(realc[i][0])
                            and realc[i][0] in graph.test), None)
                        arm = put = None
                        for put, arm in [(j, a) for j in rs for a in arms]:
                            t0 = time.time()
                            w2 = put_toward(search, wc, fc, realc, put,
                                            [arm] + ([nxt] if nxt else []))
                            tm["put"] += time.time() - t0
                            n["puts"] += 1
                            dg2 = play(w2) if w2 is not None else {}
                            if dg2.get("end"):
                                break
                            w2 = None
                        if w2 is None:
                            ok = False
                            break
                        n["put_ok"] += 1
                        learn.append((arm, put, (k, base, lo)))
                        wc, dgc = w2, dg2
                        fc = wc.clone()
                        fc.id, fc.results, fc.rules = wc.id, \
                            FL.as_given(dgc), []
                        realc = [tuple(y) for y in dgc.get("trail", ())]
                    if not ok:
                        continue
                    keep(wc, dgc, f"records put in toward decision {d} (line "
                         f"{search.line.get(d)}) "
                         f"{'true' if way else 'false'} from the run of "
                         f"w{w.id or 0:04d}")
                    if (d, way) in g.covered:
                        n["took"] += 1
                        continue
                    t0 = time.time()
                    mc, fc, realc = followed(search, Bytes, wc, dgc)
                    tm["follow_b"] += time.time() - t0
                    if mc is None:
                        continue
                    t0 = time.time()
                    got = gives(mc, FL.Asker(mc, z3, 1.0), parts)
                    tm["give"] += time.time() - t0
                    # (what was put in, as the tape has it now, is a record
                    # for that arm from now on, where the item comes from
                    # its bytes as they are.  The puts were made the last
                    # request first, so each is where it was put plus the
                    # puts before it in the tape.)
                    puts = sorted(x[1] for x in learn)
                    for arm, put, key in learn:
                        at2 = put + sum(1 for q in puts if q < put)
                        sh = shapes.get(key)
                        fs = (fc.results[at2].get("fields") or {}) \
                            if at2 < len(fc.results) else {}
                        if sh and len(fs) == 1 and all(
                                q[0] == at2 for q in sh):
                            (name, v), = fs.items()
                            if isinstance(v, dict) and v.get("hex"):
                                templ.setdefault(arm, (name, v["hex"],
                                                       [q[2] for q in sh]))
                    if any(x is None for x in got):
                        continue
                new = {}
                for x in got:
                    new.update(x)
                if not new:
                    continue
                w2 = FL.child_of(p, mc, fc, new)
                dg2 = play(w2)
                n["tapes"] += 1
                hit = (d, way) in set(map(tuple, dg2.get("trail", ())))
                n["took"] += hit
                keep(w2, dg2, f"decision {d} (line {search.line.get(d)}) made "
                     f"to go {'true' if way else 'false'} by what "
                     f"{len(parts)} requests give, from the run of "
                     f"w{w.id or 0:04d}")
            log(f"requests: w{w.id or 0:04d} followed: {count()} counted "
                f"outcomes at {time.time() - t_begin:.1f} s; {len(pend)} runs "
                f"not gone on from yet")

    def say():
        if n.get("answer_bytes"):
            log(f"requests: of {n['answer_bytes']} bytes of answers in "
                f"{n['requests']} requests of the runs followed, "
                f"{n['answer_bytes_other']} were other than before the "
                f"request; with only the open outcomes of the decisions "
                f"a run comes to looked at they would be "
                f"{n.get('answer_bytes_less', 0)} bytes")
        log(f"requests: {count()} counted outcomes after "
            f"{time.time() - t_begin:.1f} s: " + ", ".join(
                f"{k} {v:.1f} s" for k, v in tm.items()) + "; " + ", ".join(
                f"{k} {v}" for k, v in n.items())
            + f"; {len(templ)} records kept for the arms they were made for")
    return go, say
