"""Download once, keep the bytes, record their hash. One request at a time per site, with a pause."""
import gzip
import hashlib
import http.client
import http.cookiejar
import io
import json
import pathlib
import re
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile

from .tree import LIGHT, NotTheDocument

AGENT = "Mozilla/5.0 (compatible; lawreplay/0.1; open law standard)"
AI = ("claude-user", "claudebot", "claude-web", "anthropic-ai")     # the names of the agent that may be at the keyboard


class Refused(Exception):
    """The site closes this address to programs."""


def robots(text, name="lawreplay", other="*"):
    """The rules of a robots.txt for us (RFC 9309): the group with our name, or else the one for everybody."""
    groups, names, fresh = {}, [], True
    for raw in text.splitlines():
        key, _, value = raw.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if key == "user-agent":
            names = [value.lower()] if fresh else [*names, value.lower()]
            fresh = False
            groups.setdefault(value.lower(), [])
        elif key in ("allow", "disallow", "crawl-delay") and names:
            fresh = True
            for n in names:
                groups[n].append((key, value))
    return groups.get(name, groups.get(other, []))


def closed(rules, path):
    """The longest rule that fits the path decides; `*` stands for anything, `$` for the end."""
    best = (0, "allow")
    for key, value in rules:
        if key == "crawl-delay" or not value:
            continue
        rx = "".join(".*" if c == "*" else "$" if c == "$" and i == len(value) - 1 else re.escape(c) for i, c in enumerate(value))
        if re.match(rx, path) and (len(value), key == "allow") > (best[0], best[1] == "allow"):
            best = (len(value), key)
    return best[1] == "disallow"


def delay(rules):
    """The pause a site asks for, in seconds."""
    return max([0.0, *(float(v) for k, v in rules if k == "crawl-delay" and re.fullmatch(r"\d+(\.\d+)?", v))])


class Doc:
    def __init__(self, url, data, retrieved, shape=None):
        """`raw` is what the publisher sent; `data` is the form in which it is read."""
        self.url, self.raw, self.retrieved, self.shape = url, data, retrieved, shape
        read = LIGHT.match(data)                    # a heavy PDF of another day: its lines, and the fingerprint it had
        self.sha256, self.size = (read[1].decode(), int(read[2])) if read else (hashlib.sha256(data).hexdigest(), len(data))
        self.data = shape(data) if shape and not read else data

    def names(self):
        """The XML files inside, when the document is a zip."""
        return [n for n in zipfile.ZipFile(io.BytesIO(self.data)).namelist() if n.endswith(".xml")]

    def record(self):
        return {"sha256": self.sha256, "url": self.url, "bytes": self.size, "retrieved": self.retrieved}


def away(e):
    """Is this a site that does not answer, or turns us away for now? Then nothing is known, and nothing is wrong here."""
    if isinstance(e, urllib.error.HTTPError):
        return e.code in (401, 403, 429) or e.code >= 500
    return isinstance(e, (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException, NotTheDocument))


class _Trust:
    """Certificates, checked as a browser does. Nothing is accepted that does not lead to a known authority."""

    def __init__(self):
        self.context, self.mended = ssl.create_default_context(), set()
        self.context.verify_flags &= ~getattr(ssl, "VERIFY_X509_PARTIAL_CHAIN", 0)      # a link found below is not an authority
        try:                                        # Windows shows Python only the authorities it has met so far
            import certifi
            self.context.load_verify_locations(certifi.where())
        except ImportError:
            pass

    def mend(self, host, error):
        """Many servers forget to send the middle link of their chain. The certificate says where it is; True if found."""
        if host in self.mended or not isinstance(getattr(error, "reason", None), ssl.SSLCertVerificationError):
            return False
        self.mended.add(host)
        name, _, port = host.partition(":")
        try:
            der = ssl.PEM_cert_to_DER_cert(ssl.get_server_certificate((name, int(port or 443)), timeout=20))
            for _ in range(3):                      # leaf, link, link
                m = re.search(rb"\x2b\x06\x01\x05\x05\x07\x30\x02\x86(.)", der, re.S)        # RFC 5280, 4.2.2.1: id-ad-caIssuers
                if not m:
                    break
                with urllib.request.urlopen(der[m.end():m.end() + m[1][0]].decode("ascii"), timeout=20) as r:
                    der = r.read()
                der = ssl.PEM_cert_to_DER_cert(der.decode("ascii")) if der[:5] == b"-----" else der
                self.context.load_verify_locations(cadata=der)
        except (OSError, ValueError):               # ssl.SSLError is an OSError
            pass
        return True


