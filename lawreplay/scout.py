"""Where the law of each state is, and what a program finds there today.

`states/<code>.json` says where: the state's own service, and the address of one act on it with a phrase that act must
contain. The scout asks for that address and says what came back. It writes nothing it did not see.
"""
import io
import json
import re
import ssl
import time
import urllib.error
import urllib.parse
import zipfile
from concurrent.futures import ThreadPoolExecutor

from .fetch import Fetcher, Refused
from .text import words
from .tree import parse

SAYS = {"built": "built and checked here, every day", "silent": "built and checked here, but its source has stopped answering the workflow",
        "by hand": "built and checked here, by a person",
        "text": "a program can read it", "forbids": "a program can read it, but its publisher forbids copies", "pdf": "text inside a PDF", "doc": "an old Word file", "scan": "a picture of the page",
        "other": "it answers, but not with the act", "closed": "`robots.txt` closes it to programs",
        "refused": "it turns programs away", "down": "it does not answer", "none": "nobody has found an official source yet"}


def plain(data):
    """(form, text) of whatever a site sent."""
    if b"%PDF-" in data[:1024]:
        try:
            text = parse(data, "pdf").text()
        except ImportError:                         # pypdfium2 is not here: a PDF is a PDF, and no more is known
            return "pdf", None
        return ("pdf" if len(words(text)) > 500 else "scan"), text
    if data[:4] == b"\xd0\xcf\x11\xe0":
        return "doc", None
    if data[:2] == b"PK":
        z = zipfile.ZipFile(io.BytesIO(data))
        inside = [n for n in z.namelist() if n == "word/document.xml" or n.endswith((".xml", ".html", ".txt")) and "word/" not in n]
        text = "\n".join(plain(z.read(n))[1] or "" for n in inside[:50])
        return ("docx" if "word/document.xml" in inside else "zip"), text
    head = data[:300].lstrip(b"\xef\xbb\xbf \r\n\t")
    try:
        if head[:1] in (b"{", b"["):
            return "json", parse(data, "json").text()
        if head[:5] == b"<?xml" and b"<html" not in data[:2000].lower():
            return "xml", parse(data, "xml").text()
    except ValueError:                              # it looked like one, and is not
        pass
    form = "html" if re.search(rb"<(html|body|head|div|p|!doctype)\b", data[:4000], re.I) else "text"
    try:
        root = parse(data, form)
    except (UnicodeDecodeError, LookupError):
        root = parse(data, form, "latin-1")
    for n in list(root.every()):
        n.kids = [k for k in n.kids if isinstance(k, str) or k.tag not in ("script", "style", "noscript")]
    return form, root.text()


def ask(fetch, url, has, **more):
    """What one address gives: {verdict, form, letters}, or the reason why nothing came."""
    try:
        d = fetch(url, fresh=True, **more)
    except Refused:
        return {"verdict": "closed"}
    except urllib.error.HTTPError as e:
        return {"verdict": "refused" if e.code in (401, 403, 405, 406, 429, 451) else "down" if e.code >= 500 else "other", "why": f"HTTP {e.code}"}
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        broken = isinstance(getattr(e, "reason", e), ssl.SSLCertVerificationError)
        return {"verdict": "down", "why": "its certificate cannot be verified" if broken else type(getattr(e, "reason", e)).__name__}
    try:
        form, text = plain(d.data)
    except Exception as e:                          # a file that its own format does not allow is an answer too
        return {"verdict": "other", "why": f"{type(e).__name__}: {str(e)[:80]}", "bytes": len(d.data)}
    out = {"verdict": form if form in ("pdf", "doc", "scan") else "text", "form": form, "bytes": len(d.data)}
    if text is not None and form != "scan":
        out["letters"] = len(words(text))
        if not has or words(has) not in words(text):
            out["verdict"], out["why"] = "other", "the phrase is not in it"
    return out


KEYS = ["state", "none", "language", "publisher", "site", "laws", "act", "sample", "data", "has", "past", "then", "then_data", "then_has",
        "official", "licence", "forbids", "gazette", "note"]
PAST = ("every version", "any day", "some", "none")


def wrong(here):
    """What is wrong in the file of a state, before anybody is asked. What is not known yet is left out, not guessed."""
    need = ["state", "none"] if "none" in here else ["state", "publisher", "site"]
    out = [f"no {k}" for k in need if not here.get(k)] + [f"unknown key {k}" for k in here if k not in KEYS]
    if "gazette" in here and set(here["gazette"]) - {"name", "site"} or not here.get("gazette", {"name": 1}).get("name"):
        out.append("gazette has a `name` and, if it is online, a `site`")
    out += [f"{k} is not an address" for k in ("site", "laws", "sample", "then") if here.get(k) and not re.match(r"https?://\S+$", here[k])]
    if here.get("past") and here["past"] not in PAST:
        out.append(f"past is none of {', '.join(PAST)}")
    if here.get("has") and len(words(here["has"])) < 20:
        out.append("`has` is too short to prove anything")
    return out


