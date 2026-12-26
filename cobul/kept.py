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

What the runs of its witnesses showed is kept too (Runs, memory.runs): to
make them all again, in a copy and for real, may take most of the next
round's time.  Some are made again, and where one of them shows anything
else, all are.
"""
import hashlib
import json
import marshal
import os
import pathlib
import shutil
import sys
import zlib

NAME = "memory.json"
RUNS = "memory.runs"
SAMPLE = 8              # of the runs taken over so many are made again
EACH = 3                # runs kept for an outcome whose context they had
MOST = 200              # ... in all


def _rows(c):
    return [[d, way, n] for (d, way), n in sorted(c.items()) if n]


def _tuples(x):
    return tuple(_tuples(y) for y in x) if isinstance(x, list) else x


def run_id(w):
    return hashlib.sha1(w.text().encode()).hexdigest()[:16]


def digest_of(g, *more):
    """Something that is another where the program, its tables or the
    tools (more: those of this directory) are others; None where that
    cannot be told"""
    here, h = pathlib.Path(__file__).parent, hashlib.sha1()
    at = pathlib.Path(g.cwd)
    try:
        for x in (*(here / f"{n}.py" for n in more),
                  at / f"{g.program}.cobul.code.json"):
            h.update(hashlib.sha1(x.read_bytes()).digest())
        # (it also says where the program was compiled, and when)
        t = json.loads((at / f"{g.program}.cobul.json").read_text())
    except (OSError, ValueError):
        return None
    for k in ("fields", "files", "paragraphs", "decisions"):
        h.update(json.dumps(t.get(k), sort_keys=True).encode())
    h.update(repr(sorted(g.ends or ())).encode())
    return h


def same(g, init):
    """What an analysis of a program depends on: the program's code and
    items, what its storage holds at the start, and the analysis.  None
    where that cannot be told."""
    h = digest_of(g, "reach", "solve", "terms")
    if h is None:
        return None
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


class Runs:
    """What the runs of a round's witnesses showed, in a file next to
    them, and that of the round before (source: its witnesses.jsonl).  It
    is read where the program (its text too: what it displays is in no
    table), the tools and what was asked of a run are the same."""

    def __init__(self, g, source=None):
        self.g, self.at, self.old = g, {}, {}
        self.path = pathlib.Path(g.out) / RUNS
        h = digest_of(g, "witgen", "cobulctl", "context", "files")
        if h is not None:
            for x in sorted(pathlib.Path(g.cwd).glob("*.cbl")):
                h.update(x.read_bytes())
            h.update(repr((sys.version, g.watch, g.ops, g.max_events)
                          ).encode())
        self.of = h and h.hexdigest()
        self.path.unlink(missing_ok=True)
        if not source or self.of is None:
            return
        self.dir = pathlib.Path(source).parent
        try:
            got = json.loads((self.dir / NAME).read_text()).get("runs") or {}
            if got.get("of") == self.of and self.dir.resolve() \
                    != self.path.parent.resolve():
                self.logs = pathlib.Path(got["logs"])
                self.data = open(self.dir / RUNS, "rb")
                self.old = got["at"]
        except (OSError, ValueError, KeyError):
            self.old = {}

    def get(self, w):
        """(what the run of a witness showed, what its real run did, the
        name of its files) or None"""
        at = self.old.get(run_id(w))
        if at is None:
            return None
        try:
            dg, showed = marshal.loads(zlib.decompress(self.row(at)))
        except (OSError, ValueError, EOFError, TypeError, zlib.error):
            return None
        return dg, {k: dg[k] if v is None else v
                    for k, v in showed.items()}, at[2]

    def row(self, at):
        self.data.seek(at[0])
        return self.data.read(at[1])

    def link(self, name, new):
        """The files of a real run of the round before are also this
        one's, under another name.  Are they there?"""
        to = self.g.files_of(new)       # (the tape, the others are logs)
        for i, b in enumerate(to):
            a = (self.logs if i else self.dir) / (name + b.name[len(new):])
            b.unlink(missing_ok=True)
            if a.exists():
                try:
                    os.link(a, b)
                except OSError:
                    shutil.copyfile(a, b)
        return to[0].exists() and (to[1].exists() or to[3].exists())

    def agree(self, had, dgs):
        """Did the runs that were made again show what they showed?  If
        not, nothing of the round before is believed."""
        if all(was and dg.get("end") and dg["trail"] == was[0]["trail"]
               and dg["cov"] == was[0]["cov"] for was, dg in zip(had, dgs)):
            return True
        self.old = {}
        return False

    def add(self, w, dg, showed):
        """A witness that was kept, with what its run and its real run
        showed"""
        if self.of is None:
            return
        key = run_id(w)
        if key in self.old:
            row = self.row(self.old[key])
        else:
            # (most of what the real run showed is the same: None)
            showed = {k: None if k in dg and dg[k] == v else v
                      for k, v in showed.items()}
            try:
                row = zlib.compress(marshal.dumps((dg, showed)), 1)
            except ValueError:
                return
        with open(self.path, "ab") as f:
            self.at[key] = [f.tell(), len(row), f"w{w.id:04d}"]
            f.write(row)

    def told(self):
        return {"of": self.of, "logs": str(pathlib.Path(self.g.logs)
                                           .resolve()), "at": self.at}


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
        "impossible": g.said, "runs": g.runs and g.runs.told(),
        "asked": _rows(FL.HIST), "units": _rows(t.fail),
        "places": [[list(u), n] for u, n in sorted(
            t.tried.items(), key=repr)],
        "had": [_run(w) for w in had.values()],
        "gone_on": gone, "mute": {
            by: _rows(x) for by, x in s.mute.items()}, "mute_at": {
            by: [[*k, a, n] for (k, a), n in sorted(x.items(), key=repr)]
            for by, x in s.mute_at.items()}, "paid": paid or {},
        **{x.name: _rows(x.failed) for x in c},
        # (the records a turn had no time to put in: follow.Search.put_in)
        "owed": [{**_run(w), "unmake": unmake, "puts": [
            [list(key), put, chain]
            for key, put, chain in puts if key not in g.covered]}
            for w, _, _, puts, unmake in s.owed
            if any(key not in g.covered for key, _, _ in puts)],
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
    s.mute_at = {by: {((d, way), a and tuple(a)): (n + 1) // 2
                      for d, way, a, n in rows}
                 for by, rows in data.get("mute_at", {}).items()}
    for r in data.get("owed", ()):
        puts = [(tuple(key), put, _tuples(chain))
                for key, put, chain in r["puts"]]
        if puts:
            s.owed.append((Witness(r["entry"], r["results"], "owed",
                                   r["rules"]), None, None, puts,
                           r["unmake"]))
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
