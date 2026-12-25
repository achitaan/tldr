"""Validation, compilation and export for immutable portrait Shorts revisions."""
from __future__ import annotations

import copy
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import tempfile
import wave
import re

from django.conf import settings
from django.core.files import File
from django.core.validators import URLValidator
from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from .live import (
    _file_hash, _narrate, _spoken_text, _vtt_time, canonical_hash,
    speech_settings, validate_definition,
)
from .shorts_models import BackgroundAsset, ShortDraft, ShortRevision, ShortSeries

SHORT_COMPILER_VERSION = 'short-v1.1'
SHORT_EXPORT_VERSION = 'short-export-v1'


def register_background_file(course, source_path, *, title, creator, source_url, license_name, license_url):
    """Register verified local footage. This helper never downloads a URL."""
    import av
    path = Path(source_path).resolve()
    if not path.is_file():
        raise ValueError('Background registration requires an existing local file.')
    for value, label, maximum in (
        (title, 'title', 240), (creator, 'creator', 240),
        (license_name, 'license_name', 160),
    ):
        if not isinstance(value, str) or not value.strip() or len(value) > maximum:
            raise ValueError(f'{label} must contain 1 to {maximum} characters.')
    validator = URLValidator(schemes=['https'])
    try:
        validator(source_url)
        validator(license_url)
    except Exception as exc:
        raise ValueError('Source and license metadata must use valid HTTPS URLs.') from exc
    try:
        with av.open(str(path)) as container:
            if not container.streams.video:
                raise ValueError('Background footage must contain a video stream.')
            video = container.streams.video[0]
            width, height = video.width, video.height
            frames = sum(1 for _ in container.decode(video))
            duration = float(container.duration or 0) / av.time_base
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Background footage could not be fully decoded.') from exc
    if not frames or width <= 0 or height <= 0 or not math.isfinite(duration) or duration < 5:
        raise ValueError('Background footage must fully decode and measure at least five seconds.')
    digest = _file_hash(path)
    existing = BackgroundAsset.objects.filter(course=course, sha256=digest).first()
    if existing:
        background_data(existing, 0)
        return existing
    record = BackgroundAsset(
        course=course, title=title.strip(), creator=creator.strip(),
        source_url=source_url, license_name=license_name.strip(), license_url=license_url,
        sha256=digest, width=width, height=height, duration_seconds=duration,
    )
    try:
        with path.open('rb') as stream:
            record.file.save(f'{digest}{path.suffix.lower()}', File(stream), save=False)
        record.save()
    except BaseException:
        if record.file:
            record.file.delete(save=False)
        raise
    return record


GENERATED_CREATOR = 'TLDR generated background'
GENERATED_SOURCE = 'https://github.com/achitaan/tldr'
# Two muted colours per pattern, as RGB pairs blended by slow sine waves.
GENERATED_PATTERNS = (
    ('Drifting blue and teal', (24, 38, 74), (38, 128, 134)),
    ('Drifting plum and amber', (58, 28, 66), (190, 112, 62)),
    ('Drifting green and slate', (26, 40, 48), (92, 140, 96)),
)
GENERATED_SECONDS = 12


def generate_background_files(folder, cancelled):
    """Render quiet patterns that loop without a visible seam and need no download."""
    from .rendering.renderer import _run, ffmpeg_path
    # Every wave completes a whole number of cycles, so the last frame meets the first.
    turn = f'2*PI*T/{GENERATED_SECONDS}'
    blend = f'(0.5+0.25*sin(X/16+{turn})+0.25*sin(Y/10-X/36+2*{turn}))'
    for index, (title, low, high) in enumerate(GENERATED_PATTERNS):
        channels = ':'.join(
            f"{name}='{start}+({end}-{start})*{blend}'" for name, start, end in zip('rgb', low, high))
        path = Path(folder) / f'generated-{index}.mp4'
        _run([ffmpeg_path(), '-y', '-v', 'error', '-f', 'lavfi',
              '-i', f'color=black:s=96x54:r=30:d={GENERATED_SECONDS}',
              '-vf', f'format=gbrp,geq={channels},scale=1280:720:flags=bicubic,format=yuv420p',
              '-an', '-c:v', 'libx264', '-preset', 'fast', '-crf', '22',
              '-movflags', '+faststart', str(path)], cancelled=cancelled, timeout=300)
        yield title, path


def pick_background(course_id):
    """Prefer footage someone registered over the generated patterns."""
    enabled = BackgroundAsset.objects.filter(course_id=course_id, enabled=True).order_by('?')
    return enabled.exclude(creator=GENERATED_CREATOR).first() or enabled.first()


def ensure_background(short, cancelled):
    """Give a Short without footage a background, generating patterns only when the course has none."""
    if short.background_id:
        return
    selected = pick_background(short.series.course_id)
    if selected is None:
        with tempfile.TemporaryDirectory(prefix='short-background-') as folder:
            for title, path in generate_background_files(folder, cancelled):
                register_background_file(
                    short.series.course, path, title=title, creator=GENERATED_CREATOR,
                    source_url=GENERATED_SOURCE, license_name='Generated locally, no third-party footage',
                    license_url=GENERATED_SOURCE,
                )
        selected = pick_background(short.series.course_id)
    if ShortDraft.objects.filter(pk=short.pk, background=None).update(background=selected):
        short.background = selected
    else:
        short.refresh_from_db(fields=['background'])


