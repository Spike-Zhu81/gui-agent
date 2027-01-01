# GUI Agent · 多模态网页规划、定位与执行

**Qwen3.5-4B · Qwen3.5-0.8B · LoRA · Playwright · PyTorch · Ollama**

给出一句任务指令，4B 规划器根据可见控件和执行历史选择下一步，0.8B 视觉模型在截图上定位。浏览器检查落点、焦点和实际事件，再把新页面状态交回规划器。支持搜索、输入、下拉选择、滚动、弹窗与跨页操作。

[最新长程评测](agent/long_horizon/README.md) · [五轮微调记录](agent/long_horizon/PROGRESS.md) · [早期浏览器示例](agent/README.md) · [浏览器实验](docs/agent/README.md) · [五个案例回放](docs/agent/replay.html) · [置信度与局部放大](agent/zoom/README.md) · [微调与单步评测](docs/results/README.md)

## 4B 规划器能独立完成长程任务吗？

在 30 个新建的离线网页流程中，对同一个量化底座切换第五轮 LoRA，给每题 30 次点击机会。**两组严格通过均为 0/30**。把相同的参考页面和历史交给两个版本时，下一步命中从 **81/150（54.0%）提高到 100/150（66.7%）**。单步选择的改善还没有带来整题成功。

| 原版 → 第五轮 LoRA | 多记录处置 | 跨页检索与比选 | 动态配置与恢复 |
| --- | ---: | ---: | ---: |
| 平均最终子目标得分 | 2.2% → 10.2% | 7.7% → 13.5% | 11.3% → 23.9% |
| 相同参考状态命中数，每组 50 次 | 22 → 36 | 27 → 29 | 32 → 35 |

**从一个失败案例看区别。** 简讯推送任务里，原版反复选择受众。V5 已经恢复过一次同步并选好六项设置，却在人数上限页返回，反复点击已经关闭的跟踪选项。用 Node.js 20+ 在仓库根目录运行下面两行，就能复算全部任务并生成可在浏览器打开的交互回放，无需模型或联网。

```sh
node agent/long_horizon/verify.cjs --show c03
node agent/long_horizon/replay.cjs long-horizon-replay.html
```

[实验条件、速度和电量](agent/long_horizon/README.md) · [规划器与训练数据构成](agent/long_horizon/PLANNER.md) · [任务定义](agent/long_horizon/tasks.cjs) · [逐步评分](agent/long_horizon/verify.cjs)

## 早期实验里一次被拦下的错误选择

用户要求报名午餐和晚餐之间的陶艺课。初版把时间选成了上午，并提交了错误记录。增加选项复核后，规划器仍然先提议上午。同一个模型在看不到首次答案时给出下午。执行器拦下冲突提议，规划器重新选择下午，最后核对预览和保存结果。

![工作坊报名回放，左侧为当前网页，右侧显示上午的提议被拦截，复核结果为下午](docs/agent/example.png)

下载或克隆仓库后，在浏览器打开 [docs/agent/replay.html](docs/agent/replay.html)。单个 HTML 文件已内嵌五个本地模拟案例，含相反填写顺序、滚动定位与上述失败对照。回放无需安装模型。

## 早期多步回归和单步定位

| 实验 | 条件 | 结果 |
| --- | --- | --- |
| [有规则辅助的多步网页任务](docs/agent/README.md) | 图书借阅、设备预约、工作坊报名，24 条英文指令 | 首测 **22/24**，修订后同题复测 **23/24**，发布代码完整回归 **24/24** |
| [相反顺序对照](docs/agent/episodes.csv) | 12 对任务，成对固定页面、业务目标与填写内容 | 三批首次执行的字段顺序 **24/24** 正确，其中 **22/24** 同时通过终态验收 |
| [离线置信度门控](agent/zoom/README.md) | ShowUI-desktop 自划分验证集，10 张截图上 628 条指令 | 首次命中 291 条，对 203 条复核后命中 306 条，**46.34% → 48.73%** |
| [单步视觉定位](docs/results/README.md) | 自划分测试集，19 张截图上 1,428 条指令 | 基座至 LoRA 的框内命中率 **17.09% → 38.59%** |

这里的 24 条任务与上方 30 条长程任务采用不同的网页、执行器和评测条件。发布回归沿用了看过失败案例的任务，不能用于估算开放网站成功率。浏览器实验用 DOM 检查落点来触发二次定位，离线实验另测按置信度触发的效果。

## 复算早期实验

在仓库根目录使用 Python 3.10+ 运行以下命令。只读取随仓库发布的摘要和匿名标记。

```bash
python verify_results.py
python agent/zoom/score_zoom.py
python agent/verify.py
```

要运行完整双模型流程，请看[环境和模型配置](agent/README.md)。[规划器](agent/planner.cjs)、[定位器](agent/grounder.py)、[浏览器执行器](agent/browser.cjs)、[评分脚本](agent/judge.py)和[逐步核验](agent/audit.cjs)均可单独查看。

## 单步定位示例

四张卡片都有同名的 Open 按钮。下面的指令要求模型根据项目标题选对其中一个。

> The Open button on the project card titled "Release planning".

![本地合成页面，四张项目卡片各有 Open 和 Archive 两个按钮](docs/click-example.png)

模型输出归一化坐标 `[94, 428]`。执行器将它换算为 956 × 661 视口中的 `(89, 282)`，点击后读到了标题为 **Release planning** 的对话框。[查看这次点击的原始坐标和页面状态](docs/click-example.json)

这个实验只给模型截图和文字。页面元素信息用于构造标注、核验点击结果。多步规划器还会读取可见页面状态，并在输入前检查焦点。

## 视觉模型的训练与单步评测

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

## 运行早期 Selenium 表单演示

使用 Python 3.12 核对单步定位结果后，可以单独运行早期表单演示。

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

长程规划使用 [Qwen/Qwen3.5-4B](https://huggingface.co/Qwen/Qwen3.5-4B)，视觉模型来自 [Qwen/Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B)，公共数据来自 [showlab/ShowUI-desktop](https://huggingface.co/datasets/showlab/ShowUI-desktop)。仓库提供源码、合成示例与汇总证据。仓库不分发原始公共截图、模型权重和完整运行日志。匿名命中标记与模拟任务摘要用于核对公开数字。
