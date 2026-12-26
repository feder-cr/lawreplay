import argparse
import json
import pathlib
import re
import sys
import time

from . import arrange, build, check, compare, gitlog, lists, log as L, nation, read, scout
from .fetch import away
from .text import line, printed

ROOT = build.ROOT
NO_ANSWER, NOT_NOW = 75, 76                         # exit codes of `run`: the site does not answer; it wants programs at another hour


DATES = {"published": "; the publisher dates changes by the day they were published, not of effect",
         "enacted": "; the publisher dates changes by the day they were enacted, not of effect",
         "edition": "; a change has the day of the first edition that shows it, and took effect then or before"}


def say(act, files, problems):
    m = json.loads(files["act.json"])
    letters = [json.loads(x) for x in files["sources.jsonl"].splitlines()]
    total, kept = sum(s["letters"] for s in letters), sum(s["kept"] for s in letters)
    left = {}
    for s in letters:
        for k, v in s["left"].items():
            left[k] = left.get(k, 0) + v
    h, c = m["history"], m["causes"]
    print(f"{'PASS' if not problems else 'FAIL'}  {act['key']}  ({act['title'][:60]})")
    print(f"      text    {len(letters)} source documents, {total:,} letters: {kept:,} kept, {total - kept:,} left out "
          f"({', '.join(f'{k} {v:,}' for k, v in left.items()) or 'none'})")
    print(f"      time    {h['kind']}: {h['days']} days with a change, {h['from']} to {h['to']}"
          f"{DATES.get(m.get('dates'), '')}")
    if m.get("outdated"):
        print(f"      OLD     not the text in force today: {m['outdated']}")
    print(f"      cause   {c['named']} of {c['words']} changes of words name the act that made them; {c['changes'] - c['words']} of layout only")
    if m["notes"]:
        print(f"      notes   {m['notes']} notes of the publisher, kept apart")
    x = m.get("index")
    print(f"      index   {x['in_force'] + x['gone']} of the {x['listed']} provisions in the publisher's own index"
          f"{', ' + str(x['gone']) + ' of them repealed' if x['gone'] else ''}" if x else "      index   the publisher gives none")
    if any("log.jsonl" == n for n in files) and files["log.jsonl"]:
        for kind, last, holes in numbers(L.replay([json.loads(x) for x in files["log.jsonl"].splitlines()])):
            print(f"      number  {kind}: up to {last}, {'none missing' if not holes else 'MISSING ' + ', '.join(map(str, holes[:12]))}")
    if m["print"]:
        print(f"      print   {m['print']['day']}  words {m['print']['words'][:16]}  exact {m['print']['exact'][:16]}  ({m['print']['provisions']} provisions)")
    for p in problems[:12]:
        print("      !", p)


def numbers(state):
    """For each kind of provision numbered 1, 2, 3...: the last number, and those that are not there. A hole is a repealed
    article that the source no longer prints, or one that the table did not see."""
    kinds = {}
    for p in state:
        m = re.fullmatch(r"(.*?[a-z]+_)(\d+)(\W?[a-z]+)?", p["at"].rsplit("__", 1)[-1])
        if m:
            kinds.setdefault(p["at"][:len(p["at"]) - len(m[0])] + m[1], set()).add(int(m[2]))
    for kind, have in kinds.items():
        if len(have) > 4 and max(have) < 3 * len(have):
            yield kind.rstrip("_"), max(have), sorted(set(range(1, max(have))) - have)


