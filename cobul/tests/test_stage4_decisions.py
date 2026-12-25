"""Stage 4: decisions (SPEC.md section 11).

With -fcobul-decisions a ``decision`` event follows each condition: IF,
WHEN, UNTIL, and the implicit ones of AT END, ON SIZE ERROR and the like.

The spec's test: the outcomes agree with the C compiler's own branch
counts for the same run.  The generated C is built with clang's coverage
instrumentation; clang counts, for every ``if`` and for every operand of
``&&`` and ``||``, how often it was true and false.  Those counts must be
the counts of decision outcomes, and of part results, in cobul's trace.
"""
import json
import re
import shutil
import subprocess
from collections import Counter

import pytest

from cobulctl import Controller
from common import (BASE_FLAGS, FORK_COBC, REPO, STOCK_COBC, clean_env,
                    compile_prog, flow_programs, own_program, read_trace,
                    run, small_programs)

COB_CONFIG = REPO / "_inst" / "bin" / "cob-config"
OWN = [own_program(n) for n in ("FILES", "FLOW", "CALLS", "TYPES", "ENDS")]
PROGRAMS = small_programs() + flow_programs() + OWN
DECISION_FLAGS = ["-fcobul", "-fcobul-decisions"]


def llvm_tool(name):
    """A tool of clang's: where Xcode has it (macOS), or on the path."""
    if shutil.which("xcrun"):
        r = subprocess.run(["xcrun", "-f", name], capture_output=True,
                           text=True)
        if r.returncode == 0:
            return r.stdout.strip()
    return shutil.which(name)


LLVM_COV = llvm_tool("llvm-cov")
LLVM_PROFDATA = llvm_tool("llvm-profdata")
# the branch counts are clang's: with gcc alone (the usual Linux set-up)
# these tests are skipped
CLANG = shutil.which("clang")
needs_llvm = pytest.mark.skipif(
    not (LLVM_COV and LLVM_PROFDATA and CLANG),
    reason="clang, llvm-cov and llvm-profdata needed")

DECISION = re.compile(r'cob_cobul_decision \(&cobul_p, (\d+), ')
PROGRAM = re.compile(r"/\* PROGRAM-ID '([^']+)' \*/")


def build_with_coverage(src, d):
    """Translate with cobc, compile the C with clang's coverage flags."""
    d.mkdir(parents=True, exist_ok=True)
    c = d / "prog.c"
    r = run([FORK_COBC, "-x", "-C", *DECISION_FLAGS, *BASE_FLAGS,
             "-o", c, src], cwd=d)
    assert r.rc == 0, r.err.decode()
    cflags = subprocess.check_output([COB_CONFIG, "--cflags"], text=True).split()
    libs = subprocess.check_output([COB_CONFIG, "--libs"], text=True).split()
    r = run([CLANG, *cflags, "-w", "-fprofile-instr-generate",
             "-fcoverage-mapping", "-o", d / "prog", c, *libs], cwd=d)
    assert r.rc == 0, r.err.decode()
    return d / "prog", c


def branch_counts(exe, profraw, c_file):
    """clang's branch regions of the generated C:
    [(line, col, end line, end col, times true, times false)]."""
    profdata = profraw.with_suffix(".profdata")
    subprocess.check_call([LLVM_PROFDATA, "merge", "-o", profdata, profraw])
    out = subprocess.check_output(
        [LLVM_COV, "export", exe, f"-instr-profile={profdata}"])
    for f in json.loads(out)["data"][0]["files"]:
        if f["filename"].endswith(c_file.name):
            return sorted(tuple(b[:6]) for b in f["branches"])
    return []


