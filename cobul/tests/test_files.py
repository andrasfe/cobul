"""Programs with files in witgen: what a file statement reports and the
records a READ returns are results on the tape, like those of a CALL.

programs/FILEDEMO.cbl has what programs do with files.  Three of its
outcomes can be reached by no input, and two only after some forty
records: the solver has to tell the one kind from the other.
"""
import importlib.util
import json
import sys

import pytest

from common import (CARDDEMO_DIR, CARDDEMO_RUNS, REPO, carddemo_env,
                    carddemo_includes, carddemo_setup, clean_env, own_program,
                    read_trace, run)

sys.path.insert(0, str(REPO / "cobul"))

import files                         # noqa: E402
import solve                         # noqa: E402
import witgen                        # noqa: E402
from cobulctl import CobulError, Controller     # noqa: E402

z3 = pytest.mark.skipif(
    importlib.util.find_spec("z3") is None
    and not (REPO / "_inst" / "python" / "z3").exists(),
    reason="needs z3-solver")

NEVER = {("IF", 96, False), ("IF", 119, True), ("IF", 154, True)}
FAR = {("IF", 101, True), ("IF", 104, True)}


def search(source, out, *more):
    rc = witgen.main(["--source", str(source), "--out", str(out), *more])
    assert rc == 0
    rep = json.loads((out / "report.txt.json").read_text())
    assert rep["stats"]["real_mismatch"] == 0
    return rep


def left(out):
    return [json.loads(x) for n in ("not_reached", "paragraph_only")
            for x in (out / f"{n}.jsonl").open()]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("filedemo")
    return out, search(own_program("FILEDEMO"), out, "--seconds", "120")


@z3
def test_every_outcome_is_covered_or_impossible(demo):
    out, rep = demo
    assert rep["model_strays"] == 0
    # (the far one of line 104 takes the solver seconds or minutes: on a
    # machine that is busy with other work it may say it had no time)
    late = [d for d in left(out) if not d["impossible"]]
    assert all((d["stmt"], d["line"], d["outcome"], d["solver"])
               == ("IF", 104, True, "time") for d in late)
    assert (rep["outcomes_covered"], rep["outcomes_impossible"],
            rep["outcomes_possible"]) == (47 - len(late), 3, 50)
    assert {(d["stmt"], d["line"], d["outcome"]) for d in left(out)
            if d["impossible"]} == NEVER


def test_a_record_read_by_its_key_has_that_key(demo):
    """No witness returns another one"""
    out, _ = demo
    wits = [json.loads(x) for x in (out / "witnesses.jsonl").open()]
    reads = [c for w in wits for c in w["inputs"]["calls"]
             if c["call"] == "147:ACCT-FILE READ"]
    assert any("ACCT-REC.ACCT-STATE" in c.get("fields", {}) for c in reads)
    assert not any("ACCT-REC.ACCT-KEY" in c.get("fields", {})
                   for c in reads)


def play(rep, out, *entries):
    tape, trace = out / "hand.jsonl", out / "hand.trace"
    tape.write_text("".join(json.dumps(x) + "\n" for x in entries))
    r = run(rep["replay"]["command"], cwd=rep["replay"]["cwd"], env=clean_env({
        "COB_LIBRARY_PATH": rep["replay"]["env"]["COB_LIBRARY_PATH"],
        "COBUL_TAPE": str(tape), "COBUL_TAPE_CALLS": "!FILEDEMO",
        "COBUL_TAPE_OPS": rep["replay"]["env"]["COBUL_TAPE_OPS"],
        "COBUL_TRACE": str(trace)}))
    return r, read_trace(trace)


