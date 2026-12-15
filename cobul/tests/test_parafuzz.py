"""The paragraph fuzzer (cobul/parafuzz.py) and what it stands on: the
per-paragraph lists of fields used, named decision operands, collected
events, and named CALL arguments."""
import json
import subprocess

import pytest

from cobulctl import Controller
from common import (FORK_COBC, carddemo_env, carddemo_includes,
                    carddemo_programs, carddemo_setup, clean_env,
                    compile_prog, own_program)
from parafuzz import Table, fuzz_paragraph

FLAGS = ["-fcobul", "-fcobul-decisions"]


@pytest.fixture(scope="module")
def fuzz(tmp_path_factory):
    d = tmp_path_factory.mktemp("fuzz")
    return compile_prog(FORK_COBC, own_program("FUZZ"), d, flags=FLAGS), d


def run_fuzz(fuzz, para, **kw):
    exe, d = fuzz
    kw.setdefault("budget", 150)
    return fuzz_paragraph([exe], para, cwd=d, env=clean_env(), **kw)


def results(summary):
    return {r["changed"].get("WS-RESULT", "").strip()
            for r in summary["records"]}


# ------------------------------------------------- what the compiler lists

def test_paragraphs_list_the_fields_they_use(fuzz):
    exe, d = fuzz
    t = Table(d / "FUZZ.cobul.json")
    name = {f["id"]: f["name"] for f in t.fields}

    def uses(para, key):
        return {name[i] for i in t.para_by_name[para][key]}

    assert uses("CLASSIFY-PARA", "reads") == {
        "WS-LIMIT", "WS-RATE", "WS-TOTAL", "WS-MODE", "WS-CODE"}
    assert uses("CLASSIFY-PARA", "writes") == {"WS-TOTAL", "WS-RESULT"}
    assert uses("DEFAULT-PARA", "reads") == set()
    assert uses("DEFAULT-PARA", "writes") == {"WS-RESULT"}
    assert "WS-UNUSED" not in {name[i] for p in t.paragraphs
                               for i in p["reads"] + p["writes"]}
    # the fuzzer's symbols: elementary items, read ones first
    assert [f["name"] for f in t.symbols(["READ-PARA"])] == [
        "WS-STATUS", "IN-KIND", "IN-AMOUNT", "WS-RESULT"]
    assert t.name_of(t.field("WS-CODE")) == "WS-CODE(1)"
    # each decision says which paragraph it is in
    assert [d["stmt"] for d in t.own_decisions("READ-PARA")] == \
        ["AT END", "IF", "IF"]
    assert t.field("IN-KIND")["file"] == "IN-FILE"


