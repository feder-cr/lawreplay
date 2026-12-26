# LawReplay 0.1

**Same law, same day, same fingerprint.**

This document defines one way to record how a law changes over time, for any country, and one way to prove that the
record is right. Two people who follow it, starting from the same official documents and the same table, get the same
`log.jsonl` and `prints.tsv`, byte for byte. Two people who start from different copies of the same law can tell in a
second whether the copies say the same.

MUST, SHOULD and MAY have the meaning of RFC 2119. Status: draft.

## 1. What it fixes, and what it leaves alone

| It fixes, for every country | It leaves to each country |
|---|---|
| how a change is written down (section 2) | what a law is, how it is divided, what its parts are called |
| what counts as the same text (section 3) | the words of the law, which are never rewritten |
| the fingerprint of a law on a day (section 4) | which acts to record |
| how a record is replayed and written (section 5) | where the official source is and how to read it (its *table*, section 6) |
| what a checker must refuse (section 7) | everything a checker cannot decide |

It is not a new document format. Provisions are named as in Akoma Ntoso (OASIS), acts by the address their own
publisher gives them (ELI, URN:LEX/NIR, or a permanent URL). A record can be turned into git, Markdown, a database or
Akoma Ntoso; none of those is the record.

The text in a record is not authentic. The official gazette is.

## 2. The record

A corpus is a folder `corpus/<country>/<act>/`. `<country>` is the ISO 3166-1 alpha-2 code in lower case. Each act has
these files, in UTF-8, where every line ends with `\n`:

| File | What it holds |
|---|---|
| `log.jsonl` | the law: one *statement* per line, in order of time |
| `act.json` | what the act is, and what the record covers (2.3) |
| `sources.jsonl` | every official document read, and what became of its letters (2.4) |
| `prints.tsv` | the fingerprints of the act on each day it changed (section 4) |
| `notes.jsonl` | only if there are any: what the publisher says about a provision, which is not law (2.5) |
| `corrections.jsonl` | only if there are any: how the past came to read differently (2.2) |
| `documents/` | only if the publisher keeps no past: the documents themselves, because nobody else has them (2.6) |

### 2.1 A statement

> From this day, this provision reads like this, because of this act, as this document says.

| Key | | Meaning |
|---|---|---|
| `at` | always | the provision, by its Akoma Ntoso name: `art_9`, `sec_312.2`, `art_14-bis`, `chp_I`, `preamble`; or by the publisher's own lasting name, when it gives one. One or more parts joined by `__`; a part is letters and numbers of any script (Unicode L and N), `.`, `-` and `_`, with no `__` inside, and starts with a letter or a number |
| `from` | one of the two | the first day it reads like this: the day of effect. If the publisher gives only another day, `dates` in `act.json` says which. Never the day of download |
| `seen` | one of the two | when the publisher states no date: the day the text was first read |
| `num`, `heading`, `text` | | its number, its heading, its text, as canonical text (section 3) |
| `gone` | | `true`: from this day the provision is not part of the act. The statement carries the `num` and `heading` that the document still shows, if any, and never a `text` |
| `after` | | where it stands from this day: right after that provision, or first of all if `^`. Written only when it is needed (5.2) |
| `scope` | | the territory it applies to, when the publisher gives one: one line, as written there |
| `by` | | the acts that made the change, **only if the publisher says so**, never a guess. Several when it names several for that day; each one once, sorted by code point |
| `published` | | the day the change was published, when the publisher says so |
| `src` | always | the first 16 hex digits of the SHA-256 of the document that says this. It MUST be in `sources.jsonl` |

There are no other keys. A key with nothing to say is not written: no `null`, no empty string, no empty list, no
`"gone":false`. A statement that is not `gone` has at least one of `num`, `heading` and `text`. Keys are written in the order of the table, `from` before `seen`, with no space between JSON tokens.
Only `"`, `\` and the characters U+0000 to U+001F are escaped, as `\"`, `\\`, `\n`, `\r`, `\t`, `\b`, `\f`, or `\u00xx` with lower-case digits.

