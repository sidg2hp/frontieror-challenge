"""Generate and evaluate one solver per family using laptop-only inference."""

import argparse
import ast
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import textwrap
import threading
import time
from urllib.request import Request, urlopen
from zipfile import ZIP_DEFLATED, ZipFile

from practice_cases import (
    BASELINE_RECIPES, CONTRACT_RECIPES, RECIPES, SCHEMA_EXAMPLES, SCHEMA_RECIPES, STATEMENTS,
    DIAL_MODEL_PROMPT, FACILITY_ALLOCATION_PROMPT, FLOW_PATH_PROMPT, ROUTE_SEED_PROMPT,
    STOCK_PRICE_PROMPT,
    flow_fixture, orienteering_fixture, stock_fixture,
)
from practice_inventory import check_stock, stock_fixture_reference
from practice_schema import ALTERNATE_BINDINGS, bind


ROOT = Path(__file__).resolve().parent
BENCHMARK = ROOT / '.local/practice/benchmark/tasks'
OFFICIAL = ROOT / '.local/practice/official'
PYTHON = ROOT / '.venv/bin/python'
KEY_FILE = ROOT / '.local/toolchain/server.key'
SCHEMA_SOURCE = (ROOT / 'practice_schema.py').read_text()
ENTRY_SOURCE = (ROOT / 'solve_entry.py').read_text()
SUPPORT_PROMPTS = {'stocksim2026': ('price', STOCK_PRICE_PROMPT),
                   'fischetti1998': ('seed', ROUTE_SEED_PROMPT),
                   'barnhart2000': ('path', FLOW_PATH_PROMPT),
                   'bodur2017': ('allocate', FACILITY_ALLOCATION_PROMPT),
                   'cordeau2006': ('model', DIAL_MODEL_PROMPT)}
THINK_TOKENS = int(os.environ.get('FRONTIEROR_THINK_TOKENS', '0'))
MEASUREMENT_WRAPPER = """import resource
from pathlib import Path
from solve import main

main()
Path('resource.txt').write_text(str(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss))
"""


def save_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')


def extract_code(response):
    opening = re.match(r'^\s*```(?:python)?[^\S\n]*\n', response)
    return response[opening.end():].split('```', 1)[0] if opening else response


def contract_solver(slug, kernel, binding=None):
    return (kernel.rstrip() + '\n\n\ndef solve(instance, time_limit_s):\n'
            '    from copy import deepcopy\n'
            '    from practice_schema import bind, validate_witness\n'
            f'    arguments = bind({(binding or slug)!r}, instance)\n'
            '    result = solve_bound(**deepcopy(arguments), time_limit_s=time_limit_s)\n'
            f'    return validate_witness({slug!r}, arguments, result)\n')


def incumbent_kernel(source):
    tree = ast.parse(source)
    definitions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    bound = definitions.get('solve_bound')
    wrapper = definitions.get('solve')
    if bound is None or wrapper is None:
        raise ValueError('Schema incumbent must include solve_bound and solve')
    lines = source.splitlines(keepends=True)
    lines[bound.lineno - 1] = lines[bound.lineno - 1].replace('def solve_bound(', 'def baseline_bound(', 1)
    del lines[wrapper.lineno - 1:wrapper.end_lineno]
    return ''.join(lines).rstrip()


def official_reference(slug, instance):
    data = json.loads(instance.read_text())
    if slug == 'stocksim2026':
        return stock_fixture_reference(data) if data['days'] == 2 else None
    local = BENCHMARK / slug
    benchmark_instance = local / 'instance' / instance.name
    reference = local / 'gurobi_solution' / instance.name.replace('instance', 'solution')
    if reference.is_file() and benchmark_instance.is_file():
        if data == json.loads(benchmark_instance.read_text()):
            return json.loads(reference.read_text())['objective_value']
    return None


