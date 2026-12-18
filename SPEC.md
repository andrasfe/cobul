# cobul: a GnuCOBOL that can be traced, paused and edited while it runs

Written December 14, 2026 as the design. Updated December 18, 2026: everything in it is built.

This document says what cobul must do and why. [`cobul/README.md`](cobul/README.md) says exactly what the code does. Where the build settled something this spec left open, or did it differently, a line marked **Built:** says so here.

| Part | State |
|---|---|
| Stage 1: events, trace file, stops, reading and changing variables | built |
| Stage 2: rerunning a paragraph | built |
| Stage 3: the controller supplies external results | built |
| Stage 4: decisions | built |
| Stage 5: CICS | built |
| Tools on top of the fork (section 15) | built, outside this spec |

## 1. What this is

cobul is a one-off fork of GnuCOBOL 3.2.0, made to help migrate COBOL programs to Java or another language. It is pinned to that one version and will not follow later GnuCOBOL releases.

A program compiled with cobul behaves exactly like the same program compiled with stock GnuCOBOL. In addition, while it runs, another program (the *controller*) can:

1. **Trace it:** receive a log of every paragraph the program moves through, and every call and file operation it makes, in order.
2. **Pause it between paragraphs:** at each pause, learn which paragraph just ran and which one runs next.
3. **Read every variable** at a pause.
4. **Change any variable** at a pause, then let the program carry on.
5. **Rerun a paragraph** from the same starting point with different values, as many times as wanted (stage 2).

Before cobul, the same information was obtained by rewriting the COBOL source to insert probes, and by running paragraphs on a Python translation of the program. Both introduce errors. cobul gets the information from the compiled program itself.

## 2. How it is used

**Record a trace.** Run the program with tracing on. The result is a file listing each move between paragraphs and each external operation. The translated Java program writes the same kind of file, and the two are compared line by line.

**Explore under control.** A controller starts the program, pauses it at paragraph boundaries, reads the variables, sets some, and continues. This is how a test generator finds out what a paragraph really does with given values.

**Confirm a test case.** A test case is a set of values given to the program at its start. Running it under cobul, without touching anything after the start, shows which paragraphs it reaches and what the program outputs.

### Example session

The controller starts `CBACT01C` and is told the program has paused at its start:

```json
{"stop":1,"event":{"ev":"prog_enter","prog":"CBACT01C","to":{"para":"0000-MAIN","line":141}}}
```

It sets one variable and continues:

```json
{"id":1,"cmd":"set","name":"WS-MAX-RECORDS","value":"3"}
{"id":1,"ok":true}
{"id":2,"cmd":"continue"}
```

The program runs until control is about to move into another paragraph, and pauses again:

```json
{"stop":2,"event":{"ev":"boundary","kind":"perform","prog":"CBACT01C",
  "from":{"para":"0000-MAIN","line":146},
  "to":{"para":"1000-ACCTFILE-GET-NEXT","line":166},"depth":1}}
```

The controller asks what changed since the last pause:

```json
{"id":3,"cmd":"changes"}
{"id":3,"ok":true,"fields":[{"name":"ACCTFILE-STATUS","value":"00"},{"name":"WS-MAX-RECORDS","value":"3"}]}
```

The program name is real; the paragraph lines and variable names are made up for illustration. Real events also carry `seq` and `src`.

## 3. Terms

| Term | Meaning |
|---|---|
| **Run** | One execution of a compiled program from start to end. |
| **Boundary** | The moment control moves from one paragraph to another. Section 5 lists the ways this happens. |
| **External operation** | A statement whose result comes from outside the program's memory: file I/O, a `CALL` to another program, `ACCEPT`. |
| **Event** | One thing cobul reports: a program start or end, a boundary, or an external operation. |
| **Stop** | An event at which the program waits for the controller. |
| **Controller** | The program on the other end of the connection. It decides where to stop and what to read or change. |
| **Entry values** | Values the controller sets at the very first stop, before any statement has run. They are the run's input. |
| **Edited run** | A run in which a variable was changed at any stop after the first. Its results show what *could* happen from that state, not what the program does from its start. |
| **Mark** | A stop the controller has asked cobul to remember, so the program can be started again from exactly that point. |
| **Copy** | A separate process started from a mark. It has everything the program had at the mark; what it does afterwards does not affect the original run or other copies. |

