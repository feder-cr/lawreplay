"""The Constitution of Bermuda is one PDF. The numbers of the sections and the marks of the paragraphs stand in a column of
their own, so the lines are read from the top down. `shape` does two things a table cannot, and drops no letter:
- a mark and the line beside it can stand one point apart ("(b)" below its own words): the lines of one printed row are
  put from left to right;
- a note of the consolidation, "[Section 2 amended by ...]", can run over several lines: they go in one element `note`."""
from xml.sax.saxutils import escape, quoteattr

from lawreplay import pdf


def _text(node):
    return "".join(k if isinstance(k, str) else _text(k) for k in node.kids)


def _xml(node, attrs):
    inside = "".join(escape(k) if isinstance(k, str) else _xml(k, k.attrs) for k in node.kids)
    return f"<{node.tag}{''.join(f' {k}={quoteattr(v)}' for k, v in attrs.items())}>{inside}</{node.tag}>"


def _rows(lines):
    """The lines of a page as printed rows: what stands within two points of the first is beside it."""
    rows = []
    for line in lines:
        if rows and int(line.attrs["y"]) - int(rows[-1][0].attrs["y"]) <= 2 and "running" not in line.attrs:
            rows[-1].append(line)
        else:
            rows.append([line])
    return rows


def shape(data):
    pages = []
    for page in pdf.parse(data, columns=[]).kids:
        out, note, above = "", None, None
        for row in _rows(page.kids):
            y, head = int(row[0].attrs["y"]), "running" in row[0].attrs
            for i, line in enumerate(sorted(row, key=lambda line: int(line.attrs["x"]))):
                attrs = {k: v for k, v in line.attrs.items() if k != "gap"}
                if above is not None and not head:
                    attrs["gap"] = str(0 if i else y - above)          # points from the printed row above
                small, start = line.attrs["size"] in ("7", "8"), _text(line).lstrip().startswith("[")
                if note is not None and (not small or start):
                    out, note = out + f"<note>{note}</note>", None
                if small and (start or note is not None) and not _text(line).startswith("[Sections "):
                    note = (note or "") + _xml(line, attrs)
                else:
                    out += _xml(line, attrs)
            above = None if head else y                            # a running head starts no paragraph
        if note is not None:
            out += f"<note>{note}</note>"
        pages.append(f"<page n={quoteattr(page.attrs['n'])}>{out}</page>")
    return f"<document>{''.join(pages)}</document>".encode("utf-8")


def documents(act, fetch):
    yield {"doc": fetch(act["url"], fresh=True, shape=shape), "holds": "today"}
