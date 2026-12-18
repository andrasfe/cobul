"""The tape: the results of outbound CALLs (and, when asked, of file
operations and ACCEPTs) come from a file, one result a line, taken in
order.  No controller is needed.

    COBUL_TAPE=<file>        take results from this tape
    COBUL_TAPE_OUT=<file>    write the tape of this run
    COBUL_TAPE_OPS=call      which operations are on it: call, file, accept
    COBUL_TAPE_CALLS=A,B*    only these CALLs ("!A": all but A)
"""
import json
import subprocess
import sys

import pytest

from cobulctl import Controller
from common import (CARDDEMO_DIR, REPO, STOCK_COBC, build_cobul,
                    carddemo_env, carddemo_includes, carddemo_setup,
                    clean_env, compile_prog, own_program, read_trace, run)

sys.path.insert(0, str(REPO / "cobul" / "cics"))

from cicsctl import Command          # noqa: E402

TAPE_EXIT = 96


def write_tape(path, entries):
    path.write_text("".join(json.dumps(e) + "\n" for e in entries))
    return path


def read_tape(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def plain(events):
    """A trace without what only says where a result came from."""
    out = []
    for e in events:
        e = dict(e)
        e.pop("tape", None)
        e.pop("tape_left", None)
        out.append(e)
    return out


@pytest.fixture(scope="module")
def calls(tmp_path_factory):
    return build_cobul(own_program("CALLS"),
                       tmp_path_factory.mktemp("calls"))


REAL_OUT = (b"RESULT=026 RC=+000000004\nTEXT=HELLO\nNO SUCH PROGRAM\n"
            b"RESULT=027\n")


def test_recorded_tape_gives_the_same_run(calls, tmp_path):
    """The tape of a real run, played back: the same output with no CALL
    made, and the tape written from the playback is the same tape."""
    t1, t2, trace = (tmp_path / n for n in ("t1", "t2", "trace"))
    real = run([calls], cwd=tmp_path,
               env=clean_env({"COBUL_TAPE_OUT": str(t1)}))
    assert (real.rc, real.out, real.err) == (4, REAL_OUT, b"")
    tape = read_tape(t1)
    assert [(e["op"], e["name"]) for e in tape] == [
        ("call", "CALLEE"), ("call", "C$TOUPPER"), ("call", "NOSUCHPG"),
        ("call", "CALLEE")]
    assert tape[0]["at"] == {"para": "MAIN-PARA", "line": 14}
    assert tape[0]["passed"] == ["12.50", "0"]
    assert tape[0]["args"] == [{"value": "12.50", "hex": "0001250C"},
                               {"value": "26", "hex": "303236"}]
    assert tape[0]["return_code"] == 4
    assert tape[1]["args"][1] is None        # BY VALUE: not the program's
    assert tape[2]["exception"] is True

    again = run([calls], cwd=tmp_path,
                env=clean_env({"COBUL_TAPE": str(t1),
                               "COBUL_TAPE_OUT": str(t2),
                               "COBUL_TRACE": str(trace)}))
    assert (again.rc, again.out, again.err) == (4, REAL_OUT, b"")
    assert t2.read_bytes() == t1.read_bytes()
    events = read_trace(trace)
    # CALLEE is never entered: its result came from the tape
    assert [e["ev"] for e in events] == \
        ["prog_enter"] + ["external"] * 4 + ["prog_exit"]
    assert [(e["name"], e["supplied"], e["tape"]) for e in events[1:5]] == [
        ("CALLEE", True, 1), ("C$TOUPPER", True, 2), ("NOSUCHPG", True, 3),
        ("CALLEE", True, 4)]
    assert events[-1]["tape_left"] == 0
    assert events[-1]["edited"] is False


def test_a_tape_written_by_hand(calls, tmp_path):
    """Entries need only what they change.  A program that does not exist
    answers like any other."""
    tape = write_tape(tmp_path / "tape", [
        {"args": [None, "7"], "return_code": 3},
        {"args": ["WORLD"]},
        {"name": "NOSUCHPG", "args": ["mock!"]},
        {"name": "CALLEE", "args": [{"hex": "0009999C"}, 999]},
    ])
    trace = tmp_path / "trace"
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(tape),
                           "COBUL_TRACE": str(trace)}))
    assert r.out == b"RESULT=007 RC=+000000003\nTEXT=WORLD\nRESULT=999\n"
    assert (r.rc, r.err) == (0, b"")
    last_call = read_trace(trace)[4]
    assert last_call["args"][0] == {"before": "12.50", "after": "99.99"}


