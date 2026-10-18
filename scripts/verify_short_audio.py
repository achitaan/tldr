"""Measure saved PCM narration; this does not assess intelligibility or human listening."""
import argparse
import array
import audioop
import hashlib
import json
import math
from pathlib import Path
import urllib.request
import wave

ROOT = Path(__file__).resolve().parents[1]

def db(value):
    return round(20 * math.log10(value / 32768), 3) if value else None

def inspect(revision, media_root):
    relative = revision['manifest']['audio_url'].removeprefix('/media/')
    path = (media_root / relative).resolve()
    assert path.is_relative_to(media_root.resolve())
    with wave.open(str(path), 'rb') as stream:
        assert (stream.getnchannels(), stream.getsampwidth(), stream.getframerate()) == (1, 2, 16000)
        count = stream.getnframes()
        data = stream.readframes(count)
    assert len(data) == count * 2
    duration = count / 16000
    assert abs(duration - revision['manifest']['duration_seconds']) < 1 / 16000
    samples = array.array('h', data)
    saturated = sum(abs(value) >= 32760 for value in samples)
    # Twenty-millisecond RMS windows; -45 dBFS marks quiet, not a speech classifier.
    levels = [audioop.rms(data[index:index + 640], 2) for index in range(0, len(data), 640)]
    quiet_limit = 32768 * 10 ** (-45 / 20)
    longest = current = 0
    for value in levels:
        current = current + 1 if value < quiet_limit else 0
        longest = max(longest, current)
    assert saturated == 0, 'Narration reaches PCM saturation.'
    assert audioop.rms(data, 2) > 100, 'Narration has unexpectedly little signal.'
    assert longest * .02 < 3, 'Narration has a quiet interval of at least three seconds.'
    return {'short_revision':revision['id'],'file_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'pcm_sha256':hashlib.sha256(data).hexdigest(),'duration_seconds':duration,'peak_dbfs':db(audioop.max(data,2)),'rms_dbfs':db(audioop.rms(data,2)),'mean_sample_offset':audioop.avg(data,2),'saturated_samples':saturated,'longest_quiet_window_seconds':round(longest*.02,3),'quiet_threshold_dbfs':-45,'scope':'PCM integrity and signal quality only; pronunciation, intelligibility and human listening are unassessed.'}

if __name__ == '__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--revisions', nargs='+', type=int, default=[1,2,3])
    args=parser.parse_args()
    media=ROOT/'artifacts/live-data/media'
    reports=[]
    for value in args.revisions:
        with urllib.request.urlopen(f'http://127.0.0.1:8766/api/short-revisions/{value}/') as response:
            reports.append(inspect(json.load(response),media))
    destination=ROOT/'artifacts/shorts-browser/narration-quality.json'
    destination.write_text(json.dumps(reports,indent=2),encoding='utf-8')
    print(json.dumps(reports,indent=2))
