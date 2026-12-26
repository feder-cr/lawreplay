"""Give a flat document the shape its law has (SPEC.md, section 6).

Many publishers print a law as one paragraph after another, with nothing around an article. These steps put an element
around what belongs together, so that the rules of a table have something to point at. They move and wrap; they never
drop a letter, and that is checked.
"""
import re

from .tree import Node, matches, parse


def tree(data, how):
    """A source document as a tree, as its format gives it."""
    return parse(data, how.get("format", "xml"), how.get("encoding"), **{k: how[k] for k in ("word_gap", "columns", "letters") if k in how})


def document(data, how):
    """A source document as a tree, arranged as the table says."""
    root = tree(data, how)
    if how.get("list_numbers"):
        _number(root)
    return arrange(root, how.get("arrange", ()))


def _number(root):
    """The numbers that a browser prints before the items of a list: the page shows them, its source does not hold them."""
    for ol in [n for n in root.every() if n.tag == "ol"]:
        n = int(ol.attrs.get("start") or 1)
        for li in (k for k in ol.nodes() if k.tag == "li"):
            n = int(li.attrs.get("value") or n)
            li.kids.insert(0, _said(n, ol.attrs.get("type", "1")) + ". ")
            n += 1


def _said(n, kind):
    if kind in "aA":
        out = ""
        while n:
            n, r = divmod(n - 1, 26)
            out = chr(97 + r) + out
    elif kind in "iI":
        out = "".join(("", *"i ii iii iv v vi vii viii ix".split())[n // 10 ** p % 10].translate(dict(zip(map(ord, "ivx"), ("ivx", "xlc", "cdm")[p])))
                      for p in (2, 1, 0))
    else:
        out = str(n)
    return out.upper() if kind in "AI" else out


def arrange(root, steps):
    said = root.text() if steps else None
    for step in steps:
        kind = next((k for k in STEPS if k in step), None)
        if not kind or not set(step) <= STEPS[kind][1] | {kind}:
            raise ValueError(f"bad step: {step}")
        STEPS[kind][0](root, step)
    if steps and root.text().translate(_FLAT) != said.translate(_FLAT):
        raise AssertionError("arranging the document changed its text")
    return root


def _fit(root, sel):
    """The elements that fit, each with the chain that leads to it. All are found before anything moves."""
    found = []

    def walk(node, chain):
        chain = (*chain, node)
        if matches(sel, chain):
            found.append((node, chain))
        for kid in node.nodes():
            walk(kid, chain)
    walk(root, ())
    return found


def _unwrap(root, step):
    """An element that means nothing (a page, a font) goes away; what is inside stays where it was."""
    gone = {id(node) for node, _ in _fit(root, step["unwrap"])}

    def walk(node):
        out = []
        for kid in node.kids:
            if isinstance(kid, Node):
                walk(kid)
            out += kid.kids if isinstance(kid, Node) and id(kid) in gone else [kid]
        node.kids = out
    walk(root)


def _lines(root, step):
    """Each printed line becomes an element `line`: up to a <br>, or up to a line break of the source."""
    newline = step.get("at") == "newline"
    for node, _ in _fit(root, step["lines"]):
        out, now = [], []

        def close():
            if any((k if isinstance(k, str) else k.text()).strip() for k in now):
                made = Node("line")
                made.kids = list(now)
                out.append(made)
            else:
                out.extend(now)
            now.clear()
        for kid in node.kids:
            if isinstance(kid, str) and newline:
                for part in re.split("(\n)", kid):
                    now.append(part)
                    if part == "\n":
                        close()
            else:
                now.append(kid)
                if isinstance(kid, Node) and kid.tag == "br" and not newline:
                    close()
        close()
        node.kids = [k for k in out if k != ""]


def _name(root, step):
    """An element gets a new name, always or only when its text, white space folded, fits `re`."""
    rx = re.compile(step.get("re", ""))
    for node, _ in _fit(root, step["name"]):
        if rx.search(" ".join(node.text().split())):
            node.tag = step["as"]


def _take(node, n):
    """The first n characters inside an element, taken out of it."""
    taken = []
    while n and node.kids:
        kid = node.kids[0]
        size = len(kid if isinstance(kid, str) else kid.text())
        if size <= n:
            taken.append(node.kids.pop(0))
            n -= size
        elif isinstance(kid, str):
            taken.append(kid[:n])
            node.kids[0], n = kid[n:], 0
        else:
            part = Node(kid.tag, dict(kid.attrs))
            part.kids, n = _take(kid, n), 0
            taken.append(part)
    return taken


def _mark(root, step):
    """The beginning of an element that fits `re` ("Art. 1.") becomes an element of its own inside it."""
    rx = re.compile(r"\s*(?:" + step["re"] + ")")
    for node, _ in _fit(root, step["mark"]):
        m = rx.match(node.text())
        if m and m.group(0).strip():
            made = Node(step["as"])
            made.kids = _take(node, m.end())
            node.kids.insert(0, made)


def _group(root, step):
    """Each kid that starts something, with all that follows up to the next start, goes inside a new element."""
    sels = step["group"] if isinstance(step["group"], list) else [step["group"]]
    for node, chain in [f for sel in sels for f in _fit(root, sel)]:
        out, now = [], None
        if step.get("before"):
            now = Node(step["before"])
            out.append(now)
        for kid in node.kids:
            if isinstance(kid, Node):
                start = next((s for s in step["starts"] if matches(s["match"], (*chain, kid))), None)
                if start:
                    now = Node(start["as"])
                    out.append(now)
            (out if now is None else now.kids).append(kid)
        node.kids = out


def _raise(root, step):
    """The figures inside an element are written as raised figures: article 89¹ is not article 891."""
    for node, _ in _fit(root, step["raise"]):
        for n in node.every():
            n.kids = [k.translate(_HIGH) if isinstance(k, str) else k for k in n.kids]


_HIGH = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_FLAT = {ord("⁰¹²³⁴⁵⁶⁷⁸⁹"[i]): str(i) for i in range(10)}
STEPS = {"unwrap": (_unwrap, set()), "raise": (_raise, set()), "lines": (_lines, {"at"}), "name": (_name, {"re", "as"}), "mark": (_mark, {"re", "as"}),
         "group": (_group, {"starts", "before"})}
