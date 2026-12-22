"""Screenshot -> model action -> browser -> independent result check."""
import json
import time
import traceback
from datetime import datetime
from pathlib import Path

from recovery import (BOX_SCHEMA, box_to_action, recovery_prompt,
                      repeated_failed_click, should_relocalize)

MODEL = 'qwen3.5:4b-q4_K_M'
VERSION = '1.3-screenshot-recovery'
ROOT = Path(__file__).resolve().parent
SCHEMA = {
    'type': 'object',
    'properties': {
        'action': {'type': 'string', 'enum': ['type', 'click', 'done']},
        'x': {'type': 'integer', 'minimum': 0, 'maximum': 1000},
        'y': {'type': 'integer', 'minimum': 0, 'maximum': 1000},
        'text': {'type': 'string'},
    },
    'required': ['action', 'x', 'y', 'text'],
    'additionalProperties': False,
}


def validate_action(action):
    if not isinstance(action, dict) or set(action) != {'action', 'x', 'y', 'text'}:
        raise ValueError('Expected action, x, y and text fields only.')
    if action['action'] not in ('type', 'click', 'done'):
        raise ValueError('Unsupported action.')
    x, y, text = action['x'], action['y'], action['text']
    if type(x) is not int or type(y) is not int:
        raise ValueError('Coordinates must be integers.')
    if not isinstance(text, str) or len(text) > 200:
        raise ValueError('Text must be a string of at most 200 characters.')
    # Selenium reserves private-use characters for special keyboard keys.
    if any(ord(c) < 32 or 0xE000 <= ord(c) <= 0xF8FF for c in text):
        raise ValueError('Control characters and special key codes are not allowed.')
    if not (0 <= x <= 1000 and 0 <= y <= 1000):
        raise ValueError('Coordinates must be normalized to the range 0..1000.')
    return action


def to_viewport(x, y, image_size, viewport):
    # Model coordinates -> screenshot pixels -> viewport CSS pixels.
    # Keep fractions until the final conversion, including on scaled displays.
    image_x, image_y = x * image_size[0] / 1000, y * image_size[1] / 1000
    return (min(viewport[0] - 1, int(image_x * viewport[0] / image_size[0])),
            min(viewport[1] - 1, int(image_y * viewport[1] / image_size[1])))


def is_success(state):
    return (isinstance(state, dict) and state.get('submitted') is True
            and state.get('query') == 'GUI Agent')


