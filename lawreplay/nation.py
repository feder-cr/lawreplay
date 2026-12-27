"""All the law of a state as a git repository: a file is a law, a commit is a change of it (SPEC.md, section 9).

The work is cut in pieces that do not depend on each other. `pack` reads some acts, and leaves a git repository with the
text of every version of them and a list of commits to make; `join` puts the pieces together, in order of time.
"""
import collections
import datetime
import importlib.util
import io
import json
import multiprocessing
import os
import pathlib
import re
import shutil
import stat
import subprocess
import tarfile
import zipfile

from .text import printed, sha, words

FRONT = {"preface", "preamble", "conclusions"}
ALONE = re.compile(r"\(?[0-9a-z]{1,4}(-[a-z]+)?[.)]+")
FIRST = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
Act = collections.namedtuple("Act", "path id name title link")                      # name: what people call it
Version = collections.namedtuple("Version", "day state by src lost", defaults=[()])         # state: the provisions in force, in order;
# lost: days just before whose documents the publisher gives cut short, so that their changes are in this version


def clear(folder):
    """Git writes files that Windows does not let go of until they can be written."""
    def again(remove, path, _):
        os.chmod(path, stat.S_IWRITE)
        remove(path)
    if pathlib.Path(folder).exists():
        shutil.rmtree(folder, onerror=again)


# ---- one file

def _safe(s):
    """A line of law in Markdown: no letter is touched, and nothing in it is taken for a sign of the format."""
    return re.sub(r"^(?=[#>+-])", r"\\", re.sub(r"([\\`*_<\[\]])", r"\\\1", s))


def _whole(state):
    return "".join(map(_body, state)) if state else body(state)


def page(act, state):
    """The file of an act on one day."""
    out = [f"# {act.name}", *([_safe(act.title)] if act.title else []), f"[{act.id}]({act.link})" if act.link else act.id, "---"]
    return "\n\n".join(out) + "\n" + _whole(state)


NOTHING = "*Nessuna disposizione in vigore. · No provision in force.*"
CUT_SHORT = "The source gives the text of {d} cut short: what changed on that day is in this commit."


def body(state, nothing=NOTHING):
    out = []
    for p in state:
        lines = (p.get("text") or "").split("\n")
        head = [p[k] for k in ("num", "heading") if words(p.get(k) or "")] or ([lines.pop(0)] if len(lines[0]) < 40 and len(lines) > 1 and not ALONE.fullmatch(lines[0]) else [])
        if head:
            out.append(" · ".join(map(_safe, head)) if p["at"] in FRONT else f"## {' · '.join(map(_safe, head))}")
        for x in lines:
            if out and ALONE.fullmatch(out[-1]):    # the number of a comma, printed on a line of its own
                out[-1] += " " + _safe(x)
            elif x:
                out.append(_safe(x))
    return "".join(f"\n{x}\n" for x in out) or ("" if state else f"\n{nothing}\n")


def _each(work):
    """Do it once for each provision: from one version to the next most of them are the very same object."""
    done = {}

    def once(p):
        if id(p) not in done:
            if len(done) > 200_000:
                done.clear()
            done[id(p)] = p, work(p)                # the provision is kept, so that nothing else can take its id
        return done[id(p)][1]
    return once


_words = _each(lambda p: words(printed(p)))
_body = _each(lambda p: body([p]))
_true = _each(lambda p: words(_body(p).replace("\\", "")) == _words(p))


def said(state):
    return "".join(map(_words, state))


def _proved(state):
    """The file says what the source says: every letter, in the same order."""
    return all(map(_true, state))


# ---- what changed

def changes(versions):
    """The versions in which a word changes, each with the provisions that change. The first one is the law itself."""
    days = {}
    for v in versions:                              # two versions of one day: the later one counts, the causes add up
        days[v.day] = v._replace(by=list(dict.fromkeys([*days[v.day].by, *v.by]))) if v.day in days else v
    old = None
    for v in sorted(days.values(), key=lambda v: v.day):
        now = {p["at"]: _words(p) for p in v.state}
        what = None if old is None else [at for at in dict.fromkeys([*now, *old]) if now.get(at) != old.get(at)]
        if what is None or what:
            yield v, what
        old = now


