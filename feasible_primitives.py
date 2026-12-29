"""Reusable feasibility constructions for the local solver generator."""


def capacity_quadratic_selection(weights, profits, capacity):
    """Return (binary flags, total profit) for a nonnegative quadratic knapsack."""
    size = len(weights)
    selected = [0] * size
    marginal = [profits[i][i] for i in range(size)]
    remaining = capacity
    objective = 0
    available = set(range(size))
    while available:
        fits = (i for i in available if weights[i] <= remaining and marginal[i] > 0)
        chosen = max(fits, key=lambda i: (marginal[i] / max(weights[i], 1), -i), default=None)
        if chosen is None:
            break
        selected[chosen] = 1
        remaining -= weights[chosen]
        objective += marginal[chosen]
        available.remove(chosen)
        for i in available:
            marginal[i] += profits[i][chosen] + profits[chosen][i]
    return selected, objective


def capacitated_bisection(weights, edges, edge_costs, capacity, anchor=0, order=None):
    """Return (group containing anchor, other group, cut cost) for integer weights."""
    lower = max(0, sum(weights) - capacity - weights[anchor])
    upper = capacity - weights[anchor]
    if lower > upper:
        raise ValueError('No feasible weight interval')

    chosen = {anchor}
    if lower:
        order = range(len(weights)) if order is None else order
        eligible = [i for i in order if i != anchor and 0 < weights[i] <= upper]
        block_size = 64
        if (len(eligible) // block_size + block_size + 2) * (upper + 1) > 512_000_000:
            raise ValueError('Weighted bisection exceeds the bitset memory budget')
        mask = (1 << (upper + 1)) - 1
        reachable = 1
        checkpoints = [reachable]
        for count, node in enumerate(eligible, 1):
            reachable = (reachable | (reachable << weights[node])) & mask
            valid = reachable >> lower
            if valid:
                target = lower + ((valid & -valid).bit_length() - 1)
                break
            if count % block_size == 0:
                checkpoints.append(reachable)
        else:
            raise ValueError('No feasible split of the supplied weights')
        for offset in reversed(range(0, count, block_size)):
            block = eligible[offset:min(offset + block_size, count)]
            layers = [checkpoints[offset // block_size]]
            for node in block[:-1]:
                previous = layers[-1]
                layers.append((previous | (previous << weights[node])) & mask)
            for node, previous in reversed(list(zip(block, layers))):
                if ((previous >> target) & 1) == 0:
                    chosen.add(node)
                    target -= weights[node]

    other = [i for i in range(len(weights)) if i not in chosen]
    cut = sum(cost for (a, b), cost in zip(edges, edge_costs)
              if (a in chosen) != (b in chosen))
    return sorted(chosen), other, cut


def best_fit_bins(item_ids, weights, demands, capacity):
    """Pack every requested copy into identical bins with one weight capacity."""
    from bisect import bisect_left, insort

    bins = []
    residuals = []
    for i in sorted(range(len(item_ids)), key=weights.__getitem__, reverse=True):
        weight = weights[i]
        if not 0 < weight <= capacity:
            raise ValueError('An item does not fit in an empty bin')
        for _ in range(demands[i]):
            index = bisect_left(residuals, (weight, -1))
            if index == len(residuals):
                remaining, bin_number = capacity, len(bins)
                bins.append([])
            else:
                remaining, bin_number = residuals.pop(index)
            bins[bin_number].append(item_ids[i])
            insort(residuals, (remaining - weight, bin_number))
    return bins


def refine_bisection_swaps(chosen, weights, edges, edge_costs, deadline, anchor):
    """Apply improving exchanges of equal node weight without changing the group loads."""
    from collections import defaultdict
    import time

    adjacent = [defaultdict(float) for _ in weights]
    for (a, b), cost in zip(edges, edge_costs):
        if a != b:
            adjacent[a][b] += cost
            adjacent[b][a] += cost

    chosen = set(chosen)
    in_first = [i in chosen for i in range(len(weights))]
    gain = [sum(cost if in_first[i] != in_first[j] else -cost for j, cost in neighbors.items())
            for i, neighbors in enumerate(adjacent)]

    def flip(node):
        in_first[node] = not in_first[node]
        gain[node] = -gain[node]
        for other, cost in adjacent[node].items():
            gain[other] += 2 * cost if in_first[node] != in_first[other] else -2 * cost

    for _ in range(12):
        if time.monotonic() >= deadline:
            break
        buckets = defaultdict(lambda: ([], []))
        for node, weight in enumerate(weights):
            if node != anchor:
                buckets[weight][in_first[node]].append(node)
        changed = False
        for left, right in buckets.values():
            left.sort(key=gain.__getitem__, reverse=True)
            right.sort(key=gain.__getitem__, reverse=True)
            for a, b in zip(left, right):
                if gain[a] + gain[b] - 2 * adjacent[a].get(b, 0) > 1e-9:
                    flip(a)
                    flip(b)
                    changed = True
        if not changed:
            break

    first = [i for i, inside in enumerate(in_first) if inside]
    second = [i for i, inside in enumerate(in_first) if not inside]
    objective = sum(cost for (a, b), cost in zip(edges, edge_costs) if in_first[a] != in_first[b])
    return first, second, objective


def optimize_bisection(weights, edges, edge_costs, capacity, time_limit_s, anchor=0):
    """Make a feasible split first, then try graph orderings and balanced exchanges."""
    import time
    import warnings

    started = time.monotonic()
    best = capacitated_bisection(weights, edges, edge_costs, capacity, anchor)
    deadline = started + min(6.0, max(0.0, time_limit_s - 1.0))
    if len(weights) < 4 or not edges or time.monotonic() >= deadline:
        return best

    import numpy as np
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import laplacian, reverse_cuthill_mckee
    from scipy.sparse.linalg import lobpcg

    size = len(weights)
    endpoints = np.asarray(edges)
    strength = np.abs(np.asarray(edge_costs, dtype=float))
    adjacency = coo_matrix((strength, (endpoints[:, 0], endpoints[:, 1])), shape=(size, size)).tocsr()
    adjacency = adjacency + adjacency.T
    adjacency.setdiag(0)
    adjacency.eliminate_zeros()
    rcm = reverse_cuthill_mckee(adjacency, symmetric_mode=True)
    orders = [rcm, rcm[::-1]]
    if size >= 16 and adjacency.nnz:
        normalized, scale = laplacian(adjacency, normed=True, return_diag=True)
        seed = np.linspace(-1.0, 1.0, size)
        seed[rcm] = seed.copy()
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore', UserWarning)
                _, vector = lobpcg(normalized.tocsr(), seed[:, None], Y=scale[:, None],
                                   largest=False, maxiter=55, tol=1e-4)
        except (ValueError, np.linalg.LinAlgError):
            pass  # Keep the graph traversal order if the spectral step is numerically degenerate.
        else:
            spectral = np.argsort(vector[:, 0] / scale, kind='stable')
            orders += [spectral, spectral[::-1]]

    for order in orders:
        if time.monotonic() >= deadline:
            break
        candidate = capacitated_bisection(weights, edges, edge_costs, capacity, anchor, order.tolist())
        if candidate[2] < best[2]:
            best = candidate
    if time.monotonic() < deadline:
        candidate = refine_bisection_swaps(best[0], weights, edges, edge_costs, deadline, anchor)
        if candidate[2] < best[2]:
            best = candidate
    return best


def dispatch_job_shop(operations, releases, due_dates, priorities):
    """Return operation start times and completion times for a job shop without hard due dates."""
    starts = [[] for _ in operations]
    available = list(releases)
    remaining = [sum(duration for _, duration in job) for job in operations]
    active = {job for job, sequence in enumerate(operations) if sequence}
    machine_ready = {}

    def dispatch_key(job):
        machine, duration = operations[job][len(starts[job])]
        earliest = max(available[job], machine_ready.get(machine, 0))
        slack = (due_dates[job] - earliest - remaining[job]) / max(1, priorities[job])
        return earliest, slack, duration, job

    while active:
        job = min(active, key=dispatch_key)
        machine, duration = operations[job][len(starts[job])]
        start = max(available[job], machine_ready.get(machine, 0))
        starts[job].append(start)
        available[job] = machine_ready[machine] = start + duration
        remaining[job] -= duration
        if len(starts[job]) == len(operations[job]):
            active.remove(job)
    return starts, available


def active_job_shop(operations, releases, due_dates, priorities, rule, offsets):
    """Build an active schedule by resolving the earliest-finishing machine conflict."""
    starts = [[] for _ in operations]
    available = list(releases)
    remaining = [sum(duration for _, duration in job) for job in operations]
    active = {job for job, sequence in enumerate(operations) if sequence}
    machine_ready = {}

    def priority(option):
        job, _, duration, earliest = option
        weight = max(1, priorities[job])
        slack = due_dates[job] - earliest - remaining[job]
        scores = (slack / weight, slack, remaining[job] / weight,
                  due_dates[job] / weight, duration / weight, earliest)
        return scores[rule] + offsets[job], earliest, job

    while active:
        options = []
        for job in active:
            machine, duration = operations[job][len(starts[job])]
            earliest = max(available[job], machine_ready.get(machine, 0))
            options.append((job, machine, duration, earliest))
        pivot = min(options, key=lambda op: (op[2] + op[3], op[0]))
        cutoff = pivot[2] + pivot[3]
        conflicts = (op for op in options if op[1] == pivot[1] and (op[3] < cutoff or op == pivot))
        job, machine, duration, start = min(conflicts, key=priority)
        starts[job].append(start)
        available[job] = machine_ready[machine] = start + duration
        remaining[job] -= duration
        if len(starts[job]) == len(operations[job]):
            active.remove(job)
    return starts, available


def polish_job_shop(operations, releases, due_dates, priorities, incumbent, cost, deadline):
    """Try a bounded CP-SAT search with the feasible schedule as a complete hint."""
    from collections import defaultdict
    import time

    from ortools.sat.python import cp_model

    model = cp_model.CpModel()
    horizon = max(releases, default=0) + sum(duration for job in operations for _, duration in job)
    machines = defaultdict(list)
    positions = []
    ends = []
    terms = []
    for job, sequence in enumerate(operations):
        if time.monotonic() + 0.2 >= deadline:
            return incumbent
        start_times = []
        end = releases[job]
        for op, (machine, duration) in enumerate(sequence):
            start = model.new_int_var(releases[job], horizon - duration, f'start_{job}_{op}')
            model.add(start >= end)
            machines[machine].append(model.new_fixed_size_interval_var(start, duration, f'op_{job}_{op}'))
            model.add_hint(start, incumbent[0][job][op])
            start_times.append(start)
            end = start + duration
        positions.append(start_times)
        ends.append(end)
        tardiness = model.new_int_var(0, max(0, horizon - due_dates[job]), f'late_{job}')
        model.add(tardiness >= end - due_dates[job])
        model.add_hint(tardiness, max(0, incumbent[1][job] - due_dates[job]))
        terms.append(priorities[job] * tardiness)
    for intervals in machines.values():
        model.add_no_overlap(intervals)
    objective = sum(terms)
    model.add(objective <= cost)
    model.minimize(objective)

    remaining = deadline - time.monotonic()
    if remaining < 0.2:
        return incumbent
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = remaining
    solver.parameters.num_workers = 2
    solver.parameters.random_seed = 17
    if solver.solve(model) not in (cp_model.FEASIBLE, cp_model.OPTIMAL):
        return incumbent
    return [[solver.value(start) for start in job] for job in positions], [solver.value(end) for end in ends]


def optimize_job_shop(operations, releases, due_dates, priorities, time_limit_s):
    """Keep the best feasible schedule from dispatch rules and time-bounded search."""
    import random
    import time

    start = time.monotonic()
    deadline = start + min(6.0, max(0.0, time_limit_s - 1.25))
    best = dispatch_job_shop(operations, releases, due_dates, priorities)

    def objective(schedule):
        return sum(weight * max(0, end - due) for weight, end, due in zip(priorities, schedule[1], due_dates))

    best_cost = objective(best)
    if best_cost == 0 or time.monotonic() >= deadline:
        return best

    durations = [duration for job in operations for _, duration in job]
    variation = sum(durations) / max(1, len(durations)) / 2
    rng = random.Random(17)
    dispatch_deadline = min(deadline, start + 0.85)
    for attempt in range(36):
        if time.monotonic() >= dispatch_deadline:
            break
        offsets = ([0] * len(operations) if attempt < 6 else
                   [rng.uniform(-variation, variation) for _ in operations])
        trial = active_job_shop(operations, releases, due_dates, priorities, attempt % 6, offsets)
        cost = objective(trial)
        if cost < best_cost:
            best, best_cost = trial, cost

    integral_data = all(type(value) is int for value in (*releases, *due_dates, *priorities, *durations))
    if best_cost > 0 and integral_data and time.monotonic() + 0.4 < deadline:
        try:
            trial = polish_job_shop(operations, releases, due_dates, priorities, best, best_cost, deadline)
        except (ImportError, OverflowError):
            return best
        if objective(trial) < best_cost:
            best = trial
    return best
