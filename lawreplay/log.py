"""The log of an act: one statement per line, and how to replay it (SPEC.md, sections 2 and 5)."""
import bisect
import json

from .text import act_prints, printed, words

KEYS = ("at", "from", "seen", "num", "heading", "text", "gone", "after", "scope", "by", "published", "src")
FIRST = "^"                                         # `after` of a provision put before all the others


def dump(s):
    return json.dumps({k: s[k] for k in KEYS if s.get(k) not in (None, "", [])}, ensure_ascii=False, separators=(",", ":"))


def when(s):
    """The day a statement starts to count: in force from, or first seen when the source states no date."""
    return s.get("from") or s["seen"]


def place(order, at, after):
    """Put a provision where a statement says: a new one, or one that moves."""
    if at in order:
        if not after:
            return
        order.remove(at)
    order.insert(0 if after == FIRST else order.index(after) + 1 if after else len(order), at)


def replay(log, day=None):
    """The act on one day, in order. Without a day: as last known."""
    order, now = [], {}
    for s in log:
        if day and when(s) > day:
            continue
        place(order, s["at"], s.get("after"))
        now[s["at"]] = s
    return [now[at] for at in order if not now[at].get("gone")]


def same(a, b):
    """Two statements that say the same of a provision, whatever the day and the cause."""
    return bool(a.get("gone")) == bool(b.get("gone")) and (bool(a.get("gone")) or printed(a) == printed(b))


def days(log):
    return sorted({when(s) for s in log})


def prints(log):
    """One row per day on which the act changed: day, provisions in force, the two fingerprints."""
    for day in days(log):
        state = replay(log, day)
        yield (day, len(state), *act_prints(state))


def _words(provisions):
    return "".join(words(printed(p)) for p in provisions)


def shortest(log):
    """The one way to write a log (SPEC 5.2): one statement a day on a provision, no `after` that moves nothing,
    no statement that changes nothing."""
    days, out, order, now = {}, [], [], {}
    for s in log:
        key = (when(s), s["at"])
        days[key] = {**s, "after": s.get("after") or days[key].get("after")} if key in days else dict(s)
    for s in days.values():
        at, after = s["at"], s.get("after")
        with_it, without = list(order), list(order)
        place(with_it, at, after)
        place(without, at, None)
        if with_it == without:
            s["after"] = after = None
        if at in now and not after and same(now[at], s):
            continue
        order, now[at] = with_it, s
        out.append(s)
    return out


def _longest_run(numbers):
    """The largest set of numbers already in rising order (longest increasing subsequence)."""
    tails, back, ends = [], {}, []
    for n in numbers:
        i = bisect.bisect_left(ends, n)
        back[n] = tails[i - 1] if i else None
        if i == len(ends):
            ends.append(n)
            tails.append(n)
        else:
            ends[i] = tails[i] = n
    out, n = set(), tails[-1] if tails else None
    while n is not None:
        out.add(n)
        n = back[n]
    return out


