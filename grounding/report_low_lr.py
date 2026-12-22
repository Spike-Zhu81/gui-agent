"""One-factor learning-rate comparison with actual sample-order and browser audits."""
import json,math
from pathlib import Path
from collections import Counter
from common import sha
R=Path(__file__).resolve().parent;O=R/'outputs'
def read(p):return json.loads(p.read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(x) for x in p.read_text(encoding='utf-8-sig').splitlines() if x]
def paired(a,b,key):
 assert [x['id'] for x in a]==[x['id'] for x in b]
 return {'improved':[x['id'] for x,y in zip(a,b) if not x[key] and y[key]],'regressed':[x['id'] for x,y in zip(a,b) if x[key] and not y[key]]}
def main():
 plan=read(R/'low-lr-plan.json');task=read(R/'transfer-plan.json')
 assert read(O/'adjacent-low-lr-v1-pipeline/status.json')['state']=='completed'
 assert sha(R/'adjacent-plan.json')==plan['prior_plan_sha256']
 for name,digest in {**plan['files'],**plan['references']}.items():assert sha(R/name)==digest,name
 image_audit=read(O/'adjacent-low-lr-v1-image-audit.json');assert image_audit['all_image_pixels_match_dataset_records']
 audit={};adapters={}
 for arm in ('control','mixed'):
  folder=O/f'adjacent-low-lr-v1-{arm}';c=read(folder/'config.json');prior=read(O/f'adjacent-v1-{arm}/config.json')
  result=read(folder/'result.json');logs=rows(folder/'train.jsonl');oldlogs=rows(O/f'adjacent-v1-{arm}/train.jsonl')
  dataset=rows(R/f'data/adjacent-v1-{arm}.jsonl')
  for k in ('model','revision','initial_adapter_sha256','data_sha256','steps','accum','seed','max_pixels','target_modules','dtype','trainable_parameters','vision_encoder_frozen','answer_only_loss','packages','memory_fraction','empty_cache_every'):
   assert c[k]==prior[k],(arm,k)
  for source in ('train.py','common.py'):
   assert c['source_sha256'][source]==prior['source_sha256'][source]==plan['files'][source]
  assert c['lr']==plan['lr']==0.00001 and prior['lr']==0.00005
  assert result['completed_steps']==len(logs)==len(oldlogs)==100 and result['microbatches']==200
  assert result['max_abs_parameter_change']>0
  for x,y in zip(logs,oldlogs):
   assert x['sample_ids']==y['sample_ids'] and x['step']==y['step']
   assert math.isclose(x['lr'],y['lr']/5,rel_tol=1e-10)
  ids=[s for x in logs for s in x['sample_ids']]
  assert Counter(ids)==Counter(x['id'] for x in dataset)
  assert image_audit['arms'][arm]['heldout_id_overlap']==image_audit['arms'][arm]['heldout_pixel_overlap']==0
  adapters[arm]=sha(folder/'adapter/adapter_model.safetensors')
  audit[arm]={'steps':100,'sample_presentations':len(ids),'sample_order_identical_to_prior':True,'lr_schedule_exactly_one_fifth':True,'initial_adapter_sha256':c['initial_adapter_sha256'],'new_adapter_sha256':adapters[arm],'seconds':result['seconds'],'peak_allocated_gib':result['peak_allocated_gib']}
 metrics={};pred={};comparisons={}
 for kind,count in (('dev',64),('public-val',128)):
  reference=read(O/f'adjacent-v1-baseline-{kind}/summary.json')
  for variant,folder in [('baseline',f'adjacent-v1-baseline-{kind}'),('old-control',f'adjacent-v1-control-{kind}'),('old-mixed',f'adjacent-v1-mixed-{kind}'),('low-control',f'adjacent-low-lr-v1-control-{kind}'),('low-mixed',f'adjacent-low-lr-v1-mixed-{kind}')]:
   s=read(O/folder/'summary.json');rr=rows(O/folder/'predictions.jsonl');assert s['count']==len(rr)==count
   for k in ('model','revision','data_sha256','prompt','max_pixels','max_new_tokens','do_sample','parser','parser_version','limit'):assert s[k]==reference[k],(variant,k)
   assert s['hits']==sum(x['hit'] for x in rr)
   expected_adapter=('outputs/clean-003/adapter' if variant=='baseline' else f"outputs/adjacent-{'low-lr-' if variant.startswith('low-') else ''}v1-{variant.split('-')[1]}/adapter")
   assert s['adapter']==expected_adapter
   key=f'{variant}-{kind}';metrics[key]={'hits':s['hits'],'count':count};pred[key]=rr
  comparisons[kind]={label:paired(pred[f'{label}-{kind}'],pred[f'low-mixed-{kind}'],'hit') for label in ('baseline','old-mixed','low-control')}
 # Browser evaluation: exactly the same frozen pages, instructions and action budget.
 browser={};bp={};browser_changes={}
 for pixels in (524288,1048576):
  ref=read(O/f'transfer-v1-{pixels}/summary.json');refrows=rows(O/f'transfer-v1-{pixels}/predictions.jsonl')
  for variant,folder in [('baseline',f'transfer-v1-{pixels}'),('old-control',f'adjacent-v1-browser-control-{pixels}'),('old-mixed',f'adjacent-v1-browser-mixed-{pixels}'),('low-control',f'adjacent-low-lr-v1-browser-control-{pixels}'),('low-mixed',f'adjacent-low-lr-v1-browser-mixed-{pixels}')]:
   s=read(O/folder/'summary.json');rr=rows(O/folder/'predictions.jsonl');assert s['completed'] and s['count']==len(rr)==32
   for k in ('browser_version','plan_sha256','page_sha256','suite','split','budget_per_case'):assert s[k]==ref[k],(variant,k)
   for k,v in ref['model'].items():
    if k not in ('adapter','adapter_sha256'):assert s['model'][k]==v,(variant,k)
   if variant=='baseline':assert s['model']['adapter_sha256']==plan['initial_adapter_sha256']
   if variant.startswith('old-'):
    assert s['model']['adapter_sha256']==sha(O/f"adjacent-v1-{variant.split('-')[1]}/adapter/adapter_model.safetensors")
   if variant.startswith('low-'):
    arm=variant.split('-')[1];assert s['model']['adapter_sha256']==adapters[arm]
    assert s['source_sha256']['run_adjacent_transfer.py']==plan['browser_regression']['runner_sha256']
   for row,expected in zip(rr,refrows):
    for k in ('id','instruction','image_sha256','reference'):assert row[k]==expected[k],(folder,row['id'],k)
    assert sha(O/folder/row['image'])==row['image_sha256']
    st=row['state'];success=st['selectedId']==row['target_id']
    if row['template']=='cards':success=success and st['action']=='open' and st['dialogOpen'] and st['title']==dict(task['templates'][0]['targets'])[row['target_id']]
    else:success=success and st['action']=='enable' and st['enabled']==[row['target_id']]
    assert row['success']==bool(success)
   key=f'{variant}-{pixels}';bp[key]=rr;browser[key]={'successes':sum(x['success'] for x in rr),'count':32}
  browser_changes[str(pixels)]={v:paired(bp[f'{v}-{pixels}'],bp[f'low-mixed-{pixels}'],'success') for v in ('baseline','old-mixed','low-control')}
 focus={cid:{v:{'success':next(x for x in bp[f'{v}-1048576'] if x['id']==cid)['success'],'action':next(x for x in bp[f'{v}-1048576'] if x['id']==cid)['state']['action']} for v in ('baseline','old-control','old-mixed','low-control','low-mixed')} for cid in ('cards-w980-o0-budget','cards-w980-o1-design')}
 meets_target=metrics['low-mixed-public-val']['hits']>=metrics['baseline-public-val']['hits'] and metrics['low-mixed-dev']['hits']>=metrics['old-mixed-dev']['hits'] and all(browser[f'low-mixed-{p}']['successes']>=browser[f'old-mixed-{p}']['successes'] for p in (524288,1048576))
 payload={'date':'2026-11-18','training_audit':audit,'image_audit':image_audit,'offline_metrics':metrics,'paired_offline':comparisons,'browser_metrics':browser,'paired_browser':browser_changes,'historical_error_cases':focus,'all_candidate_targets_met':meets_target,'default_adapter_changed':False,'next_stage':'Freeze both mixed candidates and compare on new independent page templates before further tuning or replacing clean-003.','scope':'Single-seed, fixed-budget development comparison. No final-test evaluation or independent real-web claim.'}
 (O/'adjacent-low-lr-v1-comparison.json').write_text(json.dumps(payload,indent=2),encoding='utf-8')
 lines=['# 降低学习率的单因素对照','', '日期：2026-11-18。两组都从 clean-003 独立开始，学习率由 5e-5 降至 1e-5，其他条件不变。','',
 '## 已验证的控制条件','',
 '训练日志逐步核验：每组与上一轮使用完全相同的样本顺序、100 次更新、200 次样本呈现；每一步学习率恰好为上一轮的五分之一。初始权重、数据文件、训练代码、软件版本和 LoRA 更新范围一致，均使用全新优化器。', '',
 '直接重算了 Ubuntu 实际读取的 147 张图片。公共数据原校验格式包含尺寸，本地合成数据原格式只含像素；分别核对原记录，再统一按尺寸与 RGB 像素比较。图片与记录全部一致，训练与验证/测试的样本 ID、图片重叠均为 0。没有修改图片或标签。', '',
 '基线和上一轮结果按哈希固定后复用；新模型全部重新评测。没有运行最终测试集。','',
 '## 离线定位','', '| 验证集 | clean-003 | 原学习率对照 | 原学习率混合 | 低学习率对照 | 低学习率混合 |','|---|---:|---:|---:|---:|---:|']
 for kind,label in (('dev','新布局'),('public-val','公共验证')):
  lines.append('| '+label+' | '+' | '.join(f"{metrics[f'{v}-{kind}']['hits']}/{metrics[f'{v}-{kind}']['count']}" for v in ('baseline','old-control','old-mixed','low-control','low-mixed'))+' |')
 lines+=['','这里是预测点落入目标框的数量；固定严格坐标解析、32 token 预算、524288 像素上限。','', '## 实际浏览器点击','', '| 像素上限 | clean-003 | 原学习率对照 | 原学习率混合 | 低学习率对照 | 低学习率混合 |','|---|---:|---:|---:|---:|---:|']
 for p in (524288,1048576):lines.append('| '+str(p)+' | '+' | '.join(f"{browser[f'{v}-{p}']['successes']}/32" for v in ('baseline','old-control','old-mixed','low-control','low-mixed'))+' |')
 lines+=['','浏览器逐题核验截图、任务描述、参考框、版本和评分一致。每题只允许一次点击，固定兼容解析及 128 token 预算，以实际页面状态评分。','', '## 混合组逐题得失','']
 for kind,cc in comparisons.items():
  for reference,d in cc.items():lines.append(f"- {kind}，低学习率混合相对 {reference}：改善 {len(d['improved'])}，退步 {len(d['regressed'])}。")
 for p,cc in browser_changes.items():
  for reference,d in cc.items():lines.append(f"- 浏览器 {p}，低学习率混合相对 {reference}：改善 {len(d['improved'])}，退步 {len(d['regressed'])}。")
 lines+=['','## 历史高清误点', '']
 for cid,cc in focus.items():
  lines.append('- '+cid+'：'+ '；'.join(f"{v}: success={value['success']}, action={value['action']}" for v,value in cc.items()))
 lines+=['','## 判断与适用范围','',f'是否同时恢复公共验证到至少 56/128、保留上一轮新布局 52/64 及两种清晰度点击 32/32：{meets_target}。', '',
 '当前开发结果中，低学习率混合组相对 clean-003 在新布局、公共验证和两种清晰度网页点击上均有提高；相对上一轮混合组，公共验证提高、点击持平，但新布局降低 5 题。因此未同时达到全部理想目标，不等于本轮没有收益。', '',
 '下一步固定两种混合权重和 clean-003，在未参与调参的新页面模板上验证，再决定是否替换默认模型；避免持续根据同一小批开发题选择参数。', '',
 '本轮不自动替换默认权重。各指标必须一起判断，不能只选择某个更好的分数。即使达到上述目标，也只是当前开发数据上的候选，需要独立最终验证；一个固定种子的实验不能证明普遍规律。', '',
 '新布局为 8 张合成截图，浏览器为两个旧模板的 8 张截图，这些都已用于开发观察，不能再当作未见最终测试。', '',
 '## 复现与文件','',
 'low-lr-plan.json 固定协议和历史结果哈希；run_low_lr_experiment.py 顺序运行两组训练与验证；audit_low_lr_images.py 检查运行环境图片；report_low_lr.py 核验样本顺序和最终结果。新权重保存在 outputs/adjacent-low-lr-v1-control/adapter 和 outputs/adjacent-low-lr-v1-mixed/adapter。', '']
 (R/'LOW_LR_REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
 print(json.dumps({'offline':metrics,'browser':browser,'targets_met':meets_target},indent=2))
if __name__=='__main__':main()
