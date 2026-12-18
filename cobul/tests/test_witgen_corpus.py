"""The witnesses witgen.py found for CardDemo's COACTUPC, as tapes.

corpus/witnesses/COACTUPC_witgen holds the 138 tapes that keep all the
coverage of one search that started from nothing (report.txt there), and
for each the decision outcomes its run took.  Each tape is a whole run:
the communication area and EIB values the program is entered with, and
the result of every CALL it makes (CICS commands and the date routine
CSUTLDTC).  Played back with no controller, every run takes the outcomes
recorded, and together they take 736 of the program's 774: all that any
input reaches (solve.py works out that the other 38 cannot be, and here it
has to do so again).

It also holds the 21 outcomes the search reached only inside a paragraph,
with values set at the paragraph's start: not coverage, but each can be
tried again from what is recorded.
"""
import gzip
import importlib.util
import json
import sys
import tarfile

import pytest

from common import (BASE_FLAGS, CARDDEMO_DIR, CORPUS, FORK_COBC, REPO,
                    carddemo_includes, clean_env, read_trace, run,
                    nesting_flags)

CICS = REPO / "cobul" / "cics"
sys.path.insert(0, str(CICS))

sys.path.insert(0, str(REPO / "cobul"))

from cicspp import preprocess        # noqa: E402
import solve                         # noqa: E402
import witgen                        # noqa: E402

HERE = CORPUS / "witnesses" / "COACTUPC_witgen"
EXPECTED = json.loads(gzip.decompress((HERE / "expected.json.gz").read_bytes()))
PARAGRAPH_ONLY = 21


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    d = tmp_path_factory.mktemp("coactupc")
    src = CARDDEMO_DIR / "cbl" / "COACTUPC.cbl"
    text, _ = preprocess(src.read_text(encoding="latin-1"))
    (d / "COACTUPC.cbl").write_text(text, encoding="latin-1")
    cmd = [FORK_COBC, "-m", "-fcobul", "-fcobul-decisions", "-fcobul-code",
           *BASE_FLAGS, *nesting_flags(FORK_COBC), "-I", CICS / "copy"]
    for inc in carddemo_includes():
        cmd += ["-I", inc]
    r = run(cmd + ["-o", d / "COACTUPC", d / "COACTUPC.cbl"], cwd=d)
    assert r.rc == 0, r.err.decode()[-2000:]
    r = run([FORK_COBC, "-x", "-fcobul", *BASE_FLAGS, "-I", CICS / "copy",
             "-o", d / "CICSRUN", CICS / "CICSRUN.cbl"], cwd=d)
    assert r.rc == 0, r.err.decode()
    with tarfile.open(HERE / "tapes.tar.gz") as tar:
        tar.extractall(d, filter="data")
    return d


def test_the_tapes_replay_with_the_outcomes_recorded(built):
    d = built
    table = json.loads((d / "COACTUPC.cobul.json").read_text())
    assert 2 * len(table["decisions"]) == EXPECTED["outcomes_possible"] == 774
    covered, paragraphs, calls = set(), set(), set()
    trace = d / "replay.trace"
    for w in EXPECTED["witnesses"]:
        r = run([d / "CICSRUN", "COACTUPC"], cwd=d,
                env=clean_env({"COB_LIBRARY_PATH": str(d),
                               "COBUL_TAPE": str(d / "tapes" / w["tape"]),
                               "COBUL_TAPE_CALLS": "!COACTUPC",
                               "COBUL_TRACE": str(trace)}))
        assert (r.rc, r.err) == (0, b""), w["tape"]
        events = read_trace(trace)
        last = events[-1]
        assert (last["how"], last["tape_left"], last["edited"]) == \
            ("stop_run", 0, False), w["tape"]
        own = [e for e in events if e["prog"] == "COACTUPC"]
        got = {(e["id"], e["outcome"]) for e in own if e["ev"] == "decision"}
        assert got == {tuple(x) for x in w["outcomes"]}, w["tape"]
        covered |= got
        paragraphs |= {e["to"]["para"] for e in own
                       if e["ev"] == "prog_enter"
                       or (e["ev"] == "boundary" and e["kind"] != "return")}
        for e in own:
            if e["ev"] == "external":
                assert e["supplied"] is True and e["tape"] >= 1
                calls.add(e["name"])
    assert len(EXPECTED["witnesses"]) == 138
    assert len(covered) == EXPECTED["outcomes_covered"] == 736
    assert len(paragraphs) == EXPECTED["paragraphs_reached"] == 95
    assert calls == {"CICS", "CSUTLDTC"}
    # what no tape reaches of the 101 paragraphs: two that nothing
    # performs, and exits that come after the program has returned
    names = {p["name"] for p in table["paragraphs"]}
    assert names - paragraphs == {
        "1230-EDIT-ALPHANUM-REQD", "1230-EDIT-ALPHANUM-REQD-EXIT",
        "1240-EDIT-ALPHANUM-OPT", "1240-EDIT-ALPHANUM-OPT-EXIT",
        "0000-MAIN-EXIT", "ABEND-ROUTINE-EXIT"}


