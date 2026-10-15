# Live study verification — 15 October 2026

Implementation: `codex/tldr-implementation`, based on `4a45ec20f2b3138e320650e104211a604c4d98df`. All application changes and generated examples are in the separate managed worktree. The original UI checkout was not edited. The implementation is preserved in local commit `6998df2`; the subsequent UI integration merges `55a5d75`. No push or publication was made.

## Evidence workflow verification

The subsequent accuracy layer passed **168 backend tests**, **67 frontend tests**, lint, production build, Django system checks and migration dry-run. A fresh independent reviewer passed 28 focused evidence/answer tests and found no blocking issue. Two minor report labels from that review were corrected. Additive migration 0010 was applied only to the backed-up isolated database.

`node frontend/tldr-frontend/scripts/verify-evidence-browser.mjs` passed against the actual local API in Chrome: wrong 9 ns endpoint rejected against 8 ns, compilation/cache reuse blocked without approval, stale evidence saves rejected, guided source controls and unsaved script blocking, local package download with no external review requests or approvals, and desktop/mobile reports without horizontal overflow. The test restores the original pending map after exercising failures. Evidence: `artifacts/evidence-verification/results.json`, review-package JSON and report PNGs.

`artifacts/evidence-verification/preservation.json` confirms all **14 published revision rows retained identical column values** across migration/preparation, and the real isolated database contains **zero human review records**. All 280 original/copied media hashes still match. Synthetic approvals in unit tests are test fixtures, not actual content reviews. The installer leaves new compilation pending a real human decision.

An actual course ZIP download also passed all CRC checks and included the new `evidence-review.json` audit history, pending snapshots and zero human reviews. Evidence: `artifacts/evidence-verification/course-export.json`. The previous course ZIP and videos remain intact.

The 19 evidence tests cover absent approval, provider self-approval rejection, immutable decisions, later rejection, stale and foreign identities, source/review changes before cache and during compilation, equality boundaries, wrong units, quadratic analytical results, minus/inequality changes, graph cycles/contradictions, prerequisite coverage, local package bounds, historical revision readability and installer behavior. Nine answer/prompt tests cover source changes before/during generation, course/region identity, package size, prompt hashes, no added provider calls and the labelled-report evaluator. These are provider-disabled or mocked checks; no semantic LLM accuracy measurement or real human approval was performed.

Automatic approval review rejected adding an additional Gemini review call without explicit permission for its course-data payload. The implementation instead prepares local review packages and performs no additional external transmission. The optional automated semantic review remains pending that permission. See [EVIDENCE-REVIEW.md](EVIDENCE-REVIEW.md).

## UI integration verification

After merging `55a5d75` (course outline, persistent chats, Video/Notes workspaces and theme), the full backend suite passed **140 tests**. Frontend tests passed **67 tests**, including the incoming UI tests and a regression for complete live context serialization. Lint and the production build passed. The existing nonblocking large-chunk warning remains.

`node frontend/tldr-frontend/scripts/verify-ui-merge.mjs` passed in Chrome: direct reader URLs, hidden-player pause, preserved playback position and inner tab, chat draft/back navigation, sidebar toggles, live attachment, legacy/live lesson filtering, course isolation, and layouts at 1600/1024/390 pixels without page overflow. Light desktop and dark mobile screenshots were inspected. Evidence: `artifacts/ui-merge-verification/results.json` and adjacent PNGs.

The real tutor browser test passed again after the merge: the server accepted versioned exploration overrides and canonical time; fullscreen and unavailable-audio recovery passed. The merge retains an explicit API field allowlist rather than sending display-only segment metadata. The reader now follows the incoming dark theme; canonical exports retain their standalone appearance.

The practice browser test also passed again, including real saved hint/attempt/reveal/skip actions, masking, position/preference reload, and no checkpoint retrigger. Independent review approved the merge with a nonblocking inherited follow-up: deleting a source can leave its region IDs attached to an existing chat draft; removing that context chip recovers sending. Pruning attachments across all chat sessions remains a follow-up.

The measurements and movie hashes below describe the authored milestone before this UI merge. Previous movies are preserved; a new export uses a new frontend build hash.

