"""Find ambiguous exact instructions in training only; do not silently relabel."""
import argparse
import json
from pathlib import Path
from common import load_rows


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--data',type=Path,default=Path('data/train.jsonl'))
    p.add_argument('--out',type=Path,default=Path('outputs/data-audit.json'))
    a=p.parse_args()
    rows=load_rows(a.data)
    mapping={}
    for r in rows:
        key=(r['image_sha256'],r['instruction'])
        entry=mapping.setdefault(key,{'image':r['image'],'instruction':r['instruction'],'boxes':set()})
        entry['boxes'].add(tuple(r['bbox']))
    conflicts=[{'image':v['image'],'instruction':v['instruction'],'distinct_boxes':len(v['boxes']),
                'boxes':sorted(v['boxes'])} for v in mapping.values() if len(v['boxes'])>1]
    report={'source':str(a.data),'rows':len(rows),'unique_images':len({r['image_sha256'] for r in rows}),
            'conflicting_instruction_group_count':len(conflicts),'conflicting_instruction_groups':conflicts,
            'note':'Multiple boxes may be valid alternatives or annotation errors; manual review needed. No rows removed.'}
    a.out.parent.mkdir(parents=True,exist_ok=True)
    a.out.write_text(json.dumps(report,indent=2))
    print(f'{len(rows)} rows; {len(conflicts)} ambiguous instruction groups')


if __name__=='__main__':main()
