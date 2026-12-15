#!/usr/bin/env python3
"""Turn EXEC CICS commands into CALLs (SPEC.md stage 5).

GnuCOBOL cannot compile EXEC CICS.  This preprocessor rewrites a
fixed-format COBOL program so that it can: every

    EXEC CICS READ DATASET(WS-FILE) INTO(WS-REC) RIDFLD(WS-KEY)
              RESP(WS-RESP) END-EXEC

becomes

    CALL 'CICS' USING BY CONTENT 'READ DATASET() INTO() RIDFLD() RESP() .'
         BY REFERENCE WS-FILE WS-REC WS-KEY WS-RESP END-CALL

The first argument (or arguments: a long one is split, the last piece ends
in " .") names the command and its options; an option written NAME() has
an argument, and the arguments follow in that order.  No program called
CICS exists: a cobul controller stops before each of these CALLs
(external_pending) and supplies what CICS would have done.

Also:

* RETURN, XCTL and ABEND do not come back in CICS, so GOBACK follows them.
* DFHRESP(NAME) becomes its number.
* The program gets the parameters CICS gives it: DFHEIBLK is copied into
  the LINKAGE SECTION and the PROCEDURE DIVISION is USING DFHEIBLK
  DFHCOMMAREA.
* If the program names paragraphs in HANDLE CONDITION, HANDLE AID or HANDLE
  ABEND, each later command is followed by a jump the controller can
  trigger: it sets COBUL-HANDLE (in DFHEIBLK) to the number of the label,
  counted from 1 in the order the labels first appear in the program.

Line numbers are kept: the generated code replaces the command's own
lines, so line N of the output is line N of the input.  A command too
dense for that is reported on standard error and the lines after it move.

    cicspp.py PROG.cbl -o OUT.cbl [--list]
"""
from __future__ import annotations

import argparse
import re
import sys

# CICS response codes, by condition name
RESP = {
    "NORMAL": 0, "ERROR": 1, "RDATT": 2, "WRBRK": 3, "EOF": 4, "EODS": 5,
    "EOC": 6, "INBFMH": 7, "ENDINPT": 8, "NONVAL": 9, "NOSTART": 10,
    "TERMIDERR": 11, "FILENOTFOUND": 12, "DSIDERR": 12, "NOTFND": 13,
    "DUPREC": 14, "DUPKEY": 15, "INVREQ": 16, "IOERR": 17, "NOSPACE": 18,
    "NOTOPEN": 19, "ENDFILE": 20, "ILLOGIC": 21, "LENGERR": 22, "QZERO": 23,
    "SIGNAL": 24, "QBUSY": 25, "ITEMERR": 26, "PGMIDERR": 27,
    "TRANSIDERR": 28, "ENDDATA": 29, "INVTSREQ": 30, "EXPIRED": 31,
    "RETPAGE": 32, "RTEFAIL": 33, "RTESOME": 34, "TSIOERR": 35,
    "MAPFAIL": 36, "INVERRTERM": 37, "INVMPSZ": 38, "IGREQID": 39,
    "OVERFLOW": 40, "INVLDC": 41, "NOSTG": 42, "JIDERR": 43, "QIDERR": 44,
    "NOJBUFSP": 45, "DSSTAT": 46, "SELNERR": 47, "FUNCERR": 48,
    "UNEXPIN": 49, "NOPASSBKRD": 50, "NOPASSBKWR": 51, "SYSIDERR": 53,
    "ISCINVREQ": 54, "ENQBUSY": 55, "ENVDEFERR": 56, "IGREQCD": 57,
    "SESSIONERR": 58, "SYSBUSY": 59, "SESSBUSY": 60, "NOTALLOC": 61,
    "CBIDERR": 62, "INVEXITREQ": 63, "INVPARTNSET": 64, "INVPARTN": 65,
    "PARTNFAIL": 66, "USERIDERR": 69, "NOTAUTH": 70, "VOLIDERR": 71,
    "SUPPRESSED": 72, "DISABLED": 84, "ALLOCERR": 85, "STRELERR": 86,
    "OPENERR": 87, "SPOLBUSY": 88, "SPOLERR": 89, "NODEIDERR": 90,
    "TASKIDERR": 91, "TCIDERR": 92, "DSNNOTFOUND": 93, "LOADING": 94,
    "MODELIDERR": 95, "OUTDESCRERR": 96, "PARTNERIDERR": 97,
    "PROFILEIDERR": 98, "NETNAMEIDERR": 99, "LOCKED": 100,
    "RECORDBUSY": 101, "UOWNOTFOUND": 102, "UOWLNOTFOUND": 103,
    "LINKABEND": 104, "CHANGED": 105, "PROCESSBUSY": 106,
    "ACTIVITYBUSY": 107, "PROCESSERR": 108, "ACTIVITYERR": 109,
    "CONTAINERERR": 110, "EVENTERR": 111, "TOKENERR": 112,
    "NOTFINISHED": 113, "POOLERR": 114, "TIMERERR": 115,
    "SYMBOLERR": 116, "TEMPLATERR": 117, "NOTSUPERUSER": 118,
    "CSDERR": 119, "DUPRES": 120, "RESUNAVAIL": 121, "CHANNELERR": 122,
    "CCSIDERR": 123, "TIMEDOUT": 124, "CODEPAGEERR": 125,
    "INCOMPLETE": 126, "APPNOTFOUND": 127, "BUSY": 128,
}

