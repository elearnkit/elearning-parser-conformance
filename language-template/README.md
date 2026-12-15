# eLearnKit LANGUAGE_NAME parser

Implement a native executable at `./bin/parse` with arguments `PROTOCOL PATH`.
The path is an absolute directory or ZIP. Return one compact UTF-8 JSON object,
with diagnostics on stderr. Expected detection and parse failures are JSON
results with exit code zero. Unexpected failures must exit nonzero.

- Protocol 3 returns the [summary](https://github.com/elearnkit/elearning-parser-spec/blob/SPEC_REVISION/schemas/response.json).
- Protocol 4 returns the [complete result](https://github.com/elearnkit/elearning-parser-spec/blob/SPEC_REVISION/specification/contract.md).
  Use the library's public serializer. Every byte counts, including key order,
  number spelling, escaping, nested values, validation and nulls.

Add the locked build to `scripts/build.sh` and runtime setup to the workflow.
The included Python bridge passes native bytes through. To handle many requests
in a single native process, replace the bridge in `scripts/parser-adapter.sh`.
Read one request per line, for example `{"protocol":4,"path":"/tmp/course.zip"}`,
and emit exactly one LF-terminated record per request in order.

## Verify

```sh
git clone https://github.com/elearnkit/elearning-parser-spec.git ../spec
git -C ../spec checkout SPEC_REVISION
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r ../spec/requirements.txt
./scripts/check-parser-spec.sh ../spec
```

Keep expected results in the specification. Register the library in the
[central matrix](https://github.com/elearnkit/elearning-parser-conformance)
and run its differential tests against Java. The release workflow only verifies
readiness. Keep publishing dependent on successful verification of the same commit.
