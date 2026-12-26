"""direct.py and reach.py: the search on whole runs, and what no input
reaches.

programs/TABFILL.cbl fills a table from one file, record after record,
and looks each record of a second file up in it.  Its branches need a
record in the first file, a second file with a record of the same key,
and a kind and a limit in the element that was found: values that are
in the n-th record that was read, not in anything the decision names.

programs/ONEREAD.cbl takes all its input through one routine with one
READ, as a program does whose reads and calls a test harness has put
behind one stream of records.  programs/AHEAD.cbl has such a routine
that looks one record ahead and holds it.

CardDemo's CBTRN01C reads six files (one in order, five by key) and has
one outcome that no input takes; COSGN00C is a CICS program.
"""
import json
import re
import shutil
import subprocess
import sys
import time
import types

import pytest

from common import (CARDDEMO_DIR, FORK_COBC, REPO, carddemo_includes,
                    compile_prog, own_program)

sys.path.insert(0, str(REPO / "cobul"))

import witgen                        # noqa: E402


def search(tmp_path_factory, name, source, includes=(), method="direct",
           seconds=120, more=()):
    out = tmp_path_factory.mktemp(name) / "out"
    args = ["--source", str(source), "--out", str(out), "--method", method,
            "--seconds", str(seconds), "--solvers", "0", "--threads", "2",
            *more]
    for i in includes:
        args += ["-I", str(i)]
    assert witgen.main(args) == 0
    # (an error in one search is logged and the others go on: here it is
    # an error)
    assert "is stopped by" not in log_of(out)
    return out, json.loads((out / "report.txt.json").read_text())


def one_at_a_time(*a, **k):
    """search(), with no run that is changed for many decisions at once
    (Direct.together): for tests that look at how one of them was had,
    which such a run would often be first with"""
    import direct
    with pytest.MonkeyPatch.context() as m:
        m.setattr(direct, "JOIN_MIN", 1 << 30)
        return search(*a, **k)


def log_of(out):
    return (out / "logs" / "witgen.log").read_text(encoding="utf-8")


def witnesses(out):
    return [json.loads(x) for x in
            (out / "witnesses.jsonl").read_text().splitlines()]


@pytest.fixture(scope="module")
def tabfill(tmp_path_factory):
    return search(tmp_path_factory, "tabfill", own_program("TABFILL"))


def test_a_table_filled_from_a_file_is_covered(tabfill):
    _, summary = tabfill
    assert summary["outcomes_possible"] == 22
    assert summary["outcomes_covered"] == 22
    assert summary["stats"]["real_mismatch"] == 0


def test_an_element_is_traced_to_the_record_that_filled_it(tabfill):
    out, _ = tabfill
    # a witness made for a test of an element of the table has the value
    # in what a READ of the first file gave back
    made = [w for w in witnesses(out) if "TE-KIND(1) = 'B'" in w["origin"]]
    assert made
    reads = [r for r in made[0]["results"]
             if r.get("_cmd", "").split(":")[1].startswith("KEY-FILE READ")]
    assert any("42" in json.dumps(r.get("fields", {})) for r in reads)


def test_the_same_witnesses_every_time(tabfill, tmp_path_factory):
    out, _ = tabfill
    again, _ = search(tmp_path_factory, "tabfill2", own_program("TABFILL"))
    assert [(w["entry"], w["results"]) for w in witnesses(out)] == \
        [(w["entry"], w["results"]) for w in witnesses(again)]


def test_what_is_left_is_said_with_its_reason(tabfill):
    out, _ = tabfill
    # nothing is left here: the file is there and empty
    assert (out / "blocked.jsonl").read_text() == ""


@pytest.fixture(scope="module")
def oneread(tmp_path_factory):
    return one_at_a_time(tmp_path_factory, "oneread", own_program("ONEREAD"))


def test_one_routine_that_reads_for_all(oneread):
    """programs/ONEREAD.cbl: every record comes through one paragraph with
    one READ.  What an item holds is in the record that was read when the
    routine was performed from the place the item was filled after, and
    not in the last one read; and when a first record makes the program
    read one more, what the later reads were given stays with them."""
    out, summary = oneread
    assert summary["outcomes_possible"] == 14
    assert summary["outcomes_covered"] == 14
    # the head is in the first record though three are read before it
    # is tested
    made = [w for w in witnesses(out) if "HEAD-NUM" in w["origin"]]
    assert made
    reads = [r for r in made[-1]["results"] if " READ" in r.get("_cmd", "")]
    assert reads[0].get("fields"), reads
    # both sides of the last test, which needs a record put before
    # the others and two that keep their places
    reached = {tuple(x) for w in witnesses(out) for x in w["outcomes"]}
    assert len(reached) == 14


def test_a_record_looked_at_ahead_and_held(tmp_path_factory):
    """programs/AHEAD.cbl: after each record a routine reads the next to
    see whether it belongs to the one before, and holds it for whoever
    asks next.  What a step tests was read one record back: the last
    thing read before the test is the record held.  Which read it is the
    runs tell (a value put there changes how the decision comes out),
    and each of the three steps goes on only when its record says so."""
    out, summary = one_at_a_time(tmp_path_factory, "ahead",
                                 own_program("AHEAD"))
    assert summary["outcomes_possible"] == 30
    assert summary["outcomes_covered"] == 30
    made = [w for w in witnesses(out) if "read 1 before" in w["origin"]]
    assert made, [w["origin"] for w in witnesses(out)]


def test_a_copy_of_items_that_records_set(tmp_path_factory):
    """programs/COPYSET.cbl: what the main line tests is a copy of items
    that records set by name (an override route or a route made of three
    items, each set by a record of its own).  The records are looked for
    where the item is copied from."""
    out, summary = search(tmp_path_factory, "copyset", own_program("COPYSET"))
    assert summary["outcomes_possible"] == 28
    assert summary["outcomes_covered"] == 28
    how = [w["origin"] for w in witnesses(out)]
    assert any("a record that sets it" in x for x in how if "USE-" in x), how


def test_a_key_put_together_part_by_part(tmp_path_factory):
    """programs/VIEWPART.cbl: records set the items of a parcel by name;
    the parcel is moved as one into a buffer, a second description of the
    buffer (REDEFINES) names its parts, and a key is filled from those in
    another order, one MOVE a part.  What the key holds is followed part
    by part, through the second description, back to the records (17 of
    20 without that)."""
    out, summary = search(tmp_path_factory, "viewpart", own_program("VIEWPART"))
    assert summary["outcomes_possible"] == 20
    assert summary["outcomes_covered"] == 20
    how = [w["origin"] for w in witnesses(out)]
    assert any("part by part" in x for x in how if "PICK-KEY" in x), how


def test_explain_and_a_record_that_changes_one_part(tmp_path_factory):
    """--explain says, for a witness and an outcome, where the run has
    what the decision tests from and what each change does.  On
    programs/KEEPREST.cbl: the line number is part of a lot that one
    record sets whole, so a record put in for it keeps the plant the lot
    had, and takes the outcome."""
    out, summary = search(tmp_path_factory, "keeprest", own_program("KEEPREST"))
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 18
    there = tmp_path_factory.mktemp("explain") / "out"
    got = subprocess.run(
        [sys.executable, str(REPO / "cobul" / "witgen.py"), "--source",
         str(own_program("KEEPREST")), "--out", str(there), "--explain",
         "2,T", "--explain-from", str(out / "witnesses.jsonl")],
        capture_output=True, text=True, timeout=600)
    assert got.returncode == 0, got.stderr[-2000:]
    lines = got.stdout.splitlines()
    # (how many places depends on how many records the witness read)
    assert any(re.search(r"LOT-LINE: \d+ places it is had from", x)
               for x in lines), lines
    assert any("(a record that sets it) -> TAKES IT" in x for x in lines), lines


def test_a_run_that_does_not_end_is_given_what_ends_its_loop(tmp_path_factory):
    """programs/ENDLESS.cbl: past a test of what was read, a loop waits
    for a routine to say there is no more (code 100); with nothing given
    for the routine the loop never ends.  Such a run is not thrown away:
    it is run once more as far as it gets, the decision it repeats is
    the loop's test, and that is made to go the other way at the first
    turn past what the witness gives.  The outcomes past the loop are
    taken (3 of 12 without this).  The routine's code is binary: the
    program has one paragraph, and values are still made into the bytes
    such an item holds."""
    out, summary = search(tmp_path_factory, "endless", own_program("ENDLESS"),
                          seconds=60)
    assert summary["outcomes_possible"] == 12
    assert summary["outcomes_covered"] == 12


def test_one_loop_after_another_and_a_loop_inside_a_loop(tmp_path_factory):
    """programs/LOOPS.cbl: three steps, each a loop that waits for a
    routine of its own to say there is no more; the last has a loop
    inside it.  The change that ends the first loop leaves the run in
    the second: it is gone on from.  The inner loop, ended once, is gone
    into again by the outer one: what leads into it is made to go the
    other way, and that ends the outer loop (3 of 30 without this)."""
    out, summary = search(tmp_path_factory, "loops", own_program("LOOPS"),
                          seconds=60)
    assert summary["outcomes_possible"] == 30
    assert summary["outcomes_covered"] == 30


def test_a_file_is_given_its_end_later(tmp_path_factory):
    """programs/LATEREND.cbl: a job takes an order from a deck of cards
    at each step and goes on with the usual order once the deck is at
    its end; its last step takes cards until one says STOP.  With the
    deck at its end before that step the run never ends and asks for
    nothing, and the end of the tape is the end of the deck.  The deck
    is given its end later, a card at a time, each one such that the run
    still gets to the loop, until a card is read in the loop and says
    STOP (11 of 20 without this)."""
    out, summary = search(tmp_path_factory, "laterend",
                          own_program("LATEREND"), seconds=60)
    assert summary["outcomes_possible"] == 20
    assert summary["outcomes_covered"] == 20
    # the loop's own outcomes, and those behind it
    taken = {tuple(x) for w in witnesses(out) for x in w["outcomes"]}
    table = json.loads((out / "build" / "LATEREND.cobul.json").read_text())
    behind = [d["id"] for d in table["decisions"] if d["line"] in (46, 68, 71)]
    assert len(behind) == 3
    assert all((d, o) in taken for d in behind for o in (True, False))


def test_a_later_end_that_takes_many_records(tmp_path_factory):
    """programs/LATERMANY.cbl: LATEREND with sixty steps, so the deck
    needs sixty cards before one is read in the loop.  A later end the
    time was up for is gone on with by the next run that does not end
    in the same loop, not begun again."""
    out, summary = search(tmp_path_factory, "latermany",
                          own_program("LATERMANY"), seconds=150)
    assert summary["outcomes_possible"] == 20
    assert summary["outcomes_covered"] == 20
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "'later_deep': 6" in log, log[-2000:]


def test_a_program_that_reads_until_it_finds_the_record_it_wants(
        tmp_path_factory):
    """programs/FINDCARD.cbl: for each of its steps a job reads cards
    until one bears the name it wants, and waits for ever when the deck
    is at its end.  A record at a time, each with the right name, would
    take a run for every step.  The run's end shows the comparison (an
    item of the record with an item the program holds, that nothing it
    was given says): the witness gets a rule, every READ gives a card of
    the name wanted then, and what the cards say besides is looked for
    as any other input.  The tapes have the names a run was given.  (0
    of 22 without; the one left is taken only by a run that does not
    end.)"""
    out, summary = search(tmp_path_factory, "findcard",
                          own_program("FINDCARD"), seconds=60)
    assert summary["outcomes_possible"] == 22
    assert summary["outcomes_covered"] == 21
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "'rules': 1" in log, log[-2000:]
    assert "differs from its copy" not in log
    # a tape says each card's name
    tape = (out / witnesses(out)[-1]["tape"]).read_text()
    assert bytes(b"STEP001 ").hex() in tape


def test_two_inputs_of_a_probe_at_once(tmp_path_factory):
    """programs/PROBEPAIR.cbl: tests that no one input turns (a month and
    a day that are no date together, a kind and a class that go
    together), in a routine used for one date after another.  Two
    inputs of a decision's probe are given values at once, and what is
    found is put where the routine's items were copied from."""
    out, summary = search(tmp_path_factory, "probepair",
                          own_program("PROBEPAIR"), seconds=60)
    assert summary["outcomes_possible"] == 12
    assert summary["outcomes_covered"] == 12
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "'range_hits': " in log, log[-2000:]
    assert any(" and " in w["origin"] and "(ranges)" in w["origin"]
               for w in witnesses(out))
    # the ranges of the inputs for which the kind and the class go
    # together, as worked out: one kind, one class
    rows = [json.loads(x) for x in
            (out / "ranges.jsonl").read_text().splitlines()]
    assert {"IN-KIND": {"values": ["Q"]}, "IN-CLASS": {"values": ["7"]}} \
        in [b for r in rows if r["line"] == 67 for b in r["boxes"]]


def test_each_record_chosen_as_it_is_read(tmp_path_factory, monkeypatch):
    """COBUL_STEER=1 (steer.py): runs that are stopped where they read
    and given, each time, the record that short copies from a mark there
    did best with.  programs/FINDCARD.cbl: such runs find the card each
    step wants and what the cards have to say, with no rule for a
    program that looks for a record; they are witnesses as any other."""
    monkeypatch.setenv("COBUL_STEER", "1")
    out, summary = search(tmp_path_factory, "findcardsteer",
                          own_program("FINDCARD"), seconds=90)
    assert summary["outcomes_covered"] == 21
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "'steer_kept': " in log, log[-2000:]
    assert "differs from its copy" not in log
    steered = [w for w in witnesses(out)
               if w["origin"] == "each record chosen as it was read"]
    assert steered and max(len(w["outcomes"]) for w in steered) >= 12


def test_from_the_runs_that_got_furthest_in(tmp_path_factory, monkeypatch):
    """programs/ENDSOON.cbl: a check made after every step has gone both
    ways in runs a date test stopped; the runs that pass the date test
    end at the same check after the next step.  What is behind it is
    reached from those runs, by turning the decisions they made on their
    way out (here from them alone: COBUL_INSIDE_ONLY)."""
    monkeypatch.setenv("COBUL_INSIDE_ONLY", "1")
    out, summary = search(tmp_path_factory, "endsoon",
                          own_program("ENDSOON"), seconds=60)
    assert summary["outcomes_possible"] == 10
    assert summary["outcomes_covered"] == 10
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "'inside': " in log, log[-2000:]


def test_a_condition_on_several_inputs_at_once(tmp_path_factory):
    """programs/PROBEGROUP.cbl: a date in three parts, each asked for by
    itself.  It has to be a number as a whole (no part makes it one:
    a few values of each in every combination find a start), and then
    it is compared with a limit as one number (no part alone reaches
    it: each in turn is given the value with which the two sides are
    nearest, until the comparison turns).  From there the ranges."""
    out, summary = search(tmp_path_factory, "probegroup",
                          own_program("PROBEGROUP"), seconds=60)
    assert summary["outcomes_possible"] == 6
    assert summary["outcomes_covered"] == 6
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "'range_descents': " in log, log[-2000:]
    rows = [json.loads(x) for x in
            (out / "ranges.jsonl").read_text().splitlines()]
    late = [b for r in rows if r["line"] == 34 and r["outcome"]
            for b in r["boxes"]]
    assert late and all(b["IN-YEAR"]["values"] == ["99"] for b in late)


def test_the_ranges_of_a_check_digit(tmp_path_factory):
    """programs/PROBEMOD.cbl: the account numbers whose check digit is
    right are not one range but one number in every 97: each is a class
    of its own, found by trying every value the item can have in the
    decision's probe.  ranges.jsonl says them."""
    out, summary = search(tmp_path_factory, "probemodr",
                          own_program("PROBEMOD"), seconds=60)
    assert summary["outcomes_covered"] == 4
    rows = [json.loads(x) for x in
            (out / "ranges.jsonl").read_text().splitlines()]
    boxes = [b for r in rows if r["line"] == 23 and r["outcome"]
             for b in r["boxes"]]
    assert {"IN-ACCOUNT": {"from": 47.0, "to": 47.0, "all": True}} in boxes


def test_a_check_digit_and_an_exact_score_found_by_probes(tmp_path_factory):
    """programs/PROBEMOD.cbl: a number whose remainder must be one value
    (a check digit), then a score worked out from another number that
    must be exact.  Moving a number a step at a time moves a remainder in
    jumps; the decision's probe (-fcobul-probes) tries every value a
    small number can have in a copy stopped where the paragraph begins,
    without running the program, and the right one is run whole (1 of 4
    without the probes)."""
    out, summary = search(tmp_path_factory, "probemod", own_program("PROBEMOD"),
                          seconds=60)
    assert summary["outcomes_possible"] == 4
    assert summary["outcomes_covered"] == 4
    # (the search's own counts are in its log)
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "'probe_hits': 2" in log or "'probe_hits': 3" in log, log[-2000:]


