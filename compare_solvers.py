"""Choose a non-regressing practice candidate, then run its frozen holdout check."""

import argparse
import hashlib
import json
import math
from pathlib import Path
import tempfile
import time

from practice_cases import SCHEMA_RECIPES
from run_practice import ROOT, evaluate_case, prepare_cases, save_json


def quality_delta(baseline, trial, direction):
    """An improvement keeps every baseline case feasible and every objective at least as good."""
    if len(baseline) != len(trial) or not all(row['feasible'] for row in trial):
        return None
    sign = 1 if direction == 'maximize' else -1
    gains = []
    for previous, current in zip(baseline, trial):
        if previous['case'] != current['case']:
            raise ValueError('Case labels changed between runs')
        if not previous['feasible']:
            gains.append(1.0)
            continue
        gain = sign * (current['objective'] - previous['objective'])
        if math.isclose(gain, 0.0, abs_tol=1e-7):
            gain = 0.0
        if gain < 0:
            return None
        gains.append(gain / max(1, abs(previous['objective'])))
    return sum(gains)


def measure(folder, slug, code, cases):
    folder.mkdir()
    return [evaluate_case(code, slug, case, folder / case[1], official=True) for case in cases]


def comparable_holdout(manifest, slug):
    held = json.loads(manifest.read_text())[slug]
    instance = Path(held['instance']).resolve()
    if hashlib.sha256(instance.read_bytes()).hexdigest() != held['instance_sha256']:
        raise ValueError('Held-out instance changed since it was reserved')
    reference_file = Path(held['reference_file'])
    reference = json.loads(reference_file.read_text()).get('objective_value') if reference_file.is_file() else None
    return instance, 'holdout', reference


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--problem', choices=SCHEMA_RECIPES, required=True)
    parser.add_argument('--direction', choices=('maximize', 'minimize'), required=True)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--candidate', action='append', type=Path, required=True)
    parser.add_argument('--holdout-manifest', type=Path, required=True)
    args = parser.parse_args()

    run_root = ROOT / '.local/runs'
    run_root.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"{time.strftime('%Y%m%d-%H%M%S')}-comparison-", dir=run_root))
    slug = args.problem
    cases = prepare_cases(output, True, [slug])[slug]
    baseline = args.baseline.read_text()
    baseline_rows = measure(output / 'baseline', slug, baseline, cases)
    if not all(row['feasible'] for row in baseline_rows):
        raise ValueError('Baseline must pass the official and synthetic cases')

    selected_path = args.baseline
    selected = baseline
    best = 0.0
    trials = []
    for index, path in enumerate(args.candidate, 1):
        code = path.read_text()
        rows = measure(output / f'candidate-{index}', slug, code, cases)
        gain = quality_delta(baseline_rows, rows, args.direction)
        trials.append({'source': str(path), 'development_gain': gain, 'cases': rows})
        if gain is not None and gain > best:
            best, selected_path, selected = gain, path, code

    frozen = {'source': str(selected_path), 'sha256': hashlib.sha256(selected.encode()).hexdigest()}
    (output / 'selected.py').write_text(selected)
    save_json(output / 'selection.json', frozen)
    held = comparable_holdout(args.holdout_manifest, slug)
    baseline_held = measure(output / 'holdout-baseline', slug, baseline, [held])
    chosen_held = (baseline_held if selected_path == args.baseline else
                   measure(output / 'holdout-selected', slug, selected, [held]))
    holdout_preserved = quality_delta(baseline_held, chosen_held, args.direction) is not None
    promoted = best > 0 and holdout_preserved
    result = {'problem': slug, 'selection': frozen, 'promoted': promoted,
              'final_source': str(selected_path if promoted else args.baseline),
              'baseline': baseline_rows, 'candidates': trials, 'holdout_baseline': baseline_held,
              'holdout_selected': chosen_held}
    save_json(output / 'summary.json', result)
    print(output / 'summary.json', flush=True)
    print('Promoted' if promoted else 'Retained baseline', result['final_source'], flush=True)
    return int(not holdout_preserved)


if __name__ == '__main__':
    raise SystemExit(main())
