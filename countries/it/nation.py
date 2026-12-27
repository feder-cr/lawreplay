"""All the law of Italy: what Normattiva prepares on request, kind by kind and some years at a time."""
import base64
import collections
import concurrent.futures
import datetime
import hashlib
import html
import http.client
import json
import os
import pathlib
import re
import time
import urllib.error
import urllib.request
import zipfile

from lawreplay.fetch import AGENT
from lawreplay.nation import Act, Version
from lawreplay.read import read
from lawreplay.tree import parse

MONTHS = "gennaio febbraio marzo aprile maggio giugno luglio agosto settembre ottobre novembre dicembre".split()
FILE = re.compile(r"(?:^|/)(\d{4}-\d\d-\d\d)_([^_/]+)_(ORIGINALE|VIGENZA_(\d{4}-\d\d-\d\d))_V(\d+)\.xml$")
GREAT = re.compile("presidente|repubblica|consiglio|capo provvisorio|stato|capo del governo|duce|ministro segretario")
# The laws with a repository of their own in the organisation leggi-italiane: {name of the repository: folder}
LAWS = json.loads((pathlib.Path(__file__).parent / "laws.json").read_text("utf-8"))
# Those whose name is the words of their official title, not a name like "codice civile": the title, and how the law is cited
TITLES = json.loads((pathlib.Path(__file__).parent / "titles.json").read_text("utf-8"))


def label(urn, short=False):
    """urn:nir:stato:legge:1990-08-07;241 -> Legge 7 agosto 1990, n. 241 (or Legge 241/1990)."""
    m = re.fullmatch(r"urn:nir:[^:]+:([^:]+):(\d{4})-(\d\d)-(\d\d)(?:;(.+))?", urn)
    if not m:
        return urn
    kind, number = GREAT.sub(lambda g: g[0].title().replace(" Del", " del"), m[1].replace("decreto.legge", "decreto-legge").replace(".", " ").capitalize()), m[5] if m[5] and re.match(r"\d", m[5]) else None
    if short:
        return f"{kind} {number}/{m[2]}" if number else f"{kind} {m[4]}/{m[3]}/{m[2]}"
    return f"{kind} {int(m[4])} {MONTHS[int(m[3]) - 1]} {m[2]}" + (f", n. {number}" if number else "")


def call(at):
    """What a provision is called: att__art_240-bis -> art. 240-bis."""
    kind, _, name = at.rpartition("_")
    return f"art. {name}" if kind.endswith("art") else {"preface": "premessa", "preamble": "preambolo", "conclusions": "firme"}.get(at, name.replace("-", " ") if name else at)


def path(folder, code):
    """LEGGE_19900807_241 -> legge/1990/241.md"""
    if folder.startswith("COSTITUZIONE"):           # its code is also that of two other acts of 1947
        return "costituzione.md"
    kind, day, number = folder.rsplit("_", 2)
    slug = lambda s: re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return f"{slug(kind)}/{day[:4]}/{slug(number) if re.search('[1-9]', number) else code.lower()}.md"


def paths(acts):
    """{(folder, code, day of the gazette): path}, with the day, or the code, or both, for the few that would have the same name."""
    out, taken = {}, {}
    for a in sorted(acts):
        taken.setdefault(path(*a[:2]), []).append(a)
    for p, same in taken.items():
        if len(same) > 1:
            byday = [f"{p[:-3]}-{a[0].rsplit('_', 2)[1][4:6]}-{a[0].rsplit('_', 2)[1][6:]}.md" for a in same]
            bycode = [f"{p[:-3]}-{a[1].lower()}.md" for a in same]
            out.update((a, d if byday.count(d) == 1 else c if bycode.count(c) == 1 else f"{c[:-3]}-{a[2]}.md") for a, d, c in zip(same, byday, bycode))
        else:
            out[same[0]] = p
    return out


def _meta(data, prop):
    m = re.search(r'<nrdfa:span content="([^"]*)"[^>]*property="' + prop + '"', data)
    return " ".join(html.unescape(m[1]).split()) if m else ""


CHUNK = re.compile(r"<(doc|article)\b([^>]*)>(.*?)</\1>", re.S)


META = re.compile(r"<meta>.*?</meta>", re.S)
EVENT = re.compile(r"<(?:passiveRef|eventRef)\b[^>]*/>")