A name SHOULD NOT pass from one provision to another. When a publisher renumbers, and an old name now belongs to a
provision in another place, the statement says where it stands (`after`). A checker cannot see this and does not try.

### 2.2 Time

A date is `YYYY-MM-DD`. Dates before 1970 and dates in the future are ordinary.

The record keeps two clocks. `from` is when the law changed. `seen`, `retrieved` in `sources.jsonl` and
`corrections.jsonl` are when the record learned it. When a new run finds that the past reads differently, the log is
rewritten and one line is appended to `corrections.jsonl`, with `seen`, `who` (`publisher` if the same `method` now
reads something else, `method` if that changed), `was` and `is` (the statements that left and those that came).

### 2.3 `act.json`: what the act is, and what the record does not know

| Key | Meaning |
|---|---|
| `lawreplay` | the version of this document |
| `id`, `same_as`, `title`, `country`, `language`, `enacted`, `published` | the act: the publisher's own address for it, its other official names, its days |
| `history` | `kind` is `every version published by the source`, `some version published by the source` (`gaps` says which are not here) or `today only`; `from`, `to` and `days` are those of `prints.tsv` |
| `dates` | which day `from` is, when it is not the day of effect: `published`, `enacted`, or `edition`, the day to which the first edition that shows the change is current: the change took effect on that day or before |
| `outdated` | why the text is not the one in force today, when the publisher's own copy is old: which later law changed it, as far as is known. Whoever shows the act MUST say it |
| `gaps` | what the record does not hold: periods without versions (`from`, `to`) or missing parts, each with `why` |
| `known_errors` | what is wrong in the publisher's own data and is repeated here, each with `at` and `why`. The record is not corrected by hand |
| `publisher`, `site`, `licence`, `official` | where the text comes from, under what terms, and whether it is authentic: this goes wherever the record goes |
| `causes` | `changes`, the statements after the first day; `words`, those of them where the words change or the provision comes or goes (also one that is first named as `gone`); `named`, how many of these have `by` |
| `index` | `listed`, the provisions in the publisher's own index; how many are `in_force` and how many `gone` in the log. `null` when the publisher has none |
| `notes` | how many lines `notes.jsonl` has |
| `method` | a name for the table and the program that made the record, which changes when either does: here, the first 16 hex digits of the SHA-256 of their files |
| `print` | the last row of `prints.tsv` |

`outdated`, `gaps`, `known_errors` and any other key with nothing to say are not written.

### 2.4 `sources.jsonl`

One line per document, in the order in which they were read: `sha256` (all 64 digits), `url`, `bytes`, `retrieved` (the
day), `letters`, `kept` and `left`. `letters` is the length of `words` (3.2) of all the text of the document; `kept` is
the part that is in the act; `left` says, for each reason, how much was left out. A document taken out of an archive is
hashed by itself, not with the archive.

### 2.5 `notes.jsonl`: what the words do not say

Publishers add notes to the law: which act changed it, and above all what its words cannot show. In Italy the crime of
adultery is still printed in the penal code, and only a note says that the Constitutional Court struck it down in 1968
and 1969. A note is not law, so it is not in the log nor in the fingerprints. It is not thrown away either: one line for
each change of the note on a provision, with `at`, `from` or `seen`, `text` (absent when the note is taken away) and
`src`, as in 2.1, sorted by day. Whoever shows a provision SHOULD show its note next to it, and say whose it is.

### 2.6 `documents/`: when the publisher keeps only today's text

Many publishers show the law as it is now and keep nothing of how it was. Its history can be recorded only from now on,
by asking again and noting what changed; `kind` in `history` is then `today only`, and the statements carry `seen`. If
the document of a past day were not kept, nobody could check the record any more. So each document that said something new
is kept as it was sent, compressed with gzip, in `documents/<first 16 hex digits of its SHA-256>.gz`, and
`sources.jsonl` lists those documents and no others. The log is what they give, read again in order with today's table.
A PDF of more than 3 million bytes, which is mostly pictures, is kept as what was read from it: a JSON object with `pdf` (the
SHA-256 of the file), `bytes` (its size) and `lines`, the tree of section 6 with each element as `[name, attributes, contents]`.

## 3. The same text

