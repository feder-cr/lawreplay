"""Any source document becomes one kind of tree: elements with attributes, holding text and elements."""
import html.parser
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile

sys.setrecursionlimit(max(sys.getrecursionlimit(), 20000))          # pages nest deeper than programs do
_VOID = set("area base br col embed hr img input link meta param source track wbr".split())
# Elements whose end may be left out, and what ends them (HTML Standard, 13.1.2.4): start tag -> (closes, but not across)
_BLOCKS = set("address article aside blockquote center details div dl fieldset figure footer form h1 h2 h3 h4 h5 h6 header hr main nav ol p pre "
              "section table ul".split())
_ENDS = {"li": ({"li"}, {"ul", "ol", "menu"}), "dt": ({"dt", "dd"}, {"dl"}), "dd": ({"dt", "dd"}, {"dl"}), "option": ({"option"}, {"select"}),
         "td": ({"td", "th"}, {"table"}), "th": ({"td", "th"}, {"table"}), "tr": ({"tr"}, {"table"}),
         "tbody": ({"tbody", "thead", "tfoot"}, {"table"}), "tfoot": ({"tbody", "thead"}, {"table"}),
         **{b: ({"p"}, {"table", "td", "th", "li", "div", "button", "object"}) for b in _BLOCKS}}


class NotTheDocument(Exception):
    """A site answered, with something else: a notice, a page for robots, an error in good clothes."""


class Node:
    __slots__ = ("tag", "attrs", "kids")

    def __init__(self, tag, attrs=None):
        self.tag, self.attrs, self.kids = tag, attrs or {}, []

    def text(self):
        out, todo = [], [self]
        while todo:
            n = todo.pop()
            if isinstance(n, str):
                out.append(n)
            else:
                todo.extend(reversed(n.kids))
        return "".join(out)

    def nodes(self):
        return [k for k in self.kids if isinstance(k, Node)]

    def every(self):
        """This element and all those inside it, in reading order."""
        todo = [self]
        while todo:
            n = todo.pop()
            yield n
            todo.extend(reversed(n.nodes()))


def _local(name):
    return name.rsplit("}", 1)[-1]


def _xml(data):
    def conv(e):
        n = Node(_local(e.tag), {_local(k): v for k, v in e.attrib.items()})
        if e.text:
            n.kids.append(e.text)
        for c in e:
            if isinstance(c.tag, str):
                n.kids.append(conv(c))
            if c.tail:
                n.kids.append(c.tail)
        return n
    return conv(ET.fromstring(data))


class _Html(html.parser.HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("document")
        self.stack = [self.root]
        self.standard = False                       # in an old page, with no doctype, a table does not end a paragraph

    def handle_decl(self, decl):
        self.standard = self.standard or decl.lower().startswith("doctype")

    def handle_starttag(self, tag, attrs):
        closes, wall = _ENDS.get(tag, ((), ())) if tag != "table" or self.standard else ((), ())
        for i in range(len(self.stack) - 1, 0, -1) if closes else ():
            if self.stack[i].tag in closes:
                del self.stack[i:]
                break
            if self.stack[i].tag in wall:
                break
        n = Node(tag, {k: v or "" for k, v in attrs})
        self.stack[-1].kids.append(n)
        if tag not in _VOID:
            self.stack.append(n)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].kids.append(Node(tag, {k: v or "" for k, v in attrs}))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].kids.append(data)


# what a page calls one thing and means another (WHATWG Encoding)
_MEANS = {"iso-8859-1": "cp1252", "latin1": "cp1252", "us-ascii": "cp1252", "iso-8859-9": "cp1254", "gb2312": "gb18030", "gbk": "gb18030",
          "shift_jis": "cp932", "ks_c_5601-1987": "cp949", "euc-kr": "cp949", "iso-8859-8-i": "iso-8859-8", "tis-620": "cp874"}


def _decode(data, encoding=None):
    """The characters of a page or of a plain text. A byte that means nothing is an error, not a loss."""
    if not encoding:
        m = re.search(rb"<meta[^>]+charset\s*=\s*[\"']?\s*([\w-]+)", data[:8192], re.I)
        encoding = "utf-8-sig" if data[:3] == b"\xef\xbb\xbf" else "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else \
            m[1].decode().lower() if m else "utf-8"
    return data.decode(_MEANS.get(encoding, encoding))


def _html(data, encoding=None):
    p = _Html()
    p.feed(_decode(data, encoding))
    p.close()
    return p.root


def _text(data, encoding=None):
    root = Node("document")
    root.kids = [_decode(data, encoding).replace("\r\n", "\n")]
    return root


def _json(data):
    def conv(tag, v):
        if isinstance(v, dict) and "tag" in v and "children" in v:      # a tree already, written as JSON
            n = Node(v["tag"], {k: str(x) for k, x in (v.get("attr") or {}).items()})
            n.kids = [c if isinstance(c, str) else conv("item", c) for c in v["children"] or []]
            return n
        n = Node(tag)
        if isinstance(v, dict):
            n.kids = [conv(k, x) for k, x in v.items()]
        elif isinstance(v, list):
            n.kids = [conv("item", x) for x in v]
        elif v is not None and v != "":
            n.kids = [str(v)]
        return n
    return conv("json", json.loads(data))