## 4. Scope

**Core (stage 1).** This is what the fork must deliver:

- events for program start and end, paragraph boundaries and external operations;
- a trace file;
- stops at any event;
- a table of every variable, with reading and writing at a stop;
- proof that output is unchanged.

**Later (stages 2 to 5).** Each is defined in section 11 and is useful only once the core works:

- rerunning a paragraph from the same starting point with altered variables;
- letting the controller supply the result of an external operation, which removes the need for mock files and mock programs;
- reporting each decision with the values compared;
- CICS programs.

**Not doing:**

- sending the change upstream;
- supporting other GnuCOBOL versions;
- a user interface for people;
- any change to what a program computes.

## 5. Events

Every event carries a running number (`seq`), its type (`ev`), the program id (`prog`), the program's source file (`src`), and the line it refers to.

### 5.1 Program start and end

| Event | When it fires | What it carries |
|---|---|---|
| `prog_enter` | A program is about to run its first statement. Its storage already holds its initial `VALUE`s. Fires for the main program and for each COBOL program it calls. | `to`: the first paragraph. For a called program, the caller and the arguments passed. |
| `prog_exit` | The program is about to end. | `from`: the last paragraph and line. `how`: `goback`, `stop_run`, `exit_program`, `end_of_program` or `abend`. `RETURN-CODE`. For the main program, `edited`: true or false. |

The main program's `prog_enter` is always the first stop when a controller is connected. Its `prog_exit` is the last, so the final values can be read before the process ends.

**Built:** `how` has more values, for runs that end for a reason outside the program: `event_limit`, `killed`, `blocked_io` (stage 2), `tape_end` and `tape_mismatch` (section 15). No boundary is reported for entering the first paragraph; `prog_enter` names it.

### 5.2 Boundaries

A `boundary` event fires at the moment control is about to move from one paragraph to another. It answers "what just ran, and what runs next".

| Field | Meaning |
|---|---|
| `kind` | How control is moving (table below). |
| `from` | The paragraph being left, and the line of the last statement that ran there. For a `perform` or `goto`, that is the `PERFORM` or `GO TO` itself. |
| `to` | The paragraph that runs next, and the line where it resumes: the paragraph's header, or for a `return` the line of the `PERFORM` returned to. |
| `depth` | How many `PERFORM`s are open after the move. |
| `open_performs` | On request: the open `PERFORM`s, innermost first, each with the paragraph it ends at and where it returns to. |

| `kind` | When |
|---|---|
| `perform` | A `PERFORM` of a paragraph, a section or a `THRU` range starts. Each repetition of `PERFORM … TIMES`, `UNTIL` or `VARYING` is a new `perform`. |
| `return` | A performed range has finished. `to` is the paragraph containing the `PERFORM`, at the line of that `PERFORM`. |
| `fall_through` | A paragraph ended and the next one in the source begins, with no `PERFORM` ending there. |
| `goto` | `GO TO`, including `GO TO … DEPENDING ON`. `altered: true` when the target was changed by `ALTER`. |

Notes:

- **Inline `PERFORM`** (`PERFORM … END-PERFORM`) stays inside one paragraph and produces no boundary.
- **Sections:** `to.section` and `from.section` name the section when the program has sections. A `PERFORM` of a section is a `perform` to its first paragraph.
- **`PERFORM A THRU C`** produces `perform` (to A), `fall_through` (A to B), `fall_through` (B to C), then `return`.
- **Built:** statements before the first paragraph name are in a paragraph reported as `"para": null`.

### 5.3 External operations

An `external` event fires after the operation has completed. In stage 1 the operation always really happens; the event reports what it did.

| `op` | Statements | Reported |
|---|---|---|
| `call` | `CALL` to a program that was not compiled with cobul, or to a system routine | name called, arguments before and after, `RETURN-CODE` |
| `file` | `OPEN`, `CLOSE`, `READ`, `WRITE`, `REWRITE`, `DELETE`, `START` | file name, statement, file status, the record read or written |
| `accept` | `ACCEPT` from the console, command line, environment, date or time | the value received |

