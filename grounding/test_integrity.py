"""Tests protect against leakage and inflated coordinate metrics."""
import json
import tempfile
import unittest
from pathlib import Path
from common import parse_point, hit, parse_compat_point
from prepare_data import family
from compare import summarize


class Integrity(unittest.TestCase):
    def test_compatibility_score_is_not_mislabeled_strict_json(self):
        row={'raw':'{"bbox_2d":[100,200,300,400]}','valid':True,'hit':True,
             'bbox':[.1,.2,.3,.4],'group':'example'}
        result=summarize([row])
        self.assertEqual(result['hits'],1)
        self.assertEqual(result['strict_hits'],0)
        self.assertEqual(result['parseable_count'],1)
        self.assertEqual(result['valid_format_count'],0)

    def test_compatibility_parser_does_not_guess_invalid_boxes(self):
        self.assertEqual(parse_compat_point('[100,200,300,400]'),[200,300])
        self.assertEqual(parse_compat_point('```json\n[{"bbox_2d":[100,200,300,400],"label":"Name"}]\n```'),[200,300])
        self.assertIsNone(parse_compat_point('[{"bbox_2d":[300,200,100,400]}]'))
        self.assertIsNone(parse_compat_point('[{"bbox_2d":[-1,200,100,400]}]'))
        self.assertIsNone(parse_compat_point('[{"x":100,"y":200},{"x":300,"y":400}]'))

    def test_bad_predictions_count_as_misses(self):
        for text in ('[true, 2]', '[1001, 500]', '[NaN, 1]', 'click [500, 500]', '{"x":500,"y":500}'):
            self.assertIsNone(parse_point(text))
            self.assertFalse(hit(parse_point(text), [0, 0, 1, 1]))

    def test_normalization_and_box_edges(self):
        self.assertTrue(hit(parse_point('[250, 500]'), [0.25, 0.4, 0.3, 0.6]))
        self.assertFalse(hit(parse_point('[500, 500]'), [0.25, 0.4, 0.3, 0.6]))

    def test_related_apps_group_together(self):
        self.assertEqual(family('windows_files/a.png'), family('finder/b.png'))
        self.assertEqual(family('windows_settings/a.png'), family('linux_settings/b.png'))

    def test_exported_splits_are_disjoint(self):
        root = Path('data')
        if not (root/'manifest.json').exists():
            self.skipTest('prepare_data.py has not run')
        seen_ids, seen_images, seen_groups = set(), set(), set()
        for split in ('train', 'val', 'test'):
            rows = [json.loads(s) for s in (root/f'{split}.jsonl').read_text().splitlines()]
            ids = {r['id'] for r in rows}; images = {r['image_sha256'] for r in rows}; groups = {r['group'] for r in rows}
            self.assertFalse(seen_ids & ids); self.assertFalse(seen_images & images); self.assertFalse(seen_groups & groups)
            seen_ids |= ids; seen_images |= images; seen_groups |= groups

    def test_clean_training_is_only_a_subset(self):
        root=Path('data')
        if not (root/'train-clean.jsonl').exists():self.skipTest('clean_data.py not run')
        original={json.loads(x)['id']:json.loads(x) for x in (root/'train.jsonl').read_text().splitlines()}
        clean=[json.loads(x) for x in (root/'train-clean.jsonl').read_text().splitlines()]
        self.assertTrue(clean)
        self.assertTrue(all(r==original[r['id']] for r in clean))


if __name__ == '__main__':
    unittest.main()
