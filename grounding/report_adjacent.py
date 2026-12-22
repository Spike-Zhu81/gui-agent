"""Audit actual training samples, held-out sets, and matched-budget results."""
import json,hashlib
from collections import Counter
from pathlib import Path
from PIL import Image
from common import sha,hit
R=Path(__file__).resolve().parent;D=R/'data';O=R/'outputs'
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x]
def diff(a,b):
    assert [r['id'] for r in a]==[r['id'] for r in b]
    return {'improved':[r['id'] for r,s in zip(a,b) if not r['hit'] and s['hit']], 'regressed':[r['id'] for r,s in zip(a,b) if r['hit'] and not s['hit']]}
def main():
    plan=read(R/'adjacent-plan.json');manifest=read(D/'adjacent-v1/manifest.json')
    assert read(O/'adjacent-v1-pipeline/status.json')['state']=='completed'
    for name,digest in plan['files'].items():assert sha(R/name)==digest,name
    dataset={a:rows(D/f'adjacent-v1-{a}.jsonl') for a in ('control','mixed')}
    dev=rows(D/'adjacent-v1/dev.jsonl')
    heldout_ids={r['id'] for r in dev}
    heldout_pixels=set()
    for data_path in (D/'val.jsonl',D/'test.jsonl',D/'adjacent-v1/dev.jsonl'):
        rr=rows(data_path);heldout_ids.update(r['id'] for r in rr)
        for image in {r['image'] for r in rr}:
            with Image.open(data_path.parent/image) as im:heldout_pixels.add(hashlib.sha256(im.convert('RGB').tobytes()).hexdigest())
    regression_images=0
    for folder in ('transfer-v1-oracle','catalog-v1-oracle'):
        for image in (O/folder).glob('*.png'):
            with Image.open(image) as im:heldout_pixels.add(hashlib.sha256(im.convert('RGB').tobytes()).hexdigest())
            regression_images+=1
    assert regression_images>0
    training={};configs={}
    for arm,rr in dataset.items():
        out=O/f'adjacent-v1-{arm}';c=read(out/'config.json');res=read(out/'result.json');log=rows(out/'train.jsonl')
        configs[arm]=c
        assert c['initial_adapter_sha256']==plan['initial_adapter_sha256']
        for k in ('steps','accum','lr','seed','max_pixels','memory_fraction','empty_cache_every'):assert c[k]==plan[k],k
        assert c['data_sha256']==sha(D/f'adjacent-v1-{arm}.jsonl')
        assert c['vision_encoder_frozen'] and c['answer_only_loss']
        assert res['completed_steps']==len(log)==100 and res['microbatches']==200 and res['max_abs_parameter_change']>0
        ids=[sid for row in log for sid in row['sample_ids']]
        assert Counter(ids)==Counter(r['id'] for r in rr)
        assert not set(ids)&heldout_ids
        for image in {r['image'] for r in rr}:
            with Image.open(D/image) as im:digest=hashlib.sha256(im.convert('RGB').tobytes()).hexdigest()
            assert digest not in heldout_pixels,image
        training[arm]={'completed_steps':100,'sample_presentations':len(ids),'unique_instructions':len(set(ids)),
                       'new_synthetic_instructions':sum(s.startswith('adjacent-v1:') for s in ids),
                       'trainable_parameters':c['trainable_parameters'],'seconds':res['seconds'],'peak_allocated_gib':res['peak_allocated_gib'],
                       'adapter_sha256':sha(out/'adapter/adapter_model.safetensors'),'heldout_id_overlap':0,'heldout_pixel_overlap':0,'old_browser_screenshots_checked':regression_images}
    assert configs['control']['target_modules']==configs['mixed']['target_modules']
    control_ids={r['id'] for r in dataset['control']};mixed_ids={r['id'] for r in dataset['mixed']}
    assert len(control_ids&mixed_ids)==100
    summaries={};predictions={};comparisons={}
    for kind,count in (('dev',64),('public-val',128)):
        for arm in ('baseline','control','mixed'):
            name=f'{arm}-{kind}';folder=O/f'adjacent-v1-{name}'
            s=read(folder/'summary.json');rr=rows(folder/'predictions.jsonl')
            assert s['count']==len(rr)==count and s['hits']==sum(r['hit'] for r in rr)
            for k in ('model','revision','data_sha256','prompt','max_pixels','max_new_tokens','do_sample','parser','parser_version'):
                if arm!='baseline':assert s[k]==summaries[f'baseline-{kind}'][k],k
            assert s['max_pixels']==524288 and s['max_new_tokens']==32 and s['parser']=='strict'
            summaries[name]=s;predictions[name]=rr
        comparisons[kind]={'mixed_vs_baseline':diff(predictions[f'baseline-{kind}'],predictions[f'mixed-{kind}']),
                           'mixed_vs_control':diff(predictions[f'control-{kind}'],predictions[f'mixed-{kind}'])}
    confusion={}
    for arm in ('baseline','control','mixed'):
        counts=Counter()
        for row in predictions[f'{arm}-dev']:
            target_key=row['id'].rsplit(':',1)[1]
            if row['point'] is None:category='invalid_output'
            elif row['hit']:category='correct_target'
            else:
                other=next((r for r in dev if r['image']==row['image'] and hit(row['point'],r['bbox'])),None)
                if other is None:category='outside_all_buttons'
                elif other['id'].rsplit(':',1)[1].split('-',1)[0]==target_key.split('-',1)[0]:category='neighbor_action_same_item'
                else:category='different_item'
            counts[category]+=1
        confusion[arm]=dict(counts)
    payload={'plan_sha256':sha(R/'adjacent-plan.json'),'training_audit':training,'data_counts':manifest['counts'],'unique_images':manifest['unique_images'],
             'metrics':{k:{'hits':s['hits'],'count':s['count'],'valid_format_rate':s['valid_format_rate']} for k,s in summaries.items()},
             'paired_comparisons':comparisons,'dev_point_error_categories':confusion,'adopted':False,'reason':'Offline development results only; keep clean-003 pending interpretation and actual browser regression tests.'}
    browser_path=O/'adjacent-v1-browser-comparison.json'
    if browser_path.exists():
        browser=read(browser_path)
        assert browser['matched_inputs_verified']
        payload['browser_regression']=browser['metrics']
        payload['reason']='Browser regression completed. Keep clean-003 as default because mixed public validation decreased from 56/128 to 52/128; retain mixed as a specialist candidate.'
    (O/'adjacent-v1-comparison.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
    lines=['# 相邻按钮专项微调对照','', '日期：2026-11-17。两组均从 clean-003 开始，更新 LoRA；基础模型和视觉编码器冻结。', '',
           '## 数据和隔离', '',
           '训练池：两种布局、48 张截图、384 条指令，涵盖六组相邻按钮及左右顺序变化。验证：另一种看板布局、8 张截图、64 条指令。它们仍是相关的合成页面，不能视为独立真实网站；文字词汇允许重叠，截图及布局族隔离。', '',
           '检查了所有目标可见性与中心命中，每张截图抽查一次实际点击，共 56 次通过。人工查看了列表、卡片和看板截图。新截图与公共 train/val/test 的像素哈希无重复。', '',
           '实际训练日志也已核验：每组恰好使用预定 200 条指令，各使用一次；没有使用新验证、公共验证或测试样本。最终新模板尚未生成，公共最终测试没有进行模型评测。', '',
           '## 固定训练预算', '',
           '两组各 100 次参数更新，每次累积 2 条样本，学习率 5e-5，seed=109，像素上限 524288。对照组使用 200 条原数据；混合组使用其中共享的 100 条原数据，加 100 条不同新指令，覆盖全部 48 张训练截图。仅样本组成不同，参数更新量相同；这是一次小预算、单随机种子的试验。', '',
           '| 组别 | 新样本呈现 | 更新参数数 | 训练秒数 | 峰值已分配显存 GiB |','|---|---:|---:|---:|---:|']
    for arm,label in (('control','原数据对照'),('mixed','混合新数据')):
        t=training[arm];lines.append(f"| {label} | {t['new_synthetic_instructions']} | {t['trainable_parameters']} | {t['seconds']:.1f} | {t['peak_allocated_gib']:.2f} |")
    lines += ['', '## 离线定位结果','', '| 验证集 | 训练前 clean-003 | 原数据续训 | 混合新数据续训 |','|---|---:|---:|---:|']
    for kind,label in (('dev','新看板布局'),('public-val','原公共验证子集')):
        cells=[f"{summaries[f'{arm}-{kind}']['hits']}/{summaries[f'{arm}-{kind}']['count']}" for arm in ('baseline','control','mixed')]
        lines.append('| '+label+' | '+' | '.join(cells)+' |')
    lines += ['', '这里的成功是预测点落在目标框内，不是浏览器完整任务成功。三组使用相同截图、提示词、严格坐标解析和 32 token 输出预算。训练损失不能作为验证准确率。', '',
              '## 逐题变化','']
    for kind,c in comparisons.items():
        for comparison,d in c.items():lines.append(f"- {kind} / {comparison}：改善 {len(d['improved'])}，退步 {len(d['regressed'])}。")
    lines += ['', '## 新布局错误类型', '', '按预测点与页面中全部按钮框的位置关系分类；这仍是离线判断，不是实际点击。', '']
    for arm,counts in confusion.items():lines.append(f'- {arm}：{counts}')
    lines += ['', '## 状态和复现','',
              '本轮两个新适配器独立保存，没有替换 clean-003。应结合新布局、旧验证和实际浏览器任务一起判断，不能根据单项提升直接替换默认模型。', '',
              'build_adjacent_data.py 生成样本与隔离审计；adjacent-plan.json 固定预算与输入哈希；run_adjacent_experiment.py 顺序执行两组训练和三组评测；report_adjacent.py 核验实际训练样本并生成报告。', '',
              'Windows 读取公共 JSONL 时出现过默认文字编码错误，未完成构建保存在 data/adjacent-v1-build-incomplete。修正为 UTF-8 后完整重建；该目录从未用于训练。', '',
              '原始记录位于 outputs/adjacent-v1-*，新数据位于 data/adjacent-v1；本轮项目数据、权重和报告保存在 E 盘；Ubuntu 虚拟磁盘也位于 E 盘。', '']
    if browser_path.exists():
        lines += ['## 浏览器复查已完成', '', '完整结果见 [ADJACENT_BROWSER_REPORT.md](ADJACENT_BROWSER_REPORT.md)。新权重仍不替换默认模型：专项和网页任务的改善伴随原公共验证下降。后续优先测试更小学习率，并保持数据组成和训练预算不变，检查能否减轻旧能力退步。', '']
    (R/'ADJACENT_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({k:payload[k] for k in ('training_audit','metrics')},indent=2))
if __name__=='__main__':main()
