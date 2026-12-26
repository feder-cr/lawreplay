"""Japan: a list of revisions, each with its day in force and the law that made it, and one document per revision."""
import json

API = "https://laws.e-gov.go.jp/api/2"


def documents(act, fetch):
    law = act["id"].rsplit("/", 1)[1]
    listed = json.loads(fetch(f"{API}/law_revisions/{law}", fresh=True).data)["revisions"]
    for r in sorted(listed, key=lambda r: (r["amendment_enforcement_date"] or act["enacted"], r["law_revision_id"])):
        by = r.get("amendment_law_id")
        yield {"doc": fetch(f"{API}/law_data/{r['law_revision_id']}"), "day": r["amendment_enforcement_date"] or act["enacted"],
               "published": r.get("amendment_promulgate_date"), "by": [f"https://laws.e-gov.go.jp/law/{by}"] if by else None}
