"""Measure time to first full JSON and warm request latency over the shared corpus."""
import argparse
import hashlib
import json
import math
import platform
import random
import shutil
import signal
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns
from zipfile import ZipFile


def revision(repo):
    return subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=repo, text=True).strip()


def request(proc, item, start=None):
    label, payload, expected = item
    if start is None:
        start = perf_counter_ns()
    proc.stdin.write(payload)
    proc.stdin.flush()
    result = proc.stdout.readline()
    elapsed = (perf_counter_ns() - start) / 1e6
    if result != expected + b'\n':
        raise ValueError(f'{label} did not return the expected protocol 4 bytes')
    return elapsed


def metric(values):
    return dict(n=len(values), medianMs=round(statistics.median(values), 5),
                p95Ms=round(sorted(values)[math.ceil(len(values) * .95) - 1], 5))


def timed_out(signum, frame):
    raise TimeoutError('Benchmark adapter failed to finish within two minutes')


def peak_rss(pid):
    """Linux process high-water mark through the last response, in KiB."""
    try:
        for line in Path(f'/proc/{pid}/status').read_text().splitlines():
            if line.startswith('VmHWM:'):
                return int(line.split()[1])
    except OSError:
        pass
    return None


ASSET_MIB = (1, 10, 100)


def size_cases(batch, temp):
    """Hold the manifest constant. Uncompressed padding changes only asset size."""
    _, payload, expected = next(row for row in batch if row[0] == 'scorm12-linked-asset/zip/v4')
    original = json.loads(payload)
    chunk = bytes(1024 * 1024)
    for size in ASSET_MIB:
        target = temp / f'asset-{size}.zip'
        shutil.copyfile(original['path'], target)
        with ZipFile(target, 'a') as archive, archive.open('benchmark.bin', 'w') as asset:
            for _ in range(size):
                asset.write(chunk)
        yield (f'asset/{size}MiB/v4', (json.dumps({**original, 'path': str(target)}) + '\n').encode(),
               expected)


def measure(repo, command, batch, rounds, forks, warmups, sizes=()):
    samples = defaultdict(list)
    first = next(row for row in batch if row[0] == 'scorm12-linked-asset/zip/v4')
    processes = []
    for index in range(forks):
        passes = []
        signal.alarm(120)
        try:
            start = perf_counter_ns()
            with subprocess.Popen(command, cwd=repo, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE) as proc:
                try:
                    samples['first'].append(request(proc, first, start))
                    for i in range(warmups + rounds):
                        current = defaultdict(list)
                        seed = index * (warmups + rounds) + i
                        for item in random.Random(seed).sample(batch, len(batch)):
                            kind = item[0].split('/')[1]
                            current[kind].append(request(proc, item))
                        passes.append({k: metric(v) for k, v in current.items()})
                        if i >= warmups:
                            for k, v in current.items():
                                samples[k].extend(v)
                    processes.append(dict(firstMs=samples['first'][-1], peakRssKiB=peak_rss(proc.pid),
                                          warmup=passes[:warmups], measured=passes[warmups:]))
                    # Keep the original corpus timings and memory high-water mark independent.
                    if sizes:
                        for i in range(rounds + 1):
                            for item in random.Random(index * (rounds + 1) + i).sample(sizes, len(sizes)):
                                elapsed = request(proc, item)
                                if i:
                                    samples[item[0].split('/')[1]].append(elapsed)
                    proc.stdin.close()
                    if proc.stdout.read() or proc.wait(timeout=10):
                        raise RuntimeError(f'{command[0]} failed or emitted extra responses')
                finally:
                    if proc.poll() is None:
                        proc.kill()
        finally:
            signal.alarm(0)
    return dict(processes=processes, **{k: metric(v) for k, v in samples.items()})


def comparable(data, previous, name):
    if isinstance(previous, list):
        for candidate in previous:
            row = comparable(data, candidate, name)
            if row:
                return row
        return None
    if not previous or any(previous.get(k) != data[k] for k in
                           ('workload', 'host', 'rounds', 'forks', 'warmups')):
        return None
    old = previous['results'].get(name)
    return old if old and old['runtime'] == data['results'][name]['runtime'] else None


def regressions(data, previous):
    for name, result in data['results'].items():
        old = comparable(data, previous, name)
        if not old:
            continue
        for key in ('first', 'directory', 'zip', *(f'{size}MiB' for size in ASSET_MIB)):
            if key not in old or key not in result:
                continue
            before, now = old[key]['medianMs'], result[key]['medianMs']
            if before > 0 and now >= before * 1.2 and now >= before + 0.05:
                yield (f"{name} {key} median rose from {before:.3f} to {now:.3f} ms "
                       f"({100 * (now / before - 1):+.1f}%).")


