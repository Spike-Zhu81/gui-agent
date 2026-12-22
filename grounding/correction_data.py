"""Create local layout probes and DOM ground truth; no model access to DOM labels."""
import argparse
import hashlib
import json
from pathlib import Path

GOALS={'fill_name':('Name input field','#name'),
       'fill_email':('Email input field','#email'),
       'fill_notes':('Notes text area','#notes'),
       'open_category':('Category dropdown control','#category'),
       'choose_category':('Feature request option in the expanded Category menu','.option:nth-child(2)'),
       'submit':('Submit request button','#submit')}

def reference_for_goal(driver,stage):
    key='open_category' if stage=='close_category' else stage
    selector=GOALS[key][1]
    result=driver.execute_script('''
      const e=document.querySelector(arguments[0]), r=e.getBoundingClientRect();
      const x=r.x+r.width/2,y=r.y+r.height/2, top=document.elementFromPoint(x,y);
      return {bbox:[r.left/innerWidth,r.top/innerHeight,r.right/innerWidth,r.bottom/innerHeight],
       center:[x/innerWidth*1000,y/innerHeight*1000], viewport:[innerWidth,innerHeight],
       visible:r.width>0&&r.height>0&&r.left>=0&&r.top>=0&&r.right<=innerWidth&&r.bottom<=innerHeight,
       center_hits_target:!!top&&(e===top||e.contains(top))};''',selector)
    if not result['visible'] or not result['center_hits_target']:
        raise ValueError('Reference target is clipped or occluded: '+stage)
    result['target']=[round(v) for v in result.pop('center')]
    return result

def main():
    p=argparse.ArgumentParser();p.add_argument('--agent-root',type=Path,required=True)
    p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    from selenium import webdriver
    from PIL import Image
    a.out.mkdir(parents=True,exist_ok=False);(a.out/'pages').mkdir();(a.out/'images').mkdir()
    html=(a.agent_root/'form_page.html').read_text(encoding='utf-8')
    styles={
      'stacked':'main{width:660px;margin:24px auto;padding:20px}.row{grid-template-columns:1fr;gap:10px}.intro{margin-bottom:12px}textarea{height:64px}',
      'offset':'main{width:740px;margin:38px 0 0 40px;padding:26px;background:#fffdf5}body{background:#e4ebe5}.row{grid-template-columns:1.25fr 1fr}#submit{float:right}#status{clear:both;padding-top:12px}',
      'reordered':'main{width:760px;margin:26px auto;padding:24px;background:#f8fbff}body{background:#e9e5ef}#request-form{display:flex;flex-direction:column}.row{order:2;grid-template-columns:1fr 1.25fr;direction:rtl}.row .field{direction:ltr}#request-form>.field:has(textarea){order:1;margin-bottom:14px}#request-form>.field:has(.dropdown){order:3}#submit{order:4;align-self:flex-end}#status{order:5}'
    }
    rows={'train':[],'dev':[]};manifest={'pages':[],'note':'Related synthetic forms; CSS-family split, not independent websites.'}
    options=webdriver.EdgeOptions();options.add_argument('--headless=new')
    driver=webdriver.Edge(options=options)
    try:
      for layout,css in styles.items():
        page=a.out/'pages'/f'{layout}.html';page.write_text(html.replace('</style>',css+'\n</style>'),encoding='utf-8')
        split='dev' if layout=='reordered' else 'train'
        for width in (980,1100,1400):
          driver.set_window_size(width,800);driver.get(page.resolve().as_uri())
          manifest['pages'].append({'layout':layout,'width':width,'split':split,'page':f'pages/{layout}.html'})
          for expanded in (False,True):
            if expanded: driver.find_element('css selector','#category').click()
            rel=f'images/{layout}-{width}-'+('open' if expanded else 'closed')+'.png'
            driver.save_screenshot(str(a.out/rel))
            with Image.open(a.out/rel) as im:
                image_hash=hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
            for goal,(instruction,_) in GOALS.items():
              if (goal=='choose_category')!=expanded:continue
              reference=reference_for_goal(driver,goal)
              rows[split].append({'id':f'{layout}-{width}-{goal}','image':rel,'group':layout,
                'instruction':instruction,'bbox':reference['bbox'],'target':reference['target'],
                'image_sha256':image_hash,'source':'DOM verified local synthetic page', 'viewport':reference['viewport']})
      manifest['browser_version']=driver.capabilities.get('browserVersion')
    finally:driver.quit()
    for split,data in rows.items():
      (a.out/f'{split}-probes.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in data),encoding='utf-8')
    assert not ({r['image_sha256'] for r in rows['train']}&{r['image_sha256'] for r in rows['dev']})
    manifest['counts']={s:len(r) for s,r in rows.items()}
    (a.out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print(json.dumps(manifest,indent=2))

if __name__=='__main__':main()
