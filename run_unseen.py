"""Generate and freeze a local solver from a problem bundle before testing its holdout."""

import argparse
import ast
import hashlib
from inspect import getsource
import json
import math
import os
from pathlib import Path
import re
import tempfile
import time
from zipfile import ZIP_DEFLATED, ZipFile

from jsonschema import Draft202012Validator, exceptions

from feasible_primitives import (active_job_shop, best_fit_bins, capacitated_bisection,
                                 capacity_quadratic_selection, dispatch_job_shop, optimize_bisection,
                                 optimize_job_shop, polish_job_shop, refine_bisection_swaps)
from run_practice import ENTRY_SOURCE, ROOT, THINK_TOKENS, evaluate_case, extract_code, generate, save_json


ENDPOINT = 'http://127.0.0.1:8077/v1/chat/completions'
SYSTEM = (
    'Implement one complete Python module, starting with imports or def solve(instance, time_limit_s). '
    'Input is the raw decoded JSON dictionary. Return a JSON-serializable solution dictionary with a '
    'finite numeric objective_value. Use the actual field names and witness from the supplied schema. '
    'Use the standard library, NumPy, SciPy, OR-Tools or NetworkX as needed. No file or network access. '
    'Return Python in one code block, with no placeholders. Produce a feasible incumbent and exit '
    'within the supplied time budget. Handle input dimensions dynamically. Recompute the witness '
    'objective exactly before returning. Use one finite construction pass before attempting any search.'
)
SCIPY_API = (
    'The installed interfaces are scipy.optimize.milp(c, *, integrality=None, bounds=None, '
    'constraints=None, options=None), Bounds(lb, ub), and LinearConstraint(A, lb, ub). '
    'Use one integrality entry per variable (1 for integer); use one lower and upper value '
    'per constraint row. For a binary bound use Bounds(0, 1). Put time_limit in options.'
)
RECIPES = (
    ('job-shop', r'\bjob[- ]shop\b',
     'Dispatch each job\'s next operation at or after both job readiness and machine readiness. '
     'Update readiness at completion. Tardiness is measured against due dates after scheduling.'),
    ('routing', r'\b(route|routing|depot|tour|vehicle)\b',
     'Build a feasible route first, then use incremental-cost insertion and local moves. '
     'Check capacity, time windows, and the full ordered route before returning.'),
    ('quadratic-selection', r'\b(quadratic|off-diagonal|profit matrix|pairwise profit)\b',
     'For a capacity-constrained subset, start with a feasible set and add items by their exact '
     'marginal contribution per unit of resource. For a sum over a quadratic matrix, the '
     'marginal for item i is the diagonal plus both the row and column contributions for each '
     'previously chosen item. Initialize marginals to the diagonal and update when adding an item. '
     'Use a finite greedy loop over available items. Recompute the exact objective from the chosen '
     'IDs with nested sums before returning. If the solution schema specifies flags, emit one '
     'integer zero or one per item, not a list of chosen indices. Skip optional swaps initially.'),
    ('balanced-partition', r'\b(bisection|cut edges|graph partition)\b',
     'First obtain a feasible split using the weight bounds alone. A subset-sum bitset or '
     'bounded weight DP can find a subset whose weight falls in the required interval. '
     'For a required reference node in the first group, initialize a predecessor dictionary '
     'at its weight. For every other node, iterate a snapshot of reachable sums and record '
     '(previous sum, node) only for newly reachable sums up to capacity. Stop when a sum '
     'reaches total weight minus capacity, then backtrack to the starting sum. The other '
     'group is the exact complement. Count each supplied cut edge once. Do not rely on a '
     'balanced-looking greedy split when weight bounds are exact.'),
    ('network', r'\b(flow|commodity|transportation|shipment)\b',
     'Preserve IDs and directions. Try a bounded graph or sparse linear model. Track shared '
     'capacities and reconstruct each flow or path. ' + SCIPY_API),
    ('bottleneck-assignment', r'\bbottleneck assignment\b',
     'For small instances enumerate permutations if the given size bound allows it. For larger '
     'ones, search the sorted edge costs for the first threshold admitting a perfect matching. '
     'Compute the largest cost on the selected matching.'),
    ('bin-packing', r'\bbin[- ]packing\b|\bidentical bins\b|\bpack\b[^.]+\bbins\b',
     'Create a feasible packing by placing items heaviest first into a bin with enough remaining '
     'capacity. Open a new bin whenever necessary. Include every required copy in the witness.'),
    ('discrete-model', r'\b(binary|assignment|cover|partition|conflict|schedule|knapsack|integer)\b',
     'Use a simple feasible construction first. For linear constraints, consider a small '
     'integer model. Reconstruct selected IDs from the incumbent and check it. ' + SCIPY_API),
)
FALLBACK = ('general', 'Choose the simplest plausible feasible construction or model. Recompute '
            'the objective from the returned decisions and handle empty or boundary cases.')