def comparison(data, previous):
    rows = [f"{data['forks']} fresh processes per runtime, each with {data['warmups']} warm-up "
            f"and {data['rounds']} measured passes. Times in milliseconds per package.", '',
            '| Runtime | First ZIP | Directory median / p95 | ZIP median / p95 | ZIP median change | Peak RSS (MiB) |',
            '|---|---:|---:|---:|---:|---:|']
    for name, result in data['results'].items():
        def show(kind):
            r = result[kind]
            return f"{r['medianMs']:.3f} / {r['p95Ms']:.3f}"
        delta = '—'
        old = comparable(data, previous, name)
        if old and old['zip']['medianMs']:
            delta = f"{100 * (result['zip']['medianMs'] / old['zip']['medianMs'] - 1):+.1f}%"
        peaks = [p['peakRssKiB'] for p in result['processes'] if p['peakRssKiB'] is not None]
        peak = f'{max(peaks) / 1024:.1f}' if peaks else '—'
        rows.append(f"| {name} | {result['first']['medianMs']:.2f} | {show('directory')} | "
                    f"{show('zip')} | {delta} | {peak} |")
    if data.get('assetMiB'):
        keys = [f'{size}MiB' for size in data['assetMiB']]
        rows.extend(['', 'Warm ZIP median (ms) by stored asset size', '',
                     '| Runtime | ' + ' | '.join(keys) + ' |', '|---|' + '---:|' * len(keys)])
        for name, result in data['results'].items():
            rows.append(f"| {name} | " + ' | '.join(f"{result[k]['medianMs']:.3f}" for k in keys) + ' |')
    warnings = list(regressions(data, previous))
    if warnings:
        rows.extend(['', '### Performance warnings', '', *['- ' + w for w in warnings]])
    return '\n'.join(rows)


def main():
    signal.signal(signal.SIGALRM, timed_out)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('spec', 'java', 'python', 'typescript', 'rust'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--rounds', type=int, default=5)
    parser.add_argument('--forks', type=int, default=3)
    parser.add_argument('--warmups', type=int, default=15)
    parser.add_argument('--baseline', type=Path, action='append', default=[])
    parser.add_argument('--output', type=Path, default=Path('performance.json'))
    args = parser.parse_args()
    if min(args.rounds, args.forks, args.warmups) < 1:
        parser.error('rounds, forks and warmups must be positive')
    sys.path.insert(0, str(args.spec.resolve() / 'runner'))
    import run
    cases = run.corpus(args.spec, run.validator('response'))
    responses = run.full_responses(args.spec, cases)
    cpu = Path('/proc/cpuinfo')
    model = next((line.split(':', 1)[1].strip() for line in cpu.read_text().splitlines()
                  if line.startswith('model name')), '') if cpu.exists() else platform.processor()
    if platform.system() == 'Darwin':
        model = subprocess.check_output(['sysctl', '-n', 'machdep.cpu.brand_string'], text=True).strip()
    data = dict(host=[platform.system(), platform.machine(), model], rounds=args.rounds,
                forks=args.forks, warmups=args.warmups,
                spec=revision(args.spec), packages=len(cases), results={})
    adapter = ['./scripts/parser-adapter.sh']
    targets = [
        ('Java', args.java, 'java', adapter),
        ('Python', args.python, 'python3', adapter),
        ('TypeScript / Node', args.typescript, 'node', ['node', 'scripts/adapter.mjs']),
        ('TypeScript / Deno', args.typescript, 'deno', ['deno', 'run', '--allow-read', 'scripts/adapter.mjs']),
        ('TypeScript / Bun', args.typescript, 'bun', ['bun', 'scripts/adapter.mjs']),
        ('Rust', args.rust, 'rustc', ['target/release/elearning-parser', '--adapter']),
    ]
    with TemporaryDirectory() as temp:
        batch = [(label, (json.dumps(req) + '\n').encode(), expected)
                 for label, req, expected in run.packages(args.spec, cases, Path(temp), responses)
                 if req['protocol'] == 4]
        sizes = list(size_cases(batch, Path(temp)))
        data['assetMiB'] = list(ASSET_MIB)
        digest = hashlib.sha256(Path(__file__).read_bytes())
        for file in sorted((args.spec / 'fixtures').rglob('*')):
            if file.is_file():
                digest.update(str(file.relative_to(args.spec)).encode() + b'\0')
                digest.update(hashlib.sha256(file.read_bytes()).digest())
        for key in sorted(responses):
            digest.update(responses[key])
        data['workload'] = digest.hexdigest()
        for name, repo, tool, cmd in targets:
            version = subprocess.check_output([tool, '--version'], text=True).splitlines()[0]
            print(f'Measuring {name} {version}', file=sys.stderr, flush=True)
            data['results'][name] = dict(runtime=version, revision=revision(repo),
                                         **measure(repo, cmd, batch, args.rounds, args.forks, args.warmups, sizes))
    prior = [json.loads(path.read_text()) for path in args.baseline]
    for name, result in data['results'].items():
        old = comparable(data, prior, name)
        if old:
            result['baselineRevision'] = old['revision']
            result['baselineMs'] = {key: value['medianMs'] for key, value in old.items()
                                    if isinstance(value, dict) and 'medianMs' in value}
    data['warnings'] = list(regressions(data, prior))
    args.output.write_text(json.dumps(data, indent=2) + '\n')
    print(comparison(data, prior))
    for warning in regressions(data, prior):
        print(f'::warning title=Parser performance::{warning}', file=sys.stderr)


if __name__ == '__main__':
    main()
