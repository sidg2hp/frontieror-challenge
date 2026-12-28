"""Small local test cases and prompt material for the feasibility trial."""

from itertools import combinations, permutations


STATEMENTS = {
    "fischetti1998": """
Orienteering, maximize total city prize. Input fields are n, depot, t0 (time budget),
prizes (dict keyed by city ID as a string), and travel_times (dict keyed by '(i,j)'
for i<j, sometimes with spaces). Cities have IDs 1..n. Times are nonnegative and
symmetric on the complete graph. Use the provided times; do not assume the
triangle inequality. Choose a subset and order it into a depot cycle with at
least three distinct cities. Count each city's prize once and respect t0. Output objective_value,
visited_nodes (the unique visited cities including depot), edges (list of city ID
pairs), and tour (ordered IDs, depot at both ends). Work on small and large cases.
""",
    "barnhart2000": """
Unsplittable integer multicommodity flow, minimize total route and rejection cost.
Input network has nodes and arcs. Each arc has arc_id, from_node, to_node, capacity,
and cost per bandwidth unit. Input commodities.commodity_list has commodity_id,
origin, destination, demand, revenue, and artificial_arc_cost per bandwidth unit.
For each commodity either reject it or send its full demand on a directed path.
Total demand on each arc must stay within capacity. Cost is demand times the sum
of arc costs for a routed commodity, or demand times artificial_arc_cost when
rejected. Output objective_value and commodities (one entry per commodity) with
commodity_id, rejected (boolean), and path_arcs (empty if rejected, otherwise
an ordered list of objects with from, to, arc_id). IDs need not be consecutive.
""",
    "stocksim2026": """
Perishable inventory on a binary demand tree, minimize total cost over all leaves.
Input: days T, cold_capacity, daily regular_capacity and express_capacity lists,
express_days (per-path quota), express_fee, suppliers (fee, threshold, rebate),
items (initial, pack, volume, supplier, lead, minimum, regular, express, hold,
expire, lost), and demand. Each item stores initial units by remaining lifetime,
oldest first; its initial array length is shelf life. Pack sizes and volumes are
positive. All costs and quantities are integers. There are B=2**T-1 decision
nodes in breadth-first order; node b has demand[2*b] and demand[2*b+1], leading
to children 2*b+1 and 2*b+2. Each order is chosen before either demand is known.
At each node first receive due regular deliveries. New regular orders arrive on
day+lead, must arrive before T, and positive counts must meet minimum. Express
is immediate, with a fee and one quota day per node if any item uses express.
Check daily order capacities using packs*pack*volume, and check physical cold
capacity after arrivals before sales. Each supplier charges its fee once when
used, and once total regular packs reach its threshold, rebates every pack.
For each branch, satisfy demand oldest first, losing unmet units charged at lost.
Expire remaining oldest units for expire per unit. Age remaining stock, charge
hold on all survivors even on the final day, and at the horizon charge expire
on all survivors. Each branch gets its own inherited inventory, pending orders,
quota and accumulated cost. Output exactly regular and express (B by item count
nonnegative integer pack matrices), and integer objective_value. Add the full
accumulated costs of every leaf, without averaging.
""",
}

RECIPES = {
    "fischetti1998": (
        "Construct a budget-feasible depot triangle before improvement. Parse the "
        "distance table once. Insert unvisited cities using prize and incremental "
        "travel time, then try 2-opt or exchanges. Recompute travel and prize from "
        "the final tour and respect a monotonic-clock deadline."
    ),
    "barnhart2000": (
        "The all-rejected solution is feasible. Route high-value commodities "
        "first on cheapest directed paths with enough residual capacity. Consider "
        "a few different deterministic orderings and keep the cheapest full "
        "assignment. Preserve each arc ID and use demand times per-unit cost."
    ),
    "stocksim2026": (
        "Build a simulator that checks all tree branches and recomputes exact leaf "
        "costs. Start with zero orders when feasible. Improve by adjusting whole "
        "packs at one node and keeping a move only if the simulator validates "
        "every future branch and lowers total cost. Separate regular placement "
        "from receipt, and make state copies before branching."
    ),
}

