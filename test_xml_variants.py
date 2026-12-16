import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from xml_variants import offsets, variants


class XmlVariantTests(unittest.TestCase):
    def test_prefix_comment_cdata_and_adjacent_empty_element(self):
        data = '<n:root xmlns:n="urn:r"><!-- café --><a x="a"><![CDATA[<a>]]><a/></a></n:root>'.encode()
        positions = offsets(data)
        self.assertEqual(set(positions), {'root', 'a'})
        self.assertEqual(len(positions['a']), 3)
        self.assertEqual(len(positions['root']), 2)
        self.assertEqual({data[i:i + 4] for i in positions['root']}, {b'root'})

    def test_empty_child_does_not_claim_parent_closing_tag(self):
        data = b'<ab><a/></ab >'
        self.assertEqual(offsets(data), {'a': {5}, 'ab': {1, 10}})

    def test_preserves_other_files_and_skips_already_mutated_cases(self):
        with TemporaryDirectory() as tmp:
            spec = Path(tmp) / 'spec'
            (spec / 'cases').mkdir(parents=True)
            for case in ['cmi5-main', 'cmi5-capital-course']:
                folder = spec / 'fixtures' / case
                folder.mkdir(parents=True)
                (folder / 'cmi5.xml').write_bytes(b'<course id="course"><au/></course>')
                (folder / 'data.txt').write_bytes(b'course')
                (spec / 'cases' / (case + '.json')).write_text('{"expected":{}}')
            dest = Path(tmp) / 'dest'
            self.assertEqual(list(variants(spec, dest)), ['cmi5-case-au', 'cmi5-case-course'])
            course = dest / 'cmi5-case-course'
            self.assertEqual((course / 'cmi5.xml').read_bytes(), b'<Course id="course"><au/></Course>')
            self.assertEqual((course / 'data.txt').read_bytes(), b'course')
