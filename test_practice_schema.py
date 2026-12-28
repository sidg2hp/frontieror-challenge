import unittest

import numpy as np

from practice_cases import flow_fixture, orienteering_fixture, stock_fixture
from practice_schema import bind, validate_witness


class PracticeSchemaTest(unittest.TestCase):
    def test_inventory_keeps_paths_and_decision_rows_distinct(self):
        raw = stock_fixture()
        bound = bind('stocksim2026', raw)
        self.assertEqual(bound['decision_nodes'], 3)
        expected_paths = [(0, 2), (0, 3), (1, 4), (1, 5)]
        demand_by_item_and_path = [[raw['demand'][edge][j] for edge in path]
                                   for path in expected_paths for j in range(2)]
        self.assertEqual([record[1] for record in bound['scenarios']], demand_by_item_and_path)
        with self.assertRaisesRegex(ValueError, 'demand'):
            bind('stocksim2026', {**raw, 'demand': raw['demand'][:-1]})

    def test_inventory_serializes_numpy_and_rejects_wrong_shape(self):
        bound = bind('stocksim2026', stock_fixture())
        result = dict(objective_value=np.int64(130), regular=np.zeros((3, 2), dtype=int),
                      express=np.zeros((3, 2), dtype=int))
        normalized = validate_witness('stocksim2026', bound, result)
        self.assertEqual(normalized, dict(objective_value=130, regular=[[0, 0]] * 3,
                                          express=[[0, 0]] * 3))
        with self.assertRaisesRegex(ValueError, 'regular'):
            validate_witness('stocksim2026', bound, {**result, 'regular': [[0, 0]] * 4})
        with self.assertRaisesRegex(ValueError, 'objective_value'):
            validate_witness('stocksim2026', bound, {**result, 'objective_value': True})

    def test_routing_accepts_either_distance_key_format(self):
        raw, _ = orienteering_fixture()
        compact = {key.replace(' ', ''): value for key, value in raw['travel_times'].items()}
        bound = bind('fischetti1998', raw)
        self.assertEqual(bind('fischetti1998', {**raw, 'travel_times': compact}), bound)
        self.assertEqual(bound['travel'][1][2], bound['travel'][2][1])
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            bind('fischetti1998', {**raw, 'travel_times': {**compact, '(2, 1)': 2}})

    def test_flow_preserves_arc_ids_and_checks_path_order(self):
        raw, _ = flow_fixture()
        raw['network']['arcs'][0]['arc_id'] = 101
        bound = bind('barnhart2000', raw)
        self.assertEqual(bound['arcs'][0][0], 101)
        path = [{'arc_id': 101, 'from': 1, 'to': 2}, {'arc_id': 2, 'from': 2, 'to': 4}]
        result = {'objective_value': 24, 'commodities': [
            {'commodity_id': 1, 'rejected': False, 'path_arcs': path},
            {'commodity_id': 2, 'rejected': True, 'path_arcs': []},
            {'commodity_id': 3, 'rejected': True, 'path_arcs': []},
        ]}
        self.assertEqual(validate_witness('barnhart2000', bound, result), result)
        compact = {**result, 'commodities': [{**result['commodities'][0], 'path_arcs': [101, 2]},
                                             *result['commodities'][1:]]}
        self.assertEqual(validate_witness('barnhart2000', bound, compact), result)
        path.reverse()
        with self.assertRaisesRegex(ValueError, 'disconnected'):
            validate_witness('barnhart2000', bound, result)


if __name__ == '__main__':
    unittest.main()
