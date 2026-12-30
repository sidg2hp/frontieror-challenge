from itertools import combinations
import time
import unittest

import numpy as np

from orienteering_search import best_subtour, exchange_visits, route_metrics


class OrienteeringSearchTest(unittest.TestCase):
    def test_subtour_accounts_for_return_to_depot(self):
        distances = np.array([[0, 2, 5, 1, 4], [2, 0, 1, 3, 2], [5, 1, 0, 3, 1],
                              [1, 3, 3, 0, 1], [4, 2, 1, 1, 0]], dtype=float)
        prizes = np.array([0, 3, 12, 5, 9])
        order = [0, 1, 2, 3, 4, 0]
        budget = 7
        metrics = [route_metrics([0, *stops, 0], distances, prizes)
                   for count in range(2, 5) for stops in combinations(order[1:-1], count)]
        exact_reward = max(reward for length, reward in metrics if length <= budget)
        result = best_subtour(order, prizes, distances, budget, time.monotonic() + 5)
        actual_length, actual_reward = route_metrics(result, distances, prizes)
        self.assertLessEqual(actual_length, budget)
        self.assertEqual(actual_reward, exact_reward)

    def test_exchange_can_reinsert_in_a_different_gap(self):
        distances = np.array([[0, 1, 2, 1, 9], [1, 0, 1, 9, 9], [2, 1, 0, 1, 0],
                              [1, 9, 1, 0, 1], [9, 9, 0, 1, 0]], dtype=float)
        prizes = np.array([0, 1, 15, 15, 10])
        incumbent = [0, 1, 2, 3, 0]
        result = exchange_visits(incumbent, np.arange(5), prizes, distances, 4, time.monotonic() + 5)
        self.assertEqual(incumbent, [0, 1, 2, 3, 0])
        self.assertEqual(result, [0, 2, 4, 3, 0])
        self.assertEqual(route_metrics(result, distances, prizes), (4.0, 40))
