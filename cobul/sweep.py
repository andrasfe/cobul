#!/usr/bin/env python3
"""witgen on every COBOL program under some directories, and one table.

    cobul/sweep.py --out DIR [--method both] [--seconds 90] [--jobs 3]
                   [--solvers N] SOURCES...

For programs witgen was not made on: what it does with a program it has
never seen is what it is worth.  Every file with the suffix .cbl, .cob or
.cobol under SOURCES is a program; every directory under SOURCES that has
a copybook or a program is given as -I.  Nothing is set for any program.

The table (DIR/table.txt) has a line for each program: outcomes taken by a
witness, outcomes there are, those shown to be taken by no input, those
left open, and for a program that did not run the last line it printed.
The last line is the total.  DIR/NAME has what witgen wrote for NAME.
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import json
import subprocess
import sys
from pathlib import Path

PROGRAMS = (".cbl", ".cob", ".cobol")
COPIED = (*PROGRAMS, ".cpy", ".dcl", ".inc", "")


def one(p, out, inc, a):
    where, log = out / p.stem, out / (p.stem + ".log")
    cmd = [sys.executable, str(Path(__file__).with_name("witgen.py")),
           "--source", str(p), *inc, "--out", str(where),
           "--method", a.method, "--seconds", str(a.seconds)]
    if a.solvers is not None:
        cmd += ["--solvers", str(a.solvers)]
    if a.threads:
        cmd += ["--threads", str(a.threads)]
    try:
        with open(log, "w") as f:
            rc = subprocess.run(cmd, stdout=f, stderr=subprocess.STDOUT,
                                timeout=a.seconds * 3 + 300).returncode
    except subprocess.TimeoutExpired:
        rc = "time"
    try:
        r = json.loads((where / "report.txt.json").read_text())
        return (p.stem, rc, r["outcomes_covered"], r["outcomes_possible"],
                r.get("outcomes_impossible") or 0, r["witnesses"],
                r["stats"].get("real_mismatch", 0), "")
    except (OSError, ValueError, KeyError):
        last = [x for x in log.read_text(errors="replace").splitlines()
                if x.strip()][-1:]
        return (p.stem, rc, 0, 0, 0, 0, 0, (last or [""])[0][-100:])


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("sources", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--method", default="both")
    ap.add_argument("--seconds", type=float, default=90)
    ap.add_argument("--jobs", type=int, default=3,
                    help="programs at a time")
    ap.add_argument("--solvers", type=int)
    ap.add_argument("--threads", type=int, default=2)
    a = ap.parse_args()
    out = Path(a.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    progs, dirs = [], set()
    for d in map(Path, a.sources):
        for p in sorted(d.rglob("*")):
            if p.is_file() and p.suffix.lower() in COPIED:
                dirs.add(p.parent)
                if p.suffix.lower() in PROGRAMS:
                    progs.append(p)
    inc = [x for d in sorted(dirs) for x in ("-I", str(d))]
    with cf.ThreadPoolExecutor(a.jobs) as ex:
        rows = list(ex.map(lambda p: one(p, out, inc, a), progs))
    cov = tot = imp = ran = bad = 0
    lines = []
    for name, rc, c, t, i, w, mm, why in rows:
        if w:
            ran, cov, tot, imp, bad = ran + 1, cov + c, tot + t, imp + i, bad + mm
        lines.append(f"{name:14s} {c:5d} of {t:5d}  no input {i:4d}  "
                     f"open {t - c - i:4d}  witnesses {w:4d}"
                     + (f"  status {rc}: {why}" if not w else ""))
    lines.append(
        f"TOTAL {cov} of {tot} taken ({100 * cov / max(tot, 1):.1f}%), "
        f"{imp} by no input, {tot - cov - imp} open "
        f"({100 * (cov + imp) / max(tot, 1):.1f}% settled); "
        f"{ran} of {len(rows)} programs ran; replays that differ: {bad}")
    (out / "table.txt").write_text("\n".join(lines) + "\n")
    print(lines[-1])


if __name__ == "__main__":
    main()
