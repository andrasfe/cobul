#!/usr/bin/env python3
"""What a program cannot do, shown without running it.

For every decision of a program: can it go each way, for any input at
all?  The statements the compiler wrote down (PROG.cobul.code.json) are
gone through once, not with values but with what is known of each item:

* the bytes it has, when the program itself put them there (a VALUE, a
  MOVE of a literal, an INITIALIZE), or one of a few such;
* for an input: nothing, or what the decisions on the way have left of
  it: not one of these texts, or between this text and that one;
* for a number the program worked out: nothing, or the bounds that the
  comparisons on the way have put on it.

A decision is asked which ways it can go with what is known; each way it
goes on with what that way adds (after IF X = 'A' ... ELSE, X is not 'A').
When an item is given a literal, what is known at that moment is kept
with it: a switch that is set to 'Y' only where the age was found to be
18 or more says, wherever it is later found to be 'Y', that the age is.
Where two ways meet, what is known is what both know.  For items that
steer the program (a return code that every check sets and every step
tests) the cases are kept apart instead, so that "the return code is
still zero" goes on meaning "every check so far passed".

Whatever is not understood (arithmetic, a call, a statement there is no
rule for here) makes the items it writes unknown.  So the answer errs to
one side only: "it can go this way" may be wrong, "it cannot" is not.
An outcome that is not possible here needs no test.

Conversions and comparisons of known bytes are done by the COBOL runtime
itself (calc.py), so they are the program's own.
"""
from __future__ import annotations

import bisect
import itertools
import math
import sys
import time
from fractions import Fraction
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from calc import (ALL, ALNUM, ALNUM_EDITED, BINARY, COMP5, CONSTANT,  # noqa: E402
                  DISPLAY, FIGURATIVE, GROUP, JUSTIFIED, LEADING, NUMBER,
                  NUM_EDITED, PACKED, SEPARATE, SIGNED, TEXT, calc)

# what a statement has when nothing hangs on it, and what can hang on it
PLAIN = {"line", "stmt", "body", "source"}
HANGS = {"file", "into", "id", "handler", "on", "not_on", "only_not"}
# items a CALL or a command writes that are not among its arguments
LEFT_BY_CALLS = ("RETURN-CODE", "COBUL-HANDLE", "SQLCA", "SQLCODE", "SQLSTATE",
                 "DFHEIBLK", "DFHCOMMAREA", "DIBSTAT", "DLIUIB", "DIB")
CAP = 256           # values of one item that are told apart
PAIRS = 8192        # comparisons made for one condition
PARTS = 512         # cases kept apart
DEPTH = 40          # PERFORMs inside each other
AGAIN = 32          # times a range was gone through that are kept
TOP = ("out", frozenset())


def is_in(v):
    return v[0] == "in"


def join(a, b):
    """What is known of an item when it is known as a or as b"""
    if a == b:
        return a
    if a[0] == "num" or b[0] == "num":
        if a[0] == b[0]:
            lo = None if a[1] is None or b[1] is None else min(a[1], b[1])
            hi = None if a[2] is None or b[2] is None else max(a[2], b[2])
            return ("num", lo, hi)
        return TOP
    if is_in(a) and is_in(b):
        s = a[1] | b[1]
        return ("in", s) if len(s) <= CAP else TOP
    if is_in(a):
        a, b = b, a
    if a[0] == "out":
        if is_in(b):
            return ("out", a[1] - b[1])
        if b[0] == "out":
            return ("out", a[1] & b[1])
        return ("out", frozenset(x for x in a[1] & b[3]))
    # a is a range
    _, lo, hi, ex = a
    if is_in(b):
        vals = b[1]
        if any(len(v) != len(next(iter(vals))) for v in vals):
            return TOP
        for v in vals:
            lo = v if lo is not None and v < lo else lo
            hi = v if hi is not None and v > hi else hi
        return ("rng", lo, hi, ex - vals)
    if b[0] == "out":
        return ("out", ex & b[1])
    _, lo2, hi2, ex2 = b
    lo = None if lo is None or lo2 is None else min(lo, lo2)
    hi = None if hi is None or hi2 is None else max(hi, hi2)
    return ("rng", lo, hi, ex & ex2)


def both(a, b):
    """What is known of an item that is known as a and also as b;
    None: there is no such value."""
    if a == b:
        return a
    if a[0] == "num" or b[0] == "num":
        if a[0] != b[0]:
            return a
        lo = b[1] if a[1] is None else a[1] if b[1] is None else max(a[1], b[1])
        hi = b[2] if a[2] is None else a[2] if b[2] is None else min(a[2], b[2])
        if lo is not None and hi is not None and lo > hi:
            return None
        return ("num", lo, hi)
    if is_in(b) and not is_in(a):
        a, b = b, a
    if is_in(a):
        if is_in(b):
            s = a[1] & b[1]
        elif b[0] == "out":
            s = a[1] - b[1]
        else:
            _, lo, hi, ex = b
            s = frozenset(v for v in a[1] if v not in ex
                          and (lo is None or lo <= v)
                          and (hi is None or v <= hi))
        return ("in", s) if s else None
    if a[0] == "out" and b[0] == "out":
        return ("out", a[1] | b[1])
    if a[0] == "out":
        a, b = b, a
    _, lo, hi, ex = a
    if b[0] == "out":
        lo2, hi2, ex2 = None, None, b[1]
    else:
        _, lo2, hi2, ex2 = b
    lo = lo2 if lo is None else lo if lo2 is None else max(lo, lo2)
    hi = hi2 if hi is None else hi if hi2 is None else min(hi, hi2)
    ex = ex | ex2
    if lo is not None and hi is not None:
        if lo > hi or lo == hi and lo in ex:
            return None
        if lo == hi:
            return ("in", frozenset([lo]))
    return ("rng", lo, hi, ex)


def could_be(av, v):
    if is_in(av):
        return v in av[1]
    if av[0] == "out":
        return v not in av[1]
    if av[0] == "rng":
        _, lo, hi, ex = av
        return v not in ex and (lo is None or lo <= v) and (hi is None or v <= hi)
    return True


def overlap(a, b):
    return a[0] == b[0] and a[1] < b[1] + b[2] and b[1] < a[1] + a[2]


def part(v, a, b, size):
    """What is known of the bytes a to b of an item that is known as v"""
    if a == 0 and b == size:
        return v
    if is_in(v):
        return ("in", frozenset([x[a:b] for x in v[1]]))
    return TOP


BLOCKS = (64, 8, 1)     # how much of two rows is held against each other


