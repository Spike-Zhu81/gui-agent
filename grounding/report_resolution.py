"""Validate matched resolution runs and regenerate the development report."""
import hashlib
import json
from pathlib import Path
from statistics import mean

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'outputs'
PIXELS = (262144, 524288, 1048576)

def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def rows(path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8-sig').splitlines() if line]

def main():
    summaries = {p: read(OUT / f'resolution-v1-{p}/summary.json') for p in PIXELS}
    records = {p: rows(OUT / f'resolution-v1-{p}/predictions.jsonl') for p in PIXELS}
    oracle = read(OUT / 'resolution-v1-oracle/summary.json')
    assert oracle['completed'] and oracle['successes'] == 24
    ref = summaries[524288]
    constant_model = ('model', 'revision', 'adapter_sha256', 'training_max_pixels', 'min_pixels',
                      'patch_size', 'merge_size', 'parser', 'parser_version', 'max_new_tokens',
                      'prompt_sha256', 'source_sha256')
    for p in PIXELS:
        s = summaries[p]
        assert s['completed'] and s['count'] == len(records[p]) == 24
        assert s['model']['max_pixels'] == p
        for key in ('page_sha256', 'suite', 'split', 'budget_per_case', 'browser_version'):
            assert s[key] == ref[key], key
        for key in constant_model:
            assert s['model'][key] == ref['model'][key], key
        for row, base in zip(records[p], records[524288]):
            for key in ('id', 'instruction', 'image_sha256', 'reference'):
                assert row[key] == base[key], (p, row['id'], key)
            raw = (OUT / f'resolution-v1-{p}' / row['image']).read_bytes()
            assert hashlib.sha256(raw).hexdigest() == row['image_sha256']
            assert row['prediction']['image_info']['original_size'] == row['coordinate_trace']['screenshot_size']
    old = rows(OUT / 'catalog-v1-clean-compat/predictions.jsonl')
    assert len(old) == 24
    for a, b in zip(old, records[524288]):
        assert all(a[k] == b[k] for k in ('id', 'image_sha256', 'success'))
        assert a['prediction']['point'] == b['prediction']['point']
    metrics = []
    for p in PIXELS:
        rr = records[p]
        metrics.append({
            'max_pixels': p,
            'successes': sum(r['success'] for r in rr),
            'point_hits': sum(r['point_hit'] for r in rr),
            'by_width': {str(w): sum(r['success'] for r in rr if r['width'] == w) for w in (980, 1400)},
            'processed_sizes': {str(w): sorted({tuple(r['prediction']['image_info']['processed_size']) for r in rr if r['width'] == w}) for w in (980, 1400)},
            'mean_generation_seconds_without_first': mean(r['prediction']['generation_seconds'] for r in rr[1:]),
            'peak_allocated_gib': max(r['prediction']['peak_allocated_gib'] for r in rr),
            'max_rounding_error_css': max(abs(v) for r in rr for v in r['coordinate_trace']['rounding_error_css']),
        })
    forms = {}
    for p in (524288, 1048576):
        forms[str(p)] = {}
        for w in (980, 1100, 1400):
            result = read(OUT / f'resolution-v1-form-{p}-{w}/result.json')
            assert 'error' not in result, result
            assert result['model'] == summaries[p]['model']
            assert result['browser_version'] == ref['browser_version']
            forms[str(p)][str(w)] = {'success': result['success'], 'steps': result['steps'], 'stopped_reason': result.get('stopped_reason')}
    for w in (980, 1100, 1400):
        initial = [(OUT / f'resolution-v1-form-{p}-{w}/01.png').read_bytes() for p in (524288, 1048576)]
        assert initial[0] == initial[1], ('form initial screenshot mismatch', w)
    payload = {'date': '2026-11-17', 'weights_updated': False, 'matched_inputs_verified': True,
               'old_524288_predictions_reproduced': True, 'oracle_successes': 24,
               'metrics': metrics, 'forms': forms,
               'scope': 'Development only: one catalog template, four unique catalog screenshots, 24 instructions; one form template at three widths.'}
    (OUT / 'resolution-v1-comparison.json').write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding='utf-8')
    lines = ['# 截图分辨率对照实验', '', '日期：2026-11-17。使用 clean-003 LoRA 权重，本轮没有训练或更新模型。', '',
             '## 方法与一致性', '',
             '仅改变推理图片像素上限；训练上限仍为 524288。固定兼容解析 v2、128 token 预算、提示词、模型和浏览器版本。逐题核验截图文件哈希、目标描述和参考框一致。原 524288 设置的 24 个预测点与之前完全一致。', '',
             '商品列表每题只允许一次模型定位和一次点击，打开正确商品详情才算成功。DOM 参考框只用于评分，不输入模型。正确按钮中心的执行检查为 24/24。', '',
             '## 商品列表结果', '',
             '| 图片像素上限 | 窄窗口 980 | 宽窗口 1400 | 总成功 | 平均生成时间（秒） | 峰值已分配显存（GiB） |',
             '|---|---:|---:|---:|---:|---:|']
    for m in metrics:
        lines.append(f"| {m['max_pixels']} | {m['by_width']['980']}/12 | {m['by_width']['1400']}/12 | {m['successes']}/24 | {m['mean_generation_seconds_without_first']:.3f} | {m['peak_allocated_gib']:.3f} |")
    lines += ['', '生成时间排除各服务的第一次冷启动请求；这是单次顺序运行，不是严格性能基准。显存仅为 PyTorch 已分配内存峰值，不包含桌面及其他程序。', '', '## 实际输入尺寸与坐标', '']
    for m in metrics:
        lines.append(f"- 上限 {m['max_pixels']}：窄窗口处理后 {m['processed_sizes']['980']}；宽窗口处理后 {m['processed_sizes']['1400']}。")
    error = max(m['max_rounding_error_css'] for m in metrics)
    lines += ['', f'原截图分别为 956×661 和 1376×661。像素上限不是固定输出尺寸。所有点击的坐标换算取整误差最大为 {error:.3f} CSS 像素；未发现额外比例换算偏差。', '',
              '原设置的窄窗口 Blue backpack 预测 [856,275]，高分辨率预测 [910,272]；前者落在按钮左侧，后者命中。提高上限同时改变细节保留和图像网格，不能据此断言已区分文字清晰度与模型位置敏感性的贡献。', '',
              '## 旧表单复查', '', '| 图片像素上限 | 980 | 1100 | 1400 |', '|---|---|---|---|']
    for p, cases in forms.items():
        states = ['成功' if cases[str(w)]['success'] else '失败' for w in (980, 1100, 1400)]
        lines.append('| ' + p + ' | ' + ' | '.join(states) + ' |')
    lines += ['', '表单按固定工作流程执行，模型负责定位，DOM 检查输入字段和最终提交；这些结果不代表自主规划能力。', '',
              '## 适用范围与下一步', '',
              '四张商品截图是开发集，24 条指令并非 24 个独立页面。提高分辨率在该商品列表有效，不能把 24/24 写成通用网页成功率。没有利用公共测试集选择本轮设置。', '',
              '默认参数保持 524288，保留历史复现条件。后续把 1048576 作为候选设置，与 524288 在提前固定的新页面模板上比较；页面按模板隔离，开发完成后再使用未参与调整的最终测试模板。', '',
              '复现：在 WSL 模型目录运行 serve.py，指定 --adapter outputs/clean-003/adapter --port 8767 --parser compat --max-new-tokens 128 --max-pixels 对应值；在 Windows 运行 run_catalog.py --port 8767 --out 一个新的 E 盘目录。表单使用 run_form_grounded.py --port 8767 --width 对应宽度 --out 新目录。', '',
              '原始证据位于 outputs/resolution-v1-*，结构化对比位于 outputs/resolution-v1-comparison.json。运行 report_resolution.py 可重新核验并生成本报告。', '']
    (ROOT / 'RESOLUTION_REPORT.md').write_text('\n'.join(lines), encoding='utf-8')
    print(json.dumps(payload, indent=2, ensure_ascii=False))

if __name__ == '__main__':
    main()
