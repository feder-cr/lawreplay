"""Hungary: the Nemzeti Jogszabálytár keeps each version of an act at the address of the act with a number after it
(.0, .1, .2 ...), and prints on each page the day of that version. The numbers are not always in the order of the days."""
import re
import urllib.error

from lawreplay.tree import parse

_AMENDMENT = re.compile(r"(?:Alaptörvény|Alaptörvényének) ([a-záéíóöőúüű]+) módosítása")
_ACT = re.compile(r"\b(\d{4})(?:: |\. évi )([IVXLC]+)\. törvény")


def _day(doc):
    said = [n.text().strip() for n in parse(doc.data, "html").every() if n.tag == "div" and n.attrs.get("class") == "hataly"]
    if len(said) != 1 or len(said[0].strip(".").split(".")) != 3:
        raise ValueError(f"{doc.url}: the page does not say the day of its version")
    return said[0].strip(".").replace(".", "-")


def _versions(act, fetch):
    """The numbered pages, up to the first number the site does not have. That number is asked again at every run."""
    n = 0
    while True:
        try:
            yield fetch(f"{act['id']}.{n}")
        except urllib.error.HTTPError as e:
            if e.code != 404:
                raise
            return
        except FileNotFoundError:
            if not fetch.offline:
                raise
            return
        n += 1


def documents(act, fetch):
    """One page to a day: of two pages of one day the one with the higher number counts."""
    of = {}
    for doc in _versions(act, fetch):
        of[_day(doc)] = doc
    if not of:
        raise ValueError(f"{act['id']}: no numbered version")
    last = max(of)
    of[last] = fetch(of[last].url, fresh=True)          # the last version can still change
    today = _day(fetch(act["id"], fresh=True))          # a number missing in the middle would end the list too early
    if today > last:
        raise ValueError(f"{act['id']}: the page of today is of {today}, the numbered versions end on {last}")
    for day in sorted(of):
        yield {"doc": of[day], "day": day}


def _named(note):
    """What a footnote says made the text: an amendment of the Fundamental Law, or an act, written "2012: XXXVI." or
    "2023. évi XLIX." by the publisher. A note that begins with "Lásd" (see) points to a decree and changes nothing."""
    if note.lstrip("0123456789").startswith("Lásd"):
        return []
    return [f"Magyarország Alaptörvényének {m} módosítása" for m in _AMENDMENT.findall(note)] + \
        [f"{year}. évi {number}. törvény" for year, number in _ACT.findall(note)]


def causes(reading):
    """The amending acts that the footnotes of a provision name. A provision that holds others gives only the notes
    called in its own text."""
    said = {n.attrs.get("id"): " ".join(n.text().split()) for n in reading.root.every()
            if n.tag == "div" and n.attrs.get("class") == "footnote"}
    own = {id(n) for n in reading.nodes.values()}

    def calls(node):
        for child in node.nodes():
            if id(child) not in own:
                if child.tag == "sup" and child.attrs.get("class") == "fnSup":
                    yield child.attrs.get("data-note-id")
                yield from calls(child)

    return {at: {name for i in calls(node) for name in _named(said.get(i, ""))} for at, node in reading.nodes.items()}
