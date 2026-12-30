from random import Random
import time
import unittest

from divisible_search import best_route_order, improve_pair, load_profile, merge_routes, route_distance


class DivisibleSearchTest(unittest.TestCase):
    def test_capacity_check_catches_an_intermediate_overload(self):
        changes = [0, -6, -4, 8, 2]
        self.assertIsNone(load_profile((1, 3, 2, 4), changes, 10))
        self.assertEqual(load_profile((1, 2, 3, 4), changes, 10), (10, 0, 0))

    def test_short_route_order_respects_the_colocated_stop_order(self):
        changes = [0, -2, 1]
        distance = [[0, 3, 3], [3, 0, 0], [3, 0, 0]]
        self.assertIsNone(load_profile((2, 1), changes, 10))
        self.assertEqual(best_route_order((2, 1), changes, 10, distance), ((1, 2), 6))

    def test_merging_retains_every_stop_and_a_feasible_load(self):
        changes = [0, -3, -3, 2, 2]
        distance = [[0, 6, 8, 6, 8], [6, 0, 3, 0, 3], [8, 3, 0, 3, 0],
                    [6, 0, 3, 0, 3], [8, 3, 0, 3, 0]]
        routes = [(1, 3), (2, 4)]
        merged = merge_routes(routes, changes, 6, distance, Random(23), False, time.monotonic() + 2)
        self.assertEqual(sorted(node for route in merged for node in route), [1, 2, 3, 4])
        self.assertTrue(all(load_profile(route, changes, 6) is not None for route in merged))
        self.assertLess(sum(route_distance(route, distance) for route in merged),
                        sum(route_distance(route, distance) for route in routes))

    def test_pair_improvement_can_relocate_both_stops_together(self):
        changes = [0, -3, -3, 2, 2]
        distance = [[0, 6, 8, 6, 8], [6, 0, 3, 0, 3], [8, 3, 0, 3, 0],
                    [6, 0, 3, 0, 3], [8, 3, 0, 3, 0]]
        before = (1, 3), (2, 4)
        after = improve_pair(*before, changes, 6, distance)
        self.assertEqual(sorted(node for route in after for node in route), [1, 2, 3, 4])
        self.assertTrue(all(load_profile(route, changes, 6) is not None for route in after))
        self.assertLess(sum(route_distance(route, distance) for route in after),
                        sum(route_distance(route, distance) for route in before))
