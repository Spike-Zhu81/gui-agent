"""Audit paired transfer experiments without selecting or discarding cases."""
import json
from pathlib import Path
from statistics import mean
from common import sha
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'outputs'
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(s) for s in p.read_text(encoding='utf-8-sig').splitlines() if s]
def main():
    names=('oracle','524288','1048576')
    summaries={n:read(OUT/f'transfer-v1-{n}/summary.json') for n in names}
    data={n:rows(OUT/f'transfer-v1-{n}/predictions.jsonl') for n in names}
    for n in names:
        s=summaries[n]
        assert s['completed'] and s['count']==len(data[n])==32
        assert len({r['id'] for r in data[n]})==32
        for k in ('plan_sha256','page_sha256','source_sha256','budget_per_case','browser_version','suite','split'):
            assert s[k]==summaries['oracle'][k],(n,k)
        assert s['plan_sha256']==sha(ROOT/'transfer-plan.json')
        for r,oracle in zip(data[n],data['oracle']):
            for k in ('id','instruction','image_sha256','reference'):
                assert r[k]==oracle[k],(n,r['id'],k)
            assert sha(OUT/f'transfer-v1-{n}'/r['image'])==r['image_sha256']
        assert s['successes']==sum(r['success'] for r in data[n])
    assert summaries['oracle']['successes']==32
    a,b=(summaries[n]['model'] for n in ('524288','1048576'))
    assert set(a)==set(b)
    for k in a:
        if k!='max_pixels':assert a[k]==b[k],k
    assert a['max_pixels']==524288 and b['max_pixels']==1048576
    metrics={}
    for n in ('524288','1048576'):
        rr=data[n]
        metrics[n]={
            'successes':sum(r['success'] for r in rr),
            'by_template_width':{f'{t}-{w}':sum(r['success'] for r in rr if r['template']==t and r['width']==w) for t in ('cards','settings') for w in (980,1400)},
            'mean_generation_seconds_without_first':mean(r['prediction']['generation_seconds'] for r in rr[1:]),
            'peak_allocated_gib':max(r['prediction']['peak_allocated_gib'] for r in rr),
            'failures':summaries[n]['failures']}
    fixed=[];regressed=[];persistent=[]
    for low,high in zip(data['524288'],data['1048576']):
        if not low['success'] and high['success']:fixed.append(low['id'])
        if low['success'] and not high['success']:regressed.append(low['id'])
        if not low['success'] and not high['success']:persistent.append(low['id'])
    payload={'matched_inputs_verified':True,'no_weight_updates':True,'metrics':metrics,'fixed':fixed,'regressed':regressed,'persistent_failures':persistent,
             'unique_screenshots':len({r['image_sha256'] for r in data['oracle']}),'scope':'Two synthetic development templates; single-click localization, no autonomous planning or real website generalization claim.'}
    (OUT/'transfer-v1-comparison.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
    lines=['# 新页面模板验证','', '日期：2026-11-17。继续使用 clean-003 权重，没有训练。','',
           '## 固定协议','',
           '项目卡片和设置开关两个新模板，各 4 个目标、2 种顺序、2 个窗口宽度，总计 32 条指令、8 张不同截图。全部任务在模型推理前写入 transfer-plan.json 并固定页面哈希。页面均为本地合成英文页面。', '',
           '原设置为 524288 像素上限，候选设置为 1048576。其他模型、权重、提示词、解析、输出预算、浏览器版本相同。逐题确认图片文件哈希、参考框、描述完全一致，正确中心点击验证为 32/32。', '',
           '每题仅一次点击，无重试、坐标补偿或回退。项目卡片必须打开正确项目弹窗；开关必须只启用目标设置。DOM 只用于构造评分参考和验证结果，模型仅看到截图与目标描述。', '',
           '## 成功数','', '| 页面与窗口宽度 | 原设置 | 高清晰度 |', '|---|---:|---:|']
    for t,label in (('cards','项目卡片'),('settings','设置开关')):
        for w in (980,1400):
            key=f'{t}-{w}'
            lines.append(f"| {label} {w} | {metrics['524288']['by_template_width'][key]}/8 | {metrics['1048576']['by_template_width'][key]}/8 |")
    lines += [f"| 合计 | {metrics['524288']['successes']}/32 | {metrics['1048576']['successes']}/32 |", '',
              f'逐题比较：改善 {len(fixed)} 次，退步 {len(regressed)} 次，两种设置均失败 {len(persistent)} 次。','', '## 失败记录','']
    for category,ids in (('高清后退步',regressed),('两组都失败',persistent)):
        lines.append(f'- {category}：'+(', '.join(ids) if ids else '无')+'。')
    for n in ('524288','1048576'):
        m=metrics[n]
        lines.append(f"- {n}：失败分类 {m['failures']}；排除首次请求后的平均生成时间 {m['mean_generation_seconds_without_first']:.3f} 秒，PyTorch 已分配显存峰值 {m['peak_allocated_gib']:.3f} GiB。")
    lines += ['', '## 具体错误与决策', '']
    for low, high in zip(data['524288'], data['1048576']):
        if low['success'] and not high['success']:
            clicked = high['clicked_element'] or {}
            lines.append(f"- {high['id']}：原设置预测 {low['prediction']['point']} 成功；高清预测 {high['prediction']['point']}，实际点到 {clicked.get('text')}，页面动作是 {high['state']['action']}。")
    if regressed:
        lines += ['', '高清设置存在已成功任务的退步，因此不替换全局默认设置。它在商品列表和开关上有收益，在本轮项目卡片上有代价；结果不支持分辨率越高越好的结论。', '',
                  '本轮两个退步案例均位于窄窗口右下卡片，且高清预测相同坐标。空间位置敏感性是待验证假设，尚不能判断是文字识别、坐标偏差还是微调引起。', '',
                  '下一阶段先在相同协议下补充未微调模型对照，判断错误是否已存在于基础模型；再决定是否构造含相邻干扰按钮、多位置、多尺寸的独立训练样本。保留独立模板用于后续验证，禁止把当前成功率当作最终测试结论。']
    lines += ['', '时间为一次顺序运行的描述值，未控制其他系统负载。显存数值不包含其他程序及所有驱动开销。','',
              '## 解释边界','',
              '这是跨两个新合成模板的开发验证，不是 32 个独立网页，也不是完整自主 Agent 任务。模板创建后未用于本项目训练；基础模型是否曾见过相似页面无法确认。查看结果后，这些模板属于开发集，不能再宣称为未见最终测试集。公共测试集本轮未使用。', '',
              '## 复现','',
              '先运行 run_transfer.py --oracle-check --out 新目录检查页面。使用 serve.py 加载 clean-003，固定 --parser compat --max-new-tokens 128 --port 8767，分别设置 --max-pixels 524288 和 1048576。然后运行 run_transfer.py --max-pixels 对应值 --out 新目录。report_transfer.py 核验原始记录并生成本报告。', '',
              '所有原始截图、预测点、点击位置和真实页面状态保存在 outputs/transfer-v1-*。结构化对比见 outputs/transfer-v1-comparison.json。', '']
    (ROOT/'TRANSFER_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps(payload,indent=2))
if __name__=='__main__':main()
