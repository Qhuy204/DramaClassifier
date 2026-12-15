"""Fast local text + thumbnail baseline classifier for the HAR catalog."""
import argparse
import csv
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .project_paths import CATALOG_JSONL, LABELS_CSV, MODEL_PATH, PROJECT_ROOT, PREDICTIONS_JSONL, REPORTS_DIR

ROOT = PROJECT_ROOT
MODEL = MODEL_PATH
TOKEN = re.compile(r"[\w']+", re.UNICODE)
TEXT_DIM = 2048


def tokens(text):
    words = [w.lower() for w in TOKEN.findall(text or "") if len(w) > 1]
    return words + [words[i] + "_" + words[i+1] for i in range(len(words)-1)]


def text_vector(text, idf):
    counts = {}
    for word in tokens(text):
        idx = int.from_bytes(hashlib.blake2b(word.encode("utf-8"), digest_size=4).digest(), "little") % TEXT_DIM
        counts[idx] = counts.get(idx, 0) + 1
    x = np.zeros(TEXT_DIM, dtype=np.float32)
    for idx, count in counts.items():
        x[idx] = (1.0 + math.log(count)) * idf[idx]
    norm = np.linalg.norm(x)
    if norm:
        x /= norm
    return x


def image_vector(path):
    if not path:
        return np.zeros(432, dtype=np.float32)
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    try:
        with Image.open(p) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            gray = np.asarray(im.resize((16, 24)).convert("L"), dtype=np.float32).reshape(-1) / 255.0
            hist = np.concatenate([np.histogram(np.asarray(im)[:, :, c], bins=16, range=(0, 256), density=True)[0]
                                   for c in range(3)]).astype(np.float32)
            x = np.concatenate((gray, hist))
            norm = np.linalg.norm(x)
            return x / norm if norm else x
    except Exception:
        return np.zeros(432, dtype=np.float32)


def load_catalog():
    rows = []
    with CATALOG_JSONL.open(encoding="utf-8") as f:
        for line in f:
            rows.append(json.loads(line))
    return rows


def load_model():
    if not MODEL.exists():
        raise SystemExit("No trained model. Run: python drama_tool.py train")
    d = np.load(MODEL)
    return d["idf"], d["weights"], float(d["bias"]), float(d["visual_weight"])


def feature(row, idf, visual_weight):
    return np.concatenate((text_vector(row.get("caption", ""), idf),
                           image_vector(row.get("thumbnail_path", "")) * visual_weight))


def train():
    rows = {r["media_id"]: r for r in load_catalog()}
    labeled = []
    with LABELS_CSV.open(encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            # Keep machine-generated pseudo-labels out of supervised training until reviewed.
            if r["media_id"] in rows and not r.get("source", "").startswith("auto_"):
                labeled.append((rows[r["media_id"]], int(r["label"])))
    if len({y for _, y in labeled}) != 2:
        raise SystemExit("Need both drama and non-drama labels. Add labels in labels.csv first.")
    # Smooth IDF over starter labels; the hashing trick keeps the classifier compact.
    df = np.zeros(TEXT_DIM, dtype=np.float32)
    for row, _ in labeled:
        seen = set()
        for word in tokens(row.get("caption", "")):
            seen.add(int.from_bytes(hashlib.blake2b(word.encode("utf-8"), digest_size=4).digest(), "little") % TEXT_DIM)
        if seen:
            df[list(seen)] += 1
    idf = np.log((1 + len(labeled)) / (1 + df)) + 1.0
    visual_weight = 0.7
    X = np.vstack([feature(row, idf, visual_weight) for row, _ in labeled])
    X = np.column_stack((X, np.ones(len(X), dtype=np.float32)))
    y = np.asarray([label for _, label in labeled], dtype=np.float32)
    # Balanced logistic regression, optimized in minibatches with NumPy only.
    pos, neg = max(1, int(y.sum())), max(1, int(len(y) - y.sum()))
    sample_w = np.where(y == 1, len(y)/(2*pos), len(y)/(2*neg)).astype(np.float32)
    w = np.zeros(X.shape[1], dtype=np.float32)
    lr, reg = 0.08, 0.004
    rng = np.random.default_rng(7)
    for epoch in range(180):
        order = rng.permutation(len(y))
        for start in range(0, len(y), 64):
            ix = order[start:start+64]
            z = np.clip(X[ix] @ w, -25, 25)
            prob = 1.0 / (1.0 + np.exp(-z))
            grad = (X[ix].T @ ((prob-y[ix]) * sample_w[ix])) / len(ix)
            grad[:-1] += reg * w[:-1]
            w -= lr * grad
        lr *= 0.992
    np.savez_compressed(MODEL, idf=idf, weights=w[:-1], bias=w[-1], visual_weight=visual_weight)
    print(f"trained={len(y)} drama={pos} non_drama={neg} model={MODEL}")


def classify(threshold=0.55, output=None):
    idf, weights, bias, visual_weight = load_model()
    rows = load_catalog()
    out = []
    for r in rows:
        x = feature(r, idf, visual_weight)
        z = float(np.clip(x @ weights + bias, -25, 25))
        score = 1.0 / (1.0 + math.exp(-z))
        out.append({"media_id": r["media_id"], "author": r.get("author"), "score_drama": round(score, 5),
                    "prediction": "drama" if score >= threshold else "non_drama",
                    "caption": r.get("caption"), "thumbnail_path": r.get("thumbnail_path"),
                    "source_hars": r.get("source_hars", [])})
    out.sort(key=lambda r: r["score_drama"], reverse=True)
    target = Path(output) if output else PREDICTIONS_JSONL
    if not target.is_absolute():
        target = ROOT / target
    with target.open("w", encoding="utf-8") as f:
        for r in out:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"classified={len(out)} drama={sum(r['prediction']=='drama' for r in out)} output={target}")