A `CALL` to a COBOL program that *was* compiled with cobul produces that program's own `prog_enter` and `prog_exit` instead.

**Built:** a `CALL` that fails and takes its `ON EXCEPTION` branch is an `external` event with `"exception": true`.

## 6. Variables

### 6.1 Field table

When a program is compiled, cobul also writes `<program>.cobul.json`, listing every data item in the program. Each entry has:

- an id (a number, unique in the program), the name, and the full qualified name;
- the storage section it belongs to (`WORKING-STORAGE`, `LOCAL-STORAGE`, `LINKAGE`, `FILE`), its level, and its parent group;
- offset and size in bytes;
- type: `PICTURE`, `USAGE`, digits, decimal places, signed or not;
- `OCCURS` count and any `DEPENDING ON` field;
- `REDEFINES` target;
- its 88-level names, with their values;
- source line.

"Every variable" means every item in this table, for every cobul-compiled program currently loaded, plus `RETURN-CODE`.

Unnamed `FILLER` items are in the table and can be addressed by id. Table elements are addressed with subscripts: `WS-ITEM(2)`.

**Built:** the file also lists the program's source files, its paragraphs and, with stage 4, its decisions. A field can be named as `NAME`, `NAME(2)`, `NAME OF GROUP`, `GROUP.NAME` or `#12` (its id). A name that fits several fields is refused.

### 6.2 How values are written down

Values are given in one fixed form, so a trace from the Java program can use the same form.

| Kind of field | Form | Example |
|---|---|---|
| Numeric, any `USAGE` | A decimal number as a string, with the field's declared decimal places | `"-123.45"` |
| Numeric holding bytes that are not a valid number | `null`, with `"valid": false` | |
| Alphanumeric, alphabetic, edited, group | A string of exactly the field's size, one character per byte | `"SMITH     "` |

The raw bytes, in hex, are included when asked for. They are the only way to see invalid data exactly.

### 6.3 Reading

- **`get`** returns named fields, or all fields.
- **`changes`** returns the fields whose bytes differ from what they were at the previous `changes` call.

A large program has thousands of fields and passes thousands of boundaries, so reading everything at every stop is too slow. `changes` is the normal way to follow state.

### 6.4 Writing

- **By value:** `set` with a value behaves exactly like a COBOL `MOVE` to the field. Truncation, padding, sign and decimal alignment follow COBOL's rules. **Built:** a numeric field takes a decimal number and is set as `MOVE -12.5 TO field` would; a value that is not a number is refused. Every other field is set as `MOVE 'text' TO field` would.
- **By bytes:** `set` with hex writes the bytes as given. The length must match the field. This is how a controller creates invalid data on purpose.
- **Groups:** setting a group sets its bytes, so the items inside it change, as in COBOL. The same holds for items that `REDEFINE` each other.
- **88-level names:** setting one to true moves its first value into its parent. Setting one to false is refused, because no single value is the right one.
- **Errors:** a refused `set` changes nothing and returns an error message.

### 6.5 Entry values and edited runs

- A `set` at the main program's `prog_enter` stop defines an **entry value**. The run is still an honest run of the program on that input.
- A `set` at any later stop makes the run **edited**. The main program's `prog_exit` event and the trace file both record this.

An edited run is for exploring. Only a run that is not edited can serve as a test case for the migration.

## 7. Compiling and running

**Build the compiler** with `cobul/build.sh`. It is then `_inst/bin/cobc`.

**Compile** with one new flag:

```
cobc -x -fcobul -std=ibm -Wno-dialect -frelax-syntax-checks -I <copybooks> PROG.cbl
```

Two more flags came with stage 4: `-fcobul-decisions`, and `-fcobul-code`, which writes what each statement does to a file for tools.

Without `-fcobul`, cobul must produce the same C code as stock GnuCOBOL 3.2.0.

**Run** behaviour is chosen by environment variables:

