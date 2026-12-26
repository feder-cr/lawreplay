"""Greece: after each revision the National Printing House prints the whole Constitution in one issue of the Government
Gazette. Each issue is the act on the day the revision took effect; the table lists them, oldest first.

The newest issue is asked again at every run, but it cannot tell of a later revision: the issue of a new one has to be
added to the table by a person.

In the text the gazette sets asterisks on what a revision changed, and says at the foot of the page which revision each
number of asterisks stands for: that is the cause of a change."""
import re

API = "https://api.et.gr/apiFEK/1/{}/pdf"
REVISED = "Ψήφισμα της {} Αναθεωρητικής Βουλής των Ελλήνων"


def documents(act, fetch):
    last = act["versions"][-1]
    for v in act["versions"]:
        yield {"doc": fetch(API.format(v["fek"]), fresh=v is last), "day": v["day"], "published": v["published"],
               "hint": [v["asterisks"], REVISED.format(v["resolution"])]}


def _own(node):
    """The text of an element without the elements that are provisions of their own, and without the foot notes."""
    if node.tag == "legend":
        return ""
    return "".join(k if isinstance(k, str) else "" if k.tag in ("part", "sec", "chap", "art") else _own(k) for k in node.kids)


def causes(reading, hint):
    """Only the asterisks of the revision that this issue follows: those of older ones were in the text already."""
    stars, resolution = hint
    return {at: {resolution} for at, node in reading.nodes.items()
            if any(len(m) == stars for m in re.findall(r"\*+", _own(node)))}
