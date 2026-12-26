"""Austria: one page for each day on which the act changed, the whole consolidated act as it stood on that day.

The open data interface of the same publisher says which days those are, which gazette last amended each version of a
paragraph, and which paragraphs the act has ever had. Its own documents are one paragraph in one version each, so the
page of the whole act is the document read.
"""
import datetime
import json
import re
import time

API = "https://data.bka.gv.at/ris/api/v2.6/Bundesrecht?Applikation=BrKons&Gesetzesnummer={}&DokumenteProSeite=OneHundred&Seitennummer={}"
PAGE = "https://ogd.ris.bka.gv.at/GeltendeFassung.wxe?Abfrage=Bundesnormen&Gesetzesnummer={}&FassungVom={}"
_LISTS = {}                                         # the list of one act is asked once in a run


def _number(act):
    return act["id"].rsplit("=", 1)[1]


def _versions(act, fetch):
    """What the publisher says about every version of every paragraph of the act."""
    number = _number(act)
    if number not in _LISTS:
        out, page, hits = [], 1, 1
        while len(out) < hits:
            answer = fetch(API.format(number, page), fresh=True)
            result = json.loads(answer.data)["OgdSearchResult"]["OgdDocumentResults"]
            found = result["OgdDocumentReference"]
            out += [d["Data"]["Metadaten"]["Bundesrecht"]["BrKons"] for d in (found if isinstance(found, list) else [found])]
            hits, page = int(result["Hits"]["#text"]), page + 1
        today = time.strftime("%Y-%m-%d")
        # a version that ends before it starts was amended again before it ever applied
        _LISTS[number] = [v for v in out if v["Inkrafttretensdatum"] <= today
                          and v.get("Ausserkrafttretensdatum", "9999") >= v["Inkrafttretensdatum"]]
    return _LISTS[number]


def _name(label):
    """The name the table gives the part that the publisher labels `§ 0`, `Art. 10a` or `Art. 2 § 4`."""
    if label == "§ 0":
        return "preface"
    if m := re.fullmatch(r"(?:Art\. \w+ )?§ (\w+)", label):
        return f"sec_{m.group(1)}"
    if m := re.fullmatch(r"Art\. (\w+)", label):
        return f"art_{m.group(1)}"
    return re.sub(r"\W+", "-", label).strip("-")


def _after(day):
    return str(datetime.date.fromisoformat(day) + datetime.timedelta(1))


def _amending(versions, day):
    """The gazettes the publisher names for what changes on this day: by the version that starts, or for a repeal."""
    out = {}
    for v in versions:
        how, end = v.get("NovellenBeziehung"), v.get("Ausserkrafttretensdatum")
        starts = how == "zuletzt geändert durch" and v["Inkrafttretensdatum"] == day
        repealed = how == "aufgehoben durch" and end and _after(end) == day
        if starts or repealed:
            act = f"{v['NovellenPublikationsorgan']} {v['NovellenBgblnummer']}"
            out.setdefault(_name(v["ArtikelParagraphAnlage"]), set()).add(act)
    if "preface" in out:                            # the publisher's `§ 0` holds the table of contents too
        out["contents"] = out["preface"]
    return out


def documents(act, fetch):
    versions, today = _versions(act, fetch), time.strftime("%Y-%m-%d")
    days = {v["Inkrafttretensdatum"] for v in versions}
    days |= {_after(v["Ausserkrafttretensdatum"]) for v in versions if "Ausserkrafttretensdatum" in v}
    days = sorted(d for d in days if d <= today)
    for day in days:
        # only the last page is the current text, which can still be corrected
        page = fetch(PAGE.format(_number(act), day), fresh=day == days[-1])
        # the day goes as YYYY-MM-DD: to a client that sends no language the server reads DD.MM.YYYY month first,
        # and answers with another day; the page says which day it shows
        if f"Fassung vom {day[8:]}.{day[5:7]}.{day[:4]}".encode() not in page.data:
            raise ValueError(f"the page is not the act on {day}: {page.url}")
        yield {"doc": page, "day": day, "hint": _amending(versions, day)}


def causes(reading, hint):
    """An empty set where nothing is named, so that the same gazette counts again when it takes effect in two steps."""
    return {at: hint.get(at, set()) for at in {*reading.nodes, *hint}}


def index(act, fetch):
    """Every paragraph that was ever in force, from the list of the open data interface."""
    return list(dict.fromkeys(_name(v["ArtikelParagraphAnlage"]) for v in _versions(act, fetch)))
