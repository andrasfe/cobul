"""own.py: which decisions are the program's own, told by the source as it
was before a tool put code into it (witgen.py --original)."""
import pathlib
import sys

from common import own_program

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent)]
WAS = own_program("ONEREAD")


def with_a_harness(tmp_path):
    """ONEREAD as a tool may leave it: a test of its own after the first
    statement and before a line that is in the program too, a paragraph
    of its own, a test of the program taken out"""
    out = []
    for line in WAS.read_text().split("\n"):
        x = line.strip()
        if x == "IF LAST-NUM = 7":
            out += ["           IF MORE-TEXT = 'NONE'",
                    "              DISPLAY 'NONE'", "           END-IF"]
        if x == "IF BODY-NUM > HEAD-NUM":
            out += ["              IF BODY-NUM > ZERO"]
            line = "      *" + line[7:]
        out.append(line)
        if x == "OPEN INPUT IN-FILE":
            out += ["           PERFORM TOOL-MARK",
                    "           IF IN-ST NOT = '00'",
                    "              DISPLAY 'TOOL: NO FILE'",
                    "           END-IF"]
    out += ["       TOOL-MARK.", "           IF HEAD-NUM > 100",
            "              DISPLAY 'TOOL: A MARK'", "           END-IF."]
    source = tmp_path / "ONEREAD.cbl"
    source.write_text("\n".join(out) + "\n")
    return source


def test_the_programs_own_decisions_are_those_its_source_has(tmp_path):
    """What the tool put in is not the program's, a line that is the
    program's elsewhere (HEAD-NUM > 100) neither; what it took out is
    told."""
    import own
    import witgen
    from parafuzz import Table
    source = with_a_harness(tmp_path)
    witgen.build(source, [], tmp_path / "build")
    table = Table(tmp_path / "build" / "ONEREAD.cobul.json")
    text = source.read_text().split("\n")
    says = {d["id"]: text[d["line"] - 1].strip() for d in table.decisions}
    mine, lost = own.own(table, WAS)
    # (AT END is a decision of the line of its READ or its own)
    assert sorted(says[i] for i in mine if says[i].startswith("IF")) == [
        "IF BODY-TEXT = 'STOP'", "IF HEAD-NUM > 100",
        "IF HEAD-TEXT = 'MORE'", "IF LAST-NUM = 7",
        "IF MORE-TEXT = 'LAST' AND BODY-TEXT = 'GO'"]
    assert sorted(x for i, x in says.items() if i not in mine) == [
        "IF BODY-NUM > ZERO", "IF HEAD-NUM > 100", "IF IN-ST NOT = '00'",
        "IF MORE-TEXT = 'NONE'"]
    assert lost == [("MAIN-PARA", "IF BODY-NUM > HEAD-NUM")]


def test_a_copybook_and_a_lost_name_are_no_difference(tmp_path):
    """The members of COPY statements stand where the statement is, in the
    one source or in the other; and where a paragraph lost its name its
    tests are still the program's."""
    import own
    head = "       PROCEDURE DIVISION.\n"
    (tmp_path / "PART.cpy").write_text(
        "           IF A = 1\n              DISPLAY 'A'\n           END-IF.\n")
    (tmp_path / "was.cbl").write_text(
        head + "       FIRST-PARA.\n           COPY PART.\n"
        "       NEXT-PARA.\n           IF B = 2 DISPLAY 'B'.\n")
    (tmp_path / "is.cbl").write_text(
        head + "           IF A = 1\n              DISPLAY 'A'\n"
        "           END-IF.\n           IF T = 9 DISPLAY 'T'.\n"
        "       NEXT-PARA.\n           IF B = 2 DISPLAY 'B'.\n")

    class Table:
        sources = [str(tmp_path / "is.cbl")]
        decisions = [{"id": i, "line": n} for i, n in enumerate((2, 5, 7))]
    assert own.own(Table, tmp_path / "was.cbl") == ({0, 2}, [])
