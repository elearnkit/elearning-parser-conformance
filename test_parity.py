import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock

from differential import TEMPLATES, generate, reference
from inventory.fields import AICC_SIZE, inventory, require_coverage
from new_language import create


class DifferentialTests(unittest.TestCase):
    def test_seed_replay(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            for template, title in TEMPLATES.items():
                (root / template).mkdir()
                (root / template / 'test.xml').write_text(title)

            def sample(seed, dest):
                names = list(generate(root, dest, seed, 10))
                self.assertEqual(len(names), 50)
                return [(name, (dest / name / 'test.xml').read_bytes()) for name in names]

            first = sample(42, root / 'first')
            self.assertEqual(first, sample(42, root / 'repeat'))
            self.assertNotEqual(first, sample(43, root / 'second'))

    def test_reference_retains_full_bytes(self):
        runner = Mock()
        runner.decode = json.loads
        requests = [('summary', {'protocol': 3}, None), ('full', {'protocol': 4}, None)]
        raw = b'{"v":1}\n{"v":1.00}\n'
        batch = reference(runner, requests, raw)
        self.assertEqual(batch[0][2], {'v': 1})
        self.assertEqual(batch[1][2], b'{"v":1.00}')
        for broken in [raw[:-1], raw + b'{}\n', b'{}\n']:
            with self.assertRaises(ValueError):
                reference(runner, requests, broken)


class InventoryTests(unittest.TestCase):
    def test_map_of_lists_and_non_default_evidence(self):
        graph = {'types': {'Root': {'map': '{}[]Entry'}, 'Entry': {'enabled': 'boolean'}},
                 'envelope': 'Root', 'defaults': {'Entry': {'enabled': True}}}
        records = [('a', {'map': {'key': [{'enabled': True}]}})]
        with self.assertRaises(ValueError):
            require_coverage(*inventory(graph, records))
        records.append(('b', {'map': {'key': [{'enabled': False}]}}))
        require_coverage(*inventory(graph, records))
        records.append(('c', {'extra': 1}))
        with self.assertRaises(ValueError):
            require_coverage(*inventory(graph, records))

    def test_unseen_or_empty_property_fails(self):
        for hits in [{}, {'present': 'a'}, {'non-null': 'a'}]:
            with self.assertRaises(ValueError):
                require_coverage({('Root', 'missing'): hits}, set())

    def test_aicc_sentinel(self):
        name, key = AICC_SIZE
        graph = {'types': {name: {key: 'long'}}, 'envelope': name, 'defaults': {name: {key: -1}}}
        require_coverage(*inventory(graph, [('case', {key: -1})]))
        with self.assertRaises(ValueError):
            inventory(graph, [('case', {key: 3})])


class TemplateTests(unittest.TestCase):
    def test_ci_baseline(self):
        root = Path(__file__).parent
        workflow = (root / '.github/workflows/differential.yml').read_text()
        for project, sha in json.loads((root / 'baseline.json').read_text()).items():
            checkout = workflow.split(f'repository: elearnkit/elearning-parser-{project}\n')[1]
            self.assertRegex(sha, '^[a-f0-9]{40}$')
            self.assertIn(sha, checkout.splitlines()[0])

    def test_create_and_run(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / 'parser'
            create('C#', root)
            with self.assertRaises(FileExistsError):
                create('C#', root)
            workflow = (root / '.github/workflows/conformance.yml').read_text()
            self.assertRegex(workflow, r'parser-spec@[a-f0-9]{40}')
            self.assertIn("implementation: 'C#'", workflow)
            result = subprocess.run(['./scripts/build.sh'], cwd=root, capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            (root / 'bin').mkdir()
            native = root / 'bin/parse'
            native.write_text("""#!/bin/sh
test "$2" = "/course space" || exit 1
printf '{"protocol":%s,"value":1.00}\\n' "$1"
""")
            native.chmod(0o755)
            payload = b''.join(b'{"path":"/course space","protocol":%d}\n' % n for n in [3, 4])
            result = subprocess.run(['./scripts/parser-adapter.sh'], cwd=root, input=payload,
                                    capture_output=True, check=True)
            self.assertEqual(result.stdout, b'{"protocol":3,"value":1.00}\n{"protocol":4,"value":1.00}\n')
