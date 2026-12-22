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
"""
from __future__ import annotations

import time

import follow as FL
import solve
import terms as T
import unroll as U

TRIES = 3               # times an outcome's answer is made a tape
PARTS = 12              # requests an answer may name, at most
LEAST = 0.15            # of a turn's time, for the search that finds less


class Answers(FL.Follow):
    iface: dict = {}                # (from, thru) -> [(record, from, to)]
    fids: dict = {}                 # ... -> the items those are

    def __init__(self, *a, **k):
        self.inreq, self.nreq = 0, 0
        self.req_of = []            # request -> (its range, decisions so far)
        self.req_at = []            # ... -> (decisions before it, after it)
        self.t_req = 0.0
        self.given_bytes = 0
        super().__init__(*a, **k)

    def once(self, x, s, jumps):
        rng = (x["from"], x.get("thru") or x["from"]) if "from" in x else None
        if rng is None or self.inreq or rng not in self.iface:
            return super().once(x, s, jumps)
        was = self.as_given
        self.inreq, self.as_given = 1, True
        n0 = len(self.trail)
        t0 = time.time()
        try:
            s = super().once(x, s, jumps)
        finally:
            self.inreq, self.as_given = 0, was
            self.t_req += time.time() - t0
        k = self.nreq
        self.nreq += 1
        self.req_of.append((rng, len(self.trail)))
        self.req_at.append((n0, len(self.trail)))
        if s is not None and not was:
            for (base, lo, hi), fid in zip(self.iface[rng], self.fids[rng]):
                try:
                    cur = s.read(base, lo, hi - lo)
                    vals = [b if isinstance(b, int) else self.ev(b)
                            for b in cur]
                except (KeyError, solve.Unsupported):
                    continue        # (not in this run's storage)
                new = self.fresh((("ans", k), (base, lo)), vals)
                s.write(base, lo, new)
                self.given_bytes += len(new)
                # (a number holds digits, as what a record gives does)
                self.numerals(self.p.fields[fid], new)
        return s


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


def interface(search):
    """Answers.iface: for every range that is not counted and is
    performed from counted code, the parts of storage it may write that
    counted paragraphs read.  Gives how many items each kind of request
    may set."""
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
    tested = set()
    for d, _ in search.open():
        if g.is_goal(d):
            tested |= set(sx.fields_of.get(d, ()))
    if tested:
        read &= tested | {f for _, f in sx.feeders(tested)}
    # (where an item is in storage: a record that redefines another,
    # and the records of one file, are one place)
    def place(root):
        return p.root.get(root, root)
    want = []
    for f in read:
        r = sx.ranges({"f": f})
        for x in ([r] if r and isinstance(r[0], int) else r or []):
            if place(x[0]) in p.sizes and x[2] <= p.sizes[place(x[0])]:
                want.append((place(x[0]), x[1], x[2], f))
    iface, sizes = {}, []
    Answers.fids = {}
    for label, _, _, rng in sx.performs:
        if not counted(label) or counted(rng[0]) or rng in iface:
            continue
        w = sx.range_writes(rng)
        got = sorted({(root, lo, hi, f) for root, lo, hi, f in want
                      if any(root == place(r2) and lo < h2 and l2 < hi
                             for r2, l2, h2 in w)})
        iface[rng] = [x[:3] for x in got]
        Answers.fids[rng] = [x[3] for x in got]
        sizes.append(len(got))
    Answers.iface = iface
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
                solve.deep(m.run)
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
        solve.deep(m.run)
    except FL.Departed:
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
        solve.deep(m.run)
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
    tape, request by request:

    - the item is, in this run, bytes of the tape as they are: those
      bytes are asked for the value, by themselves (no path);
    - else (the request did not write it, or wrote what the program
      holds) a record that does not exist is put in at the last READ
      the request made, toward the arm of the routine right under which
      the item is written (unroll.Unroll, one pass), and what that
      record holds is asked as above of the run that has it;
    - a record that worked is kept for its arm, and put in as it was
      with the bytes wanted the next time (no question; the real run
      says whether it is so).

    Every tape is run for real; a run that shows something new is a
    witness and is followed in its turn (most open outcomes first).  A
    run is first given the records it asks for after the end of its
    input (Search.lengthened): a request that got no record has no
    READ to put one in at.  With no code that is not counted the search
    is follow.py's; else the two take turns, each with the witnesses
    of both (see below)."""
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
    log(f"requests: {len(sizes)} kinds of request; the items one may "
        f"set that open decisions test: least {sizes[0]}, median "
        f"{sizes[len(sizes) // 2]}, most {sizes[-1]}")
    go, say = _requests(search, t_begin)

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


