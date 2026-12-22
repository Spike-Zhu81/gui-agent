import json
import tempfile
import unittest
from pathlib import Path
from PIL import Image
from build_correction_replay import unique_misses

class CorrectionIntegrity(unittest.TestCase):
    def test_repeat_no_progress_is_not_multiple_examples(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            for step in (1,2,3):Image.new('RGB',(20,20),'white').save(root/f'{step:02d}.png')
            def row(step,point):return {'step':step,'instruction':'Name input field','reference':{'bbox':[.2,.2,.4,.4]},'prediction':{'point':point}}
            rows=[row(1,[900,900]),row(2,[900,900]),row(3,[300,300])]
            (root/'actions.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows))
            failures=unique_misses([root])
            self.assertEqual(len(failures),1)
            self.assertEqual(failures[0][3]['step'],1)

    def test_frozen_split_and_replay_budget(self):
        root=Path('data');folder=root/'correction-v1'
        if not (root/'correction-mixed.jsonl').exists():self.skipTest('Replay not built yet')
        def read(p):return [json.loads(x) for x in p.read_text().splitlines()]
        control=read(root/'correction-control.jsonl');mixed=read(root/'correction-mixed.jsonl')
        failures=read(root/'correction-failures.jsonl');dev=read(folder/'dev-expanded.jsonl')
        original={r['id']:r for r in read(root/'train-clean.jsonl')}
        self.assertEqual(len(control),200);self.assertEqual(len(mixed),200)
        self.assertEqual(control[:100],mixed[:100])
        self.assertTrue(all(r==original[r['id']] for r in control))
        self.assertTrue(all(r in failures for r in mixed[100:]))
        self.assertFalse({r['image_sha256'] for r in mixed}&{r['image_sha256'] for r in dev})
        self.assertTrue(all('reordered' not in r['source_run'] for r in failures))

if __name__=='__main__':unittest.main()
