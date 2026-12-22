"""Fixed-budget sequential experiment; each subprocess exits before the next GPU job."""
import json
import os
import subprocess
import sys
from pathlib import Path

def main():
    root=Path(__file__).resolve().parent
    logroot=root/'outputs/correction-v1-pipeline';logroot.mkdir(exist_ok=False)
    env={**os.environ,'HF_HUB_OFFLINE':'1'}
    commands=[('baseline-dev',['evaluate.py','--data','data/correction-v1/dev-expanded.jsonl','--adapter','outputs/clean-003/adapter',
         '--max-pixels','524288','--out','outputs/correction-v1-baseline-dev'])]
    for arm,data in [('control','correction-control'),('mixed','correction-mixed')]:
        commands.append((arm+'-train',['train.py','--data',f'data/{data}.jsonl','--init-adapter','outputs/clean-003/adapter',
            '--out',f'outputs/correction-v1-{arm}','--steps','100','--accum','2','--lr','0.00005','--seed','73',
            '--max-pixels','524288','--memory-fraction','0.5','--empty-cache-every','1']))
        for label,path,extra in [('dev','data/correction-v1/dev-expanded.jsonl',[]),
                                 ('public-val','data/val.jsonl',['--limit','128']),
                                 ('replay','data/correction-failures.jsonl',[])]:
            commands.append((arm+'-'+label,['evaluate.py','--data',path,'--adapter',f'outputs/correction-v1-{arm}/adapter',
               '--max-pixels','524288','--out',f'outputs/correction-v1-{arm}-{label}',*extra]))
    for name,args in commands:
        (logroot/'status.json').write_text(json.dumps({'stage':name,'state':'running'}))
        print('START',name,flush=True)
        with (logroot/f'{name}.log').open('w') as log:
            result=subprocess.run([sys.executable,'-u',*args],cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
        if result.returncode:
            (logroot/'status.json').write_text(json.dumps({'stage':name,'state':'failed','exit':result.returncode}))
            print((logroot/f'{name}.log').read_text()[-4000:],flush=True)
            raise SystemExit(result.returncode)
        print('DONE',name,flush=True)
    (logroot/'status.json').write_text(json.dumps({'state':'completed'}))

if __name__=='__main__':main()
