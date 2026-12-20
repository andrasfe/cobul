"""The COBOL runtime used as a calculator, from Python.

A value worked out here is the one a compiled program would have: the
MOVEs, comparisons, intrinsic functions and arithmetic are the functions
of libcob itself, called through ctypes on copies of the bytes.  Used by
solve.py, which computes what it knows and reasons about what it does
not.

An operand is (bytes, attr), attr = (type, digits, scale, flags[,
picture]) as in <program>.cobul.code.json, "attrs".
"""
from __future__ import annotations

import ctypes
import os
import signal
import sys
from functools import lru_cache
from pathlib import Path

GROUP, DISPLAY, BINARY, PACKED = 0x01, 0x10, 0x11, 0x12
COMP5, ALNUM, ALL, ALNUM_EDITED, NUM_EDITED = 0x1B, 0x21, 0x22, 0x23, 0x24
SIGNED, SEPARATE, LEADING, SWAP, CONSTANT = 0x01, 0x02, 0x04, 0x20, 0x1000
JUSTIFIED = 0x10

TEXT = (ALNUM, 0, 0, 0)
NUMBER = {s: (BINARY, 18, s, SIGNED | SWAP) for s in range(10)}
FIGURATIVE = {"space": b" ", "zero": b"0", "high": b"\xff", "low": b"\x00",
              "quote": b'"'}


class _Symbol(ctypes.Structure):
    _fields_ = [("symbol", ctypes.c_char), ("times", ctypes.c_int)]


class _Attr(ctypes.Structure):
    _fields_ = [("type", ctypes.c_ushort), ("digits", ctypes.c_ushort),
                ("scale", ctypes.c_short), ("flags", ctypes.c_ushort),
                ("pic", ctypes.POINTER(_Symbol))]


class _Field(ctypes.Structure):
    _fields_ = [("size", ctypes.c_size_t), ("data", ctypes.c_void_p),
                ("attr", ctypes.POINTER(_Attr))]


class _Decimal(ctypes.Structure):
    _fields_ = [("alloc", ctypes.c_int), ("len", ctypes.c_int),
                ("limbs", ctypes.c_void_p), ("scale", ctypes.c_int)]


def library() -> str:
    """libcob of the fork: COBUL_LIBCOB, or the one installed in this
    tree, or the one next to the compiler COBUL_COBC names."""
    ext = {"darwin": "dylib", "win32": "dll"}.get(sys.platform, "so")
    here = Path(__file__).resolve().parent.parent
    places = [os.environ.get("COBUL_LIBCOB")]
    if os.environ.get("COBUL_COBC"):
        places.append(Path(os.environ["COBUL_COBC"]).resolve().parent.parent
                      / "lib" / f"libcob.{ext}")
    places.append(here / "_inst" / "lib" / f"libcob.{ext}")
    for p in places:
        if p and os.path.exists(p):
            return str(p)
    raise RuntimeError("libcob of the cobul fork not found: set COBUL_LIBCOB")


