# Add a country

You write one or two files. The checker says when they are right. No other file changes.

```
countries/<code>/table.json     what each part of the official document is
countries/<code>/source.py      where the documents are; not needed if today's text of each act is all there is, at one address
```

`<code>` is the ISO 3166-1 alpha-2 code in lower case.

## Steps

1. **Start from the official source**: `states/<code>.json` says where it is. It must be the state's own service, not a
   private copy. Prefer, in this order: every version of the act with its dates; the act on any past day; today's text
   only. And for the format: XML or JSON, HTML, plain text, PDF. Read its terms and its limits. Stop if it needs a login, a
   payment, or if it refuses programs: say so instead of going around it. If its terms forbid copies of the laws, put its
   words in `forbids`, in `states/<code>.json`, and stop there too. `python -m lawreplay page <url>` shows an
   address as a program sees it (`--links`, `--find`, `--raw`), and follows `robots.txt`.
2. **Choose two acts**: the constitution, or the most basic act there is, and one ordinary act that has been amended
   several times. If the service's `robots.txt` closes the address you need, look for another official service. If
   there is none, write why in `ask_first`: a person can go on by hand, a robot cannot.
3. **Copy the nearest example.** One document per act with all versions: `es`. One document per day: `gb`, `us`, `jp`.
   Akoma Ntoso in a zip: `it`. Today only: `de`. A PDF: `xk`. A page where the articles are paragraphs one after
   another: the steps of `arrange`. The language of the rules is in SPEC.md, section 6.
4. **Write `source.py`**, then run `python -m lawreplay look <code> <act>`. It lists every place, in all the documents,
   that holds text, and the role each one gets now. Old versions often hold things the last one does not. With `--lines`
   it prints the pieces one by one.
5. **Write the roles** until no line says `NO RULE` or `IN NO PROVISION`. For each part, ask: is it the law, or did the
   publisher add it? The law is `num`, `heading` or `text`. What the publisher added is `out`, with the reason, and with
   `keep` if it is a note a reader needs (a court struck this down). If you are not sure, treat it as law.
6. **Run it**: `python -m lawreplay run <code>`. Read every line that starts with `!`, and the one that says which numbers
   are missing: an article that was repealed, or a heading that the table did not see.
7. **Look at the result with your own eyes**: `python -m lawreplay show <code>/<act> <day> <provision>` for one short
   provision, one long one, one with a list, one that was repealed, one that was amended; compare each with the
   official page. The checker proves that nothing was lost. It cannot know that a note was kept as if it were law, or
   that text with an end date is still shown.
8. **Compare the whole act with another official copy**, if there is one (the web page, the PDF as text):
   `python -m lawreplay compare <code>/<act> <day> <file>`. It says what the copy lacks and what it has in excess. Look
   at every difference in words, even of a few letters: one of them was a wrong date in a state's own data.

## Rules

- Never leave out a text to make the checker pass. A wrong `out` is worse than a red.
- `from` is the day of effect. If the publisher gives only the day of publication or of the act, say so in `dates`.
- If the publisher's own text is not the one in force today, say why in `outdated`: an old text with no warning is worse
  than none.
- An error in the publisher's data is not corrected: it goes in `known_errors`, with the proof.
- `by` only when the publisher names the act.
- A text that is printed but not in force on that day (repealed, or not in force yet) is `gone` or `out`, with `why`.
- If a number is used twice in one document, the rule that names provisions must tell them apart (`nest`, a condition).
- When the first document already has provisions with their own older dates, they keep them; the rest starts that day.
- Write `index` if the publisher has any list of the act's provisions apart from the document itself. If there is none,
  give the act a `has`: a phrase of its last article.
- Requests: one at a time, through `fetch`, which keeps the pace and the cache.
- The engine is the same for every country. If a document cannot be said with the rules of SPEC.md, section 6, open an
  issue with a piece of it: do not work around it in `source.py`.

## Done when

`python -m lawreplay run <code>` says PASS for both acts, `python -m lawreplay check <code>` says the same, and you have
done steps 7 and 8.
