"""T2 on realistic programs with files (SPEC.md section 10).

Four CardDemo batch programs can be run as they are: each reads one
indexed file, which is loaded here from CardDemo's sample data.  Under
cobul they give the stock build's output, exit status and files: with no
variable set, traced, and under a controller.

The other batch programs need several files and JCL set-up, or are
subprograms; they are compiled and checked (T1, T5) but not run.
"""
import subprocess

import pytest

from cobulctl import Controller
from common import (CARDDEMO_RUNS, carddemo_env, carddemo_setup, dir_files,
                    read_trace, run)


@pytest.fixture(scope="module", params=sorted(CARDDEMO_RUNS))
def cb(request, tmp_path_factory):
    return carddemo_setup(request.param,
                          tmp_path_factory.mktemp(request.param))


def test_carddemo_real_run_matches_stock(cb, tmp_path):
    want = run([cb["stock"]], cwd=tmp_path,
               env=carddemo_env(cb, tmp_path / "s"))
    assert want.rc == 0
    assert want.out.count(b"\n") > len(cb["records"])
    want_files = dir_files(tmp_path / "s")
    assert len(want_files) == len(cb["outputs"])

    # no variable set
    got = run([cb["fork"]], cwd=tmp_path, env=carddemo_env(cb, tmp_path / "f1"))
    assert (got.rc, got.out, got.err) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f1") == want_files

    # traced
    trace = tmp_path / "trace.jsonl"
    got = run([cb["fork"]], cwd=tmp_path,
              env=carddemo_env(cb, tmp_path / "f2",
                               {"COBUL_TRACE": str(trace)}))
    assert (got.rc, got.out, got.err) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f2") == want_files
    events = read_trace(trace)
    reads = [e for e in events if e.get("stmt") == "READ"]
    assert len(reads) == len(cb["records"]) + 1
    assert reads[-1]["status"] == "10"
    assert [e["record"] for e in reads[:-1]] == cb["records"]
    assert events[-1]["ev"] == "prog_exit" and events[-1]["edited"] is False

    # under a controller that continues at every stop
    with Controller() as ctl:
        s = ctl.start([cb["fork"]], cwd=tmp_path,
                      env=carddemo_env(cb, tmp_path / "f3"),
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stops = s.run()
        out, err = s.proc.communicate()
    assert (s.proc.returncode, out, err) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f3") == want_files
    assert stops == [e for e in events if e["ev"] != "external"]


def test_carddemo_changes_follow_the_records(cb, tmp_path):
    """Stopping at each paragraph that reads the file, `changes` shows the
    record that was read: the way a test generator follows state."""
    with Controller() as ctl:
        s = ctl.start([cb["fork"]], cwd=tmp_path,
                      env=carddemo_env(cb, tmp_path / "f"),
                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        s.stops(events=["external"])
        seen = 0
        while s.cont() is not None:
            e = s.stop["event"]
            if e["ev"] == "external" and e.get("stmt") == "READ" \
                    and e["status"] == "00":
                changed = {f["name"] for f in s.changes()}
                assert changed, "a READ changed nothing"
                seen += 1
        assert seen == len(cb["records"])
