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


def statuses(stmt, next_=False, organization="sequential", asks_key=False):
    """The statuses a statement can give, but for those with a 9.
    asks_key: see read_by_key()"""
    if stmt == "READ" and next_:
        out = _PLAIN["READ"].split()
        if organization == "indexed":
            out.insert(1, "02")         # more records with the same key
        if organization == "relative":
            out.insert(3, "14")
        return out + ["21", "23"] * bool(asks_key)
    keyed = organization in ("indexed", "relative")
    return (_KEYED.get(stmt) if keyed or stmt not in _PLAIN
            else _PLAIN[stmt]) .split() if stmt in _KEYED \
        else _PLAIN[stmt].split()


INVALID_KEY = 7         # "handler" of a statement with [NOT] INVALID KEY


def read_by_key(files, code):
    """Marks the files that a READ with INVALID KEY takes the next record
    of ("asks_key").  Without an ACCESS MODE a file is read in sequence,
    and the compiler makes every READ of it one for the next record, also
    one that says what to do when there is no record with the key.  The
    runtime gives such a READ no status 2x.  The program expects one, and
    what depends on it would never be come to: so it is given one (the
    line that says ACCESS is easily lost where a SELECT was written anew
    to compile a source by itself).  files: the list the compiler wrote, code: its statements.
    Gives the list."""
    by_name, todo = {f["name"]: f for f in files}, [code]
    while todo:
        x = todo.pop()
        if isinstance(x, list):
            todo.extend(x)
        elif isinstance(x, dict):
            if x.get("stmt") == "READ" and x.get("handler") == INVALID_KEY \
                    and x.get("file") in by_name and x.get("body") \
                    and x["body"][-1].get("do") == "cob_read_next":
                by_name[x["file"]]["asks_key"] = True
            todo.extend(y for y in x.values() if isinstance(y, (list, dict)))
    return files


def usual(stmt, next_=False):
    """What a statement reports when nobody says what: it worked, and a
    READ for the next record finds no more"""
    return "10" if stmt == "READ" and next_ else "00"