@needs_llvm
@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_outcomes_agree_with_clang_branch_counts(src, tmp_path):
    exe, c_file = build_with_coverage(src, tmp_path)
    trace = tmp_path / "trace.jsonl"
    profraw = tmp_path / "prog.profraw"
    run([exe], cwd=tmp_path,
        env=clean_env({"COBUL_TRACE": str(trace),
                       "LLVM_PROFILE_FILE": str(profraw)}))
    decisions = [e for e in read_trace(trace) if e["ev"] == "decision"]

    # what cobul reported
    # (decisions are numbered within each program of the source file)
    outcome = Counter(((e["prog"], e["id"]), e["outcome"]) for e in decisions)
    part = Counter(((e["prog"], e["id"]), p["n"], p["result"])
                   for e in decisions for p in e.get("parts", []))

    # where each decision is in the C code
    lines = c_file.read_text().split("\n")
    sites = {}
    prog = None
    for no, line in enumerate(lines, 1):
        m = PROGRAM.match(line)
        if m:
            prog = m.group(1)
        m = DECISION.search(line)
        if m:
            sites[(prog, int(m.group(1)))] = no
    listed = []
    for path in tmp_path.glob("*.cobul.json"):
        table = json.loads(path.read_text())
        listed += [(table["program"], d["id"])
                   for d in table.get("decisions", [])]
    assert sorted(sites) == sorted(listed)

    branches = branch_counts(exe, profraw, c_file)
    for dec, line in sites.items():
        mine = [b for b in branches if b[0] == line]
        assert mine, f"no branch at C line {line}"
        whole = mine[0]                       # leftmost: the if itself
        assert (whole[4], whole[5]) == (outcome[(dec, True)],
                                        outcome[(dec, False)]), \
            f"decision {dec} at C line {line}"
        # its parts: the operands of && and || inside the condition
        inner = [b for b in branches
                 if b != whole and (whole[0], whole[1]) <= (b[0], b[1])
                 and (b[2], b[3]) <= (whole[2], whole[3])]
        text = "\n".join(lines[whole[0] - 1:whole[2]])
        nparts = text.count("cob_cobul_part (")

        def part_counts(n, branch):
            """(true, false) a branch region should show for part n; a
            region that starts with ! counts the negated part."""
            t, f = part[(dec, n, True)], part[(dec, n, False)]
            negated = lines[branch[0] - 1][branch[1] - 1] == "!"
            return (f, t) if negated else (t, f)

        if nparts > 1:
            assert len(inner) == nparts
            for n, b in enumerate(inner, 1):
                assert (b[4], b[5]) == part_counts(n, b), \
                    f"decision {dec} part {n} at C line {line}"
        else:
            assert not inner
            if nparts == 1:
                at = text.index("cob_cobul_part (")
                negated = text[:at].rstrip().endswith("!")
                t, f = part[(dec, 1, True)], part[(dec, 1, False)]
                assert (whole[4], whole[5]) == ((f, t) if negated else (t, f))


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_same_behaviour_with_decisions(src, tmp_path):
    """Reporting decisions does not change what the program does."""
    stock = compile_prog(STOCK_COBC, src, tmp_path / "s")
    fork = compile_prog(FORK_COBC, src, tmp_path / "f", flags=DECISION_FLAGS)
    want = run([stock], cwd=tmp_path / "s")
    plain = run([fork], cwd=tmp_path / "f")
    traced = run([fork], cwd=tmp_path / "f",
                 env=clean_env({"COBUL_TRACE": str(tmp_path / "t.jsonl")}))
    assert (plain.rc, plain.out, plain.err) == (want.rc, want.out, want.err)
    assert (traced.rc, traced.out, traced.err) == (want.rc, want.out, want.err)


def test_no_decisions_without_the_flag(tmp_path):
    exe = compile_prog(FORK_COBC, own_program("FLOW"), tmp_path,
                       flags=["-fcobul"])
    trace = tmp_path / "t.jsonl"
    run([exe], cwd=tmp_path, env=clean_env({"COBUL_TRACE": str(trace)}))
    assert not [e for e in read_trace(trace) if e["ev"] == "decision"]
    assert "decisions" not in json.loads(
        (tmp_path / "FLOW.cobul.json").read_text())


def decisions_of(name_or_path, tmp_path, env=None):
    src = name_or_path if hasattr(name_or_path, "stem") \
        else own_program(name_or_path)
    exe = compile_prog(FORK_COBC, src, tmp_path, flags=DECISION_FLAGS)
    trace = tmp_path / "t.jsonl"
    run([exe], cwd=tmp_path,
        env=clean_env({"COBUL_TRACE": str(trace), **(env or {})}))
    return [e for e in read_trace(trace) if e["ev"] == "decision"]


def test_parts_and_operands(tmp_path):
    """IF A = 'Y' AND B = 'Y' ... ELSE IF A = 'Y' OR B = 'Y'"""
    src = [p for p in flow_programs() if p.stem == "12_nested_logic"][0]
    d = decisions_of(src, tmp_path)
    assert [(e["stmt"], e["at"], e["outcome"]) for e in d] == [
        ("IF", {"para": "A-MAIN", "line": 9}, False),
        ("IF", {"para": "A-MAIN", "line": 12}, True)]
    # an operand that is a data item is named (left_field, right_field)
    assert d[0]["parts"] == [
        {"n": 1, "op": "=", "result": True, "left": "Y",
         "left_field": "WS-A", "right": "Y"},
        {"n": 2, "op": "=", "result": False, "left": "N",
         "left_field": "WS-B", "right": "Y"}]
    # OR: the second part was not evaluated, so it is not reported
    assert d[1]["parts"] == [
        {"n": 1, "op": "=", "result": True, "left": "Y",
         "left_field": "WS-A", "right": "Y"}]


