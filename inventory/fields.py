"""Walk declared Jackson properties against protocol 4 records, including nested maps."""
import argparse
import json
from pathlib import Path


# The standard AICC parser leaves ModuleMetadata.sizeOnDisk at its sentinel.
AICC_SIZE = ('output.metadata.aicc.AiccMetadata', 'sizeOnDisk')


def inventory(graph, records):
    types = graph['types']
    fields = {(name, key): {} for name, attrs in types.items() for key in attrs}
    unknown = set()

    def walk(name, value, case):
        if value is None:
            return
        if name.startswith(('[]', '{}')):
            for element in value.values() if isinstance(value, dict) else value:
                walk(name[2:], element, case)
        elif name in types and isinstance(value, dict):
            for key, child in value.items():
                if key not in types[name]:
                    if key != 'error' or name != graph['envelope']:
                        unknown.add((name, key))
                    continue
                if (name, key) == AICC_SIZE and child != -1:
                    raise ValueError(f'{case}: unexpected AICC sizeOnDisk {child!r}')
                witnesses = fields[name, key]
                witnesses.setdefault('present', case)
                if child is not None:
                    witnesses.setdefault('non-null', case)
                if child:
                    witnesses.setdefault('populated', case)
                default = graph['defaults'].get(name, {}).get(key)
                if child is not None and child != default and (child or default):
                    witnesses.setdefault('non-default', case)
                if child is False or child == 0:
                    witnesses.setdefault('zero/false', case)
                if name == graph['envelope'] and key == 'metadata':
                    walk(graph['roots'][child['moduleType']], child, case)
                else:
                    walk(types[name][key], child, case)

    for case, record in records:
        walk(graph['envelope'], record, case)
    return fields, unknown


def require_coverage(fields, unknown):
    if unknown:
        raise ValueError(f'Unclassified JSON properties: {sorted(unknown)}')
    missing = [field for field, hits in fields.items()
               if 'populated' not in hits or (field != AICC_SIZE and 'non-default' not in hits)]
    if missing:
        raise ValueError(f'Missing meaningful field examples: {missing}')


def records(spec):
    for path in sorted((spec / 'full').glob('*.jsonl')):
        for line in path.read_text(encoding='utf-8').split('\n'):
            if line:
                yield json.loads(line)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('graph', type=Path)
    parser.add_argument('spec', type=Path)
    args = parser.parse_args()
    fields, unknown = inventory(json.loads(args.graph.read_text()), records(args.spec))
    print('type\tproperty\tpresent\tnon-null\tpopulated\tzero/false\tnon-default')
    for (name, key), hits in sorted(fields.items()):
        print(name, key, *(hits.get(k, '-') for k in ('present', 'non-null', 'populated', 'zero/false', 'non-default')), sep='\t')
    require_coverage(fields, unknown)
