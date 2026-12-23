"""context.py - the context of a run and how it changes.

The context is the program's own storage, as far as tests depend on it:
the bytes that the conditions of its decisions read.  Which these are is
in the compiler's tables; what a run does to them is told by the runtime
("stops" with "context"): every event of a run says which of them are not
as they were at the event before.  So a run costs little more than one
without, and nothing is followed again to know its storage.

parts(p)           the parts of storage the program's decisions read
Course(parts, dg)  one run: what the context was at each of its decisions
"""
import bisect
import collections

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
    (witgen.digest) with "steps": [(decisions made before it, paragraph
    begun or None, [(part, bytes)])]"""

    def __init__(self, parts, dg):
        self.parts, self.steps = parts, dg.get("steps") or []
        self.of = collections.defaultdict(list)     # record -> parts
        for i, (rec, lo, n) in enumerate(parts):
            self.of[rec].append((lo, n, i))
        self.at = [[] for _ in parts]               # part -> the decisions
        self.was = [[] for _ in parts]              # ... and what it was
        for k, _, rows in self.steps:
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