SCHEMA_EXAMPLES = {
    'fischetti1998': (
        'JSON keys stay strings: instance["travel_times"]["(1,2)"] is a number, '
        'and instance["prizes"]["2"] is a number. Parse the string keys before '
        'using numeric city pairs. If the tour is [1,2,3,1], return visited_nodes '
        '[1,2,3] and edges [[1,2],[2,3],[3,1]].'
    ),
    'barnhart2000': (
        'Read arcs from instance["network"]["arcs"] and commodity records from '
        'instance["commodities"]["commodity_list"]. The output has a flat list '
        'under commodities. An example rejection entry is {"commodity_id":7,'
        '"rejected":true,"path_arcs":[]}. Preserve every input commodity ID '
        'exactly once even if all are rejected.'
    ),
    'stocksim2026': (
        'For a one-item example, the data includes {"days":1, '
        '"items":[{"initial":[1,2],"lost":8,"hold":1,"expire":2}], '
        '"demand":[[1],[5]]}. The actual records have additional order fields. '
        'Access the cost as item["lost"], item["hold"], or item["expire"]. '
        'Read the initial buckets from item["initial"] and an integer demand '
        'from instance["demand"][edge][j]. For T=2 and one item, '
        'regular=[[0],[0],[0]] and express=[[0],[0],[0]] contain three rows. '
        'The result must contain objective_value as a Python int.'
    ),
}

CONTRACT_RECIPES = {
    'fischetti1998': (
        'Use the standard library ast.literal_eval to decode each parenthesized JSON '
        'distance key into a pair of integers. Check all depot triangles to get a '
        'valid cycle, then greedily insert any new city where its extra travel '
        'fits the budget. Return the three separate witnesses as specified. '
        'Use the direct cycle cost formula for triangles and incremental cost for '
        'insertions. This simple method is enough for the first version.'
    ),
    'barnhart2000': (
        'Loop through instance["commodities"]["commodity_list"]. Create a residual '
        'capacity dictionary keyed by each input arc_id. For each commodity, '
        'run BFS using only arcs that can carry its demand. Track predecessor '
        'arc IDs to reconstruct an ordered path. Subtract demand from residual '
        'capacity on the path. Compute an objective accumulator inside this loop '
        'using the original input commodity and arc records, then emit an output '
        'row. The output row omits demand and costs, so never read them back from '
        'that row. Reject any unroutable commodity and report its penalty.'
    ),
    'stocksim2026': (
        'Try an express-only baseline. Set regular to zeros. Write a short '
        'recursive FIFO simulator for express orders including fees, shared '
        'capacity, quota and exact terminal cost. Start with all-zero express '
        'counts and recompute the correct objective. If time allows, try adding '
        'one express pack to one decision node, rejecting any policy infeasible '
        'on any path. Keep the cheapest valid policy. Regular purchasing and '
        'supplier discounts are unnecessary for this first solver.'
    ),
}

BASELINE_RECIPES = {
    'fischetti1998': (
        'Find a budget-feasible triangle using exactly the depot and two other '
        'cities. Input: depot is an integer, t0 is the budget, prizes maps JSON '
        'string IDs to numbers, and travel_times maps strings such as "(1, 2)" '
        'to numbers. Read all inputs with separate named dict lookups such as '
        'instance["depot"]. Use ast.literal_eval on each distance key, then sort the two '
        'integer endpoints for a canonical tuple. Also sort both endpoints on '
        'every distance lookup. Enumerate pairs a,b from the prize IDs excluding '
        'depot. Compare distance(depot,a) + distance(a,b) + distance(b,depot) '
        'against t0. Among feasible pairs maximize the sum of the three prizes. '
        'Return tour=[depot,a,b,depot], visited_nodes=[depot,a,b], '
        'edges=[[depot,a],[a,b],[b,depot]], and objective_value equal to the three '
        'prizes added together. At least one feasible pair exists on these cases.'
    ),
    'barnhart2000': (
        'Use the simple all-rejected baseline. Do not parse arcs or implement '
        'routing. Loop over instance["commodities"]["commodity_list"], a list of dicts. '
        'For every record emit its '
        'commodity_id, rejected=true and path_arcs=[]. Sum the product of each '
        'record\'s demand and artificial_arc_cost for the objective.'
    ),
    'stocksim2026': (
        'Compute the cost of buying nothing in this perishable stock problem. '
        'Read only these instance keys: days, items, demand. Compute one integer '
        'total_cost before constructing any order matrices. Walk the binary tree '
        'recursively from node 0 and day 0. In each of its two branches, the demand '
        'for item j is instance["demand"][2*node+branch][j]. Start that branch '
        'with fresh copies of the inherited bucket lists. For each item subtract '
        'that demand oldest-bucket-first from the copied stock. Price unmet units '
        'at item["lost"], then pop index 0 and price the expired units at item["expire"]. '
        'Price remaining units at item["hold"] and append an empty bucket. Start at '
        'the root using initial bucket lists from item["initial"]. Carry each branch\'s '
        'cost forward with the aged stock to child 2*node+branch+1. At day==days, '
        'price the surviving stock at item["expire"], add the accumulated path cost, '
        'and return. Sum these costs over all leaves. In the final return statement '
        'put that sum in objective_value and create the regular and express matrices '
        'inline, both filled entirely with integer zero, both with (2**days)-1 rows '
        'and len(items) columns. Do not simulate any orders or modify these matrices.'
    ),
}

