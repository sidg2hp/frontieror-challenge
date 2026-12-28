"""Main Track command-line adapter for a generated solver module."""

import argparse
import json
from pathlib import Path

from solver import solve


def encode_value(value):
    if type(value).__module__ == 'numpy':
        converted = value.tolist()
        if type(converted) is not type(value):
            return converted
    raise TypeError(f'{type(value).__name__} is not JSON serializable')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--problem', required=True)
    parser.add_argument('--instance', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--time-limit', type=float, required=True)
    args = parser.parse_args()

    instance = json.loads(args.instance.read_text())
    budget = max(0.0, args.time_limit - min(10.0, args.time_limit / 6))
    result = solve(instance, budget)
    args.output.write_text(json.dumps(result, allow_nan=False, default=encode_value))


if __name__ == '__main__':
    main()