| Variable | Effect |
|---|---|
| none set | The program runs normally. The added code does nothing. |
| `COBUL_TRACE=<file>` | Write every event to this file, one JSON object per line. |
| `COBUL_TRACE_STATE=changes` | Also write, with each boundary, the fields that changed since the previous boundary. |
| `COBUL_CTL=<socket path>` | Connect to a controller on this Unix socket and stop where it asks. |
| `COBUL_MAX_EVENTS=<n>` | End the run with exit status 98 after n events. Guards against endless loops. |

Tracing and control can be on together.

**Built:** four more variables, `COBUL_TAPE`, `COBUL_TAPE_OUT`, `COBUL_TAPE_OPS` and `COBUL_TAPE_CALLS`, take the results of external operations from a file (section 15).

## 8. Controller protocol

Messages are JSON, one per line, over the Unix socket.

**Start.** The program connects and sends:

```json
{"hello":1,"prog":"CBACT01C","pid":4711,"fields":"/path/CBACT01C.cobul.json"}
```

**Stops.** At each stop the program sends `{"stop": n, "event": {…}}` and waits. The controller may send any number of read and write commands, then one command that resumes the program.

**Commands.** Each has an `id`. Each reply repeats it with `"ok": true` or `"ok": false, "error": "…"`.

| Command | Effect |
|---|---|
| `stops` | Choose where to stop: which event types, and optionally which paragraph names (with `*` patterns). The default is every `prog_enter`, `boundary` and `prog_exit`. |
| `get` | Read fields by name or id, or all. `"raw": true` adds the bytes in hex. |
| `changes` | Fields changed since the previous `changes`. |
| `set` | Write a field, by value or by hex. |
| `continue` | Resume until the next stop. |
| `run_to` | Resume until the next boundary into the named paragraph. |
| `kill` | End the run now, with exit status 97. |

**Failure.** If the connection closes, or a message cannot be parsed, the program ends with exit status 97. The program has no timeouts of its own; a controller that wants one kills the process.

**Built:** two more commands: `performs` returns the open `PERFORM`s, and `flush` flushes the program's output so the controller can read what it has displayed. The main program's `prog_enter` and `prog_exit` are stops whatever `stops` says. The later stages add `mark`, `rerun`, `finish`, `drop`, `supply` and `answers`. `cobul/cobulctl.py` is a controller in Python.

## 9. What must be true before it can be trusted

Each test runs on the programs in section 10.

**T1. No flag, no difference.** Compiled without `-fcobul`, each program gives the same C code as stock 3.2.0, apart from version strings.

**T2. Same behaviour.** Compiled with `-fcobul`, each program gives the same standard output, error output, exit status and output files as the stock build. This is checked three ways:
- with none of the `COBUL_` environment variables set;
- with tracing on;
- under a controller that answers `continue` at every stop.

**T3. Right paragraphs, right order.** Stock GnuCOBOL can already print each paragraph it enters (`-ftraceall` with `COB_SET_TRACE=Y`). The paragraphs named in `to` by cobul's `perform`, `fall_through` and `goto` boundaries, in order, must match that list. For the 13 control-flow programs, the full expected boundary list, including `kind` and `return` boundaries, is written by hand once and kept as the reference.

**T4. Writes match COBOL.** For each field type, `set` followed by `get` gives the same result as a small COBOL program that does the same `MOVE` and displays the field.

**T5. The field table is complete.** Every item in the compiler's own symbol listing (`cobc -t <file> -ftsymbols`) is in the field table with the same size.

**T6. Edited runs are flagged.** A run with `set` only at the first stop reports `edited: false`. A run with a `set` at any later stop reports `edited: true`.

Speed is not a pass or fail criterion yet. It is measured at each stage and recorded. The one design rule is that nothing reads all storage unless the controller asks for it.

**Built:** each test is a file in `cobul/tests/`:

| Test | File | Runs on |
|---|---|---|
| T1 | `test_t1_no_flag.py` | 82 programs |
| T2 | `test_t2_same_behaviour.py`, `test_controller.py`, `test_carddemo_runs.py` | the small and control-flow programs, and four CardDemo batch programs with real files |
| T3 | `test_t3_paragraph_order.py` | 71 programs against stock `-ftraceall`; the 13 hand-written references are in `cobul/tests/reference/` |
| T4 | `test_t4_set_like_move.py` | 253 cases |
| T5 | `test_t5_field_table.py` | all programs |
| T6 | `test_t6_edited.py` | |

