"""Local search for prize-collecting tours on a symmetric distance table."""


def route_metrics(tour, distances, prizes):
    length = sum(distances[a][b] for a, b in zip(tour, tour[1:]))
    reward = sum(prizes[city] for city in tour[:-1])
    return length, reward


def shorten_tour(tour, distances, deadline):
    """Remove crossings and other improving edge pairs without changing visits."""
    import time

    import numpy as np

    tour = np.asarray(tour, dtype=np.intp).copy()
    eligible = np.triu(np.ones((len(tour) - 1, len(tour) - 1), dtype=bool), k=2)
    for _ in range(32):
        if time.monotonic() >= deadline:
            break
        left, right = tour[:-1], tour[1:]
        old = distances[left, right]
        gain = old[:, None] + old - distances[left[:, None], left] - distances[right[:, None], right]
        gain[~eligible] = 0
        first, second = np.unravel_index(gain.argmax(), gain.shape)
        if gain[first, second] <= 1e-9:
            break
        tour[first + 1:second + 1] = tour[first + 1:second + 1][::-1]
    return tour.tolist()


def fill_tour(tour, cities, prizes, distances, budget, priority, bias, deadline):
    """Insert feasible cities in decreasing marginal prize per unit of travel."""
    import time

    import numpy as np

    tour = np.asarray(tour, dtype=np.intp)
    unused = cities[~np.isin(cities, tour)]
    while unused.size and time.monotonic() < deadline:
        left, right = tour[:-1], tour[1:]
        old = distances[left, right]
        slack = budget - old.sum()
        extra = distances[unused[:, None], left] + distances[unused[:, None], right] - old
        cols = extra.argmin(axis=1)
        added = extra[np.arange(unused.size), cols]
        scores = priority[unused] / (bias + np.maximum(added, 0))
        scores[(added > slack + 1e-9) | (prizes[unused] <= 0)] = -np.inf
        winner = scores.argmax()
        if not np.isfinite(scores[winner]):
            break
        tour = np.insert(tour, cols[winner] + 1, unused[winner])
        unused = np.delete(unused, winner)
    return tour.tolist()


def best_subtour(order, prizes, distances, budget, deadline):
    """Find a high-prize subsequence of a closed order using integral travel times."""
    import time

    import numpy as np

    cities = np.asarray(order[:-1], dtype=np.intp)
    costs = np.arange(budget + 1)
    length = len(cities)
    scores = np.full((length, budget + 1), -np.inf)
    parents = np.full(scores.shape, -1, dtype=np.intp)
    counts = np.zeros(scores.shape, dtype=np.intp)
    scores[0, 0] = prizes[cities[0]]
    for position in range(1, length):
        if time.monotonic() >= deadline:
            length = position
            break
        prior = cities[:position]
        travel = np.minimum(distances[prior, cities[position]], budget + 1).astype(np.intp)
        earlier_cost = costs - travel[:, None]
        values = scores[np.arange(position)[:, None], np.maximum(earlier_cost, 0)]
        values[earlier_cost < 0] = -np.inf
        best = values.argmax(axis=0)
        parents[position] = best
        scores[position] = values[best, costs] + prizes[cities[position]]
        counts[position] = counts[best, np.maximum(earlier_cost[best, costs], 0)] + 1

    closed = scores[:length]
    return_cost = distances[cities[:length], cities[0]]
    closed[(counts[:length] < 2) | (costs + return_cost[:, None] > budget)] = -np.inf
    position, cost = np.unravel_index(closed.argmax(), closed.shape)
    if not np.isfinite(closed[position, cost]):
        return None
    tour = [int(cities[0])]
    while position:
        tour.append(int(cities[position]))
        parent = parents[position, cost]
        cost -= int(distances[cities[parent], cities[position]])
        position = parent
    tour.append(int(cities[0]))
    return list(reversed(tour))


