# {{slug}}

**Law of {{name}} as a Git repository: a file is a law, a commit is a change of it.**

| On GitHub | Here |
|---|---|
| a file | a law |
| a commit | a new version of it, with the day on which it takes effect |
| the diff | the words added and removed |
| the author | the act that made the change |

| Law | Versions | |
|---|---|---|
{{acts}}

```sh
git log --oneline -- {{first}}          # every time it changed
git log -p --word-diff -- {{first}}     # what changed, word by word
```

- **This is not the official text.** {{official}} Source: [{{publisher}}]({{site}}), {{licence}}.
- **It is a beginning**: these acts, not yet all the law of the country. For Italy it is all there: [leggi-italiane](https://github.com/leggi-italiane/atti-normativi-della-repubblica-italiana).
- **Dates.** Git holds no date before 1970: the real day opens the title of each commit.
- **A commit is made only when a word changes.** Notes of the publisher, punctuation and spaces do not count. If the source does not name
  the act that made a change, the commit says so.
- **Every night** the source is read again and what is new is added.

Each commit carries the fingerprint of the words of the law on that day (`Words`) and of the document it was read from (`Source`). The program and
the standard are in [LawReplay](https://github.com/feder-cr/lawreplay).