SCHEMA_RECIPES = {
    'wang2019_lmts': (
        'Implement solve_bound(fleet, capacity, releases, stops, ride, duration, wait_weight, '
        'ride_weight, time_limit_s). Use from ortools.sat.python import cp_model. '
        'T=len(releases) and J=len(releases[0]); releases[t][j] is the passengers arriving '
        'at minute t for destination j. stops[r][p] is the destination at position p '
        'on route r; ride[r][p] its ride minutes, and duration[r] the full round trip. '
        'Use aggregate integer departures x[t,r] in 0..fleet and boards b[t,r,p] '
        'in 0..fleet*capacity for all t=0..T-1 and every route. Require '
        'x[t,r] <= sum_p b[t,r,p] <= capacity*x[t,r] using two separate Add calls. '
        'For each minute now, sum x[t,r] with t <= now < t+duration[r] and bound by fleet. '
        'For each destination j and minute now, cumulative board counts for route positions '
        'with stops[r][p]==j and departure t<=now may not exceed cumulative releases. '
        'At now=T-1 require equality. Minimize sum of each b[t,r,p] times '
        '(t*wait_weight + ride[r][p]*ride_weight). The omitted constant for full waiting '
        'cost is sum(t*wait_weight*sum(releases[t]) for t in range(T)). '
        'Use CpSolver with max_time_in_seconds=time_limit_s and num_search_workers=1. '
        'For each positive chosen x emit [t,r,x, [b loads by route position]]. Return '
        '{"objective_value": int(round(solver.ObjectiveValue())) minus the omitted constant, '
        '"departures": these records}. The adapter assigns vehicles and splits the chosen '
        'aggregate board counts into individual trips. Use complete code with no placeholders.'
    ),
    'cordeau2006': (
        'Implement solve_bound(vehicles, capacity, pairs, distance, loads, windows, scale, '
        'service, transit, ride_upper, span_limit, cost_ticks, time_limit_s). '
        'Call the supplied make_model(vehicles, capacity, pairs, loads, windows, transit, '
        'ride_upper, span_limit, cost_ticks) and unpack manager, routing, time_dim. '
        'Do not implement make_model. Import pywrapcp and routing_enums_pb2 from ortools.constraint_solver. '
        'Make DefaultRoutingSearchParameters with PARALLEL_CHEAPEST_INSERTION and GUIDED_LOCAL_SEARCH. '
        'Set params.time_limit.seconds = min(18, int(time_limit_s)). SolveWithParameters. '
        'For each vehicle set index=routing.Start(v). In a while True loop, append node '
        'manager.IndexToNode(index) to route and assignment.Value(time_dim.CumulVar(index)) '
        'to route_ticks. Then if routing.IsEnd(index) break. Otherwise advance using '
        'index=assignment.Value(routing.NextVar(index)). This includes the end tick. '
        'Return {"routes": routes, "ticks": ticks}. The adapter computes raw route distance '
        'from the witness and fills the portal dictionaries. Do not compute an objective here.'
    ),
    'hoffman1993': (
        'Implement solve_bound(costs, A, lower, upper, time_limit_s). costs is the vector of '
        'rotation costs. A is a ready-to-use constraint matrix and lower and upper are its '
        'row bounds, including any weighted crew-base rows. Choose binary rotation variables '
        'with from scipy.optimize import Bounds, LinearConstraint, milp. Set '
        'bounds=Bounds(0, 1), constraints=LinearConstraint(A, lower, upper), '
        'c=costs, integrality=np.ones(len(costs)), and options={"time_limit": time_limit_s}. '
        'Bounds must be an actual Bounds object, not a list of pairs. '
        'Select indices j where result.x[j] exceeds 0.5 and recompute the sum of their costs. '
        'Return {"objective_value": total, "selected_rotations": chosen_indices}. '
        'The adapter writes the corresponding binary variable dictionary.'
    ),
    'bodur2017': (
        'Implement solve_bound(capacity, fixed, cost_by_customer, demand, probability, time_limit_s). '
        'Use all facilities, indices 0..len(capacity)-1. cost_by_customer[j][i] is unit price '
        'for customer j and facility i. demand is a list of scenarios. '
        'An existing module-level function allocate(capacity, cost_by_customer, needs) handles '
        'one scenario and returns its shipment triples (facility, customer, quantity). '
        'Do not define allocate. Build shipments with a list comprehension over demand, '
        'calling allocate once for each needs. Thus shipments[k] is the entire list for '
        'scenario k, even when it is empty. Start the total at sum(fixed). Enumerate shipments '
        'and for each (i,j,q) in shipments[k] add probability[k]*cost_by_customer[j][i]*q. '
        'Return {"objective_value": total, "open_facilities": list(range(len(capacity))), '
        '"shipments": shipments}. Include every facility, even one with no shipments. '
        'Never determine the open list from the shipment triples. No libraries are needed.'
    ),
    'nagy2015': (
        'Implement solve_bound(delivery, pickup, capacity, distance, time_limit_s). '
        'delivery and pickup are lists indexed by original customers 0..n, depot 0 has zero '
        'demand. n=len(delivery)-1. The output uses IDs i for delivery and n+i for pickup. '
        'distance[a][b] is already expanded to those same IDs, including depot 0. '
        'One feasible baseline serves each original customer i together on [0,i,n+i,0]. '
        'Deliver first, then pick up; load never exceeds max(delivery[i],pickup[i]). Include '
        'both IDs exactly once even when the individual demand is zero. In this route the two '
        'nondepot visits are co-located. Objective is the sum over all routes of original '
        'matrix distances over every consecutive leg. Return {"routes": routes, '
        '"objective_value": total}. The adapter builds per-stop details. No other fields needed.'
    ),
    'stocksim2026': (
        'Implement solve_bound(decision_nodes, item_count, scenarios, time_limit_s). '
        'The separately defined function price_path(initial, demand, lost, hold, expire) '
        'is already available and returns an integer cost for one scenario record. '
        'Each element s in scenarios is exactly those five arguments in that order. '
        'Compute total by summing price_path(*s) over all scenarios. Make regular '
        'and express separate zero matrices with decision_nodes rows and item_count '
        'columns. Return {"objective_value": total, "regular": regular, "express": express}. '
        'Do not redefine price_path or inspect the scenario records.'
    ),
    'fischetti1998': (
        'Implement solve_bound(depot, budget, cities, prizes, travel, time_limit_s). '
        'Inputs: cities is list[int], prizes is list[float], travel is list[list[float]]. '
        'City IDs directly index both lists. A function seed_tour(depot, cities, travel) '
        'is defined elsewhere. Call it to get (tour, cost), a feasible [depot,a,b,depot] '
        'with exact total cost. Do not rewrite the seed function. Set unused to cities minus tour. '
        'While time remains, reset best score to -inf and best move to None at the top of the loop. '
        'Then scan each unused city c and each edge at position i from '
        'tour[i] to tour[i+1]. Compute delta=travel[tour[i]][c]+travel[c][tour[i+1]]-'
        'travel[tour[i]][tour[i+1]]. If cost+delta<=budget, score=prizes[c]/(2+max(delta,0)). '
        'Track the best feasible (score, city, position, delta) for this scan. '
        'Insert the winning city at position+1, remove it from unused and add '
        'its delta to the cost. Break only if no feasible insertion exists or time is up. '
        'Return {"tour": tour, "visited_nodes": tour[:-1], "edges": list of consecutive '
        'edge pairs, "objective_value": sum of prizes of tour[:-1]}. Keep the source short.'
    ),
    'barnhart2000': (
        'Implement solve_bound(arcs, requests, time_limit_s), built-in Python only. '
        'arcs is a list of (arc_id, tail, head, capacity, unit_cost) tuples, '
        'requests a list of (commodity_id, origin, destination, demand, reject_unit_cost). '
        'Build adj[tail] as a list of (arc_id, head, unit_cost) tuples. A helper '
        'shortest_path(adj, origin, destination, demand, residual) is defined elsewhere. '
        'It returns (unit_cost, ordered arc-ID list), or (inf, []) when unroutable. '
        'Do not rewrite the helper. Try several seeded orders of requests. For each order '
        'start with a fresh residual {arc_id: capacity}, and total=0. For every request, '
        'call the helper with that same residual. If path unit_cost<reject_unit_cost, '
        'subtract its demand from residual on each returned arc ID and add demand*unit_cost '
        'to total. Otherwise reject and add demand*reject_unit_cost to total. '
        'Save the rows and total from the cheapest ordering. Respect a monotonic deadline. '
        'For each request emit one dict with commodity_id, rejected (bool), and path_arcs. '
        'Use the ordered list of integer arc IDs from the helper as path_arcs. Rejection '
        'uses []. The adapter fills arc endpoints. Return {"objective_value": best_cost, '
        '"commodities": best_rows}. Keep code short.'
    ),
}

