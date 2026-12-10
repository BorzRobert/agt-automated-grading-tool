# AGT – Backlog Requirements (input for implementation planning)

> **Purpose.** This document turns the owner's draft list ("Aspects to address gradually") into requirements written against the *current* state of the repository, so an agent can later derive an implementation plan from it.
> It is **not** an implementation plan: it states what must be true, what exists today, and what is still undecided.
>
> **Status of every item:** not started, unless the item heading is marked **✅ DONE**. Items are independent unless a *Depends on* line says otherwise.
> **Wording:** MUST = required, SHOULD = desired, MAY = optional.
> **Decisions:** all former open questions are resolved (see §7). All three former "maybe" items (REQ-06, REQ-10, REQ-11) are **GO**.

---

## 0. Project context (verified against the repo)

### 0.1 Architecture

| Area | Facts |
| --- | --- |
| Backend | `server/` – FastAPI + OpenCV (`opencv-python`), pandas/openpyxl, Python 3.11 (Dockerfile). `requirements.txt` is **unpinned** and also contains `pytest`. |
| Frontend | `frontend/` – React 19, TypeScript, Vite 7, `react-router-dom` 7, `axios`, Vitest + Testing Library. Routes in `src/App.tsx`: `/` (`UploadForm`), `/template` (`TemplateGenerator`), `/guide` (`TutorialPage`). Header nav lives in `src/components/AppLayout.tsx`. All HTTP calls live in `src/api.ts`. |
| Hosting | Backend on Render (Docker, `render.yaml`, health check `GET /health`, `ALLOWED_ORIGINS` env var). Frontend on GitHub Pages (`.github/workflows/deploy-pages.yml`, copies `index.html` → `404.html` for SPA routing, `VITE_API_BASE_URL` repo variable). |
| CI | Only two workflows: `deploy-pages.yml` (push to `main`, `frontend/**` only) and `naming.yml` (PR branch/commit naming). **No workflow runs tests.** |
| Conventions | Branch `AGT-<id>-<message>`, commit/PR title `AGT-<id> <message>` (enforced by `.githooks/` and `naming.yml`; see `docs/contributing.md`). |
| Docs | `README.md`, `server/README.md`, `frontend/README.md`, `docs/{installation,development,usage,configuration,deployment,contributing}.md`. |

### 0.2 Backend modules (`server/app/`)

- `main.py` – endpoints:
  - `GET /health`
  - `GET /templates/{question_count}?number_of_choices=4&exam_title=Exam Title` → ZIP (`template_<N>.pdf` + `config.json`)
  - `POST /grade/` (multipart: `list_of_images[]`, `config_json`, `fill_threshold` form float, default 0.5) → `{job_id}`
  - `GET /grade/{job_id}/progress` → `{status, processed, total, error, failed_images}`
  - `GET /grade/{job_id}/result` → ZIP; **the job is deleted from memory right after the result is served** (single download).
- `service.py` – in-memory job store (`_jobs`, one `asyncio` task per job). Grades images sequentially via `asyncio.to_thread`. Builds the result ZIP:
  - `Grades.xlsx` (sheet `Grades`, columns `Candidate`, `Grade`, `Extended result`; sorted by grade desc; `Extended result` is a **JSON string** of `GradeResult`)
  - `debug_results/<original image filename>` – debug visualisation images.
  - Debug images are written to a shared relative folder `./debug_results` (named by the uploaded filename) and wiped after each job. Two concurrent jobs or two images with the same filename would collide.
- `grader.py` – `Grader.grade(image_name, image_bytes, configuration, fill_threshold)`:
  - Detects the grid via `ImageProcessor.detect_guided_boxes` (which also snaps every box onto the printed checkbox outline, correcting residual skew drift), and takes the boxes row-major (`number_of_choices` boxes per question).
  - Per box: measures the interior (25 % inset, so the printed outline is ignored) of the paper-normalised "ink channel" (per-pixel minimum of the colour channels, so pale pen strokes count); `compute_fill_confidence` = fraction of ink pixels (0..1). A choice is "selected" if `confidence > fill_threshold`.
  - A question is correct **only if the selected set exactly equals the correct set** (all-or-nothing). `score_percent = correct_count / number_of_questions * 100`. Questions missing from the config get `is_correct = None`.
  - Letters are `A–F` (max 6 choices).
- `models.py` – `GradeRequestConfig{correct_answers: Dict[int, Letter | List[Letter]]}`, `BoxResult{question, selected, is_correct, confidences}`, `GradeResult{total_questions, correct_count, score_percent, per_question, debug}`.
- `image_processor.py` – deskew, find the title **separator line**, crop below it, detect horizontal/vertical guide lines via projections with adaptive thresholds, build boxes. Raises `GridDetectionError` with diagnostics. **Assumes a single answer grid per image.**
- `template_generator.py` – renders a blank sheet at 300 DPI, Letter size. `MIN_QUESTIONS=5`, `MAX_QUESTIONS=30`, `MIN/MAX_CHOICES=2/6`. The functions already accept `exam_title` (default `"Exam Title"`), printed as the 2nd header line next to `Name:`. Returns a ZIP with the PDF and a blank config (`"A"` for every question). The page geometry is tuned so a **single page** fits at most 30 questions.
- `config_loader.py` – `json.loads` → `GradeRequestConfig`.

### 0.3 Frontend behaviour today

- `UploadForm.tsx`: two `DropZone` controls (images: `image/*`, multiple; config: single JSON), a numeric fill-threshold input (default 0.5, validated 0..1), submit → `startGradeJob` → poll `/progress` every 1 s → `getGradeJobResult` → automatic browser download of `grade_results.zip`. Failed images are reported in an error message. **The ZIP is only downloaded; nothing is kept in app state and nothing is displayed.**
- `TemplateGenerator.tsx`: inputs for question count (5–30), choices (2–6) and an optional test/subject name (sent as `exam_title`); labelled "experimental".
- Styling is in `src/App.css` / `src/index.css`; the layout is meant to be responsive (see commit "Fixed app layout scrolling on small screens").

### 0.4 Tests today

- Backend (`server/tests/`, `pytest`, `pytest.ini` with a `manual_dataset` marker): `test_grader_threshold.py`, `test_image_processor.py`, `test_template_generator.py` (synthetic images), `test_manual_dataset.py` (opt-in, needs `AGT_MANUAL_DATASET_DIR`; real scans are **not** committed for privacy/size). `conftest.py` puts both `server/` and `server/app/` on `sys.path` because app modules mix `from app.x import` and bare `from x import`.
- Frontend: `src/App.test.tsx` (Vitest + Testing Library).
- No committed real-scan fixtures; no end-to-end/regression suite; nothing runs in CI.