def test_a_tape_written_by_hand(demo):
    out, rep = demo
    assert rep["replay"]["env"]["COBUL_TAPE_OPS"] == "call,file"

    def f(name, stmt, status="00", **more):
        return {"op": "file", "file": name, "stmt": stmt, "status": status,
                **more}
    r, events = play(
        rep, out,
        {"op": "entry", "fields": {"RUN-MODE": "TEST"}},
        f("TRAN-FILE", "OPEN"), f("ACCT-FILE", "OPEN"), f("LOG-FILE", "OPEN"),
        f("VAR-FILE", "OPEN"),
        f("VAR-FILE", "READ", record="ABC", fields={"VAR-LEN": "7"}),
        f("VAR-FILE", "CLOSE"),
        f("TRAN-FILE", "READ", record="D00001700125}4"),
        f("ACCT-FILE", "READ", "23"),
        f("TRAN-FILE", "READ", "10"),
        f("TRAN-FILE", "CLOSE"), f("ACCT-FILE", "CLOSE"),
        f("LOG-FILE", "CLOSE"))
    assert (r.rc, r.err) == (0, b"")
    assert r.out.split() == b"TEST RUN SHORT".split()
    assert events[-1]["tape_left"] == 0
    invalid = [e for e in events if e["ev"] == "decision"
               and e["at"]["line"] == 147]
    assert [e["outcome"] for e in invalid] == [True]


def test_an_abend_routine_ends_the_run(demo):
    """... and a status can be a 9 and VSAM's own code"""
    out, rep = demo
    ok = {"op": "file", "status": "00"}
    r, events = play(rep, out, ok, {**ok, "status": "9\x0c"},
                     {"name": "CEE3ABD", "stop": True})
    assert (r.rc, r.err, r.out) == (1, b"", b"VSAM\n")
    assert events[-1]["how"] == "stop_run" and events[-1]["tape_left"] == 0
    opened = [e for e in events if e.get("stmt") == "OPEN"]
    assert [e["status"] for e in opened] == ["00", "9\x0c"]


# ----------------------------------------------------- more rounds of a loop

def machine(name, d, includes=()):
    """(program, its storage at the start) for the solver"""
    cmd, name, _ = witgen.build(
        own_program(name), includes, d)
    g = witgen.Gen(cmd, str(d), clean_env({"COB_LIBRARY_PATH": str(d)}),
                   name, d / "gen")
    g.open()
    try:
        c, _ = g.play(witgen.Witness(), until=(witgen.ENTRY, (0, 0)))
        p = solve.Program(d, name)
        solve.calc(p.truncate)
        start = solve.start_of(p, lambda i: bytes.fromhex(
            c.get(f"#{i}", raw=True, prog=name)[0].get("hex") or ""))
        g.shut(c)
    finally:
        g.close()
    return p, start


@z3
@pytest.mark.parametrize("loops", [2, 5])
def test_what_needs_more_rounds_is_not_called_impossible(
        tmp_path, monkeypatch, loops):
    """A loop is run a few times, and all further rounds at once as one
    from any state.  With very few rounds nearly everything is left to
    that one: it must never rule out what some input reaches."""
    monkeypatch.setattr(solve, "LOOPS", loops)
    p, start = machine("FILEDEMO", tmp_path)

    def ask():
        s = solve.Solver(
            p, start, unknown=[p.by_name["RUN-MODE"]],
            buffer=p.by_name["PARM-AREA"], bufsize=10,
            log=lambda *a: None).explore()
        assert s.m.widened
        return {(d["stmt"], d["line"], o): s.solve(
            s.ways.get((d["id"], o), []), 5)[1]
            for d in p.decisions for o in (True, False)}
    said = solve.deep(ask)
    assert {x for x, why in said.items() if why == "impossible"} == NEVER
    assert all(said[x] in ("loops", "time") for x in FAR)


