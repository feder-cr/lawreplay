"""A whole state as a git repository: what a commit is, and that the next run adds only what is new."""
import io
import json
import pathlib
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import zipfile
from unittest import mock

from lawreplay import nation as N
from lawreplay.text import words

SAY = {"words_for": ("new", "repealed", "not said", "fixed")}


def law(*days, path="law/1990/1.md"):
    """(day, {provision: text}, acts) for each version."""
    act = N.Act(path, "urn:x:" + path, "Law 1/1990", "About things", "https://example.org/1")
    return act, [N.Version(d, [{"at": a, "num": f"Art. {a}.", "text": t} for a, t in text.items()], list(by), "0" * 64) for d, text, *by in days], []


def git(repo, *what):
    return subprocess.run(["git", "-C", str(repo), *what], capture_output=True, text=True, check=True, encoding="utf-8").stdout


class Nation(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.t.cleanup)
        self.dir = pathlib.Path(self.t.name)

    def build(self, *acts, last="2020-12-31"):
        count, bad = N.pack([N.made(*a, **SAY) for a in acts], self.dir / "piece")
        self.assertEqual(bad, [])
        N.join([self.dir / "piece"], self.dir / "repo", last, {"README.md": b"# x\n"})
        return self.dir / "repo"

    def test_a_commit_is_a_change_of_words(self):
        repo = self.build(law(("1950-01-01", {"1": "One."}), ("1990-01-01", {"1": "One ."}, "urn:a"), ("2000-05-01", {"1": "Two.", "2": "New."}, "urn:b")))
        self.assertEqual(git(repo, "log", "--reverse", "--format=%an|%s", "main").splitlines(),
                         ["lawreplay|How this repository works", "Law 1/1990|1950-01-01 Law 1/1990, new: About things", "urn:b|2000-05-01 Law 1/1990, 1, 2"])
        self.assertEqual(git(repo, "log", "-1", "--format=%ad", "--date=short", "main").strip(), "2000-05-01")

    def test_the_order_is_that_of_time_across_laws(self):
        repo = self.build(law(("1980-01-01", {"1": "A"}), ("2001-01-01", {"1": "B"})), law(("1990-01-01", {"1": "C"}), path="law/1990/2.md"))
        self.assertEqual([x[:10] for x in git(repo, "log", "--reverse", "--format=%s", "main").splitlines()[1:]], ["1980-01-01", "1990-01-01", "2001-01-01"])

    def test_a_repealed_law_says_so(self):
        repo = self.build(law(("1980-01-01", {"1": "A"}), ("2001-01-01", {}, "urn:end")))
        self.assertIn("2001-01-01 Law 1/1990, repealed", git(repo, "log", "-1", "--format=%s", "main"))
        self.assertIn("No provision in force", git(repo, "show", "main:law/1990/1.md"))

    def test_every_letter_is_in_the_file(self):
        for text in ("# not a title", "1.\nText of the comma", "a) *star* _low_ <tag> [x] \\ `", "- dash\n+ plus\n> more", "Art. 3.\n(Heading)\nBody"):
            state = [{"at": "a", "text": text}]
            self.assertEqual(words(N.body(state).replace("\\", "")), words(text))
            self.assertTrue(N._proved(state))
        self.assertTrue(N._proved([{"at": "a", "heading": "-"}, {"at": "b", "text": "x"}]))       # a heading that is only a dash
        self.assertIn("\n1. Text of the comma\n", N.body([{"at": "a", "text": "1.\nText of the comma"}]))

    def test_the_next_run_adds_only_what_is_new(self):
        old = [("1980-01-01", {"1": "A"}), ("2001-01-01", {"1": "B"}, "urn:b"), ("2030-01-01", {"1": "F"}, "urn:f")]
        repo = self.build(law(*old))
        self.assertEqual(N.kept(repo)[1], {"law/1990/1.md": "2030-01-01"})                  # it is known, and not yet law
        rows, bad = N.update(repo, [law(*old)], "2021-06-01", **SAY)
        self.assertEqual((rows, bad), ([], []))
        rows, bad = N.update(repo, [law(*old, ("2021-06-02", {"1": "C"}, "urn:c")), law(("2021-06-01", {"1": "N"}), path="law/2021/9.md")], "2021-06-02", **SAY)
        self.assertEqual([r["text"].split("\n")[0] for r in rows], ["2021-06-01 Law 1/1990, new: About things", "2021-06-02 Law 1/1990, 1"])
        self.assertEqual(N.kept(repo)[1], {"law/1990/1.md": "2030-01-01"})
        self.assertIn("\nC\n", git(repo, "show", "main:law/1990/1.md"))
        N.update(repo, [law(*old[:2], ("2021-06-02", {"1": "C"}, "urn:c"), old[2])], "2030-01-01", **SAY)
        self.assertIn("\nF\n", git(repo, "show", "main:law/1990/1.md"))
        self.assertEqual(N.kept(repo)[1], {})

    def test_a_past_text_printed_in_another_way_is_said_to_be_so(self):
        repo = self.build(law(("1980-01-01", {"1": "A"})))
        rows, _ = N.update(repo, [law(("1980-01-01", {"1": "AB"}))], "2021-01-01", **SAY)
        self.assertEqual([r["text"].split("\n")[0] for r in rows], ["2021-01-01 Law 1/1990, fixed"])
        self.assertEqual(N.update(repo, [law(("1980-01-01", {"1": "AB"}))], "2021-01-02", **SAY)[0], [])

    def test_a_problem_writes_nothing(self):
        repo = self.build(law(("1980-01-01", {"1": "A"})))
        before = git(repo, "rev-parse", "main", "state")
        act, versions, _ = law(("1980-01-01", {"1": "A"}), ("2021-01-01", {"1": "B"}))
        self.assertTrue(N.update(repo, [(act, versions, ["a letter is lost"])], "2021-01-02", **SAY)[1])
        self.assertEqual(git(repo, "rev-parse", "main", "state"), before)

    def test_a_repository_for_one_law_has_a_file_for_each_article(self):
        act, versions, bad = law(("1948-01-01", {"art_1": "Uno.", "art_9": "Nove.", "art_9~2": "Altro nove."}),
                                 ("2022-03-09", {"art_1": "Uno.", "art_9": "Nove e ambiente."}, "urn:c"))
        say = {**SAY, "label": str, "call": str}
        repo = self.dir / "one"
        self.assertEqual(len(N.alone(act, versions, bad, repo, "2022-12-31", {"README.md": b"# x\n"}, **say)), 2)
        self.assertEqual(git(repo, "log", "--format=%an", "main", "--", "art-009.md").split("\n")[:-1], ["urn:c", "Law 1/1990"])
        self.assertEqual(git(repo, "log", "--format=%an", "main", "--", "art-001.md").split("\n")[:-1], ["Law 1/1990"])
        self.assertEqual(git(repo, "ls-tree", "--name-only", "main").split(), ["INDICE.md", "README.md", "art-001.md", "art-009.md"])
        self.assertEqual(N.alone(act, versions, bad, repo, "2023-01-01", **say), [])
        more = [*versions, versions[1]._replace(day="2023-01-02", state=[{"at": "art_1", "text": "Uno bis."}])]
        self.assertEqual([r["day"] for r in N.alone(act, more, bad, repo, "2023-01-02", **say)], ["2023-01-02"])
        self.assertEqual(git(repo, "ls-tree", "--name-only", "main").split(), ["INDICE.md", "README.md", "art-001.md"])

    def test_reading_everything_again_finds_what_differs(self):
        repo = self.build(law(("1980-01-01", {"1": "A"})))
        other = law(("1980-01-01", {"1": "Z"})), law(("1981-01-01", {"1": "M"}), path="law/1981/3.md")
        N.pack([N.made(*a, **SAY) for a in other], self.dir / "again")
        self.assertEqual(len(N.differences(repo, [self.dir / "again"], "2021-01-01")), 2)
        self.assertEqual(N.differences(repo, [self.dir / "piece"], "2021-01-01"), [])

    def test_the_states_of_the_corpus(self):
        """Made from the logs here: the last file says what the log says today."""
        from lawreplay import record
        for cc, name in (("gb", "united-kingdom-law"), ("jp", "japan-law"), ("us", "united-states-law")):
            self.assertEqual(record.slug(cc), name)
            repo = self.dir / cc
            self.assertEqual(N.main(cc, "join", [str(repo)], 1, ""), 0)
            for act, versions, _ in record.acts(cc):
                now = [v for v in versions if v.day <= N.kept(repo)[2]][-1]
                self.assertEqual(words(git(repo, "show", f"main:{act.path}").split("\n---\n", 1)[1].replace("\\", "")), N.said(now.state))
            self.assertIn(f"nation {cc} update", git(repo, "show", "main:.github/workflows/law.yml"))