BINDING_SYSTEM = (
    'Write only one Python function def solve(instance, time_limit_s). Use the supplied primitive '
    'as a function already defined in the same module. Call it with the actual instance fields '
    'and map its return values into the exact solution fields. Return the function in one Python '
    'code block. Omit imports, other functions and additional optimization.'
)
PRIMITIVES = {
    'quadratic-selection': (
        r'\bknapsack\b', capacity_quadratic_selection,
        'capacity_quadratic_selection(weights, profits, capacity) returns (flags, objective). '
        'Pass the list of weights and the complete square profit matrix as given. The flags '
        'are one integer zero or one per item and objective counts both directions of each pair.',
    ),
    'balanced-partition': (
        r'\bbisection\b', optimize_bisection,
        'optimize_bisection(weights, edges, edge_costs, capacity, time_limit_s, anchor=0) returns '
        '(anchor_group, other_group, objective). Use the exact graph indexing, pass the '
        'edge costs in edge order, forward time_limit_s, and pass the required anchor '
        'or use the default node zero.',
    ),
    'bin-packing': (
        r'\bidentical bins\b|\bone-dimensional bin[- ]packing\b', best_fit_bins,
        'best_fit_bins(item_ids, weights, demands, capacity) returns a list of bins. Each bin '
        'is a list of the original item IDs, repeated for multiple copies. Pass parallel lists '
        'of IDs, weights and demands. Use demand 1 for each individually listed item. The '
        'number of bins is len(bins). If the witness uses weights instead of IDs, pass the '
        'weights as both the item_ids and the weights. Map the bins into the exact output fields.',
    ),
    'job-shop': (
        r'\bweighted tardiness\b', optimize_job_shop,
        'optimize_job_shop(operations, releases, due_dates, priorities, time_limit_s) returns '
        '(starts, completions) by job-list position. Each operations[j] is the complete '
        'ordered list of (machine_id, processing_time) pairs. If input operations are JSON '
        'objects, explicitly build each pair from its fields. Pass the given release and due '
        'dates directly: never derive them from a factor when the job gives an exact date. Forward time_limit_s. '
        'Each starts[j] gives one start time per operation in the original sequence. Use the '
        'actual job and machine IDs in the witness. At job position j, compute tardiness as '
        'max(0, completions[j] - due_dates[j]). Compute the objective using the original '
        'input priorities[j], even if the output schedule omits weights.',
    ),
}
PRIMITIVE_SUPPORT = {
    optimize_bisection: (capacitated_bisection, refine_bisection_swaps),
    optimize_job_shop: (dispatch_job_shop, active_job_shop, polish_job_shop),
}


def safe_name(value, label):
    if not isinstance(value, str) or not re.fullmatch(r'[a-zA-Z0-9_-]+', value):
        raise ValueError(f'{label} must contain only letters, numbers, hyphens and underscores')
    return value


def bundle_file(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f'Bundle file is missing or outside its folder: {name}')
    return path


def local_references(schema):
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key in ('$ref', '$dynamicRef') and (not isinstance(value, str) or not value.startswith('#')):
                raise ValueError('Use inline or local fragment schema references')
            local_references(value)
    elif isinstance(schema, list):
        for value in schema:
            local_references(value)


