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

* a decision outcome at a given arrival of its paragraph (the third time
  1225-EDIT-ALPHA-REQD runs is not the first);
* for a decision that has not yet gone both ways, a value it compared
  that it had not compared before.  A count of errors that goes from 3
  to 2 is a step towards the branch for 0, and the run is kept to build
  on although it reaches nothing new by itself.

The result is reported as plain decision outcomes, and at the end the
smallest set of witnesses that keeps them is chosen.
"""
from __future__ import annotations

import json
import os
import random
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cobulctl import CobulError, Controller        # noqa: E402
from parafuzz import Explorer, Table, typed_values  # noqa: E402

COLLECT = ["decision", "boundary", "prog_enter", "prog_exit", "external"]
FIRST_BOUNDARY = "@first-boundary"
HANDLE = "COBUL-HANDLE"      # cicspp: set by a result to take a HANDLE label
ARRIVALS = 8                 # arrivals of a paragraph told apart
VALUES = 24                  # compared values kept per operand of a decision


class Witness:
    def __init__(self, entry=None, results=None, origin=""):
        self.entry = dict(entry or {})
        self.results = [dict(r) for r in (results or [])]
        self.origin = origin
        self.id = None
        self.cov = set()
        self.ctx = set()
        self.paras = []
        self.parents = []
        self.combined = False

    def clone(self, origin=""):
        w = Witness(self.entry, self.results, origin)
        w.parents = [self.id]
        return w

    def key(self):
        return json.dumps([self.entry, self.results], sort_keys=True)


class Run:
    def __init__(self):
        self.events = []
        self.externals = []
        self.end = None
        self.at = None
        self.error = None


class Gen:
    def __init__(self, argv, cwd, env, program, outdir, *,
                 buffer=None, bufsize=2000, buflen=None, entry_scalars=(),
                 budget=300, seed=1, timeout=5.0, max_events=50000,
                 jobs_per_para=4):
        self.argv = [str(a) for a in argv]
        self.cwd, self.env, self.program = cwd, env, program
        self.out = Path(outdir)
        self.out.mkdir(parents=True, exist_ok=True)
        self.buffer, self.bufsize = buffer, bufsize
        self.buflen = buflen
        self.entry_scalars = list(entry_scalars)
        self.budget, self.timeout, self.max_events = budget, timeout, max_events
        self.jobs_per_para = jobs_per_para
        self.rng = random.Random(seed)
        self.witnesses = []
        self.covered = set()
        self.ctx_covered = set()
        self.paras_covered = set()
        self.seen_keys = set()
        self.queue = []
        self.done_jobs = set()
        self.para_jobs = {}
        self.deltas = []
        self.delta_keys = set()
        self.values = {}
        self.src_memo = {}
        self.bufmap = {}
        self.enc_cache = {}
        self.stats = dict(plays=0, trials=0, jobs=0, recipes=0, lifted=0,
                          lift_failed=0, real_runs=0, real_mismatch=0,
                          taint_plays=0, combine_plays=0,
                          by_lift=0, by_combine=0, steps=0)
        self.history = []
        self.t0 = time.time()

    # ---------------------------------------------------------- set-up

    def open(self):
        self.ctl = Controller()
        self.root = self.ctl.start(self.argv, cwd=self.cwd, env=self.env,
                                   stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL)
        self.driver = Table(self.root.hello["fields"])
        self.table = Table(Path(self.cwd) / f"{self.program}.cobul.json")
        self.m0 = self.root.mark()
        self.own = {}
        for d in self.table.decisions:
            if d.get("para") is not None:
                self.own.setdefault(self.table.paragraphs[d["para"]]["name"],
                                    []).append(d["id"])
        self.scratch = None
        if self.buffer:
            self.discover_buffer()
        if self.scratch is None:
            # a copy stopped inside the program, to ask what bytes a
            # value makes in a field
            self.scratch, _ = self.play(Witness(), until=(FIRST_BOUNDARY, 0))

    def close(self):
        try:
            self.root.kill()
        except Exception:
            pass
        self.ctl.close()

    def log(self, *a):
        print(f"[{time.time() - self.t0:7.1f}s]", *a, flush=True)

    # ------------------------------------------------------------ plays

    def is_outbound(self, e):
        """A CALL the program under test makes: its result comes from
        the witness, whatever is called."""
        return e.get("op") == "call" and e.get("prog") == self.program

    @staticmethod
    def cmd_text(e):
        """What tells one outbound call from another: where it is made
        and its leading literal arguments (the command text)."""
        words = []
        for a, f in zip(e.get("args", []), e.get("arg_fields", [])):
            if f is not None or not isinstance(a, str):
                break
            words.append(a)
            if a.rstrip().endswith("."):
                break
        return f"{e['at']['line']}:{e.get('name')} {' '.join(words)}"

    def arrives(self, e, para):
        if e.get("prog") != self.program:
            return False
        if para == FIRST_BOUNDARY:
            return e["ev"] == "boundary"
        return (e["ev"] == "prog_enter" and e["to"]["para"] == para) or \
            (e["ev"] == "boundary" and e["kind"] != "return"
             and e["to"]["para"] == para)

    def shut(self, c):
        try:
            if not c.ended:
                c.drop()
        except (CobulError, OSError, socket.timeout):
            pass
        c.close()

    def play(self, wit, until=None):
        """Run a witness in a copy.  With until=(paragraph, n) the copy
        is returned stopped at that arrival; otherwise it runs to the
        end and None is returned with what happened."""
        self.stats["plays"] += 1
        run = Run()
        c = self.root.rerun(self.m0, max_events=self.max_events)
        c.conn.settimeout(self.timeout)
        try:
            events, kw = ["external_pending"], {}
            if until:
                events += ["boundary", "prog_enter"]
                if until[0] != FIRST_BOUNDARY:
                    kw["paras"] = [until[0]]
            c.cmd("stops", events=events, collect=COLLECT, **kw)
            for name, value in wit.entry.items():
                c.set(name, value)
            seen = 0
            jumped = False
            stop = c.cont()
            while stop is not None:
                run.events += stop.get("collected", [])
                e = stop["event"]
                if e["ev"] == "external_pending":
                    if not self.is_outbound(e):
                        stop = c.cont()
                        continue
                    k = len(run.externals)
                    text = self.cmd_text(e)
                    r = wit.results[k] if k < len(wit.results) else None
                    if r is None or r.get("_cmd") not in (None, text):
                        result = {}
                    else:
                        result = {a: v for a, v in r.items() if a[0] != "_"}
                    if jumped and HANDLE not in result.get("fields", {}):
                        # a HANDLE label is taken once
                        result = {**result, "fields": {
                            **result.get("fields", {}), HANDLE: "0"}}
                    jumped = str(result.get("fields", {}).get(HANDLE, "0")) != "0"
                    try:
                        stop = c.supply(**result)
                    except CobulError:
                        if c.ended:
                            raise
                        result = {}
                        stop = c.supply()
                    run.externals.append(
                        {"_cmd": text, "_name": e.get("name"),
                         "arg_fields": e.get("arg_fields", []),
                         "result": result})
                    continue
                run.events.append(e)
                if e["ev"] == "prog_exit" and e["prog"] == self.driver.program:
                    run.end = e
                    break
                if until and self.arrives(e, until[0]):
                    if seen == until[1]:
                        run.at = e
                        return c, run
                    seen += 1
                stop = c.cont()
        except (socket.timeout, TimeoutError):
            run.error = "timeout"
            try:
                os.kill(c.hello["pid"], signal.SIGKILL)
            except OSError:
                pass
        except (CobulError, OSError) as exc:
            run.error = str(exc)
        self.shut(c)
        return None, run

    def coverage(self, events):
        return {(e["id"], e["outcome"]) for e in events
                if e["ev"] == "decision" and e["prog"] == self.program}

    def contexts(self, events):
        """Decision outcomes with the arrival of their paragraph they
        were taken in: (decision, outcome, arrival)."""
        count, out = {}, set()
        for e in events:
            if e.get("prog") != self.program:
                continue
            if e["ev"] == "prog_enter" or (e["ev"] == "boundary"
                                           and e["kind"] != "return"):
                p = e["to"]["para"]
                count[p] = count.get(p, 0) + 1
            elif e["ev"] == "decision":
                n = count.get(e["at"]["para"], 1) - 1
                out.add((e["id"], e["outcome"], min(max(n, 0), ARRIVALS - 1)))
        return out

    def new_values(self, events):
        """Values that decisions still open compared for the first
        time: (decision, part, side, value)."""
        out = set()
        for e in events:
            if e["ev"] != "decision" or e.get("prog") != self.program:
                continue
            d = e["id"]
            if (d, True) in self.covered and (d, False) in self.covered:
                continue
            for p in e.get("parts", []):
                for side in ("left", "right"):
                    v = p.get(side)
                    if not p.get(side + "_field") or not isinstance(v, str):
                        continue
                    seen = self.values.get((d, p["n"], side), ())
                    if v not in seen and len(seen) < VALUES:
                        out.add((d, p["n"], side, v))
        return out

    def is_new(self, events):
        return bool(self.contexts(events) - self.ctx_covered) \
            or bool(self.new_values(events))

    def paragraphs(self, events):
        return [e["to"]["para"] for e in events
                if e.get("prog") == self.program
                and (e["ev"] == "prog_enter"
                     or (e["ev"] == "boundary" and e["kind"] != "return"))]

    # ------------------------------------------------- the entry buffer

    def pattern(self, which):
        if which == 0:
            return "".join(chr(0x21 + i % 90) for i in range(self.bufsize))
        return "".join(chr(0x21 + (i // 90) % 90) for i in range(self.bufsize))

    def discover_buffer(self):
        """Which fields of the program are copies of which bytes of the
        entry buffer: run with two patterns in it and look where they
        turn up at the program's first boundary."""
        got = []
        for which in (0, 1):
            w = Witness({self.buffer: self.pattern(which)})
            if self.buflen:
                w.entry[self.buflen] = str(self.bufsize)
            c, run = self.play(w, until=(FIRST_BOUNDARY, 0))
            if c is None:
                self.log("buffer discovery: no boundary reached", run.error)
                return
            fields = {f["id"]: f for f in c.get(all=True, raw=True,
                                                prog=self.program)
                      if "hex" in f}
            got.append(fields)
            if which == 0:
                self.shut(c)
            else:
                self.scratch = c
        for fid, f0 in got[0].items():
            f = self.table.fields[fid]
            if f["type"] == "group" or f["name"] == "FILLER" \
                    or self.table.dims(f) or fid not in got[1]:
                continue
            b0 = bytes.fromhex(f0["hex"])
            b1 = bytes.fromhex(got[1][fid]["hex"])
            if not b0 or not (0x21 <= b0[0] < 0x21 + 90
                              and 0x21 <= b1[0] < 0x21 + 90):
                continue
            off = (b0[0] - 0x21) + 90 * (b1[0] - 0x21)
            if off + len(b0) > self.bufsize:
                continue
            if all(b0[j] == 0x21 + (off + j) % 90
                   and b1[j] == 0x21 + ((off + j) // 90) % 90
                   for j in range(len(b0))):
                self.bufmap[fid] = (off, len(b0))
        self.log(f"entry buffer: {len(self.bufmap)} fields of {self.program} "
                 f"are copies of {self.buffer}")

    def encode(self, fid, kind, payload) -> bytes:
        """The bytes a field holds after it is given a value."""
        key = (fid, kind, payload)
        if key not in self.enc_cache:
            ref = f"#{fid}"
            if self.scratch is None and kind != "hex":
                return None
            try:
                if kind == "hex":
                    self.enc_cache[key] = bytes.fromhex(payload)
                    return self.enc_cache[key]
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
            lines.append({"name": r.get("_name"),
                          **{k: v for k, v in r.items() if k[0] != "_"}})
        return "".join(json.dumps(x) + "\n" for x in lines)

    def real_run(self, wit, name):
        """The witness as a real run: its tape, no controller."""
        self.stats["real_runs"] += 1
        tape = self.out / f"{name}.tape.jsonl"
        trace = self.out / f"{name}.trace.jsonl"
        tape.write_text(self.tape_lines(wit))
        env = dict(self.env)
        env.update({"COBUL_TAPE": str(tape),
                    "COBUL_TAPE_CALLS": "!" + self.program,
                    "COBUL_TRACE": str(trace)})
        p = subprocess.run(self.argv, cwd=self.cwd, env=env,
                           capture_output=True, timeout=60)
        events = [json.loads(line) for line in trace.read_text().splitlines()]
        trace.unlink()
        return p.returncode, events

    def consider(self, wit, run, why, how="lift"):
        """A candidate that ran to its end in a copy.  It becomes a
        witness when the real run of its tape shows something new."""
        if run.end is None:
            return None
        cov = self.coverage(run.events)
        if not self.is_new(run.events):
            return None
        wit.results = [{**x["result"], "_cmd": x["_cmd"], "_name": x["_name"]}
                       for x in run.externals]
        if wit.key() in self.seen_keys:
            return None
        self.seen_keys.add(wit.key())
        name = f"w{len(self.witnesses):04d}"
        rc, events = self.real_run(wit, name)
        real = self.coverage(events)
        if real != cov or rc == 96:
            self.stats["real_mismatch"] += 1
            self.log(f"   real run of {name} differs from its copy: "
                     f"status {rc}, {len(real)} against {len(cov)} outcomes")
        ctx = self.contexts(events)
        values = self.new_values(events)
        if not (ctx - self.ctx_covered) and not values:
            (self.out / f"{name}.tape.jsonl").unlink()
            return None
        if not (ctx - self.ctx_covered):
            self.stats["steps"] += 1
        for d, n, side, v in values:
            self.values.setdefault((d, n, side), set()).add(v)
        new = real - self.covered
        wit.id = len(self.witnesses)
        wit.cov, wit.ctx = real, ctx
        wit.paras = self.paragraphs(events)
        wit.origin = why
        self.witnesses.append(wit)
        self.covered |= real
        self.ctx_covered |= ctx
        new_paras = set(wit.paras) - self.paras_covered
        self.paras_covered |= set(wit.paras)
        self.stats["by_" + how] += len(new)
        if new:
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
        count = {}
        for p in wit.paras:
            n = count.get(p, 0)
            count[p] = n + 1
            if n < ARRIVALS and self.own.get(p) \
                    and (wit.id, p, n) not in self.done_jobs:
                self.done_jobs.add((wit.id, p, n))
                self.queue.append((wit, p, n))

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
            if lifting and self.buflen \
                    and w.entry.get(self.buflen, "0") in ("", "0"):
                w.entry[self.buflen] = str(self.bufsize)
        else:
            k, fid = src[1], src[2]
            while len(w.results) <= k:
                x = externals[len(w.results)] if len(w.results) < len(externals) \
                    else {}
                w.results.append({"_cmd": x["_cmd"]} if x else {})
            r = dict(w.results[k])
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
            w.results[k] = r
        return w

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
        for src in self.sources(externals):
            f = self.source_field(src)
            if not f:
                continue
            for s in self.sentinels(f):
                self.stats["taint_plays"] += 1
                vals = self.values_at(
                    self.apply_source(wit, src, "value", s, externals),
                    para, n, refs)
                if vals is None:
                    continue        # the run no longer arrives here
                for x, b, v in zip(names, base, vals):
                    if v != b:
                        # does the field hold the input, or a part of it?
                        got = bytes.fromhex(v).decode("latin-1") \
                            .rstrip(" \x00") if isinstance(v, str) else ""
                        off = s.find(got) if got else -1
                        if off < 0 and got and got.startswith(s):
                            off = 0
                        out[x].append((src, off >= 0, max(off, 0)))
                break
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
                    if f["type"] == "numeric" and text.isdigit():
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
        """Intersect: each change of inputs on each witness."""
        for wit in wits:
            for delta, why in deltas:
                w = self.apply_delta(wit, delta)
                if w is None or w.key() in self.seen_keys:
                    continue
                self.seen_keys.add(w.key())
                self.stats["combine_plays"] += 1
                _, r = self.play(w)
                if r.end is None:
                    continue
                if self.is_new(r.events):
                    self.seen_keys.discard(w.key())
                    self.consider(w, r, f"w{wit.id:04d} with {why}", "combine")

    # ---------------------------------------------------------- fuzzing

    def job(self, wit, para, n):
        """Fuzz one paragraph where a witness arrives, and lift what the
        fuzzing found."""
        if not self.uncovered_own(para, n) or \
                self.para_jobs.get((para, n), 0) >= self.jobs_per_para:
            return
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
                       supply_calls=True, rng=self.rng)
        ex.gen, ex.base_buf = self, wit.entry.get(self.buffer)
        try:
            for t, _ in ex.explore():
                if t.origin == "real" or not t.ok:
                    continue
                outs = {(d["id"], d["outcome"]) for d in t.decisions
                        if d["prog"] == self.program}
                # what the trial shows that no witness does: an outcome,
                # or an outcome of this paragraph at this arrival
                fresh = {x for x in outs if x not in self.covered} | \
                    {(d, o, n) for d, o in outs
                     if d in own and (d, o, n) not in self.ctx_covered}
                if fresh:
                    recipes.append((t, fresh))
        except (CobulError, OSError) as exc:
            self.log(f"   fuzzing {para}: {exc}")
        self.stats["trials"] += ex.trials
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
        taint = {x: [self.src_memo[(para, n, x)]] for x in names
                 if (para, n, x) in self.src_memo}
        traced = False
        found = []
        for t, fresh in recipes:
            def hit(events):
                return (self.coverage(events) | self.contexts(events)) & fresh
            fresh = {x for x in fresh
                     if x not in self.covered and x not in self.ctx_covered}
            if not fresh:
                continue
            got = None
            tried = set()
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
                    dk = json.dumps(delta, sort_keys=True)
                    if delta and dk not in self.delta_keys:
                        self.delta_keys.add(dk)
                        found.append((delta, f"{para}#{n}: {t.why}"))
                    self.consider(w, r, f"{para}#{n}: {t.why}")
                    break
                if got or traced or not names:
                    break
                # no luck with the sources remembered: find them by trying
                traced = True
                more, _ = self.taint(wit, para, n, externals, names)
                for x, srcs in more.items():
                    taint[x] = sorted(srcs, key=lambda y: not y[1])
                    if srcs and taint[x][0][1]:
                        self.src_memo[(para, n, x)] = taint[x][0]
            if got:
                self.stats["lifted"] += 1
            else:
                self.stats["lift_failed"] += 1
        self.log(f"job w{wit.id:04d} {para}#{n}: {ex.trials} trials, "
                 f"{len(recipes)} recipes, {len(found)} changes of inputs kept, "
                 f"{len(self.covered) - before[0]} outcomes and "
                 f"{len(self.witnesses) - before[1]} witnesses more")
        if found:
            self.deltas += found
            self.combine(list(self.witnesses), found)

    def run(self, seconds):
        zero = Witness(origin="nothing set")
        _, r = self.play(zero)
        self.consider(zero, r, "nothing set")
        while time.time() - self.t0 < seconds:
            # every witness gets every change of inputs found so far
            fresh = [w for w in self.witnesses if not w.combined]
            if fresh and self.deltas:
                w = fresh[0]
                w.combined = True
                self.combine([w], list(self.deltas))
                continue
            for w in fresh:
                w.combined = True
            if not self.queue:
                break
            # the arrival fuzzed least so far, then the one with most
            # outcomes left
            self.queue.sort(key=lambda j: (self.para_jobs.get((j[1], j[2]), 0),
                                           -self.uncovered_own(j[1], j[2])))
            wit, para, n = self.queue.pop(0)
            self.job(wit, para, n)

    # ------------------------------------------------------ the result

    def save(self):
        with open(self.out / "witnesses.jsonl", "w") as f:
            for w in self.witnesses:
                f.write(json.dumps({
                    "id": w.id, "tape": f"w{w.id:04d}.tape.jsonl",
                    "origin": w.origin, "parents": w.parents,
                    "entry": w.entry, "results": w.results,
                    "outcomes": sorted(w.cov), "paragraphs": w.paras}) + "\n")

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
        return chosen


