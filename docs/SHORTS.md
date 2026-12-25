# Course Shorts

The primary workspace now has Notes, Lessons, Shorts and Study tools. Notes opens
the latest accepted structured content, or the original reader when none exists.
Notes actions and Edit lesson expose authoring without making it the default.
The application bars stay fixed; the centre and each sidebar own one scroll area.

## Local example

Open `http://127.0.0.1:5174/?reader=1&course=8`, then choose Shorts. The authored
series has three separate explanations: setup, hold and exact boundary cases.
Narration measures 87.905, 85.165 and 89.705 seconds. Each uses saved Windows
speech, measured phrase boundaries, source bindings and muted parkour footage.
Only the visible short plays. The first Play requires a click; subsequent parts
advance within the selected series and pause after its final part. Watching is recorded without inferring mastery.

The reference scripts and scene states received independent agent review. That is
recorded as `independent_reference`, not human approval. Human listening remains
pending. The reference videos can be watched and exported locally; YouTube requires
an explicit human review and a newly compiled revision bound to that decision.

## Authoring

Choose Make Shorts from accepted Notes or a lesson. The studio keeps the exact
source selection, previews proposed topics and allows editing before compilation.
Provider proposals use the configured provider only and remain pending. When it
is unavailable, local authoring and existing compiled Shorts remain usable.

Review the script, source bindings, assumptions and scene inputs. Approve the exact
draft version, then Compile. Narration outside 60–90 seconds fails with its measured
duration; edit the script instead of padding, truncating or changing playback speed.
Source changes and script edits invalidate review. A previously compiled revision
does not become current merely because a newer draft has been approved.

Trusted scenes support text/equation cards, timing intervals and quadratic
derivatives. Card math must exactly match an explicitly bound source equation.
The numerical families retain their existing bounded evaluators. A portrait timing
layout shows the same exact picosecond results at a larger readable size.

Shuffle background creates a new immutable revision while preserving speech assets.
The chosen local asset, SHA-256 and offset are fixed in the revision. Clips loop
modulo their measured duration; gameplay sound is never mixed into narration.

A course with no registered footage still builds: the worker generates three quiet
looping patterns locally with FFmpeg, registers them for that course, and uses one.
Registered footage is always chosen first when a Short is created. Generated patterns
are labelled as such in the upload description and contain no third-party media.

In the studio, each script shows its on-screen text, narration and claims as fields
with a checkbox for each item that needs a human check. The full JSON definition stays
available underneath. Build and export failures appear beside the buttons as well as
in Activity.

## Footage and reproduction

