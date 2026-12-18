"""Shared helpers for the cobul tests.

Two compilers are compared throughout:

* stock: an untouched GnuCOBOL 3.2.0 (``COBUL_STOCK_COBC``, default the
  Homebrew one);
* fork: this repository's build (``COBUL_COBC``, default ``_inst/bin/cobc``).

The test programs are in ``corpus/``, copied from the places SPEC.md
section 10 names.  Each location can be overridden with an environment
variable.
"""
from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HOME = Path.home()

STOCK_COBC = os.environ.get("COBUL_STOCK_COBC", "/opt/homebrew/bin/cobc")
FORK_COBC = os.environ.get("COBUL_COBC", str(REPO / "_inst" / "bin" / "cobc"))

# The programs of SPEC.md section 10 and the witnesses, kept in the
# repository (corpus/README.md says where each came from).
CORPUS = Path(__file__).resolve().parent / "corpus"

SMALL_DIR = Path(os.environ.get("COBUL_SMALL_DIR", CORPUS / "small"))
FLOW_DIR = Path(os.environ.get("COBUL_FLOW_DIR", CORPUS / "flow"))
CARDDEMO_DIR = Path(os.environ.get("COBUL_CARDDEMO_DIR", CORPUS / "carddemo"))

# The flags SPEC.md section 7 gives.
BASE_FLAGS = ["-std=ibm", "-Wno-dialect", "-frelax-syntax-checks"]


def nesting_flags(cobc) -> list:
    """Flags for IFs nested deeper than clang's default limit, as two
    CardDemo programs have them: for clang only, gcc refuses them."""
    try:
        info = subprocess.run([str(cobc), "--info"], capture_output=True,
                              text=True, timeout=30).stdout
    except (OSError, subprocess.TimeoutExpired):
        return []
    cc = " ".join(line for line in info.splitlines()
                  if line.strip().startswith(("COB_CC", "C version"))).lower()
    if "clang" in cc or "llvm" in cc:
        return ["-A", "-fbracket-depth=1024"]
    return []

COBUL_ENV = ("COBUL_TRACE", "COBUL_TRACE_STATE", "COBUL_CTL",
             "COBUL_MAX_EVENTS")


def small_programs() -> list[Path]:
    return sorted(SMALL_DIR.glob("test*.cbl"))


def flow_programs() -> list[Path]:
    return sorted(FLOW_DIR.glob("*.cbl"))


def clean_env(extra: dict | None = None) -> dict:
    env = {k: v for k, v in os.environ.items()
           if not k.startswith("COBUL_") or k in ("COBUL_COBC",)}
    env.pop("COB_SET_TRACE", None)
    if extra:
        env.update(extra)
    return env


@dataclass
class Result:
    rc: int
    out: bytes
    err: bytes


def run(cmd, cwd=None, env=None, timeout=120, stdin=b"") -> Result:
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env or clean_env(),
                       input=stdin, capture_output=True, timeout=timeout)
    return Result(p.returncode, p.stdout, p.stderr)


def compile_prog(cobc, src: Path, outdir: Path, *, flags=(), exe=True,
                 name: str | None = None, includes=()) -> Path:
    """Compile ``src`` into ``outdir`` and return the executable (or module)."""
    outdir.mkdir(parents=True, exist_ok=True)
    out = outdir / (name or src.stem)
    cmd = [cobc, "-x" if exe else "-m", *BASE_FLAGS, *flags]
    for inc in includes:
        cmd += ["-I", inc]
    cmd += ["-o", out, src]
    r = run(cmd, cwd=outdir)
    if r.rc != 0:
        raise RuntimeError(
            f"compile failed: {' '.join(map(str, cmd))}\n{r.err.decode()}")
    return out


_USING = re.compile(r"^.{6} +PROCEDURE\s+DIVISION\s+USING", re.M | re.I)


def is_subprogram(src: Path) -> bool:
    """True when the program takes parameters, so it cannot be built as an
    executable and is built as a module instead."""
    return bool(_USING.search(src.read_text(errors="replace")))


def gen_c(cobc, src: Path, outdir: Path, *, flags=(), includes=()) -> dict:
    """Translate ``src`` to C only.  Returns {file name: text}."""
    outdir.mkdir(parents=True, exist_ok=True)
    cmd = [cobc, "-m" if is_subprogram(src) else "-x", "-C", *BASE_FLAGS,
           *flags]
    for inc in includes:
        cmd += ["-I", inc]
    cmd += ["-o", outdir / (src.stem + ".c"), src]
    r = run(cmd, cwd=outdir)
    if r.rc != 0:
        raise RuntimeError(
            f"translate failed: {' '.join(map(str, cmd))}\n{r.err.decode()}")
    return {p.name: p.read_text(errors="replace")
            for p in sorted(outdir.iterdir()) if p.suffix in (".c", ".h")}


