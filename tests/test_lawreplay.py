"""python -m unittest: offline, a few seconds. Each test names the mistake it would have caught."""
import json
import pathlib
import sys
import tempfile
import unittest
import unittest.mock

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from lawreplay import arrange, build, check, compare, fetch, log as L, pdf, scout, tree  # noqa: E402
from lawreplay.fetch import Doc, closed, robots                              # noqa: E402
from lawreplay.text import line, words                       # noqa: E402
from lawreplay.tree import Node, light                       # noqa: E402

READ = {"format": "xml", "blocks": ["p"],
        "provisions": [{"match": "art", "kind": "art", "id": "@n"}, {"match": "head", "name": "preface"}],
        "roles": [{"match": "art/no", "role": "num"}, {"match": "note", "role": "out", "why": "editorial note"},
                  {"match": "art[@ended]", "role": "out", "why": "not in force on this day"},
                  {"match": "art/p", "role": "text"}, {"match": "head", "role": "text"}]}


def law(*arts, extra=""):
    return "<law><head>A law</head>" + "".join(f'<art n="{n}"><no>Art. {n}</no><p>{t}</p></art>' for n, t in arts) + extra + "</law>"


class Source:
    """A country made of the documents given: [(day, xml, by)]."""

    def __init__(self, docs, index=None):
        self.docs = docs
        if index is not None:
            self.index = lambda act, fetch: index

    def documents(self, act, fetch):
        for day, xml, by in self.docs:
            yield {"doc": Doc(f"https://example.org/{day}", xml.encode(), "2026-12-26"), "day": day, "by": by}


def make(docs, index=None, read=READ):
    table = {"country": "xx", "language": "en", "read": read, "method": "0" * 16}
    return build.build_act(table, Source(docs, index), {"key": "law", "id": "https://example.org/law", "title": "A law"}, None)


def lines(files):
    return [json.loads(x) for x in files["log.jsonl"].splitlines()]


class Vectors(unittest.TestCase):
    def test_text(self):
        for v in json.loads((ROOT / "vectors/text.json").read_text("utf-8")):
            with self.subTest(v["case"]):
                self.assertEqual(line(v["in"]), v["line"])
                self.assertEqual(words(v["in"]), v["words"])

    def test_replay(self):
        v = json.loads((ROOT / "vectors/replay.json").read_text("utf-8"))
        self.assertEqual(list(check.statements(v["log"])), [])
        for s in v["states"]:
            with self.subTest(s["day"]):
                self.assertEqual([p["at"] for p in L.replay(v["log"], s["day"])], s["provisions"])
        self.assertEqual([dict(zip(("day", "provisions", "words", "exact"), r)) for r in L.prints(v["log"])], v["prints"])


    def test_refuse_raw(self):
        for v in json.loads((ROOT / "vectors/refuse_raw.json").read_text("utf-8")):
            with self.subTest(v["case"]):
                s = json.loads(v["raw"])
                self.assertTrue(L.dump(s) != v["raw"] or list(check.statements([s])))
        fine = '{"at":"art_1","from":"2000-01-01","num":"Art. 1","text":"“Perché” and/or","src":"0000000000000000"}'
        self.assertEqual((L.dump(json.loads(fine)), list(check.statements([json.loads(fine)]))), (fine, []))

    def test_refuse(self):
        for v in json.loads((ROOT / "vectors/refuse.json").read_text("utf-8")):
            with self.subTest(v["case"]):
                self.assertNotEqual(list(check.statements(v["log"])), [])


