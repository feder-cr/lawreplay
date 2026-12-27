"""A repository for one law of the corpus, all of it in the language of its state: a file for each article or section,
a commit for each change of words.

lawreplay/languages/<language>.json holds every word that is not of the law; countries/<cc>/git.json says which laws of
the state have a repository, how the organisation and the repositories are called, and what is peculiar to that state.
"""
import json
import pathlib
import re

from . import nation as N, record
from .text import printed, sha, words

HERE = pathlib.Path(__file__).resolve().parent
RAISED = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def settings(cc):
    return json.loads((record.ROOT / "countries" / cc / "git.json").read_text("utf-8"))


def _slug(s):
    """A name of a file or folder, in any script: letters, digits and their marks."""
    return re.sub(r"[^\w.~-]+", "-", s).strip("-.")


def _padded(s, width):
    m = re.match(r"(\d+)(.*)", s)
    return f"{int(m[1]):0{width}}{m[2]}" if m else s


class Tongue(N.Shape):
    """The layout and the words of the repository of one law of `cc`, all its versions being `versions`."""
    folds = True

    def __init__(self, cc, versions=()):
        self.here = settings(cc)
        self.words = json.loads((HERE / "languages" / f"{self.here['language']}.json").read_text("utf-8"))
        self.kinds = {**self.words["kinds"], **self.here.get("kinds", {})}
        self.articles = set(self.here.get("articles", ("art", "sec", "cl")))
        self.rules = [*self.here.get("rules", ()), *self.words.get("rules", ())]
        self.parts = self.here.get("parts", False)          # an article is printed as many provisions (Brazil)
        self.index, self.heading = self.words["index"]
        self.other, self.nothing, self.how, self.cut = (self.words[k] for k in ("other", "nothing", "how", "cut"))
        self.printed, self.where, keys = {}, {}, {}
        for v in versions:
            for p in v.state:
                self.printed[p["at"]] = p
            for key, parts in self.units(v.state):
                keys[key] = None
                for p in parts:
                    self.where[p["at"]] = key
        self.shared = {}                                    # what two different provisions would both be called
        for key in keys:
            self.shared.setdefault(self._short(key), set()).add(key)

    # ---- what a provision is called

    def _split(self, key):
        """The steps of a key, from what holds to what is held: prot_1__art_1, and in Brazil tit4_cap1_sec2."""
        if self.parts and re.fullmatch(r"(tit|cap|sec|sub)\d[^_]*(_(tit|cap|sec|sub)\d[^_]*)+", key):
            return key.split("_")
        return key.split("__")

    def _kind(self, part):
        """('art', '5_a') for art_5_a, and for art5 where the source writes it so."""
        m = re.fullmatch(r"([A-Za-z]+(?:\.[a-z]+)?)[_-](.+)", part) or (self.parts and re.fullmatch(r"([a-z]+)(\d.*)", part))
        return (m[1], m[2]) if m and m[1] in self.kinds else (None, part)

    def _number(self, name):
        name = re.sub(r"_(?=[a-z](_|$))", "", name)        # 5_a -> 5a
        if self.words.get("superscript"):                   # 15-1 is article 15 with a raised 1
            name = re.sub(r"(?<=\d)-(\d+)$", lambda m: m[1].translate(RAISED), name)
        return re.sub(r"[_-]", " ", name)

    def _brazil(self, name):
        """103-1 -> ('103', '-A'): an article put in after article 103."""
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", name)
        return (m[1], "-" + chr(64 + int(m[2])) if m[2] else "") if m else (name, "")

    def _one(self, part, key):
        """What one step of a key is called."""
        for rule, title in self.rules:
            if m := re.fullmatch(rule, part):
                return title.format(*(re.sub(r"[_-]", " ", g or "") for g in m.groups()))
        if part in self.words["names"]:
            return self.words["names"][part]
        if (by := self.here.get("numbered")) and re.fullmatch(by, part) and (p := self.printed.get(key)):
            said = (p.get("num") or p.get("heading") or p.get("text") or "").split("\n")[0].split(". ")[0].rstrip(". ")
            if 0 < len(said) <= 120:                        # a whole sentence is not a name
                return said
        kind, name = self._kind(part)
        if not kind:
            return re.sub(r"[_-]+", " ", name)
        if self.parts and kind == "art":
            number, more = self._brazil(name)
            name = number + ("º" if number.isdigit() and int(number) < 10 else "") + more
        else:
            name = self._number(name)
        return self.kinds[kind][0].format(n=name)

    def _short(self, key):
        for rule, title in self.rules:                      # a rule can speak of the whole key
            if "__" in rule and (m := re.fullmatch(rule, key)):
                return title.format(*(re.sub(r"[_-]", " ", g or "") for g in m.groups()))
        return self._one(self._split(key)[-1], key)

    def title(self, key):
        """As it is called in the title of a commit: with what holds it, only if the short name is not enough."""
        short, steps = self._short(key), self._split(key)
        always = self.here.get("qualified")                 # an article of a protocol is not an article of the treaty
        if len(self.shared.get(short, ())) < 2 and not (always and re.fullmatch(always, key)):
            return short
        if len(steps) > 1:
            return self._whole(key, short)
        m = re.search(r"-(\d+)$", key)                      # cprimero-2: the second "CAPÍTULO PRIMERO"
        return f"{short} ({m[1]})" if m else short

    def _whole(self, key, short):
        steps = self._split(key)
        return ", ".join([*(self._one(s, "__".join(steps[:i + 1])) for i, s in enumerate(steps[:-1])), short])

    def call(self, at):
        return self.title(self.where.get(at, at))

    # ---- the files

    def width(self, versions):
        most = [3]
        for v in versions:
            for key, _ in self.units(v.state):
                kind, name = self._kind(self._split(key)[-1])
                if kind in self.articles and (m := re.match(r"\d+", name)):
                    most.append(len(m[0]))
        return max(most)

    def units(self, state):
        if not self.parts:
            return super().units(state)
        out, article = {}, None
        for p in state:
            at = p["at"]
            if "_alt" in at and article:                    # words of another act, quoted inside this article
                key = article
            elif m := re.match(r"art\d+(-\d+)?", at):
                key = article = m[0]
            else:
                key, article = at, None
            out.setdefault(key, []).append(p)
        return list(out.items())

    def path(self, at, width):
        steps = self._split(at)
        kind, name = self._kind(steps[-1])
        if kind not in self.articles:                      # with all that holds it, so that the name never changes
            return f"{self.other}/{_slug(self._whole(at, self._short(at)) if len(steps) > 1 else self.title(at))}.md"
        if self.parts and kind == "art":
            number, more = self._brazil(name)
            name = number + more
        else:
            name = re.sub(r"_(?=[a-z](_|$))", "", name).replace("_", "-")
        folders = [_slug(re.sub(r"\d+", lambda m: f"{int(m[0]):02}", self._one(s, "__".join(steps[:i + 1])))) for i, s in enumerate(steps[:-1])]
        return "/".join([*folders, _slug(self.kinds[kind][1].format(n=_padded(name, width))) + ".md"])

    def text(self, at, parts):
        if len(parts) == 1 and parts[0]["at"] == at:
            return super().text(at, parts)
        return "\n\n".join(N._body(p).strip("\n") if "_" not in p["at"] else self._part(p) for p in parts)

    def _part(self, p):
        """A paragraph or an item of an article: its number and its words on one line."""
        lines = [x for x in (p.get("text") or "").split("\n") if x]
        head = [p[k] for k in ("num", "heading") if words(p.get(k) or "")]
        if head:
            lines = [" ".join(head + lines[:1]), *lines[1:]]
        return "\n\n".join(map(N._safe, lines))

    def proved(self, state):
        return all(words(self.text(at, parts).replace("\\", "")) == "".join(words(printed(p)) for p in parts) for at, parts in self.units(state))

    # ---- who changed it

    def label(self, by):
        """The act that made a change, as it is cited, when the source gives only an address for it."""
        for rule, cited in self.here.get("cite", ()):
            if m := re.fullmatch(rule, by):
                return m.expand(cited)
        return by