Unicode 15 or later. A text with a character that Unicode 15 does not have may give other `words` elsewhere.

### 3.1 Canonical text

A *line* is made from a string by these steps, in this order:

1. Remove U+00AD, U+200B, U+2060 and U+FEFF.
2. Apply normalization form NFC.
3. Replace every run of white space with one space. White space is U+0009 to U+000D, U+0020, U+0085, U+00A0, U+1680,
   U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F, U+3000.
4. Remove a space at either end.

`num` and `heading` are one line. `text` is one or more lines joined by `\n`, with no empty line. Nothing else is
changed: quotes, dashes, capitals and the publisher's spelling stay as they are.

### 3.2 Words

`words(s)` is what is left of a text when layout, punctuation, capitals and accents are ignored. It is how copies in
different formats are compared.

1. Apply NFKD, then the full default lower-case mapping, with no language rules, then NFKD again.
2. Remove U+0300 to U+036F.
3. Replace U+03C2 (final sigma) with U+03C3.
4. Keep only characters whose general category is a letter, a number or a mark (L, N, M).

A Japanese or Arabic mark is kept, because it changes the word. `words` ignores real differences (`año` and `ano` are
equal), so it never proves that two texts are identical. `exact` does.

## 4. Fingerprints

The *print* of a provision is its non-empty `num`, `heading` and `text`, in that order, joined by `\n`.

On a given day, for the provisions in force (5.1), in order:

- **`words`** is the SHA-256 of one string: `words(print)` of the first, then of the second, and so on, with nothing
  between. It does not depend on how the law is cut into provisions or on their names, so any project can compute it
  from its own copy.
- **`exact`** is the SHA-256 of one string with a line for each provision: its name, a tab, the SHA-256 of its print,
  `\n`.

Hashes are lower-case hexadecimal, of UTF-8 bytes. `prints.tsv` starts with the line `day`, `provisions`, `words`,
`exact`, separated by tabs. Then there is one line for each different day on which a statement starts, oldest first,
with the number of provisions in force.

## 5. Reading and writing a log

### 5.1 Replay

The *day* of a statement is its `from`, or its `seen` if it has no `from`. The act on day D is found by reading the log
from the top:

1. Skip a statement whose day is later than D.
2. If the provision is new, insert it: right after the one named in `after`, first if `after` is `^`, last if there is
   no `after`. If it is known and the statement has `after`, take it out and insert it again there. If it is known and
   there is no `after`, it stays where it is. `after` names another provision, brought in by an earlier line.
3. The statement replaces what was known of that provision.

The provisions whose last statement is not `gone` are the act on day D, in that order. A provision that is gone keeps
its place, so that later ones can stand after it.

### 5.2 The one way to write it

Documents are taken oldest first. For each one:

1. For each provision, in the order of the days their statements get and, for one day, in the order of the document: if
   its print is not the one in force, or it was gone, write a statement. Its day is the day of the document, or the one
   the document itself gives for that provision, if that is not later and comes after the last statement on that
   provision. A new provision stands after the nearest one before
   it in the document that the log already has, or first (`^`) if there is none. One that the document shows as repealed
   is written with `gone`, even if the log never had it.
2. For each provision of the log that is in force and is not in the document, in the order in which they first came
   in: write a statement with `gone`.
3. If the provisions of the document now stand in another order than in the log, some have moved. Those that stay are
   the longest run already in order; among runs of equal length, the one that ends earliest in the document, then the
   one whose previous member stands earliest, and so on back. Each of the others, in the order of the document, gets
   `after`, on its statement of that day or on a new one that repeats its text.

A document that holds every version of every provision is read as if there were one document for each day in it.

Then, over the whole log: statements are sorted by day, those of one day keeping the order in which they were written.
Of two statements on one provision for one day the later one counts. An `after` that moves nothing is not written. A
statement that changes neither the print, nor `gone`, nor the place is not written. The place is counted among all the
provisions, those that are gone included.

**Proof.** For every source document that shows the act on a day, `words` of the replay on that day MUST equal `words`
of what the table keeps of that document. If two documents show the same day, the later one counts. For a document that
holds every version, this proves only that the log keeps what was read from it: there, the index and a comparison with
another official copy matter more.