def test_the_paragraph_only_findings_can_be_tried_again(built):
    """Outcomes that fuzzing reached inside a paragraph, with values set
    at its start, and that no tape reaches.  Each record names the run
    it was tried in, the arrival and the values: tried again, the
    paragraph takes the outcome; no tape of the corpus does."""
    d = built
    only = EXPECTED["paragraph_only"]
    assert len(only) == EXPECTED["outcomes_paragraph_only"] == PARAGRAPH_ONLY
    whole = {tuple(x) for w in EXPECTED["witnesses"] for x in w["outcomes"]}
    g = witgen.Gen([str(d / "CICSRUN"), "COACTUPC"], str(d),
                   clean_env({"COB_LIBRARY_PATH": str(d)}), "COACTUPC",
                   d / "again", buffer="CICS-COMMAREA", buflen="EIBCALEN",
                   entry_scalars=["EIBCALEN", "EIBAID"])
    g.open()
    try:
        for o in only:
            want = (o["decision"], o["outcome"])
            assert want not in whole
            t = g.try_in_paragraph(witgen.Witness(o["entry"], o["calls"]),
                                   o["paragraph"], o["arrival"], o["set"],
                                   o["results"], o.get("answers", "blank"))
            assert t is not None, want
            assert want in t.outcomes("COACTUPC"), want
    finally:
        g.close()


@pytest.mark.skipif(importlib.util.find_spec("z3") is None
                    and not (REPO / "_inst" / "python" / "z3").exists(),
                    reason="needs z3-solver")
def test_the_model_retraces_the_tapes_and_rules_out_the_rest(built):
    """solve.py's model of the program, on the runs above: it takes the
    outcomes the real program took, tape by tape.  And for each outcome
    that no tape takes it has to find that no input reaches it: were one
    of them possible after all, an answer would be found, not this."""
    d = built
    whole = {tuple(x) for w in EXPECTED["witnesses"] for x in w["outcomes"]}
    g = witgen.Gen([str(d / "CICSRUN"), "COACTUPC"], str(d),
                   clean_env({"COB_LIBRARY_PATH": str(d)}), "COACTUPC",
                   d / "model", buffer="CICS-COMMAREA", buflen="EIBCALEN",
                   entry_scalars=["EIBCALEN", "EIBAID"],
                   solvers=witgen.default_solvers(8))   # 4, memory allowing
    g.open()
    try:
        s = g.solving
        for w in EXPECTED["witnesses"]:
            lines = [json.loads(x) for x in
                     (d / "tapes" / w["tape"]).read_text().splitlines()]
            first = lines.pop(0)["fields"] if "op" in lines[0] else {}
            entry = {("buffer" if n == "CICS-COMMAREA" else s.entry[n]): v
                     for n, v in first.items()}
            got = solve.deep(lambda: solve.retrace(
                s.program, s.start, entry,
                [x.get("fields", {}) for x in lines], buffer=s.buffer))
            assert set(got) == {tuple(x) for x in w["outcomes"]}, w["tape"]
        rest = [x for x in s.order if x not in whole]
        assert len(rest) == 774 - 736
        said = {x: s.pool.submit(solve.work_solve, x, 300) for x in rest}
        assert {x: f.result()[1] for x, f in said.items()} == \
            {x: "impossible" for x in rest}
    finally:
        g.close()
