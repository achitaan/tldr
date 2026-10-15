"""Score supplied review reports against local hand-labelled cases; never calls an LLM.

Input: {mode:mocked|human|provider, provenance:{...}, results:[{case_id,verdict,reason}]}.
Modes are caller-reported; this tool cannot authenticate who produced a report.
"""
import argparse
import json
from pathlib import Path


def evaluate(cases, supplied):
    if not isinstance(supplied, dict) or supplied.get('mode') not in ('mocked', 'human', 'provider'):
        raise ValueError('Report must state mocked, human or provider mode.')
    results = supplied.get('results')
    if not isinstance(results, list):
        raise ValueError('Expected a results array.')
    indexed = {}
    for result in results:
        if not isinstance(result, dict) or set(result) != {'case_id', 'verdict', 'reason'}:
            raise ValueError('Each result needs exactly case_id, verdict and reason.')
        if not isinstance(result['case_id'], str) or result['case_id'] in indexed or result['verdict'] not in ('supported', 'unsupported', 'uncertain') or not isinstance(result['reason'], str) or not result['reason'].strip():
            raise ValueError('Invalid or duplicate case assessment.')
        indexed[result['case_id']] = result
    known = {case['id'] for case in cases['cases']}
    if set(indexed) - known:
        raise ValueError('Report contains unknown case IDs.')
    findings = []
    for case in cases['cases']:
        result = indexed.get(case['id'])
        findings.append({'case_id': case['id'], 'category': case['category'],
                         'passed': bool(result and result['verdict'] in case['expected_verdicts']),
                         'observed': result['verdict'] if result else 'missing',
                         'expected': case['expected_verdicts']})
    return {'mode': supplied['mode'], 'provenance': supplied.get('provenance', {}),
            'provenance_authenticated': False, 'passed': all(item['passed'] for item in findings),
            'cases_passed': sum(item['passed'] for item in findings), 'cases_total': len(findings),
            'findings': findings, 'scientific_correctness_verified': False,
            'limitation': 'Agreement with this small labelled set does not prove general factual or teaching quality.'}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reports', type=Path, required=True)
    parser.add_argument('--cases', type=Path, default=Path(__file__).resolve().parents[1] / 'docs/evidence-review-cases.json')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    report = evaluate(json.loads(args.cases.read_text(encoding='utf-8')), json.loads(args.reports.read_text(encoding='utf-8')))
    text = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(text, encoding='utf-8')
    print(text)
    raise SystemExit(0 if report['passed'] else 1)
