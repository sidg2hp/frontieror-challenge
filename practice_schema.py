"""Validate the pilot schemas and expose named arguments to generated solvers."""

import math
from heapq import heapify, heappop, heappush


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


def stock_paths(demand, days, nodes):
    paths = []
    for leaf in range(nodes + 1):
        node = 0
        decisions, requests = [], []
        for shift in reversed(range(days)):
            decisions.append(node)
            edge = 2 * node + ((leaf >> shift) & 1)
            requests.append(demand[edge])
            node = edge + 1
        paths.append((decisions, requests))
    return paths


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
    paths = stock_paths(demand, days, nodes)
    scenarios = [(buckets, [row[j] for row in path], *costs[j])
                 for _, path in paths for j, buckets in enumerate(initial)]
    return {'decision_nodes': nodes, 'item_count': len(items), 'scenarios': scenarios}


def bind_stock_express(data):
    base = bind_stock(data)
    nodes, items, days = base['decision_nodes'], base['item_count'], data['days']
    daily = array(data['express_capacity'], 'express_capacity', days)
    capacities = [integer(daily[(node + 1).bit_length() - 1], 'express capacity')
                  for node in range(nodes)]
    stock_items = [(row['initial'], integer(row['pack'], 'pack', minimum=1),
                    integer(row['volume'], 'volume', minimum=1),
                    *(integer(row[key], key) for key in ('express', 'lost', 'hold', 'expire')))
                   for row in data['items']]
    return {'decision_nodes': nodes, 'item_count': items, 'stock_items': stock_items,
            'paths': stock_paths(data['demand'], days, nodes), 'capacities': capacities,
            'quota': integer(data['express_days'], 'express_days'),
            'fee': integer(data['express_fee'], 'express_fee'),
            'cold': integer(data['cold_capacity'], 'cold_capacity')}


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


def numeric_row(values, path, length):
    return [number(value, f'{path}[{i}]') for i, value in enumerate(array(values, path, length))]


def bind_crew(data):
    dims = data['dimensions']
    m = integer(dims['num_rows'], 'num_rows', minimum=1)
    n = integer(dims['num_cols'], 'num_cols', minimum=1)
    costs = numeric_row(data['cost_vector'][:n], 'cost_vector', n)
    columns = array(data['constraint_matrix_A']['columns'][:n], 'columns', n)
    A = [[0] * n for _ in range(m)]
    for j, legs in enumerate(columns):
        for i in array(legs, f'columns[{j}]'):
            if 0 <= integer(i, 'flight leg') < m:
                A[i][j] = 1
    lower, upper = [1] * m, [1] * m
    if data.get('has_base_constraints'):
        base = data['base_constraints']
        count = integer(base['num_constraints'], 'num_constraints')
        weights = array(base['D_matrix']['rows'], 'D_matrix.rows', count)
        A.extend(numeric_row(row, 'base weights', n) for row in weights)
        lower.extend(numeric_row(base['lower_bounds_d1'], 'lower_bounds_d1', count))
        upper.extend(numeric_row(base['upper_bounds_d2'], 'upper_bounds_d2', count))
    return {'costs': costs, 'A': A, 'lower': lower, 'upper': upper}


def distinct_ids(values, path, allowed):
    ids = [integer(value, path) for value in array(values, path)]
    if len(set(ids)) != len(ids) or not set(ids) <= allowed:
        raise ValueError(f'{path}: duplicate or unknown ID')
    return ids


def validate_crew(arguments, result):
    number(result['objective_value'], 'objective_value')
    n = len(arguments['costs'])
    selected = distinct_ids(result['selected_rotations'], 'selected_rotations', set(range(n)))
    result['variable_values'] = {str(j): int(j in selected) for j in range(n)}


def ordered_records(records, count, path):
    ordered = sorted(array(records, path, count), key=lambda record: record['id'])
    if [integer(record['id'], path) for record in ordered] != list(range(count)):
        raise ValueError(f'{path}: expected zero-based IDs')
    return ordered