def test_a_tag_turned_round_found_by_probes(tmp_path_factory):
    """programs/PROBETAG.cbl: a tag of two characters is turned round and
    changed letter for letter, then tested for one value.  What is tested
    is no copy of what was read; the probe tries every value the tag can
    have (1 of 2 without the probes)."""
    out, summary = search(tmp_path_factory, "probetag", own_program("PROBETAG"),
                          seconds=60)
    assert summary["outcomes_possible"] == 2
    assert summary["outcomes_covered"] == 2


def test_an_early_end_stands_in_front_of_what_comes_later(tmp_path_factory):
    """programs/EARLYEND.cbl: a first paragraph ends the program when
    what it reads is not right, itself (STOP RUN) or through a routine
    that gives up.  The decisions of the paragraphs performed after it
    are reached only when both of its tests go the other way."""
    out, summary = search(tmp_path_factory, "earlyend",
                          own_program("EARLYEND"))
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 14
    from direct import Static
    from parafuzz import Table
    build = out / "build" / "EARLYEND"
    code = json.loads((build.parent / "EARLYEND.cobul.code.json").read_text())
    table = Table(str(build.parent / "EARLYEND.cobul.json"))
    st = Static(code["code"], table, code.get("files"))
    work = [d["id"] for d in table.decisions if d["line"] > 42
            and d["stmt"] == "IF"]
    # the first two decisions are those of CHECK-HEAD
    for d in work:
        assert (0, False) in st.above(d) and (1, False) in st.above(d)
    assert (0, False) in st.above(1)        # PERFORM GIVE-UP never returns
    assert st.above(0) == []


def test_items_set_by_name_from_the_input(tmp_path_factory):
    """programs/BYNAME.cbl: a routine sets items by name from records
    (WHEN 'LIMIT' MOVE IN-NUM TO P-LIMIT), and the main line tests those
    items only.  A run comes to the WHEN of an item only when a record
    with its name is read: the search has to put such a record in front
    of what is read, with the value the test wants, and for IF P-REGION
    = 'EAST' AND P-COUNT = 3 two of them, without making the first into
    the second.  P-DEBUG is given a fixed value under WHEN 'DEBUG' IF
    IN-TEXT = 'ON': the record has to say both."""
    out, summary = one_at_a_time(tmp_path_factory, "byname",
                                 own_program("BYNAME"))
    assert summary["outcomes_covered"] == summary["outcomes_possible"]
    # several WHENs of the routine's EVALUATE are taken by one run that
    # has a record for each
    assert any("records, one for each" in w["origin"]
               for w in witnesses(out)), [w["origin"] for w in witnesses(out)]
    def names(w):
        return {bytes.fromhex(v["hex"]).decode("latin-1").strip()
                for r in w["results"]
                for v in (r.get("fields") or {}).values()
                if isinstance(v, dict) and "hex" in v}
    assert [w for w in witnesses(out) if {"REGION", "COUNT"} <= names(w)]


@pytest.fixture(scope="module")
def cbtrn01c(tmp_path_factory):
    return search(tmp_path_factory, "cbtrn01c",
                  CARDDEMO_DIR / "cbl" / "CBTRN01C.cbl", carddemo_includes())


def test_files_read_in_order_and_by_key(cbtrn01c):
    _, summary = cbtrn01c
    assert summary["outcomes_possible"] == 72
    assert summary["outcomes_covered"] == 71
    # the one that is left is shown to be taken by no input
    assert summary["outcomes_impossible"] == 1


def test_nothing_called_unreachable_is_reached(cbtrn01c):
    out, _ = cbtrn01c
    reached = {tuple(x) for w in witnesses(out) for x in w["outcomes"]}
    never = [json.loads(x) for x in
             (out / "not_reached.jsonl").read_text().splitlines()]
    assert all(x["unreachable"] for x in never if x["impossible"])
    assert not {(x["decision"], x["outcome"]) for x in never} & reached
    assert "WRONG" not in (out / "logs" / "witgen.log").read_text()


@pytest.mark.parametrize("name, never", [
    ("TILLROLL", 0), ("PIGEONS", 0), ("COPYNUM", 1), ("SOLVE", None),
    ("STOPPED", 6)])
def test_what_is_called_impossible_is_not_taken(tmp_path_factory, name,
                                                never):
    """reach.py errs to one side only.  programs/TILLROLL.cbl sets a
    switch in a loop, at a line where in the first round nothing has been
    bought yet, and PIGEONS has one like it: what goes with the switch has
    to be asked in every round until it no longer changes, not only until
    the items do not.  COPYNUM moves what is no number to an item of the
    same description, which has its bytes then.  In SOLVE a WHEN of a
    serial SEARCH is a decision itself.  In STOPPED a paragraph that ends
    the run does not return."""
    out, _ = search(tmp_path_factory, "never", own_program(name),
                    method="units", seconds=10)
    said = re.findall(r"unreachable: (\d+) outcomes are taken by no input",
                      log_of(out))
    assert len(said) == 1 and never in (None, int(said[0]))
    assert "WRONG" not in log_of(out)


def test_a_workspace_of_the_solver_is_freed_after_what_is_in_it():
    """A run, its conditions and their Z3 context are garbage together.
    Freed first, the context takes a time that grows with the square of
    what is in it (these: 12 s)."""
    z3 = pytest.importorskip("z3")
    import gc
    import time
    import weakref

    import terms

    class Run:
        pass

    gc.disable()
    try:
        run = Run()
        run.itself, run.ctx, run.conditions = run, terms.workspace(z3), []
        x = z3.BitVec("x", 32, run.ctx)
        for i in range(10000):
            x = x * 3 + z3.BitVec(f"v{i % 50}", 32, run.ctx) ^ (x + i)
            run.conditions.append(x)
        gone = weakref.ref(run.ctx)
        t0 = time.time()
        del run, x
        assert gone() is not None
        gc.collect()
        assert gone() is None and not terms._gone
        assert time.time() - t0 < 3
    finally:
        gc.enable()


def test_a_cics_program(tmp_path_factory):
    _, summary = search(tmp_path_factory, "cosgn00c",
                        CARDDEMO_DIR / "cbl" / "COSGN00C.cbl",
                        carddemo_includes())
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 20


def test_both_stops_when_nothing_is_left(tmp_path_factory):
    out, summary = search(tmp_path_factory, "cbtrn03c",
                          CARDDEMO_DIR / "cbl" / "CBTRN03C.cbl",
                          carddemo_includes(), method="both", seconds=150)
    assert summary["outcomes_covered"] == 91
    assert summary["outcomes_covered"] + summary["outcomes_impossible"] \
        == summary["outcomes_possible"] == 92
    log = (out / "logs" / "witgen.log").read_text()
    assert "the paragraph search goes on from" not in log


def test_both_goes_on_with_the_first_search(tmp_path_factory):
    out, summary = search(tmp_path_factory, "coadm01c",
                          CARDDEMO_DIR / "cbl" / "COADM01C.cbl",
                          carddemo_includes(), method="both", seconds=40)
    log = (out / "logs" / "witgen.log").read_text()
    # what is left is said with what stops it, and the other search
    # takes over the witnesses
    assert "outcomes left open; what stops the nearest run" in log
    assert "the paragraph search goes on from" in log
    assert (out / "blocked.jsonl").read_text().count("\n") >= 1
    assert summary["outcomes_covered"] >= 34


def test_what_is_not_the_programs_own_is_run_and_not_counted(tmp_path_factory):
    """--skip-paragraphs: a program may come with code that is not its own
    (a harness, a generator's routines).  ONEREAD with its reading routine
    taken as such: the routine's decisions are run and turned as before
    (every outcome is still taken), but they are not what is counted,
    aimed at or listed as open; --goal-lines says the same by lines."""
    out, rep = search(tmp_path_factory, "goals", own_program("ONEREAD"),
                      more=("--skip-paragraphs", "^NEXT-RECORD$"))
    table = json.loads((out / "build" / "ONEREAD.cobul.json").read_text())
    own = [d for d in table["decisions"]
           if table["paragraphs"][d["para"]]["name"] != "NEXT-RECORD"]
    assert 0 < len(own) < len(table["decisions"])
    assert rep["goal_outcomes_possible"] == 2 * len(own)
    assert rep["goal_outcomes_covered"] == 2 * len(own)
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 14
    assert "of those asked for" in (out / "report.txt").read_text()
    # the same by lines: those of the first paragraph
    first = min(d["line"] for d in own), max(d["line"] for d in own)
    from parafuzz import Table
    goals = witgen.goals_of(Table(out / "build" / "ONEREAD.cobul.json"),
                            lines=f"{first[0]}-{first[1]}")
    assert goals == {d["id"] for d in own}


def test_what_a_decision_tests_is_traced_by_changing_the_input(tmp_path_factory):
    """--scan (scan.py): each byte of what a witness's run was given is
    changed in a copy of the run, and what a decision compares is looked
    at again.  programs/SCANNED.cbl has one of each: a date copied from
    the record part by part (it tracks those four bytes), a total worked
    out from the record (it tracks the five of the amount), and a mark
    that is a literal set under an earlier decision (it changes only in
    runs in which that decision went the other way)."""
    out, rep = search(tmp_path_factory, "scanned", own_program("SCANNED"),
                      seconds=30)
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 8
    table = json.loads((out / "build" / "SCANNED.cobul.json").read_text())
    kind, date, total, mark = [d["id"] for d in sorted(
        table["decisions"], key=lambda d: d["line"])]
    there = tmp_path_factory.mktemp("scan") / "out"
    assert witgen.main(["--source", str(own_program("SCANNED")), "--out",
                        str(there), "--scan", f"{date},{total},{mark}",
                        "--scan-from", str(out / "witnesses.jsonl")]) == 0
    got = {(r["decision"], r["went"]): r for r in map(
        json.loads, (there / "scan.jsonl").open())}
    # the date, where it is one: its four bytes are the record's first four
    side, = got[date, False]["sides"]
    assert sorted(t[2] for t in side["tracks"]) == [0, 1, 2, 3]
    assert sorted(t[3][0] for t in side["tracks"]) == [0, 1, 2, 3]
    # the total: the five bytes of the amount
    side, = got[total, True]["sides"]
    assert sorted(t[2] for t in side["tracks"]) == [4, 5, 6, 7, 8]
    # the mark, where it is set: no byte of the record is in it; the byte
    # of the kind turns the decision it is set under
    side, = got[mark, True]["sides"]
    assert side["tracks"] == [] and [a[2] for a in side["after"]] == [9]
    assert got[mark, True]["turn_first"][0][0] == kind


def test_trials_from_a_mark_say_what_whole_runs_say(tmp_path_factory):
    """The "trials" command (cobulctl.Session.trials): short runs from a
    mark, each with a result of the answers replaced, in one command with
    one reply; each says whether it made the run's decisions and came to
    the gate, and what the gate compared, or which decision went another
    way first.  On programs/SCANNED.cbl: a record with a larger amount
    turns the gate, one with letters for a date leaves the way at the
    date's test, one of another kind leaves it at the kind's test and
    comes to the gate again.  Sixty records made at random: every trial
    says what the whole run with that record does."""
    import os
    import random
    import scan
    out, _ = search(tmp_path_factory, "trials", own_program("SCANNED"),
                    seconds=30)
    build = out / "build"
    table = json.loads((build / "SCANNED.cobul.json").read_text())
    kind, date, total, mark = [d["id"] for d in sorted(
        table["decisions"], key=lambda d: d["line"])]
    env = {k: v for k, v in os.environ.items() if not k.startswith("COBUL_")}
    env["COB_LIBRARY_PATH"] = str(build)
    g = witgen.Gen([str(build / "SCANNED")], str(build), env, "SCANNED",
                   tmp_path_factory.mktemp("trials-out"), threads=1, solvers=0)
    g.open()
    try:
        row = next(json.loads(x) for x in (out / "witnesses.jsonl").open()
                   if [date, False] in json.loads(x)["outcomes"]
                   and [total, False] in json.loads(x)["outcomes"])
        w = witgen.Witness(row["entry"], row["results"], "")
        w.rules, w.id = [], row["id"]
        sc = scan.Scan(g)
        sc.wit = w
        c, trail, at, asked, ans = sc.base(w, total, False)
        name, data = asked[1]["slots"][0]
        assert len(data) == 10
        expect = [e["id"] * 2 + int(e["outcome"]) for e in trail[:at]]

        def rec(b):
            return {"status": "00", "fields": {name: {"hex": b.hex()}}}

        def ask(records):
            return c.trials(asked[0]["mark"],
                            [{"patch": [{"at": 1, "result": rec(b)}]}
                             for b in records],
                            expect=expect, gate=total, later=20,
                            prog="SCANNED", max_events=20000)
        same, more, letters, other = ask([
            data, data[:4] + b"00900" + data[9:], b"AB" + data[2:],
            data[:9] + b"X"])
        assert same["reached"] and same["outcome"] is False
        assert more["reached"] and more["outcome"] is True
        assert more["parts"][0]["left"] == "900"
        assert not letters["reached"] and letters["id"] == date
        assert letters["at"] == 1 and letters.get("ended")
        assert not other["reached"] and (other["id"], other["at"]) == (kind, 0)
        assert other["again"]["outcome"] is False
        # at random, against whole runs
        rnd = random.Random(7)
        records = [bytes(rnd.choice(b"0123456789 AX") for _ in range(10))
                   for _ in range(60)]
        for b, t in zip(records, ask(records)):
            w2 = w.clone()
            w2.results = [dict(r) for r in w.results]
            w2.results[1] = {**w.results[1], **rec(b)}
            _, run = g.play(w2)
            real = [(e["id"], e["outcome"]) for e in run.events
                    if e.get("ev") == "decision" and e.get("prog") == "SCANNED"]
            want = [(e["id"], e["outcome"]) for e in trail[:at]]
            if t["reached"]:
                assert real[:at] == want and real[at] == (total, t["outcome"])
            else:
                i = t["at"]
                assert real[:i] == want[:i]
                assert real[i:i + 1] == [(t["id"], t["outcome"])]
        g.shut(c)
    finally:
        g.close()


def test_a_run_followed_with_its_inputs_known_and_unknown(tmp_path_factory,
                                                          capsys):
    """--follow (follow.py, an experiment): a witness's run gone through
    over the statement list, going at each decision the way its own
    inputs make it go, with every input byte a variable beside its value.
    On programs/SCANNED.cbl the model makes every decision as the runs
    did, and the inputs Z3 gives for turning a decision, with those
    before it kept, do that when they are run."""
    pytest.importorskip("z3")
    import re
    out, _ = search(tmp_path_factory, "followed", own_program("SCANNED"),
                    seconds=30)
    there = tmp_path_factory.mktemp("follow") / "out"
    capsys.readouterr()
    assert witgen.main(["--source", str(own_program("SCANNED")), "--out",
                        str(there), "--solvers", "0", "--follow", "4",
                        "--follow-from", str(out / "witnesses.jsonl")]) == 0
    said = capsys.readouterr().out
    m = re.search(r"follow: (\d+) runs followed in [\d.]+ s: (\d+) with "
                  r"every decision as the run made it; (\d+) decisions "
                  r"asked, (\d+) with an answer; of (\d+) answers run, "
                  r"(\d+) held; of (\d+) outcomes a run did not have, "
                  r"(\d+) were taken", said)
    assert m, said[-600:]
    runs, agree, asked, sat, ran, held, lacked, took = map(int, m.groups())
    assert runs == agree == 4
    # every answer's run takes the outcome asked for.  (Where the item
    # tested is a mark set under an earlier decision, the answer turns
    # that decision: the decisions before are then not as they were, and
    # the answer is not counted as one that held.)
    assert sat > 0 and lacked > 0 and took == lacked
    assert 0 < held < ran


