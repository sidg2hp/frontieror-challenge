"""Capacity-aware route construction and recombination for divisible service."""


def load_profile(route, changes, capacity):
    """Return initial delivery load, net change and maximum prefix change."""
    n = (len(changes) - 1) // 2
    if any(a > n and a - n == b for a, b in zip(route, route[1:])):
        return None
    initial = -sum(min(changes[node], 0) for node in route)
    load = peak = 0
    for node in route:
        load += changes[node]
        peak = max(peak, load)
    return (initial, load, peak) if initial + peak <= capacity else None


def route_distance(route, distance):
    if not route:
        return 0
    return distance[0][route[0]] + sum(distance[a][b] for a, b in zip(route, route[1:])) + distance[route[-1]][0]


def route_orientations(route, changes, capacity, distance):
    """Check both directions, keeping co-located deliveries before their pickups."""
    reverse = list(reversed(route))
    n = (len(changes) - 1) // 2
    for k, node in enumerate(reverse[:-1]):
        if node > n and node - n == reverse[k + 1]:
            reverse[k], reverse[k + 1] = reverse[k + 1], node
    options = []
    for candidate in (route, tuple(reverse)):
        if options and candidate == options[0][0]:
            continue
        profile = load_profile(candidate, changes, capacity)
        if profile is not None:
            options.append((candidate, route_distance(candidate, distance), *profile))
    return options


def merge_routes(pieces, changes, capacity, distance, rng, randomize, deadline):
    """Merge feasible route endpoints by distance saved, with lazy heap invalidation."""
    from heapq import heappop, heappush
    import time

    n = (len(changes) - 1) // 2
    options = {i: route_orientations(route, changes, capacity, distance) for i, route in enumerate(pieces)}
    routes = dict(enumerate(pieces))
    queue = []
    next_id = len(routes)

    def offer(first_id, second_id):
        original = route_distance(routes[first_id], distance) + route_distance(routes[second_id], distance)
        best_saving = 0
        best = None
        for a_id, b_id in ((first_id, second_id), (second_id, first_id)):
            for a, cost_a, initial_a, change_a, peak_a in options[a_id]:
                for b, cost_b, initial_b, _, peak_b in options[b_id]:
                    if initial_a + initial_b + max(peak_a, change_a + peak_b) > capacity:
                        continue
                    if a[-1] > n and a[-1] - n == b[0]:
                        continue
                    cost = cost_a + cost_b - distance[a[-1]][0] - distance[0][b[0]] + distance[a[-1]][b[0]]
                    saving = original - cost
                    if saving > best_saving:
                        best_saving, best = saving, (a, b)
        if best:
            priority = best_saving * (rng.uniform(0.75, 1.25) if randomize else 1)
            heappush(queue, (-priority, first_id, second_id, best))

    for first_id in range(next_id):
        if time.monotonic() >= deadline:
            return list(routes.values())
        for second_id in range(first_id):
            offer(first_id, second_id)
    while queue and time.monotonic() < deadline:
        _, a_id, b_id, (a, b) = heappop(queue)
        if a_id not in routes or b_id not in routes:
            continue
        del routes[a_id], routes[b_id], options[a_id], options[b_id]
        merged = a + b
        routes[next_id] = merged
        options[next_id] = route_orientations(merged, changes, capacity, distance)
        for other_id in routes:
            if other_id != next_id:
                offer(next_id, other_id)
        next_id += 1
    return list(routes.values())


def best_route_order(route, changes, capacity, distance):
    """Enumerate orders of short routes and keep the cheapest feasible one."""
    from itertools import permutations

    best, cost = (route, route_distance(route, distance)) if load_profile(route, changes, capacity) else (None, None)
    if len(route) <= 6:
        for trial in permutations(route):
            new_cost = route_distance(trial, distance)
            if (cost is None or new_cost < cost) and load_profile(trial, changes, capacity) is not None:
                best, cost = trial, new_cost
    return best, cost


def best_insertion(route, block, changes, capacity, distance):
    best, cost = None, float('inf')
    for position in range(len(route) + 1):
        trial = route[:position] + block + route[position:]
        value = route_distance(trial, distance)
        if value < cost and load_profile(trial, changes, capacity) is not None:
            best, cost = trial, value
    return best, cost


