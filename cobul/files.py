"""What a file statement can report: the file statuses each can give.

Used by the search (witgen.py) and by the solver (solve.py) alike.  The
statuses are those of the COBOL standard and of Enterprise COBOL; a 9 can
be followed by any byte (on z/OS VSAM's own code is put there, which is
what the usual "IF STATUS NOT NUMERIC" is for).
"""
from __future__ import annotations

# runtime function -> statement; the second: does a READ take the next record
STATEMENTS = {"cob_open": ("OPEN", False), "cob_close": ("CLOSE", False),
              "cob_read": ("READ", False), "cob_read_next": ("READ", True),
              "cob_write": ("WRITE", False), "cob_rewrite": ("REWRITE", False),
              "cob_delete": ("DELETE", False), "cob_start": ("START", False)}

_KEYED = {"READ": "00 02 04 21 23 30 47", "WRITE": "00 02 21 22 24 30 34 44 48",
          "REWRITE": "00 02 21 22 23 30 43 44 49", "DELETE": "00 23 30 43 49",
          "START": "00 21 23 30 47"}
_PLAIN = {"OPEN": "00 05 07 30 35 37 38 39 41", "CLOSE": "00 07 30 42",
          "READ": "00 04 10 30 46 47", "WRITE": "00 30 34 44 48",
          "REWRITE": "00 30 43 44 49"}
OTHER = ("90", "92", "93", "95", "96", "97", "9\x0c")   # some of the 9s


def statuses(stmt, next_=False, organization="sequential"):
    """The statuses a statement can give, but for those with a 9"""
    if stmt == "READ" and next_:
        out = _PLAIN["READ"].split()
        if organization == "indexed":
            out.insert(1, "02")         # more records with the same key
        if organization == "relative":
            out.insert(3, "14")
        return out
    keyed = organization in ("indexed", "relative")
    return (_KEYED.get(stmt) if keyed or stmt not in _PLAIN
            else _PLAIN[stmt]) .split() if stmt in _KEYED \
        else _PLAIN[stmt].split()


def usual(stmt, next_=False):
    """What a statement reports when nobody says what: it worked, and a
    READ for the next record finds no more"""
    return "10" if stmt == "READ" and next_ else "00"