def commit(act, v, what, call=str, label=str, words_for=("new", "repealed", "not said by the source", "as the source prints it now"),
           cut=CUT_SHORT, folds=False):
    """One commit, as a line of the list. `folds`: provisions, and acts, that are called the same are named once."""
    if what is None:
        title = f"{words_for[0]}" + (f": {act.title}" if act.title else "")
    elif all(p["at"] in FRONT for p in v.state):     # only the names of who signed it are left
        title = words_for[1]
    else:
        named = list(dict.fromkeys(map(call, what))) if folds else what
        title = ", ".join(named[:5] if folds else map(call, named[:5])) + (f" +{len(named) - 5}" if len(named) > 5 else "")
    title = f"{v.day} {act.name}, {title}"
    cited = [label(b) for b in v.by]
    if folds:                                                   # one act, written in two ways by the source
        cited = list(dict.fromkeys(cited))
    who = " + ".join(cited[:2]) + (f" + {len(cited) - 2}" if len(cited) > 2 else "") if v.by else act.name if what is None else words_for[2]
    text = (title if len(title) <= 160 else title[:157].rsplit(" ", 1)[0] + "...") + "\n\n" + "".join(f"{b}\n" for b in cited) + ("\n" if v.by else "") + \
        "".join(cut.format(d=d) + "\n" for d in v.lost) + ("\n" if v.lost else "") + \
        f"In-force: {v.day}\n" + "".join(f"Changed-by: {b}\n" for b in v.by) + f"Act: {act.id}\nWords: {sha(said(v.state))}\nSource: {v.src}\n"
    return {"day": v.day, "path": act.path, "who": re.sub(r"[<>\n]", "", who), "text": text, "print": sha(said(v.state))}


# ---- pieces

def made(act, versions, problems, **say):
    """The commits of one act, each with its file: (path, how many versions, [commit], problems)."""
    rows, bad = [], [f"{act.path}: {p}" for p in problems]
    for v, what in changes(versions):
        if not _proved(v.state):
            bad.append(f"{act.path}: the file of {v.day} does not say what the source says")
        rows.append({**commit(act, v, what, **say), "data": page(act, v.state).encode()})
    return act.path, len(versions), rows, bad


def pack(acts, where):
    """`acts` gives what `made` makes. Leaves `where`/objects.pack and `where`/commits.jsonl."""
    where = pathlib.Path(where)
    clear(where)
    where.mkdir(parents=True)
    repo, marks = where / "repo", where / "marks"
    subprocess.run(["git", "init", "-q", "--bare", str(repo)], check=True)
    git = subprocess.Popen(["git", "-C", str(repo), "-c", "fastimport.unpackLimit=0", "fast-import", "--quiet",
                            f"--export-marks={marks.resolve()}"], stdin=subprocess.PIPE)
    lines, bad, count = [], [], collections.Counter()
    for _, versions, rows, problems in acts:        # the versions of one act together: each is written as a change of the one before
        for r in rows:
            data = r.pop("data")
            lines.append(r)
            git.stdin.write(b"blob\nmark :%d\ndata %d\n" % (len(lines), len(data)) + data + b"\n")
        bad += problems
        count += collections.Counter(acts=1, versions=versions, commits=len(rows))
    git.stdin.close()
    if git.wait():
        raise RuntimeError("git fast-import failed")
    blobs = dict(x.split() for x in marks.read_text().splitlines())
    with open(where / "commits.jsonl", "w", encoding="utf-8", newline="\n") as f:
        for i, r in enumerate(lines, 1):
            f.write(json.dumps({**r, "blob": blobs[f":{i}"]}, ensure_ascii=False) + "\n")
    for p in (repo / "objects" / "pack").glob("*.pack"):
        shutil.move(p, where / "objects.pack")
    clear(repo)
    marks.unlink()
    (where / "problems.txt").write_text("".join(b + "\n" for b in bad), "utf-8")
    return count, bad


