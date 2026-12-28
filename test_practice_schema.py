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

    def test_divisible_routing_expands_both_visits_to_one_location(self):
        bound = bind('nagy2015', {
            'num_customers': 1, 'vehicle_capacity': 8,
            'customers': [{'id': 1, 'delivery_demand': 4, 'pickup_demand': 7}],
            'distance_matrix': [[0, 9], [9, 0]],
        })
        self.assertEqual(bound['distance'], [[0, 9, 9], [9, 0, 0], [9, 0, 0]])
        result = validate_witness('nagy2015', bound, {'objective_value': 18, 'routes': [[0, 1, 2, 0]]})
        self.assertEqual([stop['entity_type'] for stop in result['routes_detailed'][0]],
                         ['depot', 'linehaul', 'backhaul', 'depot'])
        with self.assertRaisesRegex(ValueError, 'Every linehaul and backhaul'):
            validate_witness('nagy2015', bound, {'objective_value': 18, 'routes': [[0, 1, 0]]})

    def test_crew_preserves_weighted_base_rows_and_binary_variables(self):
        bound = bind('hoffman1993', {
            'dimensions': {'num_rows': 2, 'num_cols': 2},
            'cost_vector': [3, 7], 'constraint_matrix_A': {'columns': [[0], [1]]},
            'has_base_constraints': True,
            'base_constraints': {'num_constraints': 1, 'D_matrix': {'rows': [[0.5, 1.25]]},
                                 'lower_bounds_d1': [1.5], 'upper_bounds_d2': [2]},
        })
        self.assertEqual(bound['A'], [[1, 0], [0, 1], [0.5, 1.25]])
        self.assertEqual(bound['lower'], [1, 1, 1.5])
        self.assertEqual(bound['upper'], [1, 1, 2])
        witness = validate_witness('hoffman1993', bound,
                                   {'objective_value': 10, 'selected_rotations': [0, 1]})
        self.assertEqual(witness['variable_values'], {'0': 1, '1': 1})

    def test_facility_shipments_remain_indexed_by_scenario(self):
        bound = bind('bodur2017', {
            'num_facilities': 2, 'num_customers': 1, 'num_scenarios': 2,
            'facilities': [{'id': 0, 'capacity': 3, 'opening_cost': 1},
                           {'id': 1, 'capacity': 4, 'opening_cost': 2}],
            'transportation_costs': [[4], [8]],
            'scenarios': [{'id': 0, 'probability': 0.3, 'demands': [1]},
                          {'id': 1, 'probability': 0.7, 'demands': [4]}],
        })
        self.assertEqual(bound['cost_by_customer'], [[4, 8]])
        result = {'objective_value': 18.2, 'open_facilities': [0, 1],
                  'shipments': [[(0, 0, 1)], [(0, 0, 3), (1, 0, 1)]]}
        self.assertEqual(validate_witness('bodur2017', bound, result)['y']['1']['1'], {'0': 1})
        with self.assertRaisesRegex(ValueError, 'shipments'):
            validate_witness('bodur2017', bound, {**result, 'shipments': [[(0, 0, 1)]]})

    def test_aggregate_shuttle_departures_keep_boarding_and_turnaround(self):
        bound = bind('wang2019_lmts', {
            'fleet_size': 2, 'capacity': 2, 'last_departure': 2,
            'wait_weight': 1, 'ride_weight': 1,
            'arrivals': [{'time': 0, 'counts': [3]}, {'time': 2, 'counts': [1]}],
            'routes': [{'stops': [0], 'ride_times': [1], 'duration': 2}],
        })
        result = validate_witness('wang2019_lmts', bound, {'departures': [[0, 0, 2, [3]],
                                                                      [2, 0, 1, [1]]]})
        self.assertEqual([trip['board'] for trip in result['trips']], [[2], [1], [1]])
        self.assertEqual(result['objective_value'], 4)
        with self.assertRaisesRegex(ValueError, 'available fleet'):
            validate_witness('wang2019_lmts', bound, {'departures': [[0, 0, 2, [3]], [1, 0, 1, [1]]]})


if __name__ == '__main__':
    unittest.main()
