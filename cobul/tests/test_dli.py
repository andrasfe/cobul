"""EXEC DLI (IMS): cicspp.py turns each command into a CALL of DLI, and the
tape says what it gave (cics/execdli.py).  And ACCEPT, whose value is an
input of the run as well: what a parameter card holds, what day it is.

programs/DLIDEMO.cbl has both, in the way of a batch program.  CardDemo's
four programs with EXEC DLI are in corpus/carddemo/ims.
"""
import importlib.util
import json
import sys

import pytest

from common import (CARDDEMO_DIR, FORK_COBC, REPO, carddemo_includes,
                    clean_env, own_program, read_trace, run)

sys.path.insert(0, str(REPO / "cobul" / "cics"))
sys.path.insert(0, str(REPO / "cobul"))

from cicspp import parse_command, preprocess     # noqa: E402
from execdli import DliStatement                 # noqa: E402
from cobulctl import CobulError, Controller      # noqa: E402
import solve                                     # noqa: E402
import witgen                                    # noqa: E402

IMS = CARDDEMO_DIR / "ims"
z3 = pytest.mark.skipif(
    importlib.util.find_spec("z3") is None
    and not (REPO / "_inst" / "python" / "z3").exists(),
    reason="needs z3-solver")


@pytest.mark.parametrize("dli, what, returned, given", [
    ("GU USING PCB(N) SEGMENT (ROOT) INTO (A) WHERE (K = B)",
     "GU ROOT DIB() INTO() PCB() WHERE() .", "A", "N B"),
    ("GET NEXT IN PARENT SEGMENT(CHILD) INTO(A) KEYFEEDBACK(C) LOCKED",
     "GNP CHILD DIB() INTO() KEYFEEDBACK() .", "A C", ""),
    ("INSERT SEGMENT(ROOT) WHERE(K>=A AND L='X AND Y' OR M LT B(1)) "
     "SEGMENT(CHILD) FROM(C) SEGLENGTH(LENGTH OF C)",
     "ISRT ROOT/CHILD DIB() WHERE() WHERE() WHERE() FROM() SEGLENGTH() .",
     "", "A 'X AND Y' B(1) C LENGTH OF C"),
    ("GU SEGMENT((NAME)) INTO(A)", "GU DIB() INTO() SEGMENT() .", "A", "NAME"),
    ("SCHD PSB((P)) NODHABEND", "SCHD DIB() PSB() .", "", "P"),
    ("SCHEDULE PSB(MYPSB)", "SCHD MYPSB DIB() .", "", ""),
    ("TERM", "TERM DIB() .", "", ""),
    ("CHKP ID('CP01')", "CHKP DIB() ID() .", "", "'CP01'"),
    ("XRST MAXLENGTH(20) ID(I) AREA1(A) LENGTH1(5)",
     "XRST DIB() AREA1() MAXLENGTH() ID() LENGTH1() .", "A", "20 I 5"),
    ("ACCEPT STATUSGROUP('A')", "ACCEPT DIB() .", "", ""),
])
def test_what_a_command_becomes(dli, what, returned, given):
    words = " ".join(DliStatement(parse_command(dli)).words())
    assert words.startswith("MOVE SPACES TO DIBSTAT CALL 'DLI' USING BY CONTENT")
    before, _, after = words.removesuffix("END-CALL").partition(
        "BY REFERENCE DLZDIB")
    assert " ".join(before.split("'")[3::2]) == what
    ref, _, content = after.partition("BY CONTENT")
    assert (ref.split(), content.split()) == (returned.split(), given.split())


def test_what_is_no_command_is_said():
    for bad in ("FETCH C", "GU WHERE(A B)", "GU WHERE(A = )"):
        with pytest.raises(ValueError):
            DliStatement(parse_command(bad))


