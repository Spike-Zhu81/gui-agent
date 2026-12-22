"""Run ONLY the existing local synthetic form with a screenshot grounding service.

This is workflow-guided, DOM-verified execution, not autonomous planning.
The agent root defaults to the parent of this directory.
"""
import argparse
import base64
import json
import sys
import time
import urllib.request
from pathlib import Path


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--agent-root',type=Path,default=Path(__file__).resolve().parent.parent)
    p.add_argument('--out',type=Path,required=True)
    p.add_argument('--port',type=int,default=8766)
    p.add_argument('--max-steps',type=int,default=12)
    p.add_argument('--width',type=int,default=1100)
    p.add_argument('--page',type=Path,help='Local HTML under the agent root only')
    p.add_argument('--collect-labels',action='store_true',help='Record DOM labels for offline correction, never model input')
    a = p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    sys.path.insert(0,str(a.agent_root.resolve()))
    from selenium import webdriver
    from PIL import Image
    from form_agent import perform_action
    from form_task import EXPECTED, evaluate_submission
    from form_workflow import INSPECT_FORM, choose_goal
    base = f'http://127.0.0.1:{a.port}'
    with urllib.request.urlopen(base+'/health',timeout=10) as r: info=json.load(r)
    page=(a.page or a.agent_root/'form_page.html').resolve()
    if not page.is_relative_to(a.agent_root.resolve()) or page.suffix.lower()!='.html':
        raise ValueError('Page must be local HTML within agent root')
    url = page.as_uri()
    options=webdriver.EdgeOptions(); options.add_argument('--headless=new')
    driver=None
    result={'success':False,'mode':'workflow_guided_with_dom_verification','model':info,'steps':0,
            'width':a.width,'max_steps':a.max_steps,'task':'local synthetic form','page':str(page)}
    goals={'fill_name':'Name input field','fill_email':'Email input field','fill_notes':'Notes text area',
           'open_category':'Category dropdown control','close_category':'Category dropdown control',
           'choose_category':'Feature request option in the expanded Category menu','submit':'Submit request button'}
    try:
        driver=webdriver.Edge(options=options)
        driver.set_window_size(a.width,800); driver.set_page_load_timeout(30)
        started=time.monotonic(); driver.get(url)
        result['browser_version']=driver.capabilities.get('browserVersion')
        result['browser_name']=driver.capabilities.get('browserName')
        result['viewport']=driver.execute_script('return [innerWidth,innerHeight]')
        with (a.out/'actions.jsonl').open('w',encoding='utf-8') as log:
            for step in range(1,a.max_steps+1):
                if driver.current_url != url: raise RuntimeError('Left the allowed local page')
                state=driver.execute_script(INSPECT_FORM); goal=choose_goal(state,EXPECTED)
                if goal['stage']=='complete': break
                result['steps']=step
                screenshot=a.out/f'{step:02d}.png'; driver.save_screenshot(str(screenshot))
                payload=json.dumps({'instruction':goals[goal['stage']],
                                    'image_base64':base64.b64encode(screenshot.read_bytes()).decode()}).encode()
                req=urllib.request.Request(base+'/locate',payload,{'Content-Type':'application/json'})
                with urllib.request.urlopen(req,timeout=120) as r: prediction=json.load(r)
                record={'step':step,'goal':goal,'prediction':prediction,'executed':False}
                if a.collect_labels:
                    from correction_data import reference_for_goal
                    record['reference']=reference_for_goal(driver,goal['stage'])
                    record['instruction']=goals[goal['stage']]
                point=prediction.get('point')
                if point is None:
                    record['error']='Invalid model output; no action executed'
                else:
                    action={'action':goal['action'],'x':round(point[0]),'y':round(point[1]),'text':goal['text']}
                    record['action']=action
                    try:
                        with Image.open(screenshot) as im: size=im.size
                        viewport=driver.execute_script('return [innerWidth,innerHeight]')
                        record['viewport_xy']=perform_action(driver,action,size,viewport,goal)
                        record['executed']=True
                    except ValueError as e: record['error']=str(e)
                log.write(json.dumps(record)+'\n'); log.flush()
                print(json.dumps(record),flush=True)
                # Deterministic model + unchanged image: repeated retries add no evidence.
                if step > 1 and screenshot.read_bytes()==(a.out/f'{step-1:02d}.png').read_bytes():
                    result['stopped_reason']='Unchanged screenshot after previous action'; break
        state=driver.execute_script(INSPECT_FORM)
        result['evaluation']=evaluate_submission(state['submission'])
        result['current_values']=state['values']; result['success']=result['evaluation']['success']
        result['task_seconds']=time.monotonic()-started
    except Exception as e:
        result['error']=str(e)
    finally:
        if driver: driver.quit()
        (a.out/'result.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps(result,indent=2),flush=True)


if __name__=='__main__': main()
