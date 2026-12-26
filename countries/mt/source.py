"""Malta: legislation.mt keeps each act as it stood on a day, one PDF for each, and the page of the act lists those days
on its timeline. The list is asked again at every run; a dated PDF is not.

A margin note beside a provision names the Acts that changed it ("Amended by: XLIII.2020.2."): that is the cause of a
change. The index is the arrangement of articles printed in front of the newest PDF."""
import json
import re

from lawreplay.tree import parse

SITE = "https://legislation.mt/"
PROVISIONS = ("chp", "part", "art", "sched")
AMENDING = re.compile(r"\b([IVXL]+)\. ?(\d{4})\b|Proc\. No\. ([IVXL]+) of (\d{4})|L\.N\. ?(\d+) of (\d{4})")


def _versions(act, fetch):
    """(day, address) of each dated English version, oldest first, as the timeline of the act's page has them."""
    page = fetch(f"{act['id']}/eng", fresh=True).data.decode("utf-8")
    items = json.loads(re.search(r"var group1Data\s*=\s*(\[.*?\]);\s*\n", page, re.S).group(1))
    found = {m.group(1): i["uri"] for i in items if (m := re.fullmatch(r"eli/.+/(\d{8})/eng", i.get("uri") or ""))}
    return [(f"{d[:4]}-{d[4:6]}-{d[6:]}", f"{SITE}{found[d]}/pdf") for d in sorted(found)]


def documents(act, fetch):
    for day, url in _versions(act, fetch):
        yield {"doc": fetch(url), "day": day}


def _notes(node):
    """The margin notes of a provision, not those of the provisions inside it."""
    for kid in node.nodes():
        if kid.tag == "mnote":
            yield " ".join(kid.text().split())
        elif kid.tag not in PROVISIONS:
            yield from _notes(kid)


def causes(reading):
    out = {}
    for at, node in reading.nodes.items():
        said = " ".join(_notes(node))
        out[at] = {f"{a}.{y}" if a else f"Proc. No. {n} of {z}" if n else f"L.N. {ln} of {ly}"
                   for a, y, n, z, ln, ly in AMENDING.findall(said)}
    return out


def index(act, fetch):
    """The arrangement of articles in front of the newest version. It still lists the articles that a notice in the text
    says were renumbered: those have no place of their own any more."""
    url = _versions(act, fetch)[-1][1]
    lines = [" ".join(n.text().split()) for n in parse(fetch(url).data, "pdf").every()
             if n.tag == "line" and "running" not in n.attrs]
    start = next(i for i, x in enumerate(lines) if re.match(act["text_begins"], x))
    moved = {n for x in lines if (m := re.match(r"(\d+)\. and (\d+)\. were renumbered", x)) for n in m.groups()}
    out, chapter = [], None
    for x in lines[:start]:
        if m := re.fullmatch(r"CHAPTER ([IVX]+A?)", x):
            chapter = f"chp_{m.group(1)}"
            out.append(chapter)
        elif m := re.fullmatch(r"PART (\d+)", x):
            out.append(f"{chapter}__part_{m.group(1)}")
        elif m := re.fullmatch(r"Part ([IVXL]+A?) .* \d+[A-Z]?(-\d+[A-Z]?)?", x):     # an ordinary act lists its parts only
            out.append(f"part_{m.group(1)}")
        elif (m := re.match(r"(\d+[A-Z]{0,2})\. ?\D", x)) and m.group(1) not in moved:
            out.append(f"art_{m.group(1)}")
        elif m := re.match(r"(FIRST|SECOND|THIRD|FOURTH) SCHEDULE", x):
            out.append(f"sched_{('FIRST', 'SECOND', 'THIRD', 'FOURTH').index(m.group(1)) + 1}")
    return list(dict.fromkeys(out))
