#!/usr/bin/env python3
"""Measure what cobul costs (SPEC.md section 9: speed is recorded, not
judged).  One program, a paragraph performed a million times, run:

* compiled by stock GnuCOBOL;
* compiled with -fcobul, no COBUL_ variable set;
* compiled with -fcobul -fcobul-decisions, no variable set;
* traced; traced with COBUL_TRACE_STATE=changes; traced with decisions;
* under a controller that continues at every stop (fewer iterations).

    python3 bench.py
"""
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from cobulctl import Controller                      # noqa: E402
from common import (FORK_COBC, STOCK_COBC, clean_env, compile_prog,   # noqa: E402
                    own_program)


def timed(cmd, cwd, env=None, repeat=3):
    best = None
    for _ in range(repeat):
        t = time.perf_counter()
        subprocess.run(cmd, cwd=cwd, env=clean_env(env), check=True,
                       stdout=subprocess.DEVNULL)
        best = min(best or 1e9, time.perf_counter() - t)
    return best


def main():
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        src = own_program("BENCH")
        stock = compile_prog(STOCK_COBC, src, d / "stock")
        plain = compile_prog(FORK_COBC, src, d / "plain", flags=["-fcobul"])
        dec = compile_prog(FORK_COBC, src, d / "dec",
                           flags=["-fcobul", "-fcobul-decisions"])
        trace = str(d / "trace.jsonl")
        rows = [
            ("stock GnuCOBOL 3.2.0", timed([stock], d)),
            ("-fcobul, no variable set", timed([plain], d)),
            ("-fcobul -fcobul-decisions, no variable set", timed([dec], d)),
            ("-fcobul, COBUL_TRACE (2,000,002 events)",
             timed([plain], d, {"COBUL_TRACE": trace})),
            ("-fcobul, COBUL_TRACE and COBUL_TRACE_STATE=changes",
             timed([plain], d, {"COBUL_TRACE": trace,
                                "COBUL_TRACE_STATE": "changes"})),
            ("-fcobul -fcobul-decisions, COBUL_TRACE (4,000,003 events)",
             timed([dec], d, {"COBUL_TRACE": trace})),
        ]
        # under a controller: 20,000 iterations, 40,002 stops
        with Controller() as ctl:
            s = ctl.start([plain], cwd=d, env=clean_env(),
                          stdout=subprocess.DEVNULL)
            s.set("WS-TIMES", "20000")
            t = time.perf_counter()
            n = len(s.run())
            took = time.perf_counter() - t
            s.wait()
        base = rows[0][1]
        for name, secs in rows:
            print(f"{name:58s} {secs:7.3f} s  {secs / base:6.1f}x")
        print(f"{'under a controller, continue at each of ' + str(n) + ' stops':58s} "
              f"{took:7.3f} s  ({took / n * 1e6:.0f} microseconds a stop)")


if __name__ == "__main__":
    main()