def improve_pair(first, second, changes, capacity, distance):
    """Try relocations, exchanges and tail swaps between two small routes."""
    best = first, second
    best_cost = route_distance(first, distance) + route_distance(second, distance)

    def consider(a, b, cost_a, cost_b):
        nonlocal best, best_cost
        if cost_a + cost_b < best_cost:
            best, best_cost = (a, b), cost_a + cost_b

    for reverse, (source, target) in enumerate(((first, second), (second, first))):
        n = (len(changes) - 1) // 2
        groups = [(k,) for k in range(len(source))]
        groups.extend((k, k + 1) for k, node in enumerate(source[:-1])
                      if node <= n and source[k + 1] == node + n)
        for group in groups:
            block = tuple(source[k] for k in group)
            remainder = tuple(node for k, node in enumerate(source) if k not in group)
            if load_profile(remainder, changes, capacity) is None:
                continue
            inserted, cost = best_insertion(target, block, changes, capacity, distance)
            retained = route_distance(remainder, distance)
            if inserted is not None:
                if reverse:
                    consider(inserted, remainder, cost, retained)
                else:
                    consider(remainder, inserted, retained, cost)

    for i, a in enumerate(first):
        left = first[:i] + first[i + 1:]
        for j, b in enumerate(second):
            right = second[:j] + second[j + 1:]
            new_left, cost_a = best_insertion(left, (b,), changes, capacity, distance)
            if new_left is None:
                continue
            new_right, cost_b = best_insertion(right, (a,), changes, capacity, distance)
            if new_right is not None:
                consider(new_left, new_right, cost_a, cost_b)
    for i in range(1, len(first)):
        for j in range(1, len(second)):
            a, b = first[:i] + second[j:], second[:j] + first[i:]
            cost_a, cost_b = route_distance(a, distance), route_distance(b, distance)
            if cost_a + cost_b < best_cost and all(load_profile(route, changes, capacity) is not None
                                                    for route in (a, b)):
                consider(a, b, cost_a, cost_b)
    return best


def improve_neighbors(routes, changes, capacity, distance, rng, deadline):
    """Select nearby route pairs and apply only feasible, distance-reducing moves."""
    import time

    routes = list(routes)
    owner = {node: k for k, route in enumerate(routes) for node in route}
    nearest = [[]] + [sorted(range(1, len(changes)), key=distance[node].__getitem__)[:20]
                      for node in range(1, len(changes))]
    order = list(range(len(routes)))
    for _ in range(6):
        rng.shuffle(order)
        modified = False
        for k in order:
            if time.monotonic() >= deadline:
                return [route for route in routes if route]
            if not routes[k]:
                continue
            rival = {}
            for node in routes[k]:
                for near in nearest[node]:
                    j = owner[near]
                    if k != j:
                        rival[j] = min(rival.get(j, float('inf')), distance[node][near])
            first = routes[k]
            best_gain = 0
            chosen = None
            for j in sorted(rival, key=rival.__getitem__)[:10]:
                second = routes[j]
                a, b = improve_pair(first, second, changes, capacity, distance)
                gain = route_distance(first, distance) + route_distance(second, distance)
                gain -= route_distance(a, distance) + route_distance(b, distance)
                if gain > best_gain:
                    best_gain, chosen = gain, (j, a, b)
            if chosen:
                j, a, b = chosen
                routes[k], routes[j] = a, b
                owner.update((node, k) for node in a)
                owner.update((node, j) for node in b)
                modified = True
        if not modified:
            break
    return [route for route in routes if route]


def recombine_routes(pool, incumbent, cost, node_count, deadline):
    """Solve a bounded exact-cover problem over feasible routes, warm-started by the incumbent."""
    import time

    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    selected = []
    occurrence = [[] for _ in range(node_count + 1)]
    terms = []
    hint = set(incumbent)
    for i, (route, distance) in enumerate(pool.items()):
        if time.monotonic() + 0.25 >= deadline:
            return incumbent
        use = model.new_bool_var(f'route_{i}')
        selected.append(use)
        terms.append(int(distance) * use)
        model.add_hint(use, int(route in hint))
        for node in route:
            occurrence[node].append(use)
    for choices in occurrence[1:]:
        model.add_exactly_one(choices)
    objective = sum(terms)
    model.add(objective <= int(cost))
    model.minimize(objective)
    remaining = deadline - time.monotonic()
    if remaining < 0.25:
        return incumbent
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 2
    solver.parameters.random_seed = 23
    solver.parameters.max_time_in_seconds = remaining
    if solver.solve(model) not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        return incumbent
    return [route for route, use in zip(pool, selected) if solver.boolean_value(use)]


