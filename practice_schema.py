"""Validate the pilot schemas and expose named arguments to generated solvers."""

import math


def number(value, path):
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f'{path}: expected a finite number')
    return value


def integer(value, path, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f'{path}: expected an integer >= {minimum}')
    return value


def array(value, path, length=None):
    if type(value) is not list or (length is not None and len(value) != length):
        size = '' if length is None else f' of length {length}'
        raise ValueError(f'{path}: expected a list{size}')
    return value


def rows(value, path, height, width):
    for i, row in enumerate(array(value, path, height)):
        for j, cell in enumerate(array(row, f'{path}[{i}]', width)):
            integer(cell, f'{path}[{i}][{j}]')
    return value


def bind_stock(data):
    days = integer(data['days'], 'days', minimum=1)
    items = array(data['items'], 'items')
    demand = array(data['demand'], 'demand')
    nodes = len(demand) // 2
    if not items or nodes.bit_length() != days or nodes & (nodes + 1):
        raise ValueError('Expected at least one item and a full binary demand tree')
    initial = []
    for j, item in enumerate(items):
        buckets = array(item['initial'], f'items[{j}].initial')
        if not buckets:
            raise ValueError(f'items[{j}].initial: expected at least one age bucket')
        for age, units in enumerate(buckets):
            integer(units, f'items[{j}].initial[{age}]')
        initial.append(buckets)
    costs = [tuple(integer(item[key], f'items[{j}].{key}') for key in ('lost', 'hold', 'expire'))
             for j, item in enumerate(items)]
    rows(demand, 'demand', 2 * nodes, len(items))
    paths = []
    for leaf in range(nodes + 1):
        node = 0
        requests = []
        for shift in reversed(range(days)):
            edge = 2 * node + ((leaf >> shift) & 1)
            requests.append(demand[edge])
            node = edge + 1
        paths.append(requests)
    scenarios = [(buckets, [row[j] for row in path], *costs[j])
                 for path in paths for j, buckets in enumerate(initial)]
    return {'decision_nodes': nodes, 'item_count': len(items), 'scenarios': scenarios}


def validate_stock(arguments, result):
    if type(result) is not dict or set(result) != {'regular', 'express', 'objective_value'}:
        raise ValueError('Expected regular, express and objective_value fields')
    height = arguments['decision_nodes']
    width = arguments['item_count']
    for field in ('regular', 'express'):
        rows(result[field], field, height, width)
    if type(result['objective_value']) is not int:
        raise ValueError('objective_value: expected an integer')


def bind_route(data):
    n = integer(data['n'], 'n', minimum=3)
    depot = integer(data['depot'], 'depot', minimum=1)
    if depot > n:
        raise ValueError('depot: unknown city')
    city_ids = range(1, n + 1)
    prizes = [0, *(number(data['prizes'][str(city)], f'prizes[{city}]') for city in city_ids)]
    travel = [[0] * (n + 1) for _ in range(n + 1)]
    edges = set()
    for key, raw_time in data['travel_times'].items():
        if not key.startswith('(') or not key.endswith(')'):
            raise ValueError(f'travel_times[{key!r}]: expected a parenthesized pair')
        a, b = sorted(map(int, key[1:-1].split(',')))
        if not 1 <= a < b <= n or (a, b) in edges:
            raise ValueError(f'travel_times[{key!r}]: invalid or duplicate city pair')
        time = number(raw_time, f'travel_times[{key!r}]')
        if time < 0:
            raise ValueError(f'travel_times[{key!r}]: negative travel time')
        edges.add((a, b))
        travel[a][b] = travel[b][a] = time
    if len(edges) != n * (n - 1) // 2:
        raise ValueError('travel_times: incomplete distance table')
    return {'depot': depot, 'budget': number(data['t0'], 't0'), 'cities': list(city_ids),
            'prizes': prizes, 'travel': travel}


def validate_route(arguments, result):
    if type(result) is not dict or not {'objective_value', 'tour', 'visited_nodes', 'edges'} <= result.keys():
        raise ValueError('Expected objective_value, tour, visited_nodes and edges')
    number(result['objective_value'], 'objective_value')
    tour = array(result['tour'], 'tour')
    depot = arguments['depot']
    if len(tour) < 4 or tour[0] != depot or tour[-1] != depot:
        raise ValueError('tour: expected a cycle from the depot with three distinct cities')
    visited = array(result['visited_nodes'], 'visited_nodes', len(tour) - 1)
    for city in tour + visited:
        if not 1 <= integer(city, 'city ID') < len(arguments['prizes']):
            raise ValueError(f'Unknown city {city}')
    if len(set(visited)) != len(visited) or set(visited) != set(tour[:-1]):
        raise ValueError('visited_nodes and tour must identify the same distinct cities')
    edges = [tuple(sorted(integer(city, 'edge city ID') for city in array(edge, 'edge', 2)))
             for edge in array(result['edges'], 'edges', len(visited))]
    if sorted(edges) != sorted(tuple(sorted(pair)) for pair in zip(tour, tour[1:])):
        raise ValueError('edges must match consecutive tour cities')