def prepare_cases(folder, official, problems):
    cases = {}
    for slug, fixture_factory in [('fischetti1998', orienteering_fixture),
                                 ('barnhart2000', flow_fixture)]:
        benchmark_dir = BENCHMARK / slug
        sample, reference = fixture_factory()
        synthetic = folder / f'{slug}-synthetic.json'
        save_json(synthetic, sample)
        cases[slug] = [(synthetic, 'synthetic', reference)]
        if official:
            continue
        for filename, label in [('tiny_instance.json', 'public-tiny'),
                                ('large_instance_1.json', 'public-large')]:
            instance = benchmark_dir / 'instance' / filename
            if instance.is_file():
                reference_name = filename.replace('instance', 'solution')
                reference_file = benchmark_dir / 'gurobi_solution' / reference_name
                objective = json.loads(reference_file.read_text())['objective_value']
                cases[slug].append((instance, label, objective))
    sample = stock_fixture()
    synthetic = folder / 'stocksim2026-synthetic.json'
    save_json(synthetic, sample)
    cases['stocksim2026'] = [(synthetic, 'synthetic', stock_fixture_reference(sample))]
    if official:
        for slug in problems:
            cases.setdefault(slug, [])
            problem = OFFICIAL / slug
            instances = sorted(problem.glob('*instance*.json'))
            if not instances or not (problem / 'feasibility_check.py').is_file():
                raise FileNotFoundError(f'Missing official instances or checker in {problem}')
            cases[slug].extend((path, f'official-{path.stem}', official_reference(slug, path))
                               for path in instances)
    return cases


def observe_gpu(stop, samples):
    if not shutil.which('nvidia-smi'):
        return
    while not stop.is_set():
        try:
            reading = subprocess.check_output([
                'nvidia-smi', '--query-gpu=memory.used', '--format=csv,noheader,nounits',
            ], timeout=2, text=True)
            samples.append(int(reading.splitlines()[0]))
        except (OSError, ValueError, IndexError, subprocess.SubprocessError):
            return
        stop.wait(0.5)


def generate(endpoint, messages, tokens):
    request = Request(endpoint, data=json.dumps({
        'model': 'local', 'messages': messages, 'max_tokens': tokens,
        'temperature': 0, 'seed': 17,
        'chat_template_kwargs': {'enable_thinking': THINK_TOKENS > 0},
    }).encode(), headers={'Content-Type': 'application/json',
                          'Authorization': f'Bearer {KEY_FILE.read_text().strip()}'})
    samples = []
    stop = threading.Event()
    observer = threading.Thread(target=observe_gpu, args=(stop, samples), daemon=True)
    observer.start()
    started = time.monotonic()
    try:
        with urlopen(request, timeout=240) as response:
            result = json.load(response)
    finally:
        stop.set()
        observer.join()
    choice = result['choices'][0]
    metrics = {
        'seconds': round(time.monotonic() - started, 3),
        'gpu_peak_mib': max(samples, default=None),
        'usage': result.get('usage'),
        'finish_reason': choice['finish_reason'],
        'server_timings': result.get('timings'),
    }
    return choice['message']['content'] or '', metrics


def sandbox_command(workspace, slug, time_limit):
    cpus = os.sched_getaffinity(0)
    available_cores = {}
    for cpu in sorted(cpus):
        topology = Path(f'/sys/devices/system/cpu/cpu{cpu}/topology')
        domain = (topology / 'physical_package_id').read_text().strip()
        core = (topology / 'core_id').read_text().strip()
        available_cores.setdefault((domain, core), cpu)
    selected = ','.join(str(cpu) for cpu in list(available_cores.values())[:2])
    return [
        'taskset', '-c', selected,
        'bwrap', '--unshare-all', '--die-with-parent', '--new-session', '--clearenv',
        '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
        '--symlink', 'usr/lib', '/lib', '--symlink', 'usr/lib64', '/lib64',
        '--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
        '--ro-bind', str(PYTHON.parent.parent), str(PYTHON.parent.parent),
        '--bind', str(workspace), '/work', '--chdir', '/work',
        '--setenv', 'PATH', '/usr/bin', '--setenv', 'PYTHONHASHSEED', '17',
        '--setenv', 'OPENBLAS_NUM_THREADS', '1', '--setenv', 'OMP_NUM_THREADS', '1',
        '/usr/bin/prlimit', '--as=4294967296', '--fsize=16777216', '--',
        str(PYTHON), 'launch.py', '--problem', slug, '--instance', 'instance.json',
        '--output', 'solution.json', '--time-limit', str(time_limit),
    ]


