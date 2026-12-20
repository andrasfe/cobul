# cobul

cobul finds test inputs for a COBOL program, to help move it to Java or
another language.

You give it the program and its copybooks. It gives back a set of complete
runs of the program, called **witnesses**, that together take as many of the
program's branches as can be taken, and a **log** of what each run did.

It needs no CICS, no database, no data files and no called programs. It is a
fork of [GnuCOBOL](https://www.gnu.org/software/gnucobol/) 3.2.0.

## 1. Get it

```
git clone https://github.com/andrasfe/cobul.git
cd cobul
```

## 2. Build it

Install what the build needs, once:

| System | Command |
|---|---|
| macOS | `xcode-select --install`, then `brew install gmp berkeley-db json-c python` |
| Debian, Ubuntu | `sudo apt-get install git ca-certificates build-essential libgmp-dev libdb-dev libjson-c-dev libxml2-dev libncurses-dev python3 python3-pip` |

Then build:

```
cobul/build.sh
```

Python must be 3.11 or later. The build downloads one Python module, the Z3
solver, so it needs the internet once.

Built and tested on macOS (Apple silicon) and on Debian 13 (arm64).

**Or skip steps 1 and 2:** ready builds for macOS (Apple silicon) and
Debian 13 are on the [releases page](https://github.com/andrasfe/cobul/releases).
Unpack one anywhere and work from inside it:

```
tar -xzf cobul-0.1.0-macos-arm64.tar.gz
cd cobul-0.1.0-macos-arm64
```

`BUILD-INFO.txt` in it lists the few things that must be installed.

## 3. Run it

```
cobul/witgen.py \
    --source /path/to/PROGRAM.cbl \
    -I /path/to/copybooks \
    --out /path/to/witnesses \
    --logs /path/to/logs
```

| Argument | Meaning |
|---|---|
| `--source` | the COBOL program |
| `-I` | a folder of copybooks; repeat `-I` for each folder |
| `--out` | the folder for the witnesses |
| `--logs` | the folder for the logs |

Both folders are created if they do not exist. The search stops by itself
when it has nothing left to try, or after ten minutes (`--seconds N` changes
that).

## A second way of searching (new, on the `wholerun` branch)

Add `--method both` to the command above. Use it when the first way stops
early; on some programs it stops at a few percent.

```
cobul/witgen.py --method both \
    --source /path/to/PROGRAM.cbl -I /path/to/copybooks \
    --out /path/to/witnesses --logs /path/to/logs
```

`both` runs the new search for up to four fifths of the time, then lets the
first way go on from the witnesses it found. `--method direct` runs the new
search alone.

How to read what it leaves open, ask why one decision does not turn, and
let it choose each record as it is read (`COBUL_STEER=1`) is in
[`cobul/WITGEN.md`, section 8a](cobul/WITGEN.md#8a-the-whole-run-search---method-direct-or-both).

What it does, in order:

1. **Run the program once with empty input.** Every decision it takes
   reports the two values it compared and which data items held them.
2. **Change the input where a decision turned the run away.** The item gets
   the value it was compared with, or one next to it, and the program is run
   again from its start. A run that takes a new branch is kept as a witness.
   Inputs are the records the program is called with, **and what its file
   reads, `CALL`s and CICS commands give back**: the record of the last
   `READ` before the decision, a file status, a screen field. An item that
   was copied (`MOVE`, `READ ... INTO`) is traced back to where it came from,
   and an element of a table that is filled record after record to the
   record that filled it. When a change makes the program read one thing
   more (one more record), what was prepared for its later reads is put
   back on those reads.
3. **For a branch nobody has taken, look ahead in the code.** The compiler
   writes down the program's statements. From that list the search sees
   which decisions stand in front of the branch, and which earlier checks
   set the flag or return code it tests. It turns those one at a time.
4. **For a number the program works out** (an age from two dates), it finds
   which inputs go into it and moves them until the comparison flips.
5. **Show what no input can take.** A separate check (`cobul/reach.py`) goes
   through the code alone and proves which branches are unreachable, so
   nobody has to look for a test for them.

It uses no AI model. The same program gives the same witnesses every time.

Measured on the Medicare ESRD pricer that CMS publishes (21 programs):

| Program | First way | `--method direct` |
|---|---|---|
| `ESDRV212`, the driver | 1 of 108 branch outcomes | 101 of 108 in 7 seconds; the other 7 shown unreachable |
| `ESCAL212`, the 2021 calculation | 300 of 350 in 110 seconds | 327 of 350 in 27 seconds; the other 23 shown unreachable |
| all 21 programs together | not measured for all | 4,764 of 5,148 (92.5%); the other 384 shown unreachable |

Limits for now:

- **What is left, and why.** The log ends with a count of the open branches
  by the kind of thing that stops the nearest run (an input no tried value
  suited, a table element, a computed value, a switch other decisions set),
  and `blocked.jsonl` in the output folder has one line for each.
- **Not the default** yet.
- **"Unreachable" means: by no input, from a fresh start, with every
  subscript inside its table.** On the 21 CardDemo programs every branch the
  check calls unreachable is one the exact solver calls unreachable too, and
  none is taken by a witness. If a witness ever takes one, the log says so
  and all its claims for that program are withdrawn.

On CardDemo's file and CICS programs it now reaches what the first way
reaches, mostly faster (`CBACT01C` 45 of 46, `CBTRN01C` 71 of 72, `CBTRN02C`
105 of 106, `COSGN00C` 20 of 20, `COTRN02C` 92 of 96 against 93), and is
behind on one (`COCRDLIC` 215 of 228 against 224).

## What you get

**In the witnesses folder:**

| File | What |
|---|---|
| `w0000.tape.jsonl`, `w0001.tape.jsonl`, … | one witness each: the values the program starts with, and the result of everything it asks of the outside (each CICS command, SQL statement, file read, `CALL`) |
| `report.txt` | the summary: how many branches were taken, which witnesses are needed, and the command that replays a witness |
| `witnesses.jsonl` | the inputs of every witness, in one file |
| `not_reached.jsonl` | the branches no witness takes; those marked `impossible` can be taken by no input |

**In the logs folder:**

| File | What |
|---|---|
| `witgen.log` | everything the run printed |
| `w0000.trace.jsonl`, … | what that witness's run did, step by step: every paragraph entered, every decision with the values compared, every outside result used |
| `w0000.stdout`, … | what the program displayed in that run, if anything |

The trace is what to compare the translated program against.

## Try it

CardDemo's sign-on program is in this repository:

```
cobul/witgen.py \
    --source cobul/tests/corpus/carddemo/cbl/COSGN00C.cbl \
    -I cobul/tests/corpus/carddemo/cpy \
    -I cobul/tests/corpus/carddemo/cpy-bms \
    --out /tmp/witnesses \
    --logs /tmp/logs
```

After about a second it ends with:

```
program            COSGN00C
paragraphs reached 6 of 6
decision outcomes  20 of 20 in whole runs
                   0 more only inside a paragraph, with values set at its start
                   0 can be reached by no input; 0 left open
witnesses          12 found, 10 needed for the same coverage
```

The number found can differ by one or two from run to run; the number
needed stays the same.

## Anything else?

Usually not. Three cases need one more argument:

| Case | Add |
|---|---|
| The program is not CICS and takes its input from working-storage items | `--entry NAME` for each such item |
| A CICS program's communication area is longer than 2,000 bytes | `--bufsize N` |
| Ten minutes is too short, or too long | `--seconds N` |
| The run ends saying a worker process was ended for lack of memory | `--solvers 1 --threads 2`; if that is still too much, `--solvers 0` |

Memory is the one thing to watch. Most programs need little. A program that
loops over the records of several files can need a lot: for CardDemo's
`CBTRN02C` one solver process took 35 GB.

What it cannot do:

- **Programs that GnuCOBOL 3.2.0 cannot compile.** The compile error is shown.
- **Programs with `SORT … USING`/`GIVING` or `MERGE`.** It says so and stops.
- **Check the outside world.** A CICS, SQL or file result in a witness is
  what the program was given, not what a real system would return.
- **EBCDIC.** Everything is ASCII.

## More

| Read | For |
|---|---|
| [`cobul/WITGEN.md`](cobul/WITGEN.md) | the full guide to `witgen.py`: every option and file, replaying a witness, CICS, SQL, IMS and file programs |
| [`cobul/README.md`](cobul/README.md) | what the fork adds to the compiler: tracing a run, pausing it, reading and changing variables, running a paragraph again |
| [`SPEC.md`](SPEC.md) | the design |

To run the fork's own tests: `cd cobul/tests && pytest -q`. They need
`pytest` and a stock GnuCOBOL 3.2.0 to compare with (`COBUL_STOCK_COBC` names
its `cobc`; the default is Homebrew's).

## Licence

As GnuCOBOL: the compiler is under the GNU General Public License, the
runtime library (`libcob`) under the GNU Lesser General Public License; see
`COPYING` and `COPYING.LESSER`. GnuCOBOL's own README is in the file `README`.
The CardDemo programs under `cobul/tests/corpus/carddemo/` are Amazon's,
under the Apache License 2.0.