def run(page_path=None, run_dir=None, pause=True, max_steps=6):
    run_dir = Path(run_dir) if run_dir else ROOT / 'runs' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    run_dir.mkdir(parents=True, exist_ok=True)
    print(f'GUI Agent {VERSION}\nLogs: {run_dir}', flush=True)
    driver = None
    result = {'success': False, 'status': 'failed', 'model': MODEL,
              'version': VERSION, 'steps': 0, 'task_seconds': None}
    started = time.monotonic()
    task_started = None
    try:
        from ollama import Client
        from PIL import Image
        from selenium import webdriver
        from selenium.webdriver.common.actions.action_builder import ActionBuilder
        from selenium.webdriver.common.action_chains import ActionChains
        from selenium.webdriver.common.keys import Keys

        client = Client(host='http://127.0.0.1:11434', timeout=180)
        names = [item.model for item in client.list().models]
        if MODEL not in names:
            raise RuntimeError(f'Model {MODEL} not found. Available models: {names}')
        print('Opening Edge. First launch may download its driver...', flush=True)
        options = webdriver.EdgeOptions()
        driver = webdriver.Edge(options=options)
        driver.set_page_load_timeout(30)
        driver.set_window_size(1100, 800)
        page_url = Path(page_path or ROOT / 'test_page.html').resolve().as_uri()
        task_started = time.monotonic()
        driver.get(page_url)
        history = []
        for step in range(1, max_steps + 1):
            result['steps'] = step
            if driver.current_url != page_url:
                raise RuntimeError('Browser left the local test page; stopping.')
            screenshot = run_dir / f'{step:02d}-before.png'
            driver.save_screenshot(str(screenshot))
            with Image.open(screenshot) as im:
                image_size = im.size
            viewport = driver.execute_script('return [innerWidth, innerHeight]')
            recovery_mode = should_relocalize(history)
            prompt = (
                'You control the pictured test page. Your task: enter exactly GUI Agent '
                'into the search input, then click the Search button. '
                'Choose ONE next action using only the current screenshot. '
                'type means click the input center, replace its contents, then type text. '
                'click means click the button center. done means the page shows the result. '
                f'The screenshot is {image_size[0]} by {image_size[1]} pixels. '
                'Return x and y NORMALIZED to 0..1000, NOT pixel coordinates. '
                'Top-left is (0,0), bottom-right is (1000,1000), center is (500,500). '
                'x = 1000 * target_pixel_x / image_width; '
                'y = 1000 * target_pixel_y / image_height. '
                'For click/done use empty text; for done use x=0,y=0. '
                f'Return JSON matching {json.dumps(SCHEMA)}. '
                f'Previous actions and feedback: {json.dumps(history[-4:])}'
            )
            if recovery_mode:
                prompt = recovery_prompt(image_size, history)
                print('Recovery: re-localizing the target rectangle from screenshot.', flush=True)
            print(f'Step {step}/{max_steps}: asking model to inspect screenshot...', flush=True)
            model_started = time.monotonic()
            response = client.chat(
                model=MODEL,
                messages=[{'role': 'user', 'content': prompt,
                           'images': [str(screenshot)]}],
                format=BOX_SCHEMA if recovery_mode else SCHEMA, think=False,
                options={'temperature': 0, 'num_ctx': 4096, 'num_predict': 256},
            )
            raw = response.message.content or ''
            (run_dir / f'{step:02d}-response.txt').write_text(raw, encoding='utf-8')
            record = {'step': step, 'image_size': image_size, 'viewport': viewport,
                      'coordinate_system': 'normalized_0_1000',
                      'planning_mode': 'relocalize' if recovery_mode else 'normal',
                      'model_seconds': round(time.monotonic() - model_started, 3)}
            try:
                data = json.loads(raw)
                action = validate_action(box_to_action(data) if recovery_mode else data)
                record['action'] = action
                if recovery_mode:
                    record['predicted_box'] = data['box']
                if repeated_failed_click(action, history):
                    raise ValueError('This would repeat the same failed click. Reinspect the target edges.')
            except (ValueError, TypeError) as exc:
                record['error'] = str(exc)
                record['feedback'] = str(exc)
                record['executed'] = False
                action = None
            if action is not None:
                print(f'Action: {action}', flush=True)
                if action['action'] in ('click', 'type'):
                    x, y = to_viewport(action['x'], action['y'], image_size, viewport)
                    record['executed_viewport_xy'] = [x, y]
                    print(f'Browser click (CSS pixels): ({x}, {y})', flush=True)
                    pointer = ActionBuilder(driver)
                    pointer.pointer_action.move_to_location(x, y)
                    pointer.pointer_action.click()
                    pointer.perform()
                    record['executed'] = True
                    if action['action'] == 'type':
                        ActionChains(driver).key_down(Keys.CONTROL).send_keys('a').key_up(
                            Keys.CONTROL).send_keys(action['text']).perform()
                # DOM state is used ONLY by the evaluator, never to locate a target.
                state = driver.execute_script('return window.demoResult')
                result['success'] = is_success(state)
                record['verified_success'] = result['success']
                record['feedback'] = ('Task completed.' if result['success'] else
                                      'Task not completed; inspect the next screenshot.')
            driver.save_screenshot(str(run_dir / f'{step:02d}-after.png'))
            history.append(record)
            with (run_dir / 'actions.jsonl').open('a', encoding='utf-8') as log:
                log.write(json.dumps(record, ensure_ascii=False) + '\n')
            if result['success']:
                result['status'] = 'success'
                break
        print('SUCCESS: verified query = GUI Agent.' if result['success'] else
              'NOT COMPLETED: inspect screenshots and actions.jsonl.', flush=True)
    except KeyboardInterrupt:
        result['status'] = 'interrupted'
        result['error'] = 'Interrupted by user.'
        print('\nStopped.')
    except Exception as exc:
        result['status'] = 'error'
        result['error'] = f'{type(exc).__name__}: {exc}'
        (run_dir / 'error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        print(f'ERROR: {result["error"]}\nDetails: {run_dir / "error.txt"}', flush=True)
    finally:
        if task_started is not None:
            result['task_seconds'] = round(time.monotonic() - task_started, 3)
        result['elapsed_seconds'] = round(time.monotonic() - started, 2)
        (run_dir / 'result.json').write_text(
            json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
        if driver is not None:
            try:
                if pause:
                    input('Press Enter to close the test browser...')
            except (KeyboardInterrupt, EOFError):
                pass
            finally:
                try:
                    driver.quit()
                except Exception as exc:
                    print(f'Browser cleanup warning: {exc}', flush=True)
    return result


if __name__ == '__main__':
    raise SystemExit(0 if run()['success'] else 1)