## 6. The table of a country

Adding a country means writing two files in `countries/<country>/`.

`table.json` says what each part of an official document is. It is data, so that a lawyer of that country can review it.
It names the country (`country`, `name`, `language`), the source (`publisher`, `site`, `licence`, and in `official`
whether its text is authentic), and the `acts`: for each one `key` (its folder), `id`, `title`, and `same_as`,
`enacted`, `published`, `dates`, `outdated`, `gaps`, `known_errors` as in 2.3; `some`, if the source has versions that are not read; `has`, a phrase from the end of the act, without
which the act is not all there; any other key is for `source.py`. If the site has to be asked before a program reads it
every day, `ask_first` says why, and no robot runs that country; if it answers people and never the machines of the workflow,
`by_hand` says so, and a person runs it. A site whose `robots.txt` cannot be read is closed (RFC
9309), unless the publisher's own guide gives that host to programs: `programs` names the host and the guide. If the
guide asks for a pause between requests, `pause` is that number of seconds; if it asks programs to come only at some hours,
`hours` has `utc`, the first and the last, and `why`. `read` says how to read a document:

| Key in `read` | Meaning |
|---|---|
| `format` | `xml`, `html`, `json`, `text` or `pdf`. Any document becomes one tree of elements; a plain text is one element, `document`; a PDF is `document/page/line` (below) |
| `encoding` | of an `html` or `text` document, when what it says of itself is wrong or missing. A byte that means nothing in it is an error |
| `list_numbers` | `true` for an `html` document whose lists are numbered by the browser (`<ol>`): the numbers it prints are part of the text |
| `word_gap` | of a `pdf` that forgets some of its spaces: two letters further apart than this share of their size are two words. A space that takes no room after `fi`, `fl` or `ff` is none |
| `letters` | of a `pdf` with a font that gives a wrong code to some letters: what each code stands for, `{"\u001d": "ff"}` |
| `columns` | of a `pdf` that gives its lines in another order than the page shows (the titles in the margin after all the text): they come from the top down, one column after the other; the list says at which `x` each new column begins, and is empty for one column |
| `arrange` | steps that give a flat document the shape of its law (below) |
| `provisions` | which elements are provisions, and their names: `match`, then `name`, or `id` (where the number is), `re` (group 1 is the number), `kind` (the Akoma Ntoso prefix), `nest` (prefix with the enclosing provision), `from`, `scope`. First rule that fits wins. An element that fits and has no number is an error, unless the rule says `maybe` |
| `versions` | for documents that hold several versions of a provision: `match`, `from`, `published`, `by` |
| `roles` | what the text of an element is: `num`, `heading`, `head` (both in one string, with `split`), `text`, `gone` (a notice that the provision is repealed, or not yet in force), or `out` with `why` and, for a note worth keeping (2.5), `keep`. First rule that fits an element wins; the nearest element with a role decides, but nothing inside an `out` comes back |
| `same_name` | `count` for a source whose acts can have two provisions with one name (two annexes, each with its article 1): the second is `NAME~2`. Without it, that is an error |
| `clean` | marks the publisher adds inside the text: `re` and `why`. With `rest`, everything from the mark to the end of the provision; with `keep`, as above |
| `footnotes` | notes printed away from the text, hung from a mark in it: `mark` fits the mark and `to` reads the name it points to; `note` fits the note and `id` reads its name (a leading `#` is dropped); `drop` is its own number, which means nothing elsewhere. The note goes to the provision that holds the mark (2.5); its own element is `out` |
| `blocks`, `spaced`, `newline_is_break` | what starts a new line, what is set apart by a space, whether a line break in the source is one |

`match` is a *selector*, read from the right: the last step is the element itself. `a/b` is a `b` right inside an `a`;
`a//b` is a `b` anywhere inside an `a`; `*` is any element. A step can carry conditions: `[@x]` (has the attribute),
`[@x=v]`, `[@x^=v]` (starts with), `[@x~=re]` (fits a regular expression), and the same with `.` for all the text inside
the element, white space folded: `[.^=v]`, `[.~=re]`. A condition cannot contain `]`. Values such as `id` and `from`
are read by a path from the element: `@x`, `child/@x`, `child//grandchild`, or `.` for its own text. In a name, spaces
become `-`, `:` becomes `.`, and other punctuation is dropped. Namespaces are ignored. A JSON object is an element whose
children are named by its keys, and the members of a list are called `item`.

