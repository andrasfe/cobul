"""Values that are not known yet.

solve.py runs a program on bytes some of which are unknown.  A byte, a
truth value or a whole number is then either a plain Python int / bool,
or a node N made here: an input byte, a choice between two values, a
comparison, a digit of a number...  Nodes are made once (the same
operation on the same arguments is the same object) and are simplified
as they are made, so that what does not depend on an input stays plain,
and a condition on a flag becomes the condition it was set under.

value() computes a node for given inputs; to_z3() turns nodes into an
expression of the Z3 solver.
"""
from __future__ import annotations

import ctypes
import gc
import time
import types
import weakref


class N:
    """kind: "b" a byte (0-255), "t" a truth value, "i" a whole number"""
    __slots__ = ("op", "a", "id", "kind", "many")

    def __repr__(self):
        return f"{self.op}#{self.id}"


_made: dict = {}
_memo: dict = {}

# Terms are made no longer than until then (solve.deep()), and no more than
# so many: one statement may ask for more of them than there is time and
# memory for, and nobody else looks at the clock meanwhile.
UNTIL = [None]
TERMS = 5_000_000
# A number that is one of several is worked with one by one (_through()),
# but not where there are more choices in it than that: a count that a loop
# raises by this or by that may have twice as many with every round, and
# each round makes all of them anew.  (How deep they are nested says
# nothing: a count of 30 rounds is 30 deep and has 30 of them.)
CHOICES = 1000


def mk(kind, op, *a) -> N:
    # the kind too: a choice of 40 or 0 is one thing as a byte and another
    # as a number
    key = (kind, op, *a)
    n = _made.get(key)
    if n is None:
        n = N()
        n.op, n.a, n.id, n.kind, n.many = op, a, len(_made), kind, None
        _made[key] = n
        if not n.id & 4095 and UNTIL[0] is not None and (
                n.id >= TERMS or time.time() > UNTIL[0]):
            raise TimeoutError
    return n


def reset():
    _made.clear()
    _memo.clear()
    Opaque.made.clear()
    Opaque.by_key.clear()
    Opaque.split.clear()


def memo(fn):
    name = fn.__name__

    def wrapped(*a):
        key = (name, *a)
        r = _memo.get(key)
        if r is None:
            r = _memo[key] = fn(*a)
        return r
    return wrapped


def known(x) -> bool:
    return type(x) is not N


# --------------------------------------------------------------- truth

def inv(a):
    if known(a):
        return not a
    if a.op == "not":
        return a.a[0]
    return mk("t", "not", a)


def both(a, b):
    if known(a):
        return b if a else False
    if known(b):
        return a if b else False
    if a is b:
        return a
    # is b, or its opposite, already among what a requires?
    no, x, n = inv(b), a, 0
    while type(x) is N and x.op == "and" and n < 60:
        r = x.a[1]
        if r is b:
            return a
        if r is no:
            return False
        x, n = x.a[0], n + 1
    if x is b:
        return a
    if x is no:
        return False
    return mk("t", "and", a, b)


def either(a, b):
    if known(a):
        return True if a else b
    if known(b):
        return True if b else a
    if a is b:
        return a
    if a is inv(b):
        return True
    # (x and y) or (x and not y)
    if a.op == "and" and b.op == "and":
        if a.a[0] is b.a[0]:
            return both(a.a[0], either(a.a[1], b.a[1]))
    if a.op == "and" and a.a[0] is b or b.op == "or" and a in b.a:
        return b
    if b.op == "and" and b.a[0] is a or a.op == "or" and b in a.a:
        return a
    return mk("t", "or", a, b)


def every(xs):
    r = True
    for x in xs:
        r = both(r, x)
        if r is False:
            return r
    return r


def some(xs):
    r = False
    for x in xs:
        r = either(r, x)
        if r is True:
            return r
    return r


def pick_t(c, x, y):
    """c ? x : y, of truth values"""
    if known(c):
        return x if c else y
    if known(x) and known(y):
        return (c if x else inv(c)) if x != y else x
    if x is y:
        return x
    if known(x):
        return either(c, y) if x else both(inv(c), y)
    if known(y):
        return either(inv(c), x) if y else both(c, x)
    return either(both(c, x), both(inv(c), y))


# --------------------------------------------------------------- bytes

def var(i) -> N:
    return mk("b", "var", i)


def pick(c, x, y):
    """c ? x : y, of bytes"""
    if known(c):
        return x if c else y
    if x is y or (known(x) and known(y) and x == y):
        return x
    if c.op == "not":
        c, x, y = c.a[0], y, x
    if type(x) is N and x.op == "pick" and x.a[0] is c:
        x = x.a[1]
    if type(y) is N and y.op == "pick" and y.a[0] is c:
        y = y.a[2]
    if x is y or (known(x) and known(y) and x == y):
        return x
    return mk("b", "pick", c, x, y)


