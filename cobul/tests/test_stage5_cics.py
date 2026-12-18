"""Stage 5: CICS programs (SPEC.md section 11).

The preprocessor turns EXEC CICS into CALL 'CICS', stand-in copybooks
replace IBM's, and a controller plays the part of CICS through stage 3's
external_pending stops.
"""
import subprocess
import sys

import pytest

from cobulctl import CobulError, Controller
from common import (BASE_FLAGS, CARDDEMO_DIR, FORK_COBC, REPO, clean_env,
                    carddemo_includes, own_program, run,
                    nesting_flags)

CICS = REPO / "cobul" / "cics"
sys.path.insert(0, str(CICS))

from cicsctl import Command          # noqa: E402
from cicspp import parse_command, preprocess   # noqa: E402

CICS_PROGRAMS = sorted(
    p for p in (CARDDEMO_DIR / "cbl").iterdir()
    if p.suffix.lower() == ".cbl"
    and "EXEC CICS" in p.read_text(errors="replace").upper())

# deeply nested IFs in two of them exceed clang's default bracket depth,
# with stock GnuCOBOL as well
CFLAGS = nesting_flags(FORK_COBC)


def build_module(src, d, includes=()):
    """Preprocess a CICS program and compile it as a module."""
    d.mkdir(parents=True, exist_ok=True)
    out = d / (src.stem + ".cbl")
    text, pp = preprocess(src.read_text(encoding="latin-1"))
    out.write_text(text, encoding="latin-1")
    cmd = [FORK_COBC, "-m", "-fcobul", *BASE_FLAGS, *CFLAGS,
           "-I", CICS / "copy"]
    for inc in includes:
        cmd += ["-I", inc]
    r = run(cmd + ["-o", d / src.stem, out], cwd=d)
    assert r.rc == 0, r.err.decode()[-2000:]
    return pp


def build_driver(d):
    r = run([FORK_COBC, "-x", "-fcobul", *BASE_FLAGS, "-I", CICS / "copy",
             "-o", d / "CICSRUN", CICS / "CICSRUN.cbl"], cwd=d)
    assert r.rc == 0, r.err.decode()
    return d / "CICSRUN"


def test_carddemo_has_cics_programs():
    assert len(CICS_PROGRAMS) == 17


@pytest.mark.parametrize("src", CICS_PROGRAMS, ids=lambda p: p.stem)
def test_carddemo_cics_program_compiles(src, tmp_path):
    """Every CardDemo program that uses CICS preprocesses with its line
    numbers kept, and compiles with -fcobul."""
    original = src.read_text(encoding="latin-1")
    pp = build_module(src, tmp_path, carddemo_includes())
    text = (tmp_path / (src.stem + ".cbl")).read_text(encoding="latin-1")
    assert pp.moved == 0
    assert len(text.splitlines()) == len(original.splitlines())
    assert "EXEC CICS" not in "\n".join(
        l[7:72] for l in text.upper().splitlines() if l[6:7] not in ("*", "/"))
    assert pp.commands
    assert (tmp_path / (src.stem + ".cobul.json")).exists()


def test_parse_command():
    assert parse_command("RETURN") == [("RETURN", None)]
    assert parse_command(
        " READ DATASET (WS-FILE) INTO(WS-REC)\n  LENGTH(LENGTH OF WS-REC)"
        " RIDFLD(WS-KEY(1:4)) RESP(WS-RESP) ") == [
        ("READ", None), ("DATASET", "WS-FILE"), ("INTO", "WS-REC"),
        ("LENGTH", "LENGTH OF WS-REC"), ("RIDFLD", "WS-KEY(1:4)"),
        ("RESP", "WS-RESP")]
    assert parse_command("SEND TEXT FROM('A (B) C') ERASE") == [
        ("SEND", None), ("TEXT", None), ("FROM", "'A (B) C'"),
        ("ERASE", None)]
    with pytest.raises(ValueError):
        parse_command("READ INTO(WS-REC")


def test_preprocessed_text():
    text, pp = preprocess(own_program("CICSDEMO").read_text())
    assert pp.labels == ["NOT-FOUND-PARA", "ERROR-PARA"]
    assert [c["verb"] for c in pp.commands] == \
        ["HANDLE", "READ", "READ", "RETURN", "RETURN", "RETURN"]
    assert "IF WS-RESP = 13" in text                     # DFHRESP(NOTFND)
    assert "COPY DFHEIPDV." in text                      # no LINKAGE SECTION
    assert "'RETURN .' END-CALL GOBACK." in text
    assert all(len(line) <= 72 for line in text.splitlines())
    # one command is too dense for its own lines: reported, lines move
    assert pp.moved == 2


