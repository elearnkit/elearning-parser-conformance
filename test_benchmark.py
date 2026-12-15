import io
import unittest
from types import SimpleNamespace
from benchmark import comparison, metric, request


class BenchmarkTests(unittest.TestCase):
    def test_percentiles(self):
        self.assertEqual(metric(list(range(20, 0, -1))), dict(n=20, medianMs=10.5, p95Ms=19))

    def test_wire_bytes(self):
        proc = SimpleNamespace(stdin=io.BytesIO(), stdout=io.BytesIO(b'{"n":1.0}\n'))
        with self.assertRaises(ValueError):
            request(proc, ('fixture', b'{}\n', b'{"n":1.00}'))

    def test_matches_workload_host_and_runtime(self):
        def sample(ms):
            row = dict.fromkeys(['first', 'directory', 'zip'], metric([ms]))
            row['runtime'] = '17'
            return dict(host=['Linux'], rounds=5, workload='a', results={'Java': row})
        report = sample(2)
        baseline = sample(4)
        self.assertIn('-50.0%', comparison(report, baseline))
        for field in ('host', 'rounds', 'workload'):
            self.assertNotIn('%', comparison(report, {**baseline, field: 'different'}))
        baseline['results']['Java']['runtime'] = '21'
        self.assertNotIn('%', comparison(report, baseline))

