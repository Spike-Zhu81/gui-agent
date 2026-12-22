"""Conservative train-only ablation: exclude conflicting exact screenshot/instruction pairs."""
import json
from collections import defaultdict
from pathlib import Path
from common import load_rows, sha
from prepare_data import write_jsonl


def main():
    src=Path('data/train.jsonl'); rows=load_rows(src)
    boxes=defaultdict(set)
    for r in rows: boxes[(r['image_sha256'],r['instruction'])].add(tuple(r['bbox']))
    conflicts={k for k,v in boxes.items() if len(v)>1}
    kept=[r for r in rows if (r['image_sha256'],r['instruction']) not in conflicts]
    removed=[r for r in rows if (r['image_sha256'],r['instruction']) in conflicts]
    dst=Path('data/train-clean.jsonl');write_jsonl(dst,kept)
    write_jsonl(Path('data/train-clean-excluded.jsonl'),removed)
    report={'input':str(src),'input_sha256':sha(src),'output':str(dst),'output_sha256':sha(dst),
            'original_rows':len(rows),'kept_rows':len(kept),'excluded_rows':len(removed),
            'conflicting_groups':len(conflicts),'policy':'Exclude all rows where identical image pixels and exact instruction have more than one distinct bbox.',
            'notes':['Conservative ambiguity filter, not proof that excluded annotations are wrong.',
                     'No validation/test changes. No correction using predictions or held-out labels.',
                     'Exploratory equal-budget ablation; one seed cannot establish a general cleaning benefit.']}
    Path('data/cleaning-manifest.json').write_text(json.dumps(report,indent=2))
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
