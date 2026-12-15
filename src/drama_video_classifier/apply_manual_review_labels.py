"""Add human-reviewed labels for newly ingested HARs."""
import csv
import json
from .project_paths import CATALOG_JSONL as CATALOG, LABELS_CSV as LABELS
REVIEWED = {
    "foti_1982.har": (1, "manual_caption_thumbnail_review:foti_1982"),
    "Macfearless_.har": (0, "manual_caption_thumbnail_review:Macfearless"),
    "HamadaA46538980.har": (1, "manual_caption_thumbnail_review:HamadaA46538980"),
}

def main():
    rows = {}
    with CATALOG.open(encoding="utf-8") as f:
        for line in f:
            row = json.loads(line)
            rows[row["media_id"]] = row
    with LABELS.open(encoding="utf-8-sig", newline="") as f:
        old = list(csv.DictReader(f))
    labels = {r["media_id"]: r for r in old}
    added = {name: {"drama": 0, "non_drama": 0, "already_labeled": 0} for name in REVIEWED}
    conflicts = []
    for row in rows.values():
        for source in REVIEWED:
            if source not in row.get("source_hars", []):
                continue
            label, reason = REVIEWED[source]
            existing = labels.get(row["media_id"])
            if existing:
                if int(existing["label"]) != label:
                    conflicts.append((row["media_id"], source, existing["label"], label))
                else:
                    added[source]["already_labeled"] += 1
                continue
            labels[row["media_id"]] = {"media_id": row["media_id"], "label": str(label), "source": reason}
            added[source]["drama" if label else "non_drama"] += 1
    if conflicts:
        raise SystemExit(f"Conflicting existing labels; no file written: {conflicts[:10]}")
    with LABELS.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["media_id", "label", "source"])
        w.writeheader()
        w.writerows(labels.values())
    print(json.dumps({"added_by_source": added, "total_labels": len(labels),
                      "drama": sum(int(r["label"]) == 1 for r in labels.values()),
                      "non_drama": sum(int(r["label"]) == 0 for r in labels.values())}, ensure_ascii=False))

if __name__ == "__main__":
    main()
