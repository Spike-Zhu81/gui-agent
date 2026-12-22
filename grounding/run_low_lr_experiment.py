"""Sequential, fixed-budget LoRA comparison; every GPU subprocess exits between stages."""
import json,os,subprocess,sys,shutil
from pathlib import Path
from common import sha

def main():
    root=Path(__file__).resolve().parent
    plan=json.loads((root/'low-lr-plan.json').read_text())
    for name,digest in plan['files'].items():assert sha(root/name)==digest,name
    assert sha(root/plan['initial_adapter']/'adapter_model.safetensors')==plan['initial_adapter_sha256']
    logroot=root/'outputs/adjacent-low-lr-v1-pipeline';logroot.mkdir(exist_ok=False)
    for name,digest in plan['references'].items():assert sha(root/name)==digest,name
    commands=[]
    def evals(arm,adapter):
        for kind,data,extra in [('dev','data/adjacent-v1/dev.jsonl',[]),('public-val','data/val.jsonl',['--limit','128'])]:
            out=f'outputs/adjacent-low-lr-v1-{arm}-{kind}'
            commands.append((f'{arm}-{kind}',['evaluate.py','--data',data,'--adapter',adapter,'--max-pixels','524288','--parser','strict','--max-new-tokens','32','--out',out,*extra],out))
    # Reuse hash-pinned baseline results: data, checkpoint and inference settings are unchanged.
    for arm in ('control','mixed'):
        out=f'outputs/adjacent-low-lr-v1-{arm}'
        commands.append((f'{arm}-train',['train.py','--data',f'data/adjacent-v1-{arm}.jsonl','--init-adapter',plan['initial_adapter'],'--out',out,'--steps','100','--accum','2','--lr','0.00001','--seed','109','--max-pixels','524288','--memory-fraction','0.5','--empty-cache-every','1'],out))
        evals(arm,out+'/adapter')
    env={**os.environ,'HF_HUB_OFFLINE':'1','PYTHONUTF8':'1'}
    def sync_status(stage,state):
        (logroot/'status.json').write_text(json.dumps({'stage':stage,'state':state}))
    for name,args,out in commands:
        sync_status(name,'running');print('START '+name,flush=True)
        with (logroot/f'{name}.log').open('w') as log:
            result=subprocess.run([sys.executable,'-u',*args],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
        if result.returncode:
            sync_status(name,'failed');print((logroot/f'{name}.log').read_text()[-4000:],flush=True);raise SystemExit(result.returncode)
        sync_status(name,'completed');print('DONE '+name,flush=True)
    sync_status('all','completed')
if __name__=='__main__':main()
