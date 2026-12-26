"""Denmark: Retsinformation gives in XML each act as announced and each later consolidation of it (lovbekendtgørelse,
LBK), a whole text on its day. The table lists them for each act, oldest first, with the day of each one and why."""
import re

from lawreplay.text import line
from lawreplay.tree import parse, pick

SITE = "https://www.retsinformation.dk/eli/lta/"
ACT = r"[Ll]ov\s+nr\.\s+(\d+)\s+af\s+(\d+\.\s+\w+\s+\d{4})"
# "§ 1, stk. 1-5" is section 1: what follows stk., nr. or pkt. counts parts of a section
PARTS = re.compile(r",?\s*(?:stk|nr|pkt)\.\s*\d+(?:\s*(?:-|,|og)\s*\d+)*")
ONE = r"\d+(?:\s[a-z](?![a-zæøå]))?"
SECTIONS = re.compile(rf"§§?\s*({ONE}(?:\s*(?:-|,|og)\s*{ONE})*)")


def documents(act, fetch):
    last = act["versions"][-1]
    for i, version in enumerate(act["versions"]):
        doc = fetch(f"{SITE}{version['lta']}/xml", fresh=version is last)
        meta = next(n for n in parse(doc.data, "xml").nodes() if n.tag == "Meta")
        if version is last and (pick(meta, "Status") != "Valid" or any(n.tag == "Change" for n in meta.nodes())):
            raise ValueError(f"{doc.url}: the publisher names a later act or consolidation; it has to be added to the table")
        yield {"doc": doc, "day": version["day"],
               "published": pick(meta, "StartDate") if pick(meta, "DocumentType").startswith("LBK") else None,
               **({"hint": "first"} if i == 0 else {})}


def _name(number, day):
    return f"lov nr. {number} af {line(day)}"


def _slug(number):
    return re.sub(r"\s+", "-", line(number))


def causes(reading, hint=None):
    """A consolidation says at its start which amending acts it takes in since the one before, and prints at its end
    the commencement of each, with a footnote of the ministry that lists the provisions the act changed."""
    if hint == "first":             # no text before it: nothing in it is a change that the record saw
        return {}
    nodes = list(reading.root.every())
    intro = " ".join(line(n.text()) for n in nodes if n.tag == "Indledning")
    taken = {_name(*m) for m in re.findall(ACT, intro.partition("der følger af")[2])}
    at = {id(node): name for name, node in reading.nodes.items()}
    sections = [name for name in reading.nodes if name.startswith("sec_")]
    out = {}
    for part in (n for n in nodes if n.tag == "Ikraft"):
        head = next(n for n in part.nodes() if n.tag == "intro")
        found = re.match(ACT, line(head.text()))
        if not found or _name(*found.groups()) not in taken:
            continue
        name = _name(*found.groups())
        out.setdefault(at[id(part)], set()).add(name)
        notes = [line(n.text()) for n in head.every() if n.tag == "Exitus"]
        said = next((x for x in notes if "Lovændringen vedrører" in x), "")
        said = PARTS.sub("", said)
        for got in SECTIONS.findall(said):
            for piece in re.split(r",|\bog\b", got):
                first, _, end = piece.partition("-")
                if not first.strip():
                    continue
                first, end = f"sec_{_slug(first)}", f"sec_{_slug(end or first)}"
                if first in sections and end in sections:
                    for s in sections[sections.index(first):sections.index(end) + 1]:
                        out.setdefault(s, set()).add(name)
                else:               # a provision the act repealed is not here any more
                    out.setdefault(first, set()).add(name)
        for chapter in re.findall(rf"kapitel\s+({ONE})", said):
            out.setdefault(f"chp_{_slug(chapter)}", set()).add(name)
    return out


def index(act, fetch):
    """The chapters and sections in the PDF of the newest text: another file of the publisher."""
    pages = parse(fetch(f"{SITE}{act['versions'][-1]['lta']}/pdf").data, "pdf")
    out = []
    for printed in (line(n.text()) for n in pages.every() if n.tag == "line"):
        if re.match(ACT, printed):                  # the commencement of the amending acts begins: their own "§"
            break
        if m := re.match(rf"§\s*({ONE})\.(?:\s+(?=[A-ZÆØÅ(§]|Stk)|$)", printed):
            out.append(f"sec_{_slug(m.group(1))}")
        elif m := re.fullmatch(r"Kapitel\s+(\d+)", printed):
            out.append(f"chp_{m.group(1)}")
    return list(dict.fromkeys(out))
