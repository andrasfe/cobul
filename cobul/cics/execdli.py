"""EXEC DLI for cicspp.py: what each statement becomes.

    EXEC DLI GU USING PCB(PAUT-PCB-NUM) SEGMENT(PAUTSUM0)
             INTO(PENDING-AUTH-SUMMARY) WHERE(ACCNTID = PA-ACCT-ID) END-EXEC

becomes

    MOVE SPACES TO DIBSTAT
    CALL 'DLI' USING BY CONTENT 'GU PAUTSUM0 DIB() INTO() PCB() WHERE() .'
         BY REFERENCE DLZDIB PENDING-AUTH-SUMMARY
         BY CONTENT PAUT-PCB-NUM PA-ACCT-ID END-CALL

No program called DLI exists and no IMS is there: whoever runs the program
answers the call, with the status code (DIBSTAT, in the interface block
DLZDIB that the program gets) and the segment, as for EXEC SQL.

The first words are the command, in its short form, and the segments it is
about, from the top of the hierarchy down (ROOT/CHILD), or the PSB.  Then
one NAME() for each argument that follows, what comes back first:

    DIB()          the interface block, changed by every command
    INTO()         the area a segment is returned in
    KEYFEEDBACK()  the area for its concatenated key
    others         what the command uses, BY CONTENT: nothing can change it
                   (WHERE() is a value the segment's field is compared with)
"""
from __future__ import annotations

import re

LONG = [                    # the long form of a command -> the short one
    (("GET", "UNIQUE"), "GU"), (("GET", "NEXT", "IN", "PARENT"), "GNP"),
    (("GET", "NEXT"), "GN"), (("INSERT",), "ISRT"), (("REPLACE",), "REPL"),
    (("DELETE",), "DLET"), (("SCHEDULE",), "SCHD"), (("TERMINATE",), "TERM"),
    (("CHECKPOINT",), "CHKP"), (("SYMCHKP",), "SYMCHKP"),
]
COMMANDS = {"GU", "GN", "GNP", "ISRT", "REPL", "DLET", "SCHD", "TERM", "CHKP",
            "SYMCHKP", "XRST", "LOAD", "POS", "QUERY", "REFRESH", "ACCEPT",
            "ROLL", "ROLB", "ROLS", "SETS", "SETU", "STAT", "LOG", "DEQ",
            "RETRIEVE"}
BLOCK = "DLZDIB"
COMPARED = re.compile(
    r"([A-Za-z0-9@#$]+)\s*(?:>=|=>|<=|=<|\^=|\xac=|!=|<>|=|>|<|"
    r"\b(?:EQ|NE|GT|GE|LT|LE)\b)\s*", re.I)
WORDS = re.compile(r"'(?:[^']|'')*'|\"(?:[^\"]|\"\")*\"|\S+")


def compared_with(text: str) -> list[str]:
    """The values in WHERE (FIELD = A AND OTHER > B): [A, B]"""
    values = []
    left = text.strip()
    while left:
        m = COMPARED.match(left)
        if not m:
            raise ValueError(f"EXEC DLI: cannot read WHERE ({text})")
        left = left[m.end():]
        #  up to the AND or OR that is in no literal
        end, after = len(left), len(left)
        for w in WORDS.finditer(left):
            if w.group(0).upper() in ("AND", "OR", "&", "|"):
                end, after = w.start(), w.end()
                break
        values.append(left[:end].strip())
        left = left[after:].strip()
        if not values[-1]:
            raise ValueError(f"EXEC DLI: cannot read WHERE ({text})")
    return values


class DliStatement:
    """One EXEC DLI.  items: its words, as parse_command gives them."""
    kind = "run"

    def __init__(self, items):
        names = [n for n, _ in items]
        if not items:
            raise ValueError("empty EXEC DLI")
        self.verb, rest = names[0], items[1:]
        for long, short in LONG:
            if tuple(names[:len(long)]) == long:
                self.verb, rest = short, items[len(long):]
                if items[len(long) - 1][1] is not None:     # its argument
                    raise ValueError(f"EXEC DLI: cannot read {names}")
                break
        if self.verb not in COMMANDS:
            raise ValueError(f"EXEC DLI {self.verb} is not a command known here")
        about, self.args = [], []           # (word, COBOL words, by reference)
        for name, arg in rest:
            if arg is None or name == "STATUSGROUP":
                continue                    # USING, LOCKED, NODHABEND, ...
            if name in ("SEGMENT", "PSB") and arg[:1] != "(":
                about.append(arg.strip("'\"").upper())
                continue
            if name in ("SEGMENT", "PSB"):
                arg = arg[1:-1].strip()     # ((AREA)): the name is in an item
            values = compared_with(arg) if name == "WHERE" else [arg]
            back = name in ("INTO", "KEYFEEDBACK") or \
                self.verb in ("XRST", "ROLS") and name.startswith("AREA")
            self.args += [(name, WORDS.findall(v), back) for v in values]
        self.args.sort(key=lambda a: not a[2])      # stable: what comes back first
        self.about = "/".join(about)

    def words(self) -> list[str]:
        """The COBOL for it, as words"""
        desc = [self.verb] + ([self.about[:40]] if self.about else [])
        desc += ["DIB()"] + [f"{n}()" for n, _, _ in self.args] + ["."]
        pieces, cur = [], ""
        for w in desc:
            if cur and len(cur) + 1 + len(w) > 44:
                pieces.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        pieces.append(cur)
        # worked, unless the answer says otherwise
        out = ["MOVE", "SPACES", "TO", "DIBSTAT", "CALL", "'DLI'", "USING",
               "BY", "CONTENT", *(f"'{p}'" for p in pieces),
               "BY", "REFERENCE", BLOCK]
        by = True
        for _, name, ref in self.args:
            if ref != by:
                out += ["BY", "REFERENCE" if ref else "CONTENT"]
                by = ref
            out += name
        return out + ["END-CALL"]
