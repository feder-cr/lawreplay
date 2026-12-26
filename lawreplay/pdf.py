"""A PDF as pages and printed lines. It holds no paragraphs, only letters put on paper: the steps of `arrange` make
articles out of the lines (SPEC.md, section 6). Needs `pypdfium2`; its version is part of the method."""
import collections
import ctypes
import re
import threading

from .tree import Node

ONE = threading.Lock()                              # PDFium reads one document at a time
FONTS = []
CUT = "\x02"                                        # PDFium's sign for a hyphen at the end of a line


def _own_fonts():
    """A PDF that does not hold the shapes of its letters gets those of the machine, and its lines stand a point higher or
    lower on another one. With no font of the machine, PDFium takes its own, which are the same everywhere."""
    import pypdfium2.raw as c
    if not FONTS:
        FONTS.append(c.FPDF_SYSFONTINFO(version=1))
        c.FPDF_SetSystemFontInfo(FONTS[0])


def _space(line, apart, word_gap):
    """The next letter comes `apart` from the last one: did the PDF forget a space, or write one that takes no room? Some
    programs do so after letters joined in one sign: "défi nit"."""
    if line[-1][0] != " " and apart > word_gap:
        line[-1] = (line[-1][0] + " ", *line[-1][1:])
    elif line[-1][0] == " " and -.1 < apart < .05 and re.search("f[fil]$", "".join(ch for ch, *_ in line[-4:-1])):
        line.pop()


def _pages(data, word_gap=None, letters=None):
    """For each page its height and its lines, (letters, x, y, bold), each letter with its size and the height it stands at,
    as the program that made the PDF wrote them. `word_gap`: two letters further apart than this share of their size are two
    words, even if the PDF forgets the space.
    `letters`: what a wrong code stands for, when a font of the PDF gives one."""
    known = {0: "", 0xAD: "", 2: CUT, 0xFFFE: CUT, **{ord(k): v for k, v in (letters or {}).items()}}        # 0xAD: a soft hyphen
    import pypdfium2.raw as c
    from pypdfium2 import PdfDocument
    _own_fonts()
    pdf, name, m = PdfDocument(data), ctypes.create_string_buffer(256), c.FS_MATRIX()
    left, right, low, high = (ctypes.c_double() for _ in range(4))
    box = c.FS_RECTF()
    for page in pdf:
        tp, height, now, rows = page.get_textpage(), page.get_height(), [], []

        def close():
            first = next((i for i, (ch, _, _) in enumerate(now) if not ch.isspace()), None)
            if first is not None:
                at = start + first
                c.FPDFText_GetCharBox(tp, at, left, right, low, high)
                c.FPDFText_GetFontInfo(tp, at, name, 256, None)
                rows.append((list(now), round(left.value), round(height - high.value),
                             c.FPDFText_GetFontWeight(tp, at) >= 600 or b"bold" in name.value.lower()))
            now.clear()
        start, end, cut = 0, None, None
        for i in range(c.FPDFText_CountChars(tp)):
            u = c.FPDFText_GetUnicode(tp, i)
            if cut and u not in (10, 13, 32):       # what follows a hyphen at the end of a line, if a blank line is between
                c.FPDFText_GetMatrix(tp, i, m)      # them, is not the rest of a word: "namely- / a. life"
                if now and cut[0] - m.f > 1.7 * cut[1]:
                    now[-1] = ("-", *now[-1][1:])
                    close()
                    start = i
                cut = None
            if u in (10, 13):
                close()
                start, end = i + 1, None
                continue
            c.FPDFText_GetMatrix(tp, i, m)
            size = round(c.FPDFText_GetFontSize(tp, i) * (m.b ** 2 + m.d ** 2) ** .5 * 2) / 2
            if word_gap:
                c.FPDFText_GetLooseCharBox(tp, i, box)
                if end is not None and size and u != 32:
                    _space(now, (box.left - end) / size, word_gap)
                end = None if u in (2, 0xFFFE) else end if u == 32 else box.right
            now.append((known.get(u, chr(u)), size, m.f))
            if u in (2, 0xFFFE):
                cut = (m.f, size)
        close()
        yield round(height), rows
    pdf.close()


