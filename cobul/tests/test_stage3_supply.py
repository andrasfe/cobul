"""Stage 3: the controller supplies the results of external operations
(SPEC.md section 11)."""
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import (CARDDEMO_DIR, FORK_COBC, STOCK_COBC, build_cobul,
                    carddemo_includes, clean_env, compile_prog, dir_files,
                    own_program, read_trace, run)


def start(ctl, exe, cwd, env=None):
    return ctl.start([exe], cwd=cwd, env=clean_env(env),
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def drive(session, answer):
    """Run to the end.  At each external_pending stop, answer(event) gives
    the result to supply, or None to let the operation happen.  Returns
    the other events that were stops."""
    seen = []
    stop = session.stop
    while stop is not None:
        e = stop["event"]
        if e["ev"] == "external_pending":
            result = answer(e)
            stop = session.cont() if result is None \
                else session.supply(**result)
        else:
            seen.append(e)
            stop = session.cont()
    return seen


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    d = tmp_path_factory.mktemp("files")
    return (build_cobul(own_program("FILES"), d / "f"),
            compile_prog(STOCK_COBC, own_program("FILES"), d / "s"))


def test_feeding_the_records_of_a_real_file(files, tmp_path):
    """The spec's test: a controller that feeds the records of a real
    file, one per READ, gets the same output as the program reading that
    file itself."""
    fork, stock = files
    (tmp_path / "s").mkdir()
    (tmp_path / "f").mkdir()
    env = {"COBUL_TEST_ENV": "abc"}
    want = run([stock], cwd=tmp_path / "s", env=clean_env(env))

    def answer(e):
        # everything really happens, except reading IN-FILE
        if e["op"] == "file" and e["file"] == "IN-FILE" and e["stmt"] == "READ":
            if not hasattr(answer, "lines"):
                answer.lines = (tmp_path / "f" / "files.out") \
                    .read_text().splitlines()
            if answer.lines:
                return {"status": "00", "record": answer.lines.pop(0)}
            return {"status": "10"}
        return None

    with Controller() as ctl:
        s = start(ctl, fork, tmp_path / "f", env)
        s.stops(events=["external_pending"])
        seen = drive(s, answer)
        out, err = s.proc.communicate()
    assert (s.proc.returncode, out, err) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f") == dir_files(tmp_path / "s")
    assert seen[-1]["ev"] == "prog_exit" and seen[-1]["edited"] is False


def test_run_without_any_file(files, tmp_path):
    """Every external operation supplied: no file is opened or written."""
    fork, _ = files
    trace = tmp_path / "trace.jsonl"
    records = ["ALPHA", "BETA", "GAMMA", "DELTA"]

    def answer(e):
        if e["op"] == "accept":
            return {"value": "991231" if e["source"] == "DATE" else "SUPPLIED"}
        if e["stmt"] == "READ":
            return {"status": "00", "record": records.pop(0)} if records \
                else {"status": "10"}
        return {"status": "00"}

    with Controller() as ctl:
        s = start(ctl, fork, tmp_path, {"COBUL_TRACE": str(trace)})
        s.stops(events=["external_pending"])
        seen = drive(s, answer)
        out, err = s.proc.communicate()
    assert out == (b"ENV=SUPPLIED  \nREAD ALPHA     \nREAD BETA      \n"
                   b"READ GAMMA     \nREAD DELTA     \n"
                   b"COUNT=004 STATUS=00\n")
    assert (s.proc.returncode, err) == (0, b"")
    assert [p.name for p in tmp_path.iterdir()] == ["trace.jsonl"]
    # supplying results does not make the run edited
    assert seen[-1]["edited"] is False
    ext = [e for e in read_trace(trace) if e["ev"] == "external"]
    assert len(ext) == 14 and all(e["supplied"] is True for e in ext)
    assert ext[0]["value"] == "991231"
    assert [e["record"] for e in ext if e.get("stmt") == "READ"
            and "record" in e] == ["ALPHA", "BETA", "GAMMA", "DELTA"]
    # pending stops are not events of the trace
    assert not [e for e in read_trace(trace)
                if e["ev"] == "external_pending"]


def test_supplied_status_reaches_the_program(files, tmp_path):
    fork, _ = files
    with Controller() as ctl:
        s = start(ctl, fork, tmp_path)
        s.stops(events=["external_pending"])
        stop = s.cont()
        while stop["event"].get("stmt") != "OPEN":
            stop = s.cont()
        assert stop["event"] == {
            "ev": "external_pending", "prog": "FILES", "src": "FILES.cbl",
            "op": "file", "at": {"para": "MAIN-PARA", "line": 35},
            "file": "OUT-FILE", "stmt": "OPEN"}
        with pytest.raises(CobulError, match="two digits"):
            s.supply(status="OK")
        with pytest.raises(CobulError, match="two digits"):
            s.supply(record="X")
        s.supply(status="35")
        assert s.value("WS-OUT-STATUS") == "35"
        with pytest.raises(CobulError, match="only for an external_pending"):
            s.stops(events=[])
            s.run_to("READ-ONE")
            s.supply(status="00")
        s.kill()


def test_pending_stops_do_not_end_finish_or_run_to(files, tmp_path):
    fork, _ = files
    with Controller() as ctl:
        s = start(ctl, fork, tmp_path)
        s.stops(events=["external_pending"])
        stop = s.run_to("WRITE-ONE")
        while stop["event"]["ev"] == "external_pending":
            stop = s.supply(value="1") if stop["event"]["op"] == "accept" \
                else s.supply(status="00")
        assert stop["event"]["to"]["para"] == "WRITE-ONE"
        stop = s.finish()
        assert stop["event"]["stmt"] == "WRITE"
        stop = s.supply(status="00")
        assert (stop["event"]["ev"], stop["event"]["kind"]) == \
            ("boundary", "return")
        s.kill()


def test_supply_makes_reruns_safe_for_file_paragraphs(files, tmp_path):
    fork, _ = files
    with Controller() as ctl:
        s = start(ctl, fork, tmp_path)
        s.stops(events=["boundary"], paras=["READ-ONE"])
        s.cont()                                   # the first READ-ONE
        m = s.mark()
        results = []
        for record, status in [("FIRST", "00"), ("OTHER", "00"), (None, "10")]:
            copy = s.rerun(m)
            copy.stops(events=["external_pending"])
            stop = copy.finish()
            assert stop["event"]["stmt"] == "READ"
            end = copy.supply(status=status, record=record)
            assert end["event"]["kind"] == "return"
            results.append({f["name"]: f["value"] for f in copy.changes()})
            copy.drop()
        s.drop(m)
        s.stops(events=[], paras=[])
        s.run()
        out, _ = s.proc.communicate()
    assert results == [
        {"IN-REC": "FIRST     ", "WS-COUNT": "1"},
        {"IN-REC": "OTHER     ", "WS-COUNT": "1"},
        {"WS-IN-STATUS": "10", "WS-EOF": "Y"}]
    assert out.endswith(b"COUNT=003 STATUS=00\n")


def test_supply_call_results(tmp_path):
    exe = build_cobul(own_program("CALLS"), tmp_path)
    with Controller() as ctl:
        s = start(ctl, exe, tmp_path)
        s.stops(events=["external_pending", "external"])
        stop = s.cont()
        assert stop["event"]["name"] == "CALLEE"
        assert stop["event"]["args"] == ["12.50", "0"]
        # a COBOL program can be replaced as well
        stop = s.supply(args=[None, "77"], return_code=3)
        e = stop["event"]
        assert (e["ev"], e["supplied"], e["return_code"]) == \
            ("external", True, 3)
        assert e["args"] == [{"before": "12.50", "after": "12.50"},
                             {"before": "0", "after": "77"}]
        stop = s.cont()
        assert stop["event"]["name"] == "C$TOUPPER"
        with pytest.raises(CobulError, match="no ON EXCEPTION"):
            s.supply(exception=True)
        # the second argument is BY VALUE 5: a literal is left alone
        done = s.supply(args=["WORLD", "9"])
        assert done["event"]["args"] == [
            {"before": "hello", "after": "WORLD"},
            {"before": "5", "after": "5"}]
        stop = s.cont()
        assert stop["event"]["name"] == "NOSUCHPG"
        stop = s.supply(exception=True)
        assert stop["event"]["exception"] is True
        s.stops(events=[])
        s.run()
        out, _ = s.proc.communicate()
    assert out == (b"RESULT=077 RC=+000000003\nTEXT=WORLD\n"
                   b"NO SUCH PROGRAM\nRESULT=026\n")


# ------------------------------------------------------------ CardDemo

@pytest.fixture(scope="module")
def cbact01c(tmp_path_factory):
    """CBACT01C built with stock and with cobul, its indexed input file
    loaded from CardDemo's sample data, and a stand-in for the assembler
    routine it calls."""
    d = tmp_path_factory.mktemp("cbact01c")
    src = CARDDEMO_DIR / "cbl" / "CBACT01C.cbl"
    data = CARDDEMO_DIR / "data" / "ASCII" / "acctdata.txt"
    loader = compile_prog(STOCK_COBC, own_program("LOADACCT"), d)
    compile_prog(STOCK_COBC, own_program("COBDATFT"), d, exe=False)
    r = run([loader], cwd=d, env=clean_env({"DD_INFILE": str(data),
                                            "DD_ACCTFILE": str(d / "acct.idx")}))
    assert r.out == b"LOADED 00050\n"
    stock = compile_prog(STOCK_COBC, src, d / "stock",
                         includes=carddemo_includes())
    fork = compile_prog(FORK_COBC, src, d / "fork", flags=["-fcobul"],
                        includes=carddemo_includes())
    return {"dir": d, "stock": stock, "fork": fork,
            "records": data.read_text().splitlines()}


def carddemo_env(cb, rundir, extra=None):
    rundir.mkdir(parents=True, exist_ok=True)
    env = {"DD_ACCTFILE": str(cb["dir"] / "acct.idx"),
           "DD_OUTFILE": str(rundir / "out.dat"),
           "DD_ARRYFILE": str(rundir / "arry.dat"),
           "DD_VBRCFILE": str(rundir / "vbrc.dat"),
           "COB_LIBRARY_PATH": str(cb["dir"])}
    env.update(extra or {})
    return clean_env(env)


def test_carddemo_real_run_matches_stock(cbact01c, tmp_path):
    """T2 on a realistic program with files: CBACT01C reads its indexed
    file and writes three files, the same under stock and under cobul
    (plain, traced, and under a controller)."""
    cb = cbact01c
    want = run([cb["stock"]], cwd=tmp_path,
               env=carddemo_env(cb, tmp_path / "s"))
    assert want.rc == 0 and want.out.count(b"\n") == 752
    want_files = dir_files(tmp_path / "s")
    assert len(want_files) == 3

    got = run([cb["fork"]], cwd=tmp_path, env=carddemo_env(cb, tmp_path / "f1"))
    assert (got.rc, got.out, got.err) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f1") == want_files

    trace = tmp_path / "trace.jsonl"
    got = run([cb["fork"]], cwd=tmp_path,
              env=carddemo_env(cb, tmp_path / "f2",
                               {"COBUL_TRACE": str(trace)}))
    assert (got.rc, got.out, got.err) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f2") == want_files
    events = read_trace(trace)
    reads = [e for e in events if e.get("stmt") == "READ"]
    assert len(reads) == 51 and reads[-1]["status"] == "10"
    assert reads[0]["record"] == cb["records"][0]

    with Controller() as ctl:
        s = ctl.start([cb["fork"]], cwd=tmp_path,
                      env=carddemo_env(cb, tmp_path / "f3"),
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        stops = s.run()
        out, err = s.proc.communicate()
    assert (s.proc.returncode, out, err) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f3") == want_files
    assert stops == [e for e in events if e["ev"] != "external"]


def test_carddemo_with_every_file_operation_supplied(cbact01c, tmp_path):
    """CBACT01C with no file present and no routine to call: the
    controller supplies every file operation and the CALL.  Its output is
    that of the real run, and the records it would have written are the
    records the real run wrote."""
    cb = cbact01c
    want = run([cb["stock"]], cwd=tmp_path,
               env=carddemo_env(cb, tmp_path / "s"))
    records = list(cb["records"])
    written = {"OUT-FILE": b"", "ARRY-FILE": b"", "VBRC-FILE": []}

    def answer(e):
        if e["op"] == "call":
            assert e["name"] == "COBDATFT"
            return {}                       # arguments unchanged
        if e["stmt"] == "READ":
            return {"status": "00", "record": records.pop(0)} if records \
                else {"status": "10"}
        return {"status": "00"}

    (tmp_path / "empty").mkdir()
    with Controller() as ctl:
        s = ctl.start([cb["fork"]], cwd=tmp_path / "empty",
                      env=clean_env(), stdout=subprocess.PIPE,
                      stderr=subprocess.PIPE)
        s.stops(events=["external_pending", "external"])
        for e in drive(s, answer):
            if e["ev"] == "external":
                assert e["supplied"] is True
                if e.get("stmt") == "WRITE":
                    rec = e["record"].encode("latin-1")
                    if e["file"] == "VBRC-FILE":
                        written[e["file"]].append(rec)
                    else:
                        written[e["file"]] += rec
        out, err = s.proc.communicate()
    assert (s.proc.returncode, out) == (want.rc, want.out)
    assert err == b""                       # no file was open at the end
    assert list((tmp_path / "empty").iterdir()) == []
    real = dir_files(tmp_path / "s")
    assert written["OUT-FILE"] == real["out.dat"]
    assert written["ARRY-FILE"] == real["arry.dat"]
    # the variable-length file holds each record after a 4-byte header
    blob, pos = real["vbrc.dat"], 0
    for rec in written["VBRC-FILE"]:
        size = int.from_bytes(blob[pos:pos + 2], "big")
        assert blob[pos + 4:pos + 4 + size] == rec[:size]
        pos += 4 + size
    assert pos == len(blob) and len(written["VBRC-FILE"]) == 100
