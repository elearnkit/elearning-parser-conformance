"""Vary element spelling without touching namespace prefixes, attributes or text."""
import json
import shutil
from collections import defaultdict
from xml.parsers import expat

FILES = {'scorm12': 'imsmanifest.xml', 'scorm2004': 'imsmanifest.xml',
         'cmi5': 'cmi5.xml', 'tincan': 'tincan.xml'}


def offsets(data):
    """Record byte positions of local tag names in the original UTF-8 document."""
    parser = expat.ParserCreate()
    positions = defaultdict(set)

    def tag(name):
        index = parser.CurrentByteIndex
        if data[index:index + 1] != b'<':
            return
        prefix, _, local = name.rpartition(':')
        close = data[index:index + 2] == b'</'
        start = index + (2 if close else 1) + (len(prefix.encode()) + 1 if prefix else 0)
        if local[0].isascii() and local[0].isalpha():
            positions[local].add(start)

    parser.StartElementHandler = lambda name, attrs: tag(name)
    # Expat reports the end of an empty element at the following byte.
    # Only include real closing tags. Identical adjacent names share one offset.
    def close(name):
        index = parser.CurrentByteIndex
        closing = b'</' + name.encode()
        end = index + len(closing)
        if data.startswith(closing, index) and data[end:end + 1] in (b'>', b' ', b'\t', b'\r', b'\n'):
            tag(name)

    parser.EndElementHandler = close
    parser.Parse(data, True)
    return positions


def variants(spec, dest):
    for family, filename in FILES.items():
        candidates = []
        for folder in (spec / 'fixtures').glob(family + '-*'):
            xml = folder / filename
            if not xml.is_file() or '-capital-' in folder.name or ('-mixed-' in folder.name and folder.name.endswith(('-before', '-after'))):
                continue
            case = json.loads((spec / 'cases' / (folder.name + '.json')).read_text('utf-8'))
            if 'error' not in case['expected']:
                candidates.append(('linked-asset' not in folder.name, xml.stat().st_size, folder))
        seen = set()
        for _, _, folder in sorted(candidates):
            data = (folder / filename).read_bytes()
            for field, indices in sorted(offsets(data).items()):
                if field in seen:
                    continue
                seen.add(field)
                name = f'{family}-case-{field}'
                copied = shutil.copytree(folder, dest / name)
                changed = bytearray(data)
                for index in indices:
                    changed[index] ^= 32
                expat.ParserCreate().Parse(changed, True)
                (copied / filename).write_bytes(changed)
                yield name



def scorm_variants(source, dest):
    """Isolate detection, manifest ID comparisons, external LOM and duration syntax."""
    for name, template, edits in [
        ('schema-without-adlcp', 'inline', [
            ('schemaversion', 'SchemaVersion'),
            ('xmlns:adlcp="http://www.adlnet.org/xsd/adlcp_v1p3"', ''),
            ('adlcp:', ''),
        ]),
        ('manifest-id-spaces', 'inline', [('identifier="map"', 'identifier=" org "')]),
        ('negative-iso', 'inline', [('PT2M5.25S', '-PT1H')]),
        ('location-spaces', 'external', [('notes/course.xml', ' notes/course.xml ')]),
    ]:
        case = 'scorm2004-' + name
        folder = shutil.copytree(source / f'scorm2004-{template}-lom', dest / case)
        manifest = folder / 'imsmanifest.xml'
        text = manifest.read_text('utf-8')
        for old, new in edits:
            if old not in text:
                raise ValueError(f'{case}: missing {old} in source fixture')
            text = text.replace(old, new)
        manifest.write_text(text, encoding='utf-8')
        yield case
