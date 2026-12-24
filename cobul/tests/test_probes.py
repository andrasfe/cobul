"""Probes (-fcobul-probes): for each decision, the statements of its
paragraph that lead to it are compiled again, after the program's own
code, and the runtime runs them with values of its own in a copy that
stopped where the paragraph begins (the "probe" command), then puts the
data items back.  programs/PROBECALC.cbl works a price out from what
was read, in steps, and tests it."""
import json
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import FORK_COBC, compile_prog, own_program

FLAGS = ["-fcobul", "-fcobul-decisions", "-fcobul-code", "-fcobul-probes"]


@pytest.fixture(scope="module")
def calc(tmp_path_factory):
    d = tmp_path_factory.mktemp("probecalc")
    exe = compile_prog(FORK_COBC, own_program("PROBECALC"), d, flags=FLAGS)
    table = json.loads((d / "PROBECALC.cobul.json").read_text())
    return exe, d, table


def stopped_in_work_para(ctl, exe, d, record=b"00100000050100XXAB\n"):
    s = ctl.start([exe], cwd=d, stdin=subprocess.PIPE,
                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    s.proc.stdin.write(record)
    s.proc.stdin.flush()
    s.stops(events=["boundary"], paras=["WORK-PARA"])
    st = s.cont()
    assert st["event"]["to"]["para"] == "WORK-PARA"
    return s


def last(result):
    return result["decisions"][-1]


def test_the_decisions_of_a_paragraph_get_probes(calc):
    _, _, table = calc
    by_line = {d["line"]: d for d in table["decisions"]}
    # the IF after the steps, the IF in its ELSE, the WHEN of the EVALUATE
    for line in (36, 39, 44):
        assert "probe" in by_line[line], by_line[line]
        assert by_line[line]["anchor"] == -1    # from the paragraph's start
    # what leads to the first IF, in order (the DISPLAY is left out of
    # the code, not of the list)
    assert by_line[36]["probe_lines"] == [28, 29, 32, 33, 34, 35]
    # the IF in the ELSE: the IF around it is a test on the way
    assert by_line[39]["probe_lines"] == [28, 29, 32, 33, 34, 35, 36]
    # after the EVALUATE (it does more than change items) the way begins
    # again: at the anchor after it
    anchor = by_line[49]["anchor"]
    assert anchor >= 0 and by_line[49]["probe_lines"] == []
    assert table["anchors"][anchor]["line"] == 43


def test_a_probe_works_the_value_out_as_the_program_does(calc):
    exe, d, table = calc
    probe = next(x["probe"] for x in table["decisions"] if x["line"] == 36)
    with Controller() as ctl:
        s = stopped_in_work_para(ctl, exe, d)
        got = s.probe(probe, [
            [],
            [{"name": "IN-PRICE", "value": "5000.00"},
             {"name": "IN-QTY", "value": "50"},
             {"name": "IN-CODE", "value": "XXZZ"}],
            [{"name": "IN-PRICE", "value": "5000.00"},
             {"name": "IN-QTY", "value": "50"},
             {"name": "IN-CODE", "value": "XXZY"}]])
        # 100.00 x 5 less a tenth: 450.00
        assert last(got[0])["outcome"] is False
        assert last(got[0])["parts"][0]["left"] == "450.00"
        assert last(got[1])["outcome"] is True
        assert last(got[1])["parts"][0]["left"] == "225000.00"
        assert last(got[2])["outcome"] is False
        assert last(got[2])["parts"][1]["left"] == "ZY"
        # the smallest quantity that takes it, out of a thousand tries
        tries = s.probe(probe, [[{"name": "IN-QTY", "value": str(q)},
                                 {"name": "IN-PRICE", "value": "3000.00"},
                                 {"name": "IN-CODE", "value": "AAZZ"}]
                                for q in range(1000)])
        assert next(q for q, r in enumerate(tries) if last(r)["outcome"]) == 46
        s.stops(events=[])
        s.run()
        out, _ = s.proc.communicate(timeout=30)
    # the program goes on as if nothing had been tried
    assert out.decode().split() == ["NET", "00000045000+", "SMALL"]


def test_a_probe_puts_everything_back(calc):
    exe, d, table = calc
    probe = next(x["probe"] for x in table["decisions"] if x["line"] == 39)
    with Controller() as ctl:
        s = stopped_in_work_para(ctl, exe, d)
        before = s.get("WS-COUNT", "WS-GROSS", "IN-QTY", raw=True)
        got = s.probe(probe, [[{"name": "WS-COUNT", "value": "5"}], []])
        # ADD 1 TO WS-COUNT is on the way: 6, then 1
        assert last(got[0])["parts"][0]["left"] == "6"
        assert last(got[1])["parts"][0]["left"] == "1"
        assert s.get("WS-COUNT", "WS-GROSS", "IN-QTY", raw=True) == before
        s.stops(events=[])
        s.run()
        s.proc.communicate(timeout=30)


def test_a_bad_value_is_said_for_its_trial(calc):
    exe, d, table = calc
    with Controller() as ctl:
        s = stopped_in_work_para(ctl, exe, d)
        got = s.probe(0, [[{"name": "NO-SUCH-ITEM", "value": "1"}], []])
        assert "error" in got[0]
        assert got[1]["decisions"]
        s.stops(events=[])
        s.run()
        s.proc.communicate(timeout=30)


def test_a_probe_tells_whether_the_run_still_comes_to_the_decision(calc):
    """The IF in the ELSE: its probe has the IF around it as a test, so a
    trial says whether the run would still come to it."""
    exe, d, table = calc
    probe = next(x["probe"] for x in table["decisions"] if x["line"] == 39)
    outer = next(x["id"] for x in table["decisions"] if x["line"] == 36)
    inner = next(x["id"] for x in table["decisions"] if x["line"] == 39)
    with Controller() as ctl:
        s = stopped_in_work_para(ctl, exe, d)
        got = s.probe(probe, [
            [],
            [{"name": "IN-PRICE", "value": "5000.00"},
             {"name": "IN-QTY", "value": "50"},
             {"name": "IN-CODE", "value": "XXZZ"}]])
        ids = [[x["id"] for x in r["decisions"]] for r in got]
        assert outer in ids[0] and inner in ids[0]
        # the outer IF goes the other way: the inner one is not come to
        assert outer in ids[1] and inner not in ids[1]
        s.stops(events=[])
        s.run()
        s.proc.communicate(timeout=30)


def test_a_probe_from_an_anchor(calc):
    """After the EVALUATE the way begins again: a copy is stopped at the
    anchor after it (a stop only when asked for), and the probe of the
    last IF runs from there."""
    exe, d, table = calc
    dec = next(x for x in table["decisions"] if x["line"] == 49)
    with Controller() as ctl:
        s = ctl.start([exe], cwd=d, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.proc.stdin.write(b"00100000050100XXAB\n")
        s.proc.stdin.flush()
        s.stops(events=["anchor"], anchors=[dec["anchor"]])
        st = s.cont()
        assert st["event"]["ev"] == "anchor"
        assert st["event"]["anchor"] == dec["anchor"]
        got = s.probe(dec["probe"], [[], [{"name": "IN-QTY", "value": "7"}]])
        assert [last(r)["outcome"] for r in got] == [False, True]
        s.stops(events=[])
        s.run()
        out, _ = s.proc.communicate(timeout=30)
    assert out.decode().split() == ["NET", "00000045000+", "SMALL"]


def test_no_anchor_is_a_stop_unless_asked(calc, tmp_path):
    """A run that asks for no anchors has the same events as before."""
    exe, d, _ = calc
    with Controller() as ctl:
        s = ctl.start([exe], cwd=d, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.proc.stdin.write(b"00100000050100XXAB\n")
        s.proc.stdin.flush()
        s.stops(events=["boundary", "decision"])
        events = s.run()
        s.proc.communicate(timeout=30)
    assert not [e for e in events if e["ev"] == "anchor"]


def test_the_compiler_says_what_a_probe_is_given(calc):
    """The items a probe's way reads before it writes them: what was
    read, and a count the way adds to; not what the way works out."""
    _, _, table = calc
    name = {i: f["name"] for i, f in enumerate(table["fields"])}
    by_line = {d["line"]: d for d in table["decisions"]}
    assert [name[i] for i in by_line[36]["probe_inputs"]] == [
        "IN-PRICE", "IN-QTY", "IN-RATE", "IN-CODE", "WS-COUNT"]
    # after the anchor only the last IF's own item
    assert [name[i] for i in by_line[49]["probe_inputs"]] == ["IN-QTY"]


def test_a_probe_puts_back_only_what_it_names_when_told(calc):
    """The compiler lists the storage a probe names (probe_saves); with
    that list the runtime copies and puts back only that, not all the
    program has."""
    exe, d, table = calc
    dec = next(x for x in table["decisions"] if x["line"] == 39)
    assert dec["probe_saves"]
    with Controller() as ctl:
        s = stopped_in_work_para(ctl, exe, d)
        before = s.get("WS-COUNT", "WS-GROSS", "WS-NET", "IN-QTY", raw=True)
        got = s.probe(dec["probe"], [[{"name": "WS-COUNT", "value": "5"}], []],
                      bases=dec["probe_saves"])
        assert last(got[0])["parts"][0]["left"] == "6"
        assert last(got[1])["parts"][0]["left"] == "1"
        assert s.get("WS-COUNT", "WS-GROSS", "WS-NET", "IN-QTY",
                     raw=True) == before
        s.stops(events=[])
        s.run()
        s.proc.communicate(timeout=30)


def test_a_fault_in_a_probe_is_the_trials(tmp_path):
    """programs/PROBEFAULT.cbl: a trial's value makes the probe look far
    outside a table.  The runtime says the trial failed (with the
    signal) and the copy goes on: the next trial works, and the program
    ends as it would have."""
    exe = compile_prog(FORK_COBC, own_program("PROBEFAULT"), tmp_path,
                       flags=FLAGS)
    table = json.loads((tmp_path / "PROBEFAULT.cobul.json").read_text())
    dec = next(x for x in table["decisions"] if x["stmt"] == "IF")
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.proc.stdin.write(b"000000002\n")
        s.proc.stdin.flush()
        s.stops(events=["boundary"], paras=["LOOK-PARA"])
        st = s.cont()
        assert st["event"]["to"]["para"] == "LOOK-PARA"
        got = s.probe(dec["probe"], [
            [{"name": "IN-SHELF", "value": "900000000"}],
            [{"name": "IN-SHELF", "value": "3"}],
            []], bases=dec["probe_saves"])
        assert "signal" in got[0], got[0]
        assert last(got[1])["outcome"] is True
        assert last(got[2])["outcome"] is False
        s.stops(events=[])
        s.run()
        out, _ = s.proc.communicate(timeout=30)
    assert out.decode().split() == ["ANOTHER", "SHELF"]


def test_a_runtime_error_in_a_probe_is_the_trials(tmp_path):
    """programs/PROBEFAULT.cbl with the runtime's own checks (-debug):
    the subscript of a trial is refused by the runtime, which would end
    the process.  In a probe it ends the trial: the copy goes on."""
    exe = compile_prog(FORK_COBC, own_program("PROBEFAULT"), tmp_path,
                       flags=FLAGS + ["-debug"])
    table = json.loads((tmp_path / "PROBEFAULT.cobul.json").read_text())
    dec = next(x for x in table["decisions"] if x["stmt"] == "IF")
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.proc.stdin.write(b"000000002\n")
        s.proc.stdin.flush()
        s.stops(events=["boundary"], paras=["LOOK-PARA"])
        st = s.cont()
        assert st["event"]["to"]["para"] == "LOOK-PARA"
        got = s.probe(dec["probe"], [
            [{"name": "IN-SHELF", "value": "900000000"}],
            [{"name": "IN-SHELF", "value": "3"}],
            []], bases=dec["probe_saves"])
        assert "error" in got[0], got[0]
        assert last(got[1])["outcome"] is True
        assert last(got[2])["outcome"] is False
        s.stops(events=[])
        s.run()
        out, _ = s.proc.communicate(timeout=30)
    assert out.decode().split() == ["ANOTHER", "SHELF"]


def test_a_copy_that_a_signal_ends_says_so(tmp_path):
    """A copy of a run (rerun) that a signal ends tells who asked, with
    its last word: the signal and what it was doing.  (Before, all that
    was seen was a closed connection.)"""
    import os
    import signal
    exe = compile_prog(FORK_COBC, own_program("PROBEFAULT"), tmp_path,
                       flags=FLAGS)
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.proc.stdin.write(b"000000002\n")
        s.proc.stdin.flush()
        s.stops(events=["boundary"], paras=["LOOK-PARA"])
        m = s.mark()
        c = s.rerun(m, then=[{"cmd": "stops", "events": ["boundary"],
                              "paras": ["LOOK-PARA"]},
                             {"cmd": "continue"}])
        stop = c.next_stop()
        assert stop["event"]["to"]["para"] == "LOOK-PARA"
        os.kill(c.hello["pid"], signal.SIGSEGV)
        with pytest.raises(CobulError, match="signal 11 in the run"):
            c.next_stop()
        s.stops(events=[])
        s.run()
        s.proc.communicate(timeout=30)


def wide(d, n):
    """A program with one EVALUATE of n WHENs"""
    whens = "".join(f"             WHEN 'K{i:05d}'\n               ADD 1 TO W-N\n"
                    for i in range(n))
    src = d / f"WIDE{n}.cbl"
    src.write_text(f"""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. WIDE{n}.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 W-KEY PIC X(6).
       01 W-N PIC 9(6) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-P.
           ACCEPT W-KEY.
           EVALUATE W-KEY
{whens}           END-EVALUATE.
           STOP RUN.
""")
    return src


def test_ways_that_begin_alike_are_there_once(tmp_path):
    """The way to the last WHEN of an EVALUATE goes through all the
    others.  With each way written out by itself the code of the probes
    grew with the square of the WHENs: some hundreds of them made half a
    gigabyte of C, and a function that needed more stack than there is,
    so that the program ended before its first statement."""
    size = {}
    for n in (100, 400):
        src = wide(tmp_path, n)
        r = subprocess.run([str(FORK_COBC), "-x", "-std=ibm", *FLAGS, "-C",
                            src.name], cwd=tmp_path, capture_output=True)
        assert r.returncode == 0, r.stderr
        size[n] = (tmp_path / f"WIDE{n}.c").stat().st_size
    assert size[400] < 6 * size[100], size
    # ... and each still reports the whole of its way, and no more
    exe = compile_prog(FORK_COBC, wide(tmp_path, 100), tmp_path, flags=FLAGS)
    table = json.loads((tmp_path / "WIDE100.cobul.json").read_text())
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.proc.stdin.write(b"K00099\n")
        s.proc.stdin.flush()
        s.stops(events=["decision"])
        s.cont()
        for k in (0, 57, 99):
            got = s.probe(table["decisions"][k]["probe"], [
                [{"name": "W-KEY", "value": f"K{k:05d}"}],
                [{"name": "W-KEY", "value": "K00003"}],
                [{"name": "W-KEY", "value": "NONE"}]])
            ways = [[(x["id"], x["outcome"]) for x in g["decisions"]]
                    for g in got]
            assert ways[0] == [(i, i == k) for i in range(k + 1)]
            assert ways[1] == [(i, i == 3) for i in range(min(k, 3) + 1)]
            assert ways[2] == [(i, False) for i in range(k + 1)]
        s.stops(events=[])
        s.run()
        s.proc.communicate(timeout=30)


def test_a_program_that_ends_before_it_begins_is_told(tmp_path):
    """Not "it did not connect" after half a minute"""
    exe = tmp_path / "gone.sh"
    exe.write_text("#!/bin/sh\nkill -SEGV $$\n")
    exe.chmod(0o755)
    with Controller() as ctl:
        with pytest.raises(CobulError, match="ended by signal 11"):
            ctl.start([exe], cwd=tmp_path, timeout=10)
