# 训练与评测指南

从仓库根目录进入 `grounding/`。下面的命令用于一次新的独立复现，保留原始实验的[计划](../docs/results/plan.json)、[选模记录](../docs/results/manifest.json)和[指标](../docs/results/summary.json)作为参考。训练需要自行获取公开数据和模型。仅检查汇总可在仓库根目录运行 `python verify_results.py`。

## 1. 环境与数据

参考环境为 Ubuntu、Python 3.12、RTX 3080 10 GB、CUDA 12.6 版 PyTorch。浏览器步骤需要 Edge、Selenium 和 Pillow。Windows 和 WSL 分开运行时，确保两端访问同一份工作目录。浏览器版本与字体可能影响合成截图。

```bash
cd grounding
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-lock.txt --extra-index-url https://download.pytorch.org/whl/cu126
python -m pip install selenium==4.52.0
python -c "import torch; print(torch.cuda.get_device_name(0)); assert torch.cuda.is_bf16_supported()"
python prepare_data.py
python audit_data.py
python clean_data.py
python download_model.py
python build_adjacent_data.py
python -m unittest test_integrity test_correction
```

`requirements-lock.txt` 是原训练环境的版本快照，其他平台需要匹配本机显卡的 PyTorch。Windows 上可用仓库根目录的演示环境运行 `build_adjacent_data.py` 和浏览器客户端。历史错题回放测试在没有对应历史数据时会跳过。

- 公共数据固定为 [ShowUI-desktop](https://huggingface.co/datasets/showlab/ShowUI-desktop) 的 `0d190dfee8ca2cb24f1a7157f8bdde52845d5348` 版本。分组后有 5,440 条训练指令，仅清洗训练集内同图同指令对应多个框的 86 条记录。
- 本地相邻控件数据包含 384 条训练指令和 64 条开发指令。同步生成的 200 条混合子集用于低学习率对照。
- [Qwen3.5-0.8B](https://huggingface.co/Qwen/Qwen3.5-0.8B) 固定为 `2fc06364715b967f1860aea9cf38778875588b17`。下载完成后，训练流程使用本地缓存。

## 2. 生成两个参考候选

每条命令需要新的输出目录。先在清洗后的公共数据上微调 500 步，再从这个适配器继续训练混合组 100 步。混合组重新初始化优化器。

```bash
python train.py --data data/train-clean.jsonl --out outputs/clean-003 --steps 500 --accum 2 --lr 1e-4 --seed 42 --max-pixels 524288 --memory-fraction 0.5 --empty-cache-every 1
python train.py --data data/adjacent-v1-mixed.jsonl --init-adapter outputs/clean-003/adapter --out outputs/adjacent-low-lr-v1-mixed --steps 100 --accum 2 --lr 1e-5 --seed 109 --max-pixels 524288 --memory-fraction 0.5 --empty-cache-every 1
```

## 3. 从基座训练一轮并比较四个候选

```bash
python init_experiment.py
python outputs/full-epoch-001/source/pipeline.py trainval
```

初始化脚本检查本地候选的基座版本及图像预算，记录本次生成的适配器哈希，再把实验脚本复制到新的输出目录。公开版本移除了原机器的跨盘自动同步。首次复现不需要早期测试预测文件。不要使用 `python -O`，完整性检查依赖断言。

新模型从基座初始化，按种子 109 打乱 5,738 条指令，每次累计两条，共 2,869 步。采用 BF16、LoRA rank 8、alpha 16、dropout 0.05 和梯度检查点。学习率前 287 步升至 5e-5，再按余弦曲线降至 5e-6。脚本核对训练日志中的样本顺序，再依次验证基座、两个参考候选和新模型。

## 4. 本地单次点击

在训练环境中启动只监听本机的定位服务。

```bash
python serve.py --adapter outputs/full-epoch-001/train/adapter --port 8767 --parser compat --max-new-tokens 128 --max-pixels 524288
```

在能运行 Edge 的另一个终端中进入同一个 `grounding/` 目录。先用已知目标中心检查浏览器，再使用模型预测。每个用例只允许点击一次。两条命令都要求使用新的输出目录。

```bash
python run_adjacent_transfer.py --oracle-check --max-pixels 524288 --expected-adapter outputs/full-epoch-001/train/adapter/adapter_model.safetensors --out outputs/full-epoch-001/browser-oracle
python run_adjacent_transfer.py --port 8767 --max-pixels 524288 --expected-adapter outputs/full-epoch-001/train/adapter/adapter_model.safetensors --out outputs/full-epoch-001/browser
```

浏览器完成后停止定位服务，释放显存。页面文件按字节核验，使用原始换行格式。浏览器成绩单独报告。

## 5. 按验证结果冻结，最后一次性测试

```bash
python outputs/full-epoch-001/source/freeze.py
python outputs/full-epoch-001/source/pipeline.py test
```

排名按两组验证样本的合并命中数决定。平局时依次比较公共验证命中数、严格格式合法数，最后采用计划内固定顺序。冻结记录写入 `outputs/full-epoch-001/frozen/manifest.json`。测试仅评测基座和优胜模型，输出到 `outputs/full-epoch-001/test/`。训练、验证及测试步骤都不覆盖同名完整实验。

## 如何读结果

最终实验使用 [experiment/evaluate_final.py](experiment/evaluate_final.py) 同时计算严格整数坐标格式率和兼容框内命中率。早期的 `evaluate.py`、`compare.py` 及各阶段报告保留了当时的评测方式，部分只使用验证子集，不能混入最终排名。历史脚本中有依赖当时特定文件哈希或运行记录的实验，复现主流程请使用上面的命令。

公开目录只包含合成示例、摘要、配置、哈希与代码。没有发布历史模型、完整日志或逐条公共预测。原实验经历检查点恢复和验证中断，详见[实验报告](../docs/results/README.md)。独立复现可能因运行环境产生数值差异。
