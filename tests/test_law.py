"""The repository of one law of the corpus, in the language of its state (lawreplay/law.py)."""
import json
import pathlib
import re
import string
import subprocess
import tempfile
import unittest

from lawreplay import law as W
from lawreplay import nation as N
from lawreplay import record
from lawreplay.text import words

STATES = sorted(p.parent.name for p in (record.ROOT / "countries").glob("*/git.json"))
LANGUAGES = {p.stem: json.loads(p.read_text("utf-8")) for p in (W.HERE / "languages").glob("*.json")}


def git(repo, *what):
    return subprocess.run(["git", "-C", str(repo), "-c", "core.quotepath=false", *what], capture_output=True, check=True).stdout.decode("utf-8")


def blobs(repo, ids):
    """{id: text} of many files, with one git."""
    data = subprocess.run(["git", "-C", str(repo), "cat-file", "--batch"], input="".join(i + "\n" for i in ids).encode(), capture_output=True, check=True).stdout
    out, at = {}, 0
    for i in ids:
        start = data.index(b"\n", at) + 1
        size = int(data[at:start].split()[2])
        out[i], at = data[start:start + size].decode("utf-8"), start + size + 1
    return out


def slots(text):
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


class Settings(unittest.TestCase):
    def test_every_language_says_the_same_things(self):
        english = LANGUAGES["en"]
        for code, said in LANGUAGES.items():
            for part in ("readme", "workflow"):
                self.assertEqual(set(said[part]), set(english[part]), f"{code}: {part}")
            for key, text in said["readme"].items():
                self.assertEqual(slots(text), slots(english["readme"][key]), f"{code}: {key}")
            self.assertEqual(len(said["words_for"]), 4, code)
            self.assertEqual((slots(said["cut"]), slots(said["description"])), ({"d"}, {"name"}), code)

    def test_every_state_names_its_organisation_and_its_repositories(self):
        self.assertEqual(len(STATES), 22)
        for cc in STATES:
            here = W.settings(cc)
            self.assertRegex(here["organisation"], r"^[A-Za-z0-9]+(-[A-Za-z0-9]+)*$", cc)
            self.assertLessEqual(len(here["organisation"]), 39, cc)
            folders = {p.parent.name for p in (record.ROOT / "corpus" / cc).glob("*/act.json")}
            self.assertEqual(set(here["repositories"]), folders, cc)
            for name in here["repositories"].values():
                self.assertRegex(name, r"^[A-Za-z0-9._-]{1,100}$", cc)
            table = json.loads((record.ROOT / "countries" / cc / "table.json").read_text("utf-8"))
            self.assertEqual(here["language"], table["language"], f"{cc}: the language of the text")

    def test_an_act_given_as_an_address_is_cited_as_it_is_read(self):
        for cc, address, cited in (("br", "urn:lex:br:federal:emenda.constitucional:1992-03-31;1", "Emenda Constitucional nº 1 de 31/03/1992"),
                                   ("jp", "https://laws.e-gov.go.jp/law/426AC0000000043", "平成26年法律第43号"),
                                   ("li", "https://www.gesetze.li/chrono/1932008000", "LGBl. 1932 Nr. 8"),
                                   ("fi", "/akn/fi/act/statute/2007/596", "596/2007"),
                                   ("sk", "https://static.slov-lex.sk/static/SK/ZZ/1998/244/", "244/1998 Z. z."),
                                   ("gb", "http://www.legislation.gov.uk/id/uksi/2000/1851", "S.I. 2000/1851")):
            self.assertEqual(W.Tongue(cc).label(address), cited)
            self.assertEqual(W.Tongue(cc).label("something else"), "something else")


class Layout(unittest.TestCase):
    def test_as_it_is_the_layout_is_that_of_italy(self):
        files = N.leaves([{"at": "art_9", "text": "Nove."}, {"at": "preface", "text": "Testa."}])
        self.assertEqual(sorted(files), ["INDICE.md", "altro/preface.md", "art-009.md"])
        self.assertTrue(files["INDICE.md"].startswith(b"# Indice\n\n- "))
        self.assertEqual(N.leaves([])["INDICE.md"], b"# Indice\n\n\n")

    def test_in_brazil_a_file_is_an_article_with_all_that_is_printed_under_it(self):
        state = [{"at": "tit1", "num": "TÍTULO I", "heading": "Dos Princípios"}, {"at": "art1", "num": "Art. 1º"}, {"at": "art1_cpt", "text": "A República:"},
                 {"at": "art1_cpt_inc1", "num": "I –", "text": "a soberania;"},
                 {"at": "art1_cpt_alt1_art100_par1", "num": "§ 1º", "text": "words of another act, quoted in article 1"},
                 {"at": "art2", "num": "Art. 2º"}, {"at": "art2_cpt_alt1_art7", "text": "quoted in article 2"}, {"at": "art103-1", "num": "Art. 103-A"}]
        tongue = W.Tongue("br", [N.Version("1988-10-05", state, [], "0" * 64)])
        self.assertEqual([(key, len(parts)) for key, parts in tongue.units(state)], [("tit1", 1), ("art1", 4), ("art2", 2), ("art103-1", 1)])
        files = N.leaves(state, tongue.call, 3, tongue)
        self.assertEqual(sorted(files), ["art-001.md", "art-002.md", "art-103-A.md", "outros/Título-1.md", "ÍNDICE.md"])
        self.assertIn("\nI – a soberania;\n".encode(), files["art-001.md"])
        self.assertTrue(tongue.proved(state))
        self.assertEqual([tongue.call(a) for a in ("art1_cpt_inc1", "art103-1", "tit1")], ["art. 1º", "art. 103-A", "Título 1"])

    def test_two_provisions_with_one_name_are_told_apart(self):
        state = [{"at": "art_1", "text": "a"}, {"at": "prot_1__art_1", "text": "b"}, {"at": "prot_2__art_1", "text": "c"}]
        tongue = W.Tongue("eu", [N.Version("2000-01-01", state, [], "0" * 64)])
        self.assertEqual([tongue.call(p["at"]) for p in state], ["Article 1", "Protocol 1, Article 1", "Protocol 2, Article 1"])
        self.assertEqual([tongue.path(p["at"], 3) for p in state], ["article-001.md", "Protocol-01/article-001.md", "Protocol-02/article-001.md"])


