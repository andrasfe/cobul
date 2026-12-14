"""T4: writes match COBOL.

``set`` followed by ``get`` gives the same bytes as a COBOL program that
does the same MOVE.  The COBOL side is compiled with *stock* GnuCOBOL: a
program with the data items of programs/TYPES.cbl that does each MOVE and
displays the item in hex.

A numeric item takes a number, moved as a numeric literal; any other item
takes text, moved as an alphanumeric literal; an 88-level name set to true
is SET name TO TRUE.
"""
import subprocess

import pytest

from cobulctl import CobulError, Controller
from common import (STOCK_COBC, build_cobul, clean_env, compile_prog,
                    own_program, run)

NUMERIC_FIELDS = ["T-NUM-U", "T-NUM-S", "T-NUM-SL", "T-NUM-ST", "T-NUM-P",
                  "T-COMP", "T-COMP-U", "T-COMP-18", "T-COMP-V", "T-COMP3",
                  "T-COMP3-U", "T-COMP5", "T-FLOAT", "T-DOUBLE",
                  "T-G-N", "T-CELL(2,3)"]
NUMBERS = ["0", "3", "-3", "123.45", "-123.45", "99999999", "0.005",
           "1234567.891", "+42", "007"]

TEXT_FIELDS = ["T-ALPHA", "T-ALNUM", "T-ALNUM-J", "T-EDIT-X", "T-EDIT-Z",
               "T-EDIT-S", "T-GROUP", "T-REDEF", "T-R-ALL", "T-TAG(3)",
               "T-ODO-ITEM(2)", "T-TABLE"]
TEXTS = ["ABC", "ABCDEFGHIJKLMNOP", " x y", "12345", "-12.5", "A'B", "Z"]

CONDITIONS = [("T-FLAG-YES", "T-FLAG"), ("T-FLAG-NO", "T-FLAG"),
              ("T-FLAG-BLANK", "T-FLAG"), ("T-CODE-LOW", "T-CODE"),
              ("T-CODE-TEN", "T-CODE"), ("T-CODE-ZERO", "T-CODE"),
              ("T-HIGH-HV", "T-HIGH"), ("T-HIGH-LV", "T-HIGH"),
              ("T-HIGH-ALL", "T-HIGH")]


def cases():
    """(what is set, value, the COBOL statement, the item to compare)."""
    out = []
    for f in NUMERIC_FIELDS:
        for n in NUMBERS:
            out.append((f, n, f"MOVE {n} TO {cobol_ref(f)}", f))
    for f in TEXT_FIELDS:
        for t in TEXTS:
            out.append((f, t, f'MOVE "{t}" TO {cobol_ref(f)}', f))
    for cond, parent in CONDITIONS:
        out.append((cond, True, f"SET {cond} TO TRUE", parent))
    return out


def cobol_ref(ref: str) -> str:
    return ref.replace("(", " (").replace(",", ", ")


def reference_bytes(tmp_path) -> list[str]:
    """Hex of each item after its MOVE, by stock GnuCOBOL."""
    types = own_program("TYPES").read_text()
    data = types[:types.index("       PROCEDURE DIVISION.")]
    lines = [data.replace("PROGRAM-ID. TYPES.", "PROGRAM-ID. T4REF."),
             "       PROCEDURE DIVISION.", "       MAIN-PARA."]
    for _, _, stmt, item in cases():
        lines.append(f"           {stmt}")
        lines.append(f"           DISPLAY FUNCTION HEX-OF ({cobol_ref(item)})")
    lines.append("           GOBACK.")
    src = tmp_path / "T4REF.cbl"
    src.write_text("\n".join(lines) + "\n")
    exe = compile_prog(STOCK_COBC, src, tmp_path / "ref")
    r = run([exe], cwd=tmp_path / "ref")
    assert r.rc == 0, r.err
    return r.out.decode().split()


def test_t4_set_then_get_matches_move(tmp_path):
    want = reference_bytes(tmp_path)
    exe = build_cobul(own_program("TYPES"), tmp_path / "fork")
    got = []
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, env=clean_env(),
                      stdout=subprocess.DEVNULL)
        for ref, value, _, item in cases():
            s.set(ref, value)
            got.append(s.get(item, raw=True)[0]["hex"])
        s.run()
    assert len(want) == len(got) == len(cases())
    wrong = [(c[2], w, g) for c, w, g in zip(cases(), want, got) if w != g]
    assert not wrong, wrong[:10]


