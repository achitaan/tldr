# Chapter-to-playable-video verification

This record documents reproducible fresh-setup steps and automated end-to-end verification for TLDR's **chapter / slide range -> draft -> citation review -> render -> playback with captions** workflow on `main`.

## Fresh local setup

### Linux (Ubuntu / Debian)

1. Install local rendering system dependencies:
   ```bash
   sudo apt-get update
   sudo apt-get install -y ffmpeg espeak-ng libcairo2-dev libpango1.0-dev pkg-config fonts-liberation fonts-dejavu-core
   ```
2. Create the backend virtual environment and install backend + rendering dependencies:
   ```bash
   python3 -m venv backend/.venv
   backend/.venv/bin/pip install --upgrade pip
   backend/.venv/bin/pip install -r backend/requirements-render.txt
   ```
3. Install frontend dependencies and build the bundle (required before running Shorts export tests and offline MathJax SVG typesetting):
   ```bash
   cd frontend/tldr-frontend
   npm ci
   npm run build
   ```

### Windows (PowerShell)

Use the existing repository setup and verification scripts:
```powershell
.\scripts\setup.ps1 -WithRenderer
.\scripts\verify.ps1
```
`scripts/verify.ps1` builds the frontend before running `manage.py test study` so fresh clones have `frontend/tldr-frontend/dist/` in place. On Windows, narration uses `System.Speech` via `study/rendering/speak.ps1`; on POSIX systems, it automatically falls back to offline `espeak-ng` (or `espeak`) with measured per-sentence PCM timestamps.

## Reproducible verification commands

### 1. Frontend lint, unit tests, and build
```bash
cd frontend/tldr-frontend
npm run lint
npm test
npm run build
```

### 2. Backend checks, migration drift check, and test suite (isolated data)
```bash
TMPDATA=$(mktemp -d)
TLDR_DATA_DIR="$TMPDATA" backend/.venv/bin/python backend/tldr_backend/manage.py check
TLDR_DATA_DIR="$TMPDATA" backend/.venv/bin/python backend/tldr_backend/manage.py makemigrations --check --dry-run
TLDR_DATA_DIR="$TMPDATA" backend/.venv/bin/python backend/tldr_backend/manage.py test study --noinput
rm -rf "$TMPDATA"
```

### 3. Full fresh-setup chapter-to-playable-video E2E harness
```bash
backend/.venv/bin/python scripts/verify_chapter_video_e2e.py
```

By default, this script:
- Provisions a fresh temporary `TLDR_DATA_DIR` and runs `manage.py migrate --noinput` (leaving any saved courses, credentials, and media untouched).
- Starts isolated Django API (`127.0.0.1:8766`), `study_worker`, and Vite (`127.0.0.1:5174`) processes and terminates all process groups on exit.
- Uploads two multi-page synthetic PDFs (**Lecture 1: Synchronous Signals and Timing Margins**, 5 pages; **Lecture 2: Bus Arbitration**, 2 pages) via `POST /api/sources/` and ingests them with `pypdfium2`.
- Drives headless Chrome (`frontend/tldr-frontend/scripts/verify-chapter-video-e2e.mjs`) through:
  1. Selecting Lecture 1, `Chapter / page range`, Pages `3–4`, titled **Setup and Hold Windows**.
  2. Triggering draft generation where the first mocked attempt cites Page 1 (out of scope) -> verifying real backend rejection (`A citation did not match the retrieved source exactly.`), Step 2 error state, and inline **Retry generation** recovery.
  3. Reviewing draft Revision 1 citations in the UI (`Verified scope: all 2 citations come from Pages 3–4`) and clicking **Inspect page 3** -> returning to Lessons.
  4. Triggering video rendering where the first attempt injects a sanitized `RenderError` -> verifying Step 4 error state and inline **Retry render** recovery.
  5. Running a **real** Manim + MathJax SVG + local speech (`espeak-ng` / `System.Speech`) + FFmpeg render to completion.
  6. Playing the rendered `1280×720` MP4 in Chrome, verifying `captions.vtt` serves HTTP `200 text/vtt`, confirming live captions update across scenes and toggle cleanly, and auditing the MP4 independently with PyAV and `ffmpeg -v error -xerror -f null -`.
  7. Generating a second separate chapter lesson on Lecture 1 Pages `1–2` (**Clock Edge Foundations**) and verifying scope filtering, whole-lecture coexistence, and strict exclusion under Lecture 2.
  8. Checking responsive layout with zero horizontal/vertical document overflow at `1600×1000`, `1024×768`, and `390×844` and zero browser `pageerror`s.
- Saves `lesson.mp4`, `captions.vtt`, `transcript.txt`, `poster.jpg`, `manifest.json`, `report.json`, and screenshots under `artifacts/chapter-video-e2e/`.

### Optional authorized real-provider run

No external provider call is made unless explicitly authorized. To run the same E2E harness against a real configured Gemini project (with billing disabled and free-tier acknowledgements in place), set `GEMINI_API_KEY` and pass `--real-provider`:
```bash
backend/.venv/bin/python scripts/verify_chapter_video_e2e.py --real-provider
```
The harness refuses `--real-provider` if `GEMINI_API_KEY` is unset.

## Mocked vs. real boundary

| Area | Mode in default E2E run | What is verified |
| --- | --- | --- |
| Storyboard JSON proposal & one-shot failure injections | **Mocked** (isolated subprocess harness only; production `study/provider.py` untouched) | Deterministic out-of-scope proposal on attempt 1, valid scoped storyboard on retry, one-shot `RenderError` on render attempt 1 |
| Fresh DB migration, multipart PDF upload, `pypdfium2` ingestion | **Real** | 5-page Lecture 1 and 2-page Lecture 2 extracted with embedded text and PNG page images |
| Immutable `study_scope` enforcement & citation verification | **Real** | Provider prompt receives only selected page IDs; out-of-scope citations are rejected; persisted citations belong strictly to selected pages |
| Workflow progress bar & inline failure recovery UI | **Real** (headless Chrome) | Active selection, 5-step progress, Step 2/Step 4 alerts, **Retry generation**, **Retry render**, and citation inspection |
| Video, math equation, narration & caption rendering | **Real** | Manim + offline MathJax SVG + `espeak-ng` + FFmpeg `1280×720@30fps` H.264/AAC/`mov_text` MP4 + WebVTT |
| Browser playback, HTTP `/media/` range serving, caption sync | **Real** (headless Chrome + PyAV + FFmpeg) | `videoWidth=1280`, `videoHeight=720`, `currentTime` advances, `text/vtt` HTTP 200, live caption updates & toggle, 0 decode errors |
| Separate-lesson placement across lectures | **Real** | Distinct lesson IDs, chapter-range filtering, whole-lecture coexistence, zero leakage into Lecture 2 |
| Live Gemini storyboard generation quality & quota behavior | **Not run** (`GEMINI_API_KEY` unset) | Requires authorized credentials and `--real-provider` |
