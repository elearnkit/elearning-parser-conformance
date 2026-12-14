# eLearnKit parser conformance

Compare library implementations against the same revision of
[elearning-parser-spec](https://github.com/elearnkit/elearning-parser-spec). This repository owns the
list of implementations and the comparison workflow. The specification defines
the expected behavior. Each library controls the version it supports.

[Open compatibility runs](https://github.com/elearnkit/elearning-parser-conformance/actions/workflows/compatibility.yml)
and select a run to see the **Compatibility matrix** summary and download the
per-library JSON artifacts. A cell counts passing comparisons out of the total.
Each package is tested as a directory and a ZIP. A mismatch marks the run as
failed and leaves the report available. Missing reports fail the matrix job.

## When comparisons run

- Every day at 06:27 UTC, compare the current default branches for drift.
- On pushes to main and pull requests here, test the workflow and report generator.
- To evaluate a proposed contract, choose **Run workflow** on main and set
  `spec_ref` to a reviewed commit, tag or `refs/pull/NUMBER/head` from elearning-parser-spec.
  This executes the selected runner, so review its code before using it.

The workflow resolves the spec once per run and records the actual library commit.
A failed comparison here leaves specification changes and library releases independent.
Library PR checks use their own reviewed spec pins. A passing run describes the
tested revisions and does not certify a released package.

## Implementations

| Library | Revision | Runtime | Adapter |
| --- | --- | --- | --- |
| [Java](https://github.com/elearnkit/elearning-parser-java) | main | Temurin 17 | `scripts/check-parser-spec.sh` |

To add a library, create a job using the resolved specification SHA and the
library's runtime. Set PARSER_NAME, PARSER_REVISION and PARSER_REPORT when invoking
the shared runner. Upload a uniquely named JSON file in a `result-*` artifact.
Add the job to the matrix dependencies and its name to the expected report list.

## Local checks

Run `python3 -m unittest` with Python 3.11 or later. To rebuild a summary from
downloaded JSON artifacts, place the files together in a directory and run
`python3 matrix.py SPEC_COMMIT reports Java`, replacing SPEC_COMMIT with the
40-character spec commit from the run. List additional expected implementation
names after Java when comparing more libraries.

Licensed under [Apache 2.0](LICENSE).
