# Source-linked Notes and narrated live lessons

This implementation adds structured Notes and a separate live lesson format to the existing React/Django application. The authored examples run with generation disabled. Original sources and legacy Manim lessons remain available.

The implementation branch is `codex/tldr-implementation`, based on `4a45ec20f2b3138e320650e104211a604c4d98df`. Its managed checkout is `C:\Users\Achita\.codex\worktrees\tldr-implementation\tldr`. The committed UI update `55a5d75` from `codex/visual-study-tutor` is merged here, including its course outline, Video/Notes modes, light/dark theme, and persistent tutor chats. The original checkout was not edited.

## Run the isolated examples

The prepared database and media are in `artifacts/live-data`. The local UI uses **5174** and the API uses **8766**. The original instance uses different ports.

From this worktree in PowerShell:

```powershell
.\scripts\start-live.ps1 -Python 'C:\Users\Achita\Documents\ChatGPT\tldr\backend\.venv\Scripts\python.exe'
```

The reused Python executable supplies dependencies; Django loads application code from this worktree. Alternatively, run the existing setup script here and omit `-Python`. The launcher checks its prerequisites, migrates only `artifacts/live-data`, and starts hidden API, worker, and Vite processes. It refuses occupied ports. Ctrl+C stops only its own process trees. `-CheckOnly` checks paths without starting services.

