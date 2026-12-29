import unittest

if __package__:
    from .score_zoom import CUTOFF, HERE, Trial, policies, read_trials, replay
else:
    from score_zoom import CUTOFF, HERE, Trial, policies, read_trials, replay


class ZoomTests(unittest.TestCase):
    def test_development_cutoff(self):
        rows = read_trials(HERE / "development.csv")
        scores = [r.p_min for r in rows]
        a, b = sorted(scores)[15:17]
        self.assertEqual((a+b)/2, CUTOFF)
        self.assertEqual(replay(rows, policies(scores)["fixed"]), (16, 10, 0, 56))

    def test_validation_metrics(self):
        rows = read_trials(HERE / "validation.csv")
        self.assertEqual((len(rows), len({r.screen for r in rows})), (628, 10))
        results = {key: replay(rows, selected)
                   for key, selected in policies([r.p_min for r in rows]).items()}
        self.assertEqual(results, {
            "first": (0, 0, 0, 291),
            "lowest_25pct": (157, 25, 11, 305),
            "fixed": (203, 29, 14, 306),
            "all_valid": (624, 63, 43, 311),
        })

    def test_invalid_points_and_inclusive_threshold(self):
        trials = [Trial(1, None, 0, None), Trial(2, CUTOFF, 1, None),
                  Trial(2, CUTOFF + 0.001, 0, 1)]
        chosen = policies([r.p_min for r in trials])["fixed"]
        self.assertEqual(chosen, {1})
        self.assertEqual(replay(trials, chosen), (1, 0, 0, 1))
        with self.assertRaises(ValueError):
            replay(trials, {0})


if __name__ == "__main__":
    unittest.main()
