"""solve.py: inputs that take a path, worked out from what the statements
do (-fcobul-code).

programs/SOLVE.cbl makes decisions on what each kind of statement makes of
its inputs.  The model is checked against the real program in both of its
uses: with known inputs it has to make the same decisions in the same
order; run once with nothing known, the conditions it ends up with have to
give, for any inputs, the outcomes of the real run with those.
"""
import json
import os
import random
import sys
from decimal import Decimal

import pytest

from common import BASE_FLAGS, FORK_COBC, REPO, clean_env, own_program, run

sys.path.insert(0, str(REPO / "cobul"))

pytest.importorskip("z3", reason="needs z3-solver") if not (
    REPO / "_inst" / "python" / "z3").exists() else None

import solve                         # noqa: E402
import terms as T                    # noqa: E402
import witgen                        # noqa: E402
from calc import DISPLAY, NUMBER, calc   # noqa: E402

INPUTS = ["IN-TEXT", "IN-NUM", "IN-SIGNED", "IN-PACK", "IN-BIN", "IN-DATE",
          "IN-AMOUNT", "IN-PICK"]


@pytest.fixture(scope="module")
def prog(tmp_path_factory):
    d = tmp_path_factory.mktemp("solve")
    r = run([FORK_COBC, *BASE_FLAGS, "-std=ibm", "-x", "-fcobul",
             "-fcobul-decisions", "-fcobul-code", "-o", "SOLVE",
             str(own_program("SOLVE"))], cwd=d, env=clean_env())
    assert r.rc == 0, r.err
    g = witgen.Gen([d / "SOLVE"], d, clean_env(), "SOLVE", d / "out",
                   entry_scalars=INPUTS)
    g.open(light=True)
    p = solve.Program(d, "SOLVE")
    c, _ = g.play(witgen.Witness(), until=(witgen.FIRST_BOUNDARY, (0, 0)))
    start = solve.start_of(p, lambda i: bytes.fromhex(
        c.get(f"#{i}", raw=True)[0]["hex"]))
    g.shut(c)
    yield g, p, start
    g.close()


def real(g, entry):
    _, r = g.play(witgen.Witness(entry), closed=())
    assert r.end is not None, r.error
    return [(e["id"], e["outcome"]) for e in r.events if e["ev"] == "decision"]


def some_inputs(n, seed=1):
    """Inputs, usual ones and ones that get far"""
    rnd = random.Random(seed)
    texts = ["SMITH", "smith", "Jones", "", "ABZZ", "A1", "XXXYZ", "ABQQ",
             "AAQQ", "OK", "\0" * 12, "ZZZZZZ", " X", "ab cd", "ABCDEFGHIXYZ",
             "SUS", "ZZZA", "ZZ Z A"]
    for _ in range(n):
        yield {
            "IN-TEXT": rnd.choice(texts),
            "IN-NUM": rnd.choice(["0", "42", "99999", "00100"]),
            "IN-SIGNED": rnd.choice(["123.45", "-123.45", "-1234.5", "0",
                                     "-10", "-10.01", "99999.99"]),
            "IN-PACK": rnd.choice(["4711", "-42", "-42.99", "50.13", "0",
                                   "1004711", "-9999999.99"]),
            "IN-BIN": str(rnd.choice([0, 1234, 234, -1, -234, 9999, 1])),
            "IN-DATE": rnd.choice(["20240229", "20230229", "19991231",
                                   "20001301", "2000010A", "MA", "M", "MZ",
                                   "18000101", "20110912"]),
            "IN-AMOUNT": rnd.choice(["", "501", "$1,234.50", "12.5-", "X",
                                     "499.99", "-1", " 777 "]),
            "IN-PICK": str(rnd.randrange(10))}


def test_known_inputs_make_the_same_decisions_in_the_same_order(prog):
    g, p, start = prog
    ids = {n: p.by_name[n]["id"] for n in INPUTS}
    seen = set()
    for entry in some_inputs(150):
        want = real(g, entry)
        got = solve.retrace(p, start, {ids[n]: v for n, v in entry.items()}, [])
        assert got == want, entry
        seen |= set(want)
    assert len(seen) > 60                   # it was worth comparing


@pytest.fixture(scope="module")
def explored(prog):
    _, p, start = prog
    said = []
    s = solve.Solver(p, start, unknown=[p.by_name[n] for n in INPUTS],
                     log=lambda *a: said.append(" ".join(map(str, a))))
    solve.deep(s.explore)
    # a subscript that the IF before it keeps in its range is all there
    # was to ask about: no input leads outside
    assert set(s.m.unknown) <= {"number out of range"}, said
    assert solve.deep(s.whole) == "all"
    return s


def test_unknown_inputs_give_conditions_that_hold_for_any(prog, explored):
    g, p, _ = prog
    s = explored
    place = {}
    for i, (what, k) in enumerate(s.vars):
        place[(what[1], k)] = i
    roots = [(x, w) for x, ws in s.ways.items() for w in ws]
    for entry in some_inputs(60, seed=2):
        given = {}
        for n, v in entry.items():
            f = p.by_name[n]
            for k, b in enumerate(solve.bytes_of(p, f, v)):
                given[place[(f["id"], k)]] = b
        v = T.value([w for _, w in roots], given)
        got = {x for x, w in roots if (v[w.id] if type(w) is T.N else w)}
        assert got == set(real(g, entry)), entry