class Reading(unittest.TestCase):
    def test_text_without_a_rule_is_an_error_not_a_loss(self):
        _, ok = make([("2000-01-01", law((1, "One.")), None)])
        self.assertEqual(ok, [])
        _, bad = make([("2000-01-01", law((1, "One."), extra="<annex>Annex A</annex>"), None)])
        self.assertTrue(any("no rule for law/annex" in p for p in bad), bad)

    def test_what_is_left_out_is_left_out_whole(self):
        """Found on 26 December 2026: a schedule repealed in 2005 was kept, because rules inside it fitted its text."""
        xml = law((1, "One."), extra='<art n="2" ended="2005"><no>Art. 2</no><p>Dead text.</p></art>')
        files, bad = make([("2006-01-01", xml, None)])
        self.assertEqual(bad, [])
        self.assertNotIn("Dead text", files["log.jsonl"])

    def test_a_note_that_starts_inside_the_text(self):
        """Found in the Italian penal code: in old versions the notes follow the article in the same paragraph."""
        read = {**READ, "clean": [{"re": r"(?m)^-{5,}\n", "rest": True, "why": "editorial note"}]}
        files, bad = make([("2000-01-01", law((1, "One.\n-----\nNote <i>5</i>: the Court said."), (2, "Two.")), None)], read=read)
        self.assertEqual(bad, [])
        self.assertEqual([s.get("text") for s in lines(files)], ["A law", "One.", "Two."])

    def test_a_note_inside_a_sentence_does_not_break_it(self):
        """Found in Swiss law: a new footnote split a line of an article, and looked like a change of the law."""
        said = law((1, "One <note><p>AS 2021 663</p></note>sentence."))
        files, bad = make([("2000-01-01", law((1, "One sentence.")), None), ("2010-01-01", said, None)])
        self.assertEqual((bad, len(lines(files))), ([], 2))

    def test_a_note_is_kept_apart(self):
        """Found in the Italian penal code: only a note says that a court struck an article down."""
        read = {**READ, "roles": [{**r, "keep": True} if r["match"] == "note" else r for r in READ["roles"]]}
        noted = law((1, "One.")).replace("One.</p>", "One.</p><note><p>Struck down.</p><p>Judgment 126.</p></note>")
        files, bad = make([("1931-01-01", law((1, "One.")), None), ("1968-12-28", noted, None)], read=read)
        self.assertEqual((bad, len(lines(files))), ([], 2))
        self.assertEqual(json.loads(files["notes.jsonl"])["text"], "Struck down.\nJudgment 126.")

    def test_a_mark_inside_a_sentence_can_be_a_note(self):
        """Found in Albania: the rule said `keep`, and the note was lost."""
        read = {**READ, "clean": [{"re": r" ?\[amended [^\]]*\]", "why": "note on the amendment", "keep": True}]}
        files, bad = make([("2000-01-01", law((1, "One [amended 1999] two.")), None)], read=read)
        self.assertEqual((bad, lines(files)[1]["text"], json.loads(files["notes.jsonl"])["text"]), ([], "One two.", "[amended 1999]"))

    def test_a_footnote_goes_to_the_article_of_its_mark(self):
        """Found in Liechtenstein: only a footnote at the end of the page says that a repeal was deferred."""
        read = {**READ, "footnotes": [{"mark": "a[@href]", "to": "@href", "note": "foot", "id": "@n"}],
                "roles": [{"match": "a", "role": "out", "why": "footnote mark"}, {"match": "foot", "role": "out", "why": "footnote"}, *READ["roles"]]}
        xml = law((1, 'One<a href="#f1 ">1</a>.<a href="#f1">1</a>'), (2, "Two."), extra='<foot n="f1">1 In force from <b>1973</b>.</foot>')
        files, bad = make([("1972-01-01", xml, None)], read=read)
        self.assertEqual((bad, [s.get("text") for s in lines(files)]), ([], ["A law", "One.", "Two."]))
        self.assertEqual(json.loads(files["notes.jsonl"]), {"at": "art_1", "from": "1972-01-01", "text": "1 In force from 1973.", "src": lines(files)[0]["src"]})

    def test_a_number_printed_in_pieces(self):
        """Found in Swiss law: <b>Art. 1</b><b>62</b> became "Art. 1 62"."""
        files, _ = make([("2000-01-01", law((162, "Text.")).replace("Art. 162", "<b>Art. 1</b><b>62</b>"), None)])
        self.assertEqual(lines(files)[1]["num"], "Art. 162")

    def test_an_article_whose_number_is_not_read(self):
        """Found in the Constitution of Australia: two sections with no title were read as part of the chapter."""
        xml = law((1, "One.")).replace('<art n="1">', '<art>')
        _, bad = make([("2000-01-01", xml, None)])
        self.assertTrue(any("has no number" in p for p in bad), bad)

    def test_two_provisions_with_one_name(self):
        _, bad = make([("2000-01-01", law((1, "One."), (1, "Other.")), None)])
        self.assertTrue(any("both called art_1" in p for p in bad), bad)


    def test_a_title_cut_in_two_loses_nothing(self):
        read = {**READ, "roles": [{"match": "art/no", "role": "head", "split": r"(Art\. \S+) - (\w+)"}, *READ["roles"][1:]]}
        _, bad = make([("2000-01-01", law((1, "One.")).replace("Art. 1<", "Art. 1 - Aims and scope<"), None)], read=read)
        self.assertTrue(any("`split` loses" in p for p in bad), bad)


