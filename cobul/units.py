"""Open decisions asked of one part of the program at a time.

What a part of the program does is worked out once, every way through it
at the same time, as a function of the storage it begins with and of what
its READs, CALLs and ACCEPTs give: for each decision in it, and in what
it performs, the condition under which it is come to and goes each way.
That is the part's table, as formulas and not as rows: tests that follow
each other do not multiply.

A part begins where a real run was: where it performs something (the
statement itself and what follows it, to the end of what is being
performed there), or where what is performed begins.  The storage is the
run's, a list of numbers; only what the part is given from outside is
free: a result changed, or some more than the run was given.

Of an open outcome the nearest such place before its decision is asked
first.  What cannot be had from there has been settled by what was
performed earlier, so the place before that one is asked, and so on: the
requirement goes back through the run one call at a time, until inputs
answer it, or the tables grow too large (which is said).

An answer is a tape: the run's own up to the place, what the solver found
after it, and the run's own again.  Only the real run of it counts.  A
run that takes the outcome and then does not end is not thrown away: the
loop it stays in is the next thing asked for (its way out).

    witgen.py ... --method units
"""
from __future__ import annotations

import collections
import resource
import sys
import time

import answers as AN
import clear as CL
import context as CX
import follow as FL
import kept
import proxy
import solve
import terms as T
from cobulctl import CobulError

MORE = 4                # results more than the run had, the first time
LONG = 3.0              # ... for one question to the solver
AGAIN = 3               # ... times that, with what it is asked again for
PASS = 6.0              # seconds for one table, the first time
CUT = 4000              # events looked at of a run that does not end
DEEP = 3                # loops one after the other such a run is led out of
LEAST = 0.1             # of a turn's time, for each search
OWES = 1 / 2            # of the turns' time, one may wait for what it owes
RUNS = 40               # runs whose places are asked from, at one time
ERRORS = 3              # errors of a search in a round, and it has no more turns
SAME = 3                # times an outcome's answers did not take it


class Part(AN.Routine):
    """A part of the program from one storage, every way; and for each
    condition kept (Follow.goals) where in the tape the run is then"""

    def __init__(self, *a):
        self.where_at, self.conv = [], None
        super().__init__(*a)

    def begun_with(self, entry):
        """What the program is started with is input too, where the part
        begins at its start (as in Follow)"""
        self.as_given = False
        for name, base, off, size, text in entry:
            d = [b if isinstance(b, int) else 0
                 for b in self.s0.read(base, off, size)]
            self.entry_at[name] = len(self.what)
            self.s0.write(base, off, self.fresh((-1, name), d))
            if text:
                self.texts.add(name)

    def decision(self, n, x, s):
        at = s.read(AN.HERE, 0, 1)[0]
        got = super().decision(n, x, s)
        self.where_at += [at] * (len(self.goals) - len(self.where_at))
        return got


