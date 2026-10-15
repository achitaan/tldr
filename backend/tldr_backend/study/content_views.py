"""HTTP entry points for structured source content."""

from django.db import IntegrityError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from rest_framework import serializers, status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .content import (
    ContentExportError,
    ContentRevisionConflict,
    ContentShapeError,
    build_tex_zip,
    create_revision,
    propose_extraction,
    serialize_revision,
)
from .content_models import ContentRevision
from .models import Source


def _object_request(data):
    if not isinstance(data, dict):
        raise serializers.ValidationError({"request": "Expected a JSON object."})
    return data


@api_view(["GET", "POST"])
def source_content(request, source_id):
    source = get_object_or_404(Source, pk=source_id)
    if request.method == "GET":
        revisions = ContentRevision.objects.filter(source=source).select_related("source", "parent").order_by("-number")
        return Response([serialize_revision(revision) for revision in revisions])
    data = _object_request(request.data)
    if set(data) != {"base_revision_id", "document", "accept"}:
        raise serializers.ValidationError({"request": "Provide exactly base_revision_id, document and accept."})
    try:
        revision = create_revision(
            source.id,
            data["base_revision_id"],
            data["document"],
            data["accept"],
        )
    except Source.DoesNotExist:
        return Response({"detail": "Source not found."}, status=status.HTTP_404_NOT_FOUND)
    except ContentShapeError as exc:
        return Response({"document": exc.errors}, status=status.HTTP_400_BAD_REQUEST)
    except ContentRevisionConflict as exc:
        latest = ContentRevision.objects.filter(source=source).order_by("-number").values_list("id", flat=True).first()
        return Response({"detail": str(exc), "latest_revision_id": latest}, status=status.HTTP_409_CONFLICT)
    except IntegrityError:
        latest = ContentRevision.objects.filter(source=source).order_by("-number").values_list("id", flat=True).first()
        return Response({"detail": "Content changed while this revision was being saved.", "latest_revision_id": latest}, status=status.HTTP_409_CONFLICT)
    return Response(serialize_revision(revision), status=status.HTTP_201_CREATED)


@api_view(["POST"])
def extract_content(request, source_id):
    source = get_object_or_404(Source, pk=source_id)
    data = _object_request(request.data)
    if data:
        raise serializers.ValidationError({"request": "Extraction takes an empty JSON object."})
    if not source.pages.exists():
        return Response({"detail": "Source has no extracted pages yet."}, status=status.HTTP_409_CONFLICT)
    try:
        proposal = propose_extraction(source)
    except ContentShapeError as exc:
        return Response({"detail": "A safe structured proposal could not be created.", "issues": exc.errors}, status=status.HTTP_422_UNPROCESSABLE_ENTITY)
    return Response(proposal)


@api_view(["GET"])
def export_content_tex(request, revision_id):
    revision = get_object_or_404(ContentRevision.objects.select_related("source"), pk=revision_id)
    try:
        archive = build_tex_zip(revision)
    except ContentExportError as exc:
        return Response(
            {"detail": "Content cannot be exported safely.", "errors": exc.errors},
            status=status.HTTP_422_UNPROCESSABLE_ENTITY,
        )
    response = HttpResponse(archive, content_type="application/zip")
    response["Content-Disposition"] = f'attachment; filename="content-{revision.id}.zip"'
    response["Content-Length"] = str(len(archive))
    return response
