"""Stage 1 only: normalize image hashes, assert isolation, shuffle and seal all inputs."""
import json,hashlib,random,os
from pathlib import Path
from PIL import Image
from common import sha,load_rows,hit
RUN=Path(__file__).resolve().parent.parent;ROOT=RUN.parent.parent

def main():
 plan=json.loads((RUN/'plan.json').read_text());dest=RUN/'data';dest.mkdir(exist_ok=False)
 sources={'public_train':ROOT/'data/train-clean.jsonl','synthetic_train':ROOT/'data/adjacent-v1/train.jsonl','public':ROOT/'data/val.jsonl','dev':ROOT/'data/adjacent-v1/dev.jsonl','test':ROOT/'data/test.jsonl'}
 expected={'public_train':5354,'synthetic_train':384,'public':628,'dev':64,'test':1428}
 cache={};datasets={};sets={}
 for name,path in sources.items():
  rr=load_rows(path);assert len(rr)==expected[name],(name,len(rr))
  assert len({r['id'] for r in rr})==len(rr)
  normalized=[]
  for row in rr:
   p=(path.parent/row['image']).resolve()
   if p not in cache:
    with Image.open(p) as im:
     im=im.convert('RGB');pixels=im.tobytes();canonical=hashlib.sha256(str(im.size).encode()+pixels).hexdigest();legacy=hashlib.sha256(pixels).hexdigest()
    cache[p]=(canonical,legacy,sha(p))
   canonical,legacy,filehash=cache[p]
   assert row['image_sha256']==(legacy if row['id'].startswith('adjacent-v1:') else canonical),row['id']
   assert hit(row['target'],row['bbox']) and row['instruction'].strip()
   normalized.append({**row,'image':os.path.relpath(p,dest).replace('\\','/'),'canonical_image_sha256':canonical,'image_file_sha256':filehash,'origin':name})
  datasets[name]=normalized;sets[name]={r['canonical_image_sha256'] for r in normalized}
 train=datasets['public_train']+datasets['synthetic_train'];assert len(train)==5738 and len({r['id'] for r in train})==5738
 trainhash=sets['public_train']|sets['synthetic_train'];trainids={r['id'] for r in train}
 for name in ('public','dev','test'):
  assert not trainhash&sets[name],name
  assert not trainids&{r['id'] for r in datasets[name]},name
 for a,b in (('public','dev'),('public','test'),('dev','test')):assert not sets[a]&sets[b]
 # Audit additional previously used local development layouts, without evaluating them.
 extra={}
 for path in (ROOT/'data/correction-v1').glob('*dev*.jsonl'):
  hashes=set()
  for row in load_rows(path):
   with Image.open(path.parent/row['image']) as im:
    im=im.convert('RGB');hashes.add(hashlib.sha256(str(im.size).encode()+im.tobytes()).hexdigest())
  assert not trainhash&hashes,str(path);extra[str(path.relative_to(ROOT))]={'rows':len(load_rows(path)),'train_overlap':0}
 random.Random(plan['seed']).shuffle(train)
 files={}
 for name,rr in [('train',train),('public',datasets['public']),('dev',datasets['dev']),('test',datasets['test'])]:
  p=dest/f'{name}.jsonl';p.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rr),encoding='utf-8');files[name]={'path':str(p.relative_to(RUN)),'count':len(rr),'sha256':sha(p)}
 previously_seen=set()
 for name in ('base-test-256','tuned-test-256'):
  prior=ROOT/f'outputs/{name}/predictions.jsonl'
  if prior.is_file():previously_seen.update(r['id'] for r in load_rows(prior))
 assert previously_seen<={r['id'] for r in datasets['test']}
 (RUN/'audit/test_prior_exposure.json').write_text(json.dumps({'known_observed_test_ids':sorted(previously_seen),'count':len(previously_seen),'note':'Historical exposure disclosed; no test scores used for this selection.'},indent=2))
 image_index={str(p.relative_to(ROOT)):{'canonical':v[0],'file_sha256':v[2]} for p,v in cache.items()}
 (RUN/'audit/image_index.json').write_text(json.dumps(image_index,indent=2))
 result={'stage':'pre-training isolation only','counts':expected,'merged_count':len(train),'unique_train_ids':len(trainids),'unique_train_images':len(trainhash),'heldout_image_intersections':{'public':0,'dev':0,'test':0},'additional_dev_checks':extra,'files':files,'source_files':{k:{'path':str(v.relative_to(ROOT)),'sha256':sha(v)} for k,v in sources.items()},'unique_images_rehashed':len(cache),'known_prior_test_exposure_count':len(previously_seen),'test_policy':'No test predictions generated here; stage 2 must not open test data.'}
 (RUN/'audit/data.json').write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
if __name__=='__main__':main()
