"""How much of the law is in somebody else's copy? Any format: only letters and digits are compared."""
import html
import re

from . import log as L
from .text import printed, words

RUN, RUN_CJK = 24, 8                                # the shortest run of equal letters that counts as the same text


def plain(s):
    """Text of a Markdown, HTML or plain file: without front matter, tags and link addresses."""
    s = re.sub(r"\A---\n.*?\n---\n", "", s.replace("\r\n", "\n"), flags=re.S)
    s = re.sub(r"\]\((?:[^()]|\([^()]*\))*\)", "]", s)
    return html.unescape(re.sub(r"<[^>]*>", " ", s))


def covered(mine, there, runs, k):
    """How many letters of `mine` lie in a run of at least k letters that the copy also has."""
    if len(mine) < k:
        return len(mine) if mine in there else 0
    n, end = 0, 0
    for i in range(len(mine) - k + 1):
        if mine[i:i + k] in runs:
            n += i + k - max(end, i)
            end = i + k
    return n


def copy(log, day, theirs, clean=()):
    """Look for the act, as it stood on that day, in a copy, and for the copy in the act: what is missing, and what is
    there that the act does not say."""
    for c in clean:
        theirs = re.sub(c["re"], " ", theirs)
    there = words(theirs)
    state = [(p["at"], words(printed(p))) for p in L.replay(log, day)]
    whole = "".join(w for _, w in state)
    k = RUN_CJK if len(re.findall("[\u3040-\u30ff\u4e00-\u9fff]", whole)) > len(whole) / 3 else RUN
    runs = {there[i:i + k] for i in range(len(there) - k + 1)}
    found = {at: covered(w, there, runs, k) for at, w in state}
    total, mine, extra, start = len(whole), {whole[i:i + k] for i in range(len(whole) - k + 1)}, [], None
    for i in range(0, max(1, len(there) - k + 1)):              # stretches of the copy that no part of the act has
        if there[i:i + k] in mine:
            if start is not None and i - start > k:
                extra.append(there[start + k - 1:i])
            start = None
        elif start is None:
            start = i - k + 1 if i else -k + 1
    if start is not None and len(there) - start > k:
        extra.append(there[max(0, start + k - 1):])
    return {"letters": total, "found": sum(found.values()), "share": sum(found.values()) / total if total else 0,
            "extra": sorted(extra, key=len, reverse=True), "copy": len(there),
            "missing": [(at, len(w) - found[at], len(w)) for at, w in state if found[at] < len(w)]}