def _requests(search, t_begin):
    """(a turn of the search of requests, until a time; what it did)"""
    g, p, log = search.g, search.p, search.g.log
    sx, z3 = search.static, search.z3
    if search.graph is None:
        search.graph = U.Graph(p, g.ends)
    graph = search.graph

    def count():
        return sum(1 for x in g.covered if g.is_goal(x[0]))
    tm = dict(lit=0.0, follow_a=0.0, ask_a=0.0, follow_b=0.0, give=0.0,
              run=0.0, put=0.0)
    n = dict(followed=0, asked=0, answers=0, parts=0, from_tape=0,
             to_put=0, tapes=0, took=0, kept=0, puts=0, put_ok=0, runs=0,
             as_before=0, as_before_took=0, not_followed=0)
    tries, templ, shapes = {}, {}, {}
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

    def keep(w2, dg2, why):
        if dg2.get("end") and g.shows_new(dg2) and g.consider(
                w2, dg2, why, how="follow") is not None:
            n["kept"] += 1
            lit_[w2.key()] = dg2

    def pick(op):
        """The run to go on from: of the witnesses (those of follow.py
        too) the one with most open outcomes that are asked for on the
        decisions it comes to, those that had no answer on other runs
        last."""
        for w in g.witnesses[seen[0]:]:
            pend.append((w, w.key(), search.flipped(w)))
        seen[0] = len(g.witnesses)
        pend[:] = [r for r in pend if r[1] not in done]
        fresh = op - {k for k, c in FL.HIST.items() if c >= FL.STALE}
        best, top = None, (0, 0)
        for r in pend:
            score = (len(r[2] & fresh), len(r[2] & op))
            if score > top:
                best, top = r, score
        return best

    def goals():
        return {x for x in search.open() if g.is_goal(x[0])}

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

    def go(until):
        while time.time() < until:
            op = goals()
            r = pick(op) if op else None
            if r is None:
                return
            w, key, _ = r
            done.add(key)
            lit = key in lit_
            dg = lit_.pop(key, None)
            if dg is None:
                dg = play(w)
                if not dg.get("end"):
                    continue
            if not lit:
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
            t1 = time.time()
            try:
                _, _, _, out_a = FL.flips(ma, z3, 2.0, lambda *a: None, op,
                                          until=until)
            except Exception:           # noqa: BLE001
                out_a = []
            out_a = [(ti, d, way, fewer(ma, ti, d, way, new))
                     for ti, d, way, new, _ in out_a]
            tm["follow_a"] += t1 - t0
            tm["ask_a"] += time.time() - t1
            n["asked"] += len({(x[2], x[3]) for x in ma.goals} & op)
            n["answers"] += len(out_a)
            at, spans = dg.get("asked_at") or (), list(ma.req_at)
            where = {}                  # (request, record, from) -> its bytes
            for i, q in enumerate(ma.what):
                if q[0] and isinstance(q[0], tuple) and q[0][0] == "ans":
                    where.setdefault((q[0][1], *q[1]), []).append(i)
            plan = {}
            for ti, d, way, new in out_a:
                if tries.get((d, way), 0) >= TRIES:
                    continue
                keys = sorted({(ma.what[i][0][1], *ma.what[i][1])
                               for i in new}, reverse=True)
                if len(keys) > PARTS:
                    continue
                plan[d, way] = [(k, base, lo, [new.get(i, ma.conc[i])
                                               for i in where[k, base, lo]])
                                for k, base, lo in keys]
            if not plan:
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
        log(f"requests: {count()} counted outcomes after "
            f"{time.time() - t_begin:.1f} s: " + ", ".join(
                f"{k} {v:.1f} s" for k, v in tm.items()) + "; " + ", ".join(
                f"{k} {v}" for k, v in n.items())
            + f"; {len(templ)} records kept for the arms they were made for")
    return go, say