def bind_facility(data):
    nf, nc, ns = (integer(data[key], key, minimum=1)
                  for key in ('num_facilities', 'num_customers', 'num_scenarios'))
    facilities = ordered_records(data['facilities'], nf, 'facilities')
    scenarios = ordered_records(data['scenarios'], ns, 'scenarios')
    by_facility = [numeric_row(row, 'unit costs', nc)
                   for row in array(data['transportation_costs'], 'transportation_costs', nf)]
    return {
        'capacity': [number(row['capacity'], 'capacity') for row in facilities],
        'fixed': [number(row['opening_cost'], 'opening_cost') for row in facilities],
        'cost_by_customer': [list(row) for row in zip(*by_facility, strict=True)],
        'demand': [numeric_row(row['demands'], 'demands', nc) for row in scenarios],
        'probability': [number(row['probability'], 'scenario probability') for row in scenarios],
    }


def validate_facility(arguments, result):
    number(result['objective_value'], 'objective_value')
    nf = len(arguments['capacity'])
    nc = len(arguments['cost_by_customer'])
    opened = distinct_ids(result['open_facilities'], 'open_facilities', set(range(nf)))
    result['x'] = {str(i): int(i in opened) for i in range(nf)}
    flows = array(result.pop('shipments'), 'shipments', len(arguments['demand']))
    shipments = {}
    for k, records in enumerate(flows):
        per_scenario = {}
        for record in array(records, 'scenario shipments'):
            i, j, quantity = array(record, 'shipment', 3)
            if integer(i, 'facility') not in opened or integer(j, 'customer') >= nc:
                raise ValueError(f'shipments[{k}]: unknown customer or closed facility')
            amount = number(quantity, 'quantity')
            row = per_scenario.setdefault(str(i), {})
            if amount < 0 or str(j) in row:
                raise ValueError(f'shipments[{k}]: negative or duplicate shipment')
            row[str(j)] = amount
        shipments[str(k)] = per_scenario
    result['y'] = shipments


def bind_divisible(data):
    n = integer(data['num_customers'], 'num_customers', minimum=1)
    customers = sorted(array(data['customers'], 'customers', n), key=lambda customer: customer['id'])
    if [integer(record['id'], 'customer') for record in customers] != list(range(1, n + 1)):
        raise ValueError('customers: expected IDs 1 through n')
    raw_distance = [numeric_row(row, 'distance row', n + 1)
                    for row in array(data['distance_matrix'], 'distance_matrix', n + 1)]
    original_ids = [0, *range(1, n + 1), *range(1, n + 1)]
    return {
        'delivery': [0] + [integer(record['delivery_demand'], 'delivery') for record in customers],
        'pickup': [0] + [integer(record['pickup_demand'], 'pickup') for record in customers],
        'capacity': integer(data['vehicle_capacity'], 'vehicle_capacity', minimum=1),
        'distance': [[raw_distance[a][b] for b in original_ids] for a in original_ids],
    }


def validate_divisible(arguments, result):
    n = len(arguments['delivery']) - 1
    if 'customer_routes' in result:
        original = array(result.pop('customer_routes'), 'customer_routes')
        customers = set(range(1, n + 1))
        result['routes'] = [[0, *(node for i in distinct_ids(route, 'customer route', customers)
                                  for node in (i, n + i)), 0] for route in original]
    all_nodes = set(range(1, 2 * n + 1))
    visited = []
    detailed = []
    for route in array(result['routes'], 'routes'):
        route = array(route, 'route')
        if len(route) < 3 or route[0] != 0 or route[-1] != 0:
            raise ValueError('Expected a nonempty closed depot route')
        visited.extend(distinct_ids(route[1:-1], 'route nodes', all_nodes))
        stops = []
        for node in route:
            cid = node - n if node > n else node
            role = 'depot' if node == 0 else ('backhaul' if node > n else 'linehaul')
            stops.append({'node_id': node, 'customer_id': cid, 'entity_type': role,
                          'delivery': arguments['delivery'][cid] if role == 'linehaul' else 0,
                          'pickup': arguments['pickup'][cid] if role == 'backhaul' else 0})
        detailed.append(stops)
    distinct_ids(visited, 'visited nodes', all_nodes)
    if set(visited) != all_nodes:
        raise ValueError('Every linehaul and backhaul node must appear once')
    result['routes_detailed'] = detailed
    distance = arguments['distance']
    result['objective_value'] = math.fsum(distance[a][b] for route in result['routes']
                                           for a, b in zip(route, route[1:]))