def stamp(day, n):
    """Git holds no date before 1970: older days are kept in order inside its first hours; the title says the real day."""
    t = datetime.datetime.fromisoformat(day + "T12:00:00+00:00")
    return int((t - FIRST).total_seconds()) if t > FIRST else min(n // 10, 43000)


def _path(p):
    return '"' + p.replace("\\", "\\\\").replace('"', '\\"') + '"'


def stream(rows, git, ref="refs/heads/main", parent=None, files=None, n=0):
    """Commits, oldest first, into git fast-import. `files`: {path: bytes} for the first one."""
    for r in rows:
        when, text = f"{stamp(r['day'], n)} +0000", r["text"].encode()
        head = f"commit {ref}\nauthor {r['who'].strip() or '-'} <law@lawreplay.invalid> {when}\ncommitter lawreplay <law@lawreplay.invalid> {when}\ndata {len(text)}\n"
        out = [head.encode(), text, b"\n"]
        if parent:
            out.append(f"from {parent}\n".encode())
        for path, data in (files or {}).items():
            out.append(f"M 100644 inline {_path(path)}\ndata {len(data)}\n".encode() + data + b"\n")
        parent = files = None
        for path, data in r.get("puts", {}).items():
            out.append(f"D {_path(path)}\n".encode() if data is None else f"M 100644 inline {_path(path)}\ndata {len(data)}\n".encode() + data + b"\n")
        if "data" in r:
            out.append(f"M 100644 inline {_path(r['path'])}\ndata {len(r['data'])}\n".encode() + r["data"] + b"\n")
        elif r.get("blob"):
            out.append(f"M 100644 {r['blob']} {_path(r['path'])}\n".encode())
        git.write(b"".join(out) + b"\n")
        n += 1
    return n


def _rows(where):
    with open(where / "commits.jsonl", encoding="utf-8") as f:
        return [json.loads(x) for x in f]


def _import(repo, rows, **how):
    git = subprocess.Popen(["git", "-C", str(repo), "-c", "fastimport.unpackLimit=0", "fast-import", "--quiet", "--force"], stdin=subprocess.PIPE)
    n = stream(rows, git.stdin, **how)
    git.stdin.close()
    if git.wait():
        raise RuntimeError("git fast-import failed")
    return n


def join(pieces, repo, last, about=None):
    """One repository from the pieces: all their commits up to the day `last`, in order of time. `about`: {path: bytes} of the
    first commit. The branch `state` holds what the next runs must know: the last commit of every act, and the days to come."""
    repo, rows = pathlib.Path(repo), []
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(repo)], check=True)
    for where in map(pathlib.Path, pieces):
        with open(where / "objects.pack", "rb") as f:
            subprocess.run(["git", "-C", str(repo), "index-pack", "--stdin"], stdin=f, stdout=subprocess.DEVNULL, check=True)
        rows += _rows(where)
    rows.sort(key=lambda r: (r["day"], r["path"]))
    twice = [k for k, n in collections.Counter((r["day"], r["path"]) for r in rows).items() if n > 1]
    if twice:
        raise ValueError(f"two pieces hold the same act: {twice[:3]}")
    later = [r for r in rows if r["day"] > last]
    first = [{"day": "1861-01-01", "who": "lawreplay", "text": "How this repository works\n"}] if about else []
    n = _import(repo, first + rows[:len(rows) - len(later)], files=about)
    acts = {r["path"]: [r["path"], r["day"], r["print"]] for r in rows[:len(rows) - len(later)]}
    empty = {p: last for w in map(pathlib.Path, pieces) if (w / "empty.txt").exists() for p in (w / "empty.txt").read_text("utf-8").split()}
    keep(repo, acts, {**empty, **{r["path"]: r["day"] for r in reversed(later)}}, last)
    return n, later


# ---- what the next run must know: a branch of its own, so that the history of the law holds only law

def keep(repo, acts, later, day):
    """`acts`: {path: [path, day of its last commit, print of its words]}; `later`: {path: the next day on which it changes}."""
    shelves = collections.defaultdict(list)
    for path, row in sorted(acts.items()):
        shelves["acts/" + (path.rsplit("/", 1)[0].replace("/", "-") if "/" in path else "acts") + ".tsv"].append("\t".join(row) + "\n")
    files = {k: "".join(v).encode() for k, v in shelves.items()}
    files["later.tsv"] = "".join(f"{d}\t{p}\n" for d, p in sorted((d, p) for p, d in later.items())).encode()
    files["last.txt"] = (day + "\n").encode()
    old = subprocess.run(["git", "-C", str(repo), "rev-parse", "-q", "--verify", "refs/heads/state"], capture_output=True, text=True).stdout.strip()
    _import(repo, [{"day": day, "who": "lawreplay", "text": f"State of {day}\n"}], ref="refs/heads/state", files=files, parent=old or None)