## Results

| Check | Observed result |
| --- | --- |
| Django full suite | **140 tests passed** in the final run |
| Django system check | No issues |
| Migration dry run | No model changes missing migrations |
| Existing authored timing model | **5 tests passed** |
| Frontend | **52 tests passed**, lint passed, production build passed |
| Full browser watch | Saved timing narration reached the end at 1× with zero questions and provider access disabled |
| Foreground clock comparison | 4,751 samples; maximum **26.612 ms**, p95 **9.416 ms** |
| Interaction | Exact 1 ps failure, invalid input, canonical restoration, seek, replay, speed, Notes controls and explicit scene navigation passed |
| Practice | Time-zero checkpoint, masking, hint, saved response, reveal, continue, skip, no seek retrigger, and saved position passed |
| Tutor/recovery | Actual exploration context accepted and persisted; fullscreen and unavailable-audio retry passed |
| Final movies | Both fully decoded; 1920×1080, 30 fps, audio present, expected frame counts |
| Preservation | 280 original media files and their copied counterparts retained their baseline hashes; no missing or changed original rows across nine compared tables |
| Repeat installation | Reused content and live revisions 13/14; no duplicate release |
| Cache reuse | Completed exports reused with validated artifacts; compiler corruption/rebuild and missing-source behavior covered by tests |
| Cancellation | Running export job 56 cancelled; owned processes stopped, no partial movie remained, previous completed exports survived |
| Late export failures | Regression test confirms cleanup after invalid metadata or cancellation after decode while preserving a previous completed movie |
| Actual course ZIP | 267 entries, 252,101,477 bytes; content history, lineage, study state, narration and MP4 entries present; every ZIP CRC passed |
| Independent review | Approve with follow-ups; no remaining implementation blocker reported |

The clock measurement compares `audio.currentTime` with the committed evaluator timestamp in foreground headless Chrome. It does not measure speaker latency, display scanout, or human perception. Chrome reported version `155.0.8059.41`. The full browser run preceded the final diagram-label adjustments; those adjustments were rebuilt, unit-tested, exported, decoded, and inspected afterward.

Build output contains a nonblocking large-chunk warning. Python test output warns that FFmpeg is absent from PATH; export uses the installed imageio FFmpeg executable and successfully decoded the actual videos.

## Final media

| Example | Revision | Duration | Frames | Maximum cue-to-frame difference | Compared model states |
| --- | --- | --- | --- | --- | --- |
| Setup and hold | 13 | 94.966667 s | 2,849 | 13.333 ms | 15 |
| Quadratic derivative | 14 | 50.566667 s | 1,517 | 15.000 ms | 8 |

Both differences are below one 30 fps frame. Every recorded state matched the Python evaluator, with no hidden practice answers or exploration overrides in the canonical export. Representative final frames were inspected after fixing a timing-label overlap and clarifying the calculus x-coordinate guide.

Artifacts relative to `artifacts/live-data/media/live_exports/`:

- Timing: `13/883a98318bace949bbee0e83a195805bbe774830807a7717a868f3e449a9eefd/lesson.mp4`; SHA-256 `5f61fd13b6772b712e984baf90260ee04e9247576a0be6375c05b9143e44d10f`.
- Calculus: `14/b6c2c89771db6ee424e7628cba49e49e0af6c516525f652f73144d831d487099/lesson.mp4`; SHA-256 `00cf909e30f48e6bad1d1829475eebac750e183ac5b5ca030daf86334207da00`.

Each export directory contains `complete.json`, `frame-evidence.json`, and representative PNGs under `frames/`. `artifacts/media-verification.json` records the final independent decode and state comparisons. Saved narration, captions, and approved scripts are described in [LIVE-STUDY.md](LIVE-STUDY.md).

## Preservation and source review

The initial backup recorded database counts, its backup hash, and original media hashes. The final read-only comparison checks common original columns by primary key against the unchanged original database; it is not a retroactive pre-migration row snapshot. It covered 5 courses, 14 sources, 226 pages, 11 regions, 11 legacy revisions, 9 study items, 2 conversations, 4 messages, and 4 lessons. New implementation records are reported separately.

