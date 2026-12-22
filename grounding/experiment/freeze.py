"""Select once from public validation and local dev only; never opens test data."""
import json,shutil,time
from pathlib import Path
from common import sha,load_rows,parse_point,parse_compat_point,hit
RUN=Path(__file__).resolve().parent.parent;ROOT=RUN.parent.parent

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def strict(raw):
 p=parse_point(raw);return p is not None and all(type(x)is int for x in p)
def main():
 plan=read(RUN/'plan.json');audit=read(RUN/'audit/data.json')
 for name,digest in read(RUN/'audit/source_hashes.json').items():assert sha(RUN/name)==digest,name
 ta=read(RUN/'audit/training_completed.json');assert ta['each_sample_once'] and ta['unique_samples']==5738
 assert ta['adapter_sha256']==sha(RUN/'train/adapter/adapter_model.safetensors')
 candidates=[];evaluations={}
 for priority,candidate in enumerate(plan['model_ids']):
  results={}
  for split,n in plan['validation_counts'].items():
   folder=RUN/'validation'/f'{candidate}-{split}';summary=read(folder/'summary.json');rows=load_rows(folder/'predictions.jsonl');reference=load_rows(RUN/audit['files'][split]['path'])
   assert summary['completed'] and len(rows)==summary['count']==n
   assert summary['protocol']==plan['evaluation']
   assert summary['data_sha256']==audit['files'][split]['sha256'] and summary['predictions_sha256']==sha(folder/'predictions.jsonl')
   for r,ref in zip(rows,reference):
    assert r['id']==ref['id'] and r['bbox']==ref['bbox'] and r['canonical_image_sha256']==ref['canonical_image_sha256']
    assert r['point']==parse_compat_point(r['raw']) and r['hit']==hit(r['point'],r['bbox']) and r['strict_format_valid']==strict(r['raw'])
   assert sum(x['hit'] for x in rows)==summary['hits'] and sum(x['strict_format_valid'] for x in rows)==summary['strict_format_count']
   results[split]=summary;evaluations[f'{candidate}-{split}']={'summary_sha256':sha(folder/'summary.json'),'predictions_sha256':sha(folder/'predictions.jsonl')}
  candidates.append({'candidate':candidate,'priority':priority,'count':692,'hits':sum(s['hits'] for s in results.values()),'hit_rate':sum(s['hits'] for s in results.values())/692,'strict_format_count':sum(s['strict_format_count'] for s in results.values()),'public_hits':results['public']['hits'],'dev_hits':results['dev']['hits'],'results':results})
 browser=read(RUN/'browser/summary.json');assert browser['completed'] and browser['count']==32 and browser['model']['max_pixels']==524288 and browser['model']['max_new_tokens']==128 and browser['model']['adapter_sha256']==ta['adapter_sha256']
 candidates.sort(key=lambda r:(-r['hits'],-r['public_hits'],-r['strict_format_count'],r['priority']))
 winner=candidates[0]['candidate'];dest=RUN/'frozen';dest.mkdir(exist_ok=False)
 adapter_hash=None
 if winner!='base':
  source=ROOT/plan['model_ids'][winner];adapter_hash=sha(source/'adapter_model.safetensors')
  assert adapter_hash==candidates[0]['results']['public']['adapter_sha256']==candidates[0]['results']['dev']['adapter_sha256']
  shutil.copytree(source,dest/'adapter');shutil.copy2(source.parent/'config.json',dest/'config.json')
 manifest={'frozen_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'winner':winner,'model':plan['model'],'revision':plan['revision'],'adapter_sha256':adapter_hash,'selection_rule':plan['selection'],'ranked_candidates':candidates,'evaluation_protocol':plan['evaluation'],'plan_sha256':sha(RUN/'plan.json'),'source_manifest_sha256':sha(RUN/'audit/source_hashes.json'),'validation_artifacts':evaluations,'browser_summary_sha256':sha(RUN/'browser/summary.json'),'browser_used_in_selection':False,'test_policy':plan['test_policy'],'test_data_opened_by_selection':False}
 (dest/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8');(dest/'manifest.sha256').write_text(sha(dest/'manifest.json')+'\n')
 print(json.dumps({'winner':winner,'ranking':[{k:r[k] for k in ('candidate','hits','count','public_hits','dev_hits')} for r in candidates],'manifest_sha256':sha(dest/'manifest.json')},indent=2))
if __name__=='__main__':main()