Many publishers print a law as one paragraph after another, with nothing around an article. The steps of `arrange` put
an element around what belongs together. They are applied in order, before anything is read, and can only move and wrap:
the text of the document stays the same, letter by letter (and number by number, for `raise`).

| Step | What it does |
|---|---|
| `{"unwrap": sel}` | the elements that fit go away, and what is inside them stays where it was |
| `{"raise": sel}` | the figures inside the elements that fit are written as raised figures: article 89¹ is not article 891, and has the same `words` |
| `{"lines": sel}` | inside each element that fits, every line up to a `<br>` becomes an element `line`; with `"at": "newline"`, up to a line break of the source |
| `{"name": sel, "as": x, "re": re}` | the elements that fit are now called `x`; with `re`, only if their text, white space folded, fits it |
| `{"mark": sel, "re": re, "as": x}` | the beginning of the element that fits `re` ("Art. 1.") becomes an element `x` inside it |
| `{"group": sel, "starts": [{"match": sel, "as": x}, ...]}` | inside each element that fits, a child that fits one of `starts` opens a new element `x`, which takes it and every child after it up to the next start. `group` may be a list. With `"before": x`, what comes before the first start goes in an element `x` |

A PDF holds letters put on paper, not paragraphs. If it does not hold the shapes of its letters, the reader uses its own,
never those of the machine it runs on: a line has to stand at the same height everywhere. Each printed line becomes a `line` that knows where it stands: `x` and
`y` in points from the top left of the page, `gap`, how far it is from the line above, the `size` of most of its letters,
`bold=yes`, and `running=yes` if it is a header, a footer or a page number: the same words, or words with a number that
grows by one on each page, near the edge of at least three pages. Small raised letters (the mark of a note) are an element
`sup` inside the line. The lines are those of PDFium, in the order in which the PDF gives them. A word cut at the end of a
line is whole again, with its hyphen only if the document writes it with one elsewhere. The table says what each line is,
like any other text: `arrange` turns lines into articles.

**Nothing is lost in silence.** Every character of a source document that is not white space MUST fall under a role.
Text under no role, or outside any provision, is an error. For each document, letters kept plus letters left out, each
with its reason, MUST equal the letters in the document.

`source.py` says where the documents are. A country whose publisher has today's text of each act at one address does not
need it: each act gives its `url`, and that is all. Otherwise:

- `documents(act, fetch)` yields them oldest first, as `{"doc", "day", "by", "published"}` when each is the act on one
  day, as `{"doc", "holds": "history"}` when one holds every version, or as `{"doc", "holds": "today"}` when the
  publisher keeps only the current text.
- `causes(reading)`, optional, gives for each provision the acts its notes cite. Those that were not cited in the
  document before are the cause of a change. The element of a chapter holds its articles too: do not take their notes.
  Documents are read side by side, so it sees one alone; what else it needs, `documents` gives with that document as
  `"hint"`, and it comes as a second argument.
- `index(act, fetch)`, optional, lists the provisions of the act **from another document of the publisher**. A country
  SHOULD have it: a service can answer "success" with only the first article of a law, and nothing in that answer
  says so.

`fetch(url, data=None, headers=None, method=None, fresh=False, only=None, shape=None)` returns the document, with
`data`, `url` and `sha256`. The `data` of a request is sent as JSON, or as it is when it is a string (a form). `fresh`
asks the site again at every run: it is for lists and for documents that can change, never for a past version. A country
that marks nothing fresh would never learn of a change, and is refused. `only` takes the document out of an archive.
`shape` puts it in another form before it is read, and may drop nothing; the hash stays that of what the publisher sent.
`reading.nodes` gives the element of each provision, `reading.root` the whole document.

