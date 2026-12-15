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
