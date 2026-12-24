"""stalls.py - where a search stalls, and what was tried there.

Many open outcomes wait for the same thing.  Each is followed to it: to
the nearest way above it that no run has gone (Search.above_open()), and
from there along its route (routes.py) to the way that has to be gone
first.  That way is the gate.  It is the first on the cheapest route the
search knows, which need not be the only one: an outcome may be had past
its gate.  For every gate: how many outcomes asked for wait behind it, how
far, what its test is like, where what it tests comes from, what every
search tried there and how that ended.

A round writes two files:

  stalls.txt    counts and kinds only: no name, line, value or statement
                of the program.  Gates are G1, G2, ...
  stalls.jsonl  the same with decisions and lines, for whoever may see
                the program.

  python3 stalls.py ROUND1 ROUND2 ...

adds up the rounds of one loop, given in their order (the directories
they wrote): what was covered after each, and the gates of the last one
with all that was tried at them in any round.
"""
import collections
import json
import pathlib
import sys
import time

MOST = 25               # gates in stalls.txt

# how a try is counted (Search.tell) -> (which search, what became of it)
TRIES = {
    "asked": ("follow", "asked"), "none": ("follow", "no answer"),
    "same": ("follow", "an answer that was run before"),
    "turned": ("follow", "taken"), "before": ("follow", "went as before"),
    "other": ("follow", "did not come to it"),
    "fixed": ("follow", "read no input"),
    "wrong": ("follow", "went another way than the model"),
    "left": ("follow", "the model was not there"),
    "set": ("follow", "what sets it asked"),
    "set_took": ("follow", "taken by what sets it"),
    "u_asked": ("units", "asked"), "u_no": ("units", "no input does it "
                                            "from that place"),
    "u_late": ("units", "out of time"), "u_odd": ("units", "no use"),
    "u_ran": ("units", "run"), "u_took": ("units", "taken"),
    "c_tried": ("clear", "tried"), "c_steps": ("clear", "steps nearer"),
    "x_tried": ("context", "tried"), "x_steps": ("context", "steps nearer"),
    "q_none": ("requests", "runs with nothing to ask"),
    "d_failed": ("direct", "pursued in vain"),
}


def kind_of(c):
    """What a condition is like, in words"""
    if not isinstance(c, dict):
        return "a file statement or other test"
    found, joined = collections.Counter(), 0

    def look(x):
        nonlocal joined
        if isinstance(x, list):
            for y in x:
                look(y)
        elif isinstance(x, dict):
            if "cmp" in x:
                a, b = x.get("l") or {}, x.get("r") or {}
                const = any(isinstance(y, dict) and "f" not in y
                            and ("n" in y or "s" in y or "c" in y)
                            for y in (a, b))
                same = "=" if x["cmp"] in ("=", "<>") else "order"
                found[("an item with a constant" if const else
                       "an item with an item")
                      + (" (equal)" if same == "=" else " (order)")] += 1
                return
            joined += ("and" in x) + ("or" in x)
            if "fn" in x or "test" in x:
                found["a class or function"] += 1
            for y in x.values():
                look(y)
    look(c)
    return ", ".join(f"{n} x {k}" if n > 1 else k
                     for k, n in found.most_common(3)) or "another test"


def ended(t):
    """In a word: how what was tried at a gate ended"""
    ran = t.get("u_ran", 0) + t.get("turned", 0) + t.get("before", 0) \
        + t.get("other", 0)
    asked = t.get("asked", 0) + t.get("u_asked", 0)
    if not asked and not t.get("on") and not ran \
            and not t.get("c_tried") and not t.get("x_tried"):
        return "never asked"
    rows = {"the program sets it: no input at the test":
            t.get("fixed", 0),
            "the solver has no input for it":
            t.get("none", 0) + t.get("u_no", 0),
            "the question is out of time": t.get("u_late", 0),
            "an answer was run and went another way": max(
                0, ran - t.get("u_took", 0) - t.get("turned", 0)),
            "the model and the run differ":
            t.get("wrong", 0) + t.get("left", 0),
            "taken, but in no run that is kept":
            t.get("u_took", 0) + t.get("turned", 0)}
    best = max(rows, key=lambda k: rows[k])
    return best if rows[best] else "come to, never asked"


