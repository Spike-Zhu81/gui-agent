"""Run one screenshot-driven multi-field form task on Windows Edge."""
import argparse
import hashlib
import json
import time
import traceback
from datetime import datetime
from pathlib import Path

from demo_agent import MODEL, ROOT, to_viewport, validate_action
from form_task import (EXPECTED, FORM_VERSION, accepts_text,
                       evaluate_submission, needs_recovery, repeat_without_change,
                       recovery_reason)
from form_workflow import (INSPECT_FORM, choose_goal, goal_satisfied, goal_schema,
                           goal_prompt, validate_type_target, validate_goal_action)
from recovery import box_to_action


def perform_action(driver, action, image_size, viewport, goal):
    from selenium.webdriver.common.actions.action_builder import ActionBuilder
    from selenium.webdriver.common.action_chains import ActionChains
    from selenium.webdriver.common.keys import Keys

    if action['action'] == 'done':
        return None
    x, y = to_viewport(action['x'], action['y'], image_size, viewport)
    pointer = ActionBuilder(driver)
    pointer.pointer_action.move_to_location(x, y)
    pointer.pointer_action.click()
    pointer.perform()
    if action['action'] == 'type':
        # Guard only: the clicked control is checked, never located by DOM selectors.
        focused = driver.switch_to.active_element
        if not accepts_text(focused.tag_name, focused.get_attribute('type') or '',
                            bool(focused.get_property('readOnly')),
                            bool(focused.get_property('disabled'))):
            raise ValueError('Click did not focus an editable text field; no text was sent.')
        # Verify identity BEFORE Ctrl+A so a misplaced click cannot overwrite another field.
        validate_type_target(goal, focused.get_attribute('name'))
        ActionChains(driver).key_down(Keys.CONTROL).send_keys('a').key_up(
            Keys.CONTROL).send_keys(action['text']).perform()
        if focused.get_property('value') != action['text']:
            raise ValueError('Typed value did not match the current subtask; inspect the field again.')
    return [x, y]


def write_report(folder, result):
    evaluation = result['evaluation']
    def cell(value):
        return str(value).replace('|', '\\|').replace('\n', ' ')
    lines = ['# 多字段表单测试结果', '',
             f"- 状态：{result['status']}",
             f"- 模型：{result['model']}；版本：{result['version']}",
             '- 模式：固定字段顺序引导；模型看截图定位，页面字段状态用于核验和推进。',
             f"- 模型调用次数：{result['steps']}",
             f"- 重新定位调用次数：{result['recovery_calls']}",
             f"- 任务耗时（秒）：{result['task_seconds']}",
             f"- 页面是否接受提交：{evaluation['submitted']}", '',
             '| 字段 | 目标值 | 当前值 | 最后提交值 | 提交值匹配 |', '|---|---|---|---|---|']
    for key, expected in EXPECTED.items():
        lines.append(f"| {key} | {cell(expected)} | {cell(result['current_values'].get(key, ''))} | {cell(evaluation['actual'].get(key, ''))} | {'是' if evaluation['checks'][key] else '否'} |")
    lines.extend(['', '仅当页面接受提交且四个字段全部精确匹配时，任务才算成功。',
                  '步数指模型调用次数。任务耗时不包含驱动启动、关闭及回车等待。',
                  '本次为本地模拟表单，不向外部网站提交任何资料。'])
    if result.get('error'):
        lines.extend(['', '运行异常：' + result['error']])
    (folder / 'report.md').write_text('\n'.join(lines) + '\n', encoding='utf-8')


