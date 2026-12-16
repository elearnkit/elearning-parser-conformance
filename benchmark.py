"""Measure time to first full JSON and warm request latency over the shared corpus."""
import argparse
import hashlib
import json
import math
import platform
import random
import signal
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter_ns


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


def measure(repo, command, batch, rounds, forks, warmups):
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
                    proc.stdin.close()
                    if proc.stdout.read() or proc.wait(timeout=10):
                        raise RuntimeError(f'{command[0]} failed or emitted extra responses')
                finally:
                    if proc.poll() is None:
                        proc.kill()
        finally:
            signal.alarm(0)
    return dict(processes=processes, **{k: metric(v) for k, v in samples.items()})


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
        if previous and all(previous.get(k) == data[k] for k in
                            ('workload', 'host', 'rounds', 'forks', 'warmups')):
            old = previous['results'].get(name)
            if old and old['runtime'] == result['runtime'] and old['zip']['medianMs']:
                delta = f"{100 * (result['zip']['medianMs'] / old['zip']['medianMs'] - 1):+.1f}%"
        peaks = [p['peakRssKiB'] for p in result['processes'] if p['peakRssKiB'] is not None]
        peak = f'{max(peaks) / 1024:.1f}' if peaks else '—'
        rows.append(f"| {name} | {result['first']['medianMs']:.2f} | {show('directory')} | "
                    f"{show('zip')} | {delta} | {peak} |")
    return '\n'.join(rows)


def main():
    signal.signal(signal.SIGALRM, timed_out)
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('spec', 'java', 'python', 'typescript', 'rust'):
        parser.add_argument(name, type=Path)
    parser.add_argument('--rounds', type=int, default=5)
    parser.add_argument('--forks', type=int, default=3)
    parser.add_argument('--warmups', type=int, default=15)
    parser.add_argument('--baseline', type=Path)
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
                                         **measure(repo, cmd, batch, args.rounds, args.forks, args.warmups))
    prior = json.loads(args.baseline.read_text()) if args.baseline else None
    args.output.write_text(json.dumps(data, indent=2) + '\n')
    print(comparison(data, prior))


if __name__ == '__main__':
    main()
