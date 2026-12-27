"""A state whose acts are in the corpus here: the same repository of law, made from their logs (SPEC.md, section 9)."""
import json
import pathlib

from . import log as L
from .nation import Act, Version

ROOT = pathlib.Path(__file__).resolve().parent.parent
SAY = {"label": str, "call": lambda at: at.replace("__", " ").replace("_", " "),
       "words_for": ("as first published by the source", "repealed", "act not named by the source", "text corrected by the source")}


def acts(cc, only=None):
    """[(Act, versions, problems)] of a state, or of the one act in the folder `only`."""
    out = []
    for where in sorted((ROOT / "corpus" / cc).iterdir()):
        if only and where.name != only or not (where / "act.json").exists():
            continue
        act = json.loads((where / "act.json").read_text("utf-8"))
        log = [json.loads(x) for x in (where / "log.jsonl").read_text("utf-8").splitlines()]
        link = act["id"] if act["id"].startswith("http") else act["site"]
        versions = []
        for day in L.days(log):
            said = [s for s in log if L.when(s) == day]
            by = list(dict.fromkeys(b for s in said for b in s.get("by") or ()))
            versions.append(Version(day, L.replay(log, day), by, said[-1].get("src", "")))
        out.append((Act(f"{where.name}.md", act["id"], " ".join(act["title"].split()), "", link), versions, []))
    return out


def about(cc):
    """The page and the workflow of the repository, from what the record says of itself."""
    table = json.loads((ROOT / "countries" / cc / "table.json").read_text("utf-8"))
    rows = []
    for act, versions, _ in acts(cc):
        meta = json.loads((ROOT / "corpus" / cc / act.path[:-3] / "act.json").read_text("utf-8"))
        rows.append(f"| [{act.name}]({act.path}) | {len(versions)}, from {versions[0].day} | [history](../../commits/main/{act.path}) |"
                    + (f"\n| | *the official copy is itself old: {meta['outdated']}* | |" if meta.get("outdated") else ""))
    page = (ROOT / "lawreplay" / "nation.md").read_text("utf-8")
    for k, v in {"name": table["name"], "slug": slug(cc), "acts": "\n".join(rows), "publisher": table["publisher"], "site": table["site"], "licence": table.get("licence", "see the source"),
                 "official": table.get("official", "Only the official gazette is authentic."), "first": rows and acts(cc)[0][0].path}.items():
        page = page.replace("{{" + k + "}}", str(v))
    flow = (ROOT / "lawreplay" / "nation.yml").read_text("utf-8").replace("{{cc}}", cc)
    return {"README.md": page.encode(), ".github/workflows/law.yml": flow.encode()}


def slug(cc):
    """brazil-law, united-kingdom-law."""
    import re
    import unicodedata
    name = json.loads((ROOT / "countries" / cc / "table.json").read_text("utf-8"))["name"].split("(")[0]
    plain = "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower()
    return re.sub(r"[^a-z]+", "-", plain).strip("-") + "-law"
