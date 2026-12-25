"""Mix ElevenLabs narration into the sample videos. Uncached lines use credits."""
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import wave

ROOT = Path(__file__).resolve().parents[1]
REELS = ROOT / 'frontend/tldr-frontend/public/sample/reels'
CACHE = ROOT / 'artifacts/sample-narration'
MODEL = 'eleven_multilingual_v2'
RATE = 16000

# Each line covers a pair of 1.5-second animation beats.
LINES = {
    'ghosted': [
        'CPU got left on read by RAM.',
        'Still typing. Grab the data now?',
        'Could be stale! Wait for data valid.',
        'Forty-two. Bro waited for a number.',
    ],
    'delivery': [
        'Bro ate the address. You ordered pizza!',
        'Twelve is where. Pizza is what.',
        'Same with memory. The address picks where.',
        'The data bus brings the value.',
    ],
    'binary': [
        'Forty-two in binary looks cursed.',
        'Each one adds its weight. Start with thirty-two.',
        'Add eight, then two.',
        'Forty-two. Low-key clean.',
    ],
}


def synthesize(text, voice):
    connection = http.client.HTTPSConnection('api.elevenlabs.io', timeout=60)
    try:
        connection.request(
            'POST', f'/v1/text-to-speech/{voice}?output_format=pcm_{RATE}',
            body=json.dumps({'text': text, 'model_id': MODEL}),
            headers={'Content-Type': 'application/json', 'xi-api-key': os.environ['ELEVENLABS_API_KEY']},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f'ElevenLabs returned HTTP {response.status}. Check voice, key and credits.')
        pcm = response.read(RATE * 12 + 1)
    finally:
        connection.close()
    if not pcm or len(pcm) % 2 or pcm.startswith(b'RIFF') or not any(pcm):
        raise ValueError('Expected short, nonempty 16 kHz PCM audio.')
    return pcm


def line_audio(text, voice):
    key = hashlib.sha256(json.dumps([MODEL, voice, RATE, text]).encode()).hexdigest()
    path = CACHE / f'{key}.wav'
    if not path.exists():
        pcm = synthesize(text, voice)
        with wave.open(str(path), 'wb') as stream:
            stream.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
            stream.writeframes(pcm)
    with wave.open(str(path)) as stream:
        duration = stream.getnframes() / stream.getframerate()
    if not 0 < duration <= 4:
        raise ValueError(f'Check timing for {text!r} ({duration:.2f}s)')
    return path, max(1, duration / 2.88)


def mix(source, tracks, output):
    inputs = ['-i', str(source)]
    filters = ['[0:a]volume=0.14[bed]']
    labels = '[bed]'
    for n, (path, speed) in enumerate(tracks):
        inputs.extend(['-i', str(path)])
        filters.append(f'[{n+1}:a]atempo={speed},adelay={3000*n}:all=1[v{n}]')
        labels += f'[v{n}]'
    filters.append(f'{labels}amix=inputs=5:duration=first:normalize=0,alimiter=limit=0.92[mix]')
    subprocess.run(['ffmpeg', '-nostdin', '-loglevel', 'error', *inputs,
                    '-filter_complex', ';'.join(filters), '-map', '0:v', '-map', '[mix]',
                    '-c:v', 'copy', '-c:a', 'aac', '-movflags', '+faststart', str(output)], check=True)


def main():
    config = ROOT / '.env.local'
    if config.exists():
        for line in config.read_text(encoding='utf-8-sig').splitlines():
            name, _, value = line.partition('=')
            if name in ('ELEVENLABS_API_KEY', 'ELEVENLABS_VOICE_ID'):
                os.environ.setdefault(name, value.strip())
    voice = os.getenv('ELEVENLABS_VOICE_ID', '').strip()
    if not os.getenv('ELEVENLABS_API_KEY', '').strip() or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}', voice):
        raise SystemExit('Configure ELEVENLABS_API_KEY and ELEVENLABS_VOICE_ID in .env.local.')
    if not shutil.which('ffmpeg'):
        raise SystemExit('Install FFmpeg before synthesizing.')
    CACHE.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        for name, lines in LINES.items():
            original = CACHE / f'{name}.mp4'
            if not original.exists():
                shutil.copyfile(REELS / original.name, original)
            tracks = [line_audio(text, voice) for text in lines]
            mix(original, tracks, Path(tmp) / original.name)
        for output in Path(tmp).glob('*.mp4'):
            output.replace(REELS / output.name)


if __name__ == '__main__':
    main()
