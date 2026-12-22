"""Export only train-layout rollout misses and freeze equal-budget continuation datasets."""
import argparse
import hashlib
import json
import random
import shutil
from pathlib import Path
from PIL import Image
from common import hit,sha

def unique_misses(runs):
    seen=set();out=[]
    for folder in runs:
        for line in (folder/'actions.jsonl').read_text(encoding='utf-8').splitlines():
            record=json.loads(line);ref=record['reference']
            if hit(record['prediction'].get('point'),ref['bbox']):continue
            screenshot=folder/f'{record["step"]:02d}.png'
            with Image.open(screenshot) as im:
                digest=hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
            key=(digest,record['instruction'])
            if key in seen:continue
            seen.add(key);out.append((folder,screenshot,digest,record))
    return out

def main():
    p=argparse.ArgumentParser();p.add_argument('--browser-root',type=Path,required=True)
    p.add_argument('--data',type=Path,default=Path('data'));a=p.parse_args()
    root=a.data/'correction-v1';out=root/'replay-expanded'
    layouts=('stacked','offset')
    runs=sorted(f for f in a.browser_root.glob('correction-v1-baseline-*') if f.is_dir() and any(f.name.startswith('correction-v1-baseline-'+layout+'-') for layout in layouts))
    if not all((f/'result.json').exists() for f in runs):raise ValueError('Unfinished training rollout')
    if out.exists() and any(out.iterdir()):raise FileExistsError(out)
    out.mkdir(exist_ok=True)
    failures=[]
    for folder,screenshot,digest,r in unique_misses(runs):
        image=f'correction-v1/replay-expanded/{len(failures):03d}.png'
        shutil.copy2(screenshot,a.data/image)
        failures.append({'id':f'rollout:{folder.name}:{r["step"]}','image':image,'image_sha256':digest,
          'instruction':r['instruction'],'bbox':r['reference']['bbox'],'target':r['reference']['target'],
          'group':'correction_'+next(x for x in layouts if x in folder.name),
          'source_run':folder.name,'prediction_before':r['prediction'],'label_source':'DOM center with visibility and hit-test verification'})
    if not failures:raise RuntimeError('No training failures; do not fabricate corrections')
    original=[json.loads(x) for x in (a.data/'train-clean.jsonl').read_text().splitlines()]
    rng=random.Random(73);rng.shuffle(original)
    control=original[:200];correction=original[:100]+[dict(rng.choice(failures)) for _ in range(100)]
    dev=[json.loads(x) for x in (root/'dev-expanded.jsonl').read_text().splitlines()]
    assert not ({r['image_sha256'] for r in failures}&{r['image_sha256'] for r in dev})
    assert not ({r['id'] for r in failures}&{r['id'] for r in dev})
    for name,rows in [('correction-control',control),('correction-mixed',correction),('correction-failures',failures)]:
        (a.data/f'{name}.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows),encoding='utf-8')
    manifest={'unique_failures':len(failures),'control_presentations':200,'correction_presentations':200,
       'original_shared':100,'correction_presentations_in_mixed':100,
       'train_runs':[f.name for f in runs],
       'dev_sha256':sha(root/'dev-expanded.jsonl'),
       'control_sha256':sha(a.data/'correction-control.jsonl'),'mixed_sha256':sha(a.data/'correction-mixed.jsonl'),
       'note':'Repeated failure sampling is intentional. This is one-round supervised error replay, not full DAgger or RL.'}
    (root/'replay-expanded-manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps(manifest,indent=2))

if __name__=='__main__':main()