@z3
def test_rounds_that_are_as_they_are_are_not_counted(tmp_path):
    """programs/LATEOPEN.cbl: a loop is run LOOPS times where its end is
    for the input to say; the rounds before that, which it goes whatever
    it is given, are none of these (a routine that read twenty records
    may read one more)."""
    p, start = machine("LATEOPEN", tmp_path)

    def ask():
        s = solve.Solver(
            p, start, unknown=[p.by_name["WS-IN"]], buffer=None, bufsize=0,
            log=lambda *a: None).explore()
        assert not s.m.widened
        return [s.solve(s.ways.get((d["id"], True), []), 5)
                for d in p.decisions if d["stmt"] == "IF"
                and d["line"] in (16, 18, 26, 28)]
    third, never, fourth, never2 = solve.deep(ask)
    assert never[1] == never2[1] == "impossible"
    assert third[0] is not None and fourth[0] is not None


# --------------------------------------------------------------- CardDemo

@z3
@pytest.mark.parametrize("name, covered, impossible", [
    ("CBACT01C", 45, 1), ("CBACT02C", 23, 1), ("CBACT03C", 23, 1),
    ("CBACT04C", 93, 1), ("CBCUS01C", 23, 1), ("CBSTM03B", 32, 0),
    ("CBTRN01C", 71, 1), ("CBTRN02C", 105, 1), ("CBTRN03C", 91, 1),
    ("COBTUPDT", 32, 0)])
def test_carddemo_batch_programs(tmp_path, name, covered, impossible):
    """CBACT04C and CBSTM03B are called with parameters, COBTUPDT has SQL
    as well."""
    # one solver process, measured: 35 GB for CBTRN02C, 7 GB for CBTRN03C,
    # a few hundred MB for the others
    need = {"CBTRN02C": 40, "CBTRN03C": 7}.get(name, 0)
    have = witgen.memory_gb()
    if have is not None and have < need:
        pytest.skip(f"the solver needs about {need} GB for {name}; this "
                    f"machine has {have:.0f}")
    src = next(x for d in ("cbl", "db2/cbl") for x in
               (CARDDEMO_DIR / d).iterdir() if x.stem == name)
    inc = [*carddemo_includes(), CARDDEMO_DIR / "db2" / "dcl"]
    rep = search(src, tmp_path, *(x for d in inc for x in ("-I", str(d))),
                 "--seconds", "300")
    assert (rep["outcomes_covered"], rep["outcomes_impossible"]) == \
        (covered, impossible)
    assert covered + impossible == rep["outcomes_possible"]
    assert rep["model_strays"] == 0
    # what cannot be: the flag of the read loop has only two values
    for d in left(tmp_path):
        assert d["stmt"] == "IF" and d["outcome"] is False


# (Not CBACT01C: its numbers have signs as EBCDIC writes them, "{" for +0,
# and GnuCOBOL's DISPLAY of such an item puts another byte there.  Inputs
# that witgen makes have no such signs.)
@pytest.mark.parametrize("name", sorted(set(CARDDEMO_RUNS) - {"CBACT01C"}))
def test_the_model_follows_a_run_on_real_files(name, tmp_path):
    """The statuses and records a real run got from CardDemo's data, given
    to the solver's model of the program: it takes the same decisions."""
    cb = carddemo_setup(name, tmp_path / "setup")
    src = CARDDEMO_DIR / "cbl" / f"{name}.cbl"
    d = tmp_path / "build"
    cmd, _, _ = witgen.build(src, carddemo_includes(), d)
    tape, trace = tmp_path / "tape", tmp_path / "trace"
    r = run(cmd, cwd=tmp_path, env=carddemo_env(cb, tmp_path / "files", {
        "COBUL_TAPE_OPS": "call,file", "COBUL_TAPE_OUT": str(tape),
        "COBUL_TRACE": str(trace)}))
    assert r.rc == 0
    results = [{k: e[k] for k in ("status", "record") if k in e}
               for e in map(json.loads, tape.read_text().splitlines())]
    real = [(e["id"], e["outcome"]) for e in read_trace(trace)
            if e["ev"] == "decision"]
    g = witgen.Gen(cmd, str(d), clean_env(), name, d / "gen")
    g.open()
    try:
        c, _ = g.play(witgen.Witness(), until=(witgen.ENTRY, (0, 0)))
        p = solve.Program(d, name)
        solve.calc(p.truncate)
        start = solve.start_of(p, lambda i: bytes.fromhex(
            c.get(f"#{i}", raw=True, prog=name)[0].get("hex") or ""))
        g.shut(c)
    finally:
        g.close()
    got = solve.deep(lambda: solve.retrace(p, start, {}, results))
    assert len(real) > 100
    assert got == real


