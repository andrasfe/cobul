#!/usr/bin/env python3
"""Run the runtime's code paths under macOS Guard Malloc.

Guard Malloc (/usr/lib/libgmalloc.dylib) puts every heap block at the end
of its own page, so a write or read past the end of a block faults at
once.  This script compiles the test programs with -fcobul (the compiler
itself runs guarded too) and drives them through tracing, the controller
commands, marks and copies, supplied results, tapes and decisions.  It passes if
no process dies of a signal.

    python3 memcheck.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cobulctl import CobulError, Controller          # noqa: E402
from common import BASE_FLAGS, FORK_COBC, clean_env, own_program   # noqa: E402

# a value for each kind of field of programs/TYPES.cbl
SETS = [(f, v) for f in ("T-NUM-U", "T-NUM-S", "T-NUM-SL", "T-COMP",
                         "T-COMP-18", "T-COMP3", "T-COMP5", "T-FLOAT",
                         "T-DOUBLE", "T-CELL(2,3)")
        for v in ("0", "-3", "123.45", "99999999999999999", "0.005")]
SETS += [(f, v) for f in ("T-ALPHA", "T-ALNUM", "T-ALNUM-J", "T-EDIT-X",
                          "T-EDIT-Z", "T-GROUP", "T-TAG(3)", "T-TABLE")
         for v in ("ABC", "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "-12.5", "")]
SETS += [(c, True) for c in ("T-FLAG-YES", "T-CODE-LOW", "T-CODE-ZERO",
                             "T-HIGH-HV", "T-HIGH-ALL")]

GUARD = "/usr/lib/libgmalloc.dylib"
failures = []


def env(extra=None):
    e = clean_env(extra)
    e["DYLD_INSERT_LIBRARIES"] = GUARD
    return e


def check(what, rc):
    if rc is None or rc < 0:
        failures.append(f"{what}: died of signal {rc}")
    print(f"  {'ok ' if rc is not None and rc >= 0 else 'BAD'} {what} (status {rc})")


def build(name, d, flags=("-fcobul", "-fcobul-decisions")):
    out = d / name
    p = subprocess.run([FORK_COBC, "-x", *flags, *BASE_FLAGS, "-o", out,
                        own_program(name)], cwd=d, env=env(),
                       capture_output=True)
    check(f"compile {name}", p.returncode)
    return out


def traced(exe, d, **extra):
    p = subprocess.run([exe], cwd=d, capture_output=True,
                       env=env({"COBUL_TRACE": str(d / "t.jsonl"),
                                "COBUL_TRACE_STATE": "changes", **extra}))
    check(f"trace {exe.name}", p.returncode)


def start(ctl, exe, d):
    return ctl.start([exe], cwd=d, env=env(), stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, timeout=120)


def main():
    if not os.path.exists(GUARD):
        print("Guard Malloc is not available here")
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        exes = {n: build(n, d) for n in
                ("TYPES", "FLOW", "FILES", "CALLS", "ENDS", "FUZZ2")}
        for exe in exes.values():
            traced(exe, d)

        with Controller() as ctl:
            # every way of reading and writing a field
            s = start(ctl, exes["TYPES"], d)
            s.get(all=True, raw=True, groups=True)
            for ref, value in SETS:
                s.set(ref, value)
            s.get(all=True, raw=True)
            s.changes(raw=True, groups=True)
            for bad in ("NO-SUCH", "T-DUP", "T-CELL(9,9)", "T-CELL(1",
                        "#9999", "A OF B OF C OF D", "X" * 500):
                try:
                    s.get(bad)
                except CobulError:
                    pass
            for hexval in ("", "4", "ZZ", "41" * 5000):
                try:
                    s.set("T-ALNUM", hex=hexval)
                except CobulError:
                    pass
            s.set("T-ALNUM", "y" * 5000)
            s.run()
            check("controller TYPES", s.wait())

            # stops, marks, copies
            s = start(ctl, exes["FLOW"], d)
            s.stops(events=["boundary", "decision", "external"],
                    paras=["WORK-*", "*"], open_performs=True)
            s.run_to("WORK-FIRST")
            m = s.mark()
            for _ in range(3):
                c = s.rerun(m, stdout=str(d / "c.out"), max_events=50)
                c.set("WS-STEPS", "9")
                c.finish()
                c.changes()
                m2 = c.mark()
                g = c.rerun(m2)
                g.performs()
                g.drop()
                c.drop(m2)
                c.drop()
            s.drop(m)
            s.run()
            check("controller FLOW with copies", s.wait())

            # files and calls answered by the program itself, twice
            for name in ("FILES", "CALLS"):
                s = start(ctl, exes[name], d)
                for ends in ([], ["SUBPROG", "NO-SUCH", "X" * 300]):
                    s.cmd("answers", ops="call,file", ends=ends, results=[
                        {"op": "file", "file": "OUT-FILE", "line": 1},
                        {"status": "9x", "record": "R" * 900},
                        {"file": "Z" * 400, "status": "00"}, {}])
                s.run()
                check(f"answers {name}", s.wait())
                # ... and ACCEPTs, and CALLs by their first argument
                s = start(ctl, exes[name], d)
                for text in ("*", "hel*", "no", "x" * 500):
                    s.cmd("answers", ops="all", results=[
                        {"fields": {"WS-EOF": "Y", "WS-DATE": "1" * 90}},
                        {"op": "accept", "hex": "41" * 300}], by_text=[
                            {"name": "CALLEE", "text": text,
                             "result": {"args": [None, "042"]}},
                            {"name": "C$TOUPPER", "text": text,
                             "result": {"fields": {"WS-TEXT": "Z" * 99}}}])
                s.run()
                check(f"answers by text {name}", s.wait())

            # a copy told everything in the message that starts it
            s = start(ctl, exes["CALLS"], d)
            m = s.mark()
            for results in ([{"name": "CALLEE", "args": [None, "042"],
                              "return_code": 7}],
                            [{"name": "OTHER", "line": 1}, {}, {}, {}],
                            []):
                c = s.rerun(m, then=[
                    {"cmd": "stops", "events": [], "args": 3,
                     "collect": ["external", "prog_enter", "decision"],
                     "quiet": {"CALLS": [0, 1, 500], "NOSUCH": []},
                     "context": {"prog": "CALLS", "parts": [
                         [0, 0, 1], [1, 0, 2], [2, 0, 9999], [999, 0, 1]]}},
                    {"cmd": "set", "name": "WS-TEXT", "value": "x" * 300},
                    {"cmd": "set", "name": "NO-SUCH", "value": "1"},
                    {"cmd": "mark"}, {"cmd": "bogus"}, {},
                    {"cmd": "answers", "calls": "CALLEE,!X*",
                     "results": results,
                     "otherwise": {"args": [None, "009"]}},
                    {"cmd": "continue"}, {"cmd": "set", "name": "A"}])
                c._next_stop()
                c.answers(off=True)
                c.drop()
            c = s.rerun(m, then=[])
            c._next_stop()
            c.drop(wait=False)
            s.stops(quiet={})
            s.drop(m)
            s.run()
            check("controller CALLS, copies with commands", s.wait())

            # supplied results
            s = start(ctl, exes["FILES"], d)
            s.stops(events=["external_pending", "external", "decision"])
            stop = s.cont()
            n = 0
            while stop is not None:
                e = stop["event"]
                if e["ev"] != "external_pending":
                    stop = s.cont()
                elif e["op"] == "accept":
                    stop = s.supply(value="x" * 300,
                                    fields={"WS-COUNT": "7"})
                elif e["stmt"] == "READ":
                    n += 1
                    stop = s.supply(status="00", record="R" * 500) \
                        if n < 4 else s.supply(status="10")
                else:
                    stop = s.supply(status="00")
            check("controller FILES with supply", s.wait())

            s = start(ctl, exes["CALLS"], d)
            s.stops(events=["external_pending"])
            stop = s.cont()
            while stop is not None:
                stop = s.supply(args=["1", "2", "3"], return_code=2) \
                    if stop["event"]["ev"] == "external_pending" \
                    and stop["event"]["name"] != "CALLEE" else s.cont()
            check("controller CALLS with supply", s.wait())

            s = start(ctl, exes["ENDS"], d)
            s.set("WS-MODE", "3")
            s.run()
            check("controller ENDS abend", s.wait())

        # the tape: written, played back, too short, not fitting
        for name in ("FILES", "CALLS"):
            tape = d / (name + ".tape")
            p = subprocess.run([exes[name]], cwd=d, capture_output=True,
                               env=env({"COBUL_TAPE_OPS": "all",
                                        "COBUL_TAPE_OUT": str(tape)}))
            check(f"tape written by {name}", p.returncode)
            lines = tape.read_text().splitlines(keepends=True)
            tapes = {
                "played back": lines,
                "too short": lines[:2],
                "with entry values": [
                    '{"op":"entry","fields":{"WS-EOF":"' + "y" * 400
                    + '","WS-TEXT":{"hex":"' + "41" * 400 + '"}}}\n'] + lines,
                "not fitting": ['{"op":"file","status":"00","record":"'
                                + "R" * 900 + '","args":[{"hex":"'
                                + "42" * 900 + '"},"' + "z" * 900
                                + '",3,null,{"value":"q"}],"value":"'
                                + "v" * 900 + '"}\n'] * 40,
                "not JSON": ["{\n", "[1,2]\n"],
                "a VSAM status": ['{"status":"9\\u0000"}\n'] * 40,
                "a call that does not return": [
                    '{"stop":true,"fields":{"WS-EOF":"Y"}}\n'] * 3,
            }
            for what, content in tapes.items():
                t = d / "t.tape"
                t.write_text("".join(content))
                for ops in ("all", "call", "file,accept"):
                    p = subprocess.run(
                        [exes[name]], cwd=d, capture_output=True,
                        env=env({"COBUL_TAPE": str(t), "COBUL_TAPE_OPS": ops,
                                 "COBUL_TAPE_OUT": str(d / "o.tape"),
                                 "COBUL_TRACE": str(d / "t.jsonl")}))
                    check(f"tape {what}, {name}, {ops}", p.returncode)
    print("FAILED:\n " + "\n ".join(failures) if failures else "no memory errors")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