class Italy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.table, cls.source, cls.it = N._module("it")

    def test_names(self):
        self.assertEqual(self.it.label("urn:nir:stato:legge.costituzionale:2022-02-11;1"), "Legge costituzionale 11 febbraio 2022, n. 1")
        self.assertEqual(self.it.label("urn:nir:stato:legge:1990-08-07;241", short=True), "Legge 241/1990")
        self.assertEqual([self.it.call(a) for a in ("art_9", "att__art_240-bis", "preface")], ["art. 9", "art. 240-bis", "premessa"])

        self.assertEqual(self.it.label("urn:nir:stato:decreto.del.presidente.della.repubblica:1972-10-26;633", short=True), "Decreto del Presidente della Repubblica 633/1972")

    def test_a_repository_is_named_by_words_and_never_by_a_number(self):
        import re
        import unicodedata

        def slug(title):
            letters = "".join(c for c in unicodedata.normalize("NFD", title.lower()) if not unicodedata.combining(c))
            return re.sub(r"[^a-z0-9]+", "-", letters).strip("-")
        for name in self.it.LAWS:
            self.assertEqual(slug(self.it.spoken(name)), name)
            self.assertLessEqual(len(name), 100, name)                  # GitHub takes no longer name
            self.assertNotRegex(name, r"\d")
        self.assertEqual(set(self.it.TITLES) - set(self.it.LAWS), set())

    def test_the_commits_of_a_law_named_by_its_title_cite_it_by_number(self):
        name = "testo-unico-delle-leggi-di-pubblica-sicurezza"
        act = N.Act("x.md", "urn:nir:stato:regio.decreto:1931-06-18;773", "", "Approvazione del testo unico.", "https://example.org")
        page = self.it.first_files(name, act)["README.md"].decode()
        self.assertIn("# Testo unico delle leggi di pubblica sicurezza", page)
        self.assertIn("Riferimento: Regio decreto 18 giugno 1931, n. 773.", page)
        self.assertNotIn("Riferimento", self.it.first_files("codice-penale", act)["README.md"].decode())

    def test_a_file_cut_by_the_publisher_is_said_in_the_next_commit(self):
        whole = [("1990-09-02", "Uno."), ("2020-02-20", "Due."), ("2020-07-17", "Tre.")]
        n = iter(range(9))
        cut = lambda b: b.replace(b"</akomaNtoso>", b"").ljust(self.it.CUT, b" ") if next(n) == 1 else b
        act, versions, bad = self._act(*whole, wrap=cut)
        rows = N.made(act, versions, bad, **self.it.SAY)[2]
        self.assertEqual((bad, [r["day"] for r in rows]), ([], ["1990-09-02", "2020-07-17"]))
        self.assertIn("The source gives the text of 2020-02-20 cut short", rows[1]["text"])

    def test_the_requests_of_a_night_wait_together(self):
        both = threading.Barrier(2, timeout=10)     # one request after the other never gets past it

        def prepared(what, to, **_):
            both.wait()
            zipfile.ZipFile(to, "w").close()
            return to

        news = {n: {"codiceRedazionale": n, "denominazioneAtto": "LEGGE", "annoProvvedimento": "2026", "numeroProvvedimento": n} for n in ("1", "2")}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(self.it, "fresh", lambda *_: news), \
                mock.patch.object(self.it, "_kinds", lambda: [{"value": "LEGGE", "label": "PLE"}]), mock.patch.object(self.it, "prepared", prepared):
            self.assertEqual(list(self.it.found("2026-01-01", "2026-01-02", set(), {}, tmp, None)), [])

    def test_a_busy_server_is_asked_again(self):
        answers = [urllib.error.HTTPError("u", 503, "Backend.max_conn reached", {}, None), io.BytesIO(b"a.md\t2020-01-01\tx\n")]

        def get(*_, **__):
            a = answers.pop(0)
            if isinstance(a, Exception):
                raise a
            return a

        with mock.patch("urllib.request.urlopen", get), mock.patch("time.sleep"):
            self.assertEqual(self.it._shelf("https://example.org/acts.tsv"), [["a.md", "2020-01-01", "x"]])

    def test_two_acts_never_have_one_path(self):
        got = self.it.paths([("LEGGE_19900807_241", "a", "1990"), ("DECRETO_19970301_5", "b", "1"), ("DECRETO_19970402_5", "c", "1"), ("DECRETO_19970402_6", "d", "1"),
                             ("DECRETO_19970402_6", "e", "1"), ("DECRETO_19970402_0", "F1", "1"), ("COSTITUZIONE_19471227_0", "047U0001", "1"),
                             ("REGIO DECRETO_19030101_7", "G", "1903-01-20"), ("REGIO DECRETO_19030101_7", "G", "1903-02-20"),
                             ("LEGGE COSTITUZIONALE_19470221_1", "047U0001", "1947-02-28")])
        self.assertEqual(sorted(got.values()), ["costituzione.md", "decreto/1997/5-03-01.md", "decreto/1997/5-04-02.md", "decreto/1997/6-d.md",
                                                "decreto/1997/6-e.md", "decreto/1997/f1.md", "legge-costituzionale/1947/1.md", "legge/1990/241.md",
                                                "regio-decreto/1903/7-g-1903-01-20.md", "regio-decreto/1903/7-g-1903-02-20.md"])

    def _act(self, *texts, wrap=lambda b: b):
        """An act with one article, a version for each text."""
        files = {}
        for n, (day, text) in enumerate(texts):
            kind = f"VIGENZA_{day}" if n else "ORIGINALE"
            files[f"LEGGE_19900807_999/1990-08-18_090G0999_{kind}_V{n}.xml"] = wrap(
                f'''<akomaNtoso><act><meta><identification><FRBRWork><FRBRalias name="urn:nir" value="urn:nir:stato:legge:1990-08-07;999"/></FRBRWork>
                <FRBRExpression><FRBRdate date="{day}" name=""/></FRBRExpression></identification></meta><body><article eId="art_1"><num>Art. 1.</num>
                <paragraph><content><p>{text}</p></content></paragraph></article></body></act></akomaNtoso>'''.encode())
        return self.it.act("LEGGE_19900807_999", "090G0999", list(files), files.get, "legge/1990/999.md", self.table, self.source)

    def test_an_act_from_the_files_of_the_publisher(self):
        import base64
        for wrap in (lambda b: b, base64.b64encode):                    # some files of the archives are in base64
            act, versions, bad = self._act(("1990-09-02", "Uno."), ("2005-01-01", "((Due.))"), ("2025-05-09", "((PROVVEDIMENTO ABROGATO DALLA L. 7 APRILE 2025, N. 56))"),
                                           wrap=wrap)
            self.assertEqual((bad, act.name), ([], "Legge 999/1990"))
            rows = N.made(act, versions, bad, **self.it.SAY)[2]
            self.assertEqual([r["text"].split("\n")[0] for r in rows],
                             ["1990-09-02 Legge 999/1990, nuova", "2005-01-01 Legge 999/1990, art. 1", "2025-05-09 Legge 999/1990, abrogata"])


if __name__ == "__main__":
    unittest.main()
