#!/usr/bin/env python3
"""Which inputs take a program down a path: worked out, not searched for.

The compiler writes what each statement does (-fcobul-code,
<program>.cobul.code.json).  Machine runs those statements itself, on
bytes that are either known or not (terms.py):

* with a witness's inputs it retraces the real run, decision by decision:
  that is how the model is checked;
* with every input unknown it runs all paths at once.  Where an IF
  depends on an input both sides are run, and afterwards a byte that
  differs is "this one if the condition held, else that one".  So every
  decision of the program, at each place it is reached from, ends up as
  a condition on the input bytes alone, however many earlier fields have
  to be valid first.

Solver asks Z3 for input bytes that make such a condition true.  What
the model has no formula for (NUMVAL-C, a MOVE to an edited item) is
computed by the COBOL runtime (calc.py): Z3 is told results that were
computed, proposes inputs, and is told the true result when it was wrong
about one.

An answer is only a proposal until the real program has been run with
it; witgen.py does that.  "No such input" is believed only when nothing
in the condition was left out or guessed.
"""
from __future__ import annotations

import json
import re
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import accept as A                                          # noqa: E402
import dli                                                  # noqa: E402
import files as F                                           # noqa: E402
import terms as T                                           # noqa: E402
from calc import (ALL, ALNUM, ALNUM_EDITED, BINARY, COMP5, CONSTANT,  # noqa: E402
                  DISPLAY, FIGURATIVE, GROUP, JUSTIFIED, LEADING, NUMBER,
                  NUM_EDITED, PACKED, SEPARATE, SIGNED, SWAP, TEXT, calc)
from terms import N, known                                  # noqa: E402

HANDLE = "COBUL-HANDLE"
# where Z3 is looked for when Python does not have it
Z3_HERE = Path(__file__).resolve().parent.parent / "_inst" / "python"
# arguments of EXEC CICS that the command only reads
READS = {"FROM", "DATASET", "FILE", "KEYLENGTH", "LENGTH", "MAP", "MAPSET",
         "TRANSID", "COMMAREA", "PROGRAM", "CURSOR", "ABCODE", "LABEL",
         "QUEUE", "TEXT", "RESOURCE", "NAME", "SYSID", "FORMATTIME",
         "DATESEP", "TIMESEP", "REQID", "TERMID", "INTERVAL"}
# ... where they tell the program something all the same
TOLD = {"LINK": {"COMMAREA"}, "ASSIGN": READS, "RETRIEVE": READS,
        "ADDRESS": READS, "EXTRACT": READS, "INQUIRE": READS,
        **{verb: {"LENGTH"} for verb in (
            "READ", "READNEXT", "READPREV", "READQ", "RECEIVE", "CONVERSE")}}
COMMANDS = ("CICS", "SQL", "DLI")      # what cicspp.py calls; the command is the text
# programs that only write a message, and the argument it goes to
FORMATTERS = {"DSNTIAC": 3, "DSNTIAR": 1}
# SQLCODEs a statement usually gives, for want of a reason for another
SQLCODES = (0, 100, -305, -501, -530, -532, -803, -805, -811, -904, -911, -913)
LOOPS = 16              # times a loop is run whose end depends on inputs
ASK = 8                 # ... and after this many Z3 is asked if it can go on
NESTED = 3              # ... inside another such loop, in a large program
MANY = 100_000          # terms that make it large
ROUNDS = 4000           # times any loop is run
DEPTH = 60              # PERFORMs inside each other
WIDER = 12              # tries to find what the further rounds of a loop change
# programs that end the run when they are called
ENDS = ("CEE3ABD", "ILBOABN0")
LONGEST = 4096          # bytes looked at of an item whose length is an input


# ... after which a label for abends can be taken (again)
HANDLES_AGAIN = re.compile(r"HANDLE ABEND (?!.*\bCANCEL\b)")


# conditions that only these commands raise (others: any command may)
RAISED_BY = {
    "PGMIDERR": {"LINK", "XCTL", "LOAD", "RELEASE"}, "MAPFAIL": {"RECEIVE"},
    "ENDFILE": {"READNEXT", "READPREV"}, "DUPREC": {"WRITE", "REWRITE"}}


class Labels:
    """The labels of a program's HANDLE commands, in the order cicspp.py
    numbers them, and when one can be taken.  That of HANDLE ABEND: after
    any command, but once only, until another HANDLE ABEND; CICS switches it
    off when it is entered.  One for a condition: after a command that can
    raise it and has neither RESP nor NOHANDLE, any time."""

    def __init__(self, code):
        self.why = {}               # label -> what it is for

        def walk(x):
            if isinstance(x, list):
                for v in x:
                    walk(v)
            elif isinstance(x, dict):
                if "call" in x and "args" in x:
                    name, text, args = call_text(x)
                    if name == "CICS" and text.startswith("HANDLE "):
                        for opt, a in args:
                            if "s" in a["v"]:
                                self.why.setdefault(a["v"]["s"], set()).add(
                                    opt if text.split(" ")[1] == "CONDITION"
                                    else text.split(" ")[1])
                for v in x.values():
                    walk(v)
        walk(code)
        self.why = dict(enumerate(self.why.values(), 1))
        self.abend = {n for n, w in self.why.items() if "ABEND" in w}

    def after(self, text):
        """Numbers of the labels that a command can lead to"""
        words = text.split()
        verb = words[0].rstrip("()") if words else ""
        quiet = {"RESP()", "NOHANDLE"} & set(words)
        return {n for n, why in self.why.items() if verb != "HANDLE" and any(
            w == "ABEND" or not quiet and (
                verb == "RECEIVE" if w == "AID"
                else verb in RAISED_BY.get(w, (verb,))) for w in why)}


class Split(Exception):
    """A number has to be known (a subscript, a length) and is one of a
    few: the statement is run once for each.  whole: it can be nothing
    else."""
    def __init__(self, node, cases, whole=False):
        self.node, self.cases, self.whole = node, cases, whole


class Unsupported(Exception):
    pass


WRITE_OUTSIDE = "a write outside an item"


ALTERED = "altered"


class State:
    """Storage on one path (or on several that were joined).  Beside the
    records of the program: ALTERED, for each paragraph of an ALTER which
    of its places it goes on to (from 1), 0 while it was not altered."""
    __slots__ = ("guard", "mem", "mine", "known", "jumped", "wrote")

    def __init__(self, guard, mem, known=None, jumped=False, wrote=None):
        self.guard, self.mem, self.mine = guard, mem, set()
        self.known = known or {}
        self.jumped = jumped        # has a HANDLE label been taken?
        self.wrote = wrote          # who is told of what is written, or None

    def fork(self, guard):
        s = State(guard, dict(self.mem), self.known, self.jumped, self.wrote)
        self.mine = set()
        return s

    def read(self, base, off, size):
        m = self.mem[base]
        if off < 0 or off + size > len(m):
            raise Unsupported("outside an item")
        return m[off:off + size]

    def write(self, base, off, data):
        m = self.mem[base]
        if off < 0 or off + len(data) > len(m):
            raise Unsupported(WRITE_OUTSIDE)
        if base not in self.mine:
            m = self.mem[base] = list(m)
            self.mine.add(base)
        m[off:off + len(data)] = data
        if self.wrote is not None:
            self.wrote(self, base, off, len(data))


def settled(c, facts):
    """Is a condition known to be true, or false?  None: neither.
    facts: id -> True or False; what is found out is added to it."""
    if known(c):
        return c
    if c.id in facts:
        return facts[c.id]
    v = None
    if c.op == "not":
        v = settled(c.a[0], facts)
        v = None if v is None else not v
    elif c.op in ("and", "or"):
        stop = c.op == "or"
        a = settled(c.a[0], facts)
        b = None if a is stop else settled(c.a[1], facts)
        v = stop if a is stop or b is stop else \
            None if a is None or b is None else not stop
    facts[c.id] = v
    return v


def _chain(g):
    out = []
    while type(g) is N and g.op == "and":
        out.append(g)
        g = g.a[0]
    out.append(g)
    return out


def join(a, b):
    """Two paths become one again"""
    if a is None or b is None:
        return a or b
    # what the two have in common, and what tells them apart
    ca, cb = _chain(a.guard), _chain(b.guard)
    ids = {id(x) for x in ca}
    k = next((i for i, x in enumerate(cb) if id(x) in ids), None)
    if k is None:
        # the guards start from different conditions: True is in common
        base, xa, xb = True, a.guard, b.guard
    else:
        base = cb[k]
        j = next(i for i, x in enumerate(ca) if x is base)
        xa = T.every([x.a[1] for x in reversed(ca[:j])])
        xb = T.every([x.a[1] for x in reversed(cb[:k])])
    if xa is True:
        which = T.inv(xb)
    elif type(xb) is N and xb.op in ("not", "eq", "var"):
        which = T.inv(xb)
    else:
        which = xa
    s = State(T.both(base, T.either(xa, xb)), {}, a.known
              if a.known == b.known else {},
              T.pick_t(which, a.jumped, b.jumped), a.wrote)
    for base_, ma in a.mem.items():
        mb = b.mem[base_]
        if ma is not mb:
            pick = T.pick
            ma = [x if x is y else pick(which, x, y) for x, y in zip(ma, mb)]
            s.mine.add(base_)
        s.mem[base_] = ma
    a.mine, b.mine = set(), set()
    return s


class Operand:
    """bytes, what they are (attr), and the character of a figurative
    constant or the text an ALL literal repeats"""
    __slots__ = ("bytes", "attr", "all", "length")

    def __init__(self, bytes_, attr, all_=False, length=None):
        self.bytes, self.attr, self.all = list(bytes_), attr, all_
        self.length = length        # of a trimmed text: unknown

    @property
    def concrete(self):
        return self.length is None and all(map(known, self.bytes))

    @property
    def plain(self):
        return bytes(self.bytes), self.attr

    @property
    def numeric(self):
        return bool(self.attr[0] & 0x10)


def inside(x):
    """Every part of the code, the statement before what is in it"""
    if isinstance(x, dict):
        yield x
        x = x.values()
    elif not isinstance(x, list):
        return
    for y in x:
        yield from inside(y)


def compiled(directory, name):
    """<program>.cobul.code.json, with what ALTER does made plain: a
    paragraph whose GO TO is altered begins with a jump to one of the
    places it is altered to, or to none of them:
        {"goto": [label, ...], "on": {"altered": label of the paragraph}}
    altered: label of a paragraph -> those places; None when the
    compiler did not say which paragraph an ALTER is of."""
    src = json.loads((Path(directory) / f"{name}.cobul.code.json").read_text())
    altered = {}
    for x in inside(src["code"]):
        if x.get("stmt") == "ALTER":
            for y in x.get("body") or ():
                if y.get("alter") is None or y.get("to") is None:
                    altered = None
                elif altered is not None:
                    to = altered.setdefault(y["alter"], [])
                    if y["to"] not in to:
                        to.append(y["to"])
    if altered:
        code = []
        for x in src["code"]:
            code.append(x)
            if x.get("label") in altered:
                code.append({"goto": altered[x["label"]],
                             "on": {"altered": x["label"]}})
        src["code"] = code
    src["altered"] = altered
    return src


class Program:
    """<program>.cobul.json and <program>.cobul.code.json.  ends: names
    of programs whose CALL ends the run."""
    def __init__(self, directory, name, ends=ENDS):
        self.ends = frozenset(ends)
        d = Path(directory)
        tab = json.loads((d / f"{name}.cobul.json").read_text())
        src = compiled(d, name)
        # (their number in the storage of altered jumps, see State)
        self.altered = src["altered"]
        self.alters = {x: i for i, x in enumerate(self.altered or ())}
        self.handles = Labels(src["code"])
        self.name = name
        self.fields, self.paragraphs = tab["fields"], tab["paragraphs"]
        self.decisions = tab.get("decisions", [])
        self.attrs = [tuple(a) for a in src["attrs"]]
        self.truncate = src.get("binary_truncate", 1)
        # does the end of an outer PERFORM end the inner ones too?
        self.osvs = bool(src.get("perform_osvs"))
        self.code = src["code"]
        self.at = {x["label"]: i for i, x in enumerate(self.code) if "label" in x}
        self.root = {}
        self.tables = {}
        self.by_name = {}
        self.children = {}
        for f in self.fields:
            self.by_name.setdefault(f["name"], f)
            self.children.setdefault(f["parent"], []).append(f)
        for f in self.fields:
            r, tables = f, []
            while True:
                if "occurs" in r:
                    tables.append((r["size"], r["occurs"]["max"]))
                if r["parent"] is None:
                    break
                r = self.fields[r["parent"]]
            while "redefines" in r and r["redefines"] >= 0:
                r = self.fields[r["redefines"]]
            self.root[f["id"]] = r["id"]
            self.tables[f["id"]] = tables
        # the records of a file are one place in storage
        self.files = {f["name"]: f for f in F.read_by_key(
            src.get("files", ()), src.get("code"))}
        for x in self.files.values():
            x["area"] = max(x["records"], default=None,
                            key=lambda i: self.fields[i]["size"])
            alias = {i: x["area"] for i in x["records"]}
            for i, r in self.root.items():
                self.root[i] = alias.get(r, r)
        self.return_code = self.by_name.get("RETURN-CODE")
        self.sizes = {}
        for f in self.fields:
            if f["parent"] is None:
                n = f["size"] * f.get("occurs", {}).get("max", 1)
                r = self.root[f["id"]]
                self.sizes[r] = max(self.sizes.get(r, 0), n)


    def below(self, f):
        for g in self.children.get(f["id"], ()):
            yield g
            yield from self.below(g)


