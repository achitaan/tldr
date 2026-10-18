"""Immutable lesson selection and bounded, complete selected-page evidence.

All selected page text is retained (no retrieval windows). Up to 200 pages may
fit in 70,000 serialized evidence characters; the 120,000-character prompt cap
leaves space for schema/instructions. image_parts supports three images, so
visual-only regions are prioritized; pages without citable text require extraction first.
"""
import json

from .models import Page, Region, Revision, Source

MAX_SCOPE_PAGES = 200
MAX_EVIDENCE_CHARACTERS = 70000
MAX_PROMPT_CHARACTERS = 120000
SCOPE_TOO_LARGE = ('The selected material exceeds the lesson evidence budget. '
                   'Choose a chapter or fewer pages and try again.')


def normalize_scope(value, course_id):
    if not isinstance(value, dict):
        raise ValueError('study_scope must be an object; omit it or use {} for an unscoped lesson.')
    if not value:
        return {}
    if set(value) != {'source_id', 'page_ids', 'label', 'kind'}:
        raise ValueError('study_scope must contain exactly source_id, page_ids, label, and kind.')
    if type(value['source_id']) is not int or value['source_id'] <= 0:
        raise ValueError('study_scope.source_id must be a positive integer.')
    ids = value['page_ids']
    if not isinstance(ids, list) or not 1 <= len(ids) <= MAX_SCOPE_PAGES:
        raise ValueError('Select between 1 and 200 pages; choose a chapter or fewer pages.')
    if any(type(pk) is not int or pk <= 0 for pk in ids) or len(set(ids)) != len(ids):
        raise ValueError('study_scope.page_ids must contain distinct positive integers.')
    label = value['label']
    if not isinstance(label, str) or not label.strip() or len(label) > 240:
        raise ValueError('study_scope.label must contain 1 to 240 characters.')
    if value['kind'] not in ('document', 'chapter', 'pages'):
        raise ValueError('study_scope.kind must be document, chapter, or pages.')
    source = Source.objects.filter(pk=value['source_id'], course_id=course_id, status__in=['ready', 'live']).first()
    if source is None:
        raise ValueError('Choose an available, ready source in this course for study_scope.')
    if Page.objects.filter(pk__in=ids, source=source).count() != len(ids):
        raise ValueError('Every selected page must belong to the study_scope source in this course.')
    return {'source_id': source.pk, 'page_ids': sorted(ids), 'label': label.strip(), 'kind': value['kind']}


def check_scope_citations(scope, citations):
    if not isinstance(citations, list):
        raise ValueError('Invalid citations for study_scope.')
    region_pairs = set()
    for cite in citations:
        if (not isinstance(cite, dict) or type(cite.get('page_id')) is not int
                or cite['page_id'] not in scope['page_ids']
                or ('source_id' in cite and (type(cite['source_id']) is not int or cite['source_id'] != scope['source_id']))
                or 'content_revision_id' in cite or 'block_id' in cite):
            raise ValueError('Citations must use only pages and regions in this lesson study_scope.')
        if 'region_id' in cite:
            region_id = cite['region_id']
            if type(region_id) is not int or region_id <= 0:
                raise ValueError('A cited region must belong to its selected study_scope page.')
            region_pairs.add((region_id, cite['page_id']))
    actual = set(Region.objects.filter(pk__in=[pk for pk, _ in region_pairs], page_id__in=scope['page_ids']).values_list('id', 'page_id'))
    if region_pairs - actual:
        raise ValueError('A cited region must belong to its selected study_scope page.')


def check_scope_context(scope, course_id, context):
    if not context:
        return
    revision = Revision.objects.filter(pk=context.get('revision_id'), lesson__course_id=course_id).select_related('lesson').first()
    # An unscoped/live revision may contain narration based on evidence outside
    # this selection even when its selected scene happens to cite a selected page.
    if revision is None or revision.format != 'legacy_manim' or not revision.lesson.study_scope:
        raise ValueError('Paused context must come from a compatible scoped lesson revision.')
    prior = normalize_scope(revision.lesson.study_scope, course_id)
    if prior['source_id'] != scope['source_id'] or not set(prior['page_ids']).issubset(scope['page_ids']):
        raise ValueError('Paused lesson context is outside this lesson study_scope.')
    check_scope_citations(scope, revision.citations)
    refs = {f"r{c['region_id']}" if c.get('region_id') else f"p{c['page_id']}" for c in revision.citations}
    for chapter in (revision.spec or {}).get('chapters', []):
        for scene in chapter.get('scenes', []):
            if not scene.get('source_refs') or not set(scene['source_refs']).issubset(refs):
                raise ValueError('Paused lesson context has unsupported study_scope references.')
            for obj in scene.get('objects', []):
                if obj.get('source_ref') and obj['source_ref'] not in refs:
                    raise ValueError('Paused lesson context has unsupported study_scope references.')


