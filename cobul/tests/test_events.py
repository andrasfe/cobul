"""The events of SPEC.md section 5, on the programs in programs/."""
import subprocess

import pytest

from cobulctl import Controller
from common import (build_cobul, clean_env, own_program, read_trace, run,
                    trace_summary)


def traced(name, tmp_path, env=None, state=False):
    exe = build_cobul(own_program(name), tmp_path / "fork")
    trace = tmp_path / "trace.jsonl"
    e = {"COBUL_TRACE": str(trace)}
    if state:
        e["COBUL_TRACE_STATE"] = "changes"
    e.update(env or {})
    r = run([exe], cwd=tmp_path / "fork", env=clean_env(e))
    return r, read_trace(trace)


def test_flow_boundaries(tmp_path):
    r, events = traced("FLOW", tmp_path)
    assert r.rc == 0
    assert trace_summary(events) == [
        "enter None:10",
        "fall_through None:11 -> MAIN-START:12 depth=0",
        "perform MAIN-START:13 -> WORK-FIRST:19 depth=1",
        "perform WORK-FIRST:21 -> WORK-INNER:24 depth=2",
        "return WORK-INNER:25 -> WORK-FIRST:21 depth=1",
        "fall_through WORK-FIRST:21 -> WORK-SECOND:22 depth=1",
        "fall_through WORK-SECOND:23 -> WORK-INNER:24 depth=1",
        "return WORK-INNER:25 -> MAIN-START:13 depth=0",
        "perform MAIN-START:14 -> RANGE-A:27 depth=1",
        "goto RANGE-A:29 -> RANGE-C:33 depth=1",
        "return RANGE-C:34 -> MAIN-START:14 depth=0",
        "goto MAIN-START:15 -> TWO:38 depth=0",
        "exit TWO:40 stop_run"]
    # sections are named; statements before the first paragraph of a
    # section are in an unnamed paragraph of that section
    assert events[0]["to"] == {"para": None, "section": "MAIN", "line": 10}
    assert events[2]["to"]["section"] == "WORK"
    assert events[2]["from"]["section"] == "MAIN"
    for e in events:
        assert e["prog"] == "FLOW" and e["src"] == "FLOW.cbl"


def test_call_events(tmp_path):
    r, events = traced("CALLS", tmp_path)
    assert r.rc == 4
    kinds = [(e["ev"], e["prog"]) for e in events]
    assert kinds[:5] == [("prog_enter", "CALLS"), ("prog_enter", "CALLEE"),
                         ("boundary", "CALLEE"), ("boundary", "CALLEE"),
                         ("prog_exit", "CALLEE")]
    # a called program compiled with cobul reports its own start and end
    enter = events[1]
    assert enter["caller"] == "CALLS"
    assert enter["args"] == [{"name": "LK-AMOUNT", "value": "12.50"},
                             {"name": "LK-RESULT", "value": "0"}]
    assert events[4]["how"] == "goback" and events[4]["return_code"] == 4
    assert "edited" not in events[4]
    # a system routine is an external operation
    call = events[5]
    assert (call["ev"], call["op"], call["name"]) == \
        ("external", "call", "C$TOUPPER")
    assert call["args"] == [{"before": "hello", "after": "HELLO"},
                            {"before": "5", "after": "5"}]
    assert call["at"] == {"para": "MAIN-PARA", "line": 16}
    assert call["return_code"] == 0
    # so is a CALL that fails
    missing = events[6]
    assert missing["name"] == "NOSUCHPG" and missing["exception"] is True
    # second call: the program's WORKING-STORAGE kept its value
    assert events[7]["args"][1] == {"name": "LK-RESULT", "value": "26"}
    assert events[-1]["how"] == "stop_run" and events[-1]["edited"] is False


