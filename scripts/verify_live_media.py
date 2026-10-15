"""Decode saved live movies and compare fixed-frame evidence to Python models."""
import hashlib
import json
import math
from pathlib import Path
import sqlite3
import sys
import av

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / 'backend' / 'tldr_backend'))
from study.live import evaluate_model

data = root / 'artifacts' / 'live-data'
results = []
with sqlite3.connect((data / 'study.sqlite3').as_uri() + '?mode=ro', uri=True) as database:
    for revision_id in (13, 14):
        definition, manifest = map(json.loads, database.execute('SELECT live_definition, live_manifest FROM study_revision WHERE id=?', (revision_id,)).fetchone())
        jobs = [json.loads(row[0]) for row in database.execute("SELECT result FROM study_job WHERE kind='live_export' AND status='complete' ORDER BY id DESC")]
        result = next(item for item in jobs if item.get('revision_id') == revision_id)
        movie = data / 'media' / result['video_url'].removeprefix('/media/')
        record = json.loads((movie.parent / 'complete.json').read_text())
        assert hashlib.sha256(movie.read_bytes()).hexdigest() == record['sha256']
        with av.open(str(movie)) as stream:
            video = stream.streams.video[0]
            assert (video.width, video.height, float(video.average_rate)) == (1920, 1080, 30)
            frames = sum(1 for _ in stream.decode(video=0))
        with av.open(str(movie)) as stream:
            audio_samples = sum(frame.samples for frame in stream.decode(audio=0))
        assert frames == math.ceil(manifest['duration_seconds'] * 30) and audio_samples > 0
        evidence = json.loads((movie.parent / 'frame-evidence.json').read_text())
        schedule_errors = []
        for segment in manifest['segments']:
            error = min(abs(entry['time'] - segment['start_seconds']) for entry in evidence['evidence'])
            assert error <= 1 / 30 + 1e-9
            schedule_errors.append(error)
        for entry in evidence['evidence']:
            state = entry['state']['state']
            segment = next(item for item in manifest['segments'] if item['start_seconds'] <= entry['time'] < item['end_seconds'])
            assert state['segment']['id'] == segment['id']
            scene = next(item for item in definition['scenes'] if item['id'] == segment['scene_id'])
            expected = evaluate_model(scene['model'])
            actual = state['timing'] if scene['model']['kind'] == 'timing_interval' else state['quadratic']
            for name, value in expected.items():
                assert actual[name] == value, (revision_id, name, value, actual[name])
            assert state['hidden_objects'] == []
        results.append({'revision_id': revision_id, 'movie': str(movie), 'sha256': record['sha256'], 'frames': frames,
            'audio_samples': audio_samples, 'duration_seconds': record['duration_seconds'],
            'maximum_cue_frame_error_ms': max(schedule_errors) * 1000, 'model_samples': len(evidence['evidence']),
            'canonical_only': True, 'fully_decoded': True, 'browser': evidence.get('browser')})
report = {'passed': True, 'exports': results, 'human_listening': 'pending'}
(root / 'artifacts' / 'media-verification.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))