class Tables:
    def __init__(self, search):
        self.search, self.g, self.p = search, search.g, search.p
        g = self.g
        self.units = proxy.Units(g.cwd, g.program)
        code, self.at = self.p.code, self.p.at
        self.ret = {x["ret"]: i for i, x in enumerate(code) if "ret" in x}
        # line of a PERFORM -> [(the place of its statement, or None where
        # a run cannot be gone on with from there, the node)]
        self.sites = collections.defaultdict(list)
        self.until = set()                      # the tests that end a loop
        own = []                                # place -> what is in it
        for i, x in enumerate(code):
            ids, calls = set(), set()
            for y in proxy.walk(x) if "label" not in x else ():
                if isinstance(y.get("id"), int) and ("if" in y
                                                     or "until" in y):
                    ids.add(y["id"])
                    if "until" in y:
                        self.until.add(y["id"])
                if "search" in y:
                    ids |= {z["id"] for z in proxy.walk(y)
                            if isinstance(z.get("id"), int)}
                if "perform" in y and "from" in y:
                    calls.add((y["from"], y.get("thru") or y["from"]))
            own.append((ids, calls))
            body = x.get("body") or ()
            for y in proxy.walk(x) if "stmt" in x else ():
                for z in y.get("body") or () if "stmt" in y else ():
                    if isinstance(z, dict) and "perform" in z \
                            and "from" in z:
                        # (the statement is done again from its start: not
                        # one that counts, nor one inside another)
                        again = z in body and (
                            z["perform"] == "once" or z["perform"] == "until"
                            and not z.get("after") and not any(
                                "name" in v for v in z["varying"]))
                        self.sites[y["line"]].append((i if again else None,
                                                      z))
        self.own, self._inner, self._all = own, {}, {}
        self.first = next(i for i, x in enumerate(code) if x.get("entry"))
        self.tried = collections.Counter()      # place -> tables made
        self.fail = collections.Counter()       # outcome -> answers in vain
        self.seen = set()                       # (place, run, when) asked
        self.comes = {}                         # run -> what is known of it
        self.odd = []                           # runs that did not end
        self.n = collections.Counter()
        self.tm = collections.Counter()
        self.why = collections.Counter()
        self.places, self.places_at = {}, None

    def within(self, u):
        """The decisions of a range performed, and of all it performs"""
        got = self._all.get(u)
        if got is None:
            got, todo, seen = set(), [u], {u}
            while todo:
                a, b = todo.pop()
                for i in range(self.at.get(a, 0), self.ret.get(b, -1)):
                    ids, calls = self.own[i]
                    got |= ids
                    todo += calls - seen
                    seen |= calls
            self._all[u] = got
        return got

    def inner(self, place):
        """The decisions from a place in the code to the end of the range
        that is performed there (None: to the end of the program)"""
        got = self._inner.get(place)
        if got is None:
            pos, thru = place
            got = self._inner[place] = set()
            end = self.ret.get(thru, len(self.own)) if thru else len(self.own)
            for i in range(pos, end):
                ids, calls = self.own[i]
                got |= ids
                for u in calls:
                    got |= self.within(u)
                if thru is None and any("leave" in y for y in proxy.walk(
                        self.p.code[i])) and self.p.code[i].get("stmt") in (
                            "GOBACK", "STOP RUN", "EXIT PROGRAM"):
                    break
        return got

    def named(self, place):
        pos, _ = place
        x = self.p.code[pos]
        para = next((self.p.code[i]["para"] for i in range(pos, -1, -1)
                     if self.p.code[i].get("para", -1) >= 0), None)
        name = self.units.paras[para]["name"] if para is not None else None
        return (name or "the first paragraph") + (
            f" from line {x['line']}" if "line" in x else "")

    # ................................................ where real runs were

    def arrivals(self, w):
        """([(which boundary of the run, place, the results given before
        it, the results given after it, in it)], does the run end, what it was
        given, its decisions) of a run"""
        key = w.key()
        got = self.comes.get(key)
        if got is not None:
            return got
        g = self.g
        _, run = g.play(w)
        if run.end is None:
            # (as far as it gets)
            run = g.play_partial(w, max_events=CUT)
        # (the program from its first statement is a place too)
        out, asked, k = [[0, (self.first, None), 0, None]], 0, 0
        frames = [(0, None, [out[0]])]  # (depth, what ends it, its rows)
        for e in run.events:
            if e["ev"] == "external" and g.is_outbound(e):
                asked += 1
            if e["ev"] != "boundary" or e.get("prog", g.program) != g.program:
                continue
            k += 1
            depth = e.get("depth", 0)
            down = e.get("kind") == "perform"
            while len(frames) > 1 and frames[-1][0] >= depth + (not down):
                for r in frames.pop()[2]:
                    r[3] = asked - r[2]
            if not down:
                continue
            to = (e["to"].get("para"), e["to"].get("section"))
            here = [(i, z) for i, z in self.sites.get(
                e["from"].get("line"), ()) if (
                    lambda q: (q["name"], q.get("section")))(
                        self.units.paras[self.units.of[z["from"]]]) == to] \
                if self.sites else []
            if not here:
                frames.append((depth, None, []))
                continue
            i, z = here[0]
            if i is not None:
                r = [k, (i, frames[-1][1]), asked, None]
                if i <= self.at.get(frames[-1][1], i) or frames[-1][1]:
                    out.append(r)
                    frames[-1][2].append(r)
            u = (z["from"], z.get("thru") or z["from"])
            r = [k, (self.at[u[0]], u[1]), asked, None]
            out.append(r)
            frames.append((depth, u[1], [r]))
        for _, _, rows in frames:
            for r in rows:
                r[3] = asked - r[2]     # (the run ended, or was cut, in it)
        self.comes[key] = out = (out, bool(run.end), FL.as_given(
            {"externals": run.externals}), [
                (e["id"], e["outcome"]) for e in run.events
                if e["ev"] == "decision"
                and e.get("prog", g.program) == g.program])
        return out

    def storage(self, w, ks):
        """The storage of a run at some of its boundaries: {which: {record:
        bytes}}"""
        g, want, out = self.g, sorted(set(ks)), {}
        names = sorted({self.units.paras[self.units.of[z["from"]]]["name"]
                        for xs in self.sites.values() for _, z in xs}
                       - {None})
        tops = [f["id"] for f in g.table.fields if f["parent"] is None
                and f.get("redefines") in (None, -1)]
        blank = {solve.HANDLE: "0"} if g.table.field(solve.HANDLE) else {}
        c = g.root.rerun(g.m0, max_events=g.max_events, then=[
            {"cmd": "stops", "events": ["boundary"], "paras": names,
             "collect": ["boundary"]},
            *({"cmd": "set", "name": n,
               **(v if isinstance(v, dict) else {"value": v})}
              for n, v in w.entry.items()),
            {"cmd": "answers", "results": g.answers(w), "rules": w.rules,
             "calls": "!" + g.program,
             "otherwise": {"fields": blank} if blank else {},
             "by_text": g.stand_ins(blank), "ops": g.ops, "ends": g.ends},
            {"cmd": "continue"}])
        c.conn.settimeout(g.timeout)
        k = 0
        try:
            stop = c.next_stop()
            while stop is not None and want:
                evs = [*stop.get("collected", ()), stop["event"]]
                k += sum(1 for e in evs if e["ev"] == "boundary"
                         and e.get("prog", g.program) == g.program)
                if k >= want[0]:
                    if k == want[0]:
                        out[k] = {self.p.root[x["id"]]: list(
                            bytes.fromhex(x["hex"])) for x in c.get(
                                *tops, raw=True, prog=g.program)
                            if x.get("hex")}
                    want.pop(0)
                    continue
                stop = c.cont()
        except (OSError, TimeoutError, CobulError):
            pass
        g.shut(c)
        return out

    # ........................................................ the search

    def turn(self, until):
        """Tables asked until then, or until none is left to ask for now.
        Gives how many witnesses were kept."""
        g, had = self.g, self.n["kept"]
        while time.time() < until:
            open_ = self.search.wanted()
            if not open_:
                break
            if self.odd:
                self.end_it(*self.odd.pop(), until)
                continue
            job = self.next(open_, until)
            if job is None:
                break
            self.ask(*job, open_, until)
        return self.n["kept"] - had

    def ahead(self, u, open_):
        """How many turns a place has before others: the more that wait
        behind an outcome in it (Search.wanted) the more"""
        top = max((n for (d, _), n in open_.items() if d in self.inner(u)),
                  default=1)
        return top.bit_length() // 2

    def next(self, open_, until=float("inf")):
        """(place, run, arrival): of the places runs came to with an open
        outcome further on in them, the one asked fewest times so far; of
        two alike the one with fewer decisions from there on (the nearest
        to what is asked for).  To see where runs come to has half of the
        time until then; the runs left are looked at the next time."""
        ds, now = {d for d, _ in open_}, time.time()
        if self.places_at != (len(self.g.witnesses), len(ds)):
            self.places_at = (len(self.g.witnesses), len(ds))
            self.places = {}
            rows = sorted(self.g.witnesses, key=lambda w: -len(
                {(d, not v) for d, v in w.cov} & open_.keys()))
            for w in rows[:RUNS]:
                # (a run's key is a long text: made once for all its
                # arrivals, of which there may be ten thousands)
                key = w.key()
                if self.places and key not in self.comes \
                        and time.time() > now + (until - now) / 2:
                    self.places_at = None
                    continue
                for r in self.arrivals(w)[0]:
                    if self.inner(r[1]) & ds:
                        self.places.setdefault(r[1], []).append(
                            (w, r, key))
        ahead = {u: self.ahead(u, open_) for u in self.places}
        best = None
        for u, rows in self.places.items():
            key = (self.tried[u] - ahead[u], len(self.inner(u)), u[0])
            if best is None or key < best[0]:
                best = (key, u)
        while best is not None:
            u = best[1]
            rows = [x for x in self.places[u]
                    if (u, x[2], x[1][0]) not in self.seen]
            if rows:
                # (one after which the run was still given something
                # before one after which it asked for nothing more; the
                # last time it was there, then the first)
                rows = [x for x in rows if x[1][3]] or rows
                w, r, key = rows[-1] if self.tried[u] % 2 == 0 else rows[0]
                self.seen.add((u, key, r[0]))
                return u, w, r
            del self.places[u]
            best = min((((self.tried[v] - ahead[v], len(self.inner(v)), v[0]), v)
                        for v in self.places), default=None)
        return None

    def table(self, u, w, r, tries, until):
        """The unit's table from an arrival of a run: (the machine, the
        tape it was made with)"""
        k, _, first, own = r
        t0 = time.time()
        f = w.clone()
        f.id = w.id
        _, start, entry = self.search.given_to(w, f)
        if start is None:
            return None, None, 0, 0
        mem = self.storage(w, [k]).get(k) if k else {}
        self.tm["storage"] += time.time() - t0
        if mem is None:
            self.why["its storage could not be had"] += 1
            return None, None, 0, 0
        base = {b: list(bs) for b, bs in start.items()}
        for b, bs in mem.items():
            if b in base and len(base[b]) == len(bs):
                base[b] = bs
        given = self.arrivals(w)[2]
        n = MORE << min(tries, 5)
        # (of what it was given from there on, as many are free)
        own = min(own, 4 * n)
        res = given[:first + own] + [{} for _ in range(n)] \
            + given[first + own:]
        # (the terms of the table before are not needed any more)
        T.reset()
        t0 = time.time()
        by = min(until, t0 + PASS * (1 << min(tries, 5)))
        g, p = self.g, self.p
        from witgen import Witness
        v = Witness()
        v.results = res[first:]
        m = Part(p, base, [
            {**x.get("fields", {}), "return_code": x.get("return_code", 0),
             **{a: x[a] for a in ("status", "value", "hex") if a in x}}
            for x in g.answers(v)], first, 0, own + n, True)
        m.deadline, m.blank = by, True
        if not k:
            m.begun_with(entry)
        try:
            solve.deep(lambda: m.frame(u[0], u[1], m.s0), by=by)
        except (AN.U.Stop, TimeoutError):
            self.why["a table was cut (time or statements)"] += 1
        except (FL.Departed, solve.Unsupported, solve.Split, KeyError,
                IndexError, RecursionError) as e:
            self.why[f"a table was cut ({type(e).__name__})"] += 1
        self.tm["table"] += time.time() - t0
        self.n["tables"] += 1
        f.results, f.rules = res, []
        return m, f, n, own

    def ask(self, u, w, r, open_, until, only=None, goes=None, deep=0):
        tries = self.tried[u] if only is None else deep
        self.tried[u] += only is None
        # (what is begun is not cut by the end of a turn, which may be
        # shorter than a table takes: units.run() has it given back)
        end = max(until, self.g.t0 + self.search.seconds)
        m, f, n, own = self.table(u, w, r, tries, end)
        if m is None:
            return
        until = max(until, min(end, time.time() + LONG))
        first = r[2]
        by = collections.defaultdict(list)
        for (_, goal, d, want, _), at in zip(m.goals, m.where_at):
            if (d, want) in (only or open_):
                by[d, want].append((goal, at))
        for key in sorted(by, key=lambda x: (
                self.fail[x], -(open_.get(x, 0) if open_ else 0), x)):
            if time.time() > until:
                break
            if key in self.g.covered and not only or \
                    self.fail[key] >= SAME << min(tries, 5):
                continue
            t0 = time.time()
            rows = by[key][:8 << min(tries, 5)]
            goal = T.some([g_ for g_, _ in rows])
            self.n["asked"] += 1
            tell, self.late = self.search.tell, False
            tell(key, "u_asked")
            if goal is True:
                new = {}
            else:
                try:
                    new = self.solve(m, goal, tries, end,
                                     open_.get(key, 0) if open_ else 0)
                except TimeoutError:
                    self.why["a question too large for its time"] += 1
                    self.late = True
                    new = None
                except Exception as e:      # noqa: BLE001
                    self.why[f"asking: {type(e).__name__}"] += 1
                    new = None
            self.tm["solver"] += time.time() - t0
            if new is None:
                self.n["none"] += 1
                tell(key, "u_late" if self.late else "u_no")
                continue
            conc, m.val = dict(m.conc), {}
            m.conc.update(new)
            on = next((at for g_, at in rows if g_ is True or m.ev(g_)), None)
            if on is None:
                self.why["the model says it is not so"] += 1
                tell(key, "u_odd")
                m.conc, m.val = conc, {}
                continue
            at = on if isinstance(on, int) else m.ev(on)
            w2 = FL.child_of(self.p, m, f, new)
            m.conc, m.val = conc, {}
            # (what was put in and is not read by then is not there)
            del w2.results[first + max(at, own):first + own + n]
            self.n["answers"] += 1
            self.play(w2, key if only is None else goes, u, w, deep)

    def solve(self, m, goal, tries, until, behind=0):
        """Inputs of a part with which a condition of it holds: {input
        byte: value}, those that are other than they are; or None.

        What the condition reads is free, the rest is as it is.  Numbers
        hold digits, and what the runtime computes (FL.Computed) is told
        as it is found out; without the digits where that has no answer.
        The time for one question doubles each time its place is asked
        from again, and is the longer the more waits behind it: one that
        thirty outcomes wait for is worth the time of thirty."""
        z3 = self.search.z3
        if m.conv is None:
            # (one for all questions of a table: they share most of it)
            m.conv = AN.Told(z3, T.workspace(z3))
        conv = m.conv
        # (what a table says may be millions of terms: to put them to the
        # solver has as long as the question itself, and counts as one)
        limit = min(LONG * (1 << min(tries + behind.bit_length() // 2, 8)),
                    max(self.search.seconds / 4, LONG))
        conv.by = min(until, time.time() + limit)
        conv.add([goal])
        mine = sorted(m.inputs_of(goal))
        lims = list({id(c): c for c in map(m.lim.get, mine)
                     if c is not None and type(c) is T.N}.values())
        # (with the bytes that it is said of together: the two of a file
        # status, see follow.Asker.tied())
        mine = sorted({*mine, *(n.a[0] for c in lims for n in T.cone([c])
                                if n.op == "var")})
        digits = {}
        for n in T.cone([goal]):
            x = n.a[0] if n.op in ("digit", "within") else None
            if type(x) is T.N and x.op == "var":
                if n.op == "digit":
                    digits.setdefault(x.a[0], ((48, 57),))
                elif n.a[1] == ((0x70, 0x79),):
                    digits[x.a[0]] = ((48, 57), (0x70, 0x79))
        soft = [m.soft.get(i) if m.soft.get(i) is not None else
                T.within(T.var(i), digits[i]) if i in digits else None
                for i in mine]
        soft = [c for c in soft if type(c) is T.N]
        conv.add(lims + soft)
        hard = [conv.one(c, "t") for c in (goal, *lims)]
        comp = FL.Computed(z3, conv, [goal])
        hard += comp.usual()
        # (asking again for what the runtime computes is the same question:
        # all of it together has no more than AGAIN times as long)
        until = min(until, time.time() + AGAIN * limit)
        conv.by = None
        # With the digits and without them, in turns, each time with twice
        # as long: which of the two is quick is not known before, and the
        # one that is not may take any time.
        forms = [[conv.one(c, "t") for c in soft], []] if soft else [[]]
        step = LONG
        while forms:
            for like in list(forms):
                got = self.sat(m, conv, comp, hard, like, mine, step,
                               FL.TOLD * (1 + tries), until)
                if isinstance(got, dict):
                    return got
                if got == "unsat":
                    # (without the digits there is no answer at all)
                    forms = forms[1:] if like else []
                elif got == "late":
                    self.late = True
                    return None
            step *= 2
        return None

    def sat(self, m, conv, comp, hard, like, mine, step, times, until):
        """One form of a question, asked again with what is found out about
        what the runtime computes: {input byte: value}, "unsat", "unknown"
        (no answer in the time for one), or "late" (all its time is up)"""
        z3 = self.search.z3
        for _ in range(times):
            left = int(1000 * min(step, until - time.time()))
            if left <= 0:
                return "late"
            s = z3.SolverFor("QF_BV", ctx=conv.ctx)
            s.set("timeout", left)
            # (as in follow.Asker.solver: that step does not look at
            # the time, and may take hours)
            s.set("solve_eqs.context_solve", False)
            s.add(*hard, *like)
            self.why["a question to the solver"] += 1
            got = str(s.check())
            if got != "sat":
                if got != "unsat":
                    self.why["the solver had no answer in time"] += 1
                    got = "unknown"
                return got
            model, new = s.model(), {}
            for i in mine:
                v = model.eval(conv.vars[i]) if i in conv.vars else None
                if v is not None and z3.is_bv_value(v) \
                        and v.as_long() != m.conc[i]:
                    new[i] = v.as_long()
            say = comp.wrong(model, m, new)
            if not say:
                return new
            hard += say
        return "unknown"

    def play(self, w2, key, u, w, deep=0):
        g, t0 = self.g, time.time()
        dg = self.search.plays([w2])[0]
        self.tm["runs"] += time.time() - t0
        ended = dg.get("end")
        hit = key in set(map(tuple, dg.get("trail", ()))) if ended \
            else key in self.arrivals(w2)[3]
        self.n["took"] += hit
        self.search.tell(key, "u_ran")
        if hit:
            self.search.tell(key, "u_took")
        if not hit:
            self.fail[key] += 1
        name = self.named(u)
        if not ended:
            self.n["no end"] += 1
            if hit and deep < DEEP:
                self.odd.append((w2, key, deep))
            return
        if g.shows_new(dg) and g.consider(
                w2, dg, f"decision {key[0]} (line "
                f"{self.search.line.get(key[0])}) made to go "
                f"{'true' if key[1] else 'false'} in {name}, from the run of "
                f"w{w.id or 0:04d}", how="follow") is not None:
            self.n["kept"] += 1

    def end_it(self, w, key, deep, until):
        """A run that took an open outcome and does not end: the loop it
        stays in is asked for its way out, from where the run last came to
        the unit that has the loop, and from those around it."""
        self.n["to end"] += 1
        at, ended, _, trail = self.arrivals(w)
        if ended:
            return
        # the decisions it makes over and over, and the ways it never
        # goes at them there
        tail = trail[-len(trail) // 3:]
        often = collections.Counter(d for d, _ in tail)
        ways = set(tail)
        shut = {(d, not v) for d, v in ways if often[d] >= 3
                and (d, not v) not in ways}
        loops = {x for x in shut if x[0] in self.until}
        for want in (loops, shut - loops):
            ds = {d for d, _ in want}
            places = sorted({r[1] for r in at if self.inner(r[1]) & ds},
                            key=lambda u: len(self.inner(u)))
            for u in places[:3 + 2 * deep]:
                rows = [r for r in at if r[1] == u]
                if not rows or time.time() > until:
                    continue
                kept = self.n["kept"]
                self.ask(u, w, rows[-1], (), until, only=want, goes=key,
                         deep=deep + 1)
                if self.n["kept"] > kept:
                    self.n["ended"] += 1
                    return

    def say(self):
        g = self.g
        g.log(f"units: {len(self.tried)} places asked; " + ", ".join(
            f"{k} {v}" for k, v in self.n.items()) + "; " + ", ".join(
            f"{k} {v:.1f} s" for k, v in self.tm.items()))
        for k, v in self.why.most_common(12):
            g.log(f"units: {v} times: {k}")


class Leads:
    """The way out of the loops that runs stay in (follow.py's led_out()),
    as a search of its own"""

    def __init__(self, s):
        self.s, s.led_apart = s, True

    def ready(self):
        """Is there such a run?  (If not it has no part of the time)"""
        return bool(self.s.direct.strays or self.s.direct.unseen)

    def __call__(self, until):
        self.s.leads(until)


def had_by(g):
    """(outcomes asked for that are taken, others, witnesses)"""
    n = sum(1 for d, _ in g.covered if g.is_goal(d))
    return n, len(g.covered) - n, len(g.witnesses)


def paid_for(was, now):
    """What a search is paid for between two had_by(): the outcomes that
    are asked for, and of the others no more than one for a run (code
    that is run and not counted may have a thousand of them in a row,
    and one run that takes them all is one step)"""
    goals, others, runs = (b - a for a, b in zip(was, now))
    return goals + min(others, runs)


def in_turns(g, steps, seconds, paid):
    """The searches [(name, a turn of it until a time)] in turns, until
    the round's time is up or none finds anything: (outcomes each found,
    seconds each had, what the next round is told: see kept.save()).
    paid: what the round before told."""
    n = len(steps)

    def ready(step):
        return getattr(step, "ready", lambda: True)()
    # (to run the witnesses given may take a good part of the round)
    begun, end, idle = time.time(), g.t0 + seconds, 0
    part = n * max(seconds / 40, 4.0)
    # (half of what the round before says: this one is to see for itself)
    found, spent = [0.0] * n, [1.0] * n
    over = [0.0] * n            # what its turns took too much, given back
    for i, (name, _) in enumerate(steps):
        got, by, late = paid.get(name, (0, 0, 0))
        found[i], spent[i] = got / 2, max(by / 2, 1.0)
        # (in the next round, if this one ends before that)
        over[i] = min(late, seconds / 2)
    total, took, dead = [0] * n, [0.0] * n, set()
    dull = [0] * n              # turns in a row that found nothing
    while time.time() < end and idle < 2:
        had, waits = (len(g.covered), len(g.witnesses)), False
        # (the one that found most for its time first: where a run takes
        # seconds, the round may end before each has had a turn)
        for i in sorted(range(n), key=lambda i: -found[i] / spent[i]):
            name, step = steps[i]
            if i in dead or time.time() >= end:
                continue
            if not ready(step):
                continue
            rate = [(f + 1) / sp if ready(steps[k][1]) else 0.0
                    for k, (f, sp) in enumerate(zip(found, spent))]
            # (one that finds nothing turn after turn has less and less)
            share = max(LEAST / (1 << min(dull[i] // 2, 3)),
                        rate[i] / sum(rate))
            t0, was, mine = time.time(), len(g.covered), part * share
            before = had_by(g)
            if over[i] >= mine and not took[i] \
                    and t0 > begun + (end - begun) * OWES:
                # (what it owes from the round before is let go: none is
                # left out of a round, there are new runs to look at)
                over[i] = 0.0
            if over[i] >= mine:
                # (one question of it may take longer than a turn)
                over[i] -= mine
                waits = True
                continue
            mine -= over[i]
            g.deadline = min(end, t0 + mine)
            try:
                step(g.deadline)
            except KeyboardInterrupt:
                # (the round is over now: what it has to say, and to
                # tell the next one, is said and told all the same)
                g.stopped, end = True, 0.0
            except Exception as e:      # noqa: BLE001
                import traceback
                at = traceback.extract_tb(e.__traceback__)[-1]
                where = f"{type(e).__name__} at " \
                        f"{at.filename.rsplit('/', 1)[-1]}:{at.lineno}"
                errs = g.errors.setdefault(name, [])
                errs.append(where)
                g.log(f"units: {name} is stopped by {where}; the others go on")
                # (what it was at is behind it: the next turn may be at
                # something else)
                if len(errs) >= ERRORS:
                    dead.add(i)
            used, got = time.time() - t0, len(g.covered) - was
            over[i] = max(0.0, used - mine)
            dull[i] = 0 if got else dull[i] + 1
            total[i] += got
            took[i] += used
            found[i] = found[i] / 2 + paid_for(before, had_by(g))
            spent[i] = spent[i] / 2 + max(used, 0.05)
        if waits or (len(g.covered), len(g.witnesses)) != had:
            idle = 0
        else:
            idle += 1
    return total, took, {name: [found[i], spent[i], over[i]]
                         for i, (name, _) in enumerate(steps)}


def run(g, seconds, source=None, context=True):
    """--method units: direct.py's search, follow.py's, this one and,
    where the program is performed in part by code that is not counted
    (--skip-paragraphs, --goal-lines), the one that asks for what such
    code answers (answers.py), in turns, each from all the witnesses
    there are.  A turn is the longer the more its search found in its
    last turns, those of the round before too, and has it before the
    others; each has at least a part of the time (LEAST), and one
    that has nothing to do leaves its time to the others.  context:
    with the map of the program's context (context.py)"""
    from direct import Direct
    d, s = Direct(g), FL.Search(g)
    # (where the run with nothing set does not end, follow.py leads one
    # to its end: that is a run for direct.py too)
    d.begin(seconds)
    if not s.begin(seconds, None, d):
        return
    if context:
        CX.watch(s)
    t, c = Tables(s), [CL.Clear(s)]
    if s.map is not None:
        c.append(CL.Clear(s, True))
    paid = kept.load(g, s, t, c, source) if source else {}
    steps = [("direct", lambda by: d.turns()), ("follow", s.turns),
             ("led out", Leads(s)), ("units", t.turn),
             ("clear", CL.together(g, c))]
    say = None
    if AN.interface(s):
        # (as in answers.requests(): a run it gave records to is that run
        # to follow.py as well)
        whole = s.lengthened
        s.lengthened = lambda w, dg: s.lit.get(w.key()) or whole(w, dg)
        ask, say = AN._requests(s, time.time(), whole)
        steps.append(("requests", ask))
    ready = time.time() - g.t0
    total, took, paid = in_turns(g, steps, seconds, paid)
    s.spent = {"before the search": [0, round(ready)], **{
        name: [total[i], round(took[i]), *g.errors.get(name, ())]
        for i, (name, _) in enumerate(steps)}}
    g.deadline = time.time() if g.stopped else g.t0 + seconds
    d.end()
    s.end()
    kept.save(g, s, t, c, paid)
    for i, (name, _) in enumerate(steps):
        g.log(f"units: {name}: {total[i]} outcomes in {took[i]:.0f} s")
    if len(c) > 1:
        g.log(f"units: of clear, by the map of the context: {c[1].got} "
              f"outcomes in {c[1].took:.0f} s")
    if say is not None:
        say()
    t.say()
    for x in c:
        x.say()
    # (ru_maxrss: bytes on a Mac, kilobytes elsewhere)
    most = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / (
        1 << 30 if sys.platform == "darwin" else 1 << 20)
    g.log(f"units: at most {most:.1f} GB in this process; {len(d.shown)} runs "
          f"remembered with {d.long} decisions, {len(d.heap)} changes on the "
          f"list, {len(d.unended)} runs that do not end wait")
    if g.stopped:
        raise KeyboardInterrupt