def _once(text, known):
    """The document with every article marked, and with those read already left empty: a code has 400 versions, nearly all the same."""
    def mark(m):
        inside = m[3]
        if m[2].endswith("/") or f"<{m[1]} " in inside or f"<{m[1]}>" in inside:       # one inside the other: read as it is
            return m[0]
        key = hashlib.sha256(m[0].encode()).hexdigest()
        return f'<{m[1]}{m[2]} once="{key}">{"" if key in known else inside}</{m[1]}>'
    # of the metadata, which are not law and can be two thirds of a file, only the acts that changed this one are read
    return CHUNK.sub(mark, META.sub(lambda m: "<meta>" + "".join(EVENT.findall(m[0])) + "</meta>", text))


def _state(r, known):
    """The provisions of a reading made on such a document, in order, those read already included."""
    here, mine = {p.at: p for p in r.provisions}, {id(n) for n in r.nodes.values()}
    state = []
    for at, node in r.nodes.items():
        key, p = node.attrs.get("once"), here.get(at)
        if key in known:
            fields = known[key]
        else:
            fields = p.fields() if p and not p.gone else None
            if key and sum(id(n) in mine for n in node.every()) == 1:
                known[key] = fields
        if fields:
            state.append((at, fields))
    return state


def act(folder, code, names, load, where, table, source):
    """One act: `names` are its files, one for every version the publisher gives, and `load` opens one."""
    names = sorted(names, key=lambda n: int(FILE.search(n)[5]))
    days = {m[4] for m in map(FILE.search, names) if m[4]}
    versions, bad, before, head, same, lost, known = [], [], {}, None, {}, [], {}
    for name in names:
        data = load(name)
        if not re.match(rb"(\xef\xbb\xbf)?\s*<", data):        # a few files of the archives are still in base64
            data = base64.b64decode(data)
        m = FILE.search(name)
        if len(data) == CUT and b"</akomaNtoso>" not in data[-99:] and name != names[-1]:
            lost.append(m[4] or m[1])               # the publisher cut it; the next one holds its changes, and says so
            continue
        text = data.decode("utf-8")
        try:
            root = parse(_once(text, known).encode(), "xml")
            r = read(root, table["read"])
        except Exception as e:                      # one broken file must not hide the others
            bad.append(f"{name}: {e!r}"[:300])
            continue
        bad += [f"{name}: {u}" for u in r.unknown[:3]]
        if r.all != r.kept + sum(r.left.values()):
            bad.append(f"{name}: {r.all} letters, {r.kept + sum(r.left.values())} accounted for")
        state = []
        for at, fields in _state(r, known):         # an article is the same object until it changes
            now = {"at": at, **fields}
            if same.get(at) != now:
                same[at] = now
            state.append(same[at])
        if not state and not r.nodes:
            bad.append(f"{name}: no provision found")
        events = source._events(root)
        new = {k: v for k, v in events.items() if k not in before}
        later = {k for k, v in new.items() if m[4] and m[4] < source._after(v, 15) in days}
        before |= {k: v for k, v in events.items() if k not in later}
        began = re.search(r"<FRBRExpression>.*?<FRBRdate date=\"(\d{4}-\d\d-\d\d)\"", text, re.S)
        day = m[4] or (began[1] if began and began[1] > "1800" else m[1])
        versions.append(Version(day, state, sorted(k for k in new if k not in later) if m[4] else [], hashlib.sha256(data).hexdigest(), tuple(lost)))
        lost = []
        urn = re.search(r'<FRBRalias name="urn:nir" value="([^"]+)"', text)
        head = head or (urn[1] if urn else "", _meta(text, "eli:title"))
    urn, title = head or ("", "")
    kind, day, number = folder.rsplit("_", 2)
    plain = urn or f"urn:nir:stato:{kind.lower().replace(' ', '.')}:{day[:4]}-{day[4:6]}-{day[6:]};{number}"
    name = next((TITLES[n]["cited"] if n in TITLES else spoken(n) for n, f in LAWS.items() if f == folder), None) or label(plain, short=True)
    return Act(where, plain, name, title.strip("[] "), f"https://www.normattiva.it/uri-res/N2Ls?{plain}"), versions, bad


# ---- where the acts are. No act is in two sources, and two acts with one name are always in the same one.

API = "https://api.normattiva.it/t/normattiva.api/bff-opendata/v1/api/v1"
SAY = {"label": label, "call": call, "words_for": ("nuova", "abrogata", "legge non indicata dalla fonte", "testo corretto dalla fonte")}
CUT = 1 << 20                                       # bytes: where the publisher cuts a few files of its archives
HEAVY = {"PLL": 150, "PDL": 700, "PPR": 3000, "PRD": 3500}     # long acts with many versions: what is prepared cannot be taken up where it stopped
LIMIT = 4500                                        # acts in one request: the publisher takes at most 7000
TOGETHER = 8                                        # requests that wait at the same time


