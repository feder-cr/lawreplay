"""European Union: the Publications Office keeps every consolidated version of a Treaty under its own CELEX number
(02016M/TXT-20250315: the day at the end is the day of the version). Cellar's SPARQL service lists them with their XHTML,
so a new one is found by itself. An act without `series` is one document at one address."""
import csv
import io
import urllib.parse

SPARQL = "https://publications.europa.eu/webapi/rdf/sparql?format=text%2Fcsv&query="
LIST = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT DISTINCT ?celex ?item WHERE {
 VALUES ?b {%s}
 VALUES ?rel {cdm:act_consolidated_consolidates_resource_legal cdm:act_consolidated_based_on_resource_legal}
 ?base cdm:resource_legal_id_celex ?b .
 ?w ?rel ?base ; cdm:resource_legal_id_celex ?celex .
 FILTER(STRSTARTS(STR(?celex), "%s"))
 OPTIONAL {
  ?e cdm:expression_belongs_to_work ?w ; cdm:expression_uses_language <http://publications.europa.eu/resource/authority/language/ENG> .
  ?m cdm:manifestation_manifests_expression ?e ; cdm:manifestation_type ?t .
  FILTER(STR(?t) = "xhtml")
  ?item cdm:item_belongs_to_manifestation ?m .
 }
}"""


def versions(act, fetch):
    """{day: addresses of the English XHTML} of every consolidation that Cellar lists now; one without XHTML has none."""
    bases = " ".join(f'"{c}"^^<http://www.w3.org/2001/XMLSchema#string>' for c in act["consolidates"])
    answer = fetch(SPARQL + urllib.parse.quote(LIST % (bases, act["series"]), safe=""), fresh=True).data.decode("utf-8")
    found = {}
    for row in csv.DictReader(io.StringIO(answer)):
        day = row["celex"].removeprefix(act["series"])
        items = found.setdefault(f"{day[:4]}-{day[4:6]}-{day[6:8]}", set())
        items.update([row["item"]] if row["item"] else [])
    if not found:
        raise ValueError(f"Cellar lists no consolidation of {act['series']}: {answer[:200]!r}")
    return found


def documents(act, fetch):
    if "series" not in act:
        yield {"doc": fetch(act["url"], fresh=True), "holds": "today"}
        return
    for day, items in sorted(versions(act, fetch).items()):
        if len(items) > 1:
            raise ValueError(f"the consolidation of {day} is in {len(items)} XHTML files, one was expected: {sorted(items)}")
        for url in items:
            yield {"doc": fetch(url), "day": day}
