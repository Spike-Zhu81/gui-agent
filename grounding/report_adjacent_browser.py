"""Audit post-training browser regressions against the frozen clean-003 runs."""
import json
from pathlib import Path
from common import sha
R=Path(__file__).resolve().parent;O=R/'outputs'
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x]
def main():
    plan=read(R/'adjacent-browser-plan.json');task=read(R/'transfer-plan.json')
    assert sha(R/'run_adjacent_transfer.py')==plan['runner_sha256']
    assert sha(R/'transfer-plan.json')==plan['task_plan_sha256']
    original=O/'transfer-base-v1-source-before/run_transfer.py'
    marker='    records=[]'
    assert original.read_text(encoding='utf-8-sig').split(marker,1)[1]==(R/'run_adjacent_transfer.py').read_text(encoding='utf-8-sig').split(marker,1)[1]
    metrics={};pred={};changes={}
    for pixels in plan['max_pixels']:
        reference=read(O/f'transfer-v1-{pixels}/summary.json')
        expected=rows(O/f'transfer-v1-{pixels}/predictions.jsonl')
        for arm in ('baseline','control','mixed'):
            folder=O/(f'transfer-v1-{pixels}' if arm=='baseline' else f'adjacent-v1-browser-{arm}-{pixels}')
            s=read(folder/'summary.json');rr=rows(folder/'predictions.jsonl')
            assert s['completed'] and s['count']==len(rr)==32
            for k in ('plan_sha256','page_sha256','browser_version','suite','split','budget_per_case'):assert s[k]==reference[k],(arm,k)
            assert s['model']['max_pixels']==pixels
            for k,v in reference['model'].items():
                if k not in ('adapter','adapter_sha256'):assert s['model'][k]==v,(arm,k)
            if arm!='baseline':
                assert s['model']['adapter_sha256']==plan['models'][arm]
                assert s['source_sha256']['run_adjacent_transfer.py']==plan['runner_sha256']
            for row,ref in zip(rr,expected):
                for k in ('id','instruction','image_sha256','reference'):assert row[k]==ref[k],(arm,row['id'],k)
                assert sha(folder/row['image'])==row['image_sha256']
                state=row['state'];expected_success=state['selectedId']==row['target_id']
                if row['template']=='cards':expected_success=expected_success and state['action']=='open' and state['dialogOpen'] and state['title']==dict(task['templates'][0]['targets'])[row['target_id']]
                else:expected_success=expected_success and state['action']=='enable' and state['enabled']==[row['target_id']]
                assert row['success']==bool(expected_success)
            key=f'{arm}-{pixels}';pred[key]=rr
            metrics[key]={'successes':sum(r['success'] for r in rr),'count':32,'by_template':s['by_template'],'failures':s['failures']}
        changes[str(pixels)]={}
        for compare in ('baseline','control'):
            a,b=pred[f'{compare}-{pixels}'],pred[f'mixed-{pixels}']
            changes[str(pixels)][f'mixed_vs_{compare}']={'improved':[x['id'] for x,y in zip(a,b) if not x['success'] and y['success']], 'regressed':[x['id'] for x,y in zip(a,b) if x['success'] and not y['success']]}
    focus={cid:{k:{'success':next(r for r in rr if r['id']==cid)['success'],'action':next(r for r in rr if r['id']==cid)['state']['action']} for k,rr in pred.items()} for cid in ('cards-w980-o0-budget','cards-w980-o1-design')}
    payload={'matched_inputs_verified':True,'metrics':metrics,'paired_changes':changes,'previous_errors':focus,'default_adapter_changed':False}
    (O/'adjacent-v1-browser-comparison.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
    lines=['# 专项训练后的浏览器复查','', '日期：2026-11-17。四次新运行各 32 条任务，复用原 clean-003 两次运行作为参照。','',
           '截图、指令、参考框、浏览器版本、服务代码、输出预算、兼容解析与一次点击规则均一致。执行器只改变适配器身份检查；浏览器操作及评分部分与历史版本逐字相同。实际点击后的页面状态重新核算通过。','',
           '| 像素上限 | clean-003 | 原数据续训 | 混合新数据续训 |','|---|---:|---:|---:|']
    for pixels in plan['max_pixels']:
        lines.append('| '+str(pixels)+' | '+' | '.join(f"{metrics[f'{arm}-{pixels}']['successes']}/32" for arm in ('baseline','control','mixed'))+' |')
    lines += ['', '## 逐题得失','']
    for pixels,cc in changes.items():
        for name,c in cc.items():lines.append(f"- {pixels} / {name}：改善 {len(c['improved'])}，退步 {len(c['regressed'])}。退步题：{', '.join(c['regressed']) or '无'}。")
    lines += ['', '## 两个历史误点','']
    for cid,record in focus.items():
        lines.append('- '+cid+'：')
        for arm in ('baseline','control','mixed'):
            value=record[f'{arm}-1048576'];lines.append(f"  - 高清 {arm}：成功={value['success']}，实际动作={value['action']}。")
    lines += ['', '## 决策','',
              '这批浏览器任务已反复观察，是开发回归，不是独立最终测试。必须与新布局及原公共验证一起评估。混合组原公共验证为 52/128，低于 clean-003 的 56/128，因此保留 clean-003 默认权重，新适配器作为实验结果保存。', '',
              '进一步训练前应先降低旧任务退步：调整新旧数据比例或学习幅度，并保持相同预算对照。不能把新布局的离线提升直接称为整体 Agent 能力提升。', '',
              '报告文件：ADJACENT_REPORT.md 汇总训练、隔离与离线验证；本报告补充实际浏览器任务。原始记录见 outputs/adjacent-v1-browser-*。', '']
    (R/'ADJACENT_BROWSER_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(payload,indent=2))
if __name__=='__main__':main()
