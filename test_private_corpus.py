import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from private_corpus import bucket, differences, inventory, report, summarize, warm


class PrivateCorpusTests(unittest.TestCase):
    def test_content_dedup_and_nested_markers(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with ZipFile(root / 'one.zip', 'w') as z:
                z.writestr('shared/imsmanifest.xml', 'example')
            (root / 'copy.ZIP').write_bytes((root / 'one.zip').read_bytes())
            (root / 'bad.zip').write_bytes(b'bad')
            (root / 'link.zip').symlink_to(root / 'one.zip')
            bad, course = inventory(root)
            self.assertTrue(bad['invalid'])
            self.assertEqual(course['depth'], 1)
            self.assertEqual(len(course['copies']), 1)

    def test_wire_equality_is_stricter_than_value_equality(self):
        with TemporaryDirectory() as tmp:
            work = Path(tmp)
            folder = work / '0'
            folder.mkdir()
            raw = b'{"metadata":{"moduleType":"SCORM_12","title":"private"}}\n'
            stats = {name: {'status': 0, 'kib': 1024}
                     for name in ('java', 'typescript', 'python', 'rust')}
            (folder / 'java.out').write_bytes(raw)
            (folder / 'typescript.out').write_bytes(raw)
            (folder / 'python.out').write_bytes(raw.replace(b':', b': '))
            (folder / 'rust.out').write_bytes(raw.replace(b'private', b'other'))
            (folder / 'stats.json').write_text(json.dumps(stats))
            results = list(report([{'size': 50}], work))
            out = results[0]['results']
            self.assertEqual(out['typescript']['match'], 'exact')
            self.assertEqual(out['python']['match'], 'serialization')
            self.assertEqual(out['rust']['changes'], [(('metadata', 'title'), 'value')])
            self.assertNotIn('private', json.dumps(summarize(results)))
            (folder / 'java.out').write_bytes(b'')
            out = next(report([{'size': 50}], work))['results']
            self.assertEqual(out['java']['match'], 'no response')
            self.assertEqual(out['rust']['match'], 'no oracle')

    def test_boolean_number_and_array_length(self):
        self.assertEqual(list(differences([True, 2], [1])), [((), 'length'), ((0,), 'type')])

    def test_size_edges(self):
        self.assertEqual([bucket(mib * 2**20) for mib in [0, 1, 10, 100]], [0, 1, 2, 3])

    def test_unreadable_directory_does_not_skip_later_archives(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            with ZipFile(root / 'ok.zip', 'w') as z:
                z.writestr('cmi5.xml', 'course')
            raw = (root / 'ok.zip').read_bytes()
            central = raw.index(b'PK\x01\x02')
            for name, offset, replacement in [
                ('encoding', 8, b'\x00\x08'), ('version', 6, b'\xff')
            ]:
                changed = bytearray(raw)
                start = central + offset
                changed[start:start+len(replacement)] = replacement
                if name == 'encoding':
                    changed[central + 46] = 255
                (root / (name + '.zip')).write_bytes(changed)
            rows = inventory(root)
            self.assertEqual(len(rows), 3)
            self.assertEqual(sum(row.get('invalid', False) for row in rows), 2)
            self.assertEqual(next(r for r in rows if r['path'].endswith('ok.zip'))['depth'], 0)

    def test_non_boolean_valid_is_a_serializable_mismatch(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / '0'
            folder.mkdir()
            (folder / 'stats.json').write_text(json.dumps({k: {'status': 0} for k in ('java','rust')}))
            (folder / 'java.out').write_bytes(b'{"metadata":{},"valid":false}\n')
            (folder / 'rust.out').write_bytes(b'{"metadata":{},"valid":0}\n')
            result = next(report([{'size': 10}], root))
            json.dumps(result)
            self.assertEqual(result['results']['rust']['changes'], [(('valid',), 'type')])

    def test_last_warm_output_and_exit_status(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / '0').mkdir()
            (root / '0/java.out').write_bytes(b'{}\n')
            (root / 'scripts').mkdir()
            adapter = root / 'scripts/parser-adapter.sh'
            details = [{'index': 0, 'results': {'java': {'match':'exact','outcome':'AICC'}}}]
            for end in ['echo "{}"', 'exit 1']:
                adapter.write_text('#!/bin/sh\nwhile read -r row; do echo "{}"; done\n' + end + '\n')
                adapter.chmod(0o700)
                with self.assertRaises(RuntimeError):
                    warm([{'path': 'sample'}], details, root, {'java': root}, rounds=1)