class Flat(unittest.TestCase):
    """Laws printed as one paragraph after another."""
    PAGE = ("<html><script>var x=1;</script><div id=a><font><p>Republic of X</p><p>TITLE I</p><p>Aims</p><p><b>Art. </b>1. All <i>are</i> equal.</p>"
            "<p>Second line.</p><p>Art. 2. Two.</p></font></div></html>")
    READ = {"format": "html", "blocks": ["p"], "arrange": [
        {"unwrap": "font"}, {"name": "p", "re": "^TITLE", "as": "head"}, {"name": "p", "re": r"^Art\. \d", "as": "first"},
        {"mark": "first", "re": r"Art\. \d+\.", "as": "no"},
        {"group": "div", "before": "top", "starts": [{"match": "head", "as": "title"}, {"match": "first", "as": "article"}]}],
        "provisions": [{"match": "top", "name": "preface"}, {"match": "title", "kind": "tit", "id": "head", "re": r"TITLE (\w+)"},
                       {"match": "article", "kind": "art", "id": "first/no", "re": r"(\d+)"}],
        "roles": [{"match": "script", "role": "out", "why": "script"}, {"match": "title/head", "role": "num"}, {"match": "title/p", "role": "heading"},
                  {"match": "no", "role": "num"}, {"match": "top", "role": "text"}, {"match": "article", "role": "text"}]}

    def test_paragraphs_become_articles(self):
        files, bad = make([("2000-01-01", self.PAGE, None)], read=self.READ)
        self.assertEqual(bad, [])
        self.assertEqual([{k: s[k] for k in ("at", "num", "heading", "text") if k in s} for s in lines(files)], [
            {"at": "preface", "text": "Republic of X"}, {"at": "tit_I", "num": "TITLE I", "heading": "Aims"},
            {"at": "art_1", "num": "Art. 1.", "text": "All are equal.\nSecond line."}, {"at": "art_2", "num": "Art. 2.", "text": "Two."}])

    def test_the_numbers_a_browser_prints(self):
        """Found in Tajikistan: the powers of the parliament are numbered by the page, not by its text. And in Belarus: 89¹."""
        page = b'<ol start="3"><li>One<li>Two<ol type="a"><li>x</ol></ol><ol type="I"><li value="14">y</ol><p>Art. 89<sup><b>1</b></sup></p>'
        root = arrange.document(page, {"format": "html", "list_numbers": True, "arrange": [{"raise": "sup"}]})
        self.assertEqual(root.text(), "3. One4. Twoa. xXIV. yArt. 89¹")

    def test_lines_of_a_plain_text(self):
        root = arrange.document("1 § One\r\nmore\n\n2 § Two".encode("latin-1"), {"format": "text", "encoding": "latin-1", "arrange": [
            {"lines": "document", "at": "newline"}, {"group": "document", "starts": [{"match": r"line[.~=^\d+ §]", "as": "sec"}]}]})
        self.assertEqual([[k.text() for k in n.nodes()] for n in root.nodes()], [["1 § One\n", "more\n"], ["2 § Two"]])

    def test_a_page_says_its_own_alphabet(self):
        page = '<meta http-equiv="Content-Type" content="text/html; charset=windows-1251"><p>Конституция</p>'
        self.assertIn("Конституция", tree.parse(page.encode("cp1251"), "html").text())
        with self.assertRaises(UnicodeDecodeError):
            tree.parse("<p>perché</p>".encode("latin-1"), "html")

    def test_a_page_that_forgets_to_close_its_paragraphs(self):
        root = tree.parse(b"<div><p>One<p>Two<ul><li>a<li>b</ul><p>Three</div>", "html")
        self.assertEqual([k.tag for k in root.kids[0].nodes()], ["p", "p", "ul", "p"])

    def test_headers_and_page_numbers_of_a_pdf(self):
        """Found in the Polish constitution: "Art. 106." at the top of a page is not a header, "2415" is."""
        def at(text):
            return [(ch, 12.0, 0.0) for ch in text]
        pages = [(800, [(at(f"Dziennik Ustaw - {2400 + n} -"), 60, 30, False), (at(f"Art. {n * n}."), 60, 60, False), (at(f"Text {n}"), 60, 400, False)])
                 for n in range(1, 7)]
        with unittest.mock.patch.object(pdf, "_pages", lambda data, *how: iter(pages)):
            root = pdf.parse(b"")
        self.assertEqual([[k.attrs.get("running") for k in p.kids] for p in root.kids], [["yes", None, None]] * 6)

    def test_a_word_cut_at_the_end_of_a_line_of_a_pdf(self):
        """Found in Benin: "vice-/président" had become "viceprésident"; and in Burkina Faso: note 10 made of article 14 article 1410."""
        def row(text, y, small=""):
            return [*((ch, 12.0, 0.0) for ch in text), *((ch, 6.0, 5.0) for ch in small)], 60, y, False
        page = (800, [row("Article 14", 100, "10"), row("Le vice\x02président et la consti\x02tution.", 120), row("Un vice-président, une constitution.", 150)])
        with unittest.mock.patch.object(pdf, "_pages", lambda data, *how: iter([page])):
            head, first, second = pdf.parse(b"").kids[0].kids
        self.assertEqual([head.kids[0], head.nodes()[0].tag, head.nodes()[0].text()], ["Article 14", "sup", "10"])
        self.assertEqual(line(first.text()), "Le vice-président et la constitution.")
        self.assertEqual((first.attrs["gap"], second.attrs["gap"]), ("20", "30"))
        alone = (800, [row("a majority of two\x02thirds", 100)])                 # found in the Bahamas: "twothirds"
        with unittest.mock.patch.object(pdf, "_pages", lambda data, *how: iter([alone])):
            self.assertEqual(line(pdf.parse(b"").text()), "a majority of two-thirds")

    def test_a_word_cut_at_the_end_of_a_page_of_a_pdf(self):
        """Found in Moldova ("administrativ- / teritoriale") and in France ("l'article 51- / 1")."""
        def row(text, y):
            return [(ch, 12.0, 0.0) for ch in text], 60, y, False
        pages = [(800, [row("unități administrativteritoriale", 100), row("ale unităților administrativ- ", 700)]),
                 (800, [row("teritoriale, art. 51-", 100), row("1 și namely-", 120), row("a. life", 140)])]
        with unittest.mock.patch.object(pdf, "_pages", lambda data, *how: iter(pages)):
            said = [k.text().strip() for p in pdf.parse(b"").kids for k in p.kids]
        self.assertEqual(said, ["unități administrativteritoriale", "ale unităților administrativteritoriale,", "art. 51-1", "și namely-", "a. life"])

    def test_the_spaces_of_a_pdf_are_those_on_the_paper(self):
        """Found in Luxembourg: "e\x1d et" for "effet", with a space that takes no room; and in Bosnia: "iHercegovina"."""
        from lawreplay import pdf
        said = lambda line: "".join(ch for ch, *_ in line)
        for text, apart, then in (("eff ", 0, "eff"), ("défi ", 0, "défi"), ("défi ", .25, "défi "), ("The ", 0, "The "), ("i", .2, "i "), ("a", .01, "a")):
            line = [(ch, 10, 0) for ch in text]
            pdf._space(line, apart, .12)
            self.assertEqual(said(line), then)

    def test_titles_in_the_margin_of_a_pdf(self):
        """Found in the Bahamas: the titles in the margin came after all the text of the page. And in Luxembourg: the first line
        of the second column came before the last of the first, a note in smaller letters."""
        def row(text, x, y, size=12.0):
            return [(ch, size, 0.0) for ch in text], x, y, False
        page = (800, [row("1. One", 60, 100), row("2. Two", 60, 200), row("Aims", 400, 102), row("Scope", 400, 202)])
        two = (800, [row("one", 60, 100), row("a note", 60, 700, 8.0), row("two", 400, 100), row("three", 400, 200)])
        with unittest.mock.patch.object(pdf, "_pages", lambda data, *how: iter([two])):
            self.assertEqual([k.text().strip() for k in pdf.parse(b"", columns=[300]).kids[0].kids], ["one", "a note", "two", "three"])
        with unittest.mock.patch.object(pdf, "_pages", lambda data, *how: iter([page])):
            self.assertEqual([k.text().strip() for k in pdf.parse(b"", columns=[]).kids[0].kids], ["1. One", "Aims", "2. Two", "Scope"])
            self.assertEqual([k.text().strip() for k in pdf.parse(b"", columns=[300]).kids[0].kids], ["1. One", "2. Two", "Aims", "Scope"])

    def test_a_step_with_a_typing_mistake(self):
        with self.assertRaises(ValueError):
            arrange.document(b"<p>x</p>", {"format": "html", "arrange": [{"group": "p", "start": []}]})


