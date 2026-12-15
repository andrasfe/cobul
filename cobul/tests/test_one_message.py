"""A copy that is told everything in the message that starts it.

`rerun` with `then`: commands the copy does by itself, with no reply to
each.  `answers`: the results of the CALLs to come, kept by the program so
that it does not stop to ask.  `quiet` and `args` of `stops`: events
without the values nobody asked for.  Together a whole run costs one
message out and one back (witgen.py runs every witness this way).
"""
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import FORK_COBC, clean_env, compile_prog, own_program, read_trace

FLAGS = ["-fcobul", "-fcobul-decisions"]


@pytest.fixture(scope="module")
def progs(tmp_path_factory):
    d = tmp_path_factory.mktemp("onemsg")
    return {n: compile_prog(FORK_COBC, own_program(n), d / n, flags=FLAGS)
            for n in ("FUZZ2", "CALLS")}, d


def start(ctl, exe, cwd, **env):
    return ctl.start([exe], cwd=cwd, env=clean_env(env),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def events(stop, kind):
    return [e for e in stop.get("collected", []) if e["ev"] == kind]


def test_a_copy_does_its_commands_and_reports_once(progs, tmp_path):
    exes, _ = progs
    with Controller() as ctl:
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.run_to("JOIN-PARA")
        m = s.mark()
        # step by step: five commands, five replies, one stop
        a = s.rerun(m)
        a.stops(events=[], collect=["decision", "boundary"])
        a.set("IN-STATE", "AK")
        a.set("IN-ZIP", "99501")
        want = a.finish()
        assert a.value("WS-RESULT").strip() == "COMBO"
        a.drop()
        # the same in the message that starts the copy
        b = s.rerun(m, then=[
            {"cmd": "stops", "events": [], "collect": ["decision", "boundary"]},
            {"cmd": "set", "name": "IN-STATE", "value": "AK"},
            {"cmd": "set", "name": "IN-ZIP", "value": "99501"},
            {"cmd": "finish"}])
        assert b.stop is None               # it is running, or has run
        got = b.next_stop()
        assert got["event"] == want["event"]
        assert got["collected"] == want["collected"]
        assert events(got, "decision")[0]["outcome"] is True
        assert b.value("WS-RESULT").strip() == "COMBO"
        b.drop(wait=False)
        # the original is where it was
        assert s.value("IN-STATE") == "ZZ"
        s.drop(m)
        s.kill()


def test_a_refused_command_is_told_with_the_stop(progs, tmp_path):
    exes, _ = progs
    with Controller() as ctl:
        s = start(ctl, exes["FUZZ2"], tmp_path)
        marked = s.run_to("JOIN-PARA")
        m = s.mark()
        c = s.rerun(m, then=[
            {"cmd": "set", "name": "NO-SUCH-ITEM", "value": "1"},
            {"cmd": "set", "name": "IN-STATE", "value": "AK"},
            {"cmd": "mark"},
            {"cmd": "finish"}])
        with pytest.raises(CobulError, match="command 0: .*NO-SUCH-ITEM"):
            c.next_stop()
        # the rest was done all the same, and the copy is at its stop
        errors = c.stop["script_errors"]
        assert [e["cmd"] for e in errors] == [0, 2]
        assert "copy can be started with" in errors[1]["error"]
        assert c.stop["event"]["kind"] == "return"
        assert c.value("IN-STATE") == "AK"
        c.drop()
        # no command that resumes: the copy reports the marked stop
        c = s.rerun(m, then=[{"cmd": "set", "name": "IN-STATE", "value": "AL"}])
        assert c.next_stop()["event"] == marked["event"]
        assert c.value("IN-STATE") == "AL"
        c.drop()
        s.kill()


def test_answers_are_taken_without_stopping(progs, tmp_path):
    """CALLS calls CALLEE, C$TOUPPER, a program that does not exist, and
    CALLEE again.  The two CALLs of CALLEE are answered by the program
    itself: the first from its entry, the second, which has none, with
    the stand-in.  The others happen."""
    exes, _ = progs
    with Controller() as ctl:
        s = start(ctl, exes["CALLS"], tmp_path)
        m = s.mark()
        c = s.rerun(m, stdout=str(tmp_path / "copy.out"), then=[
            {"cmd": "stops", "events": ["external_pending"],
             "collect": ["external", "prog_enter"]},
            {"cmd": "answers", "calls": "CALLEE",
             "results": [{"name": "CALLEE", "args": [None, "042"],
                          "return_code": 7}],
             "otherwise": {"args": [None, "009"]}},
            {"cmd": "continue"}])
        stop = c.next_stop()
        # the CALLs that are not answered still stop, as asked
        seen, got = [], []
        while stop["event"]["ev"] == "external_pending":
            seen.append(stop["event"]["name"])
            got += stop.get("collected", [])
            stop = c.cont()
        assert seen == ["C$TOUPPER", "NOSUCHPG"]
        assert stop["event"]["ev"] == "prog_exit"
        stop = {"collected": got + stop.get("collected", [])}
        calls = {e["at"]["line"]: e for e in events(stop, "external")}
        first, second = calls[14], calls[22]
        assert first["supplied"] and second["supplied"]
        assert first["return_code"] == 7
        assert first["args"][1] == {"before": "0", "after": "42"}
        assert second["args"][1]["after"] == "9"
        # the event after a CALL names the items its arguments are
        assert first["arg_fields"] == ["WS-AMOUNT", "WS-RESULT"]
        # CALLEE never ran in the copy
        assert not [e for e in events(stop, "prog_enter")
                    if e["prog"] == "CALLEE"]
        c.drop()
        assert "RESULT=042" in (tmp_path / "copy.out").read_text()
        assert "RESULT=009" in (tmp_path / "copy.out").read_text()

        # an entry for another CALL does not fit: the stand-in is used,
        # and the next CALL has the next entry
        c = s.rerun(m, then=[
            {"cmd": "stops", "events": [], "collect": ["external"]},
            {"cmd": "answers", "calls": "CALLEE",
             "results": [{"name": "CALLEE", "line": 9999,
                          "args": [None, "111"]},
                         {"name": "CALLEE", "args": [None, "222"]}]},
            {"cmd": "continue"}])
        stop = c.next_stop()
        after = [e["args"][1]["after"] for e in events(stop, "external")
                 if e["name"] == "CALLEE"]
        assert after == ["0", "222"]
        c.drop()

        # answers off: the CALLs happen again
        c = s.rerun(m, then=[
            {"cmd": "stops", "events": [], "collect": ["prog_enter"]},
            {"cmd": "answers", "calls": "CALLEE", "results": []},
            {"cmd": "answers", "off": True},
            {"cmd": "continue"}])
        stop = c.next_stop()
        assert len([e for e in events(stop, "prog_enter")
                    if e["prog"] == "CALLEE"]) == 2
        c.drop()
        with pytest.raises(CobulError, match="results"):
            s.answers()
        s.kill()


def test_events_without_what_was_not_asked_for(progs, tmp_path):
    exes, _ = progs
    with Controller() as ctl:
        # quiet: the decisions named come without their parts
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.stops(events=[], collect=["decision"])
        whole = events(s.cont(), "decision")
        assert all("parts" in e for e in whole)
        ids = sorted({e["id"] for e in whole})
        s.kill()
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.stops(events=[], collect=["decision"], quiet={"FUZZ2": ids[:2]})
        lean = events(s.cont(), "decision")
        assert [(e["id"], e["outcome"]) for e in lean] == \
            [(e["id"], e["outcome"]) for e in whole]
        assert {e["id"] for e in lean if "parts" not in e} == set(ids[:2])
        s.kill()

        # args: argument values longer than asked for are left out
        s = start(ctl, exes["CALLS"], tmp_path)
        s.stops(events=[], collect=["external", "prog_enter"], args=3)
        stop = s.cont()
        ext = [e for e in events(stop, "external") if e["name"] == "C$TOUPPER"][0]
        assert ext["args"][0] == {"before": None, "after": None}    # 5 bytes
        assert ext["args"][1] == {"before": "5", "after": "5"}
        enter = [e for e in events(stop, "prog_enter") if e["prog"] == "CALLEE"][0]
        assert enter["args"][0] == {"name": "LK-AMOUNT", "value": None,
                                    "left_out": True}
        assert enter["args"][1]["value"] is not None
        s.kill()

        # the trace file has the whole event whatever the controller asks
        trace = tmp_path / "t.jsonl"
        s = start(ctl, exes["FUZZ2"], tmp_path, COBUL_TRACE=str(trace))
        s.stops(events=[], quiet={"FUZZ2": ids})
        s.cont()
        s.kill()
    assert all("parts" in e for e in read_trace(trace) if e["ev"] == "decision")