### 0.5 Cross-cutting rules for every item below

- Follow the branch/commit naming convention (§0.1).
- Do not break existing API behaviour unless the item says so; new request fields MUST be optional with the current behaviour as default (backwards compatible with the deployed frontend/backend pair, which are released independently).
- Update the affected docs (`README.md`, `docs/*.md`, `server/README.md`, `frontend/README.md`, in-app `TutorialPage.tsx`) in the same change.
- Add/adjust automated tests for new behaviour (backend `pytest`, frontend Vitest).
- Do not commit scans containing personal data (see REQ-15 for how fixtures are to be handled).
- **Untrusted input (applies to every item).** Be permissive about what users may type or upload, but treat all of it as hostile. Affected inputs: exam title, candidate names (derived from file names), config JSON (questions text, rubrics), uploaded file names and contents, and – for REQ-11 – the text of student answers.
  - Accept any Unicode letters/digits/spaces/common punctuation (e.g. Romanian diacritics, CJK, emoji where the font allows). Normalise to NFC and trim.
  - Reject or strip: control characters (C0/C1, incl. NUL, newlines in single-line fields), bidi override/isolate characters (U+202A–202E, U+2066–2069), zero-width/invisible characters (U+200B–200F, U+2060, U+FEFF), and unpaired surrogates. Enforce length limits per field.
  - File names: use only the base name (strip any path, `..`, drive letters, separators), reject reserved Windows names (`CON`, `NUL`, …) and trailing dots/spaces when used for ZIP entries or download names; de-duplicate colliding names deterministically (suffix `-2`, `-3`…) instead of overwriting. Content-Disposition names MUST be ASCII-safe/RFC 5987 encoded.
  - Spreadsheet output (`Grades.xlsx`) MUST defuse formula injection: any text cell starting with `=`, `+`, `-`, `@`, tab or CR is stored as plain text (e.g. prefixed with `'` or written with an explicit string type).
  - Frontend MUST render user-controlled text through React escaping only (no `dangerouslySetInnerHTML`); ZIP entry names read client-side MUST be validated (no path traversal) before use.
  - Uploaded images MUST be decoded defensively (size/pixel-count/count limits, decode errors → per-file failure, never a 500 for the batch); JSON config MUST be size-limited and schema-validated.
  - Rejections MUST produce a clear message to the user (HTTP 400 on the API, visible message in the UI).

---

## 1. Maintenance & quality

### REQ-01 – Resolve `npm install` warnings ✅ DONE
**Status: DONE** – the only warning was `npm warn deprecated whatwg-encoding@3.1.1` (transitive via `jsdom` 26), plus 25 audit findings. Fixed by upgrading `jsdom` to ^31 and `vitest` to ^5.1 and running `npm audit fix`; `npm ci` is now silent and `npm audit` reports 0 vulnerabilities. Node was raised from 20 to 22 in `ci.yml`/`deploy-pages.yml` (required by jsdom 31 / vitest 5); docs updated.
**Goal:** `npm install` (and `npm ci`) in `frontend/` completes without warnings.
**Current state:** Warnings exist (reported by the owner) but have not been catalogued. Dependencies are in `frontend/package.json` (React 19, Vite 7, Vitest 3, ESLint 9, `eslint-plugin-react-hooks` ^5, etc.).
**Requirements**
- MUST first capture the exact warnings (deprecated packages, peer-dependency conflicts, engine mismatches, audit notices) and record them in the PR description.
- MUST resolve each by upgrading/replacing the offending direct dependency, or by an explicit, justified override when the warning comes from a transitive dependency that cannot be upgraded yet.
- MUST keep `package-lock.json` in sync, and keep `npm run lint`, `npm run build` and `npm test` passing.
- SHOULD align the Node version used in `deploy-pages.yml` (currently 20) with what the upgraded toolchain requires.
**Acceptance:** clean `npm ci` output; lint/build/test green; GitHub Pages workflow still builds.

