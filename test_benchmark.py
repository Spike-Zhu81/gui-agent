import json
import tempfile
import unittest
from pathlib import Path

from benchmark import make_case, summarize, run_suite


class BenchmarkTest(unittest.TestCase):
    def test_cases_reproduce_and_vary(self):
        cases = [make_case(42 + i) for i in range(20)]
        self.assertEqual(cases, [make_case(42 + i) for i in range(20)])
        self.assertEqual(len({json.dumps(c, sort_keys=True) for c in cases}), 20)
        for c in cases:
            self.assertTrue(480 <= c['width'] <= 720)
            self.assertTrue(0 <= c['x_ratio'] <= 1)
            self.assertTrue(0 <= c['y_ratio'] <= 1)
            self.assertTrue(160 <= c['input_top'] <= 190)
            self.assertTrue(0 <= c['button_ratio'] <= 1)

    def test_failures_and_errors_are_not_dropped(self):
        rows = [
            {'status': 'success', 'steps': 2, 'task_seconds': 10},
            {'status': 'failed', 'steps': 6, 'task_seconds': 30},
            {'status': 'error', 'steps': 1, 'task_seconds': 5},
        ]
        s = summarize(rows, 20)
        self.assertEqual(s['attempted'], 3)
        self.assertEqual(s['not_attempted'], 17)
        self.assertAlmostEqual(s['success_rate_attempted'], 1 / 3)
        self.assertEqual(s['mean_steps_successful'], 2)
        self.assertEqual(s['mean_task_seconds_attempted'], 15)
        self.assertFalse(s['completed'])

    def test_no_results_is_not_zero_percent(self):
        s = summarize([], 20)
        self.assertIsNone(s['success_rate_attempted'])
        self.assertIsNone(s['mean_steps_successful'])

    def test_completed_evaluation_does_not_mean_all_tasks_succeeded(self):
        s = summarize([{'status': 'failed', 'steps': 6, 'task_seconds': 20}], 1)
        self.assertTrue(s['completed'])
        self.assertEqual(s['success_rate_attempted'], 0)
        self.assertIsNone(s['mean_steps_successful'])

    def test_startup_error_has_no_task_time_but_counts_in_success_rate(self):
        s = summarize([{'status': 'error', 'steps': 0, 'task_seconds': None}], 20)
        self.assertEqual(s['success_rate_attempted'], 0)
        self.assertIsNone(s['mean_task_seconds_attempted'])
        self.assertEqual(s['timed_attempts'], 0)

    def test_batch_continues_after_task_failure_and_writes_reports(self):
        calls = []
        def runner(**kwargs):
            calls.append(kwargs)
            self.assertFalse(kwargs['pause'])
            self.assertTrue(kwargs['page_path'].exists())
            return {'status': 'failed' if len(calls) == 1 else 'success',
                    'success': len(calls) != 1, 'steps': 2, 'task_seconds': 3.0}
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            summary = run_suite(folder, 3, 42, 6, runner=runner)
            self.assertEqual(summary['successes'], 2)
            self.assertTrue(summary['completed'])
            self.assertEqual([p['page_path'].parent.name for p in calls],
                             ['trial-001', 'trial-002', 'trial-003'])
            self.assertEqual(len((folder / 'results.csv').read_text(encoding='utf-8-sig').splitlines()), 4)
            saved = json.loads((folder / 'summary.json').read_text())
            self.assertEqual(saved['attempted'], 3)
            self.assertTrue((folder / 'report.md').exists())

    def test_error_stops_suite_and_keeps_partial_results(self):
        def runner(**kwargs):
            return {'status': 'error', 'success': False, 'steps': 0,
                    'task_seconds': None, 'error': 'Ollama unavailable'}
        with tempfile.TemporaryDirectory() as tmp:
            s = run_suite(Path(tmp), 20, 42, 6, runner=runner)
            self.assertEqual(s['attempted'], 1)
            self.assertEqual(s['errors'], 1)
            self.assertEqual(s['not_attempted'], 19)
            self.assertFalse(s['completed'])

    def test_interrupt_does_not_claim_full_evaluation(self):
        def runner(**kwargs):
            raise KeyboardInterrupt
        with tempfile.TemporaryDirectory() as tmp:
            s = run_suite(Path(tmp), 20, 42, 6, runner=runner)
            self.assertEqual(s['interrupted'], 1)
            self.assertEqual(s['attempted'], 1)
            self.assertFalse(s['completed'])


if __name__ == '__main__':
    unittest.main()
