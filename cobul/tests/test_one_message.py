"""A copy that is told everything in the message that starts it.

`rerun` with `then`: commands the copy does by itself, with no reply to
each.  `answers`: the results of the CALLs to come, kept by the program so
that it does not stop to ask.  `quiet` and `args` of `stops`: events
without the values nobody asked for.  Together a whole run costs one
message out and one back (witgen.py runs every witness this way).
"""
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import FORK_COBC, clean_env, compile_prog, own_program, read_trace

FLAGS = ["-fcobul", "-fcobul-decisions"]


@pytest.fixture(scope="module")
def progs(tmp_path_factory):
    d = tmp_path_factory.mktemp("onemsg")
    return {n: compile_prog(FORK_COBC, own_program(n), d / n, flags=FLAGS)
            for n in ("FUZZ2", "CALLS")}, d


def start(ctl, exe, cwd, **env):
    return ctl.start([exe], cwd=cwd, env=clean_env(env),
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def events(stop, kind):
    return [e for e in stop.get("collected", []) if e["ev"] == kind]


def test_a_copy_does_its_commands_and_reports_once(progs, tmp_path):
    exes, _ = progs
    with Controller() as ctl:
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.run_to("JOIN-PARA")
        m = s.mark()
        # step by step: five commands, five replies, one stop
        a = s.rerun(m)
        a.stops(events=[], collect=["decision", "boundary"])
        a.set("IN-STATE", "AK")
        a.set("IN-ZIP", "99501")
        want = a.finish()
        assert a.value("WS-RESULT").strip() == "COMBO"
        a.drop()
        # the same in the message that starts the copy
        b = s.rerun(m, then=[
            {"cmd": "stops", "events": [], "collect": ["decision", "boundary"]},
            {"cmd": "set", "name": "IN-STATE", "value": "AK"},
            {"cmd": "set", "name": "IN-ZIP", "value": "99501"},
            {"cmd": "finish"}])
        assert b.stop is None               # it is running, or has run
        got = b.next_stop()
        assert got["event"] == want["event"]
        assert got["collected"] == want["collected"]
        assert events(got, "decision")[0]["outcome"] is True
        assert b.value("WS-RESULT").strip() == "COMBO"
        b.drop(wait=False)
        # the original is where it was
        assert s.value("IN-STATE") == "ZZ"
        s.drop(m)
        s.kill()


def test_a_refused_command_is_told_with_the_stop(progs, tmp_path):
    exes, _ = progs
    with Controller() as ctl:
        s = start(ctl, exes["FUZZ2"], tmp_path)
        marked = s.run_to("JOIN-PARA")
        m = s.mark()
        c = s.rerun(m, then=[
            {"cmd": "set", "name": "NO-SUCH-ITEM", "value": "1"},
            {"cmd": "set", "name": "IN-STATE", "value": "AK"},
            {"cmd": "mark"},
            {"cmd": "finish"}])
        with pytest.raises(CobulError, match="command 0: .*NO-SUCH-ITEM"):
            c.next_stop()
        # the rest was done all the same, and the copy is at its stop
        errors = c.stop["script_errors"]
        assert [e["cmd"] for e in errors] == [0, 2]
        assert "copy can be started with" in errors[1]["error"]
        assert c.stop["event"]["kind"] == "return"
        assert c.value("IN-STATE") == "AK"
        c.drop()
        # no command that resumes: the copy reports the marked stop
        c = s.rerun(m, then=[{"cmd": "set", "name": "IN-STATE", "value": "AL"}])
        assert c.next_stop()["event"] == marked["event"]
        assert c.value("IN-STATE") == "AL"
        c.drop()
        s.kill()


def test_answers_are_taken_without_stopping(progs, tmp_path):
    """CALLS calls CALLEE, C$TOUPPER, a program that does not exist, and
    CALLEE again.  The two CALLs of CALLEE are answered by the program
    itself: the first from its entry, the second, which has none, with
    the stand-in.  The others happen."""
    exes, _ = progs
    with Controller() as ctl:
        s = start(ctl, exes["CALLS"], tmp_path)
        m = s.mark()
        c = s.rerun(m, stdout=str(tmp_path / "copy.out"), then=[
            {"cmd": "stops", "events": ["external_pending"],
             "collect": ["external", "prog_enter"]},
            {"cmd": "answers", "calls": "CALLEE",
             "results": [{"name": "CALLEE", "args": [None, "042"],
                          "return_code": 7}],
             "otherwise": {"args": [None, "009"]}},
            {"cmd": "continue"}])
        stop = c.next_stop()
        # the CALLs that are not answered still stop, as asked
        seen, got = [], []
        while stop["event"]["ev"] == "external_pending":
            seen.append(stop["event"]["name"])
            got += stop.get("collected", [])
            stop = c.cont()
        assert seen == ["C$TOUPPER", "NOSUCHPG"]
        assert stop["event"]["ev"] == "prog_exit"
        stop = {"collected": got + stop.get("collected", [])}
        calls = {e["at"]["line"]: e for e in events(stop, "external")}
        first, second = calls[14], calls[22]
        assert first["supplied"] and second["supplied"]
        assert first["return_code"] == 7
        assert first["args"][1] == {"before": "0", "after": "42"}
        assert second["args"][1]["after"] == "9"
        # the event after a CALL names the items its arguments are
        assert first["arg_fields"] == ["WS-AMOUNT", "WS-RESULT"]
        # CALLEE never ran in the copy
        assert not [e for e in events(stop, "prog_enter")
                    if e["prog"] == "CALLEE"]
        c.drop()
        assert "RESULT=042" in (tmp_path / "copy.out").read_text()
        assert "RESULT=009" in (tmp_path / "copy.out").read_text()

        # an entry for another CALL does not fit: the stand-in is used,
        # and the next CALL has the next entry
        c = s.rerun(m, then=[
            {"cmd": "stops", "events": [], "collect": ["external"]},
            {"cmd": "answers", "calls": "CALLEE",
             "results": [{"name": "CALLEE", "line": 9999,
                          "args": [None, "111"]},
                         {"name": "CALLEE", "args": [None, "222"]}]},
            {"cmd": "continue"}])
        stop = c.next_stop()
        after = [e["args"][1]["after"] for e in events(stop, "external")
                 if e["name"] == "CALLEE"]
        assert after == ["0", "222"]
        c.drop()

        # answers off: the CALLs happen again
        c = s.rerun(m, then=[
            {"cmd": "stops", "events": [], "collect": ["prog_enter"]},
            {"cmd": "answers", "calls": "CALLEE", "results": []},
            {"cmd": "answers", "off": True},
            {"cmd": "continue"}])
        stop = c.next_stop()
        assert len([e for e in events(stop, "prog_enter")
                    if e["prog"] == "CALLEE"]) == 2
        c.drop()
        with pytest.raises(CobulError, match="results"):
            s.answers()
        s.kill()


def test_events_without_what_was_not_asked_for(progs, tmp_path):
    exes, _ = progs
    with Controller() as ctl:
        # quiet: the decisions named come without their parts
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.stops(events=[], collect=["decision"])
        whole = events(s.cont(), "decision")
        assert all("parts" in e for e in whole)
        ids = sorted({e["id"] for e in whole})
        s.kill()
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.stops(events=[], collect=["decision"], quiet={"FUZZ2": ids[:2]})
        lean = events(s.cont(), "decision")
        assert [(e["id"], e["outcome"]) for e in lean] == \
            [(e["id"], e["outcome"]) for e in whole]
        assert {e["id"] for e in lean if "parts" not in e} == set(ids[:2])
        s.kill()

        # args: argument values longer than asked for are left out
        s = start(ctl, exes["CALLS"], tmp_path)
        s.stops(events=[], collect=["external", "prog_enter"], args=3)
        stop = s.cont()
        ext = [e for e in events(stop, "external") if e["name"] == "C$TOUPPER"][0]
        assert ext["args"][0] == {"before": None, "after": None}    # 5 bytes
        assert ext["args"][1] == {"before": "5", "after": "5"}
        enter = [e for e in events(stop, "prog_enter") if e["prog"] == "CALLEE"][0]
        assert enter["args"][0] == {"name": "LK-AMOUNT", "value": None,
                                    "left_out": True}
        assert enter["args"][1]["value"] is not None
        s.kill()

        # the trace file has the whole event whatever the controller asks
        trace = tmp_path / "t.jsonl"
        s = start(ctl, exes["FUZZ2"], tmp_path, COBUL_TRACE=str(trace))
        s.stops(events=[], quiet={"FUZZ2": ids})
        s.cont()
        s.kill()
    assert all("parts" in e for e in read_trace(trace) if e["ev"] == "decision")


def test_a_run_says_how_its_context_changed(progs, tmp_path):
    """"context" of stops: each event has what is in the parts of storage
    that changed since the one before.  The same as a stop at each event
    that asks for them."""
    exes, d = progs
    import json
    table = json.loads((d / "FUZZ2" / "FUZZ2.cobul.json").read_text())
    items = [f for f in table["fields"] if f["storage"] == "WORKING-STORAGE"
             and "occurs" not in f and f["size"] <= 8
             and f["name"] != "FILLER"][:12]
    parts = [[f["id"], 0, f["size"]] for f in items]
    parts += [[parts[0][0], 0, 100000], [99999, 0, 1]]      # there are none
    kinds = ["decision", "boundary"]
    with Controller() as ctl:
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.stops(events=[], collect=kinds,
                context={"prog": "FUZZ2", "parts": parts})
        told = [e for e in s.cont()["collected"]]
        s.kill()
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.stops(events=kinds)
        now, i, some = {}, 0, 0
        stop = s.cont()
        while stop is not None and stop["event"]["ev"] in kinds:
            e = told[i]
            assert (e["ev"], e.get("id"), e["to"] if "to" in e else None) == (
                stop["event"]["ev"], stop["event"].get("id"),
                stop["event"].get("to"))
            some += i > 0 and "ctx" in e
            now.update({k: x for k, x in e.get("ctx", ())})
            got = s.cmd("get", fields=[f"#{f['id']}" for f in items],
                        raw=True, prog="FUZZ2")["fields"]
            assert [now[k] for k in range(len(items))] == \
                [x["hex"] for x in got]
            i += 1
            stop = s.cont()
        assert i == len(told) and some and set(now) == set(range(len(items)))
        s.kill()
        # it ends when asked to, and what makes no sense is refused
        s = start(ctl, exes["FUZZ2"], tmp_path)
        s.stops(events=[], collect=kinds,
                context={"prog": "FUZZ2", "parts": parts})
        s.stops(context={})
        assert not any("ctx" in e for e in s.cont()["collected"])
        for bad in ({"prog": "FUZZ2"}, {"prog": "FUZZ2", "parts": [[1, 2]]},
                    {"prog": "FUZZ2", "parts": [[1, 0, 0]]}, 7):
            with pytest.raises(CobulError):
                s.stops(context=bad)
        s.kill()


def test_the_context_of_a_witness_is_that_of_the_run_followed(tmp_path):
    """context.py: what a program's decisions read, told by the runtime, is
    what the run gone through again by the model has there."""
    pytest.importorskip("z3")
    import context
    import follow
    import units
    import witgen
    seen = {"same": 0, "other": 0, "runs": 0}

    def check(g, seconds, source=None, context_=True):
        from direct import Direct
        d, s = Direct(g), follow.Search(g)
        assert d.begin(seconds) and s.begin(seconds, None, d)
        d.turns()
        parts = context.parts(s.p)
        assert parts
        g.watch = [list(x) for x in parts]
        now = [None]

        class Beside(follow.Follow):
            def decision(self, n, x, st):
                if n is not None and n >= 0 and not self.merging:
                    c, k = follow.Concrete(self, st), len(self.trail)
                    for i, x_ in enumerate(parts):
                        same = bytes(c.read(*x_)) == now[0].part(i, k)
                        seen["same" if same else "other"] += 1
                return super().decision(n, x, st)
        old, follow.Follow = follow.Follow, Beside
        try:
            for w in g.witnesses[:12]:
                dg = g.plays([w])[0]
                now[0], w.depth = context.Course(parts, dg), 1
                seen["runs"] += s.followed(w) is not None
        finally:
            follow.Follow = old
    old, units.run = units.run, check
    try:
        witgen.main(["--source", str(own_program("PERMIT")), "--out",
                     str(tmp_path / "out"), "--seconds", "10", "--method",
                     "units", "--solvers", "0", "--threads", "2"])
    finally:
        units.run = old
    assert seen["runs"] > 5 and seen["same"] > 100 and not seen["other"], seen


def searched(tmp_path, name, look, seconds="8"):
    """look(g, s) in place of the searches of --method units, with a
    follow.Search that begun"""
    import units
    import witgen

    def run(g, seconds, source=None, context=True):
        import follow
        from direct import Direct
        d, s = Direct(g), follow.Search(g)
        assert d.begin(seconds) and s.begin(seconds, None, d)
        look(g, d, s)
    old, units.run = units.run, run
    try:
        witgen.main(["--source", str(own_program(name)), "--out",
                     str(tmp_path / name), "--seconds", seconds, "--method",
                     "units", "--solvers", "0", "--threads", "2"])
    finally:
        units.run = old


def test_a_number_moved_to_one_like_it_is_copied(tmp_path):
    pytest.importorskip("z3")
    seen = []

    def look(g, d, s):
        w = g.witnesses[0]
        w.depth = 1
        m, _, real = s.followed(w)
        seen.append((real[0], m.wrong))
    searched(tmp_path, "COPYNUM", look)
    assert seen == [((0, True), set())], seen


def test_the_map_is_the_same_worked_out_one_outcome_at_a_time(tmp_path):
    """context.Map.see goes through what the parts were once for all the
    outcomes that read them; ways() does so for one decision"""
    pytest.importorskip("z3")
    import context
    from witgen import Witness
    seen = []

    def look(g, d, s):
        context.watch(s)
        m = context.Map(s)
        every = sorted(s.every)
        for n in range(24):
            w = Witness()
            w.results = [{"_cmd": "", "_name": "", "_op": "accept",
                          "value": x} for x in ("ABY 1"[n % 5], "Y Z"[n % 3])]
            dg = g.plays([w])[0]
            if not dg.get("end"):
                continue
            c, trail = context.Course(m.parts, dg), dg["trail"]
            m.had.clear()
            m.lost.clear()
            m.see(w, dg, every)
            had, lost = {}, set()
            for d, way in every:
                rows = m.ways(d, c)
                for (k, v), after in zip(
                        rows, rows[1:] + [(len(trail), None)]):
                    at = min(after[0], len(trail)) - 1
                    if v is not way or at < k:
                        continue
                    places = had.setdefault((d, way), set())
                    if trail[at][0] not in places \
                            and len(places) < context.PLACES:
                        places.add(trail[at][0])
                        if any(x == d for x, _ in trail[at + 1:]):
                            lost.add((d, way))
            assert {k: set(v) for k, v in m.had.items()} == had
            assert m.lost == lost
            seen.append(len(had))
    searched(tmp_path, "COPYNUM", look)
    assert len(seen) == 24 and max(seen) > 1, seen


def test_a_text_and_a_constant_are_compared_as_the_machine_does(tmp_path):
    """context.Map.would: most tests are of a text in a fixed place with a
    constant; those are answered without the machine, as it does"""
    pytest.importorskip("z3")
    import itertools

    import context
    n = []

    def look(g, d, s):
        m, slow = context.Map(s), context.Map(s)
        slow.text_test = lambda d: None
        for x in sorted(m.cond):
            ps = m.reads(x)
            if ps is None or m.text_test(x) is None:
                continue
            size = sum(m.parts[i][2] for i in ps)
            texts = {t[2] for t in map(m.text_test, m.cond) if t}
            for t, end in itertools.product(sorted(texts), (
                    b" ", b"\0", b"X", b"\xff")):
                for row in (t.ljust(size, end), end + t.ljust(size, b" ")):
                    data, at = [], 0
                    for i in ps:
                        data.append(row[at:at + m.parts[i][2]])
                        at += m.parts[i][2]
                    if len(row) >= size:
                        a = m.would(x, tuple(data))
                        assert a is slow.would(x, tuple(data)) \
                            and a is not None, (x, data)
                        n.append(a)
            assert m.would(x, (None,) * len(ps)) is None
    searched(tmp_path, "TEXTS", look)
    assert len(n) > 100 and len(set(n)) == 2


def test_the_map_knows_where_what_a_way_needs_was_had(tmp_path):
    """context.Map: at a decision itself it says what the program did; and
    of a way no run has gone, after which decision of which run the context
    was such that it would have been gone"""
    pytest.importorskip("z3")
    import clear
    import context
    from witgen import Witness
    seen = []

    def look(g, d, s):
        context.watch(s)
        for given in ("", "A"):
            w = Witness()
            w.results = [{"_cmd": "", "_name": "", "_op": "accept",
                          "value": x} for x in (given or " ", " ")]
            dg = g.plays([w])[0]
            c = context.Course(s.map.parts, dg)
            for k, (n, v) in enumerate(dg["trail"]):
                ps = s.map.reads(n)
                assert s.map.would(n, tuple(c.part(i, k) for i in ps)) is v
            key = (3, True)                 # IF WS-SWITCH = 'Y'
            cl = clear.Clear(s, True)
            way = cl.way(key, cl.places(dg["trail"]), c=c)
            seen.append((dg["trail"], [dg["trail"][i][0] for i in way.places]
                         if way.there else None,
                         sorted(s.map.had.get(key, ()))))
    searched(tmp_path, "COPYNUM", look)
    (t1, _, had1), (t2, lost, had2) = seen
    assert t1[1] == (1, False) and had1 == []
    # it was on after the first letter and not any more after the second:
    # only the second is in the way
    assert t2[1:] == [(1, True), (2, True), (3, False)]
    assert lost == [2] and had2 == [2]