class Calc:
    def __init__(self, binary_truncate=1):
        # libcob takes the signals for itself when it starts
        sigs = [getattr(signal, s) for s in
                ("SIGINT", "SIGTERM", "SIGHUP", "SIGPIPE", "SIGSEGV",
                 "SIGBUS", "SIGFPE") if hasattr(signal, s)]
        before = {s: signal.getsignal(s) for s in sigs}
        self.lib = lib = ctypes.CDLL(library())
        lib.cob_cobul_calc(int(binary_truncate))
        for s, h in before.items():
            try:
                signal.signal(s, h if h is not None else signal.SIG_DFL)
            except (ValueError, OSError):
                pass                    # not the main thread
        lib.cob_cmp.restype = ctypes.c_int
        lib.cob_is_numeric.restype = ctypes.c_int
        self.attrs = {}
        self.cache = {}

    # -- fields

    def attr(self, a):
        key = repr(a)
        if key not in self.attrs:
            pic = None
            if len(a) > 4 and a[4]:
                pic = (_Symbol * (len(a[4]) + 1))()
                for i, (c, n) in enumerate(a[4]):
                    pic[i].symbol, pic[i].times = bytes([c]), n
            self.attrs[key] = _Attr(
                a[0], a[1], a[2], a[3],
                ctypes.cast(pic, ctypes.POINTER(_Symbol)) if pic else None), pic
        return self.attrs[key][0]

    def field(self, data: bytes, attr):
        buf = ctypes.create_string_buffer(bytes(data) + b"\0", len(data) + 1)
        f = _Field(len(data), ctypes.addressof(buf),
                   ctypes.pointer(self.attr(attr)))
        f.buf = buf
        return f

    @staticmethod
    def value(f) -> bytes:
        return ctypes.string_at(f.data, f.size)

    def result(self, p):
        f = p.contents
        a = f.attr.contents
        return self.value(f), (a.type, a.digits, a.scale, a.flags)

    # -- what programs do

    def move(self, src, old: bytes, attr) -> bytes:
        key = ("m", src[0], repr(src[1]), old if attr[0] & 0x10 else len(old),
               repr(attr))
        got = self.cache.get(key)
        if got is None:
            d = self.field(old, attr)
            s = self.field(*src)
            self.lib.cob_move(ctypes.byref(s), ctypes.byref(d))
            got = self.cache[key] = self.value(d)
        return got

    def cmp(self, a, b) -> int:
        fa, fb = self.field(*a), self.field(*b)
        r = self.lib.cob_cmp(ctypes.byref(fa), ctypes.byref(fb))
        return (r > 0) - (r < 0)

    def test(self, name, a) -> bool:
        fa = self.field(*a)
        return bool(getattr(self.lib, name)(ctypes.byref(fa)))

    # As libcob/intrinsic.c has them: the functions that are given where
    # a reference modification begins and how long it is, and those that
    # are given how many arguments follow.  All of them, not the ones a
    # program was seen to use: a call without the count reads what is
    # not there (tests/test_solve.py compares these with the source).
    REFMOD = {"CONCATENATE", "CONTENT-OF", "CURRENT-DATE", "DISPLAY-OF",
              "FORMATTED-CURRENT-DATE", "FORMATTED-DATE",
              "FORMATTED-DATETIME", "FORMATTED-TIME", "LCL-TIME-FROM-SECS",
              "LOCALE-DATE", "LOCALE-TIME", "LOWER-CASE", "NATIONAL-OF",
              "REVERSE", "SUBSTITUTE", "SUBSTITUTE-CASE", "TRIM",
              "UPPER-CASE", "WHEN-COMPILED"}
    VARIADIC = {"CONCATENATE", "CONTENT-OF", "DATE-TO-YYYYMMDD",
                "DAY-TO-YYYYDDD", "DISPLAY-OF", "FORMATTED-DATETIME",
                "FORMATTED-TIME", "LOCALE-COMPARE", "MAX", "MEAN", "MEDIAN",
                "MIDRANGE", "MIN", "NATIONAL-OF", "ORD-MAX", "ORD-MIN",
                "PRESENT-VALUE", "RANDOM", "RANGE", "STANDARD-COMPARE",
                "SUBSTITUTE", "SUBSTITUTE-CASE", "SUM", "YEAR-TO-YYYY"}

    def function(self, name, args, off=0, length=0):
        """args: operands, ints or None.  An operand back."""
        fn = getattr(self.lib, "cob_intr_" + name.lower().replace("-", "_"))
        fn.restype = ctypes.POINTER(_Field)
        keep, cargs = [], []
        if name in self.REFMOD:
            cargs += [ctypes.c_int(off), ctypes.c_int(length)]
        if name in self.VARIADIC:
            cargs.append(ctypes.c_int(len(args)))
            # the arguments before the "..." have to be said: where
            # those after it are passed another way (Apple's arm64) they
            # are otherwise put where the function does not look
            fn.argtypes = [ctypes.c_int] * len(cargs)
        for a in args:
            if a is None or isinstance(a, int):
                cargs.append(a)
            else:
                f = self.field(*a)
                keep.append(f)
                cargs.append(ctypes.byref(f))
        return self.result(fn(*cargs))

    # -- arithmetic

    def decimal(self):
        d = _Decimal()
        self.lib.cob_decimal_init(ctypes.byref(d))
        return d

    def load(self, operand):
        d = self.decimal()
        f = self.field(*operand)
        self.lib.cob_decimal_set_field(ctypes.byref(d), ctypes.byref(f))
        return d

    OPS = {"+": "add", "-": "sub", "*": "mul", "/": "div", "^": "pow"}

    def arith(self, op, a, b):
        """a := a op b"""
        getattr(self.lib, "cob_decimal_" + self.OPS[op])(
            ctypes.byref(a), ctypes.byref(b))
        return a

    def decimal_cmp(self, a, b) -> int:
        r = self.lib.cob_decimal_cmp(ctypes.byref(a), ctypes.byref(b))
        return (r > 0) - (r < 0)

    def store(self, d, old: bytes, attr, opt=0) -> bytes:
        f = self.field(old, attr)
        self.lib.cob_decimal_get_field(ctypes.byref(d), ctypes.byref(f), opt)
        return self.value(f)

    def do(self, name, *args):
        """Any other function of the runtime: args are _Field, ints or
        None; the fields are changed in place."""
        self.lib[name](*[ctypes.byref(a) if isinstance(a, _Field) else a
                         for a in args])


@lru_cache(None)
def calc(binary_truncate=1) -> Calc:
    return Calc(binary_truncate)
