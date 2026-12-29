"""Run an existing Main Track ZIP inside an unpacked official OCI image."""

import argparse
from hashlib import sha256
import json
import math
from pathlib import Path, PurePosixPath
import stat
import subprocess
import tempfile
import time
from zipfile import ZipFile

from run_practice import OFFICIAL, ROOT, save_json


def unpack_archive(archive, destination, slugs):
    if archive.stat().st_size >= 4_000_000:
        raise ValueError('Archive exceeds the Main Track upload limit')
    with ZipFile(archive) as bundle:
        names = set()
        expanded_size = 0
        for entry in bundle.infolist():
            path = PurePosixPath(entry.filename)
            if (len(path.parts) < 2 or path.is_absolute() or '..' in path.parts
                    or path.parts[0] not in slugs or stat.S_ISLNK(entry.external_attr >> 16)
                    or '\\' in entry.filename or path in names):
                raise ValueError(f'Unexpected archive member: {entry.filename}')
            names.add(path)
            expanded_size += entry.file_size
        if len(names) > 10_000 or expanded_size > 1024**3:
            raise ValueError('Archive exceeds the local extraction limits')
        if any(PurePosixPath(slug, 'solve.py') not in names for slug in slugs):
            raise ValueError('A practice problem is missing its solve.py')
        bundle.extractall(destination)
    return len(names)


def run_in_image(rootfs, algorithm, instance, output, slug, limit, args, *, checker=False):
    command = [
        'systemd-run', '--user', '--scope', '--quiet', '--collect',
        '-p', 'CPUQuota=200%', '-p', 'MemoryMax=4G', '-p', 'MemorySwapMax=0', '-p', 'TasksMax=256',
        'prlimit', '--nofile=1024:1024', '--core=0', '--fsize=16777216', '--',
        'bwrap', '--unshare-all', '--uid', '1000', '--gid', '1000', '--cap-drop', 'ALL',
        '--die-with-parent', '--new-session', '--clearenv',
        '--ro-bind', str(rootfs), '/', '--proc', '/proc', '--dev', '/dev',
        '--size', '67108864', '--tmpfs', '/tmp', '--tmpfs', '/work',
        '--ro-bind', str(algorithm), '/work/algorithm',
        '--ro-bind', str(instance), '/work/in/instance.json',
        '--bind', str(output), '/work/out', '--chdir', '/work/algorithm',
        '--setenv', 'PATH', '/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
        '--setenv', 'HOME', '/tmp', '--setenv', 'OMP_NUM_THREADS', '2',
        '--setenv', 'PYTHONUNBUFFERED', '1', '--setenv', 'PYTHONDONTWRITEBYTECODE', '1',
        '--setenv', 'SANDBOX_PROBLEM', slug, '--setenv', 'SANDBOX_TIMEOUT_S', str(limit),
    ]
    if checker:
        command += ['--ro-bind', str(output / 'solution.json'), '/work/in/solution.json']
    command += ['--remount-ro', '/work']
    log_path = output / ('checker.log' if checker else 'solver.log')
    start = time.monotonic()
    with log_path.open('w') as log:
        run = subprocess.run([*command, '/usr/local/bin/python3', *args],
                             stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                             timeout=limit)
    if run.returncode:
        with log_path.open('rb') as log:
            log.seek(max(0, log_path.stat().st_size - 2000))
            raise ValueError(f'Process exited {run.returncode}: {log.read().decode(errors="replace")}')
    return round(time.monotonic() - start, 3)


def verify_case(rootfs, algorithm, slug, record, output):
    output.mkdir(parents=True)
    name = record['instance']
    instance = OFFICIAL / slug / name
    limit = record['time_limit_s']
    if limit not in (10, 60, 300) or instance.parent != OFFICIAL / slug:
        raise ValueError(f'Invalid published case record for {slug}/{name}')
    if sha256(instance.read_bytes()).hexdigest() != record['sha256']:
        raise ValueError(f'Instance changed since API comparison: {slug}/{name}')
    result = {'case': name, 'time_limit_s': limit, 'feasible': False}
    try:
        result['seconds'] = run_in_image(
            rootfs, algorithm, instance, output, slug, limit,
            ['solve.py', '--problem', slug, '--instance', '/work/in/instance.json',
             '--output', '/work/out/solution.json', '--time-limit', str(limit)],
        )
        solution = json.loads((output / 'solution.json').read_text())
        objective = solution['objective_value']
        if type(objective) not in (int, float) or not math.isfinite(objective):
            raise ValueError('Archive emitted an invalid objective')
        run_in_image(
            rootfs, OFFICIAL / slug, instance, output, slug, 120,
            ['feasibility_check.py', '--instance_path', '/work/in/instance.json',
             '--solution_path', '/work/in/solution.json', '--result_path', '/work/out/checker.json'],
            checker=True,
        )
        verdict = json.loads((output / 'checker.json').read_text())
        if verdict['feasible'] is not True:
            raise ValueError(str(verdict.get('violations', 'Checker rejected the solution'))[:1600])
        checked = verdict.get('computed_objective_value')
        if checked is not None and (type(checked) not in (int, float) or not math.isfinite(checked)):
            raise ValueError('Checker returned an invalid objective')
        result.update(feasible=True, objective=objective if checked is None else checked)
    except subprocess.TimeoutExpired as error:
        result['error'] = f'Execution exceeded {error.timeout} s'
    except (OSError, TypeError, ValueError, KeyError) as error:
        result['error'] = str(error)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path, required=True)
    parser.add_argument('--rootfs', type=Path, required=True)
    parser.add_argument('--image-reference', required=True)
    parser.add_argument('--image-digest', required=True)
    parser.add_argument('--case-manifest', type=Path, required=True)
    args = parser.parse_args()
    case_manifest = json.loads(args.case_manifest.read_text())
    if not case_manifest or any(not rows for rows in case_manifest.values()):
        parser.error('The official manifest needs at least one case per problem')
    rootfs = args.rootfs.resolve(strict=True)
    runs = ROOT / '.local/runs'
    runs.mkdir(parents=True, exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix=f"{time.strftime('%Y%m%d-%H%M%S')}-official-image-", dir=runs))
    report = {'image': args.image_reference, 'image_digest': args.image_digest,
              'archive_sha256': sha256(args.archive.read_bytes()).hexdigest(), 'problems': {}}
    with tempfile.TemporaryDirectory(prefix='archive-', dir=output) as temporary:
        source = Path(temporary)
        report['archive_members'] = unpack_archive(args.archive, source, case_manifest)
        for slug, records in case_manifest.items():
            rows = []
            for record in records:
                result = verify_case(rootfs, source / slug, slug, record, output / slug / record['instance'])
                rows.append(result)
                print(slug, result, flush=True)
            report['problems'][slug] = rows
    save_json(output / 'summary.json', report)
    print(output / 'summary.json', flush=True)
    return int(any(not row['feasible'] for rows in report['problems'].values() for row in rows))


if __name__ == '__main__':
    raise SystemExit(main())
