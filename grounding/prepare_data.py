"""Pin public data, split by application family, export deduplicated screenshots."""
import argparse
import hashlib
import json
import random
from collections import Counter
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from huggingface_hub import hf_hub_download
from PIL import Image

REPO = 'showlab/ShowUI-desktop'
REVISION = '0d190dfee8ca2cb24f1a7157f8bdde52845d5348'


def family(path):
    app = path.split('/')[0]
    # Keep obvious cross-platform equivalents together as well.
    return {'linux_files': 'files', 'windows_files': 'files', 'finder': 'files',
            'linux_settings': 'settings', 'windows_settings': 'settings',
            'system_preferences': 'settings', 'windows_calendar': 'calendar',
            'windows_store': 'app_store', 'linux_todo': 'reminder',
            'outlook': 'mail'}.get(app, app)


def write_jsonl(path, rows):
    path.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--out', type=Path, default=Path('data'))
    a = p.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    meta = Path(hf_hub_download(REPO, 'metadata/hf_train.json', repo_type='dataset', revision=REVISION))
    raw = json.loads(meta.read_text())
    groups = sorted({family(r['img_url']) for r in raw})
    random.Random(20261105).shuffle(groups)
    n = max(3, len(groups) // 6)
    split_groups = {'test': groups[:n], 'val': groups[n:2*n], 'train': groups[2*n:]}
    lookup = {g: s for s, gs in split_groups.items() for g in gs}

    def download(row):
        rel = 'images/' + row['img_url']
        src = Path(hf_hub_download(REPO, rel, repo_type='dataset', revision=REVISION))
        dst = a.out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        with Image.open(dst) as im:
            im = im.convert('RGB')
            pixel_hash = hashlib.sha256(str(im.size).encode() + im.tobytes()).hexdigest()
            size = list(im.size)
        return row, rel, pixel_hash, size

    splits = {s: [] for s in split_groups}
    hash_splits, rejects, seen = {}, [], set()
    images = []
    for row, rel, digest, size in ThreadPoolExecutor(max_workers=4).map(download, raw):
        group = family(row['img_url'])
        split = lookup[group]
        if digest in hash_splits and hash_splits[digest] != split:
            raise ValueError('Identical screenshot crosses splits: ' + rel)
        hash_splits[digest] = split
        images.append({'image': rel, 'sha256_pixels': digest, 'size': size, 'group': group, 'split': split})
        for i, item in enumerate(row['element']):
            bbox = item['bbox']
            instruction = item['instruction'].strip()
            if not instruction or len(bbox) != 4 or not (0 <= bbox[0] < bbox[2] <= 1 and 0 <= bbox[1] < bbox[3] <= 1):
                rejects.append({'image': rel, 'index': i, 'reason': 'invalid_instruction_or_bbox'})
                continue
            key = (digest, instruction, tuple(bbox))
            if key in seen:
                continue
            seen.add(key)
            # The target is derived from the reference box; never inserted into the user prompt.
            point = [round((bbox[0] + bbox[2]) * 500), round((bbox[1] + bbox[3]) * 500)]
            splits[split].append({'id': f"{row['img_url']}:{i}", 'image': rel, 'group': group,
                                  'instruction': instruction, 'bbox': bbox, 'target': point,
                                  'image_sha256': digest})
    for split, rows in splits.items():
        random.Random(42).shuffle(rows)
        write_jsonl(a.out / f'{split}.jsonl', rows)
    write_jsonl(a.out / 'images.jsonl', images)
    write_jsonl(a.out / 'rejected.jsonl', rejects)
    manifest = {'source': REPO, 'revision': REVISION, 'metadata_sha256': hashlib.sha256(meta.read_bytes()).hexdigest(),
                'split_seed': 20261105, 'groups': split_groups,
                'counts': {s: len(r) for s, r in splits.items()},
                'unique_screenshots': len(hash_splits), 'rejected': len(rejects),
                'split_hashes': {s: hashlib.sha256((a.out / f'{s}.jsonl').read_bytes()).hexdigest() for s in splits},
                'notes': ['Custom application-family split of the upstream TRAIN split; not official benchmark scores.',
                          'Upstream instructions include generated captions and may be noisy.',
                          'Exact-image leakage checked. Similarity and base-model pretraining exposure are not ruled out.',
                          'Dataset card does not declare a dataset license. Do not redistribute images; retain source attribution.']}
    (a.out / 'manifest.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    print(json.dumps(manifest, indent=2), flush=True)


if __name__ == '__main__':
    main()
