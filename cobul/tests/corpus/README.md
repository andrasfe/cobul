# Test corpus

The COBOL programs and witnesses the tests run on, kept in the repository so
the tests need nothing outside it (except a stock GnuCOBOL 3.2.0 to compare
with).

| Directory | What | From |
|---|---|---|
| `small/` | 58 small programs, no files, no copybooks | `~/specter/tests/cobol_validation/` |
| `flow/` | 13 control-flow programs | `~/frameladder/conformance/cases/` |
| `carddemo/cbl/` | 28 CardDemo programs: the 11 batch programs and the 17 that use CICS | AWS CardDemo, commit `59cc6c2`, `app/cbl/` |
| `carddemo/cpy/`, `cpy-bms/` | their copybooks | CardDemo `app/cpy`, `app/cpy-bms` |
| `carddemo/data/ASCII/` | the sample data four batch programs read | CardDemo `app/data/ASCII/` |
| `witnesses/` | Specter's mock programs and witnesses | below |

CardDemo is Amazon's, under the Apache License 2.0: `carddemo/LICENSE` and
`carddemo/NOTICE`. Left out of `carddemo/cbl/`: `CBEXPORT`, `CBIMPORT` and
`CBSTM03A`, which stock GnuCOBOL does not compile.

## Witnesses

A witness is one of Specter's test cases: values for a program's variables and
the results of its external operations. Specter runs it on a mock-instrumented
copy of the program that reads those from a data file.

Each directory of `witnesses/` holds:

- **`mock.cbl`**: Specter's mock program. It compiles without copybooks.
- **`inputs.tar.gz`**: one data file per witness, exactly as Specter's code
  generated it (`MOCKDATA` and `DD_MOCKDATA` name it when the program runs).
- **`store.jsonl`** or **`stores/`**: the witness store the inputs were made
  from, for reference.

| Directory | Inputs | Witnesses from |
|---|---|---|
| `COSGN00C/` | 10 | `~/specter/examples/COSGN00C_tests.jsonl` |
| `COTRN00C/` | 30 | `~/specter/examples/COTRN00C_tests.jsonl`; the mock was instrumented by Specter when the inputs were captured |
| `COPAUA0C/` | 24 | `~/specter/examples/tests.jsonl` |
| `CBSTM03A/` | 35 | `~/specter-algos/stores/*.jsonl`; 6 make the program loop without end |
| `CBACT01C_search/` | 206 | every input Specter's witness search (six algorithms, seed 42) tried |
| `COSGN00C_search/` | 206 | the same for COSGN00C |

`CBSTM03A/mock.cbl` is compiled with plain `cobc -x`, as specter-algos built
it; the others with the flags Specter uses (`-std=ibm -Wno-dialect
-frelax-syntax-checks -frelax-level-hierarchy`).

Not here: COACTUPC's 179 witnesses, because Specter has no mock of that
program that compiles, and the 206 search inputs of CBSTM03A, a quarter of
which never end.

`test_witness_corpus.py` runs every input on the mock compiled by stock
GnuCOBOL, by cobul and by cobul with decisions. The inputs were captured with
`specter_witnesses.py --save-inputs`, which regenerates them from Specter.
