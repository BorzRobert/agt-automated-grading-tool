# Development

## Running the Backend

```bash
cd server
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
python -m app.main
```

The API will be available at `http://localhost:8000`

## Running the Frontend

```bash
cd frontend
npm run dev
```

The application will be available at `http://localhost:5173`

## Running the checks locally

CI ([`.github/workflows/ci.yml`](../.github/workflows/ci.yml)) runs the same commands on every pull request and on every push to `main`.

Backend (Python 3.11, with the virtual environment active):

```bash
cd server
pip install -r requirements-dev.txt
pytest -v -m "not manual_dataset"
```

The real-scan regression suite (`server/tests/test_real_scans.py`, 50 committed images with ground truth) runs as part of plain `pytest` and therefore in CI. The `manual_dataset` tests are opt-in (they need the `AGT_MANUAL_DATASET_DIR` environment variable) and are never run by CI.

Frontend (Node 22):

```bash
cd frontend
npm ci
npm run lint
npm run build   # type-check + production build
npm test
```

See also: [Installation](installation.md), [Contributing](contributing.md)
