# ColorGUI Agent

<p align="center">
  <a href="https://arxiv.org/abs/2612.18323"><img src="https://img.shields.io/badge/arXiv-2612.18323-b31b1b.svg" alt="arXiv"></a>
  <a href="https://huggingface.co/collections/MadeAgents/colorgui"><img src="https://img.shields.io/badge/Hugging%20Face-ColorGUI-orange.svg" alt="Hugging Face"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License"></a>
</p>

<p align="center"><a href="README.md">English</a> | 简体中文</p>

ColorGUI 是手机 GUI Agent 的精简版本，只保留了 agent 的调用流程：规划、双截图记忆压缩和决策。

本仓库是 ColorGUI agent 调用流程的参考实现，用于研究和演示，通过 USB 连接手机、用 adb 控制。实际使用或跑公开评测时，效果取决于设备环境和 harness，可能需要根据自己的设备和任务调整 harness。

## 效果

<p align="center">
  <img src="assets/benchmark.png" alt="ColorGUI benchmark results" width="100%">
</p>

- [轨迹示例](docs/case.pdf)：带标注的参考轨迹，以及测试中的典型失败案例，如提前结束、动作循环、答案错误。
- [提示词](docs/prompt.pdf)：后训练数据构造、Mock App 和知识演化使用的提示词。agent 运行时的提示词见 `colorgui/prompts.py`。

## 准备

1. 用 USB 线连接安卓手机，并在手机上完成以下设置，`adb devices` 能看到设备即可：
   - 在开发者选项中开启 **USB 调试**，并开启 **停用 adb 授权超时功能**；
   - 开启 **充电时不休眠**（开发者选项中的“保持唤醒状态”）；
   - 锁屏方式设为 **无**。
2. 安装并启用 [ADBKeyboard](https://github.com/senzhk/ADBKeyBoard)，输入文字依赖它。
   ```bash
   adb install <下载的 APK>
   adb shell ime enable com.android.adbkeyboard/.AdbIME
   adb shell ime set com.android.adbkeyboard/.AdbIME
   ```
3. 用 vLLM 部署模型：
   ```bash
   python -m vllm.entrypoints.openai.api_server \
       --host 0.0.0.0 \
       --port 8000 \
       --trust-remote-code \
       --served-model-name ColorGUI \
       --model /path/to/ColorGUI \
       --tensor-parallel-size 2 \
       --dtype bfloat16 \
       --max-model-len 30000 \
       --gpu-memory-utilization 0.80 \
       --mm-processor-cache-gb 0
   ```
4. 安装本项目（Python 3.10+）：
   ```bash
   pip install -e .
   ```

## 运行

命令行直接传入 query：

```bash
python -m colorgui "帮我在百度地图上查故宫博物院的联系电话" \
    --base-url http://localhost:8000/v1 \
    --model ColorGUI
```

`--base-url` 和 `--model` 也可以用环境变量 `COLORGUI_BASE_URL`、`COLORGUI_MODEL` 设置。

| 参数 | 说明 |
| --- | --- |
| `--serial` | 设备序列号，连接多台手机时使用 |
| `--apps` | 应用名到包名的映射，默认 `colorgui/apps.json`，已包含常用应用，可按需补充 |
| `--max-steps` | 最大步数，默认 50 |
| `--log-dir` | 保存每一步的截图和模型输出 |

## 流程

```mermaid
flowchart TD
    A[用户任务] --> B[规划]
    B --> C[打开第一个应用]
    C --> D[截图]
    D --> E[记忆压缩<br/>上一步执行前后两张截图]
    E --> F[决策<br/>两张截图 + 记忆，输出一个动作]
    F --> G{任务完成?}
    G -- 否 --> H[adb 执行动作]
    H --> D
    G -- 是 --> I[完成检查并给出回答]
```

1. **规划**：执行一次。改写任务，拆分子任务，选出第一个要打开的应用。
2. **记忆压缩**：从第二次截图起每一步都执行，且与决策同步，决策会等它完成。输入是上一个动作执行前和执行后的两张截图，以及当前记忆。模型对比两张图，判断上一步是否生效，并把记忆更新为：截图变化、最近执行结果、当前状态、已确认完成的内容、关键信息、待完成的内容。
3. **决策**：输入同样是两张截图。上一张截图上画出了刚执行的动作（点击位置、滑动轨迹），后面接着模型上一步的输出，再接当前截图，构成一轮对话；同时附上任务、规划、最近几步和压缩后的记忆。模型输出一个动作：点击、长按、滑动、输入、按键、打开应用、等待或结束。坐标为 0–999 的相对坐标。
4. **执行**：通过 adb 执行动作，等待页面稳定后进入下一步。

## 测试集

`data/testset_open_source_300.json` 是我们的测试集，取自论文中 1000 条任务的测试集，共 300 条任务，覆盖小红书、抖音、携程、淘宝、百度地图等常用应用，其中 33 条为跨应用任务。每条任务包含以下字段：

| 字段 | 说明 |
| --- | --- |
| `App_name` | 任务所在应用，跨应用任务为“跨APP” |
| `Task` | 用户指令，即传给 agent 的 query |
| `checkpoints` | 完成任务需要达到的关键步骤，用于判断任务是否完成 |
| `prerequisites` | 运行前需要准备的条件，如相册中已有指定照片，为空表示无 |

## 目录

| 文件 | 内容 |
| --- | --- |
| `colorgui/agent.py` | 主循环 |
| `colorgui/planner.py` | 规划 |
| `colorgui/memory.py` | 记忆压缩 |
| `colorgui/operator.py` | 双截图决策与检查 |
| `colorgui/actions.py` | 动作解析与坐标换算 |
| `colorgui/prompts.py` | 提示词 |
| `colorgui/device.py` | adb 设备控制 |
| `colorgui/model.py` | 模型接口 |
| `data/testset_open_source_300.json` | 测试集 |
| `docs/case.pdf` | 轨迹示例 |
| `docs/prompt.pdf` | 训练使用的提示词 |
| `assets/` | README 用到的图片 |

## 许可证

本项目基于 [MIT License](LICENSE) 开源。
