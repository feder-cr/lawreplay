"""Canada: the Department of Justice keeps the consolidated acts as XML in its own repository, one commit per update."""
import json
import re

from lawreplay.tree import parse

API = "https://api.github.com/repos/justicecanada/laws-lois-xml/commits?path=eng/acts/%s&per_page=100"
RAW = "https://raw.githubusercontent.com/justicecanada/laws-lois-xml/%s/%s"


def _commits(act, fetch):
    """The commits that changed the file of the act, oldest first, without those the table leaves out."""
    listed = json.loads(fetch(API % act["file"], fresh=True).data)
    return [c["sha"] for c in reversed(listed) if not c["sha"].startswith(tuple(act.get("skip", ())))]


def _references(node):
    """The references to amending instruments under an element: historical notes and notices of repeal."""
    out = set()
    for n in node.every():
        if n.tag in ("HistoricalNoteSubItem", "Repealed"):
            said = " ".join(n.text().split()).strip("[] ;,.")
            out.add(re.sub(r"^Repealed, ", "", said))
    return out


def documents(act, fetch):
    before = None
    for sha in _commits(act, fetch):
        doc = fetch(RAW % (sha, "eng/acts/" + act["file"]))
        day = re.search(rb'lims:current-date="(\d{4}-\d{2}-\d{2})"', doc.data[:2000])[1].decode()
        yield {"doc": doc, "day": day, "hint": before}
        before = _references(parse(doc.data, "xml"))


def causes(reading, before=None):
    """The amending instruments that a provision cites and the version read before did not cite anywhere.

    The first version read says nothing: its notes list the whole history, not what made the text what it is. An item
    of a note that joins several references, or names the Revised Statutes, is old history that the publisher prints
    only once the provision is amended: it is not the cause of a change.
    """
    if before is None:
        return {}
    out = {}
    for at, node in reading.nodes.items():
        new = [i for i in _references(node) - before if ";" not in i and not i.startswith("R.S.")]
        out[at] = {m[0] for m in (re.match(r"\d{4}(-\d{2})*, c\. [^,]+|(SOR|SI)/\d{4}-\d+", i) for i in new) if m}
    return out


def index(act, fetch):
    """The sections in the French XML of the newest version: another file of the publisher."""
    newest = _commits(act, fetch)[-1]
    root = parse(fetch(RAW % (newest, "fra/lois/" + act["file"])).data, "xml")
    out = []

    def walk(node, chain):
        for kid in node.nodes():
            if kid.tag in ("AmendedText", "QuotedText", "RelatedOrNotInForce", "RecentAmendments", "HistoricalNote"):
                continue
            label = next((n for n in kid.nodes() if n.tag == "Label"), None)
            if kid.tag == "Section" and label is not None:
                number = " ".join(label.text().split()).replace(" \u00e0 ", " to ").replace(" et ", " and ")   # "94 to 99"
                out.append("sec_" + re.sub(r"[^\w.-]", "", number.replace(" ", "-")))
            walk(kid, chain)

    walk(root, [])
    return out
