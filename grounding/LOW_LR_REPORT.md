# 降低学习率的单因素对照

日期：2026-11-18。两组都从 clean-003 独立开始，学习率由 5e-5 降至 1e-5，其他条件不变。

## 已验证的控制条件

训练日志逐步核验：每组与上一轮使用完全相同的样本顺序、100 次更新、200 次样本呈现；每一步学习率恰好为上一轮的五分之一。初始权重、数据文件、训练代码、软件版本和 LoRA 更新范围一致，均使用全新优化器。

直接重算了 Ubuntu 实际读取的 147 张图片。公共数据原校验格式包含尺寸，本地合成数据原格式只含像素；分别核对原记录，再统一按尺寸与 RGB 像素比较。图片与记录全部一致，训练与验证/测试的样本 ID、图片重叠均为 0。没有修改图片或标签。

基线和上一轮结果按哈希固定后复用；新模型全部重新评测。没有运行最终测试集。

## 离线定位

| 验证集 | clean-003 | 原学习率对照 | 原学习率混合 | 低学习率对照 | 低学习率混合 |
|---|---:|---:|---:|---:|---:|
| 新布局 | 41/64 | 38/64 | 52/64 | 41/64 | 47/64 |
| 公共验证 | 56/128 | 52/128 | 52/128 | 60/128 | 58/128 |

这里是预测点落入目标框的数量；固定严格坐标解析、32 token 预算、524288 像素上限。

## 实际浏览器点击

| 像素上限 | clean-003 | 原学习率对照 | 原学习率混合 | 低学习率对照 | 低学习率混合 |
|---|---:|---:|---:|---:|---:|
| 524288 | 31/32 | 27/32 | 32/32 | 30/32 | 32/32 |
| 1048576 | 30/32 | 29/32 | 32/32 | 30/32 | 32/32 |

浏览器逐题核验截图、任务描述、参考框、版本和评分一致。每题只允许一次点击，固定兼容解析及 128 token 预算，以实际页面状态评分。

## 混合组逐题得失

- dev，低学习率混合相对 baseline：改善 7，退步 1。
- dev，低学习率混合相对 old-mixed：改善 7，退步 12。
- dev，低学习率混合相对 low-control：改善 10，退步 4。
- public-val，低学习率混合相对 baseline：改善 2，退步 0。
- public-val，低学习率混合相对 old-mixed：改善 10，退步 4。
- public-val，低学习率混合相对 low-control：改善 1，退步 3。
- 浏览器 524288，低学习率混合相对 baseline：改善 1，退步 0。
- 浏览器 524288，低学习率混合相对 old-mixed：改善 0，退步 0。
- 浏览器 524288，低学习率混合相对 low-control：改善 2，退步 0。
- 浏览器 1048576，低学习率混合相对 baseline：改善 2，退步 0。
- 浏览器 1048576，低学习率混合相对 old-mixed：改善 0，退步 0。
- 浏览器 1048576，低学习率混合相对 low-control：改善 2，退步 0。

## 历史高清误点

- cards-w980-o0-budget：baseline: success=False, action=archive；old-control: success=False, action=archive；old-mixed: success=True, action=open；low-control: success=False, action=archive；low-mixed: success=True, action=open
- cards-w980-o1-design：baseline: success=False, action=archive；old-control: success=False, action=archive；old-mixed: success=True, action=open；low-control: success=False, action=archive；low-mixed: success=True, action=open

## 判断与适用范围

是否同时恢复公共验证到至少 56/128、保留上一轮新布局 52/64 及两种清晰度点击 32/32：False。

当前开发结果中，低学习率混合组相对 clean-003 在新布局、公共验证和两种清晰度网页点击上均有提高；相对上一轮混合组，公共验证提高、点击持平，但新布局降低 5 题。因此未同时达到全部理想目标，不等于本轮没有收益。

下一步固定两种混合权重和 clean-003，在未参与调参的新页面模板上验证，再决定是否替换默认模型；避免持续根据同一小批开发题选择参数。

本轮不自动替换默认权重。各指标必须一起判断，不能只选择某个更好的分数。即使达到上述目标，也只是当前开发数据上的候选，需要独立最终验证；一个固定种子的实验不能证明普遍规律。

新布局为 8 张合成截图，浏览器为两个旧模板的 8 张截图，这些都已用于开发观察，不能再当作未见最终测试。

## 复现与文件

low-lr-plan.json 固定协议和历史结果哈希；run_low_lr_experiment.py 顺序运行两组训练与验证；audit_low_lr_images.py 检查运行环境图片；report_low_lr.py 核验样本顺序和最终结果。新权重保存在 outputs/adjacent-low-lr-v1-control/adapter 和 outputs/adjacent-low-lr-v1-mixed/adapter。
