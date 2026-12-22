#!/usr/bin/env python3
"""Runs the paragraphs of a program one at a time, from any state.

A proxy is a second program compiled from the same source by the same
compiler, with one option more (cobc -fcobul-proxy).  It has the
program's code, items, paragraphs and decisions, each with the number it
has there, and one addition: where it starts, and each time a unit has
returned, it stops and is told what to run next (the "unit" stop and
command, README).  So a paragraph is run from any state, also one no run
of the program ever came to, and the state it leaves is where the next
one can begin.

A unit is a pair of labels, as in a PERFORM P THRU Q.  Units gives those
the program itself performs, and the paragraphs that GO TO joins to one
that nothing performs.  A run of a unit ends in one of three ways: it
returned; it left by a GO TO to a paragraph outside it; or the program
ended in it.

What a proxy says is what the program's code does from a state; that the
program comes to that state is for its real run to show.

    proxy.py --build DIR/build --program NAME --from WITNESSES.jsonl

runs units of a proxy (witgen.build(proxy=True)) from states of real
runs, and compares each with what the original did from the same state
with the same results (check).
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cobulctl import CobulError, Controller  # noqa: E402


class Units:
    """The units of a program, from the compiler's map of it."""

    def __init__(self, build, program):
        build = Path(build)
        self.program = program
        self.table = json.loads((build / f"{program}.cobul.json").read_text())
        code = json.loads(
            (build / f"{program}.cobul.code.json").read_text())["code"]
        self.paras = self.table["paragraphs"]
        self.of = {}            # label -> the paragraph it begins with
        self.last = {}          # label -> the paragraph it ends with
        self.label = {}         # paragraph -> its own label
        self.code = collections.defaultdict(list)   # paragraph -> its code
        sections, cur = [], None
        for x in code:
            if "label" in x:
                if x.get("para", -1) >= 0:
                    cur = x["para"]
                    self.of[x["label"]], self.label[cur] = cur, x["label"]
                    self.of.update((s, cur) for s in sections)
                    sections = []
                elif not x.get("entry"):
                    sections.append(x["label"])     # (its paragraphs follow)
            elif "ret" in x:
                self.last[x["ret"]] = cur
            elif cur is not None:
                self.code[cur].append(x)
        performed = {}
        self.jumps = collections.defaultdict(set)   # paragraph -> GO TOs
        self.calls = collections.defaultdict(set)   # ... -> units performed
        for p, xs in self.code.items():
            for x in walk(xs):
                if "perform" in x and "from" in x:
                    a, b = x["from"], x.get("thru") or x["from"]
                    if a in self.of and b in self.of:
                        performed[a, b] = (self.of[a],
                                           self.last.get(b, self.of[b]))
                        self.calls[p].add((a, b))
                elif isinstance(x.get("goto"), list):
                    self.jumps[p] |= {self.of[g] for g in x["goto"]
                                      if g in self.of}
        # (label, label) -> (first paragraph, last paragraph)
        self.units = dict(sorted(performed.items(), key=lambda x: x[1]))
        inside = {p for i, j in performed.values() for p in range(i, j + 1)}
        for p in sorted(set().union(*self.jumps.values())):
            if p not in inside and p in self.label:
                q, todo, seen = p, [p], {p}
                while todo:
                    for t in self.jumps[todo.pop()] - seen - inside:
                        if t > p:
                            seen.add(t)
                            todo.append(t)
                            q = max(q, t)
                if q in self.label:
                    self.units.setdefault((self.label[p], self.label[q]),
                                          (p, q))

    def named(self, u):
        """(for the log)"""
        i, j = self.units[u]
        a, b = (self.paras[k]["name"] or self.paras[k].get("section")
                or "(start)" for k in (i, j))
        return a if i == j else f"{a} THRU {b}"

    def away(self, u):
        """The paragraphs a GO TO leads to out of a unit, from its own
        code or from what it performs, at any depth"""
        i, j = self.units[u]
        own, out, todo, seen = set(range(i, j + 1)), set(), [u], {u}
        while todo:
            v = todo.pop()
            a, b = self.units[v]
            for p in range(a, b + 1):
                out |= {t for t in self.jumps[p] if not a <= t <= b}
                for w in self.calls[p] - seen:
                    seen.add(w)
                    todo.append(w)
        return out - own


def walk(x):
    if isinstance(x, dict):
        yield x
        x = x.values()
    elif not isinstance(x, list):
        return
    for y in x:
        yield from walk(y)


