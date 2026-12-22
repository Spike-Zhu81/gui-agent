"""Frozen, one-click development evaluation on two local page templates."""
import argparse
import base64
import json
from pathlib import Path
from common import sha, parse_point, hit, MODEL, REVISION
from run_catalog import request_json, to_viewport

ROOT = Path(__file__).resolve().parent
REFERENCE = """
const b=document.querySelector('[data-target="'+arguments[0]+'"]');
const r=b.getBoundingClientRect();
return {bbox:[r.left/innerWidth,r.top/innerHeight,r.right/innerWidth,r.bottom/innerHeight],
 center:[(r.left+r.width/2)/innerWidth*1000,(r.top+r.height/2)/innerHeight*1000],
 viewport:[innerWidth,innerHeight],
 visible:r.width>0 && r.height>0 && r.left>=0 && r.top>=0 && r.right<=innerWidth && r.bottom<=innerHeight && document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)===b};
"""
STATE = """
return {...window.taskResult,
 dialogOpen:document.querySelector('#details')?.open||false,
 title:document.querySelector('#title')?.textContent||null,
 enabled:Array.from(document.querySelectorAll('[aria-checked=true]')).map(b=>b.dataset.target)};
"""

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--port',type=int,default=8767)
    p.add_argument('--oracle-check',action='store_true')
    p.add_argument('--max-pixels',type=int,choices=[524288,1048576])
    p.add_argument('--base',action='store_true',help='Require the pinned model without any LoRA adapter')
    a=p.parse_args()
    plan= json.loads((ROOT/'transfer-plan.json').read_text(encoding='utf-8'))
    for page, expected in plan['page_sha256'].items():
        assert sha(ROOT/page)==expected, 'Page changed after plan was frozen'
    endpoint=f'http://127.0.0.1:{a.port}'
    info={'mode':'oracle'} if a.oracle_check else request_json(endpoint+'/health')
    if not a.oracle_check:
        assert a.max_pixels is not None and info['max_pixels']==a.max_pixels
        assert info['model']==MODEL and info['revision']==REVISION
        for key in ('parser','max_new_tokens'):
            assert info[key]==plan[key], key
        if a.base:
            assert info['adapter'] is None and info['adapter_sha256'] is None and info['training_max_pixels'] is None
        else:
            assert info['adapter_sha256']==plan['adapter_sha256']
    a.out.mkdir(parents=True,exist_ok=False)
    from selenium import webdriver
    from selenium.webdriver.common.actions.action_builder import ActionBuilder
    from selenium.webdriver.support.ui import WebDriverWait
    from PIL import Image
    summary={'suite':plan['suite'],'split':plan['split'],'model':info,'plan_sha256':sha(ROOT/'transfer-plan.json'),
             'page_sha256':plan['page_sha256'],'source_sha256':{n:sha(ROOT/n) for n in ('run_transfer.py','run_catalog.py','common.py')},
             'budget_per_case':1,'completed':False}
    records=[]
    driver=None
    try:
        opts=webdriver.EdgeOptions();opts.add_argument('--headless=new')
        driver=webdriver.Edge(options=opts)
        summary['browser_version']=driver.capabilities.get('browserVersion')
        for template in plan['templates']:
            for width in plan['widths']:
                driver.set_window_size(width,plan['height'])
                for order in plan['orders']:
                    for target_id,name in template['targets']:
                        case=f"{template['id']}-w{width}-o{order}-{target_id}"
                        url=(ROOT/template['page']).resolve().as_uri()+f'?order={order}'
                        driver.get(url)
                        WebDriverWait(driver,10).until(lambda d:d.execute_script('return window.taskReady === true'))
                        assert driver.current_url==url
                        reference=driver.execute_script(REFERENCE,target_id)
                        assert reference['visible'],case
                        shot=a.out/f'{case}.png';driver.save_screenshot(str(shot))
                        instruction=template['instruction'].format(name=name)
                        prediction={'point':reference['center'],'raw':json.dumps(reference['center'])} if a.oracle_check else request_json(endpoint+'/locate',{'instruction':instruction,'image_base64':base64.b64encode(shot.read_bytes()).decode()})
                        point=parse_point(json.dumps(prediction.get('point')))
                        trace={};clicked=None
                        if point is not None:
                            with Image.open(shot) as image:size=image.size
                            x,y=to_viewport(*point,size,reference['viewport'])
                            errors=[c-point[i]*reference['viewport'][i]/1000 for i,c in enumerate((x,y))]
                            assert max(abs(v) for v in errors)<=1.000001
                            trace={'screenshot_size':list(size),'viewport_css_size':reference['viewport'],'normalized_point':point,'mouse_xy':[x,y],'rounding_error_css':errors}
                            clicked=driver.execute_script('const e=document.elementFromPoint(arguments[0],arguments[1]);return e?{tag:e.tagName,text:e.textContent.trim().slice(0,80),target:e.dataset.target||null}:null',x,y)
                            action=ActionBuilder(driver);action.pointer_action.move_to_location(x,y);action.pointer_action.click();action.perform()
                        state=driver.execute_script(STATE)
                        success=state['selectedId']==target_id and state['action']==template['action']
                        if template['id']=='cards':success=success and state['dialogOpen'] and state['title']==name
                        else:success=success and state['enabled']==[target_id]
                        failure=None if success else ('invalid_output' if point is None else 'wrong_control' if state['selectedId'] is not None else 'no_effect')
                        row={'id':case,'template':template['id'],'width':width,'order':order,'target_id':target_id,'instruction':instruction,
                             'image':shot.name,'image_sha256':sha(shot),'reference':reference,'prediction':prediction,'coordinate_trace':trace,
                             'clicked_element':clicked,'state':state,'point_hit':hit(point,reference['bbox']),'success':bool(success),'failure_type':failure}
                        records.append(row)
                        with (a.out/'predictions.jsonl').open('a',encoding='utf-8') as stream:stream.write(json.dumps(row)+'\n')
                        if not success:driver.save_screenshot(str(a.out/f'{case}-after.png'))
                        print(f'{len(records)}/32 {case}: {success}',flush=True)
        assert len(records)==plan['count']
        summary['completed']=True
    except Exception as error:
        summary['error']=str(error)
        raise
    finally:
        if driver:driver.quit()
        summary.update(count=len(records),successes=sum(r['success'] for r in records),point_hits=sum(r['point_hit'] for r in records))
        summary['by_template']={t['id']:{'count':sum(r['template']==t['id'] for r in records),'successes':sum(r['success'] for r in records if r['template']==t['id'])} for t in plan['templates']}
        summary['failures']={k:sum(r['failure_type']==k for r in records) for k in ('invalid_output','wrong_control','no_effect')}
        (a.out/'summary.json').write_text(json.dumps(summary,indent=2),encoding='utf-8')
        print(json.dumps(summary,indent=2),flush=True)
    if a.oracle_check:assert summary['successes']==plan['count']

if __name__=='__main__':main()