def _spread(fn, x, *rest):
    """fn of a choice as a choice of fn's, when that decides a side"""
    c, p, q = x.a
    return c, fn(p, *rest), fn(q, *rest)


@memo
def eq(a, b):
    if known(a) and known(b):
        return a == b
    if a is b:
        return True
    if known(a):
        a, b = b, a
    if a.op == "pick":
        if known(b):
            if known(a.a[1]) or known(a.a[2]) or a.a[1].op == "pick" \
                    or a.a[2].op == "pick":
                return pick_t(*_spread(eq, a, b))
        elif b.op == "pick" and b.a[0] is a.a[0]:
            return pick_t(a.a[0], eq(a.a[1], b.a[1]), eq(a.a[2], b.a[2]))
    if known(b):
        if a.op == "digit_char":
            return eq(a.a[0], b - 48) if 48 <= b <= 57 else False
        if a.op in ("upper", "lower"):
            x = a.a[0]
            lo, hi, d = (97, 122, -32) if a.op == "upper" else (65, 90, 32)
            if lo <= b <= hi:
                return False
            return either(eq(x, b), eq(x, b - d)) \
                if lo <= b - d <= hi else eq(x, b)
        if a.op == "swap":
            x, ranges, to = a.a
            inside = within(x, ranges)
            return either(inside, eq(x, b)) if b == to \
                else both(inv(inside), eq(x, b))
    elif a.id > b.id:
        a, b = b, a
    return mk("t", "eq", a, b)


@memo
def lt(a, b):
    """a < b, of bytes"""
    if known(a) and known(b):
        return a < b
    if a is b or (known(b) and b == 0) or (known(a) and a == 255):
        return False
    if type(a) is N and a.op == "pick" and known(b) \
            and (known(a.a[1]) or known(a.a[2])):
        return pick_t(*_spread(lt, a, b))
    if type(b) is N and b.op == "pick" and known(a) \
            and (known(b.a[1]) or known(b.a[2])):
        c, p, q = b.a
        return pick_t(c, lt(a, p), lt(a, q))
    return mk("t", "lt", a, b)


@memo
def within(x, ranges):
    """Is the byte in one of the ranges ((from, to), ...)?"""
    if known(x):
        return any(p <= x <= q for p, q in ranges)
    if x.op == "pick":
        return pick_t(*_spread(within, x, ranges))
    if x.op == "digit_char" and any(p <= 48 and q >= 57 for p, q in ranges):
        return True
    if len(ranges) == 1 and ranges[0][0] == ranges[0][1]:
        return eq(x, ranges[0][0])
    return mk("t", "within", x, ranges)


def ranges_of(chars) -> tuple:
    out = []
    for c in sorted(set(chars)):
        if out and out[-1][1] == c - 1:
            out[-1][1] = c
        else:
            out.append([c, c])
    return tuple(tuple(r) for r in out)


@memo
def upper(x):
    if known(x):
        return x - 32 if 97 <= x <= 122 else x
    if x.op == "pick":
        return pick(*_spread(upper, x))
    return mk("b", "upper", x)


@memo
def lower(x):
    if known(x):
        return x + 32 if 65 <= x <= 90 else x
    if x.op == "pick":
        return pick(*_spread(lower, x))
    return mk("b", "lower", x)


@memo
def swap(x, ranges, to):
    """x, but `to` when it is in the ranges"""
    if known(x):
        return to if within(x, ranges) else x
    if x.op == "pick":
        return pick(*_spread(swap, x, ranges, to))
    return mk("b", "swap", x, ranges, to)


# -------------------------------------------------------------- digits

@memo
def digit(x):
    """What the runtime takes as the digit of a byte: its low half"""
    if known(x):
        return x & 15
    if x.op == "pick":
        return pick(*_spread(digit, x))
    if x.op == "digit_char":
        return x.a[0]
    if x.op == "sign_char":
        return x.a[1]
    return mk("b", "digit", x)


@memo
def digit_char(d):
    if known(d):
        return 48 + (d & 15)
    if d.op == "pick":
        return pick(*_spread(digit_char, d))
    return mk("b", "digit_char", d)


def sign_char(negative, d):
    """The last digit of a signed DISPLAY number"""
    if known(negative) and not negative:
        return digit_char(d)
    if known(negative) and known(d):
        return 0x70 + d
    return mk("b", "sign_char", negative, d)


