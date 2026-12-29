"""CPU-only tests for the locator coordinate frame and tokenizer alignment."""
from pathlib import Path
import unittest

if __package__:
    from .confidence import align
    from .grounder import adapter_path, window, remap
else:
    from confidence import align
    from grounder import adapter_path, window, remap


class VisualWorkerTests(unittest.TestCase):
    def test_crop_edges_and_anchor(self):
        size = (980, 824)
        self.assertEqual(window(size, [0, 0]), (0, 0, 327, 275))
        self.assertEqual(window(size, [1000, 1000]), (653, 549, 980, 824))
        self.assertEqual(window(size, [500, 500]), (326, 206, 653, 481))
        self.assertEqual(window((1400, 824), [1000, 0]), (933, 0, 1400, 275))
        for invalid in (None, [0, -1], [1001, 500], [True, 200], [12]):
            with self.assertRaises(ValueError):
                window(size, invalid)

    def test_normalized_coordinate_mapping(self):
        rect = (200, 100, 500, 300)
        self.assertEqual(remap((900, 600), rect, [500, 250]), [350000 / 900, 250.0])
        self.assertIsNone(remap((900, 600), rect, None))

    def test_peft_directory_precedence(self):
        self.assertEqual(adapter_path({"GUI_AGENT_EXPERIMENT": "trial"}),
                         Path("trial/frozen/adapter").resolve())
        self.assertEqual(adapter_path({"GUI_AGENT_EXPERIMENT": "trial", "GUI_AGENT_ADAPTER": "my model"}),
                         Path("my model").resolve())

    def test_alignment_ignores_punctuation_and_rejects_merged_digits(self):
        class Tokens:
            def decode(self, ids, **kwargs):
                return ids[0]

        self.assertEqual(align("[4,12]", list("[4,12]"), Tokens()),
                         [(1, "x", 4), (3, "y", 1), (4, "y", 2)])
        self.assertIsNone(align("[4,12]", ["[", "4", ",", "12", "]"], Tokens()))
        self.assertIsNone(align("[4,1200]", list("[4,1200]"), Tokens()))


if __name__ == "__main__":
    unittest.main()