def kept(repo, ref="refs/heads/state"):
    tar = subprocess.run(["git", "-C", str(repo), "archive", "--format=tar", ref], capture_output=True, check=True).stdout
    with tarfile.open(fileobj=io.BytesIO(tar)) as t:
        files = {m.name: t.extractfile(m).read().decode() for m in t if m.isfile()}
    acts = {r[0]: r for name, text in files.items() if name.startswith("acts/") for r in (x.split("\t") for x in text.splitlines())}
    return acts, {p: d for d, p in (x.split("\t") for x in files["later.tsv"].splitlines())}, files["last.txt"].strip()


def update(repo, found, today, **say):
    """New commits on top of `main` for the acts in `found` (Act, versions, problems), and the state after them."""
    acts, later, _ = kept(repo)
    rows, bad, held = [], [], {}
    for act, versions, problems in found:
        bad += [f"{act.path}: {p}" for p in problems]
        if problems:
            continue
        done, now = acts.get(act.path), None
        later.pop(act.path, None)
        mine = []
        for v, what in changes(versions):
            r = commit(act, v, what, **say)
            r["data"] = page(act, v.state).encode()
            if not _proved(v.state):
                bad.append(f"{act.path}: the file of {v.day} does not say what the source says")
            if v.day > today:
                later.setdefault(act.path, v.day)
            elif not done or v.day > done[1]:
                mine.append(r)
            else:
                now = v, r
        if done and now and now[1]["print"] != done[2]:             # the source prints a past text in another way than before
            fixed = now[0]._replace(day=today, by=[])
            mine.insert(0, {**now[1], **commit(act, fixed, [], **say), "print": now[1]["print"]})
            mine[0]["text"] = mine[0]["text"].replace(f"{act.name}, ", f"{act.name}, {say['words_for'][3]}", 1)
        if mine:
            acts[act.path] = [act.path, mine[-1]["day"], mine[-1]["print"]]
        rows += mine
    if bad:
        return rows, bad
    rows.sort(key=lambda r: (r["day"], r["path"]))
    if rows:
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "refs/heads/main"], capture_output=True, text=True, check=True).stdout.strip()
        _import(repo, rows, parent=head)
    keep(repo, acts, later, today)
    return rows, bad


# ---- a repository for one law: a file is an article, so that each has a history of its own

def shelf(at, call=str, width=3, other="altro"):
    """The file of a provision: art_9 -> articoli/art-009.md, so that they stand in order."""
    m = re.fullmatch(r"(?:.*__)?art_(\d+)(.*)", at)
    name = f"art-{int(m[1]):0{width}}{m[2]}" if m else at
    return ("" if m else other + "/") + re.sub(r"[^\w.~-]+", "-", name) + ".md"


class Shape:
    """How the repository of one law is laid out, and the words in it that are not of the law. As it stands here: Italy.
    A repository in another language is a subclass (lawreplay/law.py)."""
    index, heading, other = "INDICE.md", "Indice", "altro"
    nothing = ""                                    # in the index, when no provision is in force
    how, cut, folds = "How this repository works", CUT_SHORT, False

    def width(self, versions):
        """How many figures the number of an article takes, so that the files stand in order."""
        return max([3, *(len(m[1]) for v in versions for p in v.state if (m := re.search(r"art_(\d+)", p["at"])))])

    def units(self, state):
        """[(key, [provisions])]: what each file holds."""
        return [(p["at"], [p]) for p in state]

    def path(self, at, width):
        return shelf(at, width=width, other=self.other)

    def text(self, at, parts):
        return _body(parts[0]).strip("\n")

    def proved(self, state):
        """The files say what the source says: every letter."""
        return _proved(state)


ITALY = Shape()