@memo
def is_negative(x):
    """Does the last byte of a signed DISPLAY number say minus?"""
    if known(x):
        return 0x70 <= x <= 0x79
    if x.op == "pick":
        return pick_t(*_spread(is_negative, x))
    if x.op == "digit_char":
        return False
    if x.op == "sign_char":
        return x.a[0]
    return mk("t", "within", x, ((0x70, 0x79),))


@memo
def high(x):
    if known(x):
        return x >> 4
    if x.op == "pick":
        return pick(*_spread(high, x))
    if x.op == "nibbles":
        return x.a[0]
    return mk("b", "high", x)


@memo
def low(x):
    if known(x):
        return x & 15
    if x.op == "pick":
        return pick(*_spread(low, x))
    if x.op == "nibbles":
        return x.a[1]
    return mk("b", "digit", x)


def nibbles(h, l):
    if known(h) and known(l):
        return h << 4 | l
    return mk("b", "nibbles", h, l)


# ------------------------------------------------------- whole numbers

def pick_i(c, x, y):
    if known(c):
        return x if c else y
    if x is y or (known(x) and known(y) and x == y):
        return x
    return mk("i", "pick", c, x, y)


def _same_choice(xs):
    """The condition all the unknown ones are a choice of, or None"""
    c = None
    for x in xs:
        if known(x):
            continue
        if x.op != "pick" or (c is not None and x.a[0] is not c):
            return None
        c = x.a[0]
    return c


def _side(x, i):
    return x if known(x) else x.a[i]


@memo
def number(digits):
    """The number with these digits"""
    i = 0
    while i < len(digits) - 1 and known(digits[i]) and digits[i] == 0:
        i += 1
    digits = digits[i:]
    if all(map(known, digits)):
        v = 0
        for d in digits:
            v = v * 10 + d
        return v
    c = _same_choice(digits)
    if c is not None:
        return pick_i(c, number(tuple(_side(d, 1) for d in digits)),
                      number(tuple(_side(d, 2) for d in digits)))
    return mk("i", "number", digits)


@memo
def binary(signed, bs):
    """The number with these bytes, the highest first"""
    if all(map(known, bs)):
        return int.from_bytes(bytes(bs), "big", signed=signed)
    c = _same_choice(bs)
    if c is not None:
        return pick_i(c, binary(signed, tuple(_side(b, 1) for b in bs)),
                      binary(signed, tuple(_side(b, 2) for b in bs)))
    x = bs[0]
    if type(x) is N and x.op == "byte_of":
        src, k, n = x.a
        if n == len(bs) and all(type(b) is N and b.op == "byte_of"
                                and b.a == (src, n - 1 - i, n)
                                for i, b in enumerate(bs)):
            return src
    return mk("i", "binary", signed, bs)


def _through(x):
    if type(x) is not N or x.op != "pick":
        return False
    if x.many is None:
        x.many = _more_than(CHOICES, x)
    return not x.many


def _more_than(most, x):
    """Has a number that is one of several more choices in it?"""
    seen, todo = {x.id}, [x]
    while todo:
        for y in todo.pop().a[1:]:
            if type(y) is N and y.op == "pick" and y.id not in seen:
                if y.many or len(seen) >= most:
                    return True
                seen.add(y.id)
                todo.append(y)
    return False


@memo
def minus(x):
    if known(x):
        return -x
    if _through(x):
        c, p, q = x.a
        return pick_i(c, minus(p), minus(q))
    return x.a[0] if x.op == "minus" else mk("i", "minus", x)


@memo
def math(op, x, y):
    """op: + - * / %, the division rounding towards zero"""
    if known(x) and known(y):
        if op == "+":
            return x + y
        if op == "-":
            return x - y
        if op == "*":
            return x * y
        if y == 0:
            return 0
        q = abs(x) // abs(y) * (1 if (x < 0) == (y < 0) else -1)
        return q if op == "/" else x - q * y
    if known(y) and ((y == 0 and op in "+-") or (y == 1 and op in "*/")):
        return x
    if op == "*" and known(x) and not known(y):
        return math("*", y, x)
    if op == "*" and known(y):
        if y == 0:
            return 0
        if x.op == "number" and y > 0 and str(y).strip("0") == "1":
            return number(x.a[0] + (0,) * (len(str(y)) - 1))
        if x.op == "minus":
            return minus(math(op, x.a[0], y))
    if _through(x) and known(y):
        c, p, q = x.a
        return pick_i(c, math(op, p, y), math(op, q, y))
    if _through(y) and op in "*/%":
        # by one of a few known numbers
        c, p, q = y.a
        return pick_i(c, math(op, x, p), math(op, x, q))
    return mk("i", op, x, y)


FLIP = {"=": "=", "<>": "<>", "<": ">", ">": "<", "<=": ">=", ">=": "<="}