class Builder:
    """Turns readings, oldest first, into statements: a line is written only when the act changes."""

    def __init__(self):
        self.log, self.last, self.order, self.want, self.problems, self.causes = [], {}, [], [], [], {}
        self.notes, self.noted = [], {}

    def _place(self, s, doc):
        at = s["at"]
        if at in self.last:
            return
        before = next((a for a in reversed(doc[:doc.index(at)]) if a in self.last), None)
        if self.order and before != self.order[-1]:
            s["after"] = before or FIRST
        self.order.insert(self.order.index(before) + 1 if before else 0, at)

    def _note(self, p, src, **when_):
        """The publisher's note on a provision, when it changes. It is not law: it goes in a file of its own."""
        text = p.note()
        if text != self.noted.get(p.at, ""):
            self.notes.append({"at": p.at, **when_, "text": text or None, "src": src})
            self.noted[p.at] = text

    def _say(self, p, doc, src, **more):
        s = {"at": p.at, **p.fields(), "scope": p.scope, "src": src, **more}
        if p.gone:
            s.pop("text", None)
            s["gone"] = True
        old = self.last.get(p.at)
        if old and same(old, s):
            return
        if old and when(s) < when(old):
            self.problems.append(f"{p.at}: a version from {when(s)} is given after one from {when(old)}")
        self._place(s, doc)
        self.log.append(s)
        self.last[p.at] = s

    def snapshot(self, reading, src, day=None, seen=None, by=None, published=None, causes=None):
        """The document is the whole act on one day (`day`), or on the day it was read (`seen`)."""
        doc, causes = [p.at for p in reading.provisions], causes or {}
        rows = []
        for p in reading.provisions:
            old = self.last.get(p.at)
            rows.append((p, p.start if p.start and p.start <= (day or "") and (not old or p.start > when(old)) else None))
        for p, own in sorted(rows, key=lambda r: r[1] or day or ""):          # the log is in order of time: older days first
            new = sorted(set(causes.get(p.at, ())) - set(self.causes.get(p.at, ())))
            self._note(p, src, **({"from": day} if day else {"seen": seen}))
            self._say(p, doc, src, **({"from": own or day} if day else {"seen": seen}),
                      by=[p.by] if p.by else new or by, published=p.published or published)
        here = set(doc)
        for at in [a for a, s in self.last.items() if a not in here and not s.get("gone")]:
            new = sorted(set(causes.get(at, ())) - set(self.causes.get(at, ())))      # a note can outlive its provision
            s = {"at": at, **({"from": day} if day else {"seen": seen}), "gone": True, "by": new or by, "published": published, "src": src}
            self.log.append(s)
            self.last[at] = s
        self._move([a for a in dict.fromkeys(doc)], src, day, seen, by, published)
        self.causes.update({at: c for at, c in causes.items() if at in here})
        self.want.append((day or seen, _words(p.fields() for p in reading.provisions if not p.gone)))

    def _move(self, doc, src, day, seen, by, published):
        """Provisions the document prints in another place than the log: as few as possible are said to have moved."""
        here = set(doc)
        place, now = {at: i for i, at in enumerate(doc)}, [a for a in self.order if a in here]
        if now == doc:
            return
        still = _longest_run([place[a] for a in now])
        for i, at in enumerate(doc):
            if i in still:
                continue
            after = doc[i - 1] if i else FIRST
            self.order.remove(at)
            self.order.insert(self.order.index(after) + 1 if i else 0, at)
            s = self.last[at]
            if when(s) != (day or seen):
                s = {**s, "from": day, "seen": seen, "by": by, "published": published, "src": src}
                self.log.append(s)
                self.last[at] = s
            s["after"] = after

    def history(self, reading, src):
        """The document holds every version of every provision, each with its own date."""
        doc = list(dict.fromkeys(p.at for p in reading.provisions))
        for p in sorted(reading.provisions, key=lambda p: p.start or ""):
            if not p.start:
                self.problems.append(f"{p.at}: a version without a date")
                continue
            self._note(p, src, **{"from": p.start})
            self._say(p, doc, src, **{"from": p.start}, by=[p.by] if p.by else None, published=p.published)
        for day in sorted({p.start for p in reading.provisions if p.start}):
            now = {p.at: p for p in sorted(reading.provisions, key=lambda p: p.start or "") if p.start and p.start <= day}
            self.want.append((day, _words(now[a].fields() for a in doc if a in now and not now[a].gone)))

    def done(self):
        """Put the log in order of time and prove it: replayed, it must give back every document read."""
        self.notes = list({(when(n), n["at"]): n for n in sorted(self.notes, key=when)}.values())
        self.log.sort(key=when)                     # stable: statements of one day stay as the source printed them
        try:
            self.log = shortest(self.log)
            for day, want in dict(self.want).items():        # two documents of one day: the later one counts
                if _words(replay(self.log, day)) != want:
                    self.problems.append(f"{day}: the log, replayed, does not give back the source document")
        except ValueError as e:
            self.problems.append(f"the log cannot be replayed: {e}")
        return self.log
