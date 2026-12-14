"""Reading the CALL 'CICS' that cicspp.py makes of an EXEC CICS command.

A controller playing the part of CICS gets, at an external_pending stop,
an event whose ``name`` is ``CICS`` and whose ``args`` start with the
command text.  ``Command`` takes that apart:

    cmd = Command.of(stop["event"])
    if cmd and cmd.verb == "READ":
        session.supply(args=cmd.result(INTO=record, RESP="0"))
"""
from __future__ import annotations


class Command:
    def __init__(self, event: dict):
        args = event["args"]
        text, n = "", 0
        while True:
            text = (text + " " + args[n]).strip()
            n += 1
            if text.endswith(".") or n == len(args):
                break
        words = text.rstrip(".").split()
        self.text = " ".join(words)
        self.verb = words[0]
        self.options = [w.rstrip("()") for w in words[1:]]
        self.nargs = len(args)
        self.position = {}          # option -> index into args
        self.values = {}            # option -> its argument, as given
        k = n
        for w in words[1:]:
            if w.endswith("()"):
                self.position[w[:-2]] = k
                self.values[w[:-2]] = args[k]
                k += 1

    @classmethod
    def of(cls, event: dict) -> "Command | None":
        """The CICS command a stop is about, or None if it is not one."""
        if event.get("ev") == "external_pending" and \
                event.get("op") == "call" and event.get("name") == "CICS":
            return cls(event)
        return None

    def has(self, option: str) -> bool:
        return option in self.options

    def __getitem__(self, option: str):
        return self.values[option]

    def result(self, **changes) -> list:
        """The ``args`` of a supply: every argument left as it is, except
        the options named, e.g. result(INTO=record, RESP="0")."""
        out = [None] * self.nargs
        for option, value in changes.items():
            out[self.position[option]] = value
        return out
