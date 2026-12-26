"""Canonical text and fingerprints (SPEC.md, sections 3 and 4). Every rule here is normative."""
import functools
import hashlib
import re
import unicodedata

# SPEC 3.1: characters that carry no text, and the white space that folds to one space.
_INVISIBLE = {0x00AD: None, 0x200B: None, 0x2060: None, 0xFEFF: None}
_SPACE = re.compile("[\t-\r \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+")
# SPEC 3.2: the accents dropped by words(). Marks of other scripts (Japanese, Arabic, Indic) are kept.
_ACCENT = re.compile("[\u0300-\u036f]")


def line(s):
    """One line of canonical text."""
    s = unicodedata.normalize("NFC", s.translate(_INVISIBLE))
    return _SPACE.sub(" ", s).strip(" ")


def lines(blocks):
    """Canonical text of a list of blocks: one line each, empty ones dropped."""
    return "\n".join(b for b in map(line, blocks) if b)


@functools.lru_cache(maxsize=1 << 16)               # a law repeats itself from one version to the next
def words(s):
    """The letters and digits only: what is left when layout, punctuation, case and accents are ignored."""
    s = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", s).lower())
    s = _ACCENT.sub("", s).replace("\u03c2", "\u03c3")
    return "".join(c for c in s if unicodedata.category(c)[0] in "LNM")


def sha(s):
    return hashlib.sha256(s if isinstance(s, bytes) else s.encode("utf-8")).hexdigest()


def printed(p):
    """A provision as printed: its number, its heading, its text."""
    return "\n".join(p[k] for k in ("num", "heading", "text") if p.get(k))


def act_prints(state):
    """The two fingerprints of an act on one day. `state` is the ordered list of its provisions."""
    exact = sha("".join(f"{p['at']}\t{sha(printed(p))}\n" for p in state))
    return sha("".join(words(printed(p)) for p in state)), exact
