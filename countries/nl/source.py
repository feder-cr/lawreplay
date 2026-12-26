"""Netherlands: the Basiswettenbestand keeps the whole act as it stood from each day it changed, and lists those days."""
from lawreplay.tree import parse, pick

REPO = "https://repository.officiele-overheidspublicaties.nl/bwb"
GAZETTE = "https://zoek.officielebekendmakingen.nl/{}.html"


def _xml(fetch, path):
    return parse(fetch(f"{REPO}/{path}", fresh=True).data, "xml")


def documents(act, fetch):
    bwb = act["same_as"][0]
    listed = [e for e in _xml(fetch, f"{bwb}/manifest.xml").nodes() if e.tag == "expression"]
    for e in sorted(listed, key=lambda e: e.attrs["label"]):
        if pick(e, "metadata/zichtdatum_eind") != "9999-12-31":      # a version the publisher has since replaced
            continue
        for item in (n for n in e.every() if n.tag == "item" and n.attrs.get("_deleted") == "false"):
            yield {"doc": fetch(f"{REPO}/{bwb}/{e.attrs['label']}/xml/{item.attrs['label']}"),
                   "day": pick(e, "metadata/datum_inwerkingtreding")}


def causes(reading):
    """Each part names the gazette issues its present wording comes from: the amending act, the official reprint, or both."""
    out = {}
    for at, node in reading.nodes.items():
        found = [p for b in node.nodes() if b.tag == "meta-data" for o in b.every() if o.tag == "oorspronkelijk" for p in o.nodes()]
        cited = {GAZETTE.format(p.attrs["urlidentifier"]) for p in found if p.attrs.get("urlidentifier")}
        out[at] = cited or ({node.attrs["bron"]} if node.attrs.get("bron") else set())
    return out


def index(act, fetch):
    """The articles in the history file of the act (WTI), apart from its texts. One with no day is only a tabled bill."""
    bwb = act["same_as"][0]
    days = (n for n in _xml(fetch, f"{bwb}/{bwb}.WTI").every() if n.tag == "datum" and n.attrs.get("waarde"))
    labels = dict.fromkeys(n.attrs.get("label", "") for n in days)
    return [f"art_{x.removeprefix('Artikel ').strip()}" for x in labels if x.startswith("Artikel ")]
