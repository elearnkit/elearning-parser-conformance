"""Bridge the JSONL protocol to a native CLI without re-serializing its results."""
import json
import subprocess
import sys

for line in sys.stdin.buffer:
    request = json.loads(line)
    protocol = request['protocol']
    if type(protocol) is not int or protocol not in (3, 4):
        raise ValueError('Expected protocol 3 or 4')
    result = subprocess.run(['./bin/parse', str(protocol), request['path']],
                            check=True, stdout=subprocess.PIPE, timeout=30).stdout
    if result.endswith(b'\n'):
        result = result[:-1]
    if not result or b'\r' in result or b'\n' in result:
        raise ValueError('Expected one JSON record')
    sys.stdout.buffer.write(result + b'\n')
    sys.stdout.buffer.flush()
