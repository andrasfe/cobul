"""kept.py - what a round of a search tells the next one besides its
witnesses: what was tried in vain, and how far it got.

A witness is a run that shows something new.  A run on the way to one
shows nothing yet, and a question without an answer leaves no trace, so a
round that goes on from the witnesses alone asks the same again and begins
every long way at its start.  A round of --method units writes
memory.json next to its witnesses.jsonl; the round that is given those
witnesses (--from) reads it.

Only decisions, counts and inputs are in it; nothing is taken for true
because of it.  What was asked in vain comes later, no more.  The one
exception is what reach.py showed to be impossible: it would show the same
again, so it is read where the program, what it starts with and the
analysis itself are the same to the byte (same()), and it is held against
the outcomes that were taken like any other time.
"""
import hashlib
import json
import pathlib

NAME = "memory.json"
EACH = 3                # runs kept for an outcome whose context they had
MOST = 200              # ... in all


def _rows(c):
    return [[d, way, n] for (d, way), n in sorted(c.items()) if n]


def run_id(w):
    return hashlib.sha1(w.key().encode()).hexdigest()[:16]


def same(g, init):
    """What an analysis of a program depends on: the program's code and
    items, what its storage holds at the start, and the analysis.  None
    where that cannot be told."""
    here, h = pathlib.Path(__file__).parent, hashlib.sha1()
    at = pathlib.Path(g.cwd)
    try:
        for x in (here / "reach.py", here / "solve.py", here / "terms.py",
                  at / f"{g.program}.cobul.code.json"):
            h.update(hashlib.sha1(x.read_bytes()).digest())
        # (it also says where the program was compiled, and when)
        t = json.loads((at / f"{g.program}.cobul.json").read_text())
    except (OSError, ValueError):
        return None
    for k in ("fields", "files", "paragraphs", "decisions"):
        h.update(json.dumps(t.get(k), sort_keys=True).encode())
    h.update(repr(sorted(g.ends or ())).encode())
    for r, data in sorted(init.items()):
        h.update(repr((r, None if data is None else bytes(data))).encode())
    return h.hexdigest()


def said(source, of):
    """What the round before had shown impossible: {"of", "found" (None:
    not done), "limit" (the seconds it had)}; None where that was another
    program or another analysis"""
    if not source or of is None:
        return None
    try:
        data = json.loads((pathlib.Path(source).parent / NAME).read_text())
    except (OSError, ValueError):
        return None
    got = data.get("impossible") or {}
    return got if got.get("of") == of else None


def _run(w):
    return {"entry": w.entry, "results": w.results, "rules": w.rules}


def save(g, s, t, c, paid=None):
    """s: follow.Search, t: units.Tables, c: [clear.Clear], paid: search ->
    [outcomes, seconds, seconds its turns took too much], its last turns
    counting most"""
    import follow as FL
    known = {w.key() for w in g.witnesses}
    # (the witnesses each search went on from, and in how many rounds)
    ids, gone = [run_id(w) for w in g.witnesses], {}
    for by in sorted(set(s.gone_on) | set(s.before)):
        now, was = s.gone_on.get(by, ()), s.before.get(by, {})
        gone[by] = {i: n for i in ids for n in [was.get(i, 0) + (i in now)]
                    if n}
    # (runs that had what an open outcome needs, but not where it is
    # tested: context.Map)
    had = {}
    for k, runs in sorted(c[-1].map.had.items()) if c[-1].map else ():
        for w in list(runs.values())[:EACH] if k not in g.covered else ():
            if w.key() not in known and len(had) < MOST:
                had[w.key()] = w
    data = {
        "program": g.program, "decisions": len(g.table.decisions),
        "impossible": g.said, "asked": _rows(FL.HIST), "units": _rows(t.fail),
        "places": [[list(u), n] for u, n in sorted(
            t.tried.items(), key=repr)],
        "had": [_run(w) for w in had.values()],
        "gone_on": gone, "mute": {
            by: _rows(x) for by, x in s.mute.items()}, "paid": paid or {},
        **{x.name: _rows(x.failed) for x in c},
        # (runs nearer to an outcome than any witness)
        "nearer": [{"decision": k[0], "way": k[1], "by": x.name, **_run(w)}
                   for x in c for k, (_, w, _) in sorted(x.nearer.items())
                   if k not in g.covered and w.key() not in known]}
    (pathlib.Path(g.out) / NAME).write_text(json.dumps(data))


def load(g, s, t, c, source):
    """source: the witnesses.jsonl the round goes on from.  Gives what
    each search found for its time (paid, see save())"""
    import follow as FL
    from witgen import Witness
    path = pathlib.Path(source).parent / NAME
    if not path.exists():
        return {}
    data = json.loads(path.read_text())
    if data.get("program") != g.program \
            or data.get("decisions") != len(g.table.decisions):
        g.log(f"units: {NAME} is of another program: not read")
        return {}
    # (half as much: there may be new runs to ask it on)
    for d, way, n in data["asked"]:
        if n > 1:
            FL.HIST[d, way] = n // 2
    for d, way, n in data["units"]:
        t.fail[d, way] = n
    # (a place asked again is asked with more results at once and more time;
    # half as often as it was, for there are new runs that come to it)
    for u, n in data["places"]:
        t.tried[tuple(u)] = min((n + 1) // 2, 8)
    s.before = data.get("gone_on", {})
    s.mute = {by: {(d, way): (n + 1) // 2 for d, way, n in rows}
              for by, rows in data.get("mute", {}).items()}
    by = {x.name: x for x in c}
    for x in c:
        for d, way, n in data.get(x.name, ()):
            x.failed[d, way] = min(n, 1)
    for r in data["nearer"]:
        if r.get("by", "clear") in by:
            by[r.get("by", "clear")].nearer[r["decision"], r["way"]] = (
                None, Witness(r["entry"], r["results"], "on the way",
                              r["rules"]), None)
    if c[-1].map and data.get("had"):
        # (the map is told of every run that is made)
        g.plays([Witness(r["entry"], r["results"], "had it", r["rules"])
                 for r in data["had"]])
    g.log(f"units: from the round before: {len(data['asked'])} outcomes "
          f"asked in vain, {len(data['places'])} places asked, "
          f"{len(data['nearer'])} runs on the way to one, "
          f"{len(set().union(*s.before.values()))} gone on from, "
          f"{len(data.get('had', ()))} that had what one needs")
    return data.get("paid", {})
