"""Local evidence snapshots, explicit human review and local review packages."""
from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .evidence import (EvidenceConflict, create_snapshot, current_draft, envelope,
                       human_review, local_review_package)
from .evidence_models import EvidenceSnapshot
from .live import _closed, _integer
from .live_models import LiveDraft
from .live_views import _checked
from .models import Lesson


@api_view(['GET', 'POST'])
def evidence(request, lesson_id):
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    if request.method == 'GET':
        draft = get_object_or_404(LiveDraft, lesson=lesson)
        return Response(envelope(lesson, draft))
    _checked(_closed, request.data, {'draft_version', 'evidence_map'}, 'request')
    version = _checked(_integer, request.data['draft_version'], 'draft_version')
    try:
        with transaction.atomic():
            Lesson.objects.select_for_update().get(pk=lesson.pk)
            draft = current_draft(lesson, version)
            _checked(create_snapshot, lesson, draft, request.data['evidence_map'])
            return Response(envelope(lesson, draft), status=201)
    except EvidenceConflict as exc:
        return Response({'detail': str(exc)}, status=409)


def requested_snapshot(lesson, data):
    version = _integer(data['draft_version'], 'draft_version')
    sid = _integer(data['snapshot_id'], 'snapshot_id')
    if not isinstance(data['definition_hash'], str) or len(data['definition_hash']) != 64:
        raise ValueError('Expected the exact saved definition hash.')
    draft = current_draft(lesson, version, data['definition_hash'])
    snapshot = EvidenceSnapshot.objects.filter(pk=sid, lesson=lesson).first()
    if snapshot is None:
        raise EvidenceConflict('Evidence snapshot is foreign or missing.')
    return draft, snapshot


@api_view(['POST'])
def review(request, lesson_id):
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    _checked(_closed, request.data, {'draft_version', 'snapshot_id', 'definition_hash', 'decision', 'resolutions', 'note'}, 'request')
    try:
        with transaction.atomic():
            Lesson.objects.select_for_update().get(pk=lesson.pk)
            draft, snapshot = requested_snapshot(lesson, request.data)
            # The client cannot choose reviewer_type or submit a provider approval.
            human_review(lesson, draft, snapshot, request.data['decision'], request.data['resolutions'], request.data['note'])
            return Response(envelope(lesson, draft), status=201)
    except EvidenceConflict as exc:
        return Response({'detail': str(exc)}, status=409)
    except (ValueError, TypeError, KeyError) as exc:
        return Response({'detail': str(exc)}, status=400)


@api_view(['POST'])
def semantic_review(request, lesson_id):
    lesson = get_object_or_404(Lesson, pk=lesson_id)
    _checked(_closed, request.data, {'draft_version', 'snapshot_id', 'definition_hash'}, 'request')
    try:
        with transaction.atomic():
            Lesson.objects.select_for_update().get(pk=lesson.pk)
            draft, snapshot = requested_snapshot(lesson, request.data)
            package = local_review_package(lesson, draft, snapshot)
        return Response({'review_package': package, 'disclosure': 'Prepared locally; no AI review performed.'})
    except EvidenceConflict as exc:
        return Response({'detail': str(exc)}, status=409)
    except (ValueError, TypeError, KeyError) as exc:
        return Response({'detail': str(exc)}, status=400)
