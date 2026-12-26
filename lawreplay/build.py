"""One country: fetch, read, write the log, check it (SPEC.md, sections 5 to 7)."""
import gzip
import importlib.metadata
import importlib.util
import itertools
import json
import multiprocessing
import pathlib
import time
from collections import Counter

from . import SPEC, log as L
from .arrange import document, tree
from .fetch import Doc, Fetcher
from .read import read
from .text import printed, sha, words
from .tree import NotTheDocument, light

HEAVY = 3_000_000                                   # bytes: a PDF above this is mostly pictures

ROOT = pathlib.Path(__file__).resolve().parent.parent


def country(cc):
    here = ROOT / "countries" / cc
    table = json.loads((here / "table.json").read_text("utf-8"))
    table["code"] = cc
    code, is_pdf = here / "source.py", table["read"].get("format") == "pdf"
    if not code.exists():
        code = ROOT / "lawreplay" / "simple.py"
    parts = ["text", "tree", "arrange", "read", "log", "build", *(["pdf"] if is_pdf else [])]
    made_by = [here / "table.json", code, *(ROOT / "lawreplay" / f"{m}.py" for m in parts)]
    reader = "pypdfium2 " + importlib.metadata.version("pypdfium2") if is_pdf else ""
    table["method"] = sha("".join(f.read_text("utf-8") for f in made_by) + reader)[:16]
    spec = importlib.util.spec_from_file_location(f"countries.{cc}.source", code)
    source = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(source)
    return table, source


def _read(job):
    """One document, in a process of its own: what it says, and the acts its notes cite."""
    data, table, source, hint = job
    if isinstance(source, str):
        table, source = country(source)
    reading = read(document(data, table["read"]), table["read"])
    causes = None
    if hasattr(source, "causes"):
        causes = source.causes(reading) if hint is None else source.causes(reading, hint)
    reading.root, reading.nodes = None, {}
    return reading, causes


def _documents(source, act, fetch, kept):
    """What the source gives. If it keeps only today's text, the documents kept here from other days come first."""
    for d in source.documents(act, fetch):
        for k in kept if d.get("holds") == "today" else ():
            yield {"doc": Doc(k["url"], k["data"], k["retrieved"], d["doc"].shape), "holds": "today", "kept": True}
        if not any(k["sha256"] == d["doc"].sha256 for k in kept if d.get("holds") == "today"):
            yield d


def _readings(table, source, act, fetch, jobs, kept):
    """Each document with its reading, in order. Documents do not depend on each other, so they are read side by side."""
    docs = _documents(source, act, fetch, kept)
    if jobs < 2:
        for d in docs:
            yield d, *_read((d["doc"].data, table, source, d.get("hint")))
        return
    with multiprocessing.Pool(jobs) as pool:
        while batch := list(itertools.islice(docs, jobs * 2)):      # a few at a time: a code can weigh a gigabyte
            for d, (reading, causes) in zip(batch, pool.map(_read, [(d["doc"].data, None, table["code"], d.get("hint")) for d in batch], 1)):
                yield d, reading, causes


def build_act(table, source, act, fetch, kept=(), jobs=1):
    """Everything the corpus says about one act, as {file name: content}, with the list of problems found. `kept` are the
    documents of other days that the corpus holds, when the publisher does not."""
    b, sources, problems, today_only, documents = L.Builder(), [], [], False, {}
    asked = getattr(fetch, "asked", None)
    for d, reading, causes in _readings(table, source, act, fetch, jobs, kept):
        doc = d["doc"]
        row = {**doc.record(), "letters": reading.all, "kept": reading.kept, "left": dict(sorted(reading.left.items()))}
        problems += [f"{doc.url}: {u}" for u in reading.unknown[:20]]
        if reading.all != reading.kept + sum(reading.left.values()):
            problems.append(f"{doc.url}: {reading.all} letters in the source, {reading.kept + sum(reading.left.values())} accounted for")
        if not reading.provisions:
            if d.get("holds") == "today":           # the page of yesterday had a law in it
                raise NotTheDocument(f"{doc.url} has nothing of the act in it")
            problems.append(f"{doc.url}: no provision found")
        src = doc.sha256[:16]
        if d.get("holds") == "history":
            b.history(reading, src)
        elif d.get("holds") == "today":
            here, said = {p.at for p in reading.provisions}, len(b.log) + len(b.notes)
            lost = [at for at in b.order if at not in here and not b.last[at].get("gone")]
            if len(lost) > max(3, len(b.order) / 5):
                problems.append(f"{doc.url}: {len(lost)} of {len(b.order)} provisions are not there any more ({', '.join(lost[:4])}...): "
                                "a page cut short, or a new law; a person must look")
            today_only = True
            b.snapshot(reading, src, seen=doc.retrieved, by=d.get("by"))
            if said and len(b.log) + len(b.notes) == said and not d.get("kept"):
                b.want.pop()                        # nothing new: this copy is not one more proof of anything
                continue
            heavy = table["read"].get("format") == "pdf" and len(doc.raw) > HEAVY
            documents[f"documents/{src}.gz"] = light(doc, tree(doc.data, table["read"])) if heavy else doc.raw
        else:
            b.snapshot(reading, src, d["day"], by=d.get("by"), published=d.get("published"), causes=causes)
        sources.append(row)
    log = b.done()
    if act.get("has") and words(act["has"]) not in words("".join(printed(p) for p in L.replay(log))):
        problems.append(f"the act does not say {act['has'][:60]!r}: it is not all there")
    problems += b.problems
    if asked is not None and fetch.asked == asked:
        problems.append("no request is marked fresh: a new run would read the cache and never learn of a change")
    try:
        listed = source.index(act, fetch) if hasattr(source, "index") else None
    except FileNotFoundError as e:
        listed = None
        problems.append(f"the publisher's own index: {e}")
    if listed is not None and not b.problems:
        held, known = {p["at"] for p in L.replay(log)}, {s["at"] for s in log}
        lost = [at for at in listed if at not in known]
        problems += [f"the publisher's own index lists {at}, the log says nothing about it" for at in lost[:20]]
        if not listed:
            problems.append("the publisher's own index is empty")
    rows = list(L.prints(log)) if not b.problems else []
    first = L.when(log[0]) if log else None
    changes, real, was = 0, [], {}                  # real: the words change, or the provision comes or goes
    for s in log:
        if L.when(s) != first:
            old = was.get(s["at"])
            changes += 1
            if old is None or bool(old.get("gone")) != bool(s.get("gone")) or words(printed(old)) != words(printed(s)):
                real.append(s)
        was[s["at"]] = s
    meta = {"lawreplay": SPEC, "id": act["id"], "title": act["title"], "country": table["country"], "language": table["language"],
            **{k: table[k] for k in ("publisher", "site", "licence", "official") if table.get(k)},
            **{k: act[k] for k in ("same_as", "enacted", "published", "dates", "outdated", "gaps", "known_errors") if act.get(k)},
            "history": {"kind": "today only" if today_only else f"{'some' if act.get('some') else 'every'} version published by the source",
                        "from": rows[0][0] if rows else None, "to": rows[-1][0] if rows else None, "days": len(rows)},
            "causes": {"changes": changes, "words": len(real), "named": sum(1 for s in real if s.get("by"))},
            "index": None if listed is None or b.problems else
            {"listed": len(listed), "in_force": sum(at in held for at in listed), "gone": sum(at in known - held for at in listed)},
            "notes": len(b.notes),
            "method": table["method"],
            "print": {"day": rows[-1][0], "words": rows[-1][2], "exact": rows[-1][3], "provisions": rows[-1][1]} if rows else None}
    files = {"act.json": json.dumps(meta, ensure_ascii=False, indent=1) + "\n",
             "log.jsonl": "".join(L.dump(s) + "\n" for s in log),
             "sources.jsonl": "".join(json.dumps(s, ensure_ascii=False) + "\n" for s in sources),
             "prints.tsv": "day\tprovisions\twords\texact\n" + "".join("\t".join(map(str, r)) + "\n" for r in rows)}
    if b.notes:
        files["notes.jsonl"] = "".join(L.dump(n) + "\n" for n in b.notes)
    return {**files, **documents}, problems


