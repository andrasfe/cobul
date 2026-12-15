"""witgen.py: end-to-end witnesses from paragraph-level fuzzing.

programs/WITDEMO.cbl is a CICS program whose branches need an entry value
(EIBAID), a part of the communication area, fields of a received map and
the result of a READ.  Its READ-PARA is reached only when three edits
pass in the same run: three findings made paragraph by paragraph that
have to be put together.
"""
import json
import sys

import pytest

from common import (BASE_FLAGS, FORK_COBC, REPO, clean_env, own_program,
                    read_trace, run)

CICS = REPO / "cobul" / "cics"
sys.path.insert(0, str(CICS))
sys.path.insert(0, str(REPO / "cobul"))

from cicspp import preprocess        # noqa: E402
import witgen                        # noqa: E402


@pytest.fixture(scope="module")
def found(tmp_path_factory):
    d = tmp_path_factory.mktemp("witdemo")
    text, _ = preprocess(own_program("WITDEMO").read_text())
    (d / "WITDEMO.cbl").write_text(text)
    flags = [*BASE_FLAGS, "-I", CICS / "copy"]
    r = run([FORK_COBC, "-m", "-fcobul", "-fcobul-decisions", *flags,
             "-o", d / "WITDEMO", d / "WITDEMO.cbl"], cwd=d)
    assert r.rc == 0, r.err.decode()
    r = run([FORK_COBC, "-x", "-fcobul", *flags, "-o", d / "CICSRUN",
             CICS / "CICSRUN.cbl"], cwd=d)
    assert r.rc == 0, r.err.decode()
    out = d / "out"
    rc = witgen.main(["--program", "WITDEMO", "--cics", "--bufsize", "9",
                      "--out", str(out), "--seconds", "120", "--",
                      str(d / "CICSRUN"), "WITDEMO"])
    assert rc == 0
    return d, out, json.loads((out / "report.txt.json").read_text())


def test_every_outcome_is_reached_from_nothing(found):
    _, _, summary = found
    assert summary["paragraphs_reached"] == summary["paragraphs"] == 5
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 26
    assert summary["not_reached"] == []
    # every witness was run for real from its tape, and no run differed
    # from the copy it was found in
    assert summary["stats"]["real_mismatch"] == 0
    assert summary["stats"]["real_runs"] >= summary["witnesses"]
    assert len(summary["witnesses_needed"]) < summary["witnesses"]


def test_the_tapes_are_whole_runs(found):
    """Each witness is a tape: entry values and the results of the
    program's calls.  Played with no controller, the tapes of the chosen
    witnesses give all the coverage, and one of them gets through the
    three edits to the READ."""
    d, out, summary = found
    witnesses = {w["id"]: w for w in map(
        json.loads, (out / "witnesses.jsonl").read_text().splitlines())}
    covered, outputs = set(), []
    for wid in summary["witnesses_needed"]:
        tape = out / witnesses[wid]["tape"]
        trace = out / "check.trace"
        r = run([d / "CICSRUN", "WITDEMO"], cwd=d,
                env=clean_env({"COB_LIBRARY_PATH": str(d),
                               "COBUL_TAPE": str(tape),
                               "COBUL_TAPE_CALLS": "!WITDEMO",
                               "COBUL_TRACE": str(trace)}))
        assert (r.rc, r.err) == (0, b"")
        events = read_trace(trace)
        assert events[-1]["how"] == "stop_run"
        assert events[-1]["tape_left"] == 0
        assert events[-1]["edited"] is False
        got = {(e["id"], e["outcome"]) for e in events
               if e["ev"] == "decision" and e["prog"] == "WITDEMO"}
        assert got == {tuple(x) for x in witnesses[wid]["outcomes"]}
        covered |= got
        outputs.append(r.out)
    assert len(covered) == 26
    assert any(b"ACTIVE" in o for o in outputs)
    assert any(b"SAME NAME" in o for o in outputs)
    assert any(b"WRONG CENTURY" in o for o in outputs)


def test_a_witness_names_its_inputs(found):
    _, out, _ = found
    witnesses = [json.loads(line) for line in
                 (out / "witnesses.jsonl").read_text().splitlines()]
    assert witnesses[0]["entry"] == {} and witnesses[0]["origin"] == "nothing set"
    reads = [w for w in witnesses if "READ-PARA" in w["paragraphs"]]
    assert reads
    w = reads[0]
    # the communication area, its length, and the map the terminal sent
    assert set(w["entry"]) >= {"EIBCALEN", "CICS-COMMAREA"}
    assert [r["_name"] for r in w["results"]] == ["CICS"] * 3
    received = w["results"][0]["fields"]
    assert len(received) == 3           # MAP-ID, MAP-COUNT and MAP-YEAR
