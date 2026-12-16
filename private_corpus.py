"""Local, private ZIP inventory and protocol 4 comparisons. Never upload the working directory."""
import argparse
from collections import Counter
from statistics import median
from decimal import Decimal
from shutil import which
from math import ceil
from hashlib import file_digest
import json
import os
from pathlib import Path
import random
import signal
import subprocess
import time
from zipfile import BadZipFile, ZipFile

from benchmark import timed_out


def inventory(root):
    seen = {}
    for path in sorted(root.rglob('*')):
        if path.suffix.lower() != '.zip' or path.is_symlink() or not path.is_file():
            continue
        with path.open('rb') as source:
            digest = file_digest(source, 'sha256').hexdigest()
        if digest in seen:
            seen[digest]['copies'].append(str(path))
            continue
        row = dict(path=str(path), sha256=digest, size=path.stat().st_size, copies=[])
        seen[digest] = row
        try:
            with ZipFile(path) as z:
                names = [n.lower() for n in z.namelist() if not n.startswith('__MACOSX/')]
                markers = [n for n in names if n.split('/')[-1] in
                           ('imsmanifest.xml', 'cmi5.xml', 'tincan.xml') or n.endswith('.crs')]
                row['depth'] = min((n.count('/') for n in markers), default=None)
                row['entries'] = len(names)
        except (BadZipFile, UnicodeDecodeError, NotImplementedError):
            row['invalid'] = True
    return list(seen.values())


def command(runtime):
    return (['target/release/elearning-parser', '--adapter'] if runtime == 'rust'
           else ['scripts/parser-adapter.sh'])


def run_one(dest, runtime, repo, path, timeout):
    cmd = command(runtime)
    request = json.dumps(dict(protocol=4, path=path)).encode() + b'\n'
    prefix = dest / runtime
    with prefix.with_suffix('.out').open('wb') as out, prefix.with_suffix('.err').open('wb') as err:
        rss = prefix.with_suffix('.rss')
        proc = subprocess.Popen(['/usr/bin/time', '-f', '%M', '-o', rss, *cmd], cwd=repo,
                                stdin=subprocess.PIPE, stdout=out, stderr=err, start_new_session=True)
        try:
            signal.alarm(timeout)
            proc.communicate(request)
            status = proc.returncode
        except TimeoutError:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
            status = 'timeout'
        finally:
            signal.alarm(0)
    peak = rss.read_text().splitlines() if rss.exists() else []
    return dict(kib=int(peak[-1]) if peak and peak[-1].isdigit() else None, status=status)


def run(rows, work, repos, timeout=90):
    rng = random.Random(42)
    for i, row in enumerate(rows):
        dest = work / str(i)
        dest.mkdir(exist_ok=True)
        stats = {}
        order = list(repos)
        rng.shuffle(order)
        for runtime in order:
            stats[runtime] = run_one(dest, runtime, repos[runtime], row['path'], timeout)
        (dest / 'stats.json').write_text(json.dumps(stats))
        if i % 20 == 0:
            print(f'{i+1}/{len(rows)}', flush=True)


def differences(a, b, path=()):
    if type(a) is not type(b):
        yield path, 'type'
    elif isinstance(a, dict):
        for k in a.keys() | b.keys():
            if k not in a or k not in b:
                yield path + (k,), 'missing' if k in a else 'extra'
            else:
                yield from differences(a[k], b[k], path + (k,))
    elif isinstance(a, list):
        if len(a) != len(b):
            yield path, 'length'
        for i, (x, y) in enumerate(zip(a, b)):
            yield from differences(x, y, path + (i,))
    elif a != b:
        yield path, 'value'


def read_result(folder, runtime, stats):
    if stats[runtime]['status'] != 0:
        return None, None
    line = (folder / (runtime + '.out')).read_bytes()
    if not line.endswith(b'\n') or line.count(b'\n') != 1:
        return None, None
    raw = line[:-1]
    try:
        obj = json.loads(raw, parse_float=Decimal, parse_int=Decimal)
    except (ValueError, UnicodeError):
        return None, None
    if not isinstance(obj, dict) or not (
        isinstance(obj.get('metadata'), dict) or obj.get('error') in ('PARSE', 'DETECTION')
    ):
        return None, None
    return raw, obj


def report(rows, work):
    for idx, row in enumerate(rows):
        folder = work / str(idx)
        info = folder / 'stats.json'
        stats = json.loads(info.read_text())
        gold, obj = read_result(folder, 'java', stats)
        comparisons = {}
        for runtime in stats:
            raw, val = read_result(folder, runtime, stats)
            meta = (val or {}).get('metadata') or {}
            kind = (val or {}).get('error') or meta.get('moduleType') or 'NO_RESPONSE'
            if kind not in ('CMI5', 'AICC', 'SCORM_12', 'SCORM_2004', 'XAPI',
                            'DETECTION', 'PARSE', 'NO_RESPONSE'):
                kind = 'OTHER'
            valid = (val or {}).get('valid')
            item = dict(**stats[runtime], outcome=kind, valid=valid if isinstance(valid, bool) else None)
            if val is None:
                item['match'] = 'no response'
            elif gold is None:
                item['match'] = 'no oracle'
            elif raw == gold:
                item['match'] = 'exact'
            else:
                changes = list(differences(obj, val))
                item['match'] = 'semantic' if changes else 'serialization'
                item['changes'] = changes
            comparisons[runtime] = item
        yield dict(index=idx, size=row['size'], depth=row.get('depth'), results=comparisons)