class Repository(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.t.cleanup)
        self.dir = pathlib.Path(self.t.name)

    def check(self, cc, name, today="2026-12-27"):
        """Every commit: its files, read in the order of the index, say what the law said on that day."""
        folder = next(f for f, n in W.settings(cc)["repositories"].items() if n == name)
        act, versions, _, meta = W.law(cc, folder)
        tongue = W.Tongue(cc, versions)
        due = [v for v, _ in N.changes(versions) if v.day <= today]
        repo = self.dir / name
        self.assertEqual(len(W.make(cc, name, repo, today)), len(due))
        commits = git(repo, "log", "--reverse", "--format=%H", "main").split()[1:]
        self.assertEqual(len(commits), len(due))
        trees = [dict(reversed(row.split("\t")) for row in git(repo, "ls-tree", "-r", commit).split("\n")[:-1]) for commit in commits]
        read = blobs(repo, sorted({meta.split()[2] for tree in trees for meta in tree.values()}))
        for tree, v in zip(trees, due):
            text = {path: read[meta.split()[2]] for path, meta in tree.items()}
            linked = re.findall(r"^- \[.*\]\((.*)\)$", text[tongue.index], re.M)
            self.assertEqual(sorted(linked), sorted(p for p in tree if p not in (tongue.index, "README.md") and not p.startswith(".github/")))
            self.assertEqual("".join(words(text[p].replace("\\", "")) for p in linked), N.said(v.state), f"{name} {v.day}")
        return repo, act, versions

    def test_in_german_with_a_day_to_come(self):
        repo, _, versions = self.check("ch", "parlamentsgesetz")
        readme = git(repo, "show", "main:README.md")
        self.assertIn("# Parlamentsgesetz", readme)
        self.assertIn("Dies ist nicht der amtliche Text", readme)
        self.assertIn("Kein urheberrechtlicher Schutz", readme)
        self.assertIn("nation ch law", git(repo, "show", "main:.github/workflows/gesetz.yml"))
        self.assertIn("Parlamentsgesetz", (repo / "description").read_text("utf-8"))
        before = git(repo, "rev-parse", "main", "state")
        self.assertEqual(N.main("ch", "law", ["parlamentsgesetz", str(repo)], 1, ""), 0)
        self.assertEqual(W.make("ch", "parlamentsgesetz", repo, "2026-12-27"), [])
        self.assertEqual(git(repo, "rev-parse", "main", "state"), before)         # nothing new: nothing written
        last = max(v.day for v in versions)
        self.assertEqual([r["day"] for r in W.make("ch", "parlamentsgesetz", repo, last)], [last])

    def test_in_georgian(self):
        repo, _, _ = self.check("ge", "sakartvelos-kanoni-diskriminatsiis-qvela-formis-aghmopkhvris-shesakheb")
        tree = git(repo, "ls-tree", "-r", "--name-only", "main").split()
        self.assertIn("სარჩევი.md", tree)
        self.assertIn("მუხლი-001.md", tree)

    def test_in_japanese_the_authors_are_the_acts(self):
        repo, _, _ = self.check("jp", "kokumin-no-shukujitsu-ni-kansuru-horitsu")
        self.assertEqual(git(repo, "log", "-1", "--format=%an", "main").strip(), "平成30年法律第57号")
        self.assertIn("第002条.md", git(repo, "ls-tree", "-r", "--name-only", "main").split())

    def test_in_portuguese_an_article_has_one_file(self):
        repo, _, _ = self.check("br", "lei-geral-de-protecao-de-dados-pessoais")
        tree = git(repo, "ls-tree", "-r", "--name-only", "main").split()
        self.assertIn("art-055-A.md", tree)
        self.assertEqual([p for p in tree if "cpt" in p or "inc" in p], [])


if __name__ == "__main__":
    unittest.main()