Speed, as measured on December 14, 2026 on Apple silicon (`cobul/tests/bench.py`): a program compiled with `-fcobul` and no `COBUL_` variable set takes 1.1 times as long as the stock build; with tracing on, 7 times; a stop that the controller continues at once costs 17 microseconds.

## 10. Test programs

The programs are in this repository, under `cobul/tests/corpus/`. Its `README.md` says where each came from.

| Set | Location | Count | State | Use |
|---|---|---|---|---|
| Small programs | `corpus/small/` | 58 | All build and exit with status 0. All print output, and print the same output on a second run. | T1, T2, T4, T5. |
| Control flow | `corpus/flow/` | 13 | All build and exit with status 0. **They print nothing.** | T3. Comparing output proves nothing here; these test paragraph order. |
| CardDemo batch | `corpus/carddemo/cbl/` | 11 | All compile. Four are run on real files; five more are run from tapes. | T1, T5; T2 on the four. |
| CardDemo CICS | `corpus/carddemo/cbl/` | 17 | All compile after stage 5's rewriting. | Stage 5. |
| Specter's witnesses | `corpus/witnesses/` | 511 inputs | Stock and cobul builds give the same result on every input. | T2 on stored test cases. |

Details:

- **Small programs:** `test01_arithmetic.cbl` to `test58_move_numeric_display.cbl`. They need no files and no copybooks.
- **Control flow:** `01_else` to `13_perform_varying`, including `04_perform_thru`, `05_fallthrough`, `06_alter` and `07_guarded_escape`.
- **CardDemo** (AWS CardDemo, commit `59cc6c2`, Apache License 2.0):
  - **Batch programs:** `CBACT01C`, `CBACT02C`, `CBACT03C`, `CBACT04C`, `CBCUS01C`, `CBSTM03B`, `CBTRN01C`, `CBTRN02C`, `CBTRN03C`, `CSUTLDTC`, `COBSWAIT`.
  - **Run on real files:** `CBACT01C`, `CBACT02C`, `CBACT03C` and `CBCUS01C`. Each reads one indexed file, which the tests load from the sample data in `corpus/carddemo/data/ASCII/`.
  - **Not run on real files:** the other seven. They need several files and the JCL's set-up, are subprograms, or wait on an assembler routine.
  - **Copybooks:** `corpus/carddemo/cpy/` and `cpy-bms/`.

**Left out, because stock GnuCOBOL does not compile them:**

- `CBEXPORT` and `CBIMPORT`: a field is not defined.
- `CBSTM03A.CBL`: unbalanced parentheses.

An earlier draft counted 19 CICS programs in CardDemo. There are 17: the files in `app/cbl` that contain `EXEC CICS`.

## 11. Later stages

### Stage 2: rerunning a paragraph with altered variables

At any stop, the controller can mark the point, then start any number of copies from it. Each copy begins with exactly the state the program had at the mark. The controller changes variables in a copy, lets the paragraph run, and reads the result.

A hand-made trial on stock 3.2.0 confirmed this works (section 13).

**Commands added:**

| Command | Effect |
|---|---|
| `mark` | Remember the current stop. Returns a mark id. The original run can then be continued as usual. |
| `rerun` | Start a new copy from a mark. The copy connects to the controller as its own session, stopped at the marked point. Options: files to receive the copy's standard output and error (default: discarded), and an event limit. |
| `finish` | Resume, and stop when the paragraph that was about to run at this stop has ended (defined below). |
| `drop` | End a copy, or release a mark. |

In a copy, all the usual commands work: `set`, `get`, `changes`, `continue`, `run_to`. A copy can itself be marked.

**A typical rerun:**

1. Stop at the boundary into paragraph P and send `mark`.
2. Send `rerun`. In the copy, `set` the variables to try, then `finish`.
3. Read `changes` to see what P did, and which paragraph would run next.
4. `drop` the copy. Repeat from step 2 with other values.

**When a paragraph has ended.** `finish` stops at the first of:

- the `return` boundary that closes the `PERFORM` which entered the paragraph;
- a `fall_through` or `goto` boundary that leaves the paragraph, when it was not entered by a `PERFORM`;
- `prog_exit`, if the program ends inside the paragraph.

