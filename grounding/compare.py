"""Paired comparison, with output-format diagnostic kept separate from primary metric."""
import argparse
import json
import re
from collections import defaultdict
from pathlib import Path
from common import parse_point, hit


def diagnostic_point(text):
    cleaned = re.sub(r'^```(?:json)?\s*|\s*```$', '', text.strip())
    try:
        value = json.loads(cleaned)
    except ValueError:
        return None
    if isinstance(value, list) and len(value) == 1 and isinstance(value[0], dict):
        value = value[0]
    if isinstance(value, dict) and set(value) == {'x','y'}:
        value = [value['x'],value['y']]
    return parse_point(json.dumps(value))


def summarize(rows):
    valid = sum(r['valid'] for r in rows)
    hits = sum(r['hit'] for r in rows)
    strict_points=[parse_point(r['raw']) for r in rows]
    strict_valid=sum(p is not None for p in strict_points)
    strict_hits=sum(hit(p,r['bbox']) for p,r in zip(strict_points,rows))
    diagnostic = [diagnostic_point(r['raw']) for r in rows]
    groups = defaultdict(list)
    for r in rows: groups[r['group']].append(r['hit'])
    return {'count':len(rows),'hits':hits,'accuracy':hits/len(rows),'parseable_count':valid,'parseable_rate':valid/len(rows),
            'strict_hits':strict_hits,'strict_accuracy':strict_hits/len(rows),
            'valid_format_count':strict_valid,'valid_format_rate':strict_valid/len(rows),
            'accuracy_conditional_on_valid_format':strict_hits/strict_valid if strict_valid else None,
            'diagnostic_hits_accepting_json_fences_or_xy_objects':sum(hit(p,r['bbox']) for p,r in zip(diagnostic,rows)),
            'per_group':{g:{'count':len(v),'hits':sum(v)} for g,v in groups.items()}}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('before',type=Path);p.add_argument('after',type=Path);p.add_argument('--out',type=Path,required=True)
    a=p.parse_args()
    runs=[]; summaries=[]
    for path in (a.before,a.after):
        runs.append([json.loads(x) for x in (path/'predictions.jsonl').read_text().splitlines()])
        summaries.append(json.loads((path/'summary.json').read_text()))
    for key in ('model','revision','data_sha256','limit','prompt','max_pixels','max_new_tokens','do_sample'):
        if summaries[0][key]!=summaries[1][key]: raise ValueError('Unmatched comparison: '+key)
    if summaries[0].get('parser','strict')!=summaries[1].get('parser','strict'):
        raise ValueError('Unmatched parsers')
    if summaries[0].get('parser','strict')=='compat' and summaries[0].get('parser_version')!=summaries[1].get('parser_version'):
        raise ValueError('Unmatched compatibility parser versions')
    before,after=runs
    if [r['id'] for r in before]!=[r['id'] for r in after]:raise ValueError('Different evaluated examples')
    paired={'fixed':sum(not b['hit'] and t['hit'] for b,t in zip(before,after)),
            'regressed':sum(b['hit'] and not t['hit'] for b,t in zip(before,after)),
            'both_correct':sum(b['hit'] and t['hit'] for b,t in zip(before,after)),
            'both_wrong':sum(not b['hit'] and not t['hit'] for b,t in zip(before,after))}
    common_valid = [(b,t) for b,t in zip(before,after) if parse_point(b['raw']) is not None and parse_point(t['raw']) is not None]
    paired['both_format_valid_subset'] = {'count':len(common_valid),
                                         'before_hits':sum(b['hit'] for b,t in common_valid),
                                         'after_hits':sum(t['hit'] for b,t in common_valid)}
    common_parsed=[(b,t) for b,t in zip(before,after) if b['valid'] and t['valid']]
    paired['both_parseable_subset']={'count':len(common_parsed),
                                    'before_hits':sum(b['hit'] for b,t in common_parsed),
                                    'after_hits':sum(t['hit'] for b,t in common_parsed)}
    report={'before':summarize(before),'after':summarize(after),'paired':paired,
            'parser':summaries[0].get('parser','strict'),'max_new_tokens':summaries[0]['max_new_tokens'],
            'unique_screenshots':len({r['image'] for r in before}),
            'notes':['Secondary parser was added after inspecting baseline validation errors. Primary strict metric unchanged.',
                     'Instructions sharing screenshots are correlated. Do not treat all rows as independent trials.',
                     'Format compliance improvement does not by itself establish better visual understanding.',
                     'This is a pilot custom split, not a claim of benchmark SOTA or real website task success.']}
    a.out.write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2))


if __name__=='__main__':main()
