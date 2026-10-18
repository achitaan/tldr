"""Independently decode completed portrait exports and compare canonical checkpoints."""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend' / 'tldr_backend'))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'tldr_backend.settings')
import django
django.setup()
import av
from PIL import Image, ImageChops, ImageStat
from django.conf import settings
from study.models import Job
from study.live import evaluate_model
from study.shorts_models import ShortRevision


def verify(job_id):
    job = Job.objects.get(pk=job_id, kind='short_export', status='complete')
    revision = ShortRevision.objects.get(pk=job.payload['short_revision_id'])
    movie = (settings.MEDIA_ROOT / job.result['video_url'].removeprefix(settings.MEDIA_URL)).resolve()
    assert movie.is_relative_to(settings.MEDIA_ROOT.resolve())
    completion = json.loads(movie.with_name('complete.json').read_text())
    digest = hashlib.file_digest(movie.open('rb'), 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(movie.read_bytes()).hexdigest()
    assert digest == completion['sha256'] == job.result['sha256'] and completion['fully_decoded'] is True
    evidence = json.loads(movie.with_name(f'frame-evidence-{job_id}.json').read_text())
    checkpoints = {item['frame']: item for item in evidence['evidence']}
    comparisons = []
    with av.open(str(movie)) as container:
        stream = container.streams.video[0]
        assert (stream.width, stream.height, float(stream.average_rate)) == (1080,1920,30)
        count = 0
        for count, frame in enumerate(container.decode(video=0), 1):
            index = count - 1
            if index not in checkpoints:
                continue
            point = checkpoints[index]
            assert abs(float(frame.time) - point['time']) <= 1/30
            state = point['state']['state']
            expected_model = evaluate_model(state['scene']['model'])
            assert all(state['timing'][key] == value for key, value in expected_model.items())
            background = revision.manifest['background']
            expected = (background['offset_seconds'] + point['time']) % background['duration_seconds']
            assert abs(point['state']['background_time'] - expected) <= 1/30
            with Image.open(movie.parent / 'frames' / f'frame-{index:05d}.png') as original:
                difference = ImageChops.difference(original.convert('RGB'), frame.to_image().convert('RGB'))
                error = sum(ImageStat.Stat(difference).mean) / 3
                assert error < 10, (index, error)
            comparisons.append({'frame':index,'time':float(frame.time),'mean_pixel_error_255':error})
        assert count == math.ceil(revision.manifest['duration_seconds'] * 30) == completion['frames']
    with av.open(str(movie)) as container:
        audio = container.streams.audio[0]
        samples = sum(frame.samples for frame in container.decode(audio=0))
        decoded_seconds = samples / audio.rate
        assert abs(decoded_seconds - revision.manifest['duration_seconds']) < .1
    return {'job':job_id,'short_revision':revision.pk,'movie':str(movie),'sha256':digest,'fully_decoded':True,'frames':count,'width':1080,'height':1920,'fps':30,'narration_seconds':revision.manifest['duration_seconds'],'decoded_audio_seconds':decoded_seconds,'checkpoints':comparisons}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jobs', nargs='+', type=int, required=True)
    args = parser.parse_args()
    results = [verify(value) for value in args.jobs]
    destination = ROOT / 'artifacts' / 'shorts-browser' / 'export-verification.json'
    destination.write_text(json.dumps(results, indent=2), encoding='utf-8')
    print(json.dumps([{key:value for key,value in item.items() if key != 'checkpoints'} for item in results], indent=2))
