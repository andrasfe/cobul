"""witgen.py: end-to-end witnesses from paragraph-level fuzzing.

programs/WITDEMO.cbl is a CICS program whose branches need an entry value
(EIBAID), a part of the communication area, fields of a received map and
the result of a READ.  Its READ-PARA is reached only when three edits
pass in the same run: three findings made paragraph by paragraph that
have to be put together.  READ-PARA also tests a copy it makes of a field
of the record it reads, and an item that nothing ever sets: that branch
can be taken inside the paragraph, with the item set, and by no whole run.
"""
import importlib.util
import json
import sys

import pytest

from common import (BASE_FLAGS, CARDDEMO_DIR, FORK_COBC, REPO,
                    carddemo_includes, clean_env, own_program,
                    read_trace, run)

CICS = REPO / "cobul" / "cics"
sys.path.insert(0, str(CICS))
sys.path.insert(0, str(REPO / "cobul"))

from cicspp import preprocess        # noqa: E402
import solve                         # noqa: E402
import witgen                        # noqa: E402


@pytest.fixture(scope="module", params=[1, 4], ids=["1 thread", "4 threads"])
def found(tmp_path_factory, request):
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
                      "--out", str(out), "--seconds", "120",
                      "--threads", str(request.param), "--",
                      str(d / "CICSRUN"), "WITDEMO"])
    assert rc == 0
    return d, out, json.loads((out / "report.txt.json").read_text())


def test_every_outcome_is_reached_from_nothing(found):
    _, _, summary = found
    assert summary["paragraphs_reached"] == summary["paragraphs"] == 5
    # all but one: IF WS-MODE = 'T', and nothing sets WS-MODE
    assert summary["outcomes_possible"] == 30
    assert summary["outcomes_covered"] == 29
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
    assert len(covered) == 29
    assert any(b"ACTIVE" in o for o in outputs)
    # the record's plan is tested through a copy the paragraph makes
    assert any(b"SPECIAL PLAN" in o for o in outputs)
    assert not any(b"TEST MODE" in o for o in outputs)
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


def test_an_outcome_only_a_paragraph_reaches_is_reported_apart(found):
    """What the fuzzing of a paragraph reached with values set at its
    start, and no whole run reaches, is not coverage: it is listed
    apart, with the values and the witness whose run it was tried in."""
    _, out, summary = found
    assert summary["outcomes_paragraph_only"] == 1
    only = [json.loads(line) for line in
            (out / "paragraph_only.jsonl").read_text().splitlines()]
    assert len(only) == 1
    o = only[0]
    assert (o["stmt"], o["outcome"], o["line"]) == ("IF", True, 117)
    # found by fuzzing READ-PARA itself, or MAIN-PARA, which performs it
    assert o["paragraph"] in ("READ-PARA", "MAIN-PARA")
    assert o["set"]["WS-MODE"] == "T"
    assert (out / o["tape"]).exists()
    report = (out / "report.txt").read_text()
    assert "29 of 30 in whole runs" in report
    assert "1 more only inside a paragraph" in report


def test_a_paragraph_only_finding_can_be_tried_again(found):
    """The record says enough to repeat the trial: the witness, the
    arrival, the values.  With them the branch is taken; without, not."""
    d, out, _ = found
    o = json.loads((out / "paragraph_only.jsonl").read_text().splitlines()[0])
    w = [json.loads(line) for line in
         (out / "witnesses.jsonl").read_text().splitlines()][o["witness"]]
    env = clean_env({"COB_LIBRARY_PATH": str(d)})
    g = witgen.Gen([str(d / "CICSRUN"), "WITDEMO"], str(d), env, "WITDEMO",
                   d / "again", buffer="CICS-COMMAREA", bufsize=9,
                   buflen="EIBCALEN", entry_scalars=["EIBCALEN", "EIBAID"])
    g.open()
    try:
        wit = witgen.Witness(w["entry"], w["results"])
        want = (o["decision"], o["outcome"])
        t = g.try_in_paragraph(wit, o["paragraph"], o["arrival"], o["set"],
                               o["results"], o["answers"])
        assert want in t.outcomes("WITDEMO")
        t = g.try_in_paragraph(wit, o["paragraph"], o["arrival"], {}, None,
                               o["answers"])
        assert want not in t.outcomes("WITDEMO")
    finally:
        g.close()


# ------------------------------------------------- from the source alone

