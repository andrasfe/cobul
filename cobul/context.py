"""context.py - the context of a run and how it changes.

The context is the program's own storage, as far as tests depend on it:
the bytes that the conditions of its decisions read.  Which these are is
in the compiler's tables; what a run does to them is told by the runtime
("stops" with "context"): every event of a run says which of them are not
as they were at the event before.  So a run costs little more than one
without, and nothing is followed again to know its storage.

parts(p)           the parts of storage the program's decisions read
Course(parts, dg)  one run: what the context was at each of its decisions
Map(search)        all runs of a search: for every way of a decision that no
                   run has gone, where in which run the context was such that
                   the decision would have gone it.  That is another question
                   than whether a run came to the decision: many runs have
                   what it needs, but somewhere else, or no longer when they
                   are there.
"""
import bisect
import collections

import solve

PLACES = 12             # places a way's context is known to be had at, a
#                         run for each
LARGE = 256             # bytes of a table's or a long item's part that are
#                         told: the rest of it is not known


def operands(c, out):
    """The operands of a condition that are items"""
    if isinstance(c, list):
        for y in c:
            operands(y, out)
    elif isinstance(c, dict):
        if "f" in c:
            out.append(c)
        for y in c.values():
            operands(y, out)
    return out


def parts(p):
    """[(record, first byte, bytes)]: what the decisions of the program
    read, each byte in one part.  p: solve.Program"""
    import routes
    r = routes.Routes.__new__(routes.Routes)
    r.p, r.f, r.busy, r.start = p, p.fields, None, {}
    cuts, have = collections.defaultdict(set), collections.defaultdict(list)
    for c in routes.Places(p).cond.values():
        for o in operands(c, []):
            x = r.of(o)[0]
            if x is None:
                continue
            lo, hi = x[1], min(x[2], x[1] + LARGE)
            have[x[0]].append((lo, hi))
            cuts[x[0]] |= {lo, hi}
    out = []
    for rec, rows in sorted(have.items()):
        at = sorted(cuts[rec])
        for lo, hi in zip(at, at[1:]):
            if any(a <= lo and hi <= b for a, b in rows):
                out.append((rec, lo, hi - lo))
    return out


class Course:
    """What the context was in the course of a run.  dg: its digest
    (witgen.digest) with "steps": [(decisions made before it,
    [(part, bytes)])]"""

    def __init__(self, parts, dg):
        self.parts, self.steps = parts, dg.get("steps") or []
        self.of = collections.defaultdict(list)     # record -> parts
        for i, (rec, lo, n) in enumerate(parts):
            self.of[rec].append((lo, n, i))
        self.at = [[] for _ in parts]               # part -> the decisions
        self.was = [[] for _ in parts]              # ... and what it was
        for k, rows in self.steps:
            for i, data in rows:
                if self.at[i] and self.at[i][-1] == k:
                    self.was[i][-1] = data
                else:
                    self.at[i].append(k)
                    self.was[i].append(data)

    def part(self, i, k):
        """What a part was at the run's decision k, or None"""
        j = bisect.bisect_right(self.at[i], k) - 1
        return self.was[i][j] if j >= 0 else None

    def rows(self, ps):
        """What some parts were in the course of the run, together:
        [(decisions made before, (bytes of each))], one for each change"""
        out = []
        if len(ps) == 1:
            last = None
            for k, x in zip(self.at[ps[0]], self.was[ps[0]]):
                if x != last:
                    out.append((k, (x,)))
                    last = x
            return out
        now, last = [None] * len(ps), None
        steps = sorted((k, j, n) for j, i in enumerate(ps)
                       for n, k in enumerate(self.at[i]))
        for (k, j, n), after in zip(steps, steps[1:] + [(None,)]):
            now[j] = self.was[ps[j]][n]
            if after[0] != k and now != last:
                last = list(now)
                out.append((k, tuple(now)))
        return out

    def read(self, rec, lo, n, k):
        """The bytes of a record at decision k; None where not known"""
        out = [None] * n
        for a, m, i in self.of.get(rec, ()):
            if a < lo + n and lo < a + m:
                data = self.part(i, k)
                if data is not None:
                    for j in range(max(a, lo), min(a + m, lo + n)):
                        out[j - lo] = data[j - a]
        return out


