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


def capacitated_bisection(weights, edges, edge_costs, capacity, anchor=0):
    """Return (group containing anchor, other group, cut cost) for integer weights."""
    lower = max(0, sum(weights) - capacity - weights[anchor])
    upper = capacity - weights[anchor]
    if lower > upper:
        raise ValueError('No feasible weight interval')

    chosen = {anchor}
    if lower:
        eligible = [i for i, weight in enumerate(weights)
                    if i != anchor and 0 < weight <= upper]
        if (len(eligible) + 1) * (upper + 1) > 512_000_000:
            raise ValueError('Weighted bisection exceeds the bitset memory budget')
        mask = (1 << (upper + 1)) - 1
        layers = [1]
        for i in eligible:
            previous = layers[-1]
            reachable = (previous | (previous << weights[i])) & mask
            layers.append(reachable)
            valid = reachable >> lower
            if valid:
                target = lower + ((valid & -valid).bit_length() - 1)
                break
        else:
            raise ValueError('No feasible split of the supplied weights')
        for index in range(len(layers) - 1, 0, -1):
            if (layers[index - 1] >> target) & 1 == 0:
                node = eligible[index - 1]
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
