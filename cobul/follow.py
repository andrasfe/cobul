#!/usr/bin/env python3
"""One run followed over the statement list, its inputs known and unknown
at once: an experiment.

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

of which only the conditions that share input bytes with ck are asked
of Z3.  The size is that of the run, not of the program.  An item set
to a literal under a simple test is "this if the test held, else that"
(both sides of such a test are run and joined), so a decision on such an
item is one on what the test read.

--follow N goes through the N witnesses that take most of what is asked
for and says, for each: whether the model made the run's decisions (it
is another reading of the program, and may differ from it), how long
that took, how many decisions depend on inputs and on what kind, how
many could be turned, and how many of the answers, run for real, turned
their decision with the decisions before it as they were.  Numbers and
lines only.  Nothing is added to the witnesses: it is a measurement.

From a prototype of a review of how to solve a decision for its inputs.
"""
from __future__ import annotations

import os
import time

import accept as A
import files as F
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


class Follow(solve.Machine):
    def __init__(self, program, start, results):
        super().__init__(program, start, outside=self.given,
                         deadline=time.time() + 120)
        self.results = iter(results)
        self.conc = {}          # input byte -> its value in this run
        self.val = {}           # node id -> value in this run
        self.what = []          # input byte -> (result number, field, byte)
        self.pc = []            # (condition, how it went, decision or None)
        self.nres = 0
        self.vars_of = {}
        self.goals = []         # (conditions before it, what to make true,
        #                          decision, way, place in the trail or None)
        self.merging = 0        # inside a decision both sides of which are run
        self.merge = not os.environ.get("FOLLOW_NO_MERGE")
        self._simple = {}
        self.lim = {}           # input byte -> what it can be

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

    def fresh(self, what, data):
        out = []
        for i, b in enumerate(data):
            k = len(self.what)
            self.what.append((*what, i))
            self.conc[k] = b
            out.append(T.var(k))
        return out

    def must(self, c, v=True, n=None):
        if not known(c):
            self.pc.append((c, bool(v), n, len(self.trail) - 1))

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
                s.write(at, off, self.fresh((k, f["id"]), d))
        rc = given.pop("return_code", 0)
        if file:
            st = given.pop("status", F.usual(x["stmt"], x["next"]))
            m.status = self.fresh((k, "status"), st.encode("latin-1"))
            ok = T.some(T.both(T.eq(m.status[0], ord(v[0])),
                               T.eq(m.status[1], ord(v[1])))
                        for v in F.statuses(x["stmt"], x["next"],
                                            file["organization"]))
            for b in m.status:
                self.lim[b.a[0]] = ok
            given.pop("record", None)
        f = p.return_code
        if f is not None and not file and "accept" not in x:
            s.write(p.root[f["id"]], f["offset"],
                    solve.bytes_of(p, f, str(rc)))
        for name, v in given.items():
            f = p.fields[int(name[1:])] if name[:1] == "#" \
                else p.by_name.get(name)
            if f:
                d = solve.bytes_of(p, f, v)
                s.write(p.root[f["id"]], f["offset"],
                        self.fresh((k, f["id"]), d))
        if file and x["stmt"] == "READ" and file["area"] is not None \
                and self.conc[m.status[0].a[0]] == 48 \
                and f"#{file['area']}" not in given:
            base = file["area"]
            size = min(file["max"], p.sizes[base]) or p.sizes[base]
            d = [self.ev(b) & 255 for b in s.read(base, 0, size)]
            s.write(base, 0, self.fresh((k, base), d))
        if file and file["status"] is not None:
            at, off, size, _ = m.place(file["status"], s)
            s.write(at, off, m.status[:size])
        return s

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
                self.plain(x["then"]) and self.plain(x["else"]))):
            self.merging += 1
            try:
                return super().decide(x, s, jumps)
            finally:
                self.merging -= 1
        return super().decide(x, s, jumps)

    def decision(self, n, x, s):
        try:
            c = self.condition(x, s)
        except Unsupported as e:
            self.give_up(s, f"line {self.line}: {e}")
            return None, None
        ok = n is not None and n >= 0
        if self.merging:
            # both ways, as the machine of solve.py does
            reached = bool(self.ev(s.guard))
            v = bool(self.ev(c))
            if ok and reached:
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
            self.trail.append((n, c, v))
            if not known(c):
                self.goals.append((len(self.pc), T.inv(c) if v else c, n,
                                   not v, len(self.trail) - 1))
        self.must(c, v, n)
        return (s, None) if v else (None, s)

    def act(self, fn, x, s):
        try:
            return fn(s)
        except Split as e:
            v = self.ev(e.node)
            self.must(T.equal(e.node, v))       # concretised: a subscript
            if v not in e.cases:
                self.give_up(s, f"line {self.line}: number out of range")
                return None
            old = s.known
            s.known = {**old, e.node.id: v}
            t = self.act(fn, x, s)
            if t is not None:
                t.known = old
            return t
        except Unsupported as e:
            self.give_up(s, f"line {self.line}: {e}")
            return None

    def learn(self, x, s, held):
        pass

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
        if x.get("id", -1) >= 0:
            v = bool(self.ev(exc))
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
                return out
            finally:
                self.merging -= 1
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

    # which input bytes a term depends on
    def inputs_of(self, c):
        got = self.vars_of.get(c.id)
        if got is None:
            got = self.vars_of[c.id] = frozenset(
                n.a[0] for n in T.cone([c]) if n.op == "var")
        return got


