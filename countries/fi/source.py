"""Finland: Finlex open data, one Akoma Ntoso file per act (https://www.finlex.fi/en/open-data/integration-quick-guide).

The service has the act as first published in the Statute Book and the consolidated versions it keeps, each named after
the last amending act it holds (`fin@20221192` is the act as amended by 1192/2022). A consolidated text marks what each
amending act wrote (`originalVersion`), and lists those acts with the days they came into force. `_shape` puts these two
together on each provision (`from`, `marks`): the same text can hold provisions of several days. Nothing is dropped.
"""
import json
import re
import xml.etree.ElementTree as ET

from lawreplay.tree import parse, pick

API = "https://opendata.finlex.fi/finlex/avoindata/v1/akn/fi/act"
WEB = "https://www.finlex.fi/fi/lainsaadanto"


def _versions(act, fetch):
    """The Finnish consolidated versions the service lists for the act (at most 10 rows a page)."""
    year, number = act["number"].split("/")
    url = f"{API}/statute-consolidated/list?format=json&startYear={year}&endYear={year}&documentNumber={number}&limit=10"
    found, after = [], ""
    while True:
        rows = json.loads(fetch(url + after, fresh=True).data)
        found += [m[1] for r in rows if r["status"] != "REMOVED"
                  if (m := re.search(rf"/{year}/{number}/fin@(\d*)$", r["akn_uri"]))]
        if len(rows) < 10:
            return sorted(set(found))
        after = "&lastSeen=" + rows[-1]["akn_uri"].split("/v1", 1)[1]


def _consolidated(act, fetch, version, **how):
    return fetch(f"{API}/statute-consolidated/{act['number']}/fin@{version}", **how)


def _facts(data):
    """The day the act came into force, and {version id of an amending act: the day it did}."""
    root = parse(data, "xml")
    own = next(n for n in root.every() if n.tag == "proprietary")
    since = pick(own, "inForce/dateEntryIntoForce/@date")
    days = {}
    for ref in (r for n in own.nodes() if n.tag == "amendedBy" for r in n.nodes()):
        year, number = pick(ref, "ref/@href").rsplit("/", 2)[1:]
        found = {n.attrs["date"] for n in ref.every() if n.tag == "dateEntryIntoForce"}
        if len(found) == 1:                         # none or several: nothing may be dated by this act
            days[f"{year}{int(number):04}"] = found.pop()
    return since, days


def _shape(days):
    """On each chapter, section and entry into force block: the amending acts that wrote it, and the last of their days."""
    def marks(el, inside_chapter):
        for kid in el:
            if not (inside_chapter and kid.tag.endswith("}section")):
                yield from marks(kid, inside_chapter)
        for key, value in el.attrib.items():
            if key.endswith("}originalVersion"):
                yield value.lstrip("@")

    def shape(data):
        root = ET.fromstring(data)
        for el in root.iter():
            kind = el.tag.rsplit("}", 1)[-1]
            if el.get("name") == "entryIntoForce":
                found = {el.get("eId").removeprefix("entryIntoForce_")}
            elif kind in ("chapter", "section"):
                found = set(marks(el, kind == "chapter"))
            else:
                continue
            if found:
                el.set("marks", " ".join(sorted(found)))
                el.set("from", max(days[v] for v in found))     # KeyError: an act with no single day, a person must look
        return ET.tostring(root, encoding="utf-8")
    return shape


def documents(act, fetch):
    versions = _versions(act, fetch)
    newest = max(versions)
    since, days = _facts(_consolidated(act, fetch, newest, fresh=True).data)
    yield {"doc": fetch(f"{API}/statute/{act['number']}/fin@"), "day": since}
    for v in sorted(versions, key=lambda v: (days.get(v, since), v)):
        yield {"doc": _consolidated(act, fetch, v, shape=_shape(days)), "day": days[v] if v else since}


def causes(reading):
    """The amending acts that the consolidated text names on each provision."""
    return {at: {f"/akn/fi/act/statute/{v[:4]}/{int(v[4:])}" for v in node.attrs.get("marks", "").split()}
            for at, node in reading.nodes.items()}


def index(act, fetch):
    """The table of contents on the act's page of the website, another service than the open data."""
    page = fetch(f"{WEB}/{act['number']}", fresh=True).data.decode("utf-8")
    out = []
    for name in re.findall(r'\\"headingId\\":\\"([^\\"]+)', page):
        if re.fullmatch(r"OT\d+", name):            # a heading of the publisher's own, over a group of entries
            continue
        out.append(re.sub(r"v\d{8}$", "", name.rsplit("__", 1)[-1]))
    return list(dict.fromkeys(out))