### REQ-02 – Server dependency vulnerabilities ✅ DONE
**Status: DONE** – `pip-audit` reported no known vulnerabilities on the latest versions; `server/requirements.txt` is now pinned (runtime only), `pytest` and `httpx2` moved to `server/requirements-dev.txt` (used by CI), `.github/dependabot.yml` (pip, npm, github-actions) and a scheduled `.github/workflows/audit.yml` added; `naming.yml` skips Dependabot PRs. `numpy` is pinned to 2.4.6 so the same pins resolve on Python 3.11 (Docker) and 3.12. Tests (142) pass; the Docker image itself was not built locally.
**Goal:** No known-vulnerable Python dependencies on the server side, and ongoing detection.
**Current state:** `server/requirements.txt` is unpinned (`fastapi`, `uvicorn[standard]`, `python-multipart`, `pydantic`, `opencv-python`, `numpy`, `Pillow`, `pandas`, `openpyxl`, `pytest`); the Docker image installs whatever is latest at build time. No Dependabot/CodeQL configuration exists in `.github/`.
**Requirements**
- MUST audit the current resolved versions (e.g. `pip-audit` and/or GitHub's Dependabot alerts) and fix findings by bumping versions.
- SHOULD pin versions (or add a lock/constraints file) so builds are reproducible and audits are meaningful.
- SHOULD move `pytest` out of the production runtime requirements (e.g. `requirements-dev.txt`) – requires updating `docs/installation.md`, `server/README.md` and the CI job from REQ-12.
- SHOULD enable Dependabot (pip, npm, github-actions) via `.github/dependabot.yml`; MAY add a scheduled `pip-audit`/`npm audit` workflow.
- The same Docker image build (`server/Dockerfile`) MUST still succeed and the test-suite MUST pass after bumps (OpenCV/NumPy/pandas bumps can change behaviour – rely on REQ-15).
**Acceptance:** audit reports no known vulnerabilities (or documented, justified exceptions); automated dependency updates are configured.

---

## 2. Frontend UX

### REQ-03 – Better-looking, drag-and-drop upload areas ✅ DONE
**Status: DONE** – reusable `frontend/src/components/DropZone.tsx` (native HTML5 drag-and-drop, keyboard accessible, idle/drag-over/populated/error states, file list with remove/clear-all/de-duplication and thumbnails) used by `UploadForm.tsx` for the images (multiple) and config JSON (single, replaces) zones; tests in `App.test.tsx`.
**Goal:** Replace the plain file inputs in `UploadForm.tsx` with polished drop zones.
**Requirements**
- Exam-images zone: MUST accept drag-and-drop **and** click-to-browse of **multiple** images (`image/*`), MUST allow adding more files incrementally, SHOULD list the selected files (name, size, optional thumbnail) with per-file remove and a "clear all" action, SHOULD de-duplicate identical files.
- Config zone: MUST accept exactly **one** JSON file at a time (dropping another replaces the current one; dropping several MUST take only one or show a clear message); MUST show the selected file name with a remove/replace action; SHOULD reject non-JSON files early with a clear message.
- MUST show visual states: idle, drag-over, populated, error; MUST be keyboard-accessible (focusable, Enter/Space opens the picker, labelled for screen readers, `aria-live` feedback).
- MUST remain usable on small screens (touch devices: tap-to-browse is the primary path).
- MUST keep the current validation/submit flow (`handleSubmit`) and error messages working; existing tests in `App.test.tsx` MUST be updated, not deleted.
- SHOULD be a reusable component (e.g. `components/DropZone.tsx` configured by `multiple`, `accept`) rather than duplicated markup; SHOULD avoid adding a heavy dependency unless justified (native HTML5 drag-and-drop is sufficient).
**Acceptance:** Vitest tests cover multi-drop, single-drop replacement, removal, and rejection of invalid types.

### REQ-04 – Optional test/subject name in the blank template generator ✅ DONE
**Status: DONE** – `TemplateGenerator.tsx` has an optional "Test / subject name" field (60-char limit with counter; sent as `exam_title` only when non-empty). The backend sanitises the title (`template_generator.sanitize_exam_title`: NFC, whitespace collapsed, control/bidi/zero-width characters stripped, empty/over-60 → HTTP 400), renders it with Pillow and the bundled DejaVu Sans (`server/app/assets/fonts/`, licence included), shrinks then ellipsizes it to fit the header, and reports characters missing from the font via the `X-Title-Unsupported-Characters` response header (code points in hex; exposed through CORS), which the UI shows as a warning. The file-name slug (MAY) was not implemented.
**Goal:** The user can optionally provide the name of the test/subject, printed on the generated template.
**Current state:** The backend **already supports it** (`exam_title` query parameter on `GET /templates/{question_count}` → `template_generator.*`, default `"Exam Title"`). The gap is the frontend: `TemplateGenerator.tsx` has no field and `api.ts#getTemplate` does not send the parameter.
**Requirements**
- MUST add an optional text field to the Blank Template page and pass it as `exam_title` only when non-empty (otherwise keep the backend default).
- **Decision (see §7 #4):** switch the title rendering from `cv2.putText` (ASCII-only; non-ASCII such as Romanian diacritics renders as `?`) to **Pillow `ImageDraw` + a bundled open-licensed TTF** (e.g. DejaVu Sans or Noto Sans, committed under `server/app/assets/fonts/` with its license). Pillow is already a dependency. Other header text MAY stay on `cv2.putText`.
- MUST accept any Unicode text per the "Untrusted input" rule (§0.5): NFC-normalise, trim, collapse whitespace, strip control/bidi/zero-width characters, max **60 characters**; over-long or empty-after-sanitising input → HTTP 400 with a friendly message (consistent with existing `ValueError` → 400 handling). The frontend MUST enforce the same limit (`maxLength`) and show a character counter.
- MUST fit the title to the available header width (shrink font down to a minimum size, then truncate with an ellipsis) so it never overlaps `Name:` or the separator line; MUST NOT break grid detection.
- Characters missing from the bundled font MUST fall back gracefully (replacement glyph) and the UI SHOULD warn when the title contains characters the font cannot render.
- Title is passed as `exam_title` only when non-empty (otherwise the backend default is kept).
- MAY include a sanitised, ASCII-safe slug of the title in the downloaded file names.
**Acceptance:** a template generated with a title still passes the existing template→grader round-trip tests; new tests cover empty, normal, long and non-ASCII titles.

### REQ-05 – Results viewer tab ✅ DONE
**Status: DONE** – the grading job now adds a versioned `results.json` (`schema_version: 1`) to the result ZIP (`service.build_results_payload`): batch metadata (`generated_at`, `fill_threshold`), the answer key, one entry per candidate (grade, counts, per-question `selected`/`correct_answers`/`is_correct`/per-option `confidences`, `debug_image` path) and `failed_images` with reasons. `Grades.xlsx`, `debug_results/` and the one-shot `GET /result` are unchanged. The frontend (`frontend/src/results/`, `components/ResultsPage.tsx`) reads the ZIP with `fflate`, validates it defensively (schema version, only plain `debug_results/…` entry names), stores it in **IndexedDB** (`resultsStorage.ts`, with a `BroadcastChannel` so other tabs stay in sync; in-memory fallback plus a warning when IndexedDB is unavailable) and shows a **Results** nav item/`/results` route only when a batch exists (otherwise redirect to `/`). The page has a summary (count/average/min/max), search, sort and filter, expandable candidate cards with a per-question list (correct/incorrect/unanswered, correct answers, fill % per option), failed images, a lazily decompressed debug image dialog (zoomable, object URLs released) and "Clear results". Fields that depend on other requirements (per-question points – REQ-06, per-page data/incomplete candidates – REQ-08, `threshold_suggestion` – REQ-10) are **not yet in `results.json`**; they can be added as optional fields without a schema bump. Manual check on narrow viewports still recommended.
**Goal:** After a batch is successfully graded, the user can browse the results in the app instead of only opening the downloaded ZIP.
**Depends on:** none strictly, but see REQ-08 (multi-page) and REQ-06 (partial points) so the data contract is designed once.
**Current state:** `UploadForm` downloads `grade_results.zip` and discards it; the server deletes the job after the first `GET /result`. The ZIP contains `Grades.xlsx` (with a JSON string per candidate) and `debug_results/*`. The answer key is only in the user's uploaded config. There is no persistence or state shared between routes.
**Requirements**
- Navigation: a new header item in `AppLayout.tsx` (e.g. "Results") MUST be rendered **only after** a batch was successfully graded in the current session (job `done`, result downloaded/received); route e.g. `/results`. Direct navigation to it without data MUST redirect to `/` (extend the existing catch-all behaviour). It SHOULD be possible to open it in a **new browser tab** (the draft says "open a new tab") – therefore the results data MUST survive being opened in another tab (e.g. `sessionStorage`/`IndexedDB`/blob handoff, or re-parsing a stored ZIP) – the plan MUST pick and justify the mechanism, remembering that sessions are not shared via in-memory React state across tabs.
- **Decision (see §7 #2):** add a machine-readable, versioned `results.json` (`schema_version` field) to the result ZIP next to `Grades.xlsx` and `debug_results/`; the client parses the ZIP once with a small client-side ZIP library (e.g. `fflate`/`jszip`) and never parses Excel. No change to the one-shot `GET /grade/{job_id}/result` semantics is required. `results.json` MUST contain everything the viewer needs: batch metadata (fill threshold used, timestamp), the answer key, per-candidate/per-page data, per-question points (REQ-06), per-option confidences, debug image paths, failed items with reasons, and the threshold suggestion (REQ-10). The existing ZIP download MUST keep working and the ZIP MUST stay backwards compatible (keep `Grades.xlsx` and `debug_results/`).
- **Cross-tab storage (decision):** after download, the client stores the received ZIP blob in **IndexedDB** (origin-scoped, shared by all tabs, handles large binary data; `sessionStorage` is too small and per-tab, `localStorage` too small/string-only). The nav item and `/results` read from it, so a new tab opened on `/results` works. A "Clear results" action MUST delete it; stored data is replaced by the next successful batch. If IndexedDB is unavailable, fall back to in-memory state for the current tab and tell the user that results won't survive a reload.
- Content, **per candidate/test**: candidate name (file name), final grade, and for **each question**: the selected answer(s), whether it was correct, the **correct answer(s)** (requires the answer key to be included in the results payload or merged client-side from the uploaded config), and the **fill percentage (confidence) for every variant** (A–F as detected). Also: the corresponding **debug image**, and any failed images with reasons (`failed_images`).
- Presentation: MUST be clear and concise: batch summary (count, average, min/max), sortable/filterable list of candidates, expandable candidate detail with a compact per-question table/grid (visually distinguish correct/incorrect/unanswered, highlight the correct answer, show fill % per option), debug image viewable (modal/zoom).
- Responsive: MUST work on tablets and phones (cards instead of wide tables on narrow viewports, no horizontal page overflow, touch-friendly targets). The layout shell already scrolls inside `.page-scroll`; do not regress it.
- MUST NOT send the results to any third party; everything stays between the browser and the app's own backend.
- Memory: batches can be large (many images + debug images); the plan SHOULD address lazy loading of debug images and releasing object URLs.
**Acceptance:** Vitest tests for conditional nav visibility, redirect without data, rendering of a fixture result (correct/incorrect/unanswered, multi-answer), plus a manual check on narrow viewports.

---

## 3. Grading engine

### REQ-06 – Partial points (configurable) ✅ DONE
**Status: DONE** – optional `scoring` object in the config (`ScoringPolicy` in `models.py`; `extra="forbid"`, ranges validated, friendly 400s) merged with optional form fields `scoring_mode`, `wrong_penalty`, `points_per_question` (form wins; `scoring.resolve_scoring`). `scoring.score_question` implements the formula (single-answer questions stay binary). `BoxResult` has `awarded_points`/`max_points`, `GradeResult` has `awarded_points`/`max_points`, `score_percent` is derived from points; `is_correct` is `true` only for full credit. Unconfigured questions keep today's behaviour: score 0, `is_correct = None`, and they still count towards the denominator (with their points). `Grades.xlsx` gains `Points`/`Max points` columns (appended, existing columns unchanged); `results.json` gains `scoring`, per-candidate and per-question points (no schema bump). The upload form has an "Award partial points" checkbox that reveals the penalty (presets + custom) and points per question and sends them only when ticked; the results viewer shows points and a "Partially correct" status. Documented in `docs/configuration.md` and `TutorialPage.tsx`.
**Goal:** allow awarding part of a question's point when a candidate selects some, but not all, of the correct answers (e.g. 2 of 3 correct chosen → partial credit). The user MUST be able to configure it (mode, penalty, points).
**Original current state (before this change):** All-or-nothing: `is_correct = selected_set == correct_set`; `correct_count` is an integer; `score_percent = correct_count / total * 100`; `BoxResult` has no score field; the config schema (`GradeRequestConfig`) only has `correct_answers`.
**Requirements**
- The scoring policy MUST be supplied **before grading starts**, in the configuration file and/or as an optional form parameter. When absent, behaviour MUST remain exactly as today (all-or-nothing) so existing configs and tests keep passing.
- **Decision (see §7 #7):** optional `scoring` object in the config JSON, e.g. `{"mode": "all_or_nothing" | "partial", "wrong_penalty": 1.0, "points_per_question": 1, "points": {"3": 2}}` (per-question overrides keyed by question number), with the same options exposed in the upload UI (a "Scoring" section: mode selector, penalty weight, default points) as optional form fields that are sent only when changed; config values and UI values merge with the UI value winning and the effective policy being echoed in `results.json`.
- Formula for `mode = "partial"` and a multi-answer question with correct set `C` and selected set `S`: `hits = |S ∩ C|`, `wrong = |S \ C|`, `fraction = clamp((hits − wrong_penalty × wrong) / |C|, 0, 1)`, `awarded = round(points × fraction, 2)`. `wrong_penalty` is in `[0, 1]` (default 1.0; 0 = ignore wrong extras; presets in the UI: "Strict (1.0)", "Lenient (0.5)", "No penalty (0)"). Single-answer questions stay binary (full or 0). No selection → 0. `is_correct` is `true` only for full credit. `score_percent = Σ awarded / Σ max_points × 100`. Unanswered/unconfigured questions behave as today (`is_correct = None`, excluded from the denominator only if they have no config entry, as today).
- `BoxResult` SHOULD expose the per-question awarded points (and max points) in addition to `is_correct`; `GradeResult` SHOULD expose total awarded points; `score_percent` MUST be derived from points. The new fields MUST be reflected in `Grades.xlsx`/results payload and in the results viewer (REQ-05).
- `is_correct` semantics MUST be clarified (e.g. `true` only for full credit) and documented.
- Config validation MUST give friendly 400 errors for invalid policies (the current `/grade/` already converts config errors to HTTP 400).
- Unit tests MUST cover: full, partial, zero, extra wrong selection, single-answer, missing config entry, and policy omitted.
**Docs:** `docs/configuration.md` and `TutorialPage.tsx` MUST document the new config option with an example.

### REQ-09 – Verify/repair detection of the app's own generated templates
**Goal:** Templates produced by `template_generator.py` (still flagged "experimental") must be reliably recognised by the grader after being printed, filled and scanned.
**Current state:** `template_generator.py` is carefully tuned to the `ImageProcessor` thresholds (`MINIMUM_LINE_GAP`, `LINE_MAX_THICKNESS`, corner registration marks to stabilise `_deskew`, tick marks, separator line). `test_template_generator.py` exercises it on synthetic images; detection on real printed+scanned/photographed generated sheets is not verified. The checked-in reference templates are `templates/20` and `templates/30` (`.docx`).
**Requirements**
- MUST define a test matrix of scenarios: every supported combination of question count (5–30, at least the boundaries and typical values) × choices (2–6); blank vs. partially/fully filled; light and heavy marks; stray marks/noise; slight rotation and perspective/photo-style distortion; different scan resolutions/contrast; both digital rendering and real print-scan samples (see REQ-15 for fixtures).
- MUST fix any detection failure in either the generator or the `ImageProcessor` without regressing the existing reference-template behaviour (the `templates/20|30` baselines and existing tests are the regression guard).
- MUST verify the template→config→grade round trip (generated `config.json` + generated sheet marked programmatically → expected grade).
- SHOULD remove the "experimental" label (`TemplateGenerator.tsx`, docs) only when the matrix passes.
- MUST stay consistent with REQ-08 (multi-page templates change the generator).
**Acceptance:** the scenario matrix is automated (parametrised tests) and green; each fixed bug has a regression test.

### REQ-10 – Suggested fill threshold (GO)
**Goal:** Help the user choose a fill threshold for a given set of tests when many candidates marked boxes lightly.
**Current state:** A single global threshold (`fill_threshold`, default 0.5, UI field in `UploadForm`) compared against `compute_fill_confidence` (Otsu black-pixel ratio on the box ROI padded by 15 %). Non-selected boxes frequently have confidence > 0 due to the box border or noise/accidental marks, so "empty" is **not** 0.
**Requirements**
- The suggestion mechanism MUST be advisory: it MUST NOT silently change the threshold used for grading; the user confirms/overrides it.
- It MUST operate on the confidence distribution of the whole batch (e.g. analyse the per-box confidences, which are already produced as `BoxResult.confidences`) and propose a value in the valid range (0..1) with a short explanation (e.g. distribution of "empty" vs "marked" clusters, expected number of selections per question).
- It MUST be robust to the baseline noise described above: the algorithm MUST model the empty-box baseline (border/noise) instead of assuming 0, and MUST NOT interfere with how a non-selected answer is currently identified (same `confidence > threshold` rule; the suggestion only proposes a different threshold value). Where the distribution is not clearly bimodal, it SHOULD report low confidence/no suggestion rather than a misleading number.
- **Decision (algorithm):** pooled-histogram analysis of all per-box confidences of the batch: estimate the empty-box baseline (dominant low mode, robust median + MAD), find the valley between the low and high modes (Otsu on the pooled values restricted above the baseline, validated with a k-means k=2 check); propose a value clamped to `[0.05, 0.95]`, rounded to 2 decimals. Report `confidence: high | low | none` – `low`/`none` when the distribution is not clearly bimodal or the batch is too small (e.g. < 50 boxes) – together with a short human-readable explanation. Also produce a **sensitivity table** (thresholds 0.2–0.8 step 0.1 → total selections, blank questions, multi-selection questions) so the user can judge manually.
- **Decision (UX):** no separate endpoint. The suggestion and the sensitivity table are computed in the grading job and shipped in `results.json` (`threshold_suggestion`) and shown in the results viewer (REQ-05) as advisory text with an "Use this threshold" action that returns to the upload form with the value pre-filled (the previously selected files and config stay in app state so the user can simply re-submit). The value in use is never changed automatically.
- MUST have unit tests on synthetic confidence distributions (clean, light-marking, noisy, ambiguous).

### REQ-08 – Multi-page answer sheets (up to 100 questions)
**Goal:** Support a test whose questions are spread across several scanned images (e.g. 100 questions on 4 pages) for **both** grading and template generation.
**Current state:** One image = one candidate = one grid. `ImageProcessor` finds one separator + one grid; the generator caps questions at `MAX_QUESTIONS = 30` and one Letter page. `service.py` grades each uploaded file independently and emits one row per file (`Candidate` = file name). Question numbering is implicit (row index starting at 1 on each image). There is no notion of candidate identity across files.
**Requirements**
- Limits: total questions **≤ 100**; choices per question **≤ 6** (A–F, unchanged). Question counts above 100 MUST be rejected (HTTP 400 + UI validation); update the constants/validators on both sides (`template_generator.MAX_QUESTIONS`, `TemplateGenerator.tsx`).
- **Template generation:** MUST produce a multi-page document (a single PDF with N pages) where every page holds a contiguous block of questions and **continues the numbering** (e.g. page 2 starts at 26 if 25 per page); each page MUST carry what the grader needs to recognise it (separator line, grid geometry, and a human-readable "Page X of N" label; a machine-readable marker is optional because grouping is by file name, see below). The zip's blank `config.json` MUST cover all questions and set `pages`. The plan MUST decide questions-per-page (the current geometry fits ≤ 30 per Letter page; 100 questions ⇒ ≥ 4 pages) and keep single-page output unchanged for ≤ 30 questions.
- **Grading:** MUST map images to (candidate, page) and aggregate all pages of a candidate into **one** result/grade.
  - **Decision (see §7 #3): file-naming convention.** Multi-page files are named `<candidate>_p<page>.<ext>` (case-insensitive, separator `_` or `-`, optional `page` word, e.g. `Ion Popescu_p1.jpg`, `A12-page3.png`); regex `^(?P<candidate>.+?)[_-](?:p|page)(?P<page>\d{1,3})\.(jpe?g|png|webp|bmp|tiff?)$`. `<candidate>` is the display name (sanitised per §0.5; grouping is case-insensitive/trimmed). The expected page count comes from an optional `pages` field in the config (written by the generator for multi-page templates; default 1). When `pages = 1`, file names are free-form and behave exactly as today (one file = one candidate). When `pages > 1`, every file MUST match the convention. A small optional on-sheet page marker MAY be added later as a cross-check, but is not required.
  - **Batch validation (the user MUST be notified).** Validation runs in two places: (1) client-side *before upload* (instant feedback under the drop zone: grouped by candidate, with a ✔/⚠ per candidate and a list of problems) and (2) server-side at `POST /grade/` (authoritative; the same rules). Problems: file name not matching the convention, missing page, duplicate page, page number > `pages`, extra/unknown pages, and detected question count different from the expected block. Behaviour: a candidate with any problem is **not graded** and is reported as *incomplete* (with the reason) – never graded silently as a partial sheet; valid candidates in the same batch are graded. The UI MUST show the issues before submission and require an explicit "Grade valid candidates only" confirmation when any exist (a batch where nothing is valid is blocked with an error); after grading, the issues are repeated prominently in the progress message, `failed_images`/a new `incomplete_candidates` list, `results.json` and the results viewer.
- `Grader`/`GradeResult` MUST support a global question offset per page so `per_question[].question` uses the global numbering matching the config. Backwards compatible: a single image without markers keeps the current 1..N behaviour.
- Job progress (`processed`/`total`) and `failed_images` semantics MUST stay meaningful (document whether they count images or candidates).
- Results file and viewer (REQ-05) MUST present one entry per candidate with all pages merged; debug images for every page MUST be kept and be linked to their page.
- Update `UploadForm`/guide so users know how to upload multi-page sets.
- **Depends on / interacts with:** REQ-09 (generated-template detection), REQ-11 (the same multi-image grouping idea for open answers), REQ-15 (multi-page fixtures).
**Acceptance:** a 100-question, 4-page generated template, marked programmatically in a test, is graded into a single candidate result with correct global numbering; negative tests for missing/duplicate/out-of-order pages.

### REQ-11 – AI scoring of free-text / open-question answers (GO; largest item)
**Goal:** Optionally score handwritten/printed open answers from scanned images using an AI agent, and combine them with the multiple-choice result of the same candidate.
**Current state:** Nothing exists. The app is stateless w.r.t. candidates, has no external-service integration, no secrets management beyond `ALLOWED_ORIGINS`, and no per-candidate multi-file model (see REQ-08).
**Requirements**
- Scope: for an open question, the answer may span **multiple scanned images**; the system MUST be able to associate all images belonging to one (candidate, question) and submit them together to the AI. Grouping uses the same file-naming approach and batch-validation/notification rules as REQ-08 (§7 #3): open-answer files are named `<candidate>_q<question>[_<part>].<ext>` (e.g. `Ion Popescu_q31_1.jpg`, `Ion Popescu_q31_2.jpg`; `part` orders the images, default 1); the same candidate name links them to that candidate's MC sheet(s). Missing/duplicate parts, unknown question numbers or files that cannot be matched are reported before upload and in the results; the affected open answer is marked *needs manual review* and is not scored.
- Input model: MUST define how the user supplies, before grading, per open question: the question text, the reference/ideal answer or rubric, and max score (config schema extension, e.g. an `open_questions` section in the config JSON, validated by Pydantic with length limits). Existing configs without it MUST behave as today.
- Output: for each open answer the system MUST return a **score in [0, 100]** (validated/clamped, numeric) and a **textual reasoning** explaining how the score was derived (and SHOULD return the transcribed text so the grader can audit it).
- A candidate may have **both** a multiple-choice sheet and open-answer images. The result MUST **aggregate** both parts into one clear, concise candidate result: MC grade, per-open-question score + reasoning, and a **combined final grade**. **Decision (§7 #6/#7):** weighting is user-configurable via an optional `weights` object in the config and matching UI fields (`{"multiple_choice": 0.5, "open": 0.5}`; normalised to sum 1; default 50/50 when both parts exist, 100/0 when there are no open questions); per-open-question `max_points` is also configurable and open scores are scaled to them. The Excel output and the results viewer (REQ-05) MUST present the combined result clearly.
- **Provider (decision, §7 #6): provider-agnostic.** Define an `AIProvider` interface (`score_open_answer(question, rubric, images, max_score) → {score, reasoning, transcription}`) with two adapters – **Anthropic** and **OpenAI** (vision-capable models) – plus a `none` provider and a mock for tests. The adapters SHOULD be thin wrappers over each vendor's HTTP API (`httpx`) or official SDK; the planner picks one and justifies it. A new provider MUST be addable without touching grading code. Configuration is **only via environment variables** (never in the repo, the frontend or the config JSON; placeholders documented in `docs/configuration.md`, a committed `server/.env.example` and `render.yaml` entries with `sync: false`, so the real values are entered in the Render dashboard):
  - `AGT_AI_PROVIDER` = `none` (default) | `anthropic` | `openai`
  - `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` (placeholders only: `your-anthropic-api-key-here`, `your-openai-api-key-here`)
  - `AGT_AI_MODEL` (placeholder default per provider, e.g. `<model-name>`; MUST NOT be hard-coded in logic), optional `AGT_AI_BASE_URL` (for OpenAI-compatible endpoints/proxies)
  - `AGT_AI_TIMEOUT_SECONDS`, `AGT_AI_MAX_RETRIES`, `AGT_AI_MAX_CONCURRENCY`, `AGT_AI_TEMPERATURE` (default low, e.g. 0), `AGT_AI_MAX_IMAGES_PER_ANSWER`, `AGT_AI_MAX_IMAGE_PIXELS` (downscale before sending to control cost)
  - Keys MUST never be logged, echoed in errors, or returned by any endpoint. A `GET /capabilities` endpoint returns only `{ai_enabled: bool, provider: "anthropic"|"openai"|null}` so the UI shows the open-question option only when the server is configured.
- The plan MUST still address: cost/latency and the effect on the Render free tier (long-running; reuse the async job + progress model in `service.py`), failure handling and retries with backoff (an AI failure for one answer MUST NOT fail the whole batch – mark as "needs manual review"), determinism/consistency (low temperature, fixed rubric prompt, structured JSON output validated with Pydantic), and testing without calling a real service (provider interface + mock in tests; no network in CI).
- **Prompt-injection safety (§0.5 untrusted input):** the student's handwriting/transcription is untrusted data; prompts MUST delimit it, instruct the model to ignore instructions inside it, require the structured output only, and the server MUST clamp/validate the score and truncate reasoning/transcription length.
- **Privacy/compliance:** student handwriting is personal data. The plan MUST state what data is sent to the third-party provider, require explicit user consent/notice in the UI (checkbox before the AI option can be used), avoid persisting data server-side beyond the job lifetime, and make the feature opt-in (disabled unless the server is configured with credentials **and** the user ticks the option). The AI score MUST be presented as a suggestion with the reasoning visible; human override SHOULD be possible in the viewer.
- **Depends on:** REQ-08 (multi-image grouping), REQ-05 (presentation), REQ-06 (scoring policy/aggregation conventions).

---

## 4. Engineering process, docs and automation

### REQ-12 – CI pipeline running server and frontend tests ✅ DONE
**Status: DONE** – implemented in `.github/workflows/ci.yml` (jobs `server`, `frontend` and the aggregate `ci` check); `deploy-pages.yml` now runs lint and tests before building; docs updated in `docs/development.md` and `docs/contributing.md`. `httpx2` was added to `server/requirements-dev.txt` because Starlette ≥ 1.x's `TestClient` requires it (moved to `requirements-dev.txt` by REQ-02). **Remaining manual step:** mark `ci` and `naming / check` as required status checks in the branch protection settings of `main`.
**Goal:** Tests run automatically for every PR and for every change merged to `main`.
**Current state:** No test workflow exists (only `deploy-pages.yml` and `naming.yml`). Backend tests: `cd server && pytest -v`. Frontend: `cd frontend && npm ci && npm run lint && npm run build && npm test`.
**Requirements**
- MUST add a workflow (e.g. `.github/workflows/ci.yml`) triggered on `pull_request` and on `push` to `main` with two jobs: **server** (Python 3.11 to match the Dockerfile; install requirements incl. OpenCV system libs if needed; run `pytest`) and **frontend** (Node version consistent with `deploy-pages.yml`; `npm ci`, lint, type-check/build, `vitest run`).
- MUST NOT run the opt-in `manual_dataset` tests by default; SHOULD run the committed regression suite from REQ-15.
- SHOULD cache pip/npm, use path filters or a single required status check pattern that does not leave PRs "pending" when a path filter skips a job, and set the workflow(s) as required checks in branch protection (manual repo-settings step – document it).
- SHOULD make `deploy-pages.yml` depend on green tests (or at least not deploy a broken build); SHOULD upload test artifacts on failure.
- Workflow names/branches MUST stay compatible with the naming rules (`naming.yml` is separate and must keep working).
- `docs/contributing.md` and `docs/development.md` MUST be updated to describe running the same checks locally.
**Acceptance:** a PR shows both jobs; a deliberately failing test turns the check red.

### REQ-13 – Tidy and align README files
**Goal:** Clear, concise, well-organised READMEs for all audiences (developer, user, repo visitor) without losing information.
**Current state:** `README.md` (root, feature list + doc index), `server/README.md`, `frontend/README.md`, and `docs/*.md` (installation, development, usage, configuration, deployment, contributing). Some content is stale or thin (e.g. `docs/usage.md` still describes upload + immediate download and doesn't mention the blank-template generator, fill threshold or progress flow; `docs/configuration.md` is a single paragraph; `server/README.md` claims `pytest` "no external assets" etc.).
**Requirements**
- MUST preserve existing information, reorganise it by audience (what it is / quick start / user guide / developer guide / deployment / contributing), and remove duplication between root/server/frontend READMEs and `docs/`.
- MUST be aligned with the **latest** state of the repo at the time of the change: blank-template generator, async job flow with progress, configurable fill threshold, results format, CI (REQ-12), and every capability added by the other REQs (partial points, results viewer, multi-page, AI scoring, preview deployments…). Because of that, this item SHOULD be done **last** (or re-done/closed with a checklist at the end of each feature PR – "update docs" is already a cross-cutting rule, §0.5).
- MUST verify all relative links and shell commands in the docs still work.
- SHOULD decide whether `docs/requirements.md` (this file) is linked from the README or kept as an internal planning document.

### REQ-14 – Research: PR "Preview" deployments
**Goal (research deliverable, not an implementation):** determine how to deploy a per-PR preview so the owner and reviewers can test a PR without checking it out.
**Current state:** Frontend is on GitHub Pages (a single site per repo, deployed only from `main` and only when `frontend/**` changes; `VITE_API_BASE_URL` points at one Render backend). Backend is a single Render free-tier Docker service (`render.yaml`, `ALLOWED_ORIGINS` env var; cold starts). The frontend uses `BrowserRouter`-style routing with a `404.html` fallback, which affects sub-path hosting.
**Requirements**
- MUST produce a written comparison (in the PR/issue or a short doc) of viable options for **both** tiers, covering: Render PR Previews (preview environments from `render.yaml`, cost on free plan), Cloudflare Pages / Netlify / Vercel / Azure Static Web Apps previews for the frontend, GitHub Pages sub-path-per-PR workaround, and container-based alternatives (Fly.io, Railway, etc.) for the backend.
- MUST address the specifics of this project: the frontend needs the preview backend URL at **build time** (`VITE_API_BASE_URL`), the backend needs the preview frontend origin in `ALLOWED_ORIGINS` (CORS), SPA routing/base path, secrets exposure for **fork PRs**, cleanup when the PR closes, cost/limits, cold-start behaviour, and the dependency on the AI provider key if REQ-11 lands (preview must not leak or burn production credentials).
- MUST end with a recommendation and an outline (not full implementation) of the workflow/config changes required, plus effort estimate. Implementation is a separate follow-up item.

### REQ-15 – Automated regression tests with ≥ 25 real scanned images
**Status: IMPLEMENTED for the multiple-choice dataset** – 50 anonymised scans (10 per version V1–V5) with ground-truth manifest and answer keys in `server/tests/fixtures/real_scans/`, tests in `server/tests/test_real_scans.py` (grid 30×4, per-box selections, per-question correctness, final grade, HTTP end-to-end). Still open: generated-template and degraded-image edge cases, multi-page sets (REQ-08).
**Goal:** A repeatable regression suite exercising the full grading pipeline on **at least 25 scanned images**, run automatically (REQ-12).
**Current state:** Tests use synthetic images; real scans are deliberately **not** committed ("privacy/size", see `server/README.md`); `test_manual_dataset.py` is opt-in via `AGT_MANUAL_DATASET_DIR` and only checks detection completeness against a dummy config (it also uses a bare `from grader import Grader`, relying on `conftest.py` path hacks).
**Prerequisite (input from the developer):** the developer has provided an already-anonymised dataset at `C:\Users\r_bor\Downloads\Multiple choice solved` (outside the repo): `All/` with 115 JPGs (38.6 MB, ≈ 340 KB each) and `V1/`…`V5/` with 22–24 JPGs each, which together are the same 115 files split by exam version (file names are candidate numbers, 101–259). **No ground truth (expected answers / answer key per version) was found in that folder.** Before the regression assertions are implemented, the developer MUST provide, per version V1–V5, the answer-key config and the expected selected answers and/or expected grade per image (manifest). The agent MUST NOT invent, guess or auto-derive the expected results from the grader's own output, and MUST stop and ask if they are missing, incomplete or ambiguous (e.g. an image without an expected result). Until then the dataset can be used for detection-only checks (grid found, expected row/column counts) and as input for the degraded-image edge cases below. Manifest format/layout is to be agreed at the start of the work (suggested: `manifest.json` next to the images mapping file → `{version, expected_answers, expected_grade}`).

**Requirements**
- MUST provide ≥ 25 images with **ground truth** (expected selected answers per question and/or expected grade per image, stored alongside, e.g. a JSON/CSV manifest) and assert the grader's output against it (selections, correctness, final score, detected rows/columns), not just detection.
- The dataset MUST cover the variability that matters: different question/choice counts (including generated templates, REQ-09), rotations/skew, lighting, blank/partial/fully-filled sheets, multi-answer questions, noisy marks, and (once REQ-08 lands) multi-page sets. The suite SHOULD record a baseline so future detection/threshold changes show diffs.
- **Privacy/size (decision, §7 #5):** the developer-provided images are already anonymised. Commit a **curated subset of ≥ 30 images** (cover all five versions, lighter/heavier marks, multi-answer, skewed/noisy sheets; ≈ 10–12 MB total; re-compress losslessly or at high JPEG quality only if needed) under `server/tests/fixtures/real_scans/` with their manifest, **without Git LFS** (keeps CI checkout simple; revisit if the folder grows beyond ~25 MB). Before committing, re-verify that no personal data (names, IDs, faces, handwriting that identifies a person) is visible and strip EXIF metadata. The full 115-image set stays outside the repo and is run opt-in via `AGT_MANUAL_DATASET_DIR` (existing `manual_dataset` marker). **Supplementary images (explicitly welcome for edge cases):** (a) sheets produced by the app's own generator (REQ-09) marked programmatically, and (b) programmatically degraded variants of both generated and real images (rotation ±1–10°, perspective/photo warp, blur, Gaussian/salt-and-pepper noise, low contrast/uneven lighting, JPEG compression, low resolution, cropped margins, stray marks). Generated/degraded images MAY supplement but never replace the developer-provided set, and degraded variants SHOULD be generated at test time from a seed (deterministic) rather than committed. `server/README.md`'s "no real scans committed" statement MUST be updated accordingly.
- MUST run via plain `pytest` in CI in reasonable time (set a budget; mark slow ones if needed) and report per-image failures clearly (parametrised test ids = image names).
- SHOULD be extended to cover the HTTP flow end to end (`/grade/` → `/progress` → `/result`, ZIP content assertions) using FastAPI's `TestClient`.
- Fix the import inconsistency (`app.x` vs bare `x`) only if needed by the new tests; otherwise leave as is.

---

## 5. Known technical debt that affects several items (not separate requirements)

1. **Shared `./debug_results` directory and filename-keyed debug images** (`image_processor.py`, `service.py`): concurrent jobs, or equal filenames within a batch, overwrite/delete each other's debug images. Becomes more visible with REQ-05, REQ-08, REQ-11; the plan SHOULD make debug output job-scoped (e.g. per-job temp dir or in-memory bytes) when touching this code.
2. **In-memory jobs, one-shot results**: jobs vanish on restart/after the first download; Render free tier restarts/cold starts. Relevant to REQ-05 (viewer needs data after download), REQ-11 (long jobs).
3. **Import style mix** (`from app.x` vs `from x`) requires `conftest.py` `sys.path` hacks.
4. **Exact-match correctness** and global threshold (see REQ-06, REQ-10).
5. **Hard-coded limits duplicated** between backend and frontend (`MIN/MAX_QUESTIONS`, `MIN/MAX_CHOICES`) – changes in REQ-08 must update both.

## 6. Suggested sequencing (informational – the planner may reorder)

1. Foundations: **REQ-12** (CI) → **REQ-15** (regression suite, using whatever exists today) → **REQ-01**, **REQ-02** (dependency work, protected by the suite).
2. Quick wins: **REQ-04** (frontend-only wiring + font decision), **REQ-03** (drop zones).
3. Engine: **REQ-09** → **REQ-08** → **REQ-06** → **REQ-10** (each with new regression fixtures).
4. Presentation: **REQ-05** (design the results payload once, with REQ-06/REQ-08 fields already in mind).
5. Optional/large: **REQ-11** (after REQ-08 and REQ-05), **REQ-14** (research can run any time; informs CI/CD).
6. Wrap-up: **REQ-13** (README/doc alignment, after the features it must describe).

## 7. Decisions (previously "Open decisions") – all resolved by the owner

| # | Decision | Relevant REQs |
| --- | --- | --- |
| 1 | **GO** for all "maybe" items: partial points, threshold suggestion, AI scoring. | 06, 10, 11 |
| 2 | Results data source: a versioned `results.json` added to the result ZIP (no Excel parsing, no API change); cross-tab storage in **IndexedDB** with in-memory fallback. | 05 |
| 3 | Grouping by **file-naming convention** (`<candidate>_p<page>.<ext>`, `<candidate>_q<question>[_<part>].<ext>`); the batch is validated client-side before upload and server-side again; invalid candidates are not graded and the user is notified explicitly (and must confirm to grade only the valid ones). | 08, 11 |
| 4 | **Unicode-capable** title rendering (Pillow + bundled TTF), permissive input with sanitisation (NFC, strip control/bidi/zero-width chars, max 60 chars), fit-to-width. | 04 |
| 5 | Fixtures: commit a curated, anonymised subset (≥ 30 images, no Git LFS) from the developer's dataset; full set opt-in via `AGT_MANUAL_DATASET_DIR`; generated + deterministic degraded images for edge cases. **Ground truth is still missing and must be supplied** (REQ-15 prerequisite). | 15 |
| 6 | AI: provider-agnostic interface with Anthropic and OpenAI adapters, configured only by environment variables (placeholders in `.env.example`/`render.yaml`, real key stored on Render), opt-in with UI consent, user-configurable MC/open weights. | 11 |
| 7 | Partial credit: `clamp((hits − wrong_penalty × wrong) / \|C\|, 0, 1)`, **user-configurable** mode, penalty and points via config and UI; default stays all-or-nothing. | 06 |

### Remaining inputs needed from the owner
- Answer keys + expected results for the dataset (REQ-15); until then only detection-level checks are possible.
- The real Anthropic/OpenAI key and model name, entered as Render environment variables (never committed).
