"""Exercise the workflow's real summary command with local runner reports."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_matrix import SHA, sample


class DashboardTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name)
        (self.path / "VERSION").write_text("0.1.0")
        self.output = self.path / "output"

    def run_matrix(self, reports):
        for report in reports:
            path = self.path / (report["implementation"] + ".json")
            path.write_text(json.dumps(report))
        return subprocess.run(
            [sys.executable, "matrix.py", SHA, str(self.path), "Java", "Python", "Rust", "TypeScript"],
            capture_output=True, text=True,
            env={**os.environ, "PARSER_SPEC": str(self.path), "GITHUB_OUTPUT": str(self.output), "GITHUB_RUN_ID": "1234"},
        )

    def snapshot(self):
        key, value = self.output.read_text().split("=", 1)
        self.assertEqual(key, "snapshot")
        return json.loads(value)

    def test_snapshot_matches_four_implementation_summary(self):
        names = ["Java", "Python", "Rust", "TypeScript"]
        reports = [sample(name) for name in reversed(names)]
        reports[0]["checks"]["AICC"]["debug"] = "private runner details"
        result = self.run_matrix(reports)
        self.assertEqual(result.returncode, 0, result.stderr)
        data = self.snapshot()
        self.assertEqual(data["specRevision"], SHA)
        self.assertEqual(data["version"], "0.1.0")
        self.assertTrue(data["runUrl"].endswith("/actions/runs/1234"))
        self.assertRegex(data["generatedAt"], r"T\d\d:\d\d:\d\dZ$")
        self.assertEqual([r["implementation"] for r in data["results"]], names)
        for report in data["results"]:
            self.assertEqual(set(report), {"implementation", "revision", "checks"})
            self.assertEqual(report["checks"], sample("Python")["checks"])
            self.assertIn("| " + report["implementation"] + " |", result.stdout)

    def test_complete_mismatch_reports_actual_counts_and_fails(self):
        python = sample("Python")
        python["checks"]["AICC"]["passed"] = 1
        python["failed"] = ["aicc-pair/zip"]
        result = self.run_matrix([python, sample("Java"), sample("Rust"), sample("TypeScript")])
        self.assertEqual(result.returncode, 1)
        self.assertIn("**1/2**", result.stdout)
        self.assertEqual(self.snapshot()["results"][1]["checks"]["AICC"]["passed"], 1)
        self.assertNotIn("aicc-pair", self.output.read_text())

    def test_missing_implementation_produces_no_snapshot(self):
        result = self.run_matrix([sample("Java"), sample("TypeScript")])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Missing, duplicate or unexpected", result.stderr)
        self.assertFalse(self.output.exists())