def _post(path, data, method="POST"):
    ask = urllib.request.Request(API + path, json.dumps(data).encode(), {"Content-Type": "application/json", "User-Agent": AGENT}, method=method)
    for attempt in range(5):
        try:
            with urllib.request.urlopen(ask, timeout=90) as r:
                return r.read().decode("utf-8")
        except (OSError, http.client.HTTPException) as e:
            if getattr(e, "code", 500) < 500 or attempt == 4:
                raise
            time.sleep(5 * 2 ** attempt)


def _search(**what):
    return json.loads(_post("/ricerca/avanzata", {"orderType": "recente", "paginazione": {"paginaCorrente": "1", "numeroElementiPerPagina": "100"}, **what}))


def sources():
    """[(name, how many acts the publisher's catalogue holds there)]: a kind of act, or years of one. The publisher has ready-made
    archives too, and they are not used: many files in them were made months ago, and do not hold what came in between."""
    kinds = [k["label"] for k in _kinds()]
    out = []
    for kind in kinds:
        found = _search(filtriMap={"codice_tipo_provvedimento": kind})
        years = sorted((int(y["codice"]), y["valore"]) for y in found["facetMap"].get("anno_provvedimento", []))
        if len(years) < 2 and not (years and years[0][0]):
            out.append((kind, found["numeroAttiTrovati"]))
            continue
        first, n, most = years[0][0], 0, HEAVY.get(kind, LIMIT)
        for (y, k), after in zip(years, [*years[1:], (9999, LIMIT + 1)]):
            n += k
            if n + after[1] > most:
                out.append((f"{kind}-{first}-{y if after[0] < 9999 else 9999}", n))
                first, n = after[0], 0
    return out


def _save(url, to):
    """A large file, taken up again where it stopped."""
    for attempt in range(20):
        have = os.path.getsize(to) if os.path.exists(to) else 0
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT, **({"Range": f"bytes={have}-"} if have else {})}), timeout=120) as r:
                with open(to, "ab" if r.status == 206 else "wb") as f:
                    while part := r.read(1 << 20):
                        f.write(part)
            zipfile.ZipFile(to).close()
            return to
        except urllib.error.HTTPError as e:
            if e.code != 416 and e.code < 500:
                raise
            os.path.exists(to) and os.remove(to)
        except (OSError, http.client.HTTPException, zipfile.BadZipFile):
            pass
        time.sleep(10)
    raise OSError(f"{url} does not come whole")


class _Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_):
        return None


def prepared(what, to, patience=5 * 3600):
    """Ask for every version of the acts that fit, wait until the zip is ready, take it."""
    token = _post("/ricerca-asincrona/nuova-ricerca", {"formato": "AKN", "tipoRicerca": "A", "modalita": "C", "richiestaExport": "M",
                                                       "dataVigenza": time.strftime("%Y-%m-%d"), "parametriRicerca": what}).strip('" \n')
    _post("/ricerca-asincrona/conferma-ricerca", {"token": token}, "PUT")
    look, end = urllib.request.build_opener(_Stay), time.time() + patience
    while time.time() < end:
        try:
            with look.open(urllib.request.Request(f"{API}/ricerca-asincrona/check-status/{token}",
                                                  headers={"User-Agent": AGENT, "Accept": "application/json, text/plain, */*"}), timeout=60) as r:
                r.read()
        except urllib.error.HTTPError as e:
            if e.code == 303:
                return _save(e.headers["x-ipzs-location"], to)
            if b"rifiutata" in e.read():            # its queue is full, or it gave up: ask again, later
                time.sleep(300)
                return prepared(what, to, end - time.time())
            if e.code < 500:
                raise
        except (OSError, http.client.HTTPException):
            pass
        time.sleep(20)
    raise TimeoutError(f"Normattiva has not prepared {what}")


def archive(name, folder):
    """The zip of a source, on disk."""
    to = os.path.join(folder, f"{name}.zip")
    if os.path.exists(to):
        return to
    kind, *years = name.split("-")
    what = {"filtriMap": {"codice_tipo_provvedimento": kind}}
    if years:
        what |= {"dataInizioEmanazione": f"{int(years[0]):04}-01-01", "dataFineEmanazione": f"{int(years[1]):04}-12-31"}
    return prepared(what, to)