def compare_i(op, x, y):
    """A comparison of two numbers"""
    if op == "<>":
        return inv(compare_i("=", x, y))
    if op == ">":
        return less(y, x)
    if op == "<=":
        return inv(less(y, x))
    if op == ">=":
        return inv(less(x, y))
    return less(x, y) if op == "<" else equal(x, y)


def _pad(a, b):
    n = max(len(a), len(b))
    return (0,) * (n - len(a)) + a, (0,) * (n - len(b)) + b


def _digits(x):
    if known(x):
        return tuple(map(int, str(x))) if x >= 0 else None
    return x.a[0] if x.op == "number" else None


@memo
def equal(x, y):
    if known(x) and known(y):
        return x == y
    if x is y:
        return True
    if known(x):
        x, y = y, x
    if _through(x) and (known(y) or not _through(y)):
        c, p, q = x.a
        return pick_t(c, equal(p, y), equal(q, y))
    if _through(y):
        c, p, q = y.a
        return pick_t(c, equal(x, p), equal(x, q))
    if known(y):
        if x.op == "minus":
            return equal(x.a[0], -y)
        if x.op == "number" and y < 0:
            return False
        if x.op == "binary":
            signed, bs = x.a
            try:
                return every(eq(b, c) for b, c in zip(
                    bs, y.to_bytes(len(bs), "big", signed=signed)))
            except OverflowError:
                return False
    a, b = _digits(x), _digits(y)
    if a is not None and b is not None:
        return every(eq(p, q) for p, q in zip(*_pad(a, b)))
    return mk("t", "=", x, y)


@memo
def less(x, y):
    if known(x) and known(y):
        return x < y
    if x is y:
        return False
    if _through(x):
        c, p, q = x.a
        return pick_t(c, less(p, y), less(q, y))
    if _through(y):
        c, p, q = y.a
        return pick_t(c, less(x, p), less(x, q))
    if known(y) and type(x) is N and x.op == "minus":
        return less(-y, x.a[0])
    if known(x) and type(y) is N and y.op == "minus":
        return less(y.a[0], -x)
    if known(y) and x.op == "number" and y <= 0:
        return False
    if known(x) and type(y) is N and y.op == "number" and x < 0:
        return True
    a, b = _digits(x), _digits(y)
    if a is not None and b is not None:
        return text_less(*_pad(a, b))
    return mk("t", "<", x, y)


def text_equal(a, b):
    """Two sequences of bytes of one length"""
    return _text_equal(tuple(a), tuple(b))


@memo
def _text_equal(a, b):
    unknown = False
    for p, q in zip(a, b):
        if known(p) and known(q):
            if p != q:
                return False
        else:
            unknown = True
    if not unknown:
        return True
    # a text that is this one or that one is compared as a whole
    if all(map(known, b)):
        return _is_text(a, b)
    if all(map(known, a)):
        return _is_text(b, a)
    c = _same_choice(a + b)
    if c is not None:
        return pick_t(c, _text_equal(tuple(_side(x, 1) for x in a),
                                     tuple(_side(x, 1) for x in b)),
                      _text_equal(tuple(_side(x, 2) for x in a),
                                  tuple(_side(x, 2) for x in b)))
    return every(eq(p, q) for p, q in zip(a, b))


# An EVALUATE compares one text with hundreds of constants.  What there is
# to know about the text is found out once: is it one of two, and which.

@memo
def _sides(a):
    """(condition, the text where it is true, where not) of a text all of
    whose unknown bytes are a choice by one condition; else False"""
    c = _same_choice(a)
    return c is not None and (c, tuple(_side(x, 1) for x in a),
                              tuple(_side(x, 2) for x in a))


@memo
def _inputs(a):
    """Are the unknown bytes of a text inputs, each another one?  (Then no
    byte's condition says anything about another's.)"""
    xs = [x for x in a if type(x) is N]
    return all(x.op == "var" for x in xs) and len(set(xs)) == len(xs)


SOME = 100


@memo
def _texts(a):
    """The texts that a text can be, where it is one of some constants, no
    more than SOME; else False"""
    if all(map(known, a)):
        return frozenset([a])
    sides = _sides(a)
    x = sides and _texts(sides[1])
    y = x and _texts(sides[2])
    return y and len(x) + len(y) <= SOME and x | y


@memo
def _is_text(a, b):
    """Is a text the constant b?"""
    some = _texts(a)
    if some and b not in some:
        return False
    for p, q in zip(a, b):
        if type(p) is not N and p != q:
            return False
    sides = _sides(a)
    if sides:
        c, x, y = sides
        return pick_t(c, _is_text(x, b), _is_text(y, b))
    if not _inputs(a):
        return every(eq(p, q) for p, q in zip(a, b))
    r = True
    for p, q in zip(a, b):
        if type(p) is N:
            e = mk("t", "eq", p, q)
            r = e if r is True else mk("t", "and", r, e)
    return r