def classify_har(har_path, threshold=0.55, output=None):
    """Incrementally ingest one new HAR, cache its thumbnails, and score only that HAR."""
    import concurrent.futures
    import sys
    from .build_catalog import entries, get_body, walk, fetch_thumbnail

    har = Path(har_path).resolve()
    if not har.is_file() or har.suffix.lower() != ".har":
        raise SystemExit(f"Not a HAR file: {har}")
    rows_by_id = {}
    for entry in entries(har):
        body = get_body(entry)
        if body:
            try:
                walk(json.loads(body), har.name, rows_by_id)
            except (ValueError, TypeError):
                continue
    incoming = list(rows_by_id.values())
    existing = {r["media_id"]: r for r in load_catalog()}
    for row in incoming:
        old = existing.get(row["media_id"])
        if old:
            sources = set(old.get("source_hars", [])) | set(row.get("source_hars", []))
            old["source_hars"] = sorted(sources)
            if not old.get("thumbnail_path"):
                old["thumbnail_url"] = row.get("thumbnail_url") or old.get("thumbnail_url")
        else:
            existing[row["media_id"]] = row
    new_rows = [existing[mid] for mid in rows_by_id]
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for media_id, thumb in pool.map(fetch_thumbnail, new_rows):
            if thumb:
                existing[media_id]["thumbnail_path"] = thumb
    full = sorted(existing.values(), key=lambda r: (r.get("author", "").lower(), r["media_id"]))
    with CATALOG_JSONL.open("w", encoding="utf-8") as f:
        for row in full:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    idf, weights, bias, visual_weight = load_model()
    out = []
    for media_id in rows_by_id:
        r = existing[media_id]
        x = feature(r, idf, visual_weight)
        score = 1.0 / (1.0 + math.exp(-float(np.clip(x @ weights + bias, -25, 25))))
        out.append({"media_id": media_id, "author": r.get("author"), "score_drama": round(score, 5),
                    "prediction": "drama" if score >= threshold else "non_drama", "caption": r.get("caption"),
                    "thumbnail_path": r.get("thumbnail_path"), "source_hars": r.get("source_hars", [])})
    out.sort(key=lambda r: r["score_drama"], reverse=True)
    target = Path(output).resolve() if output else har.with_name(har.stem + "-drama-predictions.jsonl")
    with target.open("w", encoding="utf-8") as f:
        for row in out:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print(f"ingested_har={har.name} unique_videos={len(incoming)} drama_predictions={sum(r['prediction']=='drama' for r in out)} catalog_total={len(full)} output={target}")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("train", help="fit/update model from curated labels in data/processed/labels.csv")
    p = sub.add_parser("classify", help="score the full local catalog quickly")
    p.add_argument("--threshold", type=float, default=0.55)
    p.add_argument("--output")
    h = sub.add_parser("classify-har", help="ingest and score one new HAR without rescanning the archive")
    h.add_argument("har")
    h.add_argument("--threshold", type=float, default=0.55)
    h.add_argument("--output")
    args = ap.parse_args()
    if args.cmd == "train":
        train()
    elif args.cmd == "classify":
        classify(args.threshold, args.output)
    else:
        classify_har(args.har, args.threshold, args.output)

if __name__ == "__main__":
    main()
