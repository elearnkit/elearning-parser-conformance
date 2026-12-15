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

## Public dashboard

[elearnkit.dev/conformance](https://elearnkit.dev/conformance/) reads
[latest.json](https://raw.githubusercontent.com/elearnkit/elearning-parser-conformance/reports/latest.json)
from the dedicated `reports` branch. Each snapshot identifies the specification,
the exact implementation commits, counts by format, UTC timestamp and source run.
The individual run artifacts include failing case names.

Main pushes, scheduled runs and manual comparisons of main against main update
the snapshot. A complete report with failed cases updates the counts and still
fails CI. Missing or inconsistent reports leave the last complete snapshot in
place. Check the timestamp and source run if the dashboard looks stale.
Pull requests and manual comparisons against other specification refs never
publish results. Only the publication job has write access. It runs separately
from all adapter code and reads the previous run ID before updating the file,
so a late completion cannot overwrite a newer run.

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
| [Python](https://github.com/elearnkit/elearning-parser-python) | main | Python 3.11+ | `scripts/check-parser-spec.sh` |
| [TypeScript](https://github.com/elearnkit/elearning-parser-typescript) | main | Node.js 24 | `scripts/check-parser-spec.sh` |

Each adapter runs in its own job, even if another adapter fails. The TypeScript
job runs its Node.js adapter. The TypeScript repository also checks Deno, Bun,
Chromium and local Cloudflare Workers. Browser tests verify file selection and
preview before an explicit upload.

To add a library, include its language and repository suffix in the workflow
matrix, add runtime setup for that language, and include its name in the final
list of expected reports. Both directories and ZIPs use the same specification
commit in every job.

## Local checks

Run `python3 -m unittest` with Python 3.11 or later. To rebuild a summary from
downloaded JSON artifacts, check out the corresponding spec revision under
`spec/` or set `PARSER_SPEC` to that checkout. Place the files together in a directory and run
`python3 matrix.py SPEC_COMMIT reports Java Python TypeScript`, replacing SPEC_COMMIT with the
40-character spec commit from the run. Supply the expected implementation names in any order.

Licensed under [Apache 2.0](LICENSE).

Starting with draft 0.5 the matrix verifies the exact check inventory against
the resolved spec. Each fixture requires both summary and complete JSON for a
directory and ZIP. Missing, duplicate or miscounted checks prevent a dashboard
snapshot. Failed comparisons remain visible and fail the workflow.
