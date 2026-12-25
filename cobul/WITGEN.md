# witgen: end-to-end witnesses for a COBOL program

This page is for someone, or some agent, who has a COBOL program and its
copybooks and wants test inputs that exercise it. It needs nothing from the
rest of the documentation.

`witgen.py` takes the program's source and finds **witnesses**: complete
runs of the program that together take as many of its branches as it can
reach. Each witness is a small file (a **tape**) that replays the run
exactly, with no CICS, no database and no called programs present. It
starts from nothing: no seed inputs, no stored tests. And for branches no
input reaches it says so, so that you need not look for a test.

```
cobul/witgen.py --source app/cbl/COSGN00C.cbl -I app/cpy -I app/cpy-bms --out found
```

CardDemo is in this repository, so this runs as it stands from the
repository's top:

```
cobul/witgen.py --source cobul/tests/corpus/carddemo/cbl/COSGN00C.cbl \
    -I cobul/tests/corpus/carddemo/cpy -I cobul/tests/corpus/carddemo/cpy-bms \
    --out /tmp/found
```

For that program, CardDemo's sign-on, it prints after a second:

```
program            COSGN00C
paragraphs reached 6 of 6
decision outcomes  20 of 20 in whole runs
                   0 more only inside a paragraph, with values set at its start
                   0 can be reached by no input; 0 left open
witnesses          11 found, 10 needed for the same coverage
```

The steps, in short:

1. Make sure the compiler is built: `_inst/bin/cobc` exists, or run
   `cobul/build.sh` once.
2. Run the command above with the program's source, one `-I` for each
   directory of copybooks, and a directory for the results.
3. Read `found/report.txt`. In `found/report.txt.json`, `stats.real_mismatch`
   must be 0 and `witnesses_needed` lists the witnesses to keep.
4. Use the tapes: `found/wNNNN.tape.jsonl` replays one run each (section 5);
   `found/witnesses.jsonl` says what each one's inputs are.
5. For what was not covered, read `found/not_reached.jsonl` and
   `found/paragraph_only.jsonl` (section 6). Lines with `"impossible": true`
   need no test: no input takes that branch.