def bind_dial(data):
    n = integer(data['num_users'], 'num_users', minimum=1)
    count = 2 * n + 2
    nodes = sorted(array(data['nodes'], 'nodes', count), key=lambda row: row['node_id'])
    if [integer(row['node_id'], 'node_id') for row in nodes] != list(range(count)):
        raise ValueError('Expected consecutive node IDs from origin to destination')
    coords = [(number(row['x'], 'x'), number(row['y'], 'y')) for row in nodes]
    service = [number(row['service_duration'], 'service_duration') for row in nodes]
    distance = [[math.hypot(x - a, y - b) for a, b in coords] for x, y in coords]
    scale = 100_000
    windows = [(math.ceil(scale * number(row['earliest_time'], 'earliest_time')),
                math.floor(scale * number(row['latest_time'], 'latest_time'))) for row in nodes]
    loads = [number(row['load'], 'load') for row in nodes]
    if any(type(load) is not int for load in loads):
        raise ValueError('Expected integer passenger counts')
    return {
        'vehicles': integer(data['num_vehicles'], 'num_vehicles', minimum=1),
        'capacity': integer(data['vehicle_capacity'], 'vehicle_capacity', minimum=1),
        'pairs': [(i, i + n) for i in range(1, n + 1)], 'distance': distance,
        'loads': loads, 'windows': windows, 'service': service,
        'cost_ticks': [[round(scale * time) for time in row] for row in distance],
        'transit': [[math.ceil(scale * (time + service[i])) for time in row]
                    for i, row in enumerate(distance)],
        'ride_upper': [math.floor(scale * (number(data['maximum_ride_time'], 'maximum_ride_time')
                                          + duration)) for duration in service],
        'span_limit': math.floor(scale * number(data['maximum_route_duration'], 'route duration')),
        'scale': scale,
    }


def validate_dial(arguments, result):
    count = arguments['vehicles']
    finish = len(arguments['distance']) - 1
    routes = array(result['routes'], 'routes', count)
    ticks = array(result.pop('ticks'), 'ticks', count)
    allowed = set(range(1, finish))
    visited = []
    times = {}
    positions = {}
    for k, route in enumerate(routes):
        route = array(route, 'route')
        if len(route) < 2 or route[0] != 0 or route[-1] != finish:
            raise ValueError('Every route must start and end at its designated depot')
        visited.extend(distinct_ids(route[1:-1], 'visited node', allowed))
        positions.update({node: (k, index) for index, node in enumerate(route[1:-1])})
        time_row = array(ticks[k], 'route ticks', len(route))
        keys = [f'depot_start_{k}', *(str(node) for node in route[1:-1]), f'depot_end_{k}']
        for key, tick in zip(keys, time_row):
            times[key] = integer(tick, 'tick') / arguments['scale']
    distinct_ids(visited, 'visited nodes', allowed)
    if set(visited) != allowed:
        raise ValueError('Every user pickup and drop-off is required')
    for pickup, dropoff in arguments['pairs']:
        a, i = positions[pickup]
        b, j = positions[dropoff]
        if a != b or i >= j:
            raise ValueError(f'Pickup {pickup} and drop-off {dropoff} must be ordered on the same route')
    distance = arguments['distance']
    result['objective_value'] = math.fsum(distance[a][b] for route in routes
                                           for a, b in zip(route, route[1:]))
    result['routes'] = {str(k): route for k, route in enumerate(routes)}
    result['service_times'] = times
    result['ride_times'] = {str(i): times[str(j)] - times[str(i)] - arguments['service'][i]
                            for i, j in arguments['pairs']}