class Scout(unittest.TestCase):
    def test_the_file_of_every_state(self):
        for f in sorted((ROOT / "states").glob("*.json")):
            with self.subTest(f.stem):
                self.assertEqual(scout.wrong(json.loads(f.read_text("utf-8"))), [])

    def test_the_first_page_is_not_the_act(self):
        """Found in two public archives of Italian law: "success", and only article 1."""
        page = lambda url, **_: Doc(url, b"<html><p>Art. 1. Alpha beta.</p></html>", "2026-12-26")
        self.assertEqual(scout.ask(page, "https://example.org", "alpha, BETA")["verdict"], "text")
        self.assertEqual(scout.ask(page, "https://example.org", "Art. 139")["verdict"], "other")


class History(unittest.TestCase):
    def test_change_insert_repeal_and_cause(self):
        files, bad = make([("2000-01-01", law((1, "One."), (2, "Two.")), None),
                           ("2010-01-01", law((1, "One."), ("1a", "New."), (2, "Two, changed.")), ["urn:x:a"]),
                           ("2020-01-01", law((1, "One."), ("1a", "New.")), ["urn:x:b"])])
        self.assertEqual(bad, [])
        late = [(s["at"], s["from"], s.get("after"), s.get("gone"), s.get("by")) for s in lines(files) if s["from"] > "2000-01-01"]
        self.assertEqual(late, [("art_1a", "2010-01-01", "art_1", None, ["urn:x:a"]), ("art_2", "2010-01-01", None, None, ["urn:x:a"]),
                                ("art_2", "2020-01-01", None, True, ["urn:x:b"])])

    def test_older_dates_in_the_first_document(self):
        """Found in Canada: sections that carry their own older day lost their place among the others."""
        read = {**READ, "provisions": [{**READ["provisions"][0], "from": "@since"}, READ["provisions"][1]]}
        xml = law((1, "One."), (2, "Two."), (3, "Three.")).replace('n="2"', 'n="2" since="1990-01-01"').replace('n="1"', 'n="1" since="1995-01-01"')
        files, bad = make([("2000-01-01", xml, None)], read=read)
        self.assertEqual(bad, [])
        self.assertEqual([p["at"] for p in L.replay(lines(files), "2000-01-01")], ["preface", "art_1", "art_2", "art_3"])

    def test_a_provision_that_moves(self):
        """Found in Italian law 241/1990: in 2005 its chapters were renumbered and chapter VI became another one."""
        files, bad = make([("2000-01-01", law((1, "One."), (2, "Two."), (6, "Six.")), None),
                           ("2005-01-01", law((6, "Six."), (1, "One."), (2, "Two.")), None)])
        self.assertEqual(bad, [])
        self.assertEqual([p["at"] for p in L.replay(lines(files), "2005-01-01")], ["preface", "art_6", "art_1", "art_2"])

    def test_a_country_that_only_reads_its_cache(self):
        """Found on the first live run: two countries read their saved copy again and would have missed every change."""
        class Cache:
            asked = 0
        table = {"country": "xx", "language": "en", "read": READ, "method": "0" * 16}
        act = {"key": "law", "id": "https://example.org/law", "title": "A law"}
        _, bad = build.build_act(table, Source([("2000-01-01", law((1, "One.")), None)]), act, Cache())
        self.assertTrue(any("marked fresh" in p for p in bad), bad)

    def test_the_act_ends_where_it_should(self):
        table = {"country": "xx", "language": "en", "read": READ, "method": "0" * 16}
        act = {"key": "law", "id": "https://example.org/law", "title": "A law", "has": "the last words"}
        _, bad = build.build_act(table, Source([("2000-01-01", law((1, "One.")), None)]), act, None)
        self.assertTrue(any("not all there" in p for p in bad), bad)

    def test_the_publisher_lists_more_than_we_have(self):
        """Found in two public archives of Italian law: a service answers "success" with article 1 only."""
        _, bad = make([("2000-01-01", law((1, "One.")), None)], index=["art_1", "art_2", "art_3"])
        self.assertEqual(sum("own index lists" in p for p in bad), 2)


