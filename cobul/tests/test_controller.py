"""The controller connection (SPEC.md section 8) and T2's third way."""
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import (FORK_COBC, STOCK_COBC, build_cobul, clean_env,
                    compile_prog, dir_files, flow_programs, own_program,
                    read_trace, run, small_programs)

PROGRAMS = small_programs() + flow_programs()


def start(ctl, exe, cwd, **kw):
    return ctl.start([exe], cwd=cwd, env=clean_env(kw.pop("env", None)),
                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)


def finish(session):
    out, err = session.proc.communicate(timeout=60)
    return session.proc.returncode, out, err


@pytest.mark.parametrize("src", PROGRAMS, ids=lambda p: p.stem)
def test_t2_under_controller(src, tmp_path):
    """Continue at every stop: same output, status and files as stock, and
    the stops are exactly the events a traced run records."""
    stock = compile_prog(STOCK_COBC, src, tmp_path / "s")
    fork = build_cobul(src, tmp_path / "f")
    want = run([stock], cwd=tmp_path / "s")
    trace = tmp_path / "trace.jsonl"
    run([fork], cwd=tmp_path / "f", env=clean_env({"COBUL_TRACE": str(trace)}))
    before = dir_files(tmp_path / "f")

    with Controller() as ctl:
        s = start(ctl, fork, tmp_path / "f")
        assert s.hello["prog"] == s.stop["event"]["prog"]
        events = s.run()
        assert finish(s) == (want.rc, want.out, want.err)
    assert dir_files(tmp_path / "f") == before
    assert events == read_trace(trace)
    assert events[-1]["edited"] is False


@pytest.fixture(scope="module")
def flow(tmp_path_factory):
    d = tmp_path_factory.mktemp("flow")
    return build_cobul(own_program("FLOW"), d), d


@pytest.fixture(scope="module")
def types(tmp_path_factory):
    d = tmp_path_factory.mktemp("types")
    return build_cobul(own_program("TYPES"), d), d


def test_hello_names_the_field_table(types):
    exe, d = types
    with Controller() as ctl:
        s = start(ctl, exe, d)
        assert s.hello["hello"] == 1
        assert s.hello["prog"] == "TYPES"
        assert s.hello["pid"] == s.proc.pid
        assert s.hello["fields"] == str((d / "TYPES.cobul.json").resolve())
        assert s.stop["stop"] == 1
        assert s.stop["event"]["ev"] == "prog_enter"
        s.run()


