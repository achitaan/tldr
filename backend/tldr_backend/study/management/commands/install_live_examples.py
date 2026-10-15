"""Install authored reference examples using the production content/compiler path."""
import hashlib
import json

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError

from study.content import create_revision, build_tex_zip
from study.content_models import ContentRevision
from study.live import validate_definition
from study.live_models import LiveDraft
from study.models import Job, Lesson, Page, Source
from study.retrieval import index_page

ECE_DIGEST = 'b795febff84591aff468b4b6c14a8e67e5829f1f8b645f7ffc2f19d599098687'


def block(page, identifier, kind, **fields):
    return {'id': identifier, 'kind': kind, 'page_id': page.id, 'raw': page.original_text,
            'provenance': 'manual', 'review': 'accepted', 'issues': [], **fields}


def content(source, title, blocks):
    document = {'version': 1, 'title': title, 'blocks': blocks}
    previous = ContentRevision.objects.filter(source=source).order_by('-number').first()
    if previous and previous.document == document and previous.accepted:
        return previous
    return create_revision(source.id, previous.id if previous else None, document, True)


def authored_source(course, title, text):
    digest = hashlib.sha256(text.encode()).hexdigest()
    source = Source.objects.filter(course=course, digest=digest).first()
    if source:
        return source, source.pages.get(number=1)
    source = Source(course=course, title=title, kind='text', digest=digest, status='ready',
                    extraction_notes='Authored derived explanation with illustrative values; not original course text.')
    source.original.save('authored-interval.txt', ContentFile(text.encode()), save=False)
    source.save()
    page = Page.objects.create(source=source, number=1, text=text, original_text=text)
    index_page(page)
    return source, page


def reference(record):
    return {'content_revision_id': record.id,
            'block_ids': [item['id'] for item in record.document['blocks']],
            'equation_ids': [item['id'] for item in record.document['blocks'] if item['kind'] == 'equation']
                + [step['id'] for item in record.document['blocks'] for step in item.get('steps', [])]}


def claim(identifier, text, kind, records):
    return {'id': identifier, 'text': text, 'kind': kind,
            'content_revision_ids': [record.id for record in records], 'review': 'accepted'}


def segment(identifier, text, scene, claims, focus, equations):
    return {'id': identifier, 'scene_id': scene, 'text': text, 'claim_ids': claims,
            'equation_ids': equations, 'visual': {'focus': focus, 'reveal': [], 'transition_seconds': .4},
            'pronunciations': [], 'review': 'accepted'}


def install_definition(course, definition):
    validate_definition(definition, course.id)
    lesson, _ = Lesson.objects.get_or_create(course=course, title=definition['title'])
    draft = LiveDraft.objects.filter(lesson=lesson).first()
    if not draft:
        draft = LiveDraft.objects.create(lesson=lesson, definition=definition)
    elif draft.definition != definition:
        draft.definition = definition
        draft.version += 1
        draft.save()
    from study.evidence import create_snapshot, latest_snapshot, publication_gate, proposed_map
    snapshot = latest_snapshot(lesson, draft)
    if snapshot is None:
        proposal = proposed_map(definition, course.id)
        # This is an authored mapping proposal, not a performed human review.
        # The user must inspect source support, prerequisites, derivations and prose.
        snapshot = create_snapshot(lesson, draft, proposal)
    result = {'course_id': course.id, 'lesson_id': lesson.id, 'draft_version': draft.version,
              'snapshot_id': snapshot.pk, 'job_id': None, 'review_status': 'needs_human_review'}
    historical = lesson.revisions.filter(format='live_scene_v1').order_by('-number').first()
    result['historical_revision_id'] = historical.pk if historical else None
    try:
        identity = publication_gate(lesson, definition, draft.version)
    except ValueError as exc:
        result['publication_blocked_reason'] = str(exc)
        return result
    existing = lesson.jobs.filter(kind='live_compile', status__in=['queued', 'running'],
                                  payload__draft_version=draft.version, payload__evidence=identity).first()
    job = existing or Job.objects.create(course=course, lesson=lesson, kind='live_compile',
        payload={'draft_version': draft.version, 'definition': definition, 'evidence': identity})
    result.update(job_id=job.id, review_status='human_reviewed')
    return result


