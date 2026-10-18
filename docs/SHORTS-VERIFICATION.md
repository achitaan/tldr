# Shorts implementation verification

Verified in the isolated `codex/tldr-implementation` worktree on 2026-10-17/18.
The original checkout remains untouched. No push, real provider proposal, Google
account connection or YouTube upload was performed.

## Code and data

- Full backend suite: 207 tests passed. Django checks passed; migration dry-run
  reported no changes. The full run includes Shorts corruption/background checks
  and OAuth callback log redaction.
- Frontend: 77 tests passed; ESLint passed without warnings; production build
  passed. Vite retains its existing large-chunk advisory.
- Preservation comparison: 280 original/media hashes checked; `changed=[]` and
  `copied_changed=[]`. Original checkout `git status --short` was empty.
- Course 8 ZIP: 284 entries, three Short revisions, twelve Short bundle assets
  and all three finished movies. Movie hashes and archive CRC passed; no connection
  secret fields or credential entries were found.
- Native independent code, mathematical/script and static-frame review approved
  after findings were fixed. Subsequent source-sidebar wiring and fractional-frame
  export correction received targeted root verification.

## Browser evidence

`frontend/tldr-frontend/scripts/verify-study-shorts.mjs` checks accepted Notes,
unsaved first edits, exact bound lesson revision/segment navigation, explicit
play, hidden-player pausing, natural advancement, citations opening Original,
chat draft preservation, a single sidebar scroll owner, responsive fixed bars
at 1600/1024/390 pixels, themes and full-explanation navigation.

`verify-short-watch.mjs` watches all three parts to their natural ends at 4x with
external requests blocked and records watched IDs separately from mastery.
Narration durations are 87.905, 85.165 and 89.705 seconds. `verify-short-frames.mjs`
checks fixed-time states and background seeks, including loop boundaries.

`verify-short-sync.mjs` observed two caption transitions during 20 seconds of
foreground Chrome playback at 1x: maximum discrepancy from the audio clock was
22.687 ms. This does not measure physical speaker latency or background-tab timing.
Reports and screenshots live in `artifacts/shorts-browser/` and
`artifacts/short-frame-checks/`.

## Production and remaining external checks

OAuth/upload mocks cover state expiry, channel changes, token refresh races,
resumable interruption, quota, cancellation, ambiguous completion, explicit
restart, completed-job recovery and required attribution. Shorts tests cover
stale reviews, changed source bytes, corrupt narration/export caches, missing
or disabled backgrounds, immutable revisions and speech reuse after shuffle.

The initial footage pool comprises three creator-authorized Creative Commons
parkour excerpts. Provenance, source metadata and hashes are retained locally;
see `SHORTS.md` for reproduction and setup.

Google Desktop OAuth configuration remains an external setup dependency.
Real-provider proposal quality, real upload, human listening, physical-device
readability and learning efficacy remain unperformed checks. Independent agent
review is recorded separately from human publication approval.

Lane used eight native calls including coordination, a failed launch and review.
Per-call token counters were unavailable; no zero-use or cost estimate is claimed.

## Completed portrait exports

- Revision 1, job 77: 2638 frames, 1080×1920 at 30 fps, narration 87.905 s, decoded audio 87.936 s. Full decode and 30 canonical checkpoints passed; maximum mean pixel difference 1.755/255. SHA-256 `932b24c0cffe677083697b4f3fcc45bc77c6d4cb459b08d05ddba6a661ff53e4`.
- Revision 2, job 79: 2555 frames, 1080×1920 at 30 fps, narration 85.165 s, decoded audio 85.184 s. Full decode and 31 canonical checkpoints passed; maximum mean pixel difference 2.074/255. SHA-256 `a7080f0f1e0293b2938eeac069a446537ff74377c951a25f881238d676679b8d`.
- Revision 3, job 78: 2692 frames, 1080×1920 at 30 fps, narration 89.705 s, decoded audio 89.728 s. Full decode and 30 canonical checkpoints passed; maximum mean pixel difference 2.261/255. SHA-256 `23ddd78cb2c4134ec72090ed86b0cdf4665dea67138132a61b0084954e142502`.

Movies and completion records are under `artifacts/live-data/media/short_exports/`.
Each movie retains exactly the expected ceiling frame count; the final frame
ends within one 30 fps interval of narration. Checkpoints independently agree
with Python's exact timing model and the frozen gameplay offset. A small FFmpeg
reproduction identified and corrected duration-cutoff frame loss before these
successful exports. Earlier failed/cancelled jobs remain in the local audit history.

The final natural-playback run records each part starting near zero and ending
at its full duration. Its harness reapplies 4x after each media metadata load;
the application uses normal-speed narration. The last part pauses rather than
automatically entering another series. Evidence is in `uninterrupted-watch.json`.

## Follow-up on 2026-10-18

