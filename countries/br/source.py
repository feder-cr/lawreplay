"""Brazil: one JSON-LD answer per act, holding every version of every provision with its date and the act that made it.

The answer is put in another shape before it is read, and nothing of it is dropped: every string goes to the engine.
The markup inside a text (cross-references, `caput` in bold, paragraphs) becomes elements and its entities become the
characters they stand for. sources.jsonl keeps the hash and size of the answer as the publisher sent it.
"""
import json
import re

from lawreplay.tree import parse

API = "https://normas.leg.br/api/public/normas?urn={}&tipo_documento=maior-detalhe"


def _act(ref):
    """The act a version names: its URN:LEX when the publisher gives it, else the name the publisher gives."""
    if "@id" in ref:
        return re.split(r"[@!~]", ref["@id"].split("?urn=")[-1])[0]
    return ref["name"]


def _markup(node):
    if isinstance(node, str):
        return node
    return {"tag": node.tag, "attr": node.attrs, "children": [_markup(k) for k in node.kids]}


def _element(tag, value):
    attr, kids = {}, []
    if tag == "hasPart":                            # article, paragraph, chapter...: the table tells them apart
        attr["kind"] = value["legislationType"]["@id"].rsplit(":", 1)[-1]
    if tag == "workExample" and "legislationConsolidates" in value:
        attr["by"] = _act(value["legislationConsolidates"])
    if tag == "text":
        kids = [_markup(k) for k in parse(value.encode("utf-8"), "html").kids]
    elif isinstance(value, dict):
        # the order of keys means nothing in JSON, the order of reading does: a heading comes before what is under it
        items = sorted(value.items(), key=lambda item: item[0] == "hasPart")
        kids = [_element(k, x) for k, v in items for x in (v if isinstance(v, list) else [v])]
    elif value is not None:
        kids = [str(value)]
    return {"tag": tag, "attr": attr, "children": kids}


def _shape(answer):
    return json.dumps(_element("json", json.loads(answer)), ensure_ascii=False).encode("utf-8")


def documents(act, fetch):
    yield {"doc": fetch(API.format(act["id"]), fresh=True, shape=_shape), "holds": "history"}


def _parts(part):
    yield part
    kids = part.get("hasPart", [])
    for kid in kids if isinstance(kids, list) else [kids]:
        yield from _parts(kid)


def index(act, fetch):
    """The articles of the publisher's current text in HTML: a document compiled apart from the record of versions.

    That copy prints `55-A` where the record says `art55-1`, and knows nothing of the suffix that says which act
    inserted an article: the number is looked up among the record's names, and stays bare if the record lacks it.
    """
    answer = json.loads(fetch(API.format(act["id"])).data)
    copy = next(e["contentUrl"] for e in answer["encoding"] if e.get("version") == "Current" and e.get("inLanguage") == "pt")
    # the address in the answer gives 404: the same file is under /api/public/, like the rest of the service
    page = fetch(copy.replace("/api/binario/", "/api/public/binario/"), fresh=True).data
    names = {}
    for part in _parts(answer["hasPart"]):
        name = part["legislationIdentifier"].split("!")[-1]
        names.setdefault(name.split(",")[0], []).append(name.replace(",", ""))
    out = []
    for node in parse(page, "html").every():
        if node.tag not in ("p", "h1", "h2", "h3", "h4", "h5", "h6", "li"):
            continue
        m = re.match(r"Art\. ?(\d+) ?[º°o]?\.?(?:-([A-Z])\b)?", " ".join(node.text().split()))
        if m:
            number = f"art{m.group(1)}" + (f"-{ord(m.group(2)) - ord('A') + 1}" if m.group(2) else "")
            out += names.get(number, [number])
    return list(dict.fromkeys(out))