class WExplorer(Explorer):
    """parafuzz's explorer, for a program run by a driver that passes it
    an entry buffer and whose outbound calls are all supplied."""

    def run(self, sets, plan, why=""):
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
        return super().run(sets, plan, why)

    def default_result(self, desc):
        return {} if desc["op"] == "call" else None

    def apply_sets(self, copy, sets, t):
        super().apply_sets(copy, sets, t)
        g, buf = self.gen, None
        for name, (kind, value) in sets.items():
            f = self.table.field(name)
            if f and f["id"] in g.bufmap:
                # the field is a copy of the entry buffer: the buffer
                # gets the value too, in case the copy is still to be made
                buf = g.patch(self.base_buf if buf is None else buf,
                              f["id"], kind, value)
        if buf is not None:
            try:
                copy.set(g.buffer, buf, prog=g.driver.program)
            except CobulError as exc:
                t.refused.append(f"{g.buffer}: {exc}")

    def external_results(self, desc):
        if desc["op"] != "call":
            return super().external_results(desc)
        out = []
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
                for kind, v in values + typed_values(s):
                    if kind == "cond":
                        out.append({"fields": {v: True}})
                    else:
                        out.append({"fields": {
                            sn: {"hex": v} if kind == "hex" else v}})
        if self.table.field(HANDLE):
            out.append({"fields": {HANDLE: "1"}})   # the call abends
        return out