def text_less(a, b):
    """a before b, of two sequences of bytes of one length"""
    r = False
    for p, q in zip(reversed(a), reversed(b)):
        r = either(lt(p, q), both(eq(p, q), r))
    return r


@memo
def digit_of(x, k):
    """Digit k of a number, the last one being 0 (its sign left out)"""
    if known(x):
        return abs(x) // 10 ** k % 10
    if _through(x):
        c, p, q = x.a
        return pick(c, digit_of(p, k), digit_of(q, k))
    if x.op == "number":
        ds = x.a[0]
        return ds[-1 - k] if k < len(ds) else 0
    if x.op == "minus":
        return digit_of(x.a[0], k)
    return mk("b", "digit_of", x, k)


@memo
def byte_of(x, k, n):
    """Byte k of a number kept in n bytes, the last one being 0"""
    if known(x):
        return x >> (8 * k) & 255
    if _through(x):
        c, p, q = x.a
        return pick(c, byte_of(p, k, n), byte_of(q, k, n))
    if x.op == "binary" and len(x.a[1]) == n:
        return x.a[1][n - 1 - k]
    return mk("b", "byte_of", x, k, n)


# ---------------------------------------------- what is only computed

class Opaque:
    """A computation there is no formula for: fn(bytes of the inputs)
    gives n bytes.  The solver is told results that were worked out, and
    asks for more."""
    made: list = []
    by_key: dict = {}
    split: dict = {}

    def __init__(self, key, inputs, n, fn):
        self.inputs, self.n, self.fn, self.what = inputs, n, fn, key
        self.results = {}
        self.unused = False     # when it is, see opaque()
        self.back = None

    def __call__(self, data: bytes) -> bytes:
        r = self.results.get(data)
        if r is None:
            r = self.results[data] = self.fn(data)
            assert len(r) == self.n, (self.what, len(r), self.n)
        return r


def opaque(key, inputs, n, fn, easy=None, depth=12,
           back=None) -> list:
    """The n bytes fn gives for the inputs.  easy(inputs): a condition
    under which no one looks at them, as there is a formula then.
    back(result): inputs that may give it, or None."""
    inputs = tuple(inputs)
    if all(map(known, inputs)):
        return list(fn(bytes(inputs)))
    k = (key, inputs)
    c = _same_choice(inputs) if depth else None
    if c is not None:
        # a choice between two sets of inputs: a choice of two results
        r = Opaque.split.get(k)
        if r is None:
            a = opaque(key, (_side(x, 1) for x in inputs), n, fn, easy,
                       depth - 1, back)
            b = opaque(key, (_side(x, 2) for x in inputs), n, fn, easy,
                       depth - 1, back)
            r = Opaque.split[k] = [pick(c, p, q) for p, q in zip(a, b)]
        return r
    i = Opaque.by_key.get(k)
    if i is None:
        i = Opaque.by_key[k] = len(Opaque.made)
        Opaque.made.append(Opaque(key, inputs, n, fn))
        Opaque.made[i].back = back
        if easy:
            Opaque.made[i].unused = easy(inputs)
    deps = tuple(x for x in inputs if type(x) is N)
    return [mk("b", "opaque", i, j, deps) for j in range(n)]


# ---------------------------------------------------- walking the nodes

def _args(n):
    for x in n.a:
        if type(x) is N:
            yield x
        elif type(x) is tuple:
            for y in x:
                if type(y) is N:
                    yield y


def cone(roots, done=()) -> list:
    """Every node the roots are made of, each after its own arguments.
    done: ids of nodes that are not gone into (theirs are known)"""
    seen, stack = {}, [r for r in roots if type(r) is N]
    while stack:
        n = stack.pop()
        if n.id in seen or n.id in done:
            continue
        seen[n.id] = n
        stack.extend(x for x in _args(n) if x.id not in seen)
    return [seen[i] for i in sorted(seen)]


