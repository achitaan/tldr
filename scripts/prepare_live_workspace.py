"""Copy a local workspace for migration tests without changing its source.

Usage: python scripts/prepare_live_workspace.py --source-data PATH --target-data PATH
The copy includes a consistent SQLite backup and media, but no provider configuration.
"""
import argparse
import hashlib
import json
import shutil
import sqlite3
from pathlib import Path


def digest(path):
    result = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
    return result.hexdigest()


def prepare(source, target):
    source, target = source.resolve(), target.resolve()
    if source == target or source in target.parents or target in source.parents:
        raise ValueError('Source and target must be separate, non-nested directories.')
    if target.exists() and any(target.iterdir()):
        raise ValueError('Target must be empty; an existing workspace is never overwritten.')
    target.mkdir(parents=True, exist_ok=True)
    original = sqlite3.connect((source / 'study.sqlite3').as_uri() + '?mode=ro', uri=True)
    copied = sqlite3.connect(target / 'study.sqlite3')
    try:
        original.backup(copied)
        tables = [row[0] for row in copied.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE 'study_%'")]
        counts = {table: copied.execute('SELECT COUNT(*) FROM "' + table.replace('"', '""') + '"').fetchone()[0] for table in tables}
    finally:
        original.close()
        copied.close()
    media = source / 'media'
    records = {}
    for path in sorted(media.rglob('*')):
        if not path.is_file():
            continue
        if path.is_symlink() or not path.resolve().is_relative_to(media.resolve()):
            raise ValueError('Media contains an unsupported link outside its root.')
        relative = path.relative_to(media)
        destination = target / 'media' / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, destination)
        records[relative.as_posix()] = digest(path)
        if digest(destination) != records[relative.as_posix()]:
            raise ValueError('Copied media does not match its source.')
    report = {'source_data': str(source), 'counts': counts, 'media_sha256': records,
              'database_backup_sha256': digest(target / 'study.sqlite3'), 'configuration_copied': False}
    (target / 'preservation-baseline.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
    print(json.dumps({'target': str(target), 'media_files': len(records), 'counts': counts}))


def verify(baseline):
    record = json.loads(baseline.read_text(encoding='utf-8'))
    root = Path(record['source_data']) / 'media'
    changed = [name for name, expected in record['media_sha256'].items()
               if not (root / name).is_file() or digest(root / name) != expected]
    copy_root = baseline.parent / 'media'
    copied_changed = [name for name, expected in record['media_sha256'].items()
                      if not (copy_root / name).is_file() or digest(copy_root / name) != expected]
    print(json.dumps({'checked': len(record['media_sha256']), 'changed': changed, 'copied_changed': copied_changed}))
    if changed or copied_changed:
        raise SystemExit(1)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-data', type=Path)
    parser.add_argument('--target-data', type=Path)
    parser.add_argument('--verify-baseline', type=Path)
    args = parser.parse_args()
    if args.verify_baseline:
        verify(args.verify_baseline)
    elif args.source_data and args.target_data:
        prepare(args.source_data, args.target_data)
    else:
        parser.error('Provide --source-data and --target-data, or --verify-baseline.')
