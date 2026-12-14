"""Build offline drafts from an expanded challenge dataset."""
from pathlib import Path
import json
import sys
import os
if __name__ == "__main__":
    os.environ["VERA_OFFLINE"] = "1"
from bot import compose


def load(root):
    result = {}
    for folder, key in (("categories","slug"),("merchants","merchant_id"),
                        ("customers","customer_id"),("triggers","id")):
        items = [json.loads(f.read_text(encoding="utf8")) for f in sorted((root/folder).glob("*.json"))]
        result[folder] = {obj[key]: obj for obj in items}
    return result


def build(root):
    db = load(root)
    pairs = json.loads((root/"test_pairs.json").read_text(encoding="utf8"))["pairs"]
    if len(pairs) != 30 or len({p["test_id"] for p in pairs}) != 30:
        raise ValueError("Expected 30 distinct test IDs")
    for pair in pairs:
        m = db["merchants"][pair["merchant_id"]]
        t = db["triggers"][pair["trigger_id"]]
        c = db["customers"][pair["customer_id"]] if pair.get("customer_id") else None
        yield dict(test_id=pair["test_id"], **compose(db["categories"][m["category_slug"]], m, t, c))


if __name__ == "__main__":
    rows = list(build(Path(sys.argv[1])))
    Path("submission.jsonl").write_text("".join(json.dumps(row, ensure_ascii=False)+"\n" for row in rows), encoding="utf8")
