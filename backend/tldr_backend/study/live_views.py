"""Local live-lesson endpoints; drafts are editable, completed bundles are immutable."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.http import JsonResponse
from rest_framework.decorators import api_view
from rest_framework.exceptions import ValidationError
from rest_framework.response import Response

from .live import _closed, _integer, _list, _number, _text, invalidate_changed_reviews, validate_definition
from .live_models import LiveDraft, PlaybackSession, PracticeAttempt
from .models import Course, Job, Lesson, Revision
from .serializers import JobSerializer, LessonSerializer, RevisionSerializer


def _checked(callable_, *args, **kwargs):
    try:
        return callable_(*args, **kwargs)
    except (ValueError, TypeError, KeyError, OverflowError) as exc:
        raise ValidationError(str(exc) if isinstance(exc, ValueError) else 'Malformed request.') from exc


def _definition(value, course_id, *, require_review):
    return _checked(validate_definition, value, course_id, require_review=require_review)


def _draft_data(record):
    return {'lesson': record.lesson_id, 'version': record.version, 'definition': record.definition, 'updated_at': record.updated_at}


def _revision(revision_id):
    return get_object_or_404(Revision, pk=revision_id, format='live_scene_v1')


@api_view(['POST'])
def create_lesson(request, course_id):
    course = get_object_or_404(Course, pk=course_id)
    fields = {'title', 'study_scope'} if 'study_scope' in request.data else {'title'}
    _checked(_closed, request.data, fields, 'request')
    title = _checked(_text, request.data['title'], 'title', 240)
    serializer = LessonSerializer(data={'course': course.id, 'title': title,
                                        'study_scope': request.data.get('study_scope', {})})
    serializer.is_valid(raise_exception=True)
    lesson = serializer.save()
    return Response(LessonSerializer(lesson).data, status=201)


@api_view(['GET', 'POST'])
def draft(request, lesson_id):
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    if request.method == 'GET':
        record = LiveDraft.objects.filter(lesson=lesson).first()
        return Response(_draft_data(record)) if record else JsonResponse(None, safe=False)
    _checked(_closed, request.data, {'base_version', 'definition'}, 'request')
    base = request.data['base_version']
    if base is not None:
        _checked(_integer, base, 'base_version')
    definition = _definition(request.data['definition'], lesson.course_id, require_review=False)
    from .lesson_scope import check_live_definition_scope
    _checked(check_live_definition_scope, lesson, definition)
    with transaction.atomic():
        Lesson.objects.select_for_update().get(pk=lesson.pk)
        record = LiveDraft.objects.filter(lesson=lesson).first()
        if (record.version if record else None) != base:
            return Response({'detail': 'The draft changed. Reload before saving.', 'current_version': record.version if record else None}, status=409)
        if record:
            record.version += 1
            record.definition = invalidate_changed_reviews(record.definition, definition)
            record.save(update_fields=['definition', 'version', 'updated_at'])
        else:
            record = LiveDraft.objects.create(lesson=lesson, definition=definition)
    return Response(_draft_data(record), status=200 if base is not None else 201)


@api_view(['POST'])
def validate(request, lesson_id):
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    try:
        _closed(request.data, {'definition'}, 'request')
        definition = validate_definition(request.data['definition'], lesson.course_id)
        from .lesson_scope import check_live_definition_scope
        check_live_definition_scope(lesson, definition)
    except (ValueError, TypeError, KeyError) as exc:
        return Response({'valid': False, 'issues': [str(exc)]})
    return Response({'valid': True, 'issues': []})


@api_view(['POST'])
def compile(request, lesson_id):
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    _checked(_closed, request.data, {'draft_version'}, 'request')
    version = _checked(_integer, request.data['draft_version'], 'draft_version')
    with transaction.atomic():
        Lesson.objects.select_for_update().get(pk=lesson.pk)
        record = get_object_or_404(LiveDraft, lesson=lesson)
        if version != record.version:
            return Response({'detail': 'The draft changed. Reload before compiling.', 'current_version': record.version}, status=409)
        definition = _definition(record.definition, lesson.course_id, require_review=True)
        from .lesson_scope import check_live_definition_scope
        _checked(check_live_definition_scope, lesson, definition)
        from .evidence import publication_gate
        identity = _checked(publication_gate, lesson, definition, version)
        job = lesson.jobs.filter(kind='live_compile', status__in=['queued', 'running'], payload__draft_version=version, payload__evidence=identity).first()
        if job is None:
            job = Job.objects.create(course=lesson.course, lesson=lesson, kind='live_compile', payload={'draft_version': version, 'definition': definition, 'evidence': identity})
    return Response({'job': JobSerializer(job).data}, status=202)


@api_view(['POST'])
def generate(request, lesson_id):
    from .provider import configuration
    from .content_models import ContentRevision
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    if lesson.study_scope:
        from .lesson_scope import SCOPED_LIVE_GENERATION_UNAVAILABLE
        return Response({'detail': SCOPED_LIVE_GENERATION_UNAVAILABLE}, status=409)
    _checked(_closed, request.data, {'goal', 'content_revision_ids', 'model_kind'}, 'request')
    goal = _checked(_text, request.data['goal'], 'goal', 2000)
    ids = _checked(_list, request.data['content_revision_ids'], 'content_revision_ids', 4, 1)
    for value in ids:
        _checked(_integer, value, 'content_revision_id')
    if len(set(ids)) != len(ids) or ContentRevision.objects.filter(pk__in=ids, source__course=lesson.course, accepted=True).count() != len(ids):
        raise ValidationError('Choose distinct accepted content revisions in this course.')
    if request.data['model_kind'] not in ('timing_interval', 'quadratic_derivative'):
        raise ValidationError('Unsupported live model family.')
    config = configuration()
    if not config['generation_enabled']:
        return Response({'detail': 'Generation is unavailable. Configure the existing approved provider or edit a local draft.', 'configuration': config}, status=503)
    job = Job.objects.create(course=lesson.course, lesson=lesson, kind='live_generate',
                             payload={'goal': goal, 'content_revision_ids': ids, 'model_kind': request.data['model_kind']})
    return Response({'job': JobSerializer(job).data, 'disclosure': 'The selected accepted content will be sent to the configured provider. Output is a pending proposal.'}, status=202)


@api_view(['GET'])
def revision(request, revision_id):
    return Response(RevisionSerializer(_revision(revision_id)).data)


@api_view(['GET', 'PUT'])
def session(request, revision_id):
    record = _revision(revision_id)
    if request.method == 'PUT':
        _checked(_closed, request.data, {'time_seconds', 'practice_enabled'}, 'session')
        position = _checked(_number, request.data['time_seconds'], 'time_seconds', 0, record.live_manifest['duration_seconds'])
        if type(request.data['practice_enabled']) is not bool:
            raise ValidationError('practice_enabled must be a boolean.')
        state, _ = PlaybackSession.objects.update_or_create(revision=record,
            defaults={'time_seconds': position, 'practice_enabled': request.data['practice_enabled']})
    else:
        state = PlaybackSession.objects.filter(revision=record).first()
    return Response({'time_seconds': state.time_seconds if state else 0, 'practice_enabled': state.practice_enabled if state else False})


@api_view(['POST'])
def attempts(request, revision_id):
    record = _revision(revision_id)
    _checked(_closed, request.data, {'practice_id', 'action', 'response'}, 'practice attempt')
    practice = next((item for item in record.live_definition['practice'] if item['id'] == request.data['practice_id']), None)
    if not practice or request.data['action'] not in ('attempt', 'hint', 'reveal', 'skip'):
        raise ValidationError('Unknown practice or unsupported action.')
    response = request.data['response']
    if not isinstance(response, str) or len(response) > 4000:
        raise ValidationError('Response must be text of at most 4000 characters.')
    attempt = PracticeAttempt.objects.create(revision=record, practice_id=practice['id'], action=request.data['action'], response=response)
    return Response({'id': attempt.pk, 'practice_id': attempt.practice_id, 'action': attempt.action,
                     'response': attempt.response, 'created_at': attempt.created_at, 'mastery_inferred': False}, status=201)