def test_a_program_gets_the_interface_block(tmp_path):
    """... but not twice, nor one that has it"""
    source = own_program("DLIDEMO").read_text()
    text, pp = preprocess(source, quiet=True)
    assert text.count("COPY DLZDIB.") == 1
    assert [c["verb"] for c in pp.commands] == [
        "DLI CHKP", "DLI GN", "DLI GU", "DLI DLET", "DLI GNP", "DLI DLET"]
    own = source.replace("       01  PARM-CARD.",
                         "       01  DIBSTAT PIC XX.\n       01  PARM-CARD.")
    assert "COPY DLZDIB" not in preprocess(own, quiet=True)[0]
    (tmp_path / "P.cbl").write_text(text)
    r = run([FORK_COBC, "-std=ibm", "-m", "-I",
             REPO / "cobul" / "cics" / "copy", "P.cbl"], cwd=tmp_path,
            env=clean_env())
    assert r.rc == 0, r.err.decode()


def search(source, out, *more):
    rc = witgen.main(["--source", str(source), "--out", str(out), *more])
    assert rc == 0
    rep = json.loads((out / "report.txt.json").read_text())
    assert rep["stats"]["real_mismatch"] == 0
    assert rep["model_lacks"] == []
    return rep


def left(out):
    return [json.loads(x) for n in ("not_reached", "paragraph_only")
            for x in (out / f"{n}.jsonl").open()]


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    out = tmp_path_factory.mktemp("dlidemo")
    return out, search(own_program("DLIDEMO"), out, "--seconds", "150")


@z3
def test_every_outcome_is_covered_or_impossible(demo):
    """Impossible are day 366 of a year that has none, and an hour that
    no day has: a tape only gets dates and times there are."""
    out, rep = demo
    assert (rep["outcomes_covered"], rep["outcomes_impossible"],
            rep["outcomes_possible"]) == (26, 2, 28)
    assert rep["model_strays"] == 0
    lines = own_program("DLIDEMO").read_text().splitlines()
    assert [lines[d["line"] - 1].split()[1] for d in left(out)] == [
        "TODAY-DAY", "NOW-HOUR"]


def play(rep, out, *entries):
    tape, trace = out / "hand.jsonl", out / "hand.trace"
    tape.write_text("".join(json.dumps(x) + "\n" for x in entries))
    r = run(rep["replay"]["command"], cwd=rep["replay"]["cwd"], env=clean_env({
        "COB_LIBRARY_PATH": rep["replay"]["env"]["COB_LIBRARY_PATH"],
        "COBUL_TAPE": str(tape), "COBUL_TAPE_CALLS": "!DLIDEMO",
        "COBUL_TAPE_OPS": rep["replay"]["env"]["COBUL_TAPE_OPS"],
        "COBUL_TRACE": str(trace)}))
    return r, read_trace(trace)


def test_a_tape_written_by_hand(demo):
    """A customer with an old order and a new one, and one with none."""
    out, rep = demo
    assert rep["replay"]["env"]["COBUL_TAPE_OPS"] == "call,accept"

    def dli(status=None, **fields):
        return {"name": "DLI", "fields": {
            **({"DIBSTAT": status} if status else {}),
            **{k.replace("_", "-"): v for k, v in fields.items()}}}
    r, events = play(
        rep, out,
        {"op": "accept", "source": "CONSOLE", "value": "030 "},
        {"op": "accept", "source": "DAY", "value": "26200"},
        {"op": "accept", "source": "TIME", "value": "10304500"},
        dli(CUST_NO="C00001"),
        dli(ORDER_NO="1", ORDER_DAY="26100", ORDER_STATE="P"), dli(),
        dli(ORDER_NO="2", ORDER_DAY="26190", ORDER_STATE="P"),
        dli("GE"),
        dli(CUST_NO="C00007"), dli("GE"), dli(KEY_AREA="C00007"), dli(),
        dli("GB"), dli())
    assert (r.rc, r.err) == (0, b"")
    lines = own_program("DLIDEMO").read_text().splitlines()
    done = [e["args"][0]["before"].split()[0] for e in events
            if e["ev"] == "external" and e["op"] == "call"]
    assert done == ["GN", "GNP", "DLET", "GNP", "GNP", "GN", "GNP", "GU",
                    "DLET", "GN", "CHKP"]
    said = {lines[e["at"]["line"] - 1].strip(): e["outcome"]
            for e in events if e["ev"] == "decision"}
    assert said["IF KEY-AREA(1:6) = 'C00007'"] is True