def leaves(state, call=str, width=3, shape=ITALY):
    """{path: bytes} of an act on one day: a file for each provision, and an index in the order of the law."""
    files, index = {}, []
    for at, parts in shape.units(state):
        path, text = shape.path(at, width), shape.text(at, parts)
        while path in files:                        # two parts of a law, each with its own article 1
            path = path[:-3] + "_.md"
        files[path] = (text + "\n").encode()
        first = " ".join(text.split("\n")[0].lstrip("# ").split()).replace("[", "").replace("]", "")
        index.append(f"- [{call(at) if at in FRONT or len(first) > 120 else first}]({path})")
    return {**files, shape.index: (f"# {shape.heading}\n\n" + ("\n".join(index) or shape.nothing) + "\n").encode()}


def single(act, versions, call, label, words_for, width=3, shape=ITALY):
    """The commits of one law, each with the files that it changes."""
    rows, was = [], {}
    for v, what in changes(versions):
        now = leaves(v.state, call, width, shape)
        puts = {p: d for p, d in now.items() if was.get(p) != d} | {p: None for p in was if p not in now}
        rows.append({**commit(act, v, what, call, label, words_for, shape.cut, shape.folds), "puts": puts, "files": now})
        was = now
    return rows


def alone(act, versions, problems, repo, last, about=None, shape=ITALY, **say):
    """Makes the repository of one law (`about`: its first files), or adds to it what is new. Gives back the new commits."""
    if problems:
        raise ValueError("\n".join(problems[:20]))
    if not all(shape.proved(v.state) for v in versions):
        raise ValueError(f"{act.path}: a file does not say what the source says")
    rows = single(act, versions, width=shape.width(versions), shape=shape, **say)
    done = None if about else kept(repo)[0].get(act.path)
    new = [r for r in rows if r["day"] <= last and (not done or r["day"] > done[1])]
    if done:
        now = [r for r in rows if r["day"] <= done[1]]
        if now and now[-1]["print"] != done[2]:     # a past text, printed in another way than before: every file as it is now
            text = commit(act, versions[0]._replace(day=last, by=[]), [], cut=shape.cut, **say)["text"].split("\n")[0].replace(f"{act.name}, ", f"{act.name}, {say['words_for'][3]}", 1)
            new.insert(0, {"day": last, "who": "lawreplay", "print": now[-1]["print"], "puts": now[-1]["files"],
                           "text": f"{text}\n\nIn-force: {now[-1]['day']}\nAct: {act.id}\nWords: {now[-1]['print']}\n"})
    if about:
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(repo)], check=True)
        _import(repo, [{"day": "1861-01-01", "who": "lawreplay", "text": shape.how + "\n"}, *new], files=about)
    elif new:
        head = subprocess.run(["git", "-C", str(repo), "rev-parse", "refs/heads/main"], capture_output=True, text=True, check=True).stdout.strip()
        _import(repo, new, parent=head)
    row = [act.path, new[-1]["day"], new[-1]["print"]] if new else done
    keep(repo, {act.path: row}, {act.path: r["day"] for r in reversed(rows) if r["day"] > last}, last)
    return new


def differences(repo, pieces, last):
    """Read again from the source, whole: what the repository says that the source does not, and the other way round."""
    acts, later, _ = kept(repo)
    said, out = {}, []
    for where in map(pathlib.Path, pieces):
        for r in _rows(where):
            if r["day"] <= last:
                said[r["path"]] = r["print"]
    out += [f"{p}: the source has it, the repository does not" for p in said if p not in acts]
    out += [f"{p}: the repository has it, the source does not" for p in acts if p not in said]
    out += [f"{p}: the text in force is not the one of the source" for p, w in said.items() if p in acts and acts[p][2] != w]
    return sorted(out)


# ---- the commands

def _module(cc):
    from . import build
    table, source = build.country(cc)
    spec = importlib.util.spec_from_file_location(f"countries.{cc}.nation", build.ROOT / "countries" / cc / "nation.py")
    here = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(here)
    return table, source, here


_mine = {}


def _one(job):
    cc, zipped, folder, code, path, names = job
    if cc not in _mine:
        _mine[cc] = _module(cc)
    if zipped not in _mine:
        _mine[zipped] = zipfile.ZipFile(zipped)
    table, source, here = _mine[cc]
    return made(*here.act(folder, code, names, _mine[zipped].read, path, table, source), **here.SAY)


