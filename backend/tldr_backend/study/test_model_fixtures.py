import json
from pathlib import Path
from django.test import SimpleTestCase
from .live import evaluate_model


class SharedModelFixturesTests(SimpleTestCase):
    def test_language_independent_model_contract(self):
        fixtures = json.loads((Path(__file__).resolve().parents[3] / 'docs' / 'model-fixtures.json').read_text())
        for case in fixtures['cases']:
            with self.subTest(case=case['name']):
                model = {'kind': case['kind'], 'version': 1, 'inputs': case['inputs']}
                if case.get('invalid'):
                    with self.assertRaises(ValueError):
                        evaluate_model(model)
                else:
                    actual = evaluate_model(model)
                    for key, value in case['expected'].items():
                        self.assertEqual(actual[key], value)