class Machine:
    def __init__(self, program: Program, start: dict, *, outside,
                 feasible=None, deadline=None, any_byte=None):
        """start: root item -> its bytes when the program starts (known
        or not).  outside(machine, state, call): what an outbound CALL
        does to the state.  feasible(condition): can it be true?  Asked
        before a loop whose end depends on inputs goes round again.
        any_byte(): a byte nothing is known about, see wider()."""
        self.feasible, self.any_byte = feasible, any_byte
        self.status = None          # of the file statement just done
        self.packed = {}            # see packed_digits
        self.stuck = False          # guard of the loops wider() was no help for
        self.wide = 0               # is it at work?
        self.inside = 0             # loops under way whose end is an input
        self.widened = set()        # lines of the loops it was used for
        self.before = None          # decisions taken before it first was
        self.known_facts = (None, {})
        self.held = None            # value of a MOVE to several items
        self.p, self.c = program, calc(program.truncate)
        self.outside, self.deadline = outside, deadline
        self.trail = []             # (decision, condition, guard) in order
        self.calls = []
        self.unknown = {}           # what was not understood -> how often
        self.missing = False        # guard of the paths that were given up
        # guard of those with a subscript outside its table, which can do
        # anything; and of such paths that wider() makes up
        self.astray = self.astray_wide = False
        self.beyond = False         # ... because a loop went on too long
        self.rough = set()          # ids of nodes that are not exact
        self.steps = 0
        self.where = []             # the PERFORMs that are running: their ends
        self.left = {}              # number of one of them -> paths that left
        self.line = 0               # it from inside another
        self.clock = None
        if program.alters:
            start = {**start, ALTERED: [0] * len(program.alters)}
        self.s0 = State(True, start)
        self.ended = []

    # ------------------------------------------------------------ run

    def run(self):
        code = self.p.code
        pos = 0
        if any(x.get("declarative") for x in code):
            # the program begins after its declaratives
            pos = next(i for i, x in enumerate(code) if x.get("entry"))
        out = self.frame(pos, None, self.s0)
        if out is not None:
            self.ended.append(out.guard)
        return self

    def give_up(self, s, why):
        self.unknown[why] = self.unknown.get(why, 0) + 1
        if why.endswith("loop"):
            self.beyond = T.either(self.beyond, s.guard)
            self.stuck = T.either(self.stuck, s.guard)
        else:
            self.lose(s.guard)

    def out_of_table(self, guard):
        why = "number out of range"
        self.unknown[why] = self.unknown.get(why, 0) + 1
        if self.wide:
            self.astray_wide = T.either(self.astray_wide, guard)
        else:
            self.astray = T.either(self.astray, guard)

    def lose(self, guard):
        """Paths that are not followed.  Those wider() makes up are kept
        apart: they matter only if the loop can get that far."""
        if self.wide:
            self.stuck = T.either(self.stuck, guard)
        else:
            self.missing = T.either(self.missing, guard)

    def frame(self, pos, thru, s):
        """The code from a place on, until the return of `thru`."""
        code, at = self.p.code, self.p.at
        self.where.append(thru)
        level = len(self.where)
        if level > DEPTH:
            self.give_up(s, "PERFORMs too deep")
            self.where.pop()
            return None
        jumps, done, visits, back = {}, None, {}, None
        unsure, came = {}, {}       # rounds an input decided on; guards
        while True:
            if s is None:
                # go on at the earliest place something jumped to
                todo = [x for x in jumps if x in at]
                if not todo:
                    break
                pos = min(at[x] for x in todo)
                visits[pos] = visits.get(pos, 0) + 1
                back = pos
            if pos >= len(code):
                self.ended.append(s.guard)
                s = None
                break
            x = code[pos]
            if "label" in x:
                if x["label"] in jumps:
                    for t in jumps.pop(x["label"]):
                        s = join(s, t)
                    if s is not None and visits.get(pos, 0) > 1:
                        self.settle(s)
                    if s is not None and visits.get(pos, 0) > ASK \
                            and self.feasible and not self.feasible(s.guard):
                        s = None
                    # (a round that nothing left the loop in, whatever is
                    # given, is none of those whose end depends on inputs)
                    if s is not None:
                        open_ = type(s.guard) is N
                        if back == pos and open_ \
                                and s.guard is not came.get(pos):
                            unsure[pos] = unsure.get(pos, 0) + 1
                        back, came[pos] = None, s.guard
                        if unsure.get(pos, 0) > LOOPS and open_ \
                                or visits.get(pos, 0) > (
                                    ROUNDS if open_ else self.rounds):
                            self.give_up(s, f"line {self.line}: loop")
                            s = None
            elif "ret" in x:
                if thru is not None and x["ret"] == thru:
                    done, s = join(done, s), None
                elif self.p.osvs and x["ret"] in self.where:
                    k = level - self.where[::-1].index(x["ret"])
                    self.left[k] = join(self.left.get(k), s)
                    s = None
            else:
                s = self.item(x, s, jumps)
            pos += 1
        for x in jumps.values():
            for t in x:
                self.give_up(t, "GO TO a place not found")
        self.where.pop()
        return join(done, self.left.pop(level, None))

    def body(self, items, s, jumps):
        for x in items:
            if "label" in x and s is None and x["label"] not in jumps:
                continue
            if "label" in x:
                for t in jumps.pop(x["label"], ()):
                    s = join(s, t)
            elif s is not None and "ret" not in x:
                s = self.item(x, s, jumps)
        return s

    def item(self, x, s, jumps):
        self.steps += 1
        if self.deadline and not self.steps & 255 \
                and time.time() > self.deadline:
            raise TimeoutError
        if "body" in x and "stmt" in x:
            return self.statement(x, s, jumps)
        if "if" in x:
            return self.decide(x, s, jumps)
        if "perform" in x:
            return self.perform(x, s, jumps)
        if "goto" in x:
            return self.goto(x, s, jumps)
        if "leave" in x:
            self.ended.append(s.guard)
            return None
        if "search" in x:
            return self.search(x, s, jumps)
        return self.act(lambda t: self.simple(x, t, jumps), x, s)

    def act(self, fn, x, s):
        """A statement that changes storage and goes on.  When it needs a
        number that is not known it is done for each it can be."""
        try:
            return fn(s)
        except Split as e:
            out = None
            rest = s.guard
            for v in e.cases:
                here = T.equal(e.node, v)
                g = T.both(s.guard, here)
                rest = T.both(rest, T.inv(here))
                if g is False:
                    continue
                t = s.fork(g)
                t.known = {**s.known, e.node.id: v}
                t = self.act(fn, x, t)
                if t is not None:
                    t.known = s.known
                    out = join(out, t)
            if rest is not False and not e.whole:
                self.out_of_table(rest)
            return out
        except Unsupported as e:
            self.give_up(s, f"line {self.line}: {e}")
            return None

    def condition(self, x, s):
        """A condition as one truth value"""
        try:
            return self.cond(x, s)
        except Split as e:
            r = False
            for v in e.cases:
                t = State(s.guard, s.mem, {**s.known, e.node.id: v},
                          wrote=s.wrote)
                r = T.either(r, T.both(T.equal(e.node, v),
                                       self.condition(x, t)))
            return r

    def decision(self, n, x, s):
        """Both ways out of a condition: (state if true, state if false)"""
        try:
            c = self.condition(x, s)
        except Unsupported as e:
            self.give_up(s, f"line {self.line}: {e}")
            return None, None
        if n is not None and n >= 0:
            self.trail.append((n, c, s.guard))
        yes, no = T.both(s.guard, c), T.both(s.guard, T.inv(c))
        if no is False:
            return s, None
        if yes is False:
            return None, s
        yes, no = s.fork(yes), s.fork(no)
        self.learn(x, yes, True)
        self.learn(x, no, False)
        return yes, no

    def learn(self, x, s, held):
        """An item that was found equal to a text is that text from here
        on: what follows does not depend on how it came to be."""
        if not isinstance(x, dict):
            return
        if "not" in x:
            self.learn(x["not"], s, not held)
        elif "and" in x and held or "or" in x and not held:
            for y in x.get("and") or x["or"]:
                self.learn(y, s, held)
        elif x.get("cmp") in ("=", "<>") and held == (x["cmp"] == "=") \
                and "f" in x["l"] and ("s" in x["r"] or "c" in x["r"]):
            try:
                base, off, size, attr = self.place(x["l"], s)
                o = self.operand(x["r"], s)
            except (Split, Unsupported):
                return
            if attr[0] not in (GROUP, ALNUM, ALNUM_EDITED) \
                    or len(o.bytes) > size:
                return
            s.write(base, off, (o.bytes * size)[:size] if o.all
                    else o.bytes + [32] * (size - len(o.bytes)))

    rounds = ROUNDS             # times any loop is run

    def decide(self, x, s, jumps):
        yes, no = self.decision(x["id"], x["if"], s)
        if yes is not None:
            yes = self.body(x["then"], yes, jumps)
        if no is not None:
            no = self.body(x["else"], no, jumps)
        return join(yes, no)

    # (What calls itself is a method or is let go of when it is done: a
    # function inside another that calls itself refers to itself, and all
    # that it knows, a whole run's terms, would be there until the next
    # full collection of garbage, which is a rare thing: witgen's
    # collect_seldom().)

    def whens(self, items, s, jumps):
        """SEARCH: (what found something and did it, the rest)"""
        out = None
        for w in items:
            if s is None or "if" not in w:
                break
            yes, s = self.decision(w["id"], w["if"], s)
            if yes is not None:
                out = join(out, self.body(w["then"], yes, jumps))
            if s is not None and w["else"]:
                more, s = self.whens(w["else"], s, jumps)
                out = join(out, more)
        return out, s

    def less(self, c):
        """SEARCH ALL: is the entry looked at before the one wanted?"""
        if "and" in c:
            first, *rest = c["and"]
            return self.either_way(first, self.less(first), self.less(
                {"and": rest} if len(rest) > 1 else rest[0]))
        return lambda t: self.condition({**c, "cmp": "<"}, t)

    def halves(self, x, w, put, head, tail, s, jumps):
        """SEARCH ALL, between two entries"""
        if s is None:
            return None
        if head >= tail - 1:
            return self.body(x["at_end"], s, jumps)
        at = (head + tail) // 2
        s = self.act(put(lambda v: at), x, s)
        found, s = self.whens([w], s, jumps)
        if s is None:
            return found
        try:
            c = self.less(w["if"])(s)
        except (Unsupported, KeyError) as e:
            self.give_up(s, f"line {self.line}: SEARCH ALL: {e}")
            return found
        for way, h, t in ((c, at, tail), (T.inv(c), head, at)):
            g = T.both(s.guard, way)
            if g is not False:
                found = join(found, self.halves(x, w, put, h, t, s.fork(g),
                                                jumps))
        return found

    def search(self, x, s, jumps):
        """SEARCH and SEARCH ALL, looking at the same entries in the same
        order as the compiled program"""
        idx = x["index"]
        if idx is None or "f" not in idx:
            self.give_up(s, "SEARCH without an index")
            return None

        def put(v):
            def do(t):
                base, off, size, attr = self.place(idx, t)
                t.write(base, off, self.put_number(
                    v(self.value(self.operand(idx, t), t)[0]), 0, attr,
                    t.read(base, off, size)))
                return t
            return do
        if x["search"] == "serial":
            out, past = None, {"cmp": ">", "l": idx,
                               "r": x["depending"] or {"i": x["max"]}}
            for _ in range(x["max"] + 2):
                yes, s = self.decision(None, past, s)
                if yes is not None:
                    out = join(out, self.body(x["at_end"], yes, jumps))
                if s is None:
                    return out
                found, s = self.whens(x["whens"], s, jumps)
                out = join(out, found)
                if s is not None:
                    s = self.act(put(lambda v: T.math("+", v, 1)), x, s)
                if s is not None and x["varying"]:
                    s = self.act(lambda t: self.move(idx, x["varying"], t), x, s)
                if s is None:
                    return out
            # (it began below the first entry, if that can be)
            self.out_of_table(s.guard)
            return out

        w, = [{**w, "id": x["id"]} for w in x["whens"] if "if" in w]
        n = x["max"]
        if x["depending"]:
            v = self.value(self.operand(x["depending"], s), s)[0]
            if not known(v):
                self.give_up(s, "SEARCH ALL of a table of unknown length")
                return None
            n = v
        return self.halves(x, w, put, 0, n + 1, s, jumps)

    def either_way(self, first, a, b):
        """a, or b where the first condition holds"""
        return lambda t: (lambda c: T.either(
            T.both(c, b(t)), T.both(T.inv(c), a(t))))(self.condition(first, t))

    def settle(self, s):
        """Storage with the choices made that the path has settled.  What a
        loop counts is known again when it goes round."""
        facts, done, pick = self.facts(s.guard), {}, T.pick

        def one(n):
            if type(n) is not N or n.op != "pick":
                return n
            r = done.get(n.id)
            if r is None:
                c, a, b = n.a
                v = settled(c, facts)
                r = done[n.id] = one(a) if v is True else \
                    one(b) if v is False else pick(c, one(a), one(b))
            return r
        for base, m in s.mem.items():
            new = [x if type(x) is int else one(x) for x in m]
            if any(x is not y for x, y in zip(new, m)):
                s.mem[base] = new
                s.mine.add(base)
        one = None                  # (it refers to itself: see search())

    def once(self, x, s, jumps):
        if "from" in x:
            return self.frame(self.p.at[x["from"]], x["thru"], s)
        s = self.body(x["body"], s, jumps)
        if x.get("cycle") is not None:
            for t in jumps.pop(x["cycle"], ()):
                s = join(s, t)
        return s

    def perform(self, x, s, jumps):
        kind = x["perform"]
        if kind == "once":
            s = self.once(x, s, jumps)
        elif kind == "until":
            v = x["varying"]
            if v and "name" in v[0]:
                s = self.act(lambda t: self.move(v[0]["init"], v[0]["name"], t),
                             x, s)
            s = self.until(x, v, 0, s, jumps)
        else:
            n = None
            if kind == "times":
                n = self.value(self.operand(x["times"], s), s)[0]
                if not known(n):
                    n = self.times_of(n, s)
                    if n is None:
                        return None
            i, out = 0, None
            while s is not None and (n is None or i < n):
                s = self.once(x, s, jumps)
                i += 1
                if s is not None and i > self.rounds:
                    self.give_up(s, f"line {self.line}: loop")
                    s = None
                if x.get("exit") is not None:
                    for t in jumps.pop(x["exit"], ()):
                        out = join(out, t)
            s = join(out, s)
        if x.get("exit") is not None:
            for t in jumps.pop(x["exit"], ()):
                s = join(s, t)
        return s

    def times_of(self, n, s):
        """PERFORM n TIMES with n not known: the count, or None"""
        self.give_up(s, "PERFORM TIMES of an input")
        return None

    def until(self, x, varying, k, s, jumps):
        """Level k of PERFORM VARYING ... AFTER ..."""
        if k == len(varying):
            return self.once(x, s, jumps)
        v, out, n, unsure = varying[k], None, 0, 0
        nxt = varying[k + 1] if k + 1 < len(varying) else None
        while s is not None:
            if nxt and "name" in nxt:
                s = self.act(lambda t: self.move(nxt["init"], nxt["name"], t),
                             x, s)
                if s is None:
                    break
            if x["after"]:
                s = self.until(x, varying, k + 1, s, jumps)
                if s is None:
                    break
            yes, s = self.decision(v["id"], v["until"], s)
            out = join(out, yes)
            if s is None:
                break
            n += 1
            if yes is not None:
                self.settle(s)
            if n > ASK and yes is not None and self.feasible \
                    and not self.feasible(s.guard):
                s = None        # no input makes it go round once more
                break
            open_ = type(s.guard) is N and yes is not None
            unsure += open_     # (those before it were as they were)
            if unsure > (2 if self.wide else
                         NESTED if self.inside and len(T._made) > MANY
                         else LOOPS) if open_ else n > self.rounds:
                out = join(out, self.wider(x, varying, k, s, jumps))
                break
            if not x["after"]:
                self.inside += open_
                s = self.until(x, varying, k + 1, s, jumps)
                self.inside -= open_
                if s is None:
                    break
            if "step" in v:
                s = self.body(v["step"], s, jumps)
        return out

    def round(self, x, varying, k, s, jumps):
        """One round of a loop, from its condition (or from the body, when
        that comes first) back to the same place: (what has left it, what
        goes on)"""
        v = varying[k]
        nxt = varying[k + 1] if k + 1 < len(varying) else None

        def inner(s):
            if s is not None and nxt and "name" in nxt:
                s = self.act(lambda t: self.move(nxt["init"], nxt["name"], t),
                             x, s)
            return s if s is None else self.until(x, varying, k + 1, s, jumps)
        if x["after"]:
            s = inner(s)
            if s is None:
                return None, None
        yes, s = self.decision(v["id"], v["until"], s)
        if not x["after"]:
            s = inner(s)
        if s is not None and "step" in v:
            s = self.body(v["step"], s, jumps)
        return yes, s

    def wider(self, x, varying, k, s, jumps):
        """All further rounds of a loop, as one: from a state in which
        every byte that a round can change is any of the values it is
        ever given, or any byte at all when they are not a few.  What is
        not possible from there is not possible after any number of rounds.
        (The other way round it proves nothing: the state may be one that
        never comes about.  So such paths count as `beyond`, and no inputs
        are taken from them.)"""
        if self.any_byte is None or self.wide > 2:
            self.give_up(s, f"line {self.line}: loop")
            return None
        line = self.line
        self.widened.add(line)
        if self.before is None:
            self.before = len(self.trail)
        self.wide += 1
        changed = {}                # (root item, place) -> values, or None
        kept = (len(self.trail), len(self.ended), dict(self.unknown),
                self.missing, self.beyond, self.stuck, dict(self.left),
                {a: list(b) for a, b in jumps.items()}, self.astray_wide)
        for tries in range(WIDER):
            t = s.fork(s.guard)
            for (base, i), values in changed.items():
                t.write(base, i, [self.any_byte(values)])
            before = dict(t.mem)
            t.mine = set()
            out, t = self.round(x, varying, k, t, jumps)
            new = {}
            for base, m in () if t is None else t.mem.items():
                if m is before[base]:
                    continue
                for i, (p, q) in enumerate(zip(m, before[base])):
                    had = changed.get((base, i), ())
                    if p is q or had is None or known(p) and p == q:
                        continue
                    a, b = leaves(p), leaves(q)
                    both = None if a is None or b is None else a | b
                    if both is None or not both <= set(had):
                        # (one more value each time: something counts)
                        new[base, i] = both if both and len(both) <= 12 \
                            and tries < WIDER // 3 else None
            if not new:
                break
            changed.update(new)
            del self.trail[kept[0]:], self.ended[kept[1]:]
            self.unknown, self.left = dict(kept[2]), dict(kept[6])
            self.missing, self.beyond, self.stuck = kept[3:6]
            self.astray_wide = kept[8]
            jumps.clear()
            jumps.update({a: list(b) for a, b in kept[7].items()})
        else:
            self.give_up(s, f"line {line}: loop")
            out = None
        self.wide -= 1
        self.beyond = T.either(self.beyond, s.guard)
        return out

    def goto(self, x, s, jumps):
        if "on" not in x:
            jumps.setdefault(x["goto"][0], []).append(s)
            return None
        if ALTERED in x["on"]:
            n = s.read(ALTERED, self.p.alters[x["on"][ALTERED]], 1)[0]
        else:
            n = self.value(self.operand(x["on"], s), s)[0]
        for i, label in enumerate(x["goto"], 1):
            if s is None:
                break
            here = T.equal(n, i)
            g = T.both(s.guard, here)
            if g is False:
                continue
            rest = T.both(s.guard, T.inv(here))
            t = s.fork(g)
            f = x["on"].get("f")
            if f is not None and self.p.fields[f]["name"] == HANDLE:
                t.jumped = t.jumped if i not in self.p.handles.abend else True
            jumps.setdefault(label, []).append(t)
            s = None if rest is False else s.fork(rest)
        return s

    # ----------------------------------------------------- statements

    def statement(self, x, s, jumps):
        self.line = x["line"]
        b = x["body"]
        if x.get("file"):
            return self.file(x, s, jumps)
        if b and b[-1].get("do") == "cob_stop_run":
            self.ended.append(s.guard)
            return None
        if b and all("do" in y for y in b) \
                and x["stmt"] not in ("DISPLAY", "CONTINUE"):
            s = self.act(lambda t: self.library(b, t), x, s)
        elif x["stmt"] != "DISPLAY":
            s = self.body(b, s, jumps)
        if s is not None and ("on" in x or "not_on" in x):
            # an exception that is not modelled: it does not happen
            if x.get("id", -1) >= 0:
                self.trail.append((x["id"], False, s.guard))
                self.unknown["exception"] = self.unknown.get("exception", 0) + 1
            s = self.body(x.get("not_on", []), s, jumps)
        return s

    def file(self, x, s, jumps):
        """A file statement: what it reports and, for a READ, the record
        come from outside; then AT END, INVALID KEY, INTO and the rest"""
        f, b = self.p.files[x["file"]], x["body"]
        do = b[-1] if b else {}
        if do.get("do") not in F.STATEMENTS or f["organization"] == "sort":
            self.give_up(s, f"{x['stmt']} of a sort file"
                         if f["organization"] == "sort" else f"{x['stmt']}")
            return None
        s = self.body(b[:-1], s, jumps)         # WRITE ... FROM
        if s is None:
            return None
        stmt, next_ = F.STATEMENTS[do["do"]]
        self.line = x["line"]
        try:
            s = self.outside(self, s, {
                "file": f, "stmt": stmt, "next": next_,
                "key": do["args"][1] if do["do"] == "cob_read" else None})
        except (Split, Unsupported) as e:
            self.give_up(s, f"line {self.line}: "
                         f"{'a subscript' if isinstance(e, Split) else e}")
            return None
        st = self.status
        good = T.eq(st[0], 48)
        # AT END: a status of 1x; INVALID KEY: 2x
        here = {5: 49, 7: 50}.get(x.get("handler"))
        exc = T.eq(st[0], here) if here else False
        if x.get("id", -1) >= 0:
            self.trail.append((x["id"], exc, s.guard))
        if x.get("only_not") or "on" not in x:
            exc = False
        bad = T.both(T.inv(good), T.inv(exc))
        simple = f["handler"] is None and f["status"] is not None
        if simple and "on" not in x and "into" not in x:
            return s
        out, parts = None, []
        for c in (good, exc, bad):
            g = T.both(s.guard, c)
            parts.append(None if g is False else s if g is s.guard
                         else s.fork(g))
        ok, at_end, wrong = parts
        if ok is not None:
            ok = self.body(x.get("into", []), ok, jumps)
        if ok is not None:
            ok = self.body(x.get("not_on", []), ok, jumps)
        if at_end is not None:
            at_end = self.body(x["on"], at_end, jumps)
        if wrong is not None and f["handler"] is not None:
            # the USE procedure of the declaratives
            wrong = self.frame(self.p.at[f["handler"]], f["handler"], wrong)
        elif wrong is not None and f["status"] is None:
            # nobody looks at the error: the runtime ends the run
            self.ended.append(wrong.guard)
            wrong = None
        for t in (ok, at_end, wrong):
            out = join(out, t)
        return out

    def simple(self, x, s, jumps):
        if x.get("op") == "move":
            for to in x["to"]:
                s = self.move(x["from"], to, s)
            return s
        if x.get("op") in ("arith", "compute"):
            return self.compute(x, s)
        if x.get("op") == "assign":
            return self.move(x["from"], x["to"][0], s)
        if "init" in x:
            return self.initialize(x, s)
        if "alter" in x and self.p.altered:
            s.write(ALTERED, self.p.alters[x["alter"]],
                    [self.p.altered[x["alter"]].index(x["to"]) + 1])
            return s
        if "call" in x:
            return self.call(x, s, jumps)
        if "do" in x:
            return self.library([x], s)
        raise Unsupported(f"statement {str(x)[:60]}")

    # -- where things are

    def fixed(self, v, s, limit=None):
        """A number that has to be known"""
        if known(v):
            return v
        if v.id in s.known:
            return s.known[v.id]
        cases, stack, seen, whole = set(), [v], set(), True
        facts = None
        while stack:
            n = stack.pop()
            if known(n):
                cases.add(n)
            elif n.id in seen:
                continue
            elif n.op == "pick":
                seen.add(n.id)
                # the path may have settled which of the two it is
                if facts is None:
                    facts = self.facts(s.guard)
                c = settled(n.a[0], facts)
                if c is not False:
                    stack.append(n.a[1])
                if c is not True:
                    stack.append(n.a[2])
            else:
                cases = set(range(1, limit + 1)) if limit and limit <= 99 \
                    else None
                whole = False
                break
        if not cases or len(cases) > 99:
            raise Unsupported("a place or a length that can be anything")
        if whole and len(cases) == 1:
            return cases.pop()
        raise Split(v, sorted(cases), whole)

    def facts(self, guard):
        """What has to be true, and what false, on a path: id -> which"""
        if self.known_facts[0] is not guard:
            out, stack = {}, [(guard, True)]
            while stack:
                n, v = stack.pop()
                if type(n) is not N or n.id in out:
                    continue
                out[n.id] = v
                if n.op == "not":
                    stack.append((n.a[0], not v))
                elif n.op == ("and" if v else "or"):
                    stack += [(x, v) for x in n.a]
            self.known_facts = guard, out
        return self.known_facts[1]

    def place(self, x, s):
        """(root item, offset, size, attr) of a reference"""
        if "f" not in x and x.get("name", "").endswith(" Record"):
            f = self.p.files.get(x["name"][:-7])        # READ ... INTO
            if f and f["area"] is not None:
                return f["area"], 0, x["size"], (ALNUM, 0, 0, 0)
        if "f" not in x:
            raise Unsupported(f"item {x.get('name')}")
        f = self.p.fields[x["f"]]
        base, off, size = self.p.root[f["id"]], f["offset"], f["size"]
        attr = self.p.attrs[f["id"]]
        for sub, (stride, most) in zip(x.get("subs", []),
                                       self.p.tables[f["id"]]):
            i = self.fixed(self.value(self.operand(sub, s), s)[0], s, most)
            off += (i - 1) * stride
        if "subs" not in x and f.get("occurs") and f["parent"] is None:
            size *= f["occurs"]["max"]
        elif f.get("occurs") and "depending" in f["occurs"] \
                and "subs" not in x:
            size *= f["occurs"]["max"]
        if "off" in x:
            i = self.fixed(self.value(self.operand(x["off"], s), s)[0], s,
                           size)
            off += i - 1
            size -= i - 1
            if "len" in x:
                size = self.fixed(self.value(self.operand(x["len"], s), s)[0],
                                  s, size)
            attr = TEXT
        return base, off, size, attr

    def operand(self, x, s) -> Operand:
        if x is None:
            return None
        if "f" in x and "len" in x:
            o = self.up_to(x, s)
            if o is not None:
                return o
        if "f" in x or "x" in x:
            base, off, size, attr = self.place(x, s)
            return Operand(s.read(base, off, size), attr, bool(x.get("all")))
        if "s" in x:
            data = x["s"].encode("latin-1")
            return Operand(data, (ALL, 0, 0, CONSTANT) if x.get("all")
                           else (ALNUM, 0, 0, CONSTANT), bool(x.get("all")))
        if "n" in x:
            sign = {0: b"", 1: b"+", -1: b"-"}[x["sign"]]
            return Operand(sign + x["n"].encode(),
                           (DISPLAY, len(x["n"]), x["scale"], CONSTANT
                            | (SIGNED | SEPARATE | LEADING if sign else 0)))
        if "i" in x:
            return Operand(x["i"].to_bytes(8, "big", signed=True), NUMBER[0])
        if "c" in x and x["c"] in FIGURATIVE:
            return Operand(FIGURATIVE[x["c"]], (ALL, 0, 0, CONSTANT), True)
        if "fn" in x:
            return self.function(x, s)
        if "b" in x:
            v, scale = self.value_of(x, s)
            return self.numeral(v, scale)
        if "cast" in x:
            if x["cast"] == 6:
                return self.numeral(self.place(x["v"], s)[2], 0)
            if x["cast"] < 4:
                return self.operand(x["v"], s)
            # an address (ADDRESS OF an item, a program pointer): eight
            # bytes that nothing is known about.  No input says them, so
            # what is tested of them may go either way; where a run is
            # gone through again they are some address, not NULL.
            return Operand([self.any_byte() for _ in range(8)]
                           if self.any_byte is not None
                           else b"\x00\x00\x00\x01\x00\x00\x00\x00",
                           (GROUP, 8, 0, 0))
        raise Unsupported(f"operand {str(x)[:60]}")

    def up_to(self, x, s):
        """Part of an item whose length depends on inputs: its bytes up
        to there, and spaces"""
        n = self.value(self.operand(x["len"], s), s)[0]
        if known(n) or n.id in s.known:
            return None
        try:
            self.fixed(n, s)
        except Split:
            return None             # one of a few: each has its turn
        except Unsupported:
            pass
        rest = {k: v for k, v in x.items() if k != "len"}
        base, off, size, _ = self.place(rest, s)
        bad = T.either(T.less(n, 0), T.less(size, n))
        if bad is not False and not self.wide and self.feasible \
                and self.feasible(bad):
            # longer than the item: as a subscript outside its table.  (Not
            # in wider(): it does not know what kept a length in bounds.)
            wrong = T.both(s.guard, bad)
            if wrong is not False:
                self.out_of_table(wrong)
                s.guard = T.both(s.guard, T.inv(bad))
        size = min(size, LONGEST)
        out = [T.pick(T.less(i, n), b, 32)
               for i, b in enumerate(s.read(base, off, size))]
        return Operand(out, TEXT, length=n)

    def numeral(self, v, scale):
        if scale < 0:
            v, scale = T.math("*", v, 10 ** -scale), 0
        while scale > 9:
            v, scale = T.math("/", v, 10), scale - 1
        if known(v) and not -2 ** 63 <= v < 2 ** 63:
            raise Unsupported("number too large")
        return Operand([T.byte_of(v, k, 8) for k in range(7, -1, -1)],
                       NUMBER[scale])

    # -- numbers

    def value(self, o, s=None, arith=False):
        """(number, scale) of a numeric operand.  arith: as arithmetic
        takes it (cob_decimal_set_display), which is not in every case
        as a comparison does."""
        t, digits, scale, flags = o.attr[:4]
        b = o.bytes
        if o.all and len(b) == 1 and b[0] == 48:
            return 0, 0
        if t == DISPLAY:
            neg, punched = False, None
            if flags & SIGNED:
                if flags & SEPARATE:
                    c = b[0] if flags & LEADING else b[-1]
                    b = b[1:] if flags & LEADING else b[:-1]
                    neg = T.eq(c, 45)
                elif flags & LEADING:
                    neg, punched = T.is_negative(b[0]), 0
                else:
                    neg, punched = T.is_negative(b[-1]), len(b) - 1
            n = T.number(tuple(T.digit(x) for x in b))
            v = T.pick_i(neg, T.minus(n), n)
            if arith and b and punched != 0 and not (
                    known(b[0]) and b[0] not in (0, 255)):
                # an item that begins with HIGH-VALUE or LOW-VALUE is
                # more than any number of its size, or less: an item
                # nothing was moved to yet, or a record of zero bytes,
                # is such a one
                most = 10 ** len(b)
                v = T.pick_i(T.eq(b[0], 255), most,
                             T.pick_i(T.eq(b[0], 0), -most, v))
            return v, scale
        if t == PACKED:
            half = []
            for x in b:
                half += [T.high(x), T.low(x)]
            neg = False
            if flags & 0x100:
                pass
            else:
                last = half.pop()
                if flags & SIGNED:
                    neg = T.eq(last, 13)
            n = T.number(tuple(half))
            return T.pick_i(neg, T.minus(n), n), scale
        if t in (BINARY, COMP5):
            if not flags & SWAP and sys.byteorder == "little":
                b = b[::-1]
            return T.binary(bool(flags & SIGNED), tuple(b)), scale
        raise Unsupported(f"number of type {t:#x}")

    def value_of(self, x, s):
        """(number, scale) of an expression"""
        if "b" in x and x["b"] in "+-*/":
            (a, p), (b, q) = self.value_of(x["l"], s), self.value_of(x["r"], s)
            op = x["b"]
            if op == "*":
                return T.math("*", a, b), p + q
            if op == "/":
                # four more places than the operands have
                k = max(q - p, 0) + 4
                return T.math("/", T.math("*", a, 10 ** k), b), p + k - q
            m = max(p, q)
            return T.math(op, T.math("*", a, 10 ** (m - p)),
                          T.math("*", b, 10 ** (m - q))), m
        if "b" in x:
            raise Unsupported(f"operation {x['b']}")
        return self.value(self.operand(x, s), s, not self.as_int)

    as_int = False              # (compute(): the statement adds a whole number)

    def fits_int(self, x, s):
        """Is this what the compiler adds as a whole number (cb_fits_int:
        ADD and SUBTRACT of such a one, without GIVING or ROUNDED, read
        its digits by themselves, not as arithmetic does)?"""
        if "b" in x:
            return False
        o = self.operand(x, s)
        if o is None or not o.numeric and not o.attr[3] & CONSTANT:
            return False
        t, digits, scale = o.attr[:3]
        if scale > 0:
            return False
        if t in (BINARY, COMP5):
            return len(o.bytes) <= 4
        if t == PACKED:
            return digits < 10
        return len(o.bytes) < 10

    def exact(self, x, s):
        """Are all the operands of an expression known?"""
        if "b" in x:
            return self.exact(x["l"], s) and self.exact(x["r"], s)
        return self.operand(x, s).concrete

    def decimal(self, x, s):
        """An expression computed by the runtime"""
        if "b" in x:
            a, b = self.decimal(x["l"], s), self.decimal(x["r"], s)
            if x["b"] not in self.c.OPS:
                raise Unsupported(f"operation {x['b']}")
            return self.c.arith(x["b"], a, b)
        return self.c.load(self.operand(x, s).plain)

    def put_number(self, v, scale, attr, old):
        """The bytes of an item of this kind with this value"""
        t, digits, to, flags = attr[:4]
        if t not in (DISPLAY, PACKED, BINARY, COMP5):
            src = self.numeral(v, scale)
            return self.converted(src, attr, old)
        if to > scale:
            v = T.math("*", v, 10 ** (to - scale))
        elif to < scale:
            v = T.math("/", v, 10 ** (scale - to))
        neg = T.less(v, 0)
        if t == DISPLAY:
            if flags & SEPARATE or flags & LEADING:
                return self.converted(self.numeral(v, to), attr, old)
            out = [T.digit_char(T.digit_of(v, k))
                   for k in range(len(old) - 1, -1, -1)]
            if flags & SIGNED:
                out[-1] = T.sign_char(neg, T.digit_of(v, 0))
            return out
        if t == PACKED:
            if flags & 0x100:
                raise Unsupported("COMP-6")
            n = len(old) * 2 - 1
            half = [T.digit_of(v, k) if k < digits else 0
                    for k in range(n - 1, -1, -1)]
            half.append(T.pick(neg, 13, 12) if flags & SIGNED else 15)
            return [T.nibbles(half[i], half[i + 1])
                    for i in range(0, len(half), 2)]
        out = [T.byte_of(v, k, len(old)) for k in range(len(old) - 1, -1, -1)]
        return out if flags & SWAP or sys.byteorder == "big" else out[::-1]

    def compute(self, x, s):
        op = x.get("arith")
        for to, opt in zip(x["to"], x["opts"] or [None] * len(x["to"])):
            base, off, size, attr = self.place(to, s)
            old = s.read(base, off, size)
            opt = (opt or {}).get("i", 0)
            src = x["from"]
            if op:
                src = {"b": op, "l": to, "r": src}
            if all(map(known, old)) and self.exact(src, s):
                d = self.decimal(src, s)
                new = self.c.store(d, bytes(old), attr, opt)
            else:
                self.as_int = bool(op) and not opt \
                    and self.fits_int(x["from"], s)
                try:
                    v, scale = self.value_of(src, s)
                finally:
                    self.as_int = False
                if opt & 1 and scale > attr[2]:     # ROUNDED
                    half = 5 * 10 ** (scale - attr[2] - 1)
                    v = T.math("+", v, T.pick_i(T.less(v, 0), -half, half))
                new = self.put_number(v, scale, attr, old)
            s.write(base, off, new)
        return s

    # -- functions

    def function(self, x, s):
        name, args = x["fn"], x["args"]
        if name in ("CURRENT-DATE", "WHEN-COMPILED"):
            if self.clock is None:
                self.clock = self.c.function("CURRENT-DATE", [])
            o = Operand(*self.clock)
            return self.part(o, x, s)
        if name == "LENGTH" and args and "f" in (args[0] or {}) \
                or name == "BYTE-LENGTH" and "f" in (args[0] or {}):
            return self.numeral(self.place(args[0], s)[2], 0)
        if name == "RANDOM" and not args:
            # the next number of a sequence: no input says it
            raise Unsupported("FUNCTION RANDOM without a seed")
        ops = []
        for a in args:
            if a is None or a.get("c") == "null":
                ops.append(None)
            elif "i" in a:
                ops.append(a["i"])
            else:
                ops.append(self.operand(a, s))
        if all(o is None or isinstance(o, int) or o.concrete for o in ops):
            r = self.c.function(name, [o.plain if isinstance(o, Operand) else o
                                       for o in ops])
            return self.part(Operand(*r), x, s)
        o = ops[0]
        if name in ("UPPER-CASE", "LOWER-CASE"):
            fn = T.upper if name == "UPPER-CASE" else T.lower
            return self.part(Operand([fn(b) for b in o.bytes], TEXT,
                                     length=o.length), x, s)
        if name == "REVERSE" and o.length is None:
            return self.part(Operand(o.bytes[::-1], TEXT), x, s)
        if name == "TRIM" and o.length is None:
            return self.trim(o, ops[1] if len(ops) > 1 else 0)
        if name in ("LENGTH", "BYTE-LENGTH"):
            return self.numeral(len(o.bytes) if o.length is None
                                else o.length, 0)
        # only the runtime can tell: a number, kept with four decimals
        # when it can have any
        scale = 4 if name in ("NUMVAL", "NUMVAL-C", "NUMVAL-F") else 0
        if name not in ("NUMVAL", "NUMVAL-C", "TEST-NUMVAL", "TEST-NUMVAL-C",
                        "INTEGER-OF-DATE", "DATE-OF-INTEGER", "MOD", "INTEGER",
                        "INTEGER-OF-DAY", "DAY-OF-INTEGER", "ORD", "REM",
                        "INTEGER-PART", "ABS", "TEST-DATE-YYYYMMDD"):
            raise Unsupported(f"FUNCTION {name}")
        sizes = [(len(o.bytes), o.attr) if isinstance(o, Operand) else o
                 for o in ops]
        data = [b for o in ops if isinstance(o, Operand) for b in o.bytes]
        c = self.c

        def compute(d):
            at, given = 0, []
            for z in sizes:
                if isinstance(z, tuple):
                    given.append((d[at:at + z[0]], z[1]))
                    at += z[0]
                else:
                    given.append(z)
            return c.move(c.function(name, given), b"\0" * 8, NUMBER[scale])
        easy = formula = None
        if "NUMVAL" in name and len(o.bytes) <= 18 and o.length is None:
            # of text that is all digits: that number, or 0 for "valid"
            easy = all_digits
            formula = 0 if name.startswith("TEST") else T.math(
                "*", T.number(tuple(T.digit(b) for b in o.bytes)), 10 ** scale)
        if name in ("MOD", "REM") and len(ops) == 2:
            (a, p), (b, q) = (self.value(
                x if isinstance(x, Operand) else self.numeral(x, 0))
                for x in ops)
            if not p and not q and known(b) and b > 0:
                r = T.math("%", a, b)
                return self.numeral(r if name == "REM" else T.pick_i(
                    T.less(r, 0), T.math("+", r, b), r), 0)
        if name == "INTEGER-OF-DATE" and o.attr[0] == DISPLAY \
                and len(o.bytes) == 8:
            def easy(xs):
                return day_number([T.digit(b) for b in xs])[0]
            formula = day_number([T.digit(b) for b in o.bytes])[1]

        def back(r, _):
            """a text with this value"""
            v = int.from_bytes(r, "big", signed=True)
            t = f"{v // 10 ** scale}.{v % 10 ** scale:0{scale}d}" if scale \
                else str(v)
            t = t.rstrip("0").rstrip(".") if scale else t
            return t.encode().ljust(len(data)) if v >= 0 \
                and len(t) <= len(data) else None
        made = T.opaque(f"{name} {sizes}", data, 8, compute, easy,
                        back=back if name.startswith("NUMVAL") else None)
        if easy:
            made = [T.pick(easy(data), p, q) for p, q in
                    zip(self.numeral(formula, scale).bytes, made)]
        return Operand(made, NUMBER[scale])

    def part(self, o, x, s):
        if "off" in x:
            i = self.fixed(self.value(self.operand(x["off"], s), s)[0], s,
                           len(o.bytes))
            n = len(o.bytes) - i + 1
            if "len" in x:
                n = self.fixed(self.value(self.operand(x["len"], s), s)[0], s,
                               n)
            return Operand(o.bytes[i - 1:i - 1 + n], TEXT)
        return o

    def trim(self, o, how):
        """TRIM: the text moved to the left, spaces after it, and how
        long it is"""
        b = o.bytes
        if len(b) > 80:
            raise Unsupported("TRIM of a long text")
        space = [T.eq(x, 32) for x in b]
        if how != 2:
            # moved by one place while the first character is a space
            n = len(b)
            out = list(b)
            lead = True
            for k in range(n):
                lead = T.both(lead, space[k])
                if lead is False:
                    break
                if known(lead):
                    out = b[k + 1:] + [32] * (k + 1)
                else:
                    moved = b[k + 1:] + [32] * (k + 1)
                    out = [T.pick(lead, p, q) for p, q in zip(moved, out)]
            b = out
        length, rest = 0, True
        if how != 1:
            for k in range(len(b) - 1, -1, -1):
                here = T.both(rest, T.inv(T.eq(b[k], 32)))
                length = T.pick_i(here, k + 1, length)
                rest = T.both(rest, T.eq(b[k], 32))
        else:
            length = len(b)
        return Operand(b, TEXT, length=length)

    # -- MOVE

    def move(self, src, dst, s):
        base, off, size, attr = self.place(dst, s)
        if "b" in src:
            v, scale = self.value_of(src, s)
            old = s.read(base, off, size)
            s.write(base, off, self.put_number(v, scale, attr, old))
            return s
        o = self.operand(src, s)
        if o.numeric and o.length is None and tuple(o.attr) == tuple(attr) \
                and len(o.bytes) == size and "f" in src and "f" in dst \
                and "off" not in src and "off" not in dst:
            # (from a number to one of the same description cobc copies the
            # bytes: what is no digit stays what it is)
            s.write(base, off, list(o.bytes))
            return s
        old = s.read(base, off, size)
        s.write(base, off, self.converted(o, attr, old))
        return s

    def converted(self, o, attr, old):
        """The bytes an item of this kind and size gets from a MOVE"""
        size, t, st = len(old), attr[0], o.attr[0]
        c = self.c
        if size == 0:
            return []
        if o.concrete and (t != GROUP or st != GROUP):
            if o.all and len(o.bytes) == 1 and t in (GROUP, ALNUM):
                return o.bytes * size
            blank = bytes(x if known(x) else 48 for x in old)
            return list(c.move((bytes(o.bytes), o.attr if not o.all else
                                (ALL, 0, 0, CONSTANT)), blank, attr))
        text = (GROUP, ALNUM, ALNUM_EDITED, NUM_EDITED)
        if t == GROUP or st == GROUP or (t == ALNUM and st in text):
            b = o.bytes
            if attr[3] & JUSTIFIED and t == ALNUM and st != GROUP:
                return [32] * (size - len(b)) + b[max(len(b) - size, 0):]
            return (b + [32] * (size - len(b)))[:size]
        if o.numeric and t == ALNUM and o.attr[2] == 0 \
                and not attr[3] & JUSTIFIED:
            # its digits, without the sign, from the left
            v, _ = self.value(o)
            n = o.attr[1] or len(o.bytes)
            if st == DISPLAY and not o.attr[3] & SIGNED:
                b = o.bytes
            else:
                b = [T.digit_char(T.digit_of(v, k)) for k in range(n - 1, -1, -1)]
            return (b + [32] * (size - len(b)))[:size]
        if o.numeric and t in (DISPLAY, PACKED, BINARY, COMP5):
            v, scale = self.value(o)
            return self.put_number(v, scale, attr, old)

        # what is left is for the runtime: edited items, text to a number
        length = o.length
        n = len(o.bytes)
        data = o.bytes
        if length is not None:
            data = o.bytes + [T.byte_of(length, 0, 1)]
        src = o.attr

        def compute(d):
            b = d[:n] if length is None else d[:d[n]] or b" "
            return c.move((b, src), b"0" * size, attr)
        # text that is all digits is that number
        simple = st in (ALNUM, ALNUM_EDITED) and length is None \
            and t in (DISPLAY, PACKED, BINARY, COMP5) and n <= 18
        made = T.opaque(f"MOVE {src} {n} {length is None} {attr} {size}",
                        data, size, compute, all_digits if simple else None,
                        back=lambda r, _: c.move((r, attr), b"0" * n, src)
                        if length is None else None)
        if simple:
            v = T.number(tuple(T.digit(b) for b in data))
            digits = all_digits(data)
            made = [T.pick(digits, p, q) for p, q in
                    zip(self.put_number(v, 0, attr, old), made)]
        return made

    def initialize(self, x, s):
        if x["value"] or "off" in x["init"] or x["rep"] and "rep_for" not in x:
            raise Unsupported("INITIALIZE with VALUE")
        by = {}                     # REPLACING: category -> value
        for cat, v in zip(x.get("rep_for", ()), x["rep"]["v"] if x["rep"]
                          else ()):
            by.setdefault(cat, self.operand(v, s))
        f = self.p.fields[x["init"]["f"]]
        base, off, size, attr = self.place(x["init"], s)
        shift = off - f["offset"]
        skip = x["no_filler"]

        def each(f, shift, top):
            if not top and "redefines" in f:
                return
            n = 1
            if "occurs" in f and not (top and "subs" in x["init"]):
                n = f["occurs"]["max"]
            kids = self.p.children.get(f["id"], [])
            if f["name"] == "FILLER" and skip and not kids:
                return
            for i in range(n):
                at = shift + i * f["size"]
                if kids:
                    for k in kids:
                        each(k, at, False)
                else:
                    a = self.p.attrs[f["id"]]
                    if by:
                        # (the numbers are cobc's, enum cb_category)
                        cat = 8 if a[0] & 0x10 else 9 if a[0] == NUM_EDITED \
                            else 3 if a[0] == ALNUM_EDITED else \
                            1 if f.get("type") == "alphabetic" else 2
                        if cat in by:
                            place = f["offset"] + at
                            s.write(base, place, self.converted(
                                by[cat], a, s.read(base, place, f["size"])))
                        if cat in by or not x["default"]:
                            continue
                    fig = b"0" if a[0] & 0x10 or a[0] == NUM_EDITED else b" "
                    s.write(base, f["offset"] + at, list(self.c.move(
                        (fig, (ALL, 0, 0, CONSTANT)), b"0" * f["size"], a)))
        each(f, shift, True)
        each = None                 # (it refers to itself: see search())
        return s

    # -- comparisons

    def cond(self, x, s):
        if x is True or x is False:
            return x
        if "not" in x:
            return T.inv(self.cond(x["not"], s))
        if "and" in x:
            a = self.cond(x["and"][0], s)
            return a if a is False else T.both(a, self.cond(x["and"][1], s))
        if "or" in x:
            a = self.cond(x["or"][0], s)
            return a if a is True else T.either(a, self.cond(x["or"][1], s))
        if "cmp" in x:
            return self.compare(x["cmp"], x["l"], x["r"], s, x.get("via"))
        if "test" in x:
            return self.test(x["test"], s)
        raise Unsupported(f"condition {str(x)[:60]}")

    @staticmethod
    def holds(op, c):
        return {"=": c == 0, "<>": c != 0, "<": c < 0, ">": c > 0,
                "<=": c <= 0, ">=": c >= 0}[op]

    def compare(self, op, l, r, s, via=None):
        if "b" in l or "b" in r:
            if self.exact(l, s) and self.exact(r, s):
                return self.holds(op, self.c.decimal_cmp(
                    self.decimal(l, s), self.decimal(r, s)))
            return self.numbers(op, self.value_of(l, s), self.value_of(r, s))
        a, b = self.operand(l, s), self.operand(r, s)
        if via == "cob_cmp_numdisp":
            # it takes the low half of each byte for a digit, as value()
            # does; cob_cmp does not
            return self.numbers(op, self.value(a), self.value(b))
        if a.concrete and b.concrete:
            return self.holds(op, self.c.cmp(
                (bytes(a.bytes), a.attr if not a.all else (ALL, 0, 0, CONSTANT)),
                (bytes(b.bytes), b.attr if not b.all else (ALL, 0, 0, CONSTANT))))
        zero = [o.all and o.bytes == [48] for o in (a, b)]
        if (a.numeric or zero[0]) and (b.numeric or zero[1]) \
                and (a.numeric or b.numeric):
            return self.numbers(op, self.value(a), self.value(b))
        x, y = self.characters(a), self.characters(b)
        n = max(1 if a.all else len(x), 1 if b.all else len(y))
        x = (x * (n // len(x) + 1))[:n] if a.all else x + [32] * (n - len(x))
        y = (y * (n // len(y) + 1))[:n] if b.all else y + [32] * (n - len(y))
        if op in ("=", "<>"):
            r = T.text_equal(x, y)
            return r if op == "=" else T.inv(r)
        if op in ("<", ">="):
            r = T.text_less(x, y)
            return r if op == "<" else T.inv(r)
        r = T.text_less(y, x)
        return r if op == ">" else T.inv(r)

    def characters(self, o):
        """An operand as the text it is compared as"""
        if not o.numeric or o.attr[0] == DISPLAY and not o.attr[3] & SIGNED:
            return o.bytes
        v, _ = self.value(o)
        n = o.attr[1] or len(o.bytes)
        return [T.digit_char(T.digit_of(v, k)) for k in range(n - 1, -1, -1)]

    def numbers(self, op, a, b):
        (x, p), (y, q) = a, b
        m = max(p, q)
        return T.compare_i(op, T.math("*", x, 10 ** (m - p)),
                           T.math("*", y, 10 ** (m - q)))

    def test(self, x, s):
        name = x.get("do")
        if name not in ("cob_is_numeric", "cob_is_alpha", "cob_is_upper",
                        "cob_is_lower"):
            raise Unsupported(f"condition {name}")
        o = self.operand(x["args"][0], s)
        if o.concrete:
            return self.c.test(name, o.plain)
        t, flags = o.attr[0], o.attr[3]
        if name == "cob_is_numeric":
            digit = ((48, 57),)
            if t in (BINARY, COMP5):
                return True
            if t == PACKED:
                return T.every(
                    T.within(T.high(b) if k % 2 == 0 else T.low(b), ok)
                    for b, *two in zip(o.bytes, *[iter(enumerate(
                        self.packed_digits(len(o.bytes), o.attr)))] * 2)
                    for k, ok in two)
            if t == DISPLAY and flags & SIGNED:
                if flags & (SEPARATE | LEADING):
                    raise Unsupported("NUMERIC of a separate sign")
                return T.both(
                    T.every(T.within(b, digit) for b in o.bytes[:-1]),
                    T.within(o.bytes[-1], ((48, 57), (0x70, 0x79))))
            return T.every(T.within(b, digit) for b in o.bytes)
        ok = {"cob_is_alpha": ((32, 32), (65, 90), (97, 122)),
              "cob_is_upper": ((32, 32), (65, 90)),
              "cob_is_lower": ((32, 32), (97, 122))}[name]
        return T.every(T.within(b, ok) for b in o.bytes)

    def packed_digits(self, n, attr):
        """What each half byte of a packed number can be for the runtime
        to call it numeric: [ranges]"""
        key = n, attr
        if key not in self.packed:
            def test(d):
                return self.c.test("cob_is_numeric", (bytes(d), attr))
            good = next(d for x in (12, 15, 13) if test(
                d := [0] * (n - 1) + [x]))
            out = []
            for k in range(2 * n):
                at, shift = k // 2, 0 if k % 2 else 4
                out.append(T.ranges_of([v for v in range(16) if test(
                    [(b & (0xF0 >> shift) | v << shift) if i == at else b
                     for i, b in enumerate(good)])]))
            self.packed[key] = out
        return self.packed[key]

    # -- STRING, INSPECT, DIVIDE ... REMAINDER and others

    WRITES = {"cob_string_init": (0, 1), "cob_inspect_init": (0,),
              "cob_inspect_init_converting": (0,), "cob_inspect_characters": (0,),
              "cob_inspect_all": (0,), "cob_inspect_leading": (0,),
              "cob_inspect_first": (0,), "cob_inspect_trailing": (0,),
              "cob_unstring_init": (1,), "cob_unstring_into": (0, 1, 2),
              "cob_unstring_tallying": (0,), "cob_div_quotient": (2,),
              "cob_div_remainder": (0,), "cob_set_int": (0,)}
    READ_ONLY = {"cob_string_delimited", "cob_string_append", "cob_string_finish",
                 "cob_inspect_start", "cob_inspect_before", "cob_inspect_after",
                 "cob_inspect_converting", "cob_inspect_finish",
                 "cob_unstring_delimited", "cob_unstring_finish"}
    NOTHING = {"cob_display", "cob_continue_after", "cob_nop",
               "cob_set_exception", "cob_check_numeric"}

    def library(self, calls, s):
        """Calls of the runtime that work on some items together."""
        calls = [x for x in calls if x["do"] not in self.NOTHING]
        if not calls:
            return s
        if calls[0]["do"] in A.CALLS:
            for x in calls:
                if x["do"] not in A.CALLS:
                    raise Unsupported(x["do"])
                source, k = A.CALLS[x["do"]]
                s = self.outside(self, s, {"accept": source, "to": x["args"][k]})
            return s
        if calls[0]["do"] == "cob_put_indirect_field":
            # MOVE of one value to several items
            self.held = self.operand(calls[0]["args"][0], s)
            calls = calls[1:]
        while calls and calls[0]["do"] == "cob_get_indirect_field":
            base, off, size, attr = self.place(calls.pop(0)["args"][0], s)
            s.write(base, off, self.converted(self.held, attr,
                                              s.read(base, off, size)))
        if not calls:
            return s
        for x in calls:
            if x["do"] not in self.WRITES and x["do"] not in self.READ_ONLY:
                raise Unsupported(x["do"])
        conv = [x for x in calls if x["do"] == "cob_inspect_converting"]
        if conv and len(calls) == len(conv) + 2:
            done = self.converting(calls[0]["args"][0], conv, s)
            if done is not None:
                return done
        done = self.divided(calls, s) or self.strung(calls, s) \
            or self.inspected(calls, s)
        if done:
            return done
        # the items they use: bytes in, bytes out
        arena, spots = [], {}
        plan, outs = [], []

        def spot(key, data):
            if key not in spots:
                spots[key] = (len(arena), len(data))
                arena.extend(data)
            return spots[key]

        for x in calls:
            args = []
            for i, a in enumerate(x["args"]):
                if a is None or a.get("c") == "null":
                    args.append(None)
                elif "i" in a:
                    args.append(a["i"])
                elif "f" in a and not ("len" in a and (
                        i not in self.WRITES.get(x["do"], ()))
                        and self.up_to(a, s) is not None):
                    base, off, size, attr = self.place(a, s)
                    at, n = spot((base, off, size), s.read(base, off, size))
                    args.append((at, n, attr, None))
                    if i in self.WRITES.get(x["do"], ()) \
                            and (base, off, size) not in outs:
                        outs.append((base, off, size))
                else:
                    o = self.operand(a, s)
                    ln = None
                    if o.length is not None:
                        ln = spot(("len", len(arena)),
                                  [T.byte_of(o.length, k, 2) for k in (1, 0)])[0]
                    at, n = spot(("tmp", len(arena)), o.bytes)
                    args.append((at, n, o.attr, ln))
            plan.append((x["do"], args))
        c = self.c
        out = [(spots[k], k) for k in outs]

        def compute(d):
            import ctypes
            from calc import _Field
            buf = ctypes.create_string_buffer(bytes(d) + b"\0", len(d) + 1)
            top = ctypes.addressof(buf)
            keep = []
            for name, args in plan:
                given = []
                for a in args:
                    if a is None or isinstance(a, int):
                        given.append(a)
                        continue
                    at, n, attr, ln = a
                    size = n if ln is None else max(min(
                        int.from_bytes(d[ln:ln + 2], "big", signed=True), n), 0)
                    f = _Field(size, top + at,
                               ctypes.pointer(c.attr(attr)))
                    keep.append(f)
                    given.append(f)
                if name == "cob_string_append" and given[0].size == 0:
                    continue
                c.do(name, *given)
            return b"".join(buf.raw[at:at + n] for (at, n), _ in out)

        made = T.opaque(json.dumps(plan), arena, sum(n for (_, n), _ in out),
                        compute, back=self.strung_from(plan, out))
        i = 0
        for (_, n), (base, off, size) in out:
            s.write(base, off, made[i:i + n])
            i += n
        return s

    @staticmethod
    def strung_from(plan, out):
        """For UNSTRING of a text with one delimiter: the text that puts
        these values in the items"""
        if [x for x, _ in plan[:2]] != ["cob_unstring_init",
                                        "cob_unstring_delimited"] \
                or plan[-1][0] != "cob_unstring_finish" or any(
                    x != "cob_unstring_into" for x, _ in plan[2:-1]):
            return None
        (at, size, _, ln), end = plan[0][1][0], plan[1][1][0]
        into = [a[0] for _, a in plan[2:-1]]
        where, i = {}, 0
        for (spot, n), _ in out:            # item in the arena -> in the result
            where[spot, n] = i
            i += n

        def back(r, now):
            by = now[end[0]:end[0] + end[1]]
            text = by.join(r[k:k + n].split(b"\0")[0].rstrip() for k, n in (
                (where[a[0], a[1]], a[1]) for a in into))
            if len(text) > size:
                return None
            data = bytearray(now)
            data[at:at + size] = text.ljust(size)
            if ln is not None:
                data[ln:ln + 2] = len(text).to_bytes(2, "big")
            return bytes(data)
        return back

    def divided(self, calls, s):
        """DIVIDE a BY b GIVING q REMAINDER r, of whole numbers"""
        if [x["do"] for x in calls] != ["cob_div_quotient", "cob_div_remainder"]:
            return None
        a, b, q, _ = calls[0]["args"]
        r = calls[1]["args"][0]
        x, y = self.operand(a, s), self.operand(b, s)
        if x.concrete and y.concrete:
            return None
        (x, p), (y, k) = self.value(x), self.value(y)
        spots = [self.place(z, s) for z in (q, r)]
        if p or k or any(z[3][2] for z in spots):
            return None
        stack = [y]
        while stack:            # the divisor: known, or one of a few
            n = stack.pop()
            if known(n):
                if not n:
                    return None
            elif n.op == "pick" and len(stack) < 20:
                stack += n.a[1:]
            else:
                return None
        for op, (base, off, size, attr) in zip("/%", spots):
            s.write(base, off, self.put_number(
                T.math(op, x, y), 0, attr, s.read(base, off, size)))
        return s

    def inspected(self, calls, s):
        """INSPECT TALLYING or REPLACING of single characters, in the
        whole item"""
        names = [x["do"] for x in calls]
        if names[0] != "cob_inspect_init" or names[-1] != "cob_inspect_finish":
            return None
        base, off, size, _ = self.place(calls[0]["args"][0], s)
        replacing = calls[0]["args"][1].get("i")
        data = s.read(base, off, size)
        if all(map(known, data)):
            return None
        taken, new, count = [False] * size, list(data), {}
        for x in calls[1:-1]:
            how = x["do"].removeprefix("cob_inspect_")
            if how == "start":
                continue
            if how not in ("all", "leading", "characters"):
                return None
            hits, run = [], True
            if how == "characters":
                hits = [T.inv(t) for t in taken]
            else:
                o = self.operand(x["args"][1], s)
                if len(o.bytes) != 1 or not o.concrete:
                    return None
                for b, t in zip(data, taken):
                    same = T.eq(b, o.bytes[0])
                    run = T.both(run, same) if how == "leading" else same
                    hits.append(T.both(T.inv(t), run))
            taken = [T.either(t, h) for t, h in zip(taken, hits)]
            if replacing:
                o = self.operand(x["args"][0], s)
                if len(o.bytes) != 1:
                    return None
                new = [T.pick(h, o.bytes[0], b) for h, b in zip(hits, new)]
            else:
                key = json.dumps(x["args"][0])
                n = count.get(key, (0, x["args"][0]))[0]
                for h in hits:
                    n = T.math("+", n, T.pick_i(h, 1, 0))
                count[key] = n, x["args"][0]
        if replacing:
            s.write(base, off, new)
        for n, tally in count.values():
            b, o, z, attr = self.place(tally, s)
            v, scale = self.value(self.operand(tally, s), s)
            if scale:
                return None
            s.write(b, o, self.put_number(T.math("+", v, n), 0, attr,
                                          s.read(b, o, z)))
        return s

    def strung(self, calls, s):
        """STRING of pieces whose lengths are known, DELIMITED BY SIZE"""
        if calls[0]["do"] != "cob_string_init" or calls[0]["args"][1]:
            return None
        base, off, size, _ = self.place(calls[0]["args"][0], s)
        out = []
        for x in calls[1:]:
            if x["do"] == "cob_string_delimited" and x["args"][0]:
                return None
            if x["do"] == "cob_string_append":
                o = self.operand(x["args"][0], s)
                if o.length is not None and not known(o.length):
                    return None
                out += o.bytes if o.length is None else o.bytes[:o.length]
        s.write(base, off, out[:size])
        return s

    def converting(self, var, conv, s):
        base, off, size, attr = self.place(var, s)
        data = s.read(base, off, size)
        for x in conv:
            a, b = (self.operand(y, s) for y in x["args"])
            if not a.concrete or not b.concrete:
                return None
            to = b.bytes * len(a.bytes) if b.all else b.bytes
            if len(to) < len(a.bytes):
                return None
            table, seen = {}, set()
            for p, q in zip(a.bytes, to):
                if p not in seen:
                    seen.add(p)
                    table.setdefault(q, []).append(p)
            if len(table) > 8:
                return None
            new = []
            for ch in data:
                r = ch
                for q, ps in table.items():
                    r = T.pick(T.within(ch, T.ranges_of(ps)), q, r) \
                        if len(table) > 1 else T.swap(ch, T.ranges_of(ps), q)
                new.append(r)
            data = new
        s.write(base, off, data)
        return s

    # -- CALL

    def called(self, x, s):
        """The name of the program a CALL is for"""
        if x["call"] and "s" in x["call"]:
            return x["call"]["s"].strip()
        o = self.operand(x["call"], s) if x["call"] else None
        return bytes(o.bytes).decode("latin-1").strip(" \0") \
            if o and o.concrete else ""

    def call(self, x, s, jumps):
        if self.p.ends and self.called(x, s) in self.p.ends:
            self.ended.append(s.guard)
            return None
        s = self.outside(self, s, x)
        if s is not None and "not_on" in x:
            s = self.body(x["not_on"], s, jumps)
        return s


def leaves(x):
    """The values a byte is one of; None: others than known ones"""
    out, stack, seen = set(), [x], set()
    while stack:
        n = stack.pop()
        if known(n):
            out.add(n)
        elif n.op != "pick" or len(seen) > 200:
            return None
        elif n.id not in seen:
            seen.add(n.id)
            stack += n.a[1:]
    return out


def all_digits(text):
    return T.every(T.within(b, ((48, 57),)) for b in text)


def day_number(d):
    """INTEGER-OF-DATE of eight digits: (is it a date, its number)"""
    y = T.math("-", T.number(tuple(d[:4])), 1601)
    month, day = T.number(tuple(d[4:6])), T.number(tuple(d[6:]))
    year = T.number(tuple(d[:4]))

    def divides(k):
        return T.equal(T.math("%", year, k), 0)
    leap = T.either(T.both(divides(4), T.inv(divides(100))), divides(400))
    ok, before, total = False, 0, 0
    for m, n in enumerate((31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31), 1):
        here = T.equal(month, m)
        last = T.pick_i(leap, 29, 28) if m == 2 else n
        ok = T.either(ok, T.both(here, T.inv(T.less(last, day))))
        before = T.pick_i(here, T.pick_i(leap, total + 1, total)
                          if m > 2 else total, before)
        total += n
    ok = T.both(T.both(ok, T.inv(T.less(day, 1))), T.inv(T.less(y, 0)))
    v = T.math("+", T.math("*", y, 365), T.math("+", before, day))
    v = T.math("+", v, T.math("/", y, 4))
    v = T.math("-", v, T.math("/", y, 100))
    return ok, T.math("+", v, T.math("/", y, 400))


def call_text(x):
    """Name, command text and arguments of an outbound CALL as they are
    in the code: ("CICS", "READ FILE() INTO() .", [(option, argument)])"""
    name = x["call"].get("s", "") if x["call"] else ""
    words, args = [], list(x["args"])
    if name in COMMANDS:
        while args and "s" in args[0]["v"]:
            words.append(args.pop(0)["v"]["s"])
            if words[-1].rstrip().endswith("."):
                break
    text = " ".join(words)
    names = [w[:-2] for w in text.split() if w.endswith("()")]
    names += [None] * (len(args) - len(names))
    return name, text, list(zip(names, args))


def only_read(verb, opt, options):
    """Is this option of a CICS command one that it only reads?"""
    return opt in READS and opt not in TOLD.get(verb, ()) \
        or verb == "INQUIRE" and opt == options[0] \
        or verb in ("HANDLE", "SEND", "RETURN", "XCTL", "ABEND", "WRITE",
                    "REWRITE") and opt not in ("RESP", "RESP2")


def returned_items(program, x, called=None):
    """Items an outbound CALL can change: [(option, field)].  called: the
    name of the program, when the code has an item there."""
    name, text, args = call_text(x)
    name = called or name
    out = []
    verb = text.split(" ")[0].rstrip("()") if text else ""
    for opt, a in args:
        v = a["v"]
        if a["by"] != "reference" or "f" not in v or "off" in v or "subs" in v:
            continue
        if name in FORMATTERS and len(out_ := args) > FORMATTERS[name] \
                and a is not out_[FORMATTERS[name]][1]:
            continue
        if program.fields[v["f"]]["name"] in ("DFHEIBLK", "DFHCOMMAREA"):
            continue            # passed on, as CICS has it
        if name == "CICS" and only_read(verb, opt, [o for o, _ in args]):
            continue
        out.append((opt, program.fields[v["f"]]))
    return out


# ------------------------------------------------------------ the solver

class Proposal:
    """Inputs that should take a decision one way"""
    def __init__(self, entry, calls):
        self.entry = entry          # root item -> bytes, for unknown ones
        self.calls = calls          # [(line, name, {field id: bytes})]
        self.full = None            # the same with more values given


def well_formed(roots, leave=()):
    """Conditions on input bytes: those used as digits are digits, the
    others characters one can read, or zero.  leave: numbers of those that
    have conditions already."""
    digits, packed, signs, other = set(), set(), set(), set()
    asked = {}                  # byte -> values the program compares it with
    for n in T.cone(roots):
        x = n.a[0] if n.a else None
        if n.op == "var":
            if n.a[0] not in leave:
                other.add(n)
        elif n.op == "binary":
            leave = {*leave, *(b.a[0] for b in n.a[1]
                               if type(b) is N and b.op == "var")}
        if n.op == "eq" and type(x) is N and x.op == "digit" \
                and known(n.a[1]) and n.a[1] == 13:
            signs.add(x.a[0])           # the half byte with the sign
        if n.op == "eq" and type(x) is N and x.op == "var" and known(n.a[1]):
            asked.setdefault(x, {0, *range(32, 127)}).add(n.a[1])
        if type(x) is not N or x.op != "var":
            continue
        if n.op == "digit":
            digits.add(x)
        elif n.op == "high":
            packed.add(x)
        elif n.op == "within" and n.a[1] == ((0x70, 0x79),):
            signs.add(x)
    out = []
    for x in sorted(digits | packed, key=lambda x: x.id):
        if x in packed:
            lo = T.low(x)
            out.append(T.both(T.lt(T.high(x), 10), T.either(
                T.eq(lo, 12), T.eq(lo, 13)) if x in signs else T.lt(lo, 10)))
        else:
            out.append(T.within(x, ((48, 57), (0x70, 0x79)) if x in signs
                                else ((48, 57),)))
    for x in sorted(other - digits - packed, key=lambda x: x.id):
        if x.a[0] not in leave:
            out.append(T.within(x, T.ranges_of(asked[x]) if x in asked
                                else ((0, 0), (32, 126))))
    return out


def typical(what, o):
    """Inputs worth knowing the results of, for a computation: texts of
    the usual shapes"""
    n = len(o.inputs)
    texts = []
    if what.startswith(("NUMVAL", "TEST-NUMVAL")):
        texts = ["", "0", "1", "12.50", "-1", "X", "9" * max(n - 3, 1) + ".99"]
    elif what.startswith("INTEGER-OF-DATE"):
        texts = ["19800115", "20000229", "19991231", "20991231", "00000000"]
    elif what.startswith("MOVE"):
        texts = ["", "0", "1", "X"]
    out = []
    for t in texts:
        data = t.encode().ljust(n, b" ")[:n]
        if all(type(x) is N or x == d for x, d in zip(o.inputs, data)):
            out.append(data)
    return out


class Fill:
    """Inputs that are all the same byte"""
    def __init__(self, byte):
        self.byte = byte

    def get(self, i, other=None):
        return self.byte


class Solver:
    """All paths of a program with every input unknown."""

    def __init__(self, program: Program, start: dict, *, unknown=(),
                 buffer=None, bufsize=2000, log=print, seconds=120):
        """start: root item -> bytes at the program's start.  unknown:
        fields that are inputs.  buffer: the item the communication area
        is in."""
        try:
            import z3
        except ImportError:
            sys.path.append(str(Z3_HERE))
            import z3
        self.z3 = z3
        T.reset()
        self.p, self.log = program, log
        self.vars = []              # what each input byte is
        self.limits = {}            # input byte -> conditions on it
        self.prefers = {}           # ... that are dropped when they cannot be
        self.defaults = {}          # what a run gives a byte nobody asks about
        self.records = []           # (guard, line, name, {field: node list})
        self.samples = {}
        self.unknown = list(unknown)
        mem = {r: list(b) for r, b in start.items()}
        for f in unknown:
            bs = self.fresh(("entry", f["id"]), f["size"])
            mem[program.root[f["id"]]][f["offset"]:f["offset"] + f["size"]] = bs
            if f["name"] == "EIBCALEN":
                n = T.binary(True, tuple(bs))
                self.limit(bs, T.both(T.inv(T.less(n, 0)),
                                      T.inv(T.less(bufsize, n))))
        self._whole = None          # see whole()
        self.tries = 0
        self.sure = set()
        self.buffer = None
        if buffer is not None:
            size = max(program.sizes[buffer["id"]], bufsize)
            self.buffer = self.fresh(("buffer", buffer["id"]), bufsize)
            mem[buffer["id"]] = self.buffer + [0] * (size - bufsize)
        self.handle = program.by_name.get(HANDLE)
        self._near = {}             # condition -> can it be true?
        self._unsure = 0            # ... not found out in time, how often
        self._conv = None
        self.m = Machine(program, mem, outside=self.outside,
                         feasible=self.feasible, any_byte=self.any_byte,
                         deadline=time.time() + seconds)

    def fresh(self, what, size):
        out = []
        for i in range(size):
            out.append(T.var(len(self.vars)))
            self.vars.append((what, i))
        return out

    def any_byte(self, values=None):
        """A byte nothing is known about, or that it is one of these"""
        x, = self.fresh("any", 1)
        if values is None:
            return x
        *rest, out = sorted(values)
        for k, v in enumerate(rest):
            out = T.pick(T.eq(x, k), v, out)
        return out

    def limit(self, bs, cond):
        for b in bs:
            self.limits.setdefault(b.a[0], []).append(cond)

    def file(self, m, s, x):
        """A file statement: any status it can give, and any record.  A
        record read by its key has the key that was asked for."""
        f, k = x["file"], len(self.records)
        given = {}
        st = given["status"] = self.fresh((k, "status"), 2)
        usual = F.statuses(x["stmt"], x["next"], f["organization"],
                           f.get("asks_key"))
        plain = T.some(T.both(T.eq(st[0], ord(v[0])), T.eq(st[1], ord(v[1])))
                       for v in usual)
        self.limit(st, T.either(plain, T.eq(st[0], 57)))
        self.prefer(st, T.either(T.inv(T.eq(st[0], 57)),
                                 T.within(st[1], ((48, 57),))))
        for b, v in zip(st, F.usual(x["stmt"], x["next"])):
            self.defaults[b.a[0]] = ord(v)
        good = T.eq(st[0], 48)
        if x["stmt"] == "READ" and f["area"] is not None:
            base = f["area"]
            size = min(f["max"], self.p.sizes[base]) or self.p.sizes[base]
            new, old = self.fresh((k, base), size), s.read(base, 0, size)
            if x["key"]:
                try:
                    at, off, n, _ = m.place(x["key"], s)
                except Unsupported:
                    at = None
                if at == base:
                    new[off:off + n] = old[off:off + n]
            given[base] = new
            s.write(base, 0, [T.pick(good, p, q) for p, q in zip(new, old)])
            d = f["depending"]
            if d is not None:
                g = self.p.fields[d["f"]]
                n = self.fresh((k, g["id"]), g["size"])
                v = m.value(Operand(n, self.p.attrs[g["id"]]))[0]
                self.limit(n, T.both(T.inv(T.less(v, f["min"])),
                                     T.inv(T.less(f["max"], v))))
                given[g["id"]] = n
                at, off, size, _ = m.place(d, s)
                s.write(at, off, [T.pick(good, p, q) for p, q in
                                  zip(n, s.read(at, off, size))])
        if f["status"] is not None:
            at, off, size, _ = m.place(f["status"], s)
            s.write(at, off, st[:size])
        m.status = st
        self.records.append((s.guard, m.line, f["name"], x["stmt"], given))
        return s

    def accept(self, m, s, x):
        """ACCEPT: any date or time there is, any text from elsewhere."""
        source, to, k = x["accept"], x["to"], len(self.records)
        try:
            at, off, size, attr = m.place(to, s)
        except Unsupported:
            at = None
        given = {}
        self.records.append((s.guard, m.line, "ACCEPT", source, given))
        if source in A.CLOCK:
            text = A.now(source)
            new = given["value"] = self.fresh((k, "value"), len(text))
            for b, c in zip(new, text):
                self.defaults[b.a[0]] = ord(c)
            self.limit(new, self.on_the_clock(m, source, new))
            o = Operand(new, (DISPLAY, len(text), 0, 0))
        elif at is None:
            o = None
        elif "off" in to or "subs" in to:
            new = given["hex"] = self.fresh((k, "hex"), size)
        else:
            new = given[to["f"]] = self.fresh((k, to["f"]), size)
        if at is None:
            raise Unsupported("ACCEPT of an item that is not known")
        s.write(at, off, m.converted(o, attr, s.read(at, off, size))
                if source in A.CLOCK else new)
        return s

    @staticmethod
    def on_the_clock(m, source, bs):
        """Are these digits a date, or a time?"""
        def n(i, j):
            return m.value(Operand(bs[i:j], (DISPLAY, j - i, 0, 0)))[0]

        def between(v, low, high):
            return T.both(T.inv(T.less(v, low)), T.inv(T.less(high, v)))
        ok = T.every(T.within(b, ((48, 57),)) for b in bs)
        if source == "DAY-OF-WEEK":
            return T.both(ok, between(n(0, 1), 1, 7))
        if source == "TIME":
            return T.every((ok, between(n(0, 2), 0, 23), between(n(2, 4), 0, 59),
                            between(n(4, 6), 0, 59)))
        y = 4 if "YYYY" in source else 2
        if y == 4:
            ok = T.both(ok, between(n(0, 4), 1970, 2099))
        year = n(0, y)
        leap = T.equal(T.math("*", T.math("/", year, 4), 4), year)
        if source.startswith("DAY"):
            day = n(y, y + 3)
            return T.every((ok, between(day, 1, 366),
                            T.either(leap, T.less(day, 366))))
        month, day = n(y, y + 2), n(y + 2, y + 4)
        return T.every((
            ok, between(month, 1, 12), between(day, 1, 31),
            T.either(T.less(day, 31), T.some(
                T.equal(month, v) for v in (1, 3, 5, 7, 8, 10, 12))),
            T.either(T.less(day, 30), T.inv(T.equal(month, 2))),
            T.some((T.less(day, 29), T.inv(T.equal(month, 2)), leap))))

    def outside(self, m, s, x):
        if "file" in x:
            return self.file(m, s, x)
        if "accept" in x:
            return self.accept(m, s, x)
        name, text, _ = call_text(x)
        if not name and x["call"]:          # CALL of the name in an item
            o = m.operand(x["call"], s)
            name = bytes(o.bytes).decode("latin-1").strip(" \0") \
                if o.concrete else ""
        given = {}
        k = len(self.records)
        for opt, f in returned_items(self.p, x, name):
            bs = self.fresh((k, f["id"]), f["size"])
            self.sensible(opt, f, bs, text)
            if opt == "RESP" and f["size"] == 4:
                self.limit(bs, T.both(T.every(T.eq(b, 0) for b in bs[:3]),
                                      T.inv(T.lt(128, bs[3]))))
            given[f["id"]] = bs
        self.no_more(name, text, x["args"], given)
        if name == "CICS":
            # every command leaves its response in the interface block too
            resp = next((given[f["id"]] for opt, f in returned_items(self.p, x)
                         if opt == "RESP" and f["size"] == 4), None)
            f = self.p.by_name.get("EIBRESP")
            if f and f["storage"] == "LINKAGE" and f["id"] not in given:
                if resp is None:
                    resp = self.fresh((k, f["id"]), 4)
                    self.limit(resp, T.both(
                        T.every(T.eq(b, 0) for b in resp[:3]),
                        T.inv(T.lt(128, resp[3]))))
                given[f["id"]] = resp
        if name == "CICS" and self.handle is not None \
                and self.labels and text.split(" ")[0] != "HANDLE":
            bs = self.fresh((k, self.handle["id"]), 2)
            can = self.p.handles.after(text)
            self.limit(bs, T.both(T.eq(bs[0], 0), T.some(
                T.eq(bs[1], n) for n in {0, *can})))
            given[self.handle["id"]] = bs
            # an abend while one is being handled ends the program in
            # CICS: a label is taken once
            f = self.handle
            s.write(self.p.root[f["id"]], f["offset"],
                    [T.pick(T.both(s.jumped, T.some(
                        T.eq(bs[1], n) for n in self.p.handles.abend)), 0, b)
                     for b in bs])
        if name == "CICS" and HANDLES_AGAIN.match(text):
            s.jumped = False
        for fid, bs in given.items():
            f = self.p.fields[fid]
            if f is self.handle:
                continue
            s.write(self.p.root[fid], f["offset"], bs)
        rc = self.p.return_code
        if rc is not None:
            # every CALL sets RETURN-CODE; for a command it is 0
            bs = [0] * rc["size"]
            if name not in COMMANDS:
                low = self.fresh((k, "return_code"), 1)
                bs[-1 if self.p.attrs[rc["id"]][3] & SWAP else 0] = low[0]
                given["return_code"] = low
            s.write(self.p.root[rc["id"]], rc["offset"], bs)
        self.records.append((s.guard, m.line, name, text, given))
        return s

    def no_more(self, name, text, args, given):
        """What nobody asks about in a call for the next message, row or
        segment is as in witgen.NO_MORE; and the result of MQ calls is 0,
        1 or 2."""
        told = {}
        if name[:2] == "MQ" and len(args) > 2:
            code, reason = (a["v"].get("f") for a in args[-2:])
            if code in given and len(given[code]) == 4:
                bs = given[code]
                f = self.p.fields[code]
                self.prefer(bs, T.some(T.every(
                    T.eq(b, c) for b, c in zip(bs, bytes_of(self.p, f, v)))
                    for v in "012"))
                if name == "MQGET":
                    told = {code: "2", reason: "2033"}
                    self.message_fits(args, bs, given)
        f = self.p.by_name.get("SQLCODE")
        if f and name == "SQL" and text.startswith("FETCH "):
            told = {f["id"]: "100"}
        for fid, v in told.items():
            f = self.p.fields[fid]
            for top, bs in given.items():
                if type(top) is str or self.p.root[top] != self.p.root[fid]:
                    continue
                at = f["offset"] - self.p.fields[top]["offset"]
                for b, c in zip(bs[at:at + f["size"]] if at >= 0 else (),
                                bytes_of(self.p, f, v)):
                    if type(b) is N and b.op == "var":
                        self.defaults[b.a[0]] = c

    def message_fits(self, args, code, given):
        """MQGET that worked: the message is no longer than the buffer"""
        buffer, length = (a["v"].get("f") for a in args[5:7]) \
            if len(args) == 9 else (None, None)
        if buffer is not None and length in given and len(given[length]) == 4:
            n = self.m.value(Operand(given[length], self.p.attrs[length]))[0]
            self.limit([*given[length], *code], T.both(
                T.inv(T.less(n, 0)), T.either(
                    T.inv(T.every(T.eq(b, 0) for b in code)),
                    T.inv(T.less(self.p.fields[buffer]["size"], n)))))

    def sensible(self, opt, f, bs, text=""):
        """What a returned item is like: hard limits, and what is asked
        for first (self.prefer)"""
        def number(g):
            part = bs[g["offset"] - f["offset"]:][:g["size"]]
            if not self.p.attrs[g["id"]][3] & SWAP and sys.byteorder == "little":
                part = part[::-1]
            return part, T.binary(True, tuple(part))
        verb = text.split(" ")[0]
        for g in (f, *self.p.below(f)):
            if g.get("occurs"):
                continue
            if opt == "DIB" and g["name"] == "DIBSTAT" and g["size"] == 2:
                # two characters, blank or a status code
                part = bs[g["offset"] - f["offset"]:][:2]
                self.limit(part, T.either(
                    T.every(T.eq(b, 32) for b in part),
                    T.every(T.within(b, ((48, 57), (65, 90))) for b in part)))
                self.prefer(part, T.some(
                    T.every(T.eq(b, ord(c)) for b, c in zip(part, v))
                    for v in ("  ", *dli.statuses(verb))))
                # (nobody says: no more, as in witgen)
                for b, c in zip(part, {"GN": "GB", "GNP": "GE"}.get(verb, "  ")):
                    self.defaults[b.a[0]] = ord(c)
            if opt in ("SQLCA", "SQLCODE") and g["name"] == "SQLCODE" \
                    and g["size"] == 4:
                part, n = number(g)
                self.limit(part, T.both(T.less(-100000, n), T.less(n, 1000)))
                self.prefer(part, T.some(T.equal(n, c) for c in SQLCODES))
            elif opt == "IND" and g["size"] == 2:
                part, n = number(g)
                self.prefer(part, T.either(T.equal(n, 0), T.equal(n, -1)))
            elif opt == "INTO" and g["level"] == 49 and g["size"] == 2 \
                    and self.p.attrs[g["id"]][0] in (BINARY, COMP5):
                # VARCHAR: the length, and the text after it
                part, n = number(g)
                text = [h["size"] for h in self.p.fields
                        if h["parent"] == g["parent"] and h["id"] != g["id"]]
                self.limit(part, T.both(T.inv(T.less(n, 0)), T.inv(
                    T.less(sum(text), n))))

    def prefer(self, bs, cond):
        for b in bs:
            self.prefers.setdefault(b.a[0], []).append(cond)

    @property
    def labels(self):
        """How many places a HANDLE command can send the program to"""
        if not hasattr(self, "_labels"):
            most = 0

            def walk(x):
                nonlocal most
                if isinstance(x, dict):
                    on = x.get("on")
                    if "goto" in x and isinstance(on, dict) and self.handle \
                            and on.get("f") == self.handle["id"]:
                        most = max(most, len(x["goto"]))
                    for v in x.values():
                        walk(v)
                elif isinstance(x, list):
                    for v in x:
                        walk(v)
            walk(self.p.code)
            self._labels = most
        return self._labels

    def explore(self):
        t0 = time.time()
        self.m.run()
        self.ways = {}
        self.sure = set()           # those that are no wider() ones
        for k, (n, c, g) in enumerate(self.m.trail):
            for want in (True, False):
                x = T.both(g, c if want else T.inv(c))
                if x is not False:
                    self.ways.setdefault((n, want), []).append(x)
                    if self.m.before is None or k < self.m.before:
                        self.sure.add(x.id if type(x) is N else x)
        self.log(f"solver: {self.m.steps} statements, {len(self.m.trail)} "
                 f"decisions taken in, {len(self.vars)} input bytes, "
                 f"{len(T._made)} terms, {len(T.Opaque.made)} computations "
                 f"in {time.time() - t0:.1f}s")
        for why, n in sorted(self.m.unknown.items(), key=lambda x: -x[1])[:12]:
            self.log(f"solver:    not followed: {why} ({n})")
        return self

    def feasible(self, cond):
        """Can it be true?  Asked quickly: yes, if that is not decided."""
        if known(cond):
            return cond
        got = self._near.get(cond.id)
        if got is None:
            z3 = self.z3
            if self._conv is None:
                self._conv = T.ToZ3(z3, T.workspace(z3))
            conv = self._conv
            roots = [cond]
            for i in {n.a[0] for n in T.cone(roots) if n.op == "var"}:
                roots += self.limits.get(i, [])
            # most loops go on when every byte is a zero, or a space: a
            # file has another record
            if any(all(v[x.id] if type(x) is N else x for x in roots)
                   for v in (T.value(roots, Fill(b)) for b in (48, 32, 0))):
                self._near[cond.id] = True
                return True
            if self._unsure > 1:
                return True         # it takes too long to find out
            q = z3.SolverFor("QF_BV", ctx=conv.ctx)
            q.set("timeout", 3000)
            q.add(*conv.add(roots))
            r = q.check()
            self._unsure += r == z3.unknown
            got = self._near[cond.id] = r != z3.unsat
        return got

    def whole(self, seconds=120):
        """Were all paths followed?  "all"; "loops": all but further
        rounds of a loop; "outside": all but what a subscript outside its
        table leads to; or "no".  What was given up does not count when no
        input leads there.  "time": not found out."""
        if self._whole is None:
            late = []

            def none(cond):
                if cond is False:
                    return True
                why = self.search([cond], seconds, 40, doubt=True)[1]
                late.append(why == "time")
                return why == "nothing"
            got = "no" if not none(self.m.missing) else \
                "loops" if not (none(self.m.stuck) or none(self.m.beyond)) \
                else "all" if none(self.m.astray) and (
                    none(self.m.astray_wide) or none(self.m.beyond)) \
                else "outside"
            if got != "all" and any(late):
                return "time"           # another time, perhaps
            self._whole = got
        return self._whole

    def solve(self, goals, seconds=20, rounds=40):
        """Inputs that make one of the conditions true: (Proposal, None),
        or (None, why not): "impossible" when that is certain, "loops"
        when it is but for more than LOOPS rounds of a loop, "outside"
        but for a subscript outside its table, "not followed", "time", "computations"."""
        # No inputs are taken from a path that stands for further rounds of
        # a loop (Machine.wider).  They only count for what is impossible.
        near = [] if self.m.beyond is False else [T.inv(self.m.beyond)]
        # In a loop over records the first times the decision is taken are
        # the simplest to get to, and mostly enough.
        p, why = None, ""
        early = [x for x in goals if x is not False
                 and (x.id if type(x) is N else x) in self.sure]
        for k in (1, 2, 3) if near and len(goals) > 3 else ():
            if early[k - 1:k] and not p:
                p, why = self.search(early[k - 1:k], seconds / 6, rounds)
        if not p:
            # (not early on: then probably never)
            p, why = self.search(goals, seconds, rounds, doubt=why != "")
            if why == "nothing":
                return None, {"all": "impossible", "loops": "loops",
                              "outside": "outside",
                              "no": "not followed", "time": "time"}[
                                  self.whole()]
            if p and near and not self.hold(near):
                p, why = self.search(goals, seconds, rounds, near)
                if why == "nothing":
                    return None, "loops"
        if p:
            # What comes after the decision was not asked about.  Where it
            # could go on for ever it is: a run has to end.
            ends = [T.inv(x) for x in (self.m.beyond, self.m.missing,
                                       self.m.astray)]
            if not self.hold(ends):
                q, _ = self.search(goals, seconds, rounds, ends)
                p = q or p
            if near and self.hold(ends):
                # It ends when what was not asked about is zero.  A tape
                # leaves that out, and a CALL then changes nothing: this is
                # for when that goes on for ever.
                got = dict(self.got)
                for n in T.cone(ends):
                    if n.op == "var":
                        got.setdefault(n.a[0], 0)
                p.full = self.proposal(got)
        return p, why

    def hold(self, conds):
        """Are they true with the inputs found last?"""
        v = T.value(conds, self.got)
        return all(v[x.id] if type(x) is N else x for x in conds)

    def search(self, goals, seconds, rounds, also=(), doubt=False):
        """doubt: ask first whether it can be at all"""
        z3 = self.z3
        goals = [g for g in goals if g is not False]
        if not goals:
            return None, "nothing"
        self.got = {}
        goal = T.every([T.some(goals), *also])
        if known(goal):
            self.got = dict(self.defaults)
            return (self.proposal(self.got), None) if goal \
                else (None, "nothing")
        deadline = time.time() + seconds
        # what was converted for another question is still there
        if self._conv is None:
            self._conv = T.ToZ3(z3, T.workspace(z3))
        conv = self._conv
        ctx = conv.ctx
        roots = [goal]
        seen = {n.a[0] for n in T.cone(roots) if n.op == "var"}
        for i in seen:
            roots += self.limits.get(i, [])
        zs = conv.add(roots)
        facts = list(zs)
        ops = sorted({n.a[0] for n in T.cone(roots) if n.op == "opaque"})

        def same(i, data):
            """computation i is given these bytes"""
            o = T.Opaque.made[i]
            conv.add(o.inputs)
            return z3.And(*[conv.one(x, "b") == d for x, d in zip(
                o.inputs, data) if type(x) is N], z3.BoolVal(True, ctx))

        def told(i, data):
            """what computation i gives for these bytes, for the solver"""
            o = T.Opaque.made[i]
            conv.add(o.inputs)
            res = o(data)
            return z3.Implies(same(i, data), z3.And(
                *[z == res[j] for j, z in conv.opaque[i].items()],
                z3.BoolVal(True, ctx)))

        # first with computations only of inputs whose results are known
        usual = []
        for i in ops:
            o = T.Opaque.made[i]
            texts = typical(o.what, o)
            for data in texts:
                o(data)
            texts = list(dict.fromkeys(texts + list(o.results)[-30:]))
            for data in texts:
                facts.append(told(i, data))
            if typical(o.what, o):
                conv.add([o.unused])
                usual.append(z3.Or(conv.one(o.unused, "t"), *[z3.And(*[
                    conv.one(x, "b") == d for x, d in zip(o.inputs, data)
                    if type(x) is N], z3.BoolVal(True, ctx))
                    for data in texts]))
        # and with numbers made of digits: what the runtime makes of other
        # bytes in a number depends on which of its ways it takes
        proper = [z for z in conv.add(
            well_formed(roots, self.limits)
            + [c for i in sorted(seen) for c in self.prefers.get(i, ())])]
        if doubt:
            hard = z3.SolverFor("QF_BV", ctx=ctx)
            hard.set("timeout", int(seconds * 1000))
            hard.add(*facts)
            if hard.check() == z3.unsat:
                return None, "nothing"
        ways = [usual + proper]
        bare = False                # has it been asked without either?
        hints = {}                  # computation -> inputs worked out for it
        fresh = False               # ... and not tried yet
        self.tries = 0
        for _ in range(rounds):
            left = deadline - time.time()
            if left <= 0:
                return None, "time"
            # a new solver each time: one that is asked again, or asked
            # under assumptions, leaves the fast way (bits, then SAT)
            hard = z3.SolverFor("QF_BV", ctx=ctx)
            hard.set("timeout", max(int(left * 1000), 1))
            hard.add(*facts, *ways[0])
            self.tries += 1
            r = None
            if fresh:
                # with those: it is free to choose others, and would
                fresh = False
                near = z3.SolverFor("QF_BV", ctx=ctx)
                near.set("timeout", max(int(min(left / 2, 10) * 1000), 1))
                near.add(*facts, *ways[0], *(z3.Or(*[
                    same(i, data) for data in some])
                    for i, some in hints.items()))
                if near.check() == z3.sat:
                    hard, r = near, z3.sat
            if r is None:
                r = hard.check()
            if r == z3.unsat and ways[0]:
                # can it be at all?  If so: with one of the two, or none
                ways.pop(0)
                if not bare:
                    ways, bare = [[]], True
                continue
            if r == z3.unsat:
                return None, "nothing"
            if r != z3.sat:
                return None, "time"
            if bare and not ways[0] and len(ways) == 1 and (usual or proper):
                ways = [w for w in (proper, usual) if w] + [[]]
                usual = proper = []
                continue
            model = hard.model()
            got = {}
            for i in seen:
                v = model[conv.vars[i]]
                if v is not None:
                    got[i] = v.as_long()
            for i, v in self.defaults.items():
                got.setdefault(i, v)
            v = T.value(roots, got)
            self.got = got
            if all(v[x.id] for x in roots if type(x) is N):
                return self.proposal(got), None
            vals = T.value([x for i in ops for x in T.Opaque.made[i].inputs],
                           got)
            for i in ops:
                o = T.Opaque.made[i]
                if o.back:
                    # the result it would like: what could give that?
                    data = o.back(bytes(
                        model.eval(conv.opaque[i][j], True).as_long()
                        if j in conv.opaque[i] else 0 for j in range(o.n)),
                        bytes((vals[x.id] if type(x) is N else x) & 255
                              for x in o.inputs))
                    if data is not None and all(
                            type(x) is N or x == d
                            for x, d in zip(o.inputs, data)):
                        facts.append(told(i, data))
                        if data not in hints.setdefault(i, []):
                            hints[i].append(data)
                            fresh = True
                facts.append(told(i, bytes(
                    (vals[x.id] if type(x) is N else x) & 255
                    for x in o.inputs)))
        return None, "computations"

    def items(self, fid, bs, got):
        """What a call has to return in an item: {field number: value} of
        the elementary items in it that matter, as a tape has them; of the
        whole when one that matters has no number of its own (a table)."""
        f, out = self.p.fields[fid], {}
        # (the key of a record is not an input: it is what was asked for)
        own = [type(b) is N and b.op == "var" for b in bs]
        need = {i for i, b in enumerate(bs) if own[i] and b.a[0] in got}
        v = {} if all(own) else T.value(bs, got)
        data = bytes(got.get(b.a[0], 0) if o else v[b.id] if type(b) is N
                     else b for o, b in zip(own, bs))
        for g in (f, *self.p.below(f)):
            if self.p.children.get(g["id"]) or self.p.tables[g["id"]] \
                    or "redefines" in g:
                continue
            at = g["offset"] - f["offset"]
            span = set(range(at, at + g["size"]))
            if span & need:
                need -= span
                out[g["id"]] = value_text(self.p, g, data[at:at + g["size"]])
        return {fid: {"hex": data.hex()}} if need else out

    def proposal(self, got):
        guards = [r[0] for r in self.records if type(r[0]) is N]
        v = T.value(guards, got)
        calls = []
        for guard, line, name, text, given in self.records:
            if not (v[guard.id] if type(guard) is N else guard):
                continue
            data = {}
            for fid, bs in given.items():
                if type(fid) is str:
                    if any(b.a[0] in got for b in bs):
                        data[fid] = bytes(got.get(
                            b.a[0], self.defaults.get(b.a[0], 0)) for b in bs)
                elif "status" in given and got[given["status"][0].a[0]] != 48:
                    pass                    # nothing was read
                elif any(type(b) is N and b.op == "var" and b.a[0] in got
                         for b in bs):
                    data[fid] = self.items(fid, bs, got)
            calls.append((line, name, text, data))
        entry = {}
        for (what, i), k in zip(self.vars, range(len(self.vars))):
            if what[0] in ("entry", "buffer"):
                entry.setdefault(what, bytearray())
                entry[what].append(got.get(k, 0))
        return Proposal({k: bytes(x) for k, x in entry.items()}, calls)


# ------------------------------------------------- with a real program

def start_of(program, get):
    """The items of a program stopped before its first statement.
    get(field number): the bytes it has."""
    mem = {}
    for r, n in program.sizes.items():
        mem[r] = list((get(r) or b"").ljust(n, b"\0"))
    return mem


def bytes_of(program, f, v):
    """What an item holds after it is given a value as a tape or a
    controller gives it: a text, or {"hex": ...}"""
    n = f["size"]
    if isinstance(v, dict):
        return bytes.fromhex(v.get("hex", "")).ljust(n, b"\0")[:n]
    if f["type"] == "numeric":
        t = str(v).strip()
        sign, t = (b"-" if t[:1] == "-" else b"+"), t.lstrip("+-")
        whole, _, part = t.partition(".")
        if (whole + part).isdecimal():
            c = calc(program.truncate)
            return c.move((sign + (whole + part).encode(),
                           (DISPLAY, len(whole + part), len(part),
                            SIGNED | SEPARATE | LEADING | CONSTANT)),
                          b"0" * n, program.attrs[f["id"]])
    return str(v).encode("latin-1", "replace").ljust(n, b" ")[:n]


def value_text(program, f, data):
    """The bytes of an item as a tape gives them: a text or a number where
    that gives these bytes back, else {"hex": ...}"""
    text = data.decode("latin-1")
    if f["type"] == "numeric":
        a = program.attrs[f["id"]]
        try:
            m = Machine.__new__(Machine)
            v, scale = m.value(Operand(data, a))
        except Unsupported:
            return {"hex": data.hex()}
        sign, t = "-" if v < 0 else "", str(abs(v))
        if scale > 0:
            t = t.rjust(scale + 1, "0")
            t = t[:-scale] + "." + t[-scale:]
        text = sign + t
    return text if bytes_of(program, f, text) == data else {"hex": data.hex()}


def retrace(program, start, entry, results, *, buffer=None, bufsize=2000):
    """The decisions of a run with known inputs, [(number, outcome)], as
    the model sees it.  entry: field number -> value, or "buffer" -> text
    of the communication area (item `buffer`).  results: one dict of
    item -> value per outbound CALL; a file statement's has "status" too,
    and can have "record"."""
    mem = {k: list(v) for k, v in start.items()}
    for k, v in entry.items():
        if k == "buffer":
            data = v.encode("latin-1", "replace")
            size = max(len(mem[buffer]), bufsize)
            mem[buffer] = list(data.ljust(size, b" ")[:size])
        else:
            f = program.fields[k]
            d = bytes_of(program, f, v)
            mem[program.root[k]][f["offset"]:f["offset"] + len(d)] = d
    if buffer is not None and len(mem[buffer]) < bufsize:
        mem[buffer] += [0] * (bufsize - len(mem[buffer]))
    left = iter(results)

    def outside(m, s, x):
        file = x.get("file")
        given = dict(next(left, {} if file or "accept" in x else {HANDLE: "0"}))
        if "accept" in x:
            at, off, size, _ = m.place(x["to"], s)
            f, v = program.fields[x["to"]["f"]], given.pop("value", None)
            v = {"hex": given.pop("hex")} if "hex" in given else v
            if v is None and x["accept"] in A.CLOCK:
                v = A.now(x["accept"])
            if v is not None:
                s.write(at, off, bytes_of(program, {**f, "size": size}, v))
        rc = given.pop("return_code", 0)
        if file:
            st = given.pop("status", F.usual(x["stmt"], x["next"]))
            m.status = list(st.encode("latin-1"))
            record = given.pop("record", None)
            if record is not None and file["area"] is not None \
                    and st[0] == "0" and x["stmt"] == "READ":
                s.write(file["area"], 0, list(record.encode("latin-1").ljust(
                    file["max"], b" ")[:program.sizes[file["area"]]]))
        f = program.return_code
        if f is not None and not file and "accept" not in x:
            s.write(program.root[f["id"]], f["offset"],
                    bytes_of(program, f, str(rc)))
        for name, v in given.items():
            f = program.fields[int(name[1:])] if name[:1] == "#" \
                else program.by_name.get(name)
            if f:
                s.write(program.root[f["id"]], f["offset"],
                        bytes_of(program, f, v))
        if file and file["status"] is not None:
            at, off, size, _ = m.place(file["status"], s)
            s.write(at, off, m.status[:size])
        return s
    m = Machine(program, mem, outside=outside,
                deadline=time.time() + 30).run()
    return [(n, bool(c)) for n, c, _ in m.trail if known(c)]


_SOLVER = None          # in a process of its own: the program, explored


def work_init(directory, name, start, unknown, buffer, bufsize, ends=ENDS):
    import os
    import signal
    global _SOLVER
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    parent = os.getppid()

    def watch():
        while os.getppid() == parent:
            time.sleep(1)
        os._exit(0)
    threading.Thread(target=watch, daemon=True).start()
    p = Program(directory, name, ends)
    calc(p.truncate)            # here: only the main thread can take the
                                # signals back from the runtime

    def build():
        return Solver(p, start, unknown=[p.fields[i] for i in unknown],
                      buffer=p.fields[buffer] if buffer is not None else None,
                      bufsize=bufsize, log=lambda *a: None).explore()
    try:
        _SOLVER = deep(build)
    except Exception as e:      # noqa: BLE001  told to whoever asks
        _SOLVER = e


def work_about():
    """What exploring the program gave, for the log"""
    s = _SOLVER
    if isinstance(s, Exception):
        return {"error": f"{type(s).__name__}: {s}"}
    return {"ways": len(s.ways), "have": set(s.ways), "statements": s.m.steps,
            "inputs": len(s.vars), "unknown": dict(s.m.unknown)}


def work_solve(goal, seconds):
    """(found, why not): found = [(entry, calls)], see Proposal; a second
    one is for when the first does not work"""
    s = _SOLVER
    if isinstance(s, Exception):
        return None, "error"
    try:
        p, why = deep(lambda: s.solve(s.ways.get(tuple(goal), []), seconds))
    except Exception as e:      # noqa: BLE001
        return None, f"error: {type(e).__name__}: {e}"[:200]
    return [(x.entry, x.calls) for x in (p, p.full) if x] if p else None, why


def deep(fn, *a, by=None):
    """Runs fn where there is room for deep recursion.  by: until when it
    may make terms (TimeoutError)"""
    out = []

    def go():
        try:
            out.append((True, fn(*a)))
        except BaseException as e:      # noqa: BLE001  raised again below
            out.append((False, e))
    sys.setrecursionlimit(1_000_000)
    old = threading.stack_size(512 * 1024 * 1024)
    try:
        t = threading.Thread(target=go, daemon=True)
        was, T.UNTIL[0] = T.UNTIL[0], by
        t.start()
    finally:
        threading.stack_size(old)
    try:
        while t.is_alive():
            t.join(0.2)
    finally:
        T.UNTIL[0] = was
    ok, r = out.pop()
    if not ok:
        try:
            raise r
        finally:
            # (its traceback has this frame, and the frames of the run,
            # with all its terms: they are let go of with it)
            r = None
    return r