def exchange_visits(tour, cities, prizes, distances, budget, deadline):
    """Trade one visited city for an unused one, allowing reinsertion elsewhere."""
    import time

    import numpy as np

    route = np.asarray(tour, dtype=np.intp).copy()
    for _ in range(14):
        if time.monotonic() >= deadline:
            break
        unused = cities[~np.isin(cities, route)]
        if not unused.size:
            break
        edge_left, edge_right = route[:-1], route[1:]
        old = distances[edge_left, edge_right]
        left, visited, right = route[:-2], route[1:-1], route[2:]
        saved = old[:-1] + old[1:] - distances[left, right]
        inserts = distances[unused[:, None], edge_left] + distances[unused[:, None], edge_right] - old
        rows = np.arange(len(unused))
        first = inserts.argmin(axis=1)
        first_cost = inserts[rows, first].copy()
        inserts[rows, first] = np.inf
        second = inserts.argmin(axis=1)
        second_cost = inserts[rows, second].copy()
        inserts[rows, second] = np.inf
        third = inserts.argmin(axis=1)
        third_cost = inserts[rows, third]

        removed_edges = np.arange(len(visited))
        keep_first = (first[:, None] != removed_edges) & (first[:, None] != removed_edges + 1)
        keep_second = (second[:, None] != removed_edges) & (second[:, None] != removed_edges + 1)
        edge = np.where(keep_first, first[:, None], np.where(keep_second, second[:, None], third[:, None]))
        other_gap = np.where(keep_first, first_cost[:, None],
                             np.where(keep_second, second_cost[:, None], third_cost[:, None])) - saved
        bridge = distances[unused[:, None], left] + distances[unused[:, None], right] - old[:-1] - old[1:]
        extra = np.minimum(bridge, other_gap)
        gain = prizes[unused, None] - prizes[visited]
        feasible = (extra <= budget - old.sum() + 1e-9) & ((gain > 0) | ((gain == 0) & (extra < -1e-9)))
        if not feasible.any():
            break
        best_gain = np.where(feasible, gain, -np.inf).max()
        eligible = feasible & (gain == best_gain)
        add, remove = np.unravel_index(np.where(eligible, extra, np.inf).argmin(), extra.shape)
        if bridge[add, remove] <= other_gap[add, remove]:
            route[remove + 1] = unused[add]
        else:
            target = edge[add, remove]
            route = np.delete(route, remove + 1)
            route = np.insert(route, target + int(target < remove), unused[add])
    return route.tolist()


