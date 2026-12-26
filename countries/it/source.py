"""Italy: Normattiva's open data service prepares a zip with one Akoma Ntoso file per version of the act."""
import datetime
import re
import time

from lawreplay.tree import member, parse

API = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1/ricerca-asincrona"
PLAIN = {"Accept": "application/json, text/plain, */*"}


def _export(act, fetch):
    ask = {"formato": "AKN", "tipoRicerca": "A", "modalita": "C", "richiestaExport": "M",
           "dataVigenza": time.strftime("%Y-%m-%d") if not fetch.offline else fetch.latest("dataVigenza"), "parametriRicerca": act["ask"]}
    token = fetch(f"{API}/nuova-ricerca", data=ask, headers=PLAIN).data.decode().strip('" \n')
    fetch(f"{API}/conferma-ricerca", data={"token": token}, headers=PLAIN, method="PUT")
    for _ in range(60):
        d = fetch(f"{API}/check-status/{token}", headers=PLAIN, fresh=True)
        if d.status == 303:
            return d.headers["x-ipzs-location"]
        time.sleep(10)
    raise TimeoutError("Normattiva has not prepared the export in ten minutes")


def documents(act, fetch):
    where, before = _export(act, fetch), {}
    names = sorted(fetch(where).names(), key=lambda n: int(re.search(r"_V(\d+)\.xml$", n).group(1)))
    days = {m.group(1) for m in (re.search(r"VIGENZA_(\d{4}-\d\d-\d\d)", n) for n in names) if m}
    for name in names:
        doc = fetch(where, only=lambda z: member(z, f"^{re.escape(name)}$"))
        doc.url = f"{act['id']} {name.rsplit('/', 1)[1]}"
        events = _events(parse(doc.data, "xml"))
        new = {k: v for k, v in events.items() if k not in before}
        m = re.search(r"VIGENZA_(\d{4}-\d\d-\d\d)", name)
        # An act takes effect 15 days after the gazette (Constitution, art. 73): one that has a version of its own
        # on that later day is the cause of that version, not of this one.
        later = {k for k, v in new.items() if m and m.group(1) < _after(v, 15) in days}
        new = {k: v for k, v in new.items() if k not in later}
        events = {k: v for k, v in events.items() if k not in later}
        yield {"doc": doc, "day": m.group(1) if m else _start(doc.data) or act["enacted"],
               "by": sorted(new) if m else None, "published": max(new.values(), default=None) if m else None}
        before = events


def _after(day, n):
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=n)).isoformat()


def _start(data):
    """The original version: its note says the day the act came into force."""
    m = re.search(r"Entrata in vigore del[^:<]*:\s*(\d+)[/-](\d+)[/-](\d{4})", data.decode("utf-8"))
    return f"{m.group(3)}-{int(m.group(2)):02}-{int(m.group(1)):02}" if m else None


def _events(root):
    """The acts that changed this one up to this version, with the day each was published."""
    refs = {n.attrs["eId"]: n.attrs.get("href", "") for n in root.every() if n.tag == "passiveRef"}
    out = {}
    for n in root.every():
        if n.tag == "eventRef":
            m = re.match(r"/akn/it/act/([^/]+)/stato/(\d{4}-\d\d-\d\d)/([^/]+)", refs.get(n.attrs.get("source"), ""))
            if m:
                out[f"urn:nir:stato:{m.group(1).lower().replace('_', '.')}:{m.group(2)};{m.group(3)}"] = n.attrs["date"]
    return out


def index(act, fetch):
    """The side menu of the act's page on the site, another service than the export. Codes are attachments (type 1)."""
    page = fetch(f"https://www.normattiva.it/uri-res/N2Ls?{act['id']}", fresh=True).data.decode("utf-8")
    out = []
    for link, text in re.findall(r"caricaArticolo\?([^\"']*)[^>]*>\s*([^<]+?)\s*</a>", page):
        if "art.imUpdate" in link:                  # an older version of an article already listed
            continue
        m = re.fullmatch(r"(art\. ?)?(.+)", text)
        name = re.sub(r"[\s-]+", "-", m.group(2).strip(" ."))
        out.append(f"art_{name}" if "flagTipoArticolo=0" in link else f"att__art_{name}" if m.group(1) else f"att_{name}")
    return list(dict.fromkeys(out))