def check_result(slug, instance, solution, folder, label, official, *, checker=None,
                 validate_solution=None):
    result = json.loads(solution.read_text())
    objective = result['objective_value']
    if type(objective) not in (int, float) or not math.isfinite(objective):
        raise ValueError('Invalid objective_value')
    if validate_solution is not None:
        validate_solution(result)
    if checker is None and label == 'synthetic' and slug == 'stocksim2026':
        return check_stock(json.loads(instance.read_text()), result)
    checker_root = OFFICIAL if official else BENCHMARK
    if checker is None:
        checker = checker_root / slug / 'feasibility_check.py'
    report = folder / 'checker.json'
    checked = subprocess.run([str(PYTHON), str(checker), '--instance_path', str(instance),
                              '--solution_path', str(solution), '--result_path', str(report)],
                             check=False, capture_output=True, text=True, timeout=15)
    if not report.is_file():
        raise ValueError(f'Checker did not produce a report: {checked.stderr[-500:]}')
    verdict = json.loads(report.read_text())
    if not verdict['feasible']:
        raise ValueError('; '.join(map(str, verdict.get('violations', [])))[:900])
    checked_objective = verdict.get('computed_objective_value')
    if checked_objective is None:
        return objective
    if type(checked_objective) not in (int, float) or not math.isfinite(checked_objective):
        raise ValueError('Checker returned a non-finite objective')
    return checked_objective


def evaluate_case(code, slug, case, folder, *, official, checker=None,
                  validate_solution=None, time_limit=60):
    instance, label, reference = case
    folder.mkdir()
    started = time.monotonic()
    report = {'case': label, 'reference_objective': reference}
    with tempfile.TemporaryDirectory(prefix='solver-', dir=folder.parent) as scratch:
        workspace = Path(scratch)
        (workspace / 'solver.py').write_text(code)
        (workspace / 'launch.py').write_text(MEASUREMENT_WRAPPER)
        (workspace / 'solve.py').write_text(ENTRY_SOURCE)
        if checker is None:
            (workspace / 'practice_schema.py').write_text(SCHEMA_SOURCE)
        shutil.copyfile(instance, workspace / 'instance.json')
        log = workspace / 'solver.log'
        try:
            with log.open('w') as output:
                job = subprocess.run(sandbox_command(workspace, slug, time_limit), stdout=output,
                                     stderr=subprocess.STDOUT, timeout=time_limit, check=False)
            report['seconds'] = round(time.monotonic() - started, 3)
            if job.returncode != 0:
                with log.open() as output:
                    output.seek(0, os.SEEK_END)
                    output.seek(max(0, output.tell() - 1600))
                    raise ValueError(f'Solver exited {job.returncode}: {output.read()}')
            resource = (workspace / 'resource.txt').read_text().splitlines()[-1]
            report['peak_rss_kib'] = int(resource)
            solution = workspace / 'solution.json'
            shutil.copyfile(solution, folder / 'solution.json')
            report['objective'] = check_result(slug, instance, solution, folder, label, official,
                                               checker=checker, validate_solution=validate_solution)
            report['feasible'] = True
        except subprocess.TimeoutExpired:
            report.update(feasible=False, error=f'Exceeded a local {time_limit}-second execution or checker limit')
        except (OSError, KeyError, TypeError, ValueError) as error:
            report.update(feasible=False, error=str(error)[:1700])
    return report


