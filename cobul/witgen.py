#!/usr/bin/env python3
"""End-to-end witnesses from paragraph-level fuzzing.

A witness is a whole run of one program: its entry values and a tape of
the results of its outbound calls.  They are found like this:

1. Start from nothing: the run with no entry value and empty results.
2. For a paragraph a witness reaches, fuzz it where the witness arrives
   (parafuzz: copies from a mark).  Each kept trial is a local recipe:
   values at the paragraph's start, results of the calls inside it, and
   the decision outcomes that follow.
3. Lift a recipe to the whole run.  Each value it needs at the paragraph
   is traced back to an input of the run: an entry value, a place in the
   entry buffer, or a field of an earlier call's result.  The trace is
   found by trying: change one input, see which of the needed fields
   change at the arrival.
4. Run the lifted inputs from the start.  Only what that run shows
   counts.  A run that reaches a new decision outcome is a new witness;
   its tape is written and played back for real, with no controller.
5. Intersect.  A lift that worked is kept as a change of inputs (this
   map field gets that value, that call answers so).  Each change is
   tried on every other witness, and every new witness gets every
   change: runs that need several local findings at once (all earlier
   fields valid, this one not) are reached this way.
6. Repeat from 2 with the new witnesses.

What counts as new while searching:

* a decision outcome of a paragraph entered from a given place (an edit
  paragraph performed for the first name is not the same performed for
  the city), and for a place that enters it several times, which time;
* for a decision that has not yet gone both ways, a value it compared
  that it had not compared before.  A count of errors that goes from 3
  to 2 is a step towards the branch for 0, and the run is kept to build
  on although it reaches nothing new by itself.

The result is reported as plain decision outcomes, and at the end the
smallest set of witnesses that keeps them is chosen.

Beside the search, in processes of their own, solve.py works out inputs
for outcomes that are not covered yet, from what the statements do.  Its
answers are treated like any other candidate: the program is run with
them, and only what that run shows counts.  It can also tell that no
input reaches an outcome, which ends the search sooner.
"""
from __future__ import annotations

import functools
import gc
import gzip
import hashlib
import json
import os
import random
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import multiprocessing
from concurrent.futures import (FIRST_COMPLETED, ProcessPoolExecutor,
                                ThreadPoolExecutor, wait as wait_for)
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cobulctl import CobulError, Controller, more_stack  # noqa: E402
from parafuzz import Explorer, Table, command_text, typed_values  # noqa: E402
import accept as A                                  # noqa: E402
import dli                                          # noqa: E402
import files as F                                   # noqa: E402
import solve                                        # noqa: E402

COLLECT = ["decision", "boundary", "prog_enter", "prog_exit", "external"]
FIRST_BOUNDARY = "@first-boundary"
ENTRY = "@entry"             # the program entered, nothing run yet
HANDLE = "COBUL-HANDLE"      # cicspp: set by a result to take a HANDLE label
ARRIVALS = 8                 # arrivals from one place that are told apart
WAYS = 6                     # trials tried for one outcome a paragraph shows
VARIANTS = 1                 # other values kept for a finding that was lifted
RESPS = (13, 20, 1, 12, 14, 15, 16, 22, 27, 36, 70)     # RESP values given
SQLCODES = (100, -911, -803, -532, -805, -904, -305, 1)      # SQLCODEs given
VARIED = 2                   # runs in which each call is given other results
AGAIN = (1, 4, 24, 70)       # more rounds of a loop, see more_rounds
MORE_TRIALS = 5              # the trials an arrival gets are raised by this,
MOST_TRIALS = 25             # ... up to this many times the number asked for
VALUES = 24                  # compared values kept per operand of a decision
EVENTS = 200000              # a run of more events is given up ...
MOST_EVENTS = 1000000        # ... if the first run is no longer than that
PACK = 1 << 20               # bytes of a trace that is kept as it is
ARGS = 256                   # longest argument value a run reports
SOLVE_SECONDS = (30, 120, 300)  # time for a question, and when asked again


# What a call for the next row or segment gives when nobody says: there
# are no more.  (With one more every time, a run would never end.)
# (call, start of its command, item or number of the argument, what it is
# then, what it is when there is one)
NO_MORE = [
    ("SQL", "FETCH ", [("SQLCODE", "100", "0")]),
    ("DLI", "GN ", [("DIBSTAT", "GB", "  ")]),
    ("DLI", "GNP ", [("DIBSTAT", "GE", "  ")]),
    ("MQGET", "", [(7, "2", "0"), (8, "2033", "0")]),
]


def parts_sig(e):
    """Which parts of a decision's condition were looked at and how
    each came out, as in "1T2F"."""
    return "".join([f"{p['n']}{'T' if p['result'] else 'F'}"
                    for p in e.get("parts", ())])


class Witness:
    def __init__(self, entry=None, results=None, origin="", rules=None):
        self.entry = dict(entry or {})
        self.results = [dict(r) for r in (results or [])]
        self.origin = origin
        # "answers" rules: items of what a file statement gives that
        # hold what the program holds in another item then (a program
        # that reads until it finds the record it wants).  The results
        # have the values a run gave; with the rules, another run that
        # wants other records finds them too.
        self.rules = list(rules or [])
        self.id = None
        self.cov = set()
        self.ctx = set()
        self.paras = []
        self.sites = []             # (paragraph, where it was entered from)
        self.step = False           # kept for a value only, not for a path
        self.hot = set()            # (paragraph, site) where it went somewhere new
        self.calls = []             # (command, argument fields) of each CALL
        self.varied = False         # its calls have been given other results
        self.parents = []
        self.combined = False
        self.trail = []             # its decisions in order

    def clone(self, origin=""):
        w = Witness(self.entry, self.results, origin, self.rules)
        w.parents = [self.id]
        return w

    def text(self):
        """All that a run is given, as text"""
        return json.dumps([self.entry, self.results]
                          + ([self.rules] if self.rules else []),
                          sort_keys=True)

    def key(self):
        """(a digest of that: a search asks for the key of a hundred
        thousand runs and keeps it, and a tape may be a hundred thousand
        bytes)"""
        return hashlib.blake2b(self.text().encode(), digest_size=16).digest()


class still:
    """No collection of garbage while the events of a run are read: they
    may be some hundred thousand, none of them garbage before the end, and
    to look for some in them again and again takes most of the time."""

    def __enter__(self):
        self.was = gc.isenabled()
        gc.disable()

    def __exit__(self, *exc):
        if self.was:
            gc.enable()


MANY = 5_000_000        # objects: some hundred megabytes


def collect_seldom(share=0.05):
    """Full collections of garbage take this share of the time at most.
    They look at all there is, which grows as the search goes on: some
    seconds each, and Python makes one every few.  One is made sooner
    when there is twice as much as after the last.  (Of what there is
    now: the most memory the process ever had only goes up, and what it
    was allowed to let lie went up with it.)"""
    young, some, all_ = gc.get_threshold()
    at = {"began": 0.0, "due": 0.0, "size": 0}
    size = sys.getallocatedblocks

    def turned(phase, info):
        now = time.time()
        if info["generation"] == 2:
            if phase == "start":
                at["began"] = now
            else:
                at["due"] = now + (now - at["began"]) / share
                at["size"] = size()
                gc.set_threshold(max(young, 20000), some, 1 << 30)
        elif phase == "stop" and at["due"] and (
                now >= at["due"] or size() > 2 * at["size"] + MANY):
            at["due"] = 0.0
            gc.set_threshold(max(young, 20000), some, all_)
    gc.callbacks.append(turned)
    return turned


def packed(path):
    """The trace of a long run takes some ten megabytes, those of a round
    several gigabytes: they are kept in a tenth of that"""
    if path.stat().st_size > PACK:
        Path(f"{path}.gz").write_bytes(gzip.compress(path.read_bytes(), 1))
        path.unlink()


class Run:
    def __init__(self):
        self.events = []
        self.externals = []
        self.end = None
        self.at = None
        self.error = None


_WORKER = None      # in a worker process: its own Gen, with its own program


def _worker_init(args):
    global _WORKER
    # the process that started this one ends it; an interrupt from the
    # keyboard goes to that one
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    parent = os.getppid()

    def watch():
        # if that process is gone without a word, go too: this one's
        # program ends when its controller does
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(0)

    threading.Thread(target=watch, daemon=True).start()
    g = Gen(**args)
    g.open(light=True)
    _WORKER = g


def _worker_ready(_):
    time.sleep(0.2)         # long enough for every worker to get one
    return os.getpid()


def _worker_play(task):
    """A whole run of a witness, and what it showed."""
    entry, results, closed, most, rules, _WORKER.watch = task
    closed = set(closed)
    with still():
        _, run = _WORKER.play(Witness(entry, results, rules=rules),
                              closed=closed, most=most)
        return _WORKER.digest(run, closed)


def _worker_real(task):
    """A real run of a witness, or None: it is made again where it is
    asked for, and what is wrong is said there."""
    try:
        return _WORKER.real_run(task)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _worker_values(task):
    entry, results, para, site, refs = task
    return _WORKER.values_at(Witness(entry, results), para, tuple(site), refs)


def _processes(n, init, args):
    """Worker processes.  A worker begins by loading the main program
    again from its file; when there is no such file (the caller is a
    script read from standard input, or an interactive session) it must
    not try: they are started within hidden()."""
    return ProcessPoolExecutor(
        n, mp_context=multiprocessing.get_context("spawn"),
        initializer=init, initargs=args)


class hidden:
    def __enter__(self):
        self.main = sys.modules.get("__main__")
        self.path = getattr(self.main, "__file__", None)
        self.hide = self.path is not None and not os.path.exists(self.path)
        if self.hide:
            del self.main.__file__

    def __exit__(self, *exc):
        if self.hide:
            self.main.__file__ = self.path


class Solving:
    """Questions to solve.py: which inputs take this decision this way?
    They are answered by processes that each have explored the program."""

    def __init__(self, gen, processes):
        self.gen, self.n = gen, processes
        self.program = solve.Program(gen.cwd, gen.program, gen.ends)
        p = self.program
        solve.calc(p.truncate)      # in the main thread, see there
        own = gen.driver.program == gen.program
        self.entry = {}             # name of an entry value -> field number
        for name in gen.entry_scalars:
            f = p.by_name.get(name)
            if not f or not (own or f["storage"] == "LINKAGE"):
                raise ValueError(f"entry value {name} is not an item of "
                                 f"{gen.program}")
            self.entry[name] = f["id"]
        self.buffer = None
        if gen.buffer:
            f = p.by_name.get("DFHCOMMAREA") or p.by_name.get(gen.buffer)
            if not f or f["storage"] != "LINKAGE":
                raise ValueError(f"where {gen.buffer} is in {gen.program} "
                                 f"is not known")
            self.buffer = f["id"]

        # storage as a run with nothing set finds it (gen.scratch has had
        # things put in it)
        c, _ = gen.play(Witness(), until=(ENTRY, (0, 0)))
        if c is None:
            raise ValueError("the program does not start")

        def get(fid):
            got = c.get(f"#{fid}", raw=True, prog=gen.program)
            return bytes.fromhex(got[0].get("hex") or "")
        try:
            self.start = solve.start_of(p, get)
        finally:
            gen.shut(c)
        self.pool = _processes(processes, solve.work_init, (
            gen.cwd, gen.program, self.start, list(self.entry.values()),
            self.buffer, gen.bufsize, gen.ends))
        with hidden():
            self.about = [self.pool.submit(solve.work_about)
                          for _ in range(processes)]
        self.asked = {}             # outcome -> how often
        self.running = {}           # future -> outcome
        self.answers = {}           # outcome -> "found", "impossible", ...
        self.have = None            # outcomes the model has a path to
        self.order = [(d["id"], o) for d in p.decisions for o in (True, False)]
        gen.rng_solve.shuffle(self.order)

    def open_goals(self, again=False):
        g = self.gen
        return [x for x in self.order if x not in g.covered
                and x not in self.running.values()
                and (x not in self.answers or again
                     and self.answers[x] == "time"
                     and self.asked[x] < len(SOLVE_SECONDS))]

    def step(self, wait=0.0, again=False):
        """Take what was answered, ask more.  True while something is
        being worked out."""
        g = self.gen
        if self.about and self.about[0].done():
            first = self.about[0].result()
            self.have = first.get("have")
            self.about = []
            if "error" in first:
                g.log(f"solver: not used: {first['error']}")
                self.order, self.running = [], {}
                return False
            g.log(f"solver: {first['statements']} statements run on "
                  f"{first['inputs']} unknown input bytes, "
                  f"{first['ways']} outcomes have a path")
            for why, n in sorted(first["unknown"].items(),
                                 key=lambda x: -x[1])[:6]:
                g.log(f"solver:    not followed: {why} ({n})")
        for x in self.open_goals(again)[:max(2 * self.n - len(self.running), 0)]:
            k = self.asked[x] = self.asked.get(x, 0) + 1
            left = max(g.deadline - time.time(), 1)
            self.running[self.pool.submit(
                solve.work_solve, x, min(SOLVE_SECONDS[k - 1], left))] = x
        if wait and self.running:
            wait_for(list(self.running), timeout=wait,
                     return_when=FIRST_COMPLETED)
        for f in [f for f in self.running if f.done()]:
            x = self.running.pop(f)
            found, why = f.result()
            self.take(x, found, why)
        return bool(self.running)

    def take(self, x, found, why):
        g = self.gen
        g.stats["solver_asked"] += 1
        if not found:
            self.answers[x] = why
            return
        for proposal in found:
            wit = self.witness(*proposal)
            run, = g.plays([wit]) if g.procs is None else \
                list(g.procs.map(_worker_play, [(wit.entry, wit.results, [], None,
                                                  wit.rules, g.watch)]))
            if x in run["cov"] and run["end"]:
                break
        worked = x in run["cov"] and run["end"]
        self.answers[x] = "found" if worked else "wrong"
        d = self.program.decisions[x[0]]
        if not worked:
            g.stats["solver_wrong"] += 1
            g.log(f"solver: its inputs for {d['stmt']} at line {d['line']} "
                  f"{'true' if x[1] else 'false'} did not work")
            return
        g.consider(wit, run, f"worked out: {d['stmt']} at line {d['line']} "
                   f"{'true' if x[1] else 'false'}", "solver")

    def witness(self, entry, calls):
        g, w = self.gen, Witness()
        for (kind, fid), data in entry.items():
            f = self.program.fields[fid]
            if kind == "buffer":
                w.entry[g.buffer] = data.decode("latin-1")
            else:
                name = next(n for n, i in self.entry.items() if i == fid)
                w.entry[name] = str(int.from_bytes(
                    data, "big", signed=bool(f.get("signed")))) \
                    if f["type"] == "numeric" and "COMP" in \
                    f.get("usage", "").upper() and "-" not in f["usage"] \
                    else {"hex": data.hex()} if f["type"] == "numeric" \
                    else data.decode("latin-1")
        for line, name, text, fields in calls:
            values = {}
            for fid, items in fields.items():
                if type(fid) is not str:
                    values |= {HANDLE if self.program.fields[i]["name"] == HANDLE
                               else f"#{i}": v for i, v in items.items()}
            w.results.append({"_cmd": f"{line}:{name} {text}", "_name": name,
                              "fields": values})
            if name in self.program.files:
                w.results[-1]["_op"] = "file"
                w.results[-1]["status"] = fields["status"].decode("latin-1")
                continue
            if name == "ACCEPT":
                w.results[-1]["_op"] = "accept"
                if "value" in fields:
                    w.results[-1]["value"] = fields["value"].decode("latin-1")
                if "hex" in fields:
                    w.results[-1]["hex"] = fields["hex"].hex()
            if "return_code" in fields:
                w.results[-1]["return_code"] = fields["return_code"][0]
        return w

    def decided(self):
        """Is every outcome covered, or known to be out of reach?  (What
        a subscript outside its table does is nothing to look for.)"""
        return bool(self.order) and not self.about and all(
            x in self.gen.covered
            or self.answers.get(x) in ("impossible", "outside")
            for x in self.order)

    def check(self):
        """Has the model made every witness's decisions as the program
        did?  Then what it calls impossible can be believed."""
        g, p = self.gen, self.program
        bad = 0
        for w in g.witnesses:
            if any(n != g.buffer and n not in self.entry for n in w.entry):
                continue        # started with a whole record (direct.py):
                                # not one the model is started with
            entry = {("buffer" if n == g.buffer else self.entry[n]): v
                     for n, v in w.entry.items()}
            try:
                got = solve.deep(lambda: solve.retrace(
                    p, self.start, entry,
                    [{**r.get("fields", {}),
                      "return_code": r.get("return_code", 0),
                      **{k: r[k] for k in ("status", "value", "hex")
                         if k in r}}
                     for r in g.answers(w)],
                    buffer=self.buffer, bufsize=g.bufsize))
            except Exception as e:  # noqa: BLE001
                got, err = None, f"{type(e).__name__}: {e}"
            else:
                err = None
            if got != w.trail:
                bad += 1
                if getattr(self, "strayed", None) is None:
                    # where: the first decision the model makes otherwise
                    self.strayed = w.id
                    k = next((i for i, (a, b) in enumerate(
                        zip(got or (), w.trail)) if tuple(a) != tuple(b)),
                        min(len(got or ()), len(w.trail)))
                    there = w.trail[k] if k < len(w.trail) else None
                    line = next((d["line"] for d in g.table.decisions
                                 if there and d["id"] == there[0]), None)
                    self.stray_at = err or (
                        f"at decision {k} of its run"
                        + (f": decision {there[0]} (line {line}) went "
                           f"{there[1]}, the model "
                           + (f"has decision {got[k][0]} go {got[k][1]}"
                              if k < len(got) else "ends before it")
                           if there else ": the model goes on, the run ends"))
        return bad

    def close(self):
        procs = list((getattr(self.pool, "_processes", None) or {}).values())
        for f in self.running:
            f.cancel()
        for x in procs:             # one may be in the middle of a question
            x.kill()
        self.pool.shutdown(wait=True, cancel_futures=True)