LIGHT = re.compile(rb'\{"pdf":"([0-9a-f]{64})","bytes":(\d+),"lines":')


def light(doc, root):
    """What was read from a heavy PDF, to be kept in its place (SPEC.md, 2.6)."""
    def conv(n):
        return n if isinstance(n, str) else [n.tag, n.attrs, [conv(k) for k in n.kids]]
    return json.dumps({"pdf": doc.sha256, "bytes": doc.size, "lines": conv(root)}, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _again(n):
    if isinstance(n, str):
        return n
    out = Node(n[0], n[1])
    out.kids = [_again(k) for k in n[2]]
    return out


def parse(data, kind, encoding=None, **pdf_as):
    if kind == "pdf" and LIGHT.match(data):
        return _again(json.loads(data)["lines"])
    is_page = re.match(rb"\s*(<!doctype html|<html)", data[:200].lstrip(b"\xef\xbb\xbf"), re.I)
    if kind == "pdf" and b"%PDF-" not in data[:1024] or kind == "json" and is_page:
        raise NotTheDocument(f"it is not a {kind.upper()}: {data[:80]!r}")
    if kind == "pdf":
        from . import pdf                           # the only format that needs something installed
        return pdf.parse(data, **pdf_as)
    if kind in ("html", "text"):
        return {"html": _html, "text": _text}[kind](data, encoding)
    return {"xml": _xml, "json": _json}[kind](data)


def member(data, pattern):
    """The one file of a zip whose name matches."""
    z = zipfile.ZipFile(io.BytesIO(data))
    names = [n for n in z.namelist() if re.search(pattern, n)]
    if len(names) != 1:
        raise ValueError(f"{len(names)} files match {pattern!r} in the zip")
    return z.read(names[0])


# ---- selectors: `a/b` child, `a//b` descendant, `*` any, `[@x]`, `[@x=v]`, `[@x^=v]`, `[@x~=regex]`, `[.^=v]`, `[.~=regex]`

_STEP = re.compile(r"(//|/)?([^/\[\]]+)((?:\[[^\]]*\])*)")
_COND = re.compile(r"\[(@[\w:.-]+|\.)(?:(\^=|~=|=)([^\]]*))?\]")
_cache = {}


def _compile(sel):
    if sel not in _cache:
        steps, pos = [], 0
        while pos < len(sel):
            m = _STEP.match(sel, pos)
            if not m:
                raise ValueError(f"bad selector: {sel}")
            conds = _COND.findall(m[3])
            if m[3] and "".join(f"[{a}{o}{v}]" for a, o, v in conds) != m[3]:
                raise ValueError(f"bad condition in selector: {sel}")
            steps.append((m[1] or "//", m[2], conds))
            pos = m.end()
        _cache[sel] = steps
    return _cache[sel]


def _fits(node, tag, conds):
    if tag != "*" and tag != node.tag:
        return False
    for what, op, value in conds:
        got = " ".join(node.text().split()) if what == "." else node.attrs.get(what[1:])
        if got is None or (op == "=" and got != value) or (op == "^=" and not got.startswith(value)) \
                or (op == "~=" and not re.search(value, got)):
            return False
    return True


class Rules:
    """A list of rules that knows which of them can fit an element of a given name; the order is kept."""

    def __init__(self, rules):
        self.any, self.by_tag, self.rules = [], {}, list(rules)
        for i, r in enumerate(self.rules):
            tag = _compile(r["match"])[-1][1]
            (self.any if tag == "*" else self.by_tag.setdefault(tag, [])).append(i)

    def __iter__(self):
        return iter(self.rules)

    def fit(self, chain):
        """The rules that fit the last element of the chain, in order."""
        mine = self.by_tag.get(chain[-1].tag, ())
        for i in sorted([*mine, *self.any]) if self.any and mine else mine or self.any:
            if matches(self.rules[i]["match"], chain):
                yield self.rules[i]


def matches(sel, chain):
    """Does the last element of `chain` (root first) fit the selector?"""
    steps = _compile(sel)

    def back(i, j):
        joint, tag, conds = steps[i]
        if not _fits(chain[j], tag, conds):
            return False
        if i == 0:
            return True
        if joint == "/":
            return j > 0 and back(i - 1, j - 1)
        return any(back(i - 1, k) for k in range(j - 1, -1, -1))
    return back(len(steps) - 1, len(chain) - 1)


def pick(node, path):
    """Read a value near an element: `@x`, `child/@x`, `child//grandchild`, `.` for its own text."""
    if path == ".":
        return node.text()
    here = [node]
    for joint, tag, conds in _compile(path):
        if tag.startswith("@"):
            got = [n.attrs[tag[1:]] for n in here if tag[1:] in n.attrs]
            return got[0] if got else None
        if joint == "//" and here != [node]:
            pool = [d for n in here for k in n.nodes() for d in k.every()]
        else:
            pool = [k for n in here for k in n.nodes()]
        here = [n for n in pool if _fits(n, tag, conds)]
    return here[0].text() if here else None