def test_when_until_and_at_end(tmp_path):
    src = [p for p in flow_programs() if p.stem == "03_evaluate_true"][0]
    d = decisions_of(src, tmp_path)
    assert [(e["stmt"], e["outcome"]) for e in d] == [
        ("WHEN", False), ("WHEN", True)]
    assert d[0]["parts"][0]["op"] == ">" and d[0]["parts"][0]["left"] == "7"

    d = decisions_of("FILES", tmp_path / "files")
    until = [e for e in d if e["stmt"] == "UNTIL" and e["at"]["line"] == 36]
    assert [e["outcome"] for e in until] == [False, False, False, True]
    assert [e["parts"][0]["left"] for e in until] == ["1", "2", "3", "4"]
    at_end = [e for e in d if e["stmt"] == "AT END"]
    assert [e["outcome"] for e in at_end] == [False, False, False, True]
    assert all("parts" not in e for e in at_end)


def test_condition_names_and_numeric_operands(tmp_path):
    d = decisions_of("ENDS", tmp_path)
    # IF WS-MODE = 2 OR 4: the abbreviated condition is two comparisons
    two = [e for e in d if e["at"]["line"] == 16][0]
    assert two["parts"] == [
        {"n": 1, "op": "=", "result": False, "left": "0",
         "left_field": "WS-MODE", "right": "2"},
        {"n": 2, "op": "=", "result": False, "left": "0",
         "left_field": "WS-MODE", "right": "4"}]
    d = decisions_of("TYPES", tmp_path / "types")
    # IF T-FLAG-YES: an 88-level name is a comparison with its value
    assert d[0]["parts"] == [
        {"n": 1, "op": "=", "result": False, "left": "N",
         "left_field": "T-FLAG", "right": "Y"}]


def test_decisions_can_be_stops(tmp_path):
    exe = compile_prog(FORK_COBC, own_program("ENDS"), tmp_path,
                       flags=DECISION_FLAGS)
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, env=clean_env(),
                      stdout=subprocess.DEVNULL)
        assert s.cont()["event"]["ev"] == "boundary"     # not by default
        s.kill()
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, env=clean_env(),
                      stdout=subprocess.DEVNULL)
        s.stops(events=["decision"])
        events = s.run()
        assert [e["ev"] for e in events] == \
            ["prog_enter", "decision", "decision", "decision", "prog_exit"]


def test_a_decision_in_a_copybook_has_its_paragraph(tmp_path):
    """The field table says which paragraph holds each decision, also
    when the statement is on a line of a copybook."""
    import json
    (tmp_path / "CHECKS.cpy").write_text(
        "           IF WS-A > 5\n"
        "               DISPLAY 'BIG'\n"
        "           END-IF.\n")
    src = tmp_path / "COPYDEC.cbl"
    src.write_text("""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. COPYDEC.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-A             PIC 9 VALUE 7.
       PROCEDURE DIVISION.
       MAIN-PARA.
           IF WS-A = 0
               DISPLAY 'ZERO'
           END-IF
           PERFORM CHECK-PARA
           STOP RUN.
       CHECK-PARA.
           COPY CHECKS.
""")
    compile_prog(FORK_COBC, src, tmp_path, flags=DECISION_FLAGS,
                 includes=[tmp_path])
    table = json.loads((tmp_path / "COPYDEC.cobul.json").read_text())
    names = {p["id"]: p["name"] for p in table["paragraphs"]}
    got = [(names[d["para"]], d["line"], "source" in d)
           for d in table["decisions"]]
    assert got == [("MAIN-PARA", 8, False), ("CHECK-PARA", 1, True)]


def test_a_paragraph_has_the_data_items_its_copybook_lines_use(tmp_path):
    """reads and writes of a paragraph: a line of a copybook counts for
    the paragraph it is in, whether the copybook holds the paragraph or
    only statements of it, and not for a paragraph of the program that
    happens to have a line with the same number."""
    import json
    (tmp_path / "BODY.cpy").write_text(
        "           MOVE WS-A TO WS-B.\n")
    (tmp_path / "PARAS.cpy").write_text(
        "       COPIED-PARA.\n"
        "           MOVE WS-C TO WS-D.\n"
        "       COPIED-EXIT.\n"
        "           EXIT.\n")
    src = tmp_path / "COPYUSE.cbl"
    src.write_text("""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. COPYUSE.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-A             PIC 9 VALUE 7.
       01  WS-B             PIC 9.
       01  WS-C             PIC 9 VALUE 1.
       01  WS-D             PIC 9.
       01  WS-E             PIC 9.
       PROCEDURE DIVISION.
       MAIN-PARA.
           PERFORM BODY-PARA
           PERFORM COPIED-PARA THRU COPIED-EXIT
           STOP RUN.
       BODY-PARA.
           COPY BODY.
       LAST-PARA.
           MOVE 1 TO WS-E.
           COPY PARAS.
""")
    compile_prog(FORK_COBC, src, tmp_path, flags=DECISION_FLAGS,
                 includes=[tmp_path])
    table = json.loads((tmp_path / "COPYUSE.cobul.json").read_text())
    name = lambda ids: sorted(table["fields"][i]["name"] for i in ids)
    uses = {p["name"]: (name(p["reads"]), name(p["writes"]))
            for p in table["paragraphs"]}
    assert uses["MAIN-PARA"] == ([], [])
    assert uses["BODY-PARA"] == (["WS-A"], ["WS-B"])
    assert uses["LAST-PARA"] == ([], ["WS-E"])
    assert uses["COPIED-PARA"] == (["WS-C"], ["WS-D"])
    assert uses["COPIED-EXIT"] == ([], [])


