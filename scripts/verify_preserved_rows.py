"""Read-only final comparison of original records to the isolated migrated copy.

This compares current original rows, not a retroactive pre-migration snapshot.
Rows added to either workspace are reported separately. No connection can write.
"""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--original', type=Path, required=True)
parser.add_argument('--copy', type=Path, required=True)
parser.add_argument('--output', type=Path, required=True)
args = parser.parse_args()
report = {'method': 'current original versus migrated copy, common original columns by primary key', 'tables': {}}
with sqlite3.connect(args.original.resolve().as_uri() + '?mode=ro', uri=True) as original, sqlite3.connect(args.copy.resolve().as_uri() + '?mode=ro', uri=True) as copied:
    for table in ['study_course', 'study_source', 'study_page', 'study_region', 'study_revision', 'study_studyitem', 'study_conversation', 'study_message', 'study_lesson']:
        columns = [row[1] for row in original.execute(f'PRAGMA table_info({table})')]
        select = ','.join('"' + name + '"' for name in columns)
        left = {row[0]: list(row) for row in original.execute(f'SELECT {select} FROM {table}')}
        right = {row[0]: list(row) for row in copied.execute(f'SELECT {select} FROM {table}')}
        missing = sorted(left.keys() - right.keys())
        changed = sorted(key for key in left.keys() & right.keys() if left[key] != right[key])
        digest = hashlib.sha256(json.dumps(left, sort_keys=True).encode()).hexdigest()
        report['tables'][table] = {'original_count': len(left), 'copied_count': len(right), 'original_rows_sha256': digest, 'changed_ids': changed, 'missing_ids': missing, 'added_ids': sorted(right.keys() - left.keys())}
report['passed'] = all(not row['changed_ids'] and not row['missing_ids'] for row in report['tables'].values())
args.output.write_text(json.dumps(report, indent=2), encoding='utf-8')
print(json.dumps(report, indent=2))
raise SystemExit(0 if report['passed'] else 1)