def gates(s, seconds=5.0):
    """(gates: [{...}] with the most behind them first, open outcomes
    asked for, those with nothing above them)"""
    g = s.g
    left = sorted(x for x in s.open() if g.is_goal(x[0]))
    come, until = {d for d, _ in g.covered}, time.time() + seconds
    failed = getattr(getattr(s, "direct", None), "failed", None)
    out, nothing = {}, 0
    for x in left:
        a, far = x, 0
        if x[0] not in come:
            a, far = s.above_open(x[0], come), 1
            if a is None:
                nothing += 1
                continue
        seen = {a}
        while True:
            b = s.first_of(a, until) if a[0] in come else None
            if b is None or b in seen or b in g.covered or b[0] not in come:
                break
            seen.add(b)
            a, far = b, far + 1
        r = out.setdefault(a, {"behind": 0, "itself": 0, "far": 0})
        r["itself" if a == x else "behind"] += 1
        r["far"] = max(r["far"], far)
    rows = []
    for (d, way), r in out.items():
        t = dict(s.told.get((d, way), {}))
        if isinstance(failed, dict) and isinstance(
                failed.get((d, way)), int):
            t["d_failed"] = failed[d, way]
        # (where runs of answers left the path: what is tested there)
        off = {k[4:]: "the path was kept, to an end before the test"
               if k == "off:" else kind_of(s.routes.g.cond.get(int(k[4:])))
               + "; from: " + (" + ".join(s.routes.comes_from(int(k[4:])))
                               or "not known") if s.routes else "not known"
               for k in t if k.startswith("off:")}
        cost, first, _ = s.first.get((d, way), (0, None, 0))
        rows.append({
            "decision": d, "way": way, "line": s.line.get(d), **r,
            "no_route": cost == -1, "tries": t, "off": off,
            "context": s.map.said((d, way)) if s.map else "not known",
            "test": kind_of(s.routes.g.cond.get(d)) if s.routes else "",
            "from": s.routes.comes_from(d) if s.routes else []})
    rows.sort(key=lambda r: (-r["behind"], -r["itself"], r["decision"],
                             r["way"]))
    return rows, len(left), nothing


def text(rows, head, most=MOST):
    """The lines of stalls.txt"""
    out = ["where the search stalls (counts and kinds, nothing of the "
           "program)", *head, ""]
    how = collections.Counter()
    for r in rows:
        how["no route to it is known" if r["no_route"]
            else ended(r["tries"])] += r["behind"] + r["itself"]
    out.append("open outcomes by how their gate's tries ended:")
    out += [f"  {n:5}  {k}" for k, n in how.most_common()]
    ctx = collections.Counter()
    for r in rows:
        ctx[r.get("context", "not known")] += r["behind"] + r["itself"]
    out += ["", "open outcomes by whether the context their gate needs was "
            "there:"]
    out += [f"  {n:5}  {k}" for k, n in ctx.most_common()]
    src = collections.Counter()
    for r in rows:
        src[" + ".join(r["from"]) or "not known"] += \
            r["behind"] + r["itself"]
    out += ["", "open outcomes by where what their gate tests comes from:"]
    out += [f"  {n:5}  {k}" for k, n in src.most_common(12)]
    out += ["", f"gates, the {min(most, len(rows))} of {len(rows)} with "
            "most behind them (each the first on the cheapest way known, "
            "not always the only one):"]
    for i, r in enumerate(rows[:most], 1):
        out.append(f"  G{i}  {r['behind']} behind it"
                   + (", itself asked for" if r["itself"] else "")
                   + (f", up to {r['far']} ways on" if r["far"] else "")
                   + (", NO ROUTE" if r["no_route"] else "")
                   + (f", a gate for {r['rounds']} rounds"
                      if r.get("rounds") else ""))
        out.append(f"      test: {r['test']}; from: "
                   + (" + ".join(r["from"]) or "not known"))
        out.append(f"      context: {r.get('context', 'not known')}")
        by = {}
        for k, n in r["tries"].items():
            if k in TRIES and n:
                who, what = TRIES[k]
                by.setdefault(who, []).append(f"{what} {n}")
        out.append("      tried: " + ("; ".join(
            f"{who}: {', '.join(v)}" for who, v in by.items()) or "nothing"))
        lost = collections.Counter()
        for k, n in r["tries"].items():
            if k.startswith("off:"):
                lost[r.get("off", {}).get(k[4:], "not known")] += n
        for k, n in lost.most_common(3):
            out.append(f"      runs of answers left the path {n} times at: "
                       f"{k}")
        out.append(f"      so far: {ended(r['tries'])}")
    if len(rows) > most:
        rest = rows[most:]
        out.append(f"  ... and {len(rest)} more, "
                   f"{sum(r['behind'] for r in rest)} behind them")
    return out


