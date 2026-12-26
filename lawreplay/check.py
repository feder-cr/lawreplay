"""Check a published corpus with nothing but its own files (SPEC.md, section 7). No network, no source documents."""
import datetime
import gzip
import json
import pathlib
import re

from . import SPEC, log as L
from .fetch import Doc
from .text import line

_AT = re.compile(r"[^\W_][\w.\-]*(?:__[\w.\-]+)*")


def _date(s):
    try:
        return s is None or bool(re.fullmatch(r"\d{4}-\d\d-\d\d", s)) and bool(datetime.date.fromisoformat(s))
    except ValueError:
        return False


def statements(log):
    """What is wrong with the lines themselves."""
    known, last, seen, order = {}, "", set(), []
    for i, s in enumerate(log, 1):
        def bad(what):
            return f"line {i}: {what}"
        if set(s) - set(L.KEYS):
            yield bad(f"unknown key {sorted(set(s) - set(L.KEYS))}")
        if any(v in (None, "", []) for v in s.values()) or s.get("gone", True) is not True:
            yield bad("an empty value is written as a missing key, and `gone` is only ever true")
        if not re.fullmatch(r"[0-9a-f]{16}", s.get("src", "")):
            yield bad("`src` must name the document that says this")
        if s.get("by", []) != sorted(set(s.get("by", []))):
            yield bad("`by` is not in order, or repeats itself")
        if not _AT.fullmatch(s.get("at", "")):
            yield bad(f"not a provision name: {s.get('at')!r}")
        if bool(s.get("from")) == bool(s.get("seen")) or not all(_date(s.get(k)) for k in ("from", "seen", "published")):
            yield bad("needs one real day, in `from` or in `seen`")
            continue
        if s.get("gone") and s.get("text") or not (s.get("gone") or s.get("text") or s.get("heading") or s.get("num")):
            yield bad("says nothing, or says a text for a provision that is gone")
        for k in ("num", "heading"):
            if s.get(k) and line(s[k]) != s[k]:
                yield bad(f"`{k}` is not canonical text")
        if s.get("text") and any(line(x) != x or not x for x in s["text"].split("\n")):
            yield bad("`text` is not canonical text")
        if L.when(s) < last:
            yield bad(f"{L.when(s)} comes after {last}")
        after = s.get("after")
        if after and after != L.FIRST and (after not in known or after == s["at"]):
            yield bad(f"stands after {after}, which is not there")
            continue
        if after:
            with_it, without = list(order), list(order)
            L.place(with_it, s["at"], after)
            L.place(without, s["at"], None)
            if with_it == without:
                yield bad("`after` moves nothing")
        elif s["at"] in known and L.same(known[s["at"]], s):
            yield bad("changes nothing")
        L.place(order, s["at"], after)
        if (L.when(s), s["at"]) in seen:
            yield bad(f"a second statement on {s['at']} for {L.when(s)}")
        seen.add((L.when(s), s["at"]))
        known[s["at"]] = s
        last = L.when(s)


def act(where):
    """Every problem of one act of a corpus."""
    where = pathlib.Path(where)
    read = {n: (where / n).read_text("utf-8") for n in ("act.json", "log.jsonl", "sources.jsonl", "prints.tsv")}
    meta, log = json.loads(read["act.json"]), [json.loads(x) for x in read["log.jsonl"].splitlines()]
    sources = [json.loads(x) for x in read["sources.jsonl"].splitlines()]
    out = list(statements(log))
    if meta.get("lawreplay") != SPEC:
        out.append(f"written for version {meta.get('lawreplay')}, this checker knows {SPEC}")
    if out:
        return out
    if "".join(L.dump(s) + "\n" for s in log) != read["log.jsonl"]:
        out.append("log.jsonl is not written in the standard form")
    rows = "day\tprovisions\twords\texact\n" + "".join("\t".join(map(str, r)) + "\n" for r in L.prints(log))
    if rows != read["prints.tsv"]:
        out.append("prints.tsv is not what the log gives")
    if meta["print"]["words"] != rows.splitlines()[-1].split("\t")[2]:
        out.append("act.json does not carry the last fingerprint")
    hashes = {s["sha256"][:16] for s in sources}
    if meta["history"]["kind"] == "today only":     # nobody else has the documents of the other days
        for s in sources:
            f = where / "documents" / f"{s['sha256'][:16]}.gz"
            if not f.exists() or Doc(s["url"], gzip.decompress(f.read_bytes()), s["retrieved"]).sha256 != s["sha256"]:
                out.append(f"{s['url']}: the document of {s['retrieved']} is not kept, or is not the one listed")
    if (where / "notes.jsonl").exists():
        names, last = {s["at"] for s in log}, ""
        for i, n in enumerate(map(json.loads, (where / "notes.jsonl").read_text("utf-8").splitlines()), 1):
            if set(n) - {"at", "from", "seen", "text", "src"} or n["at"] not in names or n["src"] not in hashes or L.when(n) < last \
                    or any(line(x) != x or not x for x in n.get("text", "-").split("\n")):
                out.append(f"notes.jsonl, line {i}: not a note on this act, or not canonical")
            last = L.when(n)
    out += [f"{s['at']} {L.when(s)}: its source document is not listed" for s in log if s.get("src") not in hashes]
    out += [f"{s['url']}: {s['letters'] - s['kept'] - sum(s['left'].values())} letters are not accounted for"
            for s in sources if s["letters"] != s["kept"] + sum(s["left"].values())]
    return out