HIST = {}


def flips(m, z3, seconds=5.0, log=print, wanted=None, tries=6, blockers=0,
          until=None):
    """For every decision of the run that depends on an input: inputs
    with which the path is the same up to it and it goes the other way.
    Only the earlier conditions that share input bytes with it are
    asked for; first with every byte the decision does not read itself
    left as it is.  blockers: where a decision cannot go the other way
    on this path, the solver says which earlier conditions are in its
    way (the unsatisfiable core); that many of those, the ones in the
    way most often, are turned instead."""
    conv = T.ToZ3(z3, z3.Context())
    ctx = conv.ctx
    stats = {"sat": 0, "unsat": 0, "unknown": 0, "pinned": 0, "alone_ok": 0,
             "alone_breaks": 0, "turned_blockers": 0}
    times, sizes, out = [], [], []
    seen, asked = set(), {}
    prefix = [(d if w else T.inv(d)) for d, w, _, _ in m.pc]
    pvars = [m.inputs_of(d) for d in prefix]
    blocked = {}

    def ask(k, goal, core=False, count=True):
        own = set(m.inputs_of(goal))
        need, lims = set(own), {}
        take = [False] * k
        todo = True
        while todo:
            todo = False
            for i in range(k):
                if not take[i] and pvars[i] & need:
                    take[i] = todo = True
                    need |= pvars[i]
            for i in list(need):
                x = m.lim.get(i)
                if x is not None and id(x) not in lims:
                    lims[id(x)] = x
                    if not m.inputs_of(x) <= need:
                        need |= m.inputs_of(x)
                        todo = True
        idx = [i for i in range(k) if take[i]]
        roots = [prefix[i] for i in idx]
        zs = conv.add([*roots, goal, *lims.values(),
                       *[T.var(i) for i in need]])
        zroots, zgoal, zlims = zs[:len(roots)], zs[len(roots)], \
            zs[len(roots) + 1:len(roots) + 1 + len(lims)]
        s = z3.Solver(ctx=ctx)
        s.set("timeout", int(seconds * 1000))
        s.add(zgoal, *zlims)
        # the decision by itself: does what turns it keep the way to it?
        if roots and core and str(s.check()) == "sat":
            mo = s.model()
            inputs = dict(m.conc)
            for i in need:
                z = conv.vars.get(i)
                if z is not None:
                    inputs[i] = mo.eval(z, model_completion=True).as_long()
            vals = T.value(roots, inputs)
            alone = all((vals[r.id] if type(r) is N else r) for r in roots)
            stats["alone_ok" if alone else "alone_breaks"] += 1
        s.push()
        s.add(*zroots)
        s.push()
        s.add(*[conv.vars[i] == m.conc[i] for i in need - own
                if i in conv.vars])
        r = str(s.check())
        if r == "sat":
            stats["pinned"] += 1
        else:
            s.pop()
            r = str(s.check())
        sizes.append((len(roots), len(need)))
        if r == "sat":
            model = s.model()
            new = {}
            for i in need:
                z = conv.vars.get(i)
                if z is not None:
                    b = model.eval(z, model_completion=True).as_long()
                    if b != m.conc[i]:
                        new[i] = b
            return r, new
        if r == "unsat" and core and blockers:
            s = z3.Solver(ctx=ctx)
            s.set("timeout", int(seconds * 1000))
            s.set("unsat_core", True)
            s.add(zgoal, *zlims)
            names = {}
            for i, z in zip(idx, zroots):
                b = z3.Bool(f"p{i}", ctx)
                names[str(b)] = i
                s.assert_and_track(z, b)
            if str(s.check()) == "unsat":
                last = min((names[str(b)] for b in s.unsat_core()),
                           default=None)
                if os.environ.get("FOLLOW_TRACE"):
                    log(f"trace: goal blocked; core "
                        f"{sorted((names[str(b)], m.pc[names[str(b)]][2], m.pc[names[str(b)]][1]) for b in s.unsat_core())}"
                        f" of {len(idx)} conditions, k={k}")
                if last is not None:
                    last = next(j for j in range(last + 1)
                                if prefix[j] is prefix[last])
                    if count:
                        blocked[last] = blocked.get(last, 0) + 1
                    return r, last
        return r, None

    for k, goal, n, want, ti in m.goals:
        if until is not None and time.time() > until:
            break               # (the time for this run is up)
        key = (n, want)
        if key in seen and not os.environ.get("FOLLOW_ALL"):
            continue
        if wanted is not None:
            if key not in wanted or asked.get(key, 0) >= tries:
                continue
            asked[key] = asked.get(key, 0) + 1
        t0 = time.time()
        r, new = ask(k, goal, True)
        times.append(time.time() - t0)
        stats[r] += 1
        if r != "sat":
            HIST[key] = HIST.get(key, 0) + 1
        else:
            seen.add(key)
            out.append((ti, n, want, new, False))
    turned = set()
    for i in sorted(blocked, key=lambda i: -blocked[i])[:blockers]:
        # what is in the way may itself be kept by an earlier condition
        for _ in range(12):
            r, new = ask(i, T.inv(prefix[i]), True, False)
            if os.environ.get("FOLLOW_TRACE"):
                log(f"trace: blocker {i} {m.pc[i][1:]}: turning it is {r} "
                    f"{new}")
            if r != "unsat" or new is None:
                break
            i = new
        if i in turned:
            continue
        turned.add(i)
        if r == "sat":
            stats["turned_blockers"] += 1
            out.append((m.pc[i][3] if m.pc[i][2] is not None else None,
                        m.pc[i][2], not m.pc[i][1], new, True))
    return stats, times, sizes, out


