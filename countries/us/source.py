"""United States: the United States Code in its yearly editions, from govinfo (Government Publishing Office).

govinfo gives each chapter or subchapter of the Code as one page for each edition. The page marks the parts of each
section with comments ("field-start:statute"): `_shape` makes elements of them, so that the table can name them.
The list of editions is the site map of the collection.
"""
import re

SITE = "https://www.govinfo.gov"


def _editions(act, fetch):
    """The years whose site map lists the title of the act, oldest first. One year has no edition of some titles."""
    listed = fetch(f"{SITE}/sitemap/USCODE_sitemap_index.xml", fresh=True).data.decode("utf-8")
    years = sorted(re.findall(r"USCODE_(\d{4})_sitemap\.xml", listed))
    for year in years:
        titles = fetch(f"{SITE}/sitemap/USCODE_{year}_sitemap.xml", fresh=year in years[-2:]).data.decode("utf-8")
        if f"/app/details/USCODE-{year}-title{act['usc'][0]}<" in titles:
            yield year


def _shape(data):
    """An element `usc-field` for each marked part, and an element `usc-doc` around each section of the page."""
    page = data.decode("utf-8")
    page = re.sub(r"<!-- field-start:([\w-]+) -->", r'<usc-field name="\1">', page)
    page = re.sub(r"<!-- field-end:[\w-]+ -->", "</usc-field>", page)
    body, end, tail = page.rpartition("</body>")
    head, *docs = re.split(r"(?=<!-- documentid:)", body)
    docs = "".join(f'<usc-doc docid="{re.match(r"<!-- documentid:([^ ]+)", d)[1]}">{d}</usc-doc>' for d in docs)
    return (head + docs + end + tail).encode("utf-8")


def documents(act, fetch):
    title, granule = act["usc"]
    for year in _editions(act, fetch):
        name = f"USCODE-{year}-title{title}"
        doc = fetch(f"{SITE}/content/pkg/{name}/html/{name}-{granule}.htm", shape=_shape)
        days = set(re.findall(rb"currentthrough:(\d{4})(\d\d)(\d\d)", doc.data))
        if len(days) != 1:
            raise ValueError(f"{doc.url}: {len(days)} days in one page, one was expected")
        yield {"doc": doc, "day": b"-".join(days.pop()).decode()}


def causes(reading):
    """The public laws in the source credit of each section; for the chapter itself, in the history of its table."""
    out = {}
    for at, node in reading.nodes.items():
        wanted = "sourcecredit" if at.startswith("sec_") else "amendment-note"
        said = " ".join(n.text() for n in node.every() if n.tag == "usc-field" and n.attrs["name"] == wanted)
        out[at] = {f"Pub. L. {c}-{n}" for c, n in re.findall(r"Pub\.\s*L\.\s*(\d+)\s*[–-]\s*(\d+)", said)}
    return out


def index(act, fetch):
    """The parts that the description of the newest edition (MODS, another file) lists under this chapter."""
    title, granule = act["usc"]
    year = list(_editions(act, fetch))[-1]
    mods = fetch(f"{SITE}/metadata/pkg/USCODE-{year}-title{title}/mods.xml").data.decode("utf-8")
    found = re.findall(rf'ID="id-USCODE-{year}-title{title}-{granule}(?:-sec(\w+))?"', mods)
    return [f"sec_{n}" if n else act["own"] for n in found]