def annotation_shape(value):
    """Extract conservative type checks from the portal's annotated JSON examples."""
    if isinstance(value, dict):
        return {'type': ['object', 'null'],
                'properties': {key: annotation_shape(item) for key, item in value.items()}}
    if isinstance(value, list):
        return {'type': ['array', 'null'], **({'items': annotation_shape(value[0])} if len(value) == 1 else {})}
    if isinstance(value, str):
        match = re.match(r'^\s*<\s*(integer|float|number|int|str|string|boolean|bool|list|dict)\b', value, re.I)
        types = {'int': 'integer', 'float': 'number', 'str': 'string', 'bool': 'boolean',
                 'list': 'array', 'dict': 'object'}
        if match:
            name = match.group(1).lower()
            return {'type': [types.get(name, name), 'null']}
    return {}


def make_validator(schema, dialect):
    checked = annotation_shape(schema) if dialect == 'annotated' else schema
    local_references(checked)
    Draft202012Validator.check_schema(checked)
    validator = Draft202012Validator(checked)

    def validate(data):
        error = next(validator.iter_errors(data), None)
        if error:
            raise ValueError(f'{error.json_path}: {error.message[:450]}')

    return validate


def recipe_for(problem):
    overview = ' '.join(problem.get(key, '') for key in ('formulation', 'statement')).lower()
    return next(((name, recipe) for name, pattern, recipe in RECIPES if re.search(pattern, overview)), FALLBACK)


def bind_primitive(code, primitive):
    functions = ast.parse(code).body
    if (len(functions) != 1 or not isinstance(functions[0], ast.FunctionDef) or functions[0].name != 'solve'
            or functions[0].decorator_list):
        raise ValueError('Return exactly one undecorated solve function')
    if not any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
               and node.func.id == primitive.__name__ for node in ast.walk(functions[0])):
        raise ValueError(f'The solve function must call {primitive.__name__}')
    definitions = (*PRIMITIVE_SUPPORT.get(primitive, ()), primitive)
    sources = [getsource(function).rstrip() for function in definitions]
    return '\n\n\n'.join([*sources, code.lstrip()])


def explicit_job_shop_binding(problem):
    """Bind a known annotated job-shop schema with directly supplied dates."""
    if problem.get('schema_dialect') != 'annotated':
        return None
    try:
        job = problem['instance_schema']['jobs'][0]
        output = problem['solution_schema']
        scheduled = output['schedule'][0]
        if (not {'job_id', 'weight', 'release_date', 'due_date'} <= job.keys()
                or not {'machine', 'processing_time'} <= job['operations'][0].keys()
                or set(output) != {'objective_value', 'schedule'}
                or set(scheduled) != {'job_id', 'completion_time', 'tardiness', 'operations'}
                or set(scheduled['operations'][0]) != {'machine', 'start_time'}):
            return None
    except (AttributeError, IndexError, KeyError, TypeError):
        return None
    return '''def solve(instance, time_limit_s):
    jobs = instance['jobs']
    routing = [[(operation['machine'], operation['processing_time'])
                for operation in job['operations']] for job in jobs]
    starts, ends = optimize_job_shop(routing, [job['release_date'] for job in jobs],
                                     [job['due_date'] for job in jobs], [job['weight'] for job in jobs],
                                     time_limit_s)
    schedule = []
    objective = 0
    for job, start_times, end in zip(jobs, starts, ends):
        tardiness = max(0, end - job['due_date'])
        objective += job['weight'] * tardiness
        schedule.append({'job_id': job['job_id'], 'completion_time': end, 'tardiness': tardiness,
                         'operations': [{'machine': operation['machine'], 'start_time': start}
                                        for operation, start in zip(job['operations'], start_times)]})
    return {'objective_value': objective, 'schedule': schedule}
'''


def case_paths(root, entries, seen):
    for entry in entries:
        name = safe_name(entry['id'], 'Case ID')
        path = bundle_file(root, entry['instance'])
        digest = hashlib.sha256(path.read_bytes()).digest()
        if name in seen or path in seen or digest in seen:
            raise ValueError(f'Duplicate case: {name}')
        seen.update((name, path, digest))
        reference = entry.get('reference')
        if reference is not None and (type(reference) not in (int, float) or not math.isfinite(reference)):
            raise ValueError(f'Invalid local reference for {name}')
        yield path, name, reference


def compact_example(value):
    if isinstance(value, dict):
        return {key: compact_example(item) for key, item in list(value.items())[:16]}
    if isinstance(value, list):
        return [compact_example(item) for item in value[:2]]
    return value[:80] if isinstance(value, str) else value


