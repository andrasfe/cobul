"""A controller for programs compiled with ``cobc -fcobul``.

The compiled program connects to a Unix socket named by ``COBUL_CTL`` and
stops where the controller asks (SPEC.md section 8).  This module is the
controller side: it listens, starts the program, and gives each connection a
``Session`` with one method per command.

    from cobulctl import Controller

    with Controller() as ctl:
        s = ctl.start(["./CBACT01C"])
        print(s.stop["event"])            # prog_enter of the main program
        s.set("WS-MAX-RECORDS", "3")      # an entry value
        while s.cont():                   # next stop, or None at the end
            print(s.stop["event"]["ev"], s.changes())
        print(s.wait())                   # exit status

Only the standard library is used.  Values are strings with one character
per byte (SPEC.md 6.2); ``Session.bytes_of`` turns one back into bytes.
"""
from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
import tempfile
import time


TRIALS = 32         # trials asked of a mark in one command

class CobulError(Exception):
    """A command the program refused; the message is the program's."""


class Session:
    """One connection: the original run, or (stage 2) a copy of it."""

    def __init__(self, controller: "Controller", conn: socket.socket,
                 proc: subprocess.Popen | None = None, first: bool = True):
        self.controller = controller
        self.conn = conn
        self.file = conn.makefile("rwb")
        self.proc = proc
        self.hello: dict = {}
        self.stop: dict | None = None     # the stop the program is at
        self.ended = False
        self._id = 0
        self.hello = self._read()
        if self.hello is None or "hello" not in self.hello:
            raise CobulError("the program did not say hello")
        if first:
            self._next_stop()

    # ---- wire

    def _read(self):
        line = self.file.readline()
        if not line:
            return None
        return json.loads(line.decode("latin-1"))

    def _next_stop(self):
        msg = self._read()
        if msg is None:
            self.stop = None
            self.ended = True
        elif msg.get("fatal"):
            # (a copy that a signal ended says so with its last word)
            self.stop = None
            self.ended = True
            raise CobulError(msg.get("error", "the copy ended"))
        else:
            self.stop = msg
        return self.stop

    def next_stop(self) -> dict | None:
        """The stop a copy started with commands of its own (rerun with
        then=) comes to; None when it has ended.  Raises CobulError when
        one of those commands was refused."""
        stop = self._next_stop()
        errors = (stop or {}).get("script_errors")
        if errors:
            raise CobulError("; ".join(f"command {e['cmd']}: {e['error']}"
                                       for e in errors))
        return stop

    def cmd(self, name: str, /, **args) -> dict:
        """Send one command and return its reply.  Raises CobulError when
        the program answers ok: false."""
        if self.ended:
            raise CobulError("the program has ended")
        self._id += 1
        msg = {"id": self._id, "cmd": name}
        msg.update({k: v for k, v in args.items() if v is not None})
        self.file.write(json.dumps(msg).encode("ascii") + b"\n")
        self.file.flush()
        reply = self._read()
        if reply is None:
            self.ended = True
            self.stop = None
            raise CobulError("connection closed")
        if not reply.get("ok"):
            raise CobulError(reply.get("error", "refused"))
        return reply

    # ---- reading and writing variables

    def get(self, *fields, all: bool = False, raw: bool = False,
            groups: bool = False, prog: str | None = None) -> list[dict]:
        """Read fields by name or id; with all=True, every field."""
        return self.cmd("get", fields=list(fields) or None,
                        all=True if all else None,
                        raw=True if raw else None,
                        groups=True if groups else None,
                        prog=prog)["fields"]

    def value(self, field, prog: str | None = None):
        """The value of one field (one occurrence)."""
        got = self.get(field, prog=prog)
        if len(got) != 1:
            raise CobulError(f"{field} names {len(got)} values")
        return got[0]["value"]

    def changes(self, raw: bool = False, groups: bool = False) -> list[dict]:
        """Fields changed since the previous call (or the program start)."""
        return self.cmd("changes", raw=True if raw else None,
                        groups=True if groups else None)["fields"]

    def set(self, field, value=None, *, hex: str | None = None,
            prog: str | None = None) -> None:
        """Write a field: by value (as a COBOL MOVE would), by hex bytes,
        or - for an 88-level name - value=True."""
        self.cmd("set", name=field, value=value, hex=hex, prog=prog)

    def probe(self, n: int, trials: list[list[dict]],
              brief: bool = False, bases: list[int] | None = None) -> list[dict]:
        """Probe n of the program the copy is stopped in (compiled with
        -fcobul-probes): the statements of a paragraph that lead to a
        decision, and the decision, run once for each trial with the
        trial's values set first (each as for set(): {"name": ..,
        "value": ..} or {"name": .., "hex": ..}); the data items are put
        back after each.  Returns, for each trial, {"decisions": [{"id",
        "outcome", "parts"}, ...]} or {"error": ...} (a value that cannot
        be set; a fault in the probe's code, then with "signal"); brief:
        without the parts.  bases: the storage to put back, when it is
        not all of the program's: the probe's "probe_saves" (values may
        then only be set in what the probe names)."""
        return self.cmd("probe", n=n, trials=trials,
                        brief=True if brief else None, bases=bases)["results"]

    # ---- running

    def stops(self, events: list[str] | None = None,
              paras: list[str] | None = None,
              open_performs: bool | None = None,
              collect: list[str] | None = None,
              quiet: dict | None = None, args: int | None = None,
              anchors: list[int] | None = None,
              context: dict | None = None) -> None:
        """Choose where to stop: event types and paragraph patterns.
        collect: event types kept and delivered with the next stop.
        quiet: {program: [decision ids]} reported without their parts.
        args: argument values longer than this are left out of events.
        anchors: with the event type "anchor", the anchors that are
        stops (-fcobul-probes; [] or None: all).
        context: {"prog": program, "parts": [[item, offset, bytes], ...]}
        (items by their id in the field table): each event of that program
        says in "ctx" what is in the parts that changed; {} ends it."""
        self.cmd("stops", events=events, paras=paras,
                 open_performs=open_performs, collect=collect, quiet=quiet,
                 args=args, anchors=anchors, context=context)

    def answers(self, results: list[dict] | None = None, *,
                calls: str | None = None, otherwise: dict | None = None,
                off: bool = False, **more) -> None:
        """Give the program the results of the CALLs to come, in order, so
        that it does not stop to ask for each (see the README)."""
        self.cmd("answers", results=results, calls=calls,
                 otherwise=otherwise, off=True if off else None, **more)

    def cont(self) -> dict | None:
        """Resume until the next stop.  Returns it, or None when the
        program has ended."""
        self.cmd("continue")
        return self._next_stop()

    def run_to(self, para: str) -> dict | None:
        """Resume until the next boundary into the named paragraph."""
        self.cmd("run_to", para=para)
        return self._next_stop()

    def run(self) -> list[dict]:
        """Answer continue at every stop until the end; the events seen."""
        events = []
        while self.stop is not None:
            events.append(self.stop["event"])
            self.cont()
        return events

    # ---- stage 2: rerunning from a mark

    def mark(self) -> int:
        """Remember this stop.  Returns the mark's id."""
        return self.cmd("mark")["mark"]

    def rerun(self, mark: int, *, stdout: str | None = None,
              stderr: str | None = None, max_events: int | None = None,
              allow_io: bool = False, timeout: float = 30,
              then: list[dict] | None = None) -> "Session":
        """Start a copy from a mark.  Returns the copy's session, stopped
        at the marked point.  stdout and stderr name files that receive the
        copy's output (default: discarded).

        then: commands the copy does by itself as it starts, as
        {"cmd": name, ...}, with no reply to each: stops, set, answers,
        and last one that resumes (continue, finish, run_to).  The copy
        is then returned running: next_stop() gives the stop it comes to.
        One message starts it and one comes back."""
        # one at a time: the command goes to this session and the copy
        # then connects to the controller.  The copies themselves can be
        # driven from different threads, each has its own connection.
        with self.controller.lock:
            pid = self.cmd("rerun", mark=mark, stdout=stdout, stderr=stderr,
                           max_events=max_events,
                           allow_io=True if allow_io else None,
                           then=then)["pid"]
            return self.controller.accept_copy(pid, timeout=timeout,
                                               first=then is None)

    def finish(self) -> dict | None:
        """Resume until the paragraph that was about to run at this stop
        has ended."""
        self.cmd("finish")
        return self._next_stop()

    def trials(self, mark: int, variants: list[dict], *, expect=(),
               gate: int | None = None, later: int = 0,
               prog: str | None = None, max_events: int | None = None,
               ms: int = 2000) -> list[dict]:
        """Short runs from a mark, each with some of what the run is given
        changed, as one command with one reply: no copy connects, no
        event is sent.  The run must be taking its results by itself
        ("answers").

        variants: each {"patch": [{"at": k, "result": {...}}], "insert":
        [...], "set": [{"name": ..., "value": ...}]}: the k-th result of
        the answers (counted from the first) replaced, one put in before
        it, items set at the mark.
        expect: the decisions from the mark on as the run made them,
        each as number * 2 + outcome; gate: the decision after them.
        later: decisions a trial may still make after it left that way,
        to see whether it comes to the gate again.  prog: the program
        whose decisions these are.  ms: the time one trial may take.

        One dict a variant: {"reached": True, "at": i, "id": d, "outcome":
        o, "parts": [...]} when it made the decisions and came to the
        gate; else {"reached": False, "at": i, "id": d, "outcome": o,
        "parts": [...]}: the first decision that was another or went
        another way, with "again": {...} when it came to the gate after
        that, "ended": True when the run was over first, "time": True
        when it was stopped."""
        # (a few at a time: the mark holds the command while it makes
        # them, and making a process of one that holds much takes longer.
        # 2,600 a second in thirties, 700 in one command of two thousand)
        out, expect = [], list(expect)
        for i in range(0, len(variants), TRIALS):
            out += self.cmd("trials", mark=mark, variants=variants[i:i + TRIALS],
                            expect=expect, gate=gate, later=later or None,
                            prog=prog, max_events=max_events, ms=ms)["trials"]
        return out

    def drop(self, mark: int | None = None, wait: bool = True) -> None:
        """End this copy, or (with a mark id) release a mark.  wait=False:
        do not wait for the copy to say it has gone."""
        if mark is not None:
            self.cmd("drop", mark=mark)
            return
        if not wait and not self.ended:
            try:
                self.file.write(b'{"cmd":"drop"}\n')
                self.file.flush()
            except OSError:
                pass
            self.ended = True
            self.stop = None
            self.close()
            return
        try:
            self.cmd("drop")
        except CobulError:
            if not self.ended:
                raise
        self.ended = True
        self.stop = None
        self.close()

    # ---- stage 3: supplying the result of an external operation

    def supply(self, **result) -> dict | None:
        """At an external_pending stop: give the operation's result instead
        of letting it happen, and resume.  Returns the next stop.

        * file:   status="00" and, for a READ, record="..."
        * CALL:   args=[...] (None leaves an argument as it is),
                  return_code=0, exception=True for a failure
        * ACCEPT: value="..."
        """
        self.cmd("supply", **result)
        return self._next_stop()

    def kill(self) -> None:
        """End the run now (exit status 97)."""
        try:
            self.cmd("kill")
        except CobulError:
            pass
        self.ended = True
        self.stop = None

    def performs(self) -> list[dict]:
        """The open PERFORMs, innermost first."""
        return self.cmd("performs")["open_performs"]

    # ---- end

    def wait(self, timeout: float | None = 60) -> int | None:
        """Exit status of the program, once it has ended."""
        if self.proc is None:
            return None
        return self.proc.wait(timeout=timeout)

    def close(self) -> None:
        try:
            self.file.close()
            self.conn.close()
        except OSError:
            pass
        if self.proc is not None and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait()

    @staticmethod
    def bytes_of(value: str) -> bytes:
        """The bytes of a non-numeric value."""
        return value.encode("latin-1")