def test_a_search_that_follows_runs_and_turns_their_decisions(
        tmp_path_factory):
    """--method follow (follow.Search): from the run with nothing set,
    each run that ended is followed and the inputs that turn a decision
    on it are worked out and run; what shows something new is a witness
    and is followed in its turn.  programs/SCANNED.cbl has a date that
    is a copy of the record, a total worked out from it and a mark set
    under an earlier decision: every outcome is taken, by witnesses
    whose tapes replay."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "follows", own_program("SCANNED"),
                          method="follow", seconds=30)
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 8
    assert summary["stats"]["real_mismatch"] == 0
    assert summary["stats"]["by_follow"] >= 7
    assert all("made to go" in w["origin"] for w in witnesses(out)[1:])


def test_the_two_searches_in_turns_and_one_after_the_other(tmp_path_factory):
    """--method all: direct.py and follow.py in turns, each from all the
    witnesses there are.  programs/AHEAD.cbl (a record looked at ahead
    and held) and programs/LOOPS.cbl (one loop after another): every
    outcome.  --from: a search goes on from the witnesses of another and
    keeps them; follow.py alone leaves an outcome of LOOPS, and direct.py
    from its witnesses takes it."""
    pytest.importorskip("z3")
    for name in ("AHEAD", "LOOPS"):
        _, summary = search(tmp_path_factory, "all" + name,
                            own_program(name), method="all", seconds=60)
        assert summary["outcomes_covered"] == summary["outcomes_possible"]
        assert summary["stats"]["real_mismatch"] == 0
    first, one = search(tmp_path_factory, "first", own_program("LOOPS"),
                        method="follow", seconds=30)
    then, two = search(tmp_path_factory, "then", own_program("LOOPS"),
                       seconds=60,
                       more=["--from", str(first / "witnesses.jsonl")])
    assert two["outcomes_covered"] == two["outcomes_possible"] == 30
    assert two["stats"]["by_given"] == one["outcomes_covered"]
    had = {w["origin"] for w in witnesses(first)}
    assert had & {w["origin"] for w in witnesses(then)}


def test_numbers_that_are_no_numbers_are_followed(tmp_path_factory, capsys):
    """programs/NONUMBER.cbl works with the fields of a record and
    compares them.  With records of bytes that are no digits the model
    still goes as the runs do in arithmetic, by itself: arithmetic takes
    an item that begins with HIGH-VALUE or LOW-VALUE as more, or less,
    than any number of its size, and the model does too; ADD of a whole
    number does not, and neither does the model.  Where the model still
    reads a comparison another way than the runtime, the run is
    followed: every run is gone through decision for decision."""
    pytest.importorskip("z3")
    import random
    out, summary = search(tmp_path_factory, "nonumber",
                          own_program("NONUMBER"), method="follow",
                          seconds=30)
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 8
    table = json.loads((out / "build" / "NONUMBER.cobul.json").read_text())
    rec = next(f for f in table["fields"] if f["name"] == "IN-REC")
    row = next(w for w in witnesses(out)
               if any(r.get("fields") for r in w["results"]))
    rnd, rows = random.Random(7), []
    for i in range(80):
        w = json.loads(json.dumps(row))
        for r in w["results"]:
            if r.get("fields"):
                r["fields"] = {f"#{rec['id']}": {"hex": bytes(
                    rnd.choice(b"\x00 019@A{}py\xff-JP")
                    for _ in range(rec["size"])).hex()}}
        w["id"], w["outcomes"] = i, [[0, True]]
        rows.append(w)
    given = out / "given.jsonl"
    given.write_text("".join(json.dumps(w) + "\n" for w in rows))
    there = tmp_path_factory.mktemp("nonumber2") / "out"
    capsys.readouterr()
    assert witgen.main(["--source", str(own_program("NONUMBER")), "--out",
                        str(there), "--solvers", "0", "--follow", "80",
                        "--follow-from", str(given), "--seconds", "300"]) == 0
    said = capsys.readouterr().out
    m = re.search(r"follow: (\d+) runs followed in [\d.]+ s: (\d+) with "
                  r"every decision as the run made it", said)
    assert m and m.group(1) == m.group(2) == "80", said[-600:]
    # (the three tests of what was worked out: the model has them right)
    lines = {int(x) for x in re.findall(
        r"line (\d+): a decision that went as the run", said)}
    assert not lines & {32, 36, 40}, lines


def test_runs_that_start_with_a_record_are_followed(tmp_path_factory):
    """--method follow on programs/AREAONLY.cbl, which is called with a
    communication area and tests its items where they are.  What a run
    is started with is input as what it reads is: the area, its length,
    and the other items named for the start, also where the witness
    leaves them as they are (the run with nothing set has none of
    them) and where two of them are the same bytes.  9 of 10 outcomes
    (no input takes the tenth), by tapes that replay."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "startrec",
                          own_program("AREAONLY"), method="follow",
                          seconds=30)
    assert summary["outcomes_possible"] == 10
    assert summary["outcomes_covered"] == 9
    assert summary["stats"]["real_mismatch"] == 0
    assert any(w["entry"] for w in witnesses(out))


def test_records_a_read_lacked_hold_numbers_and_what_is_open_is_said(
        tmp_path_factory):
    """programs/TWOFILES.cbl matches two files by a number, each in its
    order.  A record where a READ gave none is given with digits in its
    numbers (zeros where the record area held none), and an answer
    keeps digits in the numbers it changes where there is one that
    does: so the runs go as the model says, and the two numbers can be
    made the same.  What stays open is
    a test of what was counted over the rounds of the loop, and the
    report says so: its condition read no input on any run."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "twofiles",
                          own_program("TWOFILES"), method="follow",
                          seconds=30)
    assert summary["outcomes_possible"] == 26
    assert summary["outcomes_covered"] >= 25
    assert summary["stats"]["real_mismatch"] == 0
    table = json.loads((out / "build" / "TWOFILES.cobul.json").read_text())
    recs = {f"#{f['id']}": f for f in table["fields"]
            if f["name"] in ("SHELF-REC", "BOOK-REC")}
    given = [(recs[k], bytes.fromhex(v["hex"]))
             for w in witnesses(out) for r in w["results"]
             for k, v in r.get("fields", {}).items() if k in recs]
    assert len(given) > 20
    # (a record where a READ gave none has zeros in its numbers, and
    # answers gave shelf numbers that are numbers)
    assert any(d[:4] == b"0000" for _, d in given)
    # (how many there are goes by how many witnesses it takes)
    assert sum(d[:4].isdigit() and d[:4] != b"0000" for _, d in given) > 4
    report = (out / "report.txt").read_text()
    if summary["outcomes_covered"] == 25:
        at = report.index("open outcomes")
        said = report[at:report.index("witnesses needed")]
        assert "1 asked for: 1 on decisions that runs come to" in said
        assert "its condition read no input" in said


def test_what_a_decision_tests_was_set_under_an_earlier_one(
        tmp_path_factory):
    """programs/SETEARLY.cbl sets three marks from its first record
    and tests each of them much later, where a later record gives
    cause.  On a run that comes to such a test nothing can be asked of
    it: what it tests reads no input there, the program set it.  It was
    set under an earlier decision, and that one is asked to go the
    other way on the same run (Search.written), whether or not some
    other run went that way: the run of the answer comes to the test
    with the mark set."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "setearly",
                          own_program("SETEARLY"), method="follow",
                          seconds=30)
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 26
    assert summary["stats"]["real_mismatch"] == 0
    assert sum("tests is set" in w["origin"] for w in witnesses(out)) >= 3


def test_a_run_followed_past_its_records(tmp_path_factory):
    """programs/CONVOY.cbl says something of its input as a whole only
    when fourteen records came in order: a lead car, twelve wagons each
    with its place in the line, a tail car.  No record by itself gets
    there, and a record more at a time shows nothing new for most of
    the way.  A run is followed past the READ that gave it no record
    (unroll.py): the records after it do not exist yet, their bytes are
    inputs, the way is steered toward the outcome, and the solver is
    asked once for all of them.  Every outcome but the one no input
    takes (a READ asked for after the file's end, which ends the
    program) is taken, by witnesses whose tapes replay."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "convoy", own_program("CONVOY"),
                          method="follow", seconds=30)
    assert summary["outcomes_possible"] == 20
    assert summary["outcomes_covered"] == 19
    assert summary["stats"]["real_mismatch"] == 0
    past = [w for w in witnesses(out)
            if w["origin"].startswith("followed past its records")]
    assert past
    assert max(len(w["results"]) for w in past) >= 15


def test_a_record_put_in_before_one_the_run_had(tmp_path_factory):
    """programs/PIANOLA.cbl plays eight bars, and before any bar there
    may be stops: records that set what is looked at when the eighth
    bar has been played.  A run that plays all eight has no stop, and a
    record of it made into one leaves a bar missing.  A record that
    does not exist is put in before the one a READ of the run had
    (unroll.unroll, put): the model is followed with that record
    unknown and what the run was given after it as it was, toward the
    way that sets what the outcome tests and then to the outcome; the
    answer is the run's tape with one record more in the middle."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "pianola", own_program("PIANOLA"),
                          method="follow", seconds=30)
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 26
    assert summary["stats"]["real_mismatch"] == 0
    put = [w for w in witnesses(out)
           if w["origin"].startswith("a record put in before")]
    assert put
    # (eight bars and a stop, each given by a READ)
    assert any(sum(1 for r in w["results"] if r.get("fields")) == 9
               for w in put)


def test_a_run_that_goes_on_long_after_its_input_is_given_more(
        tmp_path_factory):
    """programs/WATCHMAN.cbl asks for a record at each of sixty steps
    and takes "no more" as nothing special: a run with a few records
    makes nearly all its decisions after its input ended, where no
    input is read and nothing can be asked.  Such a run is given more
    records where its input ended, as many as shorten what is left of
    it after that (Search.lengthened), and is followed with those as
    inputs of their own."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "watchman",
                          own_program("WATCHMAN"), method="follow",
                          seconds=30)
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 28
    assert summary["stats"]["real_mismatch"] == 0
    log = "".join(p.read_text() for p in (out / "logs").glob("*.log"))
    assert "runs were given more input where theirs ended" in log
    assert max(len(w["results"]) for w in witnesses(out)) >= 58


def test_a_run_looking_for_the_record_of_each_step_is_given_those(
        tmp_path_factory):
    """programs/DOORMAN.cbl looks, at each of sixty steps, through its
    file for the record that bears the step's name, goes past any
    other, and takes the end of the file as nothing special.  A record
    more is one more it goes past.  The run compared an item of the
    record with one the program holds before it found the end: the
    records it is given more of have there what the program holds then
    (direct.py's rule_of, the runtime's rules), so each is the one
    wanted and the run has input to its end (Search.lengthened)."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "doorman", own_program("DOORMAN"),
                          method="follow", seconds=30)
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 30
    assert summary["stats"]["real_mismatch"] == 0
    table = json.loads((out / "build" / "DOORMAN.cobul.json").read_text())
    ids = {f"#{f['id']}" for f in table["fields"]
           if f["name"] in ("REPORT-REC", "REP-DOOR")}
    names = {bytes.fromhex(v["hex"])[:8]
             for w in witnesses(out) for r in w["results"]
             for k, v in r.get("fields", {}).items()
             if k in ids and isinstance(v, dict)}
    # (the tapes have the records the rule gave: one for the last door)
    assert b"DOOR-060" in names


def test_a_run_is_given_the_records_each_of_its_steps_asks_for(
        tmp_path_factory):
    """programs/BAKERY.cbl looks through its file twice at each of
    fifty steps, for two kinds of record that are told apart in
    different ways (a letter and a number; a word and a letter, where
    the number of the other kind is; that one was found is said in the
    statement that finds it, or by a paragraph performed there), and
    takes the end of the file as nothing special.  No one rule says
    what the records are to hold.
    The run is followed with a record at each READ that got none, each
    asked for so that what the run did after the end of its input goes
    as it went (unroll.py's Relight): then all it does reads input."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "bakery", own_program("BAKERY"),
                          method="follow", seconds=40)
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 46
    assert summary["stats"]["real_mismatch"] == 0
    log = (out / "logs" / "witgen.log").read_text()
    assert "runs were given more input where theirs ended" in log
    # (a hundred records: two for each step)
    assert max(len(w["results"]) for w in witnesses(out)) >= 100


def test_a_run_whose_requests_seek_their_record_is_given_those(
        tmp_path_factory):
    """programs/LENDING.cbl asks for everything through a routine of
    its own, which is not what is counted (--skip-paragraphs): a
    request seeks the next record that bears its name in a loop that
    is gone into once before anything is read, takes the notes that
    follow it, and holds the record after those for the next request;
    once the file's end was found it is not read again.  Sixty
    requests come before the first decision of the program itself.  A
    run that found the end at its first READ does all of that without
    input.  Followed with the records its requests ask for
    (unroll.py's Relight) it has input to its end: no request's loop
    is taken for one that is not left, and what the program decides
    reads input."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "lending", own_program("LENDING"),
                      method="follow", seconds=90,
                      more=("--skip-paragraphs",
                            "^(NEXT-CARD|SEEK-CARD|TAKE-NOTES|ASK-.*)$"))
    assert rep["goal_outcomes_possible"] == 24
    assert rep["goal_outcomes_covered"] >= 16
    assert rep["stats"]["real_mismatch"] == 0
    log = (out / "logs" / "witgen.log").read_text()
    ended = [x for x in log.splitlines()
             if "the model of such a run ended" in x][-1]
    assert "a loop is not left" not in ended
    assert "the run ended" in ended
    # (a record for each of the 180 requests, and those held)
    assert max(len(w["results"]) for w in witnesses(out)) >= 180


def test_decisions_asked_in_terms_of_what_requests_answer(tmp_path_factory):
    """--method requests on programs/LENDING.cbl: the program's own
    decisions are asked in terms of what each PERFORM of the routine
    that is not counted answers (answers.py), and each answer is made
    a tape at that request (a record changed, or one put in).  All of
    the program's outcomes, without the search over tape bytes."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "lending2", own_program("LENDING"),
                      method="requests", seconds=60,
                      more=("--skip-paragraphs",
                            "^(NEXT-CARD|SEEK-CARD|TAKE-NOTES|ASK-.*)$"))
    assert rep["goal_outcomes_covered"] == rep["goal_outcomes_possible"] == 24
    assert rep["stats"]["real_mismatch"] == 0
    log = (out / "logs" / "witgen.log").read_text()
    assert "requests: 24 counted outcomes" in log


def test_answers_that_are_not_in_each_others_way_are_one_run(
        tmp_path_factory):
    """programs/SURVEY.cbl: eight items, a record each, and three tests
    of every one by itself.  A run may take long, so it is asked for as
    many open outcomes at once as it can show: after the end of the
    input (the first run has none: answers.Chain) and before it."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "survey", own_program("SURVEY"),
                      method="requests", seconds=60,
                      more=("--skip-paragraphs", "^TAKE-ANSWERS$"))
    assert rep["goal_outcomes_covered"] == rep["goal_outcomes_possible"] == 48
    assert rep["stats"]["real_mismatch"] == 0
    # (24 replies, three to a question: no fewer than three runs; a run
    # each would be 25)
    assert len(witnesses(out)) <= 12
    assert re.search(r"[5-8] open outcomes at once", log_of(out))


@pytest.mark.parametrize("method, seed", [
    ("requests", 1), ("requests", 2), ("follow", 1), ("units", 1)])
