"""Offline canonical frame export. Only trusted local app code is executed."""
import hashlib
import json
import math
from pathlib import Path
import shutil

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.decorators import api_view
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError

from .models import Job, Revision
from .rendering.renderer import _run, ffmpeg_path

EXPORT_VERSION = 'svg-capture-1'


def report_frames(job_id, folder, cancelled):
    """Wrap the cancellation poll so Activity follows the frame count of a long export."""
    seen = None

    def poll():
        nonlocal seen
        try:
            record = json.loads((folder / 'progress.json').read_text(encoding='utf-8'))
            percent = 10 + int(85 * record['frame'] / record['total'])
        except (OSError, ValueError, KeyError, TypeError, ZeroDivisionError):
            percent = seen
        if percent != seen:
            seen = percent
            Job.objects.filter(pk=job_id, status='running').update(progress=percent, updated_at=timezone.now())
        return cancelled()
    return poll


def capture_frames(run, node, script, request_path, cancelled):
    """Run a frame-capture script, explaining the one failure a person can fix themselves."""
    try:
        run([node, str(script), str(request_path)], cancelled=cancelled, cwd=str(script.parents[1]), timeout=3600)
    except RuntimeError as exc:
        if 'TLDR_NO_BROWSER' in str(exc):
            raise ValueError('Exporting a video needs Chrome or Chromium. Install one, or set TLDR_CHROMIUM_PATH in .env.local, then try again.') from exc
        raise


def inspect_export(path, duration):
    import av
    with av.open(str(path)) as container:
        measured = float(container.duration or 0) / av.time_base
        if abs(measured - duration) > 1 / 30 + .025:
            raise ValueError('Export duration differs from canonical narration.')
        if not container.streams.video or not container.streams.audio:
            raise ValueError('Export must contain both video and narration.')
        video = container.streams.video[0]
        width, height, fps, frames = video.width, video.height, float(video.average_rate or 0), video.frames
        if (width, height) != (1920, 1080) or fps != 30 or frames != math.ceil(duration * 30):
            raise ValueError('Export frame geometry, rate or count differs from the canonical schedule.')
        return {'duration_seconds': measured, 'fps': fps, 'frames': frames, 'width': width, 'height': height}


@api_view(['POST'])
def queue_export(request, revision_id):
    revision = get_object_or_404(Revision, pk=revision_id, format='live_scene_v1')
    if request.data:
        raise ValidationError('Export uses the canonical saved revision and takes no overrides.')
    from .serializers import JobSerializer
    with transaction.atomic():
        job = revision.lesson.jobs.filter(kind='live_export', status__in=['queued', 'running'], payload__revision_id=revision.id).first()
        if not job:
            job = Job.objects.create(course=revision.lesson.course, lesson=revision.lesson,
                                     kind='live_export', payload={'revision_id': revision.id})
    return Response({'job': JobSerializer(job).data}, status=202)


def export_job(job):
    from .jobs import cancelled
    from .live import canonical_hash, verify_bundle
    revision = Revision.objects.get(pk=job.payload['revision_id'], lesson_id=job.lesson_id, lesson__course_id=job.course_id, format='live_scene_v1')
    manifest = revision.live_manifest
    if not verify_bundle(manifest):
        raise ValueError('The saved narration bundle failed integrity validation.')
    root = Path(__file__).resolve().parents[3]
    frontend = root / 'frontend' / 'tldr-frontend'
    script = frontend / 'scripts' / 'export-live.mjs'
    if not script.is_file() or not (frontend / 'dist' / 'index.html').is_file():
        raise ValueError('Build the frontend before exporting a live lesson.')
    node = shutil.which('node')
    if not node:
        raise ValueError('Node.js is required for local frame export.')
    build_hash = hashlib.sha256()
    for path in sorted((frontend / 'dist').rglob('*')):
        if path.is_file():
            build_hash.update(path.relative_to(frontend).as_posix().encode())
            build_hash.update(path.read_bytes())
    key = canonical_hash({'version': EXPORT_VERSION, 'definition': revision.live_definition,
                          'manifest': manifest, 'build': build_hash.hexdigest(),
                          'script': hashlib.sha256(script.read_bytes()).hexdigest(), 'fps': 30})
    folder = settings.MEDIA_ROOT / 'live_exports' / str(revision.id) / key
    folder.mkdir(parents=True, exist_ok=True)
    movie = folder / 'lesson.mp4'
    completion = folder / 'complete.json'
    if completion.is_file() and movie.is_file():
        try:
            record = json.loads(completion.read_text())
        except (ValueError, OSError):
            record = {}
        if isinstance(record, dict) and record.get('key') == key and record.get('sha256') == hashlib.sha256(movie.read_bytes()).hexdigest():
            try:
                metadata = inspect_export(movie, manifest['duration_seconds'])
                valid = record.get('fully_decoded') is True and all(record.get(name) == value for name, value in metadata.items())
            except (ValueError, OSError):
                valid = False
            if valid:
                return {'revision_id': revision.id, 'video_url': '/media/' + movie.relative_to(settings.MEDIA_ROOT).as_posix(), 'cached': True, 'verification': record}, {}
    # All output paths come from this job, never from the lesson definition.
    request_path = folder / f'request-{job.id}.json'
    temporary = folder / f'lesson-{job.id}.partial.mp4'
    def asset(url):
        if not isinstance(url, str) or not url.startswith('/media/'):
            raise ValueError('Live artifact must be a local media URL.')
        result = (settings.MEDIA_ROOT / url[len('/media/'):]).resolve()
        if not result.is_relative_to(settings.MEDIA_ROOT.resolve()) or not result.is_file():
            raise ValueError('Live artifact is unavailable.')
        return str(result)
    duration = manifest['duration_seconds']
    if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or not 0 < duration <= 1800:
        raise ValueError('Export requires a finite duration no longer than 30 minutes.')
    request_path.write_text(json.dumps({'definition': revision.live_definition, 'manifest': manifest,
        'dist': str(frontend / 'dist'), 'output': str(temporary), 'ffmpeg': ffmpeg_path(),
        'audio': asset(manifest['audio_url']), 'captions': asset(manifest['captions_url']),
        'fps': 30, 'width': 1920, 'height': 1080, 'evidence': str(folder / 'frame-evidence.json')}), encoding='utf-8')
    stop = lambda: cancelled(job.id)
    Job.objects.filter(pk=job.id).update(progress=10, result={'stage': 'canonical_frames'}, updated_at=timezone.now())
    try:
        capture_frames(_run, node, script, request_path, report_frames(job.id, folder, stop))
        # Decode every frame and audio packet, rather than trusting the container header.
        _run([ffmpeg_path(), '-v', 'error', '-xerror', '-i', str(temporary), '-f', 'null', '-'], cancelled=stop, timeout=600)
        metadata = inspect_export(temporary, duration)
        if stop():
            raise InterruptedError('Export cancelled; previous artifacts are preserved.')
    except BaseException:
        # Only this job's incomplete movie is owned here; earlier exports stay intact.
        temporary.unlink(missing_ok=True)
        raise
    temporary.replace(movie)
    record = {'key': key, 'sha256': hashlib.sha256(movie.read_bytes()).hexdigest(),
              'canonical_duration_seconds': duration, 'fully_decoded': True, **metadata}
    completion.write_text(json.dumps(record, indent=2), encoding='utf-8')
    return {'revision_id': revision.id, 'video_url': '/media/' + movie.relative_to(settings.MEDIA_ROOT).as_posix(), 'cached': False, 'verification': record}, {}
