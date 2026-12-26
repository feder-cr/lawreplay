"""Read a source document with a country's table (SPEC.md, section 6).

The engine walks every piece of text of the document. Each piece gets a role from the table, or it is an error:
text can be left out only by a rule that says why, never by accident.
"""
import re
from collections import Counter

from .text import line, lines, words
from .tree import Rules, matches, pick

ROLES = {"num", "heading", "head", "text", "gone", "out"}


class Provision:
    """What one document says about one provision (one version of it, when the document holds several)."""

    def __init__(self, at, start=None, by=None, published=None, scope=None):
        self.at, self.start, self.by, self.published, self.scope = at, start, by, published, scope
        self.gone, self.rest = False, None          # rest: the rule that leaves out everything from here on
        self._note = [""]
        self._parts = {"num": [""], "heading": [""], "text": [""]}

    def add(self, role, s):
        self._parts[role][-1] += s

    def space(self):
        for part in self._parts.values():
            part[-1] += " "

    def cut(self):
        for part in self._parts.values():
            if part[-1]:
                part.append("")

    def note(self, s=None, cut=False):
        """What the publisher says about the provision: kept apart, never mixed with the law."""
        if s:
            self._note[-1] += s
        elif cut and self._note[-1]:
            self._note.append("")
        return lines(self._note) if s is None and not cut else None

    def fields(self):
        num, heading, text = self._parts.values()
        out = {"num": line(" ".join(num)), "heading": line(" ".join(heading)), "text": lines(text)}
        return {k: v for k, v in out.items() if v}


class Reading:
    def __init__(self):
        self.root, self.provisions, self.nodes = None, [], {}
        self.kept, self.left, self.unknown = 0, Counter(), []


def _slug(s):
    s = re.sub(r"[\s\u00a0]+", "-", line(s).strip(" .,;:")).replace(":", ".")      # article 1:11 is not article 11:1
    return "".join(c for c in s if c.isalnum() or c in "-_.")


def day(s):
    """Dates come as 2022-03-09, 20220309 or not at all."""
    m = re.fullmatch(r"(\d{4})-?(\d{2})-?(\d{2})", (s or "").strip()[:10])
    return "-".join(m.groups()) if m else None


def _all(root, sel):
    """The elements of a document that fit a selector."""
    todo = [(root, (root,))]
    while todo:
        node, chain = todo.pop()
        if matches(sel, chain):
            yield node
        todo += [(k, (*chain, k)) for k in reversed(node.nodes())]


def pieces(root, table):
    """Every piece of text of a document, in order: (where it is, the role it gets now, the element, the text)."""
    roles, provisions = table.get("roles", []), table.get("provisions", [])

    def walk(node, chain, rule, inside):
        chain.append(node)
        inside = inside or any(matches(p["match"], chain) for p in provisions)
        if not (rule and rule["role"] in ("out", "gone")):
            rule = next((x for x in roles if matches(x["match"], chain)), rule)
        role = "NO RULE" if not rule else f"out: {rule['why']}" if rule["role"] == "out" else rule["role"] if inside else rule["role"] + ", IN NO PROVISION"
        for kid in node.kids:
            if not isinstance(kid, str):
                yield from walk(kid, chain, rule, inside)
            elif kid.strip():
                yield "/".join(n.tag for n in chain), role, node, kid
        chain.pop()
    yield from walk(root, [], None, False)