def value(roots, inputs) -> dict:
    """The nodes' values, by id, when input byte i is inputs.get(i, 0)"""
    v, done = {}, {}

    def g(x):
        return v[x.id] if type(x) is N else x

    for n in cone(roots):
        op, a = n.op, n.a
        if op == "var":
            r = inputs.get(a[0], 0)
        elif op == "pick":
            r = g(a[1]) if g(a[0]) else g(a[2])
        elif op == "and":
            r = g(a[0]) and g(a[1])
        elif op == "or":
            r = g(a[0]) or g(a[1])
        elif op == "not":
            r = not g(a[0])
        elif op in ("eq", "="):
            r = g(a[0]) == g(a[1])
        elif op in ("lt", "<"):
            r = g(a[0]) < g(a[1])
        elif op == "within":
            r = any(p <= g(a[0]) <= q for p, q in a[1])
        elif op == "upper":
            r = upper(g(a[0]))
        elif op == "lower":
            r = lower(g(a[0]))
        elif op == "swap":
            r = swap(g(a[0]), a[1], a[2])
        elif op == "digit":
            r = g(a[0]) & 15
        elif op == "digit_char":
            r = 48 + (g(a[0]) & 15)
        elif op == "sign_char":
            r = (0x70 if g(a[0]) else 0x30) + g(a[1])
        elif op == "high":
            r = g(a[0]) >> 4
        elif op == "nibbles":
            r = g(a[0]) << 4 | g(a[1])
        elif op == "number":
            r = 0
            for d in a[0]:
                r = r * 10 + g(d)
        elif op == "binary":
            r = int.from_bytes(bytes(g(b) for b in a[1]), "big", signed=a[0])
        elif op == "minus":
            r = -g(a[0])
        elif op in ("+", "-", "*", "/", "%"):
            r = math(op, g(a[0]), g(a[1]))
        elif op == "digit_of":
            r = digit_of(g(a[0]), a[1])
        elif op == "byte_of":
            r = byte_of(g(a[0]), a[1], a[2])
        elif op == "opaque":
            if a[0] not in done:
                o = Opaque.made[a[0]]
                done[a[0]] = o(bytes(g(x) & 255 for x in o.inputs))
            r = done[a[0]][a[1]]
        else:
            raise ValueError(op)
        v[n.id] = r
    return v


WIDTH = 72          # bits of a whole number in the solver: 18 digits, signed


FLAT = 64           # parts of one conjunction that are said in one


_gone = []              # workspaces that nothing uses any more
_kind = {}


def workspace(z3):
    """A Z3 context of its own, for the conditions of one run.

    It is freed when a collection of garbage is over, not while it goes
    on.  A run, its conditions and their context refer to each other, so
    they are garbage together, and Python may take the context first.
    What Z3 then still finds in it, it takes apart in a time that grows
    with the square of its size: more than a minute for a run of some
    hundred decisions."""
    kind = _kind.get(z3)
    if kind is None:
        class kind(z3.Context):
            def __del__(self):
                pass            # (its conditions may still need it)

        def swept(phase, info, free=z3.z3core.Z3_del_context):
            while phase == "stop" and _gone:
                try:
                    free(_gone.pop()[0])
                except IndexError:
                    return      # (another thread had it)
        gc.callbacks.append(swept)
        _kind[z3] = kind
    ctx = kind()
    # (the handler of its errors has to live as long as it does)
    weakref.finalize(ctx, _gone.append, (ctx.ctx, ctx.eh)).atexit = False
    return ctx


