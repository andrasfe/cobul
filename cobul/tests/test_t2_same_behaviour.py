"""T2: a program compiled with -fcobul behaves like the stock build.

Same standard output, error output, exit status and files written:
* with no COBUL_ variable set,
* with tracing on.
(The third way, under a controller, is in test_controller.py.)
"""
import pytest

from common import (FORK_COBC, STOCK_COBC, clean_env, compile_prog, dir_files,
                    flow_programs, read_trace, run, small_programs)

PROGRAMS = small_programs() + flow_programs()


def run_in(exe, rundir, env=None):
    rundir.mkdir(parents=True, exist_ok=True)
    r = run([exe], cwd=rundir, env=env)
    return (r.rc, r.out, r.err, dir_files(rundir, ignore=("trace.jsonl",)))


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Both builds of every program, made once."""
    root = tmp_path_factory.mktemp("t2")
    out = {}
    for src in PROGRAMS:
        stock = compile_prog(STOCK_COBC, src, root / "stock" / src.stem)
        fork = compile_prog(FORK_COBC, src, root / "fork" / src.stem,
                            flags=["-fcobul"])
        out[src.stem] = (stock, fork)
    return out


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_t2_no_variables(src, built, tmp_path):
    stock, fork = built[src.stem]
    assert run_in(fork, tmp_path / "f") == run_in(stock, tmp_path / "s")


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_t2_tracing(src, built, tmp_path):
    stock, fork = built[src.stem]
    trace = tmp_path / "f" / "trace.jsonl"
    got = run_in(fork, tmp_path / "f",
                 env=clean_env({"COBUL_TRACE": str(trace)}))
    assert got == run_in(stock, tmp_path / "s")
    events = read_trace(trace)
    assert events[0]["ev"] == "prog_enter"
    assert events[-1]["ev"] == "prog_exit"
    assert events[-1]["edited"] is False
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_t2_tracing_with_state(src, built, tmp_path):
    stock, fork = built[src.stem]
    trace = tmp_path / "f" / "trace.jsonl"
    got = run_in(fork, tmp_path / "f",
                 env=clean_env({"COBUL_TRACE": str(trace),
                                "COBUL_TRACE_STATE": "changes"}))
    assert got == run_in(stock, tmp_path / "s")
    for e in read_trace(trace):
        if e["ev"] == "boundary":
            assert isinstance(e["changes"], list)
