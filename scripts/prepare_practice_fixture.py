"""Prepare optional practice; new publication requires a recorded human evidence review."""
import json
from pathlib import Path
from urllib.request import Request, urlopen

BASE = 'http://127.0.0.1:8766/api'


def api(path, body=None):
    request = Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                      headers={'Content-Type': 'application/json'})
    with urlopen(request, timeout=30) as response:
        return json.load(response)


source = api('/live-revisions/13/')
definition = source['live_definition']
definition['title'] = 'Timing — optional practice verification'
definition['practice'] = [{'id': 'interval-check', 'segment_id': 'receiving-endpoint',
    'question': 'For this illustrative interval, what are the two margins and does it pass?',
    'answer': 'Setup margin is 2 ns and hold margin is 1 ns. Both are nonnegative, so the interval passes.',
    'hints': ['Compare each endpoint of [8,11] ns with [6,12] ns.'],
    'hidden_objects': ['margins', 'status']}]
lesson = next((item for item in api('/lessons/?course=8') if item['title'] == definition['title']), None)
lesson = lesson or api('/courses/8/live-lessons/', {'title': definition['title']})
draft = api(f"/lessons/{lesson['id']}/live-draft/")
if not draft or draft['definition'] != definition:
    draft = api(f"/lessons/{lesson['id']}/live-draft/", {'base_version': draft['version'] if draft else None, 'definition': definition})
evidence = api(f"/lessons/{lesson['id']}/live-evidence/")
if evidence['publication']['allowed']:
    job = api(f"/lessons/{lesson['id']}/live-compile/", {'draft_version': draft['version']})['job']
    result = {'lesson_id': lesson['id'], 'job_id': job['id'], 'review_status': 'human_reviewed'}
else:
    # A historical compiled fixture can still exercise playback without creating a new release.
    jobs = api('/jobs/?course=8')
    historical = next((item for item in jobs if item['lesson'] == lesson['id'] and item['kind'] == 'live_compile'
                       and item['status'] == 'complete' and item.get('result', {}).get('revision_id')), None)
    result = {'lesson_id': lesson['id'], 'job_id': historical['id'] if historical else None,
              'draft_version': draft['version'], 'review_status': 'needs_human_review',
              'historical_playback_only': bool(historical),
              'next_step': 'Inspect the saved draft and evidence in Script editor. Record a real human decision before compiling a new revision.'}
output = Path(__file__).resolve().parents[1] / 'artifacts' / 'practice-fixture.json'
output.write_text(json.dumps(result, indent=2), encoding='utf-8')
print(json.dumps(result))