def improve_divisible(incumbent, delivery, pickup, capacity, distance, deadline):
    import random
    import time

    start = time.monotonic()
    n = len(delivery) - 1
    changes = [-quantity for quantity in delivery] + pickup[1:]
    best = [tuple(route[1:-1]) for route in incumbent]
    best_cost = sum(route_distance(route, distance) for route in best)
    pool = {route: route_distance(route, distance) for route in best}
    order_cache = {}
    rng = random.Random(23)

    def register(route):
        key = tuple(sorted(route))
        if key not in order_cache or len(route) > 6:
            order_cache[key] = best_route_order(route, changes, capacity, distance)
        ordered, cost = order_cache[key]
        if ordered is not None:
            pool[ordered] = cost
        return ordered

    # Keep the incumbent coverage. Short-route reordering never changes its service set.
    reordered = [register(route) for route in best]
    revised = sum(pool[route] for route in reordered)
    if revised < best_cost:
        best, best_cost = reordered, revised

    build_until = start + 0.32 * max(0.0, deadline - start)
    for trial, pair_rate in enumerate((1.0, 0.0, 0.8, 0.5, 0.25, 1.0, 0.65, 0.35, 0.0, 0.9)):
        if time.monotonic() >= build_until:
            break
        pieces = []
        for node in range(1, n + 1):
            if rng.random() < pair_rate:
                pieces.append((node, n + node))
            else:
                pieces.extend(((node,), (n + node,)))
        routes = merge_routes(pieces, changes, capacity, distance, rng, trial > 1, build_until)
        routes = [register(route) for route in routes]
        cost = sum(pool[route] for route in routes)
        if cost < best_cost:
            best, best_cost = routes, cost

    search_until = start + 0.59 * max(0.0, deadline - start)
    if time.monotonic() < search_until:
        local = improve_neighbors(best, changes, capacity, distance, rng, search_until)
        local = [register(route) for route in local]
        cost = sum(pool[route] for route in local)
        if cost < best_cost:
            best, best_cost = local, cost

    pool_until = start + 0.70 * max(0.0, deadline - start)
    for node in range(1, n + 1):
        if time.monotonic() >= pool_until:
            break
        register((node,))
        register((n + node,))
        register((node, n + node))
        nearby = sorted((other for other in range(1, n + 1) if other != node),
                        key=distance[node].__getitem__)[:8]
        for other in nearby:
            register((node, n + other))
            register((node, other))
            register((n + node, n + other))
            register((node, n + node, other))
            register((node, n + node, n + other))
            register((node, n + node, other, n + other))
    if time.monotonic() + 0.4 < deadline and all(int(cost) == cost for cost in pool.values()):
        try:
            combined = recombine_routes(pool, best, best_cost, 2 * n, deadline)
        except (ImportError, OverflowError):
            return [[0, *route, 0] for route in best]
        if sum(pool[route] for route in combined) < best_cost:
            best = combined
    return [[0, *route, 0] for route in best]


def solve_bound(delivery, pickup, capacity, distance, time_limit_s):
    import time

    start = time.monotonic()
    incumbent = baseline_bound(delivery, pickup, capacity, distance, time_limit_s)
    deadline = start + min(24.0, max(0.0, time_limit_s - 1.15))
    if time.monotonic() >= deadline:
        return incumbent
    routes = improve_divisible(incumbent['routes'], delivery, pickup, capacity, distance, deadline)
    changes = [-quantity for quantity in delivery] + pickup[1:]
    visits = sorted(node for route in routes for node in route[1:-1])
    if visits != list(range(1, len(changes))) or any(
            load_profile(route[1:-1], changes, capacity) is None for route in routes):
        return incumbent
    objective = sum(route_distance(route[1:-1], distance) for route in routes)
    if objective >= incumbent['objective_value']:
        return incumbent
    return {'routes': routes, 'objective_value': objective}


def compose_solver(source):
    """Inline the existing incumbent and the improvement routines in a solver module."""
    from inspect import getsource

    from run_practice import contract_solver, incumbent_kernel

    helpers = (load_profile, route_distance, route_orientations, merge_routes, best_route_order,
               best_insertion, improve_pair, improve_neighbors, recombine_routes, improve_divisible, solve_bound)
    kernel = '\n\n\n'.join([incumbent_kernel(source), *(getsource(helper).rstrip() for helper in helpers)])
    return contract_solver('nagy2015', kernel)


if __name__ == '__main__':
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--incumbent', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    with args.output.open('x') as output:
        output.write(compose_solver(args.incumbent.read_text()))