def report(g: Gen, path):
    t = g.table
    possible = 2 * len(t.decisions)
    named = [p["name"] for p in t.paragraphs if p["name"]]
    chosen = g.minimal()
    lines = [
        f"program            {g.program}",
        f"paragraphs reached {len(g.paras_covered & set(named))} of {len(named)}",
        f"decision outcomes  {len(g.covered)} of {possible}",
        f"witnesses          {len(g.witnesses)} found, {len(chosen)} needed "
        f"for the same coverage",
        f"seconds            {time.time() - g.t0:.0f}",
        "counts             " + json.dumps(g.stats),
        "", "paragraph: own outcomes covered / possible"]
    for p in named:
        own = g.own.get(p, [])
        cov = sum((d, o) in g.covered for d in own for o in (True, False))
        mark = " " if p in g.paras_covered else "!"
        lines.append(f" {mark} {p:34s} {cov:3d} / {2 * len(own):3d}")
    lines += ["", "witnesses needed:"]
    for w in chosen:
        lines.append(f"  w{w.id:04d} {len(w.cov):4d} outcomes, "
                     f"{len(w.results)} call results  ({w.origin})")
    Path(path).write_text("\n".join(lines) + "\n")
    summary = {
        "program": g.program, "paragraphs": len(named),
        "paragraphs_reached": len(g.paras_covered & set(named)),
        "outcomes_possible": possible, "outcomes_covered": len(g.covered),
        "witnesses": len(g.witnesses), "witnesses_needed": [w.id for w in chosen],
        "stats": g.stats, "history": g.history,
        "not_reached": [p for p in named if p not in g.paras_covered],
    }
    Path(str(path) + ".json").write_text(json.dumps(summary, indent=1))
    return lines


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser(
        description="End-to-end witnesses of a program compiled with cobul, "
                    "from paragraph-level fuzzing.",
        usage="witgen.py --program NAME --out DIR [options] -- COMMAND [ARGS]")
    ap.add_argument("--program", required=True,
                    help="PROGRAM-ID of the program the witnesses are for")
    ap.add_argument("--out", required=True,
                    help="directory for the tapes and the report")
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
                    "EIBAID --buffer CICS-COMMAREA --buflen EIBCALEN")
    ap.add_argument("--seconds", type=float, default=600,
                    help="when to stop searching (default 600)")
    ap.add_argument("--budget", type=int, default=300,
                    help="trials per fuzzed arrival (default 300)")
    ap.add_argument("--jobs", type=int, default=4,
                    help="how many witnesses an arrival of a paragraph is "
                    "fuzzed from (default 4)")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("command", nargs=argparse.REMAINDER)
    a = ap.parse_args(argv)
    command = [x for x in a.command if x != "--"]
    if not command:
        ap.error("no command given")
    if a.cics:
        a.entry = a.entry or ["EIBCALEN", "EIBAID"]
        a.buffer = a.buffer or "CICS-COMMAREA"
        a.buflen = a.buflen or "EIBCALEN"
    where = str(Path(a.dir or Path(command[0]).parent).resolve())
    env = {k: v for k, v in os.environ.items() if not k.startswith("COBUL_")}
    env["COB_LIBRARY_PATH"] = where + (
        os.pathsep + env["COB_LIBRARY_PATH"]
        if env.get("COB_LIBRARY_PATH") else "")
    g = Gen(command, where, env, a.program, a.out, buffer=a.buffer,
            bufsize=a.bufsize, buflen=a.buflen, entry_scalars=a.entry,
            budget=a.budget, seed=a.seed, jobs_per_para=a.jobs)
    g.open()
    try:
        g.run(a.seconds)
        for line in report(g, Path(a.out) / "report.txt"):
            print(line)
        g.save()
    finally:
        g.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