@pytest.fixture()
def session(tmp_path):
    exe = build_cobul(own_program("TYPES"), tmp_path)
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, env=clean_env(),
                      stdout=subprocess.DEVNULL)
        yield s
        s.run()


def test_values_read_back_in_the_fixed_form(session):
    s = session
    for field, value, want in [
            ("T-NUM-U", "3", "3"), ("T-NUM-S", "-123.45", "-123.45"),
            ("T-NUM-S", "7", "7.00"), ("T-NUM-P", "0.005", "0.005"),
            ("T-COMP3", "-0.5", "-0.50"), ("T-COMP", "-3", "-3"),
            ("T-COMP-V", "12.3", "12.30"), ("T-COMP5", "123456789", "123456789"),
            ("T-FLOAT", "1.5", "1.5"), ("T-DOUBLE", "-0.25", "-0.25"),
            ("T-ALNUM", "SMITH", "SMITH     "), ("T-ALNUM-J", "AB", "    AB"),
            ("T-EDIT-X", "ABCDEF", "AB/CD/EF"), ("T-GROUP", "AB", "AB      ")]:
        s.set(field, value)
        assert s.value(field) == want, field


def test_set_by_json_number(session):
    session.cmd("set", name="T-NUM-S", value=-12.5)
    assert session.value("T-NUM-S") == "-12.50"


def test_set_by_hex(session):
    s = session
    s.set("T-COMP3", hex="000012345C")
    assert s.value("T-COMP3") == "123.45"
    s.set("T-ALNUM", hex="00FF4142434445464748")
    assert s.value("T-ALNUM") == "\x00\xffABCDEFGH"
    assert s.bytes_of(s.value("T-ALNUM"))[:2] == b"\x00\xff"
    with pytest.raises(CobulError, match="hex gives 2 byte"):
        s.set("T-NUM-U", hex="3132")
    with pytest.raises(CobulError, match="not a hex digit"):
        s.set("T-NUM-U", hex="3132333G")


def test_set_group_changes_its_items(session):
    s = session
    s.set("T-GROUP", "ABC12345")
    assert (s.value("T-G-A"), s.value("T-G-N")) == ("ABC", "123")
    assert s.value("T-R-ALL") == "ABC12345"
    s.set("T-R-ALL", "XYZ98765")
    assert (s.value("T-G-A"), s.value("T-G-N")) == ("XYZ", "987")


def test_set_condition_names(session):
    s = session
    s.set("T-FLAG-YES", True)
    assert s.value("T-FLAG") == "Y"
    s.set("T-CODE-LOW", True)
    assert s.value("T-CODE") == "1"
    s.set("T-HIGH-ALL", "true")
    assert s.value("T-HIGH") == "ABA"
    with pytest.raises(CobulError, match="only be set to true"):
        s.set("T-FLAG-YES", False)
    assert s.value("T-FLAG") == "Y"


def test_refused_set_changes_nothing(session):
    s = session
    before = s.get(all=True, raw=True)
    for kw in [dict(field="T-NUM-U", value="12X"),
               dict(field="T-NUM-U", value=""),
               dict(field="T-NUM-U", value="1.2.3"),
               dict(field="NO-SUCH", value="1"),
               dict(field="T-DUP", value="A"),
               dict(field="T-CELL", value="1"),
               dict(field="T-CELL(9,9)", value="1"),
               dict(field="T-ALNUM", value="A", hex="41"),
               dict(field="T-ALNUM")]:
        with pytest.raises(CobulError):
            s.set(kw.pop("field"), **kw)
    assert s.get(all=True, raw=True) == before
    assert s.changes() == []


def test_set_then_program_uses_the_value(tmp_path):
    exe = build_cobul(own_program("TYPES"), tmp_path)
    with Controller() as ctl:
        s = ctl.start([exe], cwd=tmp_path, env=clean_env(),
                      stdout=subprocess.PIPE)
        s.set("T-NUM-U", "42")
        s.set("T-FLAG-YES", True)
        s.set("T-CELL(2,3)", "9")
        s.run()
        out = s.proc.stdout.read().decode()
    assert "NUM-U=0042" in out and "FLAG IS YES" in out
    assert "CELL(2,3)=09" in out