def test_reporting_a_function_value_does_not_run_the_function_twice(tmp_path):
    """The value of a function in a condition is reported when computing
    it again changes nothing (UPPER-CASE, TRIM, NUMVAL, ...).  RANDOM is
    not such a function: its value is left out, and the numbers the
    program gets are the ones it gets without decisions."""
    import json
    src = tmp_path / "FUNCDEC.cbl"
    src.write_text("""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. FUNCDEC.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  WS-TEXT          PIC X(8) VALUE ' 12.5'.
       01  WS-R             PIC 9V9(6).
       PROCEDURE DIVISION.
       MAIN-PARA.
           COMPUTE WS-R = FUNCTION RANDOM (7)
           IF FUNCTION RANDOM < 2
               DISPLAY 'SMALL'
           END-IF
           COMPUTE WS-R = FUNCTION RANDOM
           DISPLAY WS-R
           IF FUNCTION NUMVAL (WS-TEXT) > 12
               DISPLAY 'MORE'
           END-IF
           IF FUNCTION LENGTH (FUNCTION TRIM (WS-TEXT)) = 4
               DISPLAY 'FOUR'
           END-IF
           STOP RUN.
""")
    plain = compile_prog(FORK_COBC, src, tmp_path / "plain", flags=["-fcobul"])
    dec = compile_prog(FORK_COBC, src, tmp_path / "dec", flags=DECISION_FLAGS)
    a = run([plain], env=clean_env())
    trace = tmp_path / "t.jsonl"
    b = run([dec], env=clean_env({"COBUL_TRACE": str(trace)}))
    assert a.out == b.out and b"MORE" in b.out and b"FOUR" in b.out
    parts = [e["parts"][0] for e in read_trace(trace) if e["ev"] == "decision"]
    assert "left" not in parts[0]                       # RANDOM
    assert parts[1]["left"] == "12.5" and parts[1]["left_from"] == "WS-TEXT"
    assert parts[2]["left"] == "4" and parts[2]["left_from"] == "WS-TEXT"


def test_a_part_of_an_element_of_a_table_is_named(tmp_path):
    """IF CELL (R, C) (2:2) = ...: which element the bytes are of, and
    where in it.  A function of an element does not say which one."""
    src = tmp_path / "CELLS.cbl"
    src.write_text("""\\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. CELLS.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01  GRID.
           05  ROWS-OF OCCURS 3 TIMES.
               10  CELL OCCURS 4 TIMES PIC X(5) VALUE 'ABCDE'.
       01  R                PIC 9 VALUE 2.
       01  C                PIC 9 VALUE 3.
       PROCEDURE DIVISION.
       MAIN-PARA.
           IF CELL (R, C) (2:2) = 'BC'
               DISPLAY 'PART'
           END-IF
           IF CELL (R, C) = 'ABCDE'
               DISPLAY 'WHOLE'
           END-IF
           IF FUNCTION UPPER-CASE (CELL (R, C)) = 'ABCDE'
               DISPLAY 'FUNCTION'
           END-IF
           STOP RUN.
""")
    exe = compile_prog(FORK_COBC, src, tmp_path / "dec", flags=DECISION_FLAGS)
    trace = tmp_path / "t.jsonl"
    r = run([exe], env=clean_env({"COBUL_TRACE": str(trace)}))
    assert r.out.split() == [b"PART", b"WHOLE", b"FUNCTION"]
    part, whole, func = (e["parts"][0] for e in read_trace(trace)
                         if e["ev"] == "decision")
    assert (part["left_from"], part["left_at"]) == ("CELL(2,3)", [1, 2])
    assert whole["left_field"] == "CELL(2,3)" and "left_from" not in whole
    assert "left_from" not in func and "left_field" not in func
