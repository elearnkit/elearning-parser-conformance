"""Publish a single atomic benchmark snapshot from a successful main run."""
import base64
import json
import os
from pathlib import Path
import subprocess


def update(previous, measurements, run, created):
    history = previous['history'] if previous is not None else []
    if history and int(history[-1]['run']) >= int(run):
        return None
    summary = {key: measurements[key] for key in
               ('host', 'packages', 'rounds', 'forks', 'warmups', 'workload')}
    results = {name: dict(revision=row['revision'], runtime=row['runtime'],
                          ms=row['zip']['medianMs'])
               for name, row in measurements['results'].items()}
    summary.update(run=run, createdAt=created, results=results)
    return dict(measurements, history=[*history[-89:], summary])


def get(url):
    return json.loads(subprocess.check_output(['gh', 'api', url]))


def main():
    repo = 'repos/' + os.environ['GITHUB_REPOSITORY']
    run = os.environ['GITHUB_RUN_ID']
    created = get(f'{repo}/actions/runs/{run}')['created_at']
    files = get(f'{repo}/contents?ref=reports')
    name = 'performance.json'
    endpoint = f'{repo}/contents/{name}'
    current = next((item for item in files if item['name'] == name), None)
    request = dict(branch='reports', message=f'Record benchmark run {run}')
    previous = None
    if current:
        request['sha'] = current['sha']
        blob = get(f"{repo}/git/blobs/{current['sha']}")
        previous = json.loads(base64.b64decode(blob['content']))
    measurements = json.loads(Path('measurements/performance.json').read_bytes())
    snapshot = update(previous, measurements, run, created)
    if snapshot is None:
        print('A report for this run or a newer run already exists.')
        return
    payload = json.dumps(snapshot, allow_nan=False, separators=(',', ':')).encode()
    request['content'] = base64.b64encode(payload).decode()
    subprocess.run(['gh', 'api', '--silent', '--method', 'PUT', endpoint, '--input', '-'],
                   input=json.dumps(request).encode(), check=True)


if __name__ == '__main__':
    main()
