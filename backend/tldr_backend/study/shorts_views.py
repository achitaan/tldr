"""Course-scoped HTTP API for editable Shorts and immutable revisions."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .live import _closed, _integer, _number, _text, validate_definition
from .models import Course, Job, Revision
from .serializers import JobSerializer
from .shorts import (
    approved_identity, invalidate_review, revision_envelope, save_review,
    shuffle as shuffle_short, validate_content_selection,
)
from .shorts_models import BackgroundAsset, ShortDraft, ShortRevision, ShortSeries, ShortSession


def checked(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise ValidationError(str(exc) if isinstance(exc, ValueError) else 'Malformed request.') from exc


def background_envelope(asset):
    if asset is None:
        return None
    return {
        'id': asset.pk, 'course_id': asset.course_id, 'title': asset.title,
        'creator': asset.creator, 'source_url': asset.source_url,
        'license_name': asset.license_name, 'license_url': asset.license_url,
        'url': asset.file.url, 'sha256': asset.sha256, 'width': asset.width,
        'height': asset.height, 'duration_seconds': asset.duration_seconds,
    }


def short_envelope(short):
    latest = short.revisions.order_by('-number').first()
    latest_current = bool(
        latest and short.review_decision == 'approve'
        and short.reviewed_version == short.version
        and latest.definition == short.definition
        and latest.manifest.get('evidence') == short.review_snapshot
    )
    return {
        'id': short.pk, 'series_id': short.series_id,
        'course_id': short.series.course_id, 'title': short.title,
        'concept': short.concept, 'order': short.order, 'version': short.version,
        'definition': short.definition, 'background': background_envelope(short.background),
        'review': {
            'decision': short.review_decision, 'note': short.review_note,
            'reviewed_version': short.reviewed_version, 'snapshot': short.review_snapshot,
        },
        'latest_revision': revision_envelope(latest) if latest else None,
        'latest_revision_current': latest_current,
        'updated_at': short.updated_at,
    }


def series_envelope(series):
    return {
        'id': series.pk, 'course_id': series.course_id, 'title': series.title,
        'parent_revision_id': series.parent_revision_id,
        'content_revision_ids': series.source_revision_ids,
        'created_at': series.created_at,
        'shorts': [short_envelope(item) for item in series.shorts.select_related('background', 'series').all()],
    }


def _parent(course, value):
    if value is None:
        return None
    value = checked(_integer, value, 'parent_revision_id')
    record = Revision.objects.filter(pk=value, lesson__course=course).first()
    if record is None:
        raise ValidationError('parent_revision_id must belong to this course.')
    return record


@api_view(['GET', 'POST'])
def course_series(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    if request.method == 'GET':
        return Response([series_envelope(item) for item in course.short_series.all()])
    allowed = {'title', 'content_revision_ids', 'parent_revision_id', 'parts'}
    if not isinstance(request.data, dict) or set(request.data) - allowed or not {'title', 'content_revision_ids'} <= set(request.data):
        raise ValidationError('Provide title, content_revision_ids, optional parent_revision_id and optional parts.')
    title = checked(_text, request.data['title'], 'title', 240)
    records = checked(validate_content_selection, course.pk, request.data['content_revision_ids'])
    selected_ids = {item.pk for item in records}
    parent = _parent(course, request.data.get('parent_revision_id'))
    parts = request.data.get('parts', [])
    if not isinstance(parts, list) or len(parts) > 12:
        raise ValidationError('parts must contain at most 12 entries.')
    prepared = []
    for index, part in enumerate(parts, 1):
        if not isinstance(part, dict) or set(part) != {'title', 'definition'}:
            raise ValidationError('Each part must contain exactly title and definition.')
        part_title = checked(_text, part['title'], 'part title', 240)
        definition = checked(validate_definition, part['definition'], course.pk, require_review=False, require_current=True)
        referenced = {item['content_revision_id'] for item in definition['content_refs']}
        if not referenced or not referenced <= selected_ids:
            raise ValidationError('Part definitions may reference only the selected content revisions.')
        prepared.append((index, part_title, definition['plan']['goal'], definition))
    with transaction.atomic():
        series = ShortSeries.objects.create(
            course=course, title=title, parent_revision=parent,
            source_revision_ids=request.data['content_revision_ids'],
        )
        for index, part_title, concept, definition in prepared:
            ShortDraft.objects.create(
                series=series, order=index, title=part_title, concept=concept,
                definition=definition, background=course.short_backgrounds.filter(enabled=True).order_by('?').first(),
            )
    return Response(series_envelope(series), status=201)


@api_view(['GET', 'PUT'])
def series_detail(request, series_id):
    series = get_object_or_404(ShortSeries, pk=series_id)
    if request.method == 'PUT':
        checked(_closed, request.data, {'title'}, 'request')
        series.title = checked(_text, request.data['title'], 'title', 240)
        series.save(update_fields=['title'])
    return Response(series_envelope(series))


@api_view(['GET', 'PUT'])
def short_detail(request, short_id):
    short = get_object_or_404(ShortDraft.objects.select_related('series', 'background'), pk=short_id)
    if request.method == 'GET':
        return Response(short_envelope(short))
    if not isinstance(request.data, dict) or set(request.data) - {'version', 'definition', 'title'} or not {'version', 'definition'} <= set(request.data):
        raise ValidationError('Provide version, definition and optional title.')
    version = checked(_integer, request.data['version'], 'version')
    definition = checked(validate_definition, request.data['definition'], short.series.course_id, require_review=False, require_current=True)
    selected_ids = set(short.series.source_revision_ids)
    if not {item['content_revision_id'] for item in definition['content_refs']} <= selected_ids:
        raise ValidationError('Definition references content outside this Short series.')
    title = checked(_text, request.data.get('title', short.title), 'title', 240)
    with transaction.atomic():
        record = ShortDraft.objects.select_for_update().select_related('series', 'background').get(pk=short.pk)
        if record.version != version:
            return Response({'detail': 'The Short changed. Reload before saving.', 'current_version': record.version}, status=409)
        record.version += 1
        record.definition = definition
        record.title = title
        record.concept = definition['plan']['goal']
        invalidate_review(record)
        record.save(update_fields=[
            'version', 'definition', 'title', 'concept', 'review_snapshot',
            'review_decision', 'review_note', 'reviewed_version', 'updated_at',
        ])
    return Response(short_envelope(record))


@api_view(['POST'])
def review(request, short_id):
    short = get_object_or_404(ShortDraft.objects.select_related('series'), pk=short_id)
    checked(_closed, request.data, {'version', 'decision', 'note'}, 'request')
    version = checked(_integer, request.data['version'], 'version')
    try:
        record = checked(save_review, short, version, request.data['decision'], request.data['note'])
    except RuntimeError as exc:
        return Response({'detail': 'The Short changed. Reload before reviewing.', 'current_version': int(str(exc))}, status=409)
    return Response(short_envelope(record))


@api_view(['POST'])
def compile_short(request, short_id):
    if request.data:
        raise ValidationError('Compilation uses the current reviewed draft and takes no overrides.')
    short = get_object_or_404(ShortDraft.objects.select_related('series', 'background'), pk=short_id)
    checked(approved_identity, short)
    if short.background is None:
        raise ValidationError('Register and select local background footage before compiling this Short.')
    with transaction.atomic():
        job = Job.objects.filter(
            course=short.series.course, kind='short_compile', status__in=['queued', 'running'],
            payload__short_id=short.pk, payload__version=short.version,
        ).first()
        if job is None:
            job = Job.objects.create(
                course=short.series.course, kind='short_compile',
                payload={'short_id': short.pk, 'version': short.version},
            )
    return Response({'job': JobSerializer(job).data}, status=202)


@api_view(['POST'])
def shuffle(request, short_id):
    if request.data:
        raise ValidationError('Shuffle takes no overrides.')
    short = get_object_or_404(ShortDraft.objects.select_related('series', 'background'), pk=short_id)
    try:
        record, revision = shuffle_short(short)
    except ValueError as exc:
        raise ValidationError(str(exc)) from exc
    return Response({'short': short_envelope(record), 'revision': revision_envelope(revision) if revision else None})


@api_view(['GET'])
def short_revision(request, revision_id):
    revision = get_object_or_404(ShortRevision.objects.select_related('short__series'), pk=revision_id)
    return Response(revision_envelope(revision))


@api_view(['POST'])
def queue_export(request, revision_id):
    if request.data:
        raise ValidationError('Export uses the immutable Short revision and takes no overrides.')
    revision = get_object_or_404(ShortRevision.objects.select_related('short__series'), pk=revision_id)
    with transaction.atomic():
        job = Job.objects.filter(
            course=revision.short.series.course, kind='short_export', status__in=['queued', 'running'],
            payload__short_revision_id=revision.pk,
        ).first()
        if job is None:
            job = Job.objects.create(
                course=revision.short.series.course, kind='short_export',
                payload={'short_revision_id': revision.pk},
            )
    return Response({'job': JobSerializer(job).data}, status=202)


@api_view(['GET', 'PUT'])
def session(request, series_id):
    series = get_object_or_404(ShortSeries, pk=series_id)
    record = ShortSession.objects.filter(series=series).first()
    if request.method == 'PUT':
        checked(_closed, request.data, {'short_revision_id', 'time_seconds', 'watched_revision_ids'}, 'session')
        revision_id = request.data['short_revision_id']
        revision = None
        maximum = 0
        if revision_id is not None:
            revision_id = checked(_integer, revision_id, 'short_revision_id')
            revision = ShortRevision.objects.filter(pk=revision_id, short__series=series).first()
            if revision is None:
                raise ValidationError('short_revision_id must belong to this series.')
            maximum = revision.manifest['duration_seconds']
        position = checked(_number, request.data['time_seconds'], 'time_seconds', 0, maximum)
        watched = request.data['watched_revision_ids']
        if not isinstance(watched, list) or len(watched) > 1000 or any(type(item) is not int or item <= 0 for item in watched) or len(set(watched)) != len(watched):
            raise ValidationError('watched_revision_ids must contain distinct positive integers.')
        if ShortRevision.objects.filter(pk__in=watched, short__series=series).count() != len(watched):
            raise ValidationError('Every watched revision must belong to this series.')
        with transaction.atomic():
            record, _ = ShortSession.objects.select_for_update().get_or_create(series=series)
            # Older position requests must never erase a naturally ended part.
            record.short_revision = revision
            record.time_seconds = position
            record.watched_revision_ids = sorted(set(record.watched_revision_ids) | set(watched))
            record.save(update_fields=['short_revision', 'time_seconds', 'watched_revision_ids', 'updated_at'])
    return Response({
        'short_revision_id': record.short_revision_id if record else None,
        'time_seconds': record.time_seconds if record else 0,
        'watched_revision_ids': record.watched_revision_ids if record else [],
    })


@api_view(['GET'])
def backgrounds(request):
    value = request.query_params.get('course')
    if value is None:
        raise ValidationError({'course': 'Choose a course.'})
    course_id = checked(_integer, int(value), 'course') if str(value).isdigit() else None
    if course_id is None:
        raise ValidationError({'course': 'A positive integer is required.'})
    get_object_or_404(Course, pk=course_id)
    records = BackgroundAsset.objects.filter(course_id=course_id, enabled=True).order_by('?')
    return Response({'backgrounds': [background_envelope(item) for item in records]})


@api_view(['POST'])
def propose(request, course_id):
    from .provider import configuration
    course = get_object_or_404(Course, pk=course_id)
    allowed = {'content_revision_ids', 'parent_revision_id', 'goal'}
    if not isinstance(request.data, dict) or set(request.data) - allowed or not {'content_revision_ids', 'goal'} <= set(request.data):
        raise ValidationError('Provide content_revision_ids, goal and optional parent_revision_id.')
    records = checked(validate_content_selection, course.pk, request.data['content_revision_ids'])
    goal = checked(_text, request.data['goal'], 'goal', 2000)
    parent = _parent(course, request.data.get('parent_revision_id'))
    config = configuration()
    if not config['generation_enabled']:
        return Response({'detail': 'Generation is unavailable. Configure the approved provider.', 'configuration': config}, status=503)
    job = Job.objects.create(
        course=course, kind='short_propose',
        payload={'content_revision_ids': [item.pk for item in records], 'parent_revision_id': parent.pk if parent else None, 'goal': goal},
    )
    return Response({'job': JobSerializer(job).data, 'pending_topics': []}, status=202)