def law(cc, folder):
    """(Act, versions, problems, what the record says of the act) of one law of the corpus."""
    act, versions, bad = record.acts(cc, folder)[0]
    meta = json.loads((record.ROOT / "corpus" / cc / folder / "act.json").read_text("utf-8"))
    name = settings(cc).get("names", {}).get(folder, act.name)
    return act._replace(name=name, title="" if name == act.name else act.name), versions, bad, meta


def description(cc, folder):
    """The line under the name of the repository."""
    act, _, _, _ = law(cc, folder)
    said = Tongue(cc).words["description"].format(name=act.name)
    return said if len(said) <= 350 else said[:347].rsplit(" ", 1)[0] + "..."


def first_files(cc, folder, act, meta, tongue):
    """The page and the workflow of the repository of a law."""
    here, say = tongue.here, tongue.words["readme"]
    table = json.loads((record.ROOT / "countries" / cc / "table.json").read_text("utf-8"))
    licence = here.get("licence") or meta.get("licence") or table.get("licence") or say["licence_unknown"]
    dates = meta.get("dates")
    notes = [say["outdated"].format(why=meta["outdated"])] if meta.get("outdated") else []
    notes += [say["dates_" + dates] if "dates_" + dates in say else say["dates_other"].format(why=dates)] if dates else []
    written = f"https://github.com/feder-cr/lawreplay/blob/main/corpus/{cc}/{folder}/act.json"
    notes += [say["gaps"].format(link=written)] if meta.get("gaps") else []
    page = [f"# {act.name}", "", f"**{say['lead'].format(name=act.name)}**", "", *([N._safe(act.title), ""] if act.title else []),
            f"| {say['to']} | |", "|---|---|",
            f"| {say['read']} | [{say['index']}]({tongue.index}){say['order']} |",
            f"| {say['all']} | [{say['commits']}](../../commits/main){say['authors']} |",
            f"| {say['one']} | {say['open_file']} |",
            f"| {say['words']} | {say['open_commit']} |", "",
            "- " + say["not_official"].format(publisher=table["publisher"], link=act.link, licence=licence),
            "- " + say["dates"], "- " + say["change"], "- " + say["who"], "- " + say["night"],
            *("- " + n for n in notes), "",
            say["footer"].format(organisation=here["organisation"], link=f"https://github.com/{here['organisation']}")]
    flow = tongue.words["workflow"]
    text = (HERE / "law.yml").read_text("utf-8")
    for k, v in {"cc": cc, "minute": str(sorted(here["repositories"].values()).index(here["repositories"][folder]) % 60),
                 "name": flow["name"], "job": flow["job"], "step": flow["step"]}.items():
        text = text.replace("{{" + k + "}}", v)
    return {"README.md": ("\n".join(page) + "\n").encode(), f".github/workflows/{flow['file']}.yml": text.encode()}


def make(cc, name, repo, today):
    """Makes the repository `name` in the bare folder `repo`, or adds to it what is new. Gives back the new commits."""
    repositories = settings(cc)["repositories"]
    folder = next((f for f, n in repositories.items() if n == name), None)
    if not folder:
        raise ValueError(f"{cc} has no repository {name}: {', '.join(repositories.values())}")
    act, versions, bad, meta = law(cc, folder)
    tongue = Tongue(cc, versions)
    there = pathlib.Path(repo).exists()
    if there:
        done = N.kept(repo)[0].get(act.path)
        in_force = [v for v, _ in N.changes(versions) if v.day <= today]
        if done and in_force and done[1:3] == [in_force[-1].day, sha(N.said(in_force[-1].state))]:
            return []
    rows = N.alone(act, versions, bad, repo, today, None if there else first_files(cc, folder, act, meta, tongue), shape=tongue,
                   label=tongue.label, call=tongue.call, words_for=tuple(tongue.words["words_for"]))
    if not there:
        (pathlib.Path(repo) / "description").write_text(description(cc, folder) + "\n", "utf-8", newline="\n")
    return rows
