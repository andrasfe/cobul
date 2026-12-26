"""An outcome that waits for a value the program sets itself.

    IF FIELD-1 = SPACES  MOVE 'Y' TO ERR.
    IF FIELD-2 = SPACES  MOVE 'Y' TO ERR.
    ...
    IF ERR = 'Y' ...

What the last decision tests is no input: it is set under the ones
before it, and it goes the other way only on a run on which none of them
sets it.  One of them made to go the other way changes nothing that can
be seen, and the next run looks like the last.

Here every place on the run that sets what the outcome's decision tests
(Static.writers) is in the way.  Each is asked to go the other way (its
own decision, or, where that reads no input, one around it), with the
run up to it kept; the answers are put into one run.  That run is gone
on from while it is nearer: fewer places are in the way, or the first
of them comes later.  Nothing here knows what a program is for: it goes
by what is written under which decision, and by what runs did.
"""
import bisect
import time

import context as CX

STEPS = 60              # runs gone on from, one after the other
AROUND = 6              # decisions around a place that are asked for it
AT_ONCE = 40            # places asked of one run
GOES_ON = 1 / 6         # of the search's time, for one outcome that gets nearer
DEEP = 3                # tests without input followed back, one behind the
#                         other
ABOVE = 200             # ways that lead to a decision looked at
FAILS = 4               # runs an outcome is tried from


class Way:
    """What is in the way of an outcome on a run: the places that set
    what its decision tests, and the ways that lead to the decision
    which the run did not go."""
    __slots__ = ("there", "at", "places", "took", "missing")

    def __init__(self, took=False, there=False, at=None, places=(),
                 missing=0):
        self.took, self.there, self.at = took, there, at
        self.places, self.missing = places, missing

    def rank(self):
        """(the lower the nearer)"""
        return (len(self.places) + self.missing,
                -(self.places[0] if self.places else self.at or 0))

    def nearer(self, old):
        if self.took or self.at is None or self.there != old.there:
            return self.took or self.at is not None and self.there
        return self.rank() < old.rank()


