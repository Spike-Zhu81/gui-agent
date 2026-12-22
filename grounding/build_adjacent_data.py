"""Build isolated synthetic adjacent-control train/dev families and matched training arms."""
import json,hashlib,random
from pathlib import Path
from collections import defaultdict
from PIL import Image
from common import sha,hit
R=Path(__file__).resolve().parent
D=R/'data';OUT=D/'adjacent-v1'
PAIRS=[['Open','Archive'],['Edit','Copy'],['Download','Remove'],['Start','Pause'],['Approve','Reject'],['Enable','Disable']]
NAMES=['Atlas report','Harbor notes','Cedar budget','Delta draft']
CSS='''*{box-sizing:border-box}body{margin:0;background:#eef2f6;color:#26354a;font:16px Arial}header{padding:20px 30px;background:#253e59;color:white;font-size:23px}main{margin:24px 32px}h1{font-size:25px;margin:0 0 9px}.intro{color:#5b6b7e;margin-bottom:24px}.item{background:white;border:1px solid #c7d2df;border-radius:7px;padding:16px;margin-bottom:12px}h2{font-size:18px;margin:0 0 8px}.meta{font-size:13px;color:#64748b}.actions{display:flex;gap:12px}button{font:15px Arial;border:1px solid #8297ae;border-radius:4px;background:#f5f8fb;color:#20354d;padding:9px 15px;cursor:pointer}button:focus{outline:none}.queue .item{display:flex;justify-content:space-between;align-items:center;min-height:88px}.shelf main{display:flex;gap:26px}.shelf aside{width:155px;padding:18px;background:#dce5ef;flex-shrink:0}.shelf #items{flex:1;display:grid;grid-template-columns:1fr 1fr;gap:16px}.shelf .item{height:198px;padding:20px}.shelf .actions{margin-top:30px}.board #items{display:grid;grid-template-columns:repeat(4,1fr);gap:12px}.board .item{margin:0;min-height:270px;padding:14px 10px;border-top:6px solid #538084}.board .actions{flex-direction:column;margin-top:35px;gap:14px}.board .meta{line-height:1.5}'''

def page(family,variant):
    config={'family':family,'variant':variant,'names':NAMES,'pair':PAIRS[variant%6]}
    style=f"main{{margin-top:{20+variant*3}px}}button{{padding:{8+variant%3}px {13+variant*2}px}}.actions{{gap:{8+variant*2}px}}"
    aside='<aside>Resources<br><br>Recent items<br><br>Team library</aside>' if family=='shelf' else ''
    return '<!doctype html><html lang="en"><meta charset="utf-8"><title>Control practice</title><style>'+CSS+style+'</style><body class="'+family+'"><header>Team workspace</header><main>'+aside+'<div style="width:100%"><h1>Work items</h1><p class="intro">Choose an action for the named item.</p><div id="items"></div></div></main><script>const config='+json.dumps(config)+''';
const orders=[[0,1,2,3],[2,0,3,1]];const order=Number(new URLSearchParams(location.search).get('order')||0);window.taskResult=null;
for(const index of orders[order]){const name=config.names[index];const item=document.createElement('section');item.className='item';item.innerHTML='<div><h2>'+name+'</h2><div class="meta">Team '+(index+1)+' / Revision '+(config.variant+1)+'</div></div><div class="actions"></div>';const actions=(index+config.variant)%2?[...config.pair].reverse():config.pair;for(const label of actions){const b=document.createElement('button');b.textContent=label;b.dataset.key=index+'-'+label;b.onclick=()=>window.taskResult={key:b.dataset.key};item.querySelector('.actions').append(b)}document.querySelector('#items').append(item)}window.taskReady=true;</script></html>'''