def test_the_tape_ends_before_the_program(calls, tmp_path):
    tape = write_tape(tmp_path / "tape", [{"name": "CALLEE"},
                                          {"name": "C$TOUPPER"}])
    trace = tmp_path / "trace"
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(tape),
                           "COBUL_TRACE": str(trace)}))
    assert r.rc == TAPE_EXIT
    assert r.out == b"RESULT=000 RC=+000000000\nTEXT=hello\n"
    assert b"tape entry 3: the tape has 2 entries and the program needs " \
        b"another" in r.err
    last = read_trace(trace)[-1]
    assert (last["ev"], last["how"], last["entry"]) == \
        ("prog_exit", "tape_end", 3)
    # what the program was about to do, as an external_pending stop has it
    assert last["pending"]["name"] == "NOSUCHPG"
    assert last["pending"]["args"] == ["hello"]
    assert last["pending"]["at"] == {"para": "MAIN-PARA", "line": 18}


@pytest.mark.parametrize("entry, message", [
    ({"name": "OTHER"},
     b"is the result of a CALL of OTHER, but the program calls CALLEE"),
    ({"op": "file", "status": "00"},
     b"is the result of a file, but the program does a call"),
    ({"exception": True}, b"this CALL has no ON EXCEPTION"),
    ({"args": "x"}, b"args must be a list"),
    ({"args": [{"hex": "0G"}]}, b"hex must be pairs of hex digits"),
    ({"fields": {"NO-SUCH-FIELD": "1"}}, b"NO-SUCH-FIELD"),
])
def test_an_entry_that_does_not_fit(calls, tmp_path, entry, message):
    tape = write_tape(tmp_path / "tape", [entry])
    trace = tmp_path / "trace"
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(tape),
                           "COBUL_TRACE": str(trace)}))
    assert r.rc == TAPE_EXIT
    assert r.out == b""                     # nothing was applied
    assert b"cobul: tape entry 1: " in r.err and message in r.err
    assert read_trace(trace)[-1]["how"] == "tape_mismatch"


def test_a_tape_that_cannot_be_read(calls, tmp_path):
    bad = tmp_path / "bad"
    bad.write_text('{"name": "CALLEE"}\nnot json\n')
    r = run([calls], cwd=tmp_path, env=clean_env({"COBUL_TAPE": str(bad)}))
    assert (r.rc, r.out) == (TAPE_EXIT, b"")
    assert b"line 2: not a JSON object" in r.err
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(tmp_path / "none")}))
    assert (r.rc, r.out) == (TAPE_EXIT, b"")
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(bad), "COBUL_TAPE_OPS": "x"}))
    assert (r.rc, r.out) == (TAPE_EXIT, b"")


def test_entries_left_over_are_counted(calls, tmp_path):
    tape = write_tape(tmp_path / "tape", [{}] * 6)
    trace = tmp_path / "trace"
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(tape),
                           "COBUL_TRACE": str(trace)}))
    assert r.rc == 0
    assert read_trace(trace)[-1]["tape_left"] == 2


