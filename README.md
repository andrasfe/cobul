# cobul

cobul is a fork of [GnuCOBOL](https://www.gnu.org/software/gnucobol/) 3.2.0,
made to help move COBOL programs to Java or another language.

It adds two things to GnuCOBOL:

1. **Programs you can watch and steer while they run.** A program compiled
   with `-fcobul` reports every paragraph it goes through. It can be paused
   between paragraphs, and at a pause you can read and change any variable,
   or run the same paragraph again with other values.
2. **A test-input finder.** `cobul/witgen.py` takes the source of a COBOL
   program and finds inputs that, together, take as many of its branches as
   can be taken. It needs no CICS, no database, no files and no called
   programs.

Compiled without `-fcobul`, a program gets the same C code as from GnuCOBOL
3.2.0, so nothing changes for programs that do not ask for it.

## Build

```
cobul/build.sh
```

This builds the compiler into `_inst/`; the compiler is `_inst/bin/cobc`.

- **Needs:** a C compiler, make, GMP, Berkeley DB, json-c, libxml2, ncurses.
  With Homebrew: `brew install gmp berkeley-db json-c`.
- **Also downloads** the Z3 solver's Python module from PyPI into
  `_inst/python`. `cobul/build.sh --no-z3` skips that; the test-input finder
  then still works but finds less.
- **Tested on** macOS (Apple silicon). Linux is untested.

All commands below are run from the top of this repository.

## 1. Find test inputs for a program

```
cobul/witgen.py --source cobul/tests/corpus/carddemo/cbl/COSGN00C.cbl \
    -I cobul/tests/corpus/carddemo/cpy -I cobul/tests/corpus/carddemo/cpy-bms \
    --out /tmp/found
```

`COSGN00C` is the sign-on screen of AWS CardDemo, a CICS program. After about
a second it prints:

```
program            COSGN00C
paragraphs reached 6 of 6
decision outcomes  20 of 20 in whole runs
                   0 more only inside a paragraph, with values set at its start
                   0 can be reached by no input; 0 left open
witnesses          12 found, 10 needed for the same coverage
```

- **A witness** is one complete run of the program: the values it starts
  with, and the result of everything it asks of the outside (each CICS
  command, SQL statement, file read, `CALL`).
- **A tape** is the small file that holds a witness. `/tmp/found/w0000.tape.jsonl`
  and the others each replay one run exactly. `/tmp/found/report.txt` gives
  the command to replay them.
- **Branches no input can take** are reported as impossible, so nobody has
  to look for a test for them.

For your own program, give its source, one `-I` for each copybook directory,
and an output directory. On CardDemo's largest screen, `COACTUPC` (4,236
lines), it took 736 of 774 decision outcomes in about two minutes and showed
that no input reaches the other 38.

The full guide is [`cobul/WITGEN.md`](cobul/WITGEN.md).

## 2. Trace a run

```
_inst/bin/cobc -x -fcobul -std=ibm -Wno-dialect -frelax-syntax-checks \
    -o /tmp/test04 cobul/tests/corpus/small/test04_perform.cbl
COBUL_TRACE=/tmp/trace.jsonl /tmp/test04
```

The program runs and prints as usual. `/tmp/trace.jsonl` gets one line for
each move between paragraphs:

```json
{"seq":1,"ev":"prog_enter","prog":"TEST04","src":"test04_perform.cbl","to":{"para":"MAIN-PARA","line":9}}
{"seq":2,"ev":"boundary","prog":"TEST04","src":"test04_perform.cbl","kind":"perform","from":{"para":"MAIN-PARA","line":10},"to":{"para":"ADD-ONE","line":20},"depth":1}
{"seq":3,"ev":"boundary","prog":"TEST04","src":"test04_perform.cbl","kind":"return","from":{"para":"ADD-ONE","line":21},"to":{"para":"MAIN-PARA","line":10},"depth":0}
```

Each line says which paragraph was left, which one runs next, and how
control got there (`perform`, `return`, `fall_through`, `goto`). Calls, file
operations and `ACCEPT` are logged too.

The compiler also writes `/tmp/TEST04.cobul.json`, a list of every variable
in the program.

