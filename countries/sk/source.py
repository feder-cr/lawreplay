"""Slovakia: Slov-Lex keeps one page for each day from which an act reads differently, and lists those days."""
from urllib.parse import urljoin

from lawreplay.tree import parse

SITE = "https://static.slov-lex.sk/static"
NOT_AN_ARTICLE = ("bod", "odsek", "pismeno", "citat")       # in the contents, what an article quotes sits under these


def _versions(act, fetch):
    """The list page of the act: for each day, its page and the amending acts the publisher names."""
    base = act["id"]
    rows = [n for n in parse(fetch(base, fresh=True).data, "html").every() if n.tag == "tr" and n.attrs.get("data-ucinnostod")]
    for row in sorted(rows, key=lambda r: r.attrs["data-ucinnostod"]):
        cells = [c for c in row.nodes() if c.tag == "td"]
        by = {urljoin(base, a.attrs["href"]).rsplit("/", 1)[0] + "/" for a in cells[-1].every() if a.tag == "a"}
        yield row.attrs["data-ucinnostod"], f"{SITE}{row.attrs['data-iri']}.html", sorted(by)


def documents(act, fetch):
    for day, url, by in _versions(act, fetch):
        yield {"doc": fetch(url), "day": day, "by": by}


def index(act, fetch):
    """The articles in the table of contents of the print page of the latest version."""
    url = list(_versions(act, fetch))[-1][1]
    page = parse(fetch(url.removesuffix(".html") + ".print.html", fresh=True).data, "html")
    contents = next(n for n in page.every() if n.tag == "div" and n.attrs.get("class") == "obsah")
    out = []

    def walk(node):
        for child in node.nodes():
            kind = child.attrs.get("class", "").split(" ")[0]
            if kind in NOT_AN_ARTICLE:
                continue
            link = next((a for a in child.every() if a.tag == "a"), None)
            if kind == "paragraf":
                out.append("sec_" + link.attrs["href"].removeprefix("#paragraf-"))
            elif kind == "ustavnyclanok":
                out.append("art_" + link.attrs["href"].removeprefix("#ustavnyclanok-"))
            walk(child)

    walk(contents)
    return out
