"""Status codes of DL/I (IMS), for EXEC DLI: which ones to try first.

A statement can give any two characters as far as the search and the solver
are concerned: nothing here decides that an outcome cannot be reached.  IMS
returns only some codes to a program that uses EXEC DLI, and ends it
(abend DHxx) for others; which ones is not checked."""

GET = ("GE", "GB", "GA", "GK")
USUAL = {
    "GU": ("GE", "GB"), "GN": ("GB", "GE", "GA", "GK"),
    "GNP": ("GE", "GB", "GA", "GK"),
    "ISRT": ("II", "GE", "LB", "NI"), "REPL": ("NI", "DA"),
    "DLET": ("DA", "DX"), "SCHD": ("TC", "TE", "TN"), "TERM": ("TG",),
    "POS": ("GE",),
}
# one that a program hardly expects, for its WHEN OTHER, and one of a
# database that is not there
OTHER = ("AO", "BA")


def statuses(verb):
    """Codes other than blank, the likeliest first"""
    return (*USUAL.get(verb, ()), *OTHER)