def bind_shuttle(data):
    horizon = integer(data['last_departure'], 'last_departure')
    arrivals = array(data['arrivals'], 'arrivals')
    count = len(arrivals[0]['counts'])
    releases = [[0] * count for _ in range(horizon + 1)]
    for batch in arrivals:
        minute = integer(batch['time'], 'arrival time')
        if minute > horizon:
            raise ValueError('Arrival is after last departure')
        counts = rows([batch['counts']], 'counts', 1, count)[0]
        for j, quantity in enumerate(counts):
            releases[minute][j] += quantity
    stops, ride, duration = [], [], []
    for route in array(data['routes'], 'routes'):
        route_stops = distinct_ids(route['stops'], 'stops', set(range(count)))
        stops.append(route_stops)
        ride.append(rows([route['ride_times']], 'ride_times', 1, len(route_stops))[0])
        duration.append(integer(route['duration'], 'duration', minimum=1))
    return {'fleet': integer(data['fleet_size'], 'fleet size', minimum=1),
            'capacity': integer(data['capacity'], 'capacity', minimum=1),
            'releases': releases, 'stops': stops, 'ride': ride, 'duration': duration,
            'wait_weight': integer(data['wait_weight'], 'wait_weight', minimum=1),
            'ride_weight': integer(data['ride_weight'], 'ride_weight', minimum=1)}


def validate_shuttle(arguments, result):
    slots = array(result.pop('departures'), 'departures')
    fleet = [(0, vehicle) for vehicle in range(arguments['fleet'])]
    heapify(fleet)
    trips = []
    departure_cost = 0
    for slot in sorted(slots, key=lambda value: value[0]):
        t, r, trip_count, loads = array(slot, 'departure', 4)
        if integer(t, 'departure minute') >= len(arguments['releases']):
            raise ValueError('Departure after the horizon')
        if integer(r, 'route') >= len(arguments['stops']):
            raise ValueError('Unknown shuttle route')
        remaining_trips = integer(trip_count, 'trip count', minimum=1)
        remaining = rows([loads], 'loads', 1, len(arguments['stops'][r]))[0].copy()
        passengers = sum(remaining)
        capacity = arguments['capacity']
        if not remaining_trips <= passengers <= remaining_trips * capacity:
            raise ValueError('Passenger count is inconsistent with the number of trips')
        departure_cost += sum(quantity * (t * arguments['wait_weight'] + ride * arguments['ride_weight'])
                              for quantity, ride in zip(remaining, arguments['ride'][r]))
        for future in reversed(range(remaining_trips)):
            available, vehicle = heappop(fleet)
            if available > t:
                raise ValueError('Aggregate departures exceed the available fleet')
            room = min(capacity, passengers - future)
            board = []
            for j, quantity in enumerate(remaining):
                taking = min(room, quantity)
                board.append(taking)
                room -= taking
                remaining[j] -= taking
                passengers -= taking
            trips.append({'vehicle': vehicle, 'departure': t, 'route': r, 'board': board})
            heappush(fleet, (t + arguments['duration'][r], vehicle))
    release_cost = sum(t * arguments['wait_weight'] * sum(row)
                       for t, row in enumerate(arguments['releases']))
    result['objective_value'] = departure_cost - release_cost
    result['trips'] = trips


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


BINDERS = {'stocksim2026': bind_stock, 'fischetti1998': bind_route, 'barnhart2000': bind_flow,
           'hoffman1993': bind_crew, 'bodur2017': bind_facility, 'nagy2015': bind_divisible,
           'cordeau2006': bind_dial, 'wang2019_lmts': bind_shuttle}
ALTERNATE_BINDINGS = {'stocksim2026-express': ('stocksim2026', bind_stock_express)}
BINDERS.update({name: binder for name, (_, binder) in ALTERNATE_BINDINGS.items()})
VALIDATORS = {'stocksim2026': validate_stock, 'fischetti1998': validate_route,
              'barnhart2000': validate_flow, 'hoffman1993': validate_crew,
              'bodur2017': validate_facility, 'nagy2015': validate_divisible,
              'cordeau2006': validate_dial, 'wang2019_lmts': validate_shuttle}