class Gen:
    def __init__(self, argv, cwd, env, program, outdir, *,
                 buffer=None, bufsize=2000, buflen=None, entry_scalars=(),
                 budget=300, seed=1, timeout=5.0, max_events=50000,
                 jobs_per_para=4, threads=1, solvers=0, ends=solve.ENDS,
                 logdir=None):
        self.args = dict(argv=[str(a) for a in argv], cwd=str(cwd), env=env,
                         program=program, outdir=str(outdir),
                         logdir=str(logdir) if logdir else None, buffer=buffer,
                         bufsize=bufsize, buflen=buflen,
                         entry_scalars=list(entry_scalars), timeout=timeout,
                         max_events=max_events, ends=list(ends))
        self.ends = list(ends)
        self.procs = None
        # the parts of the program's storage that its runs tell the course
        # of (context.py), or None; and what is told of each such run
        self.watch = self.told = None
        self.errors = {}            # search -> where it was stopped (units.py)
        self.stopped = False        # by a signal, in a round (units.py)
        self.run_cost = 0.0         # seconds a run takes, of late (plays())
        self.argv = [str(a) for a in argv]
        self.cwd, self.env, self.program = cwd, env, program
        self.out = Path(outdir)
        self.out.mkdir(parents=True, exist_ok=True)
        # the logs: witgen.log, and for each witness the events of its
        # real run and what the program displayed
        self.logs = Path(logdir) if logdir else self.out / "logs"
        self.logs.mkdir(parents=True, exist_ok=True)
        self.buffer, self.bufsize = buffer, bufsize
        self.buflen = buflen
        self.entry_scalars = list(entry_scalars)
        self.budget, self.timeout = budget, timeout
        self.max_events = max_events or EVENTS      # (None: how_long())
        self.jobs_per_para = jobs_per_para
        self.budget0, self.jobs0 = budget, jobs_per_para
        self.deadline = None
        self.at_dry = self.at_more = None
        # Runs made at the same time.  A run is a copy of the program,
        # a process of its own, but reading what it reports is work for
        # Python, and Python threads take turns at that.  So whole runs
        # (combining, tracing) are given to that many worker processes,
        # each with its own program to copy; the trials of the fuzzer,
        # which are copies of one stopped run, are made by threads.
        # What is found is looked at here, in the order the runs were
        # asked for.
        self.threads = max(int(threads), 1)
        self.pool = ThreadPoolExecutor(self.threads) if self.threads > 1 else None
        self.lock = threading.Lock()
        self.rng = random.Random(seed)
        self.rng_solve = random.Random(seed)
        self.solvers, self.solving = solvers, None
        self.model_strays = None    # witnesses the model does not retrace
        self.witnesses = []
        self.covered = set()
        self.ctx_covered = set()
        self.paras_covered = set()
        self.seen_keys = set()
        self.queue = []
        self.parked = []
        self.varied = {}            # (call, result) -> runs it was tried in
        self.compared = {}          # item -> values it was compared with
        self.done_jobs = set()
        self.para_jobs = {}
        self.hot_jobs = {}
        self.ways_done = set()      # (paragraph, site, way) fuzzed from
        self.way_of = {}
        self.deltas = []
        self.delta_keys = set()
        self.values = {}
        self.src_all = {}
        self.bufmap = {}
        self.enc_cache = {}
        self.stats = dict(plays=0, trials=0, jobs=0, recipes=0, lifted=0,
                          lift_failed=0, real_runs=0, real_mismatch=0,
                          taint_plays=0, combine_plays=0,
                          by_lift=0, by_combine=0, by_vary=0, by_solver=0,
                          steps=0, solver_asked=0, solver_wrong=0)
        self.history = []
        self.local = {}             # outcome -> how a paragraph reached it
        self.unreachable = None     # outcomes reach.py shows no input takes
        self.said = None            # ... for the next round: kept.said()
        self.runs = None            # what runs showed, for it: kept.Runs
        self.unended = set()        # ... taken by runs that did not end
        self.made, self.cut = 0, {}     # runs; those without an end: why
        self.t0 = time.time()

    # ---------------------------------------------------------- set-up

    def open(self, light=False):
        """light: only what a run needs (for a worker process)."""
        self.ctl = Controller()
        self.root = self.ctl.start(self.argv, cwd=self.cwd, env=self.env,
                                   stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        self.driver = Table(self.root.hello["fields"])
        self.table = Table(Path(self.cwd) / f"{self.program}.cobul.json")
        self.m0 = self.root.mark()
        self.files = self.file_list()
        self.handles = self.handle_labels()
        self.ops = "call" + ",file" * bool(self.files) \
            + ",accept" * self.accepts()
        self.read_keys = self.keyed_reads() if self.files else {}
        self.own = {}
        for d in self.table.decisions:
            if d.get("para") is not None:
                self.own.setdefault(self.table.paragraphs[d["para"]]["name"],
                                    []).append(d["id"])
        self.para_of = {d: p for p, ds in self.own.items() for d in ds}
        self.scratch = None
        if light:
            return
        if self.args["max_events"] is None:
            self.how_long()
        if self.threads > 1:
            self.procs = _processes(self.threads, _worker_init, (self.args,))
            with hidden():          # start them all now
                list(self.procs.map(_worker_ready, range(self.threads)))
        if self.buffer:
            self.discover_buffer()
        if self.scratch is None:
            # a copy stopped inside the program, to ask what bytes a
            # value makes in a field
            self.scratch, _ = self.play(Witness(), until=(FIRST_BOUNDARY, (0, 0)))
        if self.scratch is None:
            # (a program of one paragraph has no boundary to stop at: its
            # entry will do)
            self.scratch, _ = self.play(Witness(), until=(ENTRY, (0, 0)))
        if self.solvers:
            self.open_solver()

    def how_long(self):
        """--max-events, where it is not given: a program whose first run
        takes more than most is given room for that run twice over.  (The
        run is made without its events, so that one that goes round for
        ever is known at little cost: such a program has the usual.)"""
        self.max_events, wait = MOST_EVENTS, self.timeout
        self.timeout = 4 * wait
        t0 = time.time()
        _, r = self.play(Witness(), collect=[])
        took, n = time.time() - t0, (r.end or {}).get("seq", 0)
        self.max_events, self.timeout = EVENTS, wait
        if n > EVENTS // 2 or r.end is not None and took > wait / 4:
            self.max_events = max(2 * n, EVENTS)
            # (its events are sent and read as well)
            self.timeout = max(wait * self.max_events / EVENTS, 8 * took)
            self.log(f"the first run takes {n} events and {took:.1f} s: runs "
                     f"are given up after {self.max_events} or "
                     f"{self.timeout:.0f} s")
        elif r.end is None:
            self.log(f"the run with nothing set does not end: "
                     f"{r.error or 'more than %d events' % MOST_EVENTS}")
        self.args.update(max_events=self.max_events, timeout=self.timeout)

    def file_list(self):
        """The program's files: name -> {"records": [field numbers],
        "organization"}"""
        code = Path(self.cwd) / f"{self.program}.cobul.code.json"
        if code.exists():
            text = code.read_text()
            if any(f'"cob_file_sort_{x}"' in text for x in ("using", "giving")):
                self.close()
                raise SystemExit(
                    f"witgen: {self.program} sorts whole files (SORT ... "
                    f"USING or GIVING).  That reads and writes them without "
                    f"a statement a tape could answer: this program is not "
                    f"one it can make witnesses for.")
            code = json.loads(text)
            return {f["name"]: f for f in F.read_by_key(
                code.get("files", ()), code["code"])}
        out = {}
        for f in self.table.fields:
            if f["parent"] is None and "file" in f:
                out.setdefault(f["file"], {
                    "name": f["file"], "records": [],
                    "organization": "indexed"})["records"].append(f["id"])
        return out

    def for_next(self, name, text, arg_fields):
        """For a call of NO_MORE: the items that say there are no more, and
        those that say there was one.  Otherwise two empty ones."""
        for call, start, what in NO_MORE:
            if call != name or not (text or "").startswith(start):
                continue
            items = [arg_fields[i] if type(i) is int and i < len(arg_fields)
                     else i for i, _, _ in what]
            if all(type(i) is str and self.table.field(i) for i in items):
                return ({i: x[1] for i, x in zip(items, what)},
                        {i: x[2] for i, x in zip(items, what)})
        return {}, {}

    def stand_ins(self, blank):
        """NO_MORE for the runtime ("by_text" of answers)"""
        out = []
        for call, start, what in NO_MORE:
            if type(what[0][0]) is int:
                args = [None] * (what[-1][0] + 1)
                for i, v, _ in what:
                    args[i] = v
                result = {"args": args, "fields": blank}
            elif self.table.field(what[0][0]):
                result = {"fields": {**blank, **{i: v for i, v, _ in what}}}
            else:
                continue
            out.append({"name": call, "text": start + "*", "result": result})
        return out

    def handle_labels(self):
        code = Path(self.cwd) / f"{self.program}.cobul.code.json"
        return solve.Labels(json.loads(code.read_text())["code"]
                            if code.exists() and self.table.field(HANDLE)
                            else [])

    def accepts(self):
        """Does the program ACCEPT anything?"""
        code = Path(self.cwd) / f"{self.program}.cobul.code.json"
        text = code.read_text() if code.exists() else ""
        return any(f'"{x}"' in text for x in A.CALLS)

    def keyed_reads(self):
        """Line of each READ by a key -> the key, when it is in the record"""
        out, code = {}, Path(self.cwd) / f"{self.program}.cobul.code.json"
        areas = {i for f in self.files.values() for i in f["records"]}

        def root(i):
            while self.table.fields[i]["parent"] is not None:
                i = self.table.fields[i]["parent"]
            return i

        def walk(x):
            if isinstance(x, list):
                for y in x:
                    walk(y)
            elif isinstance(x, dict):
                if x.get("stmt") == "READ" and x.get("body") \
                        and x["body"][-1].get("do") == "cob_read":
                    k = (x["body"][-1]["args"][1] or {}).get("f")
                    if k is not None and root(k) in areas:
                        out[x["line"]] = k
                for y in x.values():
                    walk(y)
        if code.exists():
            walk(json.loads(code.read_text())["code"])
        return out

    def open_solver(self):
        try:
            import z3                               # noqa: F401
        except ImportError:
            try:
                sys.path.append(str(solve.Z3_HERE))
                import z3                           # noqa: F401
            except ImportError:
                self.log("solver: not used: Python has no module z3 "
                         "(pip install z3-solver)")
                return
        if not (Path(self.cwd) / f"{self.program}.cobul.code.json").exists():
            self.log(f"solver: not used: {self.program} was not compiled "
                     f"with -fcobul-code")
            return
        try:
            self.solving = Solving(self, self.solvers)
        except (ValueError, KeyError, RuntimeError, OSError,
                CobulError) as e:
            self.log(f"solver: not used: {e}")

    def close(self):
        if self.solving is not None:
            self.solving.close()
        if self.pool is not None:
            self.pool.shutdown(wait=True)
        if self.procs is not None:
            self.procs.shutdown(wait=True, cancel_futures=True)
        try:
            self.root.kill()
        except Exception:
            pass
        self.ctl.close()

    def each(self, fn, items):
        """fn of every item, in order: at the same time when there are
        threads for it."""
        items = list(items)
        if self.pool is None or len(items) < 2:
            return [fn(x) for x in items]
        return list(self.pool.map(fn, items))

    def log(self, *a):
        self.note(f"[{time.time() - self.t0:7.1f}s] " + " ".join(map(str, a)))

    def note(self, line):
        """A line for whoever watches, and for witgen.log."""
        # (a value in it may be any bytes, and the terminal or the
        # locale may know only ASCII)
        try:
            print(line, flush=True)
        except UnicodeEncodeError:
            print(line.encode("ascii", "backslashreplace").decode(),
                  flush=True)
        with open(self.logs / "witgen.log", "a", encoding="utf-8",
                  errors="backslashreplace") as f:
            f.write(line + "\n")

    def log_files(self, name):
        """The logs of one witness's real run (its trace is in one of
        two files, see packed())."""
        return (self.logs / f"{name}.trace.jsonl",
                self.logs / f"{name}.stdout",
                self.logs / f"{name}.trace.jsonl.gz")

    def trace_of(self, w):
        """The events of a witness's real run"""
        plain, _, small = self.log_files(f"w{w.id:04d}")
        text = plain.read_text() if plain.exists() else \
            gzip.decompress(small.read_bytes()).decode()
        return [json.loads(x) for x in text.splitlines()]

    # ------------------------------------------------------------ plays

    def is_outbound(self, e):
        """A CALL, a file statement or an ACCEPT of the program under
        test: its result comes from the witness, whatever is called."""
        return e.get("op") in ("call", "file", "accept") \
            and e.get("prog") == self.program

    def items_of(self, e):
        """The items an outbound operation can fill: the arguments of a
        CALL, the records of the file of a READ, what is in the item of an
        ACCEPT (not of a date or a time, which is one value)"""
        if e.get("op") == "accept":
            f = self.table.field(e["field"]) if e.get("field") else None
            return [] if not f or e["source"] in A.CLOCK else [
                f"#{g['id']}" for g in (
                    [f] if f["type"] != "group"
                    else self.table.elementary(f["id"]))
                if not self.table.dims(g)]
        if e.get("op") == "call":
            got = e.get("arg_fields", [])
            if e.get("name") != "CICS" or not got:
                return got
            words = (e["text"] if "text" in e else command_text(e)).split()
            options = [w[:-2] for w in words if w.endswith("()")]
            pieces = len(got) - len(options)
            return got if pieces < 1 else [*got[:pieces], *(
                None if solve.only_read(words[0].rstrip("()"), o, options)
                else f for o, f in zip(options, got[pieces:]))]
        if e.get("stmt") != "READ":
            return []
        line = e["at"]["line"] if "at" in e else e["line"]
        key = self.read_keys.get(line)
        at = None
        if key is not None:
            # a record read by its key has the key that was asked for
            k = self.table.fields[key]
            at = range(k["offset"], k["offset"] + k["size"])
        return [f"#{f['id']}"
                for i in self.files.get(e["file"], {}).get("records", ())
                for f in self.table.elementary(i)
                if not self.table.dims(f) and not (
                    at and f["offset"] in at and f["id"] != i)]

    @staticmethod
    def cmd_text(e):
        """What tells one outbound call from another: where it is made
        and its leading literal arguments (the command text)."""
        if e.get("op") == "accept":
            return f"{e['at']['line']}:ACCEPT {e['source']}"
        if e.get("op") == "file":
            return f"{e['at']['line']}:{e['file']} {e['stmt']}" + \
                (" NEXT" if e.get("next") else "")
        return f"{e['at']['line']}:{e.get('name')} {command_text(e)}"

    def arrives(self, e, para):
        if e.get("prog") != self.program:
            return False
        if para == FIRST_BOUNDARY:
            return e["ev"] == "boundary"
        if para == ENTRY:
            return e["ev"] == "prog_enter"
        return (e["ev"] == "prog_enter" and e["to"]["para"] == para) or \
            (e["ev"] == "boundary" and e["kind"] != "return"
             and e["to"]["para"] == para)

    def shut(self, c):
        try:
            if not c.ended:
                c.drop(wait=False)
        except (CobulError, OSError, socket.timeout):
            pass
        c.close()

    @staticmethod
    def same_call(cmd, text):
        """Is a result recorded for the call `cmd` for the call `text`?
        Told by the line and the name: what the runtime goes by too."""
        return cmd is None or cmd.split(" ")[0] == text.split(" ")[0]

    def answers(self, wit):
        """The witness's results as the program takes them by itself
        ("answers"): each with the line and name of the CALL it is for.
        The result after one that sets HANDLE puts it back.  A label is
        taken only where CICS would (solve.Labels)."""
        out, jumped, taken = [], False, False
        for r in wit.results:
            e = {a: v for a, v in r.items() if a[0] != "_"}
            if r.get("_op") != "accept":
                to = str(e.get("fields", {}).get(HANDLE, "0"))
                to = int(to) if to.isdecimal() else 0
                text = r.get("_cmd", "").partition(" ")[2]
                no = to and self.handles.why and (
                    text and to not in self.handles.after(text)
                    or taken and to in self.handles.abend)
                if no or jumped and HANDLE not in e.get("fields", {}):
                    e["fields"] = {**e.get("fields", {}), HANDLE: "0"}
                jumped = to > 0 and not no
                taken = jumped and to in self.handles.abend or taken \
                    and not solve.HANDLES_AGAIN.match(text)
            if r.get("_cmd"):
                line, _, rest = r["_cmd"].partition(":")
                e["line"], e["name"] = int(line), rest.split(" ")[0]
                if r.get("_op") == "file":
                    e["op"], e["file"] = "file", e.pop("name")
                    e["stmt"] = rest.split(" ")[1]
                    if not any(x["file"] == e["file"]
                               and x.get("stmt", e["stmt"]) == e["stmt"]
                               for x in wit.rules):
                        # (where a rule gives the record, an entry that
                        # says nothing leaves it to the rule)
                        e.setdefault("status", "00" if e.get("fields") else
                                     F.usual(e["stmt"],
                                             rest.endswith(" NEXT")))
                    elif e.get("fields"):
                        e.setdefault("status", "00")
                elif r.get("_op") == "accept":
                    e["op"] = "accept"
                    del e["name"]
                    if not any(e.get(a) for a in ("value", "hex", "fields")):
                        e["op"] = "none"        # what it really gives
            out.append(e)
        return out

    def externals_of(self, wit, events):
        """What each outbound CALL of a run was answered with, from the
        events: the same rule the runtime applied."""
        out, jumped = [], False
        given = self.answers(wit)
        blank = {HANDLE: "0"} if self.table.field(HANDLE) else {}
        asked = []                  # lines of the PERFORMs under way
        for e in events:
            if e["ev"] == "boundary" and e.get("prog", self.program) \
                    == self.program:
                # a routine that reads for whoever performs it: the lines
                # it was performed from (it, and what performed that)
                # tell its reads apart
                depth = e.get("depth")
                if isinstance(depth, int):
                    if e.get("kind") == "perform":
                        del asked[max(depth - 1, 0):]
                        asked.append(e.get("from", {}).get("line"))
                    else:
                        del asked[max(depth, 0):]
                continue
            if e["ev"] != "external" or not self.is_outbound(e):
                continue
            k = len(out)
            text = self.cmd_text(e)
            if k < len(given) and self.same_call(wit.results[k].get("_cmd"), text):
                result = {a: v for a, v in given[k].items()
                          if a not in ("line", "name", "op", "file", "stmt")}
            else:
                result = {"fields": {HANDLE: "0"}} \
                    if jumped and e["op"] == "call" else {}
                none, _ = self.for_next(e.get("name"), text.partition(" ")[2],
                                        e.get("arg_fields", []))
                if none:
                    result = {"fields": {**blank, **none}}
            if e["op"] == "file":
                # what the program had in the end, when nobody said
                result["status"] = e.get("status") or result.get("status", "00")
                if e.get("ruled"):
                    # (and what a rule gave: the values of this run)
                    result["fields"] = {**result.get("fields", {}),
                                        **e["ruled"]}
            elif e["op"] == "accept":
                # the value it had in the end: a tape that gives it makes
                # the same run on another day
                out.append({"_cmd": text, "_name": e["source"], "_op": "accept",
                            "_from": asked[-3:] or None,
                            "arg_fields": self.items_of(e), "result": {
                                a: e[a] for a in ("value", "hex") if a in e}})
                continue
            elif e.get("name") in self.ends:
                result["stop"] = True
            jumped = str(result.get("fields", {}).get(HANDLE, "0")) != "0"
            out.append({"_cmd": text, "_name": e.get("name") or e.get("file"),
                        "_op": e["op"], "_from": asked[-3:] or None,
                        "arg_fields": self.items_of(e), "result": result})
        return out

    def play(self, wit, until=None, closed=None, most=None,
             collect=COLLECT):
        """Run a witness in a copy.  With until=(paragraph, site) the
        copy is returned stopped at that arrival (site: see arrivals);
        otherwise it runs to the end and None is returned with what
        happened.  most: the events it may make, when fewer than usual;
        collect: those it tells of.

        The copy is told everything in the message that starts it: what
        to collect, the entry values, the results of the calls it will
        make.  It runs without asking, and reports once.  closed: the
        decisions whose compared values are not wanted."""
        with self.lock:
            self.stats["plays"] += 1
        run = Run()
        if until and self.driver.program == self.program and (
                until[0] == ENTRY or tuple(until[1]) == (0, 0)
                and until[0] == self.first_paragraph()):
            # the program is its own main program: the mark is its entry
            c = self.root.rerun(self.m0, max_events=self.max_events)
            c.conn.settimeout(self.timeout)
            try:
                for n, v in wit.entry.items():
                    c.cmd("set", name=n,
                          **(v if isinstance(v, dict) else {"value": v}))
            except (CobulError, OSError) as exc:
                run.error = str(exc)
                self.shut(c)
                return None, run
            run.at = self.root.hello.get("event")
            return c, run
        stops = {"cmd": "stops", "events": [], "collect": collect,
                 "args": ARGS,
                 "quiet": {self.program: sorted(
                     self.closed() if closed is None else closed)}}
        if self.watch:
            stops["context"] = {"prog": self.program, "parts": self.watch}
        if until:
            stops["events"] = ["boundary", "prog_enter"]
            if until[0] not in (FIRST_BOUNDARY, ENTRY):
                stops["paras"] = [until[0]]
        blank = {HANDLE: "0"} if self.table.field(HANDLE) else {}
        otherwise = {"fields": blank} if blank else {}
        then = [stops,
                *({"cmd": "set", "name": n,
                   **(v if isinstance(v, dict) else {"value": v})}
                  for n, v in wit.entry.items()),
                {"cmd": "answers", "results": self.answers(wit),
                 "rules": wit.rules,
                 "calls": "!" + self.program, "otherwise": otherwise,
                 "by_text": self.stand_ins(blank),
                 "ops": self.ops, "ends": self.ends},
                {"cmd": "continue"}]
        c = self.root.rerun(self.m0, max_events=min(
            most or self.max_events, self.max_events), then=then)
        c.conn.settimeout(self.timeout)
        try:
            seen = {}
            stop = c.next_stop()
            while stop is not None:
                run.events += stop.get("collected", [])
                e = stop["event"]
                run.events.append(e)
                if stop.get("collected_dropped"):
                    run.error = "too many events"       # some are not known
                    break
                if e["ev"] == "prog_exit" and e["prog"] == self.driver.program:
                    run.end = e
                    break
                if until and self.arrives(e, until[0]):
                    line = self.entered_from(e)
                    k = seen.get(line, 0)
                    seen[line] = k + 1
                    if until[0] in (FIRST_BOUNDARY, ENTRY) or (line, k) == tuple(until[1]):
                        run.at = e
                        run.externals = self.externals_of(wit, run.events)
                        # from here on the calls are whoever's that
                        # holds the copy
                        c.answers(off=True)
                        return c, run
                stop = c.cont()
        except (socket.timeout, TimeoutError):
            run.error = "timeout"
            try:
                os.kill(c.hello["pid"], signal.SIGKILL)
            except OSError:
                pass
        except (CobulError, OSError) as exc:
            run.error = str(exc)
        run.externals = self.externals_of(wit, run.events)
        self.shut(c)
        return None, run

    def play_partial(self, wit, max_events=None, fine=False):
        """A run that does not end, as far as it gets: a copy that
        reaches the event limit exits without reporting what it
        collected, so this one stops at every external statement (and
        hands over what it collected so far) until the copy is gone.  The
        run has events and externals; its end is None.  A loop that asks
        for nothing has no external statement: `fine` stops at every
        decision as well."""
        run = Run()
        blank = {HANDLE: "0"} if self.table.field(HANDLE) else {}
        otherwise = {"fields": blank} if blank else {}
        then = [{"cmd": "stops", "events": ["external", "decision"]
                 if fine else ["external"], "collect": COLLECT,
                 "args": ARGS, "quiet": {self.program: []}},
                *({"cmd": "set", "name": n,
                   **(v if isinstance(v, dict) else {"value": v})}
                  for n, v in wit.entry.items()),
                {"cmd": "answers", "results": self.answers(wit),
                 "rules": wit.rules,
                 "calls": "!" + self.program, "otherwise": otherwise,
                 "by_text": self.stand_ins(blank),
                 "ops": self.ops, "ends": self.ends},
                {"cmd": "continue"}]
        c = self.root.rerun(self.m0, max_events=max_events or self.max_events,
                            then=then)
        c.conn.settimeout(self.timeout)
        try:
            stop = c.next_stop()
            while stop is not None:
                run.events += stop.get("collected", [])
                e = stop["event"]
                run.events.append(e)
                if e["ev"] == "prog_exit" and e["prog"] == self.driver.program:
                    run.end = e
                    break
                stop = c.cont()
        except (socket.timeout, TimeoutError):
            run.error = "timeout"
            try:
                os.kill(c.hello["pid"], signal.SIGKILL)
            except OSError:
                pass
        except (CobulError, OSError) as exc:
            run.error = str(exc)
        run.externals = self.externals_of(wit, run.events)
        self.shut(c)
        return run

    def probe_copy(self, wit, dec, nth, most=600):
        """A copy of the witness's run stopped where the probe of
        decision `dec` begins (-fcobul-probes: an anchor, or the start of
        the decision's paragraph), the time before the decision's nth
        evaluation: the nth stop there from which the probe, run as it
        is, comes to the decision (from there to it the program changes
        nothing but data items, so the run does the same).  The copy is
        the caller's to shut; None when there is no such stop."""
        d = next((x for x in self.table.decisions if x["id"] == dec), None)
        self.probe_why = "the decision has no probe"
        if d is None or d.get("probe") is None:
            return None
        anchor = d.get("anchor", -1)
        if anchor >= 0:
            stops = {"cmd": "stops", "events": ["anchor"],
                     "anchors": [anchor]}
        elif d.get("para") is None:
            self.probe_why = "the decision's paragraph is not known"
            return None
        else:
            para = self.table.paragraphs[d["para"]]["name"]
            # (the first paragraph begins where the program is entered)
            stops = {"cmd": "stops", "events": ["boundary", "prog_enter"],
                     "paras": [para]}
        blank = {HANDLE: "0"} if self.table.field(HANDLE) else {}
        otherwise = {"fields": blank} if blank else {}
        then = [stops,
                *({"cmd": "set", "name": n,
                   **(v if isinstance(v, dict) else {"value": v})}
                  for n, v in wit.entry.items()),
                {"cmd": "answers", "results": self.answers(wit),
                 "rules": wit.rules,
                 "calls": "!" + self.program, "otherwise": otherwise,
                 "by_text": self.stand_ins(blank),
                 "ops": self.ops, "ends": self.ends},
                {"cmd": "continue"}]
        c = self.root.rerun(self.m0, max_events=self.max_events, then=then)
        c.conn.settimeout(self.timeout)
        seen = n = here = 0
        doing = "starting"
        # (why there is no copy, for the search's log: probe_why)
        self.probe_why = "the run ended before the decision's turn"
        try:
            stop = c.next_stop()
            while stop is not None:
                if n >= most:
                    self.probe_why = f"more than {most} stops on the way"
                    break
                n += 1
                e = stop["event"]
                if e["ev"] == "prog_exit" and e["prog"] == self.driver.program:
                    if not here:
                        self.probe_why = "the run never stopped where " \
                                         "the probe begins"
                    elif not seen:
                        self.probe_why = "the probe never came to the " \
                                         "decision from where it begins"
                    break
                if e.get("prog") == self.program and (
                        e["ev"] == "anchor" or e["ev"] == "boundary"
                        and e.get("kind") != "return"
                        or e["ev"] == "prog_enter" and anchor < 0
                        and (e.get("to") or {}).get("para") == para):
                    here += 1
                    doing = f"the probe at its stop {here}"
                    r = c.probe(d["probe"], [[]], brief=True,
                                bases=d.get("probe_saves"))
                    if r[0].get("error"):
                        # (a fault in the probe's code: no copy for it)
                        self.probe_why = "the probe fails as it is: " \
                                         + str(r[0]["error"])[:60]
                        break
                    if any(x["id"] == dec
                           for x in r[0].get("decisions", ())):
                        seen += 1
                        if seen == nth:
                            self.probe_why = None
                            return c
                doing = f"going on after stop {n}" + (
                    f" (probed {here})" if here else "")
                stop = c.cont()
        except (CobulError, OSError, socket.timeout) as exc:
            # (what the copy was asked last: the same for every copy
            # that fails the same way, so the counts add up)
            self.probe_why = (f"error: {type(exc).__name__}: {exc}"[:110]
                              + "; " + re.sub(r"\d+", "N", doing))
        self.shut(c)
        return None

    def first_paragraph(self):
        return next((p["name"] for p in self.table.paragraphs
                     if not p.get("declarative")), None)

    def coverage(self, events):
        return {(e["id"], e["outcome"]) for e in events
                if e["ev"] == "decision" and e["prog"] == self.program}

    @staticmethod
    def entered_from(e):
        """The line a paragraph was entered from (0: the program's
        entry)."""
        return (e.get("from") or {}).get("line", 0) if e["ev"] == "boundary" \
            else 0

    def arrivals(self, events):
        """Every arrival at a paragraph, in order: (paragraph, site, at)
        with site = (the line it was entered from, how many times it
        had been entered from there before) and at = the event's place
        in the list.  The line tells the uses of a shared paragraph
        apart: counting arrivals does not, because which arrival is
        which changes with the path (in CardDemo's COACTUPC the second
        and third part of the SSN are only edited when the first is
        valid, so the second arrival at the numeric edit is the SSN's
        second part in one run and the FICO score in another)."""
        count, out = {}, []
        for i, e in enumerate(events):
            if e.get("prog") != self.program:
                continue
            if e["ev"] == "prog_enter" or (e["ev"] == "boundary"
                                           and e["kind"] != "return"):
                p, line = e["to"]["para"], self.entered_from(e)
                k = count.get((p, line), 0)
                count[(p, line)] = k + 1
                out.append((p, (line, k), i))
        return out

    def contexts(self, events):
        """Decision outcomes with the arrival of their paragraph they
        were taken in: (decision, outcome, site)."""
        now, out = {}, set()
        starts = {i: (p, site) for p, site, i in self.arrivals(events)}
        for i, e in enumerate(events):
            if i in starts:
                p, (line, k) = starts[i]
                now[p] = (line, min(k, ARRIVALS - 1))
            elif e["ev"] == "decision" and e.get("prog") == self.program:
                out.add((e["id"], e["outcome"],
                         now.get(e["at"]["para"], (0, 0))))
        return out

    def new_values(self, vals):
        """Of the values a run compared, those that decisions still open
        compared for the first time: (decision, part, side, value)"""
        closed, out = self.closed(), set()
        for d, n, side, v in vals:
            if d in closed:
                continue
            seen = self.values.get((d, n, side), ())
            if v not in seen and len(seen) < VALUES:
                out.add((d, n, side, v))
        return out

    def closed(self):
        """The decisions that have gone both ways: their values are of
        no interest any more."""
        return {d for d, o in self.covered if (d, not o) in self.covered}

    def seen(self, events, closed=(), told=False, how=True):
        """What the events of a run show, gone through once: they may be
        some hundred thousand.  cov, ctx, trail, paras, sites as
        coverage(), contexts(), ... say them; vals: the values compared
        by decisions not in closed; sigs (how): which parts of each
        condition were looked at, and how they came out; asked: how many
        decisions were made before each thing the program was given; steps
        (told): the decisions made before it, and what of the context
        changed."""
        prog, count, now = self.program, {}, {}
        # (a decision in a loop goes the same way thousands of times: one
        # pair for all of them, here and in what is sent to who asked)
        ways, one = {}, sys.intern
        cov, ctx, vals = set(), set(), {}
        trail, sigs, asked, steps, paras, sites = [], [], [], [], [], []
        n = 0
        for e in events:
            ev = e["ev"]
            if ev == "external":
                if self.is_outbound(e):
                    asked.append(n)
            if e.get("prog") != prog:
                continue
            if told and e.get("ctx"):
                steps.append((n, [(i, bytes.fromhex(x))
                                  for i, x in e["ctx"]]))
            if ev == "decision":
                got = e["id"], e["outcome"]
                d, o = got = ways.setdefault(got, got)
                n += 1
                trail.append(got)
                cov.add(got)
                ctx.add((d, o, now.get(e["at"]["para"], (0, 0))))
                parts = e.get("parts")
                if how:
                    sigs.append(one(parts_sig(e)) if parts else "")
                if parts and d not in closed:
                    for p in parts:
                        for side in ("left", "right"):
                            v = p.get(side)
                            if p.get(side + "_field") and isinstance(v, str):
                                # (a counter may have thousands; more
                                # than VALUES have at least a new one)
                                some = vals.setdefault((d, p["n"], side),
                                                       set())
                                if len(some) <= VALUES:
                                    some.add(v)
            elif ev == "prog_enter" or (ev == "boundary"
                                        and e["kind"] != "return"):
                p, line = e["to"]["para"], self.entered_from(e)
                k = count.get((p, line), 0)
                count[p, line] = k + 1
                now[p] = line, min(k, ARRIVALS - 1)
                paras.append(p)
                sites.append((p, (line, k)))
        vals = {(*k, v) for k, some in vals.items() for v in some}
        return {"cov": cov, "ctx": ctx, "vals": vals, "trail": trail,
                "sigs": sigs, "asked": asked, "steps": steps, "paras": paras,
                "sites": sites}

    def digest(self, run, closed=None):
        """What a run showed, in the little that is needed to judge it:
        made where the run was made, so that the events themselves need
        not travel between processes."""
        got = self.seen(run.events, self.closed() if closed is None
                        else closed, bool(self.watch))
        return {"end": run.end is not None, "cov": got["cov"],
                "events": (run.end or {}).get("seq", 0),
                **({} if run.end is not None else {"cut": run.error}),
                **({"steps": got["steps"]} if self.watch else {}),
                "ctx": got["ctx"], "vals": got["vals"],
                "externals": run.externals, "asked_at": got["asked"],
                # the decisions in order: direct.py follows a run by them
                "trail": got["trail"], "sigs": got["sigs"]}

    def shows_new(self, dg):
        if dg["ctx"] - self.ctx_covered:
            return True
        return bool(self.new_values(dg["vals"]))

    def plays(self, wits, most=None):
        """Whole runs of witnesses: the digest of each, in order.  most:
        the events each may make, when fewer than usual (a run that is
        expected to end soon or not at all)."""
        wits, t0 = list(wits), time.time()
        if self.procs is None or len(wits) < 2:
            closed, out = self.closed(), []
            for w in wits:
                with still():
                    out.append(self.digest(self.play(
                        w, closed=closed, most=most)[1], closed))
        else:
            self.stats["plays"] += len(wits)
            closed = sorted(self.closed())
            out = list(self.procs.map(
                _worker_play, [(w.entry, w.results, closed, most, w.rules,
                                self.watch) for w in wits],
                chunksize=max(len(wits) // (self.threads * 4), 1)))
        if wits:
            # (what a run takes, here and now: as many as are made at once)
            one = (time.time() - t0) / len(wits)
            self.run_cost += (one - self.run_cost) * (
                0.1 if self.run_cost else 1.0)
        for dg in out:
            if not dg["end"]:
                self.unended |= dg["cov"]
                # (a run that is stopped at its limit says nothing)
                why = dg.get("cut") or (
                    "for its events" if most is None or
                    most >= self.max_events else "as a short try")
                why = "for its time" if why == "timeout" else why
                self.cut[why] = self.cut.get(why, 0) + 1
        self.made += len(out)
        if self.told is not None:
            self.told(wits, out)
        return out

    def values_many(self, tasks):
        """values_at for each (witness, paragraph, site, refs)."""
        tasks = list(tasks)
        if self.procs is None or len(tasks) < 2:
            return [self.values_at(*t) for t in tasks]
        self.stats["plays"] += len(tasks)
        return list(self.procs.map(
            _worker_values,
            [(w.entry, w.results, para, list(n), refs)
             for w, para, n, refs in tasks],
            chunksize=max(len(tasks) // (self.threads * 4), 1)))

    # ------------------------------------------------- the entry buffer

    def pattern(self, which):
        if which == 0:
            return "".join(chr(0x21 + i % 90) for i in range(self.bufsize))
        if which == 1:
            return "".join(chr(0x21 + (i // 90) % 90)
                           for i in range(self.bufsize))
        return "".join(chr(0x21 + 89 - i % 90) for i in range(self.bufsize))

    def discover_buffer(self):
        """Which fields of the program are copies of which bytes of the
        entry buffer: run with patterns in it and look where they turn
        up at the program's first boundary.  Two patterns give the place;
        a third tells a copy from a constant that happens to look like
        one (a flag the program has just set to '1').

        A program often copies the whole buffer to a record of its own
        and changes a field or two of it before its first PERFORM.  Such
        a field does not show the pattern, but its neighbours do: when
        the fields of a record that were found all sit at the same
        distance from their place in the record, every other field of
        the record is taken to sit there too."""
        # the items of the buffer itself hold its bytes: that is what the
        # buffer is, and needs no run to be found (a program may test them
        # where they are and end before its first boundary)
        # (under CICS the buffer is the driver's; the program has it as
        # DFHCOMMAREA, the name CICS gives it)
        buf = self.table.field(self.buffer) or self.table.field("DFHCOMMAREA")
        for f in (self.table.elementary(buf["id"]) if buf else ()):
            off = f["offset"] - buf["offset"]
            if f["type"] != "group" and not self.table.dims(f) \
                    and 0 <= off and off + f["size"] <= self.bufsize:
                self.bufmap[f["id"]] = (off, f["size"])
        got = []
        for which in (0, 1, 2):
            w = Witness({self.buffer: self.pattern(which)})
            if self.buflen:
                w.entry[self.buflen] = str(self.bufsize)
            c, run = self.play(w, until=(FIRST_BOUNDARY, (0, 0)))
            if c is None:
                self.log(f"entry buffer: {len(self.bufmap)} fields of "
                         f"{self.program} are in {self.buffer}; no boundary "
                         f"is reached to look for copies of it", run.error)
                return
            fields = {f["id"]: f for f in c.get(all=True, raw=True,
                                                prog=self.program)
                      if "hex" in f}
            got.append(fields)
            if which < 2:
                self.shut(c)
            else:
                self.scratch = c

        def plain(f):
            return f["type"] != "group" and f["name"] != "FILLER" \
                and not self.table.dims(f)

        for fid, f0 in got[0].items():
            f = self.table.fields[fid]
            if not plain(f) or fid not in got[1] or fid not in got[2]:
                continue
            b0 = bytes.fromhex(f0["hex"])
            b1 = bytes.fromhex(got[1][fid]["hex"])
            b2 = bytes.fromhex(got[2][fid]["hex"])
            if not b0 or not (0x21 <= b0[0] < 0x21 + 90
                              and 0x21 <= b1[0] < 0x21 + 90):
                continue
            off = (b0[0] - 0x21) + 90 * (b1[0] - 0x21)
            if off + len(b0) > self.bufsize or len(b2) != len(b0):
                continue
            if all(b0[j] == 0x21 + (off + j) % 90
                   and b1[j] == 0x21 + ((off + j) // 90) % 90
                   and b2[j] == 0x21 + 89 - (off + j) % 90
                   for j in range(len(b0))):
                self.bufmap[fid] = (off, len(b0))

        # the rest of a record whose fields agree on where it starts
        def record(f):
            while f["parent"] is not None:
                f = self.table.fields[f["parent"]]
            return f["id"]

        starts = {}
        for fid, (off, _) in self.bufmap.items():
            f = self.table.fields[fid]
            starts.setdefault(record(f), []).append(off - f["offset"])
        for rec, deltas in starts.items():
            delta = max(set(deltas), key=deltas.count)
            if len(deltas) < 3 or deltas.count(delta) * 5 < len(deltas) * 4:
                continue
            for f in self.table.fields:
                if f["id"] in self.bufmap or not plain(f) \
                        or f["id"] not in got[0] or record(f) != rec:
                    continue
                off = f["offset"] + delta
                if 0 <= off and off + f["size"] <= self.bufsize:
                    self.bufmap[f["id"]] = (off, f["size"])
        self.log(f"entry buffer: {len(self.bufmap)} fields of {self.program} "
                 f"are copies of {self.buffer}")

    def encode(self, fid, kind, payload) -> bytes:
        """The bytes a field holds after it is given a value."""
        key = (fid, kind, payload)
        if key in self.enc_cache:
            return self.enc_cache[key]
        if kind == "hex":
            self.enc_cache[key] = bytes.fromhex(payload)
            return self.enc_cache[key]
        if self.scratch is None:
            return None
        ref = f"#{fid}"
        with self.lock:             # one copy answers these, one at a time
            if key not in self.enc_cache:
                try:
                    if kind == "cond":
                        self.scratch.set(payload, True, prog=self.program)
                    else:
                        self.scratch.set(ref, payload, prog=self.program)
                    got = self.scratch.get(ref, raw=True, prog=self.program)
                    self.enc_cache[key] = bytes.fromhex(got[0]["hex"])
                except CobulError:
                    self.enc_cache[key] = None
        return self.enc_cache[key]

    def patch(self, buf, fid, kind, payload):
        data = self.encode(fid, kind, payload)
        if data is None:
            return buf
        off, size = self.bufmap[fid]
        if buf is None:
            buf = "\x00" * self.bufsize
        buf = buf.ljust(self.bufsize, " ")
        return buf[:off] + data[:size].decode("latin-1") + buf[off + size:]

    # ------------------------------------------------------- witnesses

    def tape_lines(self, wit):
        lines = []
        if wit.entry:
            lines.append({"op": "entry", "fields": wit.entry})
        for r in wit.results:
            e = {"name": r.get("_name")}
            if r.get("_op") == "file":
                e = {"op": "file", "file": r["_name"],
                     "stmt": r["_cmd"].split(" ")[1]}
            elif r.get("_op") == "accept":
                e = {"op": "accept", "source": r["_name"]}
                if "hex" in r:
                    r = {k: v for k, v in r.items() if k != "value"}
            lines.append({**e, **{k: v for k, v in r.items()
                                  if k[0] != "_" and (k != "fields" or v)}})
        return "".join(json.dumps(x) + "\n" for x in lines)

    def real_task(self, wit, name):
        """The witness as a real run, its tape and no controller: what
        real_run() needs to make it"""
        self.stats["real_runs"] += 1
        tape = self.out / f"{name}.tape.jsonl"
        trace, shown, _ = self.log_files(name)
        tape.write_text(self.tape_lines(wit))
        env = dict(self.env)
        env.update({"COBUL_TAPE": str(tape),
                    "COBUL_TAPE_CALLS": "!" + self.program,
                    "COBUL_TAPE_OPS": self.ops,
                    "COBUL_TRACE": str(trace)})
        return (self.argv, self.cwd, env, str(trace), str(shown),
                sorted(self.closed()))

    def real_run(self, task):
        """(its return code, what it showed: seen()) of a real run"""
        argv, cwd, env, trace, shown, closed = task
        p = subprocess.run(argv, cwd=cwd, env=env,
                           capture_output=True, timeout=60)
        with still():
            # (seen() has no use for the ends of PERFORMs, which are a
            # third of what a long run tells)
            events = json.loads("[" + ",".join(
                x for x in Path(trace).read_text().splitlines()
                if '"kind":"return"' not in x) + "]")
            got = self.seen(events, set(closed), how=False)
            del events
        packed(Path(trace))
        # kept with the witness: what the run did and, when it displayed
        # anything, what
        shown = Path(shown)
        if p.stdout:
            shown.write_bytes(p.stdout)
        else:
            shown.unlink(missing_ok=True)
        return p.returncode, {k: got[k] for k in (
            "cov", "ctx", "vals", "trail", "paras", "sites")}

    def files_of(self, name):
        return [self.out / f"{name}.tape.jsonl", *self.log_files(name)]

    def real_runs(self, wits):
        """{number in wits: (name, return code, what it showed)}: several
        real runs at once, each under a name of its own for now"""
        if self.procs is None or len(wits) < 2:
            return {}
        names = [f"given{i}" for i in range(len(wits))]
        out = {}
        for i, got in enumerate(self.procs.map(_worker_real, [
                self.real_task(w, n) for w, n in zip(wits, names)])):
            if got is not None:
                out[i] = (names[i], *got)
        return out

    def taken_over(self, wits):
        """Is what these witnesses' runs showed in the round before what
        they show now?  Some of them are made again to see that."""
        import kept
        if self.runs is None or not self.runs.old:
            return False
        some = [w for w in wits if kept.run_id(w) in self.runs.old]
        some = some[::max(len(some) // kept.SAMPLE, 1)][:kept.SAMPLE]
        if self.runs.agree([self.runs.get(w) for w in some],
                           self.plays(some)):
            return bool(some)
        self.log("the witnesses given do not show what they showed in the "
                 "round before: all of them are run again")
        return False

    def given(self, source):
        """The witnesses of an earlier search are run and kept (--from):
        this one goes on from them."""
        rows = [json.loads(x) for x in open(source)]
        rows.sort(key=lambda r: -len(r.get("outcomes", ())))
        wits = [Witness(r.get("entry"), r.get("results"),
                        r.get("origin", ""), r.get("rules")) for r in rows]
        self.stats.setdefault("by_given", 0)
        had = self.taken_over(wits)
        for i in range(0, len(wits), 64):
            with still():
                self.given_some(wits[i:i + 64], had)
        self.log(f"{len(rows)} witnesses given, {len(self.witnesses)} kept: "
                 f"{len(self.covered)} outcomes")

    def given_some(self, part, had):
        """(given())"""
        was = {id(w): x for w in part
               for x in [had and self.runs.get(w)] if x}
        new = [w for w in part if id(w) not in was]
        shown = {id(w): dg for w, dg in zip(new, self.plays(new))}
        part = [(w, was[id(w)][0] if id(w) in was else shown[id(w)])
                for w in part]
        part = [(w, dg) for w, dg in part if dg.get("end")]
        fits = [(w, dg) for w, dg in part if self.shows_new(dg)]
        for w, dg in fits:
            self.answered(w, dg)
        real = {id(w): (f"had{k}", 0, was[id(w)][1])
                for k, (w, _) in enumerate(fits) if id(w) in was
                and self.runs.link(was[id(w)][2], f"had{k}")}
        fits = [w for w, _ in fits if id(w) not in real]
        real.update((id(fits[k]), v)
                    for k, v in self.real_runs(fits).items())
        for w, dg in part:
            self.consider(w, dg, w.origin or "given", how="given",
                          real=real.get(id(w)))
        for name, *_ in real.values():
            for f in self.files_of(name):
                f.unlink(missing_ok=True)

    goals = None                # see goals_of(): None is every decision

    def is_goal(self, dec):
        return self.goals is None or dec in self.goals

    @staticmethod
    def answered(wit, dg):
        """The witness has the results its run was given"""
        wit.results = [{**x["result"], "_cmd": x["_cmd"], "_name": x["_name"],
                        **({"_op": x["_op"]} if x["_op"] != "call" else {}),
                        **({"_from": x["_from"]} if x.get("_from") else {})}
                       for x in dg["externals"]]

    def consider(self, wit, run, why, how="lift", real=None):
        """A candidate that ran to its end in a copy.  It becomes a
        witness when the real run of its tape shows something new.
        real: that run, if it was made already (real_runs())"""
        dg = run if isinstance(run, dict) else self.digest(run)
        # (the first run that ends is a witness whatever it shows: a
        # program without a decision has one run, and that is its test)
        first = not self.witnesses
        if not dg["end"] or not (first or self.shows_new(dg)):
            return None
        cov = dg["cov"]
        self.answered(wit, dg)
        if wit.key() in self.seen_keys:
            return None
        self.seen_keys.add(wit.key())
        if self.handles.why and any(
                str(r.get("fields", {}).get(HANDLE, "0"))
                != str(e.get("fields", {}).get(HANDLE, "0"))
                for r, e in zip(wit.results, self.answers(wit))):
            return None             # it took a label CICS would not have
        name = f"w{len(self.witnesses):04d}"
        if real is None:
            rc, showed = self.real_run(self.real_task(wit, name))
        else:
            was, rc, showed = real
            for a, b in zip(self.files_of(was), self.files_of(name)):
                b.unlink(missing_ok=True)
                if a.exists():
                    a.rename(b)
        real = showed["cov"]
        if rc == 96:
            # the tape is not a run of the program (it ended before the
            # program did, or an entry is for another call): nothing to
            # replay, so no witness
            self.stats["real_unfit"] = self.stats.get("real_unfit", 0) + 1
            (self.out / f"{name}.tape.jsonl").unlink(missing_ok=True)
            for f in self.log_files(name):
                f.unlink(missing_ok=True)
            return None
        if real != cov:
            self.stats["real_mismatch"] += 1
            self.log(f"   real run of {name} differs from its copy: "
                     f"status {rc}, {len(real)} against {len(cov)} outcomes")
        ctx = showed["ctx"]
        values = self.new_values(showed["vals"])
        if not (ctx - self.ctx_covered) and not values and not first:
            (self.out / f"{name}.tape.jsonl").unlink()
            for f in self.log_files(name):
                f.unlink(missing_ok=True)
            return None
        wit.step = not (ctx - self.ctx_covered)
        if wit.step:
            self.stats["steps"] += 1
        # where this run went somewhere no run had gone: the places to
        # fuzz from this run in particular
        wit.hot = {(self.para_of.get(d), site)
                   for d, _, site in ctx - self.ctx_covered}
        for d, n, side, v in values:
            self.values.setdefault((d, n, side), set()).add(v)
        new = real - self.covered
        wit.calls = [(x["_cmd"], x.get("arg_fields") or [])
                     for x in dg["externals"]]
        wit.id = len(self.witnesses)
        wit.cov, wit.ctx, wit.steps = real, ctx, dg.get("steps")
        wit.trail = showed["trail"]
        wit.paras, wit.sites = showed["paras"], showed["sites"]
        wit.origin = why
        self.witnesses.append(wit)
        self.covered |= real
        if self.runs is not None and real == cov:
            self.runs.add(wit, dg, showed)
        self.ctx_covered |= ctx
        new_paras = set(wit.paras) - self.paras_covered
        self.paras_covered |= set(wit.paras)
        self.stats["by_" + how] += len(new)
        if new or first:
            self.history.append((round(time.time() - self.t0, 1),
                                 len(self.witnesses), len(self.covered),
                                 len(self.paras_covered)))
            self.log(f"   + {name}: {len(new)} new outcomes, "
                     f"{len(new_paras)} new paragraphs ({why}); total "
                     f"{len(self.covered)} outcomes, {len(self.paras_covered)} "
                     f"paragraphs")
        self.schedule(wit)
        return wit

    def uncovered_own(self, para, n=None):
        if n is None:
            return sum((d, o) not in self.covered
                       for d in self.own.get(para, []) for o in (True, False))
        return sum((d, o, n) not in self.ctx_covered
                   for d in self.own.get(para, []) for o in (True, False))

    def schedule(self, wit):
        for p, n in wit.sites:
            if n[1] < ARRIVALS and self.own.get(p) \
                    and (wit.id, p, n) not in self.done_jobs:
                self.done_jobs.add((wit.id, p, n))
                self.queue.append((wit, p, n))

    def way(self, wit, para, site):
        """Which way a run takes a paragraph at an arrival: the outcomes
        of the paragraph's own decisions there."""
        key = (wit.id, para, site)
        if key not in self.way_of:
            self.way_of[key] = hash(frozenset(
                (d, o) for d, o, at in wit.ctx
                if at == site and self.para_of.get(d) == para))
        return self.way_of[key]

    @staticmethod
    def at(para, site):
        """A paragraph and where it was entered from, for the log."""
        line, k = site
        return f"{para}@{line}" + (f"#{k}" if k else "")

    # ---------------------------------------------------------- lifting

    def sentinels(self, f):
        """Values to give an input to see where it goes.  For text
        every position has its own character, so a field that gets a
        part of the input shows which part."""
        if f["type"] == "numeric":
            n = max(int(f.get("digits") or 4) - max(int(f.get("scale") or 0), 0), 1)
            return ["7" * min(n, 9), "1"]
        n = f["size"]
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        digits = "1234567890"
        return [(letters * (n // 26 + 1))[:n], (digits * (n // 10 + 1))[:n]]

    def sources(self, externals):
        out = [("entry", n) for n in self.entry_scalars]
        out += [("buf", fid) for fid in self.bufmap]
        for k, x in enumerate(externals):
            for name in x["arg_fields"]:
                f = self.table.field(name) if name else None
                if not f:
                    continue
                subs = [f] if f["type"] != "group" \
                    else self.table.elementary(f["id"])
                out += [("res", k, s["id"]) for s in subs
                        if not self.table.dims(s)]
        return out

    def source_field(self, src):
        if src[0] == "entry":
            return self.driver.field(src[1])
        return self.table.fields[src[-1]]

    def apply_source(self, wit, src, kind, payload, externals=(),
                     lifting=False, part=None):
        """The witness with one of its inputs given a value.  part =
        (offset, text): only those characters of a text input."""
        w = wit.clone()
        if src[0] == "entry":
            w.entry[src[1]] = payload if kind == "value" else \
                bytes.fromhex(payload).decode("latin-1")
        elif src[0] == "buf":
            if part:
                off, size = self.bufmap[src[1]]
                buf = (w.entry.get(self.buffer) or "\x00" * self.bufsize) \
                    .ljust(self.bufsize, " ")
                text = part[1][:max(size - part[0], 0)]
                at = off + part[0]
                w.entry[self.buffer] = buf[:at] + text + buf[at + len(text):]
            else:
                w.entry[self.buffer] = self.patch(w.entry.get(self.buffer),
                                                  src[1], kind, payload)
            if lifting and self.buflen:
                # the program has to be told the buffer is that long: a
                # length of 0, or one that ends before these bytes, would
                # keep them from it
                try:
                    told = int(w.entry.get(self.buflen) or 0)
                except (TypeError, ValueError):
                    told = 0
                off, size = self.bufmap[src[1]]
                if told < off + size:
                    w.entry[self.buflen] = str(self.bufsize)
        else:
            k, fid = src[1], src[2]
            while len(w.results) <= k:
                x = externals[len(w.results)] if len(w.results) < len(externals) \
                    else {}
                w.results.append({} if not x else {
                    "_cmd": x["_cmd"], **({"_op": x["_op"]}
                                          if x["_op"] != "call" else {})})
            r = dict(w.results[k])
            if self.of_another_file(r, externals, k, fid):
                # (what a READ gives is a record of its own file: a
                # field of another file's record there is an input no
                # file gives, and takes outcomes no input can)
                return w
            fields = dict(r.get("fields", {}))
            if part:
                size = self.table.fields[fid]["size"]
                cur = fields.get(f"#{fid}")
                if isinstance(cur, dict):
                    cur = bytes.fromhex(cur.get("hex", "")).decode("latin-1")
                cur = (cur if isinstance(cur, str) else "").ljust(size, "\x00")
                text = part[1][:max(size - part[0], 0)]
                fields[f"#{fid}"] = (cur[:part[0]] + text
                                     + cur[part[0] + len(text):])[:size]
            else:
                fields[f"#{fid}"] = {"hex": payload} if kind == "hex" else payload
            r["fields"] = fields
            if r.get("_op") == "file" and not str(r.get("status", "0"))[0] == "0":
                r["status"] = "00"          # it has to return the record
            none, good = self.for_next(*self.called(externals, r, k))
            if self.table.fields[fid]["name"] not in good:
                # ... and say that there was one
                fields.update({i: v for i, v in good.items()
                               if fields.get(i, none[i]) == none[i]})
            w.results[k] = r
        return w

    def of_another_file(self, r, externals, k, fid):
        """Is result k for a statement of one file, and the item `fid`
        in a record of another?"""
        x = externals[k] if k < len(externals) else {}
        if (r.get("_op") or x.get("_op")) != "file":
            return False
        mine = self.files.get(self.called(externals, r, k)[0])
        if mine is None:
            return False
        top = fid
        while self.table.fields[top]["parent"] is not None:
            top = self.table.fields[top]["parent"]
        return top not in mine["records"] and any(
            top in f["records"] for f in self.files.values())

    @staticmethod
    def called(externals, r, k):
        """(name, command, arguments) of the call that result k is for"""
        x = externals[k] if k < len(externals) else {}
        where, _, text = (r.get("_cmd") or x.get("_cmd", "")).partition(" ")
        return where.partition(":")[2], text, x.get("arg_fields", [])

    def values_at(self, wit, para, n, refs):
        c, run = self.play(wit, until=(para, n))
        if c is None:
            return None
        try:
            # the bytes: a numeric item that holds text has no value
            got = c.get(*refs, raw=True, prog=self.program)
            vals = [x.get("hex") for x in got]
        except CobulError:
            vals = None
        self.shut(c)
        return vals if vals and len(vals) == len(refs) else None

    def taint(self, wit, para, n, externals, names):
        """For each needed field: the inputs of the run that change it
        at this arrival, and whether it then holds the input's value."""
        refs = [self.table.ref_of(x) for x in names]
        base = self.values_at(wit, para, n, refs)
        out = {x: [] for x in names}
        if base is None:
            return out, None
        # each input given a value that shows where it goes; a second
        # value for those whose first one keeps the run from arriving
        sources = self.sources(externals)
        texts = [self.sentinels(f) if f else []
                 for f in map(self.source_field, sources)]
        got, left = {}, list(range(len(sources)))
        for turn in (0, 1):
            tasks = [(i, texts[i][turn]) for i in left if turn < len(texts[i])]
            self.stats["taint_plays"] += len(tasks)
            found = self.values_many(
                (self.apply_source(wit, sources[i], "value", s, externals),
                 para, n, refs) for i, s in tasks)
            left = []
            for (i, s), vals in zip(tasks, found):
                if vals is None:
                    left.append(i)
                else:
                    got[i] = (s, vals)
        for i, src in enumerate(sources):
            if i not in got:
                continue
            s, vals = got[i]
            for x, b, v in zip(names, base, vals):
                if v != b:
                    # does the field hold the input, or a part of it?
                    text = bytes.fromhex(v).decode("latin-1") \
                        .rstrip(" \x00") if isinstance(v, str) else ""
                    off = s.find(text) if text else -1
                    if off < 0 and text and text.startswith(s):
                        off = 0
                    out[x].append((src, off >= 0, max(off, 0)))
        return out, dict(zip(names, base))

    def value_of(self, name, kind, payload):
        """A set of a trial as (kind, payload) with kind value or hex."""
        if kind != "cond":
            return kind, payload
        f = self.table.field(name)
        for c in (f or {}).get("conditions", []):
            if c["name"] == payload and c["values"]:
                v = c["values"][0]
                if "value" in v:
                    return "value", str(v["value"])
                fig = v.get("figurative", "")
                ch = {"LOW-VALUE": "00", "HIGH-VALUE": "FF", "SPACE": "20",
                      "ZERO": "30"}.get(fig)
                if ch:
                    return "hex", ch * f["size"]
        return None, None

    def lift(self, wit, para, n, externals, t, taint, order):
        """The witness changed so that it arrives with the trial's
        values and gets the trial's results inside the paragraph."""
        k0 = len(externals)
        w = wit.clone()
        unlifted = []
        delta = []
        for name, (kind, payload) in t.sets.items():
            f = self.table.field(name)
            kind, payload = self.value_of(name, kind, payload)
            if not f or kind is None:
                unlifted.append(name)
                continue
            ways = {}
            srcs = sorted(taint.get(name, []), key=lambda x: not x[1])
            part_at = None
            if srcs:
                ways["taint"] = srcs[0][0]
                if srcs[0][1] and len(srcs[0]) > 2:
                    part_at = srcs[0][2]
            for x in t.external:
                inside = set()
                for an in x.get("arg_fields", []):
                    af = self.table.field(an) if an else None
                    if af:
                        inside |= {af["id"]} | {s["id"] for s in
                                               self.table.elementary(af["id"])}
                if f["id"] in inside:
                    ways.setdefault("inside", ("res", k0 + x["slot"], f["id"]))
            if f["id"] in self.bufmap:
                ways["buf"] = ("buf", f["id"])
            src = next((ways[k] for k in order if k in ways), None)
            if src is None:
                unlifted.append(name)
                continue
            sf = self.source_field(src)
            if kind == "hex" and sf and sf["size"] * 2 != len(payload):
                kind, payload = "value", bytes.fromhex(payload).decode("latin-1")
            part = None
            if src is ways.get("taint") and part_at is not None and sf \
                    and sf["type"] != "numeric" and src[0] != "entry":
                # the field holds the input's characters from part_at on:
                # those characters become the bytes the field has to hold
                data = self.encode(f["id"], kind, payload) \
                    if not self.table.dims(f) else None
                if data is not None:
                    part = [part_at, data.decode("latin-1")]
                elif part_at > 0 or f["size"] < sf["size"]:
                    text = payload if kind == "value" else \
                        bytes.fromhex(payload).decode("latin-1")
                    if f["type"] == "numeric" and text.isdecimal():
                        text = text.zfill(f["size"])
                    part = [part_at, text[:f["size"]].ljust(f["size"])]
            w = self.apply_source(w, src, kind, payload, externals,
                                  lifting=True, part=part)
            w.parents = [wit.id]
            delta.append(["src", list(src), kind, payload, part])
        for slot, result in t.plan.items():
            k = k0 + slot
            while len(w.results) <= k:
                w.results.append({})
            r = dict(w.results[k])
            for a, v in result.items():
                if a == "fields":
                    r["fields"] = {**r.get("fields", {}), **v}
                else:
                    r[a] = v
            r.pop("_cmd", None)
            r.pop("_op", None)
            w.results[k] = r
            delta.append(["result", k, result])
        return w, unlifted, delta

    def apply_delta(self, wit, delta):
        """A witness with a change of inputs that worked elsewhere."""
        w = wit.clone()
        for d in delta:
            if d[0] == "src":
                w = self.apply_source(w, tuple(d[1]), d[2], d[3], lifting=True,
                                      part=d[4])
            else:
                k, result = d[1], d[2]
                while len(w.results) <= k:
                    w.results.append({})
                r = dict(w.results[k])
                for a, v in result.items():
                    if a == "fields":
                        r["fields"] = {**r.get("fields", {}), **v}
                    else:
                        r[a] = v
                w.results[k] = r
        w.parents = [wit.id]
        return None if w.key() == wit.key() else w

    def combine(self, wits, deltas):
        """Intersect: each change of inputs on each witness that arrives
        where the change was found.  (A run that never gets to the edit
        of the month has no use for a valid month.)"""
        todo = []

        def flush():
            for (w, why), dg in zip(todo, self.plays(w for w, _ in todo)):
                if dg["end"] and self.shows_new(dg):
                    self.seen_keys.discard(w.key())
                    self.consider(w, dg, why, "combine")
            todo.clear()

        # with workers, enough at a time to keep them all busy
        many = self.threads * 8 if self.procs is not None else 1

        for wit in wits:
            arrives = set(wit.sites)
            for delta, why, where in deltas:
                if where not in arrives:
                    continue
                w = self.apply_delta(wit, delta)
                if w is None or w.key() in self.seen_keys:
                    continue
                self.seen_keys.add(w.key())
                self.stats["combine_plays"] += 1
                todo.append((w, f"w{wit.id:04d} with {why}"))
                if len(todo) >= many:
                    flush()
                    if self.deadline and time.time() > self.deadline:
                        return
        flush()

    @staticmethod
    def resp_field(cmd, arg_fields):
        """The data item a CICS command's RESP option names.  The command
        text has `()` after each option with an argument, and the
        arguments follow the pieces of the text in the same order."""
        options = [word[:-2] for word in cmd.split(":", 1)[-1].split()
                   if word.endswith("()")]
        pieces = len(arg_fields) - len(options)
        if "RESP" not in options or pieces < 1:
            return None
        return arg_fields[pieces + options.index("RESP")]

    def results_to_try(self, cmd, arg_fields):
        """Other results for a CALL.  A command's RESP gets the values
        commands give; a subprogram's return code the usual ones.  And
        the items the call can fill (its arguments, or what is in them)
        get each value the program was seen to compare them with: the
        severity a date routine returns, a flag in a record."""
        out = []
        where, _, stmt = cmd.partition(" ")
        if where.endswith(":ACCEPT"):
            if stmt in A.CLOCK:
                return [{"value": v} for v in A.CLOCK[stmt][1]]
            return [{"fields": {name: v}} for name in arg_fields
                    for v in sorted(self.compared.get(self.table.name_of(
                        self.table.field(name)), ()))[:8]]
        if where.partition(":")[2] in self.files:
            f = self.files[where.partition(":")[2]]
            out = [{"status": v} for v in (*F.statuses(
                stmt.split(" ")[0], stmt.endswith(" NEXT"),
                f["organization"], f.get("asks_key")), *F.OTHER)]
            for name in arg_fields:
                r = self.table.field(name)
                for e in ([r] if r["type"] != "group"
                          else self.table.elementary(r["id"])):
                    en = self.table.name_of(e)
                    out += [{"status": "00", "fields": {f"#{e['id']}": v}}
                            for v in sorted(self.compared.get(en, ()))[:8]]
            return out
        none, good = self.for_next(where.partition(":")[2], stmt, arg_fields)
        if good:
            out += [{"fields": good}, {"fields": none}]
        cics = cmd.split(" ")[0].endswith(":CICS")
        resp = self.resp_field(cmd, arg_fields) if cics else None
        if resp:
            out += [{"fields": {resp: str(v)}} for v in RESPS]
        if cics and self.table.field(HANDLE):
            out += [{"fields": {HANDLE: str(n)}} for n in (1, 2, 3)]
        if cics and self.table.field("EIBRESP"):
            out += [{"fields": {"EIBRESP": str(v)}} for v in (13, 20, 27)]
        sql = cmd.split(" ")[0].endswith(":SQL")
        if sql:
            resp = next((n for n in arg_fields if n and (
                n == "SQLCODE" or n == "SQLCA" and self.table.field("SQLCODE"))),
                None)
            out += [{"fields": {"SQLCODE": str(v)}} for v in SQLCODES] \
                if resp else []
        ims = cmd.split(" ")[0].endswith(":DLI")
        if ims and self.table.field("DIBSTAT"):
            out += [{"fields": {"DIBSTAT": v}}
                    for v in dli.statuses(stmt.split(" ")[0])]
        if not cics and not sql and not ims:
            out += [{"return_code": v} for v in (4, 8, 12, 16)]
        for name in arg_fields:
            f = self.table.field(name) if name else None
            if not f or name == resp:
                continue
            for e in ([f] if f["type"] != "group"
                      else self.table.elementary(f["id"])):
                en = self.table.name_of(e)
                for v in sorted(self.compared.get(en, ()))[:8]:
                    out.append({"fields": {**good, en: v}})
        return out

    def vary_calls(self, wit):
        """Every CALL of a witness with another result.  Fuzzing would
        get there when a paragraph happens to be fuzzed with the call in
        it; this is direct, and each result of a call needs it in a run
        or two only."""
        out = []
        for k, (cmd, arg_fields) in enumerate(wit.calls):
            call = cmd.split(" ")[0]            # line:name
            for r in self.results_to_try(cmd, arg_fields):
                key = (call, json.dumps(r, sort_keys=True))
                if self.varied.get(key, 0) >= VARIED:
                    continue
                self.varied[key] = self.varied.get(key, 0) + 1
                w = wit.clone()
                while len(w.results) <= k:
                    w.results.append({})
                old = dict(w.results[k])
                new = {**old, **r}
                if "value" in r:
                    new.pop("hex", None)
                if "fields" in r:
                    new["fields"] = {**old.get("fields", {}), **r["fields"]}
                w.results[k] = new
                what = list(r.get("fields", r).items())[-1]
                out.append((w, f"w{wit.id:04d} with {cmd.split('(')[0].strip()} "
                               f"({what[0]} {what[1]!r})"))
        out += self.more_rounds(wit)
        for i in range(0, len(out), 64):
            some = out[i:i + 64]
            for (w, why), dg in zip(some, self.plays(w for w, _ in some)):
                if dg["end"] and self.shows_new(dg):
                    self.consider(w, dg, why, "vary")
            if self.deadline and time.time() > self.deadline:
                return

    def more_rounds(self, wit):
        """Runs with more records, or rows: what was returned between two
        times the same statement was run, again and again.  A report's
        second page needs as many lines as the first has; no change of
        one value gets there.  How many: a few numbers, and as many as
        make up a number the program compares something with."""
        last, pairs, times = {}, {}, {}
        def numbers(sets):
            return sorted({int(v) for vs in sets for v in vs
                           if len(v) < 10 and v.isdecimal() and 2 < int(v) <= 500})
        # the constants of decisions that are not done with come first: a
        # side that has had one value only
        done = self.closed()
        wanted = list(dict.fromkeys(
            numbers(vs for (d, _, _), vs in self.values.items()
                    if d not in done and len(vs) == 1)
            + numbers(self.compared.values())))[:12]
        for k, r in enumerate(wit.results):
            cmd = r.get("_cmd")
            if cmd in last:
                pairs[cmd] = last[cmd], k
            last[cmd] = k
            times[cmd] = times.get(cmd, 0) + (
                str(r.get("status", "0"))[0] == "0")
        out = []
        for cmd, (i, k) in pairs.items():
            aim = {v - times[cmd] + d for v in wanted
                   for d in (-1, 0, 1, 2)}
            for n in sorted({*AGAIN, *(n for n in aim if n > 0)}):
                key = (cmd, n)
                if self.varied.get(key, 0) >= VARIED or \
                        len(wit.results) + n * (k - i) > 10000:
                    continue
                self.varied[key] = self.varied.get(key, 0) + 1
                w = wit.clone()
                w.results = [dict(r) for r in (
                    wit.results[:k] + wit.results[i:k] * n + wit.results[k:])]
                out.append((w, f"w{wit.id:04d} with {n} more rounds of "
                               f"{cmd.split('(')[0].strip()}"))
        return out

    def first_run(self, seconds):
        """The run with nothing set does not end.  One that does, from the
        solver."""
        if self.solving is None:
            return
        self.log("the run with nothing set does not end: the solver is "
                 "asked for one that does")
        while not self.witnesses and time.time() - self.t0 < seconds:
            if not self.solving.step(wait=1.0) \
                    and not self.solving.open_goals():
                break

    def learn_compared(self, literals):
        """Values the fuzzer saw the program compare items with.  When
        there are new ones, the calls of every run may be worth varying
        again (only the results not yet tried are)."""
        more = False
        for name, values in literals.items():
            have = self.compared.setdefault(name, set())
            new = {v for v in values if len(v) <= 64} - have
            if new:
                have |= new
                more = True
        if more:
            for w in self.witnesses:
                w.varied = False

    def still_passed_in(self, c, wit):
        """The fields that hold, where a run is stopped, what the entry
        buffer put there: a field the program has given another value
        since is no input any more."""
        if not self.bufmap:
            return set()
        buf = (wit.entry.get(self.buffer) or "").ljust(self.bufsize, "\x00")
        try:
            got = c.get(*(f"#{fid}" for fid in self.bufmap), raw=True,
                        prog=self.program)
        except CobulError:
            return set()
        out = set()
        for fid, x in zip(self.bufmap, got):
            off, size = self.bufmap[fid]
            if x.get("hex") == buf[off:off + size].encode("latin-1").hex().upper():
                out.add(fid)
        return out

    # ---------------------------------------------------------- fuzzing

    def job(self, wit, para, n):
        """Fuzz one paragraph where a witness arrives, and lift what the
        fuzzing found."""
        self.stats["trials_an_arrival"] = self.budget
        if not self.uncovered_own(para, n):
            return
        if self.para_jobs.get((para, n), 0) >= self.jobs_per_para:
            # fuzzed often enough from other runs.  A run that went
            # somewhere new right here still gets its turn: what the
            # others arrive with is not what it arrives with.
            if (para, n) not in wit.hot or \
                    self.hot_jobs.get((para, n), 0) >= self.jobs_per_para:
                return
            self.hot_jobs[(para, n)] = self.hot_jobs.get((para, n), 0) + 1
        self.para_jobs[(para, n)] = self.para_jobs.get((para, n), 0) + 1
        self.stats["jobs"] += 1
        c, run = self.play(wit, until=(para, n))
        if c is None:
            return
        externals = run.externals
        own = set(self.own.get(para, []))
        recipes = []
        mark = c.mark()
        ex = WExplorer(c, mark, self.table, para, budget=self.budget,
                       timeout=self.timeout, max_events=5000,
                       supply_calls=True, rng=self.rng,
                       threads=self.threads, pool=self.pool)
        ex.gen, ex.base_buf = self, wit.entry.get(self.buffer)
        ex.base_len = wit.entry.get(self.buflen) if self.buflen else None
        # The calls inside the paragraph are answered as in this run, or
        # with nothing at all: both show things the other does not (past
        # a check the run passed; a screen on which nothing was typed).
        # Turn about, starting with the run's own.
        filled = self.still_passed_in(c, wit)
        for _, arg_fields in wit.calls:
            for name in arg_fields:
                f = self.table.field(name) if name else None
                if f:
                    filled |= {e["id"] for e in self.table.elementary(f["id"])}
        ex.inputs = filled
        blank = self.para_jobs.get((para, n), 1) % 2 == 0
        ex.given = () if blank else wit.results[len(externals):]
        ex.deadline = self.deadline
        try:
            for _ in ex.explore():
                pass
        except (CobulError, OSError) as exc:
            self.log(f"   fuzzing {para}: {exc}")
        # Every trial that shows what no witness does: an outcome, or an
        # outcome of this paragraph at this arrival.  The first trial to
        # show something is often one that cannot be lifted (a value
        # that an earlier paragraph rejects), so a few are kept for each.
        ways = {}
        for t in sorted(ex.all or [], key=lambda t: bool(t.focus and t.focus[1])):
            if t.origin == "real" or not t.ok:
                continue
            outs = {(d["id"], d["outcome"]) for d in t.decisions
                    if d["prog"] == self.program}
            fresh = {x for x in outs if x not in self.covered} | \
                {(d, o, n) for d, o in outs
                 if d in own and (d, o, n) not in self.ctx_covered}
            fresh = {x for x in fresh if ways.get(x, 0) < WAYS}
            if fresh:
                for x in fresh:
                    ways[x] = ways.get(x, 0) + 1
                    if len(x) == 2 and x not in self.local:
                        self.local[x] = {
                            "paragraph": para, "arrival": list(n),
                            "witness": wit.id,
                            "set": {k: ({"hex": v} if kind == "hex" else
                                        True if kind == "cond" else v)
                                    for k, (kind, v) in t.sets.items()},
                            "results": {str(k): v for k, v in t.plan.items()},
                            "answers": "blank" if blank else "run",
                            "derived": t.why}
                recipes.append((t, fresh))
        self.stats["trials"] += ex.trials
        self.learn_compared(ex.literals)
        try:
            c.drop(mark)
        except CobulError:
            pass
        self.shut(c)
        if not recipes:
            return
        before = len(self.covered), len(self.witnesses)
        self.stats["recipes"] += len(recipes)
        names = sorted({x for t, _ in recipes for x in t.sets})
        # which inputs a field comes from at this arrival is the same for
        # every run that made the same calls before it: traced once
        shape = hash(tuple(x["_cmd"] for x in externals))
        taint = {x: self.src_all[(para, n, shape, x)] for x in names
                 if (para, n, shape, x) in self.src_all}
        need = [x for x in names if x not in taint]
        found = []
        won = {}                    # outcome lifted -> [the order used, variants]
        label = self.at(para, n)
        for t, fresh0 in recipes:
            def hit(events):
                return (self.coverage(events) | self.contexts(events)) & fresh
            fresh = {x for x in fresh0
                     if x not in self.covered and x not in self.ctx_covered}
            if not fresh:
                # another trial for an outcome just lifted: its values are
                # kept as a change of inputs too.  One valid year is not
                # enough when the day it meets is 29 February.
                x = next((x for x in fresh0
                          if x in won and won[x][1] < VARIANTS), None)
                if x is not None:
                    _, unlifted, delta = self.lift(wit, para, n, externals, t,
                                                   taint, won[x][0])
                    dk = json.dumps(delta, sort_keys=True)
                    if delta and not unlifted and dk not in self.delta_keys:
                        self.delta_keys.add(dk)
                        found.append((delta, f"{label}: {t.why} (another value)",
                                      (para, n)))
                        won[x][1] += 1
                continue
            got = None
            tried = {wit.key()}     # the run as it is shows nothing new
            for attempt in (0, 1):
                for order in (("taint", "inside", "buf"),
                              ("buf", "inside", "taint"),
                              ("inside", "taint", "buf")):
                    w, unlifted, delta = self.lift(wit, para, n, externals, t,
                                                   taint, order)
                    if w.key() in tried:
                        continue
                    tried.add(w.key())
                    _, r = self.play(w)
                    if r.end is None or not hit(r.events):
                        continue
                    got = True
                    count = [order, 0]      # one count for all it showed
                    for x in hit(r.events):
                        won.setdefault(x, count)
                    dk = json.dumps(delta, sort_keys=True)
                    if delta and dk not in self.delta_keys:
                        self.delta_keys.add(dk)
                        found.append((delta, f"{label}: {t.why}", (para, n)))
                    self.consider(w, r, f"{label}: {t.why}")
                    break
                if got or not need:
                    break
                # fields with no source known yet: find them by trying
                more, _ = self.taint(wit, para, n, externals, need)
                for x in need:
                    taint[x] = sorted(more.get(x, []), key=lambda y: not y[1])
                    self.src_all[(para, n, shape, x)] = taint[x]
                need = []
            if got:
                self.stats["lifted"] += 1
            else:
                self.stats["lift_failed"] += 1
        self.log(f"job w{wit.id:04d} {self.at(para, n)}: {ex.trials} trials, "
                 f"{len(recipes)} recipes, {len(found)} changes of inputs kept, "
                 f"{len(self.covered) - before[0]} outcomes and "
                 f"{len(self.witnesses) - before[1]} witnesses more")
        if found:
            self.deltas += found
            self.combine(list(self.witnesses), found)

    def run(self, seconds):
        self.deadline = self.t0 + seconds
        zero = Witness(origin="nothing set")
        _, r = self.play(zero)
        if r.end is not None and r.end.get("how") == "blocked_io":
            at = next((e["from"] for e in r.events if e["ev"] == "prog_exit"
                       and e.get("how") == "blocked_io"), {})
            raise SystemExit(
                f"witgen: {self.program} does a file operation (line "
                f"{at.get('line')}, paragraph {at.get('para')}) that a "
                f"tape cannot answer: this program is not one it can make "
                f"witnesses for.")
        if r.end is None:
            self.first_run(seconds)
            if not self.witnesses:
                raise SystemExit(
                    f"witgen: the run with nothing set does not end "
                    f"({r.error or 'more than %d events' % self.max_events}"
                    f"), and no other was found.")
        self.consider(zero, r, "nothing set")
        while time.time() - self.t0 < seconds:
            if self.solving:
                self.solving.step()
                if self.solving.decided():
                    self.log("every outcome is covered or out of reach")
                    break
            # each call of a run that went somewhere new, failing
            plain = next((w for w in self.witnesses
                          if not w.varied and not w.step), None)
            if plain:
                plain.varied = True
                self.vary_calls(plain)
                continue
            # every witness gets every change of inputs found so far
            fresh = [w for w in self.witnesses if not w.combined]
            if fresh and self.deltas:
                # the newest run that went somewhere new first: the one
                # that got furthest is the one to build on.  Runs kept
                # only for a value they compared wait their turn.
                w = max(fresh, key=lambda w: (not w.step,
                                              -w.id if w.step else w.id))
                w.combined = True
                self.combine([w], list(self.deltas))
                continue
            for w in fresh:
                w.combined = True
            # Which arrivals can still be fuzzed: something is left to
            # find there, and it has not been fuzzed from as many runs
            # as asked for (a run that went somewhere new right there
            # has a turn of its own).  The others are put aside.
            left, ready = {}, []
            for j in self.queue:
                k = (j[1], j[2])
                if k not in left:
                    left[k] = self.uncovered_own(*k)
                if not left[k]:
                    continue
                if self.para_jobs.get(k, 0) < self.jobs_per_para or \
                        (k in j[0].hot
                         and self.hot_jobs.get(k, 0) < self.jobs_per_para):
                    ready.append(j)
                else:
                    self.parked.append(j)
            self.queue = ready
            if not ready:
                # Every arrival has had its turns and there is time left.
                # Something was found since the last time this happened:
                # one more run for each arrival.  Nothing was: five times
                # the trials for each.  (Measured on CardDemo's menus: a
                # valid option number, which opens six branches, comes up
                # within 2,000 trials and not within 800.)  That is done
                # once whatever happens, and again only when it found
                # something; then that is the end.
                # Before that: what the solver is at, and what it could
                # not answer in the time it had.
                if self.solving and self.solving.step(wait=1.0, again=True):
                    self.queue = ready
                    continue
                now = (len(self.covered), len(self.ctx_covered))
                gained, self.at_dry = now != self.at_dry, now
                if self.parked and gained:
                    self.jobs_per_para += 1
                    self.queue, self.parked = self.parked, []
                    self.log(f"another round: each arrival fuzzed from up "
                             f"to {self.jobs_per_para} runs")
                    continue
                if self.budget >= self.budget0 * MOST_TRIALS or \
                        (self.budget > self.budget0 and now == self.at_more):
                    break
                self.at_more = now
                self.budget *= MORE_TRIALS
                self.jobs_per_para = self.jobs0
                self.para_jobs, self.hot_jobs, self.parked = {}, {}, []
                self.ways_done = set()
                self.queue = [(wit, p, n) for wit in self.witnesses
                              for p, n in dict.fromkeys(wit.sites)
                              if n[1] < ARRIVALS and self.own.get(p)]
                self.log(f"nothing left to try with "
                         f"{self.budget // MORE_TRIALS} trials an arrival: "
                         f"again with {self.budget}")
                continue
            # The arrival fuzzed least so far; from a run that takes the
            # paragraph a way it has not been fuzzed from yet (most runs
            # go the same few ways, and the next one of the same kind
            # shows little new); then where a run got further, then the
            # arrival with most outcomes left, then the newest run, which
            # has got furthest.
            j = min(ready, key=lambda j: (
                self.para_jobs.get((j[1], j[2]), 0),
                (j[1], j[2], self.way(*j)) in self.ways_done,
                (j[1], j[2]) not in j[0].hot,
                -left[(j[1], j[2])], -j[0].id))
            ready.remove(j)
            self.ways_done.add((j[1], j[2], self.way(*j)))
            self.job(*j)

    # ------------------------------------------------------ the result

    def describe(self, wit):
        """The inputs of a witness with names in place of field numbers,
        for a reader: the entry values, the fields of the program that
        the entry buffer fills (those that are not empty), and for each
        CALL its command and what its result sets."""
        def name(fid):
            f = self.table.fields[fid]
            return f.get("qname") or f["name"]

        def named(fields):
            return {name(int(k[1:])) if k[:1] == "#" and k[1:].isdecimal()
                    else k: v for k, v in fields.items()}

        out = {"entry": {k: v for k, v in wit.entry.items()
                         if k != self.buffer}}
        buf = wit.entry.get(self.buffer) if self.buffer else None
        if buf:
            out["buffer"] = {
                name(fid): buf[off:off + size]
                for fid, (off, size) in sorted(self.bufmap.items(),
                                               key=lambda x: x[1])
                if buf[off:off + size].strip(" \x00")}
        out["calls"] = [
            {"call": r.get("_cmd"),
             **{k: named(v) if k == "fields" else v
                for k, v in r.items() if k[0] != "_"}}
            for r in wit.results]
        return out

    def save(self):
        with open(self.out / "witnesses.jsonl", "w") as f:
            for w in self.witnesses:
                f.write(json.dumps({
                    "id": w.id, "tape": f"w{w.id:04d}.tape.jsonl",
                    "origin": w.origin, "parents": w.parents,
                    "inputs": self.describe(w),
                    "entry": w.entry, "results": w.results,
                    **({"rules": w.rules} if w.rules else {}),
                    "outcomes": sorted(w.cov), "paragraphs": w.paras}) + "\n")
        only, never = self.paragraph_only(), self.impossible()
        names = [p["name"] for p in self.table.paragraphs]
        with open(self.out / "not_reached.jsonl", "w") as f:
            for dec in self.table.decisions:
                for o in (True, False):
                    if (dec["id"], o) in self.covered or (dec["id"], o) in only:
                        continue
                    para = dec.get("para")
                    f.write(json.dumps({
                        "decision": dec["id"], "outcome": o,
                        "impossible": (dec["id"], o) in never,
                        **self.solver_said((dec["id"], o)),
                        **({"unreachable": (dec["id"], o) in self.unreachable}
                           if self.unreachable is not None else {}),
                        **({"unended": True}
                           if (dec["id"], o) in self.unended else {}),
                        "stmt": dec["stmt"], "line": dec["line"],
                        **({"source": dec["source"]} if "source" in dec else {}),
                        **({"asked": self.is_goal(dec["id"])}
                           if self.goals is not None else {}),
                        "paragraph": names[para] if para is not None else None,
                        "paragraph_reached": para is not None
                        and names[para] in self.paras_covered}) + "\n")
        with open(self.out / "paragraph_only.jsonl", "w") as f:
            for (d, o), how in sorted(self.paragraph_only().items()):
                dec = self.table.decisions[d]
                f.write(json.dumps({
                    "decision": d, "outcome": o,
                    "impossible": (d, o) in never,
                    **self.solver_said((d, o)),
                    **({"unreachable": (d, o) in self.unreachable}
                       if self.unreachable is not None else {}),
                    "stmt": dec["stmt"],
                    "line": dec["line"],
                    **({"source": dec["source"]} if "source" in dec else {}),
                    **how,
                    "tape": f"w{how['witness']:04d}.tape.jsonl"}) + "\n")

    def try_in_paragraph(self, wit, para, n, sets, results=None,
                         answers="run"):
        """One trial: the witness run up to an arrival at the paragraph
        (n = [line it is entered from, which time from there]), the
        values set there, the paragraph run to its end
        with the results given for the calls inside it.  Returns the
        trial (parafuzz.Trial) or None when the run does not arrive.
        sets is name -> value, {"hex": ...} or True for a condition
        name, as paragraph_only.jsonl has it.  answers: what the calls
        inside the paragraph return apart from results: "run", what they
        return in the witness, or "blank", nothing (as the record says)."""
        c, run = self.play(wit, until=(para, n))
        if c is None:
            return None
        mark = c.mark()
        ex = WExplorer(c, mark, self.table, para, budget=1,
                       timeout=self.timeout, max_events=5000,
                       supply_calls=True, rng=self.rng)
        ex.gen, ex.base_buf = self, wit.entry.get(self.buffer)
        ex.base_len = wit.entry.get(self.buflen) if self.buflen else None
        ex.given = wit.results[len(run.externals):] if answers == "run" else ()
        kinds = {k: ("cond", k) if v is True else
                 ("hex", v["hex"]) if isinstance(v, dict) else ("value", v)
                 for k, v in sets.items()}
        try:
            return ex.run(kinds, {int(k): v for k, v in (results or {}).items()})
        finally:
            try:
                c.drop(mark)
            except CobulError:
                pass
            self.shut(c)

    def paragraph_only(self):
        """Outcomes that a paragraph was seen to reach with values set
        at its start, and that no whole run reaches."""
        return {x: how for x, how in self.local.items()
                if x not in self.covered}

    def check_model(self):
        """Every witness retraced by the solver's model of the program,
        decision by decision: "impossible" is only as good as that."""
        if self.solving is None or not self.witnesses:
            return
        self.model_strays = self.solving.check()
        n = len(self.witnesses)
        self.log(f"solver: its model makes the decisions of "
                 f"{n - self.model_strays} of {n} witnesses exactly"
                 + (f" (not w{self.solving.strayed:04d}: "
                    f"{getattr(self.solving, 'stray_at', '')})"
                    if self.model_strays else ""))
        wrong = [x for x, a in self.solving.answers.items()
                 if a == "impossible" and x in self.covered]
        if wrong:
            self.log(f"solver: WRONG: reached although impossible: {wrong}")
            self.model_strays += len(wrong)
        lacks = sorted(self.model_lacks())
        if lacks:
            self.log(f"solver: its model has no path to {len(lacks)} outcomes "
                     f"that were reached, so it calls nothing impossible: "
                     f"{lacks[:8]}")

    def model_lacks(self):
        """Outcomes seen in a run that the solver's model has no path to:
        with one of these it knows too little for its "impossible" """
        have = self.solving.have if self.solving else None
        return self.covered - have if have else set()

    def impossible(self, what="impossible"):
        """Outcomes that no input reaches: shown by reach.py from the
        code alone, or worked out by solve.py (those not when its model
        did not hold for every witness).  what="outside": those that only
        a subscript outside its table could lead to."""
        shown = set(self.unreachable or ()) - self.covered \
            if what == "impossible" else set()
        if self.solving is None or self.model_strays != 0 \
                or self.model_lacks():
            return shown
        return shown | {x for x, a in self.solving.answers.items()
                        if a == what and x not in self.covered}

    def find_unreachable(self, seconds=None, source=None):
        """Ask reach.py which outcomes no input can take.  Inputs are
        what the program is called with, the items named as its inputs,
        and its files' records; everything else starts as the program
        has it.  One outcome that a witness takes among them, and none
        of it is believed.  source: the witnesses the round goes on
        from; next to them is what the round before had shown."""
        import kept
        import reach
        try:
            p = solve.Program(self.cwd, self.program, self.ends)
        except (OSError, KeyError, ValueError) as e:
            self.log(f"unreachable: not looked for: {e}")
            return
        c, _ = self.play(Witness(), until=(ENTRY, (0, 0)))
        if c is None:
            return
        inputs = set()
        for name in [*self.entry_scalars, self.buffer]:
            f = p.by_name.get(name) if name else None
            if f is not None and self.driver.program == self.program:
                inputs.add(p.root[f["id"]])
        for x in p.files.values():
            for i in x["records"]:
                inputs.add(p.root[i])
        init = {}
        try:
            for r, n in p.sizes.items():
                if p.fields[r].get("storage") == "LINKAGE" or r in inputs:
                    init[r] = None
                    continue
                got = c.get(f"#{r}", raw=True, prog=self.program)
                data = bytes.fromhex(got[0].get("hex") or "")
                init[r] = data.ljust(n, b"\0") if data else None
        except (CobulError, OSError, KeyError, IndexError, ValueError) as e:
            self.log(f"unreachable: not looked for: {e}")
            return
        finally:
            self.shut(c)
        t0 = time.time()
        # (a twentieth of the time at most: on a large program it may
        # not get done)
        limit = max(20, min(120, int(0.05 * (seconds or 2400))))
        of = kept.same(self, init)
        was, r = kept.said(source, of), None
        if was and (was["found"] is not None or was["limit"] >= limit):
            self.said, found = was, was["found"]
        else:
            r = reach.Reach(p, init, seconds=limit)
            try:
                found = r.impossible()
            except Exception as e:                  # noqa: BLE001
                self.log(f"unreachable: not said: {type(e).__name__}: {e}")
                return
            self.said = {"of": of, "found": found, "limit": limit}
        if found is None:
            self.log("unreachable: not said: " + (
                r.gave_up if r else "the round before did not get it done"))
            return
        found = [(d, way) for d, way in found]
        wrong = sorted(set(found) & self.covered)
        if wrong:
            self.log(f"unreachable: WRONG, so nothing of it is believed: "
                     f"taken although shown impossible: {wrong[:8]}")
            return
        self.unreachable = set(found)
        self.log(f"unreachable: {len(found)} outcomes are taken by no input "
                 + (f"({time.time() - t0:.1f} s)" if r else
                    "(shown in the round before)"))

    def solver_said(self, x):
        """Why the solver has no input for an outcome, for the records"""
        a = self.solving.answers.get(x) if self.solving else None
        return {} if a is None else {"solver": a}

    def minimal(self):
        """Greedy set cover: the fewest witnesses with all the coverage."""
        left, chosen = set(self.covered), []
        pool = list(self.witnesses)
        while left:
            best = max(pool, key=lambda w: len(w.cov & left))
            if not best.cov & left:
                break
            chosen.append(best)
            left -= best.cov
        # (a program without a decision: its one run is the test)
        return chosen or pool[:1]


class WExplorer(Explorer):
    """parafuzz's explorer, for a program run by a driver that passes it
    an entry buffer and whose outbound calls are all supplied."""

    all = None

    def run_many(self, items):
        if self.all is None:
            self.all = []
        done = super().run_many(items)
        self.all += done
        return done

    def attempt(self, sets, plan, why="", focus=None):
        # a HANDLE label is taken once: the next result puts it back
        plan = dict(plan)
        for slot in sorted(plan):
            r = plan[slot] or {}
            if str(r.get("fields", {}).get(HANDLE, "0")) != "0":
                nxt = dict(plan.get(slot + 1) or {})
                if HANDLE not in nxt.get("fields", {}):
                    nxt["fields"] = {**nxt.get("fields", {}), HANDLE: "0"}
                    plan[slot + 1] = nxt
        sets = {k: v for k, v in sets.items() if k != HANDLE}
        return super().attempt(sets, plan, why, focus)

    def default_result(self, desc):
        if desc["op"] == "file":
            return {"status": F.usual(desc["stmt"], desc.get("next"))}
        if desc["op"] != "call":
            return None
        none, _ = self.gen.for_next(desc.get("name"), desc.get("text"),
                                    desc.get("arg_fields", []))
        return {"fields": none} if none else {}

    given = ()              # the run's own results from here on
    inputs = frozenset()    # fields the entry buffer or a call fills

    def is_input(self, name):
        f = self.table.field(name)
        return f is not None and f["id"] in self.inputs

    def result_for(self, slot, desc, t):
        """A call in the paragraph is answered as in the run that is
        fuzzed from, changed by what the trial plans for it.  (With a
        blank answer a run that got past the date routine could not be
        fuzzed any further than the date routine.)  An item the trial
        set and the answer sets too gets the trial's value: what the
        trial varies is then the call's result."""
        if desc.get("name") in self.gen.ends:
            return {"stop": True}
        desc["arg_fields"] = self.gen.items_of(desc)
        own = self.default_result(desc) or {}
        if slot < len(self.given):
            r = self.given[slot]
            if Gen.same_call(r.get("_cmd"), f"{desc['line']}:"
                             f"{desc.get('name') or desc.get('file') or 'ACCEPT'}"):
                own = {k: v for k, v in r.items() if k[0] != "_"}
        fields = dict(own.get("fields", {}))
        if fields:
            sets = {}
            for name, (kind, value) in t.sets.items():
                f = self.table.field(name)
                if f:
                    sets[f["id"]] = (value, True) if kind == "cond" else \
                        (name, {"hex": value} if kind == "hex" else value)
            for key in list(fields):
                f = self.table.fields[int(key[1:])] if key[:1] == "#" \
                    and key[1:].isdecimal() else self.table.field(key)
                if f and f["id"] in sets:
                    del fields[key]
                    key, value = sets[f["id"]]
                    fields[key] = value
        planned = t.plan.get(slot) or {}
        out = {**own, **planned}
        if "value" in planned:
            out.pop("hex", None)
        fields.update(planned.get("fields", {}))
        if fields:
            out["fields"] = fields
        return out or (None if desc["op"] == "accept" else out)

    want_changes = False    # witgen judges a trial by its decisions
    base_len = None         # the buffer's length in the run fuzzed from

    def set_commands(self, sets):
        out = super().set_commands(sets)
        g, buf, end = self.gen, None, 0
        for name, (kind, value) in sets.items():
            f = self.table.field(name)
            if f and f["id"] in g.bufmap:
                # the field is a copy of the entry buffer: the buffer
                # gets the value too, in case the copy is still to be made
                buf = g.patch(self.base_buf if buf is None else buf,
                              f["id"], kind, value)
                end = max(end, sum(g.bufmap[f["id"]]))
        if buf is not None:
            out.append((g.buffer, {"cmd": "set", "name": g.buffer,
                                   "value": buf, "prog": g.driver.program}))
            try:
                told = int(self.base_len or 0)
            except ValueError:
                told = 0
            if g.buflen and g.buflen not in sets and told < end:
                # and with a length that reaches those bytes
                out.append((g.buflen, {"cmd": "set", "name": g.buflen,
                                       "value": str(g.bufsize),
                                       "prog": g.driver.program}))
        return out

    def external_results(self, desc):
        out = []
        if desc.get("source") in A.CLOCK:
            return [{"value": v} for v in A.CLOCK[desc["source"]][1]]
        if desc["op"] == "file":
            f = self.gen.files.get(desc["file"], {})
            out = [{"status": v} for v in (*F.statuses(
                desc["stmt"], desc.get("next"),
                f.get("organization", "indexed"),
                f.get("asks_key")), *F.OTHER)]
        _, good = self.gen.for_next(desc.get("name"), desc.get("text"),
                                    desc.get("arg_fields", []))
        if good:
            out.append({"fields": good})
        if desc.get("name") == "DLI" and self.table.field("DIBSTAT"):
            out += [{"fields": {"DIBSTAT": v}} for v in dli.statuses(
                (desc.get("text") or "").split(" ")[0])]
        for name in desc.get("arg_fields", []):
            f = self.table.field(name) if name else None
            if not f:
                continue
            if f["type"] != "group":
                subs = [f]
            else:
                # of a buffer, the items the program compared with something
                subs = [s for s in self.table.elementary(f["id"])
                        if self.table.name_of(s) in self.literals]
            for s in subs:
                sn = self.table.name_of(s)
                values = [("value", v) for v in sorted(self.literals.get(sn, ()))]
                ok = {"status": "00"} if desc["op"] == "file" else {}
                for kind, v in values + typed_values(s):
                    if kind == "cond":
                        out.append({**ok, "fields": {**good, v: True}})
                    else:
                        out.append({**ok, "fields": {
                            **good, f"#{s['id']}" if desc["op"] != "call" else sn:
                            {"hex": v} if kind == "hex" else v}})
        if self.table.field(HANDLE) and desc["op"] == "call":
            out.append({"fields": {HANDLE: "1"}})   # the call abends
        return out


def report(g: Gen, path):
    t = g.table
    possible = 2 * len(t.decisions)
    named = [p["name"] for p in t.paragraphs if p["name"]]
    chosen = g.minimal()
    local = g.paragraph_only()
    never = g.impossible()
    solved = []
    if g.solving is None and g.unreachable is not None:
        solved = [f"                   {len(never)} can be reached by no input; "
                  f"{possible - len(g.covered) - len(never)} left open"]
    if g.solving is not None:
        left = possible - len(g.covered) - len(never)
        loops = [x for x, a in g.solving.answers.items()
                 if a == "loops" and x not in g.covered]
        # (what reach.py calls impossible may be what the solver calls
        # reachable only with a subscript outside its table: counted once)
        astray = g.impossible("outside") - never
        solved = [f"                   {len(never)} can be reached by no input; "
                  + (f"{len(astray)} only with a subscript outside its table; "
                     if astray else "")
                  + f"{left - len(astray)} left open" + (
                      f" ({len(loops)} of them: by none in {solve.LOOPS} "
                      f"rounds of a loop)" if loops else "")]
        if g.model_strays:
            solved = [f"                   what no input reaches is not said: "
                      f"the solver's model strayed from {g.model_strays} "
                      f"witnesses"]
        elif g.model_lacks():
            solved = [f"                   what no input reaches is not said: "
                      f"the solver's model has no path to "
                      f"{len(g.model_lacks())} outcomes that were reached"]
    lines = [
        f"program            {g.program}",
        f"paragraphs reached {len(g.paras_covered & set(named))} of {len(named)}",
        f"decision outcomes  {len(g.covered)} of {possible} in whole runs",
        *([f"                   of those asked for: "
           f"{sum(g.is_goal(d) for d, _ in g.covered)} of "
           f"{2 * len(g.goals)}, {sum(g.is_goal(d) for d, _ in never)} "
           f"reached by no input"] if g.goals is not None else []),
        f"                   {len(local)} more only inside a paragraph, with "
        f"values set at its start",
        *solved,
        f"witnesses          {len(g.witnesses)} found, {len(chosen)} needed "
        f"for the same coverage",
        f"seconds            {time.time() - g.t0:.0f}",
        "counts             " + json.dumps(g.stats),
        "replay a tape      cd " + g.cwd + " && COB_LIBRARY_PATH="
        + g.env.get("COB_LIBRARY_PATH", "") + " COBUL_TAPE=" + str(g.out)
        + "/w0000.tape.jsonl COBUL_TAPE_CALLS='!" + g.program + "' "
        + (f"COBUL_TAPE_OPS={g.ops} " if g.ops != "call" else "")
        + " ".join(g.argv),
        "", "paragraph: own outcomes in whole runs + only inside the "
        "paragraph / possible"]
    for p in named:
        own = g.own.get(p, [])
        cov = sum((d, o) in g.covered for d in own for o in (True, False))
        loc = sum((d, o) in local for d in own for o in (True, False))
        mark = " " if p in g.paras_covered else "!"
        lines.append(f" {mark} {p:34s} {cov:3d} + {loc:2d} / {2 * len(own):3d}")
    if getattr(g, "waits", None):
        # (--method follow, all: what the open outcomes wait for)
        lines += ["", *g.waits]
    lines += ["", "witnesses needed:"]
    for w in chosen:
        lines.append(f"  w{w.id:04d} {len(w.cov):4d} outcomes, "
                     f"{len(w.results)} call results  ({w.origin})")
    Path(path).write_text("\n".join(lines) + "\n", encoding="utf-8",
                          errors="backslashreplace")
    replay = {
        "command": g.argv, "cwd": g.cwd,
        "env": {"COB_LIBRARY_PATH": g.env.get("COB_LIBRARY_PATH", ""),
                "COBUL_TAPE": "<a tape of this directory>",
                "COBUL_TAPE_CALLS": "!" + g.program,
                **({"COBUL_TAPE_OPS": g.ops} if g.ops != "call" else {}),
                "COBUL_TRACE": "<optional: a file for the events>"}}
    summary = {
        "program": g.program, "table": str(Path(g.cwd) / f"{g.program}.cobul.json"),
        "replay": replay, "paragraphs": len(named),
        "paragraphs_reached": len(g.paras_covered & set(named)),
        "outcomes_possible": possible, "outcomes_covered": len(g.covered),
        **({"goal_outcomes_possible": 2 * len(g.goals),
            "goal_outcomes_covered": sum(g.is_goal(d) for d, _ in g.covered),
            "goal_outcomes_impossible": sum(g.is_goal(d) for d, _ in never)}
           if g.goals is not None else {}),
        "outcomes_paragraph_only": len(local),
        "outcomes_impossible": len(never)
        if g.solving or g.unreachable is not None else None,
        "outcomes_outside_table": len(g.impossible("outside") - never)
        if g.solving else None,
        "model_strays": g.model_strays,
        "model_lacks": sorted(g.model_lacks()),
        "witnesses": len(g.witnesses), "witnesses_needed": [w.id for w in chosen],
        "stats": g.stats, "history": g.history,
        "not_reached": [p for p in named if p not in g.paras_covered],
    }
    Path(str(path) + ".json").write_text(json.dumps(summary, indent=1))
    return lines


def goals_of(table, lines=None, skip=None):
    """The decisions that are asked for (their ids), or None: all.

    A program may come with code that is not its own: what a harness or
    a generator put around it or into it.  Its decisions are run and
    turned as any other, since the way to the program's own leads
    through them, but they are not what is counted or aimed at.  lines:
    "120-3400,3900" or @FILE with such a list: the lines of the program's
    source (not of its copybooks) whose decisions count.  skip: a regular
    expression; the decisions of paragraphs whose name it matches do
    not."""
    if not lines and not skip:
        return None
    ranges = None
    if lines:
        text = Path(lines[1:]).read_text() if lines.startswith("@") else lines
        ranges = []
        for part in re.split(r"[,\s]+", text.strip()):
            if part:
                a, _, b = part.partition("-")
                ranges.append((int(a), int(b or a)))
    rx = re.compile(skip, re.I) if skip else None
    out = set()
    for d in table.decisions:
        name = table.paragraphs[d["para"]]["name"] \
            if d.get("para") is not None else None
        if rx is not None and name and rx.search(name):
            continue
        if ranges is not None and not d.get("source") and not any(
                a <= d["line"] <= b for a, b in ranges):
            continue
        out.add(d["id"])
    return out


COBC_FLAGS = ["-std=ibm", "-Wno-dialect", "-frelax-syntax-checks"]

# A solver process holds the whole program as formulas.  For most programs
# that is a few hundred megabytes, for one with long loops over records it
# was 5.7 GB (CardDemo's CBTRN03C).  So by default there is one for every
# SOLVER_GB of the machine's memory, and at least one.
SOLVER_GB = 6


def memory_gb():
    """The machine's memory, or None when it cannot be told."""
    try:
        return (os.sysconf("SC_PHYS_PAGES") * os.sysconf("SC_PAGE_SIZE")
                / 2 ** 30)
    except (ValueError, OSError, AttributeError):
        return None


def default_solvers(threads) -> int:
    n = max(1, threads // 2)
    gb = memory_gb()
    if gb is not None:
        n = min(n, max(1, int(gb // SOLVER_GB)))
    return n


@functools.lru_cache(maxsize=None)
def nesting_flags(cobc) -> tuple:
    """What lets the C compiler take IFs nested deeper than 256, as two
    CardDemo programs have them.  Only clang has that limit, and the
    flag against it: gcc has neither, and refuses the flag."""
    try:
        info = subprocess.run([str(cobc), "--info"], capture_output=True,
                              text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    cc = " ".join(line for line in info.splitlines()
                  if line.strip().startswith(("COB_CC", "C version"))).lower()
    if "clang" in cc or "llvm" in cc:
        return ("-A", "-fbracket-depth=1024")
    return ()


def find_cobc(given=None) -> str:
    """The fork's compiler: as given, COBUL_COBC, or the one built in
    this tree (cobul/build.sh puts it in _inst/bin)."""
    here = Path(__file__).resolve().parent
    if given and not Path(given).exists():
        raise SystemExit(f"witgen: no cobc at {given}")
    for cand in (given, os.environ.get("COBUL_COBC"),
                 here.parent / "_inst" / "bin" / "cobc"):
        if cand and Path(cand).exists():
            return str(cand)
    raise SystemExit("witgen: no cobc of the fork found: run cobul/build.sh, "
                     "or give --cobc PATH")


def parameters(where, program):
    """The items a program is called with: [(name, size)]"""
    table = json.loads((Path(where) / f"{program}.cobul.json").read_text())
    using = json.loads(
        (Path(where) / f"{program}.cobul.code.json").read_text())["using"]
    return [(f["name"], f["size"] * f.get("occurs", {}).get("max", 1))
            for f in (table["fields"][i] for i in using)]


_ID_NEXT = re.compile(
    r"\s*(AUTHOR|INSTALLATION|DATE-WRITTEN|DATE-COMPILED|SECURITY|REMARKS"
    r"|ENVIRONMENT\s+DIVISION|DATA\s+DIVISION|PROCEDURE\s+DIVISION"
    r"|(IDENTIFICATION|ID)\s+DIVISION)\b", re.I)


def closed_program_id(text):
    """The source with a period after the name in PROGRAM-ID where there is
    none.  IBM's compiler takes `PROGRAM-ID. NAME` followed by the next
    paragraph or division; GnuCOBOL wants the period.  The period goes on
    the line the paragraph ends on, so no line moves."""
    lines = text.split("\n")

    def code(i):
        x = lines[i].rstrip("\r")
        return "" if len(x) < 8 or x[6] in "*/-dD" else x[7:72]

    i = 0
    while i < len(lines):
        if not re.match(r"\s*PROGRAM-ID\b", code(i), re.I):
            i += 1
            continue
        last, j = i, i + 1
        while j < len(lines) and not _ID_NEXT.match(code(j)):
            if code(j).strip():
                last = j
            j += 1
        body = re.sub(r"^\s*PROGRAM-ID\s*\.?", "", " ".join(
            code(k) for k in range(i, last + 1)), flags=re.I).strip()
        if j < len(lines) and body and not body.endswith("."):
            x = lines[last].rstrip("\r")
            end = len(x[:72].rstrip())
            if end < 72:
                lines[last] = x[:end] + "." + x[end + 1:] \
                    + ("\r" if lines[last].endswith("\r") else "")
        i = j
    return "\n".join(lines)


def build(source, includes, where, *, cobc=None, flags=(), program=None,
          proxy=False):
    """Compile a program for witgen.  Returns (command, program, is_cics).

    EXEC CICS, EXEC SQL and EXEC DLI are turned into CALLs (cics/cicspp.py),
    in the copybooks too.  A program with EXEC CICS is compiled as a module and run
    by the driver cics/CICSRUN; one with PROCEDURE DIVISION USING as a module
    and run by a driver made for it, WITRUN, which has the parameters in its
    storage; any other is compiled as the main program.
    Everything goes to the directory `where`.  proxy: the program is
    compiled once more, as its proxy (proxy.py), in `where`/proxy, with
    the same driver beside it."""
    import re
    here = Path(__file__).resolve().parent
    source = Path(source).resolve()
    where = Path(where).resolve()
    where.mkdir(parents=True, exist_ok=True)
    text = closed_program_id(source.read_text(encoding="latin-1"))
    code = "\n".join(line[7:72] for line in text.splitlines()
                     if len(line) > 7 and line[6] not in "*/")
    if not program:
        m = re.search(r"PROGRAM-ID\.?\s+([A-Za-z0-9-]+)", code, re.I)
        program = m.group(1).upper() if m else source.stem.upper()
    cics = re.search(r"\bEXEC\s+CICS\b", code, re.I) is not None
    cobc = find_cobc(cobc)
    sys.path.insert(0, str(here / "cics"))
    from cicspp import copybooks, preprocess
    dirs = [here / "cics" / "copy", source.parent, *includes,
            here / "cics" / "mq"]       # last: IBM's own come first
    made = where / "copy"
    shutil.rmtree(made, ignore_errors=True)
    try:
        used = copybooks(text, dirs, made)
        dli = any("CALL 'DLI'" in f.read_text(encoding="latin-1")
                  for f in made.glob("*.cpy"))
        if cics or dli or re.search(r"\bEXEC\s+(SQL|DLI)\b", code, re.I):
            text, _ = preprocess(text, sqlca="SQLCA" in used or None, dli=dli)
    except ValueError as e:
        raise SystemExit(f"witgen: {program}: {e}")
    inc = []
    for d in [made, *dirs]:
        inc += ["-I", str(Path(d).resolve())]

    def compile_(args, what, where=where):
        p = subprocess.run([cobc, *COBC_FLAGS, *nesting_flags(cobc), *flags,
                            *inc, *args],
                           cwd=where, capture_output=True, text=True,
                           errors="replace")
        (where / f"{what}.cobc.log").write_text(p.stdout + p.stderr)
        if p.returncode:
            errors = [x for x in p.stderr.splitlines() if "error" in x.lower()]
            raise SystemExit(
                f"witgen: {what} does not compile (the whole output is in "
                f"{where / (what + '.cobc.log')}):\n  "
                + "\n  ".join(errors[:12] or p.stderr.splitlines()[-12:]))

    src = where / f"{program}.cbl"
    src.write_text(text, encoding="latin-1")
    # (-o without the directory: cobc leaves the suffix of a module away
    # when there is a dot anywhere in the path it is given)
    traced = ["-fcobul", "-fcobul-decisions", "-fcobul-code", "-fcobul-probes"]
    module = cics or re.search(r"\bPROCEDURE\s+DIVISION\s+USING\b", code, re.I)

    def and_proxy(driver=None):
        if not proxy:
            return
        px = where / "proxy"
        shutil.rmtree(px, ignore_errors=True)
        px.mkdir()
        compile_(["-m" if module else "-x", *traced, "-fcobul-proxy", "-o",
                  program, str(src)], program, px)
        for x in where.glob(f"{driver}*") if driver else ():
            shutil.copy2(x, px / x.name)
    if cics:
        compile_(["-m", *traced, "-o", program, str(src)], program)
        compile_(["-x", "-fcobul", "-o", "CICSRUN",
                  str(here / "cics" / "CICSRUN.cbl")], "CICSRUN")
        and_proxy("CICSRUN")
        return [str(where / "CICSRUN"), program], program, True
    if not module:
        compile_(["-x", *traced, "-o", program, str(src)], program)
        and_proxy()
        return [str(where / program)], program, False
    compile_(["-m", *traced, "-o", program, str(src)], program)
    given = parameters(where, program)
    driver = ["IDENTIFICATION DIVISION.", "PROGRAM-ID. WITRUN.",
              "DATA DIVISION.", "WORKING-STORAGE SECTION."]
    for name, size in given:
        driver += [f"01  {name}", f"    PIC X({size}) VALUE LOW-VALUES."]
    driver += ["PROCEDURE DIVISION.", f"    CALL '{program}' USING"]
    driver += [f"        {name}" for name, _ in given]
    driver += ["    END-CALL", "    GOBACK."]
    drv = where / "WITRUN.cbl"
    drv.write_text("".join(f"       {x}\n" for x in driver))
    compile_(["-x", "-fcobul", "-o", "WITRUN", str(drv)], "WITRUN")
    and_proxy("WITRUN")
    return [str(where / "WITRUN")], program, False


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        description="End-to-end witnesses of a COBOL program, found from "
                    "nothing by fuzzing it paragraph by paragraph.  "
                    "See cobul/WITGEN.md.",
        usage="witgen.py --source PROG.cbl [-I COPYBOOKS]... --out DIR "
              "[options]\n       witgen.py --program NAME --out DIR "
              "[options] -- COMMAND [ARGS]")
    ap.add_argument("--source", help="the COBOL program: it is compiled "
                    "into DIR/build (with EXEC CICS: preprocessed, and run "
                    "by the CICS driver)")
    ap.add_argument("-I", "--include", action="append", default=[],
                    metavar="DIR", help="a directory of copybooks (may be "
                    "repeated; the source's own directory is always "
                    "searched)")
    ap.add_argument("--cobc", help="the fork's compiler (default: "
                    "$COBUL_COBC, or _inst/bin/cobc of this tree)")
    ap.add_argument("--cobc-flag", action="append", default=[],
                    metavar="FLAG", help="one more flag for cobc")
    ap.add_argument("--program",
                    help="PROGRAM-ID of the program the witnesses are for "
                    "(default with --source: the one in the source)")
    ap.add_argument("--out", required=True,
                    help="directory for the witnesses (the tapes) and the "
                    "report")
    ap.add_argument("--logs", metavar="DIR",
                    help="directory for the logs: witgen.log (what is "
                    "printed here) and, for each witness, the events of its "
                    "run (wNNNN.trace.jsonl) and what the program displayed "
                    "(wNNNN.stdout) (default: OUT/logs)")
    ap.add_argument("--dir", help="where the program and its .cobul.json "
                    "are (default: the directory of COMMAND)")
    ap.add_argument("--entry", action="append", default=[],
                    help="a field of the main program that is an input of "
                    "the run (may be repeated)")
    ap.add_argument("--buffer", help="a field of the main program that it "
                    "passes to PROGRAM as an input buffer")
    ap.add_argument("--bufsize", type=int, default=2000,
                    help="bytes of the buffer that are used (default 2000)")
    ap.add_argument("--buflen", help="the entry field that holds the "
                    "length of the buffer")
    ap.add_argument("--cics", action="store_true",
                    help="COMMAND is cics/CICSRUN: --entry EIBCALEN --entry "
                    "EIBAID --buffer CICS-COMMAREA --buflen EIBCALEN "
                    "(--source sets it by itself)")
    ap.add_argument("--seconds", type=float, default=600,
                    help="when to stop searching (default 600); the search "
                    "ends earlier when it has nothing left to try")
    ap.add_argument("--budget", type=int, default=400,
                    help="trials per fuzzed arrival (default 400)")
    ap.add_argument("--jobs", type=int, default=6,
                    help="how many witnesses an arrival of a paragraph is "
                    "fuzzed from (default 6)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--threads", type=int, default=0,
                    help="runs of the program made at the same time "
                    "(default: the processors less two, at most 8)")
    ap.add_argument("--solvers", type=int, default=-1,
                    help="processes that work out inputs from the code "
                    "beside the search (solve.py; needs the Python module "
                    "z3-solver); 0: none (default: half of --threads, "
                    "and no more than one for every 6 GB of memory)")
    ap.add_argument("--max-events", type=int, default=None, metavar="N",
                    help="a run that reports more events than this is given "
                    f"up (default {EVENTS}, or twice what the first run "
                    f"takes); a program that goes through long chains of "
                    f"tests for every record may need more")
    ap.add_argument("--run-seconds", type=float, default=5.0, metavar="S",
                    help="a run that takes longer than this is given up "
                    "(default 5)")
    ap.add_argument("--unreachable", action="store_true",
                    help="with --method paragraph: also ask reach.py which "
                    "outcomes no input takes (--method direct always does)")
    ap.add_argument("--explain", metavar="DECISION,T|F",
                    help="no search: for the first witness of --explain-from "
                    "that comes to the decision, say where its run has what "
                    "the decision tests from, and what each change the "
                    "direct search would make for that outcome does")
    ap.add_argument("--explain-from", metavar="WITNESSES.jsonl",
                    help="the witnesses for --explain (an earlier run's "
                    "witnesses.jsonl); --explain-id picks one")
    ap.add_argument("--explain-id", type=int, metavar="N",
                    help="with --explain: witness N")
    ap.add_argument("--scan", metavar="DECISIONS",
                    help="no search: for these decisions (numbers, or "
                    "blocked[:N] for those most open outcomes wait for), "
                    "which bytes of what a witness's run was given does "
                    "what they compare depend on.  Measured by changing "
                    "each byte in a copy of the run (scan.py).  Needs "
                    "--scan-from")
    ap.add_argument("--scan-from", metavar="WITNESSES.jsonl",
                    help="the witnesses for --scan (an earlier run's "
                    "witnesses.jsonl; its blocked.jsonl is beside it)")
    ap.add_argument("--follow", type=int, metavar="N",
                    help="no search, an experiment: go through the runs "
                    "of the N witnesses of --follow-from that take most "
                    "of what is asked for, over the statement list, with "
                    "their inputs known and unknown at once; ask Z3 to "
                    "turn each decision with those before it kept, and "
                    "run the answers (follow.py).  Needs z3")
    ap.add_argument("--answers", type=int, metavar="N",
                    help="no search, a measurement: follow the N "
                    "witnesses (of --from, or the run with nothing set) "
                    "that decide most after the end of their input, once "
                    "with tape bytes as inputs and once with what each "
                    "PERFORM of code that is not counted "
                    "(--skip-paragraphs, --goal-lines) answers as inputs, "
                    "and say how many open outcomes can be asked each way "
                    "(answers.py).  Needs z3")
    ap.add_argument("--follow-from", "--from", dest="follow_from",
                    metavar="WITNESSES.jsonl",
                    help="the witnesses of an earlier search (its "
                    "witnesses.jsonl): a search starts from them and keeps "
                    "them, whatever its method, so that one method goes "
                    "on where another stopped; --follow takes its runs "
                    "from them")
    ap.add_argument("--goal-lines", metavar="LINES",
                    help="the lines of the source whose decisions count "
                    "and are aimed at: 120-3400,3900-4100 or @FILE with "
                    "such a list.  For a program with code around it that "
                    "is not its own (a harness, generated code): all of "
                    "it is run, the rest is not counted")
    ap.add_argument("--skip-paragraphs", metavar="REGEX",
                    help="the decisions of paragraphs whose name matches "
                    "do not count and are not aimed at")
    ap.add_argument("--original", metavar="FILE",
                    help="the source as it was before a tool put code "
                    "around it and into it (a harness, marks): only the "
                    "decisions that it has too count and are aimed at "
                    "(own.py)")
    ap.add_argument("--no-context", action="store_true",
                    help="with --method units: without the map of the "
                    "program's context (context.py) and the search that goes "
                    "by it, to compare the two")
    ap.add_argument("--method", choices=("paragraph", "direct", "both",
                                         "follow", "all", "requests",
                                         "units"),
                    default="paragraph",
                    help="how to search: paragraph (fuzz a paragraph, then "
                    "find the inputs that give it those values), direct "
                    "(change the inputs of whole runs where a decision "
                    "turned them away; direct.py), or both (direct first, "
                    "then paragraph for what is left, from the witnesses "
                    "direct found), or follow (a run that ended is gone "
                    "through again with its inputs as unknowns, and for "
                    "each decision on it the inputs that turn it there "
                    "are worked out and run; follow.py.  Starts from the "
                    "witnesses of --from when given.  Needs z3), or all "
                    "(direct and follow in turns, each from all the "
                    "witnesses there are), or requests (an experiment, "
                    "for a program with code that is not counted: its "
                    "own decisions are asked in terms of what each "
                    "PERFORM of such code answers, and each answer is "
                    "made a tape there; then follow.  answers.py)")
    ap.add_argument("--ends", action="append", default=[], metavar="NAME",
                    help="a program whose CALL does not return, like an "
                    "abend routine (may be repeated; CEE3ABD and ILBOABN0 "
                    "are known)")
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    more_stack()
    command = [x for x in a.command if x != "--"]
    out = Path(a.out).resolve()
    logs = Path(a.logs).resolve() if a.logs else out / "logs"
    logs.mkdir(parents=True, exist_ok=True)
    (logs / "witgen.log").write_text("")
    if a.source:
        if command:
            ap.error("give --source or a COMMAND, not both")
        command, a.program, cics = build(
            a.source, a.include, out / "build", cobc=a.cobc,
            flags=a.cobc_flag, program=a.program)
        a.cics = a.cics or cics
        if Path(command[0]).name == "WITRUN" and not a.entry \
                and not a.buffer:
            # the longest one is the buffer, the others are entry values
            given = parameters(out / "build", a.program)
            a.buffer, a.bufsize = max(given, key=lambda x: x[1])
            a.entry = [n for n, _ in given if n != a.buffer]
    elif not command or not a.program:
        ap.error("give --source PROG.cbl, or --program NAME and a COMMAND")
    if a.cics:
        a.entry = a.entry or ["EIBCALEN", "EIBAID"]
        a.buffer = a.buffer or "CICS-COMMAREA"
        a.buflen = a.buflen or "EIBCALEN"
    if a.threads <= 0:
        a.threads = max(1, min(8, (os.cpu_count() or 2) - 2))
    if a.solvers < 0:
        a.solvers = default_solvers(a.threads)
    where = str(Path(a.dir or Path(command[0]).parent).resolve())
    env = {k: v for k, v in os.environ.items() if not k.startswith("COBUL_")}
    env["COB_LIBRARY_PATH"] = where + (
        os.pathsep + env["COB_LIBRARY_PATH"]
        if env.get("COB_LIBRARY_PATH") else "")
    g = Gen(command, where, env, a.program, out, buffer=a.buffer,
            bufsize=a.bufsize, buflen=a.buflen, entry_scalars=a.entry,
            budget=a.budget, seed=a.seed, jobs_per_para=a.jobs,
            threads=a.threads, solvers=a.solvers,
            max_events=a.max_events, timeout=a.run_seconds,
            ends=(*solve.ENDS, *(x.upper() for x in a.ends)), logdir=logs)

    def stop(signum, frame):
        if g.stopped:
            return              # (it is ending)
        # (what is raised while garbage is collected, or an object is
        # taken apart, is let go of by Python: once more, until the
        # search has heard of it)
        again = threading.Timer(3.0, os.kill, (os.getpid(), signum))
        again.daemon = True
        again.start()
        raise KeyboardInterrupt

    # ended from outside (an interrupt, a time limit of whoever runs
    # this): stop searching, write what was found, leave nothing running
    signals = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
    before = {}
    if threading.current_thread() is threading.main_thread():
        before = {sig: signal.signal(sig, stop) for sig in signals}
    interrupted = False
    g.open()
    g.goals = goals_of(g.table, a.goal_lines, a.skip_paragraphs)
    if a.original:
        import own
        mine, lost = own.own(g.table, a.original, a.include)
        g.goals = mine if g.goals is None else g.goals & mine
        if not g.goals:
            raise SystemExit(f"witgen: no decision of {g.program} is on a "
                             f"line that {a.original} has too")
        if lost:
            g.log(f"{len(lost)} tests of {a.original} are not in the program "
                  "that was compiled: nothing can reach them")
            for para, line in lost:
                g.log(f"   not there: in {para or 'its beginning'}: {line}")
    if g.goals is not None:
        g.log(f"{len(g.goals)} of {len(g.table.decisions)} decisions are "
              f"asked for; the others are run and not counted")
    if a.follow:
        import follow
        rc = follow.run(g, a.follow, a.follow_from, max(a.seconds, 60), g.log)
        g.close()
        return rc
    if a.answers:
        import answers
        import follow
        g.find_unreachable(a.seconds)
        rc = answers.measure(follow.Search(g), max(a.seconds, 60),
                             a.follow_from, a.answers)
        g.close()
        return rc
    if a.scan:
        import scan
        rc = scan.run(g, a.scan, a.scan_from, max(a.seconds, 60), g.log)
        g.close()
        return rc
    if a.explain:
        from direct import Direct
        d, _, o = a.explain.partition(",")
        target = (int(d), o.strip().upper().startswith("T"))
        rows = [json.loads(x) for x in open(a.explain_from)]
        if a.explain_id is not None:
            rows = [x for x in rows if x.get("id") == a.explain_id]
        else:
            rows = [x for x in rows
                    if [target[0], not target[1]] in x.get("outcomes", [])] \
                or rows
        if not rows:
            print("no such witness")
            return 1
        w = Witness(rows[0].get("entry"), rows[0].get("results"),
                    rows[0].get("origin", ""))
        print(f"witness {rows[0].get('id')}: {rows[0].get('origin', '')[:120]}")
        dr = Direct(g)
        g.deadline = time.time() + max(a.seconds, 60)
        dr.diagnose(w, target)
        g.close()
        return 0
    try:
        try:
            if a.method == "units":
                import context
                import kept
                if not a.no_context:
                    # (told by the runs that are made now, not by others)
                    g.watch = context.asked(g)
                g.runs = kept.Runs(g, a.follow_from)
            if a.follow_from and a.method not in ("follow", "requests"):
                g.given(a.follow_from)
            if a.method in ("direct", "both"):
                from direct import Direct
                g.find_unreachable(a.seconds)
                both = a.method == "both"
                # (it stops by itself when a round of its pursuits takes
                # nothing; with `both` it leaves the other search some time)
                Direct(g).run(a.seconds * (0.8 if both else 1.0))
                left = 2 * len(g.table.decisions) - len(g.covered) \
                    - len(g.impossible())
                if both and left > 0 and time.time() - g.t0 < a.seconds:
                    g.log(f"direct: {left} outcomes left open; the paragraph "
                          f"search goes on from its {len(g.witnesses)} "
                          f"witnesses")
                    g.run(a.seconds)
            elif a.method == "follow":
                import follow
                g.find_unreachable(a.seconds)
                follow.Search(g).run(a.seconds, a.follow_from)
            elif a.method == "requests":
                import answers
                import follow
                g.find_unreachable(a.seconds)
                answers.requests(follow.Search(g), a.seconds, a.follow_from)
            elif a.method == "units":
                import units
                g.find_unreachable(a.seconds, a.follow_from)
                units.run(g, a.seconds, a.follow_from, not a.no_context)
            elif a.method == "all":
                import follow
                from direct import Direct
                g.find_unreachable(a.seconds)
                d, s = Direct(g), follow.Search(g)
                if d.begin(a.seconds) and s.begin(a.seconds, None, d):
                    # in turns, each from all the witnesses there are:
                    # what one of them cannot do is what the other is for
                    end, idle = g.t0 + a.seconds, 0
                    turn = max(a.seconds / 8, 20.0)
                    while time.time() < end and idle < 2:
                        had = len(g.covered)
                        g.deadline = min(end, time.time() + turn)
                        d.turns()
                        g.deadline = min(end, time.time() + turn)
                        s.turns(g.deadline)
                        idle = 0 if len(g.covered) > had else idle + 1
                    g.deadline = end
                    d.end()
                    s.end()
            else:
                g.run(a.seconds)
                if a.unreachable:
                    g.find_unreachable(a.seconds)
        except KeyboardInterrupt:
            interrupted = g.stopped = True
            g.log("interrupted: writing what was found so far")
        except BrokenProcessPool:
            # nothing more can be asked of the pool, so no report either
            gb = memory_gb()
            g.note("witgen: a worker process was ended by the system, most "
                   "likely for lack of memory"
                   + (f" (this machine has {gb:.0f} GB)" if gb else "") + ".")
            g.note(f"        It ran with --solvers {a.solvers} --threads "
                   f"{a.threads}: run it again with fewer of each "
                   "(--solvers 1 --threads 2), or with --solvers 0 for the "
                   "search alone.")
            g.note(f"        The witnesses found until then are in {out}.")
            return 3
        for sig in before:
            signal.signal(sig, signal.SIG_IGN)
        g.check_model()
        for line in report(g, out / "report.txt"):
            g.note(line)
        g.save()
        g.note(f"witnesses in       {out}")
        g.note(f"logs in            {logs}")
    finally:
        g.close()
        for sig, handler in before.items():
            signal.signal(sig, handler)
    return 130 if interrupted else 0


def profiled(n) -> int:
    """COBUL_PROFILE=N: where the time of this process went, the N
    functions with most of it (their own, and with what they call)"""
    import cProfile
    import io
    import pstats
    pr = cProfile.Profile()
    pr.enable()
    try:
        return main()
    finally:
        pr.disable()
        for order in ("tottime", "cumulative"):
            out = io.StringIO()
            pstats.Stats(pr, stream=out).strip_dirs().sort_stats(
                order).print_stats(n)
            lines = out.getvalue().splitlines()
            at = next((i for i, x in enumerate(lines) if "ncalls" in x), 0)
            print(f"profile, by {order}:")
            print("\n".join(x[:120] for x in lines[at:] if x.strip()))


if __name__ == "__main__":
    collect_seldom()
    if os.environ.get("COBUL_PROFILE", "").isdecimal():
        sys.exit(profiled(int(os.environ["COBUL_PROFILE"])))
    sys.exit(main())