def validate_content_selection(course_id, values):
    from .content import current_source_digest, verify_source_provenance
    from .content_models import ContentRevision
    if not isinstance(values, list) or not 1 <= len(values) <= 16:
        raise ValueError('content_revision_ids must have 1 to 16 entries.')
    if any(type(value) is not int or value <= 0 for value in values) or len(set(values)) != len(values):
        raise ValueError('content_revision_ids must be distinct positive integers.')
    records = list(ContentRevision.objects.filter(pk__in=values, source__course_id=course_id).select_related('source'))
    if len(records) != len(values):
        raise ValueError('Every content revision must belong to this course.')
    by_id = {record.pk: record for record in records}
    for revision_id in values:
        record = by_id[revision_id]
        if not record.accepted:
            raise ValueError('Shorts require accepted content revisions.')
        latest = ContentRevision.objects.filter(source=record.source, accepted=True).order_by('-number').first()
        if latest is None or latest.pk != record.pk:
            raise ValueError('Choose the latest accepted content revision for each source.')
        if record.source_digest != current_source_digest(record.source):
            raise ValueError('A selected source changed after content acceptance.')
        errors = verify_source_provenance(record)
        if errors:
            raise ValueError('Content source integrity failed: ' + '; '.join(errors))
    return [by_id[value] for value in values]


def definition_source_snapshot(definition, course_id, *, require_review):
    """Bind review to exact accepted source bytes and structured content."""
    validated = validate_definition(
        definition, course_id, require_review=require_review, require_current=True,
    )
    revision_ids = [item['content_revision_id'] for item in validated['content_refs']]
    records = validate_content_selection(course_id, revision_ids)
    sources = [{
        'content_revision_id': record.pk,
        'source_id': record.source_id,
        'source_digest': record.source_digest,
        'document_hash': canonical_hash(record.document),
        'provenance_hash': canonical_hash(record.source_provenance),
    } for record in records]
    return validated, {
        'definition_hash': canonical_hash(validated),
        'sources': sources,
        'sources_hash': canonical_hash(sources),
    }


def save_review(short, version, decision, note):
    if decision not in ('approve', 'reject'):
        raise ValueError('decision must be approve or reject.')
    if not isinstance(note, str) or not note.strip() or len(note) > 4000:
        raise ValueError('note must contain 1 to 4000 characters.')
    with transaction.atomic():
        record = ShortDraft.objects.select_for_update().select_related('series').get(pk=short.pk)
        if record.version != version:
            raise RuntimeError(str(record.version))
        definition, identity = definition_source_snapshot(
            record.definition, record.series.course_id, require_review=decision == 'approve',
        )
        record.definition = definition
        record.review_snapshot = {
            'version': 1,
            'draft_version': record.version,
            **identity,
            'reviewer_type': 'human',
        }
        record.review_decision = decision
        record.review_note = note
        record.reviewed_version = record.version
        record.save(update_fields=[
            'definition', 'review_snapshot', 'review_decision', 'review_note',
            'reviewed_version', 'updated_at',
        ])
        return record


def install_independent_reference_review(short, version, note, *, reviewer, review_artifact_sha256):
    """Install an audited offline fixture review; never exposed through HTTP.

    The caller must provide the identity of the independent reviewer and the hash
    of the exact review artifact. This attests only to the reference fixture;
    it is not a human listening or publication approval.
    """
    if not isinstance(note, str) or not note.strip() or len(note) > 4000:
        raise ValueError('note must contain 1 to 4000 characters.')
    if not isinstance(reviewer, str) or not reviewer.strip() or len(reviewer) > 240:
        raise ValueError('reviewer must identify the independent reference reviewer.')
    if not isinstance(review_artifact_sha256, str) or not re.fullmatch(r'[0-9a-f]{64}', review_artifact_sha256):
        raise ValueError('review_artifact_sha256 must be a lowercase SHA-256 digest.')
    with transaction.atomic():
        record = ShortDraft.objects.select_for_update().select_related('series').get(pk=short.pk)
        if record.version != version:
            raise ValueError('The Short changed before the independent reference review was installed.')
        definition, identity = definition_source_snapshot(
            record.definition, record.series.course_id, require_review=True,
        )
        record.definition = definition
        record.review_snapshot = {
            'version': 1, 'draft_version': record.version, **identity,
            'reviewer_type': 'independent_reference',
            'reviewer_metadata': {
                'method': 'independent_reference_review',
                'reviewer': reviewer.strip(),
                'review_artifact_sha256': review_artifact_sha256,
            },
        }
        record.review_decision = 'approve'
        record.review_note = note
        record.reviewed_version = record.version
        record.save(update_fields=[
            'definition', 'review_snapshot', 'review_decision', 'review_note',
            'reviewed_version', 'updated_at',
        ])
        return record


