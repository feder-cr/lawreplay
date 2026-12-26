"""Switzerland: Fedlex lists the consolidated versions of an act, each with its day, and one XML file per version."""
import json
import re
import urllib.parse

from lawreplay.tree import Node, parse

SPARQL = "https://fedlex.data.admin.ch/sparqlendpoint"
LIST = """PREFIX jolux: <http://data.legilux.public.lu/resource/ontology/jolux#>
SELECT ?day ?format ?file WHERE {
  ?v jolux:isMemberOf <%s> ; jolux:dateApplicability ?day ; jolux:isRealizedBy ?e .
  ?e jolux:language <http://publications.europa.eu/resource/authority/language/DEU> ; jolux:isEmbodiedBy ?m .
  ?m jolux:userFormat ?format ; jolux:isExemplifiedBy ?file .
} ORDER BY ?day ?file"""
MONTHS = {m: i for i, m in enumerate("Jan Feb Mär Apr Mai Jun Jul Aug Sep Okt Nov Dez".split(), 1)}
SINCE = re.compile(r"(?:in\s+Kraft|mit\s+Wirkung)\s+(?:seit|vom)\s+(\d{1,2})\.\s*(\w{3})\w*\.?\s*(\d{4})")


def _files(act, fetch, form):
    """{day: address} of the German files of one format, oldest first."""
    url = SPARQL + "?" + urllib.parse.urlencode({"query": LIST % act["id"]})
    answer = fetch(url, headers={"Accept": "application/sparql-results+json"}, fresh=True)
    rows = json.loads(answer.data)["results"]["bindings"]
    return {r["day"]["value"]: r["file"]["value"] for r in rows if r["format"]["value"].endswith(f"/user-format/{form}")}


def documents(act, fetch):
    files = _files(act, fetch, "xml")
    for day, url in files.items():
        yield {"doc": fetch(url), "day": day, "hint": min(files)}


def causes(reading, first):
    """The acts of the Official Compilation (AS) that the footnotes of each provision cite for a change.

    A note says: "Fassung gemäss ..., in Kraft seit 1. Jan. 2022 (AS 2021 663; ...)". Changes from before the
    first day of the record cannot be the cause of anything in it.
    """
    return {at: {uri for note in _notes(node) for uri in _cited(note, first)} for at, node in reading.nodes.items()}


def _notes(node, top=True):
    """The footnotes of a provision, without those of the provisions inside it."""
    for kid in node.nodes():
        if kid.tag == "authorialNote":
            yield kid
        elif kid.tag not in ("title", "chapter", "section", "article"):
            yield from _notes(kid, False)


def _cited(note, first):
    said = ""
    for part in _pieces(note):
        if isinstance(part, str):
            said += part
            continue
        dates = SINCE.findall(said)
        if dates and "/eli/oc/" in part.attrs.get("href", ""):
            d, month, year = dates[-1]
            if f"{year}-{MONTHS[month]:02}-{int(d):02}" >= first:
                yield part.attrs["href"]


def _pieces(node):
    """Text and links of a note, in reading order."""
    for kid in node.kids:
        if isinstance(kid, Node) and kid.tag != "ref":
            yield from _pieces(kid)
        else:
            yield kid


def index(act, fetch):
    """The articles, transitional provisions and annexes in the HTML page of the newest version: another file."""
    page = parse(fetch(list(_files(act, fetch, "html").values())[-1]).data, "html")
    out = []
    for n in page.every():
        name = n.attrs.get("id", "")
        subject_index = " ".join(n.text().split()).startswith("Sachverzeichnis")
        if n.tag == "article" or n.tag == "section" and re.fullmatch(r"(disp_u|annex_)\d+", name) and not subject_index:
            out.append(name)
    return out
