import io
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch
from benchmark import comparison, measure, metric, peak_rss, request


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
            row['processes'] = [{'peakRssKiB': 1024}, {'peakRssKiB': 2048}]
            return dict(host=['Linux'], rounds=5, forks=3, warmups=15, workload='a', results={'Java': row})
        report = sample(2)
        baseline = sample(4)
        self.assertIn('-50.0% | 2.0 |', comparison(report, baseline))
        self.assertNotIn('%', comparison(report, {'workload': 'a', 'host': ['Linux'], 'rounds': 5}))
        for field in ('host', 'rounds', 'workload', 'forks', 'warmups'):
            self.assertNotIn('%', comparison(report, {**baseline, field: 'different'}))
        baseline['results']['Java']['runtime'] = '21'
        self.assertNotIn('%', comparison(report, baseline))


    def test_independent_processes_exclude_warmup_and_report_memory(self):
        # Each process sees one startup request followed by ten warm-up / timed requests.
        adapter = """import sys
for i, line in enumerate(sys.stdin):
    print(line.strip() if i < 11 else 'unexpected reuse', flush=True)
"""
        items = [('scorm12-linked-asset/zip/v4', b'first\n', b'first'),
                 ('second/directory/v4', b'again\n', b'again')]
        with patch('benchmark.peak_rss', side_effect=[1000, None]):
            result = measure('.', [sys.executable, '-c', adapter], items,
                             rounds=3, forks=2, warmups=2)
        self.assertEqual(result['first']['n'], 2)
        for key in ('zip', 'directory'):
            self.assertEqual(result[key]['n'], 6)
        self.assertEqual([row['peakRssKiB'] for row in result['processes']], [1000, None])
        for row in result['processes']:
            self.assertEqual(len(row['warmup']), 2)
            self.assertEqual(len(row['measured']), 3)

    def test_excludes_startup_and_slow_warmup_from_totals(self):
        script = 'import sys; sys.stdin.read()'
        with patch('benchmark.request', side_effect=[100, 50, 20, 2, 4, 80, 30, 10, 3, 1]):
            result = measure('.', [sys.executable, '-c', script],
                             [('scorm12-linked-asset/zip/v4', b'1\n', b'ok')], 2, 2, 2)
        self.assertEqual(result['first'], metric([100, 80]))
        self.assertEqual(result['zip'], metric([2, 4, 3, 1]))
        self.assertEqual(result['processes'][0]['warmup'][0]['zip'], metric([50]))

    def test_linux_peak_rss_is_optional(self):
        with patch('benchmark.Path.read_text', return_value='VmRSS: 12 kB\nVmHWM: 123 kB\n'):
            self.assertEqual(peak_rss(42), 123)
        with patch('benchmark.Path.read_text', side_effect=FileNotFoundError):
            self.assertIsNone(peak_rss(42))

    def test_warmup_mismatch_stops_the_run(self):
        script = "import sys; print('ok', flush=True); print('bad', flush=True); sys.stdin.read()"
        with self.assertRaisesRegex(ValueError, 'protocol 4'):
            measure('.', [sys.executable, '-c', script],
                    [('scorm12-linked-asset/zip/v4', b'1\n', b'ok')], 1, 1, 1)

    def test_newest_matching_baseline_per_runtime_and_warning_thresholds(self):
        from benchmark import regressions

        def report(ms, cpu='a'):
            row = {'runtime': '17', 'first': metric([ms]), 'zip': metric([ms]),
                   'directory': metric([0.03]), '100MiB': metric([ms])}
            return dict(host=[cpu], rounds=5, forks=3, warmups=15, workload='a', results={'Java': row})

        current = report(1.2)
        current['results']['Java']['directory'] = metric([0.05])
        history = [report(0.4, 'b'), report(1), report(3)]
        warnings = list(regressions(current, history))
        self.assertEqual(len(warnings), 3)
        self.assertIn('100MiB', warnings[-1])
        self.assertEqual(list(regressions(report(1.19), history)), [])
        self.assertEqual(list(regressions(report(2, 'c'), history)), [])
        self.assertEqual(list(regressions(current, [])), [])

    def test_size_samples_verify_bytes_and_exclude_first_pass(self):
        script = 'import sys; sys.stdin.read()'
        batch = [('scorm12-linked-asset/zip/v4', b'1\n', b'ok')]
        sizes = [('asset/1MiB/v4', b'2\n', b'ok')]
        with patch('benchmark.request', side_effect=[11, 8, 3, 2, 90, 4, 6]):
            result = measure('.', [sys.executable, '-c', script], batch, 2, 1, 1, sizes)
        self.assertEqual(result['1MiB'], metric([4, 6]))
        self.assertEqual(result['zip'], metric([3, 2]))
        script = "import sys;\nfor line in sys.stdin: print('ok' if line.strip() == '1' else 'wrong', flush=True)"
        with self.assertRaisesRegex(ValueError, 'asset/1MiB'):
            measure('.', [sys.executable, '-c', script], batch, 2, 1, 1, sizes)
