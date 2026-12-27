# LawReplay

**Same law, same day, same fingerprint.**

Laws change. LawReplay writes each change down once, from the official source, and gives the law back as it was on any
day. It is two things:

- **a standard** ([SPEC.md](SPEC.md)): one way to record how a law changes, the same for every country, and one way to
  prove that the record is right;
- **a workflow** ([lawreplay.yml](.github/workflows/lawreplay.yml)): every day, for each country on its own, it fetches
  the official documents, builds the record, checks it, and publishes it only if it passes. No hands.

<!-- lists -->**176 acts of 148 states and territories are built and checked here: 24 with their past versions, 32 from an official copy that is itself out of date. For 211 the list says where their law is.**<!-- /lists -->

| | |
|---|---|
| [STATES.md](STATES.md) | where the law of each state is, and what a program finds there today |
| [corpus/](corpus) | the acts built here, with every version the source publishes |
| [NEW_COUNTRY.md](NEW_COUNTRY.md) | how to add a country, with two files |

**The same thing for a whole state, in git itself:** [leggi-italiane](https://github.com/leggi-italiane/atti-normativi-della-repubblica-italiana) holds every act of the Italian State since
1861. A file is a law, a commit is a change of it, and its author is the law that made the change. `python -m lawreplay nation` makes such a
repository and adds, every night, what is new ([SPEC.md](SPEC.md), section 9).

**Laws as git repositories, each state in its own language** (a file for each provision, a commit for each change, the law that
made it as the author):

| State | On GitHub |
|---|---|
| Armenia | [hayastani-orenkner](https://github.com/hayastani-orenkner) |
| Australia | [laws-of-australia](https://github.com/laws-of-australia) |
| Austria | [gesetze-oesterreichs](https://github.com/gesetze-oesterreichs) |
| Brazil | [leis-do-brasil](https://github.com/leis-do-brasil) |
| Canada | [laws-of-canada](https://github.com/laws-of-canada) |
| Denmark | [danmarks-love](https://github.com/danmarks-love) |
| European Union | [laws-of-the-european-union](https://github.com/laws-of-the-european-union) |
| Finland | [suomen-lait](https://github.com/suomen-lait) |
| Georgia | [sakartvelos-kanonebi](https://github.com/sakartvelos-kanonebi) |
| Hungary | [magyarorszag-torvenyei](https://github.com/magyarorszag-torvenyei) |
| Italy | [leggi-italiane](https://github.com/leggi-italiane) |
| Japan | [nihon-no-horitsu](https://github.com/nihon-no-horitsu) |
| Liechtenstein | [gesetze-liechtensteins](https://github.com/gesetze-liechtensteins) |
| Lithuania | [lietuvos-istatymai](https://github.com/lietuvos-istatymai) |
| Malta | [laws-of-malta](https://github.com/laws-of-malta) |
| Netherlands | [wetten-van-nederland](https://github.com/wetten-van-nederland) |
| Slovakia | [zakony-slovenskej-republiky](https://github.com/zakony-slovenskej-republiky) |
| Spain | [leyes-de-espana](https://github.com/leyes-de-espana) |
| Switzerland | [gesetze-der-schweiz](https://github.com/gesetze-der-schweiz) |
| United Kingdom | [laws-of-the-united-kingdom](https://github.com/laws-of-the-united-kingdom) |
| United States (federal law) | [laws-of-the-united-states](https://github.com/laws-of-the-united-states) |
| Uzbekistan | [ozbekiston-qonunlari](https://github.com/ozbekiston-qonunlari) |
| Åland Islands | [alands-lagar](https://github.com/alands-lagar) |

Only Italy has all the acts of the State since 1861 (those Normattiva gives a text of); the others have one or two laws each.

Others already keep large archives of law in git, each in its own way. What is still missing is a common way to say
whether a copy is complete, one's own or another's. That is the part done here.

## What it proves

1. **Nothing is lost in silence.** Every letter of an official document is either in the record or left out for a
   stated reason. If a text has no rule, the act is not published.
2. **The history is real.** Replayed, the log gives back every version the publisher ever put out.
3. **It is all there.** The publisher's own index is read from another service and compared: a site can answer
   "success" with only the first article of a law.
4. **Anyone can check.** The fingerprint ignores layout, so copies in different formats can be compared. Two programs
   written apart, in two languages, the second from the document alone, give the same ones.

It does not prove that the law is authentic (the gazette is), nor that an editor's note was not taken for law: a
person has to look at a new table once, and compare it with another official copy. For Italy that copy is the gazette
itself: the 31 articles of law 241 of 1990, as they were on the first day, are the same in the Gazzetta Ufficiale, letter
by letter.

## What came out of it

- **The official copy online is often old.** For many states the constitution that the state itself serves is not the one
  in force: later amendments exist only as scans, or are not there. The record says so (`outdated`), instead of passing it off
  as today's law.
- **"Success" is not success.** Asked for a whole law, one national service answers with its first article. Another reads
  the date 01.07 as 7 January when the program does not name its language, and gives the law of another day.
- **Many publishers keep no past.** For their laws the history begins on the day this repository first read them, and the
  documents are kept here, because nobody else will.
- **Some states close their law to programs, and some forbid copies.** They are in the list, with the reason. Nothing here
  goes around a refusal.

## Try it

Python 3.10 or later, nothing to install (only to read the law of a country that publishes it as a PDF again:
`pip install -r requirements.txt`).

```sh
python -m lawreplay check                                          # check every act here, with no network
perl verify/verify.pl                                              # the same, with a program that shares no code
python -m lawreplay show it/costituzione 1990-01-01 art_9          # an article on a day
python -m lawreplay log it/costituzione art_117                    # every change to it, and the act that made it
python -m lawreplay compare it/costituzione 2026-12-26 copy.md     # what somebody else's copy lacks, and has in excess
python -m lawreplay git it/costituzione ./constitution             # the same history as a git repository
python -m lawreplay nation gb join ./united-kingdom-law             # all the acts of a state here, one commit for each change
python -m lawreplay run es                                         # fetch, build and check a country again
python -m lawreplay scout fr ke                                    # is the law of these states still where the list says
```

## How it runs by itself

- **Every day**, one job for each country: fetch, read, build, check, then build a second time and compare every byte.
  A country that fails keeps its last good record and turns the run red; the others go on. A site that does not answer
  leaves the record as it was, and turns the run red only after a week of silence.
- **Every week**, every state: the workflow asks each official source for one act and looks in it for a sentence from its
  last pages. If a source moves, closes or opens, the list says so.
- **On a change** to a table or to the program: the same checks, on the documents already fetched.

The programs follow each site's `robots.txt` and the pause it asks for, and never go around a login or a protection.
A country whose source is closed to robots, or never answers the machines of GitHub, is run by a person: its table says why.

## Status

Draft 0.1. For most states one act, the constitution; for some, two or three with their whole history. Not yet whole
countries: that is the next step, and it needs no new rule.

## Licence

The standard and the data ([SPEC.md](SPEC.md), `vectors/`, `states/`, the tables, and the arrangement of the corpus) are
[CC0 1.0](LICENSE-CC0): use them as you like. The programs are [Apache 2.0](LICENSE). The texts of the laws come from the
official services named in each `act.json`, under the terms stated there; they are not authentic, the official gazette is.
Where a publisher forbids copies, its text is not here, and [STATES.md](STATES.md) quotes its words. A publisher that wants
its text out can say so in an issue: it comes out.