def test_collected_events_and_named_operands(fuzz):
    exe, d = fuzz
    with Controller() as ctl:
        s = ctl.start([exe], cwd=d, env=clean_env(),
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        s.cmd("stops", events=["external_pending"],
              collect=["decision", "boundary"])
        stop = s.finish()           # MAIN-PARA: up to the first pending stop
        assert stop["event"]["ev"] == "external_pending"
        got = stop["collected"]
        assert [e["ev"] for e in got].count("decision") == 3
        third = [e for e in got if e["ev"] == "decision"][2]
        # a table element is named with its subscript
        assert third["parts"] == [
            {"n": 1, "op": "=", "result": False, "left": "AA",
             "left_field": "WS-CODE(2)", "right": "ZZ"}]
        # collected events are delivered once
        stop = s.supply(status="10")
        assert stop["event"]["ev"] == "external_pending"
        assert "CLASSIFY-PARA" not in json.dumps(stop.get("collected", []))
        # a pending CALL names the variables behind its arguments
        assert stop["event"]["name"] == "FUZZSUB"
        assert stop["event"]["arg_fields"] == ["WS-RC"]
        s.kill()


# ------------------------------------------------------------- the fuzzer

def test_fuzz_variables_and_table_element(fuzz):
    r = run_fuzz(fuzz, "CLASSIFY-PARA")
    assert r["reached"] and r["own_decisions"] == 3
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (6, 6)
    assert r["not_covered"] == []
    assert results(r) == {"DEFAULT", "STRICT-HIGH", "BIG-TOTAL", "CODE-ZZ"}
    first = r["records"][0]
    assert first["origin"] == "real" and first["set"] == {}
    assert first["end"] == {"kind": "return", "next": "MAIN-PARA", "line": 33}
    assert first["paragraphs"] == ["DEFAULT-PARA"]
    # only what the paragraph uses is touched
    touched = {name for rec in r["records"] for name in rec["set"]}
    assert touched <= {"WS-LIMIT", "WS-RATE", "WS-TOTAL", "WS-MODE",
                       "WS-CODE(1)", "WS-CODE(2)", "WS-RESULT"}
    # the values come from what the decisions compared
    strict = [rec for rec in r["records"]
              if rec["changed"].get("WS-RESULT", "").strip() == "STRICT-HIGH"]
    assert strict[0]["set"] == {"WS-LIMIT": "1001", "WS-MODE": "S"}
    assert strict[0]["decisions"][0]["outcome"] is True


def test_fuzz_file_results(fuzz):
    r = run_fuzz(fuzz, "READ-PARA")
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (6, 6)
    assert {"RECORD", "NO-RECORD", "NO-FILE", "BIG-X"} <= results(r)
    statuses = {rec["supplied"][0]["result"]["status"] for rec in r["records"]}
    assert {"00", "10", "35"} <= statuses
    big = [rec for rec in r["records"]
           if rec["changed"].get("WS-RESULT", "").strip() == "BIG-X"][0]
    # the record a READ delivers is fuzzed through its fields
    assert big["set"] == {"IN-KIND": "X", "IN-AMOUNT": "101"}
    assert big["supplied"][0]["file"] == "IN-FILE"
    assert not (fuzz[1] / "fuzz.in").exists()


def test_fuzz_call_results(fuzz):
    r = run_fuzz(fuzz, "CALL-PARA")
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (2, 2)
    assert results(r) == {"NO-SUB", "SUB-OK", "SUB-SAID-8"}
    real = r["records"][0]
    # trial zero really calls: the program does not exist
    assert real["supplied"][0]["result"] == "real"
    assert real["changed"]["WS-RESULT"].strip() == "NO-SUB"
    assert real["supplied"][0]["arg_fields"] == ["WS-RC"]


# ------------------------------------------- values the paragraph copies

@pytest.fixture(scope="module")
def fuzz2(tmp_path_factory):
    d = tmp_path_factory.mktemp("fuzz2")
    return compile_prog(FORK_COBC, own_program("FUZZ2"), d, flags=FLAGS), d


def sets_for(summary, result):
    return [rec["set"] for rec in summary["records"]
            if rec["changed"].get("WS-RESULT", "").strip() == result]


def test_fuzz_a_value_compared_after_it_was_copied(fuzz2):
    """COPY-PARA moves IN-SSN to a work item and tests that: setting the
    work item does nothing.  The fuzzer finds that the compared value is
    a copy of IN-SSN and sets IN-SSN to what the test compares with."""
    r = run_fuzz(fuzz2, "COPY-PARA")
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (4, 4)
    assert results(r) == {"NOT-NUMBER", "GOOD", "BAD"}
    bad = [rec for rec in r["records"]
           if rec["changed"].get("WS-RESULT", "").strip() == "BAD"][0]
    assert set(bad["set"]) == {"IN-SSN"}
    assert bad["set"]["IN-SSN"] in ("000", "666", "900", "999")
    assert bad["derived"].endswith("through IN-SSN")


def test_fuzz_a_value_put_together_from_two_items(fuzz2):
    """JOIN-PARA strings a state and two digits of a zip code into one
    item and tests that for a list of values: both inputs have to fit."""
    r = run_fuzz(fuzz2, "JOIN-PARA")
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (2, 2)
    combo = sets_for(r, "COMBO")[0]
    assert combo["IN-STATE"] + combo["IN-ZIP"][:2] in (
        "AK99", "AL35", "AL36", "AZ85")
    assert combo["IN-ZIP"][2:] == "000"         # the rest is left as it was


def test_fuzz_a_condition_of_many_parts(fuzz2):
    """SAME-PARA: twelve comparisons joined by AND, all false at first.
    Each trial that passes one more part is built on at once."""
    r = run_fuzz(fuzz2, "SAME-PARA", budget=60)
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (2, 2)
    same = sets_for(r, "SAME")[0]
    assert len(same) == 12


def test_fuzz_a_function_of_an_item(fuzz2):
    """NAME-PARA compares FUNCTION UPPER-CASE (FUNCTION TRIM (IN-NAME)):
    the decision shows the function's value and the item it is of."""
    r = run_fuzz(fuzz2, "NAME-PARA", budget=40)
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (2, 2)
    part = r["records"][0]["decisions"][0]["parts"][0]
    assert part["left"] == "" and part["left_from"] == "IN-NAME"
    assert "left_field" not in part
    assert sets_for(r, "ADA")[0] == {"IN-NAME": "ADA"}


def test_fuzz_an_item_tested_piece_by_piece(tmp_path):
    """IN-AMT is right when four different places of it are.  The
    decision says which places it looked at, and only those are
    changed: each piece that is right stays."""
    exe = compile_prog(FORK_COBC, own_program("FUZZ3"), tmp_path, flags=FLAGS)
    r = run_fuzz((exe, tmp_path), "AMOUNT-PARA", budget=60)
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (8, 8)
    ok = sets_for(r, "AMOUNT-OK")[0]["IN-AMT"]
    assert ok[0] in "+-" and ok[1:3].isdigit() and ok[3] == "." \
        and ok[4:].isdigit()
    part = r["records"][0]["decisions"][0]["parts"][0]
    assert (part["left_from"], part["left_at"]) == ("IN-AMT", [0, 1])
    assert "left_field" not in part


def test_fuzz_a_text_compared_for_order(tmp_path):
    """Past '12' is '13': the neighbours of the text compared with are
    tried too, here through the item the compared one is a copy of."""
    exe = compile_prog(FORK_COBC, own_program("FUZZ3"), tmp_path, flags=FLAGS)
    r = run_fuzz((exe, tmp_path), "MONTH-PARA", budget=25)
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (2, 2)
    assert sets_for(r, "TOO-LATE")[0] == {"IN-MONTH": "13"}


def test_fuzz_is_repeatable(fuzz):
    a = run_fuzz(fuzz, "CLASSIFY-PARA", budget=60, seed=7)
    b = run_fuzz(fuzz, "CLASSIFY-PARA", budget=60, seed=7)
    assert a["records"] == b["records"] and a["trials"] == b["trials"]


def test_fuzz_with_threads(fuzz, fuzz2):
    """Several trials at a time, each a copy of its own: the same
    outcomes are found, and two such runs give the same records."""
    one = run_fuzz(fuzz, "CLASSIFY-PARA")
    four = run_fuzz(fuzz, "CLASSIFY-PARA", threads=4)
    assert four["outcomes_covered"] == one["outcomes_covered"] == 6
    assert results(four) == results(one)
    assert four["trials"] == one["trials"]
    again = run_fuzz(fuzz, "CLASSIFY-PARA", threads=4)
    assert again["records"] == four["records"]
    r = run_fuzz(fuzz2, "SAME-PARA", threads=4)
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (2, 2)
    r = run_fuzz(fuzz, "READ-PARA", threads=3)
    assert (r["outcomes_covered"], r["outcomes_possible"]) == (6, 6)


def test_paragraph_not_reached(fuzz):
    exe, d = fuzz
    with pytest.raises(SystemExit, match="no paragraph"):
        fuzz_paragraph([exe], "NO-SUCH-PARA", cwd=d, env=clean_env())


def test_records_written_as_json_lines(fuzz, tmp_path):
    out = tmp_path / "found.jsonl"
    with open(out, "w") as f:
        r = run_fuzz(fuzz, "DEFAULT-PARA", out=f)
    lines = [json.loads(line) for line in out.read_text().splitlines()]
    assert lines == r["records"] and len(lines) == 1
    assert set(lines[0]) == {
        "program", "paragraph", "arrival", "origin", "ok", "derived", "set",
        "supplied", "decisions", "paragraphs", "changed", "end",
        "new_outcomes"}


def test_fuzz_carddemo_paragraph(tmp_path):
    """A CardDemo paragraph that reads the account file: the fuzzer finds
    the end-of-file and the error branch by supplying file statuses."""
    cb = carddemo_setup("CBACT01C", tmp_path / "setup")
    src = [p for p in carddemo_programs() if p.stem == "CBACT01C"][0]
    exe = compile_prog(FORK_COBC, src, tmp_path / "dec", flags=FLAGS,
                       includes=carddemo_includes())
    r = fuzz_paragraph([exe], "1000-ACCTFILE-GET-NEXT", cwd=tmp_path,
                       env=carddemo_env(cb, tmp_path / "run"), budget=120,
                       supply_calls=True)
    assert r["reached"] and r["own_decisions"] >= 3
    assert r["outcomes_covered"] >= r["outcomes_possible"] - 1
    supplied = {x["result"]["status"] for rec in r["records"]
                for x in rec["supplied"] if x["op"] == "file"}
    assert {"00", "10"} <= supplied
    ends = {(rec["end"]["kind"], rec["end"].get("how"))
            for rec in r["records"]}
    assert ("return", None) in ends
    # nothing was written by the copies: the run's files are untouched
    assert list((tmp_path / "run").iterdir()) == [] or all(
        p.stat().st_size == 0 for p in (tmp_path / "run").iterdir())