def read(root, table):
    r, blocks, spaced = Reading(), set(table.get("blocks", [])), set(table.get("spaced", []))
    clean = [(re.compile(c["re"]), c) for c in table.get("clean", [])]
    breaks = table.get("newline_is_break", False)
    seen, roles = {}, Rules(table["roles"])
    provisions, versions = Rules(table["provisions"]), Rules(table.get("versions", []))
    marks, below, hung = table.get("footnotes", []), {}, set()       # notes printed somewhere else, hung from a mark in the text
    for f in marks:
        for node in _all(root, f["note"]):
            below.setdefault((pick(node, f["id"]) or "").strip().lstrip("#"), node)
    for rule in roles:
        if rule["role"] not in ROLES or (rule["role"] == "out" and not rule.get("why")):
            raise ValueError(f"bad rule: {rule}")

    def provision(node, chain, outer):
        nameless = False
        for rule in provisions.fit(chain):
            name = rule.get("name")
            if not name:
                got = pick(node, rule["id"])
                m = re.search(rule.get("re", r"^(.+)$"), line(got)) if got else None
                if not m:
                    nameless = nameless or not rule.get("maybe")
                    continue
                name = _slug(m.group(1))
            at = f"{rule['kind']}_{name}" if rule.get("kind") else name
            if rule.get("nest") and outer:
                at = f"{outer.at}__{at}"
            p = Provision(at, day(pick(node, rule["from"])) if rule.get("from") else None,
                          scope=pick(node, rule["scope"]) if rule.get("scope") else None)
            if at in seen and seen[at] is not node:
                if table.get("same_name") != "count":
                    r.unknown.append(f"two provisions are both called {at}")
                else:                               # a law with two parts, each with its own article 1
                    at = p.at = next(x for x in (f"{at}~{n}" for n in range(2, 9999)) if x not in seen)
            seen[at] = node
            r.nodes[at] = node
            r.provisions.append(p)
            return p
        if nameless:                                # it would disappear inside the provision around it
            r.unknown.append(f"it fits the rule of a provision and has no number: {line(node.text())[:80]!r}")
        return outer

    def version(node, chain, outer, p):
        for rule in versions.fit(chain):
            v = Provision(p.at, day(pick(node, rule["from"])), pick(node, rule["by"]) if rule.get("by") else None,
                          day(pick(node, rule["published"])) if rule.get("published") else None)
            r.provisions.append(v)
            return v
        return outer

    def leave(rule, s, p=None):
        r.left[rule.get("why", "repeal notice")] += len(words(s))
        if p and rule.get("keep"):
            for i, part in enumerate(s.split("\n") if breaks else [s]):
                if i:
                    p.note(cut=True)
                p.note(part)

    def take(s, p, rule, chain):
        if not s.strip() or len(s) < 8 and not line(s):         # white space, or signs that nobody can see
            if p and rule and rule["role"] == "text" and breaks and "\n" in s:
                p.cut()
            if p and rule and rule["role"] not in ("out", "gone"):
                p.space()
            elif p and rule and rule.get("keep"):
                p.note(" ")
            return
        if rule is None or (p is None and rule["role"] != "out"):
            where = "/".join(n.tag for n in chain)
            r.unknown.append(f"{'no rule for' if rule is None else 'no provision holds'} {where}: {line(s)[:80]!r}")
            return
        role = rule["role"]
        if role == "out":
            return leave(rule, s, p)
        if role == "gone":
            p.gone = True
            return leave(rule, s)
        if p.rest:
            return leave(p.rest, s, p)
        for rx, mark in clean:
            if mark.get("rest"):
                if m := rx.search(s):
                    leave(mark, s[m.start():], p)
                    s, p.rest = s[:m.start()], mark
                continue
            for m in rx.finditer(s):
                leave(mark, m.group(0), p)
            s = rx.sub("", s)
        r.kept += len(words(s))
        if role == "head":                          # number and heading printed as one string
            m = re.match(rule["split"], line(s), re.S)
            num, heading = (m.group(1), m.group(2) or "") if m else (s, "")
            if words(num + heading) != words(s):
                r.unknown.append(f"`split` loses a part of {line(s)[:80]!r}")
            p.add("num", num)
            p.add("heading", heading)
        elif role == "text" and breaks:
            for i, part in enumerate(s.split("\n")):
                if i:
                    p.cut()
                p.add("text", part)
        else:
            p.add(role, s)

    def walk(node, chain, p, rule):
        chain.append(node)
        p = provision(node, chain, p)
        if p:
            p = version(node, chain, p, p)
        if not (rule and rule["role"] in ("out", "gone")):      # what is left out is left out whole
            rule = next(roles.fit(chain), rule)
        def edge():                                 # a note inside a sentence does not break the sentence
            if p and not (rule and rule["role"] in ("out", "gone")):
                if node.tag in blocks:
                    p.cut()
                elif node.tag in spaced:
                    p.space()
            elif p and rule.get("keep") and node.tag in blocks:
                p.note(cut=True)
        edge()
        for f in marks if p else ():
            if matches(f["mark"], chain) and (note := below.get((pick(node, f["to"]) or "").strip().lstrip("#"))) and (p.at, id(note)) not in hung:
                hung.add((p.at, id(note)))          # once, however many marks of a provision lead to it
                p.note(cut=True)
                p.note(re.sub(f.get("drop", r"^\b$"), "", " ".join(note.text().split())))
                p.note(cut=True)
        for kid in node.kids:
            if isinstance(kid, str):
                take(kid, p, rule, chain)
            else:
                walk(kid, chain, p, rule)
        edge()
        chain.pop()

    r.root = root
    walk(root, [], None, None)
    r.provisions = [p for p in r.provisions if p.gone or p.fields()]
    r.all = len(words(root.text()))
    return r
