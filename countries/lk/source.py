"""Sri Lanka: one PDF holds the revised edition. The titles of the articles stand in the margin, on lines of their own, and many
start a little higher than the first line of their article, up to two lines. Read from the top down they would go to the
article before. Before the PDF is read, each title is put right after the first line of its article and marked `margin`,
and the lines at the left edge of the text are marked `flush`, since they never begin a paragraph: nothing is added or dropped."""
import re
from xml.sax.saxutils import escape, quoteattr

from lawreplay import pdf

HEAD = re.compile(r"^\d*\W{0,3}(\d|l)[\dl]{0,2}\s?[A-Z]{0,3}\s*\.")      # also the printed slips "4lD." and "l28."
FOOT = re.compile(r"^\s*(\d{1,3}|\*)\s*-\s")                             # how a footnote of the publisher begins


def _at(line, name):
    return float(line.attrs[name])


def _titles(lines):
    end = next((_at(l, "y") for l in lines if _at(l, "size") <= 9 and _at(l, "x") < 135 and FOOT.match(l.text())), 9999)
    margin = sorted((l for l in lines if _at(l, "size") <= 9 and _at(l, "y") < end and "running" not in l.attrs
                     and len(l.text().strip()) < 40                  # a long line of small letters is a row of a schedule
                     and (85 <= _at(l, "x") <= 125 or 340 <= _at(l, "x") <= 390)), key=lambda l: _at(l, "y"))
    heads = sorted((l for l in lines if _at(l, "size") >= 10.5 and _at(l, "x") < 240 and HEAD.match(l.text())),
                   key=lambda l: _at(l, "y"))
    titles = []
    for line in margin:
        line.attrs["margin"] = "yes"
        near = titles and (_at(line, "y") - _at(titles[-1][-1], "y") <= 15 or not any(
            _at(titles[-1][0], "y") + 14 < _at(h, "y") <= _at(line, "y") + 16 for h in heads))
        if near and _at(line, "y") - _at(titles[-1][-1], "y") <= 30:
            titles[-1].append(line)
        else:
            titles.append([line])
    for title in titles:
        head = next((h for h in heads if _at(title[0], "y") - 14 <= _at(h, "y") <= _at(title[-1], "y") + 40), None)
        if head is not None:
            for line in title:
                lines.remove(line)
            after = lines.index(head) + 1
            lines[after:after] = title


def _flush(lines):
    """The lines at the left edge of the text go on with a paragraph, the first line of one is set in from it. The page
    number says which edge: the pages with the number on the left print further right."""
    head = next((l for l in lines if "running" in l.attrs and _at(l, "y") < 80), None)
    edge = 169 if head is not None and _at(head, "x") < 100 else 85
    for line in lines:
        if "margin" not in line.attrs and "running" not in line.attrs and _at(line, "size") >= 10 and abs(_at(line, "x") - edge) <= 8:
            line.attrs["flush"] = "yes"


def _xml(node):
    if isinstance(node, str):
        return escape(node)
    attrs = "".join(f" {k}={quoteattr(v)}" for k, v in node.attrs.items())
    return f"<{node.tag}{attrs}>{''.join(map(_xml, node.kids))}</{node.tag}>"


def _shape(data):
    root = pdf.parse(data, None, [])
    for page in root.kids:
        _titles(page.kids)
        if 23 <= int(page.attrs["n"]) <= 261:                # the schedules after are set otherwise
            _flush(page.kids)
    return _xml(root).encode("utf-8")


def documents(act, fetch):
    yield {"doc": fetch(act["url"], fresh=True, shape=_shape), "holds": "today"}
