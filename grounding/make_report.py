"""Build a factual Chinese pilot report from saved measurements, including failures."""
import argparse
import json
from pathlib import Path


def read(path): return json.loads(path.read_text(encoding='utf-8'))


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,default=Path('.'))
    p.add_argument('--browser-root',type=Path,required=True)
    a=p.parse_args()
    comparisons={s:read(a.root/'outputs'/f'{s}-comparison.json') for s in ('val','test')}
    train=read(a.root/'outputs/pilot-001/result.json')
    data=read(a.root/'data/manifest.json')
    lines=['# GUI 视觉定位项目：训练与验证记录','',
           '实验日期：2026-11-05 至 2026-11-06。状态：训练、离线评测与本地表单接入已执行；这是小规模实验版，不代表完成通用 GUI Agent。','',
           '## 实际做了什么','',
           '- 在 RTX 3080 10GB 上对 Qwen3.5-0.8B 做语言侧 LoRA；视觉编码器和基础权重冻结。',
           '- 更新约 511 万个参数；200 次更新、400 次样本呈现。没有微调原来的 4B Ollama 模型。',
           '- 只对助手坐标答案计算损失；保存可加载的适配器，验证参数确实变化。',
           '- 基础模型和微调模型使用同一提示词、分辨率与解码预算。未使用测试集调参。','',
           '## 离线结果','',
           '| 数据 | 原模型命中 | 微调后命中 | 原模型格式正确率 | 微调后格式正确率 |',
           '|---|---:|---:|---:|---:|']
    for split,label in [('val','验证子集'),('test','固定测试子集')]:
        c=comparisons[split]; b=c['before'];t=c['after'];n=b['count']
        lines.append(f"| {label} | {b['strict_hits']}/{n}（{b['strict_accuracy']:.1%}） | {t['strict_hits']}/{n}（{t['strict_accuracy']:.1%}） | {b['valid_format_rate']:.1%} | {t['valid_format_rate']:.1%} |")
    lines+=['','命中指严格格式的预测点落入参考框，不是完整任务成功率。',
            '这些是 ShowUI-desktop 官方训练数据上的自定义应用分组划分，不是官方测试榜单。','',
            '### 是否证明了视觉能力提高？','']
    for split,label in [('val','验证'),('test','测试')]:
        c=comparisons[split];p=c['paired'];v=p['both_format_valid_subset']
        lines.append(f"- {label}：在前后格式都正确的 {v['count']} 条样本上，原模型命中 {v['before_hits']} 条，微调后 {v['after_hits']} 条；全部样本中修复 {p['fixed']} 条、退步 {p['regressed']} 条。")
    lines+=['','整体命中率改善与格式遵循改善同时发生，不能把全部差值解释成视觉理解提升。共同格式正确子集也存在选择偏差，不能替代更严格的对照。',
            '后续需要加入结构化输出约束基线、更多独立页面和重复实验，区分格式适配、坐标学习与真正的视觉泛化。','',
            ]
    compat_path=a.root/'outputs/val-compat-comparison.json'
    if compat_path.exists():
        c=read(compat_path);b=c['before'];t=c['after']
        lines+=['### 更强的工程基线','',
                '在同一验证子集上，把输出预算统一提高到 128 token，并为两个模型统一兼容 JSON 目标框/坐标格式：',
                f"- 原模型：{b['hits']}/{b['count']}（{b['accuracy']:.1%}）；首轮微调模型：{t['hits']}/{t['count']}（{t['accuracy']:.1%}）。",
                '这个比较比“严格短输出原模型”更公平，但仍是看过失败后追加的验证诊断。没有据此重新选择测试样本。','']
    clean_path=a.root/'outputs/clean-val-128/summary.json'
    if clean_path.exists():
        clean=read(clean_path)
        lines+=['### 第二轮开发迭代','',
                '训练集保守排除 86 条歧义记录后，从同一原始基座重新训练 500 次更新/1,000 次样本呈现；与首轮相比同时改变数据和预算，因此不能单独归因于清洗。',
                f"- 严格坐标协议下的验证命中：{clean['hits']}/{clean['count']}（{clean['accuracy']:.1%}）。",
                '没有在已查看的固定测试子集上重新测分或据此选模型。此结果用于开发，不是新的最终泛化结论。','']
        memory=read(a.root/'outputs/clean-003/result.json')
        lines+=[f"- 第二轮显存峰值：分配 {memory['peak_allocated_gib']:.2f} GiB、保留 {memory['peak_reserved_gib']:.2f} GiB；训练耗时 {memory['seconds']:.1f} 秒。",
                '- clean-002 因整卡显存接近满载和明显降速而中断；保留日志。clean-003 限制分配器预算为显卡的 50%，每步释放闲置缓存，训练定义保持不变。','']
    lines+=['## 本地表单执行','',
            '原项目表单，固定字段流程、模型截图定位、DOM 校验；仅改变窗口宽度。没有使用网页目标坐标作为模型输入。','',
            '| 模型 | 980px | 1100px | 1400px | 完整成功 |','|---|---|---|---|---|']
    variants=[('base','原模型'),('tuned','首轮微调模型')]
    if all((a.browser_root/f'form-clean-{w}'/'result.json').exists() for w in (980,1100,1400)):
        variants.append(('clean','第二轮开发模型'))
    for model,label in variants:
        rs=[read(a.browser_root/f'form-{model}-{w}'/'result.json') for w in (980,1100,1400)]
        statuses=['成功' if r['success'] else ('执行异常' if 'error' in r else '未完成') for r in rs]
        lines.append('| '+label+' | '+' | '.join(statuses)+f" | {sum(r['success'] for r in rs)}/3 |")
        for w,r in zip((980,1100,1400),rs):
            if 'error' in r: lines.append(f"\n运行异常（{label}，{w}px）：`{r['error']}`\n")
    lines+=['','只有真实提交快照四项均正确才计成功。三个宽度仍是同一个模板，不能作为真实网站泛化成功率。失败轨迹全部保留在 outputs/form-*。',
            '第二轮在该表单上从 1/3 提高到 2/3，但验证集从 57/128 变为 56/128，没有显示整体提升。三个宽度不足以支持成功率泛化结论。保留首轮作离线参考，第二轮作为本地表单演示候选；不宣称已选出更优通用模型。',
            '第二轮在 1100px 下仍未填入姓名并触发无进展停止；优先诊断缩放后的控件定位，后续在新模板上验证改动。','',
            '### 后加的工程兼容对照（开发诊断）','',
            '将输出预算从 32 提高到 128 token，并允许解析 JSON 目标框、单元素对象与坐标数组。对两个模型使用同一套规则。这个对照是在检查失败后加入，不能称为预注册盲测。','',
            '| 模型 | 980px | 1100px | 1400px | 完整成功 |','|---|---|---|---|---|']
    for model,label in [('base','原模型＋兼容解析'),('tuned','微调模型＋兼容解析')]:
        rs=[read(a.browser_root/f'form-{model}-compat-v2-{w}'/'result.json') for w in (980,1100,1400)]
        lines.append('| '+label+' | '+' | '.join('成功' if r['success'] else '未完成' for r in rs)+f" | {sum(r['success'] for r in rs)}/3 |")
    lines+=['','原模型在兼容解析后能推进部分填写步骤，但仍有真实定位错误；微调模型也存在输入框与提交按钮定位失败。当前不能称为稳定可用的通用 Agent。','',
            '## 资源与数据质量','',
            f"- 训练耗时：{train['seconds']:.1f} 秒（不含下载、加载、评测）。",
            f"- PyTorch 显存峰值：已分配 {train['peak_allocated_gib']:.2f} GiB，已保留 {train['peak_reserved_gib']:.2f} GiB；不等于整卡总占用。",
            f"- 被核验的 LoRA 参数最大绝对变化：{train['max_abs_parameter_change']:.6f}。",
            '- 训练/验证/测试：5,440/628/1,428 条指令，对应 72/10/19 张截图。不同划分没有相同像素截图或应用家族。',
            '- 同一截图的多条指令互相关联；不能把 128 或 256 条指令视为同等数量的独立页面。',
            '- 训练集存在 41 组同图同指令、多目标框；部分空间描述含糊。尚未完成逐条人工清洗。',
            '- 最大图片面积约 52 万像素，小控件文字可能在缩放后丢失。',
            '- 无法排除基座模型预训练接触过公开数据。公开截图未被发布到外部。','',
            '## 接下来应验证的内容','',
            '1. 对比结构化输出约束基线，避免把格式收益全部归功于视觉训练。',
            '2. 人工审查歧义训练样本，做等训练预算的数据质量消融。',
            '3. 增加全新网页模板、图标、小文字和多步任务；定位与完整执行分开评分。',
            '4. 扩大训练量前先记录假设和验收条件，使用新的盲测数据。','',
            '## 文件','',
            '- `README.md`：环境、来源与复现命令。',
            '- `outputs/pilot-001/adapter/`：已训练的 LoRA 权重。',
            '- `outputs/*-comparison.json`：成对统计与格式诊断。',
            '- `outputs/*/predictions.jsonl`：每个样本的原始回答和评分。',
            '- `outputs/form-*/`：本地表单截图、动作轨迹、真实提交校验。',
            '- `experiment-plan.json`：固定预算和测试方案。','',
            '参考：[Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B)、[ShowUI-desktop](https://huggingface.co/datasets/showlab/ShowUI-desktop)。','']
    (a.root/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')


if __name__=='__main__':main()
