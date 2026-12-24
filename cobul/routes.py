"""routes.py - what has to happen first for a way no run has gone.

A way of a decision may wait for a value the decision tests: a flag, a
code a caller sets, a count.  Where that value comes from is a question
about the program as a graph.  Its nodes are a place of the program and
what is needed there (that an item holds such a value, or nothing any
more); its edges go backward, one statement at a time:

  - a MOVE of a constant to the item gives what is needed, or can not;
  - a MOVE of another item to it hands the need on to that item;
  - what input, a CALL or a computation leaves in it may be anything;
  - a condition on the item that the need contradicts can not be passed,
    and what one that is passed says of the item is needed as well;
  - a PERFORM is gone through from its end to its start, and left only
    to where it was come to from (a summary of each range and need);
  - a PERFORM of code that only stands for input (asks) is not gone
    into: what it writes may be anything, as what a READ gives.

Every way on the path that no run has gone costs one, and more the more
often it was asked for in vain; where nothing is needed any more, what
such a way itself needs is needed next.  The cheapest path to the start of the
program, or to a decision a run has come to where nothing is needed any
more, is then the route, and the first way on it that no run has gone
is what to ask for now.  A need that no path meets can not be met.

Nothing here is a claim about a run: a route names what is worth asking
for; the solver finds the input and the real program decides.
"""
import collections
import heapq

import solve
import unroll

STEP = 1 << 20          # one way no run has gone, in decisions passed
FIG = {"space": " ", "low": "\0", "high": "\xff", "zero": "0", "quote": '"',
       "null": "\0"}
SWAP = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
NOT = {"=": "<>", "<>": "=", "<": ">=", ">=": "<", ">": "<=", "<=": ">"}
OPS = {"!=": "<>", "not =": "<>", "==": "="}
BIG = 10 ** 40
NOTS = 12               # values an item is not to have, kept for one need
MOST = 100_000          # nodes looked at for one route
# functions of the runtime: which of their arguments they write; and
# those that write none
GIVE = solve.Machine.WRITES
KEEP = solve.Machine.READ_ONLY | {"cob_display", "cob_stop_run"}


class Places(unroll.Graph):
    """The graph of the program, and which statement each place is"""

    def __init__(self, p, ends=()):
        self.item, self.cond, self.kept = {}, {}, []
        super().__init__(p, ends)

    def node(self, x, nxt):
        n = super().node(x, nxt)
        if not isinstance(x, dict):
            return n
        if "if" in x and x.get("id") is not None:
            self.cond.setdefault(x["id"], x["if"])
        elif x.get("file") and "body" in x and "stmt" in x:
            self.item.setdefault(self.ftest[id(x)], []).append(("file", x))
        elif "search" in x:
            self.item.setdefault(n, []).append(("any", x.get("index")))
        elif not any(k in x for k in ("label", "ret", "body", "if", "perform",
                                      "goto", "leave")):
            self.item.setdefault(n, []).append(("leaf", x))
        return n

    def perform(self, x, nxt):
        vs = x.get("varying") or []
        for v in vs:
            if v.get("id") is not None and "until" in v:
                self.cond.setdefault(v["id"], v["until"])
        first = [{"op": "move", "from": v["init"], "to": [v["name"]]}
                 for v in vs if "init" in v and "name" in v]
        if len(vs) > 1 and len(first) == len(vs):
            # (what is varied inside begins again each time what is
            # around it goes on)
            x = {**x, "varying": [
                {**v, "step": [*(v.get("step") or []), *first[i + 1:i + 2]]}
                for i, v in enumerate(vs)]}
        self.kept.append((x, first))
        n = super().perform(x, nxt)
        return self.seq(first, n) if first else n


# What is needed of an item: (range, test).  range: (root, from, to,
# field or None for text).  test: for text (True, texts it may be) or
# (False, texts it may not be); for a number a tuple of (from, to).
def holds(test, v):
    if isinstance(v, int):
        return any(a <= v <= b for a, b in test)
    return (v in test[1]) == test[0]