FACILITY_ALLOCATION_PROMPT = (
    'Write one function allocate(capacity, cost_by_customer, needs). capacity is a list of '
    'facility capacities. needs is the list of customer quantities for ONE scenario. '
    'cost_by_customer[j][i] is cost for customer j at facility i. Copy capacity into available. '
    'For each j, remaining in enumerate(needs), sort facility indices by cost_by_customer[j][i]. '
    'Visit them in that order. If remaining is zero break; otherwise ship '
    'min(available[i], remaining), subtract this quantity from available[i] and remaining, '
    'and append (i,j,quantity) when quantity > 0. Continue through multiple facilities if needed. '
    'Return the complete list of triples after all customers. Do not change capacity or needs.'
)

DIAL_MODEL_PROMPT = (
    'Write make_model(vehicles, capacity, pairs, loads, windows, transit, ride_upper, span_limit, cost_ticks). '
    'Import pywrapcp from ortools.constraint_solver. All matrix and window quantities are already integers. '
    'Let n=len(loads). Use exactly the four-argument overload '
    'pywrapcp.RoutingIndexManager(n, vehicles, [0]*vehicles, [n-1]*vehicles). '
    'Create RoutingModel(manager). SetArcCostEvaluatorOfAllVehicles using '
    'routing.RegisterTransitMatrix(cost_ticks). Use routing.RegisterTransitMatrix(transit) '
    'for time and routing.RegisterUnaryTransitVector(loads) for load. '
    'Use routing.AddDimension(time_callback_id, horizon, horizon, False, "Time") where '
    'horizon=max(hi for lo,hi in windows), and routing.AddDimension(load_callback_id, 0, capacity, True, "Load"). '
    'Get time_dim = routing.GetDimensionOrDie("Time"). For each node 1..n-2, call '
    'time_dim.CumulVar(manager.NodeToIndex(node)).SetRange(*windows[node]). For each vehicle v '
    'set the ranges on time_dim.CumulVar(routing.Start(v)) and time_dim.CumulVar(routing.End(v)) '
    'using windows[0] and windows[-1]. Call time_dim.SetSpanUpperBoundForVehicle(span_limit,v). '
    'For each pair p,d, define a=manager.NodeToIndex(p) and b=manager.NodeToIndex(d). '
    'Call routing.AddPickupAndDelivery(a,b). Define begin=time_dim.CumulVar(a), '
    'end=time_dim.CumulVar(b). Use routing.solver().Add for each relation: '
    'routing.VehicleVar(a)==routing.VehicleVar(b), begin<=end, end<=begin+ride_upper[p]. '
    'Return manager, routing, time_dim. '
    'Do not search or serialize in make_model. Use positional OR-Tools calls and no other functions.'
)

