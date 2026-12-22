"""Readable report drawn from saved outputs, with learning and generalization separated."""
import argparse
import json
from pathlib import Path
from common import sha

def read(path):return json.loads(path.read_text(encoding='utf-8'))

def main():
    p=argparse.ArgumentParser();p.add_argument('--browser-root',type=Path,required=True);a=p.parse_args()
    root=Path('.');out=root/'outputs';data=root/'data'
    manifest=read(data/'correction-v1/replay-expanded-manifest.json')
    failures=[json.loads(x) for x in (data/'correction-failures.jsonl').read_text().splitlines()]
    configs={arm:read(out/f'correction-v1-{arm}/config.json') for arm in ('control','mixed')}
    for key in ('initial_adapter_sha256','model','revision','steps','accum','lr','seed','max_pixels','trainable_parameters'):
        assert configs['control'][key]==configs['mixed'][key],key
    assert manifest['dev_sha256']==sha(data/'correction-v1/dev-expanded.jsonl')
    result={'data':manifest,'offline':{},'online':{},'training':{}}
    for arm in ('baseline','control','mixed'):
        result['offline'][arm]={'dev':read(out/f'correction-v1-{arm}-dev/summary.json')}
        result['offline'][arm]['public']=read(out/('clean-val-128' if arm=='baseline' else f'correction-v1-{arm}-public-val')/'summary.json')
        result['offline'][arm]['replay']=None if arm=='baseline' else read(out/f'correction-v1-{arm}-replay/summary.json')
        online=[]
        for layout in ('reordered','reordered-hard'):
            for width in (980,1100,1400):
                path=a.browser_root/f'correction-v1-{arm}-{layout}-{width}'/'result.json'
                r=read(path)
                if r.get('error'):raise RuntimeError('Execution exception: '+str(path)+' '+r['error'])
                online.append({'layout':layout,'width':width,'success':r['success'],'steps':r['steps'],'browser_version':r['browser_version']})
        result['online'][arm]=online
        if arm!='baseline':result['training'][arm]=read(out/f'correction-v1-{arm}/result.json')
    versions={r['browser_version'] for rows in result['online'].values() for r in rows}
    assert len(versions)==1,'Browser version mismatch'
    labels={'baseline':'继续训练前','control':'只继续学原有数据','mixed':'原有数据＋错题订正'}
    lines=['# GUI 错题订正实验：逐步说明','', '日期：2026-11-07。模型：Qwen3.5-0.8B；3080 10GB；语言侧 LoRA。','',
       '## 第一步：先看哪里错了','',
       '上轮 1100px 原表单的姓名定位输出为 [499,253]，对应约 (537,167) 像素，落在姓名和邮箱框之间。新收集的错误还包括把左侧提交按钮定位到右侧空白处。','',
       '## 第二步：制作练习和复测页面','',
       '先制作两类训练布局、一类复测布局；初始练习太容易，仅找到一条不同错误，复测完整执行 3/3。训练开始前补充紧凑、偏移布局，并增加另一种复测布局。原始方案和修改原因均保留。',
       '最终有 18 个训练布局/宽度条件，6 个复测条件，36 条冻结的离线定位探针。这些页面共享基础表单结构，不能称为六个独立网站。',
       '模型只接收截图和目标描述。DOM 正确位置仅用于标注和评分；字段状态校验与步骤选择由原有程序负责。','',
       '## 第三步：整理错题，公平训练','',
       f'从模型实际操作状态中取得 {len(failures)} 条去重后的定位错误。相同截图、相同指令的重复失败只留一条；同一页面焦点变化后的截图可能仍作为不同状态保留。',
       '两组均从 clean-003 同一适配器权重开始，使用新优化器，各更新 100 次、每次累计两个样本、学习率峰值 5e-5、随机种子 73。','',
       '- 对照组：200 条原有训练样本。',
       '- 纠错组：与对照组共享其中 100 条原有样本，另 100 次呈现从错题中抽样。重复呈现不等于新增 100 道错题。','',
       '这是一轮监督纠错回放，不是强化学习、完整 DAgger 或大模型教师蒸馏；正确答案来自本地页面的可核验位置。','',
       '## 第四步：同时检查记住错题、迁移和退步','',
       '| 模型 | 6条已见错题命中 | 新布局定位命中 | 原有公开验证命中 | 新布局完整提交 |',
       '|---|---:|---:|---:|---:|']
    for arm,label in labels.items():
        r=result['offline'][arm];d=r['dev'];v=r['public'];rep=r['replay']
        fit=f"{rep['hits']}/{rep['count']}" if rep else f'0/{len(failures)}（按采集定义）'
        online=result['online'][arm]
        lines.append(f"| {label} | {fit} | {d['hits']}/{d['count']} | {v['hits']}/{v['count']} | {sum(x['success'] for x in online)}/{len(online)} |")
    lines += ['','“已见错题”只衡量是否学会训练材料，不能作为泛化成绩。原有公开验证基线引用 clean-val-128 的已保存结果；本次没有再次使用公开测试集。',
       '全部定位采用相同的严格坐标格式、32 token 输出预算、524288 图片像素上限。完整提交要求四个字段值都正确。','',
       '| 复测布局/宽度 | 训练前 | 对照组 | 纠错组 |','|---|---|---|---|']
    for i,r in enumerate(result['online']['baseline']):
        values=['成功' if result['online'][arm][i]['success'] else '失败' for arm in labels]
        lines.append(f"| {r['layout']} / {r['width']} | "+' | '.join(values)+' |')
    lines+=['','## 如何理解结果','',
       '纠错组完整操作的唯一失败发生在 reordered / 1400 的提交步骤：类别已经选对，但提交坐标 [510,684] 落在按钮左侧，按钮参考中心为 [694,690]。离线静态探针的错误发生在类别选项上；二者截图状态不同，不能混为同一失败原因。','',
       '此次纠错组学会了 6/6 已见错误，但新布局定位 35/36，未超过对照组的 36/36；原有公开验证 55/128，对照组 56/128。逐题比较是修复 5 条、退步 6 条。单题差异不足以断言显著退步，也没有证据支持整体提升。',
       '优先比较纠错组和等预算对照组，而不只比较训练前后。如果错题全会了，但新布局或原有验证变差，就是过度适应小范围训练材料的信号。',
       '仅一个随机种子，错题只有少量，页面同源，复测设计曾在训练前根据基线难度调整；这些结果属于开发证据，不能当作稳定的真实网站成功率。',
       '两个适配器单独保存，不自动替换原先模型。下一轮应优先扩大独立页面和错误类型，降低少量错题反复呈现的占比，再做固定预算对照；这只是待验证假设，不承诺能够提升。','',
       '## 实际资源','']
    for arm,r in result['training'].items():
        lines.append(f"- {labels[arm]}：训练 {r['seconds']:.1f} 秒；显存分配峰值 {r['peak_allocated_gib']:.2f} GiB、保留峰值 {r['peak_reserved_gib']:.2f} GiB；核验参数变化 {r['max_abs_parameter_change']:.6f}。")
    lines += ['','## 可以查看的文件','',
       '- `correction-plan.json` / `correction-plan-amendment.json`：训练前方案及修订。',
       '- `data/correction-failures.jsonl`：6 条实际错题的预测与正确答案。',
       '- `outputs/correction-v1-control/adapter/`：对照组权重。',
       '- `outputs/correction-v1-mixed/adapter/`：纠错组权重。',
       '- `outputs/correction-v1-*/`：逐样本预测、浏览器截图、操作和真实提交结果。',
       '- `CORRECTION_RESULT.json`：从原始输出汇总的机器可读结果。','']
    (root/'CORRECTION_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    (root/'CORRECTION_RESULT.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    print('Written CORRECTION_REPORT.md and CORRECTION_RESULT.json')

if __name__=='__main__':main()
