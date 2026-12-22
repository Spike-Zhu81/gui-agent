"""Frozen fair evaluation. Test access requires the selection lock and an exclusive run directory."""
import argparse,json,time,math
from pathlib import Path
from common import MODEL,REVISION,PROMPT,load_model,load_rows,encode,to_gpu,parse_point,parse_compat_point,hit,sha
RUN=Path(__file__).resolve().parent.parent;ROOT=RUN.parent.parent

def strict_point(raw):
 p=parse_point(raw)
 return p if p is not None and all(type(x) is int for x in p) else None

def main():
 import torch
 p=argparse.ArgumentParser();p.add_argument('--candidate',required=True);p.add_argument('--split',choices=['public','dev','test'],required=True);a=p.parse_args()
 plan=json.loads((RUN/'plan.json').read_text());audit=json.loads((RUN/'audit/data.json').read_text())
 if a.split=='test':
  lock=json.loads((RUN/'frozen/manifest.json').read_text());assert sha(RUN/'frozen/manifest.json')==(RUN/'frozen/manifest.sha256').read_text().strip()
  assert a.candidate in ('base',lock['winner'])
  adapter=None if a.candidate=='base' else RUN/'frozen/adapter'
  expected_hash=None if adapter is None else lock['adapter_sha256']
  output=RUN/'test'/a.candidate
 else:
  assert not (RUN/'frozen/manifest.json').exists(),'Selection already frozen'
  value=plan['model_ids'][a.candidate];adapter=None if value is None else ROOT/value
  expected_hash=None if adapter is None else (plan['historical_adapter_hashes'].get(a.candidate) or sha(RUN/'train/adapter/adapter_model.safetensors'))
  output=RUN/'validation'/f'{a.candidate}-{a.split}'
 if adapter is not None:assert sha(adapter/'adapter_model.safetensors')==expected_hash
 data=RUN/audit['files'][a.split]['path'];assert sha(data)==audit['files'][a.split]['sha256']
 rr=load_rows(data);assert len(rr)==audit['files'][a.split]['count']
 output.mkdir(parents=True,exist_ok=False)
 started=time.monotonic();torch.cuda.set_per_process_memory_fraction(plan['memory_fraction'])
 model,processor=load_model(plan['max_pixels'],str(adapter) if adapter else None);model.eval();torch.cuda.reset_peak_memory_stats()
 results=[]
 with (output/'predictions.jsonl').open('x',encoding='utf-8') as log:
  for i,row in enumerate(rr,1):
   batch=to_gpu(encode(processor,row,data.parent));torch.cuda.synchronize();t=time.monotonic()
   with torch.inference_mode():out=model.generate(**batch,max_new_tokens=128,do_sample=False,use_cache=True)
   torch.cuda.synchronize();raw=processor.decode(out[0,batch['input_ids'].shape[1]:],skip_special_tokens=True)
   point=parse_compat_point(raw);strict=strict_point(raw)
   result={'index':i,'id':row['id'],'group':row['group'],'image':row['image'],'canonical_image_sha256':row['canonical_image_sha256'],'instruction':row['instruction'],'bbox':row['bbox'],'raw':raw,'point':point,'compatible_valid':point is not None,'strict_format_valid':strict is not None,'strict_hit':hit(strict,row['bbox']),'hit':hit(point,row['bbox']),'generated_tokens':int(out.shape[1]-batch['input_ids'].shape[1]),'generation_seconds':time.monotonic()-t}
   results.append(result);log.write(json.dumps(result,ensure_ascii=False)+'\n');log.flush()
   del out,batch
   if i%25==0 or i==len(rr):
    progress={'candidate':a.candidate,'split':a.split,'completed':i,'total':len(rr),'elapsed_seconds':time.monotonic()-started}
    (output/'progress.json').write_text(json.dumps(progress));print(json.dumps(progress),flush=True)
 summary={'candidate':a.candidate,'split':a.split,'model':MODEL,'revision':REVISION,'adapter_sha256':expected_hash,'data_sha256':sha(data),'prompt_sha256':__import__('hashlib').sha256(PROMPT.encode()).hexdigest(),'protocol':plan['evaluation'],'count':len(results),'strict_format_count':sum(r['strict_format_valid'] for r in results),'strict_format_rate':sum(r['strict_format_valid'] for r in results)/len(results),'compatible_count':sum(r['compatible_valid'] for r in results),'compatible_rate':sum(r['compatible_valid'] for r in results)/len(results),'strict_hits':sum(r['strict_hit'] for r in results),'hits':sum(r['hit'] for r in results),'hit_rate':sum(r['hit'] for r in results)/len(results),'peak_allocated_gib':torch.cuda.max_memory_allocated()/2**30,'peak_reserved_gib':torch.cuda.max_memory_reserved()/2**30,'wall_seconds':time.monotonic()-started,'predictions_sha256':sha(output/'predictions.jsonl'),'completed':True}
 (output/'summary.json').write_text(json.dumps(summary,indent=2));print(json.dumps(summary,indent=2),flush=True)
if __name__=='__main__':main()