def approved_identity(short):
    if short.review_decision != 'approve' or short.reviewed_version != short.version:
        raise ValueError('Compilation requires an explicit review of the current draft version.')
    if not isinstance(short.review_snapshot, dict) or short.review_snapshot.get('reviewer_type') not in ('human', 'independent_reference'):
        raise ValueError('Compilation requires an immutable explicit review snapshot.')
    definition, identity = definition_source_snapshot(short.definition, short.series.course_id, require_review=True)
    reviewer_type = short.review_snapshot['reviewer_type']
    expected = {'version': 1, 'draft_version': short.version, **identity, 'reviewer_type': reviewer_type}
    if reviewer_type == 'independent_reference':
        metadata = short.review_snapshot.get('reviewer_metadata')
        if not isinstance(metadata, dict) or set(metadata) != {'method', 'reviewer', 'review_artifact_sha256'}:
            raise ValueError('Independent reference review metadata is malformed.')
        if metadata.get('method') != 'independent_reference_review' or not isinstance(metadata.get('reviewer'), str) or not metadata['reviewer'].strip():
            raise ValueError('Independent reference review metadata is malformed.')
        if not isinstance(metadata.get('review_artifact_sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', metadata['review_artifact_sha256']):
            raise ValueError('Independent reference review metadata is malformed.')
        expected['reviewer_metadata'] = metadata
    if short.review_snapshot != expected:
        raise ValueError('The reviewed sources or definition changed; review this draft again.')
    return definition, copy.deepcopy(expected)


def invalidate_review(short):
    short.review_snapshot = None
    short.review_decision = ''
    short.review_note = ''
    short.reviewed_version = None


def background_data(asset, duration):
    if not asset or not asset.enabled:
        raise ValueError('Register and select local background footage before compiling this Short.')
    if isinstance(asset.duration_seconds, bool) or not math.isfinite(asset.duration_seconds) or asset.duration_seconds < 5:
        raise ValueError('Registered background footage must contain at least five seconds for a safe loop.')
    if not asset.file:
        raise ValueError('Selected background footage is unavailable.')
    root = settings.MEDIA_ROOT.resolve()
    path = Path(asset.file.path).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError('Selected background footage is unavailable.')
    digest = _file_hash(path)
    if digest != asset.sha256:
        raise ValueError('Selected background footage changed after registration.')
    # The renderer loops gameplay modulo the registered duration. Freeze a
    # deterministic offset in [0, duration) so retries and exports stay exact.
    offset = round((int(digest[:12], 16) % 1_000_000) / 1_000_000 * asset.duration_seconds, 6)
    if offset >= asset.duration_seconds:
        offset = 0.0
    return {
        'asset_id': asset.pk,
        'asset_sha256': digest,
        'url': settings.MEDIA_URL + path.relative_to(root).as_posix(),
        'offset_seconds': offset,
        'duration_seconds': asset.duration_seconds,
        'muted': True,
    }


def verify_short_bundle(revision_or_manifest):
    manifest = revision_or_manifest.manifest if isinstance(revision_or_manifest, ShortRevision) else revision_or_manifest
    course_id = revision_or_manifest.short.series.course_id if isinstance(revision_or_manifest, ShortRevision) else None
    try:
        root = settings.MEDIA_ROOT.resolve()
        if manifest['format'] != 'short_v1' or (manifest['width'], manifest['height'], manifest['fps']) != (1080, 1920, 30):
            return False
        if not 60 <= manifest['duration_seconds'] <= 90 or not manifest['asset_hashes']:
            return False
        for relative, digest in manifest['asset_hashes'].items():
            path = (root / relative).resolve()
            if not path.is_relative_to(root) or not path.is_file() or _file_hash(path) != digest:
                return False
        for key in ('audio_url', 'captions_url', 'transcript_url'):
            url = manifest[key]
            if not url.startswith(settings.MEDIA_URL) or url.removeprefix(settings.MEDIA_URL) not in manifest['asset_hashes']:
                return False
        audio = root / manifest['audio_url'].removeprefix(settings.MEDIA_URL)
        stored = json.loads((audio.parent / 'manifest.json').read_text(encoding='utf-8'))
        # A shuffled immutable revision shares the exact speech bundle while
        # selecting a different registered background. Background and export
        # do not participate in canonical speech-bundle identity.
        canonical = lambda value: {key: item for key, item in value.items() if key not in ('background', 'export')}
        if canonical(stored) != canonical(manifest):
            return False
        background = manifest['background']
        asset = BackgroundAsset.objects.filter(pk=background['asset_id']).first()
        if not asset or (course_id is not None and asset.course_id != course_id) or background != background_data(asset, manifest['duration_seconds']):
            return False
        phrases = manifest['caption_phrases']
        if not phrases or phrases[0]['start_seconds'] != 0 or phrases[-1]['end_seconds'] != manifest['duration_seconds']:
            return False
        cursor = 0
        for phrase in phrases:
            if set(phrase) != {'text', 'start_seconds', 'end_seconds'} or phrase['start_seconds'] != cursor or phrase['end_seconds'] <= cursor:
                return False
            cursor = phrase['end_seconds']
        with wave.open(str(audio), 'rb') as stream:
            if (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) != (1, 2, 16000):
                return False
            frames = stream.readframes(stream.getnframes())
            if len(frames) != stream.getnframes() * 2:
                return False
            if abs(stream.getnframes() / 16000 - manifest['duration_seconds']) >= 1 / 16000:
                return False
        return True
    except (OSError, ValueError, KeyError, TypeError, EOFError, wave.Error):
        return False


def _next_revision_number(short):
    return (short.revisions.aggregate(value=Max('number'))['value'] or 0) + 1


CAPTION_CHARACTERS = 70


def _caption_chunks(text):
    """Break a sentence into pieces that fit on screen, evenly sized so no word is left alone."""
    words, count = text.split(), max(1, math.ceil(len(text) / CAPTION_CHARACTERS))
    while True:
        target, chunks = len(text) / count, ['']
        for word in words:
            joined = f'{chunks[-1]} {word}'.strip()
            if chunks[-1] and len(chunks) < count and len(joined) > target + len(word) / 2:
                chunks.append(word)
            else:
                chunks[-1] = joined
        if count >= len(words) or max(map(len, chunks)) <= CAPTION_CHARACTERS:
            return chunks
        count += 1


def caption_phrases(text, audio, start, end):
    """Time sentences by the speech engine's marks; share a long sentence's time by length."""
    from .rendering.renderer import speech_cues
    try:
        marks = json.loads((audio.parent / 'speechmarks.json').read_text(encoding='utf-8-sig')).get('marks', [])
    except (OSError, ValueError):
        marks = []
    cues, _ = speech_cues(text, marks, end - start)
    pieces = []
    for cue in cues:
        chunks, spoken = _caption_chunks(cue['text']), 0
        total = sum(map(len, chunks))
        for chunk in chunks:
            begin = start + cue['start_seconds'] + (cue['end_seconds'] - cue['start_seconds']) * spoken / total
            pieces.append((begin, chunk))
            spoken += len(chunk)
    phrases = []
    for index, (_, chunk) in enumerate(pieces):
        begin = phrases[-1]['end_seconds'] if phrases else start
        finish = pieces[index + 1][0] if index + 1 < len(pieces) else end
        if finish <= begin:
            raise ValueError('Narration timing is too short to caption. Edit the script and build again.')
        phrases.append({'text': chunk, 'start_seconds': begin, 'end_seconds': finish})
    return phrases


def compile_job(job):
    from .jobs import cancelled
    from .models import Job
    short = ShortDraft.objects.select_related('series', 'background').get(
        pk=job.payload['short_id'], series__course_id=job.course_id,
    )
    if job.payload.get('version') != short.version:
        raise ValueError('The Short draft changed after compilation was queued.')
    definition, review = approved_identity(short)
    ensure_background(short, lambda: cancelled(job.pk))
    if short.background and short.background.course_id != short.series.course_id:
        raise ValueError('Selected background footage does not belong to this course.')
    voice = speech_settings()
    speech_digest = canonical_hash({
        'compiler': SHORT_COMPILER_VERSION,
        'definition': definition,
        'speech': voice,
        'review': review,
    })
    cache = settings.DATA_ROOT / 'short_speech_cache' / str(job.course_id)
    bundle_root = settings.MEDIA_ROOT / 'shorts' / str(short.pk)
    bundle_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=f'job-{job.pk}-', dir=bundle_root) as temporary:
        output = Path(temporary)
        offset_frames, timeline, phrases, audio_paths, speech_keys = 0, [], [], [], []
        for index, segment in enumerate(definition['segments']):
            if cancelled(job.pk):
                raise InterruptedError('Short compilation cancelled.')
            audio, frames, key, cached = _narrate(segment, voice, cache, lambda: cancelled(job.pk))
            start, end = offset_frames / 16000, (offset_frames + frames) / 16000
            if segment['visual']['transition_seconds'] > frames / 16000:
                raise ValueError(f'Segment {segment["id"]} transition exceeds its measured speech duration.')
            timeline.append({
                'id': segment['id'], 'scene_id': segment['scene_id'],
                'start_seconds': start, 'end_seconds': end,
                'text': _spoken_text(segment), 'visual': segment['visual'],
            })
            phrases.extend(caption_phrases(_spoken_text(segment), audio, start, end))
            audio_paths.append(audio)
            speech_keys.append(key)
            offset_frames += frames
            Job.objects.filter(pk=job.pk, status='running').update(
                progress=10 + int(70 * (index + 1) / len(definition['segments'])),
                result={'stage': 'narration', 'completed': index + 1, 'total': len(definition['segments']), 'cached': cached},
                updated_at=timezone.now(),
            )
        duration = offset_frames / 16000
        if not 60 <= duration <= 90:
            raise ValueError(f'Short narration must measure 60 to 90 seconds; measured {duration:.3f} seconds.')
        background = background_data(short.background, duration)
        for prior in short.revisions.filter(manifest__definition_hash=speech_digest):
            if prior.manifest.get('background') == background and verify_short_bundle(prior):
                return {'short_revision_id': prior.pk, 'cached': True}, {}
        with wave.open(str(output / 'narration.wav'), 'wb') as destination:
            destination.setnchannels(1)
            destination.setsampwidth(2)
            destination.setframerate(16000)
            for path in audio_paths:
                with wave.open(str(path), 'rb') as source:
                    destination.writeframes(source.readframes(source.getnframes()))
        captions = 'WEBVTT\n\n' + '\n\n'.join(
            f'{index}\n{_vtt_time(phrase["start_seconds"])} --> {_vtt_time(phrase["end_seconds"])}\n{phrase["text"]}'
            for index, phrase in enumerate(phrases, 1)
        ) + '\n'
        (output / 'captions.vtt').write_text(captions, encoding='utf-8')
        (output / 'transcript.txt').write_text('\n\n'.join(item['text'] for item in timeline) + '\n', encoding='utf-8')
        manifest = {
            'version': 1, 'format': 'short_v1', 'width': 1080, 'height': 1920, 'fps': 30,
            'definition_hash': speech_digest, 'duration_seconds': duration,
            'segments': timeline,
            'caption_phrases': phrases,
            'practice': [],
            'alignment': {
                'method': 'measured_pcm_phrase_boundaries', 'sample_rate': 16000,
                'word_alignment_verified': False, 'speech_settings': voice,
                'segment_speech_hashes': speech_keys,
            },
            'review': {
                'script': 'accepted', 'source_blocks': 'accepted', 'claims': 'accepted',
                'short_review': review['reviewer_type'], 'human_listening': 'pending',
                'scientific_proof': 'not_established_by_compiler',
            },
            'evidence': review, 'background': background, 'export': None,
            'asset_hashes': {},
        }
        final = bundle_root / speech_digest
        if final.exists():
            final = bundle_root / (speech_digest + '-' + output.name)
        for filename, field in (
            ('narration.wav', 'audio_url'), ('captions.vtt', 'captions_url'),
            ('transcript.txt', 'transcript_url'),
        ):
            relative = (final / filename).relative_to(settings.MEDIA_ROOT).as_posix()
            manifest[field] = settings.MEDIA_URL + relative
            manifest['asset_hashes'][relative] = _file_hash(output / filename)
        (output / 'manifest.json').write_text(json.dumps(manifest, indent=2, ensure_ascii=False), encoding='utf-8')
        with transaction.atomic():
            locked = ShortDraft.objects.select_for_update().select_related('series', 'background').get(pk=short.pk)
            if cancelled(job.pk):
                raise InterruptedError('Short compilation cancelled.')
            current_definition, current_review = approved_identity(locked)
            if locked.version != job.payload['version'] or current_definition != definition or current_review != review:
                raise ValueError('The Short review or source evidence changed during compilation.')
            current_background = background_data(locked.background, duration)
            if locked.background.course_id != locked.series.course_id:
                raise ValueError('Selected background footage does not belong to this course.')
            if current_background != background:
                raise ValueError('The selected background changed during compilation.')
            for prior in locked.revisions.filter(manifest__definition_hash=speech_digest):
                if prior.manifest.get('background') == background and verify_short_bundle(prior):
                    return {'short_revision_id': prior.pk, 'cached': True}, {}
            try:
                os.replace(output, final)
            except PermissionError:
                # Some Windows filesystems refuse directory replacement even on one
                # volume. Install into a never-published directory and place the
                # exact manifest marker last; verification requires that marker.
                final.mkdir(parents=False, exist_ok=False)
                try:
                    for name in ('narration.wav', 'captions.vtt', 'transcript.txt'):
                        shutil.copyfile(output / name, final / name)
                    # The publication marker is copied only after every asset. A
                    # partial marker cannot pass JSON and hash verification, and
                    # no database revision is created until verification succeeds.
                    shutil.copyfile(output / 'manifest.json', final / 'manifest.json')
                except BaseException:
                    shutil.rmtree(final, ignore_errors=True)
                    raise
            if not verify_short_bundle(manifest):
                shutil.rmtree(final, ignore_errors=True)
                raise ValueError('Compiled Short bundle failed integrity validation.')
            revision = ShortRevision.objects.create(
                short=locked, number=_next_revision_number(locked), title=locked.title,
                definition=definition, manifest=manifest,
            )
        return {'short_revision_id': revision.pk, 'cached': False}, {}


