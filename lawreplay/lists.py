"""The lists people read, written from the files themselves: STATES.md, corpus/README.md and one sentence of README.md."""
import json
import re
import time

from .scout import SAYS, seen as scouted


def _acts(root):
    for f in sorted((root / "corpus").glob("*/*/act.json")):
        yield f.parent, json.loads(f.read_text("utf-8"))


def _states(root):
    for f in sorted((root / "states").glob("*.json"), key=lambda f: json.loads(f.read_text("utf-8"))["state"]):
        yield f.stem, json.loads(f.read_text("utf-8"))


def _cell(s):
    return " ".join(str(s).split()).replace("|", "\\|")


def _link(name, address):
    name = _cell(name or "–")
    return f"[{name}]({address.replace(' ', '%20').replace('(', '%28').replace(')', '%29')})" if address else name


def corpus(root):
    names = {cc: s["state"] for cc, s in _states(root)}
    out = ["# The acts", "", "Written by `python -m lawreplay lists`. \"Name their act\" counts the changes of words for which the publisher says",
           "which act made them; the rest is not guessed. \"Index\" is the publisher's own list of the act's provisions, taken from",
           "another document and compared. Each `act.json` says what its record does not hold.", "",
           "| State | Act | Days with a change | Name their act | Index | Fingerprint today (`words`) |", "|---|---|---|---|---|---|"]
    for where, m in _acts(root):
        h, c, x, cc = m["history"], m["causes"], m["index"], where.parent.name
        today = [r.split("\t") for r in (where / "prints.tsv").read_text("utf-8").splitlines()[1:] if r[:10] <= time.strftime("%Y-%m-%d")][-1]
        days = f"seen since {h['from']}" if h["kind"] == "today only" else f"{h['days']}, {h['from'][:4]}–{h['to'][:4]}"
        days += ", **the source's text is old**" if m.get("outdated") else ""
        out.append(f"| {names.get(cc, cc)} | [{_cell(m['title'])[:90]}]({cc}/{where.name}) | {days} | "
                   f"{str(c['named']) + ' of ' + str(c['words']) if c['words'] else '–'} | {str(x['listed']) + ' of ' + str(x['listed']) if x else 'none'} | `{today[2][:12]}` |")
    return "\n".join(out) + "\n"


def states(root):
    """Where the law of each state is, what a program finds there, what this repository does with it."""
    seen, rows, count = scouted(root), [], {}
    old = {where.parent.name for where, m in _acts(root) if m.get("outdated")}
    for cc, s in _states(root):
        table = root / "countries" / cc / "table.json"
        if table.exists():                          # the source that is read, by the name it has there
            s = {**s, **{k: v for k, v in json.loads(table.read_text("utf-8")).items() if k in ("publisher", "site")}}
        got = seen.get(cc, {})
        verdict = got.get("verdict", "new")
        count[verdict] = count.get(verdict, 0) + 1
        why = f" ({got['why']})" if got.get("why") else ""
        rows.append(" | ".join([
            f"| {s['state']}",
            _link(s.get("gazette", {}).get("name"), s.get("gazette", {}).get("site")),
            _link(s.get("publisher"), s.get("site")),
            _link(s.get("act", "")[:80], s.get("sample")) if s.get("sample") else _cell(s.get("none", "–")),
            _cell(s.get("past", "–")),
            (f"**[in `corpus/{cc}`](corpus/{cc})**, " if verdict in ("built", "silent", "by hand") else "") + SAYS.get(verdict, "not asked yet") + why + (", but the source's own text is old" if cc in old else "")]) + " |")
    told = "\n".join(f"| {n} | {SAYS.get(k, 'not asked yet')} |" for k, n in sorted(count.items(), key=lambda x: [*SAYS, "new"].index(x[0])))
    head = (root / "STATES.md").read_text("utf-8").split("<!-- lists -->")[0]
    return count, f"{head}<!-- lists -->\n\n| States | What a program finds |\n|---:|---|\n{told}\n\n" \
                  f"| State | Where a law is first published | Where the law is kept | One act there | Past versions | What a program finds |\n" \
                  f"|---|---|---|---|---|---|\n" + "\n".join(rows) + "\n"


def write(root):
    (root / "corpus" / "README.md").write_text(corpus(root), "utf-8", newline="\n")
    count, text = states(root)
    (root / "STATES.md").write_text(text, "utf-8", newline="\n")
    acts = list(_acts(root))
    kept, old, past = ({w.parent.name for w, m in acts if fits(m)} for fits in (lambda m: True, lambda m: m.get("outdated"), lambda m: m["history"]["kind"] != "today only"))
    said = (f"<!-- lists -->**{len(acts)} acts of {len(kept)} states and territories are built and checked here: {len(past)} with their past versions, "
            f"{len(old)} from an official copy that is itself out of date. For {sum(count.values())} the list says where their law is.**<!-- /lists -->")
    f = root / "README.md"
    f.write_text(re.sub(r"<!-- lists -->.*?<!-- /lists -->", lambda _: said, f.read_text("utf-8"), flags=re.S), "utf-8", newline="\n")
    return said[14:-15]