Open [the study reader](http://127.0.0.1:5174/?reader=1&course=8). Select **ECE224 — setup and hold, one complete example**, then **Live lesson**. For calculus, choose the Calculus course and **Calculus — a secant approaching the derivative**. Practice is off by default. The extra **Timing — optional practice verification** lesson exercises the optional checkpoint controls.

In this prepared copy, timing is lesson 9/revision 13, calculus is lesson 10/revision 14, and the practice fixture is lesson 11/revision 15. IDs in another database will differ.

## Recreate the local data

Use an empty, separate target. The preparation script copies media and makes a consistent SQLite backup; it excludes provider configuration and refuses to overwrite an existing workspace.

```powershell
$py = 'C:\Users\Achita\Documents\ChatGPT\tldr\backend\.venv\Scripts\python.exe'
& $py scripts/prepare_live_workspace.py --source-data 'C:\Users\Achita\Documents\ChatGPT\tldr\backend\tldr_backend\local_data' --target-data artifacts/live-data
$env:TLDR_DATA_DIR = (Resolve-Path artifacts/live-data).Path
Push-Location backend/tldr_backend
& $py manage.py migrate --noinput
& $py manage.py install_live_examples
& $py manage.py study_worker --once
Pop-Location
```

The installer requires the supplied ECE224 PDF and derivative webpage. It identifies the PDF by digest and the calculus source by its existing title. It does not fabricate missing sources. It now prepares pending evidence snapshots and returns `needs_human_review` with `job_id:null` until an actual person reviews them. Historical compiled examples remain playable. After review, compile through the Script editor and run the worker. Repeating installation reuses unchanged content; it never fabricates a human approval. Failed obsolete jobs remain visible as history.

## Use Notes and live lessons

**Notes:** select a source, inspect its structured content, compare the original, or extract an unsaved proposal. Corrections create child revisions. Accepting a revision updates a separate FTS projection; raw source quotes remain separate. Paragraph editing exposes both text and inline equation identities. The TeX download includes local figure crops and a review report. A rejected stale save must be reloaded before retrying.

**Playback:** narration time drives the diagram. Seek, replay, speed, captions, transcript, fullscreen, and recovery controls use the saved bundle. Exploration preserves the paused audio time. During a transition, its separately labelled stable state may use a nearby time inside the same segment. Resume discards overrides before starting audio; seeking also discards them.

**Bindings:** Notes, their larger visual view, the player, and export use the same TypeScript evaluator and SVG components. Notes controls are independent of playback. “Go to explanation” appears only for an explicit content-revision/block/segment binding. Restoring a Notes example resets its controls and model values.

**Practice:** the optional checkpoint masks designated visual answers, captions, and transcript until reveal or continuation. Hint, response, reveal, and skip actions persist. The server records reasoning without inferring mastery. Reveal displays the authored answer. A checkpoint does not retrigger on ordinary seek/replay in the same player session.

**Tutor:** attaching a moment pauses playback and includes revision, canonical time, scene, selected object IDs, and actual permitted overrides. The server reconstructs model results and exact source identities, rejects foreign/stale references, and distinguishes original quotes from accepted transcriptions. Generation remains subject to the existing provider settings. New answers bind their source dependencies before generation and recheck them before persistence; matching citations are not semantic proof. Chat can download a local review package, with independent factual review explicitly pending.

**Evidence review:** the Script editor connects claims to exact source blocks/equations, records assumptions and prerequisites, and runs typed numerical and equation-identity checks. A separate human decision must approve the current snapshot before any new compilation. Unsaved changes, stale sources, failed assertions or contradictions block publication. See [EVIDENCE-REVIEW.md](EVIDENCE-REVIEW.md) for the workflow, versioned prompts and limits. Review-package downloads are local only; no additional Gemini review call has been enabled.

**Export:** use Export video and keep the worker running. Activity offers a download when complete. Build the frontend first. Headless Chrome captures fixed 1/30-second evaluator states with external resources blocked, then FFmpeg combines them with saved narration and captions. Practice waits and exploratory values are excluded.

## Artifacts

All generated/private artifacts are ignored by Git:

| Location | Contents |
| --- | --- |
| `artifacts/live-data/reference-examples/` | Authored definitions, installation IDs, canonical Notes TeX ZIPs |
| `artifacts/live-data/media/live/<lesson>/<hash>/` | Saved WAV narration, transcript, VTT captions, manifest |
| `artifacts/live-data/media/live_exports/<revision>/<hash>/` | MP4, completion hash/metadata, fixed-time state evidence, representative PNG frames |
| `artifacts/browser-verification/` | Full playback, exploration, binding, and clock measurements |
| `artifacts/practice-verification/` | Optional-practice and persistence checks |
| `artifacts/live-data/preservation-baseline.json` | Initial row counts, database-backup hash, original media hashes |
| `artifacts/live-data/preservation-rows-final.json` | Read-only comparison of current original rows against the migrated copy |
| `artifacts/export-cancellation.json` | Owned-process and partial-movie cancellation result |

The row comparison is a final comparison against the unchanged original database, not a reconstructed pre-migration row snapshot. The baseline retains the initial backup hash and counts. Course ZIP export includes content revisions, source lineage, drafts, sessions, attempts, live bundles, and completed videos.

## Formats and extension points

See [LIVE-CONTRACT.md](LIVE-CONTRACT.md) for the API/schema contract and [model-fixtures.json](model-fixtures.json) for shared Python/TypeScript expectations.

- `study/content.py` validates canonical documents, identities, provenance, search projection, and TeX export.
- `study/preservation_models.py` and ingestion code stage extraction before publishing a version. A changed extraction receives a sibling Source ID with a predecessor link; retry clients must consume `job.result.source_id`. Prior source/page/region identities remain intact. Legacy extraction methods stay visibly unknown.
- `study/live.py` validates plans, source/claim/equation bindings, models, narration, caches, and tutor context. Version-2 plans belong to the new format; legacy version-1 semantics remain unchanged.
- `study/live_views.py` manages optimistic drafts and persistent study actions. Script or dependency edits invalidate the affected review flags. Explicit approval is a separate save.
- `src/study/model.ts` and `StudyDiagram.tsx` define trusted visual behavior. Add a model only with a closed Python validator, a matching TypeScript evaluator, bounded controls, fixtures, and reviewed diagrams.
- `study/live_export.py` and `scripts/export-live.mjs` publish canonical videos. A cache hit checks both hashes and stream metadata. Cancellation cleans the current partial movie and preserves completed exports.

The timing model uses integer picoseconds, displayed exactly in nanoseconds. It tests `[edge-setup, edge+hold]` against the valid interval. Equality passes. The original course inequality remains separately transcribed: this interval example is a derived simplification, not a full bus-delay or electrical simulator. The quadratic scene uses the analytical secant `2ax + ah + b` and derivative `2ax + b`; zero or subminimum `h` is rejected.

## Bounded generation

The new generation endpoint proposes a reviewed-evidence plan, then a pending script/storyboard using one registered model family. It makes no automatic provider fallback and never silently accepts a generated draft. Selected content must belong to the course, be accepted, fit the bounded payload, and have no unresolved critical issues.

`POST /api/lessons/<id>/live-generate/` accepts exactly:

```json
{"goal":"Explain interval containment","content_revision_ids":[1,2],"model_kind":"timing_interval"}
```

The existing provider must already be configured and permitted. The job result contains a pending definition, proposed evidence map, prompt/request hashes and coverage information. Review it in the Script editor, save its evidence snapshot and record an actual human decision, then compile through the same path as authored examples. The endpoint returns 503 while generation is unavailable. For lessons with a persisted study_scope, it instead returns 409 before contacting a provider because the whole-revision API cannot express block-level boundaries. The normal Lessons UI now exposes selected-page legacy video proposals, with explicit provider consent and a separate storyboard review/render step; local live authoring and compilation remain available.

This release bounds generation to manually selected accepted evidence and two model families. Automatic broad-course prerequisite discovery, automatic reconciliation of textbook disagreements, more scene families, and long generated lessons remain future work. Mocked provider tests establish the contract; they do not establish generated teaching quality.

## Verification and limits

See [LIVE-VERIFICATION.md](LIVE-VERIFICATION.md) for actual results and exact commands. The local authored pipeline, original-source transcription, deterministic models, publication, playback, practice, and exports have been exercised. Independent review approved the implementation with follow-ups.

Human listening, learning efficacy, real provider quality, and operating-system background-tab recovery are not established. The manifest records human listening as pending. No model training, public hosting, Brightspace ingestion, universal simulator, push, or publication is included. The committed Cinema/Margin UI coexists with the Study reader; switching workspaces pauses hidden playback and preserves reader and chat state. Future UI changes require another integration.

## Consolidated navigation and portrait Shorts

The study reader now appears under Notes and Lessons. The existing live lesson format and landscape exporter remain supported. Course Shorts use a separate immutable revision format and portrait compiler; see [Shorts](SHORTS.md).


## Selecting material and reading math Notes

Notes and Lessons share a source plus document, selected-page, or named chapter
range. Sidebar page clicks choose the exact saved page ID. The lesson picker
shows videos linked to this material, including existing explicit citations or
live content bindings; **All course lessons** exposes the complete library.
Generation creates separate lessons instead of replacing a course-level video.
**New blank lesson** remains a separate local authoring action.

Notes prefer an accepted revision covering the selection and display explicit
coverage counts. Missing pages show their original extraction and saved page
images. In particular, the Mathematics LaTeX sample has no accepted revision;
its existing derivative/fraction/matrix equations are now safely rendered from
the original source. Displaying them does not accept a transcription or verify
their mathematical truth. Pending corrections stay pending. Scoped edits retain
the full canonical revision, and page navigation asks before discarding edits.

Choose **Generate video** for the visible selection. The configured provider
must be ready, and the selected excerpts are sent only after explicit consent.
Current standalone legacy targets are 10, 15 or 20 minutes; those are requested
durations, not a promise of complete coverage or a reason to pad narration.
A provider returns a draft storyboard; review it before rendering. Short authored
live examples and portrait Shorts keep their existing separate pipelines.

The isolated launcher now loads an existing local configuration through the
literal allowlisted parser. Pass `-ConfigurationFile` when using the original
checkout's settings; it forces the isolated database/media directory and port
after importing configuration. It never copies or logs credentials or fills in
billing/data-use acknowledgements. For this installation:

```powershell
.\scripts\start-live.ps1 -Python 'C:\Users\Achita\Documents\ChatGPT\tldr\backend\.venv\Scripts\python.exe' -ConfigurationFile 'C:\Users\Achita\Documents\ChatGPT\tldr\.env.local'
```

After restarting, `/api/status/` reports generation enabled with the existing
Gemini configuration, a healthy worker and a ready renderer. A model metadata
request succeeded; no real lesson proposal or provider-quality trial was made.
The generation panel and Activity show actual configuration or quota failures.
See [API](API.md) for immutable scope and payload limits.