def choose_background(course_id, duration=0, exclude_id=None):
    candidates = BackgroundAsset.objects.filter(course_id=course_id, enabled=True).order_by('?')
    if exclude_id is not None:
        candidates = candidates.exclude(pk=exclude_id)
    for asset in candidates:
        try:
            background_data(asset, duration)
        except ValueError:
            continue
        return asset
    raise ValueError('This course has no other background to switch to.')


def shuffle(short):
    with transaction.atomic():
        record = ShortDraft.objects.select_for_update().select_related('series', 'background').get(pk=short.pk)
        latest = record.revisions.order_by('-number').first()
        duration = latest.manifest['duration_seconds'] if latest else 0
        selected = choose_background(record.series.course_id, duration, record.background_id)
        record.background = selected
        record.save(update_fields=['background', 'updated_at'])
        if latest is None:
            return record, None
        definition, review = approved_identity(record)
        if latest.definition != definition or latest.manifest.get('evidence') != review:
            raise ValueError('Review the current draft before shuffling its published revision.')
        manifest = copy.deepcopy(latest.manifest)
        manifest['background'] = background_data(selected, duration)
        manifest['export'] = None
        revision = ShortRevision.objects.create(
            short=record, number=_next_revision_number(record), title=record.title,
            definition=copy.deepcopy(latest.definition), manifest=manifest,
        )
        return record, revision