def test_stops_by_event_type(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.stops(events=["prog_exit"])
        events = s.run()
        # the main program's start and end are always stops
        assert [e["ev"] for e in events] == ["prog_enter", "prog_exit"]


def test_stops_by_paragraph_pattern(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.stops(events=["boundary"], paras=["WORK-*", "two"])
        events = s.run()
        got = [(e["kind"], e["to"]["para"]) for e in events
               if e["ev"] == "boundary"]
        assert got == [("perform", "WORK-FIRST"), ("perform", "WORK-INNER"),
                       ("return", "WORK-FIRST"),
                       ("fall_through", "WORK-SECOND"),
                       ("fall_through", "WORK-INNER"), ("goto", "TWO")]


def test_run_to(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        stop = s.run_to("RANGE-C")
        assert stop["event"]["kind"] == "goto"
        assert stop["event"]["to"]["para"] == "RANGE-C"
        assert stop["stop"] == 2
        # a paragraph the run never enters: the run goes on to its end
        stop = s.run_to("MAIN-NEVER")
        assert stop["event"]["ev"] == "prog_exit"
        assert s.cont() is None


def test_open_performs(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.stops(open_performs=True)
        stop = s.run_to("WORK-INNER")
        assert stop["event"]["depth"] == 2
        assert stop["event"]["open_performs"] == [
            {"ends_at": "WORK-INNER",
             "returns_to": {"para": "WORK-FIRST", "line": 21}},
            {"ends_at": "WORK",
             "returns_to": {"para": "MAIN-START", "line": 13}}]
        assert s.performs() == stop["event"]["open_performs"]
        s.run()


def test_get_by_name_id_and_qualifier(types):
    exe, d = types
    with Controller() as ctl:
        s = start(ctl, exe, d)
        assert s.get("T-ODO-N") == [{"name": "T-ODO-N",
                                     "id": s.get("T-ODO-N")[0]["id"],
                                     "value": "2"}]
        fid = s.get("T-FLAG")[0]["id"]
        assert s.get(fid)[0]["name"] == "T-FLAG"
        assert s.get(f"#{fid}", raw=True)[0]["hex"] == "4E"
        # lower case and qualified names
        assert s.value("t-flag") == "N"
        assert s.value("T-DUP OF T-INNER") == "D2"
        assert s.value("T-SAME.T-INNER.T-DUP") == "D2"
        with pytest.raises(CobulError, match="names 2 fields"):
            s.get("T-DUP")
        with pytest.raises(CobulError, match="no field"):
            s.get("NO-SUCH-FIELD")
        with pytest.raises(CobulError, match="condition name"):
            s.get("T-FLAG-YES")
        s.run()


def test_get_table_elements(types):
    exe, d = types
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.set("T-CELL(2,3)", "42")
        assert s.value("T-CELL(2,3)") == "42"
        assert s.value("T-CELL(2 3)") == "42"
        cells = s.get("T-CELL")
        assert len(cells) == 12
        assert [c["name"] for c in cells][:5] == [
            "T-CELL(1,1)", "T-CELL(1,2)", "T-CELL(1,3)", "T-CELL(1,4)",
            "T-CELL(2,1)"]
        assert [c["value"] for c in cells if c["name"] == "T-CELL(2,3)"] \
            == ["42"]
        # OCCURS DEPENDING ON: as many as the program has now
        assert len(s.get("T-ODO-ITEM")) == 2
        s.set("T-ODO-N", "4")
        assert len(s.get("T-ODO-ITEM")) == 4
        with pytest.raises(CobulError, match="outside 1 to 3"):
            s.get("T-TAG(4)")
        with pytest.raises(CobulError, match="needs 2 subscript"):
            s.get("T-CELL(1)")
        s.run()


def test_get_all(types):
    exe, d = types
    with Controller() as ctl:
        s = start(ctl, exe, d)
        fields = s.get(all=True)
        names = [f["name"] for f in fields]
        assert "RETURN-CODE" in names and "T-CELL(3,4)" in names
        assert "T-GROUP" not in names            # groups only on request
        assert "FILLER" in names
        assert "T-GROUP" in [f["name"] for f in s.get(all=True, groups=True)]
        s.run()


def test_invalid_numeric_is_null(types):
    exe, d = types
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.set("T-NUM-U", hex="41424344")
        got = s.get("T-NUM-U", raw=True)[0]
        assert got["value"] is None and got["valid"] is False
        assert got["hex"] == "41424344"
        s.run()


def test_changes(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        assert s.changes() == []
        s.set("WS-N", "3")
        s.run_to("WORK-SECOND")
        assert [(f["name"], f["value"]) for f in s.changes()] == [
            ("WS-N", "3"), ("WS-STEPS", "12")]
        assert s.changes() == []
        s.cont()
        assert [(f["name"], f["value"]) for f in s.changes()] == [
            ("WS-STEPS", "13")]
        s.run()


def test_changes_in_tables_and_groups(types):
    exe, d = types
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.changes()
        s.set("T-CELL(3,1)", "7")
        s.set("T-G-A", "XYZ")
        got = {f["name"]: f["value"] for f in s.changes()}
        # T-R-ALL redefines the group T-G-A is in: both changed
        assert got == {"T-CELL(3,1)": "7", "T-G-A": "XYZ",
                       "T-R-ALL": "XYZ" + s.value("T-R-ALL")[3:]}
        got = {f["name"] for f in s.changes(groups=True)}
        assert got == set()
        s.set("T-TAG(2)", "Q")
        got = {f["name"] for f in s.changes(groups=True)}
        assert got == {"T-TABLE", "T-ROW(2)", "T-TAG(2)"}
        s.run()


def test_kill_ends_with_status_97(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.cont()
        s.kill()
        assert finish(s)[0] == 97


def test_closed_connection_ends_with_status_97(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.conn.shutdown(2)
        assert finish(s)[0] == 97


def test_unparsable_message_ends_with_status_97(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        s.file.write(b"this is not json\n")
        s.file.flush()
        assert finish(s)[0] == 97


def test_unknown_command_is_refused(flow):
    exe, d = flow
    with Controller() as ctl:
        s = start(ctl, exe, d)
        with pytest.raises(CobulError, match="unknown command"):
            s.cmd("dance")
        s.run()
        assert finish(s)[0] == 0


def test_max_events_ends_with_status_98(flow, tmp_path):
    exe, d = flow
    trace = tmp_path / "t.jsonl"
    r = run([exe], cwd=d, env=clean_env({"COBUL_MAX_EVENTS": "5",
                                         "COBUL_TRACE": str(trace)}))
    assert r.rc == 98
    events = read_trace(trace)
    assert len(events) == 6
    assert events[-1]["ev"] == "prog_exit"
    assert events[-1]["how"] == "event_limit"
    # a limit the run stays under changes nothing
    r = run([exe], cwd=d, env=clean_env({"COBUL_MAX_EVENTS": "500"}))
    assert r.rc == 0 and b"TWO STEPS=023" in r.out


def test_trace_and_control_together(flow, tmp_path):
    exe, d = flow
    trace = tmp_path / "t.jsonl"
    with Controller() as ctl:
        s = start(ctl, exe, d, env={"COBUL_TRACE": str(trace)})
        events = s.run()
        finish(s)
    assert events == read_trace(trace)


def test_variables_of_a_called_program(tmp_path):
    exe = build_cobul(own_program("CALLS"), tmp_path)
    with Controller() as ctl:
        s = start(ctl, exe, tmp_path)
        s.stops(events=["prog_enter", "prog_exit"])
        # before the CALL the called program is not loaded
        with pytest.raises(CobulError, match="no field"):
            s.get("LK-AMOUNT")
        stop = s.cont()
        assert stop["event"]["prog"] == "CALLEE"
        # LINKAGE items are the caller's storage
        assert s.value("LK-AMOUNT") == "12.50"
        s.set("LK-AMOUNT", "100")
        assert s.value("WS-AMOUNT") == "100.00"
        assert s.value("WS-AMOUNT", prog="CALLS") == "100.00"
        # a LINKAGE item that was not passed has no address
        assert s.get("LK-UNUSED") == [
            {"name": "LK-UNUSED", "id": s.get("LK-UNUSED")[0]["id"],
             "value": None, "available": False}]
        with pytest.raises(CobulError, match="no address"):
            s.set("LK-UNUSED", "ABCD")
        # all: the running program; another one by name
        assert {f["name"] for f in s.get(all=True)} == {
            "RETURN-CODE", "WS-CALLS", "LK-AMOUNT", "LK-RESULT", "LK-UNUSED"}
        assert "WS-TEXT" in {f["name"] for f in s.get(all=True, prog="CALLS")}
        stop = s.cont()
        assert stop["event"]["ev"] == "prog_exit"
        assert s.value("LK-RESULT") == "201"
        # after it returns its parameters are gone, its own storage stays
        while s.stop["event"]["prog"] != "CALLS":
            s.cont()
        s.cont()
        s.run()
        out, _ = s.proc.communicate()
    assert b"RESULT=201" in out
