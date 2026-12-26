# cobul

A fork of GnuCOBOL 3.2.0 whose compiled programs can be traced, paused and
edited while they run. `SPEC.md` in the top directory says what it is for and
what it must do; this file says how to build and use what exists, and records
the choices made where the spec left room.

**To get test inputs for a COBOL program** (witnesses: whole runs that
replay from a small file), read [`WITGEN.md`](WITGEN.md). It is written to
be enough by itself: the program's source and its copybook directories are
all it asks for.

## Status

| Step | State |
|---|---|
| M0 stock build in the fork | done |
| M1 `-fcobul`, events, trace file | done |
| M2 field table, controller, `stops`, `get`, `changes`, `continue`, `run_to` | done |
| M3 `set`, entry values, edited flag (stage 1 complete) | done |
| M4 stage 2: `mark`, `rerun`, `finish`, `drop` | done |
| M5 stage 3: the controller supplies external results | done |
| M6 stage 4: decisions | done |
| M7 stage 5: CICS | done |
| Paragraph fuzzer (`parafuzz.py`), beyond the spec | done |
| The tape: results of outbound calls from a file, beyond the spec | done |
| Witness generator (`witgen.py`), beyond the spec | done |
| `EXEC SQL` as calls, beyond the spec | done |
| `EXEC DLI` (IMS) as calls, and `ACCEPT` as an input, beyond the spec | done |
| Files answered from the tape in `witgen.py` (batch programs), beyond the spec | done |
| Solver (`solve.py`): inputs worked out from the code, beyond the spec | done |

## Build

```
cobul/build.sh          # builds into ./_inst; the compiler is _inst/bin/cobc
```

Needs a C compiler, make, GMP, Berkeley DB, json-c, libxml2 and ncurses.
No autotools, bison or help2man: the tree carries GnuCOBOL's generated
files, and the script touches them so that make does not try to regenerate
them after a git checkout.

- **macOS** (Homebrew): `gmp berkeley-db json-c`; the rest comes with Xcode's
  command line tools.
- **Debian, Ubuntu**: `build-essential libgmp-dev libdb-dev libjson-c-dev
  libxml2-dev libncurses-dev python3 python3-pip`. Built and tested on
  Debian 13 with gcc 14. Three things differ there, and the script sees to
  them: json-c's headers are in a directory of their own, curses is
  `ncursesw`, and compiled programs get the path of the fork's `libcob`
  written into them (`-Wl,-rpath`), so that a stock GnuCOBOL on the machine
  is not loaded in its place.

It also installs the Z3 solver's Python module from PyPI, into
`_inst/python`, for `solve.py` (`--no-z3` leaves that out).

**Downloadable builds.** `cobul/package.sh VERSION` makes
`dist/cobul-VERSION-SYSTEM.tar.gz` from the committed files: the compiler
and runtime, the tools, the documentation and CardDemo's programs. The
archive unpacks anywhere, because the `cobc` in it is a small script that
tells the real one where it is. The build inside is made for the neutral
place `/opt/cobul` and configured by a relative path, and the script
refuses to finish if any file in the archive names a directory of the
machine it was made on. What the build links to, a C compiler and the Z3
solver are not in it; `BUILD-INFO.txt` in the archive lists them.

Memory: the compiler and compiled programs need little. The solver of
`witgen.py` can need a lot for a program that loops over the records of
several files (35 GB a process for CardDemo's `CBTRN02C`, 7 GB for
`CBTRN03C`, a few hundred megabytes for the other programs measured);
`WITGEN.md` says what happens then.

## Use

```
_inst/bin/cobc -x -fcobul -std=ibm -Wno-dialect -frelax-syntax-checks PROG.cbl
```

writes `PROG` and `<PROGRAM-ID>.cobul.json` (the field table) into the
directory of the output file.