# commands after which control does not come back to the program
NO_RETURN = {"RETURN", "XCTL", "ABEND"}

FIRST_COL = 11          # code starts in column 12
LAST_COL = 72
NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9-]*")


class Line:
    """A fixed-format source line: sequence area, indicator, code."""

    def __init__(self, text: str):
        text = text.rstrip("\n")
        self.raw = text
        padded = text.ljust(7)
        self.seq = padded[:6]
        self.ind = padded[6]
        self.code = padded[7:72]

    @property
    def is_code(self) -> bool:
        return self.ind in " -" and self.code.strip() != ""

    @property
    def is_comment(self) -> bool:
        return self.ind in "*/"


def parse_command(text: str) -> list[tuple[str, str | None]]:
    """EXEC CICS command text -> [(name, argument or None)]."""
    items = []
    i, n = 0, len(text)
    while i < n:
        if text[i].isspace():
            i += 1
            continue
        m = NAME.match(text, i)
        if not m:
            raise ValueError(f"cannot read CICS command at: {text[i:i+30]!r}")
        name = m.group(0).upper()
        i = m.end()
        j = i
        while j < n and text[j].isspace():
            j += 1
        arg = None
        if j < n and text[j] == "(":
            depth, k, quote = 0, j, None
            while k < n:
                c = text[k]
                if quote:
                    if c == quote:
                        quote = None
                elif c in "'\"":
                    quote = c
                elif c == "(":
                    depth += 1
                elif c == ")":
                    depth -= 1
                    if depth == 0:
                        break
                k += 1
            if depth != 0:
                raise ValueError(f"unbalanced parentheses in: {text!r}")
            arg = " ".join(text[j + 1:k].split())
            i = k + 1
        items.append((name, arg))
    return items


def split_keeping_literals(text: str) -> list[str]:
    """Words of an argument; a quoted literal stays one word."""
    return re.findall(r"'[^']*'|\"[^\"]*\"|\S+", text)


def is_literal(arg: str) -> bool:
    return arg[0] in "'\"" or re.fullmatch(r"[+-]?\d+(\.\d+)?", arg) is not None


