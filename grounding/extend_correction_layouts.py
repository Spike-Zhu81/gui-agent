"""Pre-training amendment: expand overly easy synthetic layouts, preserve initial records."""
import argparse
import hashlib
import json
from pathlib import Path
from correction_data import GOALS,reference_for_goal

def main():
    p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);a=p.parse_args()
    from selenium import webdriver
    from PIL import Image
    marker=a.root/'extended-manifest.json'
    if marker.exists():raise FileExistsError(marker)
    common='h1{font-size:21px}.intro{font-size:13px;margin:6px 0 10px}label,.label{font-size:14px;line-height:16px;margin-bottom:4px}.field{margin-top:9px}input,#category{height:36px;font-size:14px;padding:6px}textarea{height:58px;font-size:14px;padding:6px}#submit{height:34px;font-size:14px;margin-top:10px;padding:0 14px}#status{font-size:13px}.option{height:32px;font-size:14px}'
    jobs=[]
    for family in ('stacked','offset'):
      html=(a.root/'pages'/f'{family}.html').read_text(encoding='utf-8')
      for variant in range(3):
        name=f'{family}-hard{variant}'
        left=('20px','24%','40%')[variant]
        css=common+f'main{{width:480px;padding:18px;margin:35px 0 0 {left}}}.row{{gap:8px}}'
        if family=='stacked':css+='input{width:60%}#category{width:85%}textarea{width:90%}'
        else:css+='.row{grid-template-columns:1fr 1.5fr}#submit{float:none;margin-left:42%}'
        page=a.root/'pages'/f'{name}.html';page.write_text(html.replace('</style>',css+'</style>'),encoding='utf-8')
        for width in (980,1400):jobs.append({'layout':name,'width':width,'split':'train','page':f'pages/{name}.html'})
    html=(a.root/'pages/reordered.html').read_text(encoding='utf-8')
    css=common+'main{width:470px;margin:100px 0 0 12%;padding:16px}.row{grid-template-columns:1fr 1fr}#request-form>.field:has(textarea){margin-bottom:8px}#submit{align-self:flex-start}'
    (a.root/'pages/reordered-hard.html').write_text(html.replace('</style>',css+'</style>'),encoding='utf-8')
    jobs += [{'layout':'reordered-hard','width':w,'split':'dev','page':'pages/reordered-hard.html'} for w in (980,1100,1400)]
    options=webdriver.EdgeOptions();options.add_argument('--headless=new');driver=webdriver.Edge(options=options)
    rows=[]
    try:
      for job in jobs:
        driver.set_window_size(job['width'],800);driver.get((a.root/job['page']).resolve().as_uri())
        # All controls must remain visible, including the expanded menu.
        for expanded in (False,True):
          if expanded:driver.find_element('css selector','#category').click()
          rel=f'images/{job["layout"]}-{job["width"]}-'+('open' if expanded else 'closed')+'.png'
          driver.save_screenshot(str(a.root/rel))
          with Image.open(a.root/rel) as im:digest=hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
          for goal,(instruction,_) in GOALS.items():
            if (goal=='choose_category')!=expanded:continue
            ref=reference_for_goal(driver,goal)
            if job['split']=='dev':rows.append({'id':f'{job["layout"]}-{job["width"]}-{goal}','image':rel,'group':job['layout'],
              'instruction':instruction,'bbox':ref['bbox'],'target':ref['target'],'image_sha256':digest,'source':'DOM verified synthetic page'})
    finally:driver.quit()
    initial=[json.loads(x) for x in (a.root/'dev-probes.jsonl').read_text().splitlines()]
    (a.root/'dev-expanded.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in initial+rows),encoding='utf-8')
    marker.write_text(json.dumps({'reason':'Initial training rollout had only one unique miss and development tasks were 3/3; amendment made BEFORE either training arm.',
       'jobs':jobs,'dev_probes':len(initial+rows),'initial_dev_preserved':True},indent=2),encoding='utf-8')
    print('Additional train conditions:',sum(j['split']=='train' for j in jobs),'Frozen development probes:',len(initial+rows))

if __name__=='__main__':main()
