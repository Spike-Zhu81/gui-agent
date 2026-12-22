"""Seeded local layouts; screenshot-only decisions; independently verified outcomes."""
import argparse
import csv
import json
import random
from datetime import datetime
from pathlib import Path
from statistics import mean

from demo_agent import MODEL, ROOT, VERSION, run


def make_case(seed):
    rng = random.Random(seed)
    return {'seed': seed, 'width': rng.randint(480, 720),
            'x_ratio': round(rng.uniform(0.03, 0.97), 4),
            'y_ratio': round(rng.uniform(0.03, 0.97), 4),
            'input_top': rng.randint(160, 190),
            'button_ratio': round(rng.random(), 4)}


def render_case(case):
    template = (ROOT / 'random_page.html').read_text(encoding='utf-8')
    return template.replace('/*CASE_CONFIG*/', json.dumps(case))


def summarize(rows, planned):
    counts = {status: sum(r['status'] == status for r in rows)
              for status in ('success', 'failed', 'error', 'interrupted')}
    successful = [r for r in rows if r['status'] == 'success']
    durations = [r['task_seconds'] for r in rows if r.get('task_seconds') is not None]
    return {
        'planned': planned, 'attempted': len(rows), 'not_attempted': planned - len(rows),
        'completed': len(rows) == planned and not counts['error'] and not counts['interrupted'],
        'successes': counts['success'], 'failures': counts['failed'],
        'errors': counts['error'], 'interrupted': counts['interrupted'],
        'success_rate_attempted': counts['success'] / len(rows) if rows else None,
        'mean_steps_successful': mean(r['steps'] for r in successful) if successful else None,
        'mean_steps_attempted': mean(r['steps'] for r in rows) if rows else None,
        'mean_task_seconds_attempted': mean(durations) if durations else None,
        'timed_attempts': len(durations),
    }


def save_reports(folder, rows, planned, seed, max_steps):
    summary = summarize(rows, planned)
    summary.update({'model': MODEL, 'version': VERSION, 'seed': seed, 'max_steps': max_steps})
    (folder / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    fields = ['trial', 'seed', 'status', 'steps', 'task_seconds', 'elapsed_seconds', 'error', 'log_dir']
    with (folder / 'results.csv').open('w', encoding='utf-8-sig', newline='') as stream:
        writer = csv.DictWriter(stream, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)
    rate = summary['success_rate_attempted']
    rate_text = f'{rate:.1%}' if rate is not None else '暂无结果'
    report = [
        '# GUI Agent 随机布局测试报告', '',
        f"- 模型：{MODEL}；程序版本：{VERSION}",
        f'- 起始种子：{seed}；每轮最多调用模型 {max_steps} 次',
        f"- 计划 {planned} 轮，已尝试 {len(rows)} 轮，未尝试 {summary['not_attempted']} 轮",
        f"- 成功 {summary['successes']}，任务失败 {summary['failures']}，报错 {summary['errors']}，中断 {summary['interrupted']}",
        f'- 已尝试轮次成功率：{rate_text}',
        f"- 评测是否完整结束：{'是' if summary['completed'] else '否，结果不完整'}",
        f"- 成功轮次平均模型调用数：{summary['mean_steps_successful']}",
        f"- 有任务计时的轮次平均耗时（秒）：{summary['mean_task_seconds_attempted']}", '',
        '步数指模型调用次数，包含无效输出。每轮输入动作可包含点击和输入。',
        '任务耗时从导航至页面开始，到结果/异常为止；不含驱动启动、关闭和回车等待。',
        '首次模型加载可能计入首轮耗时。驱动启动前报错没有任务耗时，详见 timed_attempts。',
        '报错和中断计入已尝试次数，不从成功率分母中删除。',
        '这里只测本地合成布局，不能代表真实网站任务成功率。', '',
        '| 轮次 | 种子 | 状态 | 模型调用数 | 任务秒数 | 日志 |',
        '|---|---|---|---|---|---|',
    ]
    for r in rows:
        report.append(f"| {r['trial']} | {r['seed']} | {r['status']} | {r['steps']} | {r.get('task_seconds')} | {r['log_dir']} |")
    (folder / 'report.md').write_text('\n'.join(report) + '\n', encoding='utf-8')
    return summary


def run_suite(folder, trials=20, seed=42, max_steps=6, runner=run):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    rows = []
    summary = save_reports(folder, rows, trials, seed, max_steps)
    for index in range(trials):
        trial_dir = folder / f'trial-{index + 1:03d}'
        trial_dir.mkdir(exist_ok=False)
        case = make_case(seed + index)
        (trial_dir / 'case.json').write_text(json.dumps(case, indent=2), encoding='utf-8')
        page = trial_dir / 'page.html'
        page.write_text(render_case(case), encoding='utf-8')
        print(f'\n=== Trial {index + 1}/{trials}, seed {case["seed"]} ===', flush=True)
        try:
            result = runner(page_path=page, run_dir=trial_dir, pause=False, max_steps=max_steps)
        except KeyboardInterrupt:
            result = {'status': 'interrupted', 'success': False, 'steps': 0,
                      'task_seconds': None, 'error': 'Interrupted between trials.'}
        except Exception as exc:
            result = {'status': 'error', 'success': False, 'steps': 0,
                      'task_seconds': None, 'error': f'{type(exc).__name__}: {exc}'}
        result.update({'trial': index + 1, 'seed': case['seed'], 'log_dir': trial_dir.name})
        (trial_dir / 'result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        rows.append(result)
        summary = save_reports(folder, rows, trials, seed, max_steps)
        print(f"Result: {result['status']}; successes so far {summary['successes']}/{len(rows)}", flush=True)
        if result['status'] in ('error', 'interrupted'):
            print('Stopped; partial report saved. Check the last trial before retrying.', flush=True)
            break
    return summary


def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError('must be at least 1')
    return number


def main():
    parser = argparse.ArgumentParser(description='Run reproducible random-layout GUI tasks.')
    parser.add_argument('--trials', type=positive_int, default=20)
    parser.add_argument('--seed', type=int, default=42)
    parser.add_argument('--max-steps', type=positive_int, default=6)
    args = parser.parse_args()
    folder = ROOT / 'benchmarks' / datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    print(f'GUI Agent {VERSION}\nReports: {folder}', flush=True)
    summary = run_suite(folder, args.trials, args.seed, args.max_steps)
    rate = summary['success_rate_attempted']
    print(f"\nSuccesses: {summary['successes']}/{summary['attempted']} attempted; planned {args.trials}")
    print(f"Success rate: {rate:.1%}" if rate is not None else 'No trials completed.')
    print(f"Full evaluation completed: {summary['completed']}\nReport: {folder / 'report.md'}")
    return 0 if summary['completed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