Paragraphs that the paragraph itself performs, and their returns, do not end it.

**What is the same in every copy:** everything inside the process. That covers all variables of all loaded programs, the open `PERFORM`s, and the runtime's own state.

**What is not:**

- **Output.** A copy's standard output and error go to the files named in `rerun`, never to the original run's output.
- **Files.** A copy shares the original's open files. Really reading or writing one would move the file position for every copy and could write records twice. So a real file operation in a copy ends that copy, with `prog_exit` reporting `how: blocked_io`. `rerun` can allow real file operations at the controller's risk. Stage 3 removes the limit, because the controller supplies the results.

**Rules:**

- A copy is always an edited run. It shows what the paragraph does with those values, not that the program can reach them.
- Marking and rerunning never make the *original* run edited, and never change its output.
- A copy that abends, loops until its event limit, or stops the program ends by itself. The mark is still there for the next attempt.

**Tests:**

- **Original untouched.** A run in which the controller marks and reruns paragraphs gives the same output, exit status and files as the stock build.
- **Same start every time.** Two copies from one mark, given the same `set`s, report identical `changes`.
- **Agrees with the real run.** A copy with no `set`s, run with `finish`, ends in the same state the original run has at the same boundary.

**Limits:**

- It needs a Unix system (macOS or Linux), because a copy is made by forking the process.
- Each mark holds a paused process until it is dropped or the run ends.

**Built:** as above, tested on 71 programs (`test_stage2_rerun.py`). Additions:

- **One message per rerun.** `rerun` can carry a list of commands (`"then": [...]`) that the copy carries out by itself as it starts, ending with the one that resumes. A paragraph is then rerun with one message out and one back.
- **`changes` in a copy** compares with the marked state, so after `set` and `finish` it lists the values set and what the paragraph did.
- **`finish`** works in any session, also the original run.
- **Real file operations** in a copy are allowed with `"allow_io": true`.

### Stage 3: the controller supplies external results

A new stop, `external_pending`, fires *before* an external operation. The controller either lets it happen or sends a result to use instead:

| Operation | Result supplied |
|---|---|
| File | the file status and, for a `READ`, the record |
| `CALL` | the arguments as they should be afterwards, and `RETURN-CODE` |
| `ACCEPT` | the value |

The program then behaves as if the operation had produced that result, including its `AT END`, `INVALID KEY` and `ON EXCEPTION` branches.

With this, a program runs with no data files and no called programs present. A run's input becomes its entry values plus its list of supplied results, in order. Supplying a result does not make a run edited.

It also makes reruns (stage 2) safe for paragraphs that read or write files.

Test: a controller that feeds the records of a real file, one per `READ`, gets the same output as the program reading that file itself.

**Built:** as above (`test_stage3_supply.py`). With everything supplied, CardDemo's `CBACT01C` runs in an empty directory and gives the output of a real run. Details:

- **`external_pending` is only a stop.** It is asked for with `stops`, has no `seq` and is not written to the trace. The `external` event that follows says `"supplied": true`.
- **`supply`** gives the result and resumes; `continue` lets the operation happen.
- **A `CALL` can also** take its `ON EXCEPTION` branch (`"exception": true`) or not return at all (`"stop": true`), as an abend routine does not.
- **`"fields"`** in a result sets other named fields as part of it, without making the run edited. This is how CICS's changes to its own areas are given.
- **`answers`** gives the results of the operations to come all at once, so the program does not stop to ask for each.

### Stage 4: decisions

With `-fcobul-decisions`, a `decision` event fires after each condition is evaluated. Conditions are `IF`, each `WHEN`, each `UNTIL` test, and implicit ones such as `AT END` and `ON SIZE ERROR`.

It reports:

- **Outcome:** the result of the whole condition.
- **Parts:** for a condition joined by `AND` or `OR`, the result of each part that was evaluated.
- **Operands:** the values compared in each part.

The added code may only read values the program has already computed. It must never evaluate an operand a second time.

Test: outcomes agree with the C compiler's own branch counts for the same run. That check was tried on stock 3.2.0 with clang's coverage flags, and it works.

