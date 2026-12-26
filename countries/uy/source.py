"""Uruguay: IMPO prints each article as preformatted text, where a paragraph, a numeral and a literal are only an
indentation. `_shape` puts a <p> around each of them and drops nothing."""
import re

_PRE = re.compile(rb'(?<!class="resultado">)(<pre>)(.*?)(</pre>)', re.S)
_MARKER = re.compile(rb"\s*(\d{1,2}[\xb0\xba]?\)|[A-Za-z]['\xb4\"]?\))\s*")


def _paragraphs(text):
    """A new paragraph starts after the end of a sentence, at a numeral or literal, or at another indentation than the one
    in which the lines of the paragraph before it go on."""
    out, hang, column, before, blank = [], None, None, b"", False
    for piece in text.splitlines(keepends=True):
        bare = piece.strip()
        if not bare:
            out.append(piece)
            blank = True
            continue
        indent = len(piece) - len(piece.lstrip(b" "))
        marker = _MARKER.match(piece)
        said = before.replace(b"(*)", b"").rstrip()
        ended = said.endswith((b".", b":", b";"))
        if not before:
            new = True
        elif marker:
            new = ended or blank or said.endswith((b" y", b" o"))
        elif hang is None:
            new = ended and (blank or (indent > 0 and indent != column))
        else:
            new = ended and (blank or indent != hang)
        if new:
            out.append(b"</p><p>" if before else b"<p>")
            hang, column = None, len(marker.group(0)) if marker else None
        elif hang is None:
            hang = indent
        out.append(piece)
        before, blank = bare, False
    return b"".join(out) + (b"</p>" if before else b"")


def _shape(data):
    return _PRE.sub(lambda m: m[1] + _paragraphs(m[2]) + m[3], data)


def documents(act, fetch):
    yield {"doc": fetch(act["url"], fresh=True, shape=_shape), "holds": "today"}
