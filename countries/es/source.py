"""Spain: one document per act, holding every version of every article with its date and the act that made it."""
import re

from lawreplay.text import line
from lawreplay.tree import parse, pick

API = "https://www.boe.es/datosabiertos/api/legislacion-consolidada/id/{}/texto"


def documents(act, fetch):
    yield {"doc": fetch(API.format(act["same_as"][0]), headers={"Accept": "application/xml"}, fresh=True), "holds": "history"}


def index(act, fetch):
    """The list of blocks, a separate document of the same service."""
    root = parse(fetch(API.format(act["same_as"][0]) + "/indice", headers={"Accept": "application/xml"}, fresh=True).data, "xml")
    out = []
    for n in root.every():
        if n.tag == "bloque":
            name, title = pick(n, "id"), line(pick(n, "titulo") or "")
            m = re.match(r"Art[ií]culo ([^.]+)", title)
            out.append(f"art_{re.sub(r' +', '-', m.group(1).strip())}" if m else name)
    return out