def inside(zipped):
    """[(folder, code, path, names)] for every act of a zip."""
    acts = collections.defaultdict(list)
    for n in zipfile.ZipFile(zipped).namelist():
        if m := FILE.search(n):
            acts[n.split("/")[0], m[2], m[1]].append(n)         # one code can be of two acts, printed in gazettes of two years
        elif n.endswith(".xml"):
            raise ValueError(f"a file with another kind of name: {n}")
    where = paths(acts)
    return [(a[0], a[1], where[a], names) for a, names in acts.items()]


def empty(zipped):
    """The acts that the catalogue lists and the publisher gives with no text: to be asked for again every night."""
    names = zipfile.ZipFile(zipped).namelist()
    return sorted(path(f, "") for f in {n.split("/")[0] for n in names} - {n.split("/")[0] for n in names if n.endswith(".xml")})


def missing(name, zipped):
    """The acts that the catalogue lists in a source, and that the zip prepared for it does not hold at all: [catalogue's words for it]."""
    names = zipfile.ZipFile(zipped).namelist()
    have = {(m[2], m[1]) for m in map(FILE.search, names) if m}
    bare = {n.split("/")[0] for n in names}
    kind, *years = name.split("-")
    out, page, got = [], 1, 0
    while True:
        r = _search(filtriMap={"codice_tipo_provvedimento": kind}, paginazione={"paginaCorrente": str(page), "numeroElementiPerPagina": "1000"},
                    **({"dataInizioEmanazione": f"{int(years[0]):04}-01-01", "dataFineEmanazione": f"{int(years[1]):04}-12-31"} if years else {}))
        got += len(r["listaAtti"])
        out += [a for a in r["listaAtti"] if (a["codiceRedazionale"], a["dataGU"]) not in have and _folder(a) not in bare]
        if got >= r["numeroAttiTrovati"] or not r["listaAtti"]:
            return out
        page += 1


def rest(name, zipped, folder):
    """The acts that are missing, asked for one by one: (zips, paths of those that have no text)."""
    gone, zips, silent = missing(name, zipped), [], []
    if len(gone) > 50:
        raise ValueError(f"{name}: {len(gone)} acts of the catalogue are not in what the publisher prepared")
    for a in gone:
        to = os.path.join(folder, f"rest-{a['codiceRedazionale']}-{a['dataGU']}.zip")
        if not os.path.exists(to):
            prepared({"filtriMap": {"codice_tipo_provvedimento": name.split("-")[0]}, "annoProvvedimento": int(a["annoProvvedimento"]),
                      "numeroProvvedimento": int(a["numeroProvvedimento"])}, to)
        if inside(to):
            zips.append(to)
        else:
            silent.append(path(_folder(a), a["codiceRedazionale"]))
    return zips, silent


def _folder(a):
    return f"{a['denominazioneAtto']}_{a['annoProvvedimento']}{int(a['meseProvvedimento'] or 0):02}{int(a['giornoProvvedimento'] or 0):02}_{a['numeroProvvedimento']}"


def fresh(since, today):
    """The acts that the publisher says are new, or changed, from a day on: requests for `prepared`."""
    back = (datetime.date.fromisoformat(since) - datetime.timedelta(days=7)).isoformat()       # it can say so some days late
    changed = json.loads(_post("/ricerca/aggiornati", {"dataInizioAggiornamento": back + "T00:00:00.000Z", "dataFineAggiornamento": today + "T23:59:59.000Z"}))
    new = _search(dataInizioPubProvvedimento=back, dataFinePubProvvedimento=today)
    for r in (changed, new):
        if len(r["listaAtti"]) < r["numeroAttiTrovati"]:
            raise ValueError(f"{r['numeroAttiTrovati']} acts, and only {len(r['listaAtti'])} in the list")
    return {a["codiceRedazionale"]: a for a in changed["listaAtti"] + new["listaAtti"]}