def timing_example(source):
    p22, p26 = source.pages.get(number=22), source.pages.get(number=26)
    course_notes = content(source, 'ECE224: setup at the master and the hold constraint', [
        block(p22, 'ece-heading', 'heading', text='Synchronous Bus: Read, Detailed Diagram, Phase2', level=1),
        block(p22, 'ece-figure22', 'figure', caption='Original page 22. Original colours and geometry are preserved.'),
        block(p22, 'ece-arrival-text', 'paragraph', text='Data is stable at Master after {{ece-arrival}}.',
              inline_math=[{'id': 'ece-arrival', 'latex': r't_{Select}+t_{Access}+t_{PD}^{\max}+t_{PB}^{\max}'}]),
        block(p22, 'ece-setup-text', 'paragraph', text='Data must be stable at Master at least {{ece-setup-time}} before next positive clock edge to be correctly stored in MDR.',
              inline_math=[{'id': 'ece-setup-time', 'latex': r't_{Setup}'}]),
        block(p26, 'ece-hold-heading', 'heading', text='HOLD Constraint:', level=2),
        block(p26, 'ece-hold', 'equation', latex=r't_{PD}^{\min}+t_{PB}^{\min}\geq t_{Hold}+t_{CU}', label='Original page 26'),
        block(p26, 'ece-figure26', 'figure', caption='Original page 26. The inequality is transcribed above; this is not a reconstructed bus simulator.'),
    ])
    text = ('Derived receiving-register interval example. Times are illustrative, in nanoseconds. '
            'Required interval: [e-s,e+h]. Data-valid interval: [a,b]. '
            'Setup margin: e-s-a. Hold margin: b-e-h. Both must be nonnegative. '
            'Choose e=10, s=2, h=1, a=6, b=12. Required interval [8,11], margins 2 and 1. '
            'With a=8.5, the setup margin is -0.5 even though data arrives before the sampling edge. '
            'This simplified receiving-register model does not implement all ECE224 bus-delay constraints.')
    authored, page = authored_source(source.course, 'Derived interval explanation — authored, illustrative', text)
    derived = content(authored, 'A receiving-register interval model', [
        block(page, 'interval-heading', 'heading', text='Derived interval model', level=1, provenance='generated'),
        block(page, 'interval-assumptions', 'paragraph', text=text, provenance='generated'),
        block(page, 'interval-required', 'equation', latex=r'[e-s,\ e+h]\subseteq[a,\ b]', label='Interval containment', provenance='generated'),
        block(page, 'interval-margins', 'equation', latex=r'm_s=e-s-a,\qquad m_h=b-e-h', label='Margins', provenance='generated'),
    ])
    equations = ['interval-required', 'interval-margins', 'ece-hold']
    objects = ['window', 'edge', 'margins', 'status']
    base = {'kind': 'timing_interval', 'version': 1, 'inputs': {'edge_ps': 10000, 'setup_ps': 2000, 'hold_ps': 1000, 'valid_from_ps': 6000, 'valid_until_ps': 12000}}
    scenes = [{'id': identifier, 'title': title, 'model': model, 'object_ids': objects, 'equation_ids': equations,
        'assumptions': ['Illustrative nanosecond values.', 'A simplified receiving-register interval model; not an electrical or full bus simulator.', 'Boundary equality counts as meeting this idealized requirement.']}
        for identifier, title, model in [('interval', 'When is data stable long enough?', base),
            ('late', 'Arriving before the edge can still be too late', {**base, 'inputs': {**base['inputs'], 'valid_from_ps': 8500}})]]
    script = [
        segment('receiving-endpoint', 'The course diagram places the setup requirement at the receiving master. A data-valid signal inside the slave does not mean that data has already reached that register.', 'interval', ['endpoint'], 'edge', ['ece-hold']),
        segment('model-scope', 'To isolate the idea, use a simplified interval model. These numbers are illustrative nanoseconds, not measurements from the course diagram. The vertical line marks sampling at ten nanoseconds.', 'interval', ['illustration'], 'edge', ['interval-required']),
        segment('required-window', 'Setup requires two nanoseconds before sampling, so the left boundary is eight. Hold requires one nanosecond after sampling, so the right boundary is eleven. The entire interval must contain stable data.', 'interval', ['containment'], 'window', ['interval-required']),
        segment('valid-window', 'Here data is valid from six to twelve nanoseconds. This covers the required interval from eight to eleven. Arriving early enough is necessary, and remaining stable afterward matters too.', 'interval', ['containment'], 'window', ['interval-required']),
        segment('margins', 'The setup margin is eight minus six, or two nanoseconds. The hold margin is twelve minus eleven, or one. Both are nonnegative, so this illustrative case passes.', 'interval', ['margins'], 'margins', ['interval-margins']),
        segment('late-arrival', 'Now let the data arrive at eight point five nanoseconds. It still arrives before ten, but misses the required start at eight. Its setup margin is negative one half nanosecond, so it fails.', 'late', ['margins'], 'margins', ['interval-margins']),
        segment('conclusion', 'Return to the original values. The useful test is whether the whole required interval lies inside the valid interval. You can pause and change these boundaries. Resuming restores the saved example before the narration continues.', 'interval', ['containment', 'illustration'], 'window', ['interval-required']),
    ]
    definition = {'version': 1, 'title': 'ECE224 — setup and hold, one complete example', 'purpose': 'short_example', 'style_version': 1,
        'content_refs': [reference(course_notes), reference(derived)], 'plan': {'version': 2,
            'goal': 'Determine whether data meets a receiving-register setup and hold interval.',
            'prerequisites': ['Recognize a sampling edge and a time interval.'],
            'glossary': [{'term': 'Setup', 'meaning': 'Required stability before sampling.'}, {'term': 'Hold', 'meaning': 'Required stability after sampling.'}],
            'claims': [claim('endpoint', 'Course page 22 places setup at the receiving master; page 26 gives the bus hold inequality.', 'source_supported', [course_notes]),
                claim('illustration', 'The numerical values illustrate a simplified receiving-register model.', 'illustrative', [derived]),
                claim('containment', 'The required interval must be contained in the data-valid interval.', 'derived', [derived]),
                claim('margins', 'Both endpoint margins must be nonnegative; equality passes in this model.', 'derived', [derived])]},
        'scenes': scenes, 'segments': script, 'practice': [],
        'bindings': [{'content_revision_id': course_notes.id, 'block_id': 'ece-setup-text', 'segment_id': 'receiving-endpoint'},
                     {'content_revision_id': derived.id, 'block_id': 'interval-required', 'segment_id': 'required-window'},
                     {'content_revision_id': derived.id, 'block_id': 'interval-margins', 'segment_id': 'margins'}]}
    return definition, [course_notes, derived]