class Today(unittest.TestCase):
    """A publisher that keeps only today's text: the record begins now, and holds the documents itself."""

    def day(self, day, xml, kept=()):
        class Now:
            documents = staticmethod(lambda act, fetch: iter([{"doc": Doc("https://example.org/law", xml.encode(), day), "holds": "today"}]))
        table = {"country": "xx", "language": "en", "read": READ, "method": "0" * 16}
        files, bad = build.build_act(table, Now, {"key": "law", "id": "https://example.org/law", "title": "A law"}, None, kept)
        rows = [json.loads(x) for x in files["sources.jsonl"].splitlines()]
        return files, bad, [{**r, "data": files[f"documents/{r['sha256'][:16]}.gz"]} for r in rows]

    def test_a_heavy_pdf_is_kept_as_its_lines(self):
        """Found in Indonesia: a booklet of 47 MB, almost all of it pictures, for 31,000 letters of law."""
        root, line = Node("document"), Node("line", {"x": "88", "bold": "yes"})
        line.kids, root.kids = ["Pasal 1", Node("sup"), "\x1d\n"], [line]
        sent = Doc("https://example.org/law.pdf", b"%PDF-1.4 pictures", "2026-12-26")
        kept = light(sent, root)
        doc = Doc(sent.url, kept, sent.retrieved, shape=lambda data: b"only for what was sent")
        self.assertEqual((doc.sha256, doc.size), (sent.sha256, sent.size))
        again = tree.parse(doc.data, "pdf")
        self.assertEqual((again.text(), again.kids[0].attrs, len(again.kids[0].kids)), (root.text(), line.attrs, 3))

    def test_a_change_is_found_and_both_documents_are_kept(self):
        one, bad, kept = self.day("2026-01-01", law((1, "One."), (2, "Two.")))
        self.assertEqual((bad, len(kept)), ([], 1))
        same, bad, still = self.day("2026-01-02", law((1, "One."), (2, "Two.")) + "<!-- served at noon -->", kept)
        self.assertEqual((bad, same["log.jsonl"], still), ([], one["log.jsonl"], kept))          # other bytes, same law: nothing to write
        two, bad, kept = self.day("2026-01-03", law((1, "One."), (2, "Two, changed.")), still)
        self.assertEqual((bad, len(kept)), ([], 2))
        self.assertEqual([(s["at"], s["seen"]) for s in lines(two)][-1], ("art_2", "2026-01-03"))

    def test_one_address_has_one_answer_in_a_run(self):
        """Found in Georgia: a page that counts its readers was asked twice, and the second build read another page."""
        with tempfile.TemporaryDirectory() as cache:
            answers = iter([b"read 1 time", b"read 2 times", b"read 3 times"])
            for want in (b"read 1 time", b"read 2 times"):                       # a run, and the run of the day after
                fetcher = fetch.Fetcher(cache)
                fetcher._get = lambda *_: (next(answers), 200, {})
                said = [fetcher("https://example.org/law", fresh=True).raw, fetcher("https://example.org/law", fresh=True).raw,
                        fetch.Fetcher(cache, offline=True)("https://example.org/law", fresh=True).raw]
                self.assertEqual(said, [want] * 3)

    def test_a_notice_instead_of_the_law_is_no_answer(self):
        """Found on GitHub's machines: the Bahamas sent them a web page where the PDF should be."""
        with self.assertRaises(tree.NotTheDocument) as e:
            self.day("2026-01-01", "<page>Checking your browser</page>")
        self.assertTrue(fetch.away(e.exception))
        with self.assertRaises(tree.NotTheDocument):
            tree.parse(b"<!DOCTYPE html><html>Blocked</html>", "pdf")

    def test_a_page_cut_short_is_not_a_repeal(self):
        whole = law(*((n, f"Text {n}.") for n in range(1, 21)))
        _, _, kept = self.day("2026-01-01", whole)
        _, bad, _ = self.day("2026-01-02", law(*((n, f"Text {n}.") for n in range(1, 6))), kept)
        self.assertTrue(any("cut short" in p for p in bad), bad)


