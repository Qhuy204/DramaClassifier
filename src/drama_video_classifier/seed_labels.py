"""Import existing reviewed classifications as starter labels."""
import csv
import json
from .project_paths import CATALOG_JSONL, HAR_ROOT as DATA_ROOT, LABELS_CSV as OUT, PROJECT_ROOT as ROOT

def main():
    catalog = {}
    with CATALOG_JSONL.open(encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            catalog[r["media_id"]] = r
    labels = {}
    # The manually reviewed SHAIMA set is the only complete positive/negative starter batch.
    drama_path = DATA_ROOT / "shaima406377964_drama_work" / "captured-videos-drama.json"
    if drama_path.exists():
        selected = {r["media_id"] for r in json.loads(drama_path.read_text(encoding="utf-8"))["rows"]}
        for r in catalog.values():
            if r.get("author", "").lower() == "shaima406377964":
                labels[r["media_id"]] = (1 if r["media_id"] in selected else 0, "shaima406377964_manual_review")

    # Older task classifications were curated by account and are drama-only lists except explicit excludes.
    for p in DATA_ROOT.rglob("classification.json"):
        if ROOT in p.parents:
            continue
        try:
            items = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        for item in items if isinstance(items, list) else []:
            if not isinstance(item, dict) or not item.get("media_id"):
                continue
            label = item.get("classification", "").lower()
            if label not in ("drama", "exclude", "non_drama", "non-drama"):
                continue
            mid = str(item["media_id"])
            if mid not in labels:
                labels[mid] = (1 if label == "drama" else 0, f"legacy:{p.parent.name}")
    matched = [(mid, label, source) for mid, (label, source) in labels.items() if mid in catalog]
    with OUT.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["media_id", "label", "source"])
        writer.writerows(matched)
    pos = sum(label == 1 for _, label, _ in matched)
    neg = sum(label == 0 for _, label, _ in matched)
    print(f"labels={len(matched)} drama={pos} non_drama={neg} unmatched={len(labels)-len(matched)} -> {OUT}")

if __name__ == "__main__":
    main()
