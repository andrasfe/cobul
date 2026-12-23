"""kept.py - what a round of a search tells the next one besides its
witnesses: what was tried in vain, and how far it got.

A witness is a run that shows something new.  A run on the way to one
shows nothing yet, and a question without an answer leaves no trace, so a
round that goes on from the witnesses alone asks the same again and begins
every long way at its start.  A round of --method units writes
memory.json next to its witnesses.jsonl; the round that is given those
witnesses (--from) reads it.

Only decisions, counts and inputs are in it; nothing is taken for true
because of it.  What was asked in vain comes later, no more.
"""
import json
import pathlib

NAME = "memory.json"


def _rows(c):
    return [[d, way, n] for (d, way), n in sorted(c.items()) if n]


def save(g, t, c):
    """t: units.Tables, c: clear.Clear"""
    import follow as FL
    known = {w.key() for w in g.witnesses}
    data = {
        "program": g.program, "decisions": len(g.table.decisions),
        "asked": _rows(FL.HIST), "units": _rows(t.fail),
        "places": [[list(u), n] for u, n in sorted(
            t.tried.items(), key=repr)],
        "clear": _rows(c.failed),
        # (runs nearer to an outcome than any witness)
        "nearer": [{"decision": k[0], "way": k[1], "entry": w.entry,
                    "results": w.results, "rules": w.rules}
                   for k, (_, w, _) in sorted(c.nearer.items())
                   if k not in g.covered and w.key() not in known]}
    (pathlib.Path(g.out) / NAME).write_text(json.dumps(data))


def load(g, t, c, source):
    """source: the witnesses.jsonl the round goes on from"""
    import follow as FL
    from witgen import Witness
    path = pathlib.Path(source).parent / NAME
    if not path.exists():
        return
    data = json.loads(path.read_text())
    if data.get("program") != g.program \
            or data.get("decisions") != len(g.table.decisions):
        g.log(f"units: {NAME} is of another program: not read")
        return
    # (half as much: there may be new runs to ask it on)
    for d, way, n in data["asked"]:
        if n > 1:
            FL.HIST[d, way] = n // 2
    for d, way, n in data["units"]:
        t.fail[d, way] = n
    for u, n in data["places"]:
        t.tried[tuple(u)] = min(n, 8)
    for d, way, n in data["clear"]:
        c.failed[d, way] = min(n, 1)
    for r in data["nearer"]:
        c.nearer[r["decision"], r["way"]] = (
            None, Witness(r["entry"], r["results"], "on the way",
                          r["rules"]), None)
    g.log(f"units: from the round before: {len(data['asked'])} outcomes "
          f"asked in vain, {len(data['places'])} places asked, "
          f"{len(data['nearer'])} runs on the way to one")
