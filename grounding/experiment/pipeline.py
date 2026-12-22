"""Two separate phases: train/validate, then (only with a lock) final test."""
import argparse,json,subprocess,sys,time,shutil,os
from pathlib import Path
from common import sha,load_rows
RUN=Path(__file__).resolve().parent.parent;ROOT=RUN.parent.parent
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def status(stage,state):
 (RUN/'status.json').write_text(json.dumps({'stage':stage,'state':state,'utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())}))
def verify_sources():
 for name,digest in read(RUN/'audit/source_hashes.json').items():assert sha(RUN/name)==digest,name
def run(name,args):
 verify_sources();status(name,'running')
 with (RUN/'logs'/f'{name}.log').open('x',encoding='utf-8') as f:
  p=subprocess.run([sys.executable,'-u',*map(str,args)],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT,env={**os.environ,'HF_HUB_OFFLINE':'1','PYTHONUNBUFFERED':'1'})
 if p.returncode:
  status(name,'failed');raise RuntimeError(f'{name} exit {p.returncode}; inspect its log, no automatic retry')
 status(name,'complete');print(name+' complete',flush=True)
def training_audit():
 rr=load_rows(RUN/'data/train.jsonl');log=load_rows(RUN/'train/train.jsonl');result=read(RUN/'train/result.json');cfg=read(RUN/'train/config.json')
 ids=[i for x in log for i in x['sample_ids']]
 assert len(log)==2869 and ids==[r['id'] for r in rr] and len(set(ids))==5738
 assert result['microbatches']==5738 and result['epochs']==1
 assert cfg['init_adapter'] is None and cfg['vision_encoder_frozen'] and cfg['dtype']=='bfloat16'
 assert cfg['lora_r']==8 and cfg['lora_alpha']==16 and cfg['warmup_steps']==287
 assert abs(max(x['lr'] for x in log)-5e-5)<1e-12 and abs(log[-1]['lr']-5e-6)<1e-12
 (RUN/'audit/training_completed.json').write_text(json.dumps({'steps':2869,'presentations':5738,'unique_samples':5738,'each_sample_once':True,'initialized_from_base':True,'data_sha256':sha(RUN/'data/train.jsonl'),'adapter_sha256':sha(RUN/'train/adapter/adapter_model.safetensors'),'result_sha256':sha(RUN/'train/result.json')},indent=2))
def main():
 p=argparse.ArgumentParser();p.add_argument('phase',choices=['trainval','test']);a=p.parse_args()
 (RUN/'logs').mkdir(exist_ok=True)
 if not __debug__:raise RuntimeError('Run without -O so the integrity checks are enabled')
 if a.phase=='trainval':
  with (RUN/'trainval_started.json').open('x') as f:json.dump({'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())},f)
  hashes={str(x.relative_to(RUN)):sha(x) for x in (RUN/'source').glob('*.py')};hashes['plan.json']=sha(RUN/'plan.json')
  with (RUN/'audit/source_hashes.json').open('x') as f:json.dump(hashes,f,indent=2)
  run('contracts',[RUN/'source/contract_tests.py'])
  run('prepare',[RUN/'source/prepare.py'])
  run('train',[RUN/'source/train_epoch.py','--data',RUN/'data/train.jsonl','--out',RUN/'train','--steps',2869,'--accum',2,'--lr',5e-5,'--seed',109,'--max-pixels',524288,'--memory-fraction',0.5,'--empty-cache-every',1])
  training_audit()
  for candidate in read(RUN/'plan.json')['model_ids']:
   for split in ('public','dev'):run(f'validate-{candidate}-{split}',[RUN/'source/evaluate_final.py','--candidate',candidate,'--split',split])
  status('validation-complete-awaiting-browser-and-freeze','complete')
 else:
  verify_sources();lock=read(RUN/'frozen/manifest.json');assert sha(RUN/'frozen/manifest.json')==(RUN/'frozen/manifest.sha256').read_text().strip()
  with (RUN/'test_started.json').open('x') as f:json.dump({'frozen_manifest_sha256':sha(RUN/'frozen/manifest.json'),'started_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'no_retry':True},f,indent=2)
  candidates=['base']+([] if lock['winner']=='base' else [lock['winner']])
  for candidate in candidates:run(f'test-{candidate}',[RUN/'source/evaluate_final.py','--candidate',candidate,'--split','test'])
  if lock['winner']=='base':(RUN/'test/winner_alias.json').write_text(json.dumps({'winner':'base','reason':'Identical model: one shared evaluation, not rerun'}))
  status('final-test-complete','complete')
if __name__=='__main__':main()