def cut(a, b):
    """What two lists of (from, to) have in common"""
    return tuple((max(x[0], y[0]), min(x[1], y[1])) for x in a for y in b
                 if max(x[0], y[0]) <= min(x[1], y[1]))


class Routes:
    """start: {storage: the bytes the program begins with}; given: the
    storage that is told it from outside, where it may be anything;
    asks: {(from, thru) of a PERFORM that stands for input: [(storage,
    from, to) it may write]} (answers.interface())"""

    def __init__(self, p, ends=(), start=None, given=(), asks=None):
        self.p, self.f, self.asks = p, p.fields, asks or {}
        self.start = {k: v for k, v in (start or {}).items()
                      if k not in given and p.fields[k].get("storage")
                      in ("WORKING-STORAGE", "LOCAL-STORAGE")}
        self.g = g = Places(p, ends)
        self.way = {n: k for k, n in g.arm.items()}
        self.back = [[] for _ in g.succ]
        for a, out in enumerate(g.succ):
            if a not in g.call:
                for b, _ in out:
                    self.back[b].append(a)
        self.after = collections.defaultdict(list)      # place -> PERFORMs
        self.of_range = collections.defaultdict(list)   # range -> PERFORMs
        for c, (a, b, to) in g.call.items():
            self.after[to].append(c)
            self.of_range[a, b].append(c)
        # place -> the ranges it may be come to in ((): in none)
        self.inside = [[] for _ in g.succ]
        self.within((), g.start, None)
        for a, b in self.of_range:
            if a in g.label:
                self.within((a, b), g.label[a], g.ret.get(b))
        self.first = collections.defaultdict(list)      # place -> labels
        for lab, n in g.label.items():
            self.first[n].append(lab)
        self.givers = None          # see comes_from()
        self.calls = self.ordered = None    # see nearest()
        self.busy = None            # storage -> what is written of it
        self.tests = None           # place -> the decision tested there
        self.writes = {n: [y for x in xs for y in self.written(*x)]
                       for n, xs in g.item.items()}
        busy = collections.defaultdict(set)
        for rows in self.writes.values():
            for r, _ in rows:
                busy[r[0]].add(r[1:3])
        self.busy = busy

    def within(self, rng, at, end):
        """Marks the places come to from `at` before the range ends"""
        g, seen, todo = self.g, {at}, [at]
        while todo:
            n = todo.pop()
            self.inside[n].append(rng)
            if n == end:
                continue
            for m in ([g.call[n][2]] if n in g.call
                      else [m for m, _ in g.succ[n]]):
                if m not in seen:
                    seen.add(m)
                    todo.append(m)

    # ---- items and values
    def of(self, o):
        """(range, is it one item at a known place?) of an operand"""
        if not isinstance(o, dict) or "f" not in o:
            return None, False
        f = x = self.f[o["f"]]
        lo, hi, one = f["offset"], f["offset"] + f["size"], True
        while x is not None:
            if "occurs" in x:
                lo, one = x["offset"], False
                hi = lo + x["size"] * int(x["occurs"].get("max") or 1)
            x = self.f[x["parent"]] if x["parent"] is not None else None
        root = self.p.root[f["id"]]
        if one and "off" in o:
            a, n = self.lit(o["off"]), self.lit(o.get("len"))
            if a is not None and a[0] == "n" and (
                    o.get("len") is None or n is not None and n[0] == "n"):
                lo += a[1] - 1
                return (root, lo, lo + n[1] if n else hi, None), True
            one = False
        number = one and f.get("type") == "numeric" and not f.get("scale")
        return (root, lo, hi, f["id"] if number else None), one

    @staticmethod
    def lit(o):
        if not isinstance(o, dict):
            return None
        if "n" in o and not o.get("scale"):
            try:
                n = int(o["n"])
            except (TypeError, ValueError):
                return None
            return "n", -n if (o.get("sign") or 0) < 0 < n else n
        return next(((k, o[k]) for k in "sc" if k in o), None)

    def known(self, o):
        """A constant, or what an item begins with that no statement
        writes to: a constant too"""
        v = self.lit(o)
        if v is None and self.busy is not None:
            r, one = self.of(o)
            data = self.start.get(r[0]) if one else None
            if data is not None and r[2] <= len(data) and not any(
                    lo < r[2] and r[1] < hi for lo, hi in self.busy[r[0]]):
                data = bytes(data[r[1]:r[2]])
                if r[3] is None:
                    f = self.f[o["f"]]
                    if f.get("type") != "numeric":
                        return "s", data.decode("latin-1")
                elif self.f[r[3]].get("usage") == "DISPLAY" \
                        and data.isdigit():
                    return "n", int(data)
        return v

    def value(self, r, v):
        """A constant as the item holds it; None: not known"""
        if v is None:
            return None
        k, x = v
        if r[3] is not None:
            if k == "n":
                return x
            if k == "c":
                return 0 if x == "zero" else None
            return int(x) if x.isdecimal() else None
        n = r[2] - r[1]
        if k == "s":
            return (x + " " * n)[:n]
        if k == "c" and x in FIG:
            return FIG[x] * n
        if k == "n" and 0 <= x < 10 ** n:
            return str(x).zfill(n) if len(str(x)) == n else None
        return None

    def written(self, kind, x):
        """[(range, what it is given: ("=", constant), ("<", operand) or
        None for anything)] of a statement"""
        out = []

        def every(o):
            if isinstance(o, list):
                for y in o:
                    every(y)
            elif isinstance(o, dict):
                if "f" in o:
                    r = self.of(o)[0]
                    if r is not None:
                        out.append((r, None))
                for y in o.values():
                    every(y)
        if kind == "file":
            f = self.p.files.get(x["file"]) or {}
            every(f.get("status"))
            for i in f.get("records", ()):
                every({"f": i})
            every(x["body"][-1:])
        elif kind == "leaf" and x.get("op") == "move":
            c = self.lit(x["from"])
            for t in x["to"]:
                r, one = self.of(t)
                if r is None or not one:
                    every(t)
                else:
                    out.append((r, ("=", c) if c is not None
                                else ("<", x["from"])))
        elif kind == "leaf" and x.get("op") in ("arith", "compute"):
            every(x["to"])
        elif kind == "leaf" and (x.get("do") in KEEP or str(
                x.get("do", "")).startswith("cob_is_")):
            pass
        elif kind == "leaf" and x.get("do") in GIVE:
            # (what it only reads is what it was)
            args = x.get("args") or []
            every([args[i] for i in GIVE[x["do"]] if i < len(args)])
        else:
            every(x)
            if kind == "leaf" and ("call" in x or str(
                    x.get("do", "")).startswith("cob_call")):
                out += [((self.p.root[f["id"]], f["offset"],
                          f["offset"] + f["size"], None), None)
                        for f in self.f if f["parent"] is None
                        and f.get("storage") not in (
                            "WORKING-STORAGE", "LOCAL-STORAGE", "FILE")]
        return out

    # ---- needs
    def of_test(self, c, way):
        """What a condition going a way needs: a list of alternatives,
        each a list of needs.  [[]]: nothing that is known."""
        free = [[]]
        if not isinstance(c, dict):
            return free
        if "not" in c:
            return self.of_test(c["not"], not way)
        if "or" in c or "and" in c:
            each = [self.of_test(y, way) for y in c.get("or", c.get("and"))]
            if ("or" in c) == way:
                return [a for e in each for a in e][:16]
            out = free
            for e in each:
                out = [a + b for a in out for b in e][:16]
            return out
        if "cmp" not in c:
            return free
        op = OPS.get(c["cmp"], c["cmp"])
        for a, b, turned in ((c["l"], c["r"], 0), (c["r"], c["l"], 1)):
            r, one = self.of(a)
            if not one:
                continue
            v = self.value(r, self.known(b))
            if v is None:
                continue
            o = SWAP.get(op, op) if turned else op
            o = o if way else NOT.get(o)
            if isinstance(v, int):
                t = {"=": ((v, v),), "<>": ((-BIG, v - 1), (v + 1, BIG)),
                     "<": ((-BIG, v - 1),), "<=": ((-BIG, v),),
                     ">": ((v + 1, BIG),), ">=": ((v, BIG),)}.get(o)
            else:
                t = {"=": (True, frozenset([v])),
                     "<>": (False, frozenset([v]))}.get(o)
            if t is not None:
                return [[(r, t)]]
        return free

    def clash(self, need, c, way):
        """Can the condition not go that way with what is needed?"""
        for alt in self.of_test(c, way):
            if not any(r == need[0] and self.apart(t, need[1])
                       for r, t in alt):
                return False
        return True

    def both(self, need, c, way):
        """What is needed before a condition that goes that way, where
        what comes after it needs `need`: what the condition says of the
        same item is needed with it.  (A caller that gives a routine a
        value the need would take, but for which the routine goes another
        way before, is no way to it.)"""
        alts = self.of_test(c, way)
        if len(alts) != 1:
            return need
        q, t = need
        for r, u in alts[0]:
            if r != q:
                continue
            if isinstance(t[0], tuple) or isinstance(u[0], tuple):
                if isinstance(t[0], tuple) and isinstance(u[0], tuple):
                    t = cut(t, u) or t
            elif t[0] and u[0]:
                t = True, t[1] & u[1]
            elif t[0] or u[0]:
                yes, no = (t, u) if t[0] else (u, t)
                t = True, yes[1] - no[1]
            elif len(t[1] | u[1]) <= NOTS:
                t = False, t[1] | u[1]
        return q, t

    @staticmethod
    def apart(a, b):
        if isinstance(a[0], tuple) or isinstance(b[0], tuple):
            return isinstance(a[0], tuple) and isinstance(b[0], tuple) \
                and not cut(a, b)
        if a[0] and b[0]:
            return not (a[1] & b[1])
        if a[0] or b[0]:
            yes, no = (a, b) if a[0] else (b, a)
            return yes[1] <= no[1]
        return False

    def before(self, need, n):
        """What was needed before the statement at a place, for the need
        after it: the same, another one, None (it may give what is
        needed) or False (it gives something else)"""
        for r, what in reversed(self.writes.get(n, ())):
            q, t = need
            if r[0] != q[0] or r[1] >= q[2] or q[1] >= r[2]:
                continue
            if what is not None and what[0] == "<":
                v = self.known(what[1])
                what = what if v is None else ("=", v)
            if what is None or r[1] > q[1] or r[2] < q[2]:
                return None
            if what[0] == "=":
                if r[:3] == q[:3]:
                    v = self.value(q, what[1])
                    if v is None and q[3] is None and r[3] is not None:
                        return None
                elif r[3] is None and what[1][0] == "c":
                    v = self.value(q, what[1])
                elif r[3] is None and what[1][0] == "s" and q[3] is None:
                    v = self.value(r, what[1])[q[1] - r[1]:q[2] - r[1]]
                else:
                    v = None
                if v is None:
                    return None
                return None if holds(t, v) else False
            need = self.handed(need, r, what[1])
            if need is None:
                return None
        return need

    def handed(self, need, r, src):
        """The need of what is moved to an item from one of the item"""
        (_, lo, hi, num), t = need
        s, one = self.of(src)
        if not one:
            return None
        if num is not None:
            # (a number from a number of no other places)
            if r[3] == num and s[3] is not None:
                return s, t
            f = self.f[num]
            if r[3] is None and s[3] is None and f.get("usage") == "DISPLAY" \
                    and hi - r[1] <= s[2] - s[1]:
                at = s[1] + lo - r[1]
                g = next((x["id"] for x in self.f
                          if self.p.root[x["id"]] == s[0]
                          and x["offset"] == at and x["size"] == hi - lo
                          and x.get("type") == "numeric"
                          and x.get("usage") == "DISPLAY"
                          and x.get("scale") == f.get("scale")), None)
                return ((s[0], at, at + hi - lo, g), t) if g else None
            return None
        if r[3] is not None or s[3] is not None:
            return None
        at, end = s[1] + lo - r[1], s[1] + hi - r[1]
        if end <= s[2]:
            return (s[0], at, end, None), t
        if at >= s[2]:
            return None
        k = s[2] - at           # (what is beyond it is filled with spaces)
        vs = frozenset(v[:k] for v in t[1] if not v[k:].strip(" "))
        return (s[0], at, s[2], None), (t[0], vs)

    def comes_from(self, d):
        """Where what a decision tests may come from, in words: what
        gives it a value anywhere in the program, and what gives those
        items theirs"""
        if self.givers is None:
            self.givers = collections.defaultdict(list)
            for n, xs in self.g.item.items():
                for kind, x in xs:
                    for r, what in self.written(kind, x):
                        how = ("a file" if kind == "file" else
                               "constants" if what and what[0] == "=" else
                               "" if what else
                               "a computation" if x.get("op") in (
                                   "arith", "compute")
                               else "a table or a part of an item"
                               if x.get("op") == "move" else
                               "a called program or another statement"
                               ) if isinstance(x, dict) else "a search"
                        self.givers[r[0]].append((r, how, what))
        todo, seen, out = [], set(), set()

        def items(o):
            if isinstance(o, list):
                for y in o:
                    items(y)
            elif isinstance(o, dict):
                if "f" in o:
                    r = self.of(o)[0]
                    if r is not None and r[:3] not in seen:
                        seen.add(r[:3])
                        todo.append(r)
                for y in o.values():
                    items(y)
        if self.g.cond.get(d) is None:
            return ["the statement itself"]     # (AT END, INVALID KEY, ...)
        items(self.g.cond.get(d))
        while todo and len(seen) < 400:
            q, none = todo.pop(), True
            for r, how, what in self.givers[q[0]]:
                if r[1] < q[2] and q[1] < r[2]:
                    none = False
                    if how:
                        out.add(how)
                    elif "x" in what[1]:
                        out.add("a file")       # (READ ... INTO)
                    elif "fn" in what[1]:
                        out.add("a function")
                        items(what[1])
                    else:
                        items(what[1])
            if self.f[q[0]].get("storage") == "LINKAGE":
                out.add("the caller of the program")
            elif none:
                out.add("what it begins with")
        return sorted(out)

    # ---- the way there
    def route(self, d, need, gone, vain=None):
        """(cost, the first way on the cheapest route to decision d with
        a need that no run has gone, or None where runs have gone all of
        it, or that is not known); None: there is no route.  Where the
        program is too large to look at all of it, the route is the
        cheapest one as far as it was looked at."""
        g, start = self.g, self.g.test.get(d)
        if start is None:
            return 0, None
        vain = vain or {}
        if self.tests is None:
            self.tests = {n: x for x, n in g.test.items()}
        come = {x for x, _ in gone}
        best, done, heap, k = {}, set(), [], 0
        exits = collections.defaultdict(dict)
        callers = collections.defaultdict(list)
        began, known = {}, (0, None)

        def add(cost, ctx, n, need, front):
            nonlocal k
            at = (ctx, n, need)
            if at not in done and cost < best.get(at, 1 << 60):
                best[at] = cost
                k += 1
                heapq.heappush(heap, (cost, k, at, front))
        for rng in self.inside[start]:
            add(0, rng, start, need, None)
        while heap:
            cost, _, at, front = heapq.heappop(heap)
            if at in done:
                continue
            done.add(at)
            if front is not None:
                known = cost, front
            if len(done) > MOST:
                return known
            ctx, n, need = at
            # (ctx: the PERFORM that is at work there: (from, thru), and
            # where the route went into it by its end, the need there;
            # (): none, the program itself)
            if not ctx and n == g.start and self.begins(need):
                return cost, front
            # (nothing is needed any more where a run has been: that run
            # came there from the start.  Not so inside a PERFORM the
            # route went into by its end: the run may have come there from
            # another place)
            if need is None and front is not None and len(ctx) < 3 \
                    and self.tests.get(n) in come:
                return cost, front
            for lab in self.first.get(n, ()):
                if len(ctx) == 2 and lab == ctx[0]:
                    for c in self.of_range[ctx]:
                        for rng in self.inside[c]:
                            add(cost, rng, c, need, front)
                elif ctx and lab == ctx[0]:
                    if need not in exits[ctx]:
                        exits[ctx][need] = (cost - began[ctx], front)
                        for c2, ctx2, cost2, front2 in callers[ctx]:
                            add(cost2 + cost - began[ctx], ctx2, c2, need,
                                front or front2)
            for c in self.after.get(n, ()):
                a, b, _ = g.call[c]
                if (a, b) in self.asks:
                    gives = need is not None and any(
                        r == need[0][0] and lo < need[0][2]
                        and need[0][1] < hi for r, lo, hi in self.asks[a, b])
                    add(cost, ctx, c, None if gives else need, front)
                    continue
                if b not in g.ret:
                    continue
                inner = (a, b, need)
                if inner not in began:
                    began[inner] = cost
                    add(cost, inner, g.ret[b], need, None)
                callers[inner].append((c, ctx, cost, front))
                for nd, (more, fr) in list(exits[inner].items()):
                    add(cost + more, ctx, c, nd, fr or front)
            arm = self.way.get(n)
            # (what comes to the end of its range goes back from there)
            end = g.ret.get(ctx[1]) if ctx else None
            for m in self.back[n]:
                if m == end:
                    continue
                nd, extra, fr = need, 0, front
                if arm is not None:
                    extra = 1
                    if arm not in gone:
                        extra += STEP * (1 + vain.get(arm, 0))
                        fr = arm
                    c = g.cond.get(arm[0])
                    if nd is not None and c is not None:
                        if self.clash(nd, c, arm[1]):
                            continue
                        nd = self.both(nd, c, arm[1])
                    if nd is None and arm not in gone:
                        # (nothing is needed any more but what this way
                        # itself needs)
                        for alt in self.of_test(c, arm[1]):
                            add(cost + extra, ctx, m,
                                alt[0] if alt else None, fr)
                        continue
                if nd is not None and m in self.writes:
                    nd = self.before(nd, m)
                    if nd is False:
                        continue
                add(cost + extra, ctx, m, nd, fr)
        return None

    def walk(self, rng, gone, vain, through):
        """{place: (cost, first way no run has gone)} of the cheapest
        ways from where a range begins ((): the program), to its end.
        through: the same of the ranges performed in it, all through."""
        g = self.g
        at, end = (g.label[rng[0]], g.ret[rng[1]]) if rng else (g.start, None)
        out, k, best = {}, 0, {at: 0}
        heap = [(0, 0, at, None)]
        while heap:
            cost, _, n, front = heapq.heappop(heap)
            if n in out:
                continue
            out[n] = cost, front
            if n == end:
                continue
            if n in g.call:
                a, b, to = g.call[n]
                got = (1, None) if (a, b) in self.asks else through.get((a, b))
                ways = [(to, *got)] if got is not None else ()
            else:
                ways = []
                for m, _ in g.succ[n]:
                    arm = self.way.get(m)
                    if arm is None:
                        ways.append((m, 0, None))
                    elif arm in gone:
                        ways.append((m, 1, None))
                    else:
                        ways.append((m, 1 + STEP * (1 + vain.get(arm, 0)),
                                     arm))
            for m, more, arm in ways:
                c = cost + more
                if m not in out and c < best.get(m, 1 << 60):
                    best[m] = c
                    k += 1
                    heapq.heappush(heap, (c, k, m, front or arm))
        return out

    def nearest(self, gone, vain=None):
        """{decision: the first way no run has gone on the cheapest way
        from the start of the program to it (None: runs have gone all of
        it)}, for every decision there is a way to, by one pass forward
        over all ranges.  What a way needs is not looked at (route()
        does).  A PERFORM is gone past at the cost of the cheapest way
        through what it performs: where that may end the program the way
        out of it is on the way only of who has to go in.  A caller that
        performs a routine for errors only when there is one goes by."""
        g, vain = self.g, vain or {}
        if self.calls is None:
            # what each range performs, and the ranges in an order in
            # which each comes after those it performs
            self.calls = collections.defaultdict(list)
            for c, (a, b, _) in g.call.items():
                if a in g.label and b in g.ret:
                    for rng in self.inside[c]:
                        self.calls[rng].append((c, (a, b)))
            done, self.ordered = set(), []
            for top in [(), *self.of_range]:
                todo = [(top, False)]
                while todo:
                    rng, left = todo.pop()
                    if left:
                        self.ordered.append(rng)
                    elif rng not in done and (not rng or rng[0] in g.label
                                              and rng[1] in g.ret):
                        done.add(rng)
                        todo.append((rng, True))
                        todo += [(r, False) for _, r in self.calls[rng]
                                 if r not in done]
        through, walks = {}, {}
        for rng in self.ordered:
            walks[rng] = self.walk(rng, gone, vain, through)
            if rng and g.ret[rng[1]] in walks[rng]:
                through[rng] = walks[rng][g.ret[rng[1]]]
        begin, heap, k = {}, [(0, 0, (), None)], 0
        while heap:
            cost, _, rng, front = heapq.heappop(heap)
            if rng in begin or rng not in walks:
                continue
            begin[rng] = cost, front
            for c, r in self.calls[rng]:
                got = walks[rng].get(c)
                if got is not None and r not in begin:
                    k += 1
                    heapq.heappush(heap, (cost + got[0], k, r,
                                          front or got[1]))
        out = {}
        for d, n in g.test.items():
            rows = [(begin[r][0] + walks[r][n][0], k, r)
                    for k, r in enumerate(self.inside[n])
                    if r in begin and n in walks[r]]
            if rows:
                r = min(rows)[2]
                out[d] = begin[r][1] or walks[r][n][1]
        return out

    def begins(self, need):
        """May the program begin with it?"""
        if need is None:
            return True
        (root, lo, hi, num), t = need
        data = self.start.get(root)
        if data is None or hi > len(data):
            return True
        data = bytes(data[lo:hi])
        if num is None:
            return holds(t, data.decode("latin-1"))
        if self.f[num].get("usage") == "DISPLAY":
            return not data.isdigit() or holds(t, int(data))
        return any(data) or holds(t, 0)

    def first_for(self, arm, gone, vain=None):
        """(cost, way to ask for first) for a way of a decision: over
        the alternatives the cheapest, of the needs of one the dearest.
        None: it can not be gone."""
        c = self.g.cond.get(arm[0])
        out = None
        for alt in self.of_test(c, arm[1]):
            worst = (0, None)
            for need in alt:
                got = self.route(arm[0], need, gone, vain)
                if got is None:
                    worst = None
                    break
                if got[0] > worst[0]:
                    worst = got
            if worst is not None and (out is None or worst[0] < out[0]):
                out = worst
        return out