def same(build, program):
    """Has the proxy the items, paragraphs, decisions and code of the
    program, with the same numbers?  Raises ValueError if not."""
    def read(where, what):
        return json.loads((Path(where) / f"{program}.{what}").read_text())
    a, b = (read(d, "cobul.json") for d in (build, Path(build) / "proxy"))
    keys = {"fields": ("id", "qname", "storage", "offset", "size"),
            "paragraphs": ("id", "name", "section", "line"),
            "decisions": ("id", "stmt", "line", "para")}
    for what, ks in keys.items():
        if [[x.get(k) for k in ks] for x in a[what]] != \
                [[x.get(k) for k in ks] for x in b[what]]:
            raise ValueError(f"the proxy's {what} are not the program's")
    a, b = ([x for x in read(d, "cobul.code.json")["code"] if "ret" not in x]
            for d in (build, Path(build) / "proxy"))
    if a != b:
        raise ValueError("the proxy's code is not the program's")


class State:
    """A stopped program, and the mark its copies are made from"""

    def __init__(self, session, mark):
        self.session, self.id = session, mark


class Proxy:
    """Runs units of a proxy.  start() gives the state the program starts
    with; call() runs a unit from a state."""

    def __init__(self, where, units, command, env, driver, ops, ends,
                 timeout=5.0):
        self.units, self.driver, self.program = units, driver, units.program
        self.ops, self.ends, self.timeout = ops, list(ends), timeout
        self.ctl = Controller()
        self.root = self.ctl.start(command, cwd=where, env=env,
                                   stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        self.calls = 0
        # the storage: every item of level 01 or 77 that has bytes of its
        # own, not one that redefines another (-1: a file's record, which
        # is said to redefine the file's area, and no item is that)
        self.tops = [x["id"] for x in units.table["fields"]
                     if x["parent"] is None
                     and x.get("redefines") in (None, -1)]

    def close(self):
        self.ctl.close()

    def start(self, entry=None):
        """The state in which the program would do its first statement.
        entry: the driver's items, as for a witness."""
        s = self.root
        for n, v in (entry or {}).items():
            s.cmd("set", name=n, **(v if isinstance(v, dict)
                                    else {"value": v}))
        s.stops(events=["unit"])
        e = s.cont()
        if e is None or e["event"]["ev"] != "unit":
            raise CobulError("this program is no proxy (cobc -fcobul-proxy)")
        return State(s, s.mark())

    def call(self, state, unit, sets=(), results=(), keep=False,
             events=20000, otherwise=None, by_text=()):
        """One run of a unit, a pair of labels.  sets: [(number of an
        item, its bytes in hex)]; results: what its external operations
        give, in order.  Gives {"exit": (how, where), "decisions": [[id,
        outcome]], "seen": the decisions' events, "externals": [...],
        "state": the storage after it, "next": a State when keep}."""
        self.calls += 1
        away = {self.units.paras[t]["name"] for t in self.units.away(unit)}
        away.discard(None)
        then = [{"cmd": "stops", "events": ["unit", "prog_exit"]
                 + ["boundary"] * bool(away), "paras": sorted(away),
                 "collect": ["decision", "external"]},
                *({"cmd": "set", "prog": self.program, "name": i, "hex": h}
                  for i, h in sets),
                {"cmd": "answers", "results": list(results),
                 "calls": "!" + self.program, "ops": self.ops,
                 "otherwise": otherwise or {}, "by_text": list(by_text),
                 "ends": self.ends},
                {"cmd": "unit", "from": unit[0], "thru": unit[1]},
                {"cmd": "continue"}]
        c = state.session.rerun(state.id, max_events=events, then=then)
        c.conn.settimeout(self.timeout)
        out = {"exit": ("stopped", "events"), "seen": [], "externals": [],
               "state": None}
        try:
            stop = c.next_stop()
            while stop is not None:
                for e in stop.get("collected", ()):
                    out["seen" if e["ev"] == "decision"
                        else "externals"].append(e)
                e, how = stop["event"], None
                if e["ev"] == "unit":
                    how = (e["how"], None)
                elif e["ev"] == "prog_exit":
                    if e.get("prog") in (self.program, self.driver):
                        how = ("ended", e.get("how"))
                elif e.get("kind") == "goto":
                    how = ("goes to", e["to"]["para"])
                if how:
                    out["exit"], out["state"] = how, self.storage(c)
                    break
                stop = c.cont()
        except (OSError, TimeoutError, CobulError) as e:
            out["exit"] = ("stopped", f"{type(e).__name__}: {e}")
            try:
                os.kill(c.hello["pid"], 9)
            except OSError:
                pass
        out["decisions"] = [[e["id"], e["outcome"]] for e in out["seen"]
                            if e.get("prog", self.program) == self.program]
        if keep and out["exit"][0] == "returned":
            out["next"] = State(c, c.mark())
        else:
            c.drop(wait=False)
        return out

    def storage(self, c):
        """{number of an item of level 01 or 77: its bytes in hex}"""
        got = c.get(*self.tops, raw=True, prog=self.program)
        return {x["id"]: x["hex"] for x in got if x.get("hex")}


# ------------------------------------------------------------------ check


def check(g, proxy, wits, most=400, log=print):
    """Units run in the proxy and in the original from the same state,
    with the same results: do they end the same way, make the same
    decisions, and leave the same storage?

    The original's runs are those of the witnesses; every arrival at a
    unit that a PERFORM makes is one case, up to `most`, those of a unit
    not compared yet first."""
    units = proxy.units
    by = collections.defaultdict(list)
    for u, (i, _) in units.units.items():
        by[i].append(u)
    done, stats = collections.Counter(), collections.Counter()
    bad = []
    blank = {}
    if g.table.field("COBUL-HANDLE"):
        blank = {"COBUL-HANDLE": "0"}
    t_proxy = 0.0
    for w in wits:
        if stats["cases"] >= most:
            break
        given = g.answers(w)
        then = [{"cmd": "stops", "events": ["boundary", "prog_exit"],
                 "collect": ["external"]},
                *({"cmd": "set", "name": n,
                   **(v if isinstance(v, dict) else {"value": v})}
                  for n, v in w.entry.items()),
                {"cmd": "answers", "results": given, "rules": w.rules,
                 "calls": "!" + g.program,
                 "otherwise": {"fields": blank} if blank else {},
                 "by_text": g.stand_ins(blank), "ops": g.ops,
                 "ends": g.ends}, {"cmd": "continue"}]
        c = g.root.rerun(g.m0, max_events=g.max_events, then=then)
        c.conn.settimeout(g.timeout)
        asked = 0
        try:
            stop = c.next_stop()
            while stop is not None and stats["cases"] < most:
                asked += sum(1 for e in stop.get("collected", ())
                             if g.is_outbound(e))
                e = stop["event"]
                if e["ev"] == "prog_exit" and e.get("prog") \
                        == g.driver.program:
                    break
                to = e.get("to") or {}
                p = next((x["id"] for x in units.paras
                          if x["name"] == to.get("para")
                          and x.get("section") == to.get("section")), None) \
                    if e.get("kind") == "perform" else None
                for u in by.get(p, ()):
                    if done[u] >= 3:
                        continue
                    if len(by[p]) > 1 and not ends_at(c, units, u):
                        continue
                    stats["cases"] += 1
                    done[u] += 1
                    left = given[asked:]
                    tops = c.get(*proxy.tops, raw=True, prog=g.program)
                    sets = [(x["id"], x["hex"]) for x in tops
                            if x.get("hex")]
                    m = c.mark()
                    a = original(g, c, m, proxy.tops, units)
                    c.drop(m)
                    t0 = time.time()
                    b = proxy.call(proxy.state, u, sets, left,
                                   otherwise={"fields": blank}
                                   if blank else {},
                                   by_text=g.stand_ins(blank))
                    t_proxy += time.time() - t0
                    if a["exit"][0] == b["exit"][0] == "stopped":
                        stats["cut"] += 1       # (says nothing)
                        continue
                    how = differs(a, b, units)
                    stats["same" if how is None else "other"] += 1
                    if how is not None:
                        bad.append((u, units.named(u), how))
                stop = c.cont()
        except (OSError, TimeoutError, CobulError) as x:
            stats["runs cut"] += 1
            log(f"proxy: a run of the original was cut: {x}")
            try:
                os.kill(c.hello["pid"], 9)
            except OSError:
                pass
        c.drop(wait=False)
    n = len(units.units)
    log(f"proxy: {n} units; {stats['cases']} runs of {len(done)} of them "
        f"compared with the original from the same state: {stats['same']} "
        f"the same, {stats['other']} not, {stats['cut']} did not end in either"
        + (f"; {1000 * t_proxy / stats['cases']:.1f} ms a run"
           if stats["cases"] else ""))
    for u, name, how in bad[:20]:
        log(f"proxy: unit {u} ({name}): {how}")
    return stats, bad


def ends_at(c, units, u):
    """(of two units that begin with the same paragraph: is this one the
    PERFORM the run is at?)"""
    top = (c.performs() or [{}])[0].get("ends_at")
    top = top.get("para") if isinstance(top, dict) else top
    last = units.paras[units.units[u][1]]
    return top is None or top in (last["name"], last.get("section"))


def original(g, c, m, tops, units):
    """What the original does from the mark until the unit has ended"""
    s = c.rerun(m, max_events=20000, then=[
        {"cmd": "stops", "events": ["prog_exit"],
         "collect": ["decision", "external"]}, {"cmd": "finish"}])
    s.conn.settimeout(g.timeout)
    out = {"exit": None, "seen": [], "state": None, "decisions": []}
    try:
        stop = s.next_stop()
        while stop is not None:
            out["seen"] += [e for e in stop.get("collected", ())
                            if e["ev"] == "decision"]
            e = stop["event"]
            if e["ev"] == "prog_exit":
                if e.get("prog") not in (g.program, g.driver.program):
                    stop = s.cont()
                    continue
                out["exit"] = ("ended", e.get("how"))
            else:
                out["exit"] = ("returned", None) \
                    if e.get("kind") in ("perform_return", "return") \
                    else (e.get("kind"), (e.get("to") or {}).get("para"))
            out["event"] = e
            break
        if out["exit"]:
            got = s.get(*tops, raw=True, prog=g.program)
            out["state"] = {x["id"]: x["hex"] for x in got if x.get("hex")}
    except (OSError, TimeoutError, CobulError) as x:
        out["exit"] = ("stopped", type(x).__name__)
        try:
            os.kill(s.hello["pid"], 9)
        except OSError:
            pass
    if out["exit"] is None:
        out["exit"] = ("stopped", "events")
    out["decisions"] = [[e["id"], e["outcome"]] for e in out["seen"]
                        if e.get("prog", g.program) == g.program]
    s.drop(wait=False)
    return out


def differs(a, b, units):
    """How two runs of a unit differ, or None"""
    k = next((i for i, (x, y) in enumerate(zip(
        a["decisions"], b["decisions"])) if x != y),
        min(len(a["decisions"]), len(b["decisions"])))
    if k < max(len(a["decisions"]), len(b["decisions"])):
        return f"decision {k + 1} of {len(a['decisions'])} is " \
            f"{(a['decisions'] + [None])[k]} there and " \
            f"{(b['decisions'] + [None])[k]} here ({a['exit']}, {b['exit']})"
    if a["exit"][0] != b["exit"][0]:
        return f"it ends otherwise: {a['exit']} there, {b['exit']} here"
    if a["state"] is None or b["state"] is None:
        return "its storage could not be read"
    for i, h in a["state"].items():
        if b["state"].get(i) != h:
            f = units.table["fields"][i]
            return f"{f['name']} is other afterwards"
    return None


def main(argv=None):
    import solve
    import witgen
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--build", required=True, help="the build directory of "
                    "a program compiled with its proxy (OUT/build)")
    ap.add_argument("--program", required=True)
    ap.add_argument("--from", dest="source", required=True,
                    help="witnesses.jsonl: runs of the original to compare "
                    "units with")
    ap.add_argument("--cases", type=int, default=400)
    a = ap.parse_args(argv)
    build = Path(a.build).resolve()
    same(build, a.program)
    units = Units(build, a.program)
    drv = next((d for d in ("CICSRUN", "WITRUN") if (build / d).exists()),
               a.program)

    def command(w):
        return [str(w / drv)] + ([a.program] if drv == "CICSRUN" else [])

    def env(w):
        e = {k: v for k, v in os.environ.items()
             if not k.startswith("COBUL_")}
        e["COB_LIBRARY_PATH"] = str(w)
        e["COB_CURRENT_DATE"] = "2026/01/02 10:11:12.13"
        return e
    g = witgen.Gen(command(build), str(build), env(build), a.program,
                   build / "check", ends=solve.ENDS)
    g.open(light=True)
    where = build / "proxy"
    proxy = Proxy(where, units, command(where), env(where),
                  g.driver.program, g.ops, g.ends)
    try:
        proxy.state = proxy.start()
        rows = [json.loads(x) for x in open(a.source)]
        rows.sort(key=lambda r: -len(r.get("outcomes", ())))
        wits = [witgen.Witness(r.get("entry"), r.get("results"),
                               r.get("origin", ""), r.get("rules"))
                for r in rows]
        print(f"proxy: {a.program}: {len(units.paras)} paragraphs, "
              f"{len(units.units)} units; its map is the program's")
        stats, bad = check(g, proxy, wits, a.cases)
    finally:
        proxy.close()
        g.ctl.close()
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
