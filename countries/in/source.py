"""India: one PDF holds today's text. It writes three lines out of their place, and most pages of its First Schedule, a table
of names and territories, one column after the other. Before the PDF is read, those lines are put where they stand on the
page: nothing is added or dropped. The rest comes in the order of the PDF."""
import re
from xml.sax.saxutils import escape, quoteattr

from lawreplay import pdf

NOTE = re.compile("^(\\d{1,2}\\s*\\.|\\d{1,2} [A-Z]|\uf02a)")              # how a footnote of the publisher begins
ENTRY = re.compile(r"^\W*\d+\.|^\W*\*|^Name ")                              # how a row of the table begins


def _at(line, name):
    return int(line.attrs[name])


def _said(line):
    return " ".join(line.text().split())


def _strays(lines):
    """A line written first that stands lower than the one written after it."""
    for i in (0, 1):
        if i + 1 < len(lines) and _at(lines[i], "y") > _at(lines[i + 1], "y") + 8:
            stray = lines.pop(i)
            lines.insert(next((k for k, l in enumerate(lines) if _at(l, "y") > _at(stray, "y")), len(lines)), stray)


def _rows(lines):
    """A page of the table, row by row: the name, then what it covers. Each column keeps the order of the PDF."""
    head = next((i for i, l in enumerate(lines) if re.match(r"Name\s+Territories$", _said(l))), None)
    if head is None:
        return
    end = next((i for i, l in enumerate(lines) if i > head and _at(l, "x") <= 50 and float(l.attrs["size"]) <= 8.5
                and NOTE.match(_said(l))), len(lines))
    table = lines[head + 1:end]
    starts = sorted({_at(l, "y") for l in table
                     if (_at(l, "x") < 100 and ENTRY.match(_said(l))) or "THE UNION TERRITORIES" in _said(l)})
    lines[head + 1:end] = sorted(table, key=lambda l: (sum(y <= _at(l, "y") + 2 for y in starts), _at(l, "x") >= 100))


def _marks(lines):
    """A raised number that begins a line stands before it: then "31D." reads as 31D, not as 731D. A space after a raised
    mark belongs to the text, not to the mark."""
    out = []
    for line in lines:
        for i, kid in reversed(list(enumerate(line.kids))):
            if not isinstance(kid, str) and kid.text() != kid.text().rstrip():
                line.kids.insert(i + 1, " ")
                kid.kids = [kid.text().rstrip()]
        if not isinstance(line.kids[0], str) and line.kids[0].text().isdigit():
            out.append(line.kids.pop(0))
        out.append(line)
    lines[:] = out


def _xml(node):
    if isinstance(node, str):
        return escape(node)
    attrs = "".join(f" {k}={quoteattr(v)}" for k, v in node.attrs.items())
    return f"<{node.tag}{attrs}>{''.join(map(_xml, node.kids))}</{node.tag}>"


def _shape(data):
    root = pdf.parse(data, 0.1)                     # the PDF forgets many spaces ("asthe")
    for page in root.kids:
        _strays(page.kids)
        _rows(page.kids)
        _marks(page.kids)
    return _xml(root).encode("utf-8")


def documents(act, fetch):
    yield {"doc": fetch(act["url"], fresh=True, shape=_shape), "holds": "today"}
