"""Export a spreadsheet-friendly copy of the local video catalog."""
import csv
import json
from .project_paths import CATALOG_CSV, CATALOG_JSONL
FIELDS = ["media_id", "tweet_id", "author", "caption", "created_at", "thumbnail_path",
          "thumbnail_url", "duration_ms", "type", "source_hars"]

def main():
    count = 0
    with CATALOG_JSONL.open(encoding="utf-8") as source, CATALOG_CSV.open("w", encoding="utf-8-sig", newline="") as output:
        writer = csv.DictWriter(output, fieldnames=FIELDS)
        writer.writeheader()
        for line in source:
            row = json.loads(line)
            row["source_hars"] = ";".join(row.get("source_hars", []))
            writer.writerow({key: row.get(key, "") for key in FIELDS})
            count += 1
    print(f"exported={count} path={CATALOG_CSV}")

if __name__ == "__main__":
    main()
