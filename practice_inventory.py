"""Independent cost and feasibility check for the synthetic inventory fixture."""

from collections import Counter
from itertools import product


def stock_cost(instance, regular, express):
    days, items = instance['days'], instance['items']
    nodes = 2**days - 1
    for orders in (regular, express):
        if not isinstance(orders, list) or len(orders) != nodes:
            raise ValueError(f'Expected {nodes} order rows')
        for row in orders:
            if not isinstance(row, (tuple, list)) or len(row) != len(items):
                raise ValueError('Invalid order row width')
            if any(type(count) is not int or count < 0 for count in row):
                raise ValueError('Order counts must be nonnegative integers')

    def evaluate(node, day, stocks, arrivals, remaining):
        if node >= nodes:
            return sum(sum(stock) * item['expire'] for item, stock in zip(items, stocks))
        regular_counts, express_counts = regular[node], express[node]
        if any(express_counts):
            if not remaining:
                raise ValueError(f'Express quota exceeded at node {node}')
            remaining -= 1
        charge = instance['express_fee'] if any(express_counts) else 0
        future = arrivals.copy()
        layers = [stock.copy() for stock in stocks]
        regular_volume = express_volume = 0
        supplier_packs = Counter()
        for i, item in enumerate(items):
            ordered, rushed = regular_counts[i], express_counts[i]
            unit_volume = item['pack'] * item['volume']
            regular_volume += ordered * unit_volume
            express_volume += rushed * unit_volume
            layers[i][-1] += future.pop((day, i), 0) + rushed * item['pack']
            charge += rushed * item['express']
            if ordered:
                due = day + item['lead']
                if due >= days or ordered < item['minimum']:
                    raise ValueError(f'Invalid regular order at node {node}, item {i}')
                future[due, i] = future.get((due, i), 0) + ordered * item['pack']
                supplier_packs[item['supplier']] += ordered
                charge += ordered * item['regular']
        if regular_volume > instance['regular_capacity'][day]:
            raise ValueError(f'Regular daily volume exceeded at node {node}')
        if express_volume > instance['express_capacity'][day]:
            raise ValueError(f'Express daily volume exceeded at node {node}')
        volume = sum(sum(stock) * item['volume'] for stock, item in zip(layers, items))
        if volume > instance['cold_capacity']:
            raise ValueError(f'Cold capacity exceeded at node {node}')
        for supplier_id, count in supplier_packs.items():
            supplier = instance['suppliers'][supplier_id]
            charge += supplier['fee']
            if count >= supplier['threshold']:
                charge -= count * supplier['rebate']
        total = 0
        for branch in range(2):
            demand = instance['demand'][2 * node + branch]
            aged = []
            branch_charge = 0
            for item, stock, needed in zip(items, layers, demand):
                after_sales = []
                for lot in stock:
                    sold = min(lot, needed)
                    needed -= sold
                    after_sales.append(lot - sold)
                branch_charge += needed * item['lost'] + after_sales[0] * item['expire']
                branch_charge += sum(after_sales[1:]) * item['hold']
                aged.append(after_sales[1:] + [0])
            total += (charge + branch_charge) * 2 ** (days - day - 1)
            total += evaluate(2 * node + branch + 1, day + 1, aged, future, remaining)
        return total

    return evaluate(0, 0, [item['initial'] for item in items], {}, instance['express_days'])


def check_stock(instance, solution):
    if set(solution) != {'regular', 'express', 'objective_value'}:
        raise ValueError('Unexpected or missing result fields')
    expected = stock_cost(instance, solution['regular'], solution['express'])
    if type(solution['objective_value']) is not int or solution['objective_value'] != expected:
        raise ValueError(f'Reported objective should be {expected}')
    return expected


def stock_fixture_reference(instance):
    """Exhaustively check this two-day fixture only."""
    if instance['days'] != 2:
        raise ValueError('The reference enumerator expects the two-day fixture')
    items = instance['items']

    def order_rows(capacity):
        unit_volumes = [item['volume'] * item['pack'] for item in items]
        ranges = [range(1 + capacity // volume) for volume in unit_volumes]
        return [row for row in product(*ranges)
                if sum(count * volume for count, volume in zip(row, unit_volumes)) <= capacity]

    root_regular = order_rows(instance['regular_capacity'][0])
    express_by_day = [order_rows(capacity) for capacity in instance['express_capacity']]
    zeros = tuple(0 for _ in items)
    best = stock_cost(instance, [zeros] * 3, [zeros] * 3)
    for ordinary, first, left, right in product(root_regular, express_by_day[0],
                                                express_by_day[1], express_by_day[1]):
        try:
            candidate = stock_cost(instance, [ordinary, zeros, zeros], [first, left, right])
        except ValueError:
            continue
        best = min(best, candidate)
    return best
