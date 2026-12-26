"""The same record as a git history: one file per provision, one commit per day and act that changed it."""
import datetime
import subprocess

from . import log as L
from .text import printed


def _stamp(day, n):
    """Git cannot hold a date before 1970: older days are kept in order there, the real day is in the trailer."""
    t = datetime.datetime.fromisoformat(day + "T12:00:00+00:00").timestamp()
    return f"{int(max(t, 43200)) + (n if t < 43200 else 0)} +0000"


def export(key, title, log, repo):
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    out, n, order = [], 0, [s["at"] for s in L.replay(log)]
    groups = {}
    for s in log:
        groups.setdefault((L.when(s), tuple(s.get("by") or ())), []).append(s)
    for (day, by), items in groups.items():
        n += 1
        who = by[0] if len(by) == 1 else "several acts" if by else "not stated by the source"
        text = f"{day} {title}: {', '.join(s['at'] for s in items[:6])}{'…' if len(items) > 6 else ''}\n\n" \
               f"In-force: {day}\n" + "".join(f"Amended-by: {b}\n" for b in by)
        head = f"commit refs/heads/main\nauthor {who} <law@lawreplay.invalid> {_stamp(day, n)}\n" \
               f"committer lawreplay <law@lawreplay.invalid> {_stamp(day, n)}\ndata {len(text.encode())}\n{text}"
        for s in items:
            path = f"{key}/{s['at']}.txt"
            if s.get("gone"):
                head += f"D {path}\n"
            else:
                body = printed(s) + "\n"
                head += f"M 100644 inline {path}\ndata {len(body.encode())}\n{body}"
        out.append(head + "\n")
    index = "".join(f"{at}\n" for at in order)
    out.append(f"commit refs/heads/main\ncommitter lawreplay <law@lawreplay.invalid> {_stamp(L.when(log[-1]), n)}\ndata 25\n"
               f"The order of provisions\n\n\nM 100644 inline {key}/ORDER\ndata {len(index.encode())}\n{index}\n")
    subprocess.run(["git", "-C", str(repo), "fast-import", "--quiet"], input="".join(out).encode(), check=True)
    subprocess.run(["git", "-C", str(repo), "reset", "-q", "--hard"], check=True)
