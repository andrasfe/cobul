# Hand-written references (T3)

`flow/NN_name.txt` holds the events the control-flow program
`~/frameladder/conformance/cases/NN_name.cbl` must produce. Each list was
derived by reading the COBOL source, not by running anything, and is kept as
the reference that cobul's trace is compared with
(`test_t3_paragraph_order.py`).

One line per event, in execution order:

```
enter <PARA>:<LINE>
perform <FROM>:<LINE> -> <TO>:<LINE> depth=<N>
goto <FROM>:<LINE> -> <TO>:<LINE> depth=<N>
goto-altered <FROM>:<LINE> -> <TO>:<LINE> depth=<N>
fall_through <FROM>:<LINE> -> <TO>:<LINE> depth=<N>
return <FROM>:<LINE> -> <TO>:<LINE> depth=<N>
exit <PARA>:<LINE> <how>
```

Lines:

- **Into a paragraph** (`enter`, and the `TO` of `perform`, `goto`,
  `fall_through`): the line of the paragraph's header.
- **`perform` and `goto`, `FROM`**: the line of the `PERFORM` or `GO TO`
  statement.
- **`fall_through` and `return`, `FROM`; `exit`**: the line of the last
  statement that executed in the paragraph being left. Statements are the
  verbs; clauses such as `WHEN`, `ELSE` and `UNTIL` are not statements. After
  a `PERFORM` returns, the last statement executed is that `PERFORM`.
- **`return`, `TO`**: the line of the `PERFORM` statement being returned to.

`depth` is the number of open out-of-line `PERFORM`s after the move.