STOCK_PRICE_PROMPT = (
    'Write the single function price_path(initial, demand, lost, hold, expire) -> int. '
    'initial is a nonempty list of integer quantities for one item, oldest bucket first. '
    'demand is a list of integer requests for successive days. The three costs are ints. '
    'Copy initial into stock at the beginning. Set cost to zero. For each requested '
    'quantity in demand, set remaining to requested. Iterate over stock indices from '
    'oldest to youngest. Sell min(remaining, stock[index]), decrement stock[index] '
    'and remaining by those sold units. After that inner loop add lost * remaining. '
    'Then save expired = stock.pop(0) and add expire * expired. Add hold * sum(stock), '
    'and append a zero to stock. After all days add expire * sum(stock) and return cost. '
    'No purchases or new stock are allowed. Examples: price_path([1,2],[1],8,1,2) '
    'returns 6 and price_path([1,2],[5],8,1,2) returns 16.'
)

ROUTE_SEED_PROMPT = (
    'Write only def seed_tour(depot, cities, travel). First filter depot out of cities. '
    'Use only the filtered list for both a and b. Minimize the sum '
    'travel[depot][a]+travel[a][b]+travel[b][depot] over distinct pairs a,b. '
    'At the end use the exact return shape: return [depot, a, b, depot], cost. '
    'The first return value is a mutable LIST and will be changed by the caller. '
    'Example: when depot=1 and the winning pair is 2,3, return ([1,2,3,1], total_cost). '
    'No extra functions, comments or code after the return.'
)

