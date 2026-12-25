"""Which decisions of a program are its own: those that the source it was
made of has too (witgen.py --original).

A program may be compiled with code around it and in it that is not its
own: a harness that answers for its files, calls and database, or marks
that a tool put in.  Where that code is in paragraphs of its own, their
names tell it apart (--skip-paragraphs); where it is among the program's
statements, only the source as it was before does.  A decision is the
program's own if the line it is on is in the same paragraph of that
source, as often as it is there.  Nothing is known of the tool: lines it
put in, took out or moved to a comment are lines that differ.
"""
from __future__ import annotations

import collections
import re
from pathlib import Path

from cics.cicspp import RESP

_PARAGRAPH = re.compile(r" {0,3}([A-Z0-9][A-Z0-9-]*)(\s+SECTION\b[^.]*)?"
                        r"\s*\.(\s|$)")
_TEST = re.compile(r"(?<![A-Z0-9-])(IF|WHEN|UNTIL)(?![A-Z0-9-])")
_COPY = re.compile(r"\s*COPY\s+[\"']?([A-Z0-9$#@_-]+)[\"']?", re.I)
_RESP = re.compile(r"\bDFHRESP\s*\(\s*([A-Z0-9]+)\s*\)")
_WORDS = "", ".cpy", ".cbl", ".cob"
# (what stands in the first columns as a paragraph's name does and is none)
_NONE = {"EXIT", "GOBACK", "CONTINUE", "END-IF", "END-EVALUATE",
         "END-PERFORM", "END-EXEC", "END-READ", "END-SEARCH", "END-CALL",
         "ELSE"}


def _code(line):
    """What a line says, columns 8 to 72, or "" (a comment, nothing)"""
    line = line.rstrip("\r\n").expandtabs(8)
    if len(line) < 8 or line[6] in "*/dD":
        return ""
    return line[7:72].split("*>")[0].rstrip()


def _said(code):
    # (cicspp.py, and other tools too, put the number for DFHRESP(NAME))
    code = _RESP.sub(lambda m: str(RESP.get(m.group(1), m.group())),
                     code.upper())
    return " ".join(code.replace("(", " ( ").replace(")", " ) ")
                    .split()).rstrip(". ")


def _member(name, dirs):
    for d in dirs:
        for stem in (name, name.upper(), name.lower()):
            for x in _WORDS:
                for f in (Path(d) / (stem + x), Path(d) / (stem + x.upper())):
                    if f.is_file():
                        return f
    return None


def lines_of(text, dirs=(), copied=None, para="", depth=0, live=False):
    """[(line number, paragraph, what the line says)] of the procedure
    division.  dirs: where the members of its COPY statements are, which
    are put in the place of these; copied: gets their names"""
    code = [_code(x) for x in text.splitlines()]
    out, live = [], live or not any(
        re.match(r"\s*PROCEDURE\s+DIVISION\b", x, re.I) for x in code)
    for n, x in enumerate(code, 1):
        if not live:
            live = re.match(r"\s*PROCEDURE\s+DIVISION\b", x, re.I) is not None
            continue
        said = _said(x)
        if not said:
            continue
        copy = _COPY.match(x)
        if copy:
            name = copy.group(1).upper()
            if copied is not None:
                copied.add(name)
            f = _member(copy.group(1), dirs) if depth < 9 else None
            if f is not None:
                inner = lines_of(f.read_text(encoding="latin-1"), dirs,
                                 copied, para, depth + 1, True)
                out += [(n, p, s) for _, p, s in inner]
                para = inner[-1][1] if inner else para
            continue
        m = _PARAGRAPH.match(x.upper())
        if m and m.group(1) not in _NONE:
            para = m.group(1)
        if said in ("IF", "WHEN", "UNTIL", "PERFORM UNTIL"):
            # (the test itself is on the next line)
            said += " " + next((s for s in map(_said, code[n:]) if s), "")
        out.append((n, para, said))
    return out


def own(table, original, dirs=()):
    """The ids of the decisions that are the program's own, and the tests
    of the original that no line of the program has: [(paragraph, line)].
    table: witgen.Table, original: the path of the source as it was"""
    original, copied = Path(original), set()
    there = collections.Counter((p, s) for _, p, s in lines_of(
        original.read_text(encoding="latin-1"), [original.parent, *dirs],
        copied))
    at, left, others = {}, collections.Counter(there), []
    program = Path(table.sources[0])
    for n, p, s in lines_of(program.read_text(encoding="latin-1"),
                            [program.parent, original.parent, *dirs]):
        if left[p, s] > 0:
            left[p, s] -= 1
            at[n] = p, s
        else:
            others.append((n, p, s))
    # (a tool may leave the name of a paragraph out, or give it one: a test
    # of such a paragraph is looked for in those the other source has not)
    was, now = {p for p, _ in there}, {p for p, _ in at.values()} \
        | {p for _, p, _ in others}
    for (p, s), k in list(left.items()):
        for n, q, t in others if k and _TEST.search(s) else ():
            if s == t and left[p, s] and n not in at \
                    and (p not in now or q not in was):
                left[p, s] -= 1
                at[n] = p, s
    out = set()
    for d in table.decisions:
        if d.get("source"):
            # (in a copybook: the program's own if that is)
            if Path(table.sources[d["source"]]).stem.upper() in copied:
                out.add(d["id"])
        elif d["line"] in at:
            out.add(d["id"])
    return out, [k for k, n in left.items() for _ in range(n)
                 if _TEST.search(k[1])]