def scope_evidence(scope, course_id, region_ids=()):
    scope = normalize_scope(scope, course_id)
    if not scope:
        raise ValueError('Scoped evidence requires a nonempty study_scope.')
    if (not isinstance(region_ids, (list, tuple)) or len(region_ids) > 8
            or any(type(pk) is not int or pk <= 0 for pk in region_ids)
            or len(set(region_ids)) != len(region_ids)):
        raise ValueError('Select at most eight distinct region IDs in study_scope.')
    pages = list(Page.objects.filter(pk__in=scope['page_ids'], source_id=scope['source_id']).select_related('source').order_by('number', 'id'))
    if len(pages) != len(scope['page_ids']):
        raise ValueError('Selected lesson pages changed. Choose the chapter or pages again.')
    regions = list(Region.objects.filter(pk__in=region_ids, page_id__in=scope['page_ids']).select_related('page__source').order_by('id'))
    if len(regions) != len(region_ids):
        raise ValueError('Selected regions must belong to pages in this lesson study_scope.')
    evidence = []
    for page in pages:
        if not page.text.strip() and not page.image:
            raise ValueError('A selected page has no extracted text or image. Correct the page or choose other pages.')
        if not page.text.strip():
            raise ValueError('A selected page has an image but no citable extracted text. Extract or correct its text before generating a video.')
        evidence.append({'id': f'p{page.id}', 'page_id': page.id, 'source_id': page.source_id,
                         'source_title': page.source.title, 'page_number': page.number, 'text': page.text})
    for region in regions:
        evidence.append({'id': f'r{region.id}', 'page_id': region.page_id, 'region_id': region.id,
                         'source_id': region.page.source_id, 'source_title': region.page.source.title,
                         'page_number': region.page.number, 'text': region.text})
    images = {page.id for page in pages if page.image}
    visual_only = [item for item in evidence if not item['text'].strip() and item['page_id'] in images]
    if len(visual_only) > 3:
        raise ValueError('The selection needs more than three visual-only images. Choose a chapter or fewer pages/regions.')
    # Keep all evidence; only image preparation order changes. Text-bearing page
    # images are auxiliary because their complete extracted text is supplied.
    visual_ids = {item['id'] for item in visual_only}
    ordered = visual_only + [item for item in evidence if item['id'] not in visual_ids]
    # Reserve image_supplied flags added by image_parts, so the create-time
    # limit also bounds the actual evidence JSON sent by the worker.
    remaining_images = 3
    sized = []
    for item in ordered:
        has_image = remaining_images > 0 and item['page_id'] in images
        sized.append(item | ({'image_supplied': True} if has_image else {}))
        remaining_images -= int(has_image)
    if len(json.dumps(sized, ensure_ascii=False)) > MAX_EVIDENCE_CHARACTERS:
        raise ValueError(SCOPE_TOO_LARGE)
    return ordered


SCOPED_LIVE_GENERATION_UNAVAILABLE = ('Scoped live proposals require block-level selection. '
    'Use Generate video for selected source pages, or author a scope-bound live draft.')


def check_live_definition_scope(lesson, definition):
    """A saved lecture boundary also applies to manually authored live drafts."""
    if not lesson.study_scope:
        return
    from .content_models import ContentRevision
    scope = normalize_scope(lesson.study_scope, lesson.course_id)
    pages = set(scope['page_ids'])
    for ref in definition.get('content_refs', []):
        record = ContentRevision.objects.filter(pk=ref['content_revision_id'], source_id=scope['source_id']).first()
        if record is None:
            raise ValueError('Live content references must belong to this lesson study_scope source.')
        blocks = {block['id']: block for block in record.document['blocks']}
        if any(block_id not in blocks or blocks[block_id]['page_id'] not in pages for block_id in ref['block_ids']):
            raise ValueError('Live content blocks must belong to pages in this lesson study_scope.')
