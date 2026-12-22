# GUI Agent · 从截图定位到浏览器点击

**Qwen3.5-0.8B · PyTorch · LoRA · Selenium**

给模型一张截图和一句自然语言指令，让它预测目标控件的位置。执行器将预测坐标换算成浏览器点击位置，再检查页面状态是否按预期改变。

在按应用家族划分的 ShowUI-desktop 测试集上，微调将框内命中率从 **17.09% 提升到 38.59%**。在两种本地合成页面上，模型完成了 **32/32** 项单次点击任务。

[实验报告](docs/results/README.md) · [完整对比表](docs/results/comparison.csv) · [训练与评测指南](grounding/README.md) · [模型选择记录](docs/results/manifest.json)

## 一次实际点击

四张卡片都有同名的 Open 按钮。下面的指令要求模型根据项目标题选对其中一个。

> The Open button on the project card titled "Release planning".

![本地合成页面，四张项目卡片各有 Open 和 Archive 两个按钮](docs/click-example.png)

模型输出归一化坐标 `[94, 428]`。执行器将它换算为 956 × 661 视口中的 `(89, 282)`，点击后读到了标题为 **Release planning** 的对话框。[查看这次点击的原始坐标和页面状态](docs/click-example.json)

这个实验只给模型截图和文字。页面元素信息用于构造标注、核验点击结果。另一个多字段表单演示还会用页面状态决定下一步，并在输入前检查焦点，避免误写其他字段。

## 如何评测

- **划分数据**。按应用家族划分公共数据，按页面布局划分合成数据。统一图像尺寸和 RGB 像素的哈希算法，检查训练与验证、开发、测试图片没有重合。
- **微调模型**。合并 5,354 条清洗后的公共指令和 384 条合成指令。冻结视觉编码器和基座参数，只训练语言侧 LoRA，并仅对回答部分计算损失。
- **选定模型**。四个候选分别评测 628 条公共验证指令和 64 条相邻控件开发指令。按 692 条指令合并计算命中率，冻结唯一优胜模型后再测基座和优胜模型。浏览器成绩不参与排名。

| 候选 | 公共验证 / 628 | 相邻控件 / 64 | 合并命中率 |
| --- | ---: | ---: | ---: |
| 基座 | 137 | 31 | 24.28% |
| clean-003 | 286 | 41 | 47.25% |
| 低学习率混合组 | 286 | 47 | 48.12% |
| **full-epoch-001** | **291** | 46 | **48.70%** |

优胜模型在合并验证中比第二名多命中 4 条。以下测试结果回答的是微调后相对基座的变化。没有用测试集对两个微调候选重新排名。

| 冻结后的完整测试 | 严格整数坐标格式合法率 | 框内命中率 | 命中数 |
| --- | ---: | ---: | ---: |
| Qwen3.5-0.8B | 16.95% | 17.09% | 244 / 1,428 |
| **Qwen3.5-0.8B + LoRA** | **99.72%** | **38.59%** | **551 / 1,428** |

统一使用 524,288 像素上限、128 个输出 token 和确定性解码。严格格式只接受纯 JSON 整数数组 `[x, y]`。框内命中率还兼容原生框等输出，取框中心判定，无法解析的样本计失败。

**结果适用范围**。公共测试集由 19 张截图上的 1,428 条指令组成，使用项目自定义划分，不能直接与官方榜单对比。早期实验已评测其中 256 条。浏览器的 32 个用例来自 8 张本地合成页面截图，只衡量一次点击是否成功。训练与测试的中断恢复记录见[报告](docs/results/README.md)。

## 快速上手

只需要 Python 3.12 即可核对已发布的汇总数字、选模顺序和示例截图哈希。该命令不加载模型，也不会下载数据。

```bash
git clone https://github.com/Spike-Zhu81/gui-agent.git
cd gui-agent
python verify_results.py
```

要运行本地表单演示，请先安装 Edge、Ollama，并准备独立 Python 环境。

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover
ollama pull qwen3.5:4b-q4_K_M
.\.venv\Scripts\python.exe form_agent.py --no-pause
```

根目录的演示使用 Ollama 4B 量化模型。上表使用的是独立的 0.8B 视觉定位模型。复现微调或运行 0.8B 点击服务请看[训练指南](grounding/README.md)。

| 想了解的部分 | 从这里开始 |
| --- | --- |
| 点击换算、异常恢复与表单保护 | [demo_agent.py](demo_agent.py) · [recovery.py](recovery.py) · [form_workflow.py](form_workflow.py) |
| 数据划分、清洗和合成相邻控件 | [prepare_data.py](grounding/prepare_data.py) · [clean_data.py](grounding/clean_data.py) · [build_adjacent_data.py](grounding/build_adjacent_data.py) |
| 单轮微调、评测、模型冻结 | [train_epoch.py](grounding/experiment/train_epoch.py) · [evaluate_final.py](grounding/experiment/evaluate_final.py) · [freeze.py](grounding/experiment/freeze.py) |
| 本地推理服务与浏览器执行 | [serve.py](grounding/serve.py) · [run_adjacent_transfer.py](grounding/run_adjacent_transfer.py) |

模型来自 [Qwen/Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B)，公共数据来自 [showlab/ShowUI-desktop](https://huggingface.co/datasets/showlab/ShowUI-desktop)。仓库提供源码、合成示例与汇总证据。原始公共截图、模型权重、逐条数据和本地运行日志不随仓库分发。
