import unittest

from matrix import render

SHA = "f" * 40


def sample(name):
    return dict(implementation=name, version="0.1.0", revision=SHA, failed=[],
                checks={"AICC": {"passed": 2, "total": 2}})


class MatrixTest(unittest.TestCase):
    def test_multiple_implementations_with_mismatch(self):
        second = sample("B")
        second["checks"]["AICC"]["passed"] = 1
        second["failed"] = ["aicc-pair/zip"]
        text = render(SHA, [second, sample("A")], ["A", "B"])
        self.assertIn("**1/2**", text)
        self.assertIn("**2/2**", text)
        self.assertLess(text.index("| A |"), text.index("| B |"))

    def test_requires_complete_set(self):
        for data in [[], [sample("A")], [sample("A"), sample("A")]]:
            with self.assertRaises(ValueError):
                render(SHA, data, ["A", "B"])

    def test_rejects_mixed_versions_and_inconsistent_reports(self):
        for change in [dict(version="1.0.0"), dict(revision="main"), dict(failed=["x"]),
                       dict(checks={"AICC": {"passed": 1, "total": 1}})]:
            with self.assertRaises(ValueError):
                render(SHA, [sample("A"), sample("B") | change], ["A", "B"])

    def test_rejects_malformed_public_data(self):
        for replacement in (dict(version="main"), dict(failed=""),
                            dict(checks={"AICC": {"passed": True, "total": 2}})):
            with self.subTest(replacement=replacement), self.assertRaises(ValueError):
                render(SHA, [sample("Java") | replacement], ["Java"])

    def test_full_inventory_is_bound_to_the_resolved_cases(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from matrix import verify_coverage

        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "VERSION").write_text("0.5.0-draft.1")
            for directory in ("cases", "full"):
                (root / directory).mkdir()
            (root / "cases" / "aicc-pair.json").touch()
            (root / "full" / "aicc.jsonl").write_text('["aicc-pair",{}]\n')
            labels = [f"aicc-pair/{kind}/v{p}" for kind in ("directory", "zip") for p in (3, 4)]
            report = sample("A") | dict(version="0.5.0-draft.1", coverage={"AICC": labels},
                                        checks={"AICC": {"passed": 4, "total": 4}})
            verify_coverage(root, [report])
            for mutation in (dict(version="0.4.0"), dict(coverage={}),
                             dict(coverage={"AICC": labels[:2] * 2}),
                             dict(coverage={"AICC": labels[::2]}),
                             dict(failed=[labels[0]]), dict(failed=["another/zip/v4"])):
                with self.subTest(mutation=mutation), self.assertRaises(ValueError):
                    verify_coverage(root, [report | mutation])
