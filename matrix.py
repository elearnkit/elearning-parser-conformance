"""Combine runner reports for one specification commit into a Markdown table."""
import json
import re
import sys
from pathlib import Path


def render(spec, reports, expected):
    if not re.fullmatch("[a-f0-9]{40}", spec):
        raise ValueError("Expected a full specification commit")
    if not reports or sorted(expected) != sorted(r["implementation"] for r in reports):
        raise ValueError("Missing, duplicate or unexpected implementation report")
    first = reports[0]
    families = list(first["checks"])
    if not families:
        raise ValueError("No family results")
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
        if not total or total - passed != len(report["failed"]):
            raise ValueError(f"Inconsistent failures for {name}")
        table.append([*row, f"**{passed}/{total}**"])
    title = f"## [elearning-parser-spec {first['version']}](https://github.com/elearnkit/elearning-parser-spec/commit/{spec})"
    return title + "\n\n" + "\n".join("| " + " | ".join(row) + " |" for row in table)


if __name__ == "__main__":
    commit, directory, *libraries = sys.argv[1:]
    data = [json.loads(p.read_text("utf-8")) for p in Path(directory).glob("*.json")]
    print(render(commit, data, libraries))
    sys.exit(int(any(report["failed"] for report in data)))
