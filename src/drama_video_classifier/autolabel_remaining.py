"""Fill missing labels, recording caption rules vs unreviewed model pseudo-labels."""
import csv
import json
import re
from .project_paths import AUTOLABEL_AUDIT_CSV, CATALOG_JSONL, LABELS_CSV, PREDICTIONS_JSONL
DRAMA = re.compile(
    r"#(?:shortdrama|tvdrama|dramawave|aidrama)\b|drama\s+name\s*[:：]|"
    r"(?:full\s+story|full\s+version|watch\s+(?:full|here)|continue\s+here|"
    r"title\s*:)\b|#(?:romance|werewolf|fantasyromance|shifterromance)\b",
    re.I,
)
NON_DRAMA = re.compile(
    r"\b(?:good\s+(?:morning|evening)|how\s+was\s+your\s+day|soccer|football|"
    r"match\s+highlights|premier\s+league|goal\s+(?:by|that)|mountain\s+lions?|"
    r"wildlife|kitten|my\s+cat|dog\s+frog|concert|upcoming\s+.*concert|"
    r"desktop\s+(?:pet|companion)|shimeji|tutorial|download\s+link|"
    r"apology\s+.*(?:nurse|doctor)|breaking\s+news|news\s+update|election|"
    r"politics|recipe|song\s+cover|dance\s+challenge|prayer|what\s+a\s+goal)\b",
    re.I,
)


def read_jsonl(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def main():
    catalog = read_jsonl(CATALOG_JSONL)
    predictions = {r["media_id"]: r for r in read_jsonl(PREDICTIONS_JSONL)}
    labels_path = LABELS_CSV
    with labels_path.open(encoding="utf-8-sig", newline="") as f:
        labels = list(csv.DictReader(f))
    known = {r["media_id"] for r in labels}
    added, audit = [], []
    for row in catalog:
        mid = row["media_id"]
        if mid in known:
            continue
        caption = row.get("caption") or ""
        pred = predictions.get(mid)
        if DRAMA.search(caption):
            label, source, confidence = "1", "auto_caption_rule_drama", "high"
            reason = "Caption contains short-drama promotional marker/title format."
        elif NON_DRAMA.search(caption):
            label, source, confidence = "0", "auto_caption_rule_non_drama", "high"
            reason = "Caption explicitly describes unrelated social, sports, pet, music, or desktop-pet content."
        elif pred:
            label = "1" if pred["prediction"] == "drama" else "0"
            source, confidence = "auto_model_v1_pseudo", "low"
            reason = f"No decisive caption marker; copied classifier estimate score={pred['score_drama']}."
        else:
            # This should be rare; do not silently leave a catalog row unlabeled.
            label, source, confidence = "0", "auto_model_v1_pseudo", "low"
            reason = "No classifier row; defaulted to non-drama pending review."
        new = {"media_id": mid, "label": label, "source": source}
        added.append(new)
        audit.append({
            "media_id": mid, "label": int(label), "source": source,
            "confidence": confidence, "author": row.get("author", ""),
            "caption": caption, "reason": reason,
        })

    if added:
        with labels_path.open("a", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=["media_id", "label", "source"])
            writer.writerows(added)
    with AUTOLABEL_AUDIT_CSV.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=["media_id", "label", "source", "confidence", "author", "caption", "reason"])
        writer.writeheader()
        writer.writerows(audit)
    print(f"added={len(added)} rule_drama={sum(r['source']=='auto_caption_rule_drama' for r in added)} "
          f"rule_non_drama={sum(r['source']=='auto_caption_rule_non_drama' for r in added)} "
          f"model_pseudo={sum(r['source']=='auto_model_v1_pseudo' for r in added)} "
          f"catalog={len(catalog)} labels_total={len(labels)+len(added)}")


if __name__ == "__main__":
    main()