def propose_job(job):
    from .jobs import cancelled
    from .provider import generate_json
    from .models import Revision
    records = validate_content_selection(job.course_id, job.payload['content_revision_ids'])
    parent_id = job.payload.get('parent_revision_id')
    if parent_id is not None and not Revision.objects.filter(pk=parent_id, lesson__course_id=job.course_id).exists():
        raise ValueError('The parent lesson revision no longer belongs to this course.')
    evidence, omitted, used = [], [], 0
    for record in records:
        blocks = []
        for block in record.document.get('blocks', []):
            # Approval refuses unreviewed or flagged blocks, so a plan built on them could never be published.
            if block.get('review') != 'accepted' or block.get('issues'):
                omitted.append({'content_revision_id': record.pk, 'block_id': block.get('id')})
                continue
            size = len(json.dumps(block, ensure_ascii=False))
            if used + size <= 80000:
                blocks.append(block)
                used += size
            else:
                omitted.append({'content_revision_id': record.pk, 'block_id': block.get('id')})
        evidence.append({
            'content_revision_id': record.pk, 'source_title': record.source.title,
            'source_digest': record.source_digest,
            'document': {'version': record.document.get('version'), 'title': record.document.get('title'), 'blocks': blocks},
        })
    reference_shapes = []
    for item in evidence:
        blocks = item['document']['blocks']
        if not blocks:
            continue
        equation_ids = []
        for block in blocks:
            if block.get('kind') == 'equation':
                equation_ids.append(block['id'])
            equation_ids.extend(value['id'] for value in block.get('inline_math', []))
            equation_ids.extend(value['id'] for value in block.get('steps', []) if value.get('latex'))
        reference_shapes.append({
            'content_revision_id': item['content_revision_id'],
            'block_ids': [block['id'] for block in blocks],
            'equation_ids': equation_ids,
        })
    if not reference_shapes:
        raise ValueError('These notes have no accepted blocks. Review and accept them in Notes, then plan the Shorts again.')
    first_ref = reference_shapes[0]
    template = {
        'version': 1, 'title': 'Concise topic title', 'purpose': 'short_example',
        'style_version': 1, 'content_refs': reference_shapes,
        'plan': {
            'version': 2, 'goal': job.payload['goal'], 'prerequisites': ['specific assumed knowledge'],
            'glossary': [{'term': 'term', 'meaning': 'plain meaning'}],
            'claims': [{
                'id': 'claim1', 'text': 'specific supported or carefully scoped claim',
                'kind': 'source_supported', 'content_revision_ids': [first_ref['content_revision_id']],
                'review': 'pending',
            }],
        },
        'scenes': [{
            'id': 'scene1', 'title': 'Trusted model scene',
            'model': {'kind': 'timing_interval', 'version': 1, 'inputs': {
                'edge_ps': 1000, 'setup_ps': 200, 'hold_ps': 100,
                'valid_from_ps': 700, 'valid_until_ps': 1200,
            }},
            'assumptions': ['Explain why these example values are illustrative.'],
            'object_ids': ['window', 'edge', 'margins', 'status'],
            'equation_ids': first_ref['equation_ids'],
        }],
        'segments': [{
            'id': 'segment1', 'scene_id': 'scene1',
            'text': 'Natural spoken explanation with no TeX commands.',
            'claim_ids': ['claim1'], 'equation_ids': first_ref['equation_ids'],
            'visual': {'focus': 'window', 'reveal': ['window'], 'transition_seconds': 0.4},
            'pronunciations': [], 'review': 'pending',
        }],
        'practice': [],
        'bindings': [{
            'content_revision_id': first_ref['content_revision_id'],
            'block_id': first_ref['block_ids'][0], 'segment_id': 'segment1',
        }],
    }
    template['scenes'][0].update(
        title='One source-backed idea',
        model={'kind': 'text_card', 'version': 1, 'inputs': {'text': 'A concise source-backed explanation.', 'latex': ''}},
        assumptions=['This card explains the selected source; it is not a numerical simulation.'],
        object_ids=['card'],
    )
    template['segments'][0]['visual'].update(focus='card', reveal=['card'])
    validate_definition(template, job.course_id, require_review=False, require_current=True)
    prompt = json.dumps({
        'task': 'Propose a coherent portrait study Short series. Return exactly {title,parts:[{title,concept,definition}]}. Each definition must use the supplied closed LiveDefinition v1 schema and purpose short_example. Set every claim review and segment review to pending. Do not claim human approval. Aim for measured narration of 60 to 90 seconds per part; generation is only a pending authored proposal.',
        'goal': job.payload['goal'], 'accepted_content': evidence,
        'coverage': {'omitted_blocks': omitted, 'complete_source_coverage_claimed': not omitted},
        'bounds': {'parts': [1, 12], 'title_chars': 240, 'concept_chars': 2000},
        'definition_schema': {
            'closed_top_level_keys': list(template.keys()),
            'model_families': {
                'text_card': {'object_ids': ['card'], 'inputs': {'text': 'Plain text, at most 400 characters', 'latex': 'Empty or exactly a bound canonical equation, at most 1000 characters'}},
                'timing_interval': {'object_ids': ['window', 'edge', 'margins', 'status'], 'integer_inputs': ['edge_ps', 'setup_ps', 'hold_ps', 'valid_from_ps', 'valid_until_ps']},
                'quadratic_derivative': {'object_ids': ['curve', 'secant', 'tangent', 'margins', 'status'], 'numeric_inputs': ['a', 'b', 'c', 'x', 'h']},
            },
            'constraints': ['Use only supplied content revision, block, and equation IDs.', 'Cover every claim and scene with reviewed-pending segments.', 'Use natural spoken paragraphs without TeX or newlines.', 'Use only the exact keys shown by the template.'],
        },
        'definition_template': template,
    }, ensure_ascii=False, separators=(',', ':'))
    result = generate_json(prompt, cancelled=lambda: cancelled(job.pk))
    if set(result) != {'title', 'parts'} or not isinstance(result['title'], str) or not result['title'].strip() or len(result['title']) > 240:
        raise ValueError('Generated Short proposal has an invalid series envelope.')
    if not isinstance(result['parts'], list) or not 1 <= len(result['parts']) <= 12:
        raise ValueError('Generated Short proposal must contain 1 to 12 parts.')
    selected_ids = set(job.payload['content_revision_ids'])
    prepared = []
    for index, part in enumerate(result['parts'], 1):
        if not isinstance(part, dict) or set(part) != {'title', 'concept', 'definition'}:
            raise ValueError('Generated Short part contains missing or unknown fields.')
        title, concept = part['title'], part['concept']
        if not isinstance(title, str) or not title.strip() or len(title) > 240:
            raise ValueError('Generated Short title is invalid.')
        if not isinstance(concept, str) or not concept.strip() or len(concept) > 2000:
            raise ValueError('Generated Short concept is invalid.')
        definition = copy.deepcopy(part['definition'])
        for claim in definition.get('plan', {}).get('claims', []):
            claim['review'] = 'pending'
        for segment in definition.get('segments', []):
            segment['review'] = 'pending'
        definition = validate_definition(definition, job.course_id, require_review=False, require_current=True)
        referenced = {item['content_revision_id'] for item in definition['content_refs']}
        if not referenced or not referenced <= selected_ids:
            raise ValueError('Generated Short references content outside the selected revisions.')
        prepared.append((index, title.strip(), concept.strip(), definition))
    if cancelled(job.pk):
        raise InterruptedError('Short proposal cancelled.')
    validate_content_selection(job.course_id, job.payload['content_revision_ids'])
    with transaction.atomic():
        series = ShortSeries.objects.create(
            course_id=job.course_id, title=result['title'].strip(),
            parent_revision_id=parent_id, source_revision_ids=job.payload['content_revision_ids'],
        )
        drafts = [ShortDraft.objects.create(
            series=series, order=index, title=title, concept=concept,
            definition=definition, background=pick_background(job.course_id),
        ) for index, title, concept, definition in prepared]
    return {
        'series_id': series.pk,
        'pending_topics': [{'short_id': item.pk, 'title': item.title, 'concept': item.concept, 'status': 'pending_review'} for item in drafts],
        'prompt': {'provider': 'Gemini', 'purpose': 'short_proposal', 'sha256': hashlib.sha256(prompt.encode()).hexdigest()},
    }, {}


