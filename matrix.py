"""Combine runner reports for one specification commit into a Markdown table."""
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


def verify_coverage(root, reports):
    """Reconcile each adapter's individual checks with the resolved corpus."""
    version = (root / "VERSION").read_text("utf-8").strip()
    if any(report["version"] != version for report in reports):
        raise ValueError("Report does not match the resolved specification version")
    major, minor, _ = version.split(".", 2)
    if (int(major), int(minor)) < (0, 5):
        return  # Older drafts only reported aggregate counts.
    names = {path.stem for path in (root / "cases").glob("*.json")}
    records = []
    for path in (root / "full").glob("*.jsonl"):
        with path.open("rb") as stream:
            for line in stream:
                name, _ = json.loads(line)
                records.append(name)
    if not names or sorted(names) != sorted(records):
        raise ValueError("Missing full responses")
    expected = sorted(f"{name}/{form}/v{protocol}" for name in names
                      for form in ("directory", "zip") for protocol in (3, 4))
    previous = None
    for report in reports:
        coverage = report.get("coverage", {})
        failed = set(report["failed"])
        if (coverage.keys() != report["checks"].keys()
                or sorted(label for labels in coverage.values() for label in labels) != expected
                or len(failed) != len(report["failed"]) or not failed.issubset(expected)):
            raise ValueError("Incomplete or duplicate check inventory")
        groups = {family: sorted(labels) for family, labels in coverage.items()}
        if previous is not None and previous != groups:
            raise ValueError("Reports disagree on case families")
        previous = groups
        for family, labels in groups.items():
            counts = report["checks"][family]
            if (counts["total"] != len(labels)
                    or counts["passed"] != len(labels) - len(failed.intersection(labels))):
                raise ValueError(f"Counts disagree with check inventory for {family}")


def render(spec, reports, expected):
    if not re.fullmatch("[a-f0-9]{40}", spec):
        raise ValueError("Expected a full specification commit")
    if not reports or sorted(expected) != sorted(r["implementation"] for r in reports):
        raise ValueError("Missing, duplicate or unexpected implementation report")
    first = reports[0]
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-draft\.[0-9]+)?", first["version"]):
        raise ValueError("Unknown version")
    families = list(first["checks"])
    if not families or any(not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 ._#+()-]{0,63}", family)
                           for family in families):
        raise ValueError("Missing or invalid family names")
    table = [["Implementation", "Revision", *families, "Total"], ["---"] * (len(families) + 3)]
    for report in sorted(reports, key=lambda r: r["implementation"]):
        checks = report["checks"]
        if report["version"] != first["version"] or checks.keys() != first["checks"].keys():
            raise ValueError("Reports must use the same specification and families")
        name, rev = report["implementation"], report["revision"]
        if not re.fullmatch("[a-f0-9]{40}", rev):
            raise ValueError(f"Unknown revision for {name}")
        row = [name, f"`{rev[:12]}`"]
        passed = total = 0
        for family in families:
            p, n = checks[family]["passed"], checks[family]["total"]
            if (type(p) is not int or type(n) is not int or not 0 <= p <= n
                    or n != first["checks"][family]["total"]):
                raise ValueError(f"Inconsistent counts for {family}")
            passed += p
            total += n
            row.append(f"{p}/{n}" if n else "—")
        if (not total or not isinstance(report["failed"], list)
                or total - passed != len(report["failed"])):
            raise ValueError(f"Inconsistent failures for {name}")
        table.append([*row, f"**{passed}/{total}**"])
    title = f"## [elearning-parser-spec {first['version']}](https://github.com/elearnkit/elearning-parser-spec/commit/{spec})"
    return title + "\n\n" + "\n".join("| " + " | ".join(row) + " |" for row in table)


def dashboard(spec, reports, run_id):
    """Project only aggregate data from the validated comparison for public display."""
    return {
        "version": reports[0]["version"],
        "specRevision": spec,
        "runUrl": f"https://github.com/elearnkit/elearning-parser-conformance/actions/runs/{int(run_id)}",
        "generatedAt": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "results": [
            {
                "implementation": report["implementation"],
                "revision": report["revision"],
                "checks": {
                    family: {"passed": counts["passed"], "total": counts["total"]}
                    for family, counts in report["checks"].items()
                },
            }
            for report in sorted(reports, key=lambda r: r["implementation"])
        ],
    }


if __name__ == "__main__":
    commit, directory, *libraries = sys.argv[1:]
    data = [json.loads(p.read_text("utf-8")) for p in Path(directory).glob("*.json")]
    verify_coverage(Path(os.environ.get("PARSER_SPEC", "spec")), data)
    print(render(commit, data, libraries))
    if output := os.environ.get("GITHUB_OUTPUT"):
        snapshot = dashboard(commit, data, os.environ["GITHUB_RUN_ID"])
        with open(output, "a", encoding="utf-8") as stream:
            print("snapshot=" + json.dumps(snapshot, separators=(",", ":")), file=stream)
    sys.exit(int(any(report["failed"] for report in data)))
