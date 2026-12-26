"""Georgia: the Legislative Herald keeps a consolidated version of an act for every amendment, at `?publication=N` of the
act's address (0 is the act as adopted), lists under the text the act behind each one, with the day it was published, and
prints under each part the acts that changed it.

Where an amendment put off its own effect, the publisher sometimes says that it brought a version up to date on a later
day: that day is then the day of the version."""
import re

from lawreplay.tree import parse

SITE = "https://matsne.gov.ge"
VIEW = SITE + "/ka/document/view/{}"
RAISED = "⁰¹²³⁴⁵⁶⁷⁸⁹"


def _number(act):
    return act["same_as"][0]


def _iso(day):
    return "-".join(reversed(day))


def _changes(page):
    """{version number: (day the amending act was published, its address, "year of adoption/number")}, from the list
    under the text."""
    root = parse(page.data, "html")
    listed = next((n for n in root.every() if "document-changes-bottom" in n.attrs.get("class", "").split()), None)
    if listed is None:
        raise ValueError(f"no list of changes under {page.url}")
    out = {}
    for a in (n for n in listed.every() if n.tag == "a"):
        said = " ".join(a.text().split())
        days = re.findall(r"(\d\d)/(\d\d)/(\d{4})", said)
        cited = re.search(r" - (\d+)(?:-\S+)? - ", said)
        out[int(re.match(r"(\d+)\.", said)[1])] = (_iso(days[-1]), SITE + a.attrs["href"], cited and f"{days[0][2]}/{cited[1]}")
    linked = {int(n.attrs["href"].rsplit("=", 1)[1]) for n in root.every()
              if n.tag == "a" and n.attrs.get("href", "").startswith(f"/ka/document/view/{page.url.rsplit('/', 1)[1]}?publication=")}
    if linked - {0} != set(out):
        raise ValueError(f"the list of changes and the list of versions of {page.url} do not agree: {sorted(linked ^ set(out))}")
    return out


def _brought_up_to(doc):
    """The day the publisher says it brought this version up to date, in the note behind a button of the page."""
    root = parse(doc.data, "html")
    note = next((n for n in root.every() if n.attrs.get("id") == "resolvedIssuesModal"), None)
    said = note and re.search(r"სისტემატიზაცია (\d\d)\.(\d\d)\.(\d{4})წ\. მდგომარეობით", " ".join(note.text().split()))
    return _iso(said.groups()) if said else None


def documents(act, fetch):
    address = VIEW.format(_number(act))
    today = fetch(address, fresh=True)
    changes = _changes(today)
    latest = max(changes, default=0)
    cited = {key: by for _, by, key in changes.values() if key}
    for n in range(latest + 1):
        published = changes[n][0] if n else act["published"]
        doc = today if n == latest else fetch(f"{address}?publication={n}")
        later = _brought_up_to(doc) if n else None
        # No `by` for the version as a whole: a version also prints as law the wording that an older act had put off, so the
        # act that made the version is not the cause of all it changes. `causes` takes the acts named under each part.
        # A version brought up to date holds such wording too, so it gives no day of publication either.
        yield {"doc": doc, "day": later or published, "published": None if later else published, "hint": cited}


def causes(reading, cited):
    """The publisher prints under a part the amending laws of that part: year of adoption and number, matched with the
    list of changes. A law that the list does not have gives nothing."""
    out = {}
    for at, node in reading.nodes.items():
        said = "".join("".join(k.text().split()) for k in node.nodes() if k.tag == "amnote")
        found = {cited[f"{year}/{number}"] for year, number in re.findall(r"საქართველოს(\d{4})წლის.*?№(\d+)", said)
                 if f"{year}/{number}" in cited}
        if found:
            out[at] = found
    return out


def index(act, fetch):
    """The articles as the PDF of the newest version prints them: another rendering of the same service."""
    number = _number(act)
    latest = max(_changes(fetch(VIEW.format(number), fresh=True)), default=0)
    pdf = parse(fetch(f"{SITE}/ka/document/download/{number}/{latest}/ge/pdf", fresh=True).data, "pdf")
    out = []
    for n in pdf.every():
        if n.tag == "line" and (m := re.match(rf"მუხლი (\d+[{RAISED}]*)\s?\.", " ".join(n.text().split()))):
            out.append(f"art_{m[1]}")
    return list(dict.fromkeys(out))
