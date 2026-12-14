"""T1 and M0: without -fcobul the fork is stock GnuCOBOL 3.2.0.

* T1: the generated C is identical, apart from dates and the command line.
* M0: the programs behave the same (output, error output, exit status).
"""
import pytest

from common import (FORK_COBC, STOCK_COBC, all_programs, compile_prog,
                    flow_programs, gen_c, prog_id, run, small_programs,
                    strip_versions)


@pytest.mark.parametrize("prog", all_programs(), ids=prog_id)
def test_t1_same_c_without_flag(prog, tmp_path):
    src, incs = prog
    stock = gen_c(STOCK_COBC, src, tmp_path / "stock", includes=incs)
    fork = gen_c(FORK_COBC, src, tmp_path / "fork", includes=incs)
    assert sorted(stock) == sorted(fork)
    for name in stock:
        a = strip_versions(stock[name]).replace(STOCK_COBC, "COBC")
        b = strip_versions(fork[name]).replace(FORK_COBC, "COBC")
        a = a.replace(str(tmp_path / "stock"), "DIR")
        b = b.replace(str(tmp_path / "fork"), "DIR")
        assert a == b, f"{name} differs"


@pytest.mark.parametrize("src", small_programs() + flow_programs(),
                         ids=lambda p: p.stem)
def test_m0_same_behaviour_without_flag(src, tmp_path):
    stock = run([compile_prog(STOCK_COBC, src, tmp_path / "stock")],
                cwd=tmp_path / "stock")
    fork = run([compile_prog(FORK_COBC, src, tmp_path / "fork")],
               cwd=tmp_path / "fork")
    assert (fork.rc, fork.out, fork.err) == (stock.rc, stock.out, stock.err)
