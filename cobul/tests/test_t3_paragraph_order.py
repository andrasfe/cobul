"""T3: the right paragraphs, in the right order.

* Against stock GnuCOBOL: the paragraphs stock reports with -ftraceall are
  the paragraphs cobul's prog_enter, perform, fall_through and goto events
  name in ``to``, in the same order.
* Against the hand-written references for the 13 control-flow programs:
  every boundary, with its kind, lines and depth.
"""
from pathlib import Path

import pytest

from common import (FORK_COBC, clean_env, compile_prog, entered_paragraphs,
                    flow_programs, read_trace, run, small_programs,
                    stock_paragraphs, trace_summary)

REFERENCE = Path(__file__).parent / "reference" / "flow"


def cobul_trace(src, tmp_path):
    exe = compile_prog(FORK_COBC, src, tmp_path / "fork", flags=["-fcobul"])
    trace = tmp_path / "trace.jsonl"
    r = run([exe], cwd=tmp_path / "fork",
            env=clean_env({"COBUL_TRACE": str(trace)}))
    assert r.rc == 0
    return read_trace(trace)


@pytest.mark.parametrize("src", flow_programs() + small_programs(),
                         ids=lambda p: p.stem)
def test_t3_same_paragraphs_as_stock(src, tmp_path):
    want = stock_paragraphs(src, tmp_path / "stock")
    got = entered_paragraphs(cobul_trace(src, tmp_path))
    assert [p.upper() for p in got] == [p.upper() for p in want]


@pytest.mark.parametrize("src", flow_programs(), ids=lambda p: p.stem)
def test_t3_hand_written_reference(src, tmp_path):
    ref = (REFERENCE / (src.stem + ".txt")).read_text().split("\n")
    want = [line.strip() for line in ref
            if line.strip() and not line.startswith("#")]
    assert trace_summary(cobul_trace(src, tmp_path)) == want