def swept(la, lb, equal=None):
    """Two rows of pieces [(from, to, what is known)], each in order and
    without overlap, cut where either begins or ends: (from, to, what is
    known in the one, in the other); None: it says nothing there.  What
    is the same in both is not told, but put into `equal`, in its place
    among what the caller puts there."""
    i = j = at = 0
    na, nb = len(la), len(lb)
    while i < na and j < nb:
        a, b = la[i], lb[j]
        if a[0] == b[0] >= at:
            for n in BLOCKS:
                x = la[i:i + n]
                if x == lb[j:j + n]:
                    if equal is not None:
                        equal += x
                    i, j, at = i + len(x), j + len(x), x[-1][1]
                    break
            else:
                n = 0
            if n:
                continue
        lo = a[0] if a[0] < b[0] else b[0]
        lo = at if at > lo else lo
        in_a, in_b = a[0] <= lo, b[0] <= lo
        hi, hb = a[1] if in_a else a[0], b[1] if in_b else b[0]
        hi = hb if hb < hi else hi
        yield (lo, hi,
               part(a[2], lo - a[0], hi - a[0], a[1] - a[0]) if in_a else None,
               part(b[2], lo - b[0], hi - b[0], b[1] - b[0]) if in_b else None)
        at = hi
        if in_a and a[1] <= hi:
            i += 1
        if in_b and b[1] <= hi:
            j += 1
    for row, k, one in ((la, i, True), (lb, j, False)):
        for lo, hi, v in row[k:]:
            if lo < at:
                lo, v = at, part(v, at - lo, hi - lo, hi - lo)
            yield lo, hi, v if one else None, None if one else v


class Mem:
    """What is known of storage.  recs: record -> the pieces of it that
    were written or narrowed, [(from, to, what is known)], in order and
    without overlap; everything else is as the program started.  A row of
    pieces is never changed once it is there: what two ways have not
    touched is the same list, and is not looked at when they meet.

    why: (item, literal) -> what was known of other items whenever the
    item was given that literal (rows of pieces as in recs), as far as
    nothing has written to them since.  While the item holds the literal,
    that still holds."""
    __slots__ = ("recs", "why")

    def __init__(self, recs=None, why=None):
        self.recs = recs or {}
        self.why = why or {}

    @staticmethod
    def among(row, off, end):
        """The pieces of a row that overlap a range: from i, before j"""
        i = bisect.bisect_left(row, (off,))
        if i and row[i - 1][1] > off:
            i -= 1
        return i, bisect.bisect_left(row, (end,), i)

    def touched(self, r, off, size):
        row = self.recs.get(r)
        if not row:
            return False
        i, j = self.among(row, off, off + size)
        return i < j

    def read(self, init, r, off, size):
        row, end = self.recs.get(r), off + size
        base = init.get(r)
        i, j = self.among(row, off, end) if row else (0, 0)
        if i == j:
            if base is None or end > len(base):
                return TOP
            return ("in", frozenset([bytes(base[off:end])]))
        if j == i + 1 and row[i][0] <= off and end <= row[i][1]:
            a, b, v = row[i]
            return part(v, off - a, end - a, b - a)
        # put together from what covers it
        parts, at, n = [], off, 1
        for a, b, v in row[i:j]:
            if not is_in(v):
                return TOP
            if a > at:
                if base is None:
                    return TOP
                parts.append([bytes(base[at:a])])
                at = a
            got = {x[at - a:min(end, b) - a] for x in v[1]}
            n *= len(got)
            if n > CAP:
                return TOP
            parts.append(got)
            at = min(end, b)
        if at < end:
            if base is None:
                return TOP
            parts.append([bytes(base[at:end])])
        return ("in", frozenset([b"".join(x)
                                 for x in itertools.product(*parts)]))

    @staticmethod
    def without(row, off, end, *new):
        """A row with a range of it as told (new: a piece), or not known
        at all"""
        i, j = Mem.among(row, off, end)
        if i == j and not new:
            return row
        out = row[:i]
        if i < j and row[i][0] < off:
            a, b, v = row[i]
            out.append((a, off, part(v, 0, off - a, b - a)))
        out += new
        if i < j and row[j - 1][1] > end:
            a, b, v = row[j - 1]
            out.append((end, b, part(v, end - a, b - a, b - a)))
        return out + row[j:]

    def put(self, r, off, size, v, narrow=False):
        """A new Mem in which the range is known as v.  narrow: nothing
        was written, more is known; else what was kept about these bytes
        with other items' literals is no longer so."""
        recs, end = dict(self.recs), off + size
        why = self.why
        if not narrow and why:
            why, done = {}, {}
            for key, facts in self.why.items():
                if overlap(key[0], (r, off, size)):
                    continue        # given something else, or who knows what
                row = facts.get(r)
                if row:
                    # (the same row with many literals: it stays the same)
                    left = done.get(id(row))
                    if left is None:
                        left = done[id(row)] = self.without(row, off, end)
                    if left is not row:
                        facts = {**facts, r: left}
                why[key] = facts
        recs[r] = self.without(recs.get(r) or [], off, end, (off, end, v))
        return Mem(recs, why)


def shared(fa, fb, done):
    """What two sets of facts both say.  done: rows this was found out
    for already"""
    if fa is fb:
        return fa
    out = {}
    for r, la in fa.items():
        lb = fb.get(r)
        if la is lb:
            out[r] = la
        elif lb:
            row = done.get((id(la), id(lb)))
            if row is None:
                row = done[id(la), id(lb)] = []
                for lo, hi, x, y in swept(la, lb, row):
                    if x is not None and y is not None:
                        row.append((lo, hi, join(x, y)))
            if row:
                out[r] = row
    return out


def alike(fa, fb):
    """Do two sets of facts say the same?"""
    if fa is fb:
        return True
    for r in set(fa) | set(fb):
        la, lb = fa.get(r) or [], fb.get(r) or []
        if la is not lb and la != lb and any(
                (TOP if x is None else x) != (TOP if y is None else y)
                for _, _, x, y in swept(la, lb)):
            return False
    return True