def evaluate_problem(slug, cases, mode, endpoint, budget, examples, folder, *, official,
                     attempt_limit, schema_prompt, schema_support, schema_binding, schema_incumbent):
    folder.mkdir()
    instruction = ('Implement solve(instance, time_limit_s) -> dict in Python 3. '
                   'Return one complete implementation in a Python code block. '
                   'Start with the code immediately and end after it. Omit reasoning, '
                   'comments, docstrings, tests, examples and alternate implementations. '
                   'Prefer a short, reliable initial algorithm over elaborate search. '
                   'Standard library, NumPy, SciPy, NetworkX and OR-Tools are available. '
                   'Use no stdin, filesystem or network. Return feasible results within '
                   'the time budget and calculate the objective from the returned decisions.')
    if mode == 'schema':
        instruction = instruction.replace('solve(instance, time_limit_s)', 'solve_bound(...)')
        problem = schema_prompt or SCHEMA_RECIPES[slug]
        for path, label, _ in cases:
            arguments = bind(schema_binding or slug, json.loads(path.read_text()))
            save_json(folder / f'{label}-arguments.json', arguments)
    elif mode == 'baseline':
        problem = BASELINE_RECIPES[slug]
    else:
        problem = STATEMENTS[slug]
        if mode != 'direct':
            recipes = CONTRACT_RECIPES if mode == 'contract' else RECIPES
            problem += '\nSuggested method: ' + recipes[slug]
    if examples and slug in SCHEMA_EXAMPLES:
        problem += '\nSchema example: ' + SCHEMA_EXAMPLES[slug]
    messages = [{'role': 'system', 'content': instruction}, {'role': 'user', 'content': problem}]
    attempts = []
    baseline = incumbent_kernel(schema_incumbent.read_text()) if schema_incumbent else None
    for number in range(1, attempt_limit + 1):
        attempt = folder / f'attempt-{number}'
        attempt.mkdir()
        save_json(attempt / 'prompt.json', messages)
        raw, metrics = generate(endpoint, messages, budget)
        (attempt / 'response.txt').write_text(raw)
        kernel = extract_code(raw)
        implementation = kernel
        support_prompts = [(f'support-{i+1}', prompt) for i, prompt in enumerate(schema_support)]
        if not support_prompts and slug in SUPPORT_PROMPTS:
            support_prompts = [SUPPORT_PROMPTS[slug]]
        helpers = [baseline] if baseline is not None else []
        for name, support_prompt in support_prompts if mode == 'schema' else ():
            support_messages = [{'role': 'system', 'content': 'Return one Python function only.'},
                                {'role': 'user', 'content': support_prompt}]
            save_json(attempt / f'{name}-prompt.json', support_messages)
            support, support_metrics = generate(endpoint, support_messages, budget)
            (attempt / f'{name}-response.txt').write_text(support)
            metrics[f'{name}_generation'] = support_metrics
            helpers.append(extract_code(support).rstrip())
        if helpers:
            kernel = '\n\n\n'.join([*helpers, kernel])
        code = contract_solver(slug, kernel, schema_binding) if mode == 'schema' else kernel
        (attempt / 'solver.py').write_text(code)
        fingerprint = hashlib.sha256(code.encode()).hexdigest()
        try:
            compile(code, 'solver.py', 'exec')
            results = [evaluate_case(code, slug, case, attempt / case[1], official=official)
                       for case in cases]
        except SyntaxError as error:
            results = [{'case': case[1], 'feasible': False, 'error': str(error)} for case in cases]
        summary = {'attempt': number, 'solver_sha256': fingerprint, **metrics, 'cases': results}
        save_json(attempt / 'summary.json', summary)
        attempts.append(summary)
        print(slug, mode, f'attempt {number}', f"{metrics['seconds']} s", results, flush=True)
        failures = [row for row in results if not row['feasible']]
        if not failures:
            break
        first_failure = failures[0]
        error = first_failure['error']
        details = f"{first_failure['case']}: {error[-1300:]}"
        repair = ('Return a corrected complete solver. Review the exact access patterns '
                  'and the output shape before writing code. Keep changes focused.\n'
                  f'First failing check:\n{details}\n\n'
                  f'Read the problem and required method:\n{problem}\n\n'
                  f'Previous implementation:\n```python\n{implementation}\n```')
        if metrics['finish_reason'] == 'length':
            messages[-1]['content'] += (
                '\nThe previous response ran out of tokens. Use a simpler method and '
                'return one short and complete implementation.'
            )
            if examples:
                messages[-1]['content'] += f'\nPrevious check: {details[:900]}'
        else:
            messages = [{'role': 'system', 'content': instruction},
                        {'role': 'user', 'content': repair}]
    return attempts