The initial pool contains three excerpts from [Batty's Free Footage](https://www.youtube.com/watch?v=ZCPt78a1eLc),
whose recording is labelled Creative Commons Attribution and explicitly permits reuse.
The original creator, URL, licence, source hash, excerpt offsets and output hashes
are recorded in `artifacts/live-data/short-backgrounds.json`. Upload descriptions
retain the creator attribution. No unrelated social-video reposts are used.

Run from the implementation worktree in PowerShell:

```powershell
$py = '<repo>\backend\.venv\Scripts\python.exe'
$env:TLDR_DATA_DIR = Join-Path (Get-Location) 'artifacts/live-data'
# Supply the downloaded creator recording and its retained metadata:
& $py scripts/prepare_short_backgrounds.py --source artifacts/footage-source/batty-parkour.mp4 --metadata artifacts/footage-source/batty-parkour.info.json
& $py scripts/prepare_short_examples.py
# Default installation creates pending drafts. Reference-review installation
# requires an actual independent review note; it never records human approval.
& scripts/start-live.ps1 -Python $py
```

The installer reuses existing records and refuses to overwrite reviewed or edited
drafts. `--refresh-pending-reference` updates only untouched, unpublished reference
drafts at version one. Media and credentials are excluded from Git.

## YouTube setup and posting

Create a Google Desktop OAuth client with YouTube Data API access. Set
`TLDR_YOUTUBE_OAUTH_CLIENT_FILE` to that client JSON before starting the local app.
Keep this file outside the repository. No Google client credentials are bundled.
Choose **Upload to YouTube** below a Short, then **Connect YouTube**; OAuth uses a loopback redirect, PKCE and
one-use expiring state. Tokens, verifiers and upload-session URIs use Windows DPAPI
with no plaintext fallback. Disconnect stops queued/running upload jobs.

Choose **Prepare upload** after connecting. If the exact human-reviewed revision
has no movie yet, TLDR queues portrait rendering internally, shows progress, then
opens the final preview. No manual download is required. Preparation remains
pinned to the selected immutable revision while you browse other parts. Closing
the panel stops preview preparation in that panel; already queued local rendering
continues in Activity and can be cancelled there. Reopening and preparing again
reuses the existing render job/cache.

The preview shows the video, channel, editable title and description,
audience/disclosure settings, visibility and file hash. The app preselects
**Unlisted**, as requested: anyone with its link can watch and share it. You may
choose Private or Public instead. Every metadata/visibility change clears final
confirmation. The upload API still defaults omitted privacy to Private for other
clients; the app always sends the explicitly displayed visibility. Confirmation
is required for every video; nothing is scheduled or automatically published.
Downloads remain available as a secondary studio action.

Uploads are resumable and bind channel, metadata and immutable movie hash. Recovered
jobs with a saved completed video return its existing ID without sending again.
Ambiguous completion requires a status probe; an expired session requires an explicit
confirmed restart. Repeated no-progress retries pause rather than monopolizing the
worker. Changing channels cannot substitute another account's credentials mid-upload.

Local playback/downloads work without Google setup. A real Google connection and
upload have not been performed as part of development verification.

## Formats and verification

Shorts use separate additive models; existing lesson revision formats are unchanged.
`/courses/:id/short-series/`, `/shorts/:id/`, `/short-revisions/:id/` and the series
session endpoint are course-scoped. Draft writes require the current version; stale
writes return 409. Background registration accepts only local files and never fetches
submitted URLs. Compilation, export, proposals and YouTube use the persistent job queue.

The shared portrait composition drives in-app viewing and fixed-time browser capture.
Export blocks external resources and produces 1080×1920, 30 fps MP4 with saved
narration and visible captions. Cache hits validate hashes and media metadata.
Completed assets survive cancellation. Course ZIPs contain source/Short lineage,
sessions and media; OAuth credentials and upload session secrets are excluded.

```powershell
$env:TLDR_DATA_DIR = Join-Path (Get-Location) 'artifacts/baseline-data'
# Export-runner tests require the built frontend.
Push-Location frontend/tldr-frontend
npm run build
Pop-Location
Push-Location backend/tldr_backend
& $py manage.py check
& $py manage.py makemigrations --check --dry-run
& $py manage.py test study --verbosity 0
Pop-Location
Push-Location frontend/tldr-frontend
npm test
npm run lint
npm run build
node scripts/verify-study-shorts.mjs
node scripts/verify-short-frames.mjs
node scripts/verify-short-watch.mjs
node scripts/verify-short-sync.mjs
Pop-Location
```

The browser scripts use the isolated authored reference IDs. They save reading and
viewing positions, use DOM-only unsaved drafts, and make no provider/YouTube calls.
Frame checks cover loop boundaries and arbitrary seeks. Results and screenshots are
under `artifacts/shorts-browser/` and `artifacts/short-frame-checks/`; full exports,
frame evidence and completion records are under `artifacts/live-data/media/short_exports/`.
Human listening, physical-device checks, learning efficacy and real-provider proposal
quality are separate checks and are not established by automated tests.

The export runner encodes exactly `ceil(narration_seconds * 30)` frames; a
fractional final frame is retained instead of using a duration cutoff that can
drop it. Lossless PNG checkpoints accompany the JPEG-quality-95 capture stream.
Run `scripts/verify_short_exports.py --jobs <completed IDs>` with the live data
directory to decode every frame/audio sample, check hashes and geometry, and
compare browser checkpoints with the Python model and decoded video pixels.

YouTube protocol references: [Shorts format](https://support.google.com/youtube/answer/15424877?hl=en),
[video insert](https://developers.google.com/youtube/data/reference/rest/v3/videos/insert),
and [resumable uploads](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol).

## Additional local checks

```powershell
# Full normal-speed watching with provider/Internet requests blocked:
$env:TLDR_SHORTS_TEST_SPEED = '1'
node frontend/tldr-frontend/scripts/verify-short-watch.mjs
Remove-Item Env:TLDR_SHORTS_TEST_SPEED
# Chrome mobile emulation; real devices are a separate check:
node frontend/tldr-frontend/scripts/verify-short-mobile.mjs
& $py scripts/verify_short_audio.py
```

The audio report checks PCM integrity, saturation and long quiet intervals. It
cannot establish intelligibility, pronunciation or human listening. Mobile
controls and native swipes are tested independently; immediate post-swipe click
synthesis is inconclusive in the installed Chrome emulation. The video stage owns
swipes, and controls retain ordinary scrolling/touch behavior. Consolidated Notes
and Shorts inherit the global control theme; diagrams retain readable semantic colours.

## Human review still required

Listen to the three complete parts at 1x while following their captions and
source links. In the derived interval example, check the 8–11 ns required window,
the 2 ns setup margin, the hold-failure example ending at 10.5 ns, and the exact
zero-margin boundaries. Check mathematical pronunciations, sentence endings and
caption readability. These checks have not been recorded as human approval.

On a physical phone, specifically test a swipe followed immediately by a caption
or mute tap, and scrolling around the video controls. The emulation results do
not settle that rapid-interaction sequence. If satisfied with an exact draft,
use the studio's explicit approval and compile it again before preparing a
YouTube preview. Google setup and final upload confirmation remain separate.