class _Direct:
    """The makers of Z3 expressions, called in the library itself.

    What z3.py puts around each of them (are the operands of one sort, is
    one of them a number, was there an error) takes twenty times as long
    as making the expression, and the terms are of the right kinds
    already.  Each gives the same expression as the operator of z3.py
    does; a constant is made once.  The calls are so short that the
    interpreter is not given away for them (PYFUNCTYPE): another thread would
    have it for some milliseconds, each time."""

    lib = None

    def __init__(self, z3, ctx):
        core = z3.z3core
        if _Direct.lib is None:
            lib = types.SimpleNamespace()
            for name in ("mk_and mk_or mk_not mk_eq mk_ite mk_true mk_false "
                         "mk_bvult mk_bvuge mk_bvule mk_bvslt mk_bvsgt "
                         "mk_bvadd mk_bvsub mk_bvmul mk_bvsdiv mk_bvsrem mk_bvudiv "
                         "mk_bvurem mk_bvneg mk_bvand mk_bvor mk_bvshl "
                         "mk_bvlshr mk_concat mk_extract mk_zero_ext "
                         "mk_sign_ext inc_ref").split():
                # (z3core.py keeps the library's function with its own)
                f = getattr(core, "Z3_" + name).__defaults__[-1].f
                setattr(lib, "Z3_" + name, ctypes.PYFUNCTYPE(
                    f.restype, *f.argtypes)(
                        ctypes.cast(f, ctypes.c_void_p).value))
            _Direct.lib = lib
        self.z3, self.ctx, self.c = z3, ctx, ctx.ref()
        self.Ast, self.sorts, self.nums, self.bools = core.Ast, {}, {}, {}
        self.B, self.V, self.K = z3.BoolRef, z3.BitVecRef, z3.BitVecNumRef

    def _own(self, kind, r):
        """The library's expression r as one of z3.py's.  (At once: what
        nothing holds is gone with the next call.)"""
        if not r:
            raise self.z3.Z3Exception("an expression could not be made")
        o = kind.__new__(kind)
        o.ast, o.ctx = r, self.ctx
        self.lib.Z3_inc_ref(self.c, r)
        return o

    def truth(self, v):
        r = self.bools.get(v)
        if r is None:
            r = self.bools[v] = self._own(self.B, (
                self.lib.Z3_mk_true if v else self.lib.Z3_mk_false)(self.c))
        return r

    def num(self, v, width):
        r = self.nums.get((v, width))
        if r is None:
            r = self.nums[v, width] = self.z3.BitVecVal(v, width, self.ctx)
        return r

    def all_(self, xs):
        return self._own(self.B, self.lib.Z3_mk_and(
            self.c, len(xs), (self.Ast * len(xs))(*[x.ast for x in xs])))

    def any_(self, xs):
        return self._own(self.B, self.lib.Z3_mk_or(
            self.c, len(xs), (self.Ast * len(xs))(*[x.ast for x in xs])))

    def not_(self, x):
        return self._own(self.B, self.lib.Z3_mk_not(self.c, x.ast))

    def test(self, f, x, y):
        """a comparison"""
        return self._own(self.B, f(self.c, x.ast, y.ast))

    def same(self, x, y):
        """x = y, a constant first (as z3.py has it: how fast the solver
        is may depend on it)"""
        if type(y) is self.K and type(x) is not self.K:
            x, y = y, x
        return self._own(self.B, self.lib.Z3_mk_eq(self.c, x.ast, y.ast))

    def less(self, x, y):
        """x < y, of signed numbers"""
        if type(y) is self.K and type(x) is not self.K:
            return self._own(self.B, self.lib.Z3_mk_bvsgt(
                self.c, y.ast, x.ast))
        return self._own(self.B, self.lib.Z3_mk_bvslt(self.c, x.ast, y.ast))

    def calc(self, f, x, y):
        """a bit vector of two"""
        return self._own(self.V, f(self.c, x.ast, y.ast))

    def pick(self, t, x, y):
        return self._own(self.V, self.lib.Z3_mk_ite(
            self.c, t.ast, x.ast, y.ast))

    def neg(self, x):
        return self._own(self.V, self.lib.Z3_mk_bvneg(self.c, x.ast))

    def cut(self, high, low, x):
        return self._own(self.V, self.lib.Z3_mk_extract(
            self.c, high, low, x.ast))

    def longer(self, k, x, signed=False):
        """x with k bits more"""
        return self._own(self.V, (
            self.lib.Z3_mk_sign_ext if signed else self.lib.Z3_mk_zero_ext)(
                self.c, k, x.ast))


