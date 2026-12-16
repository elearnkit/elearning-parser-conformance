import unittest

from publish_performance import update, validate_host


class PublicationTests(unittest.TestCase):
    data = dict(host=['Linux', 'x86', 'CPU'], packages=3, rounds=2, forks=1, warmups=1,
                workload='a' * 64, warnings=['slower'],
                results={'Java': dict(revision='f' * 40, runtime='17', zip=dict(medianMs=1.5))})

    def test_first_publication_and_late_jobs(self):
        first = update(None, self.data, '10', '2026-12-16T00:00:00Z')
        self.assertEqual(first['warnings'], ['slower'])
        self.assertEqual(first['history'][0]['results']['Java']['ms'], 1.5)
        for run in ('9', '10'):
            self.assertIsNone(update(first, self.data, run, '2026-12-16T00:00:01Z'))

    def test_platform_isolation(self):
        apple = dict(host=['Darwin', 'arm64', 'Apple M2'])
        validate_host(apple, ('Darwin', 'arm64'))
        with self.assertRaises(ValueError):
            validate_host(apple, ('Linux', 'x86_64'))

    def test_retention(self):
        report = None
        for run in range(92):
            report = update(report, self.data, str(run), '2026-12-16T00:00:00Z')
        self.assertEqual([row['run'] for row in report['history']], list(map(str, range(2, 92))))