def more_stack(most=1 << 28):
    """Lets the programs started from now on use more stack than they
    would get: the function of a large program takes megabytes at once
    (all that its statements need for a moment, each its own, when the C
    compiler does not optimise), and where that is more than the limit it
    ends before its first statement."""
    try:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
        if hard != resource.RLIM_INFINITY:
            most = min(most, hard)
        if soft != resource.RLIM_INFINITY and soft < most:
            resource.setrlimit(resource.RLIMIT_STACK, (most, hard))
    except (ImportError, OSError, ValueError):
        pass


class Controller:
    """Listens on a Unix socket and starts programs that connect to it."""

    def __init__(self, path: str | None = None):
        self._dir = None
        if path is None:
            # socket paths are short: about 100 bytes at most
            self._dir = tempfile.mkdtemp(prefix="cobul")
            path = os.path.join(self._dir, "ctl")
        self.path = path
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(path)
        self.listener.listen(16)
        self.sessions: list[Session] = []
        self.lock = threading.RLock()       # see Session.rerun
        self._early: dict[int, Session] = {}

    def start(self, argv, *, cwd=None, env=None, stdin=subprocess.DEVNULL,
              stdout=None, stderr=None, timeout: float = 30) -> Session:
        """Start a program under control.  Returns its session, stopped at
        the main program's prog_enter."""
        env = dict(os.environ if env is None else env)
        env["COBUL_CTL"] = self.path
        proc = subprocess.Popen([str(a) for a in argv], cwd=cwd, env=env,
                                stdin=stdin, stdout=stdout, stderr=stderr)
        return self.accept(proc=proc, timeout=timeout)

    def accept(self, proc=None, timeout: float = 30,
               first: bool = True) -> Session:
        """Wait for a program (or a copy) to connect."""
        conn, rc, until = None, None, time.monotonic() + timeout
        while conn is None:
            left = until - time.monotonic()
            self.listener.settimeout(max(min(left, 1), 0.01))
            try:
                conn, _ = self.listener.accept()
            except socket.timeout:
                # (one that is over will not connect any more)
                if left <= 0 or rc is not None:
                    break
                rc = proc.poll() if proc is not None else None
        if conn is None:
            if proc is not None:
                proc.kill()
                proc.wait()
            if rc is not None and rc < 0:
                raise CobulError(f"the program was ended by signal {-rc} "
                                 f"before its first statement") from None
            raise CobulError("the program did not connect; was it "
                             "compiled with -fcobul?") from None
        conn.settimeout(None)
        session = Session(self, conn, proc, first)
        self.sessions.append(session)
        return session

    def accept_copy(self, pid: int, timeout: float = 30,
                    first: bool = True) -> Session:
        """The session of the copy with this process id."""
        if pid in self._early:
            return self._early.pop(pid)
        while True:
            session = self.accept(timeout=timeout, first=first)
            if session.hello.get("pid") == pid:
                return session
            self._early[session.hello.get("pid")] = session

    def close(self) -> None:
        for s in self.sessions:
            s.close()
        self.listener.close()
        try:
            os.unlink(self.path)
        except OSError:
            pass
        if self._dir:
            shutil.rmtree(self._dir, ignore_errors=True)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
