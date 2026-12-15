# ColorGUI Agent

<p align="center">
  <a href="https://arxiv.org/abs/2612.18323"><img src="https://img.shields.io/badge/arXiv-2612.18323-b31b1b.svg" alt="arXiv"></a>
  <a href="https://huggingface.co/collections/MadeAgents/colorgui"><img src="https://img.shields.io/badge/Hugging%20Face-ColorGUI-orange.svg" alt="Hugging Face"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-yellow.svg" alt="License"></a>
</p>

<p align="center">English | <a href="README_zh.md">简体中文</a></p>

ColorGUI Agent is a lightweight version of mobile GUI agent. It keeps only the agent workflow: planning, two-screenshot memory compression, and action decision.

This repository is a reference implementation of the ColorGUI agent workflow, intended for research and demonstration. It controls an Android phone over USB with adb. Performance in real-world use or on public benchmarks depends on the device setup and the harness, so you may need to adapt the harness to your own devices and tasks.

## Results

<p align="center">
  <img src="assets/benchmark.png" alt="ColorGUI benchmark results" width="100%">
</p>

- [Trajectory examples](docs/case.pdf): annotated reference trajectories, and typical failures in testing such as early stopping, action loops, and wrong answers.
- [Prompts](docs/prompt.pdf): prompts used for post-training data construction, mock apps, and knowledge evolution. The prompts the agent uses at run time are in `colorgui/prompts.py`.

## Setup

1. Connect an Android phone over USB and configure it as follows. The phone should show up in `adb devices`.
   - In Developer options, turn on **USB debugging** and **Disable adb authorization timeout**.
   - Turn on **Stay awake** (the screen never sleeps while charging).
   - Set the screen lock to **None**.
2. Install and enable [ADBKeyboard](https://github.com/senzhk/ADBKeyBoard), which is required for text input.
   ```bash
   adb install <downloaded APK>
   adb shell ime enable com.android.adbkeyboard/.AdbIME
   adb shell ime set com.android.adbkeyboard/.AdbIME
   ```
3. Serve the model with vLLM:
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
4. Install this project (Python 3.10+):
   ```bash
   pip install -e .
   ```

## Usage

Pass the query on the command line:

```bash
python -m colorgui "帮我在百度地图上查故宫博物院的联系电话" \
    --base-url http://localhost:8000/v1 \
    --model ColorGUI
```

`--base-url` and `--model` can also be set with the environment variables `COLORGUI_BASE_URL` and `COLORGUI_MODEL`.

| Option | Description |
| --- | --- |
| `--serial` | Device serial, needed when several phones are connected |
| `--apps` | Map from app names to package names. Defaults to `colorgui/apps.json`, which covers common apps; add more as needed |
| `--max-steps` | Maximum number of steps, 50 by default |
| `--log-dir` | Save the screenshot and model output of every step |

The prompts are in Chinese, and the model is trained mainly on Chinese apps, so queries work best in Chinese.

## Workflow

```mermaid
flowchart TD
    A[Task] --> B[Planning]
    B --> C[Open the first app]
    C --> D[Screenshot]
    D --> E[Memory compression<br/>screenshots before and after the last action]
    E --> F[Decision<br/>two screenshots + memory, one action]
    F --> G{Done?}
    G -- No --> H[Execute the action with adb]
    H --> D
    G -- Yes --> I[Completion check and answer]
```

1. **Planning** runs once. It rewrites the task, splits it into sub-tasks, and picks the first app to open.
2. **Memory compression** runs at every step from the second screenshot on, synchronously: the decision waits for it. Its input is the screenshots taken before and after the last action, plus the current memory. The model compares the two screenshots, judges whether the last action took effect, and updates the memory: screen changes, result of the last action, current state, confirmed progress, key information, and what remains to be done.
3. **Decision** also sees two screenshots. The previous screenshot, with the last action drawn on it (tap position or swipe path), is followed by the model's previous output and then the current screenshot, forming one dialogue turn. The task, plan, recent steps, and compressed memory are added as well. The model outputs one action: tap, long press, swipe, type, key press, open app, wait, or finish. Coordinates are relative, from 0 to 999.
4. **Execution** runs the action with adb and waits for the page to settle before the next step.

## Test set

`data/testset_open_source_300.json` is our test set, a subset of the 1,000-task test set in our paper. It has 300 tasks across common apps such as Xiaohongshu, Douyin, Ctrip, Taobao, and Baidu Maps; 33 of them span multiple apps. Each task has the following fields:

| Field | Description |
| --- | --- |
| `App_name` | App the task runs in; "跨APP" for cross-app tasks |
| `Task` | User instruction, i.e. the query passed to the agent |
| `checkpoints` | Key steps the task must reach, used to judge completion |
| `prerequisites` | Conditions to prepare before running, e.g. a specific photo in the gallery; empty if none |

## Files

| File | Content |
| --- | --- |
| `colorgui/agent.py` | Main loop |
| `colorgui/planner.py` | Planning |
| `colorgui/memory.py` | Memory compression |
| `colorgui/operator.py` | Two-screenshot decision and checks |
| `colorgui/actions.py` | Action parsing and coordinate conversion |
| `colorgui/prompts.py` | Prompts |
| `colorgui/device.py` | adb device control |
| `colorgui/model.py` | Model client |
| `data/testset_open_source_300.json` | Test set |
| `docs/case.pdf` | Trajectory examples |
| `docs/prompt.pdf` | Prompts used in training |
| `assets/` | Images used in the README |

## License

This project is released under the [MIT License](LICENSE).