def _act(corpus, name):
    where = corpus / name
    if not (where / "log.jsonl").exists():
        raise SystemExit(f"no act {name} in {corpus}: names look like it/costituzione")
    return json.loads((where / "act.json").read_text("utf-8")), [json.loads(x) for x in (where / "log.jsonl").read_text("utf-8").splitlines()]


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    a = argparse.ArgumentParser(prog="lawreplay", description="Same law, same day, same fingerprint.")
    a.add_argument("--corpus", default=ROOT / "corpus", type=pathlib.Path)
    a.add_argument("--cache", default=ROOT / ".sources", type=pathlib.Path)
    sub = a.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="fetch, read, build and check a country; an act is written only if it passes")
    r.add_argument("country")
    r.add_argument("--act", help="only this act")
    r.add_argument("--offline", action="store_true", help="only from the cache")
    r.add_argument("--jobs", type=int, default=1, help="documents read side by side")
    r.add_argument("--dry", action="store_true", help="do not write the corpus")
    k = sub.add_parser("look", help="where the text of a country's documents is, and the role it gets now")
    k.add_argument("country")
    k.add_argument("act")
    k.add_argument("--lines", action="store_true", help="every piece one by one, as the steps of `arrange` leave them")
    k.add_argument("--document", type=int, default=1, help="with --lines: which document")
    k.add_argument("--from", dest="start", type=int, default=1, help="with --lines: the first piece")
    k.add_argument("--size", type=int, default=60, help="with --lines: how many")
    k.add_argument("--find", help="with --lines: only the pieces that fit this regular expression")
    c = sub.add_parser("check", help="check a corpus with nothing but its own files")
    c.add_argument("country", nargs="?")
    sub.add_parser("lists", help="write STATES.md, corpus/README.md and the count in README.md")
    w = sub.add_parser("show", help="an act, or one provision, on a day: show it/costituzione 1990-01-01 art_9")
    w.add_argument("act")
    w.add_argument("day")
    w.add_argument("at", nargs="?")
    h = sub.add_parser("log", help="every change to an act or to one provision")
    h.add_argument("act")
    h.add_argument("at", nargs="?")
    m = sub.add_parser("compare", help="how much of the act is in somebody else's copy")
    m.add_argument("act")
    m.add_argument("day")
    m.add_argument("copy", nargs="+", type=pathlib.Path, help="files, or folders with everything in them")
    s = sub.add_parser("scout", help="ask the official source of every state for one act, and say what came back")
    s.add_argument("state", nargs="*", help="ISO codes; all of them if none is given")
    s.add_argument("--jobs", type=int, default=8)
    s.add_argument("--write", action="store_true", help="write states/scout.jsonl")
    s.add_argument("--ai", action="store_true", help="an AI agent is asking: obey what a site says to AI agents too")
    k = sub.add_parser("asked", help="write down which countries answered today; red if one has been silent for a week")
    k.add_argument("--answered", default="", help="codes, separated by spaces")
    k.add_argument("--silent", default="", help="codes, separated by spaces")
    q = sub.add_parser("page", help="one address as a program sees it")
    q.add_argument("url")
    q.add_argument("--find", help="only where this regular expression is found")
    q.add_argument("--links", help="only the links whose address or text fits this regular expression")
    q.add_argument("--raw", action="store_true", help="the source of the page, scripts and all")
    q.add_argument("--from", dest="start", type=int, default=0)
    q.add_argument("--size", type=int, default=1500)
    q.add_argument("--data", help="send this as a form (POST)")
    q.add_argument("--fresh", action="store_true", help="ask again, do not read the saved copy")
    g = sub.add_parser("git", help="write the history of an act as a git repository")
    g.add_argument("act")
    g.add_argument("folder", type=pathlib.Path)
    n = sub.add_parser("nation", help="all the law of a state as a git repository, one commit for each change")
    n.add_argument("country")
    n.add_argument("what", choices=["sources", "read", "join", "differences", "update", "law"])
    n.add_argument("args", nargs="*", help="read SOURCE OUT; join PIECE... REPOSITORY; differences REPOSITORY PIECE...; update REPOSITORY; law NAME REPOSITORY")
    n.add_argument("--jobs", type=int, default=4)
    n.add_argument("--cache", default=".sources/nation")
    n.add_argument("--expect", type=int, default=0, help="how many acts the publisher's own catalogue holds in this source")
    o = a.parse_args(argv)

    if o.cmd == "nation":
        return nation.main(o.country, o.what, o.args, o.jobs, o.cache, o.expect)

    if o.cmd == "run":
        try:
            _, out = build.run(o.country, o.corpus, o.cache, o.offline, not o.dry, o.act, o.jobs)
        except build.NotNow as e:
            print(f"NOT NOW  {o.country}: {e}. The record stays as it was.")
            return NOT_NOW
        except Exception as e:
            if not away(e):
                raise
            print(f"NO ANSWER  {o.country}: {type(e).__name__}: {e}. The record stays as it was.")
            return NO_ANSWER
        for act, files, problems in out:
            say(act, files, problems)
        return int(any(p for _, _, p in out) or not out)
    if o.cmd == "look":
        table, source = build.country(o.country)
        fetch = build.Fetcher(o.cache / o.country, False, table.get("pause", 0.25), table.get("ask_first"), programs=table.get("programs", ()))
        docs, seen = 0, {}
        for d in source.documents(next(a for a in table["acts"] if a["key"] == o.act), fetch):
            docs += 1                               # every document: an old version can hold what the last one does not
            for n, (path, role, node, text) in enumerate(read.pieces(arrange.document(d["doc"].data, table["read"]), table["read"]), 1):
                attrs = {k: v[:30] for k, v in node.attrs.items()}
                if o.lines:
                    if docs == o.document and n >= o.start and (not o.find or re.search(o.find, " ".join(text.split()))):
                        print(f"{n:6} {role:8} {path.split('/', 1)[-1]} {' '.join(f'{k}={v}' for k, v in attrs.items())}  {' '.join(text.split())[:120]!r}")
                        o.size -= 1
                        if not o.size:
                            return 0
                    continue
                row = seen.setdefault((path, role), [0, set(), line(text)[:70], attrs])
                row[0] += 1
                row[1].add(docs)
        if o.lines:
            return 0
        print(f"{docs} documents. Pieces of text, in how many documents, the role they get now, where they are, an example:")
        for (path, role), (n, where, sample, attrs) in seen.items():
            print(f"{n:7} {len(where):4}  {role:28} {path}  {attrs or ''}  {sample!r}")
        return 0
    if o.cmd == "check":
        acts = sorted(p.parent for p in o.corpus.glob(f"{o.country or '*'}/*/act.json"))
        red = 0
        for where in acts:
            problems = check.act(where)
            red += bool(problems)
            print(f"{'FAIL' if problems else 'PASS'}  {where.parent.name}/{where.name}")
            for p in problems[:12]:
                print("      !", p)
        print(f"{len(acts) - red} of {len(acts)} acts pass")
        return int(red > 0 or not acts)
    if o.cmd == "page":
        print(scout.page(o.url, o.cache, o.find, o.links, o.raw, o.start, o.size, o.data, o.fresh))
        return 0
    if o.cmd == "scout":
        codes = o.state or sorted(f.stem for f in (ROOT / "states").glob("*.json"))
        for cc in codes:
            here = json.loads((ROOT / "states" / f"{cc}.json").read_text("utf-8"))
            print(*(f"{cc} ! {w}\n" for w in scout.wrong(here)), sep="", end="")
        for cc, r, was in scout.scout(ROOT, codes, o.cache, o.ai, o.jobs, o.write):
            print(cc, r["verdict"], *(f"{k}={r[k]}" for k in ("form", "letters", "then", "why") if k in r), f"(was {was})" if was else "")
        return 0
    if o.cmd == "lists":
        print(lists.write(ROOT))
        return 0
    if o.cmd == "asked":
        late = scout.asked(ROOT, o.answered.split(), o.silent.split())
        for cc, since in late:
            print(f"{cc}: its source has not answered since {since}")
        return int(any(since < time.strftime("%Y-%m-%d", time.gmtime(time.time() - 7 * 86400)) for _, since in late))
    meta, log = _act(o.corpus, o.act)
    if o.cmd == "show":
        if meta.get("outdated"):
            print(f"NOT THE TEXT IN FORCE TODAY: {meta['outdated']}\n")
        said, f = {}, o.corpus / o.act / "notes.jsonl"
        for n in map(json.loads, f.read_text("utf-8").splitlines() if f.exists() else ()):
            if L.when(n) <= o.day:
                said[n["at"]] = n.get("text")
        for p in L.replay(log, o.day):
            if not o.at or p["at"] == o.at:
                print(printed(p))
                if said.get(p["at"]):
                    print("\n    The publisher notes, and this is not law:\n    " + said[p["at"]].replace("\n", "\n    "))
                print()
    elif o.cmd == "log":
        for s in log:
            if not o.at or s["at"] == o.at:
                print(L.when(s), s["at"], "not in force" if s.get("gone") else "", *(s.get("by") or ["-"]))
    elif o.cmd == "compare":
        cc = o.act.split("/")[0]
        table = json.loads((ROOT / "countries" / cc / "table.json").read_text("utf-8"))
        files = [f for c in o.copy for f in ([c] if c.is_file() else sorted(x for x in c.rglob("*") if x.is_file()))]
        r = compare.copy(log, o.day, "\n".join(compare.plain(f.read_text("utf-8", "replace")) for f in files), table["read"].get("clean", ()))
        absent = [m for m in r["missing"] if m[1] > m[2] / 2]
        print(f"{r['share']:.1%} of the {r['letters']:,} letters of {o.act} on {o.day} are in the copy; {len(absent)} provisions are missing")
        for at, lost, of in sorted(r["missing"], key=lambda m: -m[1])[:20]:
            print(f"      {at}: {lost:,} of {of:,} letters not found")
        print(f"{sum(map(len, r['extra'])):,} of the {r['copy']:,} letters of the copy are not in the act (notes, headings, or another text):")
        for x in r["extra"][:8]:
            print(f"      {len(x):6,}  {x[:90]}")
        return int(r["share"] < 0.99)
    elif o.cmd == "git":
        gitlog.export(o.act.split("/")[1], meta["title"], log, o.folder)
        print(f"written: {o.folder}")
    return 0
