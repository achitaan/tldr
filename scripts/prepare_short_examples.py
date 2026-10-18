"""Install the authored timing Shorts without calling a generation provider.

Default installation leaves drafts pending. --independent-review-note records
an actual independent reference review, never a human approval or listening test.
"""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend' / 'tldr_backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'tldr_backend.settings')
import django
django.setup()
from django.conf import settings
from django.db import transaction
from study.models import Course, Job, Revision
from study.shorts_models import BackgroundAsset, ShortDraft, ShortSeries
from study.shorts import install_independent_reference_review


def definitions():
    base = json.loads((settings.DATA_ROOT / 'reference-examples' / 'timing-definition.json').read_text(encoding='utf-8'))
    scripts = json.loads((ROOT / 'examples' / 'shorts' / 'timing_scripts.json').read_text(encoding='utf-8'))
    result = []
    for part in scripts['parts']:
        definition = copy.deepcopy(base)
        definition['title'] = part['title']
        definition['plan']['goal'] = part['title']
        definition['plan']['claims'][0]['text'] = {
            'setup': 'The course places setup at the receiving master and requires stability before sampling.',
            'hold': 'The course has a separate hold inequality; hold concerns stability after sampling.',
            'boundary': 'The course bus inequalities retain their own delay terms, separate from this simplified interval model.',
        }[part['focus']]
        definition['practice'] = []
        normal = copy.deepcopy(base['scenes'][0])
        normal['id'], normal['title'] = 'normal', part['title']
        other = copy.deepcopy(normal)
        other['id'] = 'comparison'
        if part['focus'] == 'setup':
            other['title'] = 'Arriving at nine misses the setup boundary'
            other['model']['inputs']['valid_from_ps'] = 9000
            sequence = ['normal'] * 8 + ['comparison'] * 4 + ['normal'] * 3
        elif part['focus'] == 'hold':
            other['title'] = 'Validity ending at 10.5 misses hold'
            other['model']['inputs']['valid_until_ps'] = 10500
            sequence = ['normal'] * 9 + ['comparison'] * 4 + ['normal'] * 2
        else:
            normal['model']['inputs'].update(valid_from_ps=8000, valid_until_ps=11000)
            other['title'] = 'One picosecond late fails the boundary'
            other['model']['inputs'].update(valid_from_ps=8001, valid_until_ps=11000)
            sequence = ['normal'] * 6 + ['comparison'] * 3 + ['early-end', 'baseline'] + ['normal'] * 4
        definition['scenes'] = [normal, other]
        if part['focus'] == 'boundary':
            early = copy.deepcopy(normal)
            early['id'], early['title'] = 'early-end', 'One picosecond early fails hold'
            early['model']['inputs'].update(valid_from_ps=8000, valid_until_ps=10999)
            baseline = copy.deepcopy(base['scenes'][0])
            baseline['id'], baseline['title'] = 'baseline', 'Two nanoseconds setup margin, one hold'
            definition['scenes'].extend([early, baseline])
        definition['segments'] = []
        claims = {
            'setup': ['endpoint','endpoint','illustration','illustration','containment','illustration','containment','margins','illustration','margins','margins','containment','endpoint','containment','containment'],
            'hold': ['endpoint','endpoint','endpoint','illustration','illustration','containment','illustration','containment','margins','illustration','endpoint','margins','containment','containment','endpoint'],
            'boundary': ['margins','margins','illustration','containment','margins','containment','illustration','margins','margins','margins','margins','illustration','illustration','endpoint','margins'],
        }[part['focus']]
        for index, text in enumerate(part['phrases']):
            claim = claims[index]
            definition['segments'].append({'id': f'phrase-{index + 1}', 'scene_id': sequence[index], 'text': text,
                'claim_ids': [claim], 'equation_ids': [], 'visual': {'focus': 'margins', 'reveal': ['window', 'edge', 'margins', 'status'], 'transition_seconds': 0},
                'pronunciations': [], 'review': 'accepted'})
        course_index, required_index, margin_index, assumptions_index = {
            'setup': (1, 4, 7, 2), 'hold': (2, 5, 8, 2), 'boundary': (13, 3, 4, 11),
        }[part['focus']]
        definition['bindings'] = []
        for ref in definition['content_refs']:
            for block_id in ref['block_ids']:
                index = course_index if block_id.startswith('ece-') else required_index if block_id == 'interval-required' else margin_index if block_id == 'interval-margins' else assumptions_index
                definition['bindings'].append({'content_revision_id': ref['content_revision_id'], 'block_id': block_id, 'segment_id': f'phrase-{index + 1}'})
        result.append(definition)
    return scripts['title'], result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--course', type=int, default=8)
    parser.add_argument('--independent-review-note', default='')
    parser.add_argument('--compile', action='store_true')
    parser.add_argument('--refresh-pending-reference', action='store_true')
    args = parser.parse_args()
    course = Course.objects.get(pk=args.course)
    title, parts = definitions()
    backgrounds = json.loads((settings.DATA_ROOT / 'short-backgrounds.json').read_text(encoding='utf-8'))['backgrounds']
    assets = []
    for entry in backgrounds:
        asset, _ = BackgroundAsset.objects.get_or_create(course=course, sha256=entry['sha256'], defaults={
            'title': entry['title'], 'creator': entry['creator'], 'source_url': entry['source_url'],
            'license_name': entry['license'], 'license_url': entry['license_url'],
            'file': Path(entry['path']).relative_to(settings.MEDIA_ROOT).as_posix(), 'width': 1280, 'height': 720,
            'duration_seconds': entry['duration_seconds'],
        })
        assets.append(asset)
    parent = next((revision for revision in Revision.objects.filter(lesson__course=course, format='live_scene_v1')
                   if 'setup and hold' in revision.live_definition.get('title', '')), None)
    with transaction.atomic():
        series, _ = ShortSeries.objects.get_or_create(course=course, title=title, defaults={
            'parent_revision': parent, 'source_revision_ids': [ref['content_revision_id'] for ref in parts[0]['content_refs']]})
        shorts = []
        for index, definition in enumerate(parts, 1):
            short, created = ShortDraft.objects.get_or_create(series=series, order=index, defaults={
                'title': definition['title'], 'concept': definition['plan']['goal'], 'definition': definition, 'background': assets[index - 1]})
            if not created and short.definition != definition:
                if args.refresh_pending_reference and short.version == 1 and not short.review_snapshot and not short.revisions.exists():
                    short.definition = definition
                    short.save(update_fields=['definition', 'updated_at'])
                else:
                    raise ValueError('Existing reference draft differs; inspect edits rather than overwriting them.')
            if args.independent_review_note:
                install_independent_reference_review(short, short.version, args.independent_review_note,
                    reviewer='Independent reference reviewer (see review note)',
                    review_artifact_sha256=hashlib.sha256((ROOT / 'examples' / 'shorts' / 'timing_scripts.json').read_bytes()).hexdigest())
            if args.compile and not short.revisions.exists():
                Job.objects.get_or_create(course=course, kind='short_compile', payload={'short_id': short.pk, 'version': short.version}, status='queued')
            shorts.append({'id': short.pk, 'title': short.title, 'version': short.version})
    output = {'series_id': series.pk, 'course_id': course.pk, 'shorts': shorts}
    (settings.DATA_ROOT / 'reference-short-series.json').write_text(json.dumps(output, indent=2), encoding='utf-8')
    print(json.dumps(output, indent=2))


if __name__ == '__main__':
    main()