class Preprocessor:
    def __init__(self, source: str):
        self.lines = [Line(t) for t in source.split("\n")]
        if self.lines and self.lines[-1].raw == "":
            self.lines.pop()
        self.commands: list[dict] = []
        self.labels: list[str] = []
        self.moved = 0

    # -- finding commands

    def find_commands(self):
        """[(first line, last line, start col, end col, text, tail)]"""
        found = []
        i = 0
        while i < len(self.lines):
            line = self.lines[i]
            m = re.search(r"\bEXEC\s+CICS\b", line.code, re.I) \
                if line.is_code else None
            if not m:
                i += 1
                continue
            parts = [line.code[m.end():]]
            j = i
            while True:
                end = re.search(r"\bEND-EXEC\b", parts[-1], re.I)
                if end:
                    tail = parts[-1][end.end():]
                    parts[-1] = parts[-1][:end.start()]
                    break
                j += 1
                if j >= len(self.lines):
                    raise ValueError(f"line {i + 1}: EXEC CICS without END-EXEC")
                nxt = self.lines[j]
                parts.append(nxt.code if not nxt.is_comment else "")
            found.append((i, j, m.start(), " ".join(parts), tail.rstrip()))
            i = j + 1
        return found

    # -- generating a CALL

    def call_words(self, items, handles: bool) -> list[str]:
        verb = items[0][0]
        is_handle = verb == "HANDLE"
        desc = []
        args = []
        for name, arg in items:
            if arg is None:
                desc.append(name)
                continue
            desc.append(name + "()")
            if is_handle:
                # the argument is a paragraph name
                args.append(("content", [f"'{arg.upper()}'"]))
            elif is_literal(arg) or arg.upper().startswith("LENGTH OF "):
                args.append(("content", split_keeping_literals(arg)))
            else:
                args.append(("reference", split_keeping_literals(arg)))
        desc.append(".")
        # the descriptor, in pieces that fit a line
        pieces, cur = [], ""
        for word in desc:
            if cur and len(cur) + 1 + len(word) > 44:
                pieces.append(cur)
                cur = word
            else:
                cur = (cur + " " + word).strip()
        pieces.append(cur)

        words = ["CALL", "'CICS'", "USING", "BY", "CONTENT"]
        words += [f"'{p}'" for p in pieces]
        mode = "content"
        for how, arg_words in args:
            if how != mode:
                words += ["BY", how.upper()]
                mode = how
            words += arg_words
        words.append("END-CALL")
        if verb in NO_RETURN:
            words.append("GOBACK")
        elif handles and not is_handle and self.labels:
            words += ["IF", "COBUL-HANDLE", ">", "0", "GO", "TO",
                      *self.labels, "DEPENDING", "ON", "COBUL-HANDLE",
                      "END-IF"]
        return words

    @staticmethod
    def pack(words: list[str], indent: int, tail: str) -> list[str]:
        """Code lines (columns 8 to 72) holding the words."""
        indent = max(indent, 4)
        width = LAST_COL - 7
        lines, cur = [], " " * indent
        for w in words:
            if len(cur.rstrip()) > indent and len(cur) + len(w) > width:
                lines.append(cur.rstrip())
                cur = " " * (indent + 2)
            if len(cur) + len(w) > width:
                # a word longer than the line: start as far left as allowed
                cur = " " * 4
            cur += w + " "
        cur = cur.rstrip()
        if tail.strip():
            if len(cur) + len(tail.strip()) > width:
                lines.append(cur)
                cur = " " * indent + tail.strip()
            else:
                cur += tail.strip() if tail.strip() == "." else " " + tail.strip()
        lines.append(cur)
        return lines

    # -- the whole program

    def run(self) -> str:
        found = self.find_commands()
        parsed = [implicit_into(parse_command(text))
                  for (_, _, _, text, _) in found]

        # paragraphs named in HANDLE commands, in order of appearance
        for items in parsed:
            if items[0][0] == "HANDLE":
                for name, arg in items[1:]:
                    if arg and arg.upper() not in self.labels:
                        self.labels.append(arg.upper())
        handles = bool(self.labels)

        out: list[str] = []
        pos = 0
        for (first, last, col, text, tail), items in zip(found, parsed):
            for line in self.lines[pos:first]:
                out.append(self.fix_line(line))
            before = self.lines[first].code[:col]
            words = self.call_words(items, handles)
            indent = col if not before.strip() else len(before) + 1
            code = self.pack(words, col, tail)
            if before.strip():
                # something precedes EXEC on its line: keep it there
                code = [before.rstrip()] + code
            room = last - first + 1
            if len(code) > room:
                self.moved += len(code) - room
                print(f"cicspp: line {first + 1}: command needs "
                      f"{len(code)} lines, has {room}; later lines move",
                      file=sys.stderr)
            for k in range(max(room, len(code))):
                seq = self.lines[first + k].seq if k < room else "      "
                body = code[k] if k < len(code) else ""
                out.append((seq + " " + body).rstrip())
            self.commands.append({
                "line": first + 1, "verb": items[0][0],
                "options": [n for n, _ in items[1:]]})
            pos = last + 1
        for line in self.lines[pos:]:
            out.append(self.fix_line(line))
        return "\n".join(out) + "\n"

    def fix_line(self, line: Line) -> str:
        """A line outside any command: DFHRESP, LINKAGE SECTION and the
        PROCEDURE DIVISION header."""
        if not line.is_code:
            return line.raw[:72].rstrip()
        code = line.code

        def resp(m):
            name = m.group(1).upper()
            if name not in RESP:
                raise ValueError(f"unknown DFHRESP({name})")
            return str(RESP[name])
        code = re.sub(r"\bDFHRESP\s*\(\s*([A-Za-z0-9]+)\s*\)", resp, code)

        if re.match(r"\s*LINKAGE\s+SECTION\s*\.\s*$", code, re.I):
            code = code.rstrip() + " COPY DFHEIBLK."
            if not self.has_commarea():
                code += " 01 DFHCOMMAREA PIC X."
        elif re.match(r"\s*PROCEDURE\s+DIVISION\s*\.\s*$", code, re.I):
            if self.has_linkage():
                code = "PROCEDURE DIVISION USING DFHEIBLK DFHCOMMAREA."
            else:
                # no LINKAGE SECTION: the copybook brings one, and the
                # division header
                code = "COPY DFHEIPDV."
        return (line.seq + line.ind + code).rstrip()

    def has_linkage(self) -> bool:
        return any(l.is_code and re.match(r"\s*LINKAGE\s+SECTION", l.code, re.I)
                   for l in self.lines)

    def has_commarea(self) -> bool:
        return any(l.is_code and re.match(r"\s*0?1\s+DFHCOMMAREA\b", l.code, re.I)
                   for l in self.lines)