def _local_media(url):
    if not isinstance(url, str) or not url.startswith(settings.MEDIA_URL):
        raise ValueError('Short artifact must be a local media URL.')
    path = (settings.MEDIA_ROOT / url.removeprefix(settings.MEDIA_URL)).resolve()
    if not path.is_relative_to(settings.MEDIA_ROOT.resolve()) or not path.is_file():
        raise ValueError('Short artifact is unavailable.')
    return path


def inspect_short_export(path, duration):
    import av
    with av.open(str(path)) as container:
        measured = float(container.duration or 0) / av.time_base
        if abs(measured - duration) > 1 / 30 + .025:
            raise ValueError('Export duration differs from canonical narration.')
        if not container.streams.video or not container.streams.audio:
            raise ValueError('Short export must contain video and narration.')
        video = container.streams.video[0]
        metadata = {
            'duration_seconds': measured, 'fps': float(video.average_rate or 0),
            'frames': video.frames, 'width': video.width, 'height': video.height,
        }
        if (metadata['width'], metadata['height'], metadata['fps'], metadata['frames']) != (1080, 1920, 30.0, math.ceil(duration * 30)):
            raise ValueError('Short export frame geometry, rate or count differs from the canonical schedule.')
        return metadata


def export_job(job):
    from .jobs import cancelled
    from .models import Job
    from .live_export import capture_frames, report_frames
    from .rendering.renderer import _run, ffmpeg_path
    revision = ShortRevision.objects.select_related('short__series').get(
        pk=job.payload['short_revision_id'], short__series__course_id=job.course_id,
    )
    if not verify_short_bundle(revision):
        raise ValueError('The saved Short narration bundle failed integrity validation.')
    root = Path(__file__).resolve().parents[3]
    frontend = root / 'frontend' / 'tldr-frontend'
    script = frontend / 'scripts' / 'export-short.mjs'
    if not script.is_file() or not (frontend / 'dist' / 'index.html').is_file():
        raise ValueError('Build the frontend before exporting a Short.')
    node = shutil.which('node')
    if not node:
        raise ValueError('Node.js is required for local Short export.')
    build_hash = hashlib.sha256()
    for path in sorted((frontend / 'dist').rglob('*')):
        if path.is_file():
            build_hash.update(path.relative_to(frontend).as_posix().encode())
            build_hash.update(path.read_bytes())
    background = revision.manifest['background']
    key = canonical_hash({
        'version': SHORT_EXPORT_VERSION, 'definition': revision.definition,
        'manifest': revision.manifest, 'build': build_hash.hexdigest(),
        'script': _file_hash(script), 'asset_sha256': background['asset_sha256'],
        'offset_seconds': background['offset_seconds'], 'fps': 30,
    })
    folder = settings.MEDIA_ROOT / 'short_exports' / str(revision.pk) / key
    folder.mkdir(parents=True, exist_ok=True)
    movie, completion = folder / 'short.mp4', folder / 'complete.json'
    if movie.is_file() and completion.is_file():
        try:
            record = json.loads(completion.read_text(encoding='utf-8'))
            metadata = inspect_short_export(movie, revision.manifest['duration_seconds'])
            valid = record.get('key') == key and record.get('sha256') == _file_hash(movie) and record.get('fully_decoded') is True and all(record.get(name) == value for name, value in metadata.items())
        except (OSError, ValueError, KeyError, TypeError):
            valid = False
        if valid:
            return {'short_revision_id': revision.pk, 'video_url': settings.MEDIA_URL + movie.relative_to(settings.MEDIA_ROOT).as_posix(), 'sha256': record['sha256'], 'cached': True, 'verification': record}, {}
    request_path = folder / f'request-{job.pk}.json'
    temporary = folder / f'short-{job.pk}.partial.mp4'
    request = {
        'definition': revision.definition, 'manifest': revision.manifest,
        'dist': str(frontend / 'dist'), 'output': str(temporary),
        'ffmpeg': ffmpeg_path(), 'audio': str(_local_media(revision.manifest['audio_url'])),
        'background': str(_local_media(background['url'])), 'fps': 30,
        'width': 1080, 'height': 1920,
        'duration_seconds': revision.manifest['duration_seconds'],
        'evidence': str(folder / f'frame-evidence-{job.pk}.json'),
    }
    request_path.write_text(json.dumps(request), encoding='utf-8')
    stop = lambda: cancelled(job.pk)
    Job.objects.filter(pk=job.pk).update(progress=10, result={'stage': 'portrait_frames'}, updated_at=timezone.now())
    try:
        capture_frames(_run, node, script, request_path, report_frames(job.pk, folder, stop))
        _run([ffmpeg_path(), '-v', 'error', '-xerror', '-i', str(temporary), '-f', 'null', '-'], cancelled=stop, timeout=600)
        metadata = inspect_short_export(temporary, revision.manifest['duration_seconds'])
        if stop():
            raise InterruptedError('Short export cancelled; previous artifacts are preserved.')
        try:
            os.replace(temporary, movie)
        except PermissionError:
            shutil.copyfile(temporary, movie)
            temporary.unlink(missing_ok=True)
        record = {'key': key, 'sha256': _file_hash(movie), 'fully_decoded': True, **metadata}
        temporary_record = folder / f'complete-{job.pk}.partial.json'
        temporary_record.write_text(json.dumps(record, indent=2), encoding='utf-8')
        try:
            os.replace(temporary_record, completion)
        except PermissionError:
            shutil.copyfile(temporary_record, completion)
            temporary_record.unlink(missing_ok=True)
    except BaseException:
        temporary.unlink(missing_ok=True)
        (folder / f'complete-{job.pk}.partial.json').unlink(missing_ok=True)
        raise
    return {'short_revision_id': revision.pk, 'video_url': settings.MEDIA_URL + movie.relative_to(settings.MEDIA_ROOT).as_posix(), 'sha256': record['sha256'], 'cached': False, 'verification': record}, {}


