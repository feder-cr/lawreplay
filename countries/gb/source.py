"""United Kingdom: one document per day on which the act changed; notes say which act made each change."""
import time

from lawreplay.tree import parse


def documents(act, fetch):
    base = act["id"].replace("http://www.legislation.gov.uk/id/", "https://www.legislation.gov.uk/")
    now = parse(fetch(f"{base}/data.xml", fresh=True).data, "xml")
    days = {n.attrs["title"] for n in now.every() if n.tag == "link" and n.attrs.get("rel", "").endswith("/hasVersion")}
    yield {"doc": fetch(f"{base}/enacted/data.xml"), "day": act["enacted"]}
    for day in sorted(d for d in days if d[:1].isdigit()):
        yield {"doc": fetch(f"{base}/{day}/data.xml"), "day": day}


def causes(reading):
    """The acts cited by the notes on amendments (type F) and on coming into force (type I) of each provision."""
    notes = {}
    for node in reading.root.every():
        if node.tag == "Commentary" and node.attrs.get("Type") in ("F", "I"):
            notes[node.attrs["id"]] = {n.attrs["URI"] for n in node.every() if n.tag == "Citation" and "URI" in n.attrs}
    return {at: {uri for n in node.every() for k in ("Ref", "CommentaryRef") if k in n.attrs for uri in notes.get(n.attrs[k], ())}
            for at, node in reading.nodes.items()}


def index(act, fetch):
    """The table of contents, a separate document; items with an end date are no longer in force."""
    base = act["id"].replace("http://www.legislation.gov.uk/id/", "https://www.legislation.gov.uk/")
    out = []
    for n in parse(fetch(f"{base}/contents/data.xml", fresh=True).data, "xml").every():
        ref = n.attrs.get("ContentRef", "")
        if n.tag in ("ContentsItem", "ContentsSchedule") and not n.attrs.get("RestrictEndDate", "9") < time.strftime("%Y-%m-%d"):
            kind, _, num = ref.partition("-")
            if kind in ("section", "schedule") and num and "-" not in num:
                out.append({"section": "sec", "schedule": "schedule"}[kind] + "_" + num)
    return out
