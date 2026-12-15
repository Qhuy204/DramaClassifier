"""Delete only local files whose matching Drive upload result is verified."""
import argparse
import hashlib
import json
from pathlib import Path


def md5(path):
    h = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest", type=Path)
    ap.add_argument("results", type=Path, nargs="+")
    args = ap.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    files = {str(x["media_id"]): x for x in manifest.get("files", [])}
    verified = {}
    for path in args.results:
        data = json.loads(path.read_text(encoding="utf-8"))
        for media_id, result in data.items():
            if result.get("ok"):
                verified[str(media_id)] = result
    removed = kept = failed = 0
    for media_id, result in verified.items():
        item = files.get(media_id)
        if not item:
            continue
        path = Path(item["path"])
        if not path.exists():
            continue
        if (path.stat().st_size != int(item["size_bytes"])
                or result.get("md5") != item["md5"]
                or md5(path) != item["md5"]
                or int(result.get("bytes", -1)) != path.stat().st_size):
            print(f"KEEP_MISMATCH {media_id} {path}")
            failed += 1
            continue
        path.unlink()
        print(f"DELETED_VERIFIED_LOCAL {media_id}")
        removed += 1
    print(f"DONE deleted={removed} mismatched_kept={failed} verified_drive_rows={len(verified)}")


if __name__ == "__main__":
    main()
