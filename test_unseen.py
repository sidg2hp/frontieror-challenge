import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from compare_solvers import quality_delta
from run_unseen import candidate_rank, make_validator, run_bundle, save_json


class UnseenTest(unittest.TestCase):
    def test_checks_json_schema_and_portal_annotations(self):
        validate = make_validator({'type': 'object', 'required': ['amount'],
                                   'properties': {'amount': {'type': 'integer'}}}, 'json-schema')
        with self.assertRaisesRegex(ValueError, 'required'):
            validate({})
        check = make_validator({'route': ['<int> identifier']}, 'annotated')
        check({'route': [9, 10]})
        with self.assertRaisesRegex(ValueError, r'route\[0\]'):
            check({'route': ['bad']})
        with self.assertRaisesRegex(ValueError, 'local fragment'):
            make_validator({'$ref': 'https://example.org/schema'}, 'json-schema')

    def test_selection_prefers_feasibility_then_objective(self):
        good = [{'case': 'a', 'feasible': True, 'seconds': 0.5, 'objective': 5}]
        worse = [{'case': 'a', 'feasible': True, 'seconds': 0.1, 'objective': 6}]
        failed = [{'case': 'a', 'feasible': False}]
        anchors = {'a': 3}
        self.assertGreater(candidate_rank(good, 'minimize', anchors),
                           candidate_rank(worse, 'minimize', anchors))
        self.assertGreater(candidate_rank(worse, 'maximize', anchors),
                           candidate_rank(failed, 'maximize', anchors))

    def test_comparison_rejects_individual_objective_regressions(self):
        def rows(first, second):
            return [{'case': 'a', 'feasible': True, 'objective': first},
                    {'case': 'b', 'feasible': True, 'objective': second}]

        self.assertIsNone(quality_delta(rows(10, 10), rows(8, 40), 'maximize'))
        self.assertIsNone(quality_delta(rows(10, 10), rows(11, 2), 'minimize'))
        self.assertAlmostEqual(quality_delta(rows(10, 10), rows(10, 8), 'minimize'), 0.2)

    def test_freezes_selected_candidate_before_holdout(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            output = root / 'run'
            output.mkdir()
            (root / 'check.py').touch()
            save_json(root / 'dev.json', {'input': 'dev'})
            save_json(root / 'held.json', {'input': 'held-marker'})
            manifest = root / 'problem.json'
            save_json(manifest, {'slug': 'new-family', 'direction': 'minimize', 'statement': 'Example',
                                 'checker': 'check.py', 'instance_schema': {'type': 'object'},
                                 'solution_schema': {'type': 'object'},
                                 'development': [{'id': 'train', 'instance': 'dev.json'}],
                                 'holdout': [{'id': 'held', 'instance': 'held.json'}]})

            def evaluate(code, slug, cases, folder, checker, validate, time_limit):
                if folder.name == 'holdout':
                    self.assertTrue((output / 'selection.json').is_file())
                    self.assertEqual((output / 'solver.py').read_text(), 'second')
                accepted = code == 'second'
                return [{'case': name, 'objective': 2, 'seconds': 0.1, 'feasible': accepted,
                         'error': 'first development diagnostic'} for _, name, _ in cases]

            with patch('run_unseen.generate', side_effect=[('first', {}), ('second', {})]) as gen, \
                    patch('run_unseen.evaluate', side_effect=evaluate):
                self.assertTrue(run_bundle(manifest, output, 3, 512))
            prompts = str(gen.call_args_list)
            self.assertIn('first development diagnostic', prompts)
            self.assertNotIn('held-marker', prompts)
            self.assertEqual(gen.call_count, 2)
            self.assertEqual(hashlib.sha256((output / 'solver.py').read_bytes()).hexdigest(),
                             hashlib.sha256(b'second').hexdigest())


if __name__ == '__main__':
    unittest.main()