def from_source(tmp_path, name, *more):
    out = tmp_path / "found"
    rc = witgen.main(["--source", str(own_program(name)), "--out", str(out),
                      "--seconds", "60", "--threads", "1", *more])
    assert rc == 0
    return out, json.loads((out / "report.txt.json").read_text())


def test_a_cics_program_from_its_source(tmp_path):
    """--source is all it takes: the program is rewritten, compiled and
    run by the CICS driver.  WITCOMM copies the communication area with
    the length it is given and sets a field of its copy before its first
    PERFORM; its RECEIVE MAP names no INTO.  Both branches behind the
    field, and the one behind the map, are still found."""
    out, rep = from_source(tmp_path, "WITCOMM", "--bufsize", "20")
    assert rep["program"] == "WITCOMM"
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 6
    assert rep["stats"]["real_mismatch"] == 0
    assert (out / "build" / "CICSRUN").exists()
    assert (out / "not_reached.jsonl").read_text() == ""
    wits = [json.loads(line) for line in (out / "witnesses.jsonl").open()]
    again = [w for w in wits if "READ-PARA" in w["paragraphs"]]
    # entered again: the communication area says so, and is long enough
    assert all(w["inputs"]["buffer"]["WS-COMM.WS-CONTEXT"] == "1"
               and int(w["entry"]["EIBCALEN"]) >= 13 for w in again)
    many = [w for w in again
            if w["inputs"]["calls"][0].get("fields", {}).get("WITMI.OPTI") == "1"]
    assert many and many[0]["inputs"]["calls"][0]["call"].startswith(
        "43:CICS RECEIVE MAP() RESP() INTO()")
    # the replay command of the report plays a tape
    replay = rep["replay"]
    tape = out / many[0]["tape"]
    r = run(replay["command"], cwd=replay["cwd"],
            env=clean_env({"COB_LIBRARY_PATH": replay["env"]["COB_LIBRARY_PATH"],
                           "COBUL_TAPE": str(tape),
                           "COBUL_TAPE_CALLS": replay["env"]["COBUL_TAPE_CALLS"]}))
    assert r.rc == 0 and r.out.strip() in (b"MANY", b"FEW")


NOPERIOD = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. NOPERIOD
       AUTHOR. COBUL.
       PROCEDURE DIVISION.
           DISPLAY 'ONE RUN'.
           GOBACK.