class Reach:
    def __init__(self, program, init, log=None, seconds=120):
        """program: solve.Program.  init: root item -> its bytes when
        the program starts, or None when they are an input.  seconds:
        after that long nothing is said."""
        self.p, self.init = program, init
        self.seconds, self.until = seconds, None
        self.c = calc(program.truncate)
        self.log = log or (lambda *a: None)
        self.possible = set()
        self.seen = set()           # decisions that were looked at
        self.gave_up = None         # why nothing can be said
        self.ran = {}               # range -> [(cases, what came of them)]
        self.after_call = []
        for name in LEFT_BY_CALLS:
            f = program.by_name.get(name)
            if f is not None:
                self.after_call.append(
                    (program.root[f["id"]], f["offset"], f["size"]))
        self.flags = self.pick_flags()

    # ------------------------------------------------ what steers

    def walk(self, x, fn):
        if isinstance(x, list):
            for y in x:
                self.walk(y, fn)
        elif isinstance(x, dict):
            fn(x)
            for v in x.values():
                self.walk(v, fn)

    def plain(self, o):
        """(root, offset, size) of an operand that is a whole item
        without subscripts, else None"""
        if not isinstance(o, dict) or "f" not in o or "subs" in o \
                or "off" in o:
            return None
        f = self.p.fields[o["f"]]
        if self.p.tables[f["id"]]:
            return None
        return self.p.root[f["id"]], f["offset"], f["size"]

    def pick_flags(self):
        """The items the cases are kept apart by: compared with
        literals in many decisions, and never given anything but a
        literal."""
        tested, spoiled, set_by = {}, set(), {}

        def see(x):
            if "cmp" in x and x["cmp"] in ("=", "<>"):
                for a, b in ((x["l"], x["r"]), (x["r"], x["l"])):
                    r = self.plain(a)
                    if r and isinstance(b, dict) and ("s" in b or "n" in b
                                                      or "c" in b):
                        tested[r] = tested.get(r, 0) + 1
            elif x.get("op") in ("compute", "arith"):
                for o in x.get("to") or []:
                    spoiled.add(self.span(o))
            elif x.get("op") == "move":
                src = x.get("from") or {}
                if not ("s" in src or "n" in src or "c" in src or "i" in src):
                    for o in x.get("to") or []:
                        spoiled.add(self.span(o))
                else:
                    for o in x.get("to") or []:
                        r = self.plain(o)
                        if r:
                            set_by[r] = set_by.get(r, 0) + 1
            elif "call" in x:
                for a in x.get("args") or []:
                    if isinstance(a, dict):
                        spoiled.add(self.span(a.get("v")))
        self.walk(self.p.code, see)
        spoiled.discard(None)
        # an item the program itself gives literals says where the run
        # has been: those first, then inputs that are tested a lot
        out = []
        for r, n in sorted(tested.items(), key=lambda kv: -kv[1] * (
                2 if set_by.get(kv[0]) else 1)):
            if n < 3:
                continue
            if any(s[0] == r[0] and s[1] < r[1] + r[2] and r[1] < s[1] + s[2]
                   for s in spoiled):
                continue
            out.append(r)
            if len(out) == 8:
                break
        return out

    def span(self, o):
        """The bytes an operand may be in: for an item of a table, the
        whole table."""
        if not isinstance(o, dict) or "f" not in o:
            return None
        f = self.p.fields[o["f"]]
        lo, hi = f["offset"], f["offset"] + f["size"]
        x = f
        while x is not None:
            if "occurs" in x:
                lo = x["offset"]
                hi = x["offset"] + x["size"] * int(x["occurs"].get("max") or 1)
            x = self.p.fields[x["parent"]] if x["parent"] is not None else None
        return self.p.root[f["id"]], lo, hi - lo

    # ------------------------------------------------- operands

    def number(self, data, attr):
        """The whole number an operand holds, or None"""
        try:
            out = self.c.move((bytes(data), attr), b"\0" * 8, NUMBER[0])
        except Exception:                           # noqa: BLE001
            return None
        return int.from_bytes(out, "big", signed=True)

    def places(self, x, m):
        """Where a reference may be: ([(root, offset, size)], attr), or
        (None, attr) when a subscript or a length is not known: then it
        is somewhere in span(x)."""
        f = self.p.fields[x["f"]]
        attr = self.p.attrs[f["id"]]
        base, size = self.p.root[f["id"]], f["size"]
        offs = [f["offset"]]
        tables = self.p.tables[f["id"]]
        # subscripts: the code has them innermost first, as tables does
        for sub, (stride, most) in zip(x.get("subs", []), tables):
            v = self.value(sub, m)
            if v is None or not is_in(v[0]) or len(v[0][1]) > 8:
                return None, attr
            idx = set()
            for data in v[0][1]:
                n = self.number(data, v[1])
                if n is None or not 1 <= n <= most:
                    return None, attr
                idx.add(n)
            offs = [o + (i - 1) * stride for o in offs for i in sorted(idx)]
        if "subs" not in x and tables:
            if f.get("occurs") and len(tables) == 1:
                size *= f["occurs"]["max"]          # the table as a whole
            else:
                return None, attr
        if "off" in x:
            v = self.value(x["off"], m)
            if v is None or not is_in(v[0]) or len(v[0][1]) != 1:
                return None, TEXT
            i = self.number(next(iter(v[0][1])), v[1])
            if i is None or not 1 <= i <= size:
                return None, TEXT
            offs = [o + i - 1 for o in offs]
            size -= i - 1
            if "len" in x:
                v = self.value(x["len"], m)
                if v is None or not is_in(v[0]) or len(v[0][1]) != 1:
                    return None, TEXT
                n = self.number(next(iter(v[0][1])), v[1])
                if n is None or not 1 <= n <= size:
                    return None, TEXT
                size = n
            attr = TEXT
        return [(base, o, size) for o in offs], attr

    def value(self, x, m):
        """(what is known, attr, all, places) of an operand; None when
        there is no rule for it."""
        if not isinstance(x, dict):
            return None
        if "f" in x:
            ps, attr = self.places(x, m)
            if ps is None:
                return self.anywhere(x, m), attr, False, None
            v = None
            for r, o, n in ps:
                w = m.read(self.init, r, o, n)
                v = w if v is None else join(v, w)
            return v, attr, False, ps
        if "s" in x:
            data = x["s"].encode("latin-1")
            return (("in", frozenset([data])),
                    (ALL, 0, 0, CONSTANT) if x.get("all")
                    else (ALNUM, 0, 0, CONSTANT), bool(x.get("all")), None)
        if "n" in x:
            sign = {0: b"", 1: b"+", -1: b"-"}[x.get("sign", 0)]
            return (("in", frozenset([sign + x["n"].encode()])),
                    (DISPLAY, len(x["n"]), x.get("scale", 0), CONSTANT
                     | (SIGNED | SEPARATE | LEADING if sign else 0)),
                    False, None)
        if "i" in x:
            return (("in", frozenset([x["i"].to_bytes(8, "big", signed=True)])),
                    NUMBER[0], False, None)
        if "c" in x and x["c"] in FIGURATIVE:
            return (("in", frozenset([FIGURATIVE[x["c"]]])),
                    (ALL, 0, 0, CONSTANT), True, None)
        return None

    def anywhere(self, x, m):
        """An item of a table whose subscript is not known: what all its
        elements have, when the table is as the program started."""
        sp = self.span(x)
        f = self.p.fields[x["f"]]
        base = self.init.get(sp[0]) if sp else None
        if sp is None or base is None or m.touched(*sp) or "off" in x:
            return TOP
        tables = self.p.tables[f["id"]]
        offs = [f["offset"]]
        for stride, most in tables:
            if len(offs) * most > 20000:
                return TOP
            offs = [o + i * stride for o in offs for i in range(most)]
        vals = set()
        for o in offs:
            vals.add(bytes(base[o:o + f["size"]]))
            if len(vals) > CAP:
                return TOP
        return ("in", frozenset(vals))

    def unknown(self, x, m, number=False):
        """The operand is written by something not understood.  number:
        by arithmetic, so that it is a number, whichever."""
        if not isinstance(x, dict):
            return m
        if "f" in x:
            ps, attr = self.places(x, m)
            if ps is None or len(ps) > 1:
                sp = self.span(x)
                return m.put(*sp, TOP) if sp else m
            if number and attr[0] in (DISPLAY, PACKED, BINARY, COMP5):
                return m.put(*ps[0], ("num", None, None))
            return m.put(*ps[0], TOP)
        return m

    def all_unknown(self, x, m):
        found = []
        self.walk(x, lambda y: found.append(y) if "f" in y
                  and isinstance(y["f"], int) else None)
        for o in found:
            sp = self.span(o)
            if sp:
                m = m.put(*sp, TOP)
        return m

    # ---------------------------------------------------- moves

    def converted(self, data, sattr, all_, tattr, size):
        """The bytes an item gets from a MOVE of known bytes: as
        solve.Machine.converted does it."""
        t, st = tattr[0], sattr[0]
        if t != GROUP or st != GROUP:
            if all_ and len(data) == 1 and t in (GROUP, ALNUM):
                return data * size
            return self.c.move((data, sattr if not all_
                                else (ALL, 0, 0, CONSTANT)), b"0" * size, tattr)
        return (data + b" " * (size - len(data)))[:size]

    def move(self, src, dst, m):
        ps, tattr = self.places(dst, m)
        if ps is None:
            return self.unknown(dst, m)
        v = self.value(src, m)
        new = TOP
        if v is not None and is_in(v[0]) and "f" in src and "f" in dst \
                and tuple(v[1]) == tuple(tattr) and v[1][0] in (
                    DISPLAY, PACKED, BINARY, COMP5) \
                and "off" not in src and "off" not in dst \
                and all(len(d) == ps[0][2] for d in v[0][1]):
            # (from a number to one of the same description cobc copies
            # the bytes: what is no digit stays what it is)
            new = v[0]
        elif v is not None and is_in(v[0]) and len(v[0][1]) <= 64:
            try:
                new = ("in", frozenset(
                    self.converted(d, v[1], v[2], tattr, ps[0][2])
                    for d in v[0][1]))
            except Exception:                       # noqa: BLE001
                new = TOP
        for r, o, n in ps:
            if len(ps) > 1:
                # one of several elements: each may be as it was
                m = m.put(r, o, n, join(m.read(self.init, r, o, n), new))
                continue
            item = (r, o, n)
            lit = next(iter(new[1])) if is_in(new) and len(new[1]) == 1 \
                and "f" not in src else None
            if lit is None:
                m = m.put(r, o, n, new)
                continue
            # what is known now goes with the literal.  If the item may
            # hold it already, only what was known then as well.
            facts = m.recs
            if m.touched(*item):
                facts = {**facts, r: m.without(facts[r], o, o + n)}
            if could_be(m.read(self.init, r, o, n), lit):
                old = m.why.get((item, lit))
                facts = {} if old is None else shared(facts, old, {})
            m = m.put(r, o, n, new)
            m = Mem(m.recs, {**m.why, (item, lit): facts})
        return m

    def initialize(self, x, m):
        if x.get("value") or x.get("rep") or "off" in x["init"] \
                or "subs" in x["init"]:
            return self.unknown(x["init"], m)
        f = self.p.fields[x["init"]["f"]]
        if self.p.tables[f["id"]]:
            return self.unknown(x["init"], m)
        base = self.p.root[f["id"]]
        skip = x.get("no_filler")
        count = [0]

        def each(f, shift, top, m):
            if not top and "redefines" in f:
                return m
            n = f["occurs"]["max"] if "occurs" in f else 1
            kids = self.p.children.get(f["id"], [])
            if f["name"] == "FILLER" and skip and not kids:
                return m
            for i in range(n):
                at = shift + i * f["size"]
                if kids:
                    for k in kids:
                        m = each(k, at, False, m)
                        if m is None:
                            return None
                else:
                    count[0] += 1
                    if count[0] > 4000:
                        return None
                    a = self.p.attrs[f["id"]]
                    fig = b"0" if a[0] & 0x10 or a[0] == NUM_EDITED else b" "
                    data = self.c.move((fig, (ALL, 0, 0, CONSTANT)),
                                       b"0" * f["size"], a)
                    m = m.put(base, f["offset"] + at, f["size"],
                              ("in", frozenset([data])))
            return m
        out = each(f, 0, True, m)
        return out if out is not None else self.unknown(x["init"], m)

    # ----------------------------------------------- conditions

    @staticmethod
    def holds(op, c):
        return {"=": c == 0, "<>": c != 0, "<": c < 0, ">": c > 0,
                "<=": c <= 0, ">=": c >= 0}[op]

    def compare(self, op, a, aattr, aall, b, battr, ball, via):
        """Does the comparison of known bytes hold?  None: not known."""
        if via == "cob_cmp_numdisp":
            if not (a.isdigit() and b.isdigit()):
                return None
            x = int(a) * 10 ** max(battr[2] - aattr[2], 0)
            y = int(b) * 10 ** max(aattr[2] - battr[2], 0)
            return self.holds(op, (x > y) - (x < y))
        try:
            return self.holds(op, self.c.cmp(
                (a, aattr if not aall else (ALL, 0, 0, CONSTANT)),
                (b, battr if not ball else (ALL, 0, 0, CONSTANT))))
        except Exception:                           # noqa: BLE001
            return None

    def as_text(self, v, size):
        """A known operand as the text an item of this size is compared
        with, or None"""
        av, attr, all_, _ = v
        if not is_in(av) or len(av[1]) != 1:
            return None
        data = next(iter(av[1]))
        t = attr[0]
        if all_:
            return (data * size)[:size] if len(data) == 1 else None
        if t == DISPLAY and (attr[2] != 0 or attr[3] & SIGNED):
            return None
        if t not in (ALNUM, GROUP, DISPLAY):
            return None
        if len(data) > size:
            return None
        return data + b" " * (size - len(data))

    def as_number(self, v):
        """A known operand as a number, or None"""
        av, attr, all_, _ = v
        if not is_in(av) or len(av[1]) != 1:
            return None
        data = next(iter(av[1]))
        if all_:
            return Fraction(0) if data == b"0" else None
        if attr[0] != DISPLAY:
            return None
        sign = 1
        if data[:1] in (b"+", b"-"):
            sign = -1 if data[:1] == b"-" else 1
            data = data[1:]
        elif attr[3] & SIGNED:
            return None
        if not data.isdigit():
            return None
        return Fraction(sign * int(data), 10 ** max(attr[2], 0)) \
            if attr[2] >= 0 else Fraction(sign * int(data) * 10 ** -attr[2])

    @staticmethod
    def bound(av, op, c, scale):
        """What is left of a number by a comparison with c: (if it
        holds, if it does not), in units of the item's last decimal."""
        _, lo, hi = av
        x = c * 10 ** scale
        down, up = math.floor(x), math.ceil(x)

        def made(lo, hi):
            if lo is not None and hi is not None and lo > hi:
                return None
            return ("num", lo, hi)

        def low(v):
            return v if lo is None else max(lo, v)

        def high(v):
            return v if hi is None else min(hi, v)
        lt = made(lo, high(up - 1))
        le = made(lo, high(down))
        gt = made(low(down + 1), hi)
        ge = made(low(up), hi)
        whole = down == up
        eq = made(low(down), high(down)) if whole else None
        ne = av
        if whole and lo is not None and hi is not None and lo == hi == down:
            ne = None
        return {"=": (eq, ne), "<>": (ne, eq), "<": (lt, ge), "<=": (le, gt),
                ">": (gt, le), ">=": (ge, lt)}[op]

    def narrow(self, av, op, key):
        """What is left of an item that is not known, by a comparison
        with a text: (if it holds, if it does not); None: cannot be."""
        if av[0] == "out":
            lo, hi, ex = None, None, av[1]
        else:
            _, lo, hi, ex = av

        def made(lo, hi, ex):
            if lo is not None and hi is not None:
                if lo > hi or lo == hi and lo in ex:
                    return None
                if lo == hi:
                    return ("in", frozenset([lo]))
            if lo is None and hi is None:
                return ("out", ex)
            return ("rng", lo, hi, ex)

        def up(x, y):
            return y if x is None else max(x, y)

        def down(x, y):
            return y if x is None else min(x, y)
        inside = (lo is None or lo <= key) and (hi is None or key <= hi) \
            and key not in ex
        eq = ("in", frozenset([key])) if inside else None
        ne = made(lo, hi, ex | {key})
        lt = made(lo, down(hi, key), ex | {key})
        le = made(lo, down(hi, key), ex)
        gt = made(up(lo, key), hi, ex | {key})
        ge = made(up(lo, key), hi, ex)
        return {"=": (eq, ne), "<>": (ne, eq), "<": (lt, ge), "<=": (le, gt),
                ">": (gt, le), ">=": (ge, lt)}[op]

    def known(self, m, place, av):
        """m with more known of a place (nothing written).  When the
        place is thereby one literal, what goes with that literal is
        known too.  None: it cannot be."""
        if av is None:
            return None
        m = m.put(*place, av, narrow=True)
        if is_in(av) and len(av[1]) == 1:
            facts = m.why.get((place, next(iter(av[1])))) or {}
            for r, row in facts.items():
                if row is m.recs.get(r):
                    continue            # (as it is known anyway)
                for a, b, fact in row:
                    if fact == TOP:
                        continue
                    cur = m.read(self.init, r, a, b - a)
                    new = both(cur, fact)
                    if new is None:
                        return None
                    if new != cur:
                        m = m.put(r, a, b - a, new, narrow=True)
        return m

    def cmp(self, x, m):
        op, via = x["cmp"], x.get("via")
        l, r = self.value(x["l"], m), self.value(x["r"], m)
        if l is None or r is None:
            return m, m
        (la, lattr, lall, lps), (ra, rattr, rall, rps) = l, r
        if is_in(la) and is_in(ra) and len(la[1]) * len(ra[1]) <= PAIRS:
            yes, no = set(), set()
            for a in la[1]:
                for b in ra[1]:
                    h = self.compare(op, a, lattr, lall, b, rattr, rall, via)
                    if h is None:
                        return m, m
                    (yes if h else no).add((a, b))

            def left(pairs):
                if not pairs:
                    return None
                out = m
                if lps and len(lps) == 1:
                    out = self.known(out, lps[0],
                                     ("in", frozenset(a for a, _ in pairs)))
                if out is not None and rps and len(rps) == 1:
                    out = self.known(out, rps[0],
                                     ("in", frozenset(b for _, b in pairs)))
                return out
            return left(yes), left(no)
        mirror = {"=": "=", "<>": "<>", "<": ">", ">": "<", "<=": ">=",
                  ">=": "<="}
        # a number that was worked out, with a known number
        for (av, attr, _, ps), other, o in ((l, r, op), (r, l, mirror[op])):
            if av[0] != "num" or not ps or len(ps) != 1:
                continue
            c = self.as_number(other)
            if c is None:
                continue
            t, f = self.bound(av, o, c, max(attr[2], 0))
            return self.known(m, ps[0], t), self.known(m, ps[0], f)
        # an item that is not known, with a text
        for (av, attr, _, ps), other, o in ((l, r, op), (r, l, mirror[op])):
            if is_in(av) or not ps or len(ps) != 1 \
                    or attr[0] not in (ALNUM, GROUP):
                continue
            if via == "cob_cmp_numdisp":
                continue
            key = self.as_text(other, ps[0][2])
            if key is None:
                continue
            t, f = self.narrow(av, o, key)
            return self.known(m, ps[0], t), self.known(m, ps[0], f)
        return m, m

    def test(self, x, m):
        name = x.get("do")
        if name not in ("cob_is_numeric", "cob_is_alpha", "cob_is_upper",
                        "cob_is_lower") or not x.get("args"):
            return m, m
        v = self.value(x["args"][0], m)
        if v is None or not is_in(v[0]) or len(v[0][1]) > CAP:
            return m, m
        yes, no = set(), set()
        for d in v[0][1]:
            try:
                (yes if self.c.test(name, (d, v[1])) else no).add(d)
            except Exception:                       # noqa: BLE001
                return m, m
        ps = v[3]

        def left(vals):
            if not vals:
                return None
            if ps and len(ps) == 1:
                return self.known(m, ps[0], ("in", frozenset(vals)))
            return m
        return left(yes), left(no)

    def cond(self, x, m):
        """(what is known if it holds, if it does not); None: it cannot"""
        if x is True:
            return m, None
        if x is False:
            return None, m
        if not isinstance(x, dict):
            return m, m
        if "not" in x:
            t, f = self.cond(x["not"], m)
            return f, t
        if "and" in x:
            t1, f1 = self.cond(x["and"][0], m)
            if t1 is None:
                return None, f1
            t2, f2 = self.cond(x["and"][1], t1)
            return t2, self.meet(f1, f2)
        if "or" in x:
            t1, f1 = self.cond(x["or"][0], m)
            if f1 is None:
                return t1, None
            t2, f2 = self.cond(x["or"][1], f1)
            return self.meet(t1, t2), f2
        if "cmp" in x:
            return self.cmp(x, m)
        if "test" in x:
            return self.test(x["test"], m)
        return m, m

    # ----------------------------------------------- many cases

    def meet(self, a, b):
        """One Mem for two ways that meet"""
        if a is None or b is None:
            return a or b
        if a is b:
            return a
        recs = {}
        for r in {**a.recs, **b.recs}:
            la, lb = a.recs.get(r) or [], b.recs.get(r) or []
            if la is lb:
                recs[r] = la
                continue
            recs[r] = row = []
            for lo, hi, x, y in self.rows(r, la, lb, row):
                row.append((lo, hi, join(x, y)))
        why, done = {}, {}
        for key in () if a.why is b.why else {**a.why, **b.why}:
            item, lit = key
            fa, fb = a.why.get(key), b.why.get(key)
            if fa is not None and fb is not None:
                why[key] = shared(fa, fb, done)
            else:
                # known on one way only: it holds if on the other way the
                # item cannot hold the literal at all
                other = b if fa is not None else a
                if not could_be(other.read(self.init, *item), lit):
                    why[key] = fa if fa is not None else fb
        return Mem(recs, a.why if a.why is b.why else why)

    def rows(self, r, la, lb, equal=None):
        """swept(), with what the program started with where only one of
        the two says something"""
        base = self.init.get(r)
        for lo, hi, x, y in swept(la, lb, equal):
            if x is None or y is None:
                was = TOP if base is None or hi > len(base) else \
                    ("in", frozenset([bytes(base[lo:hi])]))
                x, y = was if x is None else x, was if y is None else y
            yield lo, hi, x, y

    def all_meet(self, ms):
        """One Mem for many ways that meet, two at a time and then again
        two: each of the WHENs of an EVALUATE has changed something else,
        so what is brought together one after the other gets larger with
        each, and all of it is gone through for the next."""
        while len(ms) > 1:
            ms = [self.meet(ms[i], ms[i + 1]) if i + 1 < len(ms) else ms[i]
                  for i in range(0, len(ms), 2)]
        return ms[0]

    def case_of(self, m, flags=None):
        key = []
        for r in self.flags if flags is None else flags:
            v = m.read(self.init, *r)
            key.append(next(iter(v[1])) if is_in(v) and len(v[1]) == 1 else None)
        return tuple(key)

    def tidy(self, ms):
        """The cases, one Mem for each.  Too many: kept apart by the
        first item only, then not at all."""
        ms = [m for m in ms if m is not None]
        if len(ms) < 2:
            return ms
        for n in range(len(self.flags), -1, -1):
            by = {}
            for m in ms:
                by.setdefault(self.case_of(m, self.flags[:n]), []).append(m)
            if len(by) <= PARTS:
                break
        return [self.all_meet(x) for x in by.values()]

    def says(self, m, item, lit):
        """What goes with an item's literal in m; None: the item cannot
        hold it there, so there is nothing it could go with"""
        if not could_be(m.read(self.init, *item), lit):
            return None
        return m.why.get((item, lit)) or {}

    def same(self, a, b):
        """Nothing is known otherwise in a than in b: neither of the
        items nor of what goes with their literals.  (A loop is gone
        through until this is so.  What goes with a literal after its
        first turn may no longer go with it after the second, although
        the items look the same.)"""
        ka = {self.case_of(m): m for m in a}
        kb = {self.case_of(m): m for m in b}
        if set(ka) != set(kb):
            return False
        for k, m in ka.items():
            n = kb[k]
            for r in {**m.recs, **n.recs}:
                la, lb = m.recs.get(r) or [], n.recs.get(r) or []
                if la is not lb and la != lb and any(
                        x != y for _, _, x, y in self.rows(r, la, lb)):
                    return False
            for key in () if m.why is n.why else {**m.why, **n.why}:
                x, y = self.says(m, *key), self.says(n, *key)
                if (x is None) != (y is None) or x is not None \
                        and not alike(x, y):
                    return False
        return True

    def wider(self, old, new):
        """new, with what differs from old no longer known: a loop that
        goes on changing an item can leave anything in it"""
        ko = {self.case_of(m): m for m in old}
        out = []
        for m in new:
            o = ko.get(self.case_of(m))
            if o is None:
                out.append(m)
                continue
            recs = {}
            for r in {**m.recs, **o.recs}:
                la, lb = m.recs.get(r) or [], o.recs.get(r) or []
                if la is lb:
                    recs[r] = la
                    continue
                recs[r] = row = []
                for lo, hi, x, y in self.rows(r, la, lb, row):
                    row.append((lo, hi, x if x == y else TOP))
            why = {}
            for key, facts in m.why.items():
                was = self.says(o, *key)
                if was is not None and was is not facts:
                    had, facts = facts, {}
                    for r, la in had.items():
                        facts[r] = row = []
                        for lo, hi, x, y in swept(la, was.get(r) or [], row):
                            if x is not None and x == y:
                                row.append((lo, hi, x))
                why[key] = facts
            out.append(Mem(recs, why))
        return self.tidy(out)

    # ------------------------------------------------ statements

    def decide(self, d, x, ms):
        """Every case asked which way a decision can go"""
        yes, no = [], []
        if self.until is not None and time.time() > self.until:
            raise TimeoutError
        if d is not None and d >= 0:
            self.seen.add(d)
        for m in ms:
            t, f = self.cond(x, m)
            if t is not None:
                yes.append(t)
            if f is not None:
                no.append(f)
        if d is not None and d >= 0:
            if yes:
                self.possible.add((d, True))
            if no:
                self.possible.add((d, False))
        return self.tidy(yes), self.tidy(no)

    def statement(self, x, ms, jumps, depth, search=None):
        """One statement: what it does, then what hangs on it.  A file
        statement's status and records come from outside; whether it ends
        with its condition (AT END, INVALID KEY, ON EXCEPTION ...) nobody
        knows here, so either may follow, with INTO done or not."""
        for b in x.get("body", []):
            if isinstance(b, dict) and "label" in b:
                # a place inside the statement (the end of an EVALUATE)
                ms = self.tidy(ms + jumps.pop(b["label"], []))
            elif ms:
                ms = self.node(b, ms, jumps, depth, search)
        extra = set(x) - PLAIN
        if not extra or not ms:
            return ms
        if extra - HANGS:
            self.gave_up = f"a {x.get('stmt')} with {sorted(extra - HANGS)[0]}"
            return ms
        f = self.p.files.get(x["file"]) if x.get("file") else None
        if x.get("file") and f is None:
            self.gave_up = f"a file that is not known: {x['file']}"
            return ms
        if f is not None:
            if f.get("handler") is not None:
                self.gave_up = "declaratives"
                return ms
            spans = [(self.p.root[i], 0, self.p.sizes[self.p.root[i]])
                     for i in f.get("records", ())]
            for o in (f.get("status"), f.get("key"), f.get("depending"),
                      *(f.get("alternate") or ())):
                sp = self.span(o) if isinstance(o, dict) else None
                if sp and o is f.get("status"):
                    spans.append(sp)
            for sp in spans:
                ms = [m.put(*sp, TOP) for m in ms]
        d = x.get("id")
        if isinstance(d, int) and d >= 0:
            self.seen.add(d)
            self.possible |= {(d, True), (d, False)}
        if x.get("into"):
            ms = self.tidy(ms + [self.all_unknown(x["into"], m) for m in ms])
        out = self.body(x.get("on") or [], list(ms), jumps, depth, search)
        out = out + self.body(x.get("not_on") or [], list(ms), jumps, depth,
                              search)
        return self.tidy(out)

    def body(self, items, ms, jumps, depth, search=None):
        for x in items or []:
            if not isinstance(x, dict):
                continue
            if "label" in x:
                ms = self.tidy(ms + jumps.pop(x["label"], []))
            elif "stmt" in x:
                ms = self.statement(x, ms, jumps, depth, search)
            elif ms and "ret" not in x:
                ms = self.node(x, ms, jumps, depth, search)
        return ms

    def loop(self, ms, test, after, inside, step=None):
        """A loop: test(ms) -> (leave, stay) or None for a loop that
        nobody knows the end of; inside(ms) -> ms."""
        out, head = [], ms
        for turn in range(40):
            cur = head
            if test and not after:
                leave, cur = test(cur)
                out += leave
            if not cur:
                break
            cur = inside(cur)
            if step:
                cur = step(cur)
            if test and after:
                leave, cur = test(cur)
                out += leave
            elif not test:
                out += cur
            new = self.tidy(head + cur)
            if self.same(new, head):
                break
            head = self.wider(head, new) if turn >= 2 else new
        else:
            self.gave_up = "a loop that does not settle"
        return self.tidy(out)

    def perform(self, b, ms, jumps, depth, search):
        def inside(cur):
            if "from" in b:
                done, esc = self.run(self.p.at[b["from"]], b.get("thru", b["from"]),
                                     cur, depth + 1)
                for lab, got in esc.items():
                    jumps[lab] = jumps.get(lab, []) + got
                return done
            return self.body(b.get("body"), cur, jumps, depth, search)

        kind = b["perform"]
        vary = b.get("varying") or []
        if kind == "once" and not vary:
            return inside(ms)
        tests = [v for v in vary if "until" in v]
        for v in vary:
            if "name" in v and "init" in v:
                ms = [self.move(v["init"], v["name"], m) for m in ms]
            elif "name" in v:
                ms = [self.unknown(v["name"], m) for m in ms]

        def step(cur):
            for v in vary:
                if "name" in v:
                    cur = [self.unknown(v["name"], m) for m in cur]
            return self.tidy(cur)

        if tests:
            v = tests[0]

            def test(cur):
                return self.decide(v.get("id"), v["until"], cur)
            # further UNTILs (VARYING ... AFTER) go either way
            for w in tests[1:]:
                if w.get("id") is not None and w["id"] >= 0:
                    self.seen.add(w["id"])
                    self.possible |= {(w["id"], True), (w["id"], False)}
            return self.loop(ms, test, bool(b.get("after")), inside, step)
        if kind == "once":
            return inside(ms)
        # TIMES, FOREVER: any number of rounds, none included
        got = self.loop(ms, None, False, inside, step)
        return self.tidy(ms + got) if kind != "forever" else got

    def search(self, b, ms, jumps, depth):
        d = b.get("id")
        out = []
        for key in ("index", "varying"):
            if b.get(key):
                ms = [self.unknown(b[key], m) for m in ms]
        if d is not None:
            self.seen.add(d)
        for w in b.get("whens", []):
            if "if" not in w:
                continue
            yes, no = [], False
            for m in ms:
                t, f = self.cond(w["if"], m)
                if t is not None:
                    yes.append(t)
                no = no or f is not None
            if yes and d is not None:
                self.possible.add((d, True))
            # (a WHEN of a serial SEARCH is a decision itself)
            n = w.get("id")
            if n is not None and n >= 0:
                self.seen.add(n)
                self.possible |= {(n, o) for o, so in ((True, yes),
                                                       (False, no)) if so}
            out += self.body(w.get("then"), self.tidy(yes), jumps, depth, d)
        if d is not None:
            self.possible.add((d, False))
        out += self.body(b.get("at_end"), ms, jumps, depth, d)
        return self.tidy(out)

    def node(self, b, ms, jumps, depth, search=None):
        if not isinstance(b, dict):
            return ms
        if "stmt" in b:
            # a statement among the parts of one (WHEN OTHER of an EVALUATE)
            return self.statement(b, ms, jumps, depth, search)
        if "label" in b:
            return self.tidy(ms + jumps.pop(b["label"], []))
        if "if" in b:
            out = []
            while True:
                d = b.get("id", -1)
                if d is None or d < 0:
                    d = search
                yes, ms = self.decide(d, b["if"], ms)
                out += self.body(b.get("then"), yes, jumps, depth, search)
                rest = b.get("else") or []
                if len(rest) != 1 or not isinstance(rest[0], dict) \
                        or "if" not in rest[0] or "stmt" in rest[0]:
                    break
                b = rest[0]             # the next WHEN of an EVALUATE
            return self.tidy(out + self.body(rest, ms, jumps, depth, search))
        if "search" in b:
            return self.search(b, ms, jumps, depth)
        if "perform" in b:
            return self.perform(b, ms, jumps, depth, search)
        if "goto" in b:
            labs = b["goto"] if isinstance(b["goto"], list) else [b["goto"]]
            for lab in labs:
                jumps[lab] = jumps.get(lab, []) + ms
            if "on" in b or "depending" in b or len(labs) > 1:
                return ms           # none of them may be taken
            return []
        if "leave" in b or b.get("do") == "cob_stop_run":
            return []               # (nothing comes after it)
        op = b.get("op")
        if op == "move":
            for o in b.get("to") or []:
                ms = [self.move(b["from"], o, m) for m in ms]
            return self.tidy(ms)
        if op in ("compute", "arith"):
            for o in b.get("to") or []:
                ms = [self.unknown(o, m, number=True) for m in ms]
            return self.tidy(ms)
        if "init" in b:
            return self.tidy([self.initialize(b, m) for m in ms])
        # no rule: whatever it names may be anything afterwards, any
        # statements inside it may or may not be done, any decision in
        # it may go either way
        ids = []
        self.walk(b, lambda y: ids.append(y["id"]) if isinstance(
            y.get("id"), int) and y["id"] >= 0 and "if" not in y else None)
        for d in ids:
            self.seen.add(d)
            self.possible |= {(d, True), (d, False)}
        ms = [self.all_unknown(b, m) for m in ms]
        if "call" in b:
            # ... and what a call or a command leaves besides: the
            # return code, the blocks of CICS, SQL and DL/I
            for sp in self.after_call:
                ms = [m.put(*sp, TOP) for m in ms]
        out = list(ms)
        for v in b.values():
            if isinstance(v, list) and any(isinstance(y, dict) and "stmt" in y
                                           for y in v):
                out += self.body(v, ms, jumps, depth, search)
        return self.tidy(out)

    # ------------------------------------------------- the code

    def run(self, pos, thru, ms, depth):
        """through(), or what came of it when it was gone through with
        the same before: a loop is gone round until nothing changes any
        more, and what it performs was often begun with just that."""
        if len({self.case_of(m) for m in ms}) < len(ms):
            # (same() tells cases by what they hold in the flags)
            return self.through(pos, thru, ms, depth)
        had = self.ran.setdefault((pos, thru), [])
        for i, (old, done, out) in enumerate(had):
            if len(old) == len(ms) and self.same(ms, old):
                if i:
                    had.insert(0, had.pop(i))
                return list(done), dict(out)
        done, out = self.through(pos, thru, ms, depth)
        if self.gave_up is None:
            had.insert(0, (list(ms), list(done), dict(out)))
            del had[AGAIN:]
        return done, out

    def through(self, pos, thru, ms, depth):
        """The code from a place on, until the return of `thru`:
        (the cases that get there, {label outside: cases that jump})."""
        code, at = self.p.code, self.p.at
        if depth > DEPTH:
            self.gave_up = "PERFORMs too deep"
            return [], {}
        end = len(code)
        if thru is not None:
            end = next((i for i in range(pos, len(code))
                        if code[i].get("ret") == thru), len(code))
        jumps, done, known = {}, [], {}
        i, cur = pos, ms
        guard = 0
        while True:
            guard += 1
            if guard > 200000:
                self.gave_up = "code that does not settle"
                break
            if self.until is not None and time.time() > self.until:
                raise TimeoutError
            if i > end or i >= len(code):
                cur = []
            if not cur:
                # go on where something jumped to, inside this range
                here = [lab for lab in jumps if lab in at
                        and pos <= at[lab] <= end and jumps[lab]]
                if not here:
                    break
                lab = min(here, key=lambda x: at[x])
                i = at[lab]
            x = code[i]
            if "label" in x:
                lab = x["label"]
                got = self.tidy(cur + jumps.pop(lab, []))
                old = known.get(lab)
                if old is None:
                    known[lab] = (got, 0)
                    cur = got
                else:
                    new = self.tidy(old[0] + got)
                    if self.same(new, old[0]):
                        # nothing new comes this way: what follows has
                        # been gone through with all of it
                        cur = []
                    else:
                        turns = old[1] + 1
                        if turns >= 3:
                            new = self.wider(old[0], new)
                        known[lab] = (new, turns)
                        cur = new
            elif "ret" in x:
                if thru is not None and x["ret"] == thru and i == end:
                    done += cur
                    cur = []
            elif "stmt" in x:
                cur = self.statement(x, cur, jumps, depth)
            elif cur:
                cur = self.node(x, cur, jumps, depth)
            i += 1
        out = {lab: got for lab, got in jumps.items() if got}
        for lab in out:
            if lab not in at:
                self.gave_up = "a jump to a place not found"
        return self.tidy(done), out

    def answer(self):
        """The outcomes that can be taken; None when nothing can be
        said."""
        code = self.p.code
        if any(x.get("declarative") for x in code):
            self.gave_up = "declaratives"
            return None
        if self.p.altered is None:
            self.gave_up = "an ALTER of a paragraph not told"
            return None
        pos = next((i for i, x in enumerate(code) if x.get("entry")), 0)
        self.until = time.time() + self.seconds if self.seconds else None
        try:
            _, esc = self.run(pos, None, [Mem()], 0)
        except RecursionError:
            self.gave_up = "too deep"
        except TimeoutError:
            self.gave_up = f"not done in {self.seconds} seconds"
        if self.gave_up:
            return None
        return self.possible

    def impossible(self):
        """[(decision, outcome)] that no input takes, or None"""
        can = self.answer()
        if can is None:
            return None
        out = []
        for d in self.p.decisions:
            for o in (True, False):
                if (d["id"], o) not in can:
                    out.append((d["id"], o))
        return out
