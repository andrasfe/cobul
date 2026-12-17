"""T5: the field table is complete.

Every item in the compiler's own symbol listing (``cobc -t file
-ftsymbols``) is in ``<program>.cobul.json`` with the same size.
"""
import json
import re
from collections import Counter

import pytest

from common import (BASE_FLAGS, FORK_COBC, PROGRAMS_DIR, STOCK_COBC,
                    all_programs, is_subprogram, prog_id, run)

# (those with EXEC CICS or EXEC SQL stock cobc cannot list)
OWN = [(p, []) for p in sorted(PROGRAMS_DIR.glob("*.cbl"))
       if not re.search("EXEC (CICS|SQL|DLI)", p.read_text())]

# SIZE  TYPE  LVL  NAME  PICTURE...
ITEM = re.compile(r"^(\d{5}|\?{5}) (\S+)\s+(\d\d)\s+([^\s,]+)")
COND = re.compile(r"^\s+CONDITIONAL\s+88\s+(\S+)")


def listing(src, incs, outdir):
    """(name, level, size) of every data item stock cobc lists, and the
    88-level names."""
    outdir.mkdir(parents=True, exist_ok=True)
    lst = outdir / "listing.lst"
    cmd = [STOCK_COBC, "-m" if is_subprogram(src) else "-x", *BASE_FLAGS,
           "-t", lst, "-ftsymbols", "-o", outdir / "prog"]
    for inc in incs:
        cmd += ["-I", inc]
    assert run(cmd + [src], cwd=outdir).rc == 0
    text = lst.read_text(errors="replace")
    text = text[text.index("SIZE  TYPE"):]
    items, conds = [], []
    for line in text.splitlines():
        m = ITEM.match(line)
        if m and m.group(2) != "FILE":
            size = None if "?" in m.group(1) else int(m.group(1))
            items.append((m.group(4), int(m.group(3)), size))
        m = COND.match(line)
        if m:
            conds.append(m.group(1))
    return items, conds


def field_tables(src, incs, outdir):
    """The tables -fcobul writes: one per program in the source."""
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = [FORK_COBC, "-m" if is_subprogram(src) else "-x", "-fcobul",
           *BASE_FLAGS, "-o", outdir / "prog"]
    for inc in incs:
        cmd += ["-I", inc]
    assert run(cmd + [src], cwd=outdir).rc == 0
    return [json.loads(p.read_text()) for p in outdir.glob("*.cobul.json")]


@pytest.mark.parametrize("prog", all_programs() + OWN, ids=prog_id)
def test_t5_every_listed_item_is_in_the_table(prog, tmp_path):
    src, incs = prog
    items, conds = listing(src, incs, tmp_path / "stock")
    tables = field_tables(src, incs, tmp_path / "fork")
    assert tables

    have = Counter()
    have_conds = Counter()
    for table in tables:
        for f in table["fields"]:
            size = f["size"]
            # the listing shows a group that OCCURS at its full size
            if f["type"] == "group" and "occurs" in f:
                size *= f["occurs"]["max"]
            have[(f["name"], f["level"], size)] += 1
            for c in f.get("conditions", []):
                have_conds[c["name"]] += 1

    missing = Counter((n, lv, sz) for n, lv, sz in items) - have
    assert not missing, f"not in the field table: {sorted(missing)}"
    assert not Counter(conds) - have_conds


def test_field_table_entries(tmp_path):
    """What one entry holds (SPEC.md 6.1)."""
    table, = field_tables(PROGRAMS_DIR / "TYPES.cbl", [], tmp_path)
    by_name = {}
    for f in table["fields"]:
        by_name.setdefault(f["name"], f)
    assert table["program"] == "TYPES"
    ids = [f["id"] for f in table["fields"]]
    assert ids == list(range(len(ids)))

    f = by_name["T-NUM-S"]
    assert (f["storage"], f["level"], f["parent"]) == ("WORKING-STORAGE", 1, None)
    assert (f["size"], f["type"], f["picture"], f["usage"]) == \
        (7, "numeric", "S9(5)V99", "DISPLAY")
    assert (f["digits"], f["scale"], f["signed"]) == (7, 2, True)
    assert f["line"] == 7

    assert by_name["T-COMP3"]["usage"] == "COMP-3"
    assert by_name["T-COMP3"]["size"] == 5
    assert by_name["T-GROUP"]["type"] == "group"
    assert by_name["T-EDIT-Z"]["type"] == "numeric-edited"
    assert by_name["T-EDIT-X"]["type"] == "alphanumeric-edited"

    g = by_name["T-G-N"]
    assert g["parent"] == by_name["T-GROUP"]["id"]
    assert g["qname"] == "T-GROUP.T-G-N" and g["offset"] == 3
    assert by_name["T-REDEF"]["redefines"] == by_name["T-GROUP"]["id"]

    cell = by_name["T-CELL"]
    assert cell["occurs"] == {"min": 4, "max": 4}
    assert cell["qname"] == "T-TABLE.T-ROW.T-CELL"
    odo = by_name["T-ODO-ITEM"]
    assert odo["occurs"] == {"min": 1, "max": 5,
                             "depending": by_name["T-ODO-N"]["id"]}

    conds = {c["name"]: c["values"] for c in by_name["T-CODE"]["conditions"]}
    assert conds == {
        "T-CODE-LOW": [{"from": {"value": "1"}, "to": {"value": "9"}}],
        "T-CODE-TEN": [{"value": "10"}],
        "T-CODE-ZERO": [{"figurative": "ZERO"}]}
    conds = {c["name"]: c["values"] for c in by_name["T-HIGH"]["conditions"]}
    assert conds["T-HIGH-ALL"] == [{"all": "AB"}]
    assert conds["T-HIGH-HV"] == [{"figurative": "HIGH-VALUE"}]

    fillers = [f for f in table["fields"] if f["name"] == "FILLER"]
    assert fillers and fillers[0]["parent"] == by_name["T-GROUP"]["id"]
    assert [p["name"] for p in table["paragraphs"]] == ["MAIN-PARA", "SHOW-PARA"]