def main(cc, what, args, jobs, cache, expect=0):
    today = datetime.datetime.now(datetime.timezone.utc).date().isoformat()
    from . import build, law, record
    if what == "law" and (build.ROOT / "countries" / cc / "git.json").exists():       # one law of the corpus, in its language
        name, repo = args
        rows = law.make(cc, name, repo, today)
        print(f"{name}: {len(rows)} new commits" if rows else f"{name}: as it was", *(r["text"].split("\n")[0] for r in rows[-5:]), sep="\n")
        return 0
    if not (build.ROOT / "countries" / cc / "nation.py").exists():          # the acts of the corpus, and nothing to fetch
        repo, = args
        if what == "join":
            piece = pathlib.Path(f"{repo}.piece")
            count, bad = pack((made(*a, **record.SAY) for a in record.acts(cc)), piece)
            n, later = join([piece], repo, today, record.about(cc)) if not bad else (0, [])
            clear(piece)
            print(f"{record.slug(cc)}: {count['acts']} acts, {n} commits, {len(later)} for days to come", *bad, sep="\n")
        elif what == "update":
            rows, bad = update(repo, record.acts(cc), today, **record.SAY)
            print(f"{len(rows)} new commits", *(r["text"].split("\n")[0] for r in rows), *bad, sep="\n")
        else:
            raise ValueError(f"{cc} has no {what}: its acts are those of the corpus")
        return int(bool(bad))
    table, source, here = _module(cc)
    if what == "sources":
        print(json.dumps([{"name": n, "acts": k} for n, k in here.sources()]))
        return 0
    if what == "read":
        name, out = args
        pathlib.Path(cache).mkdir(parents=True, exist_ok=True)
        zipped = here.archive(name, cache)
        todo, none = [(cc, zipped, *a) for a in here.inside(zipped)], here.empty(zipped)
        if len(todo) + len(none) < expect:          # what was prepared does not hold everything: ask for the rest, one by one
            more, silent = here.rest(name, zipped, cache)
            todo += [(cc, z, *a) for z in more for a in here.inside(z)]
            none += silent
        with multiprocessing.Pool(jobs) as pool:
            count, bad = pack(pool.imap(_one, todo, 4), out)
        (pathlib.Path(out) / "empty.txt").write_text("".join(p + "\n" for p in none), "utf-8")
        if count["acts"] + len(none) < expect:
            bad.append(f"the publisher's catalogue holds {expect} acts, here there are {count['acts']}")
        print(f"{name}: {count['acts']} acts, {count['versions']} versions, {count['commits']} commits, {len(bad)} problems, {len(none)} without a text", flush=True)
        print("\n".join([*bad[:40], *(f"no text at the source: {p}" for p in none)]))
        return int(bool(bad))
    if what == "join":
        *pieces, repo = args
        about = pathlib.Path(here.__file__).parent / "nation"
        n, later = join(pieces, repo, today, {f.relative_to(about).as_posix(): f.read_bytes() for f in sorted(about.rglob("*")) if f.is_file()})
        print(f"{n} commits, and {len(later)} for days to come")
        return 0
    if what == "differences":
        repo, *pieces = args
        out = differences(repo, pieces, today)
        print(f"{len(out)} differences from the source\n" + "\n".join(out[:200]))
        return int(bool(out))
    if what == "update":
        repo, = args
        acts, later, last = kept(repo)
        found = list(here.found(last, today, {p for p, d in later.items() if d <= today}, acts, cache, lambda *a: here.act(*a, table, source)))
        rows, bad = update(repo, found, today, **here.SAY)
        print(f"since {last}: {len(found)} acts read, {len(rows)} new commits, {len(bad)} problems")
        print("\n".join([r["text"].split("\n")[0] for r in rows] + bad))
        return int(bool(bad))
    if what == "law":
        name, repo = args
        there = pathlib.Path(repo).exists()
        done = next(iter(kept(repo)[0].values())) if there else None
        found = here.law(name, cache, lambda *a: here.act(*a, table, source), done)
        if not found:
            print(f"{name}: as it was")
            return 0
        rows = alone(*found, repo, today, None if there else here.first_files(name, found[0]), **here.SAY)
        print(f"{name}: {len(rows)} new commits", *(r["text"].split("\n")[0] for r in rows[-5:]), sep="\n")
        return 0
    raise ValueError(what)
