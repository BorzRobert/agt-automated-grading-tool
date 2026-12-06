# Automated Grading Tool

A FastAPI + OpenCV-based application for automatically grading multiple-answer question sheets from scanned images.

---

## Features
✅ Detects and warps the answer sheet  
✅ Detects filled answer boxes  
✅ Supports multiple correct answers per question  
✅ Returns detailed JSON results with confidences and correctness  
✅ Result ZIP includes a versioned `results.json` (`schema_version: 1`: batch metadata, answer key, per-candidate/per-question selections, correct answers, per-option confidences, debug image path, failed images) used by the frontend results viewer; new fields are added without bumping the version, breaking changes bump it  
✅ Modular and easy to extend  

---

## Installation

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt       # runtime only (what the Docker image installs)
pip install -r requirements-dev.txt   # runtime + pytest and test helpers
```

Dependencies are pinned for reproducible builds. Dependabot proposes updates
weekly and the `audit` workflow runs `pip-audit` / `npm audit` on a schedule;
to check locally: `pip install pip-audit && pip-audit -r requirements-dev.txt`.

---

## Testing

Unit tests use `pytest` and synthetically generated grid images, covering the
perfectly-aligned regression baseline, rotated scans (deskew), and
faint/broken guide lines (adaptive threshold fallback):

```bash
cd server
pytest -v
```

`tests/test_real_scans.py` is a regression suite on 50 real, already
anonymised scanned answer sheets (10 per exam version, V1–V5) committed under
`tests/fixtures/real_scans/` (JPEG q75, no EXIF, ~19 MB, no Git LFS). The
`manifest.json` stores for every image the answers that are actually marked on
the sheet (checked by eye, not taken from the grader's output) and the
resulting grade for the version's answer key (`config_V<n>.json`); the tests
assert the detected grid (30 × 4), each selected box, per-question
correctness, the final score and the HTTP flow (`/grade/` → `/progress` →
`/result`). Before adding images, make sure no personal data is visible.

The full 115-image set is not committed. To spot-check detection on it (or on
another local dataset), point `AGT_MANUAL_DATASET_DIR` at it and run the
`manual_dataset` tests:

```bash
AGT_MANUAL_DATASET_DIR="/path/to/your/scanned/sheets" pytest -m manual_dataset -v
```

