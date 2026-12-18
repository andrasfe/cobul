"""Specter's witnesses from the corpus, on a stock build and cobul builds.

For every data file in corpus/witnesses/<program>/inputs.tar.gz the mock
program is run as compiled by stock GnuCOBOL, by cobul (-fcobul) and by
cobul with decisions.  Checked for each:

* the cobul builds give the stock build's exit status, standard output
  and standard error, with no COBUL_ variable set and with tracing on;
* the paragraphs cobul's trace says were entered are, in order, the ones
  the mock's own SPECTER-TRACE probes report;
* a witness that makes the program loop without end prints the same on
  both builds for as long as both are left running.

For CBSTM03A the stores record each witness's paragraphs and branches;
the stock run must reproduce them.

Nothing outside the repository is needed.  test_specter_witnesses.py does
the same from Specter's own files, when Specter is on the machine.
"""
import json
import tarfile

import pytest

from common import CORPUS
from specter_witnesses import SPECTER_FLAGS, Comparison, compile_three

WITNESSES = CORPUS / "witnesses"
# Specter's witnesses: the directories with a mock program (the tapes
# witgen.py found have their own test, test_witgen_corpus.py)
PROGRAMS = sorted(p.name for p in WITNESSES.iterdir()
                  if (p / "mock.cbl").exists())

# program: number of inputs, how many of them do not end (on macOS; on
# Linux some of CBSTM03A's inputs make the mock reference invalid memory,
# and the system ends the run in the stock build and the fork alike)
EXPECTED = {"CBACT01C_search": (206, 0), "CBSTM03A": (35, 6),
            "COPAUA0C": (24, 0), "COSGN00C": (10, 0),
            "COSGN00C_search": (206, 0), "COTRN00C": (30, 0)}


def flags_for(program):
    # specter-algos builds CBSTM03A without -std=ibm
    return [] if program == "CBSTM03A" else SPECTER_FLAGS


@pytest.fixture(scope="module", params=PROGRAMS)
def replay(request, tmp_path_factory):
    """Every input of one program run on the three builds."""
    program = request.param
    d = tmp_path_factory.mktemp(program)
    mock = WITNESSES / program / "mock.cbl"
    builds = compile_three(mock, d, program.split("_")[0], [],
                           flags_for(program))
    with tarfile.open(WITNESSES / program / "inputs.tar.gz") as tar:
        tar.extractall(d / "inputs")
    compare = Comparison(program, builds, mock, timeout=4)
    stock_outputs = []
    for dat in sorted((d / "inputs").glob("*.dat")):
        rc, out, _ = compare(dat, dat.stem)
        stock_outputs.append((dat.stem, rc, out))
    return program, compare.report(), stock_outputs


def test_corpus_is_complete():
    assert PROGRAMS == sorted(EXPECTED)


def test_witnesses_behave_the_same_under_cobul(replay):
    program, r, _ = replay
    inputs, unending = EXPECTED[program]
    assert r["mismatches"] == []
    assert r["witnesses"] == inputs
    if not r["crashes"]:
        assert r["timeouts"] == unending
    cut_off = r["timeouts"] + r["crashes"]
    ended = inputs - cut_off
    # each ending witness: cobul and decisions builds, plain and traced
    assert r["cobul_runs"] == 4 * ended
    assert r["paragraph_checks"] == 2 * ended
    if cut_off:
        assert r["timeout_prefix_bytes"] > 0


def test_stored_coverage_is_reproduced(replay):
    """The paragraphs and branches recorded with each CBSTM03A witness."""
    program, _, stock_outputs = replay
    if program != "CBSTM03A":
        pytest.skip("only specter-algos stores record coverage")
    recorded = {}
    for store in sorted((WITNESSES / program / "stores").glob("*.jsonl")):
        for line in store.read_text().splitlines():
            tc = json.loads(line)
            recorded[tc["id"]] = tc
    checked = 0
    for stem, rc, out in stock_outputs:
        if rc is None or rc < 0:
            continue            # cut off: its coverage depends on when
        tc = recorded[stem.split("_", 1)[1]]
        text = out.decode(errors="replace")
        paragraphs = {line[len("SPECTER-TRACE:"):].strip()
                      for line in text.splitlines()
                      if line.startswith("SPECTER-TRACE:")}
        branches = set()
        for line in text.splitlines():
            parts = line.strip().split(":")
            if parts[0] == "@@B" and len(parts) >= 3:
                branches.add(f"{parts[1]}:{parts[2]}")
        assert sorted(paragraphs) == tc["paragraphs_hit"], stem
        assert sorted(branches) == tc["branches_hit"], stem
        checked += 1
    crashed = sum(1 for _, rc, _ in stock_outputs
                  if rc is not None and rc < 0)
    # all 29 that end on macOS; fewer where the system ends some
    assert checked == 29 if not crashed else 20 <= checked < 29
