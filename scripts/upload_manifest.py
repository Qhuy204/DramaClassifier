"""Resumable, checksum-verified upload for a prepared local drama manifest."""
import argparse
import hashlib
import importlib.util
import json
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


def md5(path):
    h = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_drive(project):
    script = project / "process_upload.py"
    spec = importlib.util.spec_from_file_location("drama_drive_upload", script)
    if not spec or not spec.loader:
        raise RuntimeError(f"Cannot load upload helper: {script}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.Drive(), module.API


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest", type=Path)
    ap.add_argument("project", type=Path, help="Folder containing process_upload.py")
    ap.add_argument("--folder-id", required=True)
    ap.add_argument("--limit", type=int, default=0, help="Optional max files for a staged first batch")
    ap.add_argument("--start", type=int, default=0, help="Zero-based starting row for independent parallel batches")
    ap.add_argument("--workers", type=int, default=1, help="Concurrent resumable uploads; use separate row ranges per process")
    ap.add_argument("--delete-after-verified", action="store_true", help="Remove local MP4 only after Drive checksum, size, and parent are confirmed")
    args = ap.parse_args()
    manifest_path = args.manifest.resolve()
    project = args.project.resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    files = manifest.get("files", [])
    if not files:
        raise SystemExit("Manifest contains no files")
    files = files[args.start:]
    if args.limit:
        files = files[:args.limit]
    drive, api = load_drive(project)
    folder = drive.metadata(args.folder_id)
    if folder.get("mimeType") != "application/vnd.google-apps.folder" or not folder.get("capabilities", {}).get("canAddChildren"):
        raise SystemExit("Target is not a writable Drive folder")
    range_name = f"{args.start}-{args.start+len(files)}"
    result_file = manifest_path.with_name(manifest_path.stem + f"-upload-results-{range_name}.json")
    state_dir = project / "upload-state"
    state_dir.mkdir(parents=True, exist_ok=True)
    try:
        results = json.loads(result_file.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        results = {}
    lock = threading.Lock()
    def one(i, item):
        media_id = str(item["media_id"])
        path = Path(item["path"])
        if not path.is_file():
            result = {"ok": False, "error": "local file missing"}
            print(f"FAILED {args.start+i+1}/{args.start+len(files)} {media_id} local_file_missing", flush=True)
        else:
            try:
                actual_md5 = md5(path)
                file_size = path.stat().st_size
                if actual_md5 != item["md5"] or file_size != int(item["size_bytes"]):
                    raise RuntimeError("local checksum or size differs from manifest")
                worker_drive, _ = load_drive(project)
                remote = worker_drive.upload(path, args.folder_id, actual_md5, state_dir / f"{media_id}.json")
                if not remote.get("complete") or remote.get("md5") != actual_md5 or int(remote.get("bytes", -1)) != file_size:
                    raise RuntimeError("Drive upload verification did not match local file")
                metadata = worker_drive.metadata(remote["file_id"])
                if actual_md5 != metadata.get("md5Checksum") or str(file_size) != str(metadata.get("size")) or args.folder_id not in metadata.get("parents", []):
                    raise RuntimeError("Drive metadata verification failed")
                if args.delete_after_verified:
                    path.unlink()
                result = {"ok": True, "file_id": remote["file_id"], "url": metadata.get("webViewLink"),
                          "md5": actual_md5, "bytes": file_size, "name": path.name}
                print(f"UPLOADED_VERIFIED {args.start+i+1}/{args.start+len(files)} {media_id} bytes={file_size}", flush=True)
            except Exception as e:
                result = {"ok": False, "error": str(e)[:300]}
                print(f"FAILED {args.start+i+1}/{args.start+len(files)} {media_id} {str(e)[:160]}", flush=True)
        with lock:
            results[media_id] = result
            tmp = result_file.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(result_file)
        return result

    with ThreadPoolExecutor(max_workers=max(1, min(args.workers, 8))) as pool:
        futures = [pool.submit(one, i, item) for i, item in enumerate(files)]
        outcomes = [future.result() for future in as_completed(futures)]
    uploaded = sum(bool(r.get("ok")) for r in outcomes)
    failed = sum(not r.get("ok") for r in outcomes)
    print(f"BATCH_DONE selected={len(files)} newly_verified={uploaded} failed={failed} results={result_file}", flush=True)


if __name__ == "__main__":
    main()