def test_a_status_is_one_the_statement_can_give(tmp_path_factory, method,
                                                seed):
    """programs/TWOWAY.cbl reads its files by key where a switch is off,
    and asks a routine where it is on.  All the work is behind INVALID
    KEY, which reads the first byte of the status only: after a READ that
    worked (00) the second has to change with it (23, there is no 20).
    What a statement of the counted code itself gives is changed by the
    search that asks about requests as well."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "twoway", own_program("TWOWAY"),
                      method=method, seconds=40,
                      more=("--seed", str(seed), "--skip-paragraphs",
                            "^(START-SLIPS|NEXT-SLIP|READ-SLIP)$"))
    assert rep["goal_outcomes_covered"] == rep["goal_outcomes_possible"] == 28
    assert rep["stats"]["real_mismatch"] == 0
    for w in witnesses(out):
        for r in w["results"]:
            if " READ" in r.get("_cmd", "") and r.get("status", "")[:1] == "2":
                assert r["status"] in ("21", "23"), r
    if method == "requests":
        assert "by what a statement of its own gives" in log_of(out)


@pytest.mark.parametrize("method", ["requests", "follow", "units"])
def test_invalid_key_of_a_file_whose_access_mode_is_not_said(
        tmp_path_factory, method):
    """The same program without ACCESS RANDOM: every READ is then one for
    the next record, and the runtime gives such a READ no status 2x.  The
    program says what to do when the key is not there, and everything
    else is behind that."""
    pytest.importorskip("z3")
    d = tmp_path_factory.mktemp("noaccess")
    text = own_program("TWOWAY").read_text()
    assert text.count("ACCESS RANDOM") == 2
    (d / "TWOWAY.cbl").write_text(text.replace("ACCESS RANDOM", ""))
    out, rep = search(tmp_path_factory, "twowayseq", d / "TWOWAY.cbl",
                      method=method, seconds=40,
                      more=("--seed", "1", "--skip-paragraphs",
                            "^(START-SLIPS|NEXT-SLIP|READ-SLIP)$"))
    assert rep["goal_outcomes_covered"] == rep["goal_outcomes_possible"] == 28
    assert rep["stats"]["real_mismatch"] == 0


@pytest.mark.parametrize("method, seed", [("follow", 1), ("follow", 2),
                                          ("units", 1)])
def test_only_the_first_message_is_kept(tmp_path_factory, method, seed):
    """programs/FIRSTMSG.cbl checks a form field by field, and a check
    says something only where none before it did.  What a late check says
    is had only by a run in which every field before it was given and is
    right, and such a run is made step by step: what the run at hand says
    instead was written under a decision, that one is made to go the
    other way, and the run of it is gone on from though it has nothing
    new.  (Two outcomes cannot be.)"""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "firstmsg", own_program("FIRSTMSG"),
                      method=method, seconds=90, more=("--seed", str(seed)))
    assert rep["outcomes_possible"] == 46
    assert rep["outcomes_impossible"] == 2
    assert rep["outcomes_covered"] == 44
    assert rep["stats"]["real_mismatch"] == 0


def test_requests_without_uncounted_code_is_the_follow_search(
        tmp_path_factory):
    """--method requests where all code is counted: there is no
    request to ask about, and the search is follow.py's."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "bakery2", own_program("BAKERY"),
                      method="requests", seconds=40)
    assert rep["outcomes_covered"] == rep["outcomes_possible"] == 46
    log = (out / "logs" / "witgen.log").read_text()
    assert "the search is follow.py's" in log


def test_a_request_that_reads_one_record_and_keeps_nothing(tmp_path_factory):
    """programs/BRIDGE.cbl: the routine that is not counted reads one
    record for each request and holds nothing for the next; when the
    file is at its end it is not read again.  What a request is to
    return is asked of the routine itself, gone through from the
    storage the run had (answers.realize), and a run whose input ended
    is given a record for each request after it (answers.Chain):
    nothing is taken of how a routine reads."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "bridge", own_program("BRIDGE"),
                      method="requests", seconds=60,
                      more=("--skip-paragraphs",
                            "^(GET-TICKET|CHECK-TICKET)$"))
    assert rep["goal_outcomes_possible"] == 40
    assert rep["goal_outcomes_covered"] >= 38
    assert rep["stats"]["real_mismatch"] == 0


def test_a_request_that_reads_a_group_of_records(tmp_path_factory):
    """programs/TILLROLL.cbl: each request reads the lines of one
    basket, as many as there are up to the line that closes it, and
    returns a count and sums of them."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "tillroll", own_program("TILLROLL"),
                      method="requests", seconds=90,
                      more=("--skip-paragraphs", "^(TAKE-BASKET|ONE-LINE)$"))
    assert rep["goal_outcomes_possible"] == 34
    assert rep["goal_outcomes_covered"] >= 27
    assert rep["stats"]["real_mismatch"] == 0


def test_the_loop_a_run_stays_in_is_ended_not_one_before_it(
        tmp_path, monkeypatch):
    """programs/LODGER.cbl reads every line by one routine.  The run
    with a room goes on for ever once the lines are at their end; what
    the routine asks of each line it asked in the first loop too.  The
    other way there the run ends, and has no room: with all but the room
    known from other runs, that was taken for this run with an end."""
    import direct
    import witgen
    seen = {}

    def run(self, seconds):
        assert self.begin(seconds)
        text = own_program("LODGER").read_text().splitlines()
        room = next(d for d, n in self.lines.items()
                    if "IF ROOM-NO IS NUMERIC" in text[n - 1]), True
        known = set(self.g.covered)
        self.g.covered |= {(d, o) for d in self.lines
                           for o in (True, False)} - {room}

        def line(word, number=""):
            return {"status": "00", "fields": {
                "IN-WORD": word, "IN-NUMBER": number}}
        w = witgen.Witness(None, [
            {"status": "00"}, line("ROOM", "0042"), line("DONE"),
            {"status": "10"}, {"status": "00"}])
        assert not self.g.plays([w.clone()])[0]["end"]
        dg = self.plays([w])[0]
        seen["end"], seen["room"] = dg["end"], room in map(
            tuple, dg["trail"])
        self.g.covered.clear()
        self.g.covered |= known
    monkeypatch.setattr(direct.Direct, "run", run)
    witgen.main(["--source", str(own_program("LODGER")), "--out",
                 str(tmp_path / "out"), "--seconds", "30", "--method",
                 "direct", "--solvers", "0"])
    assert seen == {"end": True, "room": True}