def _whole(pages):
    """A word cut at the end of a line is made whole. Does its hyphen stay? As the document writes that word elsewhere:
    "vice-/président", but "consti-/tution". If it does not write it elsewhere, as most of the others went: a document that
    cuts its words cuts many of them, one that does not has a hyphen there because the word has one."""
    text = "\n".join("".join(ch for ch, _, _ in row[0]) for _, rows in pages for row in rows).lower()
    said, joined, cuts = set(re.findall(r"[^\W\d_]+", text)), set(re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)+", text)), []
    for _, rows in pages:
        for letters, *_ in rows:
            for i in [i for i, (ch, _, _) in enumerate(letters) if ch == CUT]:
                before = re.search(r"[^\W\d_]*$", "".join(ch for ch, _, _ in letters[:i]).lower())[0]
                after = re.match(r"\s*([^\W\d_]*)", "".join(ch for ch, _, _ in letters[i + 1:]).lower())[1]
                word = f"{before}-{after}"
                stays = True if any(w == word or w.startswith(word + "-") or w.endswith("-" + word) for w in joined) else \
                    False if before + after in said else None
                cuts.append((letters, i, stays))
    rest = sum(stays is True for *_, stays in cuts) >= sum(stays is False for *_, stays in cuts)
    for letters, i, stays in cuts:
        letters[i] = ("-" if (rest if stays is None else stays) else "", *letters[i][1:])
    return said, joined


def _across(rows, said, joined):
    """A word or a number cut where PDFium does not see it, above all at the end of a page: "administrativ- / teritoriale",
    "51- / 1". The end of it goes back to its line, only if the document writes that word elsewhere, or if both are numbers."""
    for (above, *_), (below, *_) in zip(rows, rows[1:]):
        a, b = ("".join(ch for ch, _, _ in letters) for letters in (above, below))
        head, tail = re.search(r"([^\W\d_]+|\d+)( ?)-\s*$", a), re.match(r"\s*(([^\W\d_]+|\d+)\S*)\s*", b)
        if not head or not tail:
            continue
        one, two = head[1].lower(), tail[2].lower()
        whole = one + two in said and not one.isdigit()
        hyphen = not head[2] and (f"{one}-{two}" in joined or one.isdigit() and two.isdigit())
        if not (whole or hyphen) or not (two.isdigit() or tail[2][0].islower()):
            continue
        while above and not above[-1][0].strip():
            above.pop()
        while whole and (above[-1][0] == "-" or not above[-1][0].strip()):       # "verifi -": some fonts leave a space there
            above.pop()
        n = 0
        while n < tail.end():                       # a letter can hold nothing, or a space of its own
            letter = below.pop(0)
            n += len(letter[0])
            if letter[0].strip():
                above.append(letter)


def _from_the_top(rows, columns):
    """The lines of a page from the top down, one column after the other; those at the same height, give or take two points,
    from the left. A title in the margin, in smaller letters at the height of a line, comes after that line: it belongs to
    what begins there."""
    column = {id(r): sum(r[1] >= x for x in columns) for r in rows}
    level = []
    for r in sorted(rows, key=lambda r: (column[id(r)], r[2])):
        same = level and column[id(r)] == column[id(level[-1][0])] and r[2] - level[-1][0][2] <= 2
        level[-1].append(r) if same else level.append([r])
    rows = [r for group in level for r in sorted(group, key=lambda r: r[1])]
    big = [max(size for _, size, _ in r[0]) for r in rows]
    for i in range(len(rows) - 1):
        if abs(rows[i + 1][2] - rows[i][2]) <= 3 and rows[i + 1][1] - rows[i][1] > 40 and big[i] < big[i + 1]:
            rows[i], rows[i + 1], big[i], big[i + 1] = rows[i + 1], rows[i], big[i + 1], big[i]
    return rows


