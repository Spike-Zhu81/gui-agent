"""Offline grounding evaluation. Never executes actions on a live computer."""
import argparse
import json
import time
from collections import defaultdict
from pathlib import Path
import torch
from common import MODEL, REVISION, PROMPT, load_rows, load_model, encode, to_gpu, parse_point, parse_compat_point, hit, sha


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--data', type=Path, default=Path('data/val.jsonl'))
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--adapter', type=Path)
    p.add_argument('--limit', type=int, default=0)
    p.add_argument('--max-pixels', type=int, default=262144)
    p.add_argument('--parser', choices=['strict','compat'],default='strict')
    p.add_argument('--max-new-tokens',type=int,default=32)
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=False)
    rows = load_rows(a.data, a.limit)
    if a.adapter:
        config = json.loads((a.adapter.parent / 'config.json').read_text())
        if (config['model'], config['revision'], config['max_pixels']) != (MODEL, REVISION, a.max_pixels):
            raise ValueError('Adapter/model/preprocessing mismatch')
    model, processor = load_model(a.max_pixels, str(a.adapter) if a.adapter else None)
    model.eval()
    results = []
    torch.cuda.reset_peak_memory_stats()
    with (a.out / 'predictions.jsonl').open('w') as log:
        for i, row in enumerate(rows, 1):
            batch = to_gpu(encode(processor, row, a.data.parent))
            torch.cuda.synchronize(); start = time.monotonic()
            with torch.inference_mode():
                output = model.generate(**batch, max_new_tokens=a.max_new_tokens, do_sample=False, use_cache=True)
            torch.cuda.synchronize()
            elapsed = time.monotonic()-start
            text = processor.decode(output[0, batch['input_ids'].shape[1]:], skip_special_tokens=True)
            point = (parse_point if a.parser=='strict' else parse_compat_point)(text)
            result = {'id': row['id'], 'image': row['image'], 'group': row['group'], 'instruction': row['instruction'],
                      'bbox': row['bbox'], 'raw': text, 'point': point, 'valid': point is not None,
                      'hit': hit(point, row['bbox']), 'generation_seconds': elapsed}
            results.append(result)
            log.write(json.dumps(result)+'\n'); log.flush()
            if i % 10 == 0 or i == len(rows):
                print(f'{i}/{len(rows)} hit={sum(r["hit"] for r in results)}/{i}', flush=True)
    per_group = defaultdict(list)
    for r in results: per_group[r['group']].append(r['hit'])
    summary = {'model': MODEL, 'revision': REVISION, 'adapter': str(a.adapter) if a.adapter else None,
               'data': str(a.data), 'data_sha256': sha(a.data), 'limit': a.limit,
               'prompt': PROMPT, 'max_pixels': a.max_pixels, 'max_new_tokens': a.max_new_tokens, 'do_sample': False,
               'parser':a.parser, 'parser_version':2,
               'count': len(results), 'hits': sum(r['hit'] for r in results),
               'accuracy': sum(r['hit'] for r in results)/len(results),
               'valid_format_rate': sum(r['valid'] for r in results)/len(results),
               'mean_generation_seconds': sum(r['generation_seconds'] for r in results)/len(results),
               'peak_allocated_gib': torch.cuda.max_memory_allocated()/2**30,
               'per_group': {g: {'count':len(v),'accuracy':sum(v)/len(v)} for g,v in per_group.items()},
               'note': 'Offline point-in-box accuracy on our grouped split; not online task success, not an official benchmark score. Caption noise and pretraining exposure remain possible.'}
    (a.out / 'summary.json').write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2), flush=True)


if __name__ == '__main__':
    main()
