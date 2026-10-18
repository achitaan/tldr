# Shorts implementation verification

Verified in the isolated `codex/tldr-implementation` worktree on 2026-10-17/18.
The original checkout remains untouched. No push, real provider proposal, Google
account connection or YouTube upload was performed.

## Code and data

- Full backend suite: 206 tests passed. Django checks passed; migration dry-run
  reported no changes. The full run includes Shorts corruption/background checks
  and OAuth callback log redaction.
- Frontend: 77 tests passed; ESLint passed without warnings; production build
  passed. Vite retains its existing large-chunk advisory.
- Preservation comparison: 280 original/media hashes checked; `changed=[]` and
  `copied_changed=[]`. Original checkout `git status --short` was empty.
- Course 8 ZIP: 281 entries, three Short revisions and twelve Short bundle assets;
  no OAuth/credential/upload-session entries. This check preceded final MP4 completion.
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
