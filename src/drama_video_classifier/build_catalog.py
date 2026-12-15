"""Build a local caption/thumbnail catalog from X timeline HAR captures."""
import base64
import concurrent.futures
import json
import re
import sys
import time
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, urlopen

from .project_paths import CATALOG_JSONL as CATALOG, HAR_ROOT, PROJECT_ROOT as ROOT, THUMBNAIL_DIR as THUMB_DIR
DECODER = json.JSONDecoder()


def entries(path):
    with path.open("r", encoding="utf-8-sig") as f:
        buf = f.read(2 * 1024 * 1024)
        marker = re.search(r'"entries"\s*:\s*\[', buf)
        if not marker:
            return
        buf = buf[marker.end():]
        while True:
            buf = buf.lstrip(" \t\r\n,")
            if buf.startswith("]"):
                return
            if not buf:
                more = f.read(8 * 1024 * 1024)
                if not more:
                    return
                buf = more
                continue
            try:
                item, end = DECODER.raw_decode(buf)
                yield item
                buf = buf[end:]
            except json.JSONDecodeError:
                more = f.read(8 * 1024 * 1024)
                if not more:
                    raise RuntimeError(f"Truncated HAR entry: {path.name}")
                buf += more


def account_for(obj):
    result = (obj.get("core", {}).get("user_results", {}).get("result", {})
              if isinstance(obj.get("core"), dict) else {})
    legacy = result.get("legacy", {}) if isinstance(result, dict) else {}
    core = result.get("core", {}) if isinstance(result, dict) else {}
    return legacy.get("screen_name") or core.get("screen_name") or ""


def walk(obj, source, videos):
    if isinstance(obj, dict):
        legacy = obj.get("legacy")
        if isinstance(legacy, dict) and legacy.get("extended_entities"):
            author = account_for(obj)
            tweet_id = str(obj.get("rest_id") or legacy.get("id_str") or "")
            for media in legacy.get("extended_entities", {}).get("media", []):
                info = media.get("video_info", {})
                variants = info.get("variants", [])
                mp4 = [v for v in variants if v.get("content_type") == "video/mp4"
                       and urlparse(v.get("url", "")).hostname == "video.twimg.com"
                       and urlparse(v.get("url", "")).scheme == "https"]
                if not mp4:
                    continue
                best = max(mp4, key=lambda v: int(v.get("bitrate") or 0))
                media_id = str(media.get("id_str") or media.get("media_key") or media.get("id") or "")
                if not media_id:
                    continue
                row = videos.setdefault(media_id, {
                    "media_id": media_id,
                    "tweet_id": tweet_id,
                    "author": author,
                    "caption": legacy.get("full_text", ""),
                    "created_at": legacy.get("created_at"),
                    "thumbnail_url": media.get("media_url_https") or media.get("media_url"),
                    "video_url": best["url"],
                    "bitrate": best.get("bitrate"),
                    "duration_ms": info.get("duration_millis"),
                    "type": media.get("type"),
                    "source_hars": [],
                })
                if source not in row["source_hars"]:
                    row["source_hars"].append(source)
                if not row.get("thumbnail_url"):
                    row["thumbnail_url"] = media.get("media_url_https") or media.get("media_url")
                if len((row.get("caption") or "")) < len(legacy.get("full_text", "")):
                    row["caption"] = legacy.get("full_text", "")
        for value in obj.values():
            walk(value, source, videos)
    elif isinstance(obj, list):
        for value in obj:
            walk(value, source, videos)


def get_body(entry):
    request = entry.get("request", {})
    u = urlparse(request.get("url", ""))
    if u.hostname not in ("x.com", "twitter.com") or "/graphql/" not in u.path:
        return None
    response = entry.get("response", {})
    if response.get("status") != 200:
        return None
    content = response.get("content", {})
    body = content.get("text", "")
    if content.get("encoding") == "base64":
        try:
            body = base64.b64decode(body).decode("utf-8")
        except Exception:
            return None
    return body or None


def fetch_thumbnail(row):
    url = row.get("thumbnail_url")
    if not url:
        return row["media_id"], ""
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in ("pbs.twimg.com", "video.twimg.com"):
        return row["media_id"], ""
    ext = Path(u.path).suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".webp"):
        ext = ".jpg"
    target = THUMB_DIR / f"{row['media_id']}{ext}"
    if target.exists() and target.stat().st_size:
        return row["media_id"], str(target.relative_to(ROOT))
    for attempt in range(3):
        try:
            req = Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urlopen(req, timeout=25) as resp:
                data = resp.read(12 * 1024 * 1024 + 1)
            if len(data) > 12 * 1024 * 1024 or not data:
                raise RuntimeError("thumbnail size invalid")
            target.write_bytes(data)
            return row["media_id"], str(target.relative_to(ROOT))
        except Exception:
            if attempt == 2:
                return row["media_id"], ""
            time.sleep(attempt + 1)


def main():
    THUMB_DIR.mkdir(parents=True, exist_ok=True)
    har_files = sorted(HAR_ROOT.glob("*.har"))
    videos = {}
    for i, har in enumerate(har_files, 1):
        started = time.time()
        scanned = responses = 0
        try:
            for entry in entries(har):
                scanned += 1
                body = get_body(entry)
                if body:
                    responses += 1
                    try:
                        walk(json.loads(body), har.name, videos)
                    except (ValueError, TypeError):
                        pass
            print(f"SCANNED {i}/{len(har_files)} {har.name}: entries={scanned} timeline={responses} unique_videos={len(videos)} seconds={time.time()-started:.0f}", flush=True)
        except Exception as e:
            print(f"ERROR {har.name}: {e}", flush=True)

    rows = sorted(videos.values(), key=lambda r: (r["author"].lower(), r["media_id"]))
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        for n, (media_id, path) in enumerate(pool.map(fetch_thumbnail, rows), 1):
            videos[media_id]["thumbnail_path"] = path
            if n % 100 == 0:
                print(f"THUMBNAILS {n}/{len(rows)}", flush=True)
    with CATALOG.open("w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    thumbs = sum(bool(r.get("thumbnail_path")) for r in rows)
    print(f"DONE har_files={len(har_files)} videos={len(rows)} thumbnails={thumbs} catalog={CATALOG}", flush=True)


if __name__ == "__main__":
    main()
