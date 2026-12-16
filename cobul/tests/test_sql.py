"""EXEC SQL: cicspp.py turns each statement into a CALL of SQL, and the
tape says what it gave (cics/execsql.py).

programs/SQLDEMO.cbl has what programs do with SQL and CardDemo's do not:
WHENEVER, indicator variables, SQL in a copybook of the procedure division,
no CICS.  CardDemo's three CICS programs with SQL are in corpus/carddemo/db2.
"""
import importlib.util
import gzip
import json
import sys
import tarfile

import pytest

from common import (CARDDEMO_DIR, CORPUS, FORK_COBC, REPO, carddemo_includes,
                    clean_env, own_program, read_trace, run)

sys.path.insert(0, str(REPO / "cobul" / "cics"))
sys.path.insert(0, str(REPO / "cobul"))

from cicspp import preprocess        # noqa: E402
from execsql import Statement        # noqa: E402
import witgen                        # noqa: E402

DB2 = CARDDEMO_DIR / "db2"
MEMBERS = own_program("SQLDEMO").parent / "sql"
z3 = pytest.mark.skipif(
    importlib.util.find_spec("z3") is None
    and not (REPO / "_inst" / "python" / "z3").exists(),
    reason="needs z3-solver")


@pytest.mark.parametrize("sql, what, returned, given", [
    ("SELECT A, B INTO :DCL.A:IA, :B INDICATOR :IB FROM T.X WHERE C = :C "
     "AND D = 'not :this'", "SELECT T.X", "A OF DCL IA B IB", "C"),
    ("FETCH NEXT FROM C1 INTO :A,:B", "FETCH C1", "A B", ""),
    ("INSERT INTO S.T (A, B) VALUES (:A, :B:IB)", "INSERT S.T", "", "A B IB"),
    ("UPDATE T SET A = :X WHERE CURRENT OF C", "UPDATE T", "", "X"),
    ("DELETE FROM T WHERE A = :X", "DELETE T", "", "X"),
    ("SET :A = CURRENT TIMESTAMP, :B = :C", "SET", "A B", "C"),
    ("CALL P(:A, :B)", "CALL P", "A B", ""),
    ("EXECUTE S1 USING :A", "EXECUTE S1", "", "A"),
    ("OPEN C1", "OPEN C1", "", ""),
    ("COMMIT WORK", "COMMIT", "", ""),
])
def test_what_a_statement_becomes(sql, what, returned, given):
    words = " ".join(Statement(sql).words("SQLCA", {}))
    assert words.startswith("MOVE 0 TO SQLCODE CALL")
    text = words.split("'")
    assert text[1] == "SQL" and text[3].startswith(what + " SQLCA()")
    after = words.split("BY REFERENCE SQLCA")[1].removesuffix("END-CALL")
    ref, _, content = after.partition("BY CONTENT")
    assert ref.split() == returned.split()
    assert content.split() == given.split()


def program(*sql, data="", division=True):
    """A program around some statements"""
    lines = ["       IDENTIFICATION DIVISION.", "       PROGRAM-ID. P.",
             "       DATA DIVISION.", "       WORKING-STORAGE SECTION.",
             "       01  A PIC X.", *data.splitlines(),
             "       PROCEDURE DIVISION."]
    for s in sql:
        lines += ["           EXEC SQL", f"               {s}",
                  "           END-EXEC."]
    return "\n".join(lines) + "\n"


def compiles(text, d):
    (d / "P.cbl").write_text(text)
    r = run([FORK_COBC, "-std=ibm", "-x", "-o", "P", "-I",
             REPO / "cobul" / "cics" / "copy", "P.cbl"], cwd=d, env=clean_env())
    assert r.rc == 0, r.err.decode()


def test_a_program_gets_the_communication_area_it_lacks(tmp_path):
    """As Db2's precompiler does; but not when it has an SQLCODE."""
    text, _ = preprocess(program("COMMIT"))
    assert "WORKING-STORAGE SECTION. COPY SQLCA." in text
    compiles(text, tmp_path)
    text, _ = preprocess(program(
        "COMMIT", data="       01  SQLCODE PIC S9(9) COMP."))
    assert "COPY SQLCA" not in text and "'COMMIT SQLCODE() .'" in text
    compiles(text, tmp_path)


def test_whenever_holds_until_the_next(tmp_path):
    text, _ = preprocess(program(
        "OPEN C", "WHENEVER NOT FOUND GOTO DONE", "FETCH C INTO :A",
        "WHENEVER NOT FOUND CONTINUE", "CLOSE C"))
    calls = " ".join(text.split()).split("CALL 'SQL'")
    assert ["GO TO DONE" in c for c in calls] == [False, False, True, False]
    compiles(text + "       DONE.\n           STOP RUN.\n", tmp_path)


def test_line_numbers_are_kept():
    source = own_program("SQLDEMO").read_text()
    text, pp = preprocess(source)
    assert pp.moved == 0
    assert len(text.splitlines()) == len(source.splitlines())
    assert text.splitlines()[61].split()[1:] == ["LIST-STAFF-DONE."]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("sqldemo")
    rc = witgen.main(["--source", str(own_program("SQLDEMO")), "-I",
                      str(MEMBERS), "--entry", "IN-DEPT", "--entry",
                      "IN-ACTION", "--out", str(out), "--seconds", "60",
                      "--threads", "2"])
    assert rc == 0
    return out, json.loads((out / "report.txt.json").read_text())