def _signs(text, y, page, height):
    """What makes a line of the edge of a page the same as one on another page: its words, or a number that counts pages."""
    if height * .14 < y < height * .84:
        return
    yield text, None
    bare = re.sub(r"\d+", "#", text)
    for i, number in enumerate(re.findall(r"\d+", text)):
        yield bare, (i, int(number) - page)


def parse(data, word_gap=None, columns=None, letters=None):
    """document/page/line. A line knows where it stands (`x`, `y`, from the top left), how far it is from the one above
    (`gap`), its `size`, whether it is `bold`, and whether it is `running`: a header, a footer or a page number, found at the
    same height of at least three pages. Small raised letters are an element of their own inside it, `sup`.

    The lines come in the order in which the PDF gives them. With `columns`, the list of the `x` where each new column
    begins (none, for a page of one column), they come from the top down, one column after the other: some programs write
    the titles in the margin after all the rest."""
    with ONE:
        pages = list(_pages(data, word_gap, letters))
    if columns is not None:
        pages = [(height, _from_the_top(rows, columns)) for height, rows in pages]
    words = _whole(pages)
    root, seen = Node("document"), collections.Counter()
    text = {id(row): " ".join("".join(ch for ch, _, _ in row[0]).split()) for _, rows in pages for row in rows}
    for n, (height, rows) in enumerate(pages, 1):
        seen.update({(s, row[2] // 6) for row in rows for s in _signs(text[id(row)], row[2], n, height)})
    running = set()
    for n, (height, rows) in enumerate(pages, 1):
        for row in rows:
            often = max((sum(seen[s, row[2] // 6 + d] for d in (-1, 0, 1)) for s in _signs(text[id(row)], row[2], n, height)), default=0)
            if often >= max(3, len(pages) / 6):
                running.add(id(row))
    _across([row for _, rows in pages for row in rows if id(row) not in running], *words)
    for n, (height, rows) in enumerate(pages, 1):
        page, above = Node("page", {"n": str(n)}), None
        for row in rows:
            letters, x, y, bold = row
            if not any(ch.strip() for ch, _, _ in letters):
                continue
            sizes = collections.Counter(s for ch, s, _ in letters if ch.strip())
            size = max(sizes, key=lambda s: (sizes[s], s))
            base = collections.Counter(round(f, 1) for ch, s, f in letters if ch.strip() and s == size).most_common(1)[0][0]
            line = Node("line", {"x": str(x), "y": str(y), **({"gap": str(y - above)} if above is not None else {}), "size": f"{size:g}"})
            line.attrs.update({k: "yes" for k, yes in (("bold", bold), ("running", id(row) in running)) if yes})
            stand = [f for ch, s, f in letters if ch.strip() and s == size]
            above, raised = y + max(0, round(stand[0] - stand[-1])), None      # a line that took the rest of a word is two lines high
            up = [s <= size * .8 and f > base + size * .12 for _, s, f in letters]
            for i, (ch, _, _) in enumerate(letters):
                now = up[i]
                if ch.isspace():                    # a space goes with the letters before it, but a word after a mark needs it
                    to = next((j for j in range(i + 1, len(letters)) if not letters[j][0].isspace()), i)
                    now = raised and (up[to] or not letters[to][0].isalnum())
                if now != raised:
                    raised = now
                    line.kids.append(Node("sup") if now else "")
                if not line.kids:
                    line.kids.append("")
                if isinstance(line.kids[-1], Node):
                    line.kids[-1].kids = ["".join(line.kids[-1].kids) + ch]
                else:
                    line.kids[-1] += ch
            line.kids = [k for k in line.kids if k != ""] + ["\n"]
            page.kids.append(line)
        root.kids.append(page)
    return root
