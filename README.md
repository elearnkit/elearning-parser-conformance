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
| [Rust](https://github.com/elearnkit/elearning-parser-rust) | main | Rust stable | `scripts/check-parser-spec.sh` |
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
`python3 matrix.py SPEC_COMMIT reports Java Python Rust TypeScript`, replacing SPEC_COMMIT with the
40-character spec commit from the run. Supply the expected implementation names in any order.

Licensed under [Apache 2.0](LICENSE).

Starting with draft 0.5 the matrix verifies the exact check inventory against
the resolved spec. Each fixture requires both summary and complete JSON for a
directory and ZIP. Missing, duplicate or miscounted checks prevent a dashboard
snapshot. Failed comparisons remain visible and fail the workflow.

## Compare directly with Java

[Java parity](.github/workflows/differential.yml) tests the five immutable
[baseline revisions](baseline.json) on pull requests and main pushes.
Scheduled runs use current main branches and the run number as a seed.
Manual runs take a seed. The workflow records the actual revisions for replay.
Update baseline.json and the matching workflow pins together when adopting a new specification.

With the five checkouts named as below, install the spec requirements in a
Python virtual environment and use JDK 17, Rust stable and Node 24.

```sh
npm ci --prefix typescript
for project in java python typescript rust; do
  "./$project/scripts/check-parser-spec.sh" spec
done
inventory/scan.sh java > graph.json
python3 inventory/fields.py graph.json spec > fields.tsv
diff -u inventory/fields.tsv fields.tsv
python3 differential.py spec java python typescript rust --seed 42 --count 20
```

The generator varies synthetic inputs from five families including nested
items, broken references, Unicode, launch parameters, mastery scores, extension
values and truncated files. Each port receives the same directory and ZIP paths
as Java. The spec runner checks protocol 3 structurally and protocol 4 byte for
byte. Alongside the 100 default generated packages, the runner changes the
initial letter of each distinct XML element name in one successful fixture
per family. It preserves prefixes, attributes, text and other files. The
378-package corpus supplies 398 such variants. Four more examples cover
SCORM detection, identifier whitespace, external LOM paths and negative
durations. This gives 2,008 comparisons per port
across both protocols and input forms. Keep the seed and revisions
when reporting a failure and reduce confirmed differences to shared fixtures.

## Field inventory

[The inventory](inventory/fields.tsv) records the first case witnessing each
Jackson property on the concrete metadata types, nested objects, parse result
and validation. Collections and map values are traversed. Custom scalar
serializers count at the containing property. Failure envelopes are checked
by the spec. An unknown property or a field without a populated example fails
CI. Review changes to the generated TSV alongside the spec and Java changes.

The baseline covers 627 properties on 126 types. For the 114 types with a
public no-argument constructor, the scanner compares against a serialized
empty instance. For the other types, and properties omitted by default, the
non-default column requires a nonempty, nonzero value. The single constant
exception is AICC sizeOnDisk, which the standard parser leaves at -1.
The scanner asserts that sentinel. These checks cover observed values and
cannot prove equivalence on every possible package.

## Start another implementation

```sh
python3 new_language.py Go ../elearning-parser-go
```

The [starter](language-template/README.md) includes a pinned spec workflow,
a release verification job, a native CLI bridge and a build hook. The generated
repository fails verification until a parser exists. Follow its README, then
register the library in the compatibility matrix above. Add a baseline revision,
checkout, runtime setup, build and candidate argument to the Java parity
workflow. Require the conformance job before enabling publication.
## Compare runtime performance

[Java parity](.github/workflows/differential.yml) publishes a summary and a
`parser-performance` JSON artifact with the revisions, host CPU, runtime versions,
workload hash, counts, median and nearest-rank p95. Use the preceding build steps,
install Bun and Deno, then run

```sh
cargo build --locked --release --manifest-path rust/Cargo.toml
python3 benchmark.py spec java python typescript rust --output initial.json
python3 benchmark.py spec java python typescript rust --baseline initial.json
```

Each runtime starts three independent processes in sequence. Each process
reads one SCORM 1.2 ZIP including startup, warms up for 15 full passes, then
runs five measured passes. Use `--forks`, `--warmups` and `--rounds` to change
these counts. The OS file cache is shared. All runtimes see the same seeded
order for each pass, including invalid packages. TypeScript uses the same
adapter on Node, Deno and Bun. Rust uses a release build.

Each request includes IPC, file access, parsing, validation and serialization.
All responses, including startup and warm-up, must match the protocol 4 bytes
outside the timed interval. The summary pools individual measured times by
input form. Inspect `processes[].warmup` and `processes[].measured` for drift
before assuming steady state. Linux `peakRssKiB` is the process high-water
mark through the last small-package request, including startup. It is null when unavailable.
The table shows the largest observed peak per runtime. RSS includes runtime
memory and differs from bytes allocated per operation.

After sampling RSS each process also checks the same SCORM 1.2 ZIP with a
1, 10 or 100 MiB uncompressed binary asset. The manifest stays identical.
One extra warm-up per size precedes the measured passes. This isolates
asset size from metadata complexity. It does not measure browser performance.

CI searches the last eight successful main runs, newest first, for each
runtime. The host CPU, OS, architecture, runtime version, workload hash and
measurement settings must match. Repeat `--baseline` newest first to reproduce
the selection locally. A dash indicates no comparable baseline. The artifact
records matched revisions, baseline medians and warnings. A median rising
at least 20% and at least 0.05 ms triggers an advisory GitHub warning for
startup, directory, ZIP or any asset size. Timing warnings never fail CI.
Recheck on an idle machine before investigating a change. Use JMH to isolate individual Java parser stages.

## Run a private ZIP collection locally

Use Linux with GNU time at `/usr/bin/time`, Python 3.11+ and the same built
adapters as the Java parity job. Build the Rust CLI in release mode.
Choose a new output directory outside the corpus, repositories and synced
folders. The script reads archives in place and skips symlinks. It sends
absolute paths to local parsers. It does not upload courses or reports.

```sh
python3 private_corpus.py "$HOME/courses" "$HOME/private-run-1" java typescript python rust
```

The inventory keeps one copy per SHA-256 digest. Each parser runs in a
fresh process per archive for the full protocol 4 comparison and peak RSS.
Matching errors count as exact responses. A missing Java result is reported
separately. Nonzero exit status indicates a mismatch or an incomplete run.

The timing pass uses the intersection of successful, byte-identical responses
with metadata. Each runtime warms up once across that set, then measures three
shuffled passes by default. The per-archive median includes reading the ZIP,
parsing, serialization and local process communication. The report groups
these medians by compressed archive size in MiB, with lower bounds inclusive.
Peak RSS includes the runtime. It comes from the fresh-process run.
Change `--rounds` or the per-request `--timeout` in seconds as needed.

Treat the entire output directory as private. The inventory, per-input results,
logs and field differences may contain proprietary data. Inspect aggregate
counts in `summary.json` locally. Use only independently authored synthetic
reproductions in shared fixtures.

### Public performance feed

After parity passes, scheduled runs (05:19 UTC) and manual runs on main
publish [performance.json](https://raw.githubusercontent.com/elearnkit/elearning-parser-conformance/reports/performance.json).
Push and PR runs use pinned revisions and never update the feed. The publication
job writes the latest measurements, CI warnings and up to 90 warm ZIP summaries
in one commit to the reports branch. Older snapshots remain in Git history.
A late completion or retry cannot replace a newer report or duplicate a run.

Linux x86_64 and [Apple Silicon](https://raw.githubusercontent.com/elearnkit/elearning-parser-conformance/reports/performance-apple.json)
run the same six runtimes on native hosts. Each platform has its own artifact,
feed and regression history. Both jobs must pass before publication. macOS
reports the chip model via sysctl. Peak RSS is unavailable on macOS.
