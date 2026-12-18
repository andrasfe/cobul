#!/usr/bin/env python3
"""Replay Specter's witnesses on a stock build and on a cobul build.

A witness is one of Specter's stored test cases: values for the program's
variables and the results of its external operations.  Specter runs it on
a mock-instrumented copy of the program (file I/O, CALL and EXEC CICS
replaced by reads from a mock data file, DISPLAY probes for paragraphs and
branches).  This script feeds each witness, through Specter's own code, to
that mock program compiled three ways

    stock GnuCOBOL            cobc -x
    cobul                     cobc -x -fcobul
    cobul with decisions      cobc -x -fcobul -fcobul-decisions

and checks that

1. exit status, standard output and standard error are the same for the
   stock build and for each cobul build, run with no COBUL_ variable and
   with tracing on;
2. the paragraphs cobul's trace says were entered are, in order, the
   paragraphs Specter's own probes (SPECTER-TRACE lines) report;
3. for the stores that record them (specter-algos), the paragraphs and
   branches of the stock run are the ones stored with the witness.

With --search it also runs Specter's own witness search on one of its
experiment programs and makes the same comparison on every input the
search tries.

It imports the specter package from ~/specter, so it needs a Python that
has Specter's dependencies (PyYAML for --search):

    python3.11 specter_witnesses.py [--json out.json] [PROGRAM ...]
    python3.11 specter_witnesses.py --search CBACT01C --search COSGN00C

Places (environment variables override): COBUL_SPECTER_DIR (~/specter),
COBUL_SPECTER_ALGOS_DIR (~/specter-algos), COBUL_CARDDEMO_DIR, and the
compilers COBUL_STOCK_COBC and COBUL_COBC.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import nesting_flags                    # noqa: E402

HOME = Path.home()
REPO = Path(__file__).resolve().parents[2]
SPECTER = Path(os.environ.get("COBUL_SPECTER_DIR", HOME / "specter"))
ALGOS = Path(os.environ.get("COBUL_SPECTER_ALGOS_DIR", HOME / "specter-algos"))
CARDDEMO = Path(os.environ.get(
    "COBUL_CARDDEMO_DIR", HOME / "aws-mainframe-modernization-carddemo/app"))
STOCK_COBC = os.environ.get("COBUL_STOCK_COBC", "/opt/homebrew/bin/cobc")
FORK_COBC = os.environ.get("COBUL_COBC", str(REPO / "_inst" / "bin" / "cobc"))

# the flags Specter compiles its mock programs with
SPECTER_FLAGS = ["-std=ibm", "-Wno-dialect", "-frelax-syntax-checks",
                 "-frelax-level-hierarchy"]

IMS = CARDDEMO / "app-authorization-ims-db2-mq"

# program: (source, copybook directories, existing mock source or None,
#           witness store, AST)
SPECTER_PROGRAMS = {
    "COSGN00C": (
        CARDDEMO / "cbl/COSGN00C.cbl", [CARDDEMO / "cpy", CARDDEMO / "cpy-bms"],
        SPECTER / "specter/experiments/programs/_inputs/COSGN00C"
                  "/.specter_build_COSGN00C/COSGN00C.mock.cbl",
        SPECTER / "examples/COSGN00C_tests.jsonl",
        SPECTER / "examples/COSGN00C.cbl.ast"),
    "COACTUPC": (
        CARDDEMO / "cbl/COACTUPC.cbl", [CARDDEMO / "cpy", CARDDEMO / "cpy-bms"],
        CARDDEMO / "cbl/.specter_build_COACTUPC/COACTUPC.mock.cbl",
        SPECTER / "examples/COACTUPC_tests.jsonl",
        SPECTER / "examples/COACTUPC.cbl.ast"),
    "COTRN00C": (
        CARDDEMO / "cbl/COTRN00C.cbl", [CARDDEMO / "cpy", CARDDEMO / "cpy-bms"],
        None,
        SPECTER / "examples/COTRN00C_tests.jsonl",
        SPECTER / "examples/COTRN00C.cbl.ast"),
    "COPAUA0C": (
        IMS / "cbl/COPAUA0C.cbl",
        [IMS / "cpy", IMS / "cpy-bms", CARDDEMO / "cpy", CARDDEMO / "cpy-bms"],
        IMS / "cbl/.specter_build_COPAUA0C/COPAUA0C.mock.cbl",
        SPECTER / "examples/tests.jsonl",
        SPECTER / "examples/COPAUA0C.cbl.ast"),
}

TRACE_LINE = re.compile(r"^SPECTER-TRACE:(\S+)", re.M)
PROBE = re.compile(r"DISPLAY\s+'SPECTER-TRACE:([^']+)'", re.I)


def trace_probes(mock: Path) -> tuple[set, set]:
    """Specter's paragraph probes in a mock source: those that are the
    first statement of the paragraph they name, and the others.  (A mock
    can comment a paragraph's header out and leave its probe, which then
    runs as part of the paragraph before.)"""
    real, orphan = set(), set()
    previous = ""
    for line in mock.read_text(errors="replace").splitlines():
        if len(line) > 6 and line[6] in "*/":
            continue
        code = line[7:72].strip()
        if not code:
            continue
        m = PROBE.search(code)
        if m:
            name = m.group(1).upper()
            header = previous.upper().rstrip(".").strip()
            (real if header == name else orphan).add(name)
        previous = code
    return real, orphan - real


def compile_three(mock: Path, d: Path, stem: str, includes, flags) -> dict:
    """The mock program compiled by stock, by cobul, and by cobul with
    decisions.  Returns {name: executable}."""
    builds = {}
    for name, cobc, extra in (("stock", STOCK_COBC, []),
                              ("cobul", FORK_COBC, ["-fcobul"]),
                              ("decisions", FORK_COBC,
                               ["-fcobul", "-fcobul-decisions"])):
        out = d / name
        out.mkdir(parents=True, exist_ok=True)
        exe = out / stem
        cmd = [cobc, "-x", *flags, *extra, "-o", str(exe), str(mock)]
        for inc in includes:
            cmd += ["-I", str(inc)]
        p = subprocess.run(cmd, cwd=out, capture_output=True, text=True)
        deep = nesting_flags(cobc)
        if p.returncode != 0 and name != "stock" and deep:
            # two CardDemo programs nest IFs deeper than clang's default
            p = subprocess.run(cmd[:1] + deep + cmd[1:],
                               cwd=out, capture_output=True, text=True)
        if p.returncode != 0:
            raise RuntimeError(f"{name}: cannot compile {mock.name}:\n"
                               f"{p.stderr[-1500:]}")
        builds[name] = exe
    return builds


def run_exe(exe: Path, dat: Path, timeout: int, extra_env=None):
    env = {k: v for k, v in os.environ.items() if not k.startswith("COBUL_")}
    env["MOCKDATA"] = str(dat)
    env["DD_MOCKDATA"] = str(dat)
    env.update(extra_env or {})
    try:
        p = subprocess.run([str(exe)], capture_output=True, timeout=timeout,
                           env=env, cwd=exe.parent)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired as exc:
        # a run that does not end: what it printed until it was stopped
        return None, exc.stdout or b"", exc.stderr or b""


def entered_paragraphs(trace_path: Path) -> list[str]:
    out = []
    for line in trace_path.read_text().splitlines():
        e = json.loads(line)
        if e["ev"] == "prog_enter" or (
                e["ev"] == "boundary" and e["kind"] != "return"):
            out.append(e["to"]["para"])
    return out


class Comparison:
    """Runs one mock data file on every build and notes differences."""

    save_dir: Path | None = None     # --save-inputs: keep every data file

    def __init__(self, program: str, builds: dict, mock: Path, timeout: int):
        if self.save_dir is not None:
            self.saved = self.save_dir / program.replace(" ", "_")
            self.saved.mkdir(parents=True, exist_ok=True)
            shutil.copy(mock, self.saved / "mock.cbl")
        self.program = program
        self.builds = builds
        self.timeout = timeout
        # the paragraphs that carry one of Specter's trace probes
        self.probed, self.orphan_probes = trace_probes(mock)
        self.witnesses = 0
        self.runs = 0
        self.timeouts = 0
        self.crashes = 0
        self.mismatches: list[str] = []
        self.paragraph_checks = 0
        self.prefix_bytes = 0
        self.stock = None           # the stock result of the last witness

    def note(self, what: str):
        if len(self.mismatches) < 20:
            self.mismatches.append(what)

    def __call__(self, dat: Path, label: str):
        self.witnesses += 1
        if self.save_dir is not None:
            name = re.sub(r"[^A-Za-z0-9_.-]+", "_", label.split(" ", 1)[-1])
            shutil.copy(dat, self.saved / f"{self.witnesses:04d}_{name}.dat")
        stock = run_exe(self.builds["stock"], dat, self.timeout)
        self.stock = stock
        if stock[0] is None or stock[0] < 0:
            # The witness makes the program loop until Specter's timeout,
            # or the system ends it with a signal: on Linux some inputs
            # make Specter's mock of CBSTM03A reference invalid memory, in
            # the stock build as in the fork (on macOS in neither).  Each
            # build is cut off somewhere else, and what it had printed but
            # not yet written out is lost, so compare what both printed up
            # to the shorter of the two.
            if stock[0] is None:
                self.timeouts += 1
            else:
                self.crashes += 1
            got = run_exe(self.builds["cobul"], dat, self.timeout)
            n = min(len(stock[1]), len(got[1]))
            if got[0] != stock[0]:
                self.note(f"{label}: stock does not end by itself "
                          f"({stock[0]}), cobul ends otherwise ({got[0]})")
            elif n == 0 or got[1][:n] != stock[1][:n]:
                self.note(f"{label}: output of the runs that were cut off "
                          f"differs within the first {n} bytes")
            else:
                self.prefix_bytes += n
            return stock
        specter_trace = [p.upper() for p in
                         TRACE_LINE.findall(stock[1].decode(errors="replace"))
                         if p.upper() in self.probed]
        for name in ("cobul", "decisions"):
            exe = self.builds[name]
            trace = exe.parent / "trace.jsonl"
            for mode, env in (("plain", None),
                              ("traced", {"COBUL_TRACE": str(trace)})):
                got = run_exe(exe, dat, self.timeout * 4, env)
                self.runs += 1
                if got != stock:
                    # a program that shows the time can differ by itself
                    again = run_exe(self.builds["stock"], dat, self.timeout)
                    if got != again:
                        which = [n for n, a, b in zip(
                            ("status", "stdout", "stderr"), got, stock)
                            if a != b]
                        self.note(f"{label}: {name} {mode} differs in "
                                  f"{', '.join(which)}")
                        continue
                if mode == "traced":
                    mine = [p.upper() for p in entered_paragraphs(trace)
                            if p and p.upper() in self.probed]
                    self.paragraph_checks += 1
                    if mine != specter_trace:
                        self.note(f"{label}: {name} paragraphs differ from "
                                  f"SPECTER-TRACE ({len(mine)} against "
                                  f"{len(specter_trace)})")
        return stock

    def report(self) -> dict:
        return {"program": self.program, "witnesses": self.witnesses,
                "timeouts": self.timeouts,
                "crashes": self.crashes,
                "timeout_prefix_bytes": self.prefix_bytes,
                "cobul_runs": self.runs,
                "paragraph_checks": self.paragraph_checks,
                "probes_without_paragraph": sorted(self.orphan_probes),
                "mismatches": self.mismatches}


def replay_specter_store(name: str, work: Path, timeout: int) -> dict:
    """One of Specter's own stores, replayed with Specter's code."""
    sys.path.insert(0, str(SPECTER))
    import specter.cobol_executor as cobol_executor
    from specter.ast_parser import parse_ast
    from specter.cobol_coverage import _python_pre_run, load_existing_coverage
    from specter.code_generator import generate_code
    from specter.monte_carlo import _load_module
    from specter.variable_extractor import extract_variables

    source, includes, mock, store, ast = SPECTER_PROGRAMS[name]
    stale = None
    d = work / name
    build = d / "ctx"
    build.mkdir(parents=True, exist_ok=True)
    # Specter builds next to the source; here a copy is used, so its
    # own build directories are left alone
    src = d / source.name
    shutil.copy(source, src)
    mock_here = build / f"{src.stem}.mock.cbl"
    if mock is not None and mock.exists():
        shutil.copy(mock, mock_here)
        p = subprocess.run([STOCK_COBC, "-x", *SPECTER_FLAGS, "-o",
                            str(build / src.stem), str(mock_here),
                            *sum((["-I", str(i)] for i in includes), [])],
                           capture_output=True, text=True, cwd=build)
        if p.returncode != 0:
            # a mock left over from an earlier Specter that no longer
            # compiles: have Specter instrument the source afresh
            stale = f"{mock}: does not compile with stock cobc; " \
                    f"instrumented afresh"
            mock_here.unlink()
            (build / src.stem).unlink(missing_ok=True)
    # with a mock in place this only reads it; without one it instruments
    # the source itself (no LLM fallback)
    context = cobol_executor.prepare_context(
        src, includes, enable_branch_tracing=True, coverage_mode=True,
        work_dir=build, allow_hardening_fallback=False)
    mock_here = Path(context.instrumented_source_path)

    builds = compile_three(mock_here, d, src.stem, includes, SPECTER_FLAGS)
    compare = Comparison(name, builds, mock_here, timeout)

    program = parse_ast(ast)
    code = generate_code(program, extract_variables(program), instrument=True,
                         cobol_source=str(src))
    py = d / f"{program.program_id}.py"
    py.write_text(code)
    module = _load_module(py)

    # Specter hands the data file to run_cobol: compare there
    state = {"label": ""}

    def run_cobol(executable_path, mock_data_path, timeout=30):
        rc, out, err = compare(Path(mock_data_path), state["label"])
        if rc is None:
            return -1, "", "Execution timed out"
        return rc, out.decode(errors="replace"), err.decode(errors="replace")

    cobol_executor.run_cobol = run_cobol
    cases, _, _ = load_existing_coverage(store)
    for tc in cases:
        state["label"] = f"{name} {tc.get('id', '?')}"
        input_state = tc.get("input_state", {})
        outcomes = tc.get("stub_outcomes") or None
        defaults = tc.get("stub_defaults") or None
        stub_log = _python_pre_run(module, input_state,
                                   outcomes if isinstance(outcomes, dict) else None,
                                   defaults)
        cobol_executor.run_test_case(context, input_state, stub_log,
                                     work_dir=d, timeout=timeout,
                                     stub_defaults=defaults)
    report = compare.report()
    if stale:
        report["note"] = stale
    return report


def replay_algos_stores(work: Path, timeout: int) -> dict:
    """The six stores of specter-algos (program CBSTM03A), replayed with
    its code, and checked against what each witness recorded."""
    sys.path.insert(0, str(ALGOS / "src"))
    import specter_algos.cobol_run as cobol_run

    d = work / "CBSTM03A"
    d.mkdir(parents=True, exist_ok=True)
    mock = ALGOS / "programs/CBSTM03A/CBSTM03A.mock.cbl"
    # as the binary that ships with specter-algos was built: no -std=ibm
    # (with it two branches go the other way and the stored coverage is
    # not reproduced)
    builds = compile_three(mock, d, "CBSTM03A", [], [])
    compare = Comparison("CBSTM03A", builds, mock, timeout)
    recorded = {"same": 0, "different": []}

    state = {"label": ""}

    def run_binary(executable, mock_data, timeout=30):
        rc, out, err = compare(Path(mock_data), state["label"])
        if rc is None:
            return -1, "", "Execution timed out"
        return rc, out.decode(errors="replace"), err.decode(errors="replace")

    cobol_run.run_binary = run_binary
    for store in sorted((ALGOS / "stores").glob("*.jsonl")):
        for line in store.read_text().splitlines():
            tc = json.loads(line)
            state["label"] = f"CBSTM03A {tc['id']}"
            result = cobol_run.run_test_case(
                builds["stock"], dict(map(tuple, tc["input_state"])),
                tc["stub_outcomes"], timeout=timeout, work_dir=d)
            if compare.stock[0] is None:
                continue
            if (sorted(result.paragraphs_hit) == tc["paragraphs_hit"]
                    and sorted(map(str, result.branches_hit))
                    == tc["branches_hit"]):
                recorded["same"] += 1
            else:
                recorded["different"].append(tc["id"])
                compare.note(f"CBSTM03A {tc['id']}: the stock run does not "
                             f"reproduce the stored paragraphs and branches")
    report = compare.report()
    # (a witness whose run does not end is cut off at the timeout, so its
    # coverage is whatever was reached by then: not compared)
    report["recorded_coverage_reproduced"] = recorded["same"]
    report["recorded_coverage_differs"] = recorded["different"]
    return report


def search_with_comparison(name: str, work: Path, timeout: int,
                           algorithms=None) -> dict:
    """Specter's own witness search (the six algorithms of
    specter.experiments, seed 42) on one of its experiment programs, with
    every input the search tries also run on the cobul builds.

    The search works on a copy of the program's inputs, so nothing is
    written in Specter's tree."""
    sys.path.insert(0, str(SPECTER))
    import dataclasses

    import specter.cobol_executor as cobol_executor
    from specter.experiments.cli import run_baseline
    from specter.experiments.coverage_tools import run_witness_search
    from specter.experiments.profiles import PROFILES

    profile = PROFILES[name]
    spec = profile["spec"]
    inputs = Path(spec.cobol_source).resolve().parent
    d = work / (name + "_search")
    copy = d / "inputs"
    shutil.copytree(inputs, copy)

    def moved(path):
        return str(copy / Path(path).resolve().relative_to(inputs))

    includes = [moved(c) for c in spec.copybook_dirs]
    build = copy / f".specter_build_{name}"
    mock = build / f"{name}.mock.cbl"
    # the three builds, and Specter's own binary, all from this mock
    builds = compile_three(mock, d, name, includes, SPECTER_FLAGS)
    shutil.copy2(builds["stock"], build / name)
    os.utime(build / name)
    spec2 = dataclasses.replace(
        spec, cobol_source=moved(spec.cobol_source),
        ast_path=moved(spec.ast_path), copybook_dirs=tuple(includes))
    profile2 = {**profile, "spec": spec2}

    compare = Comparison(name + " search", builds, mock, timeout)
    count = {"n": 0}

    def run_cobol(executable_path, mock_data_path, timeout=30):
        count["n"] += 1
        rc, out, err = compare(Path(mock_data_path),
                               f"{name} search input {count['n']}")
        if rc is None:
            return -1, "", "Execution timed out"
        return rc, out.decode(errors="replace"), err.decode(errors="replace")

    cobol_executor.run_cobol = run_cobol
    out = d / "stores"
    baseline, _ = run_baseline(profile2, out)
    union, _, best = run_witness_search(profile2, baseline, out, rng_seed=42,
                                        algorithms=algorithms)
    report = compare.report()
    report["program"] = name + " (search)"
    report["branches_found"] = len(union)
    return report


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("programs", nargs="*",
                    help="default: every program with a witness store")
    ap.add_argument("--json", help="write the report here")
    ap.add_argument("--timeout", type=int, default=15)
    ap.add_argument("--search", action="append", default=[],
                    metavar="PROGRAM",
                    help="also run Specter's witness search on this "
                         "experiment program (CBACT01C, COSGN00C, "
                         "CBSTM03A), comparing every input it tries")
    ap.add_argument("--save-inputs", metavar="DIR",
                    help="keep the mock source and the data file of every "
                         "witness under DIR/<program>/")
    ap.add_argument("--algorithms",
                    help="for --search: comma-separated (default: all six)")
    args = ap.parse_args(argv)
    wanted = [p.upper() for p in args.programs]
    if not wanted and not args.search:
        wanted = list(SPECTER_PROGRAMS) + ["CBSTM03A"]
    wanted += ["search:" + p.upper() for p in args.search]
    algorithms = tuple(args.algorithms.split(",")) if args.algorithms else None
    if args.save_inputs:
        Comparison.save_dir = Path(args.save_inputs)

    reports = []
    with tempfile.TemporaryDirectory(prefix="cobul_witness_") as tmp:
        work = Path(tmp)
        for name in wanted:
            try:
                if name.startswith("search:"):
                    reports.append(search_with_comparison(
                        name[7:], work, args.timeout, algorithms))
                elif name == "CBSTM03A":
                    reports.append(replay_algos_stores(work, args.timeout))
                else:
                    reports.append(replay_specter_store(name, work,
                                                        args.timeout))
            except Exception as exc:        # report, go on with the rest
                text = f"{exc}"[:600]
                if "stalled" in text:
                    # Specter cannot produce a mock that compiles without
                    # its LLM compile-fix step: nothing to run
                    reports.append({"program": name, "skipped":
                                    "Specter has no mock of this program "
                                    "that stock cobc compiles: " + text})
                else:
                    reports.append({"program": name, "error": text})
            r = reports[-1]
            if "skipped" in r:
                print(f"{name}: NOT RUN. {r['skipped']}", flush=True)
            elif "error" in r:
                print(f"{name}: ERROR {r['error']}", flush=True)
            else:
                if "branches_found" in r:
                    print(f"   (the search reached {r['branches_found']} "
                          f"branches)")
                print(f"{r['program']}: {r['witnesses']} witnesses, "
                      f"{r['cobul_runs']} cobul runs compared, "
                      f"{r['paragraph_checks']} paragraph lists checked, "
                      f"{r['timeouts']} do not end "
                      f"({r['timeout_prefix_bytes']} bytes of their output "
                      f"compared), "
                      f"{len(r['mismatches'])} mismatches", flush=True)
                if r.get("note"):
                    print("   note: " + r["note"])
                if r.get("probes_without_paragraph"):
                    print("   Specter probes whose paragraph header is not "
                          "in the mock (left out of the paragraph check): "
                          + " ".join(r["probes_without_paragraph"]))
                if "recorded_coverage_reproduced" in r:
                    print(f"   stored paragraphs and branches reproduced by "
                          f"the stock run, of the runs that end: "
                          f"{r['recorded_coverage_reproduced']}"
                          f", not: {len(r['recorded_coverage_differs'])}")
                for m in r["mismatches"]:
                    print("   " + m)
    if args.json:
        Path(args.json).write_text(json.dumps(reports, indent=1))
    bad = [r for r in reports if r.get("error") or r.get("mismatches")]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