| Run with | Effect |
|---|---|
| nothing | runs as usual |
| `COBUL_TRACE=<file>` | every event, one JSON object per line |
| `COBUL_TRACE_STATE=changes` | boundaries also list the fields that changed since the previous boundary |
| `COBUL_CTL=<socket>` | connect to a controller on this Unix socket |
| `COBUL_MAX_EVENTS=<n>` | end the run with status 98 when event n+1 would be reported |
| `COBUL_TAPE=<file>` | take the results of outbound `CALL`s from this file, in order ([the tape](#the-tape-results-from-a-file)) |
| `COBUL_TAPE_OUT=<file>` | write the tape of this run |

`cobul/cobulctl.py` is a controller in Python (standard library only):

```python
from cobulctl import Controller

with Controller() as ctl:
    s = ctl.start(["./CBACT01C"])
    s.set("WS-MAX-RECORDS", "3")       # entry value
    stop = s.run_to("1000-ACCTFILE-GET-NEXT")
    print(stop["event"], s.changes())
    s.run()                            # continue to the end
```

## Events

Every event has `seq`, `ev`, `prog` and `src` (the file name of the program's
source, without directory). A place in the program is written
`{"para": ..., "section": ..., "line": ...}`: `section` only when the program
has sections, and `src` inside it only when the line is in another file (a
copybook) than the program's own.

```json
{"seq":1,"ev":"prog_enter","prog":"TEST04","src":"test04_perform.cbl","to":{"para":"MAIN-PARA","line":9}}
{"seq":2,"ev":"boundary","prog":"TEST04","src":"test04_perform.cbl","kind":"perform","from":{"para":"MAIN-PARA","line":10},"to":{"para":"ADD-ONE","line":20},"depth":1}
{"seq":3,"ev":"boundary","prog":"TEST04","src":"test04_perform.cbl","kind":"return","from":{"para":"ADD-ONE","line":21},"to":{"para":"MAIN-PARA","line":10},"depth":0}
{"seq":6,"ev":"external","prog":"FILES","src":"FILES.cbl","op":"file","at":{"para":"WRITE-ONE","line":46},"file":"OUT-FILE","stmt":"WRITE","status":"00","record":"001RECORD "}
{"seq":6,"ev":"external","prog":"CALLS","src":"CALLS.cbl","op":"call","at":{"para":"MAIN-PARA","line":16},"name":"C$TOUPPER","args":[{"before":"hello","after":"HELLO"},{"before":"5","after":"5"}],"return_code":0}
{"seq":2,"ev":"external","prog":"FILES","src":"FILES.cbl","op":"accept","at":{"para":"MAIN-PARA","line":32},"source":"DATE","field":"WS-DATE","value":"261214"}
{"seq":11,"ev":"prog_exit","prog":"TEST04","src":"test04_perform.cbl","from":{"para":"MAIN-PARA","line":19},"how":"stop_run","return_code":0,"edited":false}
```

Lines:

- **Into a paragraph** (`to` of `prog_enter`, `perform`, `goto`,
  `fall_through`): the line of the paragraph header.
- **`from` of `perform` and `goto`**: the line of the `PERFORM` or `GO TO`.
- **`from` of `fall_through`, `return`, `prog_exit`**: the line of the last
  statement that executed in the paragraph being left. Clauses (`WHEN`,
  `ELSE`, `UNTIL`) are not statements. After a `PERFORM` returns, the last
  statement executed is that `PERFORM`.
- **`to` of `return`**: the line of the `PERFORM` returned to.

Details the spec leaves open:

- **The first paragraph** is named by `prog_enter`; no boundary is reported
  for entering it. So the paragraphs a run enters are `prog_enter.to` followed
  by the `to` of every `perform`, `fall_through` and `goto`. That list is what
  T3 compares with stock GnuCOBOL's `-ftraceall` output.
- **Statements outside any paragraph** (at the start of the PROCEDURE
  DIVISION or of a section) are in a paragraph with `"para": null`.
- **`prog_enter` of a called program** adds `caller` and `args`: the
  `PROCEDURE DIVISION USING` items with their values.
- **`prog_exit`** carries `return_code`; `edited` only for the main program.
  `STOP RUN` in a called program ends every running program, innermost first,
  each with `how: stop_run`.
- **`abend`** is reported when the runtime shuts down while programs are still
  running (a runtime error). It is a stop like any `prog_exit` of the main
  program, so the final values can be read. When the run is ended by a signal
  nothing more is reported: it is not safe to.
- **A failed `CALL`** with `ON EXCEPTION` is an `external` event with
  `"exception": true`.
- **Ends that are not the program's doing**: the trace gets a last `prog_exit`
  with `how` `event_limit` (status 98) or `killed` (status 97: the `kill`
  command, a closed connection, a message that cannot be parsed).
- **Declaratives** (open question 1): entering a `USE` procedure is a
  `perform` with `"declarative": true`. Not a fifth kind, for now.
- **Leaving a `PERFORM` by `GO TO`** (open question 2): a `goto`, `depth`
  unchanged, as the spec proposes.
- **`open_performs`** is added to boundaries after
  `{"cmd":"stops","open_performs":true}`; the `performs` command returns it at
  any stop. Each entry: `{"ends_at": <paragraph or section>, "returns_to":
  {"para", "line"}}`, innermost first.

## Variables

**Field table.** `<program>.cobul.json` holds `program`, `sources`,
`paragraphs` and `fields`. A field:

```json
{"id":7,"name":"T-COMP3","qname":"T-COMP3","storage":"WORKING-STORAGE","level":1,
 "parent":null,"offset":0,"size":5,"type":"numeric","picture":"S9(7)V99",
 "digits":9,"scale":2,"signed":true,"usage":"COMP-3","line":15}
```

plus `occurs` (`min`, `max`, `depending`: a field id), `redefines` (a field
id), `conditions` (the 88-level names with their values) and `source` (index
into `sources`, when not the program's own file). `offset` is from the start
of the level 01 item; `size` is one occurrence. `RETURN-CODE` is in the table
(id 0); other special registers only when the program uses them.

**Naming a field** in `get` and `set`: `NAME`, `NAME(2)`, `NAME(2,3)`,
`NAME OF GROUP`, `GROUP.NAME`, `#12` or the number 12 (its id), `#12(3)`.
Letter case does not matter. A name that fits several fields is refused; the
message says to qualify it. Without `"prog"`, the running programs are
searched from the innermost outwards, then the other loaded ones.

**Values** (spec 6.2): a number is a string with the declared decimal places
(`"-123.45"`, `"7.00"`, `"3"`); everything else is a string of exactly the
field's size. One character per byte: a byte that is not printable ASCII is
sent as `\u00XX`, and a controller gets the bytes back by encoding the string
as Latin-1. `COMP-1` and `COMP-2` are written with as many digits as
identify the value (`"1.5"`).

**`get`**: `{"cmd":"get","fields":["A","B(2)",12]}`, or `"all":true`.
Options: `"raw":true` adds `hex`; `"groups":true` includes group items in
`all`; `"prog":"NAME"`. A table item named without subscripts gives every
occurrence (for `OCCURS DEPENDING ON`, as many as there are now). Reply:
`"fields":[{"name":"B(2)","id":4,"value":"..."}]`; an invalid number has
`"value":null,"valid":false`; an item without an address (a LINKAGE item that
was not passed) has `"value":null,"available":false` (open question 3).

**`changes`**: the elementary items whose bytes differ from the previous
`changes` call; the first call compares with the state at program start.
`"groups":true` adds the groups that contain them. Items that redefine
changed bytes are listed too.

**`set`**: `{"cmd":"set","name":"A","value":"3"}` or `"hex":"F0F1"`.

- A numeric item takes a decimal number (`"-12.5"`, or a JSON number) and is
  set as `MOVE -12.5 TO A` would: truncation, sign and decimal alignment by
  COBOL's rules. Anything else is refused; use `hex` to store other bytes.
- Every other item (alphanumeric, alphabetic, edited, group) is set as
  `MOVE 'value' TO A` would.
- An 88-level name takes `true`.
- T4 checks all of this against a COBOL program compiled with *stock*
  GnuCOBOL that does the same `MOVE`s (253 cases).

**Edited runs**: a successful `set` at any stop after the first makes the run
edited. `prog_exit` of the main program says `"edited": true`, both at the
stop and in the trace. A `set` at the `prog_exit` stop itself comes after the
event was written.

## Controller protocol

As spec section 8. Commands: `stops`, `get`, `changes`, `set`, `continue`,
`run_to`, `kill`, and two additions: `performs` (above) and `flush` (flush the
program's standard output and error, so a controller can read what the
program has displayed so far).

- **`stops`**: `{"cmd":"stops","events":["boundary","external"],"paras":["1000-*"]}`.
  `events` replaces the set of event types to stop at (`prog_enter`,
  `boundary`, `prog_exit`, `external`). `paras` limits boundary stops to those
  whose `to` paragraph matches one of the patterns; `[]` removes the limit.
- **Always stops**: the main program's `prog_enter` and `prog_exit`, whatever
  `stops` says, also during `run_to`.
- **`stops` can also leave things out of events**, for a controller that
  makes many runs and reads little of each:
  `"quiet":{"PROG":[3,7]}` reports those decisions of that program without
  their `parts`; `"args":256` leaves out (as `null`, in `prog_enter` with
  `"left_out":true`) argument values longer than that many bytes. Each
  replaces what was asked before; `{}` and `0` end it. The trace file always
  has the whole event.
- **`stops` can say how storage changes**, without a stop and without all
  items at every boundary:
  `"context":{"prog":"PROG","parts":[[12,0,1],[40,3,2]]}` names parts of that
  program's storage, each by an item (its `id` in the field table), an offset
  in it and a number of bytes. Every collected event of that program then has
  `"ctx":[[1,"4E4F"]]`: the parts that are not as they were at the event
  before, by their place in the list, with their bytes in hex; the first event
  has all of them. An event says what was there when it was made: for a
  decision, what its condition read. `{}` ends it. `context.py` asks for the
  parts the program's decisions read and puts a run's course together again.
- **`run_to`** stops at the next `perform`, `goto` or `fall_through` whose `to`
  is the named paragraph.

## Stage 2: rerunning a paragraph

```python
stop = s.run_to("2000-PROCESS")       # the boundary into the paragraph
m = s.mark()
for value in ("LOW", "MID", "HIGH"):
    copy = s.rerun(m, stdout=f"/tmp/out-{value}")
    copy.set("WS-LEVEL", value)
    end = copy.finish()               # the paragraph has ended
    print(end["event"], copy.changes())
    copy.drop()
s.drop(m)
s.cont()                              # the original run goes on
```

- **`mark`** forks the program; the child stays paused. Reply: `"mark": id`.
  Standard output, error and the trace are flushed first, so nothing buffered
  can be written twice.
- **`rerun`** `{"cmd":"rerun","mark":1,"stdout":"path","stderr":"path",
  "max_events":1000,"allow_io":false}` makes the mark fork a copy. Reply:
  `"pid"`. The copy connects to the same socket and says
  `{"hello":1,...,"copy":{"mark":1,"of":<pid of the marked run>}}`, then sends
  the marked stop again as its stop 1. `rerun` and `drop` of a mark are sent
  on the session that made the mark, at any of its stops.
- **`rerun` with `"then":[...]`**: commands the copy does by itself as it
  starts, each as it would be sent (`{"cmd":"set","name":"X","value":"1"}`),
  with no reply to any of them. The list ends with the command that resumes
  (`continue`, `finish`, `run_to`); `stops`, `set`, `get`, `answers` and the
  like go before it. The copy says hello and nothing of the marked stop: the
  first stop the controller hears of is the one it comes to. A command that
  is refused does not end the list; the refusals are told with that stop, as
  `"script_errors":[{"cmd":0,"error":"..."}]` (`cmd` counts from 0). With no
  command that resumes, the copy reports the marked stop after all. `mark`,
  `rerun`, `supply`, `drop` and `kill` cannot be in the list. So a paragraph
  is rerun with one message out and one back:

  ```json
  {"cmd":"rerun","mark":1,"then":[
    {"cmd":"stops","events":[],"collect":["decision"]},
    {"cmd":"set","name":"IN-STATE","value":"AK"},
    {"cmd":"finish"}]}
  ```
- **`finish`** works in any session, also the original run.
- **`drop`** with `"mark"` releases a mark; without, in a copy, ends the copy.
  Marks are also released when the run that made them ends.
- **`changes` in a copy** compares with the marked state, so after `set` and
  `finish` it lists the values set and what the paragraph did.
- **A copy ends** without closing or flushing anything but its own standard
  output and error: the COBOL files it has open belong to the original run.
  Its trace is off, its `edited` is true, its event limit counts from the
  mark.
- **A real file operation in a copy** ends it: every running program reports
  `prog_exit` with `how: blocked_io`, `from` being the file statement. The
  main program's `prog_exit` is a stop as always, so the state can be read.
  With `allow_io` the operation happens, on the files shared with the
  original, at the controller's risk.

## Stage 3: the controller supplies external results

```python
s.stops(events=["external_pending"])
stop = s.cont()
# {"ev":"external_pending","prog":"FILES","src":"FILES.cbl","op":"file",
#  "at":{"para":"READ-ONE","line":48},"file":"IN-FILE","stmt":"READ"}
stop = s.supply(status="00", record="001RECORD")   # or s.cont(): let it happen
```

- **`external_pending`** is a stop before an external operation, asked for
  with `stops`. It is only a stop: it has no `seq` and is not written to the
  trace. It carries `op`, `at` and: `file` and `stmt`; or `name` and `args`
  (the arguments as they are); or `source`.
- **`supply`** gives the result and resumes; `continue` lets the operation
  happen.
  - File: `"status":"00"` (two digits, or a 9 and any byte, as VSAM reports
    through a status on z/OS) and, for a `READ`, `"record"`. The
    status is stored as the runtime stores it, with the exception that goes
    with it, so `AT END`, `INVALID KEY` and the declaratives behave as after a
    real operation. The record is padded with spaces to the record area.
  - `CALL`: `"args":[...]` (the arguments as they should be afterwards;
    `null` leaves one as it is), `"return_code"`, and `"exception":true` to
    take the `ON EXCEPTION` branch. A failure is refused for a `CALL` without
    `ON EXCEPTION`. `"stop":true`: it does not return, as an abend routine
    does not; the run ends with `return_code`, or 1. A `CALL` of a cobul-compiled program can be supplied too.
  - `ACCEPT`: `"value"`, or only `"fields"`, which sets items and leaves the
    rest of what is accepted as it was.
- The `external` event that follows says `"supplied": true`. For a `CALL`
  it has `arg_fields` as the pending stop does.
- **`answers`** gives the results of the CALLs to come all at once, so that
  the program does not stop to ask for each:
  `{"cmd":"answers","results":[{...},{...}],"calls":"!SUBPROG","otherwise":{}}`.
  Each result is what `supply` takes, used for one CALL, in order. `calls`
  says which CALLs are answered, as `COBUL_TAPE_CALLS` does; a CALL that is
  not answered happens, or stops when `external_pending` is asked for.
  A result can say which CALL it is for with `"name"` and `"line"`; when it
  is for another one, and for every CALL after the last result, `otherwise`
  is the result (default: nothing changes, return code 0); for a CALL whose
  first argument says what it does, `by_text` can have another:
  `"by_text":[{"name":"SQL","text":"FETCH *","result":{"fields":{"SQLCODE":"100"}}}]`,
  the first that fits is used (`*`: any characters). Unlike the tape,
  this never ends the run. `{"cmd":"answers","off":true}` ends it. A copy
  inherits what its mark had. `"ops":"call,file"` answers file statements
  too: a result says which one it is for with `"file"`, `"stmt"` and
  `"line"`, and without one the statement works (00), but a `READ` of the next
  record finds the end of the file (10).
  `"rules":[{"file":"DECK","stmt":"READ","fields":{"CARD-NAME":{"same":"WANTED-NAME"}}}]`:
  what that statement gives has in `CARD-NAME` what `WANTED-NAME` holds
  when it is done (`"at"`, `"len"`: those bytes of it only, the rest as the
  result has the item in hex, or empty), unless the result says a status
  that is no success or `"free": true`; and after the last result the
  statement gives such a record, not the end. The statement's event says
  what the rule gave: `"ruled":{"CARD-NAME":{"hex":"..."}}`.
  `"ends":["CEE3ABD"]` names programs
  whose `CALL` ends the run.
- Supplying does not make a run edited.
- A pending stop does not end a `run_to` or `finish` that is under way.
- In a copy (stage 2) a supplied file operation is not a real one, so the
  copy goes on; an operation the controller lets happen still ends the copy.
- With every operation supplied, no file is opened: CardDemo's `CBACT01C`
  runs in an empty directory and gives the output of a real run
  (`test_stage3_supply.py`).

## The tape: results from a file

A tape is a file with the result of one outbound operation on each line, in
the order the program asks for them. With `COBUL_TAPE` the runtime takes
each result from it instead of doing the operation: no controller, no
called program, no CICS. A tape and the program's input files are a whole
run in two files.

```
$ cat tape.jsonl
{"name":"CALLEE","args":[null,"7"],"return_code":3}
{"name":"C$TOUPPER","args":["WORLD"]}
{"name":"NOSUCHPG","args":["mock!"]}
{"name":"CALLEE","args":[{"hex":"0009999C"},999]}
$ COBUL_TAPE=tape.jsonl ./CALLS
RESULT=007 RC=+000000003
TEXT=WORLD
RESULT=999
```

| Variable | Meaning |
|---|---|
| `COBUL_TAPE=<file>` | take results from this tape |
| `COBUL_TAPE_OUT=<file>` | write the tape of this run: every operation the tape is for, with the result it had, whether real, from a tape or from a controller |
| `COBUL_TAPE_OPS=call` | which operations are on the tape: `call` (the default), `file`, `accept`, or `all` |
| `COBUL_TAPE_CALLS=A,B*` | only these `CALL`s are on the tape; `!A` means all but A. The default is every `CALL`, including one of a program that is part of the run |

An entry is what a `supply` command carries (stage 3), so it holds return
values only:

- **`CALL`**: `"args"`, the arguments as they are afterwards, in the order
  of `USING`; `"return_code"`; `"exception": true` to take `ON EXCEPTION`.
  Everything is optional: `{}` is a call that changed nothing and returned 0.
  `"stop": true` ends the run there.
- **A value** (an argument, an `ACCEPT` value, a field) is a string or a
  number, stored as a `MOVE` would store it; `null`, which leaves the item
  as it is; or `{"hex": "..."}`, the exact bytes. A written tape gives both
  (`{"value": "12.50", "hex": "0001250C"}`) and the bytes are what is used.
- **File statement** (`COBUL_TAPE_OPS=file`): `"status"` and, for a `READ`,
  `"record"`. **`ACCEPT`**: `"value"`, or only `"fields"`.
- **`"fields": {"NAME": value}`** sets other items as part of the result, as
  in `supply`.
- **`"op"`, `"name"`, `"file"`, `"stmt"`, `"source"`** are checked against
  what the program does when they are given. `"at"`, `"passed"` (the
  arguments as they were passed) and `"written"` (the record of a `WRITE`)
  are written for the reader and ignored when the tape is played.
- **Entry values**: a first line `{"op": "entry", "fields": {"NAME":
  value}}` sets items before the first statement, as a controller's `set`
  at the first stop does. The run is not edited. A written tape starts with
  the entry values a controller set.

What happens:

- The `external` event of an operation answered by the tape has
  `"supplied": true, "tape": N` (N counts result entries from 1; the entry
  values line is not counted). The main program's `prog_exit` has
  `"tape_left"`: the entries nobody took.
- **The tape ends early, or an entry does not fit** (another program is
  called, a failure for a `CALL` without `ON EXCEPTION`, an unknown field):
  the run ends with status 96. Standard error says why and what the program
  was about to do; the trace's last line has `"how": "tape_end"` or
  `"tape_mismatch"`, `"entry"`, `"reason"` and `"pending"`, the operation as
  an `external_pending` stop describes it (name, arguments, argument
  fields). Nothing of an entry that does not fit is applied.
- **With a controller** that asked for `external_pending` stops, the tape is
  used first and the controller is asked once it has ended. So a tape can be
  grown one result at a time, and `COBUL_TAPE_OUT` of that session is the
  longer tape.
- **In a copy** (stage 2) results come from the tape, from the entry the
  marked run had reached. A copy writes no tape.
- **A written tape plays back to the same tape**: what happens inside a real
  `CALL` that is on the tape is not recorded, since a run from the tape does
  not make that `CALL`.
- **CICS**: the driver calls the program and the program calls `CICS`; use
  `COBUL_TAPE_CALLS=CICS`. The tape of a sign-on played by a controller
  gives the same trace with no controller (`test_tape.py`).

## Stage 4: decisions

```
cobc -x -fcobul -fcobul-decisions ... PROG.cbl
```

```json
{"seq":2,"ev":"decision","prog":"C12","src":"12_nested_logic.cbl","id":0,"stmt":"IF",
 "at":{"para":"A-MAIN","line":9},"outcome":false,
 "parts":[{"n":1,"op":"=","result":true,"left":"Y","right":"Y"},
          {"n":2,"op":"=","result":false,"left":"N","right":"Y"}]}
```

- **When**: after the condition of each `IF`, `WHEN` (of `EVALUATE` and
  `SEARCH`) and `UNTIL` has been evaluated, and after each statement that has
  an `AT END`, `INVALID KEY`, `END-OF-PAGE`, `ON SIZE ERROR`, `ON OVERFLOW` or
  `ON EXCEPTION` phrase (or its `NOT` form): `outcome` says whether the
  exception happened. A `CALL ... ON EXCEPTION` is not a decision; its
  `external` event says `exception`.
- **`id`** numbers the decision within the program; `"decisions"` in the field
  table file lists id, `stmt` and line.
- **`parts`**: the comparisons joined by `AND` and `OR`, numbered `n` from 1 in
  source order. Only the parts that were evaluated are listed: for
  `A = 'Y' OR B = 'Y'` with A equal to `Y` there is one. An 88-level name is
  the comparison with its value; an abbreviated condition (`X = 1 OR 2`) is
  one part per comparison. `NOT` is not a part: `result` is the comparison's
  own result.
- **`left`, `right`**: the values compared, in the fixed form, when the
  operand is a data item, a literal or a figurative constant. An operand that
  is an expression is left out, because reporting it would mean computing it
  a second time. The value of a function is reported when computing it again
  changes nothing: `UPPER-CASE`, `LOWER-CASE`, `TRIM`, `REVERSE`, `NUMVAL`,
  `NUMVAL-C`, `TEST-NUMVAL`, `TEST-NUMVAL-C`, `LENGTH` and `BYTE-LENGTH`, of
  data items, literals or such functions. Any other function (`RANDOM`,
  `CURRENT-DATE`, a user function) is left out. `op` is `=`, `<`, `<=`, `>`,
  `>=`, `<>`, or the name of a class test (`NUMERIC`, `ALPHABETIC`, ...).
- **Stops**: `"decision"` can be named in `stops`; it is not a stop by
  default.
- The condition's own code is unchanged: each comparison is passed through a
  runtime function that notes its result and returns it.

### What the statements do (`-fcobul-code`)

With `-fcobul-decisions -fcobul-code` the compiler also writes
`PROG.cobul.code.json`: the procedure division as a tree, for a tool that has
to reason about it (`solve.py`, below). The compiled program is the same.

- `code` is a list of labels (`{"label": 4, "para": 0}`), ends of `PERFORM`
  ranges (`{"ret": 4}`) and statements: `{"line": 883, "stmt": "MOVE",
  "body": [...]}`. Inside: `{"op": "move", "from": ..., "to": [...]}`,
  `{"op": "compute"|"arith", ...}`, `{"if": condition, "id": decision, "then":
  [...], "else": [...]}`, `{"perform": "once"|"until"|"times"|"forever",
  ...}`, `{"goto": [label]}`, `{"leave": "goback"}`, `{"call": ...}`,
  `{"init": ...}`. What has no form of its own is the call of the runtime
  that it is: `{"do": "cob_string_append", "args": [...]}`. `EVALUATE` is the
  row of `if`s and jumps it is compiled to.
- A `MOVE` or an arithmetic statement is what the source says, not what the
  compiler makes of it (a `memcpy`, a byte store).
- Operands: `{"f": 12}` is field 12 of the field table, with `subs` (innermost
  first), `off` and `len`; `{"n": "100", "scale": 0}` and `{"s": "text"}` are
  literals, `{"c": "space"}` a figurative constant, `{"fn": "TRIM", "args":
  [...]}` a function, `{"b": "+", "l": ..., "r": ...}` an operation.
- `attrs` has each field's type, digits, scale, flags and picture as the
  runtime has them in a `cob_field_attr`.

### Probes: the code that leads to a decision (`-fcobul-probes`)

With `-fcobul-decisions -fcobul-probes` the compiler also compiles, for each
`IF` and `WHEN`, the code that leads to it once more, after the program's own
code: its *probe*. A probe begins at the last place on the way where a copy of
the program can be stopped: the start of the decision's paragraph, or the end
of the last statement before it that does more than change data items (a
`PERFORM`, a `READ`, a `CALL`, an `EVALUATE`; after a `GO TO` there is none).
That end is an *anchor*: the program's code calls `cob_cobul_anchor` there,
which does nothing unless the controller asked to stop at it. The probe has:

- the statements on the way that change nothing but data items: `MOVE`, the
  arithmetic statements, `INITIALIZE`, `STRING`, `UNSTRING`, `INSPECT`, `SET`,
  and `IF`s made of them (a `DISPLAY` is left out);
- the conditions of the `IF`s and `WHEN`s the decision is inside of, as tests
  (and for a `WHEN`, the `WHEN`s before it, as tests that are false);
- the decision.

The runtime runs a probe in a copy stopped at its anchor (or where its
paragraph begins): `{"cmd": "probe", "n": 3, "trials": [[{"name": "IN-QTY",
"value": "46"}], ...]}`. For each trial it sets the items, calls the
program's function with entry -30 so that it jumps to the probe, reports
every decision the probe makes as a decision event would (`{"id",
"outcome", "parts"}`), and puts every data item back as it was. A trial costs
microseconds (a thousand in 5 ms for `programs/PROBECALC.cbl`), and the copy
goes on afterwards as if nothing had been tried. A probe runs on a stack of
its own (a thread the command waits for): it is the program's own function
entered once more, the function of a large program has a frame of megabytes
when the C compiler does not optimise (791 KB for 52,000 lines of the
simplest statements), and a process that runs out of stack ends without a
word. A copy that a signal ends
anywhere else says so with its last word, in place of a reply or a stop:
`{"ok":false,"fatal":true,"error":"the copy ended on signal 11 in a probe:
its code"}` (`Session` raises it as a `CobulError`). With `"bases": [...]` (the
probe's `probe_saves`, below) only the storage the probe names is copied and
put back, not all the program has: a program with large tables would
otherwise be copied whole for every probe. A fault in a probe's code (a
subscript that reaches outside its table with a trial's value) is that
trial's: the reply has `{"error": "signal 11 in the probe", "signal": 11}`
for it and the copy goes on (`programs/PROBEFAULT.cbl`). So is a runtime
error that would end the process (a subscript the runtime's own checks
refuse, with `-debug`): `{"error": "the probe ends the run (a runtime
error)", "signal": 0}`. A trial in which a test on
the way goes another way says that with those values the run would not come
to the decision.

`PROG.cobul.json` gives each decision with a probe its number, its anchor
(`-1`: the start of its paragraph) and the lines on the way
(`"probe": 3, "anchor": 0, "probe_lines": [28, 29, 32]`), the fields it is
given (`"probe_inputs": [2, 3, 4]`: those its way reads before it writes
them; with `-fcobul-code` a `MOVE` or an arithmetic statement counts as
writing its targets, so what the way works out is not among them), the
storage that holds what it names (`"probe_saves": [1, 4]`: numbers of level
01/77 items), and lists the anchors
(`"anchors": [{"n": 0, "line": 43, "para": 1}]`). `stops` takes
`"anchors": [n, ...]` with the event type `"anchor"`.

`witgen.py` compiles with probes. `direct.py` uses them where a decision
compares a number worked out from inputs (`probed`): a copy of the run is
stopped where the decision's probe begins, the time before the decision's
evaluation it is after (the nth stop from which the probe, run as it is,
comes to the decision), and each of the probe's inputs that the run had
from outside is given many values there: every value, when the item has no more than 20,000; else
steps and round numbers of every size either way, and between the nearest
that takes the decision and the nearest that does not, values halving the
gap. Those with which the decision goes the other way, and every test on
the way goes as it went, are run whole. `programs/PROBEMOD.cbl` (a check
digit worked out with a remainder, then an exact score): 4 of 4 outcomes, in
11,000 trials and 3 whole runs (1 of 4 without probes). An item of text
is given every value when it has one or two characters, else the values the
program compares it with: `programs/PROBETAG.cbl` (a tag turned round and
changed letter for letter): 2 of 2, in 9,025 trials and 2 whole runs (1 of 2
without).

**A decision as a function of its inputs (`ranged`).** The probe is that
function: the code that leads to the decision, compiled, run in
microseconds with any values. Before anything else is tried, the ranges of
its inputs for which it goes the other way are worked out:

1. For each input, the others as they are, every value it can have is
   tried when there are few (an item of some digits, a code of one or two
   characters); else values of every size and those the program compares
   the item with, and between two that follow each other and give
   something else the values in between, halving, to the place where it
   changes. What a value gives is which comparisons of the condition hold
   with it and which way the decision goes; values that give the same are
   one class, a range of the input.
2. Once more with the inputs that matter in another of their classes: what
   they kept the program from comparing shows (the second half of an AND),
   and with it more inputs that matter.
3. One value of each class of each input, in every combination (20,000 at
   most): those with which the decision goes the other way, and every test
   on the way goes as it went, are its solutions, each a box: a range for
   every input.

Some of them are run whole. `ranges.jsonl` beside the witnesses has the
boxes: `{"decision": 373, "outcome": true, "line": 213, "boxes":
[{"MONTH": {"from": 4, "to": 4, "all": true}, "DAY": {"from": 31, "to": 31,
"all": true}}, ...]}` (`all`: every value of the item was tried, the range
is exact; else its ends are as near as halving found them; an item of text
has `values`). For whoever wants values at the ends of a range.
When no input alone changes anything, the decision asks something of
several at once. A date in three parts that has to be a number as a whole:
a few values of each (the ends, zeros, nines, letters) in every combination
give a start, and the inputs are looked at again from there (`range_seeds`).
A number that three inputs make up, compared with a limit: how far the two
sides of the comparison are apart says which way to go, and each input in
turn is given the value with which they are nearest, the others as they are
then, until the decision turns (`range_descents`); the classes are then
worked out around that point. `programs/PROBEGROUP.cbl`: 6 of 6.

A trial counts when the probe comes to the decision, whichever way the
tests before it in the probe went: what is asked of an input may be that it
passes one check differently and the next one too. Which way they went is
part of what a value gives, so such values are a class of their own.

A value from a box may still not be the run: an earlier decision that the
same input goes into went the other way with it (a date that has to be
after a first day before it is looked at any further). The whole run says
where it left the way; that decision's ranges with which it goes as it went
are worked out the same way (`kept_by`), and the next values are taken from
both (`range_cands`): the conditions of a path, added one at a time as they
get in the way. `range_kept` in the stats. When no earlier decision is in
the way (the run came to this one and it did not turn), the items did not
get what was put on the tape; other values of the same classes are tried,
from the middle of each class and its end: what brings a value from the
tape to an item may not take every value the same way.
`programs/PROBEPAIR.cbl` (a kind and a class that go together: 580 trials,
where every pair of values is 9,025), `programs/PROBEMOD.cbl` (a check digit:
one number in every 97, each a class). What follows is for what this leaves.

**Each record chosen as it is read (`steer.py`, `COBUL_STEER=1`; not on
by default).** The search decides what a program is given before a run and
pays a whole run for each try. With `COBUL_STEER=1` it first makes runs
that are stopped where they READ; from a mark there, copies that live for
a few thousand events try records, and what they do until the program asks
again says which to give:

- two records of markers (every byte another one) show which compared
  items hold which bytes of the record, however the program gets them there
  (READ INTO, a MOVE to an area, a part of an item): where an item's value
  is those markers, there it is had from. Nothing about the program's MOVEs
  is assumed;
- the record the copies did best with is given the value an item of it was
  compared with (what the program holds then, or a literal), and the
  markers are asked again for what that record is compared with next, six
  times at most;
- the record whose copy took most outcomes that no run has taken is given
  to the run itself; when none took any, the one that did what this run has
  done least, so a loop that reads until a record says something gets one
  that says it.

What such a run was given is a witness as any other: it is run whole and
kept when it shows something new. `programs/FINDCARD.cbl`: two such runs
take 19 of its 22 outcomes in a tenth of a second. A program read through a
mock file (Specter's harness on public CardDemo): one such run takes 166
outcomes in under three seconds. Stats: `steer_runs`, `steer_kept`,
`steer_copies`. Not yet: numbers that are worked out, CALLs, ACCEPT, the
values a program is started with.

**Runs that got furthest in.** A pursuit starts from the runs nearest to
its outcome: those that took an arm around it the wrong way. Some runs may
be past that arm already and end before they come to anything further in:
at a check every step makes that fails here, in a routine that does not
come back. Nothing around the outcome keeps those out, so they were not
looked at, and the pursuit went on turning the arm that they had turned.
Now they come first (`inside`): one run for each decision such runs end at,
and the decisions it made on its way out are turned, those right after the
arm first and then its last ones. `programs/ENDSOON.cbl`. `inside` in the
stats.

An item may be had from several places: a routine that looks at one date
after another has each copied into its own items first, and a screen
program has an item from what it was called with or from what the screen
gave. Where the copy is stopped the item has its value, so a place that
holds another value now is not where it has it from; those that hold the
same come first (`same_now`), and the probe, which is told the item and not
the place, is asked once for an item and what it finds is put in each place
(eight at most). When no one input turns the decision, two are given values
at once (`probed_pairs`): a month and a day that are no date together, a
kind and a class that go together. For two items of two digits or one
character that is every pair there is (12,000 trials at most,
`PROBE_PAIRS`), in the time of a few whole runs; what is found is put first
where both items are had from the same record. `programs/PROBEPAIR.cbl`.
The log's `probe_pairs` counts the pairs that turned a decision.

## Stage 5: CICS

```
cobul/cics/cicspp.py COSGN00C.cbl -o build/COSGN00C.cbl --list
cobc -m -fcobul ... -I cobul/cics/copy -I <copybooks> build/COSGN00C.cbl
cobc -x -fcobul ... -I cobul/cics/copy cobul/cics/CICSRUN.cbl
COB_LIBRARY_PATH=build  ./CICSRUN COSGN00C        # under a controller
```

- **`cics/cicspp.py`** rewrites each `EXEC CICS ... END-EXEC` as a `CALL
  'CICS'`. The first argument is the command with its options, an option
  that has an argument written `NAME()`; a long one is split over several
  arguments, the last ending in ` .`. The options' arguments follow in that
  order: data items by reference, literals and `LENGTH OF` by content.

  ```
  EXEC CICS READ DATASET(WS-FILE) INTO(WS-REC) RIDFLD(WS-KEY) RESP(WS-RESP) END-EXEC
  CALL 'CICS' USING BY CONTENT 'READ DATASET() INTO() RIDFLD() RESP() .'
       BY REFERENCE WS-FILE WS-REC WS-KEY WS-RESP END-CALL
  ```

  A `RECEIVE MAP('NAME')` with no `INTO` gets `INTO(NAMEI)`, the map's input
  area, which is where CICS puts what was typed: so the area is an argument
  of the call like a written one.

  It also puts `GOBACK` after `RETURN`, `XCTL` and `ABEND` (an `XCTL` with
  `RESP` or `NOHANDLE`, or in a program with `HANDLE CONDITION`, can fail: then
  the program goes on, or to the label); replaces
  `DFHRESP(name)` by its number; copies `DFHEIBLK` into the LINKAGE SECTION
  and makes the PROCEDURE DIVISION `USING DFHEIBLK DFHCOMMAREA`.
- **Line numbers are kept**: the generated code takes the place of the
  command's own lines. This holds for all 17 CardDemo programs that use CICS
  (the spec counts 19; 17 files in `app/cbl` contain `EXEC CICS`). A command
  too dense for its lines is reported and the following lines move.
- **`cics/copy/`**: stand-ins for `DFHAID`, `DFHBMSCA` and `DFHEIBLK`, with
  IBM's names. Values are the ASCII characters IBM's EBCDIC values translate
  to (ENTER is `'`, PF3 is `3`, ...).
- **`cics/CICSRUN.cbl`** starts one program as CICS would: it owns the EIB and
  the communication area and CALLs the program named on its command line.
  At the first stop the controller sets `EIBCALEN`, `EIBAID`, `EIBTRNID` and
  `CICS-COMMAREA`: entry values.
- **Playing CICS**: there is no program called `CICS`. The controller stops
  at `external_pending`, reads the command (`cics/cicsctl.py` takes it
  apart) and supplies the result:

  ```python
  cmd = Command.of(stop["event"])
  if cmd.verb == "READ":
      s.supply(args=cmd.result(INTO=record, RESP="0"))
  elif cmd.verb == "RECEIVE":
      s.supply(fields={"USERIDI OF COSGN0AI": "admin001"},
               args=cmd.result(RESP="0"))
  ```

  `"fields"` in a `supply` (any kind of operation) sets named fields as part
  of the supplied result, so they do not make the run edited: this is how
  CICS's changes to the EIB and to map areas are given. All of them are
  checked before anything is changed.
- **`HANDLE CONDITION`, `HANDLE AID`, `HANDLE ABEND`** with paragraph names:
  the command itself is a `CALL` like any other, the names passed as text.
  After every later command the program tests `COBUL-HANDLE`, a field added
  to the stand-in `DFHEIBLK`: the controller sets it (through `fields`) to
  the number of the label to jump to, counted from 1 in the order the labels
  first appear in the program; `cicspp.py --list` prints them.
- One program runs per process. `XCTL` and `RETURN TRANSID` end it; the
  controller starts the next one, passing the communication area on.
- Two CardDemo programs nest `IF`s deeper than clang's default limit, with
  stock GnuCOBOL as well: with clang, compile with `-A -fbracket-depth=1024`.
  gcc has no such limit and refuses the flag; `witgen.py` and the tests ask
  the compiler which one it uses.

### EXEC SQL

`cicspp.py` treats `EXEC SQL` in the same way (`cics/execsql.py`): a statement
that runs becomes a `CALL 'SQL'`, and whoever runs the program, a controller or
a tape, says what it gave.

```
EXEC SQL SELECT NAME, PAY INTO :NAME, :PAY:PAY-IND FROM STAFF WHERE ID = :ID END-EXEC
MOVE 0 TO SQLCODE
CALL 'SQL' USING BY CONTENT 'SELECT STAFF SQLCA() INTO() INTO() IND() IN() .'
     BY REFERENCE SQLCA NAME PAY PAY-IND BY CONTENT ID END-CALL
```

- SQLCODE is 0 after a statement unless the answer says otherwise, so it never
  keeps the value an earlier one gave.
- What a statement fills is passed by reference and comes first; a host
  variable it only uses is passed by content, so that nothing can change it.
- `INCLUDE` is `COPY`. `SQLCA` is in `cics/copy`; a program that has neither it
  nor an `SQLCODE` of its own gets it, as from Db2's precompiler.
- `DECLARE` and the `DECLARE SECTION` are dropped. `WHENEVER` adds an `IF SQLCODE
  ... GO TO ...` after each statement that follows it in the source.
- **Copybooks with `EXEC` commands** are rewritten too: `cicspp.copybooks`
  puts them in a directory to be searched first. It also finds members whose
  files end in `.dcl` or `.inc`, which `cobc` does not look for. `witgen.py
  --source` calls it.

### EXEC DLI

IMS commands are treated like SQL (`cics/execdli.py`): `CALL 'DLI'`, with the
DL/I interface block for the status.

```
EXEC DLI GU USING PCB(PCB-NO) SEGMENT(ROOT) INTO(ROOT-SEG) WHERE(KEYFLD = WS-KEY) END-EXEC
MOVE SPACES TO DIBSTAT
CALL 'DLI' USING BY CONTENT 'GU ROOT DIB() INTO() PCB() WHERE() .'
     BY REFERENCE DLZDIB ROOT-SEG BY CONTENT PCB-NO WS-KEY END-CALL
```

- `DIBSTAT` is blank after a command unless the answer says otherwise.
- A program with `EXEC DLI` gets the interface block `DLZDIB` (`cics/copy`) in
  its `WORKING-STORAGE`, unless it declares a `DIBSTAT` itself. The order of
  its fields up to `DIBKFBL` was checked against a published header; the
  fields after that, and their place, were not.
- The long forms (`GET NEXT IN PARENT`, `INSERT`, `SCHEDULE`) are the short
  ones. `SEGMENT((ITEM))` and `PSB((ITEM))`, where an item holds the name, pass
  the item.
- `INTO`, `KEYFEEDBACK` and the areas of `XRST` and `ROLS` are passed by
  reference; everything else by content.

### MQ

Calls of `MQOPEN`, `MQGET` and the others are ordinary `CALL`s. The copybooks
they need (`CMQV`, `CMQODV`, `CMQMDV`, `CMQGMOV`, `CMQPMOV`, `CMQTML`) are IBM's
and not here; `cics/mq` has stand-ins with the usual names and values, written
for this, which `witgen.py --source` searches last. They are version 1 of the
structures and leave out the rarer constants: good for running a program
against a tape, not for a queue manager.

## A proxy: running any paragraph from any state (`-fcobul-proxy`)

`cobc -fcobul -fcobul-proxy` makes a second program from the same source.
It has the program's code, items, paragraphs, decisions and lines, with the
numbers they have there, and one addition: where it starts, and each time
what it was told to run has returned, it stops (event `unit`: `"how"` is
`start`, `returned`, or `unknown` when there is no such label) and takes the
next command:

```json
{"cmd":"unit","from":12,"thru":14}
```

runs the paragraphs from label 12 until label 14 returns, as
`PERFORM ... THRU ...` would (labels as in `PROG.cobul.code.json`);
without `from` it is the program itself, from its start. `unit` can be in
the list a copy starts with (`rerun` with `then`), so one message sets the
storage, gives the results of the unit's READs and CALLs, and runs it. A
mark made at a `unit` stop is a state the next unit can begin from. A unit
that leaves by a `GO TO` is seen as any boundary is (`stops` with `paras`).
Without a controller the proxy runs as the program does.

`proxy.py` runs units and compares them with the original: from every
arrival at a unit in real runs, the same storage and the same results have
to give the same end, the same decisions and the same storage after it.

## Fuzzing a paragraph

`cobul/parafuzz.py` is a tool on top of the fork, not part of it (the spec
keeps tools separate). For one paragraph it finds combinations of values
that take the paragraph through its different branches, and records each.

```
cobc -x -fcobul -fcobul-decisions ... PROG.cbl
cobul/parafuzz.py --para 1000-ACCTFILE-GET-NEXT --out found.jsonl -- ./PROG
cobul/parafuzz.py --all --budget 200 -- ./PROG
```

```
CLASSIFY-PARA: 150 trials, 6 kept, 6 of 6 outcomes of its 3 decisions
```

- **What it varies**: the data items the paragraph uses, and those of the
  paragraphs it performs, and nothing else; and the results of its external
  operations, treated the same way: the file status of each file statement,
  the return code and the argument variables of each `CALL`, the value of
  each `ACCEPT`. The record a `READ` delivers is varied through the fields
  of the record.
- **How**: the program runs for real up to the paragraph, where the stop is
  marked. Trial zero is a copy with nothing set: the values the run holds.
  Each further trial is a copy from the mark with some values set, run with
  `finish`. New trials come from the values the decisions of kept trials
  compared fields with (the value itself and its neighbours), from other
  results for each external operation met, and from values shaped by each
  field's type and 88-levels. Two trials of the first two kinds are run for
  each one of the last.
- **Values the paragraph copies before it tests them**: `MOVE IN-SSN TO
  WS-PART`, then `IF BAD-PART`. Setting `WS-PART` at the start does nothing.
  So each text item the paragraph reads is once given a text with a
  different character in every place (`1234...`, then `ABCD...`), and where
  that text turns up in a compared value shows which places of which item
  the value is made of. The decision is then tried the other way through
  those items: all of them together, and each one alone. A value strung
  together from two items (a state and the first two digits of a zip code)
  is handled the same way. Where the compiler names the item (`left_from`,
  below), no such trial is needed.
- **Conditions of many parts**: with `AND` and `OR` the parts after the one
  that settles the condition are not evaluated, so the last part a decision
  shows is the one to change. A trial that gets one part further is built
  on at once, before anything else: forty comparisons joined by `AND` take
  about forty trials.
- For a condition name with a long list of values, eight of them, spread
  over the list, are tried.
- **An item tested piece by piece** (`AMT(1:1) NOT = '-'`, then `AMT(2:8) NOT
  NUMERIC`): only the characters a decision looked at are changed, so the
  pieces that are already right stay.
- **Texts compared for order** (`MONTH > '12'`) are also tried with the text
  just above and just below.
- **What is kept**: a trial that took the paragraph somewhere no kept trial
  did: a decision outcome, a part of a condition, or a way of ending. One
  JSON line each: `set`, `supplied`, `decisions` (with the values compared),
  `paragraphs` entered, `changed`, `end` (how the paragraph ended and which
  paragraph comes next), `origin` (`real` for trial zero, else `fuzzed`).
- **What it reports**: for the paragraph's own decisions, how many outcomes
  were reached, and for each one that was not, the values it last compared.
- A copy is an edited run: a record shows what the paragraph does from those
  values, not that the program can arrive there with them.
- In a trial, file statements are always supplied (a real one would end the
  copy); a `CALL` and an `ACCEPT` really happen unless a trial supplies
  them, or `--supply-calls` is given.
- A trial that loops without crossing a paragraph boundary makes no events;
  it is killed after `--timeout` seconds and recorded as such.
- **`--threads N`** makes N trials at a time. Each trial is a copy of the
  program, a process of its own, so N processors work; the trials are taken
  N at a time before any of them has run, and their results are looked at in
  the order they were taken, so two runs with the same N give the same
  records.

It rests on three things the fork provides beyond the spec:

- **`reads` and `writes` per paragraph** in the field table file: the data
  items its statements refer to, from the compiler's cross-reference. A
  reference that receives a value is a write, any other a read (so `ADD 1 TO
  X` is a write of X only). A line of a copybook counts for the paragraph it
  is in: a paragraph of the copybook, or the paragraph of the program that
  has the `COPY`. Each decision also has `para` (the paragraph whose code
  holds it, for a line of a copybook too), and each FILE record `file`.
- **Named operands**: a decision part has `left_field` and `right_field`
  when the operand is a data item, with its subscripts (`WS-CODE(2)`). When
  the operand is a part of one item (`WS-TEXT(1:3)`) or a function of one
  item (`FUNCTION UPPER-CASE (FUNCTION TRIM (WS-NAME))`), it has `left_from`
  or `right_from` instead: the item. For a part there is also `left_at` or
  `right_at`: `[offset, length]`, the offset counted from 0 (`WS-TEXT(2:3)`
  is `[1,3]`). A part of an element of a table is named with the subscripts
  (`WS-CODE(2)(1:1)` has `left_from` `WS-CODE(2)`); a function of one is not
  named, since its value does not say which element it was. A pending
  `CALL` has `arg_fields`, a pending `ACCEPT` has `field`. An argument is
  named by the item itself; an item that `REDEFINES` it is named only when
  nothing else has those bytes.
- **`collect`** in `stops`: event types that are kept and delivered with the
  next stop (`"collected": [...]`) instead of being stops, so one `finish`
  returns every decision of the paragraph. At most 200,000 are kept in a run
  without `max_events`, as many as those in a run with it;
  `collected_dropped` counts the rest.

## End-to-end witnesses (`witgen.py`)

`witgen.py` looks for whole runs of one program that together take every
branch they can: witnesses. A witness is a tape (entry values and the
results of the program's calls) and nothing else, so it replays with no
controller. It starts from nothing: no stored inputs, no seeds.

```
cobul/witgen.py --source app/cbl/COACTUPC.cbl -I app/cpy -I app/cpy-bms --out found
found/w0000.tape.jsonl ...     one tape per witness
found/witnesses.jsonl          entry values, results, outcomes and paragraphs of each
found/report.txt               coverage per paragraph, and the smallest set of
                               witnesses that keeps it
found/paragraph_only.jsonl     outcomes reached only inside a paragraph (below)
found/not_reached.jsonl        outcomes not reached at all
found/build/                   the compiled program and its field table
found/logs/witgen.log          what was printed
found/logs/w0000.trace.jsonl   the events of each witness's real run (.gz: a long one)
found/logs/w0000.stdout        what the program displayed in it, if anything
```

`--logs DIR` puts the logs somewhere else.

[`WITGEN.md`](WITGEN.md) is the guide for using it: what it needs, every
option and output file, how to replay a tape, what goes wrong and what to
do. This section is about how it works.

`--source` compiles the program (rewriting `EXEC CICS` and `EXEC SQL`, and adding the CICS
driver when the source has it); a program already compiled is given as
`--program NAME [--cics] -- COMMAND`.

How it works:

1. **Fuzz a paragraph where a known run arrives** (`parafuzz.py`, copies
   from a mark). Each kept trial is a local finding: values at the
   paragraph's start, results of the calls inside it, the outcomes that
   follow.
2. **Lift the finding to the whole run.** Each value it needs at the
   paragraph is traced back to an input of the run: an entry value, bytes of
   the entry buffer (a communication area), or a field of an earlier call's
   result. The trace is found by trying: give one input a value whose every
   character is different, and see which needed field holds which of those
   characters at the arrival.
3. **Run the lifted inputs from the start.** Only what that run shows
   counts. A local finding the program cannot arrive with is dropped here:
   the first trial to show an outcome is often one an earlier paragraph
   rejects (a state code that is not a state), so up to six trials are
   tried for each outcome. A run that shows something new becomes a
   witness: its tape is written and played for real, and the real run's
   outcomes are the ones recorded.
4. **Intersect.** A lift that worked is kept as a change of inputs (this
   map field gets that value, that call answers so). Every change is tried
   on every other witness. Branches that need several local findings in one
   run, such as "all earlier fields valid, this one not", are reached this
   way.

What counts as new while searching is a decision outcome of a paragraph
entered from a given line (an edit paragraph performed for the first name is
not the same performed for the city), and, for a decision that has not yet
gone both ways, a value it had not compared before: a count of errors going
from 3 to 2 is kept as a step towards the branch for 0.

- **Order.** The run that most recently went somewhere new is combined
  first, and is fuzzed where it went somewhere new even when that arrival
  has had its share of runs (`--jobs`). Among the runs a place can be fuzzed
  from, one that takes the paragraph a way it has not been fuzzed from yet
  comes first.
- **When it runs out of things to try and time is left**: if something was
  found since the last time, each arrival gets one more run to be fuzzed
  from. If nothing was, each gets five times the trials (`--budget`), once
  whatever happens and once more only when that found something; then the
  search ends. More trials help where a branch needs one value among a few
  (CardDemo's main menu: 37 of 50 outcomes with 400 trials, 43 with 2,000)
  and do nothing where the obstacle is not a matter of luck (`CORPT00C`
  and `COTRN02C` stay at 55 of 70 and 70 of 96 with five times the trials).
- **The time limit** is kept inside a job too: no trial starts after it.
- **More than one value.** For a finding that was lifted, one more trial
  with other values is kept as a change of inputs. A change is tried only
  on runs that arrive where it was found.
- **Calls are answered as in the run.** A trial starts in the middle of a
  witness; the calls inside the paragraph get the results that witness has
  for them, changed by what the trial plans. A run that got past a date
  routine is fuzzed past it. Every second time a place is fuzzed the calls
  return nothing instead, which shows what a screen with nothing typed does.
- **Of two items compared, the input is changed.** `IF NEW-BALANCE =
  OLD-BALANCE` can be made true from either side, but only a change to an
  input of the run can be carried over to a whole run. The fields that still
  hold, at that point, what the communication area brought are changed first.
- **Every call fails once.** Each call of a run that went somewhere new is
  simply given other results, without fuzzing: RESP values, an abend, a
  return code, and for each item the call can fill the values the program
  was seen to compare it with. Each result of a call is tried in two runs.

- **Outbound calls**: every `CALL` the program makes is answered from the
  witness, whatever is called (`CICS`, a subprogram that is not there).
- **One message a run.** A run is a copy that is told everything in the
  message that starts it (`rerun` with `then`): what to collect, the entry
  values, the results of its calls (`answers`), and to go. It reports once,
  at its end, without the compared values of decisions that have already
  gone both ways (`quiet`) and without argument values over 256 bytes
  (`args`). A fuzz trial is started the same way.
- **`--entry NAME`** names a field of the main program that is an input;
  **`--buffer NAME`** a field it passes to the program as an input buffer,
  with `--bufsize` and `--buflen`. `--cics` sets these for `cics/CICSRUN`.
  Which fields of the program are copies of which bytes of the buffer is
  found by running with three patterns in it and looking at the program's
  first PERFORM: two give the place, the third tells a copy from a constant
  that looks like one. A field the program changes before that PERFORM
  (`SET CDEMO-PGM-REENTER TO TRUE`, in most CardDemo programs) does not
  show the pattern; it is placed by its neighbours in the same record.
- **The buffer's length** (`EIBCALEN`) is raised to `--bufsize` when a
  witness uses bytes beyond the length it has: `MOVE DFHCOMMAREA
  (1:EIBCALEN)` copies no more than it is told.
- **File statements** are answered from the witness like calls: a status the
  statement can give (`files.py`), and for a `READ` fields of the record.
  With none given it works, and a `READ` of the next record finds the end of
  the file, so that a run with nothing set ends. A `READ` by a key never gets
  another key than it asked for. A `READ` with `INVALID KEY` can also be given
  21 and 23 when its `SELECT` has no `ACCESS MODE`: the compiler then makes it
  a `READ` of the next record, which has no such status of its own, and what
  is behind the `INVALID KEY` would never be come to. Repeating what was returned in one round of a
  loop gives runs with more records.
- **Calls that do not return** (`CEE3ABD`, `--ends NAME`) end the run.
- **Parameters.** A program with `PROCEDURE DIVISION USING` that is not CICS
  is called by a driver written for it; the longest parameter is the buffer,
  the others are entry values.
- **Ended from outside** (interrupt, terminate), it writes what it has
  found and exits with 130.
- A `HANDLE` label is taken once: the result after the one that sets
  `COBUL-HANDLE` puts it back to 0.
- **`--threads N`** makes N runs at a time. Whole runs (combining changes
  of inputs, tracing a value to an input) are given to N worker processes,
  each with its own program to copy; the fuzzer's trials, which are copies of
  one stopped run, are made by N threads. Results are looked at in the order
  the runs were asked for. Timings are below.

**The solver** (`solve.py`). Beside the search, in `--solvers N` processes,
inputs are worked out for outcomes that are not covered yet. The search is
good at reaching most branches quickly and bad at two things: a branch that
needs twenty conditions at once, and noticing that a branch cannot be
reached. Those are what this is for.

- **All paths at once.** `solve.py` runs the statements the compiler wrote
  down (`-fcobul-code`) itself, with every input byte unknown: entry values,
  communication area, and what each call may set. At an `IF` that depends on
  an input both sides are run; where they meet again, a byte that differs is
  "this if the condition held, else that". So a program is gone through
  once, however many paths it has, and every decision, at each place it is
  reached from, ends as a condition on the input bytes. For `COACTUPC` that
  is 4,810 statements and 5,485 input bytes, in half a second.
- **A question is one condition**: the path gets there and the decision goes
  this way. Z3 gives bytes that satisfy it, or says there are none. Most
  take 1 to 10 seconds in `COACTUPC`, and a fraction of one in the others.
- **The runtime computes what there is no formula for.** `NUMVAL-C`, a
  `MOVE` to an edited item or a `STRING` with a trimmed text are functions of
  libcob, called from Python (`calc.py`, through `cob_cobul_calc`). Z3 is
  told some of their results, proposes inputs, and is told the true result
  when it assumed another, until both agree. Plain digits, dates,
  `DIVIDE ... REMAINDER`, `TRIM`, `INSPECT` and the like have formulas.
- **An answer is a proposal.** The program is run with it like with any
  other candidate, and only what that run shows counts. In the 17 CardDemo
  programs all 546 answers held.
- **"Impossible" is checked too.** With known inputs the same code retraces
  a run. At the end every witness is retraced, and unless the model makes
  each one's decisions in the same order as the program did, nothing is
  called impossible. Paths that could not be followed are kept account of: if
  one could lead to the outcome, it is not called impossible either.
- **Loops without an end.** A loop whose end depends on inputs (read until
  the end of the file) is run for 16 rounds. Then one more is run from a
  state that stands for all further ones: each byte a round changes is any of
  the values it is ever given, when those are a few known ones (a flag, a
  switch), and any byte at all when not. Which bytes those are is found by
  running the round until no more of them turn up. What cannot be reached from
  there cannot be reached after any number of rounds; what can is not used as
  an answer, because the state may be one that never comes about.
- **When all outcomes are covered or impossible the search ends.** For most
  CardDemo programs that is after one or two seconds.

The model has the COBOL rules from three places: control flow and statements
from the compiler, arithmetic and conversions of known values from the
runtime, and formulas for unknown ones in `terms.py`, where each operation is
written twice (to compute and for Z3) and `test_solve.py` compares the two.

**Outcomes reached only inside a paragraph.** Some outcomes the fuzzing
reaches with values set at the paragraph's start, and no whole run reaches
them: the value is not an input (a switch nothing sets, a message an earlier
edit left), or the search did not find the inputs. They are not coverage
and are not counted as such. The report gives their number on a line of its
own and per paragraph, and `paragraph_only.jsonl` has one line each: the
decision and outcome, the paragraph and arrival, the witness whose run the
trial was made in (`tape`), the values `set`, the `results` supplied to the
calls inside the paragraph. `Gen.try_in_paragraph` repeats such a trial.
This is the same kind of evidence as a test that calls a paragraph directly
with chosen values in working storage: it shows what the paragraph does, not
that the program gets there.

### The whole-run search (`--method direct`, `direct.py`)

The search above finds values at a paragraph and then has to find the
inputs of the run that give the paragraph those values (the lift). On
`COACTUPC` 1,318 of 1,474 lifts failed; on a program whose checks compare
group items, or whose solver cannot be used, nothing gets past the first
paragraph. CMS's ESRD driver `ESDRV212` is such a program: 1 of 108
outcomes, with every lift failed and the solver's model not built in two
minutes (three tables of up to 5,029 entries).

`direct.py` never leaves the whole run.

- **Where an input is.** A record the program is called with is in the
  driver's storage: an item of it is those bytes, whatever its level (a
  group too). For CICS, the items that are copies of the communication
  area. Nothing is traced.
- **A decision turned** (`changes`). Each item a decision names gets every
  value any part of its condition suggests, either way (the value compared
  with, the next one up and down, the fills of a class test), the values the
  item is compared with anywhere else, the values of its condition names,
  and values that other items of its length are compared with (a date for
  one item is a date for another). One run each; which of them takes the
  branch the run tells. `IF X = ZERO OR X NOT NUMERIC` needs a value that
  suits both parts, which no single part suggests.
- **What is in front of an outcome** (`Static`, from `PROG.cobul.code.json`):
  the decisions around its decision; the other side of every earlier
  decision of the paragraph that has a `GO TO` under it; the places the
  paragraph is performed from. In a known run the nearest of those that
  went the wrong way is what blocks it.
- **What sets what a decision tests** (`culprits`). `IF PPS-RTC = 00` tests
  an item no input fills. The code says which decisions have a statement
  under them that writes it; the last of those the run took is turned
  instead, then the next.
- **A goal, and what it leads to** (`achieve`). Turning a decision may make
  an earlier check fail (another condition code needs a weight). That run
  is not thrown away: the same goal is pursued in it, with the item just
  set left alone. Each step can give several runs; whoever asked takes the
  next one when the first leads nowhere.
- **A number that is worked out** (`numeric`). The statements that write
  the item, and those that write what they read, lead back to inputs. Each
  is moved by 1, 10, 100, ... until the gap between the two sides changes,
  then by as much as that says is left.
- **A loop.** A run that takes a decision a way in a round of a loop in
  which no run did (the second element of a table found valid) is kept to
  go on from, though it shows no new outcome. A target in a loop is also
  come at by making an arm around it go the right way in another round.
- **A table an input is looked up in** (`keys`). When a decision depends on
  which element a `SEARCH` found, the input is given every key of the table.
- **One digit away** (`digits`). A row of range tests on one item leaves
  values that suit them all only beyond every value they name, and a
  program may use part of the number (the last two digits of the year).
  Each value the program compares the item with is tried with 1, 10, 100
  ... more and less. The driver's last branch is a date in 2105: past
  every range, with a year whose last two digits the wage table has.

Only whole runs of the real program count, as before, and the witnesses
are tapes as before. The same program gives the same witnesses each time
(four runs of `ESDRV212`: the same 142).

What a run gets from outside is input too (`Src`, `sources`):

- **What a READ, a CALL or a command gave back.** The item a decision
  tests is looked for among the items that the last such statement before
  the decision can fill; the witness's result for that statement is given
  the value. The status of a file statement likewise (`FILE STATUS`).
- **Copies.** `MOVE A TO B` and `READ F INTO B` are in the code: an item
  is traced back through them, bytes for bytes, to a record or a result.
  A MOVE under a decision counts only in a run that took that side; then
  it comes before the item itself (a field of the communication area that
  the program overwrites from the screen).
- **Parts of an item** (`FIELD(11:2)`) are those bytes of its source.
- **A decision that hangs on a statement** (`AT END`, `INVALID KEY`): the
  statement is given each other result.
- **Further into a condition.** A change after which the decision goes
  the same way but its parts come out differently (the first of four that
  all have to hold now does) is followed, and such a run is kept to go on
  from.

On CardDemo, 120 seconds, against the first search: `CBACT01C` 45 of 46
(45), `CBACT04C` 93 of 94 (93), `CBTRN01C` 71 of 72 (71), `CBTRN02C` 105 of
106 (105), `COSGN00C` 20 of 20 (20), `COUSR00C` 137 of 142 (137), `COTRN00C`
137 of 142 (137), `COTRN02C` 92 of 96 (93), `COCRDLIC` 215 of 228 (224).

- **Other results, more rounds** (`vary`, `again`). Each thing a witness
  asked of the outside is given each other result once or twice, and what
  it asked again and again is asked more often (more records of a file):
  `results_to_try` and `more_rounds` of the first search. A pursuit asks
  for one more round of a loop its target is in by giving the loop's last
  READ or CALL another result: a switch set in one round is looked at in
  the next.
- **Kept to go on from**: also a run in which a decision goes the way it
  went before but after going otherwise the time before (a record after
  one that was different is not a second record alike).

`--method both` runs this search for half the time and then the first
search, which goes on from all witnesses found (`COCRDLIC`: 224 of 228,
`direct` alone 215; `CBTRN03C`: 91 of 92, alone 90).

At its end the search says what stops the nearest run from each outcome
left open, by kind, and writes `blocked.jsonl` (`blockers`).

- **A table filled record after record** (`spreads`). `MOVE REC TO
  ENTRY (N)` with a subscript that is not a literal: the n-th element is
  traced to the n-th time its source was filled, so a test of `KIND (3)`
  changes the third record that was read.
- **Results put back where they belong** (`realign`). A witness's results
  are taken in order: the k-th thing a run asks gets the k-th. A change
  that makes the run ask one thing more early on (one more record of the
  first file) moves everything asked later one place on, and nothing of
  what was prepared for later would be given. After each run the calls it
  made are compared with the calls its results were recorded for; where
  they differ and it matters, the results are put to their calls and the
  run is made again (2 to 15 in 100 runs of CardDemo's batch programs).

- **A routine that reads for whoever performs it** (`_from`, `feed`). One
  paragraph with one `READ` (or one `CALL`), performed from many places,
  each of which takes what it needs from the record: all of a program's
  input may come that way (a common I/O paragraph; a test harness that
  puts every read and call behind one stream of records). A read is then
  told by the line its routine was performed from, as well as by its own.
  A copy is taken to come from the statement that read, called or
  performed just before it in its paragraph, so an item filled after the
  first `PERFORM` of the routine is traced to that read though others
  came since; and results are put back by the same name.
- **The runs are found by how each decision last went** (`went`, `near`),
  not by going through all of them for every outcome that is left: with
  thousands of outcomes that was most of the time.

- **What ends the program stands in front of what comes later**
  (`settle`, `above`). `STOP RUN`, `GOBACK` or the call of an abend routine
  under a decision, in a paragraph that is performed: what follows the
  `PERFORM`, in that paragraph and in every paragraph it goes on to
  perform, is reached only when the decision goes the other way. This is
  passed up through the PERFORMs, and a paragraph that nothing performs
  is taken to be come to from the one before it. Without it the
  decisions after such a paragraph were left with "no run comes near"
  (`programs/EARLYEND.cbl`).
- **Changes are worked out when their turn comes** (`expand`, `sweep`):
  each decision of a run goes on the list, and what could be changed for
  it is made only when it is taken off. Working it all out for every run
  was most of the time on a large program (`CBTRN02C`: done in 1 second,
  before 84). The sweep ends when nothing is left open, and the runs a
  pursuit comes back to are kept (`cache`).

- **Items set by name from the input** (`writers`, `before`, `keep`,
  `base`). A routine reads records and sets items by their names (`WHEN
  'LIMIT' MOVE IN-NUM TO P-LIMIT`): a parameter reader, or a test harness
  that feeds a program all its values that way. The decision that tests
  `P-LIMIT` names no input, and the `WHEN` that would set it is never come
  to unless a record with that name is read. So when nothing in the run
  sets what a decision tests, the decisions that *could* set it (those a
  statement that writes it is right under, copies first) are made to go
  that way first, before the decision's time in the run; the copy then
  tells where the value comes from (what was read before that `WHEN` last
  went that way). A record that is changed for this is taken as one put
  in front of the record that was there: the next read of the same kind
  gets what the changed one had. What a pursuit set up on purpose is kept
  (the record that sets one item is not made into the one that sets the
  next). Of `A = 1 AND B = 2` with `A` not 1, only `A` was looked at: only
  what sets `A` counts then.
- **Only the events of the runs last worked on are held** (`hot`): a long
  run has tens of thousands; the others are read from their traces again.
- **In turns, and first what opens most** (`weight`, `pursuits`). A
  program may have thousands of decisions that one value turns (a WHEN
  for each name) and get on only by pursuits. Each decision on the list
  is weighed by how many decisions its other side opens (those under it
  and in what is performed under it); the list is worked on for a while,
  then pursuits for a while, the outcomes that open most first. On a
  generated program of this kind (600 items set by name, 30 paragraphs
  that each go on to the next on a test of such items): 29 of 35
  paragraphs and 2,586 of 2,706 outcomes in 300 seconds; before, 7
  paragraphs and no pursuit begun in 240.
- **A copy is where an item's value comes from only while nothing has
  written the item since** (a literal moved in when there was no more to
  read); and a record that brings one value in is not made into the
  record for another (`bringers`, `undoes`).
- **A record that sets an item, put in directly** (`recipes`, `by_name`).
  What a record has to say for a WHEN to set an item is in the code:
  the tests around the MOVE that are "item = literal" (`IN-KIND =
  'PARM'`, `IN-NAME = 'LIMIT'`), and where the value is taken from. A
  decision on such an item gets, as one more place its value can come
  from, a record with those literals and the value, put in front of what
  the routine read last before the decision. The list then turns such a
  decision with one run for each value, without a pursuit.
- **A file does not go on after its end** (`no_gap`), and **a read that
  now gives a record gives an empty one** (with no fields said the
  record would be as the read before left it: the same record once more).
  A witness in which a file has a record after "no more" is no file, and
  a program that remembers the end would not look at the record.
- **Which read an item is from the runs tell** (`Src.alts`, `lags`).
  A routine may look at the next record to see whether it belongs to
  the one before, and hold it for whoever asks next: then what a
  decision tests was read one record back (or two), and the last thing
  read before it is the record held. The MOVEs say which record an item
  is a copy of, not which time it was filled. So a value is put in the
  last read and in the two before it; where the run stays the same up
  to the decision and the decision's condition comes out differently,
  that is the read, and it is tried first from then on.
  `programs/AHEAD.cbl`: 30 of 30 in a second (12 before; the paragraph
  method 11).
- **Records that set what an item is a copy of, and an item set part
  by part** (`by_parts`). What a decision tests may be a copy of an item
  that records set by name (IF ... MOVE one thing ELSE MOVE another), or
  a group whose items each have a record of their own while the test is
  on the whole group. The records are looked for at every place the run
  copied the item from; where none sets all of it, one change puts in a
  record for each item inside it. `programs/COPYSET.cbl`: 28 of 28.
- **Part by part, through a second description** (`sources_of`, `rec`).
  A record that redefines another is the same bytes: what is moved into
  the one is in the other. And an item that nothing has whole (filled
  with one MOVE a part) gets a place made of the places of its parts.
  `programs/VIEWPART.cbl`: 20 of 20 (17 without it).
- **A row of WHENs in one run** (`ladder`). EVALUATE what-was-read WHEN
  this WHEN that, a hundred of them, in a routine that reads record
  after record: each WHEN is taken by a record that says its value, and
  one run can have a record for each. The record that was read is put
  in front of itself up to 48 times, each with the value of another
  WHEN nobody has taken. CardDemo's `CBTRN02C` under Specter's mock
  harness, with by-name records for 113 items: 535 of 606 outcomes after
  10 s (about 420), and 196 witnesses for the same coverage (473).
- **A record that changes one part of an item keeps the rest.** A
  record put in that sets an item by name, to change one part of it,
  says in the other parts what the last record of the same name said
  (`programs/KEEPREST.cbl`).
- **A run that does not end is given what ends its loop** (`unstick`).
  A loop that waits for an input to say there is no more (an end of
  file, a code, a status) runs forever when nothing gives that input: a
  routine called past the end of the tape answers "nothing changes", a
  harness answers "fine" once its records are used up. Such a run comes
  back empty (the copy that reaches the event limit says nothing), so it
  is run once more stopping at every external statement
  (`Gen.play_partial`), the decision it repeats the same way at its end
  is the loop's test, and that is made to go the other way at the first
  turn past what the witness gives. `programs/ENDLESS.cbl`: 12 of 12 (3).
  Runs that do not end get a fifth of the search's time at most, and each
  of them a hundredth (`STUCK_SHARE`, `STUCK_ONE`): in a large program the
  runs made for them would take it all; one that took something no other
  run takes before its loop may have four hundredths (`STUCK_NEW`). When
  the loop asks for nothing and a file was at its end before, the loop's
  tests get the first two fifths of that and the later end the rest. The
  log's `stuck_s` and `probe_s` are the seconds given to them and to
  probes, and `probe_none` says why a copy could not be stopped where a
  probe begins, with how often. A record put in place of a file's end is
  looked at once, as far as its run gets (that says whether it ends, and
  where it is when it does not), instead of run whole, looked at and run
  whole again. A later end the time was up for is kept: the next run
  that does not end in the same loop goes on with it where it was
  (`carried` in the stats; `later_deep` is the most records put for one
  run), and while one is kept such runs may have half the time, not a
  fifth. `programs/LATERMANY.cbl` needs sixty records.
  A program that reads until it finds the record it wants (the card of a
  step in a deck, a row for a key in a sequential file) waits for ever
  when the file is at its end, and a record at a time, each with the
  right name, would take a run for every search it makes. The end of
  such a run shows the comparison: an item of what the READ gave against
  an item the program holds, that nothing it was given says, and they
  differ (`rule_of`). The witness gets a rule for "answers" (below):
  what that READ gives has, in those bytes, what the program holds then,
  and after the witness's last record the READ gives such a record, not
  the end. Every search finds its record in one run; what the records say
  besides is then looked for as any other input, and a change to the
  bytes the rule gives makes that one record `free` (given as it is: a
  record the program does not want). The results of a witness have the
  values its run was given (the event of a READ says them: `ruled`), so
  its tape needs no rule. `programs/FINDCARD.cbl`: 21 of 22 (0 without;
  the last is taken only by a run that does not end). `rules` in the
  stats.
  A change counts as this run with an end when the run is as it was
  until it reads what the change gives, and still takes what it took up
  to the loop that no other run does. The changes tried are runs that
  end soon after the loop or not at all, so they get few events (twice
  what the run made up to the loop, and some); one that is gone on from
  is run in full first. What ended a run in a loop is tried first, and
  alone, for the next run in that loop.
- **One loop after another, a loop inside a loop.** A change that ends
  the loop and leaves the run in the next one is gone on from in the
  same way (the run is seen to leave the loop: its test comes out the
  other way). A loop that was ended so and is gone into again is not
  ended a second time: the decision that leads into it is made to go
  the other way, which ends the loop around it. `programs/LOOPS.cbl`:
  30 of 30 (3).
- **A file is given its end later** (`later`). A program that takes its
  orders from a file (a deck of cards, a list of answers) goes on with
  what is usual once that file is at its end, and a loop that waits for
  something only that file gives then never ends and asks for nothing.
  The end of the tape is the end of the file, so every run that gets
  that far is like that. The first read that said "at end" is given a
  record instead (an empty one, or the one the file gave last), such
  that the run still gets as far: it comes to the loop and takes what
  it took before it that no other run does. A record that takes the run
  elsewhere is changed as for any outcome a run does not come to. Then
  the next read, until a record is read in the loop and a run ends.
  `programs/LATEREND.cbl`: 20 of 20 (11).
- **A loop that asks for nothing is looked at decision by decision.**
  The run that does not end is first looked at where it asks for
  something; when it went on for long after the last thing it asked,
  it is run again stopping at every decision (`play_partial(fine=True)`),
  for a few events more, and for more when those show no loop.
- **A number worked out from inputs is moved through every time an input
  was filled**, not only the last: in a loop that adds up what it reads,
  the last turn may be the one that ended the loop and added nothing.
- **A program of one paragraph** gets its scratch copy (for the bytes a
  value makes in an item) at its entry: binary items got text before.
- **`--explain D,T|F`** (with `--explain-from` an earlier run's
  `witnesses.jsonl`): no search; for the first witness that comes to
  decision D, where its run has what D tests from, and what each change
  the search would make for that outcome does: takes it, changes
  nothing, or makes the run differ first at which decision.
- **The outcome the list tried least comes first** (`tries`): one that
  a hundred runs come near and none takes is not tried from each of
  them before the next is tried once. CardDemo's `CBTRN02C` under
  Specter's mock harness, with by-name records for 100 items: full
  coverage of what can be reached in 60 s instead of 210.
- **A pursuit that failed** starts the next time from the runs it did
  not get to, with more to spend; it also starts from runs that went
  wrong far above the outcome, and at the decision such a run is
  stopped at it tries the one-digit changes once.
- **A run that is gone on from has its results as the run gave them**,
  one for each thing it asked, in order (as a witness that is kept has).
- Of the runs that come to a decision the shorter are tried first; the
  other results of what a witness asked are made when their turn comes.

On the generated program of this kind (600 items set by name, 30
paragraphs that go on to the next on a test of such items), 300 seconds:
35 of 35 paragraphs and 2,669 of 2,706 outcomes. `programs/BYNAME.cbl`:
36 of 36 in one second.

`--method both` gives this search four fifths of the time (it ends before
that when a round of its pursuits takes nothing), then the first search.

Tests: `tests/test_direct.py` (`programs/TABFILL.cbl`: a table filled from
one file and looked up for each record of another; `programs/ONEREAD.cbl`:
all input through one routine with one READ, 14 of 14 where the first
search has 12; `programs/EARLYEND.cbl`: a first paragraph that ends the
program; `programs/BYNAME.cbl`: items set by name from records, 36 of 36
where the first search has 30; `CBTRN01C`, `COSGN00C`, `CBTRN03C` and
`COADM01C` with `--method both`).

### What no input reaches (`reach.py`)

`witgen.py --method direct` begins by asking `reach.py` which outcomes can
be taken at all. It goes through the statements once, with what is known
of each item instead of values:

- the bytes an item has when the program put them there (a `VALUE`, a
  `MOVE` of a literal, an `INITIALIZE`), or one of up to 256 such;
- for an input: nothing; or, after comparisons with texts, "not one of
  these" or "between this and that";
- for a number the program worked out: the bounds that comparisons put on
  it.

A decision is asked which ways it can go; each way goes on with what that
way adds. Conversions and comparisons of known bytes are made by the
runtime itself (`calc.py`). Two things keep it from knowing too little
where ways meet again:

- **Cases kept apart** for the items that steer the program: those
  compared with literals in three decisions or more (`PPS-RTC`, a condition
  code). "The return code is still zero" then goes on meaning "every check
  so far passed".
- **What was known when a literal was given.** `MOVE "Y" TO
  LOW-VOLUME-TRACK` under `IF H-PATIENT-AGE > 17`: wherever the switch is
  later found to be `Y`, the age is 18 or more, as long as nothing wrote
  to the age.

Whatever there is no rule for (arithmetic, a `CALL`, a statement not
listed) makes what it writes unknown, so that it errs to one side: "can
be taken" may be wrong, "cannot" should not be. As a check on itself, one
outcome that a witness takes among those it called impossible, and all
its claims are withdrawn and the log says so.

A file statement's status and records, and what a CALL leaves besides its
arguments (`RETURN-CODE`, the blocks of CICS, SQL and DL/I), are unknown
afterwards; what hangs on a statement may or may not be done. Three faults
of this kind were found by running it against the first search and the
solver on CardDemo, and fixed: every outcome it calls impossible on those
21 programs the solver calls impossible too (three on `COCRDLIC` only as
long as no subscript goes outside its table), and no witness takes one.
`witgen.py --unreachable` runs it after the first search, for such checks.
Its claims are for one fresh start of the program: storage a program keeps
from an earlier call in the same run unit is not thought of.

On `ESCAL212` it shows all 23 outcomes that no witness takes to be
impossible, in 8 seconds: a first check of a return code that was just set
to zero; a provider switch the program itself sets to `Y` before testing it
for `N`; a return-code chain whose values the validation has excluded; and
pediatric branches of a paragraph that is only performed for adults.

Not done: results of calls and file reads as inputs of this search; tests
for `direct.py` and `reach.py`; the search as the default.

### What it found for CardDemo's `COACTUPC`

`COACTUPC` is the account update screen: 4,236 lines, 101 paragraphs, 387
decisions, `EXEC CICS` commands and a `CALL` of the date routine `CSUTLDTC`.
One search, from nothing, with the default settings (8 workers, 4 solver
processes):

| | |
|---|---|
| decision outcomes taken in whole runs | 736 of 774 |
| that no input reaches | 38, the rest |
| paragraphs reached | 95 of 101 |
| witnesses | 610 kept while searching, 138 needed for that coverage |
| real runs that differed from the copy they were found in | 0 of 610 |
| witnesses the solver's model retraces exactly | 610 of 610 |
| time | 500 outcomes after 8 s, 600 after 23 s, 700 after 78 s, 736 after 2 min 4 s; ended by itself after 2 min 15 s |
| work | 46,000 fuzz trials, 28,330 runs to trace inputs, 86,676 runs to combine, 103 questions to the solver |

384 of the outcomes came from lifting one local finding, 149 from combining
them, 152 from the solver, 51 from giving a call another result. The 138 tapes
are in `tests/corpus/witnesses/COACTUPC_witgen/` with the report and the
paragraph-only findings. `test_witgen_corpus.py` plays them back, has the
model retrace them, and has the solver rule out the other 38 again.

What the solver added. The same search without it (`--solvers 0`) ends at 718
after nine minutes, and ten times the trials from four times as many runs, 20
minutes of them, find nothing more:

| | `COACTUPC` | `COCRDLIC` | `COCRDUPC` |
|---|---|---|---|
| search alone | 718 of 774 in 551 s | 214 of 228 in 10 min | 273 of 288 in 88 s |
| search alone, ten times the trials | 718 in 20 min | 207 in 10 min | 273 in 10 min |
| with the solver | 736 in 135 s; the rest impossible | 224 in 31 s; 4 only with a subscript outside its table | 273 in 4 s; the rest impossible |

The 18 it added are runs with every one of about 25 fields valid and then
one thing more (the cursor on the first blank field after the state and zip
code, a confirmed update that fails), and dates of birth in the future.

The 38 that are impossible:

- **14 are in two paragraphs nothing performs** (`1230-EDIT-ALPHANUM-REQD`,
  `1240-EDIT-ALPHANUM-OPT`).
- **The others are tests whose answer is settled before they are made.** For
  instance: `IF DID-NOT-FIND-ACCT-IN-ACCTDAT` (line 3627) and `IF
  DID-NOT-FIND-CUST-IN-CUSTDAT` (3636) are never true, because the statements
  that would set those messages are commented out (3719, 3769); `IF
  DATA-WAS-CHANGED-BEFORE-UPDATE` (3950) is not, because the paragraph that
  sets it jumps past this test; `WHEN ACUP-CHANGES-OKAYED-AND-DONE` (2625) is
  not, because the main paragraph has dealt with that state before; and `IF
  WS-RETURN-MSG-OFF` (1791) is never false, because it is the first check
  that could leave a message.

23 of them had been "reached" inside a paragraph, by setting values there that
no run can have: the reason such findings are counted apart.

Limits of the method as built:

- Records are not checked against each other (order of keys, what was written
  before), nor SQL results against the statement.
- The solver does not follow pointers, or an item addressed by a number that
  can be anything. There the search is on its own, and it traces a value to an input only when a field holds the
  input's characters as they are.
- `FUNCTION CURRENT-DATE` is not an input: "impossible" is said of today.
  (`ACCEPT ... FROM DATE` is one.)
  (The tapes of `COACTUPC` replay the same on any day to 2090.)
- Entry values are limited to the fields named. Working storage starts as
  the program declares it.
- A paragraph that no run reaches is not fuzzed (the spec's open question 6).

### Against Specter's stored tests for the same program

Specter (`~/specter`) has 179 stored tests with coverage for `COACTUPC`. The
two count decisions differently (455 outcomes in Specter's model of the
program, 774 here, which include the copybooks), so only a paragraph by
paragraph view compares them. `tests/specter_coverage.py` makes it, for the
35 paragraphs in which both count decisions:

| | witgen higher | Specter higher | same |
|---|---|---|---|
| whole runs, before the changes below (665 outcomes) | 12 | 17 | 6 |
| whole runs, with those changes (718 outcomes) | 17 | 10 | 8 |
| whole runs, now, with the solver (736 outcomes) | 18 | 10 | 7 |
| now, with the outcomes reached only inside a paragraph | 19 | 4 | 12 |

The 736 are all there are: in the 10 paragraphs where Specter's number is
higher, the outcomes it has more are ones no run of the program can take.

Why Specter was ahead in 17, and what was done about it:

- **Specter's tests are mostly not whole runs.** 152 of the 179 call one
  paragraph directly with chosen values in working storage, constants
  included, and its simulator goes on after `EXEC CICS RETURN` through every
  paragraph in turn. That is how it has outcomes in the two paragraphs
  nothing performs. witgen made the same kind of trial and threw away what
  it could not lift to a whole run. It now keeps them, counted apart (see
  "Outcomes reached only inside a paragraph").
- **The fuzzer could not change a value the paragraph copies before testing
  it.** A valid SSN was never found, and every field after the SSN could
  never be the first one in error. It now traces such copies ("Fuzzing a
  paragraph").
- **A condition of forty parts** (old values against new) took more trials
  than there were. The part that stops the condition is now changed first.
- **Function values were not shown** (`FUNCTION UPPER-CASE (FUNCTION TRIM
  (X)) = ...`), so there was nothing to aim at. They are now.
- **The uses of a shared paragraph were told apart by counting arrivals.**
  In this program the count shifts: the second and third part of the SSN are
  only edited when the first is valid, so "arrival 2 of the numeric edit" was
  the FICO score in most runs. They are now told apart by the line the
  paragraph is entered from.
- **One valid value per finding was kept.** The year happened to be 1900 in
  one search, the day 29 February, and no date was ever valid. One more
  value is now kept for each finding, and the run that got furthest is
  fuzzed and combined first.

The 4 where Specter's number stays higher with those counted in: the two
paragraphs nothing performs, `3300-SETUP-SCREEN-ATTRS` (248 of 250 against 94
of 94) and `ABEND-ROUTINE` (3 of 4 against 2 of 2).

### Timings

The same search, on a machine with 12 fast cores, one run of each. "Before"
is the search as it first ran in parallel; "now" has each run told
everything in one message and reporting once, with less in it.

| | 600 outcomes | 700 outcomes | 710 outcomes |
|---|---|---|---|
| `--threads 1`, before | 227 s | 901 s | not in 25 min (701) |
| `--threads 1`, now | 165 s | not within the 300 s run | |
| `--threads 8`, before | 78 s | 272 s | 351 s |
| `--threads 8`, now | 48 s | 182 s | 242 s |
| `--threads 8`, with the search improved since | 64 s | 101 s | 135 s |
| the same, with the solver | 23 s | 78 s | 90 s |

One whole run of `COACTUPC` (fork, run, report, judge):

| | runs a second |
|---|---|
| one at a time, before | 317 |
| one at a time, now | 393 (441 once most decisions have gone both ways) |
| 8 workers, before | 1,424 |
| 8 workers, now | 2,272 |

Where a run's time went before: about 14 commands and 25 messages back, and
210,000 bytes of events to write and read, of which 83,000 were long
argument values (the communication area, mostly) and 54,000 the values
decisions compared. Now it is one message out, one back, and 71,000 bytes
once most decisions have gone both ways. What is left of a 2.3 ms run is about 1.2 ms in the copy
(fork, the program, writing the events), 0.35 ms reading them, and 0.6 ms of
Python judging them.

Threads alone, without worker processes, gave 1.4 times the work with four:
Python threads take turns at reading what the copies report. Whole runs
therefore go to worker processes, and with eight the search does about 2.8
times the work of one in the same time; the rest is done in one place (judging each result,
writing and replaying tapes).

## Tests

```
cd cobul/tests && pytest -q        # 1244 tests
python3 memcheck.py                # macOS: the runtime under Guard Malloc
python3 bench.py                   # speed
```

| File | Checks |
|---|---|
| `test_t1_no_flag.py` | T1 on all 82 programs; M0 |
| `test_t2_same_behaviour.py` | T2 without variables, with tracing, with state tracing |
| `test_controller.py` | T2 under a controller; the protocol |
| `test_t3_paragraph_order.py` | T3 against stock `-ftraceall` (71 programs) and the hand-written references (13) |
| `test_t4_set_like_move.py` | T4 |
| `test_t5_field_table.py` | T5 on all programs |
| `test_t6_edited.py` | T6 |
| `test_events.py` | the events, on `tests/programs/*.cbl` |
| `test_stage2_rerun.py` | stage 2: its three tests on 71 programs, and the rules for copies |
| `test_parafuzz.py` | the paragraph fuzzer and the field-use lists, named operands and collected events it uses; copied and joined values, many-part conditions, function values, pieces of an item, texts compared for order, threads |
| `test_witgen.py` | the witness generator, with 1 and with 4 threads: 29 of the 30 outcomes of `programs/WITDEMO.cbl` from nothing, its `READ` through three edits that pass in one run, and the one outcome only a paragraph reaches; from the source alone, for a CICS program as they are usually written (`WITCOMM.cbl`) and one that is not CICS; what it says when it cannot; with the solver, without Z3, and with a model that strays |
| `test_witgen_corpus.py` | the 138 tapes found for `COACTUPC`: each plays back with the outcomes recorded, 736 of 774 together; the solver's model retraces each, and finds the other 38 impossible; the 21 paragraph-only findings tried again |
| `test_files.py` | files: all 50 outcomes of `programs/FILEDEMO.cbl` covered (47) or impossible (3); that an outcome which needs forty records is never called impossible, with loops cut to 2 and to 5 rounds; ten CardDemo batch programs, each outcome covered or impossible; the solver's model against runs on CardDemo's real data; tapes written by hand, a `USE` procedure, a VSAM status, an abend; a program that never ends with nothing set; what is refused |
| `test_dli.py` | `EXEC DLI`: what each command becomes, the interface block; `ACCEPT` as an input, with dates and times there are; all 28 outcomes of `programs/DLIDEMO.cbl`, covered (26) or impossible (2); a tape written by hand; CardDemo's programs with `EXEC DLI` |
| `test_sql.py` | `EXEC SQL`: what each statement becomes; `WHENEVER`, SQL in copybooks, a missing `SQLCA`; all 36 outcomes of `programs/SQLDEMO.cbl`; a tape of rows written by hand; CardDemo's three CICS programs with SQL, each outcome covered or impossible |
| `test_solve.py` | the solver, on `programs/SOLVE.cbl`: with known inputs its model makes the real program's decisions in the same order (150 runs), with unknown ones its conditions give the outcomes of any run; every outcome is found, and works, or is impossible; its formulas against the runtime and against Z3 |
| `test_witness_corpus.py` | Specter's witnesses from the corpus: stock against cobul on 511 inputs |
| `test_stage5_cics.py` | stage 5: the 17 CardDemo CICS programs compile; `COSGN00C` under a controller playing CICS |
| `test_stage4_decisions.py` | stage 4: outcomes and parts against clang's branch counts, on 76 programs |
| `test_stage3_supply.py` | stage 3: feeding a real file's records; `CBACT01C` with everything supplied |
| `test_tape.py` | the tape: written and played back on calls, files, `CBACT01C` and a CICS sign-on; tapes that end early or do not fit |
| `test_one_message.py` | a copy told everything in the message that starts it: `then`, `answers`, `quiet` and `args` |
| `test_carddemo_runs.py` | T2 on four CardDemo batch programs run for real, with their indexed input loaded from the sample data |

GnuCOBOL's own regression suite (`make -C build/tests check`, 1273 tests)
gives the same result for the fork as for the untouched 3.2.0 source built
the same way on this machine: the same 89 tests fail in both, all of them
because the macOS linker prints a deprecation warning for every module it
builds.

### Code that is not the program's own (`--original`, `--skip-paragraphs`, `--goal-lines`)

A program is often compiled with code that is not its own: a harness that
stands in for its files and sets its items, routines a generator added.
To the compiler those decisions are as good as any, and they can be three
quarters of all there are. A search that counts them all reports how well
it covers the harness, and spends its turns there.

`witgen.goals_of` makes the set of decisions that are asked for, from a
regular expression for the paragraphs that are not the program's or from
the lines of the source that are; `own.py` makes it from the source as it
was before the other code was put in (`--original`): a line counts if the
same paragraph there has it, as often as it does. (A list made by other
means is easily wrong, and what is not on it is neither aimed at nor
missed.) Nothing else changes in how a run is
made: every decision is still run and can be turned, since the way to the
program's own leads through the others. What changes is what is aimed at:

- `Direct.open_targets` has only outcomes that are asked for, so the
  pursuits and the count of what is left are about those;
- `Static.weight`, what an arm opens, counts only decisions that are asked
  for, so an arm of the harness that leads to none opens nothing;
- on the list, an outcome that is not asked for and opens nothing that is
  waits until the others have had their turns (`LATER`).

CardDemo's `CBTRN02C` under Specter's mock harness (279 decisions, 69 of
them the program's): 136 of the program's 138 outcomes in 60 seconds with
`--skip-paragraphs '^SPECTER-'`, 130 without, and each mark sooner (120 of
them after 29 seconds, not 36). Test: `test_direct.py`
(`programs/ONEREAD.cbl` with its reading routine taken as not its own).

**What the outside gives comes first.** Each thing a witness asked of the
outside with each other result, and more rounds of what it asked again
and again (more records of a file), were on the list with the weight of
an arm that opens one decision, behind every arm that opens more. No
file, one record and many is where tests of a program that reads begin,
and what a loop over a file does with its records is most of such a
program: they are now first in line (`FIRST`). The four CardDemo batch
programs under a mock harness, their own outcomes, 90 seconds: `CBACT04C`
123 of 124 (77 before; half of them after 2 seconds, not 94), `CBTRN02C`
95% after 18 seconds (52), `CBTRN03C` after 10 (36), `CBTRN01C` as before.
CardDemo as it is (33 programs, 60 seconds each, the search alone) and the
two sets below: the same within what two runs differ by.

**A tape that is not a run is no witness.** A run in a copy may take a
way the program itself does not when its tape is played (a label of a
HANDLE that CICS would not take): the replay ends with status 96, the
tape does not fit. Such a run was kept with what the replay took and
counted in `real_mismatch`; it is now dropped (`real_unfit` in the
stats), so every witness there is replays.

### Where a decision has what it tests from, measured (`scan.py`, `--scan`)

The search has a model of how a value gets from the input to the item a
decision tests (`sources()`), put together from what the statements say.
Where the model is wrong a value is put on the tape and does not arrive,
and nothing says so. `scan.py` asks the program instead: for a decision
and a witness whose run comes to it, the run is made once more, stopped
at each thing it asks of the outside (a mark at each); then each byte of
each thing it was given before the decision is changed in a copy from the
mark before it (halves first, so bytes that change nothing cost little),
and the copy's decisions are compared with the run's. What the decision
compares then either changes with the run coming to it the same way
(`tracks`: the bytes it is had from, each with the place it lands in),
or changes only where an earlier decision went the other way (`after`: a
switch set under it, or what a record the run was not given would set),
or does not change. The bytes that turn an earlier decision first name
that decision. No search and no model; some hundred copies a second.
`programs/SCANNED.cbl` has one of each kind. It is a measurement for now:
the search does not use it yet.

### Many short runs from a mark in one command (`trials`)

A whole run of a witness is a process that is started, loaded and
connected, with every event sent to the controller: 4 to 7 ms. A copy
from a mark (`rerun`) saves the start; it still connects and sends its
events. What a search asks most often needs neither: "with this record
in place of that one, does the run still make the decisions it made as
far as this decision, and what does that decision compare then?"

`trials` (cobulctl `Session.trials`) asks that of a mark for a list of
variants in one command with one reply. The run has to be taking its
results by itself ("answers"). For each variant the mark makes a process
that connects to nobody: it replaces or inserts results of the answers
by their place in the list (`patch`, `insert`), sets items (`set`), goes
on, and is told the decisions the run made from the mark on (`expect`,
each as number * 2 + outcome) and the decision after them (`gate`).
Every decision it makes is compared in the runtime (`trial_decision`);
no event is built or sent. It ends with one line:

- `{"reached": true, "outcome": ..., "parts": [...]}`: it made those
  decisions and came to the gate: which way that went and what it
  compared;
- `{"reached": false, "at": i, "id": d, "outcome": o, "parts": [...]}`:
  its i-th decision was another one or went another way, and what that
  one compared; with `later: n` it may make n more decisions, and
  `"again": {...}` says what the gate compared when it came to it after
  all;
- `"ended": true` when the run was over first, `"time": true` when it was
  stopped (`ms`).

Measured on this machine: 2,600 a second for a short run (a process is
made in 0.37 ms; the commands are sent thirty variants at a time, since
making a process of a mark that holds a long command takes longer), 1,300
a second for trials that make 437 decisions each in CardDemo's `CBACT04C`
under a mock harness, where whole runs are 270 a second. Sixty records
made at random for `programs/SCANNED.cbl` and three hundred changes of
`CBACT04C`'s results: every trial says what the whole run does
(`test_direct.py`). The search does not use it yet.

### Runs followed with their inputs known and unknown (`follow.py`, `--method follow`)

`solve.py` goes through the whole program with its inputs unknown, every
path at once, and does not fit a large program. `follow.py` goes through
one witness's run with the same machine: at each decision it goes the way
the witness's own inputs make it go, and nothing is forked. Every input
byte is a variable with its value in this run beside it, so what comes
out is the condition of each decision of the run in terms of the input
bytes. The size is that of the run. Both sides of a test over plain moves
are run and joined, so an item set to a literal under such a test is
"this if it held, else that", and a decision on the item is one on what
the test read. After the join it is one path again, and a loop is
followed for as many rounds as the run makes.

The model is another reading of the program than the runtime's, and the
two differ most where a number is no number (zero bytes, blanks,
HIGH-VALUES: what an empty record holds), which every routine of the
runtime reads in its own way. Two things keep a followed run the run it
is. A statement that only moves or works out is also done by the runtime
on the bytes the run has, and where the two do not write the same the
runtime's bytes are what the items hold. And at a decision where the run
itself went the other way than the model, the run is followed and
nothing is asked of that condition. Both are counted in the log
(`not followed: line N: a statement the runtime does another way`,
`... a decision that went as the run, not as the model`). One such
difference is in the model itself now: arithmetic (not a comparison, and
not ADD or SUBTRACT of a whole number without GIVING) takes an item that
begins with HIGH-VALUE or LOW-VALUE as more, or less, than any number of
its size.

For a decision on the run, two questions (`Asker`):

- `quick`: the decision by itself. Only the bytes its value comes from in
  this run change (of "this if c, else that": those of c and of the side
  taken), the others stay. The earlier conditions are not looked at. It
  is a small question and a run is cheap, so this is asked first and the
  answer is run.
- `exact`: where that run did not take the outcome, with the path kept:
  `c1 and ... and c(k-1) and not ck`, of which only the conditions that
  read a byte that may change are asked. Where that has no answer, Z3
  names the earlier conditions in its way, and the path is kept only up
  to the first of them: a flag that is tested again and again is turned
  by the same input at every one of its tests, so the run of such an
  answer is another from there on.

`--method follow` is a search made of this (`Search`). A run that ended
is followed; for every decision on it with a way no run has gone, the
inputs are asked for and run; a run that shows something new is a witness
and is followed in its turn. The run followed next is the one with most
such decisions on it, those asked for (`--goal-lines`,
`--skip-paragraphs`) before the others. Three more things it does:

- a READ that gave no record is given one (the first and the last such
  READ of each statement): no decision need test that, and what a
  program does with a record it does only when there is one;
- a run that came to a decision and went as before, on another path, is
  gone on from for a number of steps though it shows nothing new: what
  a decision waits for may be several records away. Such runs have a
  quarter of the time and no more, and none is gone on from that was
  given more than twice what the run before it was: a chain of them
  that gains nothing must not hold up the witnesses;
- an outcome that had no answer on run after run is asked on fewer and
  fewer of them.

It starts from the run with nothing set, or from the witnesses of an
earlier search (`--from found/witnesses.jsonl`): then it is the
second half of that search. What a run is started with (a program that
is called with a record: the record, its length, the other items named
for the start) is input as what it reads is. So is what a CALL or a
command could have set and the run was given nothing for (a response, a
code, the items of a row): it holds what it held, and an answer may give
it something else.

CardDemo's `CBACT04C` and `CBTRN03C` under a mock harness, 62 decisions
of their own each, from the witnesses an earlier 60-second
`--method direct` had left (105 and 120 of 124 own outcomes), 60 seconds:
122 and 122 of 124. From nothing, 60 seconds, against `--method direct`
in the same time: four CardDemo batch programs under the harness 114,
119, 101 and 96 of 124, 138, 124 and 100 own outcomes (`direct` 122,
136, 122, 98); four of GENAPP's database programs, which were not
looked at while this was made, 24 of 38, 14 of 14, 83 of 84 and 42 of 42
(`direct` 34, 14, 79, 42). What it leaves on the harnessed programs
needs several more records in a particular order, which `direct` finds;
what `direct` leaves needs a value worked out. `--method all` runs the
two in turns from the same witnesses (`Direct.begin/turns/end`,
`Search.begin/turns/end`): the same eight programs, 60 seconds, 122,
134, 122, 98 and 36, 14, 84, 42: 652 of 664 outcomes, where `direct`
takes 647. `--from found/witnesses.jsonl` starts any method from the
witnesses of an earlier search.

A decision may test what the program set, not what it read: a mark
moved to under an earlier decision, a code moved in before a routine is
performed, a count. On a run that comes to it nothing can be asked of
it, since no input is in its condition there. `Search.written` asks the
earlier decisions instead: those right under an arm of which what it
tests is written, by a statement there or in what is performed from
there (`Static.set_under`), that depend on an input and are before it on
the run, the nearest first, with the path up to them kept, whether or
not some run went their other way already. The run of such an answer
that takes the outcome is a witness; one that comes to the decision and
goes as before is gone on from. `tests/programs/SETEARLY.cbl` (three
marks set from the first record and tested where a later record gives
cause): 23 of 26 outcomes without this, 26 with it. The harnessed
CardDemo programs, `--method follow` alone, 60 seconds: `CBTRN03C` 101
of 124 own outcomes before and 119 after.

An outcome may need several more records, each the one the program
asks for at that place: a header, the items in their order, a trailer.
A record more at a time shows nothing new for most of the way, and the
records it needs do not exist on any run. `unroll.py` follows a run past
them. A READ that gave the run no record is given one that does not
exist yet (`Follow.no_record`): its status and bytes are inputs, the
record is there if the status says so. From there on a decision that
depends on such inputs is not gone through as the run went but as the
way to the outcome says (`Unroll.choose`): as the values say, but not
into a way from which the outcome's statement is not come to and not
once more round a loop it is outside of. `unroll.Graph` has the
statement list as places and ways for that, with the cost of the
shortest way from a place to a goal looked up in tables that are filled
a region at a time (`Graph.cost`), so a cascade of a thousand tests is
gone through once. Where the way to go is not the one the values say,
the solver is asked for values of the inputs that do not exist yet,
the path so far kept; at the outcome's decision it is asked for the
outcome, and its answer is every record of the sequence at once. The
run is then followed to its end and the tape is run for real. A pass
that does not get there says what was in its way, and the ways under
which that is written are gone toward first in the next passes
(`unroll.unroll`). A pass that fails is also made again with one of the
ways it turned left as it was, as the nearest way to one thing may close
the way to the next. These have a quarter of the time all passes have
and a second, or a hundredth of the search's time, besides
(`OTHERS_SHARE`, `OTHERS_LEAST`; where the passes take a few seconds in
all, that is still more than half of them). The report says how much it
was. Without the limit there may be two for each pass of the other kind:
on `tests/programs/BELLHOP.cbl` they took 6.7 of 8.3 seconds, for the
same outcomes. Which runs are gone on from
for an outcome, and which outcomes first: `Search.from_which`, `Search.unrolls` (a way that
many outcomes wait behind, more often). `tests/programs/CONVOY.cbl`
(fourteen records in order): 11 of 20 outcomes without this, 19 with it
in three seconds, which is all an input can take. The four harnessed
CardDemo programs, `--method follow` alone, 60 seconds, with this and
the step before it: 119, 128, 122 and 96 of 124, 138, 124 and 100 own
outcomes, where the follower had 101, 119, 114 and 96.

A run that does not end shows nothing that counts, whatever it took. A
loop that asks for the next thing until a status says there is no more
makes such runs, once the input that gives the status is used up and
every request is answered "fine"; with one such loop in another the end
of one leads back into the other. A run that took what no run that ends
did is kept for that (`Direct.stray`) and led to its end by one more
pass past its input (`unroll.leave`). There the goal is the end of the
program: a loop's test that is to go the other way and reads nothing
that can be asked for is followed back to the ways under which what it
tests is written, those to what they test, and so on; what was wanted
last is had first. A way that puts a fixed value there that does not
give what is wanted is not gone toward (`Static.fits`); after one that
can give it, the test itself is, before something else is written.
Where the run asks for nothing more at all, the last records it was
given are taken back. Where the run with nothing set does not end
either, the first witness is made this way. `tests/programs/SEGLOOPS.cbl`
(two such loops): no outcome of 42 without this, 37 to 39 with it.

A run tells what it did when it ends; one that is stopped at its limit
tells nothing, which is not the same as having done nothing. It is noted
with the outcome it was made for (`Direct.unseen`) and made again as far
as it gets when it has its turn, first the one made for what most waits
behind (`Direct.sight`). It is led out for something: for that outcome,
or for the ones of most worth that only it took. The nearest end of a
program is often one before the loop, so an end without that outcome is
no answer, and neither is what the run was given up to there taken back
(`leave(..., floor, goal)`). `tests/programs/FERRIES.cbl` is a small one
of the kind.

There are runs that no record more leads out: the file was at its end long
before, the program noted that and does not read on, and what would end the
loop comes from that file. Such a run is given its records from the first
READ that got none on, along its own decisions up to what it took
(`unroll.relight`), and is led out from there (`Search.led_lit`). What a file
statement is given then says its status too, the one it was taken to have
(`child_of`): left out, the usual one of that statement was used, and the run
went another way. `tests/programs/TOLLGATE.cbl` is a small one of the kind.

Behind a gate there is often a row of decisions, each on a field of its own.
A run for each of them shows one outcome at a time. `Direct.together` makes
one run with the input that up to 64 of them ask for; where one of them sends
the run another way, those left are asked for once more in one run, or half of
them in each if the run had none. On a generated program with 990 such fields
behind its gate, 300 seconds gave 1,271 of 2,264 outcomes without it and 2,263
with it. `tests/programs/CUSTOMS.cbl` is a small one of the kind.

An outcome is worth what waits behind it, also where a flag is between: what
sets the flag is worth its share of what waits for the flag, in every search
(`Search.wanted`, `Direct.weigh`).

Once the path says that a READ gave a record, the record area holds that
record, and no more "this, or else what the READ before gave, or else
..." (`Follow.settled`). A pass over 44 records with a row of 900 tests of
the record took 0.5 seconds with this and 6.3 without, for the same
answer; most passes had been stopped before that, and begun again.

A record may also be wanted in the middle of what a run read, not at
its end: a record of another kind before the next one, as where a
program reads what a step is given and then any number of records that
set something for it. Changing a record the run had into that one leaves
the run a record short. `unroll.unroll(..., put=k)` puts a record that
does not exist in before the one the k-th thing the run was given (a
READ) had. Up to there the inputs are taken as they are, which is also
much faster; the new record is unknown and is steered as above, toward
the way under which what the outcome tests is set (`Static.set_arms`)
and then to the outcome; what the run was given after it comes after it
as it was. The READs tried for an outcome are those nearest before the
last time the run came to the decision the outcome waits at
(`Search.puts`; where among its decisions a run asked for each thing it
was given is seen by going through it once with its inputs as they are,
`Asked`). `tests/programs/PIANOLA.cbl` (eight bars, and stops before
any of them that are looked at after the last): 23 of 26 outcomes
without this, 26 with it.

A run that was followed may give dozens of such records to put in, and
in a large program all the passes of one can take what a turn has for
them. So each has its first pass, the one toward the way that sets what
the outcome tests, before any has the rest of its passes; what a turn
has no time for is kept for the next (`Search.pay`), and what a round
has no time for is told to the next round (`memory.json`), which makes
the run again and goes on with them without following it.

Where only the first message is kept, what a late check says is seen by a
run in which every earlier check found nothing to say. On the run at hand
the decision reads no input, for an earlier check wrote the item it tests.
`Follow.made_under` tells, from the run's own writes and copies, under which
decisions that was written, nearest first, and `Search.unmade` proposes a
record put in that makes such a decision go the other way: one under which
what it tests is written, those that copy a value in before those that
clear. A chain of them is had step by step: a run that has the step and not
yet the outcome is no witness, but it is gone on from toward that outcome,
up to `DEPTH` steps. `tests/programs/FIRSTMSG.cbl` (a form of four fields,
in any order, checked one after the other): 38 of 44 possible outcomes with
`--method follow` without this, 44 with it.

A program may go on for long after a READ told it there is no more: one
that asks one file for what each of its steps is given, and takes "no
more" as "nothing special". A run with ten records then makes nearly
all its decisions after its input ended; nothing there reads an input,
so nothing can be asked, and a record more shows nothing new by itself.
`Search.lengthened` gives such a run (more than `DARK` decisions after
the end of its input, and a quarter of all it makes) records where its
input ended: 1, 2, 4, ... of them, as long as what is left of the run
after its input gets shorter and it takes what it took. What such a
record holds is found by trying: the record area as it was, a record of
zeros, of blanks, of low-values, the records the run had before. The run
with least left after its input is followed in the place of the witness,
each of its records an input of its own. A run that ends soon after its
input is left as it is. A program that looks for the record of the step
it is at, and goes past any other, has no use for a record that is not
that one: where the run compared an item of what the READ gave with one
the program holds, before it found the end, the records it is given
have there what the program holds then (`Direct.rule_of`, the runtime's
`rules`; what a rule gave is in the tape as any other record).
`tests/programs/DOORMAN.cbl` (sixty steps, each looking for its own
record): 26 of 30 outcomes without this, with `--method follow` and with
`--method direct`; 30 with it. The four harnessed CardDemo programs, `--method
follow` alone, 60 seconds: 122, 136, 122 and 96 of 124, 138, 124 and 100
own outcomes with this and the steps before it (476 of 486, where
`--method all` has 478 and the follower had 430).

At its end the search says what the open outcomes wait for
(`Search.waits`, in the log and in `report.txt` under "open outcomes").
An outcome on a decision no run comes to waits for a way to it: the
nearest way above it (`Static.above`) that no run has gone, on a
decision that runs do come to. Many outcomes can wait behind one such
way, so the list is short where the list of open outcomes is long. For
each way it says what became of it: on how many followed runs it was,
how often its condition read no input there (what it tests was set by
the program) and what sets it was asked instead, how often it was asked
itself, without an answer, with an answer
that was run before, and whether the runs of the answers took it, came
to it and went as before, or did not come to it.

`--follow N --from witnesses.jsonl` is the measurement it began
as, with `exact` only: on the N witnesses that take most of what is
asked for, whether the model made the run's decisions, the time, what
the decisions test, how many could be turned and how many answers did
what they were for when run. It adds nothing to the witnesses. It came
out of a review of how to solve a decision for its inputs, as the rival
of measuring in copies (`scan.py`, `trials`); a comparison of two
prototypes on four programs had the solver ahead (24 of 34 open outcomes
against 1).

### Every search in turns (`--method units`, `units.py`, `clear.py`)

`--method units` runs `direct`, `follow`, the tables of `units.py` (a part
of the program from the storage a real run had there, every way through it
at once), `clear.py` and, where the program is performed in part by code
that is not counted (`--skip-paragraphs`, `--goal-lines`), `answers.py`,
in turns. Each goes on from all the witnesses there are, and the one that
finds more has more of the time. What it is paid for is the outcomes asked
for; of the others (code that is run and not counted) no more than one for
a run, or one step that takes a thousand of them would have the rest of the
round. To lead runs out that do not end (`follow.py`, above) is a search
of its own here, with no part of the time while there is no such run.

`clear.py` is for a decision that tests what the program itself has set,
under many decisions before it: a form whose fields are looked at one
after the other and set one flag, of which only the first gives the
message. One field put right changes nothing that can be seen, so a
search that goes by what a run shows has nothing to go on. Here the
places of the run that set what the decision tests are found
(`Static.writers`), each is asked to go the other way with the run up to
it kept, and the answers are put into one run. That run is gone on from
while fewer places are in the way or the first of them comes later. An
outcome tried in vain comes after the others the next time; what was
tried before any run came to its decision does not count once one does.
`programs/PERMIT.cbl` (sixteen fields), 30 seconds from nothing: 41 of 58
outcomes without it, 58 with it.

The context of a run is the program's own storage, as far as its decisions
read it. Every run tells how it changed (`stops` with `context`), which
makes it a third to a half longer (a run of 200 decisions: 2 milliseconds),
and `context.py` keeps a map of it: for a way
that no run has gone, in which runs, and at which places, the context was
such that the decision would have gone it. Often it was, only somewhere
else, or no longer when the run came there. The search `context` is
`clear.py` going by that: in the way is only what took it away after the
last time it was there, and any run that had it may be the one to go on
from, a witness or not. The two take turns, and the one that finds more for
its time has more of them, the other at least a fifth of the time. `--no-context` leaves out the map
and this search, to compare the two on a program. A run is always
made from its inputs, from the start; the context is never set. With a
runtime from before `context` the search does without the map (the log says
so): build the compiler again.

What is asked first goes by what waits behind it: a decision that has to
go one way before two hundred open outcomes can be come to is worth two
hundred, in every one of these searches. A decision may also wait for
something the program sets elsewhere: a flag, or a constant a caller moves
before the PERFORM. No input turns it there. `routes.py` finds what has
to happen first, as a shortest path in a graph: a node is a place of the
program and what one item has to hold there, and the edges go backward,
through a MOVE to the item it copies, through a PERFORM from its end to
its start and out only to where it was come to from. Every way on the
path that no run has gone costs one. Code that only stands for input and is
not counted (`--skip-paragraphs`) is not gone into: what it writes may be
anything, and what waits for it waits at the test of its answer
(`programs/PARCELS.cbl`). The path ends at the start of the program,
or where nothing is needed any more and a run has been. In a program too
large to look at all of it, the cheapest path as far as it was looked at is
taken. The first way on it that no run has gone is what is asked
for now, and what waits at the end of the path counts for it. In
`programs/ERRANDS.cbl` a word is handed on through three items and said
under the last of four flags, each set under the one before it: the route
from the test for the word leads through five ways to the one test that
reads input. A route is a hint and no claim: the solver still has to find
the input, and the run decides.

A decision that reads no input on a run may read some on another: an item
the program has just filled with spaces holds what a record gave it on the
run that came by the other way. `follow` notes for what it follows which
decisions made each item what it is, and those are asked to go another way
(`programs/CHECKS.cbl`). And the run to go on from is chosen by where its
trail last wrote what an open decision tests: what was asked in vain on
one run is worth less on those that are alike in this, and as much as ever
on one that is not.

Where code that is not counted stands for input, one open outcome is a
question to that code: with which records does it return this. A run may
take a second and shows many things, so the answers that are not in each
other's way are put in one tape, one after the other: eight, then twice as
many as long as the run takes them all. The one that most waits behind
comes first, and is asked for by itself if it is not had with the others.
`programs/SURVEY.cbl` (24 replies to eight questions): 7 witnesses, where
a run for each is 25.

One question has a limited time, putting it to the solver included; it
gets more when its place is asked from again, and the more outcomes wait
behind it. It is put in two forms, with its numbers held to digits and
without, in turns and each time with twice as long: one of the two is often
quick where the other finds nothing for minutes.

A round leaves `memory.json` next to its `witnesses.jsonl`, and the round
that is given those witnesses (`--from`) reads it (`kept.py`): what was
asked in vain, which then comes later, the witnesses a search went on from,
which then make room for others, the runs that had what an open
outcome needs somewhere else, and the runs that were on the way
to an outcome. Such a run is no witness, for it shows nothing new yet: some
of the fields that have to be right are, and the message is the same.
Without it every round began that way again at its start. The file also
says what each search found for its time, and the one that found most has the
first turn. Nothing in the file is taken for true, and without the file a
round runs as before. `memory.runs` beside it holds what the runs of the
witnesses showed, so that they need not be made again: it is read only if
the program, its tables and the tools are the same as they were.

### Where a search stalls (`stalls.py`)

Every round of `follow` and `units` ends with two files in its `--out`:

- `stalls.txt`: how many open outcomes wait behind which gate (the way
  that has to be gone first on the cheapest route known, found along the
  routes above; there may be others), how far they are from it, what
  kind of test the gate is, where what it tests comes from (a file,
  constants, a computation, a called program), whether a run ever had
  the context it needs (never; at another place; at the gate's own way,
  and lost before it), what each search tried there and how that ended.
  Counts and kinds only. No name, line, value or statement of the
  program is in it; gates are `G1`, `G2`.
- `stalls.jsonl`: the same with decisions and lines, to look a gate up in
  the source.

`python3 cobul/stalls.py ROUND1 ROUND2 ...` adds up the rounds of one loop
(their directories, in their order): what each round covered, and the
gates that are left with all that was tried at them in any round. A gate
that stays for rounds with the same end is where the search lacks
something.

For someone, or an agent, who runs witgen on a program that may not be
shown and reports to someone who may not see it:

1. After every round, `python3 cobul/stalls.py` with all rounds of the
   loop so far. Send its output as it is. Do not send `stalls.jsonl`,
   witnesses, the log or the source.
2. Asked about a gate (`G3`), look up its line in `stalls.jsonl` of the
   last round (gates are in the same order there, after the first line).
   Say in general words what has to be true for the gate to open and what
   sets that: "a counter that only grows when a second file has a match".
   No names, values, line numbers or statements.
3. Where a snippet is asked for, write a small program of your own that
   has the same obstacle with other names and values, check that witgen
   stalls on it too, and send that.
4. Do not change options, sources or witnesses between the rounds of a
   loop, and say which commit ran.

### Programs it was not made on (`sweep.py`)

What witgen does with a program it has never seen is what it is worth.
`cobul/sweep.py --out DIR SOURCES...` runs it on every `.cbl`, `.cob` and
`.cobol` file under SOURCES with nothing set for any of them (every
directory with a copybook is given as `-I`) and writes one table:
outcomes taken, shown to be taken by no input, left open, and for a
program that did not run its last line.

Nothing goes into witgen for one program. A program that does badly
shows something the language allows and witgen did not know; that is
what gets fixed, said as the language says it, and it has to help
programs other than the one that showed it. On two public sets that no
part of witgen was written on (IBM's GENAPP sample application for CICS,
DB2 and VSAM, 31 programs; the Open Mainframe Project's COBOL course, 32
programs), `--method both`, 90 seconds a program:

| | Programs that ran | Taken | Settled (taken or shown out of reach) |
|---|---|---|---|
| before | 31 of 63 | 330 of 416 (79.3%), search alone | 80.3% |
| now | 50 of 63 | 501 of 528 (94.9%) | 99.6% |

Of the 13 that do not run, five lack the copybooks of their maps, five
are exercises with an error left in for the student, one loops for ever
by design and one makes more events than `--max-events` in its one run
(a million rounds of a loop that asks for nothing). What they showed:

- **`PROGRAM-ID. NAME` without a period.** IBM's compiler takes it;
  GnuCOBOL does not. witgen adds the period on the same line
  (`closed_program_id`). Twenty programs did not compile for this.
- **The items of the communication area are inputs as they are.** Which
  items are copies of `DFHCOMMAREA` is found by a run with marks in it,
  looked at where the first paragraph is left. A program that tests the
  area's own items and returns before that had no input at all. The
  area's items need no run to be known. `programs/AREAONLY.cbl`.
- **An address** (`SET p TO ADDRESS OF item`). The solver stopped
  following the program there. It is eight bytes nothing is known about,
  and the program goes on. With it the solver shows the outcomes that are
  left to be out of reach where a routine asks again what its caller
  settled.
- **A program without a decision has one run**, and that run is its
  witness (there was none: nothing in it was "new").
- **Intrinsic functions that are given a count of their arguments.** The
  solver calls the runtime's functions; its list of those that take a
  count had the ones programs had used so far, and on Apple's arm64 such
  a call has to say which arguments come before the `...`. A program
  with `FUNCTION RANDOM` ended the solver's process. The list is now all
  of them, checked against `libcob/intrinsic.c` by a test.
- When the solver's model and a witness differ, the log says at which
  decision.
- **A source with an error ended the compiler with a signal.** `-fcobul`
  collects the cross-reference of every program (which paragraph uses
  which item); GnuCOBOL's code for that takes a name that is not defined
  for a field (its own `-Xref` ends the same way). The compiler now says
  what is wrong and ends with status 1 (`cobc_xref_set_receiving`).

### Specter's witnesses

The mock programs and the witnesses' input files are in
`tests/corpus/witnesses/` (511 inputs; `corpus/README.md`), and
`test_witness_corpus.py` runs them with nothing outside the repository.
`specter_witnesses.py` regenerates them from Specter (`--save-inputs`), and
`test_specter_witnesses.py` runs it against Specter's own files when Specter
is on the machine.

`specter_witnesses.py` replays Specter's stored test cases. Each witness is fed, through Specter's
own code, to Specter's mock-instrumented program compiled by stock GnuCOBOL,
by cobul, and by cobul with decisions. Checked for every witness: the cobul
builds give the stock build's exit status, standard output and standard
error, with no variable set and with tracing on; and the paragraphs cobul's
trace says were entered are, in order, the ones Specter's own `SPECTER-TRACE`
probes report.

| Program | Witnesses | From | Result |
|---|---|---|---|
| COSGN00C | 10 | `specter/examples/COSGN00C_tests.jsonl` | same |
| COTRN00C | 30 | `specter/examples/COTRN00C_tests.jsonl` | same |
| COPAUA0C | 24 | `specter/examples/tests.jsonl` | same |
| CBSTM03A | 35 | `specter-algos/stores/*.jsonl` | same; 6 of them make the program loop until the timeout, and are compared on what both builds print until then |
| COACTUPC | 179 | `specter/examples/COACTUPC_tests.jsonl` | not run: Specter has no mock of it that compiles (the one in its build directory has 130 errors under stock `cobc`, and instrumenting afresh stops at Specter's compile-fix step) |

For CBSTM03A the stores also record each witness's paragraphs and branches;
the stock build made here reproduces them for all 29 that end. That needs
the mock compiled as specter-algos compiled it, without `-std=ibm`: with it,
two branches go the other way.

The same comparison on every input Specter's witness search tries (its six
algorithms, seed 42): CBACT01C 206 inputs, COSGN00C 206, CBSTM03A 206 (57 of
them unending), no difference. The first two are part of the test suite; the
third takes a quarter of an hour (`--search CBSTM03A`).

One thing this turned up in Specter rather than in cobul: COPAUA0C's mock
comments out the headers of two paragraphs (`2100-EXIT`, `MAIN-PARA`) but
keeps their trace probes, so Specter reports them as entered although the
compiled program has no such paragraphs. cobul's trace does not list them,
and they are left out of the paragraph check.

What is run of spec section 10:

- **Small programs (58) and control flow (13)**: every test.
- **CardDemo batch (11)**: all are compiled and checked for T1 and T5.
  `CBACT01C`, `CBACT02C`, `CBACT03C` and `CBCUS01C` are also run (T2): each
  reads one indexed file, which the tests load from `app/data/ASCII`; for
  `CBACT01C` a stand-in replaces the assembler routine `COBDATFT`. The other
  seven need several files and the JCL's set-up (`CBACT04C`, `CBTRN01C`,
  `CBTRN02C`, `CBTRN03C`), are subprograms (`CBSTM03B`, `CSUTLDTC`) or wait
  on an assembler routine (`COBSWAIT`); they are not run on real files. From
  tapes the first five of them are (`test_files.py`).
- **Specter samples (3)**: their mock builds are compared with stock on
  Specter's witnesses and on its witness search, above.

The programs of spec section 10 are in `tests/corpus/`, copied from where
the spec says they are; `tests/common.py` names the environment variables
that point the tests elsewhere.
The stock compiler is `/opt/homebrew/bin/cobc` (`COBUL_STOCK_COBC`).

On Debian 13 the packaged stock compiler (`gnucobol3`) will not do as the
one to compare with: every program it compiles prints a warning about its
libxml2 version, and the comparisons count that as a difference. Build the
untouched 3.2.0 from this repository instead, the same way as the fork:

```
git worktree add ../gnucobol-stock c3a7284    # GnuCOBOL 3.2.0 as imported
mkdir ../gnucobol-stock/cobul && cp cobul/build.sh ../gnucobol-stock/cobul/
../gnucobol-stock/cobul/build.sh --no-z3
export COBUL_STOCK_COBC=$(cd .. && pwd)/gnucobol-stock/_inst/bin/cobc
```

The tests of stage 4 that compare with clang's branch counts are skipped
where clang and its coverage tools are not installed.

## Speed

Measured, not judged (spec section 9). `python3 cobul/tests/bench.py`, a
paragraph with a `DIVIDE` and an `IF` performed a million times, on the
machine this was built on (Apple silicon, December 14, 2026):

| Run | Seconds | Against stock |
|---|---|---|
| stock GnuCOBOL 3.2.0 | 0.21 | 1.0 |
| `-fcobul`, no variable set | 0.22 | 1.1 |
| `-fcobul -fcobul-decisions`, no variable set | 0.23 | 1.1 |
| `-fcobul`, `COBUL_TRACE` (2,000,002 events) | 1.48 | 7.0 |
| the same with `COBUL_TRACE_STATE=changes` | 1.90 | 9.0 |
| `-fcobul -fcobul-decisions`, `COBUL_TRACE` (4,000,003 events) | 2.51 | 11.9 |

Under a controller that continues at every stop: 17 microseconds a stop
(40,002 stops in 0.68 s). Nothing reads all storage unless asked: `changes`,
`get` with `all`, and `COBUL_TRACE_STATE` are the only things that do.

## Open questions of the spec

What the code does today, until they are decided:

1. **Declaratives**: a `perform` boundary with `"declarative": true`.
2. **Leaving a `PERFORM` by `GO TO`**: a `goto` with `depth` unchanged; the
   `PERFORM` stays open and `open_performs` shows it.
3. **`LINKAGE` items with no address**: `get` says `"available": false`,
   `set` is refused.
4. **Character set**: one character per byte, whatever the bytes are; no
   EBCDIC anywhere. The CICS stand-in copybooks use ASCII values.
5. **Java side**: not decided here. Paragraphs are identified by name and,
   in the field table file, by id and line; decisions by id and line.
6. **Running a paragraph the program has not reached**: not built.

## The spec's notes for the implementer (section 13)

Read against the compiler source, as M0 asks:

- **Paragraph starts have a hook**: yes, `output_section_info` in
  `cobc/codegen.c`. cobul's call sits a little earlier, right after the
  paragraph's label, and does not depend on the trace flags.
- **How `PERFORM` works**: as described. One addition: with `-std=ibm` the
  return block searches the whole frame stack (`perform-osvs`), so one return
  can close several open `PERFORM`s. The generated code therefore passes the
  frame depth to the runtime at each `PERFORM` and return, and the runtime
  keeps no count of its own.
- **Telling the kinds apart**: as described. An altered `GO TO` is not the
  `GO TO` statement at all but a `switch` at the start of its paragraph; that
  is where `altered: true` comes from.
- **A walk over all fields exists** (`output_display_fields`): cobul has its
  own walk, because it needs every item, also unreferenced ones, and their
  88-levels.
- **External operations are single runtime calls**: yes; the compiler emits
  them from `cobc/typeck.c` and cobul wraps them by function name when the
  statement is generated.
- **Hooks go after the paragraph's label**: yes.

## How it is built

- **`cobc/flag.def`**: the flags `-fcobul`, `-fcobul-decisions`,
  `-fcobul-code` and `-fcobul-probes`.
- **`cobc/typeck.c`**, **`cobc/tree.h`**: a tree that does a `MOVE` or an
  arithmetic statement keeps what the source said (`struct cobul_note`), for
  `-fcobul-code`.
- **`cobc/codegen.c`**: everything marked `cobul`. With the flag, each program
  function gets a `cobul_p` structure describing its paragraphs and data
  items, and calls to the runtime: at program start and end, after each
  paragraph label, before the jump of each `PERFORM` and `GO TO`, in the
  implicit `PERFORM` return block, around `CALL`, after file and `ACCEPT`
  calls. Each statement stores its line in `cobul_p.stmt`. Every call is
  guarded by `if (cobul_p.on)`, which the runtime leaves at 0 unless a
  `COBUL_` variable is set.
  With `-fcobul-probes`, each decision's probe (`output_cobul_probes`,
  planned by `cobul_probe_plan` before the program's code is generated so
  that the anchors can be put in) and a function `PROG_cobul_probe` that
  calls the program's function with entry -30.
- **`libcob/cobul.c`**: the runtime: events, trace file, controller, values.
- **`libcob/common.h`**: the structures and prototypes shared by the two.
- **`libcob/common.c`**: one call, so that programs still running when the
  runtime shuts down are reported as abended.

Limits:

- A program compiled with `-fodoslide` is not supported: field addresses are
  taken as fixed.
- A recursive program's parameters and LOCAL-STORAGE are those of its
  innermost call.
- The man page does not list the new flags (`cobc --help` does).