class Clear:
    def __init__(self, search, by_map=False):
        """by_map: goes by the map of the context (context.Map), as a
        search of its own: what is in the way is only what took away what
        an outcome needs, and it begins from any run that had it"""
        self.s, self.map = search, search.map if by_map else None
        self.name = "context" if by_map else "clear"
        self.got, self.took = 0, 0.0        # see together()
        self.failed = {}        # outcome -> runs it was tried from in vain
        self.before = set()     # ... those tried when no run came to the
        #                         decision yet
        self.turns = {}         # outcome -> times it was tried
        self.tried = set()      # (outcome, tape)
        self.nearer = {}        # outcome -> (Way.rank(), the run that is
        #                         nearest to it, what is in the way there):
        #                         no witness, for it shows nothing yet
        self.hard = set()       # ways that had no answer on this way to one
        self.known = 0          # witnesses there were at the last turn
        self.t = 0.0
        self.cost = 0.0         # seconds a step takes
        self.stats = dict(tried=0, steps=0, took=0, runs=0, kept=0)
        self.at_ = {}           # id of a witness -> its ways, with places

    # -- what is in the way ------------------------------------------------

    def places(self, trail):
        at = {}
        for i, x in enumerate(trail):
            at.setdefault(x, []).append(i)
        return at

    def held(self, key, at, c, by=None, to=None, deep=0):
        """The way of an outcome on a run that had, somewhere, what the
        outcome needs (c: context.Course).  In the way is only what took it
        away after the last time it was there; on a run that did not come
        to the decision, nothing is where it was there when the run left
        the road to it; but if it read no input there (by), what is in the
        way of the way it should have gone is, and so on.  to: only what
        was before this decision counts.  None: the run never had it, or
        that is not known."""
        sx, (n, v), mp = self.s.static, key, self.map
        rows = mp.ways(n, c)
        ks = [k for k, _ in rows]
        if not any(x == v for _, x in rows):
            return None

        def last(t):
            """(is it there at decision t?, the decision from which it
            is no longer)"""
            i = bisect.bisect_right(ks, t) - 1
            if i < 0:
                return None
            if rows[i][1] == v:
                return True, t
            while i > 0 and rows[i - 1][1] != v:
                i -= 1
            return (False, ks[i]) if i > 0 else None

        got, best = at.get((n, not v)), None
        if got and to is not None:
            got = [to]
        if got:
            where = sorted({i for a in set(sx.writers(n))
                            for i in at.get(a, ())})
            for t in got if len(got) < 9 else (*got[:4], *got[-4:]):
                x = last(t)
                if x is None or x[0]:
                    continue
                lo, hi = bisect.bisect_left(where, x[1]), \
                    bisect.bisect_left(where, t)
                # (what took it away was written under the last way before
                # that writes such a thing, or under one around it)
                w = Way(False, True, t, where[max(lo - 1, 0):hi], 0)
                if w.places and (best is None or w.rank() < best.rank()):
                    best = w
            return best
        missing = 0
        for a, w in sx.above(n)[:ABOVE]:
            if (a, w) in at:
                continue
            missing += 1
            if best is None:
                for t in reversed(at.get((a, not w), ())[-9:]):
                    x = last(t)
                    if x is not None and x[0]:
                        best = Way(False, False, t, (), 0)
                        break
        if best is not None:
            best.missing = missing
            if by is not None and best.at not in by and deep < DEEP:
                x = next((a, w) for a, w in sx.above(n)[:ABOVE]
                         if best.at in at.get((a, not w), ()))
                sub = self.held(x, at, c, by, best.at, deep + 1)
                if sub is not None:
                    best.places = sub.places
        return best

    def way(self, key, at, by=None, c=None):
        """The way of an outcome on a run whose decisions went so (by:
        the places at which it read an input, where that is known; c: the
        course of its context, where that is)"""
        if c is not None and key not in at:
            got = self.held(key, at, c, by)
            if got is not None:
                return got
        sx, (n, v) = self.s.static, key
        if key in at:
            return Way(took=True)
        arms = list(sx.writers(n))
        got, missing = at.get((n, not v)), 0
        if got:
            t, there = got[0], True
        else:
            t, there = None, False
            for a, w in sx.above(n)[:ABOVE]:
                if (a, w) in at:
                    continue
                missing += 1
                if t is None and (a, not w) in at:
                    t = at[a, not w][0]
                    if by is not None and t not in by:
                        arms += sx.writers(a)
            if t is None:
                return Way()
        places = sorted({i for a in set(arms) for i in at.get(a, ())
                         if i < t})
        return Way(False, there, t, places, missing)

    def keys(self):
        """The outcomes to try, those with fewest failures first"""
        s, g = self.s, self.s.g
        worth = s.wanted()
        # (what was tried in vain from runs that did not come to the
        # decision says nothing of the runs that do: the first that comes
        # to it begins anew)
        for k in [k for k in self.before if (k[0], not k[1]) in g.covered]:
            self.before.discard(k)
            self.failed.pop(k, None)
        had = self.map.had if self.map is not None else ()
        out = [k for k in worth if self.failed.get(k, 0) < FAILS
               and (s.static.writers(k[0]) or k in had)]
        if not out and len(g.witnesses) > self.known:
            # (there are runs that they were not tried from)
            self.failed = {k: FAILS - 1 for k in self.failed}
        self.known = len(g.witnesses)
        # (what most waits behind comes before the rest after a try in vain
        # too: each one halves what it is worth)
        out.sort(key=lambda k: (-(worth[k] >> self.failed.get(k, 0)),
                                self.failed.get(k, 0),
                                -s.told.get(k, {}).get("set", 0), k))
        return out

    def start(self, key):
        """The run nearest to it that it was not tried from: one that
        comes to its decision, and the next time one that does not (on
        that nothing need be in the way: only the last step is left)"""
        best, turn = [None, None], self.turns.get(key, 0)
        self.turns[key] = turn + 1
        rows = []
        for w in self.s.g.witnesses:
            if (key, w.key()) in self.tried:
                continue
            got = self.at_.get(w.id)
            if got is None:
                got = self.at_[w.id] = self.places(
                    [tuple(x) for x in w.trail]), self.course(w)
            rows.append((w, *got))
        rows += self.havers(key)
        for w, at, c in rows:
            way = self.way(key, at, c=c)
            if way.took or way.at is None:
                continue
            r, k = way.rank(), not way.there
            if best[k] is None or r < best[k][0]:
                best[k] = r, w, way
        got = best[turn & 1] or best[not turn & 1]
        # (to go on from where it was left, not from the start again)
        near = self.nearer.get(key)
        if near is not None and near[0] is None:
            dg = self.s.plays([near[1]])[0]
            way = self.way(key, self.places(
                [tuple(x) for x in dg.get("trail", ())]), c=self.course(dg))
            near = (way.rank(), near[1], way) if dg.get("end") \
                and way.at is not None and not way.took else None
            if near is None:
                del self.nearer[key]
            else:
                self.nearer[key] = near
        if near is not None and (key, near[1].key()) not in self.tried \
                and (best[not near[2].there] is None
                     or near[0] < best[not near[2].there][0]):
            got = near
        return got and got[1:]

    def course(self, x):
        """The course of a run's context (x: a witness, or a digest)"""
        mp = self.map
        if mp is None:
            return None
        steps = x.get("steps") if isinstance(x, dict) \
            else getattr(x, "steps", None)
        return CX.Course(mp.parts, {"steps": steps}) if steps else None

    def havers(self, key):
        """The runs known to have had what an outcome needs, wherever
        that was, that it was not tried from: they need not be witnesses"""
        mp = self.map
        if mp is None:
            return []
        ws = [w for w in mp.had.get(key, {}).values()
              if (key, w.key()) not in self.tried]
        return [(w, self.places([tuple(x) for x in dg["trail"]]),
                 self.course(dg))
                for w, dg in zip(ws, self.s.plays(ws)) if dg.get("end")] \
            if ws else []

    # -- one step ------------------------------------------------------------

    def around(self, i, real, at, by):
        """The places at which the run can be made to go another way so
        that place i is not come to: itself, then the nearest around it
        that read an input."""
        out = [i] if i in by else []
        for arm in self.s.static.above(real[i][0])[:400]:
            if len(out) >= AROUND:
                break
            got = at.get(arm, ())
            j = bisect.bisect_left(got, i)
            if j and got[j - 1] in by and got[j - 1] not in out:
                out.append(got[j - 1])
        return out

    def answers(self, way, m, real, until):
        """[{input byte: value}]: the runs to make from this one, the
        one with everything out of the way first"""
        from follow import Asker
        by = {x[4]: x for x in m.goals if x[4] is not None}
        at = self.places(real)
        ak = Asker(m, self.s.z3, 2.0)
        every, first, done = {}, None, set()
        todo = [self.around(i, real, at, by) for i in way.places[:AT_ONCE]]
        if not way.there or not way.places:
            todo.append([way.at] if way.at in by else [])
        others = []
        for cands in todo:
            clear = False           # (out of the way in `every`)
            for j in cands:
                if time.time() > until:
                    break
                if j in done:
                    break               # (out of the way with another)
                if real[j] in self.hard:
                    continue
                r, new, _ = ak.exact(by[j][0], by[j][1])
                if r != "sat" or not new:
                    self.hard.add(real[j])
                    continue
                if first is None:
                    first = dict(new)
                elif cands is todo[0]:
                    others.append(dict(new))
                if not clear and not any(b in every and every[b] != x
                                         for b, x in new.items()):
                    every.update(new)
                    done.add(j)
                    clear = True
                if cands is not todo[0]:
                    break
                # (of the first place, each way around it: one of them
                # may lead to another place like it)
        out = []
        for x in (every, first, *others):
            if x and x not in out:
                out.append(x)
        return out

    def go(self, key, until):
        """An outcome is tried from the run nearest to it.  Did it get
        anything ("nearer": less is in the way than was)?  None where
        there is no run to try it from, "late" where the search was at
        its end before a step was made: that is no try."""
        from follow import child_of
        s, g = self.s, self.s.g
        got = self.start(key)
        if got is None:
            return None
        w, way = got
        end, begun, at_first = g.t0 + s.seconds, time.time(), w.key()
        if begun + self.cost >= end:
            return "late"
        self.tried.add((key, at_first))
        self.hard = set()
        self.stats["tried"] += 1
        s.tell(key, "x_tried" if self.map else "c_tried")
        n0, n1, steps, seen = len(way.places), len(way.places), 0, set()
        # (each step has fewer in the way than the one before: what is
        # begun is not cut by the end of a turn, only to begin anew in
        # the next; units.run() has the time given back)
        until = max(until, min(end, time.time() + s.seconds * GOES_ON))
        while steps < STEPS and time.time() < until \
                and time.time() + self.cost < end:
            t0 = time.time()
            was, w.depth = getattr(w, "depth", 0), 1
            fol = s.followed(w)
            w.depth = was
            if fol is None:
                break
            m, f, real = fol
            way = self.way(key, self.places(real),
                           {x[4] for x in m.goals},
                           self.course(s.followed_as))
            if way.took or way.at is None:
                break
            n1 = len(way.places)
            kids, news = [], self.answers(way, m, real, until)
            if not news and self.hard:
                # (nothing is left but what had no answer before)
                self.hard = set()
                news = self.answers(way, m, real, until)
            for new in news:
                w2 = child_of(s.p, m, f, new)
                if w2.key() not in seen:
                    seen.add(w2.key())
                    w2.goal = key
                    kids.append(w2)
            del m
            if not kids:
                break
            steps += 1
            best = None
            self.stats["runs"] += len(kids)
            for w2, dg in zip(kids, s.plays(kids)):
                if not dg.get("end"):
                    continue
                trail = [tuple(x) for x in dg.get("trail", ())]
                if g.shows_new(dg) and g.consider(
                        w2, dg, f"what sets what decision {key[0]} (line "
                        f"{s.line.get(key[0])}) tests out of the way",
                        how="follow") is not None:
                    self.stats["kept"] += 1
                way2 = self.way(key, self.places(trail), c=self.course(dg))
                if way2.took:
                    best = way2, w2
                    break
                if way2.nearer(way) and (
                        best is None or way2.rank() < best[0].rank()):
                    best = way2, w2
            self.cost = max(time.time() - t0, self.cost / 2)
            if best is None:
                break
            way, w = best
            n1 = len(way.places)
            if way.took:
                break
            self.nearer[key] = way.rank(), w, way
        self.stats["steps"] += steps
        if steps:
            s.tell(key, "x_steps" if self.map else "c_steps", steps)
        ok = key in g.covered
        if not steps and not ok and time.time() >= end \
                and end - begun < s.seconds * GOES_ON:
            self.tried.discard((key, at_first))
            return "late"
        self.stats["took"] += ok
        if ok:
            self.nearer.pop(key, None)
        g.log(f"{self.name}: decision {key[0]} (line {s.line.get(key[0])}) "
              f"{'true' if key[1] else 'false'}: {n0} places in the way, "
              f"{steps} steps, {'taken' if ok else f'{n1} left'}; "
              f"{len(g.covered)} outcomes")
        # (a way that gets shorter is gone on with the next time)
        return ok or ("nearer" if n1 < n0 else False)

    def turn(self, until):
        """Outcomes are tried until then.  Is there more to try?"""
        t0 = time.time()
        more = False
        for key in self.keys():
            if time.time() > until:
                more = True
                break
            if key in self.s.g.covered:
                continue
            got = self.go(key, until)
            if got == "late":
                break
            if got is False:
                self.failed[key] = self.failed.get(key, 0) + 1
            elif got is None:
                self.failed[key] = FAILS
            if not got and (key[0], not key[1]) not in self.s.g.covered:
                self.before.add(key)
            more = more or got is not None
        self.t += time.time() - t0
        return more

    def say(self):
        self.s.g.log(f"{self.name}: " + ", ".join(
            f"{k} {v}" for k, v in self.stats.items()) + f"; {self.t:.1f} s")


def together(g, both):
    """The turn of these searches as one: they ask for the same outcomes
    and differ in what they take to be in the way.  A turn is given to one
    of them, the one that had least so far of what is its part: the more
    the more it found for its time, and at least a fifth.  (One try may
    take longer than a turn: what is left of it was often nothing.)"""
    def turn(until):
        rate = [(x.got + 1) / (x.took + 5) for x in both]
        x = min(both, key=lambda x: x.took / max(
            rate[both.index(x)] / sum(rate), 0.2))
        t0, was = time.time(), len(g.covered)
        x.turn(until)
        x.took += time.time() - t0
        x.got += len(g.covered) - was
    return turn
