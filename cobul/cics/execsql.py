"""EXEC SQL for cicspp.py: what each statement becomes.

    EXEC SQL FETCH C-TYPES INTO :TR-TYPE, :TR-DESC:NULL-IND END-EXEC

becomes

    MOVE 0 TO SQLCODE
    CALL 'SQL' USING BY CONTENT 'FETCH C-TYPES SQLCA() INTO() INTO()'
         'IND() .' BY REFERENCE SQLCA TR-TYPE TR-DESC NULL-IND END-CALL

No program called SQL exists and no database is there: whoever runs the
program answers the call, with the SQLCODE (in SQLCA) and the values of
the items the statement fills, as for EXEC CICS.

The first words name the statement and the table or cursor it is about.
Then one NAME() for each argument that follows:

    SQLCA()   the communication area, changed by every statement
    INTO()    a host variable that receives a value
    IND()     an indicator variable that does (-1: the value is null)
    IN()      a host variable whose value the statement uses: BY CONTENT

INCLUDE becomes COPY.  DECLARE (a table, a cursor) and the DECLARE SECTION
do nothing when the program runs and are left out.  WHENEVER puts a test
after each statement that follows it in the source.
"""
from __future__ import annotations

import re

QUOTED = r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\""
HOST = re.compile(
    rf"({QUOTED})|:\s*([A-Za-z0-9][\w-]*(?:\.[A-Za-z0-9][\w-]*)*)"
    r"(?:\s*(?:INDICATOR\s*)?:\s*([A-Za-z0-9][\w-]*(?:\.[A-Za-z0-9][\w-]*)*))?",
    re.I)
# words that stand between the verb and what the statement is about
NOISE = {"INTO", "FROM", "TABLE", "NEXT", "PRIOR", "FIRST", "LAST", "CURRENT",
         "ABSOLUTE", "RELATIVE", "SENSITIVE", "INSENSITIVE", "WORK", "TO",
         "ROWSET", "STARTING", "AT", "AFTER", "BEFORE", "WITH", "ALL",
         "PROCEDURE"}


def without_comment(line: str) -> str:
    """A line of SQL up to a -- comment"""
    for m in re.finditer(rf"{QUOTED}|--", line):
        if m.group(0) == "--":
            return line[:m.start()]
    return line


def cobol_name(host: str) -> list[str]:
    """:GROUP.ITEM is ITEM OF GROUP"""
    parts = host.split(".")
    words = [parts[-1]]
    for p in reversed(parts[:-1]):
        words += ["OF", p]
    return words


class Statement:
    """One EXEC SQL: kind is "include", "nothing", "whenever" or "run"."""

    def __init__(self, text: str):
        self.text = " ".join(text.split())
        words = self.text.upper().split()
        self.verb = words[0] if words else ""
        if not words:
            raise ValueError("empty EXEC SQL")
        self.kind, self.name = "run", ""
        if self.verb == "INCLUDE":
            self.kind, self.name = "include", self.text.split()[1].strip("'\".")
        elif self.verb in ("BEGIN", "END") and "SECTION" in words:
            self.kind = "nothing"
        elif self.verb == "DECLARE" and words[1:2] != ["GLOBAL"]:
            self.kind = "nothing"
        elif self.verb == "WHENEVER":
            self.kind = "whenever"
            m = re.fullmatch(
                r"WHENEVER\s+(SQLERROR|SQLWARNING|NOT\s+FOUND)\s+"
                r"(CONTINUE|STOP|GO\s*TO\s+:?\s*([\w-]+))", self.text, re.I)
            if not m:
                raise ValueError(f"cannot read: {self.text}")
            self.when = " ".join(m.group(1).upper().split())
            self.label = m.group(3)         # None: CONTINUE
            self.stop = m.group(2).upper() == "STOP"
        if self.kind == "run":
            self.arguments()

    def arguments(self):
        t = self.text
        #  host variables that get a value: the list after INTO (not the
        #  table of INSERT INTO), the target of SET :X = and of GET
        #  DIAGNOSTICS, and what a stored procedure is given
        outs = set()
        for m in re.finditer(rf"({QUOTED})|\bINTO\s*(?=:)", t, re.I):
            if m.group(1):
                continue
            pos = m.end()
            while True:
                h = HOST.match(t, pos)
                if not h or h.group(1):
                    break
                outs.add(h.start())
                comma = re.compile(r"\s*,\s*").match(t, h.end())
                if not comma:
                    break
                pos = comma.end()
        if self.verb in ("SET", "GET"):
            for m in re.finditer(r"(?:\bSET|\bDIAGNOSTICS|\bEXCEPTION\s+\S+|,)"
                                 r"\s*(?=:[^=,]*=)", t, re.I):
                outs.add(m.end())
        if self.verb == "CALL":
            outs |= {h.start() for h in HOST.finditer(t) if not h.group(1)}
        self.args = []                      # (word, COBOL words, by reference)
        for h in HOST.finditer(t):
            if h.group(1):
                continue
            out = h.start() in outs
            self.args.append(("INTO" if out else "IN", cobol_name(h.group(2)), out))
            if h.group(3):
                self.args.append(("IND" if out else "IN",
                                  cobol_name(h.group(3)), out))
        self.args.sort(key=lambda a: not a[2])      # stable: what comes back first
        #  the table, the cursor or the prepared statement
        self.about = ""
        rest = re.sub(QUOTED, " ", t)
        if self.verb == "SELECT":
            m = re.search(r"\bFROM\s+([\w.#@$-]+)", rest, re.I)
            self.about = m.group(1) if m else ""
        elif self.verb not in ("SET", "VALUES", "GET"):
            for w in re.findall(r"[^\s,()=]+", rest)[1:]:
                if w.upper() in NOISE:
                    continue
                if w[0] != ":":
                    self.about = w
                break

    def words(self, area: str, tests: dict) -> list[str]:
        """The COBOL for a statement that runs, as words.  area: SQLCA, or
        SQLCODE in a program that has only that.  tests: WHENEVER
        condition -> paragraph."""
        desc = [self.verb] + ([self.about.upper()[:40]] if self.about else [])
        desc += [f"{area}()"] + [f"{n}()" for n, _, _ in self.args] + ["."]
        pieces, cur = [], ""
        for w in desc:
            if cur and len(cur) + 1 + len(w) > 44:
                pieces.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        pieces.append(cur)
        # worked, unless the answer says otherwise
        out = ["MOVE", "0", "TO", "SQLCODE", "CALL", "'SQL'", "USING", "BY", "CONTENT",
               *(f"'{p}'" for p in pieces), "BY", "REFERENCE", area]
        by = True
        for _, name, ref in self.args:
            if ref != by:
                out += ["BY", "REFERENCE" if ref else "CONTENT"]
                by = ref
            out += name
        out.append("END-CALL")
        cond = {"SQLERROR": ["SQLCODE", "<", "0"],
                "NOT FOUND": ["SQLCODE", "=", "100"],
                "SQLWARNING": ["SQLCODE", ">", "0", "AND", "SQLCODE", "NOT",
                               "=", "100"]}
        for when in ("SQLERROR", "SQLWARNING", "NOT FOUND"):
            label = tests.get(when)
            if label:
                out += ["IF", *cond[when], *label, "END-IF"]
        return out