def latest_export(revision):
    from .models import Job
    job = Job.objects.filter(
        course_id=revision.short.series.course_id, kind='short_export', status='complete',
        payload__short_revision_id=revision.pk,
    ).order_by('-id').first()
    return job.result if job else None


def revision_envelope(revision):
    manifest = copy.deepcopy(revision.manifest)
    exported = latest_export(revision)
    if exported:
        try:
            _local_media(exported['video_url'])
            valid = isinstance(exported['sha256'], str) and re.fullmatch(r'[0-9a-f]{64}', exported['sha256']) is not None
        except (ValueError, OSError, KeyError):
            valid = False
        if valid:
            manifest['export'] = {'video_url': exported['video_url'], 'sha256': exported['sha256']}
    short = revision.short
    return {
        'id': revision.pk, 'short_id': short.pk, 'series_id': short.series_id,
        'course_id': short.series.course_id, 'number': revision.number,
        'title': revision.title, 'part_index': short.order,
        'part_count': short.series.shorts.count(), 'definition': revision.definition,
        'manifest': manifest, 'video_url': manifest['export']['video_url'] if manifest.get('export') else None,
    }


def resolve_short_export(revision_id):
    revision = ShortRevision.objects.select_related('short__series').get(pk=revision_id)
    evidence = revision.manifest.get('evidence', {})
    if evidence.get('reviewer_type') != 'human':
        raise ValueError('YouTube publishing requires a Short compiled from an explicit human review.')
    short = revision.short
    definition, identity = definition_source_snapshot(
        revision.definition, short.series.course_id, require_review=True,
    )
    expected = {
        'version': 1, 'draft_version': short.version, **identity,
        'reviewer_type': 'human',
    }
    if (definition != short.definition or short.review_decision != 'approve'
            or short.reviewed_version != short.version
            or short.review_snapshot != expected or evidence != expected):
        raise ValueError('YouTube publishing requires the current explicit human review bound to this Short revision.')
    exported = latest_export(revision)
    if not exported or not exported.get('video_url') or not exported.get('sha256'):
        raise ValueError('This Short revision has no completed export.')
    path = _local_media(exported['video_url'])
    digest = _file_hash(path)
    if digest != exported['sha256']:
        raise ValueError('The completed Short export failed its integrity check.')
    asset = BackgroundAsset.objects.get(pk=revision.manifest['background']['asset_id'], course_id=revision.short.series.course_id)
    if asset.creator == GENERATED_CREATOR:
        attribution = 'Background: animated pattern generated by TLDR.'
    else:
        attribution = f'Gameplay: {asset.creator}. {asset.license_name}: {asset.license_url} Original: {asset.source_url} Excerpted, muted and cropped.'
    return {'path': path, 'sha256': digest, 'title': revision.title, 'course_id': revision.short.series.course_id, 'attribution': attribution}