- Full backend suite now passes 207 tests, including an unavailable-provider
  regression with environment credentials removed and the network constructor
  blocked. It returns 503 without creating a proposal job or starting a network call.
- Frontend 77 tests, lint and production build passed after the scoped theme and
  video-only swipe changes. The previous Vite chunk-size advisory remains.
- All three parts were watched continuously at **1x** from zero to their natural
  ends with external requests blocked. Positions/watched markers persisted and
  playback paused after part three. See `uninterrupted-watch-1x.json`.
- Saved narration has no saturated 16-bit samples. RMS levels are approximately
  -20.1 to -20.3 dBFS; the longest quiet interval at the -45 dBFS threshold is
  1.02 seconds. No human listening or pronunciation assessment is inferred.
- Chrome emulation at iPhone 13 and Pixel 7 dimensions checks taps, captions,
  mute, replay, hidden-player pausing and native touch swipes. The Notes primary
  action contrast is 10.93:1 in light mode and 8.42:1 in dark mode. This is a
  measured button check, not an accessibility-conformance claim.
- Repeated immediate post-swipe synthetic taps sometimes emitted pointer events
  without a browser click. The passing mobile checks exercise controls before
  gestures; this sequence still needs physical-device verification. Diagnostics
  are retained under `artifacts/shorts-browser/mobile-touch/`.
- Preservation recheck: 280 hashes; no changes in originals or copied baseline assets.

Real generation remains unavailable: the runtime has no provider key or required
project/data acknowledgements. Automatic approval also rejected a live proposal
POST because it could transmit course content if configuration changed. No live
trial was sent; the network-blocked fixture regression above provides the safe
unavailable-provider check. Google OAuth setup, real upload, human listening,
physical devices and learning efficacy remain separate checks.

### Final media and packaging result

All three portrait movies now pass independent full video/audio decoding,
1080×1920/30 fps/frame-count checks, SHA-256 checks and canonical checkpoint
comparisons. Revision 2 initially encountered Chrome media decoder error 3 while
other browser tests ran; its isolated retry completed. This is recorded as a
transient failure/retry, not a claimed decoder fix. Existing completed artifacts
were preserved.

The final course ZIP contains all three exact MP4 hashes, 284 entries and three
immutable Short revisions. Full archive CRC testing passed. Connection-secret
field/filename checks found none. Reports are `export-verification.json`,
`course-export.json`, `narration-quality.json`, `bundle-recheck.json` and
`uninterrupted-watch-1x.json` under `artifacts/shorts-browser/`.

Reproduce the final media checks from the implementation root after completing
exports and setting `TLDR_DATA_DIR` to `artifacts/live-data`:

```powershell
& $py scripts/verify_short_exports.py --jobs 77 79 78
& $py scripts/verify_short_course_export.py --course 8 --jobs 77 79 78
& $py scripts/verify_short_audio.py
```

Build the frontend before backend tests that exercise the local export runner.
Keep production builds and frame capture separate: rebuilding `dist` while a
capture/test reads it can invalidate its dependencies. The final checks used a
completed build. No new agent calls were launched for this bounded follow-up.

## YouTube-first upload workflow — 2026-10-18

The normal Shorts feed now opens an upload panel without opening the authoring
studio. It pins the selected immutable revision, displays channel/setup state,
and prepares the portrait movie internally when needed. The app preselects
Unlisted and sends it explicitly only after exact-video confirmation. Backend
omitted-privacy behavior remains Private. Download preparation is secondary.

New browser checks mock all YouTube and export writes. They exercise setup,
required human review, internal render preparation, browsing while preparing,
confirmation reset, upload/link handling, failed jobs, closed-panel late
responses, delayed upload A while rendering B, channel changes, paused hidden
preview media, and a 390px-wide form without page scrolling. The last browser
report and screenshots are under `artifacts/shorts-browser/youtube-first/`.

Commands run in `frontend/tldr-frontend`:

```powershell
npm test
npm run lint
npm run build
node scripts/verify-youtube-first.mjs
node scripts/verify-study-shorts.mjs
```

The 77 frontend tests passed; lint passed; the production build passed with its
existing large-chunk advisory. The existing study-browser regression passed its
five workflow groups. The YouTube backend suite passed all 27 tests with:

```powershell
$env:TLDR_DATA_DIR = '<implementation worktree>\artifacts\baseline-data'
# From backend/tldr_backend, using the existing project virtual environment:
& $py manage.py test study.tests_youtube --noinput
```

Independent review found a late-response race that could clear another
revision's preparation state. Operation guards fixed it; a delayed-response
browser regression verifies the fix. The reviewer approved the final production
change. Two native review calls were used for this request; token usage was not
exposed by the host.

Live status remains `configured:false, connected:false`. No Google authorization
or real upload was performed. Configure the Desktop OAuth client, connect the
channel, review the exact content, and confirm its upload to complete that
external check. Earlier media-decoding evidence remains unchanged; this UI change
did not alter the renderer, narration, exported movies or source originals.