def test_a_run_past_a_gate_is_led_out_of_the_loop_it_stays_in(
        tmp_path_factory):
    """programs/FERRY.cbl asks for everything through a routine of its
    own, a hundred times before it looks for the boat; without the boat
    there is no day.  With it the run stays in a loop that ends only when
    the last answer of a round says so, and once the cards are at their
    end every answer is blank.  --method units takes the gate from the
    storage a run had there, keeps the run that does not end, and asks
    its loop for the way out."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "ferry", own_program("FERRY"),
                      method="units", seconds=120,
                      more=("--skip-paragraphs",
                            "^(NEXT-CARD|SEEK-CARD|ASK-.*)$"))
    assert rep["goal_outcomes_possible"] == 26
    assert rep["goal_outcomes_covered"] >= 14
    assert rep["stats"]["real_mismatch"] == 0


def test_a_run_led_to_its_end_keeps_what_it_is_for(tmp_path, monkeypatch):
    """programs/FERRIES.cbl: a pile of slips that ends the checks and has
    nothing after that.  The run stays at the quay, and one that is
    stopped at its limit tells nothing of what it did: it is looked at
    again.  The nearest end is one before the checks were done; the run
    is led to one after them, from where it got to: a slip that could
    not be read early on does not make the later ones unknown."""
    pytest.importorskip("z3")
    import direct
    import follow
    import witgen
    seen = {}

    def slip(name, says, count=0):
        return {"status": "00", "fields": {
            "SLIP": f"{name:<12}{says:<4}{count:03d}"}}

    def run(self, seconds, source=None):
        g, d = self.g, None
        assert self.begin(seconds)
        d = self.direct
        lines = own_program("FERRIES").read_text().splitlines()
        goal = next(n for n, at in self.line.items()
                    if "UNTIL CHECKED = 'Y'" in lines[at - 1]), True
        for w in list(g.witnesses):
            assert goal not in set(w.trail)
        w = witgen.Witness(results=[
            {"status": "00"}, {"status": "30"}, slip("HARBOUR", "OPEN"),
            slip("BOAT", "GOOD"), slip("BOAT", "NONE")])
        w.goal = goal
        d.strays.clear()
        dg = d.plays([w], unstick=False)[0]
        assert not dg["end"] and not dg["trail"]
        d.stray(w, dg["trail"])
        assert [x[0] for x in d.unseen.values()] == [goal]
        assert self.led_out(time.time() + 20, True)
        assert not d.unseen
        seen["new"] = [w2 for w2 in self.new if goal in set(w2.trail)]
        seen["goal"] = goal in g.covered
        self.end()
    monkeypatch.setattr(follow.Search, "run", run)
    witgen.main(["--source", str(own_program("FERRIES")), "--out",
                 str(tmp_path / "out"), "--seconds", "40", "--method",
                 "follow"])
    assert seen["goal"] and seen["new"]
    # (its own slips are all in it)
    given = [str(r) for r in seen["new"][0].results]
    assert len(given) > 5


def test_a_run_past_the_end_of_its_input_gets_its_lines(tmp_path, monkeypatch):
    """programs/TOLLGATE.cbl with an empty ledger comes past the keeper
    and stays at the open gate for good: what shuts it is in the ledger,
    that is not looked into again.  No line more helps, for there is no
    READ to give it to.  The run is given its lines from the first on,
    along the way it went to the gate, and then the one that shuts it;
    and what it is given says its status, also for the book."""
    pytest.importorskip("z3")
    import follow
    import witgen
    seen = {}

    def run(self, seconds, source=None):
        g = self.g
        assert self.begin(seconds)
        d = self.direct
        lines = own_program("TOLLGATE").read_text().splitlines()
        gate = next(n for n, at in self.line.items()
                    if "UNTIL GATE-SHUT = 'Y'" in lines[at - 1])
        assert gate not in {n for n, _ in g.covered}
        w = witgen.Witness(results=[
            {"status": "00"}, {"status": "10"}, {"status": "00"},
            {"status": "23"}])
        w.goal = gate, False
        d.strays.clear()
        dg = d.plays([w], unstick=False)[0]
        assert not dg["end"]
        d.stray(w, dg["trail"])
        self.led_out(time.time() + 20, True)
        seen["ended"] = [w2 for w2 in self.new
                         if (gate, True) in set(w2.trail)]
        seen["none"] = any("status" not in r for w2 in seen["ended"]
                           for r in w2.results if r.get("fields"))
        self.end()
    monkeypatch.setattr(follow.Search, "run", run)
    witgen.main(["--source", str(own_program("TOLLGATE")), "--out",
                 str(tmp_path / "out"), "--seconds", "40", "--method",
                 "follow"])
    assert seen["ended"] and not seen["none"]


def test_one_run_has_what_many_decisions_ask_for(tmp_path, monkeypatch):
    """programs/CUSTOMS.cbl looks at 24 kinds of goods one after the
    other, each for itself, and at one that ends the run on the way: one
    run is given what all of them ask for (Direct.together), and where
    it is sent another way, those left are asked for once more.  So the
    program takes a few runs with more of its outcomes each, and not one
    for each kind of goods."""
    import direct
    took = {}
    lines = own_program("CUSTOMS").read_text().splitlines()

    def finds(out):
        """[how many kinds of goods each witness has as they are looked
        for]"""
        t = json.loads(next((out / "build").glob("*.cobul.json")).read_text())
        looked = {d["id"] for d in t["decisions"]
                  if lines[d["line"] - 1].strip().startswith("IF D-")}
        assert len(looked) == 25
        return [len({n for n, o in json.loads(x)["outcomes"]
                     if o and n in looked})
                for x in (out / "witnesses.jsonl").read_text().splitlines()]

    for name in ("with", "without"):
        if name == "without":
            monkeypatch.setattr(direct.Direct, "together",
                                lambda self, node: [])
        out = tmp_path / name
        witgen.main(["--source", str(own_program("CUSTOMS")), "--out",
                     str(out), "--seconds", "40", "--method", "direct"])
        r = json.loads((out / "report.txt.json").read_text())
        assert r["outcomes_covered"] == r["outcomes_possible"]
        took[name] = finds(out), len(finds(out))
    assert max(took["with"][0]) >= 14       # all that come after the beasts
    assert max(took["without"][0]) < 14
    assert took["with"][1] * 2 < took["without"][1]


def test_what_sets_a_flag_is_worth_what_waits_for_the_flag(
        tmp_path, monkeypatch):
    """programs/FERRIES.cbl: all that comes after the checks waits for the
    loop's flag, and the WHEN that sets the flag opens nothing itself.
    It is worth as much as the loop's end, to direct.py's list too: it
    is tried before the hundreds of others that open nothing."""
    pytest.importorskip("z3")
    import follow
    import witgen
    seen = {}

    def run(self, seconds, source=None):
        assert self.begin(seconds)
        lines = own_program("FERRIES").read_text().splitlines()

        def at(text):
            return next(n for n, i in self.line.items()
                        if text in lines[i - 1])
        end, sets = (at("UNTIL CHECKED = 'Y'"), True), (at("WHEN 'NONE'"), True)
        self.g.covered.add((sets[0], False))    # (a run came to it)
        worth, d = self.wanted(), self.direct
        seen["worth"] = worth[end], worth[sets]
        seen["opens"] = self.static.weight(sets), d.weigh(sets)
        self.end()
    monkeypatch.setattr(follow.Search, "run", run)
    witgen.main(["--source", str(own_program("FERRIES")), "--out",
                 str(tmp_path / "out"), "--seconds", "20", "--method",
                 "follow"])
    assert seen["worth"][0] > follow.WEIGHTY
    assert seen["worth"][1] > follow.WEIGHTY
    assert seen["opens"][0] == 0 < seen["opens"][1]


def test_what_a_read_gave_is_settled_by_the_path(tmp_path, monkeypatch):
    """programs/SEGLOOPS.cbl led to its end record by record: once the
    path says that a READ gave a record, the record area holds that, not
    "this, or else what the READ before gave, or else ...".  A test of
    the tenth record is no larger than one of the first."""
    pytest.importorskip("z3")
    import follow
    import terms
    import unroll
    import witgen
    made, sizes = [], {}
    init = unroll.Leave.__init__

    def kept(self, *a, **k):
        init(self, *a, **k)
        made.append(self)
    monkeypatch.setattr(unroll.Leave, "__init__", kept)

    def run(self, seconds, source=None):
        assert self.begin(seconds)      # (which leads the first run out)
        for m in made:
            if len(m.phantoms) < 6:
                continue
            for n, c, _ in m.trail:
                if not terms.known(c):
                    sizes.setdefault((id(m), n), []).append(
                        sum(1 for _ in terms.cone([c])))
        self.end()
    monkeypatch.setattr(follow.Search, "run", run)
    witgen.main(["--source", str(own_program("SEGLOOPS")), "--out",
                 str(tmp_path / "out"), "--seconds", "40", "--method",
                 "follow"])
    often = [x for x in sizes.values() if len(x) >= 6]
    assert often and all(x[-1] <= x[0] * 1.5 for x in often), often


def test_a_search_with_nothing_to_do_takes_no_part(monkeypatch):
    """units.in_turns(): one that says it is not ready is not asked, and
    what the others have is shared as if it was not there."""
    import types
    import units
    now, had = [0.0], {"works": [], "waits": []}
    monkeypatch.setattr(units, "time",
                        types.SimpleNamespace(time=lambda: now[0]))
    g = types.SimpleNamespace(t0=0.0, covered=set(), witnesses=[],
                              deadline=0, log=print, is_goal=lambda d: True)

    class Step:
        def __init__(self, name, ready):
            self.name, self.ready = name, ready

        def __call__(self, until):
            had[self.name].append(until - now[0])
            g.covered.add((len(g.covered), True))
            now[0] = until
    units.in_turns(g, [("waits", Step("waits", lambda: now[0] >= 100)),
                       ("works", Step("works", lambda: True))], 300, {})
    assert had["works"][0] == 2 * 300 / 40      # (all of a cycle's time)
    assert had["waits"] and sum(had["works"]) + sum(had["waits"]) == 300


def test_the_turns_are_paid_for_what_is_asked_for():
    """units.py: what is in code that is run and not counted is worth no
    more to the search that finds it than the runs it made for it"""
    import units

    class G:
        covered = {(1, True), (1, False), *((n, True) for n in range(8, 24))}
        witnesses = [0, 0]

        def is_goal(self, d):
            return d < 8
    assert units.had_by(G()) == (2, 16, 2)
    assert units.paid_for((0, 0, 0), (2, 16, 2)) == 2 + 2
    assert units.paid_for((2, 0, 1), (2, 1, 4)) == 1


def test_what_sets_a_flag_is_cleared_out_of_the_way_in_one_run(
        tmp_path_factory):
    """programs/PERMIT.cbl looks at sixteen fields one after the other,
    sets one flag for whichever is wrong and gives a message for the
    first.  A field put right by itself changes nothing that can be
    seen; what waits for no field to be wrong is had by all of them put
    right in one run, and a later field's message by all before it
    (clear.py)."""
    pytest.importorskip("z3")
    out, rep = search(tmp_path_factory, "permit", own_program("PERMIT"),
                      method="units", seconds=60)
    assert rep["outcomes_possible"] == 58
    assert rep["outcomes_covered"] >= 56
    assert rep["stats"]["real_mismatch"] == 0


def test_what_waits_for_a_callers_word_waits_at_the_other_caller(
        tmp_path, monkeypatch):
    """programs/PORTER.cbl makes a note whichever way it goes, and each
    caller says what kind.  The long note's outcomes wait behind a test
    that is true on every run and reads no input.  The same number then
    waits at the gate in front of the caller that asks for a long one
    (routes.py)."""
    pytest.importorskip("z3")
    import follow
    import witgen
    seen = {}

    def run(self, seconds, source=None):
        assert self.begin(seconds)
        code = self.static
        seen["ways"] = {a: n for a, n in self.wanted().items() if n > 1}
        seen["line"] = {d: self.line[d] for d in code.label_of}
        self.end()
    monkeypatch.setattr(follow.Search, "run", run)
    witgen.main(["--source", str(own_program("PORTER")), "--out",
                 str(tmp_path / "out"), "--seconds", "10", "--method",
                 "follow"])
    source = own_program("PORTER").read_text().splitlines()
    ways = {(source[seen["line"][d] - 1].strip(), way): n
            for (d, way), n in seen["ways"].items()}
    assert ways == {("IF KIND-OF-NOTE = SHORT-NOTE", False): 9,
                    ("IF GATE-KEY = 4711", True): 10}


def test_what_an_answer_decides_waits_at_the_test_of_the_answer(
        tmp_path, monkeypatch):
    """programs/PARCELS.cbl: the only caller that says another kind of
    label does so under a test of what a paragraph answers that is not
    the program's own.  The route ends at that test, which is what the
    search of requests can ask for; gone into, that paragraph led to a
    decision of its own that nothing asks for (routes.py, asks)."""
    pytest.importorskip("z3")
    import follow
    import routes
    import witgen
    seen, end = {}, follow.Search.end

    def look(self):
        if self.request_ranges and "asks" not in seen:
            text = own_program("PARCELS").read_text().splitlines()
            at = {text[self.line[d] - 1].strip(): d for d in self.line}
            kind = at["IF KIND-NOW = PLAIN-LABEL"], False
            # (what the run with no card goes)
            gone = {(d, v) for w in self.g.witnesses[:1] for d, v in w.trail}
            for name, asks in ("asks", self.request_ranges), ("into", {}):
                r = routes.Routes(self.p, (), self.start, (), asks)
                cost, a = r.first_for(kind, gone)
                seen[name] = cost // routes.STEP, text[
                    self.line[a[0]] - 1].strip(), a[1]
        end(self)
    monkeypatch.setattr(follow.Search, "end", look)
    out = tmp_path / "out"
    witgen.main(["--source", str(own_program("PARCELS")), "--out", str(out),
                 "--seconds", "10", "--method", "units", "--solvers", "0",
                 "--skip-paragraphs", "^ASK-"])
    assert seen["asks"] == (1, "IF SHELF-STATE = '23'", True)
    assert seen["into"][0] == 2 and "EMPTY" in seen["into"][1]
    summary = json.loads((out / "report.txt.json").read_text())
    assert summary["goal_outcomes_covered"] == 8
    assert "is stopped by" not in log_of(out)


def test_a_word_passed_on_from_hand_to_hand_is_followed_to_its_start(
        tmp_path, monkeypatch):
    """programs/ERRANDS.cbl does its last work for a word that is moved
    from item to item and said under a flag, that is set under a flag,
    and so on four times.  Whatever waits for the word waits at the one
    test that reads input; and the test for a word nobody ever says has
    no route (routes.py)."""
    pytest.importorskip("z3")
    import follow
    import witgen
    import routes
    seen = {}

    def run(self, seconds, source=None):
        assert self.begin(seconds)
        r = routes.Routes(self.p, (), self.start)
        text = own_program("ERRANDS").read_text().splitlines()
        at = {text[self.line[d] - 1].strip(): d for d in r.g.cond}
        # (what a run with one slip that says nothing goes)
        gone = {(d, False) for d in r.g.test} | {
            (d, True) for d in r.g.test if d not in r.g.cond}
        for what in ('IF WORD-DONE = "FAR"', 'IF NOD-4 = "Y"',
                     'IF NOD-1 = "Y"', 'IF SLIP-KEY = 4711',
                     'IF WORD-DONE = "NONE"'):
            got = r.first_for((at[what], True), gone)
            seen[what] = got and (got[0] // routes.STEP, got[1] and (
                text[self.line[got[1][0]] - 1].strip(), got[1][1]))
        # (a program too large to look at all of it: what was found by
        # then is not thrown away)
        few = {}
        for routes.MOST in (400, 600, 100000):
            got = r.first_for((at['IF NOD-4 = "Y"'], True), gone)
            few[routes.MOST] = got[0] // routes.STEP, got[1] and self.line[got[1][0]]
        seen["few"] = few
        self.end()
    monkeypatch.setattr(follow.Search, "run", run)
    monkeypatch.setattr(routes, "MOST", routes.MOST)
    witgen.main(["--source", str(own_program("ERRANDS")), "--out",
                 str(tmp_path / "out"), "--seconds", "10", "--method",
                 "follow"])
    ways = [seen["few"][n] for n in (400, 600, 100000)]
    assert [n for n, _ in ways] == sorted({n for n, _ in ways})
    assert all(line for _, line in ways)
    seen.pop("few")
    gate = ("IF SLIP-KEY = 4711", True)
    assert seen == {
        'IF WORD-DONE = "FAR"': (5, gate), 'IF NOD-4 = "Y"': (4, gate),
        'IF NOD-1 = "Y"': (1, gate), 'IF SLIP-KEY = 4711': (0, None),
        'IF WORD-DONE = "NONE"': None}


def test_a_count_raised_by_this_or_that_is_followed_in_no_time(tmp_path):
    """programs/ERRANDS.cbl raises one count by 1, 5, 7 or 9 a slip.  All
    the values it may have were worked with one by one: the more slips,
    the more of them, made anew at every slip, and one ADD took longer
    than there was time (terms.CHOICES, terms.UNTIL)."""
    pytest.importorskip("z3")
    import time
    import witgen
    out, t0 = tmp_path / "out", time.time()
    witgen.main(["--source", str(own_program("ERRANDS")), "--out", str(out),
                 "--seconds", "10", "--method", "units", "--solvers", "0"])
    assert time.time() - t0 < 60
    summary = json.loads((out / "report.txt.json").read_text())
    assert summary["outcomes_covered"] == 21
    log = log_of(out)
    assert "units: follow: " in log
    assert "its terms were too many" not in log


def test_a_computed_result_no_one_looks_at_is_not_wrong():
    """NUMVAL of digits has a formula, and what the solver took for the
    runtime's result is then looked at by no one.  It was held to be wrong,
    and the answer thrown away, once for every number of a screen."""
    z3 = pytest.importorskip("z3")
    import types
    import follow
    import solve
    import terms as T
    T.reset()
    text = [T.var(i) for i in range(3)]
    digits = solve.all_digits(text)
    made = T.opaque("a number", text, 1, lambda d: b"\x07", solve.all_digits)
    goal = T.eq(T.pick(digits, 5, made[0]), 5)
    conv = T.ToZ3(z3, z3.Context())
    conv.add([goal])
    comp = follow.Computed(z3, conv, [goal])
    m = types.SimpleNamespace(conc=dict(enumerate(b"   ")), val={})
    m.ev = types.MethodType(follow.Follow.ev, m)
    said = {}
    for given in (b"919", b"9 X"):
        s = z3.Solver(ctx=conv.ctx)
        s.add(conv.one(goal, "t"), *[
            conv.vars[i] == x for i, x in enumerate(given)])
        # (what it takes for the result where that is of no matter)
        s.add(*[z == (9 if given.isdigit() else 5)
                for z in conv.opaque[0].values()])
        assert str(s.check()) == "sat"
        said[given] = len(comp.wrong(s.model(), m, dict(enumerate(given))))
    assert said == {b"919": 0, b"9 X": 1}


def test_two_searches_that_share_their_turns_both_have_some():
    """clear.together: one whose tries take longer than a turn does not
    leave the other without any"""
    import types
    import clear
    clock = [0.0]

    class One:
        def __init__(self, takes, finds):
            self.got, self.took, self.takes = 0, 0.0, takes
            self.finds, self.turns = finds, 0

        def turn(self, until):
            self.turns += 1
            clock[0] += self.takes
            g.covered.update(object() for _ in range(self.finds))
    g = types.SimpleNamespace(covered=set())
    was, clear.time = clear.time, types.SimpleNamespace(
        time=lambda: clock[0])
    try:
        slow, other = One(9.0, 3), One(1.0, 0)
        turn = clear.together(g, [slow, other])
        for _ in range(60):
            turn(clock[0] + 2.0)
    finally:
        clear.time = was
    assert slow.got == 3 * slow.turns and slow.took > other.took
    assert 0.15 <= other.took / (slow.took + other.took) <= 0.35


def test_terms_are_not_made_past_their_time():
    import time
    import solve
    import terms as T
    T.reset()

    def endless():
        x = T.var(0)
        while True:
            x = T.mk("b", "xor", x, 1)
    t0 = time.time()
    with pytest.raises(TimeoutError):
        solve.deep(endless, by=t0 + 0.5)
    assert time.time() - t0 < 10 and T.UNTIL[0] is None
    T.reset()


def test_a_round_goes_on_from_where_the_one_before_was(tmp_path, capsys):
    """kept.py: what was asked in vain, and the runs that are nearer to
    an outcome than any witness, are there for the next round (--from)."""
    pytest.importorskip("z3")
    import witgen
    first, then = tmp_path / "first", tmp_path / "then"
    common = ["--source", str(own_program("PERMIT")), "--method", "units",
              "--solvers", "0", "--threads", "2"]
    # (too short for the sixteen fields; on a busy machine too short for
    # anything to be asked at all: longer then)
    for seconds in (5, 10, 20):
        shutil.rmtree(first, ignore_errors=True)
        witgen.main([*common, "--out", str(first), "--seconds", str(seconds)])
        kept = json.loads((first / "memory.json").read_text())
        if kept["asked"]:
            break
    assert kept["program"] == "PERMIT" and kept["asked"]
    witnesses = (first / "witnesses.jsonl").read_text()
    assert all(set(r) == {"decision", "way", "by", "entry", "results",
                          "rules"} for r in kept["nearer"])
    assert kept["had"] and "context" in kept
    gone = kept["gone_on"]["follow"]
    assert gone and set(gone.values()) == {1}
    assert {"direct", "follow", "units", "clear"} <= set(kept["paid"])
    capsys.readouterr()
    # (it ends when all is reached; on a busy machine four questions that
    # have no answer in time are half a minute before the last ones)
    witgen.main([*common, "--out", str(then), "--seconds", "150", "--from",
                 str(first / "witnesses.jsonl")])
    assert "from the round before" in capsys.readouterr().out
    assert (first / "witnesses.jsonl").read_text() == witnesses
    summary = json.loads((then / "report.txt.json").read_text())
    assert summary["outcomes_covered"] == 58


def test_the_witnesses_of_the_round_before_are_run_once(tmp_path,
                                                        monkeypatch):
    """The preparation of a round is not to take the time of its search:
    the runs that are made of the witnesses given tell of the context too
    (context.py), their real runs are made at the same time, and what a
    run shows is read in one pass."""
    pytest.importorskip("z3")
    import context
    import witgen
    first, then = tmp_path / "first", tmp_path / "then"
    common = ["--source", str(own_program("PERMIT")), "--method", "units",
              "--solvers", "0", "--threads", "2"]
    witgen.main([*common, "--out", str(first), "--seconds", "8"])
    n, made, watch = len(witnesses(first)), [], context.watch
    assert n > 3
    for f in sorted((first / "logs").glob("w*.trace.jsonl")):
        g = object.__new__(witgen.Gen)
        g.program = "PERMIT"
        events = [json.loads(x) for x in f.read_text().splitlines()]
        got = g.seen(events)
        assert got["trail"] and got["cov"] == g.coverage(events)
        assert got["ctx"] == g.contexts(events)
        assert got["sites"] == [x[:2] for x in g.arrivals(events)]

    def counted(s):
        before = s.g.stats["plays"], s.g.stats["real_runs"], \
            len(s.g.witnesses)
        watch(s)
        made.append((before, s.g.stats["plays"], s.map.seen))
    monkeypatch.setattr(context, "watch", counted)
    # (what they showed is there to be read, if it were not for this:
    # test_runs_are_taken_over_from_the_round_before)
    (first / "memory.runs").unlink()
    witgen.main([*common, "--out", str(then), "--seconds", "5", "--from",
                 str(first / "witnesses.jsonl")])
    (plays, real, kept), after, told = made[0]
    # (one that shows nothing that those before it did not is not kept)
    assert n // 2 < kept <= real <= n and after == plays and told
    assert not list(then.rglob("given*"))
    assert {tuple(x) for w in witnesses(first) for x in w["outcomes"]} <= {
        tuple(x) for w in witnesses(then) for x in w["outcomes"]}


def test_a_routine_for_errors_is_in_the_way_of_who_performs_it_only(
        tmp_path, monkeypatch):
    """programs/ERRDESK.cbl: every step reports what is wrong to one
    routine, which ends the program when that is fatal.  With no run but
    one that ends so at the first card, what comes after waits for a card
    that is right, not for the routine to come back from a fatal error
    (Search.above_open(), Routes.nearest(), Static.above())."""
    pytest.importorskip("z3")
    import follow
    import witgen
    src = own_program("ERRDESK").read_text().splitlines()

    def line(text):
        return next(i for i, x in enumerate(src, 1) if text in x)
    asked = {}
    led = follow.Search.led_through

    def led_through(self, open_):
        if not asked:
            g, of = self.g, {n: d for d, n in self.line.items()}

            def way(text, o):
                return of[line(text)], o
            had, g.covered = g.covered, {
                way("IF DESK-ST NOT = '00'", False),
                (of[line("READ DESK-FILE")], False),
                way("IF DESK-ST NOT = '00' AND", False),
                way("IF AT-END-SW = 'Y'", False),
                way("IF DESK-KIND NOT = 'HD'", True),
                way("WHEN ERR-LEVEL > 8", True)}
            self.behind_at = -1
            come = {d for d, _ in g.covered}
            asked["gates"] = {self.above_open(d, come)
                              for d, n in self.line.items()
                              if d not in come and n < line(" 8000-ERROR.")}
            asked["first"] = way("IF DESK-KIND NOT = 'HD'", False)
            fatal = way("WHEN ERR-LEVEL > 8", False)
            asked["order"] = [asked["first"], fatal]
            asked["above"] = [[x for x in self.static.above(of[line(text)])
                               if x in asked["order"]] for text in (
                "IF DESK-NAME NOT = 'LENDDESK'", "IF N-WARN > 2")]
            g.covered, self.behind_at = had, -1
        return led(self, open_)
    monkeypatch.setattr(follow.Search, "led_through", led_through)
    out = tmp_path / "out"
    witgen.main(["--source", str(own_program("ERRDESK")), "--out", str(out),
                 "--method", "units", "--solvers", "0", "--threads", "2",
                 "--seconds", "30"])
    assert asked["gates"] == {asked["first"]}
    assert asked["above"] == [asked["order"]] * 2
    summary = json.loads((out / "report.txt.json").read_text())
    assert summary["outcomes_covered"] == summary["outcomes_possible"]


def test_a_loop_is_ended_where_runs_take_long(tmp_path, monkeypatch):
    """programs/LOOPS.cbl with runs that take as long as those of a large
    program, or on a busy machine: the time a run that does not end is
    given for its loop is counted in runs too (3 of 30 without this), and
    one that was let go of for its time is taken up again."""
    import direct
    import witgen
    plays = witgen.Gen.plays

    def slowly(self, wits, most=None):
        wits = list(wits)
        time.sleep(0.08 * len(wits))
        return plays(self, wits, most)
    monkeypatch.setattr(witgen.Gen, "plays", slowly)
    common = ["--source", str(own_program("LOOPS")), "--method", "direct",
              "--solvers", "0", "--threads", "1", "--seconds", "90"]
    witgen.main([*common, "--out", str(tmp_path / "a")])
    summary = json.loads((tmp_path / "a" / "report.txt.json").read_text())
    assert summary["outcomes_covered"] == 30
    # ... also where that is too little at first
    monkeypatch.setattr(direct, "STUCK_RUNS", 2)
    witgen.main([*common, "--out", str(tmp_path / "b")])
    summary = json.loads((tmp_path / "b" / "report.txt.json").read_text())
    assert summary["outcomes_covered"] == 30


def test_what_runs_report_alike_is_held_once():
    """Direct.shared(): a long run makes the same decisions with the same
    values thousands of times, and so does the next one."""
    import direct
    d = object.__new__(direct.Direct)
    d.alike = {}

    def event(n, value):
        return {"seq": n, "ev": "decision", "id": 7, "outcome": False,
                "at": {"para": "P", "line": 9}, "parts": [
                    {"n": 1, "op": "=", "result": False, "left": value}]}
    a, b, c = (d.shared(event(*x)) for x in ((1, "A"), (2, "A"), (3, "B")))
    assert a is b and a is not c
    assert c["parts"][0]["left"] == "B"
    node = direct.Node(None, [a, b, c], [0, 0, 0], [], [])
    assert node.trail == [(7, False)] * 3 and node.trail[0] is node.trail[2]


def a_search(runs, decisions, arms=None):
    """follow.Search as far as pick() needs it"""
    import types
    import follow as FL
    s = types.SimpleNamespace(
        g=types.SimpleNamespace(
            is_goal=lambda d: True, covered=set(), table=types.SimpleNamespace(
                decisions=[{"id": d} for d in range(decisions)])),
        stats={"t_on": 0.0}, before={}, mute={}, mute_at={},
        static=arms and types.SimpleNamespace(
            set_arms=lambda d: arms.get(d, ())),
        wanted=lambda: {(d, False): 1 for d in range(decisions)},
        own_time=lambda: 100.0)
    s.writes_new = lambda w, keys: 0
    for name in ("rounds", "last_wrote", "went_on", "worth_on", "pick"):
        setattr(s, name, types.MethodType(getattr(FL.Search, name), s))
    for w in runs:
        w.flipset, w.depth = {(d, not v) for d, v in w.trail}, 0
    FL.HIST.clear()
    return s


def test_a_run_gone_on_from_in_rounds_before_is_worth_less():
    """follow.Search.pick(): the witnesses are the same in the next round,
    and so would be their order."""
    import kept
    from witgen import Witness
    runs = [Witness(None, [{"status": s}], "") for s in ("00", "10", "23")]
    for w, ways in zip(runs, (3, 2, 1)):
        w.trail = [(d, True) for d in range(ways)]
    s = a_search(runs, 3)
    every = {(d, False) for d in range(3)}
    assert s.pick(list(runs), every) is runs[0]
    s.before = {"follow": {kept.run_id(runs[0]): 1}}
    for w in runs:
        del w.rounds
    assert s.pick(list(runs), every) is runs[1]
    s.before = {"requests": s.before["follow"]}
    for w in runs:
        del w.rounds
    assert s.pick(list(runs), every) is runs[0]
    # (nor is one taken for what read no input on the runs before)
    runs[2].trail, runs[2].flipset = [(3, True)], {(3, False)}
    s = a_search(runs, 4)
    for _ in range(3):
        s.went_on("follow", runs[0], runs[0].flipset, runs[0].flipset)
    assert s.pick(list(runs), every | {(3, False)}) is runs[2]


def test_the_run_where_something_else_wrote_an_item_is_taken():
    """What nothing could be asked about on a run is so on every run
    where the same statement wrote last what the decision tests, and is
    not known of the others: decision 2 is blank after the way 0 true, on
    ten runs; the eleventh comes there by 1 true."""
    import follow as FL
    from witgen import Witness
    runs = [Witness(None, [{"status": str(i)}], "") for i in range(11)]
    for i, w in enumerate(runs):
        w.trail = [(1, i == 10), (0, i != 10), (2, True)] \
            + [(3, True)] * (i != 10)
    s = a_search(runs, 4, {2: [(0, True), (1, True)]})
    open_ = {(2, False), (3, False)}
    s.wanted = lambda: {(2, False): 20, (3, False): 1}
    assert s.last_wrote(runs[0], {2})[2] == {(0, True)}
    assert s.last_wrote(runs[10], {2})[2] == {(1, True)}
    one = s.pick(list(runs), open_)
    assert one is not runs[10]
    s.went_on("follow", one, open_, {(2, False)})
    FL.HIST[2, False] = 100 * FL.STALE      # (nor had it an answer)
    try:
        left = [w for w in runs if w is not one]
        assert s.pick(left, open_) is runs[10]
        # (and once that one was gone on from, it is as the others)
        s.went_on("follow", runs[10], open_, {(2, False)})
        assert s.pick(left, open_) is not runs[10]
    finally:
        FL.HIST.clear()


def test_a_round_leaves_no_search_out(monkeypatch):
    """units.in_turns(): the search that found most in the round before
    is first; one that took too much then waits, but not all the round."""
    import types
    import units
    now, order = [0.0], []
    monkeypatch.setattr(units, "time",
                        types.SimpleNamespace(time=lambda: now[0]))
    g = types.SimpleNamespace(t0=0.0, covered=set(), witnesses=[],
                              deadline=0, log=print, is_goal=lambda d: True)

    def finds(until):
        order.append(("finds", now[0]))
        g.covered.add((len(g.covered), True))
        now[0] = until

    def owes(until):
        order.append(("owes", now[0]))
        now[0] = until + 100            # (one question of it: 100 s)
    steps = [("owes", owes), ("finds", finds)]
    told = {"finds": [90, 10, 0], "owes": [0, 60, 500]}
    total, took, paid = units.in_turns(g, steps, 600, told)
    owed = [at for name, at in order if name == "owes"]
    assert order[0] == ("finds", 0.0) and 200 <= owed[0] < 400, order
    assert total[0] == 0 < total[1] and took[1] > took[0] >= 100
    assert paid["owes"][2] > 0 == paid["finds"][2]
    # (with nothing told, in the order given)
    now[0], order[:] = 0.0, []
    units.in_turns(g, steps, 600, {})
    assert [x[0] for x in order[:2]] == ["owes", "finds"]


def test_a_search_goes_on_after_an_error(monkeypatch):
    """units.in_turns(): what a search was at when it failed is behind it;
    it has turns again, unless it fails time and again.  stalls.txt says
    where it was."""
    import types
    import stalls
    import units
    now, turns = [0.0], {"once": 0, "always": 0}
    monkeypatch.setattr(units, "time",
                        types.SimpleNamespace(time=lambda: now[0]))
    g = types.SimpleNamespace(t0=0.0, covered=set(), witnesses=[], errors={},
                              deadline=0, log=print, is_goal=lambda d: True)

    def step(name):
        def turn(until):
            now[0] = until
            turns[name] += 1
            if name == "always" or turns[name] == 1:
                raise ValueError(name)
            g.covered.add((len(g.covered), True))
        return turn
    units.in_turns(g, [(n, step(n)) for n in turns], 600, {})
    assert turns["always"] == units.ERRORS == 3 < turns["once"]
    assert {k: len(v) for k, v in g.errors.items()} == {"once": 1, "always": 3}
    said = stalls.spent({"spent": {"once": [5, 60, *g.errors["once"]]}})
    assert said[0] == "  once 60 s (found 5)"
    assert re.fullmatch(r"  once was stopped by ValueError at test_direct\.py:"
                        r"\d+", said[1]) and len(said) == 2


def test_characters_that_are_digits_and_no_numbers(tmp_path_factory):
    """programs/METERS.cbl compares with X"B2" (a small 2): what holds it
    is no number, whatever str.isdigit() says of it."""
    pytest.importorskip("z3")
    out, summary = search(tmp_path_factory, "meters", own_program("METERS"),
                          method="units", seconds=20)
    assert summary["outcomes_covered"] == summary["outcomes_possible"]


def test_known_runs_are_looked_at_in_the_time_there_is(monkeypatch):
    """Direct.absorb(): runs another search or the round before found are
    many, and each may take seconds to look at: one at least, the others
    in the next turns.  No more runs are asked for than end in time."""
    import types
    import direct
    now, looked = [0.0], []
    monkeypatch.setattr(direct, "time",
                        types.SimpleNamespace(time=lambda: now[0]))
    d = object.__new__(direct.Direct)
    d.g = types.SimpleNamespace(witnesses=list(range(9)), run_cost=0.0,
                                threads=2)
    d.expanded, d.rounds, d.partways = 0, set(), set()

    def node_of(w):
        now[0] += 2.0
        looked.append(w)
        return types.SimpleNamespace(trail=[], events=[])
    d.node_of, d.in_rounds = node_of, lambda trail: set()
    d.keep = d.expand = d.vary = lambda node: None
    assert d.absorb(until=5.0) is False and looked == [0, 1, 2]
    assert d.absorb(until=5.0) is False and looked == [0, 1, 2, 3]
    assert d.absorb() is True and looked == list(range(9))
    now[0] = 0.0
    assert d.in_time(10.0) == direct.BATCH      # (not known yet)
    d.g.run_cost = 0.001
    assert d.in_time(10.0) == direct.BATCH
    d.g.run_cost = 1.0
    assert d.in_time(10.0) == 10
    assert d.in_time(0.5) == d.in_time(-5.0) == 2


def test_a_stall_report_says_nothing_of_the_program(tmp_path, monkeypatch):
    """stalls.txt: what outcomes wait for and what was tried, with no
    word of the program in it; stalls.jsonl has the lines.  Rounds are
    added up.  (Without reach.py, which shows that no input takes the one
    outcome that is open here: a large program may have it out of time.)"""
    pytest.importorskip("z3")
    import stalls
    import witgen
    monkeypatch.setattr(witgen.Gen, "find_unreachable", lambda *a, **k: None)
    out = tmp_path / "out"
    source = own_program("ERRANDS")
    witgen.main(["--source", str(source), "--out", str(out), "--seconds",
                 "10", "--method", "units", "--solvers", "0"])
    said = (out / "stalls.txt").read_text()
    total, *rows = map(json.loads, open(out / "stalls.jsonl"))
    assert total["open"] == sum(r["behind"] + r["itself"] for r in rows) \
        + total["nothing"]
    never = [r for r in rows if r["no_route"]]
    lines = source.read_text().splitlines()
    assert [lines[r["line"] - 1].strip() for r in never] == [
        'IF WORD-DONE = "NONE"']
    assert "NO ROUTE" in said and "constants" in said
    words = {w for line in lines[13:] if line[6:7] != "*"
             for w in re.findall(r"[A-Z][A-Z0-9]*-[A-Z0-9-]+|4711|\"\w{3,}\"",
                                 line)}
    assert len(words) > 20
    assert not [w for w in words if w.strip('"') in said]
    assert not re.search(r"\bline \d|decision \d", said)
    rows2, head = stalls.added([out, out])
    assert [x[:7] for x in head] == ["round 1", "  befor", "round 2",
                                     "  befor"] and rows2[0]["rounds"] == 2
    assert re.search(r"before the search \d+ s, direct \d+ s \(found \d+\)",
                     said)
    a, b = rows[0]["tries"], rows2[0]["tries"]
    assert all(b[k] == 2 * n for k, n in a.items() if isinstance(n, int))


def test_what_a_statement_writes_and_where_a_value_comes_from(tmp_path):
    """routes.py: STRING, INSPECT and COMPUTE write some of their items and
    only read the others; READ ... INTO gives an item what a file has."""
    pytest.importorskip("z3")
    import routes
    import solve
    import witgen
    seen = {}
    for name in ("FINDCARD", "SOLVE"):
        out = tmp_path / name
        witgen.main(["--source", str(own_program(name)), "--out", str(out),
                     "--seconds", "2", "--method", "units", "--solvers", "0"])
        seen[name] = p = solve.Program(out / "build", name)
        p.routes = routes.Routes(p)
    p = seen["FINDCARD"]
    first = {p.routes.g.cond[d["id"]]["l"].get("f"): p.routes.comes_from(
        d["id"]) for d in p.decisions if "cmp" in (
            p.routes.g.cond.get(d["id"]) or {})}
    assert first[p.by_name["CARD-CODE"]["id"]] == ["a file"]
    assert first[p.by_name["MORE"]["id"]] == ["constants"]
    p = seen["SOLVE"]
    r, text = p.routes, own_program("SOLVE").read_text().splitlines()

    def given(verb):
        """The operands of the statements that begin so, and those of
        them that are written"""
        ops, wrote = set(), set()

        def every(x):
            for y in x.values() if isinstance(x, dict) else x \
                    if isinstance(x, list) else ():
                every(y)
            if isinstance(x, dict) and isinstance(x.get("f"), int):
                ops.add(x["f"])

        def look(x):
            if isinstance(x, dict) and "stmt" in x and "body" in x and \
                    text[x["line"] - 1].split()[:1] == [verb]:
                for y in x["body"]:
                    if "do" in y or "op" in y:
                        every(y)
                        wrote.update(w[0][:3] for w in r.written("leaf", y))
            for y in x.values() if isinstance(x, dict) else x \
                    if isinstance(x, list) else ():
                look(y)
        look(p.code)
        assert ops and wrote
        return {p.fields[f]["name"] for f in ops}, {
            p.fields[f]["name"] for f in ops
            if r.of({"f": f})[0][:3] in wrote}
    for verb in ("STRING", "COMPUTE"):
        ops, wrote = given(verb)
        assert wrote and wrote < ops, verb


def test_a_program_that_sees_its_input_end_is_given_more(tmp_path_factory):
    """programs/LENDSTAL.cbl tests itself whether the cards are at their
    end: given a card there, a request does not return what it returned
    in the run.  It is let return something else (Chain, loose), and the
    real run says what comes of it: what the twenty-fifth loan has takes
    a card for each of some hundred and thirty requests before it.  The
    four outcomes left can be had by no input (more than forty loans of
    forty, loan 0)."""
    pytest.importorskip("z3")
    _, summary = search(
        tmp_path_factory, "lendstal", own_program("LENDSTAL"),
        method="units", seconds=90, more=(
            "--skip-paragraphs", "^(NEXT-CARD|SEEK-CARD|TAKE-NOTES|ASK-.*)$"))
    assert summary["goal_outcomes_possible"] == 36
    assert summary["goal_outcomes_covered"] == 32
    assert summary["stats"]["real_mismatch"] == 0


def test_runs_that_do_not_end_wait_for_their_turn(tmp_path_factory):
    """programs/BELLHOP.cbl goes on for good until a note says that there
    are no more guests, and with no cards left nobody says so: nearly
    every run is one that does not end.  They are given an end in a part
    of the time, the best first, and the search has the rest.  What is
    behind the loop wants a guest in one round and the note in the next:
    a card put in between, that is not made the last one though that is
    the nearest way out of the routine that reads it (unroll()'s others).
    Such passes have a part of the passes' time and not most of it.
    (Open stays what two guests and the note after them give.)"""
    pytest.importorskip("z3")
    import unroll
    out, summary = search(
        tmp_path_factory, "bellhop", own_program("BELLHOP"),
        method="units", seconds=90, more=(
            "--skip-paragraphs", "^(NEXT-CARD|SEEK-CARD|TAKE-NOTES)$"))
    assert summary["goal_outcomes_possible"] == 44
    assert summary["goal_outcomes_covered"] >= 43
    assert summary["stats"]["real_mismatch"] == 0
    n, some, every = re.findall(
        r"unroll: (\d+) of the passes were made again with a choice left as "
        r"it was: ([\d.]+) of ([\d.]+) s", log_of(out))[-1]
    # (the last of them began before the part was used up)
    assert int(n) and float(some) <= unroll.OTHERS_SHARE * float(every) \
        + unroll.OTHERS_LEAST + 1


@pytest.mark.parametrize("slower", [0.05, 0.15])
def test_where_runs_take_longer_as_much_is_found(
        slower, tmp_path_factory, monkeypatch):
    """programs/BELLHOP.cbl where every batch of runs takes a little
    longer, as with a larger program.  The record that opens what is
    behind the loop is put in at the second place that is tried: a turn
    has to be long enough for that, or what it cuts off has to be gone on
    with in the next (Search.unrolls)."""
    pytest.importorskip("z3")
    import direct
    plays = direct.Direct.plays

    def slow(self, *a, **k):
        time.sleep(slower)
        return plays(self, *a, **k)
    monkeypatch.setattr(direct.Direct, "plays", slow)
    _, summary = search(
        tmp_path_factory, "bellhop", own_program("BELLHOP"),
        method="units", seconds=90, more=(
            "--skip-paragraphs", "^(NEXT-CARD|SEEK-CARD|TAKE-NOTES)$"))
    assert summary["goal_outcomes_covered"] >= 43
    assert summary["stats"]["real_mismatch"] == 0


def a_put_in(monkeypatch, a_pass=0.0):
    """(a search that puts records in, and the passes it asks for)"""
    import types

    import unroll
    NS, calls = types.SimpleNamespace, []
    st = dict(t_pass=0.0, t_run=0.0, t_unmade=0.0, gates=0, puts=0,
              firsts=0, t_first=0.0)

    def vain(search, w, f, real, x, log, until, put, first, only=False,
             passes=None, step=False, again=True):
        calls.append((x[0], put, first[0], passes, again))
        time.sleep(a_pass)
        st["t_pass"] += (passes or 8) * 0.2
    monkeypatch.setattr(unroll, "unroll", vain)
    s = NS(g=NS(covered={(4, True)}, ends=()), ustats=st, owed=[],
           graph=NS(test=dict.fromkeys(range(1, 9))), udone=set(),
           ufirst=set(), unput={}, wanted=lambda: {}, tell=lambda *a: None,
           own_time=lambda: 10.0, ran_past=lambda *a: False)
    return s, calls


def test_each_record_to_put_in_has_its_first_pass_before_any_has_all(
        monkeypatch):
    """A run that was followed may give dozens of records to put in, and
    where all the passes of one take what there is for a turn, the one
    that would have given something at once is never tried: each has
    its first pass first, and what the time ends is kept for later."""
    import types

    import follow
    S, w = follow.Search, types.SimpleNamespace(key=lambda: "w", id=1)
    s, calls = a_put_in(monkeypatch)
    arms = ((7, True), (8, False))
    puts = [((d, True), 20 + d, arms) for d in range(1, 7)]
    s.put_in = lambda *a: S.put_in(s, *a)
    S.put_in(s, w, "f", [], puts, time.time() + 9)
    # (its part of the time is 0.3 of 10 s and a second: five first
    # passes of 0.2 s, not of what was taken; then two with all their
    # passes of 1.6 s; the rest is owed)
    first = [(d, 20 + d, arms, 1, False) for d in (1, 2, 3, 5, 6)]
    assert calls == first + [(d, 20 + d, arms, None, True) for d in (1, 2)]
    assert s.owed == [(w, "f", [], puts[2:], False)]
    # (the next turn goes on with those, and makes no first pass again)
    del calls[:]
    s.own_time = lambda: 30.0
    S.pay(s, time.time() + 9)
    assert calls == [(d, 20 + d, arms, None, True) for d in (3, 5, 6)]
    assert not s.owed
    # (those that know what the record is for have few passes as it is)
    del calls[:]
    S.put_in(s, w, "f", [], [((7, True), 3, arms)], time.time() + 9, True)
    assert [c[3:] for c in calls] == [(follow.UNMADE_PASSES, True)]


def test_the_next_round_is_told_what_records_were_not_put_in(
        tmp_path, monkeypatch):
    """Where following one run is all a round has time for, what that
    run says is to be put in would be lost with it."""
    import types

    import follow
    import kept
    from witgen import Witness
    NS = types.SimpleNamespace

    def parts(covered=()):
        g = NS(witnesses=[], program="P", table=NS(decisions=[0] * 9),
               said=[], runs=None, covered=set(covered), out=tmp_path,
               log=lambda x: None)
        s = NS(gone_on={}, before={}, mute={}, mute_at={}, owed=[])
        c = [NS(name="clear", failed={}, nearer={}, map=None)]
        return g, s, NS(fail={}, tried={}), c
    arms = ((7, True), (8, False))
    w = Witness(None, [{"status": "00"}, {"status": "10"}], "", [])
    g, s, t, c = parts([(4, True)])
    s.owed = [(w, "f", ["real"], [((3, True), 1, arms), ((4, True), 0, arms)],
               False), (w, "f", ["real"], [((4, True), 0, ())], True)]
    kept.save(g, s, t, c)
    g, s, t, c = parts()
    kept.load(g, s, t, c, tmp_path / "witnesses.jsonl")
    # (not what was taken since)
    [(w2, f, real, puts, unmake)] = s.owed
    assert w2.key() == w.key() and f is None and not unmake
    assert puts == [((3, True), 1, arms)]
    # (the run is as followed() gives it: made, not followed again)
    s2, calls = a_put_in(monkeypatch)
    s2.owed, s2.g.witnesses = s.owed, [NS(key=w.key, id=7)]
    s2.plays = lambda ws: [{"end": True, "trail": [[3, False]],
                            "externals": []}]
    seen = []
    s2.put_in = lambda w, f, real, puts, until, unmake: seen.append(
        (w.id, f.id, f.results, f.rules, real, puts, unmake))
    monkeypatch.setattr(follow, "as_given", lambda dg: ["as given"])
    follow.Search.pay(s2, time.time() + 9)
    assert seen == [(7, 7, ["as given"], [], [(3, False)], puts, False)]


def test_a_try_from_runs_that_did_not_come_there_is_no_failure_later():
    """What is in the way of an outcome is cleared from the run nearest to
    it.  Tried in vain before any run came to its decision, it is not put
    behind the others once one does."""
    import types

    import clear
    NS = types.SimpleNamespace
    g = NS(covered=set(), witnesses=[None])
    worth = {(5, False): 8, (6, False): 6}
    cl = clear.Clear(NS(wanted=lambda: worth, g=g, told={}, map=None,
                        static=NS(writers=lambda n: [(1, True)])))
    cl.go = lambda key, until: False
    cl.turn(float("inf"))
    assert cl.keys() == [(5, False), (6, False)]
    g.covered.add((6, True))
    assert cl.keys() == [(6, False), (5, False)]
    # (one that fails from there is a failure)
    cl.turn(float("inf"))
    assert cl.failed == {(5, False): 2, (6, False): 1}
    assert cl.keys() == [(6, False), (5, False)]


def test_what_was_copied_is_set_before_it_was_copied(tmp_path_factory):
    """programs/CLOAKS.cbl looks, after its loop, at a coat as it was
    when it was hung up; the coat itself is cleared by then.  What the
    copy has of it is set by a card before the copy was made, not by the
    last one before the test; of the copy only what is tested; and of a
    table the element that is looked at, by a part of it."""
    pytest.importorskip("z3")
    _, summary = search(tmp_path_factory, "cloaks", own_program("CLOAKS"),
                        method="follow", seconds=30)
    assert summary["outcomes_covered"] == 30
    assert summary["stats"]["real_mismatch"] == 0


def test_a_record_is_put_in_before_the_copy(tmp_path_factory):
    """programs/SATCHELS.cbl has the same with cards that name the item
    they set, and a routine that holds back the card it read too many:
    direct.py puts one in before the copy, in the round that made it."""
    _, summary = search(tmp_path_factory, "satchels",
                        own_program("SATCHELS"), seconds=45)
    assert summary["outcomes_covered"] == 22
    assert summary["stats"]["real_mismatch"] == 0


def test_a_run_that_was_followed_is_let_go_of(tmp_path, monkeypatch):
    """The terms of a run followed are gigabytes with a large program.
    Nothing a model has refers to the model: it is gone when nobody uses
    it, not at some collection of garbage (here there is none).  And of
    the runs made only so many are remembered."""
    pytest.importorskip("z3")
    import gc
    import weakref
    import direct
    import follow
    import witgen
    models, most, made = [], [0], follow.Follow.__init__

    def init(self, *a, **k):
        models[:] = [r for r in models if r() is not None]
        most[0] = max(most[0], len(models))
        models.append(weakref.ref(self))
        most.append(1)
        made(self, *a, **k)
    monkeypatch.setattr(follow.Follow, "__init__", init)
    monkeypatch.setattr(direct, "SHOWN", 20000)
    was = gc.isenabled()
    gc.disable()
    try:
        witgen.main(["--source", str(own_program("BELLHOP")), "--out",
                     str(tmp_path / "out"), "--method", "units",
                     "--seconds", "30", "--seed", "1", "--solvers", "0",
                     "--skip-paragraphs",
                     "^(NEXT-CARD|SEEK-CARD|TAKE-NOTES)$"])
    finally:
        if was:
            gc.enable()
    assert len(most) > 8            # (so many were followed)
    # (one that asks for what a routine gives has a model of each of
    # its requests beside it)
    assert most[0] <= 4
    rep = json.loads((tmp_path / "out" / "report.txt.json").read_text())
    assert rep["goal_outcomes_covered"] >= 30


def test_units_of_a_proxy_do_what_the_program_does(tmp_path_factory, capsys):
    """cobc -fcobul-proxy: a second program from the same source, whose
    paragraphs are run one at a time (proxy.py).  From the states real
    runs came to, each unit ends as in the program, with the same
    decisions and the same storage; and one is run from a state no run
    was in, on into the next."""
    import proxy
    import witgen
    out, _ = search(tmp_path_factory, "bridge3", own_program("BRIDGE"),
                    method="all", seconds=8)
    build = tmp_path_factory.mktemp("proxied") / "build"
    command, name, _ = witgen.build(own_program("BRIDGE"), [], build,
                                    proxy=True)
    assert proxy.main(["--build", str(build), "--program", name, "--from",
                       str(out / "witnesses.jsonl")]) == 0
    said = capsys.readouterr().out
    assert "15 the same, 0 not, 0 did not end in either" in said
    units = proxy.Units(build, name)
    where = build / "proxy"
    p = proxy.Proxy(where, units, [str(where / name)], None, name, "file", ())
    try:
        first = p.start()
        ids = {f["name"]: f["id"] for f in units.table["fields"]}
        u = next(u for u in units.units if units.named(u) == "GET-TICKET")
        top = ids["TICKET-ST"]
        got = p.call(first, u, results=[{"status": "00"}], keep=True)
        assert got["exit"] == ("returned", None)
        assert bytes.fromhex(got["state"][top]) == b"00"
        # (from the state that one left, with an item set)
        then = p.call(got["next"], u, sets=[(ids["NO-MORE"], b"Y".hex())],
                      results=[{"status": "10"}])
        assert then["exit"] == ("returned", None)
        assert not then["externals"]        # it does not read again
    finally:
        p.close()


def test_a_write_outside_a_table_is_followed(tmp_path_factory, capsys):
    """programs/PIGEONS.cbl puts what it reads into the element of a
    table that the record names, and looks at that element again,
    without looking at the number first: with 0 the compiled program
    writes before the first element, where no item of its own is, reads
    there, and goes on.  So does the model (what it reads there it
    takes as empty): the run is followed decision for decision, and
    what is tested after it can be asked for."""
    pytest.importorskip("z3")
    # (the last of them comes after 20 to 30 s, on a busy machine later;
    # now and then this method alone gives up before it has that one, which
    # units finds in seconds)
    out, summary = search(tmp_path_factory, "pigeons", own_program("PIGEONS"),
                          method="follow", seconds=75)
    assert summary["outcomes_covered"] >= 12
    assert summary["stats"]["real_mismatch"] == 0
    said = capsys.readouterr().out
    assert "(0 not as the run went" in said


@pytest.mark.parametrize("method", ["units", "follow"])
def test_an_altered_jump_is_followed(tmp_path_factory, method):
    """programs/TURNS.cbl: which paragraph a card comes to is what an
    ALTER at the card before has made of it.  With the ALTER not told by
    the compiler, all that is behind it was shown to be taken by no
    input, and nothing was said to be open."""
    pytest.importorskip("z3")
    out, _ = search(tmp_path_factory, "turns" + method, own_program("TURNS"),
                    method=method, seconds=40)
    assert "unreachable: 0 outcomes" in log_of(out)
    assert not (out / "not_reached.jsonl").read_text().strip()


def test_an_alter_that_is_not_told_shows_nothing_impossible(tmp_path):
    """The code of a compiler that did not know of ALTER"""
    import solve
    from reach import Reach
    compile_prog(FORK_COBC, own_program("TURNS"), tmp_path,
                 flags=["-fcobul", "-fcobul-decisions", "-fcobul-code"])
    p = solve.Program(tmp_path, "TURNS")
    assert [len(x) for x in p.altered.values()] == [2]
    assert Reach(p, {}).impossible() == []
    f = tmp_path / "TURNS.cobul.code.json"
    old = json.loads(f.read_text())
    for x in solve.inside(old["code"]):
        if "alter" in x:
            x.clear()
            x["unknown"] = 30
    f.write_text(json.dumps(old))
    r = Reach(solve.Program(tmp_path, "TURNS"), {})
    assert r.impossible() is None and "ALTER" in r.gave_up


def test_a_jump_to_none_of_its_places_goes_on(tmp_path):
    """programs/FORKS.cbl: what comes after GO TO ... DEPENDING ON has a
    way from the start (the graph the routes are found in)"""
    import routes
    import solve
    compile_prog(FORK_COBC, own_program("FORKS"), tmp_path,
                 flags=["-fcobul", "-fcobul-decisions", "-fcobul-code"])
    r = routes.Routes(solve.Program(tmp_path, "FORKS"))
    (at,) = r.g.test.values()
    assert r.inside[at]


def test_an_evaluate_of_many_whens_is_gone_through_at_once(tmp_path):
    """What is known of storage at the end of an EVALUATE is what all its
    WHENs know.  Each of 400 puts something into an item of its own: once
    each of them made all that was known be gone through again, and a
    program with two such EVALUATEs took minutes, whatever the time it
    was given.  (The time is not looked at closely: it was 60 times as
    much.)"""
    import solve
    from reach import Reach
    n = 400
    items = "".join(f"          05 W-I{i:03d} PIC X(4).\n" for i in range(n))
    whens = "".join(f"             WHEN 'K{i:03d}'\n"
                    f"               MOVE W-TEXT TO W-I{i:03d}\n"
                    for i in range(n))
    tests = "".join(f"           IF W-I{i:03d} = 'LAST' DISPLAY '{i}'.\n"
                    for i in range(0, n, 40))
    (tmp_path / "MANYWH.cbl").write_text(f"""\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. MANYWH.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 W-KEY PIC X(4).
       01 W-TEXT PIC X(4).
       01 W-KIND PIC X VALUE 'N'.
       01 W-ITEMS.
{items}       PROCEDURE DIVISION.
       MAIN-P.
           MOVE SPACES TO W-ITEMS.
           PERFORM ONE-P 5 TIMES.
{tests}           IF W-KIND = 'X' DISPLAY 'NEVER'.
           STOP RUN.
       ONE-P.
           ACCEPT W-KEY.
           ACCEPT W-TEXT.
           EVALUATE W-KEY
{whens}             WHEN OTHER
               MOVE 'O' TO W-KIND
           END-EVALUATE.
""")
    compile_prog(FORK_COBC, tmp_path / "MANYWH.cbl", tmp_path,
                 flags=["-fcobul", "-fcobul-decisions", "-fcobul-code"])
    p = solve.Program(tmp_path, "MANYWH")
    init = {r: b" " * size for r, size in p.sizes.items()}
    init[p.root[p.by_name["W-KIND"]["id"]]] = b"N"
    t0 = time.time()
    r = Reach(p, init)
    # 'X' is never put into W-KIND: that alone
    assert r.impossible() == [(n // 40, True)], r.gave_up
    assert time.time() - t0 < 10
    # ... and the time it is given is kept to
    r = Reach(p, init, seconds=0.01)
    t0 = time.time()
    assert r.impossible() is None and "not done" in r.gave_up
    assert time.time() - t0 < 1


def test_pieces_of_storage(tmp_path):
    """reach.Mem against storage worked out byte by byte: what is known
    after writes and meetings holds for every storage there can be"""
    import random
    from reach import Mem, Reach, could_be
    rnd = random.Random(5)
    base = bytes(rnd.choice(b"AB") for _ in range(12))

    class Bare(Reach):
        def __init__(self):
            self.init, self.flags = {1: base}, []
    r = Bare()
    for _ in range(300):
        ways = []
        for _ in range(rnd.randrange(1, 6)):
            m, real = Mem(), bytearray(base)
            for _ in range(rnd.randrange(5)):
                a = rnd.randrange(12)
                n = rnd.randrange(1, 13 - a)
                data = bytes(rnd.choice(b"ABC") for _ in range(n))
                known = rnd.random() < 0.7
                m = m.put(1, a, n, ("in", frozenset([data])) if known
                          else ("out", frozenset()))
                real[a:a + n] = data
            row = m.recs.get(1, [])
            assert all(x[1] <= y[0] for x, y in zip(row, row[1:]))
            ways.append((m, bytes(real)))
        one = r.all_meet([m for m, _ in ways])
        for a in range(12):
            for n in range(1, 13 - a):
                v = one.read(r.init, 1, a, n)
                for _, real in ways:
                    assert could_be(v, real[a:a + n]), (ways, a, n, v)
        assert r.same([one], [r.all_meet([one, ways[0][0]])])


def test_what_was_shown_impossible_is_not_worked_out_again(tmp_path):
    """A round that goes on from another one reads what that one's
    analysis showed, where the program is the same; where a value it
    starts with is another one, the analysis is made again."""
    pytest.importorskip("z3")
    text = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. FIXEDK.
       DATA DIVISION.
       WORKING-STORAGE SECTION.
       01 W-KIND PIC X VALUE '%s'.
       01 W-IN PIC X.
       PROCEDURE DIVISION.
       MAIN-P.
           ACCEPT W-IN.
           IF W-IN = 'A' DISPLAY 'A'.
           IF W-KIND = 'X' DISPLAY 'X'.
           STOP RUN.
"""
    (tmp_path / "FIXEDK.cbl").write_text(text % "N")
    common = ["--source", str(tmp_path / "FIXEDK.cbl"), "--method", "units",
              "--solvers", "0", "--threads", "2", "--seconds", "5"]
    said = []
    for out, before, kind in (("one", None, "N"), ("two", "one", "N"),
                              ("three", "two", "X"), ("four", "one", "N")):
        (tmp_path / "FIXEDK.cbl").write_text(text % kind)
        if out == "four":
            # (a round whose claim is not true: the witnesses are believed)
            f = tmp_path / before / "memory.json"
            data = json.loads(f.read_text())
            data["impossible"]["found"] = [[0, True]]
            f.write_text(json.dumps(data))
        witgen.main([*common, "--out", str(tmp_path / out), *(
            ["--from", str(tmp_path / before / "witnesses.jsonl")]
            if before else [])])
        said.append((
            json.loads((tmp_path / out / "memory.json").read_text())
            ["impossible"]["found"],
            "shown in the round before" in log_of(tmp_path / out),
            "WRONG" in log_of(tmp_path / out)))
    assert said == [([[1, True]], False, False), ([[1, True]], True, False),
                    ([[1, False]], False, False),
                    ([[0, True]], False, True)]


def test_a_run_of_many_events(tmp_path):
    """A program whose first run takes more events than most is given the
    room for it, unless --max-events says how many; that is what limits
    a run, not a number of the runtime's.  The trace of a long run is
    packed, and read again."""
    pytest.importorskip("z3")
    common = ["--source", str(own_program("LONGRUN")), "--method", "units",
              "--solvers", "0", "--threads", "1", "--seconds", "15"]
    out = tmp_path / "short"
    witgen.main([*common, "--out", str(out), "--max-events", "200000"])
    assert "does not end (too many events)" in log_of(out)
    out = tmp_path / "long"
    witgen.main([*common, "--out", str(out)])
    assert re.search(r"the first run takes 24\d{4} events", log_of(out))
    assert json.loads((out / "report.txt.json").read_text())[
        "outcomes_covered"] == 4
    logs = sorted(x.name for x in (out / "logs").glob("w*.trace.*"))
    assert logs == [f"{w['tape'].split('.')[0]}.trace.jsonl.gz"
                    for w in witnesses(out)]
    g = object.__new__(witgen.Gen)
    g.logs = out / "logs"
    rows = g.trace_of(types.SimpleNamespace(id=0))
    assert rows[0]["ev"] == "prog_enter" and rows[-1]["ev"] == "prog_exit"
    assert sum(x["ev"] == "decision" for x in rows) == 80001


def test_runs_are_taken_over_from_the_round_before(tmp_path, monkeypatch):
    """What the runs of the witnesses given showed is read, not made
    again, but for a few; the round is the same as one that makes them
    all.  Where one of the few shows anything else, all are made."""
    pytest.importorskip("z3")
    import marshal
    import zlib

    import kept
    import units
    common = ["--source", str(own_program("PERMIT")), "--method", "units",
              "--solvers", "0", "--threads", "2"]
    first = tmp_path / "first"
    witgen.main([*common, "--out", str(first), "--seconds", "8"])
    n = len(witnesses(first))
    assert n > 2 * kept.SAMPLE
    seen = {}

    def only_given(g, *a, **k):
        # (no search: what is there when it begins)
        seen[g.out.name] = {
            w.key(): (w.cov, w.ctx, w.trail, w.steps, w.paras, w.sites,
                      g.trace_of(w)) for w in g.witnesses}, {
            # (of a decision that went both ways none is asked for)
            k: v for k, v in g.values.items() if k[0] not in g.closed()
        }, g.covered, g.ctx_covered, g.stats["real_runs"]
        assert len(list(g.logs.glob("w*.trace.jsonl"))) == len(g.witnesses)
    monkeypatch.setattr(units, "run", only_given)
    for out in ("over", "again", "other"):
        if out == "again":
            (first / "memory.runs").rename(tmp_path / "kept")
        if out == "other":
            at = json.loads((first / "memory.json").read_text())["runs"]["at"]
            rows = bytearray()
            data = (tmp_path / "kept").read_bytes()
            for k, (lo, size, name) in at.items():
                dg, showed = marshal.loads(zlib.decompress(
                    data[lo:lo + size]))
                dg["trail"].append((0, True))
                row = zlib.compress(marshal.dumps((dg, showed)))
                at[k] = [len(rows), len(row), name]
                rows += row
            (first / "memory.runs").write_bytes(rows)
            m = json.loads((first / "memory.json").read_text())
            m["runs"]["at"] = at
            (first / "memory.json").write_text(json.dumps(m))
        witgen.main([*common, "--out", str(tmp_path / out), "--seconds", "8",
                     "--from", str(first / "witnesses.jsonl")])
    assert seen["again"][:4] == seen["other"][:4]
    assert seen["over"][1:4] == seen["again"][1:4]
    # (some are kept only for a value of a decision that is settled later:
    # which ones depends on when that was)
    over, again = seen["over"][0], seen["again"][0]
    both = over.keys() & again.keys()
    assert len(both) > 0.7 * max(len(over), len(again))
    assert all(over[k] == again[k] for k in both)
    assert seen["over"][4] == 0 and seen["again"][4] >= len(again)
    assert "do not show what they showed" in log_of(tmp_path / "other")
    assert "do not show what they showed" not in log_of(tmp_path / "over")
    # (its files are its own: the tape is there, and what it displayed)
    tapes = list((tmp_path / "over").glob("w*.tape.jsonl"))
    assert len(tapes) == len(over) and all(x.read_bytes() for x in tapes)


def test_a_place_with_many_arrivals_is_found_at_once(tmp_path, monkeypatch):
    """The key of a run is a long text; to choose a place to ask from is
    not to make it for each of the arrivals of the run"""
    pytest.importorskip("z3")
    import units
    made = []
    turn = units.Tables.next

    def next_(self, open_, *a):
        key, n = witgen.Witness.key, [0]

        def counted(w):
            n[0] += 1
            return key(w)
        monkeypatch.setattr(witgen.Witness, "key", counted)
        try:
            return turn(self, open_, *a)
        finally:
            monkeypatch.setattr(witgen.Witness, "key", key)
            made.append((n[0], sum(map(len, self.places.values())),
                         len(self.g.witnesses)))
    monkeypatch.setattr(units.Tables, "next", next_)
    # (the run with the input of many decisions is a long one here, and
    # to follow it takes seven seconds before this search has its turn)
    witgen.main(["--source", str(own_program("TILLROLL")), "--method",
                 "units", "--solvers", "0", "--threads", "2", "--seconds",
                 "25", "--out", str(tmp_path / "out")])
    assert made and any(rows > 3 * n for _, rows, n in made), made
    assert all(keys <= 3 * n + 3 for keys, _, n in made), made


def test_what_made_an_item_what_it_is_is_asked_for(tmp_path):
    """programs/CHECKS.cbl: a flag is moved from the flag of a routine
    that is performed for one item after another.  On a run where all is
    right, what the follower asks for an outcome that waits for the flag
    is the decision that made it so, in the call of the routine that did
    (Follow.came_from)."""
    pytest.importorskip("z3")
    src = own_program("CHECKS")
    first, then = tmp_path / "first", tmp_path / "then"
    witgen.main(["--source", str(src), "--out", str(first), "--method",
                 "units", "--solvers", "0", "--seconds", "10"])
    row = next(w for w in witnesses(first) if len(w["results"]) > 1
               and len(w["results"][1].get("fields", {})) == 4)
    for x, card in zip(row["results"][1]["fields"].values(),
                       (b"000120", b"000340", b"000560", b"WES")):
        x["hex"] = card.hex()
    good = tmp_path / "good.jsonl"
    good.write_text(json.dumps({k: row[k] for k in (
        "entry", "results", "rules") if k in row}) + "\n")
    witgen.main(["--source", str(src), "--out", str(then), "--method",
                 "follow", "--solvers", "0", "--seconds", "15", "--from",
                 str(good)])
    summary = json.loads((then / "report.txt.json").read_text())
    assert summary["outcomes_covered"] == summary["outcomes_possible"] == 34


def test_where_what_an_item_holds_came_from():
    """Follow.came_from: through a MOVE to the last write of its source
    before it; through a decision that read no input to what made what
    that tests; and no write that came later"""
    pytest.importorskip("z3")
    import follow
    import terms as T
    m = object.__new__(follow.Follow)
    m.merging, m.moving, m.trail, m.origins, m.writes = 0, (), [], {}, 0
    var = T.var(0)
    asks = T.eq(var, 65)
    s = None

    def write(base, lo, hi, *src):
        m.moving = src
        m.logged(s, base, lo, hi - lo)
    A, B, C, D = 1, 2, 3, 4
    m.test_at = {}
    m.trail.append((0, asks, True))         # 0: says what A gets
    write(A, 0, 1)
    write(B, 0, 1, (A, 0, 1, True))         # MOVE A TO B
    m.trail += [(1, asks, True)] * 4        # 1-4
    write(A, 0, 1)                          # A again: B has the first
    m.trail.append((2, True, True))         # 5: tests B, no input read
    write(C, 0, 1)                          # ... and says what C gets
    m.trail.append((3, True, True))         # 6: tests C
    m.trail.append((4, True, True))         # 7: tests D: never written
    places = {2: [(B, 0, 1)], 3: [(C, 0, 1)], 4: [(D, 0, 1)]}

    def tests(d):
        return places.get(d, [])
    assert m.came_from(tests(2), 5, tests, 9) == [0]
    assert m.came_from([(A, 0, 1)], 5, tests, 9) == [4, 3, 2]
    assert m.came_from([(A, 0, 1)], 5, tests, 2) == [4, 3]
    # (5 read no input: what it tests was made so by 0)
    assert 0 in m.came_from(tests(3), 6, tests, 9)
    assert m.came_from(tests(4), 7, tests, 9) == []
    # (what is noted of a place in the trail is of the decision there; a
    # run may have more decisions than its model made)
    m.test_at = {5: (2, [(D, 0, 1)])}
    assert m.tests_at(5, tests) == [(D, 0, 1)]
    assert m.tests_at(5, tests, 3) == [(C, 0, 1)]
    assert m.tests_at(99, tests, 2) == [(B, 0, 1)]
    assert m.came_from(m.tests_at(99, tests, 2), 99, tests, 9) == [0]
    m.test_at = {}
    # (of what was copied as it is only the bytes asked about)
    assert list(m.copied(((A, 10, 20, True),), 100, 102, 104)) \
        == [(A, 12, 14)]
    assert list(m.copied(((A, 10, 20, False),), 100, 102, 104)) \
        == [(A, 10, 20)]
    assert list(m.copied(((A, 10, 12, True),), 100, 105, 108)) == []
    # (B was written before 1: what is to be in A for it is to be there
    # before that, not before B is tested)
    m.trail[0] = (0, True, True)
    got = m.made_under(tests(2), 5, tests, lambda d: frozenset(), 9)
    assert (5, (B, 0, 1), 5) in got and (5, (A, 0, 1), 1) in got


def test_runs_gone_on_from_have_a_share_of_the_followers_own_time():
    """In turns with other searches the time since the round began is
    theirs too: a share of that would be all the follower has"""
    pytest.importorskip("z3")
    import time
    import types

    import follow
    s = object.__new__(follow.Search)
    key = (1, True)
    many = types.SimpleNamespace(depth=0, flipset={key}, rounds=0,
                                 trail=[(1, False)])
    on = types.SimpleNamespace(depth=3, flipset={key}, trail=[])
    s.g = types.SimpleNamespace(is_goal=lambda d: True,
                                t0=time.time() - 1000)
    s.mute, s.mute_at, s.static = {}, {}, None
    s.wanted = lambda: {key: 1}
    s.took, s.turn_at, s.stats = 40.0, None, {"t_on": 20.0}
    assert s.own_time() == 40.0
    assert s.pick([many, on], {key}) is many
    s.stats["t_on"] = 5.0
    assert s.pick([many, on], {key}) is on
    s.turn_at = time.time() - 60
    assert 99 < s.own_time() < 102


@pytest.mark.parametrize("method, values", [
    ("units", ("GE", "GB")), ("units", ("QX", "ZP")), ("follow", ("GE", "GB"))])
def test_loops_that_wait_to_be_told_there_is_no_more(tmp_path_factory, method,
                                                     values):
    """programs/SEGLOOPS.cbl: a loop in a loop, each asking for the next
    thing until a status says that there is none.  Once the cards that
    give the status are used up every request is "fine", so the run with
    nothing set never ends, nor does any other that goes into the loops.
    Such a run is led past its input to its end (unroll.leave()): what
    is wanted at the loop's test is followed back to what sets it.  (No
    outcome at all without this.)  Which values the status has is the
    program's own: with others it is the same."""
    pytest.importorskip("z3")
    d = tmp_path_factory.mktemp("segloops")
    text = own_program("SEGLOOPS").read_text()
    assert text.count("'GE'") == 1 and text.count("'GB'") == 2
    (d / "SEGLOOPS.cbl").write_text(text.replace(
        "'GE'", f"'{values[0]}'").replace("'GB'", f"'{values[1]}'"))
    out, rep = search(tmp_path_factory, "seg", d / "SEGLOOPS.cbl",
                      method=method, seconds=60, more=("--seed", "1"))
    assert rep["outcomes_possible"] == 42
    assert rep["outcomes_covered"] >= 37
    assert rep["stats"]["real_mismatch"] == 0
    assert "that did not end, led to its end" in log_of(out)


def test_what_a_fixed_value_makes_of_a_condition():
    """direct.holds(): a condition where items hold a known value"""
    from direct import holds
    eq = {"cmp": "=", "l": {"f": 1}, "r": {"s": "GE"}}
    assert holds(eq, {1: "GE"}) is True and holds(eq, {1: "  "}) is False
    assert holds(eq, {}) is None and holds(eq, {1: None}) is None
    neither = {"and": [{"cmp": "<>", "l": {"f": 1}, "r": {"c": "space"}},
                       {"cmp": "<>", "l": {"f": 1}, "r": {"s": "GB"}}]}
    assert holds(neither, {1: "GE"}) is True
    assert holds(neither, {1: "  "}) is False
    assert holds({"or": [eq, {"cmp": ">", "l": {"f": 2}, "r": {"n": "5"}}]},
                 {2: 6}) is True
    assert holds({"not": eq}, {1: "GE"}) is False
    # (what is not one item against a literal is not known)
    assert holds({"cmp": "=", "l": {"f": 1, "off": {"n": "0"}},
                  "r": {"s": "G"}}, {1: "GE"}) is None


def test_outcomes_do_not_wait_behind_a_way_that_can_not_be_gone(
        tmp_path, monkeypatch):
    """programs/ODDBOX.cbl: on paper the shortest way to the checks is
    through what the packing does for a size of box no caller asks for:
    one asks for the size it knows last, the other for the one before,
    for which it goes another way first (Routes.both()).  What waits for
    the checks waits for the mark that leads to them
    (Search.nearest_ways())."""
    pytest.importorskip("z3")
    import follow
    import witgen
    src = own_program("ODDBOX").read_text().splitlines()

    def line(text):
        return next(i for i, x in enumerate(src, 1) if text in x)
    asked, turns = {}, follow.Search.turns_

    def turns_(self, end):
        if not asked:
            of = {n: d for d, n in self.line.items()}
            come = {d for d, _ in self.g.covered}
            asked["odd"] = of[line("IF BOX-SIZE = 'S'")], False
            asked["mark"] = of[line("IF MARK-1 = 'Y'")], True
            asked["gates"] = {self.above_open(d, come)
                              for d, n in self.line.items()
                              if n >= line("IF CARD-TOWN = SPACES")}
            asked["first"] = self.first_of(asked["odd"], end)
        return turns(self, end)
    monkeypatch.setattr(follow.Search, "turns_", turns_)
    out = tmp_path / "out"
    witgen.main(["--source", str(own_program("ODDBOX")), "--out", str(out),
                 "--method", "follow", "--solvers", "0", "--threads", "2",
                 "--seconds", "20"])
    assert asked["gates"] == {asked["mark"]}
    assert asked["first"] is None
    summary = json.loads((out / "report.txt.json").read_text())
    assert summary["outcomes_covered"] == 24