def state(root, cc, cache, ai=False):
    """Ask for the act of one state, and for an older version of it if the file says where one is."""
    here = json.loads((root / "states" / f"{cc}.json").read_text("utf-8"))
    if here.get("none"):
        return {"state": cc, "verdict": "none"}
    table = root / "countries" / cc / "table.json"
    if table.exists():                              # its own job asks its source, or a person does
        table = json.loads(table.read_text("utf-8"))
        why = table.get("ask_first") or table.get("by_hand")
        return {"state": cc, "verdict": "by hand", "why": why} if why else {"state": cc, "verdict": "built"}
    fetch = Fetcher(cache / "_scout" / cc, ai=ai, tries=2, timeout=40, pause=1)
    out = {"state": cc, **ask(fetch, here.get("sample") or here["site"], here.get("has"), data=here.get("data"))}
    if out["verdict"] == "other" and not here.get("has"):
        out["why"] = "nobody has found an act there yet"
    if here.get("forbids") and out["verdict"] in ("text", "pdf"):                 # its own words, and they are followed
        out.update(verdict="forbids", why=f'"{here["forbids"]}"')
    if here.get("then"):
        out["then"] = ask(fetch, here["then"], here.get("then_has") or here.get("has"), data=here.get("then_data"))["verdict"]
    return out


def seen(root):
    """What the scout wrote last time, by state."""
    f = root / "states" / "scout.jsonl"
    return {r["state"]: r for r in map(json.loads, f.read_text("utf-8").splitlines())} if f.exists() else {}


def _write(root, rows):
    text = "".join(json.dumps(rows[c], ensure_ascii=False) + "\n" for c in sorted(rows))
    (root / "states" / "scout.jsonl").write_text(text, "utf-8", newline="\n")


def asked(root, answered, silent):
    """After a run of the countries: which of them answered, and which did not, each with the day that began."""
    rows, today = seen(root), time.strftime("%Y-%m-%d", time.gmtime())
    for cc in [*answered, *silent]:
        verdict = "silent" if cc in silent else "built"
        if rows.get(cc, {}).get("verdict") != verdict:
            rows[cc] = {"state": cc, "since": today, "verdict": verdict}
    _write(root, rows)
    return [(cc, r["since"]) for cc, r in sorted(rows.items()) if r["verdict"] == "silent"]


def scout(root, codes, cache, ai=False, jobs=8, write=False):
    """Every state asked, side by side; each site is asked by one of us at a time. An answer keeps the day it began."""
    before, today = seen(root), time.strftime("%Y-%m-%d", time.gmtime())
    with ThreadPoolExecutor(jobs) as pool:
        for cc, got in zip(codes, pool.map(lambda c: state(root, c, cache, ai), codes)):
            old = before.get(cc, {})
            if got["verdict"] == "built" and old.get("verdict") == "silent":
                yield cc, old, None                 # only its own job can say that it answers again
                continue
            same = all(old.get(k) == got.get(k) for k in ("verdict", "form", "then", "why"))
            before[cc] = {"state": cc, "since": old["since"] if same else today, **{k: v for k, v in got.items() if k != "state"}}
            if same:                                # a page that grows by a word is not news
                before[cc] = old
            yield cc, before[cc], None if same else old.get("verdict")
    if write:
        _write(root, before)


def page(url, cache, find=None, links=None, raw=False, start=0, size=1500, data=None, fresh=False):
    """One address as a program sees it: what an agent needs to find the law on a site, in a few lines."""
    fetch = Fetcher(cache / "_look", ai=True, tries=2, timeout=40, pause=3)
    try:
        d = fetch(url, data=data, fresh=fresh)
    except Refused as e:
        return f"REFUSED: {e}"
    except (urllib.error.URLError, TimeoutError, ConnectionError, OSError) as e:
        return f"NO ANSWER: {e}"
    form, text = plain(d.data)
    text = d.data.decode("utf-8", "replace") if raw else re.sub(r"\s*\n\s*", "\n", re.sub(r"[ \t\xa0]+", " ", text or ""))
    out = [f"{d.status}  {form}  {len(d.data):,} bytes  {len(words(text)):,} letters, in {len(text):,} characters (--from goes up to that)  {url}"]
    if links is not None and form == "html":
        try:
            root = parse(d.data, "html")
        except (UnicodeDecodeError, LookupError):
            root = parse(d.data, "html", "latin-1")
        seen = {}
        for n in root.every():
            at = n.attrs.get("href") or n.attrs.get("src")
            if at:
                seen.setdefault(urllib.parse.urljoin(url, at), " ".join(n.text().split())[:90])
        found = [(a, t) for a, t in seen.items() if re.search(links, a + " " + t, re.I) and not re.search(r"\.(css|png|jpe?g|gif|svg|ico|woff2?)(\?|$)", a, re.I)]
        out += [f"  {t or '-'}  ->  {a}" for a, t in found[:40]] + [f"  ({len(found)} of {len(seen)} links fit)"]
    elif find:
        hits = list(re.finditer(find, text, re.I))
        out += [f"  [{m.start()}] ..." + " ".join(text[max(0, m.start() - 120):m.end() + 200].split()) + "..." for m in hits[:8]] + [f"  ({len(hits)} matches)"]
    else:
        out.append(text[start:start + size])
    return "\n".join(out)