The ECE224 PDF SHA-256 is `b795febff84591aff468b4b6c14a8e67e5829f1f8b645f7ffc2f19d599098687`. Original page images 22/26 remain available. Independent review compared the accepted transcription to those images and checked the timing and quadratic mathematics. Course bus inequalities and the derived interval example remain separately identified.

Evidence lives in `artifacts/live-data/preservation-baseline.json`, `preservation-rows-final.json`, `artifacts/export-cancellation.json`, and the browser/practice/tutor verification reports. Generated/private artifacts are Git-ignored.

The actual course download is `artifacts/course-8-export.zip`; its inspection report is `artifacts/course-export-verification.json`. Tutor verification saved a question with its validated exploration context. Answer job 64 paused at the existing provider-configuration gate, as expected in provider-disabled mode; no provider answer was evaluated.

## Reproduce checks

Run from the implementation worktree in PowerShell. These commands use the existing dependency runtime but this worktree's application code and an isolated data directory.

```powershell
$py = 'C:\Users\Achita\Documents\ChatGPT\tldr\backend\.venv\Scripts\python.exe'
$env:TLDR_DATA_DIR = Join-Path (Get-Location) 'artifacts/baseline-data'
Push-Location backend/tldr_backend
& $py manage.py check
& $py manage.py makemigrations --check --dry-run
& $py manage.py test study --verbosity 1
Pop-Location

Push-Location examples/showcase
& $py -m unittest test_timing_math
Pop-Location

Push-Location frontend/tldr-frontend
npm test
npm run lint
npm run build
Pop-Location
```

With the isolated example API on 8766 and frontend on 5174 (see the launcher in [LIVE-STUDY.md](LIVE-STUDY.md)):

```powershell
node frontend/tldr-frontend/scripts/verify-live-browser.mjs
& $py scripts/prepare_practice_fixture.py
node frontend/tldr-frontend/scripts/verify-practice-browser.mjs
node frontend/tldr-frontend/scripts/verify-tutor-browser.mjs
& $py scripts/verify_live_media.py
& $py scripts/prepare_live_workspace.py --verify-baseline artifacts/live-data/preservation-baseline.json
& $py scripts/verify_preserved_rows.py --original 'C:\Users\Achita\Documents\ChatGPT\tldr\backend\tldr_backend\local_data\study.sqlite3' --copy artifacts/live-data/study.sqlite3 --output artifacts/live-data/preservation-rows-final.json
git diff --check
```

Browser scripts expect this installed reference database's IDs. They exercise real study-session/practice/tutor persistence in the isolated copy. The tutor script requires generation to be disabled and does not establish provider-answer quality. Media verification expects completed exports for revisions 13/14. The cancellation and repeated-installation results came from actual worker/API runs; they are not simulated by the read-only media checker.

## Implemented scope and remaining gates

- **A:** Structured Notes, source comparison, canonical equations, optimistic edits, acceptance/history/search, TeX ZIPs, and preserving re-extraction are implemented. General OCR ambiguity still needs human review.
- **B:** Complete authored timing script, exact bounded model, saved Windows narration, measured segment cues, captions, and atomic bundle publication are implemented. Human listening remains pending.
- **C:** The integrated local study milestone works without providers, including exploration restoration, shared Notes examples, optional practice, and validated tutor context. OS background-tab recovery has not been tested.
- **D:** Canonical browser export, cache validation, cancellation, recovery paths, idempotent examples, and the derivative example are implemented. The committed Cinema/Margin UI at `55a5d75` has been integrated; future UI changes require another integration.
- **E:** The bounded reviewed-evidence generation API and mocked two-step proposal path use the same validators/compiler. Real provider trials and generated teaching-quality evaluation were not performed. Automatic broad-course prerequisite discovery and textbook-disagreement reconciliation remain unimplemented; current generation uses manually selected accepted evidence and two registered model families.

Human listening, learning efficacy, and real-provider quality are separate open gates. The evidence above supports the local authored pipeline; it does not establish those outcomes or universal source-to-lesson generation.