def found(since, today, due, acts, folder, read):
    """The acts to read again: new or changed since `since`, or with a change that comes into force by now (`due`: paths)."""
    os.makedirs(folder, exist_ok=True)
    known = {a["codiceRedazionale"]: a for a in fresh(since, today).values()}
    asks = {(a["denominazioneAtto"], a["annoProvvedimento"], a["numeroProvvedimento"]) for a in known.values()}
    slugs = {k["value"]: k["label"] for k in _kinds()}
    plain = {path(f"{v}_19000101_1", "x").split("/")[0]: v for v in slugs}
    for p in due:
        if p == "costituzione.md":
            asks.add(("COSTITUZIONE", "1947", "0"))
        else:
            kind, year, name = p[:-3].split("/")
            asks.add((plain[kind], year, name.split("-")[0]))
    def ask(numbered):
        n, (kind, year, number) = numbered
        what = {"filtriMap": {"codice_tipo_provvedimento": slugs[kind]}}
        if kind != "COSTITUZIONE":
            what |= {"annoProvvedimento": int(year), **({"numeroProvvedimento": int(number)} if number.isdigit() and int(number) else {})}
        to = os.path.join(folder, f"act-{today}-{n}.zip")
        if os.path.exists(to):
            os.remove(to)
        return prepared(what, to)

    # one request can wait an hour in the publisher's queue: they wait together
    with concurrent.futures.ThreadPoolExecutor(TOGETHER) as pool:
        for zipped in pool.map(ask, enumerate(sorted(asks))):
            with zipfile.ZipFile(zipped) as z:
                for f, code, where, names in inside(zipped):
                    same = [q for q in acts if q == where or q.startswith(where[:-3] + "-")]
                    yield read(f, code, names, z.read, same[0] if len(same) == 1 else where)


# ---- a repository for one law

ALL = "leggi-italiane/atti-normativi-della-repubblica-italiana"               # the repository of every law: it knows every night which ones changed


def _shelf(url):
    """The rows of a file of the branch `state` of the repository of every law; none if that repository is not there yet."""
    for attempt in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": AGENT}), timeout=60) as r:
                return [x.split("\t") for x in r.read().decode("utf-8").splitlines()]
        except (OSError, http.client.HTTPException) as e:
            code = getattr(e, "code", 500)
            if code == 404:
                return []
            if code < 500 and code != 429 or attempt == 5:
                raise
            time.sleep(5 * 2 ** attempt)


def law(name, folder, read, done=None):
    """One of LAWS: (Act, versions, problems), or None if nothing changed since `done` (path, day, print). A zip that holds the act can be
    in `folder` already; if not, the publisher is asked for that act alone."""
    wanted = LAWS[name]
    if done:
        shelf = f"https://raw.githubusercontent.com/{ALL}/state/acts/{done[0].rsplit('/', 1)[0].replace('/', '-') if '/' in done[0] else 'acts'}.tsv"
        rows = _shelf(shelf)
        if [done[1], done[2]] in [r[1:3] for r in rows if r[0] == done[0]]:
            return None
    os.makedirs(folder, exist_ok=True)
    zips = [] if done else [os.path.join(folder, z) for z in sorted(os.listdir(folder)) if z.endswith(".zip")]
    has = [z for z in zips if any(n.startswith(wanted + "/") for n in zipfile.ZipFile(z).namelist())]
    if not has:
        kind, day, number = wanted.rsplit("_", 2)
        label_of = {k["value"]: k["label"] for k in _kinds()}[kind]
        what = {"filtriMap": {"codice_tipo_provvedimento": label_of}}
        if day != "00000":
            what |= {"annoProvvedimento": int(day[:4]), "numeroProvvedimento": int(number)}
        to = os.path.join(folder, f"law-{name}.zip")
        if os.path.exists(to):
            os.remove(to)
        has = [prepared(what, to)]
    with zipfile.ZipFile(has[0]) as z:
        f, code, where, names = next(a for a in inside(has[0]) if a[0] == wanted)
        return read(f, code, names, z.read, where)


def _kinds():
    with urllib.request.urlopen(urllib.request.Request(API + "/tipologiche/denominazione-atto", headers={"User-Agent": AGENT}), timeout=60) as r:
        return json.load(r)


def first_files(name, act):
    """The page and the workflow of the repository of a law."""
    here = pathlib.Path(__file__).parent / "legge"
    cited = f"\n\nRiferimento: {TITLES[name]['cited']}." if name in TITLES else ""
    said = {"nome": spoken(name), "titolo": act.title, "riferimento": cited, "link": act.link, "minuto": str(sorted(LAWS).index(name) % 60)}
    out = {}
    for f in sorted(here.rglob("*")):
        if f.is_file():
            text = f.read_text("utf-8")
            for k, v in said.items():
                text = text.replace("{{" + k + "}}", v)
            out[f.relative_to(here).as_posix()] = text.encode()
    return out


def spoken(name):
    """codice-dell-ambiente -> Codice dell'ambiente; a name made of the official title gives that title back."""
    if name in TITLES:
        return TITLES[name]["title"]
    s = re.sub(r"\b(dell|sull|d|l)-(?=[aeiou])", r"\1'", name).replace("-", " ")
    s = s.replace("proprieta", "proprietà").replace("opportunita", "opportunità").replace("repubblica italiana", "Repubblica italiana")
    return s[0].upper() + s[1:]