A program that reads a site MUST use the publisher's own service, within its terms and limits, one request at a time;
MUST follow its `robots.txt`, with the delay it asks for, and what it says to AI agents if one of them is asking; and
MUST NOT go around a login, a paywall or a protection against robots.

## 7. What a checker refuses

An act is published only if none of these is true:

1. A text of a source document has no role, or its letters do not add up.
2. Replay does not give back a source document (5.2).
3. The publisher's index lists a provision on which the log has no statement.
4. A statement breaks section 2, or its text is not canonical; the days are not in order; a provision has two
   statements for one day; an `after` moves nothing, or a statement changes nothing (5.2).
5. `prints.tsv` is not what the log gives.
6. Two provisions of one document have the same name.
7. The act does not contain the phrase its table says it must (`has`), or, where only today's text is known, more than a
   fifth of its provisions are not there any more. A page cut short looks like a great repeal; a person decides which it is.

`lawreplay check` applies 4 and 5, the sum in 1, and the documents of 2.6, with nothing but the published files. `lawreplay run --offline`
applies them all from the cached documents.

Everything else is a fact to be stated, not a fault: a history that starts late, a change without a stated cause, a
publisher with no index. A checker MUST print those facts next to its verdict.

**What no checker can see.** It proves that no text was lost. It cannot know that an editor's note was taken for law,
or the reverse. A person who reads that language must look at a table before its country is published, and two copies
that do not give the same fingerprint are the best way to find such a mistake.

## 8. Conformance

An implementation, in any language, conforms if it reproduces every case in `vectors/`, and gives the published
`prints.tsv` from the published `log.jsonl`.

- `text.json`: for each `in`, the `line` of 3.1 and the `words` of 3.2.
- `replay.json`: a `log`, the `states` (the names in force, in order, on a `day`) and the `prints`.
- `refuse.json`: each `log` breaks one rule of section 2, 3 or 5. A checker MUST refuse it. (`src` is not checked here:
  there is no `sources.jsonl`.)
- `refuse_raw.json`: each `raw` is one line of a log that says something right in a form that is not the standard one.

`verify/verify.pl` is a second implementation of sections 3, 4, 5 and 7, in another language, written from this document
by someone who had not seen the first.

## 9. A whole state as a git repository

The same record, for all the acts of a state at once, in the form that people who write programs already know:

- **a file is an act**; it holds the provisions in force, in order, as Markdown. The letters and digits of the file, after its line `---`,
  are the `words` (3.2) of the act;
- **a commit is a new version of one act**, made only if its `words` change. Commits are in order of the day on which they take effect, across all acts;
- **the author** is the act that made the change, as the source names it; if the source names none, the commit says so;
- **the date** is the day of effect at 12:00 UTC. Git holds no date before 1970: the title of every commit begins with the real day;
- the message ends with `In-force:` (the day), `Changed-by:` (one for each act), `Act:` (its identifier), `Words:` (the first fingerprint of
  the act on that day) and `Source:` (the SHA-256 of the document it was read from);
- a change already decided is committed on the day it takes effect, not before;
- if the source prints a past text differently from how it did, that is one more commit, dated the day it was seen, that says so.

One act can have a repository of its own, with the same commits: there a file is a provision, so that each has its own history, and `INDICE.md`
(or the word for it in the language of the law) lists them in the order of the act.

The branch `state` holds what the next run has to know: for each act the day and the fingerprint of its last commit (`acts/`), the changes to
come (`later.tsv`) and the day of the last run. `python -m lawreplay nation` makes such a repository, adds what is new, and compares it with the
source read again from zero.

## 10. Known limits of 0.1

- The unit is the provision the publisher versions (an article, a section). Paragraphs inside it have no name.
- A notice that a part of a provision was repealed ("paragraph repealed by...") stays in the text as printed.
- A provision that is renumbered is one that ends and one that begins, unless the publisher links them.
- Meaning that changes without a change of words (a judgment, a transitional rule elsewhere) is known only as far as
  the publisher says it in a note.
- Images and formulas published as pictures are not text and are not in the fingerprint.
- `by` names the act, not the article of it.
- A change of `scope` alone, with the same words, is not recorded.
- Two texts of one provision, in force on the same day in two territories, need two names.