**Built:** as above, tested against clang's branch counts on 76 programs (`test_stage4_decisions.py`). Details:

- **No second evaluation.** Each comparison is passed through a runtime function that notes its result and returns it; the condition's own code is unchanged.
- **Operands reported:** data items, literals and figurative constants, and functions whose value cannot change when computed again (`UPPER-CASE`, `TRIM`, `NUMVAL`, `LENGTH` and the like).
- **Operands left out:** any other expression or function (`RANDOM`, `CURRENT-DATE`), because reporting it would mean computing it a second time.
- **`CALL ... ON EXCEPTION`** is not a decision; its `external` event says `exception`.
- **Not a stop by default;** `"decision"` can be named in `stops`.

### Stage 5: CICS

Stock GnuCOBOL cannot compile `EXEC CICS`. The proposed route is a small preprocessor that turns each `EXEC CICS` into a `CALL`, so stage 3 lets the controller play the part of CICS. It also needs stand-in copybooks for `DFHAID`, `DFHBMSCA` and `DFHRESP`.

**Built:** by that route (`test_stage5_cics.py`); all 17 CardDemo CICS programs compile. Details:

- **`cobul/cics/cicspp.py`** rewrites each `EXEC CICS … END-EXEC` as a `CALL 'CICS'`: the command and its options as text, then the options' arguments. Line numbers are kept.
- **No program called `CICS` exists.** The controller stops at `external_pending`, reads the command and supplies its result.
- **Stand-in copybooks** are in `cobul/cics/copy/`: `DFHAID`, `DFHBMSCA` and `DFHEIBLK`, with ASCII values. `DFHRESP(name)` is replaced by its number, so it needs no copybook.
- **`cobul/cics/CICSRUN.cbl`** starts one program the way CICS would. It owns the EIB and the communication area, which the controller sets as entry values.
- **One program per process.** `XCTL` and `RETURN TRANSID` end it; the controller starts the next one.

## 12. Build order

| Step | Delivers | Done when | State |
|---|---|---|---|
| M0 | Stock 3.2.0 built from source in the fork. The notes in section 13 confirmed by reading the compiler source. | The fork's unmodified build gives the same output as the installed one on the 58 small programs. | done |
| M1 | `-fcobul`, all stage 1 events, the trace file. | T1, T2 (first two ways), T3. | done |
| M2 | Field table, the controller connection, `stops`, `get`, `changes`, `continue`, `run_to`. | T2 (third way), T5. | done |
| M3 | `set`, entry values, the edited flag. | T4, T6. **Stage 1 complete.** | done |
| M4 | Stage 2: `mark`, `rerun`, `finish`, `drop`. | Its three tests, on the 58 small programs and the 13 control-flow programs. | done |
| M5 | Stage 3. | Its test, plus one CardDemo batch program run with every file operation supplied. | done |
| M6, M7 | Stages 4 and 5. | Their tests. | done |

Tools that use cobul are separate work and not part of the fork. Those built so far are in section 15. The Java trace comparison is not built.

## 13. Notes for the implementer

These came from looking at the C code that stock 3.2.0 generates. M0 then checked each against the compiler's source; what it found is marked **Checked:**.