def test_every_outcome_is_found_or_impossible(prog, explored):
    """Each answer is run; what is called impossible is what reading the
    program says is."""
    g, p, _ = prog
    s = explored
    never = []
    for d in p.decisions:
        for o in (True, False):
            x = (d["id"], o)
            found, why = solve.deep(s.solve, s.ways.get(x, []), 120)
            if found is None:
                assert why == "impossible", (x, d, why)
                never.append((p.paragraphs[d["para"]]["name"], o))
                continue
            entry = {p.fields[i]["name"]: {"hex": b.hex()}
                     for (_, i), b in found.entry.items()}
            assert x in real(g, entry), (x, d, entry)
    # IF NO-MESSAGE: nothing has put a message there yet; the second
    # IN-PICK = 9 of INNER: the first one left
    assert never == [("CHECK-TEXTS", False), ("INNER", True)]


def test_the_calendar_is_the_runtimes():
    c = calc(1)
    rnd = random.Random(3)
    for _ in range(3000):
        t = "%04d%02d%02d" % (rnd.randint(1595, 2110), rnd.randint(0, 13),
                              rnd.randint(0, 32))
        ok, day = solve.day_number([int(x) for x in t])
        r = c.move(c.function("INTEGER-OF-DATE",
                              [(t.encode(), (DISPLAY, 8, 0, 0))]),
                   b"\0" * 8, NUMBER[0])
        assert (day if ok else 0) == int.from_bytes(r, "big"), t


def test_the_solver_and_python_agree_on_every_operation():
    """terms.py says what an operation does twice, in value() and in
    to Z3: with the inputs given, both have to come to the same."""
    z3 = pytest.importorskip("z3") if "z3" in sys.modules else \
        __import__("z3")
    T.reset()
    v = [T.var(i) for i in range(8)]
    n = T.number(tuple(T.digit(b) for b in v[:4]))
    b = T.binary(True, tuple(v[4:8]))
    m = T.minus(n)
    c = T.lt(v[0], v[1])
    ints = [n, b, m, T.math("+", n, b), T.math("-", b, n), T.math("*", b, n),
            T.math("/", b, 7), T.math("%", b, 100), T.pick_i(c, n, b)]
    roots = [T.eq(T.upper(v[0]), v[1]), T.eq(T.lower(v[0]), v[1]), c,
             T.within(v[2], ((48, 57), (65, 70))), T.is_negative(v[3]),
             T.eq(T.swap(v[0], ((65, 90),), 32), v[1]),
             T.eq(T.pick(c, v[2], v[3]), v[4]),
             T.eq(T.nibbles(T.low(v[0]), T.high(v[1])), v[2]),
             T.eq(T.sign_char(c, T.digit(v[1])), v[3])]
    for x in ints:
        roots += [T.less(x, 12), T.equal(x, n), T.less(b, x),
                  T.eq(T.digit_of(x, 1), T.digit(v[7])),
                  T.eq(T.byte_of(x, 1, 8), v[6])]
    ctx = z3.Context()
    conv = T.ToZ3(z3, ctx)
    zs = conv.add(roots)
    rnd = random.Random(4)
    for _ in range(120):
        given = {i: rnd.choice([0, 1, 48, 50, 57, 65, 97, 122, 127, 128, 255,
                                0x75, rnd.randrange(256)]) for i in range(8)}
        val = T.value(roots, given)
        sub = [(z, z3.BitVecVal(given[i], 8, ctx)) for i, z in conv.vars.items()]
        for r, z in zip(roots, zs):
            if type(r) is T.N:
                assert z3.is_true(z3.simplify(z3.substitute(z, *sub))) \
                    == val[r.id], (r.op, r.a, given)


def test_a_choice_of_bytes_is_not_one_of_numbers():
    T.reset()
    c = T.eq(T.var(0), 65)
    b, n = T.pick(c, 40, 0), T.pick_i(c, 40, 0)
    assert (b.kind, n.kind) == ("b", "i")
    z3 = sys.modules["z3"]
    T.ToZ3(z3, z3.Context()).add([T.less(T.math("-", 40, n), T.math(
        "+", n, T.number((T.digit(T.var(1)),)))), T.lt(b, T.var(2))])


def test_module_names_with_a_dot_in_the_path(tmp_path):
    """cobc gives a module no suffix when there is a dot anywhere in its
    path: the program was then not found, and nothing reached."""
    cmd, name, cics = witgen.build(own_program("WITCOMM"), [],
                                   tmp_path / "run.1" / "build")
    assert cics
    assert [f.suffix for f in (tmp_path / "run.1" / "build").iterdir()
            if f.stem == name and f.suffix not in (".cbl", ".json", ".log")] \
        in ([".dylib"], [".so"], [".dll"])


def test_the_functions_given_a_count_are_those_of_the_runtime():
    """calc.py calls the runtime's intrinsic functions; which of them
    are given a count of arguments, or a reference modification, is read
    off libcob/intrinsic.c: a call without what the function expects
    reads what is not there and ends the process."""
    import re
    from calc import Calc
    text = (REPO / "libcob" / "intrinsic.c").read_text(errors="replace")
    sigs = re.findall(r"\ncob_intr_(\w+) \(([^)]*)\)\n\{", text)
    assert len(sigs) > 100

    def named(word):
        return {n.upper().replace("_", "-") for n, a in sigs if word in a}
    assert Calc.VARIADIC == named("params")
    assert Calc.REFMOD == named("offset")