def warm(rows, details, work, repos, rounds=3, timeout=90):
    """Measure the same successful byte-exact packages on each warmed runtime."""
    eligible = [r['index'] for r in details if all(
        v['match'] == 'exact' and v['outcome'] not in ('PARSE', 'DETECTION', 'NO_RESPONSE')
        for v in r['results'].values())]
    if not eligible:
        return
    by_id = {r['index']: r for r in details}
    for runtime, repo in repos.items():
        print(f'{runtime}: warming up and measuring {len(eligible)} inputs', flush=True)
        rng = random.Random(42)
        order = eligible.copy()
        with (work / (runtime + '.log')).open('wb') as err, subprocess.Popen(
                command(runtime), cwd=repo, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=err, start_new_session=True) as proc:
            try:
                for n in range(rounds + 1):
                    rng.shuffle(order)
                    for i in order:
                        raw = (work / str(i) / 'java.out').read_bytes()
                        payload = json.dumps(dict(path=rows[i]['path'], protocol=4)).encode() + b'\n'
                        signal.alarm(timeout)
                        start = time.perf_counter_ns()
                        proc.stdin.write(payload)
                        proc.stdin.flush()
                        answer = proc.stdout.readline()
                        elapsed = (time.perf_counter_ns() - start) / 1e6
                        signal.alarm(0)
                        if answer != raw:
                            raise ValueError(f'{runtime} changed output on input {i} in pass {n}')
                        if n:
                            by_id[i]['results'][runtime].setdefault('warmMs', []).append(elapsed)
                signal.alarm(timeout)
                proc.stdin.close()
                if proc.stdout.read(1) or proc.wait(timeout=timeout):
                    raise RuntimeError(f'{runtime} failed or emitted extra responses')
            finally:
                signal.alarm(0)
                if proc.poll() is None:
                    proc.kill()
        (work / 'measured.json').write_text(json.dumps(details))


def bucket(size):
    return next((i for i, limit in enumerate([1, 10, 100]) if size < limit * 2**20), 3)


def summarize(details):
    summary = {}
    for language in ('java', 'typescript', 'python', 'rust'):
        items = [r['results'][language] for r in details]
        times = {}
        for index, label in enumerate(['<1', '1-10', '10-100', '100+']):
            group = [r['results'][language] for r in details
                     if bucket(r['size']) == index and r['results'][language].get('warmMs')]
            if group:
                ms = sorted(median(x['warmMs']) for x in group)
                peak = [x['kib'] / 1024 for x in group if x.get('kib')]
                times[label] = dict(count=len(group), medianMs=round(median(ms), 3),
                                    p95Ms=round(ms[ceil(.95 * len(ms)) - 1], 3),
                                    medianPeakMiB=round(median(peak), 2) if peak else None,
                                    maxPeakMiB=round(max(peak), 2) if peak else None)
        peaks = [x['kib'] / 1024 for x in items if x.get('kib')]
        summary[language] = dict(allInputsPeakMiB=round(max(peaks), 2) if peaks else None,
                                 outcomes=Counter(r['outcome'] for r in items),
                                 matches=Counter(r['match'] for r in items), byMiB=times)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='private archive collection')
    parser.add_argument('work', type=Path, help='new private directory outside all checkouts')
    for lang in ('java', 'typescript', 'python', 'rust'):
        parser.add_argument(lang, type=Path)
    parser.add_argument('--rounds', type=int, default=3)
    parser.add_argument('--timeout', type=int, default=90)
    args = parser.parse_args()
    if args.rounds < 1 or args.timeout < 1:
        parser.error('rounds and timeout must be positive')
    work = args.work.resolve()
    repos = {name: getattr(args, name).resolve() for name in ('java', 'typescript', 'python', 'rust')}
    root = args.root.resolve(strict=True)
    if any((p / ".git").exists() for p in work.parents):
        parser.error("keep private output outside Git checkouts")
    if not root.is_dir() or any(work.is_relative_to(p) for p in
                                (root, Path(__file__).resolve().parent, *repos.values())):
        parser.error('use an archive directory and a separate destination outside the checkouts')
    for lang, repo in repos.items():
        if not (repo / command(lang)[0]).is_file():
            parser.error(f'build {lang} before running the corpus')
    if not which('/usr/bin/time'):
        parser.error('GNU time is required at /usr/bin/time')
    os.umask(0o077)
    work.mkdir(mode=0o700)
    signal.signal(signal.SIGALRM, timed_out)
    rows = inventory(root)
    if not rows:
        parser.error('no ZIPs found')
    (work / 'inventory.json').write_text(json.dumps(rows))
    print(f'{len(rows)} unique ZIPs, {sum(len(row["copies"]) for row in rows)} duplicate copies')
    run(rows, work, repos, args.timeout)
    details = list(report(rows, work))
    (work / 'details.json').write_text(json.dumps(details))
    warm(rows, details, work, repos, args.rounds, args.timeout)
    stats = summarize(details)
    (work / 'summary.json').write_text(json.dumps(stats, indent=2) + '\n')
    print(json.dumps(stats, indent=2))
    if any(item['match'] != 'exact' or item['kib'] is None for row in details for item in row['results'].values()):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
