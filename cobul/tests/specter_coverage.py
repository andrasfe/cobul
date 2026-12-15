#!/usr/bin/env python3
"""Specter's stored tests for a program against a witgen run, paragraph by
paragraph.

Specter numbers the branches of its own model of the program; cobul numbers
the decisions the compiler made.  The totals are not in the same units, so
the comparison is made per paragraph: the share of its own outcomes each
has, for the paragraphs in which both count any.

    specter_coverage.py --specter ~/specter/examples --program COACTUPC \\
        --table build/COACTUPC.cobul.json --out found

--out is a directory witgen.py wrote (witnesses.jsonl, paragraph_only.jsonl).
Nothing of Specter is written to.
"""
import argparse
import collections
import json
import re
from pathlib import Path


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--specter", required=True,
                    help="directory with PROGRAM.py and PROGRAM_tests.jsonl")
    ap.add_argument("--program", required=True)
    ap.add_argument("--table", required=True, help="PROGRAM.cobul.json")
    ap.add_argument("--out", required=True, help="a directory witgen.py wrote")
    a = ap.parse_args()
    table = json.loads(Path(a.table).read_text())
    names = [p["name"] for p in table["paragraphs"]]
    para = {d["id"]: names[d["para"]] for d in table["decisions"]
            if d.get("para") is not None}
    out = Path(a.out)
    whole = set()
    for line in (out / "witnesses.jsonl").read_text().splitlines():
        whole |= {tuple(x) for x in json.loads(line)["outcomes"]}
    only = set()
    if (out / "paragraph_only.jsonl").exists():
        for line in (out / "paragraph_only.jsonl").read_text().splitlines():
            r = json.loads(line)
            only.add((r["decision"], r["outcome"]))
    possible, runs, inside = (collections.Counter() for _ in range(3))
    for d in table["decisions"]:
        possible[para.get(d["id"])] += 2
    for d, _ in whole:
        runs[para.get(d)] += 1
    for d, _ in only:
        inside[para.get(d)] += 1

    # Specter's model: which branch ids are in which paragraph
    theirs, cur = collections.defaultdict(set), None
    for line in (Path(a.specter) / f"{a.program}.py").read_text().splitlines():
        m = re.search(r'"""Paragraph (\S+) ', line)
        if m:
            cur = m.group(1).upper()
        m = re.search(r"_branches', set\(\)\)\.add\((-?\d+)\)", line)
        if m:
            theirs[cur].add(int(m.group(1)))
    covered, tests, direct = set(), 0, 0
    for line in (Path(a.specter) / f"{a.program}_tests.jsonl").read_text() \
            .splitlines():
        t = json.loads(line)
        if "branches_covered" not in t:
            continue
        tests += 1
        covered |= set(t["branches_covered"])
        direct += names[0] not in t.get("paragraphs_covered", [])
    print(f"Specter: {tests} tests with coverage, {direct} of them do not "
          f"start at {names[0]}; {len(covered)} of "
          f"{sum(len(v) for v in theirs.values())} branch outcomes")
    print(f"witgen:  {len(whole)} of {2 * len(table['decisions'])} decision "
          f"outcomes in whole runs, {len(only)} more only inside a paragraph")
    tally = {"runs": collections.Counter(), "all": collections.Counter()}

    def who(mine, his):
        return "witgen" if mine > his + 1e-9 else \
            "Specter" if his > mine + 1e-9 else "same"

    for p in names:
        if not theirs.get(p) or not possible[p]:
            continue
        his = len(theirs[p] & covered) / len(theirs[p])
        a1 = who(runs[p] / possible[p], his)
        a2 = who((runs[p] + inside[p]) / possible[p], his)
        tally["runs"][a1] += 1
        tally["all"][a2] += 1
        print(f"{p:32s} Specter {len(theirs[p] & covered):3d}/{len(theirs[p]):3d}"
              f"   whole runs {runs[p]:3d}/{possible[p]:3d} {a1:8s}"
              f" + inside {inside[p]:2d} {a2}")
    for key, text in (("runs", "whole runs"),
                      ("all", "with the outcomes only inside a paragraph")):
        t = tally[key]
        print(f"{text}: witgen higher in {t['witgen']}, Specter higher in "
              f"{t['Specter']}, same in {t['same']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