def revise_function(slug, cases, endpoint, budget, attempt, output, *, notes):
    source = (attempt / 'solver.py').read_text()
    previous = json.loads((attempt / 'summary.json').read_text())
    trace_pattern = r'File "/work/solver\.py", line (\d+), in (\w+)'
    for result in previous['cases']:
        trace = re.findall(trace_pattern, result.get('error', ''))
        if trace:
            break
    else:
        raise ValueError('Need a Python traceback from the generated solver')

    line_number, function_name = trace[-1]
    line_number = int(line_number)
    function = next(node for node in ast.walk(ast.parse(source))
                    if isinstance(node, ast.FunctionDef) and node.name == function_name
                    and node.lineno <= line_number <= node.end_lineno)
    lines = source.splitlines(keepends=True)
    old_function = ''.join(lines[function.lineno - 1:function.end_lineno])
    signature = lines[function.lineno - 1].strip()
    examples = {}
    for path, label, _ in cases:
        if label == result['case'] or label == 'synthetic':
            data = json.loads(path.read_text())
            examples[label] = {
                key: list(value)[:2] for key, value in data.items() if isinstance(value, dict)
            }
    statement = STATEMENTS.get(slug, SCHEMA_RECIPES[slug])
    problem = (f'{statement}\n{SCHEMA_EXAMPLES.get(slug, "")}\n'
               f"First relevant failure on {result['case']}:\n{result['error']}\n"
               f'Observed nested dictionary keys in both test cases: {examples!r}\n'
               f'Complete implementation for context:\n```python\n{source}\n```\n'
               f'Begin with this exact line: {signature}\n'
               f'Return only a replacement for {function_name}. '
               'Any existing enclosing variables remain in scope when the patch is applied. '
               'Keep the other functions and solve logic intact. For mapping errors, '
               'check the concrete JSON key representations and use efficient lookups. '
               'Preserve lookups on every observed input format. '
               'Return no comments or reasoning.\n'
               f'Targeted repair instructions: {notes}')
    messages = [{'role': 'system', 'content': 'Return exactly one short Python function in a code block.'},
                {'role': 'user', 'content': problem}]
    save_json(output / 'prompt.json', messages)
    raw, metrics = generate(endpoint, messages, budget)
    (output / 'response.txt').write_text(raw)
    snippet = textwrap.dedent(extract_code(raw)).strip('\n')
    parsed = ast.parse(snippet).body
    if len(parsed) != 1 or not isinstance(parsed[0], ast.FunctionDef) or parsed[0].name != function_name:
        raise ValueError(f'Expected exactly one replacement for {function_name}')
    if parsed[0].decorator_list or ast.dump(parsed[0].args) != ast.dump(function.args):
        raise ValueError(f'Replacement changed the interface of {function_name}')
    replacement = textwrap.indent(snippet, ' ' * function.col_offset) + '\n'
    (output / 'old_function.py').write_text(old_function)
    (output / 'replacement.py').write_text(replacement)
    code = ''.join(lines[:function.lineno - 1]) + replacement + ''.join(lines[function.end_lineno:])
    (output / 'solver.py').write_text(code)
    fingerprint = hashlib.sha256(code.encode()).hexdigest()
    results = [evaluate_case(code, slug, case, output / case[1], official=True) for case in cases]
    return {'attempt': 1, 'solver_sha256': fingerprint, **metrics, 'cases': results}


def revise_block(slug, cases, endpoint, budget, attempt, output, *, span, notes):
    lines = (attempt / 'solver.py').read_text().splitlines(keepends=True)
    start, end = span
    if not 1 <= start <= end <= len(lines):
        raise ValueError('Patch range must be inside the saved solver')
    old = ''.join(lines[start - 1:end])
    indent = re.match(r'[ \t]*', lines[start - 1]).group()
    messages = [{'role': 'system', 'content': 'Return only the replacement Python statements in a code block. '
                  'Keep the outer scope unchanged and omit any surrounding code.'},
                {'role': 'user', 'content': f'{notes}\n\nOld block:\n```python\n{textwrap.dedent(old)}\n```'}]
    save_json(output / 'prompt.json', messages)
    raw, metrics = generate(endpoint, messages, budget)
    (output / 'response.txt').write_text(raw)
    snippet = textwrap.dedent(extract_code(raw)).strip('\n')
    replacement = textwrap.indent(snippet, indent) + '\n'
    (output / 'old_block.py').write_text(old)
    (output / 'replacement.py').write_text(replacement)
    code = ''.join(lines[:start - 1]) + replacement + ''.join(lines[end:])
    (output / 'solver.py').write_text(code)
    rows = [evaluate_case(code, slug, case, output / case[1], official=True) for case in cases]
    return {'attempt': 1, 'solver_sha256': hashlib.sha256(code.encode()).hexdigest(),
            **metrics, 'cases': rows}