"""


def test_a_program_without_a_decision_has_its_one_run(tmp_path):
    """No period after the name in PROGRAM-ID (IBM's compiler takes
    that), no paragraph and no decision: it compiles, and its run is a
    witness that is needed, with a tape.  (The source is here and not in
    programs/: the compiler alone does not take it.)"""
    closed = witgen.closed_program_id(NOPERIOD)
    assert "PROGRAM-ID. NOPERIOD." in closed
    assert len(closed.splitlines()) == len(NOPERIOD.splitlines())
    assert witgen.closed_program_id(closed) == closed
    source = tmp_path / "NOPERIOD.cbl"
    source.write_text(NOPERIOD)
    out = tmp_path / "found"
    assert witgen.main(["--source", str(source), "--out", str(out),
                        "--seconds", "20", "--threads", "1"]) == 0
    rep = json.loads((out / "report.txt.json").read_text())
    assert rep["outcomes_possible"] == 0
    assert rep["witnesses"] == 1 and rep["witnesses_needed"] == [0]
    assert rep["stats"]["real_mismatch"] == 0
    assert (out / "w0000.tape.jsonl").exists()


def test_an_error_in_the_source_is_a_message_not_a_signal(tmp_path):
    """A name that is not defined, where it is written to: the compiler
    says so and ends with status 1.  With -fcobul it collects the
    cross-reference of every program, and took the name for a field: it
    ended with a signal."""
    source = tmp_path / "UNDEF.cbl"
    source.write_text(
        "       IDENTIFICATION DIVISION.\n"
        "       PROGRAM-ID. UNDEF.\n"
        "       DATA DIVISION.\n"
        "       WORKING-STORAGE SECTION.\n"
        "       01  WS-A PIC 9.\n"
        "       PROCEDURE DIVISION.\n"
        "           MOVE 1 TO WS-NOT-THERE\n"
        "           ADD 1 TO WS-NOT-THERE GIVING WS-ALSO-NOT\n"
        "           IF WS-A = 1 DISPLAY 'ONE' END-IF\n"
        "           GOBACK.\n")
    r = run([FORK_COBC, "-x", "-fcobul", "-fcobul-decisions", "-fcobul-code",
             "-fcobul-probes", *BASE_FLAGS, "-o", tmp_path / "UNDEF", source],
            cwd=tmp_path)
    assert r.rc == 1, (r.rc, r.err.decode()[-500:])
    assert b"'WS-NOT-THERE' is not defined" in r.err


def test_the_logs_go_where_they_are_told(tmp_path):
    """--logs names the directory for witgen.log and, for each witness,
    the events of its real run and what the program displayed.  Nothing
    of them is left among the tapes; without --logs they are in OUT/logs."""
    logs = tmp_path / "logs"
    out, rep = from_source(tmp_path, "WITCOMM", "--bufsize", "20",
                           "--logs", str(logs))
    kept = {json.loads(line)["tape"].split(".")[0]
            for line in (out / "witnesses.jsonl").open()}
    assert kept
    log = (logs / "witgen.log").read_text()
    assert f"logs in            {logs.resolve()}" in log
    assert f"witnesses in       {out.resolve()}" in log
    assert "decision outcomes" in log           # the report is in it too
    for name in kept:
        events = [json.loads(line)
                  for line in (logs / f"{name}.trace.jsonl").open()]
        assert events[0]["ev"] == "prog_enter"
        assert events[-1]["ev"] == "prog_exit"
    shown = {f.read_bytes().strip() for f in logs.glob("w[0-9]*.stdout")}
    assert {b"MANY", b"FEW"} <= shown         # what WITCOMM displays
    # only of witnesses that were kept, and none among the tapes
    assert {f.name.split(".")[0] for f in logs.glob("w[0-9]*")} <= kept
    assert not list(out.glob("*.trace.jsonl")) and not (out / "logs").exists()
    # the default
    out2 = tmp_path / "found2"
    assert witgen.main(["--source", str(own_program("WITCOMM")), "--out",
                        str(out2), "--seconds", "60", "--threads", "1",
                        "--bufsize", "20"]) == 0
    assert (out2 / "logs" / "witgen.log").stat().st_size
    assert list((out2 / "logs").glob("w[0-9]*.trace.jsonl"))


def test_a_program_that_is_not_cics_from_its_source(tmp_path):
    """Entry values are the items named with --entry."""
    out, rep = from_source(tmp_path, "FUZZ2", "--entry", "IN-SSN",
                           "--entry", "IN-STATE", "--entry", "IN-ZIP",
                           "--entry", "IN-NAME")
    assert rep["replay"]["command"] == [str(out / "build" / "FUZZ2")]
    assert rep["outcomes_covered"] >= 9 and rep["outcomes_possible"] == 10
    missing = [json.loads(line) for line in (out / "not_reached.jsonl").open()] \
        + [json.loads(line) for line in (out / "paragraph_only.jsonl").open()]
    # SAME-PARA compares items that were not named as inputs
    assert {m["paragraph"] for m in missing} == {"SAME-PARA"}
    wits = [json.loads(line) for line in (out / "witnesses.jsonl").open()]
    assert {"IN-SSN", "IN-STATE", "IN-ZIP", "IN-NAME"} >= \
        {k for w in wits for k in w["entry"]}


def test_what_witgen_says_when_it_cannot(tmp_path, capsys):
    # (a program that sorts whole files: test_files.py)
    # a copybook that is not found
    src = tmp_path / "NOCOPY.cbl"
    src.write_text(own_program("WITDEMO").read_text().replace(
        "       LINKAGE SECTION.", "       COPY NOSUCHBK.\n       LINKAGE SECTION."))
    with pytest.raises(SystemExit, match="(?s)does not compile.*NOSUCHBK"):
        witgen.main(["--source", str(src), "--out", str(tmp_path / "b")])
    assert "NOSUCHBK" in (tmp_path / "b" / "build" / "WITDEMO.cobc.log").read_text()
    # no compiler
    with pytest.raises(SystemExit, match="no cobc"):
        witgen.build(
            own_program("FUZZ2"), [], tmp_path / "c", cobc="/no/such/cobc")


def test_more_trials_when_nothing_is_left_to_try(tmp_path, capsys, monkeypatch):
    """With 80 trials each time a paragraph is fuzzed, WITDEMO's plan
    branch is not found.  The search does not stop there: with time left
    it goes again with five times the trials, finds it, and so goes once
    more; then it ends by itself."""
    def search(out):
        rc = witgen.main(["--source", str(own_program("WITDEMO")),
                          "--out", str(out), "--bufsize", "9", "--budget", "80",
                          "--seconds", "120", "--threads", "1",
                          "--solvers", "0"])
        assert rc == 0
        return json.loads((out / "report.txt.json").read_text())

    rep = search(tmp_path / "more")
    log = capsys.readouterr().out
    assert "nothing left to try with 80 trials an arrival: again with 400" in log
    assert "again with 2000" in log and "again with 10000" not in log
    assert rep["outcomes_covered"] == 29
    assert rep["stats"]["trials_an_arrival"] == 2000
    # the same search held to the 80 trials it was given
    monkeypatch.setattr(witgen, "MOST_TRIALS", 1)
    rep = search(tmp_path / "held")
    assert rep["outcomes_covered"] == 28
    assert rep["stats"]["trials_an_arrival"] == 80


def test_checks_in_a_row_that_each_end_the_run(tmp_path):
    """WITCHAIN stops at the first check that fails.  Getting through
    takes a field right in two places, a subprogram that says '0000',
    a month and a code; then the WRITE can fail.  A run that got past
    the subprogram is fuzzed with the subprogram's answer it had, and
    each call is also simply given other results."""
    out, rep = from_source(tmp_path, "WITCHAIN", "--solvers", "0")
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 12
    assert rep["stats"]["by_vary"] > 0
    assert rep["stats"]["real_mismatch"] == 0
    wits = [json.loads(line) for line in (out / "witnesses.jsonl").open()]
    through = [w for w in wits if "WRITE-PARA" in w["paragraphs"]]
    calls = [c["call"].split(":")[1].split()[0:2] for c in through[0]["inputs"]["calls"]]
    assert calls[0] == ["CICS", "RECEIVE"] and calls[1][0] == "CHKDATE"
    fields = through[0]["inputs"]["calls"][0]["fields"]
    assert fields["WITMI.AMTI"][0] in "+-" and fields["WITMI.AMTI"][1:].isdigit()
    assert through[0]["inputs"]["calls"][1]["fields"]["CHK-RESULT.CHK-SEV"] == "0000"


# ------------------------------------------------------- with the solver

z3 = pytest.mark.skipif(
    importlib.util.find_spec("z3") is None
    and not (REPO / "_inst" / "python" / "z3").exists(),
    reason="needs z3-solver")


@z3
@pytest.mark.parametrize("method", ["paragraph", "both"])
def test_a_communication_area_tested_where_it_is(tmp_path, method):
    """AREAONLY tests the items of DFHCOMMAREA themselves and returns
    before any paragraph is left, so no run with marks in the area gets
    to where copies of it are looked for: the items of the area are
    inputs all the same.  It also keeps the address of the area (SET ...
    TO ADDRESS OF): the solver goes on past that, and shows the last
    test to be out of reach."""
    out, rep = from_source(tmp_path, "AREAONLY", "--method", method)
    assert rep["outcomes_possible"] == 10
    assert rep["outcomes_covered"] == 9
    assert rep["outcomes_impossible"] == 1 and rep["model_strays"] == 0
    assert rep["stats"]["real_mismatch"] == 0
    wits = [json.loads(line) for line in (out / "witnesses.jsonl").open()]
    assert any(w["entry"].get("CICS-COMMAREA", "").startswith("TIDE")
               for w in wits)


@z3
def test_the_solver_ends_the_search(tmp_path, capsys):
    """WITDEMO again: the one outcome no run reaches is worked out to be
    out of reach, and as all others are covered the search is over."""
    out, rep = from_source(tmp_path, "WITDEMO", "--bufsize", "9")
    log = capsys.readouterr().out
    assert rep["outcomes_covered"] == 29
    assert rep["outcomes_impossible"] == 1
    assert rep["model_strays"] == 0
    assert rep["stats"]["solver_wrong"] == 0
    assert rep["stats"]["real_mismatch"] == 0
    assert "every outcome is covered or out of reach" in log
    assert "1 can be reached by no input; 0 left open" in \
        (out / "report.txt").read_text()
    left = [json.loads(line) for n in ("not_reached", "paragraph_only")
            for line in (out / f"{n}.jsonl").read_text().splitlines()]
    assert [(x["line"], x["outcome"], x["impossible"], x["solver"])
            for x in left] == [(117, True, True, "impossible")]


@z3
def test_several_findings_at_once_are_worked_out(tmp_path, monkeypatch):
    """WITCHAIN: every check has to pass for the WRITE to be reached.
    With the fuzzing left out altogether, the solver's answers alone
    cover it, and each of them is a run of the program."""
    monkeypatch.setattr(witgen.Gen, "job", lambda self, *a: None)
    monkeypatch.setattr(witgen.Gen, "vary_calls", lambda self, w: None)
    out, rep = from_source(tmp_path, "WITCHAIN")
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 12
    assert rep["stats"]["by_solver"] > 0
    assert rep["stats"]["solver_wrong"] == 0


@z3
def test_impossible_is_not_said_when_the_model_strays(tmp_path, monkeypatch):
    """A witness the model does not retrace means the model is not to be
    believed about what cannot happen."""
    monkeypatch.setattr(witgen.solve, "retrace", lambda *a, **k: [])
    out, rep = from_source(tmp_path, "WITDEMO", "--bufsize", "9")
    assert rep["model_strays"] > 0
    assert rep["outcomes_impossible"] == 0
    assert "strayed" in (out / "report.txt").read_text()


def test_without_z3_the_search_is_as_before(tmp_path, capsys, monkeypatch):
    monkeypatch.setitem(sys.modules, "z3", None)        # import z3 fails
    out, rep = from_source(tmp_path, "WITCOMM", "--bufsize", "20")
    assert "pip install z3-solver" in capsys.readouterr().out
    assert rep["outcomes_covered"] == 6
    assert rep["outcomes_impossible"] is None


def test_a_handle_label_is_taken_where_cics_would():
    """HANDLE ABEND once; a condition only after a command that raises it"""
    def handle(text, *labels):
        return {"call": {"s": "CICS"}, "args": [
            {"by": "content", "v": {"s": x}} for x in (text, *labels)]}
    labels = solve.Labels([
        handle("HANDLE ABEND LABEL() .", "OUCH"),
        {"then": [handle("HANDLE CONDITION PGMIDERR() ERROR() .", "GONE",
                         "OTHER")]},
        handle("HANDLE AID PF3() .", "LEAVE"),
        handle("HANDLE ABEND LABEL() .", "OUCH")])
    assert labels.abend == {1}
    assert labels.after("SEND MAP() .") == {1, 3}
    assert labels.after("XCTL PROGRAM() .") == {1, 2, 3}
    assert labels.after("XCTL PROGRAM() RESP() .") == {1}
    assert labels.after("RECEIVE MAP() NOHANDLE .") == {1}
    assert labels.after("RECEIVE MAP() .") == {1, 3, 4}
    assert labels.after("HANDLE CONDITION ERROR() .") == set()
    assert solve.HANDLES_AGAIN.match("HANDLE ABEND LABEL() .")
    assert not solve.HANDLES_AGAIN.match("HANDLE ABEND CANCEL .")


def test_an_xctl_that_fails_comes_back(tmp_path):
    """COADM01C has a label for a menu option whose program is missing."""
    rc = witgen.main([
        "--source", str(CARDDEMO_DIR / "cbl" / "COADM01C.cbl"),
        *(x for d in carddemo_includes() for x in ("-I", str(d))),
        "--out", str(tmp_path), "--seconds", "60"])
    assert rc == 0
    rep = json.loads((tmp_path / "report.txt.json").read_text())
    assert rep["not_reached"] == rep["model_lacks"] == []
    wits = [json.loads(x) for x in (tmp_path / "witnesses.jsonl").open()]
    took = {c["call"].split(":")[1].split(" ")[1] for w in wits
            for c in w["inputs"]["calls"]
            if str(c.get("fields", {}).get("COBUL-HANDLE", "0")) != "0"}
    assert took == {"XCTL"}


def test_an_xctl_with_a_response_goes_on():
    text, _ = preprocess(
        "       PROCEDURE DIVISION.\n           EXEC CICS XCTL PROGRAM(P)\n"
        "               RESP(R OF X)\n\n\n           END-EXEC.\n", quiet=True)
    words = " ".join(text.split())
    assert "MOVE 0 TO R OF X CALL 'CICS'" in words
    assert words.endswith("IF R OF X = 0 GOBACK END-IF.")