def child_of(p, m, w, new):
    """The witness with these input bytes changed"""
    w2 = w.clone(origin="follow")
    w2.results = [{a: v for a, v in r.items() if a != "_cmd"}
                  for r in w2.results]
    for i, b in new.items():
        r, fid, j = m.what[i]
        while len(w2.results) <= r:
            w2.results.append({})
        res = w2.results[r]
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
    return w2


def run(g, count, source, seconds, log=print):
    """--follow: see the module"""
    import json
    from witgen import ENTRY, Witness
    try:
        import z3
    except ImportError:
        import sys
        sys.path.append(str(solve.Z3_HERE))
        import z3
    rows = [json.loads(x) for x in open(source)]

    def worth(row):
        return (sum(g.is_goal(d) for d, _ in row.get("outcomes", ())),
                len(row.get("outcomes", ())))
    rows.sort(key=worth, reverse=True)
    p = solve.Program(g.cwd, g.program, g.ends)
    c, _ = g.play(Witness(), until=(ENTRY, (0, 0)))
    if c is None:
        log("follow: the program does not start")
        return 1
    try:
        start = solve.start_of(p, lambda fid: bytes.fromhex(
            c.get(f"#{fid}", raw=True, prog=g.program)[0].get("hex") or ""))
    finally:
        g.shut(c)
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
        w.results = [{**x["result"], "_cmd": x["_cmd"], "_name": x["_name"],
                      **({"_op": x["_op"]} if x["_op"] != "call" else {})}
                     for x in dg["externals"]]
        w.rules = []
        results = [{**r.get("fields", {}),
                    "return_code": r.get("return_code", 0),
                    **{k: r[k] for k in ("status", "value", "hex") if k in r}}
                   for r in g.answers(w)]
        T.reset()
        t0 = time.time()
        m = Follow(p, {k: list(v) for k, v in start.items()}, results)
        try:
            solve.deep(m.run)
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
                                         blockers=4,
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