# ------------------------------------------------------------- other matters

def test_a_run_with_nothing_set_that_never_ends(tmp_path, capsys):
    rep = search(own_program("WITLOOP"), tmp_path, "--seconds", "60",
                 "--threads", "2")
    assert "does not end: the solver is asked" in capsys.readouterr().out
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 8


def test_a_sort_of_whole_files_is_refused(tmp_path):
    src = tmp_path / "SORTS.cbl"
    src.write_text("".join(f"       {x}\n" for x in """\
IDENTIFICATION DIVISION.
PROGRAM-ID. SORTS.
ENVIRONMENT DIVISION.
INPUT-OUTPUT SECTION.
FILE-CONTROL.
    SELECT A-FILE ASSIGN TO 'a'.
    SELECT S-FILE ASSIGN TO 's'.
DATA DIVISION.
FILE SECTION.
FD  A-FILE.
01  A-REC PIC X(10).
SD  S-FILE.
01  S-REC PIC X(10).
PROCEDURE DIVISION.
MAIN-PARA.
    SORT S-FILE ASCENDING KEY S-REC USING A-FILE GIVING A-FILE
    STOP RUN.""".splitlines()))
    with pytest.raises(SystemExit, match="SORTS sorts whole files"):
        witgen.main(["--source", str(src), "--out", str(tmp_path / "o")])


def test_answers_for_files_and_calls_that_end_the_run(demo):
    """The command the search uses: a file statement with no entry of its
    own works, and the next record is the end of the file."""
    _, rep = demo
    with Controller() as ctl:
        s = ctl.start(rep["replay"]["command"], cwd=rep["replay"]["cwd"],
                      env=clean_env(rep["replay"]["env"] | {
                          "COBUL_TAPE": "", "COBUL_TAPE_CALLS": "",
                          "COBUL_TAPE_OPS": "", "COBUL_TRACE": ""}))
        with pytest.raises(CobulError, match="ops is call, file"):
            s.cmd("answers", results=[], ops="call,tape")
        s.stops(events=["external", "prog_exit"])
        s.cmd("answers", results=[{"op": "file", "file": "OTHER",
                                   "status": "35"}],
              calls="!FILEDEMO", ops="call,file", ends=["CEE3ABD"])
        seen = []
        while (stop := s.cont()) is not None:
            seen.append(stop["event"])
    files_ = [(e["stmt"], e["status"], e.get("next", False))
              for e in seen if e["ev"] == "external"]
    assert files_[0] == ("OPEN", "00", False)       # (it was for OTHER)
    assert [x for x in files_ if x[0] == "READ"] == [("READ", "10", True)] * 2
    assert seen[-1]["how"] == "goback"


def test_statuses():
    assert files.statuses("READ", True) == ["00", "04", "10", "30", "46", "47"]
    assert "23" in files.statuses("READ", False, "indexed")
    # (a READ for the next record, of a file that is asked for by key)
    assert "23" not in files.statuses("READ", True, "indexed")
    assert "23" in files.statuses("READ", True, "indexed", True)
    assert "22" not in files.statuses("WRITE")
    assert "22" in files.statuses("WRITE", organization="indexed")
    for stmt, nxt in set(files.STATEMENTS.values()):
        for org in ("sequential", "line sequential", "indexed", "relative"):
            assert files.usual(stmt, nxt) in files.statuses(stmt, nxt, org)
