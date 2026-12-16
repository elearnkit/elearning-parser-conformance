"""Compare reproducible package variations directly with the Java parser."""
import argparse
import json
import random
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from xml_variants import scorm_variants, variants

TEMPLATES = {
    'scorm12-linked-asset': 'Reading maps',
    'scorm2004-linked-asset': 'Reading maps',
    'aicc-objectives': 'Navigation',
    'cmi5-pair': 'Navigation',
    'tincan-extensions': 'North',
}


def repeated_scores(index):
    # Exercise both orders of invalid values and last-value binding at each level.
    first, last = [('0.1', 'bad'), ('bad', '0.2'), ('0.1', '0.2'), ('0.1', '')][index % 4]
    separator = '</behavior><behavior>' if index % 8 >= 4 else ''
    return (
        '<lom><technical><ScormEnginePackageProperties><behavior>'
        f'<thresholdScoreForCompletion>{first}</thresholdScoreForCompletion>{separator}'
        f'<thresholdScoreForCompletion>{last}</thresholdScoreForCompletion>'
        '</behavior></ScormEnginePackageProperties></technical></lom>'
    )


def generate(source, dest, seed, count):
    """Independent per-case seeds keep existing cases stable when count increases."""
    for template, title in TEMPLATES.items():
        for index in range(count):
            name = f'{template}-{index}'
            rng = random.Random(f'{seed}/{name}')
            token = f'{rng.randrange(10**8):08d}'
            label = rng.choice(['Café', '地図', 'Compass 🧭', 'A "B"', 'e\u0301']) + ' ' + token
            folder = dest / name
            folder.mkdir(parents=True)
            files = sorted((source / template).glob('*'))
            if not files:
                raise ValueError(f'Missing fixture {template}')
            for path in files:
                data = path.read_text(encoding='utf-8').replace(title, label)
                if template.startswith('scorm'):
                    item = '<item identifier="lesson" identifierref="start"><title>Lesson</title></item>'
                    ref = 'missing' if index % 4 == 1 else 'start'
                    items = ''.join(
                        f'<item identifier="i{j}" identifierref="{ref}" parameters="?id={token}">'
                        f'<title>Unit {j} &amp; {token}</title></item>'
                        for j in range(rng.randint(1, 5)))
                    for depth in range(index % 4):
                        items = f'<item identifier="group{depth}"><title>Group</title>{items}</item>'
                    data = data.replace(item, items).replace('start.html', f'{token}/launch.html')
                    if template == 'scorm2004-linked-asset' and index < 8:
                        data = data.replace('</metadata>', repeated_scores(index) + '</metadata>')
                    if template == 'scorm2004-linked-asset' and 10 <= index < 16:
                        score = 'NaN' if index % 2 == 0 else '0.31'
                        behavior = (
                            f'<behavior thresholdScoreForCompletion="{score}"/>' if index >= 14
                            else f'<BEHAVIOR><thresholdscoreforcompletion>{score}'
                                 '</thresholdscoreforcompletion></BEHAVIOR>'
                        )
                        lom = ('<lom><technical><scormenginepackageproperties>' + behavior +
                               '</scormenginepackageproperties></technical></lom>')
                        if index < 12:
                            data = data.replace('</metadata>', lom + '</metadata>')
                        else:
                            (folder / 'unit.xml').write_text(lom, encoding='utf-8')
                            data = data.replace('<dependency', '<metadata><adlcp:location>unit.xml'
                                                '</adlcp:location></metadata><dependency')
                    if index % 3 == 0:
                        (folder / 'xAPI.js').touch()
                elif template.startswith('aicc'):
                    data = data.replace('first.html', f'{token}.html?lang=en')
                    data = data.replace(',100,80,', f',100,{rng.randrange(101)},')
                    if index % 3 == 0:
                        data = data.replace('Course_ID=nav', f'Course_ID=nav{token}')
                elif template.startswith('cmi5'):
                    data = data.replace('0.8', f'0.{rng.randrange(1, 100)}')
                    data = data.replace('north.html', f'au/{token}.html')
                    if index % 2:
                        data = data.replace('  <au id=', '  <block id="urn:block:' + token + '"><au id=', 1)
                        data = data.replace('</courseStructure>', '</block></courseStructure>')
                else:
                    data = data.replace('basic', token).replace('north.html', f'{token}.html')
                    data = data.replace('lang="fr"', rng.choice(['lang="de"', 'lang="fr-CA"']))
                if index % 10 == 9:
                    if path.suffix == '.xml':
                        data = data.rstrip()[:-1]
                    elif path.suffix == '.crs':
                        continue
                (folder / path.name).write_text(data, encoding='utf-8')
            yield name


def invoke(repo, payload):
    return subprocess.run(['./scripts/parser-adapter.sh'], cwd=repo, input=payload,
                          stdout=subprocess.PIPE, check=True, timeout=180).stdout


def reference(runner, requests, raw):
    lines = raw[:-1].split(b'\n')
    if not raw.endswith(b'\n') or len(lines) != len(requests):
        raise ValueError('Java returned an incomplete or extra response')
    schemas = {3: runner.validator('response'), 4: runner.validator('full')}
    batch = []
    for (label, request, _), line in zip(requests, lines):
        protocol = request['protocol']
        data = runner.decode(line.decode('utf-8'))
        runner.validate(schemas[protocol], data, label)
        if protocol == 4:
            runner.check_order(data, label)
        batch.append((label, request, line if protocol == 4 else data))
    return batch


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('spec', type=Path)
    parser.add_argument('java', type=Path)
    parser.add_argument('implementations', nargs='+', type=Path)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--count', type=int, default=20, help='packages per family')
    args = parser.parse_args()
    if args.count < 1:
        parser.error('count must be positive')
    sys.path.insert(0, str(args.spec.resolve() / 'runner'))
    import run
    print(f'seed={args.seed} count={args.count}', flush=True)
    with TemporaryDirectory() as temp:
        root = Path(temp)
        names = list(generate(args.spec / 'fixtures', root / 'fixtures', args.seed, args.count))
        original = len(names)
        names.extend(variants(args.spec, root / 'fixtures'))
        names.extend(scorm_variants(args.spec / "fixtures", root / "fixtures"))
        print(f'{original} seeded packages and {len(names) - original} XML variations', flush=True)
        # Use the spec runner for archive construction, request order and comparisons.
        requests = list(run.packages(root, dict.fromkeys(names), root, dict.fromkeys(names, b'')))
        payload = ''.join(json.dumps(req) + '\n' for _, req, _ in requests).encode()
        batch = reference(run, requests, invoke(args.java, payload))
        failed = False
        for repo in args.implementations:
            errors = run.compare(batch, invoke(repo, payload), run.validator('response'))
            print(f'{repo.name}: {len(batch) - len(errors)}/{len(batch)} checks passed')
            for error in errors[:20]:
                print(error)
            failed |= bool(errors)
        if failed:
            raise SystemExit(1)


if __name__ == '__main__':
    main()