@z3
def test_every_branch_of_a_program_with_sql(demo):
    out, rep = demo
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 36
    assert rep["model_strays"] == rep["stats"]["real_mismatch"] == 0
    assert rep["stats"]["solver_wrong"] == 0
    wits = [json.loads(x) for x in (out / "witnesses.jsonl").open()]
    # SQLERRD(3) is in a table, the fourth row is a name with its length
    assert any("ROLLBACK" in c["call"] for w in wits
               for c in w["inputs"]["calls"])
    fourth = [w for w in wits for c in w["inputs"]["calls"]
              if c.get("fields", {}).get("DCLSTAFF.STAFF-NAME.STAFF-NAME-TEXT",
                                         "").strip() == "ALICE"]
    assert fourth


def test_a_tape_written_by_hand(demo):
    """Two rows, the second with no pay, and the end of the cursor."""
    out, rep = demo
    row = {"STAFF-ID": "0001", "STAFF-NAME-LEN": "3", "STAFF-NAME-TEXT": "ANN"}
    tape = out / "hand.jsonl"
    tape.write_text("".join(json.dumps(x) + "\n" for x in [
        {"op": "entry", "fields": {"IN-DEPT": "HR", "IN-ACTION": "L"}},
        {"name": "SQL"},                                            # OPEN
        {"name": "SQL", "fields": {**row, "PAY": "1500", "WS-PAY-IND": "0"}},
        {"name": "SQL", "fields": {**row, "PAY": "77", "WS-PAY-IND": "-1"}},
        {"name": "SQL", "fields": {"SQLCODE": "100"}},
        {"name": "SQL"}]))                                          # CLOSE
    trace = out / "hand.trace"
    r = run(rep["replay"]["command"], cwd=rep["replay"]["cwd"], env=clean_env({
        "COBUL_TAPE": str(tape), "COBUL_TAPE_CALLS": "!SQLDEMO",
        "COBUL_TRACE": str(trace)}))
    assert (r.rc, r.err) == (0, b"")
    events = read_trace(trace)
    last = [e for e in events if e["ev"] == "decision"][-1]
    assert last["outcome"] is True          # IF WS-COUNT = 2 AND WS-TOTAL > 1000
    assert [p["left"] for p in last["parts"]] == ["2", "1500"]
    calls = [e["args"][0] for e in events if e["ev"] == "external"]
    assert [str(c).split("'")[-1].split()[0] if isinstance(c, str) else
            c["before"].split()[0] for c in calls] == \
        ["OPEN", "FETCH", "FETCH", "FETCH", "CLOSE"]


# ------------------------------------------------------------- CardDemo

def carddemo(name, out, *more):
    inc = [DB2 / "cpy", DB2 / "cpy-bms", DB2 / "dcl", *carddemo_includes()]
    rc = witgen.main(["--source", str(DB2 / "cbl" / f"{name}.cbl"),
                      *(x for d in inc for x in ("-I", str(d))),
                      "--out", str(out), *more])
    assert rc == 0
    return json.loads((out / "report.txt.json").read_text())


@z3
@pytest.mark.parametrize("name, covered, impossible",
                         [("COPAUS2C", 6, 0), ("COTRTUPC", 257, 25)])
def test_carddemo_programs_with_sql(tmp_path, name, covered, impossible):
    rep = carddemo(name, tmp_path, "--seconds", "300")
    assert (rep["outcomes_covered"], rep["outcomes_impossible"]) == \
        (covered, impossible)
    assert covered + impossible == rep["outcomes_possible"]
    assert rep["stats"]["real_mismatch"] == rep["model_strays"] == 0


def test_the_tapes_of_the_list_program(tmp_path):
    """COTRTLIC reads pages of rows with two cursors.  The tapes found for
    it (317 of 328 outcomes, 11 that no input reaches) play back."""
    here = CORPUS / "witnesses" / "COTRTLIC_witgen"
    want = json.loads(gzip.decompress((here / "expected.json.gz").read_bytes()))
    inc = [DB2 / "cpy", DB2 / "cpy-bms", DB2 / "dcl", *carddemo_includes()]
    cmd, _, _ = witgen.build(DB2 / "cbl" / "COTRTLIC.cbl", inc, tmp_path)
    with tarfile.open(here / "tapes.tar.gz") as tar:
        tar.extractall(tmp_path, filter="data")
    covered, trace = set(), tmp_path / "t.trace"
    for w in want["witnesses"]:
        r = run(cmd, cwd=tmp_path, env=clean_env({
            "COB_LIBRARY_PATH": str(tmp_path),
            "COBUL_TAPE": str(tmp_path / "tapes" / w["tape"]),
            "COBUL_TAPE_CALLS": "!COTRTLIC", "COBUL_TRACE": str(trace)}))
        assert (r.rc, r.err) == (0, b""), w["tape"]
        got = {(e["id"], e["outcome"]) for e in read_trace(trace)
               if e["ev"] == "decision" and e["prog"] == "COTRTLIC"}
        assert got == {tuple(x) for x in w["outcomes"]}, w["tape"]
        covered |= got
    assert len(covered) == want["outcomes_covered"] == 317
    assert want["outcomes_possible"] == 328
