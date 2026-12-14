"""Stage 2: rerunning a paragraph from a mark (SPEC.md section 11).

The three tests the spec names, on the 58 small and 13 control-flow
programs, and the rules around copies.
"""
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import (STOCK_COBC, build_cobul, clean_env, compile_prog,
                    dir_files, flow_programs, own_program, run,
                    small_programs)

PROGRAMS = small_programs() + flow_programs()
MAX_MARKS = 6       # marks per program in the sweeps below


def start(ctl, exe, cwd, **kw):
    return ctl.start([exe], cwd=cwd, env=clean_env(),
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)


def is_entry(stop):
    """A stop at which a paragraph is about to run."""
    e = stop["event"]
    return e["ev"] == "prog_enter" or (
        e["ev"] == "boundary" and e["kind"] == "perform")


def state(session):
    return [(f["name"], f.get("hex")) for f in session.get(all=True, raw=True)]


def strip(stop):
    """A stop without its number, which differs between sessions."""
    return None if stop is None else stop["event"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("stage2")
    out = {}
    for src in PROGRAMS:
        stock = compile_prog(STOCK_COBC, src, root / "stock" / src.stem)
        fork = build_cobul(src, root / "fork" / src.stem)
        out[src.stem] = (stock, fork)
    return out


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_original_untouched(src, built, tmp_path):
    """Marking and rerunning paragraphs leaves the original run's output,
    exit status and files as the stock build's."""
    stock, fork = built[src.stem]
    (tmp_path / "s").mkdir()
    (tmp_path / "f").mkdir()
    want = run([stock], cwd=tmp_path / "s")
    with Controller() as ctl:
        s = start(ctl, fork, tmp_path / "f")
        marks = 0
        while s.stop is not None:
            if is_entry(s.stop) and marks < MAX_MARKS:
                marks += 1
                m = s.mark()
                copy = s.rerun(m, stdout=str(tmp_path / "copy.out"))
                assert copy.hello["copy"] == {"mark": m, "of": s.proc.pid}
                assert strip(copy.stop) == strip(s.stop)
                copy.finish()
                copy.changes()
                copy.drop()
                s.drop(m)
            last = s.stop
            s.cont()
        out, err = s.proc.communicate(timeout=60)
        assert (s.proc.returncode, out, err) == (want.rc, want.out, want.err)
    assert marks >= 1
    assert last["event"]["edited"] is False
    assert dir_files(tmp_path / "f") == dir_files(tmp_path / "s")


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_same_start_every_time(src, built, tmp_path):
    """Two copies from one mark, given the same sets, report identical
    changes."""
    _, fork = built[src.stem]
    with Controller() as ctl:
        s = start(ctl, fork, tmp_path)
        marks = 0
        while s.stop is not None and marks < MAX_MARKS:
            if is_entry(s.stop):
                marks += 1
                m = s.mark()
                # change the first two numeric fields the program has
                targets = [f["name"] for f in s.get(all=True)
                           if f["name"] != "RETURN-CODE" and "(" not in f["name"]
                           and f["value"] is not None
                           and f["value"].lstrip("-").replace(".", "").isdigit()
                           ][:2]
                results = []
                for _ in range(2):
                    copy = s.rerun(m)
                    for t in targets:
                        try:
                            copy.set(t, "1")
                        except CobulError:
                            pass
                    end = copy.finish()
                    results.append((strip(end), copy.changes(raw=True),
                                    state(copy)))
                    copy.drop()
                assert results[0] == results[1]
                s.drop(m)
            s.cont()
        s.kill()
    assert marks >= 1


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_agrees_with_the_real_run(src, built, tmp_path):
    """A copy with no sets, run with finish, ends in the same state the
    original run has at the same boundary."""
    _, fork = built[src.stem]
    with Controller() as ctl:
        s = start(ctl, fork, tmp_path)
        marks = 0
        while s.stop is not None:
            if is_entry(s.stop) and marks < MAX_MARKS:
                marks += 1
                m = s.mark()
                copy = s.rerun(m)
                copy_end = copy.finish()
                copy_state = state(copy)
                copy.drop()
                s.drop(m)
                real_end = s.finish()
                assert strip(copy_end) is not None
                # the copy is an edited run by definition; the event is
                # otherwise the same
                a, b = dict(strip(copy_end)), dict(strip(real_end))
                a.pop("edited", None)
                b.pop("edited", None)
                assert a == b
                assert copy_state == state(s)
            else:
                s.cont()
        assert s.wait() is not None
    assert marks >= 1


# ---------------------------------------------------------------- rules

@pytest.fixture(scope="module")
def flow(tmp_path_factory):
    d = tmp_path_factory.mktemp("flow")
    return build_cobul(own_program("FLOW"), d), d


def test_copy_output_goes_to_its_own_files(flow, tmp_path):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        m = s.mark()
        copy = s.rerun(m, stdout=str(tmp_path / "c.out"),
                       stderr=str(tmp_path / "c.err"))
        copy.set("WS-N", "3")
        events = copy.run()
        assert events[-1]["how"] == "end_of_program"
        assert events[-1]["edited"] is True
        assert copy.ended
        s.drop(m)
        s.run()
        out, _ = s.proc.communicate()
    assert out == b"TWO STEPS=023\n"
    assert (tmp_path / "c.out").read_bytes() == b"SKIPPED\nTHREE\n"
    assert (tmp_path / "c.err").read_bytes() == b""


def test_finish_definitions(flow):
    """When a paragraph has ended (spec section 11)."""
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        # entered by PERFORM: the return that closes that PERFORM; the
        # paragraphs it performs, and their returns, do not end it
        s.run_to("WORK-FIRST")
        end = s.finish()["event"]
        assert (end["kind"], end["to"]["para"], end["depth"]) == \
            ("return", "MAIN-START", 0)
        # PERFORM A THRU C left by GO TO inside the range: still the return
        s.run_to("RANGE-A")
        end = s.finish()["event"]
        assert (end["kind"], end["from"]["para"]) == ("return", "RANGE-C")
        s.run()
    with Controller() as ctl:
        s = start(ctl, exe, d)
        # not entered by PERFORM: the fall_through or goto that leaves it
        end = s.finish()["event"]
        assert (end["kind"], end["to"]["para"]) == ("fall_through", "MAIN-START")
        end = s.finish()["event"]
        assert (end["kind"], end["to"]["para"]) == ("goto", "TWO")
        # the program ends inside the paragraph: prog_exit
        end = s.finish()["event"]
        assert end["ev"] == "prog_exit"
        with pytest.raises(CobulError, match="nothing to finish"):
            s.finish()
        s.cont()


def test_copy_can_be_marked(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        m = s.mark()
        copy = s.rerun(m)
        copy.run_to("WORK-INNER")
        m2 = copy.mark()
        grand = copy.rerun(m2)
        assert grand.hello["copy"]["of"] == copy.hello["pid"]
        assert strip(grand.stop) == strip(copy.stop)
        grand.set("WS-STEPS", "500")
        grand.finish()
        assert grand.value("WS-STEPS") == "510"
        assert copy.value("WS-STEPS") == "2"
        assert s.value("WS-STEPS") == "0"
        grand.drop()
        copy.drop(m2)
        copy.drop()
        s.drop(m)
        s.run()
        assert s.wait() == 0


def test_mark_survives_copies_that_end_badly(tmp_path):
    exe = build_cobul(own_program("ENDS"), tmp_path)
    with Controller() as ctl:
        s = start(ctl, exe, tmp_path)
        m = s.mark()
        # a copy that abends
        copy = s.rerun(m, stderr=str(tmp_path / "abend.err"))
        copy.set("WS-MODE", "3")
        events = copy.run()
        assert events[-1]["how"] == "abend"
        assert b"NOSUCHPROGRAM" in (tmp_path / "abend.err").read_bytes()
        # a copy that reaches its event limit
        copy = s.rerun(m, max_events=1)
        assert copy.cont()["event"]["kind"] == "goto"
        assert copy.cont() is None
        # a copy that stops the program
        copy = s.rerun(m)
        copy.set("WS-MODE", "2")
        assert copy.run()[-1]["how"] == "stop_run"
        # the mark is still there
        copy = s.rerun(m)
        assert copy.value("WS-MODE") == "0"
        copy.drop()
        s.drop(m)
        with pytest.raises(CobulError, match="mark"):
            s.rerun(m)
        s.run()
        out, err = s.proc.communicate()
    assert (s.proc.returncode, out, err) == (0, b"LAST\n", b"")


def test_file_operation_ends_a_copy(tmp_path):
    exe = build_cobul(own_program("FILES"), tmp_path / "f")
    stock = compile_prog(STOCK_COBC, own_program("FILES"), tmp_path / "s")
    want = run([stock], cwd=tmp_path / "s")
    with Controller() as ctl:
        s = start(ctl, exe, tmp_path / "f")
        m = s.mark()
        copy = s.rerun(m)
        events = copy.run()
        last = events[-1]
        assert (last["ev"], last["how"]) == ("prog_exit", "blocked_io")
        assert last["from"] == {"para": "MAIN-PARA", "line": 35}   # the OPEN
        assert copy.ended
        # a copy stopped in the middle of the original's file work
        s.stops(events=["boundary"], paras=["READ-ONE"])
        s.cont()
        m2 = s.mark()
        copy = s.rerun(m2)
        assert copy.run()[-1]["how"] == "blocked_io"
        s.stops(events=[], paras=[])
        s.run()
        out, err = s.proc.communicate()
    assert (s.proc.returncode, out, err) == (want.rc, want.out, want.err)
    assert (tmp_path / "f" / "files.out").read_bytes() == \
        (tmp_path / "s" / "files.out").read_bytes()


def test_copy_may_be_allowed_real_file_operations(tmp_path):
    exe = build_cobul(own_program("FILES"), tmp_path)
    with Controller() as ctl:
        s = start(ctl, exe, tmp_path)
        m = s.mark()
        copy = s.rerun(m, allow_io=True, stdout=str(tmp_path / "c.out"))
        assert copy.run()[-1]["how"] == "stop_run"
        s.kill()
    assert b"COUNT=003" in (tmp_path / "c.out").read_bytes()


def test_drop_rules(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        with pytest.raises(CobulError, match="original run"):
            s.cmd("drop")
        with pytest.raises(CobulError, match="no such mark"):
            s.drop(99)
        m = s.mark()
        copy = s.rerun(m)
        with pytest.raises(CobulError, match="no such mark"):
            copy.drop(m)            # the mark belongs to the original
        copy.drop()
        s.run()                     # marks are released when the run ends
        assert s.wait() == 0