def derivative_example(source):
    page = source.pages.order_by('number').first()
    record = content(source, 'Derivative definition: the quadratic worked example', [
        block(page, 'calc-heading', 'heading', text='Example 1: derivative from the definition', level=1),
        block(page, 'calc-function', 'equation', latex=r'f(x)=2x^2-16x+35', label='Source example 1', provenance='embedded'),
        block(page, 'calc-definition', 'equation', latex=r"f'(x)=\lim_{h\to0}\frac{f(x+h)-f(x)}{h}", label='Definition of the derivative', provenance='embedded'),
        block(page, 'calc-steps', 'derivation', steps=[
            {'id': 'calc-difference', 'latex': r'\frac{f(x+h)-f(x)}{h}=4x+2h-16', 'text': 'Expand and cancel for nonzero h.'},
            {'id': 'calc-limit', 'latex': r"f'(x)=4x-16", 'text': 'Take the limit as h approaches zero.'}], provenance='manual'),
    ])
    equation_ids = ['calc-function', 'calc-definition', 'calc-difference', 'calc-limit']
    definition = {'version': 1, 'title': 'Calculus — a secant approaching the derivative', 'purpose': 'short_example', 'style_version': 1,
        'content_refs': [reference(record)], 'plan': {'version': 2,
        'goal': 'Relate the difference quotient to the derivative of the supplied quadratic.',
        'prerequisites': ['Algebraic expansion and the meaning of slope.'],
        'glossary': [{'term': 'Secant', 'meaning': 'The slope between two distinct points.'}],
        'claims': [claim('quadratic-source', 'The source example differentiates two x squared minus sixteen x plus thirty-five.', 'source_supported', [record]),
                   claim('quadratic-derived', 'Expansion gives secant 4x+2h-16 and derivative 4x-16.', 'derived', [record])]},
        'scenes': [{'id': 'quadratic', 'title': 'From secant slope to tangent slope',
                    'model': {'kind': 'quadratic_derivative', 'version': 1, 'inputs': {'a': 2, 'b': -16, 'c': 35, 'x': 3, 'h': .5}},
                    'object_ids': ['curve', 'secant', 'tangent', 'margins', 'status'], 'equation_ids': equation_ids,
                    'assumptions': ['Exact polynomial model.', 'The difference quotient uses nonzero h; h=0 is represented by its analytical limit, not division by zero.']}],
        'segments': [
            segment('function', 'Consider the source example: two x squared minus sixteen x plus thirty-five. At x equals three, the function is five. The curve shows this polynomial.', 'quadratic', ['quadratic-source'], 'curve', ['calc-function']),
            segment('secant', 'Choose a second point one half unit to the right. The line through the two points is a secant. Expanding the difference quotient gives four x plus two h minus sixteen.', 'quadratic', ['quadratic-derived'], 'secant', ['calc-difference']),
            segment('limit', 'At x equals three and h equals one half, the secant slope is negative three. As h approaches zero, the extra two h disappears. The derivative is negative four.', 'quadratic', ['quadratic-derived'], 'tangent', ['calc-limit']),
            segment('inspect', 'Pause to change h and compare the secant with the tangent. Zero itself is excluded from the difference quotient. The tangent uses the separately checked derivative formula. Resume returns to the original example.', 'quadratic', ['quadratic-derived'], 'tangent', ['calc-definition', 'calc-limit'])],
        'practice': [], 'bindings': [{'content_revision_id': record.id, 'block_id': 'calc-steps', 'segment_id': 'secant'}]}
    return definition, [record]


class Command(BaseCommand):
    help = 'Prepare two source-bound authored examples for explicit human evidence review; no AI requests.'

    def handle(self, *args, **options):
        source = Source.objects.filter(digest=ECE_DIGEST).select_related('course').first()
        calculus = Source.objects.filter(kind='web', title__icontains='Definition of the Derivative').select_related('course').first()
        if not source or not calculus:
            raise CommandError('Copy/import the existing ECE224 Part Va PDF and derivative webpage first; no source identities are invented.')
        reports = []
        evidence = settings.DATA_ROOT / 'reference-examples'
        evidence.mkdir(exist_ok=True)
        for name, original, builder in [('timing', source, timing_example), ('derivative', calculus, derivative_example)]:
            definition, records = builder(original)
            result = install_definition(original.course, definition)
            result['content_revision_ids'] = [record.id for record in records]
            reports.append(result)
            (evidence / f'{name}-definition.json').write_text(json.dumps(definition, indent=2), encoding='utf-8')
            for record in records:
                (evidence / f'notes-{record.id}.zip').write_bytes(build_tex_zip(record))
        (evidence / 'installation.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
        self.stdout.write(json.dumps(reports, indent=2))
