"""Armenia: ARLIS keeps one page for each edition of an act, and every one of them lists the others.

The page of the act as adopted has the history of its changes: each amending act next to the edition it made (the
"official incorporation"). The documents are the print views of the editions: the act under its data sheet, without
the site around it. The data sheet says from which day the edition is in force, which is the day of the document.
"""
import re

from lawreplay.tree import parse

SITE = "https://www.arlis.am/hy/acts/"


def _classes(node):
    return node.attrs.get("class", "").split()


def _editions(act, fetch, fresh=True):
    """The number of the page of each edition with the acts that made it, newest first. The first one has none."""
    page = parse(fetch(act["id"], fresh=fresh).data, "html")
    history = next(n for n in page.every() if "act-changes-history" in _classes(n))     # the second one is what this act amends
    made_by = {}
    for couple in (n for n in history.every() if "act-changes-history__couple" in _classes(n)):
        amending, edition = [n.attrs["href"].rsplit("/", 1)[-1] for n in couple.every() if n.tag == "a"]
        made_by.setdefault(edition, []).append(SITE + amending)
    return [*made_by.items(), (act["id"].removeprefix(SITE), [])]


def _since(doc):
    """The first day of an edition, as its data sheet says it: `Կարգավիճակ Գործում է (14.11.2024-...`."""
    sheet = next(n for n in parse(doc.data, "html").every() if "act-info" in _classes(n))
    m = re.search(r"Կարգավիճակ[^()]*\((\d\d)\.(\d\d)\.(\d{4})-", " ".join(sheet.text().split()))
    if not m:
        raise ValueError(f"no first day of validity in {doc.url}")
    return f"{m[3]}-{m[2]}-{m[1]}"


def documents(act, fetch):
    found = []
    for i, (number, by) in enumerate(_editions(act, fetch)):
        doc = fetch(f"{SITE}{number}/print/act", fresh=i == 0)      # the newest edition can still get notes
        found.append((_since(doc), doc, by))
    for day, doc, by in sorted(found, key=lambda f: f[0]):
        yield {"doc": doc, "day": day, "by": by or None}


def index(act, fetch):
    """The articles and chapters of the newest edition as its own page on the site prints them, not the print view."""
    newest = _editions(act, fetch, fresh=False)[0][0]
    page = parse(fetch(SITE + newest, fresh=True).data, "html")
    body = next(n for n in page.every() if "act-block__section" in _classes(n))
    out = []
    for n in body.every():
        if n.tag != "p":
            continue
        s = " ".join(n.text().split())
        if m := re.match(r"Հոդված (\d+(\.\d+)*)\.", s):
            out.append(f"art_{m[1]}")
        elif m := re.match(r"Գ ?Լ ?ՈՒ ?Խ ?(\d+)$", s):
            out.append(f"chp_{m[1]}")
    return list(dict.fromkeys(out))