def bind_flow(data):
    network = data['network']
    nodes = {integer(node, 'node ID') for node in array(network['nodes'], 'network.nodes')}
    arcs = []
    for record in array(network['arcs'], 'network.arcs'):
        arc_id, origin, destination = (integer(record[key], key)
                                       for key in ('arc_id', 'from_node', 'to_node'))
        if not {origin, destination} <= nodes:
            raise ValueError(f'arc {arc_id}: unknown endpoint')
        arcs.append((arc_id, origin, destination, integer(record['capacity'], 'capacity'),
                     number(record['cost'], 'cost')))
    requests = []
    for record in array(data['commodities']['commodity_list'], 'commodity_list'):
        commodity, origin, destination = (integer(record[key], key)
                                          for key in ('commodity_id', 'origin', 'destination'))
        if not {origin, destination} <= nodes:
            raise ValueError(f'commodity {commodity}: unknown endpoint')
        requests.append((commodity, origin, destination, integer(record['demand'], 'demand'),
                         number(record['artificial_arc_cost'], 'artificial_arc_cost')))
    if len({row[0] for row in arcs}) != len(arcs) or len({row[0] for row in requests}) != len(requests):
        raise ValueError('Arc IDs and commodity IDs must be unique within their respective lists')
    return {'arcs': arcs, 'requests': requests}


def validate_flow(arguments, result):
    if type(result) is not dict or not {'objective_value', 'commodities'} <= result.keys():
        raise ValueError('Expected objective_value and an ordered commodities list')
    number(result['objective_value'], 'objective_value')
    expected = {row[0]: row[1:3] for row in arguments['requests']}
    arcs = {row[0]: row[1:3] for row in arguments['arcs']}
    seen = set()
    for record in array(result['commodities'], 'commodities', len(expected)):
        commodity = integer(record['commodity_id'], 'commodity_id')
        if commodity in seen or commodity not in expected:
            raise ValueError(f'Unexpected or duplicate commodity {commodity}')
        seen.add(commodity)
        rejected = record['rejected']
        path = array(record['path_arcs'], 'path_arcs')
        if type(rejected) is not bool or rejected and path:
            raise ValueError(f'commodity {commodity}: invalid rejection witness')
        if path and all(type(arc_id) is int for arc_id in path):
            if any(arc_id not in arcs for arc_id in path):
                raise ValueError(f'commodity {commodity}: unknown arc ID')
            path = [{'arc_id': arc_id, 'from': arcs[arc_id][0], 'to': arcs[arc_id][1]}
                    for arc_id in path]
            record['path_arcs'] = path
        origin, destination = expected[commodity]
        reached = origin
        for arc in path:
            arc_id = integer(arc['arc_id'], 'arc_id')
            a, b = (integer(arc[key], key) for key in ('from', 'to'))
            if arcs.get(arc_id) != (a, b) or a != reached:
                raise ValueError(f'commodity {commodity}: invalid or disconnected arc {arc_id}')
            reached = b
        if not rejected and reached != destination:
            raise ValueError(f'commodity {commodity}: path ends before its destination')


def bind(slug, data):
    try:
        return BINDERS[slug](data)
    except (KeyError, TypeError) as error:
        raise ValueError(f'{slug}: invalid instance field {error}') from error


def validate_witness(slug, arguments, result):
    if isinstance(result, dict):
        result = {key: normalize_json(value) for key, value in result.items()}
    VALIDATORS[slug](arguments, result)
    return result


def normalize_json(value):
    if type(value).__module__ == 'numpy':
        return value.tolist()
    if isinstance(value, (list, tuple)):
        return [normalize_json(item) for item in value]
    if isinstance(value, dict):
        return {key: normalize_json(item) for key, item in value.items()}
    return value


BINDERS = {'stocksim2026': bind_stock, 'fischetti1998': bind_route, 'barnhart2000': bind_flow}
VALIDATORS = {'stocksim2026': validate_stock, 'fischetti1998': validate_route,
              'barnhart2000': validate_flow}