def spent(total):
    """What each search found, the seconds it had, and the errors that
    stopped it (places in this program, not in the one searched)"""
    all_ = (total.get("spent") or {}).items()
    return ["  " + ", ".join(
        f"{name} {t} s" + (f" (found {n})" if n else "")
        for name, (n, t, *_) in all_)] * bool(all_) + [
        f"  {name} was stopped by {x}" for name, (_, _, *errs) in all_
        for x in errs]


def unended(total):
    """How many runs did not come to an end, and what is open although
    such runs took it"""
    n, cut = total.get("unended"), total.get("cut") or {}
    return [f"  of {total['made']} runs {sum(cut.values())} did not end: " +
            ", ".join(f"{k} given up {why}" for why, k in sorted(
                cut.items(), key=lambda x: -x[1])) +
            " (--run-seconds, --max-events)"] * bool(cut) + [
        f"  {n} of the open ones are taken, but only by such runs"] * bool(n)


def write(s):
    """The two files of a round"""
    g = s.g
    rows, left, nothing = gates(s)
    last = s.gains[-1] if s.gains else (0.0, 0)
    had = sum(1 for d, _ in g.covered if g.is_goal(d))
    on = sum(1 for x in s.open() if g.is_goal(x[0]) and x in g.unended)
    total = {"covered": had, "open": left, "nothing": nothing,
             "spent": getattr(s, "spent", {}), "unended": on,
             "made": g.made, "cut": g.cut,
             "seconds": round(time.time() - g.t0), "last": round(last[0]),
             "gains": [[round(t), n] for t, n in s.gains[-200:]]}
    head = [f"asked for: {had} covered, {left} open"
            + (f", {nothing} of them with nothing above them come to"
               if nothing else ""),
            *unended(total),
            f"the last new one after {total['last']} of {total['seconds']} s",
            *spent(total)]
    with open(g.out / "stalls.jsonl", "w") as f:
        f.write(json.dumps(total) + "\n")
        for r in rows:
            f.write(json.dumps(r) + "\n")
    (g.out / "stalls.txt").write_text("\n".join(text(rows, head)) + "\n")


def added(dirs):
    """The rounds of a loop in one: (rows, head)"""
    tries, rounds, head, rows = {}, collections.Counter(), [], []
    off = {}
    for i, d in enumerate(dirs, 1):
        with open(pathlib.Path(d) / "stalls.jsonl") as f:
            total, *rows = map(json.loads, f)
        head.append(f"round {i}: {total['covered']} covered, "
                    f"{total['open']} open, the last new one after "
                    f"{total['last']} of {total['seconds']} s")
        head += unended(total) + spent(total)
        for r in rows:
            k = r["decision"], r["way"]
            rounds[k] += 1
            t = tries.setdefault(k, collections.Counter())
            t.update({a: n for a, n in r["tries"].items()
                      if isinstance(n, int)})
            off.setdefault(k, {}).update(r.get("off", {}))
    for r in rows:
        k = r["decision"], r["way"]
        r["tries"], r["rounds"], r["off"] = dict(tries[k]), rounds[k], off[k]
    return rows, head


if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        sys.exit(__doc__)
    print("\n".join(text(*added(sys.argv[1:]))))