def main():
    OUT.mkdir(exist_ok=False);(OUT/'pages').mkdir();(OUT/'images').mkdir()
    from selenium import webdriver
    from selenium.webdriver.support.ui import WebDriverWait
    from selenium.webdriver.common.actions.action_builder import ActionBuilder
    opts=webdriver.EdgeOptions();opts.add_argument('--headless=new');driver=webdriver.Edge(options=opts)
    rows={'train':[],'dev':[]};pages={};oracle_checks=0
    try:
        for family,variants,split in [('queue',range(6),'train'),('shelf',range(6),'train'),('board',range(2),'dev')]:
            for variant in variants:
                name=f'{family}-v{variant}.html';p=OUT/'pages'/name;p.write_text(page(family,variant),encoding='utf-8');pages[name]={'sha256':sha(p),'family':family,'split':split}
                for width in (980,1400):
                    driver.set_window_size(width,800)
                    for order in (0,1):
                        driver.get(p.resolve().as_uri()+f'?order={order}')
                        WebDriverWait(driver,10).until(lambda d:d.execute_script('return window.taskReady===true'))
                        labels=driver.execute_script('''return Array.from(document.querySelectorAll('button')).map(b=>{const r=b.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2;return {key:b.dataset.key,label:b.textContent,bbox:[r.left/innerWidth,r.top/innerHeight,r.right/innerWidth,r.bottom/innerHeight],target:[Math.round(x/innerWidth*1000),Math.round(y/innerHeight*1000)],viewport:[innerWidth,innerHeight],visible:r.width>0&&r.height>0&&r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight&&document.elementFromPoint(x,y)===b}})''')
                        assert len(labels)==8 and all(x['visible'] for x in labels),(name,width)
                        stem=f'{family}-v{variant}-w{width}-o{order}';image=f'images/{stem}.png';path=OUT/image;driver.save_screenshot(str(path))
                        with Image.open(path) as im:pixel_hash=hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
                        for ref in labels:
                            index=int(ref['key'].split('-')[0]);assert hit(ref['target'],ref['bbox'])
                            rows[split].append({'id':f'adjacent-v1:{stem}:{ref["key"]}','image':image,'image_sha256':pixel_hash,'image_file_sha256':sha(path),'group':f'adjacent-v1-{family}','split':split,'family':family,'variant':variant,'width':width,'order':order,'instruction':f'The {ref["label"]} button for the item "{NAMES[index]}".','bbox':ref['bbox'],'target':ref['target'],'viewport':ref['viewport'],'source':'DOM center, visibility and center hit-test verified; synthetic local page'})
                        ref=labels[(variant+order+width//100)%8];x,y=[int(ref['target'][i]*ref['viewport'][i]/1000) for i in (0,1)]
                        action=ActionBuilder(driver);action.pointer_action.move_to_location(x,y);action.pointer_action.click();action.perform()
                        assert driver.execute_script('return window.taskResult.key')==ref['key'];oracle_checks+=1
                        print(stem,split,flush=True)
        browser=driver.capabilities.get('browserVersion')
    finally:driver.quit()
    for split,rr in rows.items():(OUT/f'{split}.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rr),encoding='utf-8')
    train_hash={r['image_sha256'] for r in rows['train']};dev_hash={r['image_sha256'] for r in rows['dev']}
    assert not train_hash&dev_hash
    assert not {r['group'] for r in rows['train']}&{r['group'] for r in rows['dev']}
    public={}
    for split in ('train','val','test'):
        rr=[json.loads(x) for x in (D/f'{split}.jsonl').read_text(encoding='utf-8').splitlines()]
        hashes=set()
        for image in {r['image'] for r in rr}:
            with Image.open(D/image) as im:hashes.add(hashlib.sha256(im.convert('RGB').tobytes()).hexdigest())
        assert not hashes&(train_hash|dev_hash),split
        public[split]={'images':len(hashes),'new_data_pixel_overlap':0}
    rng=random.Random(109)
    original=[json.loads(x) for x in (D/'train-clean.jsonl').read_text(encoding='utf-8').splitlines()];rng.shuffle(original)
    by_image=defaultdict(list)
    for r in rows['train']:by_image[r['image']].append(r)
    selected=[]
    for image in sorted(by_image):selected.extend(rng.sample(by_image[image],2))
    ids={r['id'] for r in selected};remaining=[r for r in rows['train'] if r['id'] not in ids]
    selected+=rng.sample(remaining,100-len(selected))
    selected=[dict(r,image='adjacent-v1/'+r['image']) for r in selected]
    arms={'adjacent-v1-control':original[:200],'adjacent-v1-mixed':original[:100]+selected}
    for name,rr in arms.items():(D/f'{name}.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rr),encoding='utf-8')
    manifest={'counts':{k:len(v) for k,v in rows.items()},'unique_images':{'train':len(train_hash),'dev':len(dev_hash)},'pages':pages,'browser_version':browser,'sampled_actual_click_checks':oracle_checks,'all_target_centers_visible':True,'train_dev_pixel_overlap':0,'public_split_overlap_audit':public,'arms':{name:{'rows':len(rr),'sha256':sha(D/f'{name}.jsonl')} for name,rr in arms.items()},'synthetic_presentations':100,'unique_synthetic_rows':len({r['id'] for r in selected}),'synthetic_train_images_used':len({r['image'] for r in selected}),'shared_original_rows':100,'seed':109,'caveat':'Synthetic layout-family isolation, not independent real websites. Names and control words may overlap; screenshots and layout families do not. No final-test template is generated or evaluated in this stage.'}
    (OUT/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8');print(json.dumps(manifest,indent=2))
if __name__=='__main__':main()