class Map:
    def __init__(self, search):
        import routes
        self.s, self.p = search, search.p
        self.parts = parts(self.p)
        self.cond = routes.Places(self.p).cond
        self.needs = {}             # decision -> the parts it reads, or None
        self.tests = {}             # decision -> text_test()
        self.told = {}              # (decision, those parts' bytes) -> way
        self.gives = {}             # parts -> {their bytes: the outcomes
        #                             that were open and have what they need}
        self.had = {}               # outcome -> {decision the run made when
        #                             the context was so: the run}
        self.lost = set()           # those that a run had and lost before
        #                             it came to their decision
        self.m = solve.Machine(self.p, {
            k: list(v) for k, v in search.start.items()}, outside=None)
        self.t, self.seen = 0.0, 0

    def reads(self, d):
        """The parts a decision reads; None where not all of what it reads
        is told"""
        if d in self.needs:
            return self.needs[d]
        import routes
        r = routes.Routes.__new__(routes.Routes)
        r.p, r.f, r.busy, r.start = self.p, self.p.fields, None, {}
        out = set()
        for o in operands(self.cond.get(d), []):
            x = r.of(o)[0]
            if x is None or x[2] - x[1] > LARGE:
                out = None
                break
            out |= {i for i, (rec, lo, n) in enumerate(self.parts)
                    if rec == x[0] and lo < x[2] and x[1] < lo + n}
        got = self.needs[d] = tuple(sorted(out)) if out else None
        return got

    def text_test(self, d):
        """A decision that asks whether a text in a fixed place is or is
        not a constant (each WHEN of most EVALUATEs): (its first byte
        among those of the parts it reads, the one after its last, the
        constant without the spaces at its end, the way where it is
        that); None: another kind of test, which solve.Machine makes"""
        c, way = self.cond.get(d), True
        while isinstance(c, dict) and "not" in c:
            c, way = c["not"], not way
        if not isinstance(c, dict) or c.get("cmp") not in ("=", "<>") \
                or c.get("via") == "cob_cmp_numdisp":
            return None
        x, k = (c["l"], c["r"]) if "f" in c["l"] else (c["r"], c["l"])
        if "f" not in x or x.get("all") or len(operands(x, [])) != 1 \
                or "s" not in k or k.get("all"):
            return None
        try:
            rec, lo, n, attr = self.m.place(x, self.m.s0)
        except Exception:               # noqa: BLE001
            return None
        first = self.parts[self.reads(d)[0]]
        if attr[0] not in (solve.GROUP, solve.ALNUM) or first[0] != rec:
            return None
        return (lo - first[1], lo - first[1] + n,
                k["s"].encode("latin-1").rstrip(b" "),
                way is (c["cmp"] == "="))

    def would(self, d, data):
        """The way a decision goes where the parts it reads are so; None:
        not known"""
        if d not in self.tests:
            self.tests[d] = self.text_test(d)
        t = self.tests[d]
        if t is not None:
            if None in data:
                return None
            x = data[0] if len(data) == 1 else b"".join(data)
            return (x[t[0]:t[1]].rstrip(b" ") == t[2]) is t[3]
        key = d, data
        if key not in self.told:
            got = None
            if None not in data:
                try:
                    for i, x in zip(self.reads(d), data):
                        rec, lo, _ = self.parts[i]
                        self.m.s0.write(rec, lo, list(x))
                    got = self.m.condition(self.cond[d], self.m.s0)
                    got = bool(got) if got in (True, False) else None
                except Exception:       # noqa: BLE001
                    got = None          # (it is no value for such a test)
            self.told[key] = got
        return self.told[key]

    def ways(self, d, c):
        """[(decisions made, the way d would have gone from then on)] in
        the course c of a run"""
        ps = self.reads(d)
        if ps is None:
            return []
        out = []
        for k in sorted({k for i in ps for k in c.at[i]}):
            v = self.would(d, tuple(c.part(i, k) for i in ps))
            if not out or out[-1][1] != v:
                out.append((k, v))
        return out

    def tell(self, ws, dgs):
        """Runs that were made (Gen.told)"""
        import time
        t0 = time.time()
        some = [(w, dg) for w, dg in zip(ws, dgs) if dg.get("end")]
        if some:
            open_ = [k for k in self.s.open()
                     if len(self.had.get(k, ())) < PLACES]
            for w, dg in some:
                self.see(w, dg, open_)
        self.t += time.time() - t0

    def said(self, key):
        """In words: was what an outcome needs ever there?"""
        if self.reads(key[0]) is None:
            return "not known"
        if key in self.lost:
            return "a run had it and lost it before the test"
        return "had at another place or in another run" \
            if self.had.get(key) else "never had in a run"

    def given(self, ps, data, keys):
        """The outcomes among keys (they read the parts ps) that have what
        they need where the parts are so.  (Found out once: what is open
        only gets less.)"""
        got = self.gives[ps][data] = [
            k for k in keys if self.would(k[0], data) == k[1]]
        return got

    def see(self, w, dg, open_):
        """A run that was made: where it had what the open outcomes need.
        (Hundreds of them may read the same parts, the WHENs of an
        EVALUATE: what the parts were is gone through once for all.)"""
        if not dg.get("steps"):
            return
        self.seen += 1
        trail, c = dg["trail"], None
        by, last = {}, None
        for key in open_:
            ps = self.reads(key[0])
            if ps is not None and len(self.had.get(key, ())) < PLACES:
                by.setdefault(ps, []).append(key)
        for ps, keys in by.items():
            c = c or Course(self.parts, dg)
            rows = c.rows(ps)
            want, spans = set(keys), {}
            told = self.gives.setdefault(ps, {})
            for j, (k, data) in enumerate(rows):
                give = told.get(data)
                if give is None:
                    give = self.given(ps, data, keys)
                for key in give:
                    if key not in want:
                        continue
                    got = spans.setdefault(key, [])
                    if got and got[-1][1] == j:
                        got[-1][1] = j + 1      # (it had it all the while)
                    else:
                        got.append([j, j + 1])
            for key, got in spans.items():
                had = self.had.setdefault(key, {})
                for j, to in got:
                    # (the last decision it made with it: from there on it
                    # went without)
                    at = min(rows[to][0] if to < len(rows) else len(trail),
                             len(trail)) - 1
                    if at < rows[j][0]:
                        continue
                    if trail[at][0] not in had and len(had) < PLACES:
                        # (as it was given: its results may be changed later)
                        had[trail[at][0]] = w.clone()
                        if last is None:
                            last = {n: i for i, (n, _) in enumerate(trail)}
                        if last.get(key[0], -1) > at:
                            self.lost.add(key)
                if not had:
                    del self.had[key]