def implicit_into(items):
    """RECEIVE MAP('NAME') with no INTO: CICS puts what was typed in the
    map's input area, NAMEI.  It is made an argument like a written INTO,
    so that a controller sees which data item the command fills."""
    if items[0][0].upper() != "RECEIVE":
        return items
    opts = {name.upper(): arg for name, arg in items[1:]}
    name = (opts.get("MAP") or "").strip()
    if "INTO" in opts or "SET" in opts \
            or not re.fullmatch(r"'[A-Za-z0-9@#$-]+'", name):
        return items
    return list(items) + [("INTO", name.strip("'") + "I")]


def preprocess(source: str) -> tuple[str, Preprocessor]:
    pp = Preprocessor(source)
    return pp.run(), pp


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("source")
    ap.add_argument("-o", "--output", required=True)
    ap.add_argument("--list", action="store_true",
                    help="print the commands found")
    args = ap.parse_args(argv)
    with open(args.source, encoding="latin-1") as f:
        text, pp = preprocess(f.read())
    with open(args.output, "w", encoding="latin-1") as f:
        f.write(text)
    if args.list:
        for c in pp.commands:
            print(f"{c['line']:6d}  {c['verb']} {' '.join(c['options'])}")
        if pp.labels:
            print("HANDLE labels:", " ".join(
                f"{i}={name}" for i, name in enumerate(pp.labels, 1)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