_VERSION_LINES = re.compile(
    r"^(/\* (Generated at|GnuCOBOL build date|GnuCOBOL package date|"
    r"Compile command) .*\*/|"
    r"#define\s+COB_MODULE_(FORMATTED_DATE|DATE|TIME)\s.*)$", re.M)


def strip_versions(text: str) -> str:
    """Drop the lines of generated C that carry version strings, dates and
    the command line, which differ between any two compiler invocations."""
    return _VERSION_LINES.sub("", text)


CARDDEMO_BATCH = ["CBACT01C", "CBACT02C", "CBACT03C", "CBACT04C", "CBCUS01C",
                  "CBSTM03B", "CBTRN01C", "CBTRN02C", "CBTRN03C", "CSUTLDTC",
                  "COBSWAIT"]


def carddemo_programs() -> list[Path]:
    out = []
    for name in CARDDEMO_BATCH:
        for ext in (".cbl", ".CBL"):
            p = CARDDEMO_DIR / "cbl" / (name + ext)
            if p.exists():
                out.append(p)
                break
    return out


def carddemo_includes() -> list[Path]:
    return [CARDDEMO_DIR / "cpy", CARDDEMO_DIR / "cpy-bms"]


def all_programs() -> list[tuple[Path, list[Path]]]:
    """Every test program with the copybook directories it needs."""
    progs = [(p, []) for p in small_programs() + flow_programs()]
    progs += [(p, carddemo_includes()) for p in carddemo_programs()]
    return progs


def prog_id(param) -> str:
    return param[0].stem if isinstance(param, tuple) else param.stem


# ---------------------------------------------------------------- traces

import json


def read_trace(path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines()]


def trace_summary(events: list[dict]) -> list[str]:
    """One line per event, in the form the hand-written references use."""
    out = []
    for e in events:
        if e["ev"] == "prog_enter":
            out.append(f"enter {e['to']['para']}:{e['to']['line']}")
        elif e["ev"] == "boundary":
            kind = e["kind"]
            if e.get("altered"):
                kind = "goto-altered"
            out.append(f"{kind} {e['from']['para']}:{e['from']['line']} -> "
                       f"{e['to']['para']}:{e['to']['line']} "
                       f"depth={e['depth']}")
        elif e["ev"] == "prog_exit":
            out.append(f"exit {e['from']['para']}:{e['from']['line']} "
                       f"{e['how']}")
    return out


def entered_paragraphs(events: list[dict]) -> list[str]:
    """The paragraphs a run enters, in order: the first one, then the
    target of every perform, fall_through and goto boundary."""
    out = []
    for e in events:
        if e["ev"] == "prog_enter" or (
                e["ev"] == "boundary" and e["kind"] != "return"):
            out.append(e["to"]["para"])
    return out


_STOCK_PARA = re.compile(r"^Program-Id:\s+\S+\s+Paragraph:\s+(\S+)\s+Line:",
                         re.M)


def stock_paragraphs(src: Path, outdir: Path) -> list[str]:
    """The paragraphs stock GnuCOBOL reports with -ftraceall."""
    exe = compile_prog(STOCK_COBC, src, outdir, flags=["-ftraceall"])
    r = run([exe], cwd=outdir, env=clean_env({"COB_SET_TRACE": "Y"}))
    return _STOCK_PARA.findall(r.err.decode(errors="replace"))


def dir_files(d: Path, ignore=()) -> dict:
    """Contents of every file under d, to compare what two runs wrote."""
    out = {}
    for p in sorted(d.rglob("*")):
        if p.is_file() and p.name not in ignore:
            out[str(p.relative_to(d))] = p.read_bytes()
    return out


# ------------------------------------------------------- own test programs

PROGRAMS_DIR = Path(__file__).parent / "programs"


def own_program(name: str) -> Path:
    return PROGRAMS_DIR / (name + ".cbl")


def build_cobul(src: Path, outdir: Path, flags=(), includes=()) -> Path:
    return compile_prog(FORK_COBC, src, outdir, flags=["-fcobul", *flags],
                        includes=includes)


# --------------------------------------------- CardDemo programs that run