- **Paragraph starts already have a hook.** With `-ftraceall`, the generated code calls `cob_trace_para` at each paragraph start, and `cob_trace_sect`, `cob_trace_entry`, `cob_trace_exit` and `cob_trace_statement` at the matching points. Boundary events can be emitted from the same places. **Checked:** yes (`output_section_info` in `cobc/codegen.c`). cobul's call sits a little earlier, right after the paragraph's label, and does not depend on the trace flags.
- **How `PERFORM` works.** All paragraphs of a program are in one C function, joined by `goto`. A `PERFORM` pushes a frame that records the last paragraph of the range and a return label, then jumps. Each paragraph that can end a range is followed by an "Implicit PERFORM return" block, which jumps back when the frame matches. The `return` boundary belongs in that block. **Checked:** yes, with one addition. With `-std=ibm` the return block searches the whole stack of frames, so one return can close several open `PERFORM`s. The generated code therefore passes the depth to the runtime at each `PERFORM` and return.
- **Telling the kinds apart.** The compiler knows, at each jump, whether it is a `PERFORM` or a `GO TO`. It can record the kind and the line just before jumping. A paragraph start reached with nothing recorded is a `fall_through`. **Checked:** yes. An altered `GO TO` is compiled as a `switch` at the start of its paragraph, and that is where `altered: true` comes from.
- **A walk over all fields already exists.** With `-fdump=ALL`, the generated code calls `cob_dump_field_ext` for every data item, with loops for `OCCURS`. The field table can be produced by the same walk. **Checked:** the walk exists (`output_display_fields`), but cobul has its own, because it needs every item, also ones the program never uses, and their 88-level names.
- **External operations are single runtime calls.** A `READ` is one call to `cob_read_next`, followed by a test of the exception code. The stage 1 hook goes after the call. The stage 3 hook goes before it and can skip it. **Checked:** yes. The compiler emits these calls from `cobc/typeck.c`, and cobul wraps them by function name when the statement is generated.
- **Rerun was tried by hand.** Two calls were added to the generated C of a three-variable test program: one at the start of a paragraph, which forked three copies and changed one variable in each, and one in the paragraph's "Implicit PERFORM return" block, where each copy printed its result and ended. The copies gave three different results (`LOW`, `MID`, `HIGH`). A counter that the paragraph increments read `01` in every copy, so each started from the same state. The original run's output was identical to the stock build's.
- **Hooks go after the paragraph's label.** In the generated C, a paragraph starts with a comment and then a jump label (`l_5:;`). A call placed before the label is skipped whenever the paragraph is reached by a jump, which is how every `PERFORM` and `GO TO` arrives. The first attempt at the trial failed for this reason. **Checked:** yes.

## 14. Open questions

1. **Declaratives.** `USE` procedures, which the runtime invokes on file errors, are paragraphs too. Should entering one be a fifth boundary kind? **For now:** it is a `perform` boundary with `"declarative": true`.
2. **Leaving a `PERFORM` by `GO TO`.** The open `PERFORM` stays open in GnuCOBOL. The spec reports it as a `goto`, with `depth` unchanged. Is that enough for the tools that read the trace? **For now:** built as described; `open_performs` shows the `PERFORM` still open.
3. **`LINKAGE` items with no address.** Proposed: `get` reports them as unavailable and `set` is refused. **For now:** built as proposed (`"available": false`).
4. **Character set.** Values are written with one character per byte. If the migration needs EBCDIC collating or data, that has to be decided. **For now:** no EBCDIC anywhere; the CICS stand-in copybooks use ASCII values.
5. **Java side.** The Java program has to emit the same events with the same names. Does each paragraph map to one method in the translation, or does the trace need a mapping file? **Not decided.** Paragraphs are identified by name and, in the field table file, by id and line; decisions by id and line.
6. **Running a paragraph the program has not reached.** Stage 2 reruns a paragraph the run has arrived at. A further command could run *any* paragraph from the current stop, as if it had been `PERFORM`ed there. It would use the same jump-and-return mechanism as a real `PERFORM`. Is that wanted? It would let a tool try a paragraph without first finding inputs that reach it. **Not built.**

## 15. Built on top, outside this spec

These tools use the fork. They are described in `cobul/README.md`, and the test-input finder in `cobul/WITGEN.md`.

| Tool | What it does |
|---|---|
| **The tape** (`COBUL_TAPE`) | A file with the result of each external operation, in order. The runtime takes results from it, so a run needs no controller, no called programs and no CICS. `COBUL_TAPE_OUT` writes the tape of a run. |
| **`cobul/parafuzz.py`** | For one paragraph, finds combinations of values that take it through its different branches, using stage 2 reruns. |
| **`cobul/witgen.py`** | The test-input finder. From a program's source it finds whole runs (witnesses) that together take as many decision outcomes as can be taken, each stored as a tape. |
| **`cobul/solve.py`** | Works out the inputs for a branch from the program's code, with the Z3 solver, and shows which branches no input can take. Used by `witgen.py`. |
| **`EXEC SQL` and `EXEC DLI`** | Rewritten as calls in the same way as `EXEC CICS`, so embedded Db2 and IMS programs run from a tape. |
