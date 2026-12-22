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
"""
from __future__ import annotations

import time

import follow as FL
import solve
import terms as T


class Answers(FL.Follow):
    iface: dict = {}                # (from, thru) -> [(record, from, to)]
    fids: dict = {}                 # ... -> the items those are

    def __init__(self, *a, **k):
        self.inreq, self.nreq = 0, 0
        self.t_req = 0.0
        self.given_bytes = 0
        super().__init__(*a, **k)

    def once(self, x, s, jumps):
        rng = (x["from"], x.get("thru") or x["from"]) if "from" in x else None
        if rng is None or self.inreq or rng not in self.iface:
            return super().once(x, s, jumps)
        was = self.as_given
        self.inreq, self.as_given = 1, True
        t0 = time.time()
        try:
            s = super().once(x, s, jumps)
        finally:
            self.inreq, self.as_given = 0, was
            self.t_req += time.time() - t0
        k = self.nreq
        self.nreq += 1
        if s is not None and not was:
            for (base, lo, hi), fid in zip(self.iface[rng], self.fids[rng]):
                cur = s.read(base, lo, hi - lo)
                vals = [b if isinstance(b, int) else self.ev(b) for b in cur]
                new = self.fresh((("ans", k), (base, lo)), vals)
                s.write(base, lo, new)
                self.given_bytes += len(new)
                # (a number holds digits, as what a record gives does)
                self.numerals(self.p.fields[fid], new)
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
    want = []
    for f in read:
        r = sx.ranges({"f": f})
        for x in ([r] if r and isinstance(r[0], int) else r or []):
            want.append((x[0], x[1], x[2], f))
    iface, sizes = {}, []
    Answers.fids = {}
    for label, _, _, rng in sx.performs:
        if not counted(label) or counted(rng[0]) or rng in iface:
            continue
        w = sx.range_writes(rng)
        got = sorted({(root, lo, hi, f) for root, lo, hi, f in want
                      if any(root == r2 and lo < h2 and l2 < hi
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
        tail = 0
        for i, x in enumerate(dg.get("externals", ())):
            if i < len(at) and x.get("_op") == "file" \
                    and " READ" in x.get("_cmd", "") and str(
                        (x.get("result") or {}).get("status", "00")
                    )[:1] != "0":
                tail = len(dg.get("trail", ())) - at[i]
                break
        rows.append((tail, len(rows), w, dg))
    rows.sort(key=lambda r: (-r[0], r[1]))
    for tail, _, w, dg in rows[:n]:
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
                why = f" ({type(e).__name__})"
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