def improved_tour(incumbent, cities, prizes, travel, budget, deadline):
    """Search feasible repairs of the incumbent using several removal neighborhoods."""
    import time

    import numpy as np

    if len(incumbent) < 8 or time.monotonic() >= deadline:
        return incumbent
    distances = np.asarray(travel, dtype=float)
    prizes_array = np.asarray(prizes, dtype=float)
    cities = np.asarray(cities, dtype=np.intp)
    rng = np.random.default_rng(29)
    best = current = incumbent
    best_length, best_reward = route_metrics(best, travel, prizes)
    current_reward = best_reward
    use_subtour = 0 <= budget <= 2000 and int(budget) == budget and np.all(distances == np.floor(distances))
    for iteration in range(480):
        if time.monotonic() >= deadline:
            break
        if use_subtour and iteration in (0, 80, 240):
            weights = np.ones_like(prizes_array)
            priority = weights if iteration == 0 else rng.uniform(0.8, 1.2, len(weights))
            order = fill_tour(best, cities, weights, distances, np.inf, priority, 1, deadline)
            for candidate_order in (order, shorten_tour(order, distances, deadline)):
                if time.monotonic() >= deadline:
                    break
                candidate = best_subtour(candidate_order, prizes_array, distances, int(budget), deadline)
                if candidate:
                    length, reward = route_metrics(candidate, travel, prizes)
                    if length <= budget + 1e-9 and (reward, -length) > (best_reward, -best_length):
                        best, best_reward, best_length = candidate, reward, length
        if iteration % 8 == 0:
            current, current_reward = best, best_reward
        nodes = np.asarray(current[1:-1], dtype=np.intp)
        count = min(len(nodes) - 2, int(rng.integers(4, max(5, len(nodes) // 4))))
        mode = iteration % 4
        if mode == 0:
            remove = rng.choice(len(nodes), size=count, replace=False)
        elif mode == 1:
            left, right = current[:-2], current[2:]
            saved = distances[left, nodes] + distances[nodes, right] - distances[left, right]
            bad = (saved + 0.5) / (10 + prizes_array[nodes]) * rng.uniform(0.5, 1.5, len(nodes))
            remove = np.argsort(bad)[-count:]
        elif mode == 2:
            center = nodes[rng.integers(len(nodes))]
            nearby = distances[center, nodes] + rng.random(len(nodes))
            remove = np.argsort(nearby)[:count]
        else:
            offset = int(rng.integers(len(nodes) - count + 1))
            remove = np.arange(offset, offset + count)

        mask = np.ones(len(nodes), dtype=bool)
        mask[remove] = False
        candidate = [current[0], *nodes[mask].tolist(), current[-1]]
        priority = prizes_array * rng.uniform(0.75, 1.25, len(prizes_array))
        bias = (0.5, 1.0, 2.0)[iteration % 3]
        for _ in range(2):
            candidate = shorten_tour(candidate, distances, deadline)
            candidate = fill_tour(candidate, cities, prizes_array, distances, budget, priority, bias, deadline)
        length, reward = route_metrics(candidate, travel, prizes)
        if reward >= 0.97 * best_reward and iteration % 3 == 0:
            candidate = exchange_visits(candidate, cities, prizes_array, distances, budget, deadline)
            candidate = fill_tour(candidate, cities, prizes_array, distances, budget, priority, bias, deadline)
            length, reward = route_metrics(candidate, travel, prizes)
        if length > budget + 1e-9:
            continue
        if (reward, -length) > (best_reward, -best_length):
            best, best_reward, best_length = candidate, reward, length
        if reward >= current_reward or (iteration % 8 > 0 and reward >= 0.985 * best_reward):
            current, current_reward = candidate, reward
    return best


def solve_bound(depot, budget, cities, prizes, travel, time_limit_s):
    """Compose the search with an existing schema-bound solver."""
    import time

    start = time.monotonic()
    fallback = incumbent_bound(depot, budget, cities, prizes, travel, time_limit_s)
    deadline = start + min(18.0, max(0.0, time_limit_s - 0.85))
    tour = improved_tour(fallback['tour'], cities, prizes, travel, budget, deadline)
    if tour == fallback['tour']:
        return fallback
    return {'tour': tour, 'visited_nodes': tour[:-1], 'edges': list(zip(tour, tour[1:])),
            'objective_value': sum(prizes[city] for city in tour[:-1])}


def compose_solver(source):
    """Inline the search so the same files can run in the official image."""
    import ast
    from inspect import getsource

    functions = {node.name: node for node in ast.parse(source).body if isinstance(node, ast.FunctionDef)}
    if 'solve_bound' not in functions or 'solve' not in functions or 'incumbent_bound' in functions:
        raise ValueError('Expected an unwrapped, schema-bound orienteering incumbent')
    lines = source.splitlines(keepends=True)
    line = functions['solve_bound'].lineno - 1
    lines[line] = lines[line].replace('def solve_bound(', 'def incumbent_bound(', 1)
    helpers = (route_metrics, shorten_tour, fill_tour, best_subtour, exchange_visits, improved_tour, solve_bound)
    return '\n\n\n'.join([''.join(lines).rstrip(), *(getsource(helper).rstrip() for helper in helpers)]) + '\n'


if __name__ == '__main__':
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--incumbent', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.output.open('x') as output:
        output.write(compose_solver(args.incumbent.read_text()))