def _old_log(where):
    f = where / "log.jsonl"
    return [json.loads(x) for x in f.read_text("utf-8").splitlines()] if f.exists() else []


def kept(where):
    """The documents a corpus holds for an act, because its publisher keeps only today's text."""
    f = where / "sources.jsonl"
    rows = [json.loads(x) for x in f.read_text("utf-8").splitlines()] if (where / "documents").exists() else []
    return [{**r, "data": gzip.decompress((where / "documents" / f"{r['sha256'][:16]}.gz").read_bytes())} for r in rows]


def corrections(old, new):
    """What the publisher now says differently about the past: a line of the old log that the new one does not have."""
    if not old:
        return [], []
    said, says = ([L.dump({**s, "src": None}) for s in log] for log in (old, new))
    before, now, last = set(said), set(says), L.when(old[-1])
    return [s for s, d in zip(old, said) if d not in now], [s for s, d in zip(new, says) if d not in before and L.when(s) <= last]


class NotNow(Exception):
    """The publisher asks programs to come at another hour."""


def open_now(table, now):
    """Is this one of the hours (UTC) in which the publisher wants programs? They can go over midnight."""
    first, last = table["hours"]["utc"] if "hours" in table else ("00:00", "24:00")
    return first <= now < last if first < last else now >= first or now < last


def run(cc, corpus, cache, offline=False, write=True, only=None, jobs=1):
    """Build every act of a country. Nothing is written for an act that has a problem."""
    table, source = country(cc)
    if not offline and not open_now(table, time.strftime("%H:%M", time.gmtime())):
        raise NotNow(table["hours"]["why"])
    fetch = Fetcher(pathlib.Path(cache) / cc, offline, table.get("pause", 0.25), table.get("ask_first"), programs=table.get("programs", ()))
    out, bad = [], Counter()
    for act in table["acts"]:
        if only and act["key"] != only:
            continue
        where = pathlib.Path(corpus) / cc / act["key"]
        old = _old_log(where)
        files, problems = build_act(table, source, act, fetch, kept(where), jobs)
        if not problems and write:
            gone, came = corrections(old, [json.loads(x) for x in files["log.jsonl"].splitlines()])
            where.mkdir(parents=True, exist_ok=True)
            if gone or came:                        # the past reads differently: say so, and whose doing it is
                before = json.loads((where / "act.json").read_text("utf-8")).get("method")
                with open(where / "corrections.jsonl", "a", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps({"seen": time.strftime("%Y-%m-%d", time.gmtime()),
                                        "who": "publisher" if before == table["method"] else "method",
                                        "was": gone, "is": came}, ensure_ascii=False) + "\n")
            if "notes.jsonl" not in files:
                (where / "notes.jsonl").unlink(missing_ok=True)
            for name, body in files.items():
                if isinstance(body, str):
                    (where / name).write_text(body, "utf-8", newline="\n")
                elif not (where / name).exists():
                    (where / name).parent.mkdir(exist_ok=True)
                    (where / name).write_bytes(gzip.compress(body, mtime=0))
        bad[act["key"]] = len(problems)
        out.append((act, files, problems))
    return table, out