@pytest.mark.parametrize("names, out", [
    # only the program that does not exist
    ("NOSUCH*", b"RESULT=026 RC=+000000004\nTEXT=HELLO\nRESULT=027\n"),
    # everything but the two that do
    ("!CALLEE,!C$*", b"RESULT=026 RC=+000000004\nTEXT=HELLO\nRESULT=027\n"),
])
def test_only_the_calls_named(calls, tmp_path, names, out):
    tape = write_tape(tmp_path / "tape", [{"name": "NOSUCHPG"}])
    t2 = tmp_path / "t2"
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(tape), "COBUL_TAPE_CALLS": names,
                           "COBUL_TAPE_OUT": str(t2)}))
    assert (r.out, r.err) == (out, b"")
    assert [e["name"] for e in read_tape(t2)] == ["NOSUCHPG"]


def test_the_controller_takes_over_where_the_tape_ends(calls, tmp_path):
    """With a controller that asked for external_pending stops, the tape
    is used first and the controller is asked from there on.  What it
    supplies goes on the tape written, so that tape repeats the run."""
    tape = write_tape(tmp_path / "tape",
                      [{"name": "CALLEE", "args": [None, "5"]}])
    t2 = tmp_path / "t2"
    with Controller() as ctl:
        s = ctl.start([calls], cwd=tmp_path,
                      env=clean_env({"COBUL_TAPE": str(tape),
                                     "COBUL_TAPE_OUT": str(t2)}),
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.stops(events=["external_pending"])
        stop = s.cont()
        asked = []
        while stop is not None:
            e = stop["event"]
            if e["ev"] != "external_pending":
                stop = s.cont()
                continue
            asked.append(e["name"])
            if e["name"] == "C$TOUPPER":
                stop = s.supply(args=["MIXED"],
                                fields={"WS-RESULT": "42"})
            elif e["name"] == "NOSUCHPG":
                stop = s.supply(return_code=8)
            else:
                stop = s.cont()             # the real CALLEE
        out, err = s.proc.communicate()
    assert asked == ["C$TOUPPER", "NOSUCHPG", "CALLEE"]
    assert out == b"RESULT=005 RC=+000000000\nTEXT=MIXED\nRESULT=026\n"
    written = read_tape(t2)
    assert [e["name"] for e in written] == \
        ["CALLEE", "C$TOUPPER", "NOSUCHPG", "CALLEE"]
    assert written[1]["fields"] == {"WS-RESULT": "42"}

    r = run([calls], cwd=tmp_path, env=clean_env({"COBUL_TAPE": str(t2)}))
    assert (r.out, r.err) == (out, b"")


def test_a_copy_takes_from_the_tape_where_the_mark_was(calls, tmp_path):
    """Stage 2: a copy started from a mark reads the tape from the entry
    the marked run had reached, however far the original has gone."""
    tape = write_tape(tmp_path / "tape", [
        {"args": [None, "1"]}, {"args": ["ONE"]}, {}, {"args": [None, "2"]}])
    with Controller() as ctl:
        s = ctl.start([calls], cwd=tmp_path,
                      env=clean_env({"COBUL_TAPE": str(tape)}),
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.stops(events=["external"])
        s.cont()                            # after the first CALL
        mark = s.mark()
        s.stops(events=["prog_exit"])
        s.cont()                            # the original runs to its end
        copy = s.rerun(mark, stdout=str(tmp_path / "copy.out"))
        copy.stops(events=["prog_exit"])
        last = copy.cont()["event"]
        assert last["tape_left"] == 0
        copy.drop()
        s.cont()
        out, _ = s.proc.communicate()
    want = b"RESULT=001 RC=+000000000\nTEXT=ONE  \nRESULT=002\n"
    assert out == want
    # the copy does the rest of the run again, from the same entries
    assert (tmp_path / "copy.out").read_bytes() == want


# ------------------------------------------------- files and ACCEPTs

@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return build_cobul(own_program("FILES"),
                       tmp_path_factory.mktemp("files"))


def test_files_and_accepts_on_the_tape(files, tmp_path):
    """With COBUL_TAPE_OPS=all a run needs no file and no environment:
    the tape of a real run gives the same output in an empty directory."""
    real_dir, empty = tmp_path / "real", tmp_path / "empty"
    real_dir.mkdir()
    empty.mkdir()
    t1, t2 = tmp_path / "t1", tmp_path / "t2"
    real = run([files], cwd=real_dir,
               env=clean_env({"COBUL_TEST_ENV": "abc", "COBUL_TAPE_OPS": "all",
                              "COBUL_TAPE_OUT": str(t1)}))
    assert b"ENV=abc" in real.out and b"COUNT=003 STATUS=00" in real.out
    tape = read_tape(t1)
    assert [e["op"] for e in tape[:3]] == ["accept", "accept", "file"]
    assert tape[1]["value"] == "abc       "
    writes = [e for e in tape if e.get("stmt") == "WRITE"]
    assert [e["written"] for e in writes] == \
        ["001RECORD ", "002RECORD ", "003RECORD "]
    reads = [e for e in tape if e.get("stmt") == "READ"]
    assert [(e["status"], e.get("record")) for e in reads] == [
        ("00", "001RECORD"), ("00", "002RECORD"), ("00", "003RECORD"),
        ("10", None)]

    again = run([files], cwd=empty,
                env=clean_env({"COBUL_TAPE": str(t1), "COBUL_TAPE_OPS": "all",
                               "COBUL_TAPE_OUT": str(t2)}))
    assert (again.rc, again.out, again.err) == (real.rc, real.out, b"")
    assert list(empty.iterdir()) == []
    assert t2.read_bytes() == t1.read_bytes()


def test_only_calls_are_on_the_tape_unless_asked(files, tmp_path):
    t1 = tmp_path / "t1"
    r = run([files], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE_OUT": str(t1)}))
    assert b"COUNT=003" in r.out
    assert t1.read_text() == ""


# ------------------------------------------------------------ CardDemo

@pytest.fixture(scope="module")
def cbact01c(tmp_path_factory):
    return carddemo_setup("CBACT01C", tmp_path_factory.mktemp("cbact01c"))


def test_carddemo_batch_program_from_its_tape(cbact01c, tmp_path):
    """CBACT01C: the tape of a real run (its file operations and its
    CALL) plays back in an empty directory, with no file and no routine
    to call, and gives the output of the stock-compiled program."""
    cb = cbact01c
    want = run([cb["stock"]], cwd=tmp_path,
               env=carddemo_env(cb, tmp_path / "s"))
    t1, t2 = tmp_path / "t1", tmp_path / "t2"
    real = run([cb["fork"]], cwd=tmp_path,
               env=carddemo_env(cb, tmp_path / "f",
                                {"COBUL_TAPE_OPS": "all",
                                 "COBUL_TAPE_OUT": str(t1)}))
    assert (real.rc, real.out) == (want.rc, want.out)
    assert len(read_tape(t1)) > 100

    (tmp_path / "empty").mkdir()
    again = run([cb["fork"]], cwd=tmp_path / "empty",
                env=clean_env({"COBUL_TAPE": str(t1), "COBUL_TAPE_OPS": "all",
                               "COBUL_TAPE_OUT": str(t2)}))
    assert (again.rc, again.out, again.err) == (want.rc, want.out, b"")
    assert list((tmp_path / "empty").iterdir()) == []
    assert t2.read_bytes() == t1.read_bytes()


# ---------------------------------------------------------------- CICS

@pytest.fixture(scope="module")
def signon(tmp_path_factory):
    from test_stage5_cics import build_driver, build_module
    d = tmp_path_factory.mktemp("cosgn")
    build_driver(d)
    build_module(CARDDEMO_DIR / "cbl" / "COSGN00C.cbl", d, carddemo_includes())
    return d


@pytest.mark.parametrize("user, password, resp, last_verb", [
    ("admin001", "password", "0", "XCTL"),
    ("admin001", "wrong", "0", "RETURN"),
    ("nobody", "password", "13", "RETURN"),
])
def test_cics_run_from_its_tape(signon, tmp_path, user, password, resp,
                                last_verb):
    """A sign-on played by a controller as CICS, with entry values set
    at the first stop.  The tape written holds the entry values and each
    command's result; played back with no controller it gives the same
    trace.  COBUL_TAPE_CALLS=CICS: the driver's CALL of the program is
    not an outbound one."""
    from test_stage5_cics import signon_answer
    answer = signon_answer(user, password, resp=resp)
    tape, tr1, tr2 = (tmp_path / n for n in ("tape", "tr1", "tr2"))
    # the sign-on screen shows the time: with the clock as it is, the two
    # runs differ whenever a second begins between them
    env = {"COB_LIBRARY_PATH": str(signon), "COBUL_TAPE_CALLS": "CICS",
           "COB_CURRENT_DATE": "2026/12/16 10:00:00"}
    seen = []
    with Controller() as ctl:
        s = ctl.start([signon / "CICSRUN", "COSGN00C"], cwd=signon,
                      env=clean_env({**env, "COBUL_TAPE_OUT": str(tape),
                                     "COBUL_TRACE": str(tr1)}),
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.set("EIBCALEN", "8")              # entry values: a second entry,
        s.set("EIBAID", "'")                # the user pressed ENTER
        s.stops(events=["external_pending"])
        stop = s.cont()
        while stop is not None:
            cmd = Command.of(stop["event"])
            if cmd:
                seen.append(cmd.verb)
                stop = s.supply(**(answer(cmd, s) or {}))
            else:
                stop = s.cont()
        out1, err1 = s.proc.communicate()
        rc1 = s.proc.returncode
    assert seen[:2] == ["RECEIVE", "READ"] and seen[-1] == last_verb
    written = read_tape(tape)
    assert written[0] == {"op": "entry",
                          "fields": {"EIBCALEN": "8", "EIBAID": "'"}}
    assert [e["name"] for e in written[1:]] == ["CICS"] * len(seen)
    assert written[1]["fields"] == {"USERIDI OF COSGN0AI": user,
                                    "PASSWDI OF COSGN0AI": password}

    r = run([signon / "CICSRUN", "COSGN00C"], cwd=signon,
            env=clean_env({**env, "COBUL_TAPE": str(tape),
                           "COBUL_TRACE": str(tr2)}))
    assert (r.rc, r.out, r.err) == (rc1, out1, err1)
    first, second = read_trace(tr1), read_trace(tr2)
    assert plain(second) == plain(first)
    assert second[-1]["tape_left"] == 0 and second[-1]["edited"] is False


def test_entry_values_that_do_not_fit(calls, tmp_path):
    tape = write_tape(tmp_path / "tape",
                      [{"op": "entry", "fields": {"WS-NOPE": "1"}}])
    r = run([calls], cwd=tmp_path, env=clean_env({"COBUL_TAPE": str(tape)}))
    assert (r.rc, r.out) == (TAPE_EXIT, b"")
    assert b"cobul: tape, entry values: WS-NOPE" in r.err


def test_entry_values_are_set_before_the_first_statement(calls, tmp_path):
    tape = write_tape(tmp_path / "tape", [
        {"op": "entry", "fields": {"WS-MISSING": "CALLEE",
                                   "WS-AMOUNT": "1.25"}}])
    trace = tmp_path / "trace"
    r = run([calls], cwd=tmp_path,
            env=clean_env({"COBUL_TAPE": str(tape), "COBUL_TAPE_CALLS": "X",
                           "COBUL_TRACE": str(trace)}))
    # 1.25 * 2 + the number of calls; the third CALL now finds CALLEE
    assert r.out == (b"RESULT=003 RC=+000000004\nTEXT=HELLO\n"
                     b"RESULT=005\n")
    assert read_trace(trace)[-1]["edited"] is False