# The batch programs that can be run as they are: each reads one indexed
# file, loaded here from CardDemo's sample data.
#   program: (DD name of the input, data file, record length, key length,
#             DD names of its output files)
CARDDEMO_RUNS = {
    "CBACT01C": ("ACCTFILE", "acctdata.txt", 300, 11,
                 ["OUTFILE", "ARRYFILE", "VBRCFILE"]),
    "CBACT02C": ("CARDFILE", "carddata.txt", 150, 16, []),
    "CBACT03C": ("XREFFILE", "cardxref.txt", 50, 16, []),
    "CBCUS01C": ("CUSTFILE", "custdata.txt", 500, 9, []),
}

_LOADER = """\
       IDENTIFICATION DIVISION.
       PROGRAM-ID. LOADIDX.
      * Loads lines of text into an indexed file keyed on their start.
       ENVIRONMENT DIVISION.
       INPUT-OUTPUT SECTION.
       FILE-CONTROL.
           SELECT IN-FILE ASSIGN TO INFILE
               ORGANIZATION IS LINE SEQUENTIAL
               FILE STATUS IS WS-IN-STATUS.
           SELECT OUT-FILE ASSIGN TO OUTFILE
               ORGANIZATION IS INDEXED
               ACCESS MODE IS SEQUENTIAL
               RECORD KEY IS OUT-KEY
               FILE STATUS IS WS-OUT-STATUS.
       DATA DIVISION.
       FILE SECTION.
       FD  IN-FILE.
       01  IN-REC           PIC X({reclen}).
       FD  OUT-FILE.
       01  OUT-REC.
           05  OUT-KEY      PIC X({keylen}).
           05  FILLER       PIC X({rest}).
       WORKING-STORAGE SECTION.
       01  WS-IN-STATUS     PIC XX.
       01  WS-OUT-STATUS    PIC XX.
       01  WS-COUNT         PIC 9(5) VALUE 0.
       PROCEDURE DIVISION.
       MAIN-PARA.
           OPEN INPUT IN-FILE
           OPEN OUTPUT OUT-FILE
           PERFORM UNTIL WS-IN-STATUS NOT = '00'
               READ IN-FILE
                   NOT AT END
                       MOVE IN-REC TO OUT-REC
                       WRITE OUT-REC
                       ADD 1 TO WS-COUNT
               END-READ
           END-PERFORM
           CLOSE IN-FILE OUT-FILE
           DISPLAY 'LOADED ' WS-COUNT
           STOP RUN.
"""


def carddemo_setup(name: str, d: Path) -> dict:
    """Build one runnable CardDemo batch program with stock and with
    cobul, and load its indexed input file.  Returns what a test needs."""
    dd, data_name, reclen, keylen, outputs = CARDDEMO_RUNS[name]
    d.mkdir(parents=True, exist_ok=True)
    data = CARDDEMO_DIR / "data" / "ASCII" / data_name
    src = d / "LOADIDX.cbl"
    src.write_text(_LOADER.format(reclen=reclen, keylen=keylen,
                                  rest=reclen - keylen))
    loader = compile_prog(STOCK_COBC, src, d)
    index = d / "input.idx"
    r = run([loader], cwd=d, env=clean_env({"DD_INFILE": str(data),
                                            "DD_OUTFILE": str(index)}))
    records = [line.ljust(reclen) for line in data.read_text().splitlines()]
    assert r.out == b"LOADED %05d\n" % len(records), r.err
    # a stand-in for the assembler routine CBACT01C calls
    compile_prog(STOCK_COBC, own_program("COBDATFT"), d, exe=False)
    prog = [p for p in carddemo_programs() if p.stem == name][0]
    return {
        "name": name, "dir": d, "dd": dd, "index": index,
        "outputs": outputs, "records": records,
        "stock": compile_prog(STOCK_COBC, prog, d / "stock",
                              includes=carddemo_includes()),
        "fork": compile_prog(FORK_COBC, prog, d / "fork", flags=["-fcobul"],
                             includes=carddemo_includes()),
    }


def carddemo_env(cb: dict, rundir: Path, extra: dict | None = None) -> dict:
    """The environment of one run: where its files are."""
    rundir.mkdir(parents=True, exist_ok=True)
    env = {"DD_" + cb["dd"]: str(cb["index"]),
           "COB_LIBRARY_PATH": str(cb["dir"])}
    for dd in cb["outputs"]:
        env["DD_" + dd] = str(rundir / (dd.lower() + ".dat"))
    env.update(extra or {})
    return clean_env(env)