def test_a_witness_says_what_day_it_was(demo):
    """Its tape makes the same run on any other: ACCEPT is on it, with
    the whole value, also where the program looked at none of it."""
    out, rep = demo
    wits = [json.loads(x) for x in (out / "witnesses.jsonl").open()]
    for w in wits:
        got = [json.loads(x) for x in (out / w["tape"]).open()]
        accepts = [x for x in got if x.get("op") == "accept"]
        assert [x["source"] for x in accepts] == ["CONSOLE", "DAY", "TIME"]
        assert all("value" in x or "hex" in x for x in accepts)
        assert 1 <= int(accepts[1]["value"]) % 1000 <= 366
    r, events = play(rep, out, *[json.loads(x) for x in (
        out / wits[0]["tape"]).open()])
    assert r.rc == 0
    assert [[e["id"], e["outcome"]] for e in events
            if e["ev"] == "decision"] and {
        (e["id"], e["outcome"]) for e in events if e["ev"] == "decision"} \
        == {tuple(x) for x in wits[0]["outcomes"]}


@z3
@pytest.mark.parametrize("program, covered, never, outside, possible", [
    ("CBPAUP0C", 46, 0, 0, 46), ("COPAUS0C", 115, 0, 3, 118),
    ("COPAUS1C", 58, 0, 0, 58)])
def test_carddemo(program, covered, never, outside, possible, tmp_path):
    inc = [x for d in (IMS / "cpy", IMS / "cpy-bms", CARDDEMO_DIR / "cpy",
                       CARDDEMO_DIR / "db2" / "cpy") for x in ("-I", str(d))]
    rep = search(IMS / "cbl" / f"{program}.cbl", tmp_path, *inc,
                 "--seconds", "240")
    assert rep["model_strays"] == 0
    assert (rep["outcomes_covered"], rep["outcomes_impossible"],
            rep["outcomes_outside_table"], rep["outcomes_possible"]) == (
        covered, never, outside, possible)


def test_what_a_linked_program_returns_is_an_input():
    """COMMAREA is read by RETURN and XCTL, but LINK gets it back."""
    assert solve.only_read("RETURN", "COMMAREA", ["COMMAREA"])
    assert solve.only_read("WRITEQ", "FROM", ["QUEUE", "FROM"])
    assert not solve.only_read("LINK", "COMMAREA", ["PROGRAM", "COMMAREA"])
    assert solve.only_read("LINK", "PROGRAM", ["PROGRAM", "COMMAREA"])
    assert not solve.only_read("READ", "LENGTH", ["FILE", "INTO", "LENGTH"])
    assert solve.only_read("WRITE", "LENGTH", ["FILE", "FROM", "LENGTH"])
    assert not solve.only_read("RETRIEVE", "QUEUE", ["INTO", "QUEUE"])