def asked(g):
    """What Gen.watch has to be for the runs to tell of the context"""
    try:
        p = solve.Program(g.cwd, g.program, g.ends)
    except (OSError, KeyError, ValueError):
        return None             # (the search says why)
    return [list(x) for x in parts(p)] or None


def watch(search):
    """From now on the runs of a search tell of their context, and the map
    of it is kept (search.map), where the program's runtime can do that."""
    g = search.g
    m = Map(search)
    if not m.parts:
        return
    ws, want = list(g.witnesses), [list(x) for x in m.parts]
    if g.watch == want and all(w.steps is not None for w in ws):
        dgs = [{"end": True, "trail": w.trail, "steps": w.steps} for w in ws]
    else:
        g.watch = want
        dgs = g.plays(ws)
    if not any(dg.get("steps") for dg in dgs):
        g.watch = None
        g.log("context: the program's runtime does not tell of it: it is of "
              "a compiler before \"stops\" had \"context\"")
        return
    for w, dg in zip(ws, dgs):
        w.steps = dg.get("steps")
    search.map, g.told = m, m.tell
    m.tell(ws, dgs)
    g.log(f"context: {len(m.parts)} parts, {sum(x[2] for x in m.parts)} "
          f"bytes; what {len(m.had)} open outcomes need was had somewhere")
