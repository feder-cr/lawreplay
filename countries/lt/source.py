"""Lithuania: the register of legal acts as open data (data.gov.lt, dataset 2613). One record for each consolidated
version of an act, with its whole text. The days of a version are in its first line; the version as adopted has no such
line, and its day is the day of entry into force in the record of the act."""
import json
import re

from lawreplay.text import line

API = "https://get.data.gov.lt/datasets/gov/lrsk/teises_aktai/{}/:format/json?dokumento_id=%22{}%22"
PERIOD = re.compile(r"\s*Suvestinė redakcija nuo (\d{4}-\d\d-\d\d)( iki \d{4}-\d\d-\d\d)?")
# the act given a new wording as a whole, named at the top of every version of that wording
WHOLE = re.compile(r"\nNauja redakcija nuo (\d{4}-\d\d-\d\d):\s*\n\s*([^\n]+)")


def cite(note):
    """The amending act a note names: its number, or else its code in the register (a notice has no number)."""
    m = re.match(r"Nr\. ([^,]+), ", note) or re.search(r"i\. k\. (\S+)", note)
    return m.group(1) if m else note


def rows(doc):
    answer = json.loads(doc.data)
    if "_page" in answer and len(answer["_data"]) >= 100:
        raise ValueError(f"more than one page of answers: {doc.url}")
    return answer["_data"]


def documents(act, fetch):
    key = act["same_as"][0]
    entry = rows(fetch(API.format("Dokumentas", key) + "&select(isigalioja)", fresh=True))[0]["isigalioja"]
    base = API.format("Suvestine", key)
    listed = rows(fetch(base + "&select(suvestines_id)&limit(100)", fresh=True))
    versions = []
    for r in listed:
        url = f"{base}&suvestines_id=%22{r['suvestines_id']}%22&select(dokumento_id,suvestines_id,nuoroda,tekstas_lt)"
        doc = fetch(url)
        text = rows(doc)[0]["tekstas_lt"]
        period = PERIOD.match(text)
        if period and not period.group(2):          # the last version has no end day yet: it can still change
            doc = fetch(url, fresh=True)
            text = rows(doc)[0]["tekstas_lt"]
            period = PERIOD.match(text)
        day = period.group(1) if period else entry
        whole = WHOLE.search(text.replace("\r\n", "\n"))
        new = [cite(line(whole.group(2)))] if whole and whole.group(1) == day else None
        versions.append({"doc": doc, "day": day, "by": new, "hint": new})
    days = [v["day"] for v in versions]
    if len(set(days)) != len(days):
        raise ValueError(f"two versions of {key} begin on the same day: {sorted(days)}")
    yield from sorted(versions, key=lambda v: v["day"])


def causes(reading, whole=()):
    """The acts that the register's notes under a provision name. In the first version of a new wording of the whole
    act, also the act that gave that wording (`whole`)."""
    provisions = {id(node) for node in reading.nodes.values()}
    out = {}
    for at, node in reading.nodes.items():
        cited, todo = set(whole), [node]
        while todo:
            n = todo.pop()
            if n.tag == "noteref":
                cited.add(cite(line(n.text())))
            todo += [k for k in n.nodes() if id(k) not in provisions]
        if cited:
            out[at] = sorted(cited)
    return out
