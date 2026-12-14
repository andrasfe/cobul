"""Specter's witnesses, replayed on a stock build and on cobul builds.

A witness is one of Specter's stored test cases.  specter_witnesses.py
feeds each one, through Specter's own code, to Specter's mock-instrumented
program compiled by stock GnuCOBOL and by cobul, and compares exit status,
standard output and standard error; it also checks cobul's paragraph trace
against Specter's own paragraph probes.  See that script for the details.

The same comparison is made on every input Specter's own witness search
tries (six algorithms, 206 inputs a program) for CBACT01C and COSGN00C.
For CBSTM03A that takes a quarter of an hour, a quarter of its inputs
making the program loop until the timeout; run it by hand:

    python3.11 specter_witnesses.py --search CBSTM03A --timeout 8

Needs ~/specter and ~/specter-algos, and a Python that has PyYAML (which
Specter's experiments import); skipped otherwise.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

import specter_witnesses as sw

SCRIPT = Path(sw.__file__)


def _has_yaml() -> bool:
    try:
        import yaml  # noqa: F401
        return True
    except ImportError:
        return False


needs_specter = pytest.mark.skipif(
    not (sw.SPECTER.exists() and sw.ALGOS.exists() and _has_yaml()),
    reason="Specter, specter-algos or PyYAML is not here")


def run_script(tmp_path_factory, *args):
    out = tmp_path_factory.mktemp("witness") / "report.json"
    subprocess.run([sys.executable, SCRIPT, "--json", out, *args],
                   capture_output=True, timeout=3000)
    return {r["program"]: r for r in json.loads(out.read_text())}


@pytest.fixture(scope="module")
def reports(tmp_path_factory):
    return run_script(tmp_path_factory)


@pytest.fixture(scope="module")
def searches(tmp_path_factory):
    return run_script(tmp_path_factory, "--search", "CBACT01C",
                      "--search", "COSGN00C")


# program: witnesses in its store(s)
EXPECTED = {"COSGN00C": 10, "COTRN00C": 30, "COPAUA0C": 24, "CBSTM03A": 35}


@needs_specter
@pytest.mark.parametrize("program", sorted(EXPECTED))
def test_witnesses_behave_the_same_under_cobul(program, reports):
    r = reports[program]
    assert "error" not in r and "skipped" not in r, r
    assert r["witnesses"] == EXPECTED[program]
    assert r["mismatches"] == []
    # every witness whose run ends was run four more times: the cobul
    # build and the decisions build, each plain and traced
    ended = r["witnesses"] - r["timeouts"]
    assert r["cobul_runs"] == 4 * ended
    assert r["paragraph_checks"] == 2 * ended
    if r["timeouts"]:
        assert r["timeout_prefix_bytes"] > 0


@needs_specter
def test_stored_coverage_is_reproduced(reports):
    """specter-algos stores the paragraphs and branches of each witness:
    the stock build made here reproduces them, so the comparison above is
    a comparison on the runs Specter meant."""
    r = reports["CBSTM03A"]
    assert r["recorded_coverage_differs"] == []
    assert r["recorded_coverage_reproduced"] == r["witnesses"] - r["timeouts"]


@needs_specter
def test_coactupc_cannot_be_replayed(reports):
    """Specter has 179 witnesses for COACTUPC but no mock of it that
    compiles (its build directory holds an unfinished one), so there is
    nothing to run them on.  If that changes, this test says so."""
    assert "skipped" in reports["COACTUPC"], reports["COACTUPC"]


@needs_specter
@pytest.mark.parametrize("program", ["CBACT01C", "COSGN00C"])
def test_every_input_of_the_witness_search_behaves_the_same(program,
                                                            searches):
    r = searches[program + " (search)"]
    assert "error" not in r, r
    assert r["mismatches"] == []
    assert r["witnesses"] > 100 and r["timeouts"] == 0
    assert r["cobul_runs"] == 4 * r["witnesses"]
    assert r["paragraph_checks"] == 2 * r["witnesses"]
    assert r["branches_found"] > 0