FLOW_PATH_PROMPT = (
    'Write one Python function shortest_path(adj, origin, destination, demand, residual). '
    'adj maps each node to outgoing (arc_id, head, unit_cost) tuples; use adj.get(node, []). '
    'residual maps arc IDs to capacity. All unit costs are nonnegative. Use heapq to run '
    'Dijkstra starting with (0, origin, ()) in the heap. Entries are (distance, node, '
    'tuple of arc IDs used in order). Maintain a settled node set. When you pop the '
    'destination return (distance, list(path)). Expand each node at most once. Unpack each '
    'outgoing arc as arc_id, head, edge_cost. If residual[arc_id] >= demand, push '
    'distance+edge_cost, head, and path with that arc ID appended. Do not overwrite distance '
    'with a single edge cost. Return (float("inf"), []) if no '
    'path exists. Include the heapq import. Do not mutate residual or adj.'
)


def orienteering_fixture():
    coordinates = [(0, 0), (1, 1), (2, 0), (2, 2), (4, 2), (4, 0)]
    cities = range(1, len(coordinates) + 1)
    distance = {
        (a, b): sum(abs(x - y) for x, y in zip(coordinates[a - 1], coordinates[b - 1]))
        for a, b in combinations(cities, 2)
    }
    prize = dict(zip(cities, (0, 2, 5, 4, 13, 10)))
    budget = 10
    feasible_rewards = []
    for count in range(2, len(coordinates)):
        for stops in permutations(range(2, len(coordinates) + 1), count):
            tour = (1, *stops, 1)
            if sum(distance[tuple(sorted(edge))] for edge in zip(tour, tour[1:])) <= budget:
                feasible_rewards.append(sum(prize[city] for city in stops))
    return {
        "n": len(coordinates),
        "depot": 1,
        "t0": budget,
        "prizes": {str(city): value for city, value in prize.items()},
        "travel_times": {str(edge): value for edge, value in distance.items()},
    }, max(feasible_rewards)


def flow_fixture():
    arcs = [(1, 2, 3), (2, 4, 3), (1, 3, 2), (3, 4, 2)]
    calls = [(3, 5), (2, 9), (2, 3)]
    return {
        "network": {
            "num_nodes": 4,
            "num_arcs": len(arcs),
            "nodes": [1, 2, 3, 4],
            "arcs": [
                {"arc_id": i, "from_node": a, "to_node": b, "capacity": cap, "cost": 0}
                for i, (a, b, cap) in enumerate(arcs, 1)
            ],
        },
        "commodities": {
            "num_commodities": len(calls),
            "commodity_list": [
                {"commodity_id": i, "origin": 1, "destination": 4, "demand": demand,
                 "revenue": penalty, "artificial_arc_cost": penalty}
                for i, (demand, penalty) in enumerate(calls, 1)
            ],
        },
        "objective": "minimize",
    }, 6  # Carry the three-unit call and the more valuable two-unit call.


def stock_fixture():
    common = {"volume": 1, "supplier": 0, "lead": 1, "minimum": 1,
              "regular": 2, "express": 4, "hold": 1, "expire": 2, "lost": 9}
    return {
        "days": 2,
        "cold_capacity": 3,
        "regular_capacity": [2, 0],
        "express_capacity": [2, 2],
        "express_days": 1,
        "express_fee": 1,
        "suppliers": [{"fee": 2, "threshold": 2, "rebate": 1}],
        "items": [
            {**common, "initial": [1, 0], "pack": 1},
            {**common, "initial": [0, 0], "pack": 2},
        ],
        "demand": [[2, 1], [0, 0], [0, 2], [2, 1], [1, 0], [2, 2]],
    }
