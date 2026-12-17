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
| `witnesses/COACTUPC_witgen/` | 181 tapes `witgen.py` found for `COACTUPC` | made here, see the end |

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

## Tapes found by witgen.py

`witnesses/COACTUPC_witgen/` is different in kind: nothing in it comes from
Specter. It holds what `cobul/witgen.py` found for CardDemo's `COACTUPC`
starting from nothing (the main README has the numbers):

- **`tapes.tar.gz`**: 142 tapes. Each is a whole run: a first line with the
  entry values (EIB fields and the communication area), then the result of
  every `CALL` the program makes, in order. `COBUL_TAPE` plays one. 138 of
  them keep all the coverage; the other 4 are runs a paragraph-only finding
  was made in.
- **`expected.json.gz`**: for each of the 138, the decision outcomes its run
  takes (decision id and outcome, as in `COACTUPC.cobul.json`), and how it
  was found; and `paragraph_only`, the 21 outcomes reached only inside a
  paragraph, each with the run, the arrival, the values set and the results
  supplied.
- **`report.txt`**: the search's own report, coverage per paragraph.

`test_witgen_corpus.py` plays every tape and compares, has the solver's model
retrace them, has it rule out the 38 outcomes no tape takes, and tries every
paragraph-only finding again.

`witnesses/COTRTLIC_witgen/` is the same for `COTRTLIC`, a list program that
reads pages of rows with two Db2 cursors: 66 tapes that take 317 of its 328
outcomes (the other 11 cannot be reached). `test_sql.py` plays them.

## CardDemo's programs with SQL

`carddemo/db2/` has the batch program `COBTUPDT`, which reads a file and updates
a table, and the three CICS programs of CardDemo that use embedded SQL
(`COPAUS2C`, `COTRTLIC`, `COTRTUPC`), with their copybooks, map copybooks and
DCLGEN members, from `app/app-transaction-type-db2` and
`app/app-authorization-ims-db2-mq`; same licence as the rest (`LICENSE`,
`NOTICE`).

## CardDemo's programs with EXEC DLI

`carddemo/ims/` has the four that use IMS through `EXEC DLI`: the batch program
`CBPAUP0C` and the CICS programs `COPAUA0C`, `COPAUS0C` and `COPAUS1C`, with
their copybooks, from `app/app-authorization-ims-db2-mq`; same licence.
`CIPAUDTY` is in `carddemo/db2/cpy`. IBM's MQ copybooks, which `COPAUA0C`
needs, are not part of CardDemo: `cobul/cics/mq` has stand-ins.
