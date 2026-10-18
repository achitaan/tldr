# Study scope, math Notes and generation verification

Date: 2026-10-18. Worktree: `codex/tldr-implementation`, starting at `3b502d5`.
The original UI checkout was left unchanged.

## Implemented behavior

Notes and Lessons share a document/lecture, slide/page range or named chapter
selection. New generated lessons persist an immutable source/page boundary and
coexist independently. The lesson picker filters by this boundary, original
citations or live block bindings; All course lessons retains access to the full
library. Blank local live authoring is separate from Generate video.

Notes select relevant accepted revisions, show page coverage and use safely
rendered original content when no accepted notes cover a page. Mathematics
source 24 has no accepted content revision: its four original equations now
render, including derivatives, a fraction and a matrix. No transcription was
automatically accepted and no scientific truth is inferred from typesetting.
Filtering never trims the canonical document during correction/save. Exact page
IDs are never interpreted as displayed slide numbers.

The new video panel sends only an explicitly confirmed selection to the configured
provider and creates a draft storyboard for review before rendering. Standalone
legacy duration targets remain 10/15/20 minutes. Selection/evidence bounds and
limitations are documented in API.md and LIVE-STUDY.md. Image-only pages without
citable text fail before queueing; scoped live generation through the old
whole-revision API fails before provider access. Manual live draft/compile paths
also enforce saved source and block boundaries.

## Verification

Backend, from `backend/tldr_backend`, using the existing project virtual
environment and isolated copied data:

```powershell
$env:TLDR_DATA_DIR = '<implementation worktree>\artifacts\study-scope-preservation\copied-data'
& $py manage.py check
& $py manage.py makemigrations --check --dry-run
& $py manage.py test --noinput
```

Final backend run: **226 tests passed**, 21.497 seconds. Django checks passed and
there was no migration drift. The test environment emitted the existing pydub
FFmpeg-on-PATH warning; the live service independently reports its configured
renderer, speech and FFmpeg ready. No new movie or real provider proposal was
produced for this change.

Frontend, from `frontend/tldr-frontend`:

```powershell
npm run lint
npm test
npm run build
node scripts/verify-study-scope.mjs
```

**85 tests passed**; lint passed; production build passed with the existing
large-chunk advisory. The new browser check passed four groups with no page
errors: original math rendering; selected-slide coverage and unavailable-provider
feedback; cancelled dirty-page navigation preserving corrections; and two separate
chapter proposals with exact page IDs, course-wide access and a 390px form.
All generation writes in that check were mocked. It sent no course data to a
provider and changed no actual lessons or content approvals.

Independent review identified and then approved fixes for scoped live-generation
leakage, dirty Original navigation and uncitable image-only proposals. The
additional exact-ID collision regression also passed. Seven native agent calls
were used, including backend coordination/implementation and review; runtime
model observations and token counters were unavailable, not zero.

## Preservation and runtime

Migration 0013 was applied to a consistent SQLite backup first, then the isolated
live database. Before/after hashes of the original columns and counts match for
5 courses, 15 sources, 227 pages, 14 legacy/live revisions, 3 content revisions,
3 Short revisions and 9 lessons. Existing lessons received empty scope metadata;
no historical lesson was relabelled. SQLite integrity checks passed. Evidence is
in `artifacts/study-scope-preservation/before.json` and `after.json`; the copied
database remains there. Reversing 0013 drops new scope metadata and needs a backup.

`prepare_live_workspace.py --verify-baseline artifacts/live-data/preservation-baseline.json`
checked **280 original/copied media hashes**, with no changed or missing files.
The isolated API/worker/frontend were restarted after migration.

The isolated launcher had not loaded the original checkout's existing provider
settings. `start-live.ps1 -ConfigurationFile <existing .env.local>` now imports
those settings with the literal allowlist parser, then overrides database/media
and port to the isolated values before migration or startup. No credentials
were copied or logged; existing acknowledgements were reused without modification.
There were no queued/running jobs before enabling the worker configuration.

After restart, `/api/status/` reports `generation_enabled: true`, no configuration
issues, no quota pause, a healthy worker and a ready Manim/speech/FFmpeg renderer.
A read-only model metadata GET returned HTTP 200 for the configured
`gemini-3.8-flash`; it sent no course material. This verifies model availability,
not a successful lesson-generation trial or output quality.

PowerShell checks passed for both script syntax trees, explicit config paths,
literal values containing shell-like text, rejection of unknown settings and
the isolated data override. An independent startup review approved the change.
The scoped browser regression was rerun after restart, with both enabled and
disabled provider statuses mocked and all generation writes mocked: all four
groups passed again with no browser errors.

The broader pre-existing Shorts/YouTube browser scripts stalled in the browser's
animation-frame stability wait during offscreen-control interaction (Chrome and
Edge). A focused mobile control check worked, but those full reruns did not
finish; prior reports must not be treated as fresh passes. Temporary driver
diagnostics were removed. No new Shorts media or upload behavior was changed.

Real provider lesson generation/quality, human listening, physical-device
behavior and a real YouTube upload remain unperformed checks.
