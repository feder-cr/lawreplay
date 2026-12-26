"""Liechtenstein: Lilex keeps one HTML page of the whole act for each consolidated version, and lists the versions.

The act's page has the list of versions with their first days. Its "LGBl/Materialien" page has the chronology: for each
version, the Landesgesetzblatt numbers that made it and the days on which they were published.
"""
import re

from lawreplay.scout import plain
from lawreplay.tree import parse

SITE = "https://www.gesetze.li"
CHANGED = re.compile(r"(?:geändert|eingefügt|aufgehoben|berichtigt)\s+durch")
# an article as the PDF prints it: at the start of a line, or after a crosshead on the same line and before "a)" or "1)"
ARTICLE = re.compile(r"(?m)(^)?Art\.\s*(\d+)(bis|ter|quater|quinquies|sexies|[a-z](?![a-zäöü)]))?(?:\s+bis\s+Art\.\s*(\d+))?(?(1)|(?=$| a\) | 1\) ))")
# the elements the table wraps around what is a provision of its own, inside another one
INNER = {"chapter", "section", "subsection", "subsubsection", "crosshead"}


def _iso(day):
    d, m, y = day.split(".")
    return f"{y}-{m}-{d}"


def _versions(act, fetch):
    """[(first day, version number)] of the list on the act's page, oldest first."""
    page = parse(fetch(f"{SITE}/konso/{act['number']}", fresh=True).data, "html")
    found = []
    for n in page.every():
        if n.tag == "option" and n.attrs.get("value", "").isdigit():
            day = re.match(r"\s*(\d\d\.\d\d\.\d{4})", n.text())
            found.append((_iso(day.group(1)), int(n.attrs["value"])))
    return sorted(found)


def _chronology(act, fetch, newest):
    """{version number: the day its Landesgesetzblatt issues were published, when they all were on one day}."""
    url = f"{SITE}/konso/{act['number']}/meta?version={newest}&search_text=&search_loc=&lrnr=&lgblid_von=&observe_date="
    page = parse(fetch(url, fresh=True).data, "html")
    out = {}
    for row in (n for n in page.every() if n.tag == "tr"):
        cells = [c for c in row.nodes() if c.tag == "td"]
        if len(cells) < 4:
            continue
        version = [a for a in cells[0].every() if a.tag == "a" and "?version=" in a.attrs.get("href", "")]
        if version:
            number = int(version[0].attrs["href"].rsplit("=", 1)[1])
            out.setdefault(number, set()).update(_iso(d) for d in re.findall(r"\d\d\.\d\d\.\d{4}", cells[3].text()))
    return {v: days.pop() for v, days in out.items() if len(days) == 1}


def documents(act, fetch):
    versions = _versions(act, fetch)
    newest = max(versions)[1]
    chronology = _chronology(act, fetch, newest)
    for i, (day, version) in enumerate(versions):
        url = f"{SITE}/konso/html/{act['number']}?version={version}"
        out = {"doc": fetch(url, fresh=version == newest), "day": day}
        # the first version is a consolidation: what it holds was not all published that day
        if i and version in chronology:
            out["published"] = chronology[version]
        yield out


def causes(reading):
    """The Landesgesetzblatt issues that the footnotes of each provision cite for a change to it.

    A footnote reads "Art. 7 Abs. 2 abgeändert durch LGBl. 2003 Nr. 186." and hangs from a mark inside the provision.
    Footnotes that only point to an interpretation or a day of entry into force change no words.
    """
    notes = {}
    for node in reading.root.every():
        if node.tag == "div" and node.attrs.get("class") == "fntext" and CHANGED.search(node.text()):
            mark = next(a.attrs["name"] for a in node.nodes() if a.tag == "a" and a.attrs.get("name", "").startswith("fn"))
            notes["fr" + mark[2:]] = {SITE + a.attrs["href"] for a in node.nodes()
                                      if a.tag == "a" and a.attrs.get("href", "").startswith("/chrono/")}
    return {at: {uri for a in _marks(node) for uri in notes.get(a, ())} for at, node in reading.nodes.items()}


def _marks(node, top=True):
    """The footnote marks of a provision, without those of the provisions inside it."""
    for kid in node.nodes():
        if kid.tag == "a" and kid.attrs.get("name", "").startswith("fr"):
            yield kid.attrs["name"]
        elif kid.tag not in INNER and not (kid.tag == "div" and kid.attrs.get("class") == "art"):
            yield from _marks(kid, False)


def index(act, fetch):
    """The articles as the PDF of the newest version prints them: the publisher's other rendering of the act.

    The PDF prints a footnote mark straight after a number ("Art. 8379" is article 83 with mark 79), so a number is read
    as the one that comes next after the last article found, or as the last one with a suffix.
    """
    version = max(_versions(act, fetch))[1]
    _, text = plain(fetch(f"{SITE}/konso/pdf/{act['number']}?version={version}", fresh=True).data)
    if text is None:                                                     # no pdftotext on this machine
        return None
    out, last = [], 0
    for _, digits, suffix, to in ARTICLE.findall(text):
        for n in (last + 1, last + 2, last) if suffix else (last + 1, last + 2):
            if digits.startswith(str(n)):
                # the end of a range carries a mark too: it is the shortest beginning that lies after its start
                end = next(int(to[:i]) for i in range(1, len(to) + 1) if int(to[:i]) > n) if to else None
                out.append(f"art_{n}{suffix}" + (f"-bis-Art.-{end}" if end else ""))
                last = end or n
                break
    return out
