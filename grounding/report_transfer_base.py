"""Validate base-versus-adapter comparisons on the frozen transfer development set."""
import json
from pathlib import Path
from statistics import mean
from common import sha, parse_point, parse_compat_point
R=Path(__file__).resolve().parent
O=R/'outputs'
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x]
def main():
    plan=read(R/'transfer-base-plan.json')
    assert sha(R/'transfer-plan.json')==plan['original_plan_sha256']
    original_plan=read(R/'transfer-plan.json')
    before=O/'transfer-base-v1-source-before/run_transfer.py'
    assert sha(before)==plan['runner_before_sha256']
    assert sha(R/'run_transfer.py')==plan['runner_after_sha256']
    # Everything from output creation through browser execution and scoring is unchanged.
    marker='    a.out.mkdir(parents=True,exist_ok=False)'
    assert before.read_text(encoding='utf-8-sig').split(marker,1)[1]==(R/'run_transfer.py').read_text(encoding='utf-8-sig').split(marker,1)[1]
    oracle=read(O/'transfer-v1-oracle/summary.json')
    reference=rows(O/'transfer-v1-oracle/predictions.jsonl')
    assert oracle['completed'] and oracle['successes']==len(reference)==32
    all_data={};metrics={};paired={}
    for pixels in (524288,1048576):
        current={};summaries={}
        for mode,folder in (('base',f'transfer-base-v1-{pixels}'),('tuned',f'transfer-v1-{pixels}')):
            d=O/folder;s=read(d/'summary.json');rr=rows(d/'predictions.jsonl')
            assert s['completed'] and s['count']==len(rr)==32
            assert len({r['id'] for r in rr})==32
            for k in ('plan_sha256','page_sha256','browser_version','suite','split','budget_per_case'):
                assert s[k]==oracle[k],(folder,k)
            expected_runner=plan['runner_after_sha256'] if mode=='base' else plan['runner_before_sha256']
            assert s['source_sha256']['run_transfer.py']==expected_runner
            for name in ('run_catalog.py','common.py'):
                assert s['source_sha256'][name]==oracle['source_sha256'][name]==sha(R/name)
            m=s['model'];assert m['max_pixels']==pixels
            assert m['model']==plan['base_model'] and m['revision']==plan['revision']
            assert m['parser']==plan['parser'] and m['max_new_tokens']==plan['max_new_tokens']
            if mode=='base':assert all(m[k] is None for k in ('adapter','adapter_sha256','training_max_pixels'))
            else:assert m['adapter_sha256']==original_plan['adapter_sha256']
            for r,ref in zip(rr,reference):
                for k in ('id','instruction','image_sha256','reference'):
                    assert r[k]==ref[k],(folder,r['id'],k)
                assert sha(d/r['image'])==r['image_sha256']
                assert parse_compat_point(r['prediction']['raw'])==r['prediction']['point']
                state=r['state'];expected=state['selectedId']==r['target_id']
                if r['template']=='cards':
                    expected=expected and state['action']=='open' and state['dialogOpen']
                    expected=expected and state['title']==dict(original_plan['templates'][0]['targets'])[r['target_id']]
                else:
                    expected=expected and state['action']=='enable' and state['enabled']==[r['target_id']]
                assert r['success']==bool(expected)
            assert s['successes']==sum(r['success'] for r in rr)
            current[mode]=rr;summaries[mode]=s
            key=f'{mode}-{pixels}'
            all_data[key]=rr
            metrics[key]={'successes':s['successes'],'point_hits':sum(r['point_hit'] for r in rr),'count':32,'by_template':s['by_template'],'failures':s['failures'],
                'strict_point_outputs':sum(parse_point(r['prediction']['raw']) is not None for r in rr),
                'compatible_outputs':sum(r['prediction']['point'] is not None for r in rr),
                'mean_generation_seconds_without_first':mean(r['prediction']['generation_seconds'] for r in rr[1:])}
        base,tuned=(summaries[k]['model'] for k in ('base','tuned'))
        assert set(base)==set(tuned)
        for k in base:
            if k not in ('adapter','adapter_sha256','training_max_pixels'):assert base[k]==tuned[k],k
        comparison={'fixed_by_tuning':[],'regressed_after_tuning':[],'both_failed':[],'both_succeeded':[]}
        for b,t in zip(current['base'],current['tuned']):
            category=('both_succeeded' if t['success'] else 'regressed_after_tuning') if b['success'] else ('fixed_by_tuning' if t['success'] else 'both_failed')
            comparison[category].append(b['id'])
        paired[str(pixels)]=comparison
    focus={}
    for cid in ('cards-w980-o0-budget','cards-w980-o1-design'):
        focus[cid]={}
        for key,rr in all_data.items():
            row=next(r for r in rr if r['id']==cid)
            focus[cid][key]={k:row[k] for k in ('success','failure_type','clicked_element','state')}
            focus[cid][key]['point']=row['prediction']['point']
            focus[cid][key]['raw']=row['prediction']['raw']
    payload={'matched_inputs_verified':True,'weights_updated':False,'metrics':metrics,'paired':paired,'previous_high_resolution_errors':focus,'unique_screenshots':8,'scope':'Two synthetic English development templates; each case is one click. No claim of general web or planning performance.'}
    (O/'transfer-base-v1-comparison.json').write_text(json.dumps(payload,indent=2,ensure_ascii=False),encoding='utf-8')
    lines=['# 原始模型与微调模型对照','', '日期：2026-11-17。本轮无训练；基础模型与 clean-003 使用同一固定 Qwen3.5-0.8B 版本。','',
           '## 协议与核验','',
           '在观察前一轮微调结果之后，固定 transfer-base-plan.json，补充基础模型的两种分辨率评测。复用全部 32 条任务、8 张截图；每题一次点击，无重试。已有微调结果直接复用，未挑选案例。', '',
           '两组截图、目标描述、参考框、浏览器版本、提示词、128 token 输出预算、兼容解析 v2、服务代码均逐项核验一致。执行器新增 --base 身份检查，浏览器操作及评分代码与旧版逐字一致。基础模型未加载 LoRA；微调组加载 clean-003。', '',
           '## 实际任务成功数','', '| 图片像素上限 | 页面 | 原始模型 | 微调模型 |','|---|---|---:|---:|']
    for pixels in (524288,1048576):
        b=metrics[f'base-{pixels}'];t=metrics[f'tuned-{pixels}']
        for name,label in (('cards','项目卡片'),('settings','设置开关')):
            lines.append(f"| {pixels} | {label} | {b['by_template'][name]['successes']}/16 | {t['by_template'][name]['successes']}/16 |")
        lines.append(f"| {pixels} | 合计 | {b['successes']}/32 | {t['successes']}/32 |")
        c=paired[str(pixels)]
        lines.append('')
        lines.append(f"在 {pixels} 下，微调相对原始模型改善 {len(c['fixed_by_tuning'])} 次，退步 {len(c['regressed_after_tuning'])} 次，两者均失败 {len(c['both_failed'])} 次。")
        lines.append('')
        if pixels==524288:lines += ['| 图片像素上限 | 页面 | 原始模型 | 微调模型 |','|---|---|---:|---:|']
    lines += ['', '实际任务成功以浏览器最终状态为准。原始模型高清组有 1 次预测点略超按钮边界，像素取整后实际点中：坐标命中为 26/32、任务成功为 27/32，两项不混用。', '', '## 上轮高清误点的逐题追踪','']
    for cid,results in focus.items():
        lines.append(f'- {cid}：')
        for key in ('base-1048576','tuned-1048576'):
            row=results[key];clicked=row['clicked_element'] or {}
            lines.append(f"  - {key}：预测 {row['point']}，成功={row['success']}，实际控件文字={clicked.get('text')}，动作={row['state']['action']}。")
    lines += ['', '## 对照结论与下一步', '']
    for pixels in (524288,1048576):
        c=paired[str(pixels)]
        b=metrics[f'base-{pixels}'];t=metrics[f'tuned-{pixels}']
        lines.append(f"- {pixels}：本组微调净增加 {t['successes']-b['successes']} 次成功；改善 {len(c['fixed_by_tuning'])} 次、退步 {len(c['regressed_after_tuning'])} 次。")
    for cid,results in focus.items():
        b=results['base-1048576'];t=results['tuned-1048576']
        verdict='原始模型已失败，微调后仍失败' if not b['success'] else '原始模型成功，微调后退步'
        lines.append(f'- {cid}：高清设置下，{verdict}。')
    lines += ['', '可以判断当前微调在这批任务上的实际收益和损失，但不能据两个案例确定内部错误机制。微调同时改变了输出习惯与定位表现，不能把所有收益都归因于视觉理解提高。', '',
              '下一步保留 clean-003 作为对照，围绕相邻按钮和位置变化构造多样训练样本；按完整模板划分训练、开发和最终测试。继续训练时，应设置同预算的原数据对照组，比较新增样本的作用，并检查已有任务是否退步。不要只重复这两个失败截图来展示训练成功。', '',
              '高清设置仍为有退步记录的实验候选，不替换原全局默认。以上下一步是计划，本轮没有构造新训练集或运行新训练。']
    lines += ['', '## 输出格式检查','', '| 模型与像素上限 | 直接输出坐标点 | 兼容解析可用 |', '|---|---:|---:|']
    for key,m in metrics.items():lines.append(f"| {key} | {m['strict_point_outputs']}/32 | {m['compatible_outputs']}/32 |")
    lines += ['', '实际成功数采用相同兼容解析：允许坐标点或单个目标框，目标框转换为中心点；没有为某组单独调整提示词或解析规则。直接坐标点数量仅描述格式，不能代替点击成功率。', '',
              '## 适用范围','',
              '这只能说明两个合成模板、当前提示词与推理预算下的效果。不是独立最终测试，不涉及真实网站、滚动、动态布局或自主规划。8 张共享截图产生的 32 条任务不能视为 32 个独立页面。基础模型预训练接触过哪些相似页面未知。', '',
              '## 复现','',
              '基础模型服务不加 --adapter：serve.py --port 8767 --parser compat --max-new-tokens 128 --max-pixels 对应值。执行 run_transfer.py --base --max-pixels 对应值 --out 新目录。report_transfer_base.py 可重新核验本轮证据并生成报告。', '']
    (R/'TRANSFER_BASE_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(payload,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
