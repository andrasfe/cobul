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


def test_fuzz_is_repeatable(fuzz):
    a = run_fuzz(fuzz, "CLASSIFY-PARA", budget=60, seed=7)
    b = run_fuzz(fuzz, "CLASSIFY-PARA", budget=60, seed=7)
    assert a["records"] == b["records"] and a["trials"] == b["trials"]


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
