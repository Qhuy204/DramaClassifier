"""Canonical paths for this project layout."""
import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = PROJECT_ROOT / "data"
PROCESSED_DIR = DATA_DIR / "processed"
THUMBNAIL_DIR = DATA_DIR / "thumbnails"
MODEL_DIR = PROJECT_ROOT / "models"
REPORTS_DIR = PROJECT_ROOT / "reports"
REVIEW_QUEUE_DIR = REPORTS_DIR / "review_queue"
HAR_ROOT = Path(os.environ.get("DRAMA_HAR_ROOT", str(PROJECT_ROOT.parent))).resolve()

CATALOG_JSONL = PROCESSED_DIR / "catalog.jsonl"
CATALOG_CSV = PROCESSED_DIR / "catalog.csv"
LABELS_CSV = PROCESSED_DIR / "labels.csv"
MODEL_PATH = MODEL_DIR / "drama_classifier.npz"
PREDICTIONS_JSONL = REPORTS_DIR / "predictions.jsonl"
AUTOLABEL_AUDIT_CSV = REPORTS_DIR / "autolabel_audit.csv"