class Cics:
    """A controller playing CICS for one run of one program."""

    def __init__(self, d, program, tmp_path):
        self.ctl = Controller()
        self.s = self.ctl.start(
            [d / "CICSRUN", program], cwd=d,
            env=clean_env({"COB_LIBRARY_PATH": str(d)}),
            stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.s.stops(events=["external_pending"])
        self.commands = []
        self.screens = []

    def play(self, answer):
        """Run to the end.  answer(command, session) returns the keyword
        arguments of a supply; None supplies "done, nothing changed"."""
        s = self.s
        stop = s.cont()
        last = None
        while stop is not None:
            e = stop["event"]
            cmd = Command.of(e)
            if cmd:
                self.commands.append(cmd)
                stop = s.supply(**(answer(cmd, s) or {}))
            elif e["ev"] == "external_pending":
                stop = s.cont()
            else:
                last = e
                stop = s.cont()
        out, err = s.proc.communicate()
        self.ctl.close()
        return last, out, err


@pytest.fixture(scope="module")
def signon(tmp_path_factory):
    d = tmp_path_factory.mktemp("cosgn")
    build_driver(d)
    build_module(CARDDEMO_DIR / "cbl" / "COSGN00C.cbl", d, carddemo_includes())
    return d


USER_RECORD = ("ADMIN001" + "Ada".ljust(20) + "Admin".ljust(20)
               + "PASSWORD" + "A" + " " * 23)


def signon_answer(user, password, record=USER_RECORD, resp="0", seen=None):
    def answer(cmd, s):
        if cmd.verb == "RECEIVE":
            # what the terminal user typed arrives in the map
            return {"fields": {"USERIDI OF COSGN0AI": user,
                               "PASSWDI OF COSGN0AI": password},
                    "args": cmd.result(RESP="0", RESP2="0")}
        if cmd.verb == "READ":
            assert cmd["DATASET"] == "USRSEC  "
            if seen is not None:
                seen["key"] = cmd["RIDFLD"]
            if resp != "0":
                return {"args": cmd.result(RESP=resp)}
            return {"args": cmd.result(INTO=record, RESP="0")}
        if cmd.verb == "SEND" and cmd.has("MAP") and seen is not None:
            seen["message"] = s.value("ERRMSGO OF COSGN0AO").strip()
        return None
    return answer


def test_signon_first_entry_sends_the_screen(signon, tmp_path):
    cics = Cics(signon, "COSGN00C", tmp_path)
    seen = {}
    last, out, err = cics.play(signon_answer(None, None, seen=seen))
    assert [c.text for c in cics.commands] == [
        "ASSIGN APPLID()", "ASSIGN SYSID()",
        "SEND MAP() MAPSET() FROM() ERASE CURSOR",
        "RETURN TRANSID() COMMAREA() LENGTH()"]
    send = cics.commands[2]
    assert (send["MAP"], send["MAPSET"]) == ("COSGN0A", "COSGN00")
    assert cics.commands[3]["TRANSID"] == "CC00"
    assert seen["message"] == ""
    assert (last["ev"], last["how"], last["edited"]) == \
        ("prog_exit", "stop_run", False)
    assert (out, err) == (b"", b"")


def enter(signon, tmp_path, answer):
    cics = Cics(signon, "COSGN00C", tmp_path)
    cics.s.set("EIBCALEN", "8")              # entry values: a second entry,
    cics.s.set("EIBAID", "'")                # the user pressed ENTER
    last, out, err = cics.play(answer)
    assert last["edited"] is False
    return cics


def test_signon_admin_goes_to_the_admin_menu(signon, tmp_path):
    seen = {}
    cics = enter(signon, tmp_path,
                 signon_answer("admin001", "password", seen=seen))
    assert [c.verb for c in cics.commands] == ["RECEIVE", "READ", "XCTL"]
    assert seen["key"] == "ADMIN001"         # upper-cased by the program
    assert cics.commands[-1]["PROGRAM"] == "COADM01C"
    assert cics.commands[-1]["COMMAREA"].startswith("CC00COSGN00C")


def test_signon_user_goes_to_the_main_menu(signon, tmp_path):
    record = USER_RECORD.replace("PASSWORDA", "PASSWORDU")
    cics = enter(signon, tmp_path, signon_answer("user0001", "password", record))
    assert cics.commands[-1]["PROGRAM"] == "COMEN01C"


def test_signon_wrong_password(signon, tmp_path):
    seen = {}
    cics = enter(signon, tmp_path, signon_answer("admin001", "guess", seen=seen))
    assert seen["message"] == "Wrong Password. Try again ..."
    assert [c.verb for c in cics.commands][-2:] == ["SEND", "RETURN"]


def test_signon_user_not_found(signon, tmp_path):
    seen = {}
    cics = enter(signon, tmp_path,
                 signon_answer("ghost", "x", resp="13", seen=seen))
    assert seen["message"] == "User not found. Try again ..."


def test_signon_pf3_says_goodbye(signon, tmp_path):
    cics = Cics(signon, "COSGN00C", tmp_path)
    cics.s.set("EIBCALEN", "8")
    cics.s.set("EIBAID", "3")
    cics.play(lambda cmd, s: None)
    assert [c.text for c in cics.commands] == [
        "SEND TEXT FROM() LENGTH() ERASE FREEKB", "RETURN"]
    assert cics.commands[0]["FROM"].startswith("Thank you for using CardDemo")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    d = tmp_path_factory.mktemp("cicsdemo")
    build_driver(d)
    build_module(own_program("CICSDEMO"), d)
    return d


def test_handle_condition_jumps_to_the_paragraph(demo, tmp_path):
    def answer(cmd, s):
        if cmd.verb == "READ":
            # NOTFND: the first label of the HANDLE CONDITION
            return {"fields": {"COBUL-HANDLE": "1", "EIBRESP": "13"}}
        return None
    cics = Cics(demo, "CICSDEMO", tmp_path)
    last, out, err = cics.play(answer)
    handle = cics.commands[0]
    assert handle.text == "HANDLE CONDITION NOTFND() ERROR()"
    assert (handle["NOTFND"], handle["ERROR"]) == \
        ("NOT-FOUND-PARA", "ERROR-PARA")
    assert out == b"HANDLED NOT FOUND\n"
    assert last["edited"] is False


def test_resp_instead_of_a_jump(demo, tmp_path):
    def answer(cmd, s):
        if cmd.verb == "READ" and not cmd.has("RESP"):
            return {"args": cmd.result(INTO="FIRST")}
        if cmd.verb == "READ":
            return {"args": cmd.result(RESP="13")}
        return None
    cics = Cics(demo, "CICSDEMO", tmp_path)
    last, out, err = cics.play(answer)
    assert out == b"READ FIRST     \nRESP SAYS NOT FOUND\n"
    assert [c.verb for c in cics.commands] == \
        ["HANDLE", "READ", "READ", "RETURN"]


def test_supplied_fields_are_checked_before_anything_is_done(demo, tmp_path):
    cics = Cics(demo, "CICSDEMO", tmp_path)
    s = cics.s
    stop = s.cont()
    while Command.of(stop["event"]) is None:  # the driver's own operations
        stop = s.cont()
    assert Command.of(stop["event"]).verb == "HANDLE"
    with pytest.raises(CobulError, match="NO-SUCH-FIELD: no field"):
        s.supply(fields={"EIBRESP": "5", "NO-SUCH-FIELD": "1"})
    with pytest.raises(CobulError, match="EIBRESP: not a number"):
        s.supply(fields={"EIBRESP": "five"})
    assert s.value("EIBRESP") == "0"          # nothing was changed
    s.kill()
    cics.ctl.close()


def test_without_a_controller_the_call_fails(demo, tmp_path):
    """Nothing plays CICS: the first command abends, as a missing program."""
    r = run([demo / "CICSRUN", "CICSDEMO"], cwd=demo,
            env=clean_env({"COB_LIBRARY_PATH": str(demo)}))
    assert r.rc == 1 and b"'CICS' not found" in r.err


def test_receive_map_without_into_names_the_input_area():
    """RECEIVE MAP('NAME') with no INTO fills NAMEI.  The area is made an
    argument, as a written INTO is, so that a controller sees which data
    item the command fills.  A written INTO or SET, and a map name that
    is not a literal, are left as they are."""
    def args_of(command):
        text, pp = preprocess(
            "       PROCEDURE DIVISION.\n       P1.\n"
            f"           EXEC CICS {command}\n"
            "           END-EXEC.\n")
        call = " ".join(text.split())
        return pp.commands[0]["options"], call

    options, call = args_of("RECEIVE MAP('COSGN0A') MAPSET('COSGN00') RESP(WS-R)")
    assert options == ["MAP", "MAPSET", "RESP", "INTO"]
    assert "'RECEIVE MAP() MAPSET() RESP() INTO() .'" in call
    assert call.split("END-CALL")[0].split()[-1] == "COSGN0AI"
    assert args_of("RECEIVE MAP('M1') INTO(WS-AREA)")[0] == ["MAP", "INTO"]
    assert args_of("RECEIVE MAP('M1') SET(WS-PTR)")[0] == ["MAP", "SET"]
    assert args_of("RECEIVE MAP(WS-MAP-NAME) RESP(WS-R)")[0] == ["MAP", "RESP"]
    assert args_of("SEND MAP('M1') ERASE")[0] == ["MAP", "ERASE"]