class Robots(unittest.TestCase):
    def test_what_a_site_closes(self):
        site = "User-agent: BadBot\nDisallow: /\n\nUser-agent: *\nCrawl-delay: 5\nAllow: /\nDisallow: /filestore/*\nDisallow: */data.pdf\n"
        rules = robots(site)
        self.assertIn(("crawl-delay", "5"), rules)
        self.assertEqual([closed(rules, p) for p in ("/eli/cc", "/filestore/a.xml", "/ukpga/1/data.pdf", "/ukpga/1/data.xml")], [False, True, True, False])
        self.assertTrue(closed(robots(site, "badbot"), "/eli/cc"))
        self.assertEqual(robots(site, "claudebot", None), [])                    # nothing said to it by name
        self.assertFalse(closed(robots(""), "/anything"))


    def test_the_hours_a_publisher_asks_for(self):
        """Found in Austria: programs are welcome between eight in the evening and five in the morning."""
        night = {"hours": {"utc": ["19:00", "03:00"], "why": "at night"}}
        self.assertEqual([build.open_now(night, t) for t in ("12:00", "19:00", "23:59", "02:59", "03:00")], [False, True, True, True, False])
        self.assertTrue(build.open_now({}, "12:00"))


class Published(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.where = pathlib.Path(self.dir.name)
        self.files, bad = make([("2000-01-01", law((1, "One."), (2, "Two.")), None), ("2010-01-01", law((1, "One!"), (2, "Two.")), ["urn:x:a"])])
        self.assertEqual(bad, [])
        self.write(self.files)

    def tearDown(self):
        self.dir.cleanup()

    def write(self, files):
        for n, b in files.items():
            (self.where / n).write_text(b, "utf-8", newline="\n")

    def test_good(self):
        self.assertEqual(check.act(self.where), [])

    def test_one_letter_changed(self):
        self.write({"log.jsonl": self.files["log.jsonl"].replace("Two.", "Too.")})
        self.assertIn("prints.tsv is not what the log gives", check.act(self.where))

    def test_a_line_taken_away(self):
        self.write({"log.jsonl": "".join(self.files["log.jsonl"].splitlines(True)[:-1])})
        self.assertIn("prints.tsv is not what the log gives", check.act(self.where))

    def test_the_past_rewritten(self):
        old = lines(self.files)
        new = [{**s, "text": "Uno."} if s["at"] == "art_1" and s["from"] == "2000-01-01" else s for s in old]
        gone, came = build.corrections(old, new)
        self.assertEqual([(s["at"], s["text"]) for s in gone + came], [("art_1", "One."), ("art_1", "Uno.")])

    def test_compare(self):
        log = lines(self.files)
        full = "# A law\n\n**Art. 1** One!\n\n**Art. 2** Two."
        self.assertEqual(compare.copy(log, "2026-01-01", full)["share"], 1)
        self.assertEqual([m[0] for m in compare.copy(log, "2026-01-01", "# A law\n\nArt. 1 One!")["missing"]], ["art_2"])


if __name__ == "__main__":
    unittest.main()
