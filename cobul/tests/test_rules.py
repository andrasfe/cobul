"""Rules of "answers": items of what a file statement gives that hold what
the program holds in another item then (a program that reads until it
finds the record it wants)."""
from __future__ import annotations

import json
import subprocess

from cobulctl import Controller
from common import FORK_COBC, compile_prog, own_program

FLAGS = ["-fcobul", "-fcobul-decisions"]


def events_of(tmp_path, results, rules):
    exe = compile_prog(FORK_COBC, own_program("FINDCARD"), tmp_path,
                       flags=FLAGS)
    table = json.loads((tmp_path / "FINDCARD.cobul.json").read_text())
    ids = {f["name"]: f["id"] for f in table["fields"]}
    rules = json.loads(json.dumps(rules).replace(
        "DECK-RECORD", f"#{ids['DECK-RECORD']}"))
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, stdin=subprocess.PIPE,
                      stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        s.stops(events=["external"])
        s.cmd("answers", results=results, rules=rules, calls="!FINDCARD",
              ops="call,file")
        got, stop = [], s.cont()
        while stop is not None and len(got) < 50:
            got.append(stop["event"])
            stop = s.cont()
        out, _ = s.proc.communicate(timeout=30)
    return got, out.decode()


RULE = [{"file": "DECK-FILE", "stmt": "READ",
         "fields": {"DECK-RECORD": {"same": "WANTED-NAME", "at": 0, "len": 8}}}]


def test_a_read_gives_the_record_the_program_wants(tmp_path):
    """programs/FINDCARD.cbl reads cards until one bears the name it
    wants.  With the rule, every READ gives a card of that name: the
    start, three steps (the third card says EN: no more), the finish.
    The events say what the rule gave each time."""
    def card(code):
        return {"op": "file", "file": "DECK-FILE", "stmt": "READ",
                "fields": {"DECK-RECORD": {
                    "hex": (b"\0" * 8 + code + b"0100" + b"\0" * 6).hex()}}}
    got, out = events_of(tmp_path, [
        {"op": "file", "file": "DECK-FILE", "stmt": "OPEN", "status": "00"},
        card(b"GO"), card(b"AD"), card(b"AD"), card(b"EN")], RULE)
    reads = [e for e in got if e.get("ev") == "external"
             and e.get("stmt") == "READ"]
    names = [bytes.fromhex(next(iter(e["ruled"].values()))["hex"])[:8]
             for e in reads]
    assert names == [b"START   ", b"STEP001 ", b"STEP002 ", b"STEP003 ",
                     b"FINISH  "]
    # (the last READ has no entry: the rule gives the record, not the end)
    assert all(e["status"] == "00" for e in reads)
    assert out.split("\n")[0] == "A SMALL TOTAL"


def test_an_entry_can_be_given_as_it_is(tmp_path):
    """"free": true: the entry's record is given as it is, a card the
    program does not want; it reads on, and the next one is the one."""
    got, out = events_of(tmp_path, [
        {"op": "file", "file": "DECK-FILE", "stmt": "OPEN", "status": "00"},
        {"op": "file", "file": "DECK-FILE", "stmt": "READ", "free": True,
         "status": "00", "fields": {"DECK-RECORD": {"hex": (b"OTHER   GO" + b"\0" * 10).hex()}}},
        {"op": "file", "file": "DECK-FILE", "stmt": "READ",
         "fields": {"DECK-RECORD": {"hex": (b"\0" * 8 + b"XX" + b"\0" * 10).hex()}}}],
        RULE)
    reads = [e for e in got if e.get("ev") == "external"
             and e.get("stmt") == "READ"]
    assert "ruled" not in reads[0] and "ruled" in reads[1]
    assert out.split("\n")[0] == "NOT STARTED"