## 3. Pause a program, change a variable, run a paragraph again

Save this as `/tmp/demo.py`:

```python
from cobulctl import Controller

with Controller() as ctl:
    s = ctl.start(["/tmp/test04"])
    s.set("WS-COUNTER", "10")              # a value the program starts with
    stop = s.run_to("CALC-PARA")           # pause just before this paragraph
    print("paused before:", stop["event"]["to"]["para"])
    print("changed so far:", [(f["name"], f["value"]) for f in s.changes()])

    m = s.mark()                           # remember this point
    for value in ("1", "500"):
        copy = s.rerun(m)                  # a fresh copy of the run from the mark
        copy.set("WS-COUNTER", value)
        copy.finish()                      # run the paragraph to its end
        print("WS-COUNTER", value, "->", copy.value("WS-COUNTER"))
        copy.drop()
    s.drop(m)
    s.run()                                # the original run carries on
```

Run it with `PYTHONPATH=cobul python3 /tmp/demo.py`. Besides the program's
own output it prints:

```
paused before: CALC-PARA
changed so far: [('WS-COUNTER', '13'), ('WS-SUM', '15'), ('WS-I', '6')]
WS-COUNTER 1 -> 101
WS-COUNTER 500 -> 600
```

`CALC-PARA` adds 100 to `WS-COUNTER`. The paragraph ran twice more, each time
from the same point with another value, and the original run was not
disturbed.

A run in which a variable was changed after the start is marked as *edited*.
It shows what a paragraph does with those values; it does not show that the
program can get there from its start.

## What else it does

| Feature | How |
|---|---|
| Supply the result of a file operation, `CALL` or `ACCEPT` instead of doing it | the controller, or a tape (`COBUL_TAPE=<file>`) |
| Report each decision with the values compared | compile with `-fcobul -fcobul-decisions` |
| CICS programs (`EXEC CICS`) | each command becomes a call that the controller or a tape answers |
| Embedded SQL (`EXEC SQL`) and IMS (`EXEC DLI`) | the same way |
| Try many values for one paragraph | `cobul/parafuzz.py` |

All of these are described in [`cobul/README.md`](cobul/README.md).

## What it does not do

- **Follow GnuCOBOL.** The fork is fixed at 3.2.0.
- **Run called programs or a real CICS, Db2 or IMS.** Their results come from
  the witness. Whether the real system would give that result is not checked.
- **Programs with `SORT ... USING`/`GIVING` or `MERGE`** are refused by the
  test-input finder.
- **EBCDIC.** Everything is ASCII, one character per byte.
- **Programs that GnuCOBOL 3.2.0 cannot compile.**

## Where things are

| Path | What |
|---|---|
| [`cobul/WITGEN.md`](cobul/WITGEN.md) | guide to the test-input finder |
| [`cobul/README.md`](cobul/README.md) | everything else: events, variables, the controller's commands, tapes, CICS, SQL, results, speed |
| [`SPEC.md`](SPEC.md) | the design the fork was built from |
| `cobul/*.py` | the tools: `witgen.py`, `parafuzz.py`, `solve.py`, `cobulctl.py` |
| `cobul/tests/` | the fork's tests, and the COBOL programs they run on (`corpus/`) |
| `libcob/cobul.c` | the runtime part of the fork |
| `cobc/codegen.c`, `cobc/typeck.c`, `cobc/flag.def` | the compiler part: search for `cobul` |

Everything else is GnuCOBOL 3.2.0 as released.

## Tests

```
cd cobul/tests && pytest -q
```

1,243 tests, about a quarter of an hour. They need `pytest`, and a stock
GnuCOBOL 3.2.0 to compare the fork with (`/opt/homebrew/bin/cobc`, or set
`COBUL_STOCK_COBC`).

## Licence

As GnuCOBOL: the compiler is under the GNU General Public License, the
runtime library (`libcob`) under the GNU Lesser General Public License. See
`COPYING` and `COPYING.LESSER`. GnuCOBOL's own README is in the file `README`.

The CardDemo programs under `cobul/tests/corpus/carddemo/` are Amazon's,
under the Apache License 2.0.