def test_answers_by_what_a_call_does(demo):
    """GN finds no more and CHKP fails, with no result for either; an
    ACCEPT sets one item and keeps the rest."""
    out, rep = demo
    with Controller() as ctl:
        s = ctl.start(rep["replay"]["command"], cwd=rep["replay"]["cwd"],
                      env=clean_env({"COB_LIBRARY_PATH": rep["replay"]["cwd"]}))
        for bad in ({"GN": {}}, [{"name": "DLI", "text": "GN *"}]):
            with pytest.raises(CobulError):
                s.answers([], by_text=bad)
        s.stops(["external"])
        s.answers(
            [{"op": "accept", "fields": {"PARM-MODE": "R"}}],
            calls="!DLIDEMO", ops="call,accept", by_text=[
                {"name": "SQL", "text": "*", "result": {"stop": True}},
                {"name": "DLI", "text": "GN *",
                 "result": {"fields": {"DIBSTAT": "GB"}}},
                {"name": "DLI", "text": "C*KP *",
                 "result": {"fields": {"DIBSTAT": "QC"}}}])
        e = s.cont()["event"]
        assert (e["op"], e["field"], e["supplied"]) == (
            "accept", "PARM-CARD", True)
        assert e["value"][3] == "R"
        seen = []
        while (stop := s.cont()) is not None:
            e = stop["event"]
            if e.get("op") == "call":
                seen.append((e["args"][0]["before"][:4],
                             s.get("DIBSTAT")[0]["value"]))
        assert seen == [("GN C", "GB"), ("CHKP", "QC")]


def test_two_messages_in_one_run_of_copaua0c(tmp_path):
    """What a tape is good for: a card that is not on file is declined, but
    approved when the message before it was for a good one; and the second
    reply begins with the first.  Both are faults of the program."""
    inc = [IMS / "cpy", CARDDEMO_DIR / "cpy", CARDDEMO_DIR / "db2" / "cpy"]
    command, _, cics = witgen.build(IMS / "cbl" / "COPAUA0C.cbl", inc, tmp_path)
    assert cics

    def call(name, **fields):
        return {"name": name, "fields": {
            k.replace("_", "-"): v for k, v in fields.items()}}

    def message(card):
        t = ",".join(["261216", "101010", card, "0100", "1227", "0100", "POS",
                      "000000", "10.00", "5411", "840", "05", "M1", "SHOP",
                      "TOWN", "NY", "10001", "TX0001"])
        return call("MQGET", W01_GET_BUFFER=t, W01_DATALEN=str(len(t)),
                    WS_COMPCODE="0", WS_REASON="0")
    cics, dli, put = call("CICS"), call("DLI"), call("MQPUT1", WS_COMPCODE="0")
    good = [message("4000000000000001"), dli,
            call("CICS", WS_RESP_CD="0", XREF_ACCT_ID="1"),
            call("CICS", WS_RESP_CD="0", ACCT_CREDIT_LIMIT="1000"),
            call("CICS", WS_RESP_CD="0"),
            call("DLI", PA_CREDIT_LIMIT="1000", PA_CREDIT_BALANCE="0"),
            put, dli, cics, cics, dli, cics]
    unknown = [message("9999999999999999"), dli, call("CICS", WS_RESP_CD="13"),
               cics, cics, cics, put, cics]

    def replies(*messages):
        tape, trace = tmp_path / "t", tmp_path / "e"
        tape.write_text("".join(json.dumps(x) + "\n" for x in [
            cics, call("MQOPEN", WS_COMPCODE="0"),
            *(x for m in messages for x in m),
            call("MQGET", WS_COMPCODE="2", WS_REASON="2033"),
            call("MQCLOSE", WS_COMPCODE="0"), cics]))
        r = run(command, cwd=tmp_path, env=clean_env({
            "COB_LIBRARY_PATH": str(tmp_path), "COBUL_TAPE": str(tape),
            "COBUL_TAPE_CALLS": "!COPAUA0C", "COBUL_TRACE": str(trace)}))
        assert (r.rc, r.err) == (0, b"")
        return [e["args"][5]["before"].split(",") for e in read_trace(trace)
                if e.get("name") == "MQPUT1" and e["ev"] == "external"]
    (alone,) = replies(unknown)
    assert (alone[0], alone[3], alone[4]) == ("9999999999999999", "05", "3100")
    first, second = replies(good, unknown)
    assert (first[0], first[3]) == ("4000000000000001", "00")
    assert second[:6] == first[:6]
    assert (second[6], second[9], second[10]) == (
        "9999999999999999", "00", "0000")
