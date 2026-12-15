"""Create a standalone conformance starter without modifying existing projects."""
import argparse
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def create(language, destination):
    if not re.fullmatch(r'[A-Za-z][A-Za-z0-9 .+#-]{0,49}', language):
        raise ValueError('Use a short language name such as Go, C# or C++')
    revision = json.loads((ROOT / 'baseline.json').read_text())['spec']
    if not re.fullmatch('[0-9a-f]{40}', revision):
        raise ValueError('Expected an immutable spec revision')
    shutil.copytree(ROOT / 'language-template', destination,
                    ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
    shutil.copyfile(ROOT / 'LICENSE', destination / 'LICENSE')
    for path in [destination / 'README.md', destination / '.github/workflows/conformance.yml']:
        text = path.read_text().replace('SPEC_REVISION', revision).replace('LANGUAGE_NAME', language)
        path.write_text(text)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('language')
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    create(args.language, args.destination)
