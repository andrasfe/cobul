"""T6: edited runs are flagged.

A set at the first stop gives the run its entry values; a set at any later
stop makes it an edited run.  prog_exit and the trace file say which.
"""
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import build_cobul, clean_env, own_program, read_trace


@pytest.fixture(scope="module")
def flow(tmp_path_factory):
    d = tmp_path_factory.mktemp("flow")
    return build_cobul(own_program("FLOW"), d), d


def run_with(flow, tmp_path, edit):
    exe, d = flow
    trace = tmp_path / "trace.jsonl"
    with Controller() as ctl:
        s = ctl.start([exe], cwd=d,
                      env=clean_env({"COBUL_TRACE": str(trace)}),
                      stdout=subprocess.PIPE)
        events = edit(s)
        out = s.proc.stdout.read()
        s.wait()
    return events[-1], read_trace(trace)[-1], out


def test_set_only_at_first_stop_is_not_edited(flow, tmp_path):
    def edit(s):
        s.set("WS-N", "3")
        s.set("WS-STEPS", "100")
        return s.run()
    last, traced, out = run_with(flow, tmp_path, edit)
    assert last["ev"] == "prog_exit" and last["edited"] is False
    assert traced["edited"] is False
    assert b"THREE" in out


def test_set_at_a_later_stop_is_edited(flow, tmp_path):
    def edit(s):
        s.run_to("WORK-FIRST")
        s.set("WS-N", "1")
        return s.run()
    last, traced, out = run_with(flow, tmp_path, edit)
    assert last["edited"] is True
    assert traced["edited"] is True
    assert b"ONE" in out


def test_no_set_is_not_edited(flow, tmp_path):
    last, traced, _ = run_with(flow, tmp_path, lambda s: s.run())
    assert last["edited"] is False and traced["edited"] is False


def test_refused_set_does_not_make_a_run_edited(flow, tmp_path):
    def edit(s):
        s.cont()
        with pytest.raises(CobulError):
            s.set("WS-N", "x")
        s.get(all=True)
        s.changes()
        return s.run()
    last, traced, _ = run_with(flow, tmp_path, edit)
    assert last["edited"] is False and traced["edited"] is False


def test_set_at_the_last_stop_is_edited(flow, tmp_path):
    """RETURN-CODE changed at prog_exit: the exit status follows, and the
    trace, which already wrote prog_exit, is marked by the status only."""
    exe, d = flow
    with Controller() as ctl:
        s = ctl.start([exe], cwd=d, env=clean_env(), stdout=subprocess.PIPE)
        s.stops(events=[])
        stop = s.cont()
        assert stop["event"]["ev"] == "prog_exit"
        s.set("RETURN-CODE", "7")
        assert s.cont() is None
        assert s.wait() == 7