class _Follow(urllib.request.HTTPRedirectHandler):
    """A redirect leads to an address like any other: its robots.txt is read too."""

    def __init__(self, fetcher):
        self.fetcher = fetcher

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not urllib.parse.urlsplit(req.full_url).path.endswith("/robots.txt"):
            self.fetcher.may(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Fetcher:
    def __init__(self, cache, offline=False, pause=0.25, by_hand=None, ai=False, tries=5, timeout=60, programs=()):
        """`by_hand`: the table says why its site has to be asked first. A person ran this, so go on, slowly.
        `ai`: an AI agent is asking, so what a site closes to AI agents is closed too.
        `programs`: hosts that the publisher's own guide gives to programs; one of them may have no readable robots.txt."""
        self.cache, self.offline, self.pause, self.by_hand, self.rules = pathlib.Path(cache), offline, pause, by_hand, {}
        self.ai, self.tries, self.timeout, self.programs = ai, tries, timeout, programs
        self.trust = _Trust()
        self.jar = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), _Follow(self),
                                               urllib.request.HTTPSHandler(context=self.trust.context))
        self.last, self.lock, self.recent = {}, threading.Lock(), (None, None)
        self.asked = 0                              # requests that go to the site at every run: lists, living documents
        self.new = set()                            # what came in this run: until its end, one address has one answer
        self.cache.mkdir(parents=True, exist_ok=True)

    def __call__(self, url, data=None, headers=None, method=None, fresh=False, only=None, shape=None):
        """`only`: a function that takes the document out of an archive. `shape`: one that puts it in another form to be
        read; the hash and the size stay those of what the publisher sent."""
        key = hashlib.sha256(json.dumps([url, data, method]).encode()).hexdigest()[:24]
        body, meta = self.cache / f"{key}.bin", self.cache / f"{key}.json"
        self.asked += bool(fresh or data)
        if body.exists() and meta.exists() and (self.offline or not fresh or key in self.new):
            m = json.loads(meta.read_text("utf-8"))
            raw = self.recent[1] if self.recent[0] == key else body.read_bytes()
        elif self.offline:
            raise FileNotFoundError(f"not in the cache, and offline: {url}")
        else:
            raw, status, extra = self._get(url, data, headers or {}, method)
            m = {"url": url, "data": data, "retrieved": time.strftime("%Y-%m-%d", time.gmtime()), "status": status, "headers": extra}
            body.write_bytes(raw)
            meta.write_text(json.dumps(m), "utf-8")
            self.new.add(key)
        self.recent = (key, raw)                    # many documents of one zip: read it once
        d = Doc(url, only(raw) if only else raw, m["retrieved"], shape)
        d.status, d.headers = m["status"], m["headers"]
        return d

    def latest(self, field):
        """Offline: the value a request of the last online run had in `field` (a date, usually)."""
        sent = [json.loads(f.read_text("utf-8")).get("data") for f in self.cache.glob("*.json")]
        return max(d[field] for d in sent if isinstance(d, dict) and field in d)

    def _rules(self, parts):
        """What robots.txt says to us, and to an AI agent if one is asking. No such file closes nothing; one that
        cannot be read because the site is in trouble closes everything (RFC 9309, 2.3.1.4)."""
        if parts.netloc not in self.rules:
            ask = urllib.request.Request(f"{parts.scheme}://{parts.netloc}/robots.txt", headers={"User-Agent": AGENT})
            for attempt in range(3):
                try:
                    with self.jar.open(ask, timeout=20) as r:
                        text = r.read().decode("utf-8", "replace") if "html" not in r.headers.get("Content-Type", "") else ""
                    break
                except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                    if isinstance(e, urllib.error.HTTPError) and e.code < 500 or parts.netloc in self.programs:
                        text = ""
                        break
                    if not self.trust.mend(parts.netloc, e):
                        if attempt == 2 or attempt == self.tries:
                            raise
                        time.sleep(2 ** attempt)
            self.rules[parts.netloc] = [robots(text), *(robots(text, name, None) for name in AI if self.ai)]
        return self.rules[parts.netloc]

    def may(self, url):
        """The pause to keep on the way to an address, or Refused if the site closes it to us."""
        parts = urllib.parse.urlsplit(url)
        rules, *ai = self._rules(parts)
        path = (parts.path or "/") + ("?" + parts.query if parts.query else "")
        if closed(rules, path) and not self.by_hand:
            raise Refused(f"robots.txt of {parts.netloc} closes {parts.path} to programs: ask the publisher, and say it in the table (ask_first)")
        if any(closed(r, path) for r in ai):
            raise Refused(f"robots.txt of {parts.netloc} closes {parts.path} to AI agents: a person can go on, an AI agent cannot")
        return max(self.pause, delay(rules))

    def _get(self, url, data, headers, method):
        url = urllib.parse.quote(url, safe="%/:?#[]@!$&'()*+,;=~|")         # an address may be written in any script
        host, pause = urllib.parse.urlsplit(url).netloc, self.may(url)
        payload = json.dumps(data).encode() if isinstance(data, (dict, list)) else data.encode() if data is not None else None
        kind = {"Content-Type": "application/x-www-form-urlencoded" if isinstance(data, str) else "application/json"} if payload else {}
        h = {"User-Agent": AGENT, "Accept-Encoding": "gzip", **kind, **headers}
        for attempt in range(self.tries):
            with self.lock:
                wait = self.last.get(host, 0) + pause - time.time()
                self.last[host] = time.time() + max(0, wait)
            time.sleep(max(0, wait))
            try:
                with self.jar.open(urllib.request.Request(url, payload, h, method=method), timeout=self.timeout) as r:
                    raw = r.read()
                    raw = gzip.decompress(raw) if r.headers.get("Content-Encoding") == "gzip" else raw
                    return raw, r.status, {k.lower(): v for k, v in r.headers.items() if k.lower().startswith("x-")}
            except urllib.error.HTTPError as e:
                if e.code == 303:
                    return b"", 303, {k.lower(): v for k, v in e.headers.items() if k.lower().startswith("x-")}
                if e.code not in (429, 500, 502, 503, 504) or attempt == self.tries - 1:
                    raise
            except (urllib.error.URLError, TimeoutError, ConnectionError):
                if attempt == self.tries - 1:
                    raise
            time.sleep(2 ** attempt)
