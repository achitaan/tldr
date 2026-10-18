"""Curate three muted excerpts of an explicitly reusable creator recording.

Download the source separately. This command never downloads or executes URLs.
It writes only beneath the isolated DATA_ROOT and records source attribution.
"""
import argparse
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
from study.rendering.renderer import _run, ffmpeg_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--metadata', type=Path, required=True)
    args = parser.parse_args()
    info = json.loads(args.metadata.read_text(encoding='utf-8'))
    if info.get('id') != 'ZCPt78a1eLc' or 'Creative Commons' not in info.get('license', ''):
        raise ValueError('This curated recipe requires the reviewed Creative Commons source metadata.')
    folder = settings.MEDIA_ROOT / 'short_backgrounds'
    folder.mkdir(parents=True, exist_ok=True)
    source_hash = hashlib.sha256(args.source.read_bytes()).hexdigest()
    entries = []
    for index, start in enumerate((15, 90, 165), 1):
        destination = folder / f'batty-parkour-{index}.mp4'
        if not destination.exists():
            temporary = folder / f'batty-parkour-{index}.partial.mp4'
            _run([ffmpeg_path(), '-y', '-v', 'error', '-ss', str(start), '-i', str(args.source.resolve()),
                  '-t', '60', '-an', '-vf', 'scale=1280:720,fps=30', '-c:v', 'libx264',
                  '-preset', 'fast', '-crf', '22', '-pix_fmt', 'yuv420p', '-movflags', '+faststart', str(temporary)], cancelled=lambda: False, timeout=300)
            temporary.replace(destination)
        entries.append({'id': f'batty-parkour-{index}', 'path': str(destination),
                        'url': '/media/short_backgrounds/' + destination.name,
                        'creator': "Batty's Free Footage", 'title': f'Minecraft parkour — excerpt {index}',
                        'source_url': 'https://www.youtube.com/watch?v=ZCPt78a1eLc',
                        'license': 'CC BY 3.0', 'license_url': 'https://creativecommons.org/licenses/by/3.0/',
                        'attribution': "Gameplay: Batty's Free Footage, Creative Commons Attribution 3.0. Excerpted, muted and cropped. https://www.youtube.com/watch?v=ZCPt78a1eLc",
                        'duration_seconds': 60, 'sha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
                        'source_sha256': source_hash, 'source_start_seconds': start})
    record = {'source': {key: info.get(key) for key in ('id', 'title', 'uploader', 'webpage_url', 'license')}, 'backgrounds': entries}
    output = settings.DATA_ROOT / 'short-backgrounds.json'
    output.write_text(json.dumps(record, indent=2), encoding='utf-8')
    print(output)


if __name__ == '__main__':
    main()
