# drama-video-classifier

Python project to build a caption/thumbnail catalog from X HAR captures and classify videos as drama or non-drama.

## Project layout

```text
drama-video-classifier/
├── data/
│   ├── processed/       # catalog.csv, catalog.jsonl, labels.csv
│   ├── thumbnails/      # cached preview images
│   └── README.md
├── models/              # trained model artifact and model notes
├── reports/             # predictions, label audit, review queues
├── scripts/             # supporting upload/cleanup utilities
├── src/
│   └── drama_video_classifier/
│       ├── build_catalog.py
│       ├── drama_tool.py
│       └── ...
├── pyproject.toml
└── requirements.txt
```

Project name: **drama-video-classifier**.

## Setup

From the project root:

```powershell
python -m pip install -e .
```

Raw HAR captures currently live in `D:\Data_Tien` beside the project folder. `DRAMA_HAR_ROOT` can point the catalog builder at another folder.

## Build or refresh the catalog

```powershell
drama-build-catalog
drama-export-catalog
```

The catalog stores one row per unique media ID. Each row includes caption, author, timestamp, selected video URL, source HARs, and a local thumbnail path. The parser reads X GraphQL responses and retains HTTPS video URLs on `video.twimg.com` and thumbnails from `pbs.twimg.com` / `video.twimg.com`.

## Labels and training

`data/processed/labels.csv` uses `label=1` for drama and `label=0` for non-drama. The current catalog has 3,230 videos and each has a label row: 1,566 caption-reviewed labels and 1,664 earlier automatic labels. Automatic rows are marked by their `source` values and excluded from training until reviewed.

Of the automatic labels, 761 came from drama caption markers, 85 from non-drama caption markers, and 818 were low-confidence pseudo-labels copied from the previous model. Caption review added 372 rows for MFLixAI, StoryAIHub, and KaiiiiiPower. See `reports/autolabel_audit.csv` for the earlier automatic-label captions, reasons, and confidence tiers; the reviewed source and label for each newer row are recorded in `data/processed/labels.csv`. Do not treat pseudo-labels as verified ground truth.

Train or refresh the model using curated labels only:

```powershell
drama-classify train
```

The baseline is balanced logistic regression over caption unigram/bigram hash features with IDF plus thumbnail grayscale pixels and RGB histograms. The saved artifact is `models/drama_classifier.npz`. It has not been evaluated on a held-out set; use scores as ranking signals until that evaluation is done.

## Classify

```powershell
drama-classify classify --threshold 0.55
```

Predictions are written to `reports/predictions.jsonl`, sorted by drama score. For one new HAR:

```powershell
drama-classify classify-har D:\Data_Tien\new_capture.har --threshold 0.55
```

Review results before using them for bulk actions.

## Source layout

- `src/drama_video_classifier/` contains catalog, training, prediction, and label utilities.
- `scripts/` contains checksum-verified upload and cleanup helpers from earlier workflows.
- `data/processed/` and `reports/` contain generated data and outputs.
- `data/thumbnails/` contains the locally cached preview images.

## December 17 drama upload

The public Google Drive folder [17.12](https://drive.google.com/drive/folders/1Njjo9fMwILugAe-Cs1Jle7BtWTCsMBLI) contains 283 caption-reviewed drama videos: 12 from StoryAIHub and 271 from KaiiiiiPower. The selected manifest and per-file Drive verification results are in `reports/17.12_drama_manifest.json` and `reports/17.12_drive_upload_results.json`. Non-drama posts were excluded. Each downloaded temporary video was removed only after Drive checksum and size verification.