def test_file_and_accept_events(tmp_path):
    r, events = traced("FILES", tmp_path, env={"COBUL_TEST_ENV": "abc"})
    assert r.rc == 0
    ext = [e for e in events if e["ev"] == "external"]
    assert ext[0]["op"] == "accept" and ext[0]["source"] == "DATE"
    assert len(ext[0]["value"]) == 6 and ext[0]["value"].isdigit()
    assert (ext[1]["source"], ext[1]["value"]) == ("ENVIRONMENT", "abc       ")
    files = [(e["file"], e["stmt"], e["status"], e.get("record"))
             for e in ext if e["op"] == "file"]
    assert files == [
        ("OUT-FILE", "OPEN", "00", None),
        ("OUT-FILE", "WRITE", "00", "001RECORD "),
        ("OUT-FILE", "WRITE", "00", "002RECORD "),
        ("OUT-FILE", "WRITE", "00", "003RECORD "),
        ("OUT-FILE", "CLOSE", "00", None),
        ("IN-FILE", "OPEN", "00", None),
        ("IN-FILE", "READ", "00", "001RECORD"),
        ("IN-FILE", "READ", "00", "002RECORD"),
        ("IN-FILE", "READ", "00", "003RECORD"),
        ("IN-FILE", "READ", "10", None),
        ("IN-FILE", "CLOSE", "00", None)]
    assert ext[3]["at"] == {"para": "WRITE-ONE", "line": 46}


def test_external_events_can_be_stops(tmp_path):
    exe = build_cobul(own_program("FILES"), tmp_path)
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, env=clean_env(),
                      stdout=subprocess.DEVNULL)
        s.stops(events=["external"])
        events = s.run()
    assert [e["ev"] for e in events] == \
        ["prog_enter"] + ["external"] * 13 + ["prog_exit"]


def test_trace_state_changes(tmp_path):
    r, events = traced("FLOW", tmp_path, state=True)
    changes = [[(c["name"], c["value"]) for c in e["changes"]]
               for e in events if e["ev"] == "boundary"]
    assert changes[0] == [("WS-STEPS", "1")]        # ADD 1 in MAIN
    assert changes[1] == []                         # PERFORM WORK
    assert changes[2] == [("WS-STEPS", "2")]
    assert changes[3] == [("WS-STEPS", "12")]
    assert sum(len(c) for c in changes) == 5


def ends(mode, tmp_path):
    """Run ENDS with WS-MODE set at the first stop."""
    exe = build_cobul(own_program("ENDS"), tmp_path / "fork")
    trace = tmp_path / "trace.jsonl"
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path,
                      env=clean_env({"COBUL_TRACE": str(trace)}),
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.set("WS-MODE", str(mode))
        stops = s.run()
        out, err = s.proc.communicate()
        rc = s.proc.returncode
    events = read_trace(trace)
    assert stops == events
    return rc, out, events


def test_end_of_program(tmp_path):
    rc, out, events = ends(0, tmp_path)
    assert rc == 0 and out == b"LAST\n"
    last = events[-1]
    assert last["how"] == "end_of_program"
    assert last["from"] == {"para": "LAST-PARA", "line": 27}


def test_goback_with_return_code(tmp_path):
    rc, out, events = ends(1, tmp_path)
    assert rc == 3
    assert (events[-1]["how"], events[-1]["return_code"]) == ("goback", 3)
    assert events[-1]["from"] == {"para": "MAIN-PARA", "line": 14}


def test_stop_run_in_a_called_program(tmp_path):
    rc, out, events = ends(2, tmp_path)
    assert rc == 5 and out == b""
    assert [(e["prog"], e["how"]) for e in events[-2:]] == \
        [("ENDSUB", "stop_run"), ("ENDS", "stop_run")]
    assert events[-2]["return_code"] == 5
    assert events[-1]["edited"] is False


def test_exit_program(tmp_path):
    rc, out, events = ends(4, tmp_path)
    assert rc == 0 and out == b"BACK FROM ENDSUB\nLAST\n"
    sub = [e for e in events if e["prog"] == "ENDSUB"]
    assert [e["ev"] for e in sub] == ["prog_enter", "prog_exit"]
    assert sub[1]["how"] == "exit_program"
    assert sub[0]["args"] == [{"name": "LK-MODE", "value": "4"}]


def test_abend(tmp_path):
    """A runtime error: the program is reported as abended, and the
    controller still gets its last stop."""
    rc, out, events = ends(3, tmp_path)
    assert rc == 1
    last = events[-1]
    assert (last["ev"], last["how"]) == ("prog_exit", "abend")
    assert last["from"] == {"para": "ABEND-PARA", "line": 25}
    assert last["edited"] is False