class ToZ3:
    def __init__(self, z3, ctx):
        self.z3, self.ctx = z3, ctx
        self.mk = _Direct(z3, ctx)
        self.z = {}
        # (a condition is often "this and this and this ...", a chain a
        # field's bytes long: its parts are kept, and one And is made
        # of them where the chain is used, not one for every link)
        self.chain = {}             # "and" node not made yet -> its parts
        self.vars = {}              # input number -> its Z3 constant
        self.opaque = {}            # Opaque number -> its output constants
        self.by = None              # no longer than until then (add())

    def one(self, x, kind):
        if type(x) is N:
            r = self.z.get(x.id)
            if r is None:
                r = self.z[x.id] = self.mk.all_(self.chain.pop(x.id))
            return r
        if kind == "t":
            return self.mk.truth(bool(x))
        return self.mk.num(x, 8 if kind == "b" else WIDTH)

    def add(self, roots, nodes=None):
        """Makes what the roots are made of.  nodes: those of them that
        are not made yet, each after its own arguments, if the caller
        has them (else cone())"""
        z3, z, mk, one = self.z3, self.z, self.mk, self.one
        L, chain = mk.lib, self.chain
        test, calc, num, pick = mk.test, mk.calc, mk.num, mk.pick
        EQ, UGE, ULE, ADD = (L.Z3_mk_eq, L.Z3_mk_bvuge, L.Z3_mk_bvule,
                             L.Z3_mk_bvadd)

        def b(x):
            return one(x, "b")

        def t(x):
            return one(x, "t")

        def i(x):
            return one(x, "i")

        def between(x, p, q):
            return mk.all_((test(UGE, x, num(p, 8)), test(ULE, x, num(q, 8))))

        for k, n in enumerate(cone(roots, z) if nodes is None else nodes):
            if n.id in z or n.id in chain:
                continue
            if self.by is not None and not k & 1023 \
                    and time.time() > self.by:
                # (what is made so far is kept: the next that asks goes
                # on from there)
                raise TimeoutError
            op, a = n.op, n.a
            if op == "and":
                parts = []
                for x in a:
                    if type(x) is N and len(parts) + len(
                            chain.get(x.id, FLAT * (None,))) < FLAT:
                        # (a long one is one part of this: two that share
                        # a chain would each hold all of it, and what is
                        # made of the two hold it twice)
                        parts += chain[x.id]
                    else:
                        parts.append(t(x))
                chain[n.id] = parts
                continue
            if op == "var":
                r = self.vars[a[0]] = z3.BitVec(f"v{a[0]}", 8, self.ctx)
            elif op == "pick":
                f = b if n.kind == "b" else i
                r = pick(t(a[0]), f(a[1]), f(a[2]))
            elif op == "or":
                r = mk.any_((t(a[0]), t(a[1])))
            elif op == "not":
                r = mk.not_(t(a[0]))
            elif op == "eq":
                r = mk.same(b(a[0]), b(a[1]))
            elif op == "lt":
                r = test(L.Z3_mk_bvult, b(a[0]), b(a[1]))
            elif op == "within":
                x = b(a[0])
                r = mk.any_([test(EQ, x, num(p, 8)) if p == q
                             else between(x, p, q) for p, q in a[1]]
                            + [mk.truth(False)])
            elif op in ("upper", "lower"):
                x = b(a[0])
                lo, hi, d = (97, 122, 224) if op == "upper" else (65, 90, 32)
                r = pick(between(x, lo, hi), calc(ADD, x, num(d, 8)), x)
            elif op == "swap":
                x = b(a[0])
                r = pick(mk.any_([between(x, p, q) for p, q in a[1]]),
                         b(a[2]), x)
            elif op == "digit":
                r = calc(L.Z3_mk_bvand, b(a[0]), num(15, 8))
            elif op == "digit_char":
                r = calc(L.Z3_mk_bvor, calc(
                    L.Z3_mk_bvand, b(a[0]), num(15, 8)), num(48, 8))
            elif op == "sign_char":
                x = b(a[1])
                r = pick(t(a[0]), calc(ADD, x, num(0x70, 8)),
                         calc(ADD, x, num(0x30, 8)))
            elif op == "high":
                r = calc(L.Z3_mk_bvlshr, b(a[0]), num(4, 8))
            elif op == "nibbles":
                r = calc(L.Z3_mk_bvor,
                         calc(L.Z3_mk_bvshl, b(a[0]), num(4, 8)),
                         calc(L.Z3_mk_bvand, b(a[1]), num(15, 8)))
            elif op == "number":
                r, p = None, 1
                for d in reversed(a[0]):
                    if not (known(d) and d == 0):
                        x = mk.longer(WIDTH - 8, b(d))
                        if p > 1:
                            x = calc(L.Z3_mk_bvmul, x, num(p, WIDTH))
                        r = x if r is None else calc(ADD, r, x)
                    p *= 10
            elif op == "binary":
                bs = [b(x) for x in a[1]]
                r = bs[0]
                for x in bs[1:]:
                    r = calc(L.Z3_mk_concat, r, x)
                r = mk.longer(WIDTH - 8 * len(bs), r, a[0])
            elif op == "minus":
                r = mk.neg(i(a[0]))
            elif op == "+":
                r = calc(ADD, i(a[0]), i(a[1]))
            elif op == "-":
                r = calc(L.Z3_mk_bvsub, i(a[0]), i(a[1]))
            elif op == "*":
                r = calc(L.Z3_mk_bvmul, i(a[0]), i(a[1]))
            elif op == "/":
                r = calc(L.Z3_mk_bvsdiv, i(a[0]), i(a[1]))
            elif op == "%":
                r = calc(L.Z3_mk_bvsrem, i(a[0]), i(a[1]))
            elif op == "=":
                r = mk.same(i(a[0]), i(a[1]))
            elif op == "<":
                r = mk.less(i(a[0]), i(a[1]))
            elif op == "digit_of":
                x = i(a[0])
                x = pick(test(L.Z3_mk_bvslt, x, i(0)), mk.neg(x), x)
                r = mk.cut(7, 0, calc(L.Z3_mk_bvurem, calc(
                    L.Z3_mk_bvudiv, x, i(10 ** a[1])), i(10)))
            elif op == "byte_of":
                r = mk.cut(8 * a[1] + 7, 8 * a[1], i(a[0]))
            elif op == "opaque":
                outs = self.opaque.setdefault(a[0], {})
                r = outs[a[1]] = z3.BitVec(f"o{a[0]}_{a[1]}", 8, self.ctx)
            else:
                raise ValueError(op)
            z[n.id] = r
        return [one(r, "t") for r in roots]
