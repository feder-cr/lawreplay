"""Australia: the Federal Register of Legislation keeps one HTML document (inside an EPUB) per compilation; its API
lists the compilations of a title, and why each was made."""
import json
import re
import urllib.parse

from lawreplay.tree import parse

SITE = "https://www.legislation.gov.au"
API = "https://api.prod.legislation.gov.au/v1"
MONTHS = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), 1)}


def _list(fetch, kind, where):
    url = f"{API}/{kind}?$filter=" + urllib.parse.quote(where, safe="'") + "&$orderby=start"
    return json.loads(fetch(url, fresh=True).data)["value"]


def _in_force(node):
    """The text of a cell without what is underlined: the publisher underlines what has not commenced yet."""
    return "".join(k if isinstance(k, str) else "" if "text-decoration:underline" in k.attrs.get("style", "")
                   else _in_force(k) for k in node.kids)


def _tables(root, *said):
    """The tables of the endnotes whose words include all of `said`, each as its rows of cells."""
    for table in (n for n in root.every() if n.tag == "table"):
        text = " ".join(table.text().split()).lower()
        if all(s in text for s in said):
            yield [[" ".join(_in_force(c).split()) for c in row.nodes() if c.tag in ("td", "th")]
                   for row in table.every() if row.tag == "tr"]


def _commenced(data):
    """The day the Act itself came into force: the first entry of the legislation history in the endnotes."""
    for rows in _tables(parse(data, "html"), "number and year", "commencement", "assent"):
        for row in rows[1:]:
            m = len(row) > 3 and re.match(r"(\d{1,2}) ([A-Z][a-z]{2})[a-z]* (\d{4})", row[3])
            if m:
                return f"{m[3]}-{MONTHS[m[2]]:02}-{int(m[1]):02}"
    raise ValueError("no commencement day in the legislation history")


def documents(act, fetch):
    where = f"titleId eq '{act['title_id']}'"
    acts = {}                                       # (number, year) of an amending Act: its address on the Register
    for version in _list(fetch, "Versions", where):
        for reason in version["reasons"] or ():
            by = reason.get("affectedByTitle")
            if by and by.get("number") and by.get("year"):
                acts[(by["number"], by["year"])] = f"{SITE}/{by['titleId']}"
    found = {}                                      # one per day; a rectified compilation replaces the first one
    for d in _list(fetch, "Documents", where + " and format eq 'Epub' and type eq 'Primary'"):
        if d["volumeNumber"]:
            raise ValueError("a compilation in several volumes: source.py reads one")
        key = d["start"][:10], d["retrospectiveStart"][:10]
        if key not in found or d["rectificationVersionNumber"] > found[key]["rectificationVersionNumber"]:
            found[key] = d
    urls = [f"{SITE}/{act['title_id']}/{start}/{retro}/text/{d['rectificationVersionNumber'] or 'original'}"
            "/epub/OEBPS/document_1/document_1.html" for (start, retro), d in sorted(found.items())]
    # The list of versions dates the Act as made by its assent (the Constitution: 1 January 1900), not by its
    # commencement, which the endnotes of the newest compilation give.
    commenced = _commenced(fetch(urls[-1]).data)
    for url, ((start, _), d) in zip(urls, sorted(found.items())):
        yield {"doc": fetch(url), "day": commenced if d["compilationNumber"] == "0" else start, "hint": acts}


def causes(reading, acts):
    """The Acts that the amendment history in the endnotes gives for each provision ("s 15 ... rs No. 82, 1977")."""
    out = {}
    for rows in _tables(reading.root, "provision affected", "how affected"):
        chapter = part = at = None
        for row in rows:
            if len(row) != 2:
                continue
            what, how = row
            heading = re.match(r"(Chapter|Part|Division) ([0-9IVXL]+[A-Z]*)\b", what)
            section = re.match(r"(?:Note to )?[Ss]\.? ?(\d+[A-Z]*)\b", what)
            if heading and heading[1] == "Chapter":
                chapter, part, at = f"chp_{heading[2]}", None, f"chp_{heading[2]}"
            elif heading and heading[1] == "Part":
                part = at = "__".join(filter(None, (chapter, f"part_{heading[2]}")))
            elif heading:
                at = f"{part}__dvs_{heading[2]}" if part else f"dvs_{heading[2]}"
            elif section:
                at = f"sec_{section[1]}"
            elif what:
                at = None                           # a row about something that is not a provision
            for number, year in re.findall(r"No\.? ?(\d+), (\d{4})", how):
                if at:
                    out.setdefault(at, set()).add(acts.get((int(number), int(year)), f"No. {number}, {year}"))
    return out


def index(act, fetch):
    """The table of contents that the Register's own web page draws beside the text."""
    page = parse(fetch(f"{SITE}/{act['title_id']}/latest/text", fresh=True).data, "html")
    out, chapter, part, numbered = [], None, None, "cl" if act["key"] == "constitution" else "sec"
    for a in (n for n in page.every() if n.tag == "a" and n.attrs.get("target") == "epubFrame"):
        said = " ".join(a.text().split())
        heading = re.match(r"(Chapter|Part|Division) ([0-9IVXL]+[A-Z]*)\.?—", said)
        section = re.match(r"(\d+[A-Z]*)\.?(?: |$)", said)
        if said.startswith("Endnote"):
            break
        if said == "The Constitution.":
            out.append("constitution")
            numbered = "sec"
        elif said == "SCHEDULE.":
            out.append("schedule")
        elif heading and heading[1] == "Chapter":
            chapter, part = f"chp_{heading[2]}", None
            out.append(chapter)
        elif heading and heading[1] == "Part":
            part = "__".join(filter(None, (chapter, f"part_{heading[2]}")))
            out.append(part)
        elif heading:
            out.append(f"{part}__dvs_{heading[2]}")
        elif section:
            out.append(f"{numbered}_{section[1]}")
    return out