def write_archive(output, problems):
    archive = output / 'submission.zip'
    with ZipFile(archive, 'x', compression=ZIP_DEFLATED) as bundle:
        for slug in sorted(problems):
            bundle.writestr(f'{slug}/solve.py', ENTRY_SOURCE)
            bundle.writestr(f'{slug}/practice_schema.py', SCHEMA_SOURCE)
            bundle.write(output / slug / 'solver.py', f'{slug}/solver.py')
    if archive.stat().st_size > 4_000_000:
        raise ValueError(f'Archive exceeds the 4 MB limit: {archive}')
    return {'path': str(archive), 'bytes': archive.stat().st_size,
            'sha256': hashlib.sha256(archive.read_bytes()).hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=('recipe', 'direct', 'contract', 'baseline', 'patch',
                                          'schema', 'replay'), required=True)
    parser.add_argument('--tokens', type=int, default=1900)
    parser.add_argument('--attempts', type=int, choices=(1, 2), default=2)
    parser.add_argument('--schema-examples', action='store_true')
    parser.add_argument('--schema-prompt', type=Path, help='Replacement prompt for one schema problem')
    parser.add_argument('--schema-support', action='append', default=[], type=Path,
                        help='Replacement helper prompt for one schema problem, repeatable')
    parser.add_argument('--schema-binding', choices=tuple(ALTERNATE_BINDINGS),
                        help='Use a compatible alternate input binding for a replacement prompt')
    parser.add_argument('--schema-incumbent', type=Path,
                        help='Expose a previously generated solve_bound as baseline_bound')
    parser.add_argument('--official', action='store_true', help='Use signed-in portal cases')
    parser.add_argument('--problem', action='append', choices=tuple(SCHEMA_RECIPES))
    parser.add_argument('--repair-attempt', type=Path, help='Failed attempt directory for patch mode')
    parser.add_argument('--repair-notes', default='', help='Additional instructions for the model patch')
    parser.add_argument('--line-span', nargs=2, type=int, metavar=('START', 'END'),
                        help='Patch only these inclusive source lines')
    parser.add_argument('--solver', action='append', default=[], metavar='SLUG=PATH',
                        help='Generated solver file to evaluate in replay mode')
    parser.add_argument('--solver-manifest', type=Path, help='JSON mapping of problem slugs to solver files')
    parser.add_argument('--archive', action='store_true', help='Package a successful full official replay')
    args = parser.parse_args()
    if (args.schema_prompt or args.schema_support) and (args.mode != 'schema' or len(args.problem or []) != 1):
        parser.error('Schema prompt overrides require schema mode and exactly one --problem')
    if args.schema_binding and (not args.schema_prompt or
                                args.problem != [ALTERNATE_BINDINGS[args.schema_binding][0]]):
        parser.error('--schema-binding requires a replacement prompt for the matching problem')
    if args.schema_incumbent and (args.mode != 'schema' or not args.schema_prompt or args.schema_binding):
        parser.error('--schema-incumbent requires a replacement prompt with the same input binding')
    if args.mode == 'patch' and (not args.repair_attempt or not args.official or len(args.problem or []) != 1):
        parser.error('patch mode requires --repair-attempt, --official and exactly one --problem')
    if args.line_span and (args.mode != 'patch' or not args.repair_notes):
        parser.error('--line-span requires patch mode with --repair-notes')
    if args.solver_manifest and (args.mode != 'replay' or args.solver):
        parser.error('--solver-manifest requires replay mode and replaces --solver')
    entries = args.solver
    if args.solver_manifest:
        manifest = json.loads(args.solver_manifest.read_text())
        if not isinstance(manifest, dict) or any(not isinstance(value, str) for value in manifest.values()):
            parser.error('--solver-manifest must contain a JSON object of solver paths')
        entries = [f'{slug}={path}' for slug, path in manifest.items()]
    solvers = {}
    for entry in entries:
        slug, _, path = entry.partition('=')
        if slug not in SCHEMA_RECIPES or slug in solvers or not Path(path).is_file():
            parser.error(f'Invalid replay solver: {entry}')
        solvers[slug] = Path(path)
    if args.mode == 'replay' and (not solvers or not args.official or args.problem):
        parser.error('replay mode requires --official and --solver entries in place of --problem')
    if args.mode != 'replay' and solvers:
        parser.error('--solver is available in replay mode')
    if args.archive and (args.mode != 'replay' or set(solvers) != set(SCHEMA_RECIPES)):
        parser.error('--archive needs an official replay covering every practice problem')
    default_problems = SCHEMA_RECIPES if args.mode == 'schema' and args.official else STATEMENTS
    problems = solvers or args.problem or tuple(default_problems)
    if any(slug not in STATEMENTS for slug in problems
           if args.mode not in ('schema', 'patch', 'replay') or not args.official):
        parser.error('Expanded problems require --official in schema, patch or replay mode')
    output = ROOT / '.local/runs' / f"{time.strftime('%Y%m%d-%H%M%S')}-{args.mode}"
    output.mkdir(parents=True)
    cases = prepare_cases(output, args.official, problems)
    started = time.monotonic()
    results = {}
    for slug in problems:
        endpoint = 'http://127.0.0.1:8077/v1/chat/completions'
        if args.mode == 'replay':
            folder = output / slug
            folder.mkdir()
            code = solvers[slug].read_text()
            (folder / 'solver.py').write_text(code)
            rows = [evaluate_case(code, slug, case, folder / case[1], official=True)
                    for case in cases[slug]]
            results[slug] = [{'solver_file': str(solvers[slug]),
                              'solver_sha256': hashlib.sha256(code.encode()).hexdigest(),
                              'cases': rows}]
            print(slug, 'replay', rows, flush=True)
        elif args.mode == 'patch':
            if args.line_span:
                results[slug] = [revise_block(slug, cases[slug], endpoint, args.tokens,
                                             args.repair_attempt, output, span=args.line_span,
                                             notes=args.repair_notes)]
            else:
                results[slug] = [revise_function(slug, cases[slug], endpoint, args.tokens,
                                                args.repair_attempt, output, notes=args.repair_notes)]
        else:
            results[slug] = evaluate_problem(slug, cases[slug], args.mode, endpoint, args.tokens,
                                            args.schema_examples, output / slug,
                                            official=args.official, attempt_limit=args.attempts,
                                            schema_prompt=args.schema_prompt.read_text() if args.schema_prompt else None,
                                            schema_support=[path.read_text() for path in args.schema_support],
                                            schema_binding=args.schema_binding, schema_incumbent=args.schema_incumbent)
    summary = {'mode': args.mode, 'official': args.official,
               'seconds': round(time.monotonic() - started, 3),
               'schema_sha256': hashlib.sha256(SCHEMA_SOURCE.encode()).hexdigest(),
               'thinking_budget': THINK_TOKENS,
               'completion_limit_per_attempt': args.tokens, 'schema_examples': args.schema_examples,
               'attempt_limit': args.attempts,
               'incumbent_source': str(args.schema_incumbent) if args.schema_incumbent else None,
               'incumbent_sha256': (hashlib.sha256(args.schema_incumbent.read_bytes()).hexdigest()
                                    if args.schema_incumbent else None),
               'problems': results}
    failed = any(not case['feasible'] for attempts in results.values() for attempt in attempts
                 for case in attempt['cases'])
    if args.archive and not failed:
        summary['archive'] = write_archive(output, problems)
    save_json(output / 'summary.json', summary)
    print(f"Trial took {summary['seconds']} s. Results: {output / 'summary.json'}", flush=True)
    if args.mode == 'replay' and failed:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
