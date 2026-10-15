"""Local answer evidence snapshots and review packages. No provider calls."""
import hashlib
import json
from pathlib import Path

from .prompting import prompt_metadata, render_prompt


def digest(value) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()


def evidence_fingerprint(evidence: list, course_id: int) -> str:
    """Re-resolve selected evidence; never accept client-owned source identity."""
    from .content import _accepted_representation, current_source_digest, verify_source_provenance
    from .content_models import ContentRevision
    from .models import Page, Region
    records = []
    for item in evidence:
        page = Page.objects.filter(pk=item['page_id'], source__course_id=course_id).select_related('source').first()
        if not page:
            raise ValueError('Answer evidence was deleted or belongs to another course.')
        if item.get('source_id', page.source_id) != page.source_id:
            raise ValueError('Answer evidence source identity does not match its page.')
        current_text = page.text
        record = {'page': page.id, 'source': page.source_id, 'source_digest': current_source_digest(page.source),
                  'text': page.text, 'original_text': page.original_text}
        if page.image:
            path = Path(page.image.path)
            if not path.is_file():
                raise ValueError('Answer source image is unavailable.')
            record['image_sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        if item.get('region_id') is not None:
            region = Region.objects.filter(pk=item['region_id'], page=page).first()
            if not region:
                raise ValueError('Answer source region is unavailable.')
            record['region'] = {'id': region.id, 'text': region.text,
                                **{key: float(getattr(region, key)) for key in ('x', 'y', 'width', 'height')}}
            current_text = region.text.strip()
        if item.get('content_revision_id') is not None:
            content = ContentRevision.objects.filter(pk=item['content_revision_id'], source=page.source, accepted=True).first()
            latest = ContentRevision.objects.filter(source=page.source, accepted=True).order_by('-number').first()
            if not content or not latest or latest.pk != content.pk or verify_source_provenance(content):
                raise ValueError('Answer transcription evidence is stale or failed provenance checks.')
            block = next((block for block in content.document['blocks'] if block['id'] == item.get('block_id')), None)
            if not block or block['page_id'] != page.pk or block.get('region_id') != item.get('region_id'):
                raise ValueError('Answer references an unknown transcription block.')
            current_text = _accepted_representation(block)
            record['content_revision_id'] = content.pk
            record['document'] = content.document
        supplied = item.get('text')
        if not isinstance(supplied, str) or supplied not in current_text or (not supplied.strip() and current_text.strip()):
            raise ValueError('Answer evidence excerpt changed before its snapshot was bound.')
        records.append(record)
    return digest(records)


def prepare_answer_review(answer, citations, evidence, context):
    """Return a local inspection artifact; preparation does not perform review."""
    payload = {'task': 'Review this candidate against its specific citations and complete supplied evidence. '
                       'Flag unsupported assertions, contradictions, missing conditions and uncertainty. '
                       'Do not treat exact citation identity as proof of semantic support.',
               'candidate_answer': answer, 'citations': citations, 'evidence': evidence,
               'server_resolved_context': context, 'image_pixels_included': False,
               'image_limitation': 'Source images used by the author are not embedded here. Open the preserved local originals before reviewing image-dependent claims.'}
    # Packaging is auxiliary: retain a complete local artifact without discarding
    # a valid answer just because a new review prompt would exceed its bound.
    oversized = len(json.dumps(payload, ensure_ascii=False, allow_nan=False, sort_keys=True)) > 100000
    prompt = None if oversized else render_prompt('review', payload)
    return {'status': 'not_run', 'scientific_correctness_verified': False,
            'answer_sha256': digest(answer), 'evidence_sha256': digest(evidence),
            'prompt': prompt_metadata('review'), 'review_package': {
                'version': 1, 'payload': payload, 'prompt': prompt,
                'prompt_status': 'context_bound_exceeded' if oversized else 'prepared',
                'external_transmission': 'not_performed',
                'limitation': 'Local review package only. Additional provider review requires explicit permission.'}}