def candidate_rank(rows, direction, anchors):
    accepted = [row for row in rows if row['feasible']]
    sense = 1 if direction == 'maximize' else -1
    quality = sum(sense * (row['objective'] - anchors[row['case']]) /
                  max(1, abs(anchors[row['case']])) for row in accepted)
    return len(accepted), quality, -sum(row['seconds'] for row in accepted)


def evaluate(code, slug, cases, folder, checker, validate, time_limit):
    folder.mkdir()
    return [evaluate_case(code, slug, case, folder / case[1], official=False, checker=checker,
                          validate_solution=validate, time_limit=time_limit) for case in cases]


def run_bundle(manifest, output, attempts, tokens):
    root = manifest.parent
    problem = json.loads(manifest.read_text())
    slug = safe_name(problem['slug'], 'Problem slug')
    direction = problem['direction']
    time_limit = problem.get('time_limit_s', 60)
    dialect = problem.get('schema_dialect', 'json-schema')
    if (direction not in ('minimize', 'maximize') or type(time_limit) is not int or not 1 <= time_limit <= 300
            or dialect not in ('json-schema', 'annotated')):
        raise ValueError('Invalid direction, time limit or schema dialect')
    checker = bundle_file(root, problem['checker'])
    validate_input = make_validator(problem['instance_schema'], dialect)
    validate_solution = make_validator(problem['solution_schema'], dialect)
    seen = set()
    dev = list(case_paths(root, problem['development'], seen))
    if not dev:
        raise ValueError('Need at least one development case')
    for path, _, _ in dev:
        validate_input(json.loads(path.read_text()))
    recipe_name, recipe = recipe_for(problem)
    sample = json.dumps(compact_example(json.loads(dev[0][0].read_text())), ensure_ascii=False)[:2200]
    base_prompt = (f"Problem: {problem['statement']}\nDirection: {direction}\n"
                   f"Input schema: {json.dumps(problem['instance_schema'])}\n"
                   f"Solution schema: {json.dumps(problem['solution_schema'])}\n"
                   f'Truncated development input for concrete field shapes: {sample}\nSuggested method: {recipe}')
    binding = PRIMITIVES.get(recipe_name)
    if binding and not re.search(binding[0], problem['statement'], re.IGNORECASE):
        binding = None
    binding_prompt = f'{base_prompt}\nAvailable feasibility primitive: {binding[2]}' if binding else ''
    prompt = binding_prompt or base_prompt
    reports = []
    candidates = []
    anchors = {case: reference for _, case, reference in dev if reference is not None}
    diagnostics = []
    for attempt in range(1, attempts + 1):
        folder = output / f'attempt-{attempt}'
        folder.mkdir()
        primitive = binding[1] if binding else None
        known_binding = explicit_job_shop_binding(problem) if attempt == 1 and primitive is optimize_job_shop else None
        if known_binding:
            raw, metrics = known_binding, {'method': 'explicit-schema-binding'}
        else:
            messages = [{'role': 'system', 'content': BINDING_SYSTEM if primitive else SYSTEM},
                        {'role': 'user', 'content': prompt}]
            save_json(folder / 'prompt.json', messages)
            try:
                raw, metrics = generate(ENDPOINT, messages, tokens)
            except OSError as error:
                save_json(folder / 'generation-error.json', {'error': str(error)})
                if not candidates:
                    raise
                print(slug, 'generation stopped; retaining evaluated candidates', flush=True)
                break
        (folder / 'response.txt').write_text(raw)
        generated = extract_code(raw)
        code = generated
        build_error = None
        if primitive:
            try:
                code = bind_primitive(generated, primitive)
            except (SyntaxError, ValueError) as error:
                build_error = str(error)
        fingerprint = hashlib.sha256(code.encode()).hexdigest()
        (folder / 'solver.py').write_text(code)
        if build_error:
            rows = [{'case': name, 'reference_objective': reference, 'feasible': False,
                     'error': build_error} for _, name, reference in dev]
        else:
            rows = evaluate(code, slug, dev, folder / 'development', checker, validate_solution, time_limit)
        report = {'attempt': attempt, 'solver_sha256': fingerprint, 'generation': metrics,
                  'primitive': primitive.__name__ if primitive else None, 'cases': rows}
        save_json(folder / 'summary.json', report)
        reports.append(report)
        candidates.append(code)
        errors = [row for row in rows if not row['feasible']]
        for row in rows:
            if row['feasible']:
                anchors.setdefault(row['case'], row['objective'])
        print(slug, 'development', attempt, f'{len(rows) - len(errors)}/{len(rows)} accepted', flush=True)
        if not errors:
            break
        diagnostic = errors[0]['error'].splitlines()[-1][:650] if errors[0]['error'] else 'Evaluation failed'
        repeated = diagnostic in diagnostics or fingerprint in (item['solver_sha256'] for item in reports[:-1])
        diagnostics.append(diagnostic)
        diagnostic_prompt = '\n'.join(dict.fromkeys(diagnostics))
        if repeated or attempt + 1 == attempts:
            binding = None
            prompt = (f'{base_prompt}\nPrevious development failures:\n{diagnostic_prompt}\n'
                      'Start a fresh implementation focused on feasibility. Prefer standard Python '
                      'and a deterministic construction. Use the exact witness fields and indices. '
                      'Skip optional optimization. Return a complete solver.')
        else:
            prompt = (f'{binding_prompt if binding else base_prompt}\n'
                      f'Previous code:\n```python\n{generated[:5000]}\n```\n'
                      f'Development failure:\n{diagnostic_prompt}\n'
                      'Correct the failure and verify the exact fields and witness shapes.')

    index = max(range(len(reports)), key=lambda i: candidate_rank(reports[i]['cases'], direction, anchors))
    chosen = candidates[index]
    frozen = {'attempt': index + 1, 'solver_sha256': reports[index]['solver_sha256'],
              'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest(),
              'recipe': recipe_name, 'primitive': reports[index]['primitive']}
    (output / 'solver.py').write_text(chosen)
    save_json(output / 'selection.json', frozen)

    holdout = list(case_paths(root, problem.get('holdout', []), seen))
    for path, _, _ in holdout:
        validate_input(json.loads(path.read_text()))
    held = evaluate(chosen, slug, holdout, output / 'holdout', checker, validate_solution, time_limit)
    if all(row['feasible'] for row in reports[index]['cases'] + held):
        with ZipFile(output / 'candidate.zip', 'x', compression=ZIP_DEFLATED) as archive:
            archive.writestr(f'{slug}/solve.py', ENTRY_SOURCE)
            archive.writestr(f'{slug}/solver.py', chosen)
        if (output / 'candidate.zip').stat().st_size > 4_000_000:
            raise ValueError('Candidate archive exceeds the Main Track archive limit')
    result = {'problem': slug, 'model': os.environ.get('FRONTIEROR_MODEL_NAME'),
              'time_limit_s': time_limit, 'attempt_limit': attempts, 'completion_limit': tokens,
              'thinking_budget': THINK_TOKENS, 'selection': frozen, 'attempts': reports, 'holdout': held}
    save_json(output / 'summary.json', result)
    print(slug, 'holdout', f"{sum(row['feasible'] for row in held)}/{len(held)} accepted", output, flush=True)
    return all(row['feasible'] for row in reports[index]['cases'] + held)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', action='append', type=Path, required=True)
    parser.add_argument('--attempts', type=int, choices=(1, 2, 3, 4), default=3)
    parser.add_argument('--tokens', type=int, choices=range(128, 4097), metavar='128..4096', default=1800)
    args = parser.parse_args()
    run_root = ROOT / '.local/runs'
    run_root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"{time.strftime('%Y%m%d-%H%M%S')}-unseen-", dir=run_root))
    print(f'Unseen workflow outputs: {output}', flush=True)
    failed = False
    for i, manifest in enumerate(args.bundle):
        folder = output / f'bundle-{i + 1}'
        folder.mkdir()
        try:
            success = run_bundle(manifest.resolve(), folder, args.attempts, args.tokens)
        except (OSError, ValueError, KeyError, TypeError, exceptions.SchemaError) as error:
            save_json(folder / 'error.json', {'bundle': str(manifest), 'error': str(error)})
            print(f'{manifest}: {error}', flush=True)
            success = False
        failed |= not success
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
