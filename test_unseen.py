import hashlib
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from compare_solvers import quality_delta
from feasible_primitives import best_fit_bins, capacitated_bisection, capacity_quadratic_selection
from run_unseen import candidate_rank, make_validator, recipe_for, run_bundle, save_json


class UnseenTest(unittest.TestCase):
    def test_quadratic_selection_respects_remaining_capacity_and_counts_both_directions(self):
        weights = [4, 3, 8]
        profits = [[10, 3, 100], [3, 9, 100], [100, 100, 200]]
        flags, objective = capacity_quadratic_selection(weights, profits, 7)
        self.assertEqual(flags, [1, 1, 0])
        self.assertEqual(objective, 25)

    def test_bisection_reconstructs_an_exact_weight_without_reusing_nodes(self):
        weights = [2, 8, 4, 6, 4]
        edges = [(0, 1), (1, 3), (2, 4)]
        costs = [10, 2, 6]
        first, second, objective = capacitated_bisection(weights, edges, costs, 12)
        self.assertIn(0, first)
        self.assertEqual(sorted(first + second), list(range(len(weights))))
        self.assertEqual(sum(weights[i] for i in first), 12)
        self.assertEqual(sum(weights[i] for i in second), 12)
        self.assertEqual(objective, sum(cost for (a, b), cost in zip(edges, costs)
                                        if (a in first) != (b in first)))

    def test_packing_preserves_original_ids_and_multiplicities(self):
        weights = {7: 6, 23: 4, 42: 5}
        packed = best_fit_bins(list(weights), list(weights.values()), [2, 3, 2], 10)
        self.assertEqual(Counter(item for bin_items in packed for item in bin_items),
                         {7: 2, 23: 3, 42: 2})
        self.assertTrue(all(sum(weights[item] for item in bin_items) <= 10 for bin_items in packed))
        self.assertEqual(recipe_for({'statement': 'Minimize the number of identical bins.'})[0],
                         'bin-packing')
        self.assertEqual(recipe_for({'statement': 'Solve this one-dimensional bin-packing model.'})[0],
                         'bin-packing')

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
