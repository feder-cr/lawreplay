"""Uzbekistan: lex.uz keeps one page of an act for each day it changed (`?ONDATE=DD.MM.YYYY`, the day the edition takes
effect) and lists those days in a menu of the page. Under a changed part it names the act that changed it, with a link."""
import re

from lawreplay.arrange import document
from lawreplay.tree import parse

SITE = "https://lex.uz"
NUMBER = r"[0-9]+[⁰¹²³⁴⁵⁶⁷⁸⁹]*"


def _editions(page):
    """[(day, as the site writes it, whether this page shows it)], oldest first."""
    menu = next(n for n in parse(page.data, "html").every() if n.attrs.get("id") == "lx_var_t")
    out = []
    for item in menu.nodes():
        written = item.text().strip()
        d, m, y = written.split(".")
        out.append((f"{y}-{m}-{d}", written, "lx_date_selected" in item.attrs.get("class", "").split()))
    return sorted(out)


def documents(act, fetch):
    today = fetch(act["id"], fresh=True)
    for day, written, shown in _editions(today):
        yield {"doc": today if shown else fetch(f"{act['id']}?ONDATE={written}"), "day": day}


def causes(reading):
    """The acts that the notes under each part name. One note can stand for several articles ("19¹ va 19²-moddalar")."""
    out, order = {}, list(reading.nodes)
    for at, node in reading.nodes.items():
        for note in (n for n in node.every() if n.attrs.get("class", "").startswith("CHANGES_ORIGINS")):
            links = (a.attrs.get("href", "") for a in note.every() if a.tag == "a")
            # /docs/-N and /docs/N are one act in two alphabets
            named = {f"{SITE}/docs/-{m[1]}" for h in links if (m := re.match(r"/docs/-?(\d+)", h))}
            several = re.match(rf"\(\s*({NUMBER})\s*(va|—|–)\s*({NUMBER})\s*-\s*moddalar", " ".join(note.text().split()))
            those = [at]
            if several:
                ends = [f"art_{several[1]}", f"art_{several[3]}"]
                those = ends if several[2] == "va" else order[order.index(ends[0]):order.index(ends[1]) + 1]
            for one in those:
                out.setdefault(one, set()).update(named)
    return out


def index(act, fetch):
    """The articles of the Russian text of the act, which the site keeps as a page of its own."""
    page = document(fetch(act["russian"], fresh=True).data, {"format": "html", "arrange": [{"raise": "sup"}]})       # article 14¹ is not article 141
    body = next(n for n in page.every() if n.attrs.get("id") == "divCont")
    out = []
    for n in body.nodes():
        if not n.attrs.get("class", "").startswith("CLAUSE_DEFAULT"):
            continue
        said = "".join(k.text() for k in n.nodes() if k.attrs.get("class") != "lx_elem2")
        m = re.match(r"\s*Статья\s+(\d+[⁰¹²³⁴⁵⁶⁷⁸⁹]*)\s*\.", said)
        if not m:
            raise ValueError(f"an article heading of {act['russian']} is not read: {said[:60]!r}")
        out.append(f"art_{m[1]}")
    return out