def run_form(max_steps=16, pause=True):
    folder = ROOT / 'form_runs' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    folder.mkdir(parents=True)
    (folder / 'task.json').write_text(json.dumps(EXPECTED, indent=2), encoding='utf-8')
    print(f'GUI Agent {FORM_VERSION}\nLogs: {folder}', flush=True)
    print('Task: ' + json.dumps(EXPECTED), flush=True)
    result = {'version': FORM_VERSION, 'model': MODEL, 'status': 'failed', 'success': False,
              'planning_mode': 'workflow_guided_with_dom_verification',
              'current_values': {},
              'steps': 0, 'recovery_calls': 0, 'task_seconds': None,
              'evaluation': evaluate_submission(None)}
    driver = None
    task_started = None
    started = time.monotonic()
    history = []
    try:
        from ollama import Client
        from PIL import Image
        from selenium import webdriver

        client = Client(host='http://127.0.0.1:11434', timeout=180)
        if MODEL not in [item.model for item in client.list().models]:
            raise RuntimeError(f'Model {MODEL} is not installed in Ollama.')
        print('Opening Edge...', flush=True)
        driver = webdriver.Edge(options=webdriver.EdgeOptions())
        driver.set_page_load_timeout(30)
        driver.set_window_size(1100, 800)
        page_url = (ROOT / 'form_page.html').as_uri()
        task_started = time.monotonic()
        driver.get(page_url)
        for step in range(1, max_steps + 1):
            if driver.current_url != page_url:
                raise RuntimeError('Browser left the local form page; stopping.')
            live_state = driver.execute_script(INSPECT_FORM)
            goal = choose_goal(live_state, EXPECTED)
            result['current_values'] = live_state['values']
            if goal['stage'] == 'complete':
                result['evaluation'] = evaluate_submission(live_state['submission'])
                result['success'] = True
                result['status'] = 'success'
                break
            result['steps'] = step
            screenshot = folder / f'{step:02d}-before.png'
            driver.save_screenshot(str(screenshot))
            before = screenshot.read_bytes()
            with Image.open(screenshot) as im:
                image_size = im.size
            viewport = driver.execute_script('return [innerWidth, innerHeight]')
            reason = recovery_reason(history)
            same_goal = bool(history and history[-1].get('goal') == goal)
            recovery = bool(reason == 'visual_cycle' or
                            (same_goal and needs_recovery(history) and not history[-1].get('goal_completed')))
            if not recovery:
                reason = None
            field_retry = goal['field'] if recovery and goal['action'] == 'type' else None
            result['recovery_calls'] += int(recovery)
            prompt = goal_prompt(image_size, goal, history, recovery, EXPECTED)
            (folder / f'{step:02d}-prompt.txt').write_text(prompt, encoding='utf-8')
            mode = 'relocalize' if recovery else 'normal'
            if recovery:
                print(f'Recovery: {reason}' + (f' ({field_retry})' if field_retry else ''), flush=True)
            print(f"Step {step}/{max_steps} ({mode}): {goal['stage']}", flush=True)
            model_started = time.monotonic()
            response = client.chat(model=MODEL,
                messages=[{'role': 'user', 'content': prompt, 'images': [str(screenshot)]}],
                format=goal_schema(goal, recovery), think=False,
                options={'temperature': 0, 'num_ctx': 4096, 'num_predict': 256})
            model_seconds = round(time.monotonic() - model_started, 3)
            raw = response.message.content or ''
            (folder / f'{step:02d}-response.txt').write_text(raw, encoding='utf-8')
            record = {'step': step, 'planning_mode': mode, 'model_seconds': model_seconds, 'goal': goal,
                      'image_size': image_size, 'viewport': viewport,
                      'before_sha256': hashlib.sha256(before).hexdigest(),
                      'recovery_reason': reason, 'retry_field': field_retry,
                      'coordinate_system': 'normalized_0_1000', 'executed': False}
            try:
                data = json.loads(raw)
                action = validate_action(box_to_action(data) if recovery else data)
                record['action'] = action
                validate_goal_action(action, goal)
                if recovery:
                    record['predicted_box'] = data['box']
                if repeat_without_change(action, history):
                    raise ValueError('Same action previously produced no visual change. Reinspect its target.')
                print(f'Action: {action}', flush=True)
                # Log intended position even when a subsequent typing guard rejects input.
                if action['action'] != 'done':
                    record['requested_viewport_xy'] = list(to_viewport(
                        action['x'], action['y'], image_size, viewport))
                position = perform_action(driver, action, image_size, viewport, goal)
                record['executed'] = action['action'] != 'done'
                if position is not None:
                    record['executed_viewport_xy'] = position
            except (ValueError, TypeError) as exc:
                record['error'] = str(exc)
                print(f'Action rejected: {exc}', flush=True)
            # The controller checks DOM state; the model receives only the next goal and screenshot.
            live_state = driver.execute_script(INSPECT_FORM)
            evaluation = evaluate_submission(live_state['submission'])
            result['current_values'] = live_state['values']
            record['current_values'] = live_state['values']
            record['goal_completed'] = goal_satisfied(goal, live_state, EXPECTED)
            result['evaluation'] = evaluation
            result['success'] = evaluation['success']
            record['evaluation'] = evaluation
            record['verified_success'] = evaluation['success']
            after_path = folder / f'{step:02d}-after.png'
            driver.save_screenshot(str(after_path))
            after = after_path.read_bytes()
            record['after_sha256'] = hashlib.sha256(after).hexdigest()
            record['visual_changed'] = before != after
            record['feedback'] = (record.get('error') or ('Task verified complete.' if result['success']
                else 'Current subtask verified; proceed to the next controller goal.' if record['goal_completed']
                else 'Current subtask is not verified. Reinspect its target in the screenshot.'
                if record['visual_changed'] else 'No visible change detected; recheck the target and current values.'))
            record['cycle_active'] = recovery_reason(history + [record]) == 'visual_cycle'
            if record['cycle_active']:
                record['feedback'] = ('Repeated open/close visual cycle detected. If the Category option list '
                                      'is visible, click the Feature request option row, not the header.')
            history.append(record)
            with (folder / 'actions.jsonl').open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(record, ensure_ascii=False) + '\n')
            if result['success']:
                result['status'] = 'success'
                break
        print('SUCCESS: submitted form matches all 4 fields.' if result['success'] else
              'NOT COMPLETED: inspect report.md and step screenshots.', flush=True)
    except KeyboardInterrupt:
        result['status'] = 'interrupted'
        result['error'] = 'Interrupted by user.'
        print('\nStopped; partial logs will be saved.', flush=True)
    except Exception as exc:
        result['status'] = 'error'
        result['error'] = f'{type(exc).__name__}: {exc}'
        (folder / 'error.txt').write_text(traceback.format_exc(), encoding='utf-8')
        print('ERROR: ' + result['error'], flush=True)
    finally:
        if task_started is not None:
            result['task_seconds'] = round(time.monotonic() - task_started, 3)
        result['elapsed_seconds'] = round(time.monotonic() - started, 3)
        (folder / 'result.json').write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding='utf-8')
        write_report(folder, result)
        print(f"Report: {folder / 'report.md'}", flush=True)
        if driver is not None:
            try:
                if pause:
                    input('Press Enter to close the form browser...')
            except (EOFError, KeyboardInterrupt):
                pass
            finally:
                try:
                    driver.quit()
                except Exception as exc:
                    print(f'Browser cleanup warning: {exc}', flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description='Run one local multi-field form task.')
    parser.add_argument('--max-steps', type=int, default=16)
    parser.add_argument('--no-pause', action='store_true')
    args = parser.parse_args()
    if args.max_steps < 1:
        parser.error('--max-steps must be at least 1')
    return 0 if run_form(args.max_steps, not args.no_pause)['success'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
