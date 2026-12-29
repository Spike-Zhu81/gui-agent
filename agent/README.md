# 本地多步 GUI Agent

[浏览器实验记录](../docs/agent/README.md) · [离线回放](../docs/agent/replay.html) · [置信度与局部放大](zoom/README.md)

本目录是独立的多步浏览器实验。仓库根目录的 Selenium 演示和 grounding 训练代码继续保留。本文命令默认从仓库根目录运行。

## 先查看结果

打开本地 `docs/agent/replay.html`，可对比两条相反指令和同一任务修复前后的行为。文件内嵌本地模拟页面截图，无需模型或网络。以下命令用 Python 3.10+ 标准库和 Node.js 20+，无需浏览器。

```bash
python verify_results.py
python agent/verify.py
python agent/zoom/score_zoom.py
python -m unittest discover -s agent
python -m unittest discover -s agent/zoom
node --test agent/test_planner.cjs
```

第一条核对历史训练与单步测试汇总，第二条从精简逐题记录复算多步任务分组并检查发布代码指纹，第三条用匿名命中标记复算视觉复核策略。修改了模型或运行代码后，第二条会提示与归档版本的差异。复算历史统计无需联网，重新判定每个原始坐标仍需运行模型或保留原始实验数据。

## 模块

| 文件 | 职责 |
|---|---|
| [suite.cjs](suite.cjs) | 每条任务隔离运行，每步重新读取页面。仅把任务原文、可见控件和近期动作传入决策函数 |
| [planner.cjs](planner.cjs) 和 [protocol.cjs](protocol.cjs) | 4B 从当前候选中选择动作，提取搜索词，独立复核下拉选项，必要时重判提前停止 |
| [constraints.cjs](constraints.cjs) | 处理否定和改口，区分先后关系与提交权限 |
| [engines.cjs](engines.cjs) 和 [grounder.py](grounder.py) | 本地 Ollama 与独立 CUDA 进程，记录实际模型指纹、推理结果和时间 |
| [browser.cjs](browser.cjs) | 检查可见性与焦点，执行鼠标和键盘动作，捕获受信任的浏览器事件 |
| [judge.py](judge.py) 和 [audit.cjs](audit.cjs) | 分开检查最终状态与操作顺序，校验轨迹、截图、推理请求和浏览器事件 |
| [replay.py](replay.py) | 输出离线 HTML，包含逐步截图、预测点、放大框、失败原因及最终记录 |

## 运行模拟网页

需要 Playwright 和 Edge。默认使用已安装的 Edge。也可安装 Playwright Chromium，并设置 `GUI_AGENT_BROWSER=chromium`。执行下面的页面检查会用预设动作测试站点和控件，**不调用模型，不计入模型成绩**。目录名需未被占用。

```bash
cd agent
npm install
node preflight.cjs artifacts
```

## 在本机运行两个模型

以下命令都在 `agent/` 目录中执行。运行前需要以下资源。

- 本地 Ollama 运行于 `127.0.0.1:11434`，已准备 `qwen3.5:4b-q4_K_M`。模型名和参考摘要见 [config.json](config.json)。
- 支持 CUDA 的 Python 环境、[训练依赖](../grounding/requirements-lock.txt)、已缓存的 Qwen3.5-0.8B 基座以及本地 PEFT 适配器。视觉进程强制离线，基座修订号见 [common.py](../grounding/common.py)。参考 [训练指南](../grounding/README.md) 准备自己的模型。仓库不附带权重。
- 适配器目录必须包含 `adapter_config.json` 与 `adapter_model.safetensors`。默认读取仓库内 `grounding/outputs/full-epoch-001/frozen/adapter`。设置 `GUI_AGENT_ADAPTER` 可直接指定目录。自训练权重的摘要可能不同，核验结果会标记是否匹配参考权重。

Windows 上使用 WSL 运行视觉进程时，在 PowerShell 中按本机安装位置设置 Linux 路径。

```powershell
$env:GUI_AGENT_WSL_DISTRO = 'Ubuntu-24.04'
$env:GUI_AGENT_PYTHON = '/path/to/venv/bin/python'
$env:GUI_AGENT_ADAPTER = '/path/to/frozen/adapter'
```

原生运行不设 `GUI_AGENT_WSL_DISTRO`，使用系统对应的 Python 和模型路径。以下示例先跑 6 条相反顺序任务，输出到新的目录。

```bash
node suite.cjs extra runs/extra
python judge.py runs/extra --out reports/extra
node audit.cjs runs/extra reports/extra
python replay.py runs/extra reports/extra
node test_view.cjs reports/extra
```

将上例中的 `extra` 全部替换为批次名即可运行其他任务。每次使用新的输出位置。回放引用同级运行目录中的截图，移动时保留相对路径。

| 批次名 | 内容 |
|---|---|
| main | 三种业务各 8 条，两个视口宽度各 12 条 |
| preview | main 中只允许查看最终预览的 6 条 |
| order | 使用 before 描述顺序的 3 对任务 |
| fresh | 6 对不同表达的顺序指令，包含提交和仅预览 |
| extra | 3 对追加指令，包含 after 句式 |

运行入口使用同一份最新规划策略。历史批次的区别见实验记录。每题最多 15 次决策，禁用应用层推理缓存。在新进程重新载入模型时，预热与环境初始化不计入任务时间。

只允许本地模拟域下的页面导航，所有其他网页请求均拦截。所有确认操作只写入当前浏览器上下文。测试页的字段、控件类型和授权规则都有限，不能直接用于真实交易。原始截图、模型回复和浏览器日志仅保存在本机。