Contents: [what you need](#1-what-you-need) ·
[which programs](#2-which-programs-it-works-for) ·
[running it](#3-running-it) · [what it writes](#4-what-it-writes) ·
[replaying a tape](#5-replaying-a-tape) ·
[reading the results](#6-reading-the-results) ·
[CICS programs](#7-cics-programs) ·
[SQL](#7a-programs-with-embedded-sql) ·
[files](#7b-programs-with-files) ·
[IMS](#7c-programs-with-exec-dli-ims) ·
[ACCEPT](#7d-accept) ·
[how it works, and how long it takes](#8-how-it-works-and-how-long-it-takes) ·
[the whole-run search](#8a-the-whole-run-search---method-direct-or-both) ·
[when something goes wrong](#9-when-something-goes-wrong) ·
[from Python](#10-from-python) · [limits](#11-limits)

## 1. What you need

| | |
|---|---|
| The program's source | one `.cbl` file, fixed format |
| Its copybooks | the directories they are in, one `-I` each. For a CICS program that includes the BMS map copybooks, for one with SQL the members it `INCLUDE`s (DCLGEN output, also as `.dcl`). The source's own directory is searched without being named |
| The cobul compiler | `_inst/bin/cobc` of this repository. If it is not there, run `cobul/build.sh` once from the repository's top (a few minutes; needs a C compiler, make, GMP, Berkeley DB, json-c, libxml2, ncurses). A compiler elsewhere: `--cobc PATH` or `COBUL_COBC` |
| Memory | little for most programs. A solver process holds the whole program as formulas: a few hundred megabytes as a rule, but 7 GB for CardDemo's `CBTRN03C` and 35 GB for `CBTRN02C`, which loop over the records of several files. With too little memory the run ends and says so (section 9) |
| Python | 3.11 or later (run with 3.11, 3.13 and 3.14). Only the standard library is used, and the module `z3-solver` for what section 8 calls the solver. `cobul/build.sh` puts it into `_inst/python`; or `pip install z3-solver`. Without it witgen says so and works, but covers less and cannot tell what is impossible |

Nothing else: no CICS region, no files, no database. The stock GnuCOBOL
compiler will not do; the program has to be compiled by this fork, which
`witgen.py` does itself.

## 2. Which programs it works for

A witness is made of two kinds of input: **values the program is entered
with**, and **the result of everything it asks of the outside**: each
`CALL`, each CICS command, each SQL statement, each DL/I command, each file
statement, each `ACCEPT`. Programs whose
behaviour depends on those and nothing else are the ones witgen can work
on.

| Program | Works? | How |
|---|---|---|
| CICS program (`EXEC CICS` in the source) | yes | detected by itself. The entry values are the EIB (`EIBCALEN`, `EIBAID`) and the communication area; every `EXEC CICS` command is a call whose result the witness gives |
| Program whose inputs are working-storage items | yes | name the items that are inputs with `--entry NAME` (one each) |
| Program with parameters (`PROCEDURE DIVISION USING`) that is not CICS | yes | detected by itself. The parameters are inputs: a driver made for the program, `WITRUN`, passes them |
| Program that calls subprograms | yes | each `CALL` is answered from the witness, whether the subprogram exists or not. The subprogram is not run |
| Program that reads or writes files | yes | detected by itself. Every file statement is answered from the witness: its file status and, for a `READ`, the record. No file is needed and none is made. Section 7b |
| Program with `SORT ... USING` or `GIVING`, or `MERGE` | no | witgen says so: these read and write whole files without a statement to answer |
| Program with `EXEC SQL` (embedded Db2), with or without CICS | yes | detected by itself. Every SQL statement is a call whose result the witness gives: the SQLCODE and the values it returns. Add `-I` for the directory of the DCLGEN members. Section 7a |
| Program with `EXEC DLI` (IMS), with or without CICS | yes | detected by itself. Every command is a call whose result the witness gives: the status in `DIBSTAT` and the segment. Section 7c. IMS through `CALL 'CBLTDLI'` works too: it is a `CALL` |
| Program that uses MQ (`CALL 'MQGET'` and others) | yes | they are `CALL`s. If IBM's copybooks (`CMQV` and so on) are in no `-I` directory, stand-ins are used |
| Program that uses `ACCEPT` | yes | a parameter card, the date, the time are results too. Section 7d |
| Program whose `PROGRAM-ID. NAME` has no period after the name | yes | IBM's compiler takes that; the period is added |
| Program without any decision | yes | it has one run, and that is its witness |
| Program that looks at z/OS control blocks (`SET ADDRESS OF ... TO` a system pointer) | no | there are none here |
| Program that stock GnuCOBOL 3.2 cannot compile | no | the compile error is shown |

## 3. Running it

```
cobul/witgen.py --source PROG.cbl [-I DIR]... --out DIR [options]
```

`--out` is created. The program is compiled into `DIR/build`; if it has
`EXEC CICS`, `EXEC SQL` or `EXEC DLI`, it is first rewritten (each command
becomes a `CALL 'CICS'`, `'SQL'` or `'DLI'`, in its copybooks too)
and a small driver, `CICSRUN`, is compiled to enter it the way CICS would.
A program with parameters gets a driver of its own, `WITRUN`.

| Option | Default | Meaning |
|---|---|---|
| `--source FILE` | | the program |
| `-I DIR` | | a directory of copybooks; repeat for more |
| `--out DIR` | | where the witnesses and the report are written |
| `--logs DIR` | `DIR/logs` of `--out` | where the logs are written (section 4) |
| `--method NAME` | `paragraph` | how to search. `paragraph`: fuzz a paragraph, then find the inputs that give it those values (sections 8 and 11). `direct`: change the inputs of whole runs where a decision turned them away (entry records, results of READs, CALLs and commands), and show what no input can take (`direct.py`, `reach.py`; described in `README.md` of this directory). `both`: `direct` for up to four fifths of the time, then `paragraph` from the witnesses it found. `direct` is new: for where `paragraph` stops early. `follow`: each run that ended is gone through again with its inputs as unknowns, and for each decision on it the inputs that turn it there are worked out by Z3 and run (`follow.py`); from the run with nothing set, or with `--from found/witnesses.jsonl` from the witnesses of an earlier search. `all`: `direct` and `follow` in turns, each from all the witnesses there are; what one of them cannot do is what the other is for, and it takes most of the three (needs z3) |
| `--max-events N` | 200000 | a run that reports more events than this is given up. A program that goes through a long chain of tests for every record it reads may need more |
| `--run-seconds S` | 5 | a run that takes longer than this is given up |
| `--unreachable` | off | with `--method paragraph`: ask `reach.py` afterwards which outcomes no input takes (`--method direct` always asks first) |
| `--seconds N` | 600 | when to stop. The search stops earlier by itself when it has nothing left to try |
| `--threads N` | processors less two, at most 8 | runs made at the same time |
| `--solvers N` | half of `--threads`, and no more than one for every 6 GB of the machine's memory | processes that work out inputs from the code, beside the search. 0: none. Each can need a lot of memory (below) |
| `--entry NAME` | for CICS: `EIBCALEN`, `EIBAID` | an item of the main program that is an input. Not needed for CICS programs, nor for parameters |
| `--explain D,T` or `D,F` | | no search: say why decision D does not go that way (true or false) in an earlier run's witnesses. Needs `--explain-from`. Section 8a |
| `--explain-from FILE` | | the `witnesses.jsonl` of an earlier run, for `--explain`. `--explain-id N` picks witness N; without it the first that comes to the decision |
| `--scan DECISIONS` | | no search: which bytes of what a run was given does what these decisions compare depend on. Numbers, or `blocked` for those most open outcomes wait for. Needs `--scan-from`. Section 8a, step 8 |
| `--scan-from FILE` | | the `witnesses.jsonl` of an earlier run, for `--scan` |
| `--skip-paragraphs REGEX` | | the decisions of paragraphs whose name matches are not counted and not aimed at. For a program with code around it that is not its own. Section 8a, step 7 |
| `--goal-lines LINES` | | the same by lines: `120-3400,3900-4100`, or `@FILE` with such a list. Only decisions on these lines of the source count |
| `--original FILE` | | the same by the source as it was before that code was put in: only decisions that it has too count |
| `--ends NAME` | `CEE3ABD`, `ILBOABN0` | a program whose `CALL` does not return, such as an abend routine: the run ends there. Repeatable; adds to the two |
| `--bufsize N` | 2000 | CICS: how many bytes of the communication area are an input. Make it at least the length of the program's `DFHCOMMAREA` |
| `--program NAME` | the `PROGRAM-ID` in the source | |
| `--cobc PATH`, `--cobc-flag FLAG` | | another compiler; one more compiler flag (repeatable) |
| `--budget N`, `--jobs N`, `--seed N` | 400, 6, 1 | search effort: trials each time a paragraph is fuzzed, and how many runs each place is fuzzed from. Leave them alone: when the search runs out of things to try before `--seconds`, it raises the trials by itself (five times; and five times again if that found something) |

The compiler flags used are `-std=ibm -Wno-dialect -frelax-syntax-checks`
and, when the C compiler is clang (macOS), `-A -fbracket-depth=1024`: clang
stops at 256 nested brackets, which two CardDemo programs exceed.

A program that is already compiled can be given instead of `--source`:
`witgen.py --program NAME --out DIR [--cics] -- COMMAND [ARGS]`, where
COMMAND runs it and `NAME.cobul.json` is next to COMMAND. It must have been
compiled with `cobc -fcobul -fcobul-decisions -fcobul-code` (without the
last flag there is no solver).

While it runs it prints one line for each witness that reaches something
new, and at the end the report (also in `DIR/report.txt`). Everything it
prints is also in `witgen.log` in the logs directory.

## 4. What it writes

```
found/
  report.txt            the summary, and coverage paragraph by paragraph
  report.txt.json       the same numbers for a program to read
  witnesses.jsonl       every witness: its inputs and what its run takes
  wNNNN.tape.jsonl      one tape per witness
  paragraph_only.jsonl  outcomes reached only inside a paragraph (section 6)
  not_reached.jsonl     outcomes not reached at all
  blocked.jsonl         --method direct or both: why each open outcome is open (section 8a)
  ranges.jsonl          --method direct or both: values that turn a decision (section 8a)
  build/                the compiled program, PROG.cobul.json, compiler logs
```

And in the logs directory (`--logs`, or `found/logs`):

```
  witgen.log            everything witgen printed: progress and the report
  wNNNN.trace.jsonl     what witness NNNN's run did: every event, in order
  wNNNN.stdout          what the program displayed in that run, if anything
```

A trace is the list of events `COBUL_TRACE` writes: each move between
paragraphs, each decision with the values compared, each result taken from
the tape. It is the record to compare a translated program against. A trace
is some tens of kilobytes for a small program; a program with a large
communication area has more.

### `report.txt.json`

```json
{"program": "COSGN00C",
 "table": ".../found/build/COSGN00C.cobul.json",
 "replay": {"command": [".../found/build/CICSRUN", "COSGN00C"],
            "cwd": ".../found/build",
            "env": {"COB_LIBRARY_PATH": ".../found/build",
                    "COBUL_TAPE": "<a tape of this directory>",
                    "COBUL_TAPE_CALLS": "!COSGN00C",
                    "COBUL_TRACE": "<optional: a file for the events>"}},
 "paragraphs": 6, "paragraphs_reached": 6,
 "outcomes_possible": 20, "outcomes_covered": 20,
 "outcomes_paragraph_only": 0, "outcomes_impossible": 0,
 "outcomes_outside_table": 0, "model_strays": 0, "model_lacks": [],
 "witnesses": 11,
 "witnesses_needed": [9, 1, 2, 6, 0, 3, 4, 5, 7, 10],
 "not_reached": [],
 "stats": {"real_runs": 11, "real_mismatch": 0, "...": "..."},
 "history": [[0.7, 1, 1, 3], [0.8, 2, 4, 3]]}
```

- **`outcomes_possible`** is twice the number of decisions: each `IF`,
  `WHEN`, `UNTIL`, `AT END` and the like can be true or false.
- **`outcomes_impossible`**: how many outcomes no input reaches (section
  6). `null` when there was no solver. **`model_strays`**: 0 when the
  solver's model of the program made the decisions of every witness exactly
  as the program did; otherwise nothing is called impossible. Nor is it
  when **`model_lacks`** names outcomes that a run reached and the model has
  no path to.
- **`outcomes_outside_table`**: outcomes that only a subscript outside its
  table, or a length beyond the end of its item, could lead to.
- **`witnesses_needed`** is the smallest set of witnesses (their ids) that
  keeps all the coverage, best first. These are the ones to use as tests;
  the others were kept only as stepping stones.
- **`not_reached`** lists paragraphs no witness enters.
- **`stats.real_mismatch`** must be 0. Every witness is replayed from its
  tape with nothing else present, and this counts the replays whose
  outcomes differed from what the search saw.
- **`history`**: seconds, witnesses, outcomes, paragraphs, each time
  something new was reached.

### `witnesses.jsonl`

One line per witness:

```json
{"id": 7, "tape": "w0007.tape.jsonl",
 "origin": "PROCESS-ENTER-KEY@87: decision 9 part 1: WS-RESP-CD",
 "parents": [2],
 "inputs": {
   "entry": {"EIBCALEN": "1", "EIBAID": "'"},
   "calls": [
     {"call": "110:CICS RECEIVE MAP() MAPSET() RESP() RESP2() INTO() .",
      "fields": {"COSGN0AI.USERIDI": "\u0000", "COSGN0AI.PASSWDI": "\u0000",
                 "WS-VARIABLES.WS-RESP-CD": "13"}},
     {"call": "211:CICS READ DATASET() INTO() LENGTH() RIDFLD() KEYLENGTH() RESP() RESP2() ."},
     {"call": "198:CICS ASSIGN APPLID() ."},
     {"call": "202:CICS ASSIGN SYSID() ."},
     {"call": "151:CICS SEND MAP() MAPSET() FROM() ERASE CURSOR ."},
     {"call": "98:CICS RETURN TRANSID() COMMAREA() LENGTH() ."}]},
 "entry": {"EIBCALEN": "1", "EIBAID": "'"},
 "results": [{"fields": {"#88": "\u0000", "#94": "\u0000", "#7": "13"},
              "_cmd": "110:CICS RECEIVE MAP() MAPSET() RESP() RESP2() INTO() .",
              "_name": "CICS"},
             {"_cmd": "211:CICS READ DATASET() ...", "_name": "CICS"}, "..."],
 "outcomes": [[0, false], [1, true], [3, false], [4, false], [5, true], [6, false], [9, true]],
 "paragraphs": ["MAIN-PARA", "PROCESS-ENTER-KEY", "READ-USER-SEC-FILE",
                "SEND-SIGNON-SCREEN", "POPULATE-HEADER-INFO"]}
```

- **`inputs`** is the part to read. `entry`: the values the program is
  entered with. `buffer` (CICS, when a communication area is passed): the
  program's items that the communication area fills and that are not
  empty. `calls`: each `CALL` the run makes, in order, as *line:name
  command*, and what its result sets (`fields`), with `return_code` or
  `exception` when it has them. A call with nothing but `call` changed
  nothing and returned 0.
- **`entry`** and **`results`** are the same thing as the tape has it:
  items are named by number (`#88` is field 88 of `PROG.cobul.json`).
- **`outcomes`**: `[decision id, true or false]` for every decision outcome
  the run takes. **`paragraphs`**: the paragraphs it enters, in order.
- **`origin`** says how it was found: the paragraph and calling line that
  was fuzzed, and the comparison that led to it; `w0005 with ...` means an
  earlier witness with one more change of inputs; `worked out: IF at line
  2454 false` came from the solver. **`parents`**: the
  witnesses it was built from.
- Values are strings with one character for each byte: `"\u0000"` is a
  zero byte. A number is written as COBOL would move it (`"13"`,
  `"-12.50"`).

### A tape

```
{"op": "entry", "fields": {"EIBCALEN": "1", "EIBAID": "'"}}
{"name": "CICS", "fields": {"#88": "\u0000", "#94": "\u0000", "#7": "13"}}
{"name": "CICS"}
{"name": "CICS"}
{"name": "CICS"}
{"name": "CICS"}
{"name": "CICS"}
```

That is witness 7 above: the program is entered with a communication area
and ENTER pressed, the `RECEIVE MAP` comes back with RESP 13 and nothing
typed, and the five commands after it succeed and deliver nothing.

The first line gives the entry values (it is absent when there are none).
Every other line is the result of one `CALL`, in the order the program
makes them: `fields` sets items of the program as part of that result,
`args` (not used by witgen) would give the arguments, `return_code` the
return code. A tape can be edited by hand or written from scratch; see
"The tape" in `README.md` for all it can hold.

### `not_reached.jsonl` and `paragraph_only.jsonl`

```json
{"decision": 83, "outcome": true, "impossible": true, "solver": "impossible",
 "stmt": "IF", "line": 1960, "paragraph": "1230-EDIT-ALPHANUM-REQD",
 "paragraph_reached": false}
```

One line for each outcome no witness takes. `line` is the line in the
source (`"source": N` is added when the line is in a copybook: the N-th
entry of `sources` in `PROG.cobul.json`). `paragraph_reached: false` means
no run gets to the paragraph at all. `impossible` and `solver` are in both
files and are explained in section 6.

`paragraph_only.jsonl` is described in section 6.

## 5. Replaying a tape

`report.txt` ends its summary with the exact command, and
`report.txt.json` has it under `replay`. It is the compiled program run
with three environment variables:

```
cd found/build
COB_LIBRARY_PATH=$PWD \
COBUL_TAPE=../w0009.tape.jsonl \
COBUL_TAPE_CALLS='!COSGN00C' \
COBUL_TRACE=/tmp/w0009.trace.jsonl \
./CICSRUN COSGN00C
```

| Variable | Meaning |
|---|---|
| `COBUL_TAPE` | the tape |
| `COBUL_TAPE_CALLS='!PROG'` | every call is answered from the tape except the driver's call of the program itself. Always give it as shown |
| `COBUL_TAPE_OPS=call,file` | for a program with files: file statements are answered from the tape too; `call,accept` for one with `ACCEPT`, `call,file,accept` for both. `report.txt.json` has the right one under `replay` when it is needed. Without it the program opens real files and reads its real input |
| `COBUL_TRACE` | optional: every event of the run is written here, one JSON object a line |
| `COB_LIBRARY_PATH` | where the compiled program is (GnuCOBOL's own variable) |

For a program that is not CICS the command is the program itself
(`./PROG`) and the variables are the same.

The exit status is the program's own, usually 0. Other values:

| Status | Meaning |
|---|---|
| 96 | the tape does not fit the run: it ended before the program did, or an entry is for another call. Standard error says which |
| 97 | a controller was lost or killed the run (not when replaying) |
| 98 | `COBUL_MAX_EVENTS` was set and reached (a way to stop a loop) |

What the program `DISPLAY`s goes to standard output as usual. In the trace,
the lines of interest are:

```json
{"seq": 5, "ev": "decision", "prog": "COADM01C", "src": "COADM01C.cbl", "id": 0, "stmt": "IF",
 "at": {"para": "MAIN-PARA", "line": 86}, "outcome": false,
 "parts": [{"n": 1, "op": "=", "result": false, "left": "2000", "left_field": "EIBCALEN", "right": "0"}]}
{"seq": 7, "ev": "boundary", "prog": "COADM01C", "src": "COADM01C.cbl", "kind": "perform",
 "from": {"para": "MAIN-PARA", "line": 96}, "to": {"para": "RECEIVE-MENU-SCREEN", "line": 192}, "depth": 1}
{"seq": 9, "ev": "external", "prog": "COADM01C", "op": "call", "name": "CICS",
 "at": {"para": "RECEIVE-MENU-SCREEN", "line": 194}, "args": [...], "supplied": true, "tape": 2}
{"seq": 49, "ev": "prog_exit", "prog": "CICSRUN", "src": "CICSRUN.cbl",
 "from": {"para": "CICSRUN-MAIN", "line": 22}, "how": "stop_run", "return_code": 0,
 "edited": false, "tape_left": 0}
```

A `decision` has the comparisons it made in `parts`, with the values on
each side and, where the side is a data item, its name.

`tape_left` on the last line is the number of tape entries the run did not
use: 0 for a tape that fits. To check a set of witnesses, replay each and
compare the `(id, outcome)` pairs of its `decision` events for the program
with `outcomes` in `witnesses.jsonl`:

```python
import json, os, subprocess
from pathlib import Path

out = Path("found").resolve()
rep = json.loads((out / "report.txt.json").read_text())
wits = {w["id"]: w for w in map(json.loads, (out / "witnesses.jsonl").open())}
covered = set()
for wid in rep["witnesses_needed"]:
    trace = out / "replay.trace"
    env = {**os.environ, "COB_LIBRARY_PATH": rep["replay"]["cwd"],
           "COBUL_TAPE": str(out / wits[wid]["tape"]),
           "COBUL_TAPE_CALLS": "!" + rep["program"],
           "COBUL_TAPE_OPS": rep["replay"]["env"].get("COBUL_TAPE_OPS", "call"),
           "COBUL_TRACE": str(trace)}
    p = subprocess.run(rep["replay"]["command"], cwd=rep["replay"]["cwd"],
                       env=env, capture_output=True)
    got = {(e["id"], e["outcome"]) for e in map(json.loads, trace.open())
           if e["ev"] == "decision" and e["prog"] == rep["program"]}
    assert got == {tuple(x) for x in wits[wid]["outcomes"]}, wid
    covered |= got
assert len(covered) == rep["outcomes_covered"]
```

## 6. Reading the results

**Which decision is which.** `found/build/PROG.cobul.json` is the table the
compiler wrote:

- `decisions`: `{"id": 7, "stmt": "IF", "line": 223, "para": 5}`. `para` is
  an index into `paragraphs`; `"source": N` is present when the line is in a
  copybook.
- `paragraphs`: `{"id": 5, "name": "READ-USER-SEC-FILE", "line": 209,
  "reads": [...], "writes": [...]}`: the data items its statements read and
  write, by field number.
- `fields`: `{"id": 88, "name": "USERIDI", "qname": "COSGN0AI.USERIDI",
  "level": 2, "parent": 33, "offset": 200, "size": 8, "type":
  "alphanumeric", "picture": "X(8)", "line": 72, "source": 3}`.
- `sources`: the source files; entry 0 is the program.

Lines are those of the source as given: rewriting `EXEC` commands keeps the
line numbers.

**The report, paragraph by paragraph:**

```
   PROCESS-ENTER-KEY                    6 +  0 /   6
 ! 1230-EDIT-ALPHANUM-REQD              0 +  0 /   8
```

*outcomes taken in whole runs + outcomes reached only inside the paragraph
/ outcomes the paragraph has*. `!` marks a paragraph no witness enters.

**What an outcome can be.** Every outcome of every decision ends in one of
three places:

1. **Taken by a witness** (`outcomes_covered`). A whole run of the real
   program takes it, and the tape replays that run. This is coverage.
2. **Reached only inside a paragraph** (`paragraph_only.jsonl`). The search
   got there by setting values at the start of a paragraph, in the middle
   of a run, and could not find inputs of the program that produce those
   values. It shows what the paragraph does, not that the program can get
   there. Typical reasons: the value is not an input at all (a switch
   nothing sets, a message an earlier check already filled in), or it needs
   many inputs right at once and the search did not get them all. It is not
   counted as coverage. Each line says how to repeat it:

   ```json
   {"decision": 17, "outcome": false, "stmt": "WHEN", "line": 252,
    "paragraph": "MAIN-PARA", "arrival": [0, 0], "witness": 0,
    "tape": "w0000.tape.jsonl",
    "set": {"EIBCALEN": "1", "CDEMO-ADMIN-OPT-COUNT": "7"}, "results": {},
    "answers": "run", "derived": "decision 11 part 1: CDEMO-ADMIN-OPT-COUNT"}
   ```

   (From CardDemo's admin menu: the branch needs seven menu options, and
   the number of options is a constant of the program, not an input.)

   Run the witness `tape` until `paragraph` is entered from line
   `arrival[0]` for the `arrival[1]`-th time (counting from 0; line 0 is
   the program's own entry), set the items in `set`, give the calls inside
   the paragraph the `results` (numbered from 0 in the paragraph), and the
   outcome follows. `answers` says what those calls return otherwise: `run`,
   what they return in the witness, or `blank`, nothing. Section 10 shows
   the call that does this.
3. **Not reached** (`not_reached.jsonl`). Nothing got there. With
   `paragraph_reached: false`, no run enters the paragraph, and the first
   thing to check in the source is whether anything performs it: dead code
   shows up here.

**Impossible.** For outcomes of the second and third kind the solver says
what it found out, in `solver`:

| `solver` | `impossible` | Meaning |
|---|---|---|
| `impossible` | `true` | no entry values and no call results make the program do this. It needs no test. Typical: a paragraph nothing performs; a test for a value that an earlier check has already ruled out |
| `loops` | `false` | none do within 16 rounds of a loop that can go on for any number of them, and what further rounds could do was not ruled out |
| `outside` | `false` | none do, but for ones that make a subscript point outside its table. What happens then is not defined |
| `not followed` | `false` | none do as far as the program could be followed. The log names the statements that could not |
| `time`, `computations` | `false` | not decided: the question was too hard |
| `wrong` | `false` | an answer was found and did not work in the program |
| absent | `false` | not asked: the time was up, or there is no solver |

Take `impossible` with these conditions, which are the solver's picture of
the world: a command's RESP is between 0 and 128; the communication area is
not longer than `--bufsize`; a command changes the items it delivers into
(`INTO`, `RESP` and so on) and no others; a file statement gives one of the
statuses it can give (section 7b); a HANDLE label is taken once in a
run; today's date is today's. Every witness is checked against the model
(`model_strays`), and if one differs nothing is called impossible.

**What to do with what is not reached.** Nothing, where it is impossible.
For the rest, give it more time and threads if `history` shows coverage was
still growing near the end. Otherwise read the source at `line`: the
condition usually depends on something that is not an input (section 11).

## 7. CICS programs

Nothing has to be done for a CICS program beyond `-I` for its copybooks,
map copybooks included. What witgen does with it:

- **Each `EXEC CICS ... END-EXEC` becomes `CALL 'CICS'`**, its first
  argument the command with its options (`READ DATASET() INTO() RIDFLD()
  RESP() .`), the options' data items after it. There is no program called
  `CICS`: the witness answers each call. Line numbers do not change.
- **A command's result is what it sets.** A `RECEIVE MAP` result sets the
  fields of the map's input area; a `READ` result sets the record area; any
  command's result sets `RESP` (the item named in `RESP(...)`). A result
  that sets nothing is a command that succeeded and delivered nothing:
  RESP 0, areas untouched.
- **`RECEIVE MAP('NAME')` without `INTO`** is given `INTO(NAMEI)`, the
  map's input area, which is where CICS puts what was typed. The copybook
  of the map must define it, as it does for any program that compiles under
  CICS.
- **RESP values are numbers**: `0` normal, `13` NOTFND, `12` FILENOTFOUND,
  `14` DUPREC, `16` INVREQ, `22` LENGERR, `27` PGMIDERR, `36` MAPFAIL, `70`
  NOTAUTH, `84` DISABLED, and so on as in CICS.
- **One witness is one transaction**: the program is entered, runs to its
  `RETURN` or `XCTL`, and ends. A pseudo-conversational program is entered
  with what its previous turn left: that is the communication area, which
  is an input. So "the user has already seen the screen and now presses
  ENTER" is a witness with `EIBCALEN` above 0 and the communication area
  holding the state the program keeps there.
- **Entry values**: `EIBCALEN` (the communication area's length; 0 is the
  first entry) and `EIBAID` (the key pressed). Keys are single characters:
  ENTER `'`, CLEAR `_`, PA1 `%`, PA2 `>`, PF1 to PF9 `1` to `9`, PF10 `:`,
  PF11 `#`, PF12 `@`, PF13 to PF21 `A` to `I`, PF22 `[`, PF23 `.`, PF24
  `<`. These are the values of `DFHAID` in `cics/copy/DFHAID.cpy`, which is
  the copybook the program is compiled with.
- **`COBUL-HANDLE`** in a result means a `HANDLE CONDITION` or `HANDLE
  ABEND` label is taken after that command: its value is the number of the
  label, counted from 1 in the order the labels first appear in the
  program. This is how an abend is given. witgen takes a label only where
  CICS would: the one of `HANDLE ABEND` once (CICS switches it off when it is
  entered, until another `HANDLE ABEND`), one for a condition only after a
  command that can raise it and has neither `RESP` nor `NOHANDLE`.
- **An option that a command only reads is no result**: `FROM`, the name of a
  file. The communication area is one of `LINK`, not of `XCTL` or `RETURN`;
  the `LENGTH` of a `READ`, not of a `WRITE`.
- **An `XCTL` comes back when it fails** and the program has asked for that,
  with `RESP`, `NOHANDLE` or `HANDLE CONDITION`. An abend at an `XCTL` in a
  program with only `HANDLE ABEND` is not among the results tried.
- **`--bufsize`**: the first 2000 bytes of the communication area are
  treated as input. A program with a longer `DFHCOMMAREA` needs a larger
  number.

Coverage of the 17 CardDemo CICS programs, each from its source with the
command at the top of this page and `--seconds 60`
(`COACTUPC`: 300):

| Program | Lines | Paragraphs reached | Outcomes in whole runs | Impossible | Left open | Tapes needed | Seconds |
|---|---|---|---|---|---|---|---|
| `COACTUPC` | 4,236 | 95 of 101 | 736 of 774 | 38 | 0 | 134 | 131 |
| `COACTVWC` | 941 | 32 of 37 | 135 of 148 | 13 | 0 | 37 | 2 |
| `COADM01C` | 288 | 8 of 8 | 32 of 44 | 12 | 0 | 8 | 2 |
| `COBIL00C` | 572 | 16 of 16 | 57 of 58 | 1 | 0 | 18 | 2 |
| `COCRDLIC` | 1,459 | 36 of 41 | 224 of 228 | 0 | 4* | 42 | 31 |
| `COCRDSLC` | 887 | 30 of 36 | 139 of 156 | 17 | 0 | 39 | 1 |
| `COCRDUPC` | 1,560 | 45 of 47 | 273 of 288 | 15 | 0 | 60 | 4 |
| `COMEN01C` | 308 | 7 of 7 | 45 of 50 | 5 | 0 | 8 | 1 |
| `CORPT00C` | 649 | 10 of 10 | 62 of 70 | 8 | 0 | 23 | 2 |
| `COSGN00C` | 260 | 6 of 6 | 20 of 20 | 0 | 0 | 10 | 1 |
| `COTRN00C` | 699 | 16 of 16 | 137 of 142 | 5 | 0 | 26 | 2 |
| `COTRN01C` | 330 | 9 of 9 | 27 of 28 | 1 | 0 | 11 | 1 |
| `COTRN02C` | 783 | 18 of 18 | 93 of 96 | 3 | 0 | 40 | 2 |
| `COUSR00C` | 695 | 16 of 16 | 137 of 142 | 5 | 0 | 27 | 2 |
| `COUSR01C` | 299 | 9 of 9 | 27 of 28 | 1 | 0 | 13 | 1 |
| `COUSR02C` | 414 | 11 of 11 | 55 of 56 | 1 | 0 | 18 | 2 |
| `COUSR03C` | 359 | 11 of 11 | 37 of 38 | 1 | 0 | 15 | 1 |
| all 17 | | 375 of 399 | 2,236 of 2,366 | 126 | 4* | | 184 |

For 16 of them that is everything: each outcome is either covered by a run
or impossible, and the search ended there by itself. (*) The 4 in `COCRDLIC`
could only be reached with a subscript outside its table. No replay differed
from the run it was found in, and none of the solver's answers failed in the
program.

## 7a. Programs with embedded SQL

Nothing has to be done beyond `-I` for the members the program includes.

- **Each statement that runs becomes `CALL 'SQL'`.** Its first argument
  names the statement and what it is about, then one word for each item:

  ```
  EXEC SQL FETCH C-STAFF INTO :STAFF-ID, :PAY:PAY-IND END-EXEC
  MOVE 0 TO SQLCODE
  CALL 'SQL' USING BY CONTENT 'FETCH C-STAFF SQLCA() INTO() INTO() IND() .'
       BY REFERENCE SQLCA STAFF-ID PAY PAY-IND END-CALL
  ```

  `INTO()` is a host variable that receives a value, `IND()` its indicator
  (-1: null), `IN()` one whose value is only used.
- **A statement's result is what it sets**: `SQLCODE` (0, 100, -911, ...),
  `SQLSTATE` and whatever else of `SQLCA` the program looks at, and the host
  variables. A result that does not mention SQLCODE is a statement
  that worked: it is 0 then. Rows of a
  cursor are the results of one `FETCH` after the other:

  ```
  {"name": "SQL"}                                              OPEN
  {"name": "SQL", "fields": {"STAFF-ID": "0001", "PAY": "1500"}}
  {"name": "SQL", "fields": {"STAFF-ID": "0002", "PAY": "77"}}
  {"name": "SQL", "fields": {"SQLCODE": "100"}}                no more rows
  {"name": "SQL"}                                              CLOSE
  ```
- **No SQL is executed and none is checked.** A witness may return a row the
  `WHERE` clause would exclude, or values with a SQLCODE that means there are
  none. It tests what the program does with a result, not the statement.
- `INCLUDE` becomes `COPY`; `SQLCA` is supplied. `DECLARE` (tables, cursors,
  the declare section) is left out. `WHENEVER` becomes a test after each
  statement it holds for, in included members too.
- `DSNTIAC` and `DSNTIAR`, which make a text of the SQLCA, are calls like any
  other; the solver lets them change nothing but that text and the return
  code.

| Program (CardDemo) | Lines | SQL statements | Paragraphs reached | Outcomes in whole runs | Impossible | Left open | Tapes needed | Seconds |
|---|---|---|---|---|---|---|---|---|
| `COPAUS2C` | 244 | 2 | 2 of 2 | 6 of 6 | 0 | 0 | 4 | 1 |
| `COTRTUPC` | 1,702 | 4 | 63 of 65 | 257 of 282 | 25 | 0 | 61 | 11 |
| `COTRTLIC` | 2,098 | 10 | 59 of 63 | 317 of 328 | 11 | 0 | 68 | 169 |

The fourth, `COBTUPDT`, reads a file as well: it is in the next section.

## 7b. Programs with files

Nothing has to be done for them, and no file is needed.

- **Each file statement is answered from the tape**: `OPEN`, `CLOSE`, `READ`,
  `WRITE`, `REWRITE`, `DELETE`, `START`. Its result is the file status and,
  for a `READ` that works, the record:

  ```
  {"op": "file", "file": "TRAN-FILE", "stmt": "OPEN", "status": "00"}
  {"op": "file", "file": "TRAN-FILE", "stmt": "READ", "status": "00", "record": "D000017..."}
  {"op": "file", "file": "TRAN-FILE", "stmt": "READ", "status": "00", "fields": {"ITEM-ACCT": "000018"}}
  {"op": "file", "file": "TRAN-FILE", "stmt": "READ", "status": "10"}
  {"op": "file", "file": "TRAN-FILE", "stmt": "CLOSE", "status": "00"}
  ```

  Two ways to give a record: `record` is all of it as text, spaces to the
  end; `fields` sets items of the record, and the rest stays what the record
  area held before. witgen writes the second. `file` is the name in the
  `SELECT`. `AT END`, `INVALID KEY`, `READ ... INTO` and `USE` procedures do
  what they do after a real operation with that status.
- **Statuses are ones the statement can give**: a sequential `READ` gives
  00, 04, 10, 30, 46, 47, not 23. On top of them any 9: `"9"` and a
  second digit, or `"9"` and any byte, which is how VSAM's code arrives on
  z/OS and what `IF STATUS NOT NUMERIC` looks for. The list is
  `cobul/files.py`.
- **A record read by its key has that key.** Otherwise records are what the
  branch needs: **they are not checked against each other**. A sequential
  read of an indexed file may return keys out of order, a record written may
  not be there when it is read, a `READ` may work on a file whose `OPEN`
  failed. To run the program against real files, make them from the records
  on the tape and look at these three things.
- **Programs that end in an abend routine** end there: the tape has
  `{"name": "CEE3ABD", "stop": true}`, and the exit status is
  `return_code`, or 1. Without that, the run would go on after the abend as
  it never does on z/OS.
- **More records.** When a branch needs many (a page of a report is full, a
  counter reaches a number), the search repeats a record of a run, as often
  as the numbers the program compares things with suggest.
- **Impossible, with loops that have no end.** A program that reads to the
  end of a file can go round any number of times. The solver follows 16
  rounds; all further ones it takes together, as one round from a state in
  which everything the loop changes has any value it could have. What is
  impossible from there too is impossible.

| Program (CardDemo) | Lines | Paragraphs reached | Outcomes in whole runs | Impossible | Left open | Tapes needed | Seconds |
|---|---|---|---|---|---|---|---|
| `CBACT01C` | 430 | 16 of 16 | 45 of 46 | 1 | 0 | 12 | 1 |
| `CBACT02C` | 178 | 5 of 5 | 23 of 24 | 1 | 0 | 4 | 1 |
| `CBACT03C` | 178 | 5 of 5 | 23 of 24 | 1 | 0 | 4 | 1 |
| `CBACT04C` (parameters) | 652 | 22 of 22 | 93 of 94 | 1 | 0 | 19 | 2 |
| `CBCUS01C` | 178 | 5 of 5 | 23 of 24 | 1 | 0 | 4 | 1 |
| `CBSTM03B` (parameters) | 230 | 14 of 14 | 32 of 32 | 0 | 0 | 17 | 1 |
| `CBTRN01C` | 494 | 18 of 18 | 71 of 72 | 1 | 0 | 16 | 1 |
| `CBTRN02C` | 731 | 26 of 26 | 105 of 106 | 1 | 0 | 25 | 6 |
| `CBTRN03C` | 649 | 26 of 26 | 91 of 92 | 1 | 0 | 20 | 15 |
| `COBTUPDT` (SQL) | 237 | 9 of 9 | 32 of 32 | 0 | 0 | 11 | 1 |
| `PAUDBLOD` (IMS calls) | 369 | 16 of 17 | 37 of 38 | 1 | 0 | 8 | 2 |
| `PAUDBUNL` (IMS calls) | 317 | 10 of 11 | 26 of 26 | 0 | 0 | 6 | 4 |
| all 12 | | 172 of 174 | 601 of 610 | 9 | 0 | | 36 |

An impossible branch can be a bug. Eight of the nine are the `ELSE` of `IF
END-OF-FILE = 'N'` inside `PERFORM UNTIL END-OF-FILE = 'Y'`. In seven programs
nothing is in it. In `CBACT04C` it is where the last account would be updated:
a tape with one account shows its interest written as a transaction and the
account never rewritten. The ninth, in `PAUDBLOD`, is a check of a status that
a missing `END-IF` put inside `IF PAUT-PCB-STATUS = SPACES`: a child record
whose parent is not found is dropped without a word.

Three CardDemo programs with files are not here. `CBEXPORT` and `CBIMPORT`
name a record key that is not in the record, which GnuCOBOL does not compile;
`CBSTM03A` looks at z/OS control blocks.

## 7c. Programs with EXEC DLI (IMS)

Nothing has to be done for them, and no database is needed.

- **Each command becomes `CALL 'DLI'`**, the way SQL does:

  ```
  EXEC DLI GNP USING PCB(PCB-NO) SEGMENT(ORDER) INTO(ORDER-SEG)
           WHERE(ORDKEY = WS-KEY) END-EXEC
  MOVE SPACES TO DIBSTAT
  CALL 'DLI' USING BY CONTENT 'GNP ORDER DIB() INTO() PCB() WHERE() .'
       BY REFERENCE DLZDIB ORDER-SEG BY CONTENT PCB-NO WS-KEY END-CALL
  ```

  The program gets `DLZDIB`, the DL/I interface block with `DIBSTAT` in it,
  as from the translator.
- **A command's result is the status and the segment.** A result that does not
  mention `DIBSTAT` is a command that worked: it is blank then. Two segments
  and the end:

  ```
  {"name": "DLI", "fields": {"ORDER-NO": "0001", "ORDER-DAY": "26100"}}
  {"name": "DLI", "fields": {"ORDER-NO": "0002", "ORDER-DAY": "26101"}}
  {"name": "DLI", "fields": {"DIBSTAT": "GE"}}
  ```
- **Statuses**: blank or any two capitals and digits. The usual ones of each
  command are tried first (`cobul/dli.py`). **IMS does not give a program with
  `EXEC DLI` every status**: for many it ends the program (abend `DHxx`)
  instead. That list was not available when this was written, so it is not
  applied: a witness for a `WHEN OTHER` may have a status that a real system
  would have abended with. Check it against IBM's list before you draw a
  conclusion from such a branch.
- **No database is there and nothing is checked**: segments may come back in
  any order, one that was deleted may be returned, and a `WHERE` is not
  applied.

| Program (CardDemo) | Lines | DL/I commands | Paragraphs reached | Outcomes in whole runs | Impossible | Subscript outside | Left open | Tapes needed | Seconds |
|---|---|---|---|---|---|---|---|---|---|
| `CBPAUP0C` (batch, `ACCEPT`) | 386 | 5 | 16 of 17 | 46 of 46 | 0 | 0 | 0 | 11 | 18 |
| `COPAUS0C` (CICS) | 1,032 | 6 | 20 of 20 | 115 of 118 | 0 | 3 | 0 | 25 | 4 |
| `COPAUS1C` (CICS) | 604 | 7 | 15 of 15 | 58 of 58 | 0 | 0 | 0 | 17 | 1 |
| `COPAUA0C` (CICS, MQ) | 1,026 | 8 | 41 of 43 | 73 of 82 | 9 | 0 | 0 | 15 | 396 |

`COPAUS0C` keeps the first key of each page in a table of 20 and adds one to
the page number without looking: the three outcomes are ones that only a page
number outside the table could lead to.

`COPAUA0C` shows what is hard. Its input is an MQ message of 18 values with
commas between them, which it takes apart with `UNSTRING`: the solver works
out such a text backwards, from the values a branch needs. One of its
branches needs 501 messages in one run. The nine impossible outcomes are tests
for reasons to decline (card not active, account closed, fraud) that nothing
ever sets.

Reading what its branches need shows two faults in it, which a tape of two
messages confirms (`test_dli.py`): a card that is not on file is approved when
the message before it was for a good one, because the flag for "has a summary
segment" is not reset; and the second reply begins with the first customer's,
because the `STRING` pointer is not either.

## 7d. ACCEPT

`ACCEPT` is answered from the tape, whatever it is from: the console or
`SYSIN`, the date, the day, the time, the environment, the command line.

```
{"op": "accept", "source": "CONSOLE", "value": "030 R"}
{"op": "accept", "source": "DAY", "value": "26350"}
```

- `value` is the whole of what is accepted. `SYSIN` is `CONSOLE` here.
- **Dates and times are ones there are**: no day 366 in 2023, no hour 24. But
  several in one run are not checked against each other: `DATE` and `DAY` may
  name different days.
- **The tape has what each `ACCEPT` gave, also when no branch depends on it.**
  So it makes the same run on another day. That does not hold for `FUNCTION
  CURRENT-DATE`, see section 9.

## 8. How it works, and how long it takes

Two things go on at the same time:

- **The search.** Each paragraph is fuzzed where a run enters it; what is
  found there is traced back to the program's inputs and combined with what
  was found elsewhere.
- **The solver.** It has the program's statements as the compiler wrote
  them down (`PROG.cobul.code.json`), follows all paths at once with the
  inputs unknown, and so has, for each branch, the condition on the inputs
  under which it is taken. For branches not covered yet it asks the Z3
  solver for inputs that meet the condition, or for a proof that there are
  none. This is what gets "all 25 fields valid but the last".

Whatever either comes up with is run in the real program, and only what
that run shows counts. When every outcome is covered or impossible, the
search is over.

| Program | Size | Time | Result |
|---|---|---|---|
| `tests/programs/WITDEMO.cbl` | 5 paragraphs, 15 decisions | 1 s | 29 of 30 outcomes; 1 impossible |
| CardDemo `COSGN00C` | 6 paragraphs, 10 decisions | 1 s | 20 of 20 |
| CardDemo `COCRDUPC` | 47 paragraphs, 144 decisions, 1,560 lines | 4 s | 273 of 288; 15 impossible |
| CardDemo `CBTRN02C`, batch, six files | 26 paragraphs, 53 decisions, 731 lines | 6 s | 105 of 106; 1 impossible |
| CardDemo `COACTUPC` | 101 paragraphs, 387 decisions, 4,236 lines | 2 min 15 s | 736 of 774; 38 impossible. 700 after 78 s |

With `--solvers 0` most of these take the whole time they are given:
`COACTUPC` then stays at 718, and the menu programs spend a minute looking
for what is not there.

When something is left that the solver cannot decide, the search goes on
until it has nothing left to try or `--seconds` is up. It gets to the end in
stages: every place a paragraph is entered is fuzzed with 400 trials from up
to six runs; then, with time left, with 2,000 trials, and with 10,000 if the
2,000 found anything. More trials than that have not helped: ten times the
trials found nothing more in three CardDemo programs.

Each run of the program costs 2 to 3 ms, and a search can make hundreds of
thousands. `--threads` spreads them over processors.

## 8a. The whole-run search (`--method direct` or `both`)

Use it when the first search stops at a small part of the program. That
happens with large programs that take their orders from files: nothing in
a paragraph says which record leads to it.

**1. Run it.**

```
cobul/witgen.py --method both \
    --source PROG.cbl -I COPYBOOKS \
    --out found --seconds 1500
```

`both` gives this search up to four fifths of the time and the first search
the rest. `direct` runs it alone: use that to compare two runs, with
`--solvers 0` so that nothing else adds to the count. Give a large program
1,500 seconds or more. Nothing else has to be set: `--source` compiles the
program with all it needs. A program you compiled yourself needs `cobc
-fcobul -fcobul-decisions -fcobul-code -fcobul-probes`; without the last
flag the search runs, but cannot try values without a whole run for each.

**2. Read how far it got.** The report is as for the first search (section
6). The log ends with what is still open, and why:

```
direct: 2 outcomes left open; what stops the nearest run (details in blocked.jsonl):
direct:       2  an input: no value tried was the one
```

| The line says | Meaning | What to do |
|---|---|---|
| `an input: no value tried was the one` | a run comes to the decision; it tests something the program is given, and no value tried turned it | step 3 for the decision most of them wait for |
| `N of them wait for decision D (line L) to go the other way` | one decision keeps N outcomes closed: all that is behind it | step 3 with that D. The line after it says what D compares |
| `decision D has gone both ways; the runs that come to it end at: ...` | runs get past D, and end soon after | look at the decisions named: the next ones in the way |
| `no run comes to a decision around it` | no run enters that part of the program at all | more time; check that something performs it |
| `an item that other decisions set (a switch, a code, an item set by name)` | it tests something earlier checks set | more time: those checks are turned one at a time |
| `a value worked out from inputs` | it tests a number the program works out (an age from two dates) | more time: the inputs that go into it are moved |
| `an element of a table that is not traced to an input`, `an item of unknown origin` | the search does not know where the value comes from | step 4; see section 11 |
| `the condition of a statement (AT END, INVALID KEY ...)` | it is what a file statement gave | more time: the statement is given the other result |

`blocked.jsonl` has one line for each open outcome: `decision`, `outcome`,
`blocked_by` (the kind, as above), `at_decision` and `line` (where the
nearest run is stopped), `items` (what is tested there) and `like` (what
the comparison is like and where the items have their values from).

**3. Ask about one decision** (no search; a few seconds):

```
cobul/witgen.py --method direct --source PROG.cbl -I COPYBOOKS \
    --out found-explain \
    --explain 2,T --explain-from found/witnesses.jsonl
```

`2,T`: why decision 2 does not come out true (`F`: false). It prints the
run of the first witness that comes to the decision (`--explain-id N` for
witness N): what the program asked for and was given, what the decision
compared, where each item has its value from, and then each change the
search would make with what it does:

```
decision 2 (line 47) at 21: [{"op": ">", "result": false, "left": "0", "left_field": "TOTAL", "right": "5000"}]
  TOTAL: 1 places it is had from
    byname k=3 (79:DECK-FILE READ NEXT ...)
changes: 7 (the first 7 run)
  TOTAL = '5001' (a record that sets it) -> differs first at 11: decision 10 (line 82) went False instead of True; ...
```

| After `->` | Meaning |
|---|---|
| `TAKES IT` | that change is a witness for the outcome |
| `changes nothing` | the run is the same decision for decision: the value did not arrive |
| `same up to the decision, which still goes ...` | the run comes to the decision as before and it does not turn: what it tested there is printed. The value did not arrive, or is not the one |
| `the run does not end` | with that change the program loops |
| `differs first at N: decision X ...` | the change turned an earlier decision, so the run left its way before it came here. X is the one to look at |

**4. Each record chosen as it is read** (off unless asked for):

```
COBUL_STEER=1 cobul/witgen.py --method direct ...
```

The search decides what a program is given before a run. With this set it
first makes runs that stop at each READ, try records in short copies of
the run and give the program the one that takes it furthest. Use it for a
program that reads its input from files and stays low. It takes up to 15%
of the time (four minutes at most), so a small program that the search
covers anyway gets slower. It is for file programs only (not for one that
uses `ACCEPT`). The log's `steer_runs` and `steer_kept` say how many such
runs were made and how many became witnesses.

**4a. Both searches, or one after the other** (needs z3):

```
cobul/witgen.py --method all --source PROG.cbl -I COPYBOOKS --out found
cobul/witgen.py --method follow --from found/witnesses.jsonl \
    --source PROG.cbl -I COPYBOOKS --out found2 --seconds 600
```

`--method all` runs the search of this section and the one that follows
runs in turns, from the same witnesses. `--from` starts any method from
the witnesses of an earlier search and keeps them: the second command
goes on with the solver where the first search stopped, and
`--method direct --from found2/witnesses.jsonl` would go on from that in
its turn.

About `--method follow`:

The witnesses of the first search are run again and kept (so `found2`
has everything `found` had), then each run is gone through with its
inputs as unknowns and, for every decision on it with a way no run has
gone, Z3 is asked for the inputs that turn it there; the answers are
run. Use it when `--method direct` or `both` has stopped gaining: it
takes decisions that need a value worked out from several inputs, or a
record more than the run had. Give it the same `--skip-paragraphs` or
`--goal-lines` as the first search. The log's last `follow:` line says
how many runs were followed, how many answers were run and kept, and
where the time went (following, asking, running); a line `the model
made N decisions, the run M` names a run the solver's reading of the
program departed from, and where.

**5. Values at the ends** (`ranges.jsonl`). For each decision the search
worked out, the values of its inputs with which it goes the given way:

```json
{"decision": 5, "outcome": true, "line": 67,
 "boxes": [{"IN-KIND": {"values": ["Q"]}, "IN-CLASS": {"values": ["7"]}}]}
```

Each box is one answer: every item in it has to have a value of its range
at once. A number has `from` and `to`; `"all": true` means every value
was tried and the range is exact, else its ends are as near as halving
found them. Text has `values`. Use it to add tests at the ends of a range.
The witnesses already hold one value of a box where its run took something
new.

**6. The numbers in the log.** The line `direct: {...}` near the end:

| Number | Meaning |
|---|---|
| `runs`, `candidates`, `kept` | whole runs made, changes tried, runs that took something new |
| `probe_copies`, `probe_trials` | decisions looked at in a stopped copy of a run, and the values tried there (no whole run each) |
| `probe_none` | why a copy could not be stopped where it had to be, and how often. Should be absent |
| `ranged`, `range_hits` | decisions whose inputs were worked out as ranges, and those for which values were found |
| `range_seeds`, `range_descents`, `range_kept` | found by several inputs at once; by moving towards the limit of a comparison; kept from turning an earlier decision |
| `probe_pairs` | decisions that two inputs together turned |
| `rules` | READs that are given what the program is looking for (a program that reads until it finds a record) |
| `inside` | pursuits started from a run that was already past what holds the others |
| `steer_runs`, `steer_kept`, `steer_copies` | step 4 |
| `later_deep`, `carried`, `unstuck` | runs that did not end: records put after a file's end, chains gone on with, runs brought to an end |
| `stuck_s`, `probe_s`, `range_s`, `pair_s` | seconds spent on runs that do not end, probes, ranges, pairs |

**7. A program with code around it that is not its own.** A test harness
that stands in for files, or routines a generator added, are compiled and
run with the program, and their decisions are decisions too. They can be
most of what there is: a batch program of 69 decisions in a mock harness
has 279. To count and aim at the program's own:

```
cobul/witgen.py --method direct --skip-paragraphs '^MOCK-' ...
cobul/witgen.py --method direct --goal-lines 120-3400,3900-4100 ...
cobul/witgen.py --method units --original PROG.before.cbl ...
```

`--skip-paragraphs` takes a regular expression for the names of the
paragraphs that are not the program's; `--goal-lines` the lines of the
source that are (`@FILE` reads the list from a file). A harness often puts
tests among the program's own statements too; where the source as it was
before is there, `--original` with it says best what is the program's: the
decisions on lines that it has too, paragraph by paragraph. The log then
also names the tests the harness left out, which no input can reach.
Everything is still run, and a decision that is not asked for is still turned when the way to
one that is leads through it; it is only not counted, not listed as open,
and tried after what is asked for. The report then has a second line:

```
decision outcomes  400 of 558 in whole runs
                   of those asked for: 136 of 138, 0 reached by no input
```

and `report.txt.json` has `goal_outcomes_possible`, `goal_outcomes_covered`
and `goal_outcomes_impossible`; a line of `not_reached.jsonl` has `"asked":
false` for an outcome that is not. On that program, 60 seconds: 136 of the
program's 138 outcomes with the option, 130 without.

**8. Where a decision has what it tests from** (no search; seconds):

```
cobul/witgen.py --source PROG.cbl -I COPYBOOKS --out found-scan \
    --scan blocked --scan-from found/witnesses.jsonl
```

`blocked` takes the twelve decisions that most open outcomes wait for
(`blocked:30` for thirty); `--scan 12,40` names decisions. For each, a
witness whose run comes to it is run once more; then every byte of
everything that run was given before the decision is changed, one at a
time, in a copy that goes on from there, and what the decision compares is
looked at again. Nothing is assumed about how the program moves its data:
the program is asked.

```
scan: decision 1 (line 35) went true at 1 of 2 decisions of w0003: 2 things given before it, 9 bytes, 11 copies in 0.0 s
scan:   test 1 left [numeric(7) WORKING-STORAGE >]: tracks 5 input bytes of 1 things given (the 1. asked)
```

| It says | Meaning |
|---|---|
| `tracks N input bytes` | the item has its value from those bytes: a value put there arrives |
| `changes only after an earlier decision went the other way` | the item is set under that decision (a switch, a code), or by a record this run was not given: that decision is the one to turn |
| `no byte tried changes it` | nothing this run was given reaches it: a constant, or something only another record or another path sets |
| `input bytes that turn an earlier decision first: decision X ...` | those bytes are tested on the way: X stands between them and this decision |

`--scan last` (or `last:12`) looks instead at the last decisions of the
run that takes most of what is asked for, each where that run makes it
last: what the furthest run ends on. A file at its end is something a run
is given too: for each file statement before the decision the scan also
tries the other answer (a record where the file was at its end, the end
where it gave a record), and says when that changes what the decision
compares or keeps the run from coming to it.

`scan.jsonl` in `--out` has the same with the places (which thing asked,
which byte). Printed are numbers, lines, sizes and counts only.

How each of these works is in `README.md` of this directory ("The
whole-run search").

## 9. When something goes wrong

| What you see | What it means | What to do |
|---|---|---|
| `witgen: no cobc of the fork found` | the compiler is not built | run `cobul/build.sh` from the top of the repository, or give `--cobc` |
| `witgen: PROG does not compile` followed by `error: NAME: No such file or directory` | a copybook was not found | add its directory with `-I`. Map copybooks are often in a directory of their own |
| `... does not compile` with other errors | GnuCOBOL does not accept the source | the whole compiler output is in `found/build/PROG.cobc.log`. `--cobc-flag` adds a flag (for example another `-std=`) |
| `cicspp: line N: command needs 6 lines, has 5; later lines move` | an `EXEC` command was too dense to rewrite in place | harmless, but line numbers after line N are off by the difference |
| `witgen: the run with nothing set does not end (more than 200000 events)` for a program that takes no input | its one run is longer than that: a loop of a million rounds | `--max-events` with a larger number. If it loops for ever there is no run to keep |
| `witgen: PROG sorts whole files` | `SORT ... USING` or `GIVING`, or `MERGE` | not a program witgen can work on (section 2) |
| The program fails opening a file when a tape is replayed | `COBUL_TAPE_OPS` was not set | set it as `replay` in `report.txt.json` says |
| `the run with nothing set does not end: the solver is asked for one that does` | the program loops until a call returns something, and no call does | nothing. If it then stops with `... and no other was found`, the loop needs something the solver cannot work out, or more than 50,000 events |
| `real run of wNNNN differs from its copy` in the log, `real_mismatch` above 0 | a replay did not take the outcomes the search saw | should not happen; the witness is still recorded with what the replay took. Report it |
| `witgen: a worker process was ended by the system, most likely for lack of memory`, exit status 3 | a solver process needed more memory than the machine has. The witnesses found until then are kept, but no report is written | run it again with `--solvers 1 --threads 2`. If that is still too much, `--solvers 0`: the search alone finds most of what there is, but cannot tell what is impossible |
| `solver: not used: ...` | there is no solver, and why: `z3-solver` is not installed, the program was not compiled with `-fcobul-code`, or the place of an input in it is not known | install it as the line says, or use `--source`. The search itself is not affected |
| `solver: not followed: line N: ...` | a statement the solver has no model for; what comes after it on that path is left out | nothing. What it says is `impossible` takes that into account |
| `solver: its model makes the decisions of 91 of 92 witnesses exactly (not wNNNN)` | the model differs from the program somewhere | coverage is not affected, but nothing is called impossible. Report it with the witness |
| `solver: its model has no path to N outcomes that were reached` | the model lacks something the program can do | coverage is not affected, but nothing is called impossible. Report it |
| `N only with a subscript outside its table` in the report | the program uses a number as a subscript without checking it, and only what happens then could take the branch | look at the subscript: that is a defect of the program. Nothing to test otherwise |
| A tape that takes another branch on a later day | the program compares something with `FUNCTION CURRENT-DATE` | replay it with `COB_CURRENT_DATE="2026/12/16 10:00:00"` set, the day it was made |
| Coverage far below what the source suggests | inputs the search cannot see | read `not_reached.jsonl` and `paragraph_only.jsonl`; section 11 lists the usual causes. For CICS check `--bufsize`. Then try `--method both` and read what it says is in the way (section 8a) |
| `the program did not connect; was it compiled with -fcobul?` | only with a COMMAND of your own: it was not compiled by the fork or not with `-fcobul` | compile with `cobc -fcobul -fcobul-decisions`, or use `--source` |

**Ending it early.** An interrupt (Ctrl-C) or a terminate signal stops the
search, writes the report and every file for what was found so far, and
exits with status 130. Nothing is left running, whether it finishes, is
interrupted or is killed outright (after a kill the files are not written,
and its processes go within a second or two).

## 10. From Python

`witgen.py` can be imported (put `cobul/` on `sys.path`):

```python
import witgen

command, program, cics = witgen.build("app/cbl/COSGN00C.cbl",
                                      ["app/cpy", "app/cpy-bms"], "found/build")
```

`build` compiles the program and returns the command that runs it. To
repeat a finding of `paragraph_only.jsonl`:

```python
import json, os
from pathlib import Path

out = Path("found").resolve()
rep = json.loads((out / "report.txt.json").read_text())
wits = [json.loads(line) for line in (out / "witnesses.jsonl").open()]
env = {**os.environ, "COB_LIBRARY_PATH": rep["replay"]["cwd"]}
g = witgen.Gen(rep["replay"]["command"], rep["replay"]["cwd"], env,
               rep["program"], out / "again",
               buffer="CICS-COMMAREA", buflen="EIBCALEN",
               entry_scalars=["EIBCALEN", "EIBAID"])      # as --cics sets them
g.open()
try:
    for o in map(json.loads, (out / "paragraph_only.jsonl").open()):
        w = wits[o["witness"]]
        t = g.try_in_paragraph(witgen.Witness(w["entry"], w["results"]),
                               o["paragraph"], o["arrival"], o["set"],
                               o["results"], o["answers"])
        assert (o["decision"], o["outcome"]) in t.outcomes(rep["program"])
finally:
    g.close()
```

`try_in_paragraph` returns a trial: `t.decisions` are the decision events
of the paragraph with the values they compared, `t.end` how the paragraph
ended, `t.outcomes(program)` the `(id, outcome)` pairs. For a program that
is not CICS leave out `buffer` and `buflen` and give its `--entry` names as
`entry_scalars`.

The same `Gen` plays any witness: `g.play(witgen.Witness(entry, results))`
returns `(None, run)` with `run.events`, every event of the run.

## 11. Limits

- **Inputs are entry values and call results, nothing else.** A branch
  that depends on the date through `FUNCTION CURRENT-DATE`, or on working storage that nothing in the run sets cannot be taken by a
  witness. It may still turn up in `paragraph_only.jsonl`.
- **Called programs are not run.** A `CALL` is answered with what the
  witness says it returns. What the real subprogram would return for those
  arguments is not checked.
- **The solver has to understand the statement.** `MOVE`, `SET`,
  `INITIALIZE`, arithmetic, conditions, `STRING`, `UNSTRING`, `INSPECT`,
  `SEARCH`, tables, partial fields and the usual functions (`TRIM`,
  `UPPER-CASE`, `NUMVAL`, `NUMVAL-C`, `INTEGER-OF-DATE` and more) are.
  Pointers, `INITIALIZE ... TO VALUE` and others are not: the path behind one is left to
  the search, which finds where a value comes from only when it arrives
  unchanged.
- **Inputs are taken from the first 16 rounds of a loop** whose end depends
  on inputs (3 for a loop inside such a loop in a large program). The search
  can go further (section 7b).
- **SQL results, segments and records are not checked for sense** (sections
  7a, 7b, 7c).
- **One transaction, one program.** `XCTL` and `LINK` are calls like any
  other; the program transferred to is not entered.
