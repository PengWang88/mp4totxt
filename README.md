# mp4totxt · 本地音视频转字幕与总结 Prompt 生成工具

[![平台](https://img.shields.io/badge/platform-Windows%2010%2F11%20x64-0078D6?style=flat-square)](#快速开始)
[![Python](https://img.shields.io/badge/Python-3.12-3776AB?style=flat-square&logo=python&logoColor=white)](#快速开始)
[![GPU](https://img.shields.io/badge/GPU-NVIDIA%20CUDA-76B900?style=flat-square&logo=nvidia&logoColor=white)](#快速开始)
[![模型](https://img.shields.io/badge/model-Qwen3--ASR%20%2B%20ForcedAligner-6B4FBB?style=flat-square)](#架构与工作流程)
[![许可](https://img.shields.io/badge/license-MIT-2EA44F?style=flat-square)](LICENSE)

## TL;DR

mp4totxt 是一个面向 Windows + NVIDIA GPU 的本地音视频转字幕桌面工具。把视频、音频或整个文件夹拖进 PySide6 界面，程序用 FFmpeg 抽取 16 kHz 单声道 WAV、Silero VAD 切出语音区间，再以 Qwen3-ASR 识别、Qwen3-ForcedAligner 生成字级时间戳，最终写出 SRT 字幕和可直接交给 LLM 的总结 Prompt。音频全程在本机处理，不上传云端；支持批量队列、单文件起止时间与相对时间轴。

## 展示

![mp4totxt 主界面：拖拽区、字幕队列表格、输出与模型设置、底部字幕预览](docs/screenshots/main-window.png)

<sub>主界面（仓库自带截图，未修改）：顶部队列与拖拽区、输出目录和模型选项、底部“字幕预览”。</sub>

## 核心亮点

1. **面向 6 GB 显存的两段式模型编排**：Qwen3-ASR（1.7B/0.6B）与 Qwen3-ForcedAligner-0.6B 不同时驻留——完成全部区间识别后先卸载 ASR、`torch.cuda.empty_cache()`，再加载对齐器。`_pick_asr_model` 在 CUDA 可用显存低于 4.6 GB 时自动选 0.6B。作者本机实测 1.7B 峰值显存约 5.5 GB。
2. **从音频切分到字级对齐的确定性流水线**：FFmpeg 抽 16 kHz 单声道 PCM；Silero VAD 给出语音区间后按 0.20 s 补白、合并小于 0.30 s 的间隙、把超过 45 s 的区间继续切块；ForcedAligner 的字符级时间再通过 `SequenceMatcher` 对齐回 ASR 原文，并对相邻区间做重叠去重。
3. **可解释的字幕规整规则**：按句末标点、长句中的标点和字符长度分组（28 字软上限、30 字强制切），随后用 1 s 下限、7 s 上限、9 字/秒 CPS 与下一条起点前 80 ms 的约束修正时间轴，最后优先在标点和空格处折行为最多两行。主要阈值集中在 `app/core/config.py`，部分规则阈值与提示阈值写在对应模块内；规则是启发式，见[已知限制](#已知限制)。
4. **把字幕直接变成 LLM 输入**：每个完成的 SRT 同时生成 `*.summary-prompt.md`——清洗“呃/嗯/额”等填充词、按约 420 字分段、每 5 分钟插入 `[HH:MM:SS]` 锚点，填入可编辑的 `prompt_template.md`。转写超过 60,000 字时只在开头追加提醒，不截断内容。
5. **为日常批处理设计的桌面流程**：拖拽文件或文件夹（递归）入队，表格逐条显示状态与进度；每个任务由 `QProcess` 启动独立 `worker.py`，进度以 JSON 行写回界面；“取消当前”直接终止子进程；重名输出自动加 `(1)`；配置保存在本地 `config.json`。
6. **离线优先、仓库轻量**：模型只在首次点击“开始”且检测到模型不完整时，询问后从 ModelScope 下载（约 8.4 GB，`models/` 不随 Git 分发）。下载按文件大小跳过已完成的文件，`.part` 写完后再原子替换。

## 技术栈

| 层 | 选型 |
| --- | --- |
| 桌面界面 | Python 3.12（`scripts/setup.ps1` 用 `uv` 创建 `.venv`）、PySide6（`QMainWindow`、`QProcess`、`QThread`） |
| 音频处理 | FFmpeg（`tools/ffmpeg.exe`，安装脚本从 `imageio-ffmpeg` 复制）、PyAV（探测时长与音轨）、`soundfile`（读取 WAV） |
| 语音识别 | Qwen3-ASR-1.7B / 0.6B（经 `qwen-asr` 调用），默认 `language="Chinese"` |
| 字级对齐 | Qwen3-ForcedAligner-0.6B |
| 语音活动检测 | Silero VAD（`get_speech_timestamps`） |
| 推理 | PyTorch（安装脚本固定 `torch==2.14.1` 的 CUDA 12.6 轮子），`bfloat16`，`device_map="cuda:0"` |
| 后处理与输出 | 纯 Python（`difflib`、`re`、`pathlib`），SRT 以 UTF-8 BOM 写出 |
| 模型下载 | ModelScope HTTP API（`urllib`），线程池并发 3 个文件 |

## 架构与工作流程

```mermaid
flowchart TD
    U["视频 / 音频 / 文件夹"] --> GUI["PySide6 界面：拖拽、队列、输出设置"]
    GUI -->|"开始：QProcess 启动 worker.py"| W["scripts/worker.py"]
    W --> P["app.core.pipeline.process_file"]
    P --> PR["PyAV 探测时长与音轨"]
    P --> EX["FFmpeg 抽取 16 kHz 单声道 WAV"]
    EX --> VAD["Silero VAD：补白、合并间隙、45 s 分块"]
    VAD --> ASR["Qwen3-ASR：1.7B 优先，可用显存低于 4.6 GB 时用 0.6B"]
    ASR --> SW["卸载 ASR 并清理 CUDA 缓存"]
    SW --> AL["Qwen3-ForcedAligner-0.6B：字级时间戳"]
    AL --> SEG["segmenter：字符对齐、去重叠、断句、时间轴修正、折行"]
    SEG --> SRT["write_srt：UTF-8 BOM 的 .srt"]
    SEG --> PRM["prompt：去填充词、5 分钟锚点、模板渲染"]
    SRT --> OUT["底部字幕预览、队列自动继续"]
    PRM --> OUT2["同名 *.summary-prompt.md"]
    GUI -.->|"复制 Prompt / 打开输出目录"| OUT2
```

- **抽音轨**：`ffmpeg -y -hide_banner -loglevel error [-ss 开始] -i 输入 [-t 时长] -map 0:a:{audio_ordinal} -vn -ac 1 -ar 16000 -c:a pcm_s16le 输出.wav`。
- **VAD 与分块**：`speech_chunks` 调用 Silero VAD（`threshold=0.5`、`min_speech_duration_ms=250`、`min_silence_duration_ms=300`、`speech_pad_ms=100`、`max_speech_duration_s=45.0`、`return_seconds=True`），随后代码再两侧各补 0.20 s、跳过不足 0.2 s 的片段、合并间隔小于 0.30 s 的区间，并把仍超过 45 s 的区间自行按 45 s 切分；检测不到语音时退化为 `[0, min(时长, 45 s)]`。
- **识别与对齐**：ASR 以 `max_inference_batch_size=1`、`max_new_tokens=768`、`return_time_stamps=False` 逐区间识别；全部区间完成后卸载 ASR，再以 `aligner.align(audio=(片段, 采样率), text=识别文本, language=语言)` 获取字级 items。任一区间对齐抛异常时只对该区间发出 `warn` 事件并跳过，其余区间继续。
- **后处理到 SRT**：`segmenter.build_cues` 把 intervals 的字符时间映射、分组、拆分、合并并修正时长；`_wrap` 折行；`srt.write_srt` 以 `utf-8-sig`、`\n` 换行写出，条目从 1 编号。
- **Prompt**：`pipeline` 在写 SRT 后调用 `prompt.build_prompt`，失败只记录 `prompt_error`，不影响 SRT 成功产出。

## 快速开始

### 环境要求

| 项目 | 要求 |
| --- | --- |
| 系统 | Windows 10/11 x64 |
| GPU | NVIDIA GPU + CUDA。原作者说明：1.7B 建议 6 GB 显存，0.6B 可低至 4 GB 显存 |
| 内存 | 16 GB 起（原作者说明） |
| 磁盘 | 约 13 GB：模型约 8.4 GB + 依赖 |
| 网络 | 首次安装依赖、首次下载模型时需要联网（PyPI / PyTorch / ModelScope） |
| Python | 由 `scripts/setup.ps1` 自动准备 Python 3.12 与 `.venv`；README 原注：当前 Python 3.15 尚无 PyTorch 等轮子 |

### 安装

```powershell
powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
```

脚本实际执行以下步骤（按 `scripts/setup.ps1` 原文核对）：

1. 安装 `uv` 并在 `uv` 管理的目录中准备 Python 3.12；
2. 创建 `.venv`；
3. 从 `https://download.pytorch.org/whl/cu126` 安装 `torch==2.14.1`；
4. 安装 `requirements.txt`；
5. 若 `tools\ffmpeg.exe` 不存在，用 `imageio_ffmpeg.get_ffmpeg_exe()` 定位 FFmpeg 并复制到 `tools\ffmpeg.exe`；
6. 打印 PyTorch 版本、CUDA 是否可用与 GPU 名称。

> 安装脚本通过 `python` 命令引导 `uv`，运行前请确认终端中 `python` 可用。`requirements.txt` 未包含 PyTorch（由脚本单独安装）。另：当前 `requirements.txt` 列了流水线未使用的 `librosa`，而代码直接 `import av` 但未在 `requirements.txt` 显式列出 PyAV；手动配环境若遇到 `No module named 'av'`，需补装 PyAV。

安装完成后双击 `启动.bat`（等价于执行 `.venv\Scripts\pythonw.exe app\main.py`）。`启动.bat` 在缺少 `.venv\Scripts\pythonw.exe` 时会提示先运行 `scripts\setup.ps1`。

### 首次启动与模型下载

程序启动时不会自动下载模型。第一次点击“开始”时，若 `models_ready` 检查不完整，会先提示“模型不完整，请先下载模型后再开始。”并询问是否从 ModelScope 下载约 8.4 GB 模型。下载内容为三个目录：

- `models\Qwen3-ASR-0.6B\`
- `models\Qwen3-ForcedAligner-0.6B\`
- `models\Qwen3-ASR-1.7B\`

下载完成后窗口提示“模型下载完成”。每个文件先写到 `<文件名>.part` 再原子改名；重试时已有且大小匹配的文件会被跳过。模型下载走 ModelScope API，不依赖 HuggingFace。

## 使用指南

### 界面操作

1. **添加素材**：把文件或文件夹拖到顶部虚线框，或点击“添加文件…”。文件夹会递归查找 `MEDIA_EXTS` 列表中的扩展名并去重入队；每行显示文件、时长、开始/结束时间、状态和进度。
2. **输出目录**：默认留空，表示与源文件同目录；点击“浏览…”可统一指定输出目录。
3. **模型**：见[模型选项](#模型选项)。
4. **片段范围**：双击表格中的“开始”/“结束”单元格可编辑。开始默认 `00:00:00`，结束默认媒体总时长；结束时间超过媒体时长会被夹到时长上限。“片段时间轴从 0 开始”复选框见[片段转写与时间轴](#片段转写与时间轴)。
5. **开始**：点击“开始”后，队列行显示运行中与进度；完成后在窗口底部“字幕预览”显示该任务的 SRT 全文，状态栏提示字幕条数、耗时与 Prompt 字数；若生成了 Prompt，同一目录会出现 `*.summary-prompt.md`。
6. **队列与输出**：见下节。

### 队列、重跑与输出命名

| 操作 | 行为 |
| --- | --- |
| 完成后继续 | `_on_done` 在任务完成后自动调用 `start_next()`；重新点击“开始”也会按顺序选取第一个状态为“等待”/“失败”/“已取消”的任务执行 |
| “取消当前” | 终止当前 `worker.py` 子进程，该行状态变为“已取消”；`work\` 下已抽取的临时 WAV 可能保留（取消时子进程来不及清理） |
| “移除选中” / 右键“移除选中” | 未运行时直接移除；若选中行正在运行，会先询问“选中的文件正在处理，取消并移除吗？” |
| 右键“重新处理选中” | 把选中行中状态为“完成”/“失败”/“已取消”的任务重置为“等待”、清空进度与输出路径；**不会自动开始**，需再点“开始”。已有同名输出时会生成带 `(1)` 的新文件 |
| “复制 Prompt” | 复制选中任务的 `*.summary-prompt.md` 全文到剪贴板；选中行还没有 Prompt 或未选中任何行时，取最近一个已生成 Prompt 的任务 |
| “打开输出目录” | 打开最近一个已设置输出路径的任务的 SRT 所在目录 |
| 字幕预览 | 窗口底部只读区域，显示最近完成任务写入的 SRT 文本 |

输出命名规则（与 `main_window._output_for` 和 `pipeline.process_file` 一致）：

- SRT 输出目录：界面设置“输出目录”时写入该目录，否则与源文件同目录；
- 文件基名为源文件去后缀；当片段的开始时间大于 0 时，基名追加一个空格与开始时间（如 `视频名 00-10-00.srt`）；若目标已存在，则依次尝试 `视频名 00-10-00 (1).srt`、`… (2).srt`；
- Prompt 与对应 SRT 同目录、同基名，扩展名为 `.summary-prompt.md`；若重名则自动加 `(1)`、`(2)`…；
- 命令行 `transcribe.py` 默认输出 `Path(视频).with_suffix(".srt")`；`-o` 可指定 SRT 路径，Prompt 跟随该 SRT 的目录与基名。

### 模型选项

| 界面选项 | 传给 worker 的偏好 | 实际行为 |
| --- | --- | --- |
| 自动（1.7B，显存不足降 0.6B） | `1.7B` | CUDA 可用显存低于 4.6 GB 时选择 `0.6B`，否则 `1.7B` |
| 1.7B（更准） | `1.7B` | 与“自动”当前实现相同；可用显存低于 4.6 GB 时仍会降级，不会强制 1.7B |
| 0.6B（更快） | `0.6B` | 固定使用 `0.6B` |

显存判断来自 `torch.cuda.mem_get_info()` 的可用显存（字节除以 `1e9` 与 4.6 比较）。原作者说明：0.6B 更快、准确率略低；1.7B 峰值显存约 5.5 GB。

### 片段转写与时间轴

- **界面**：每行的“开始/结束”可编辑，建议使用 `时:分:秒` 格式（如 `00:10:00`）。代码还接受 `分:秒`（如 `10:00`，其中“分”须小于 60）和 0–59 的纯秒数（如 `59`）；`90` 这类纯秒数会报错“分钟和秒必须小于 60”。时间格式错误、开始时间不早于视频时长或结束时间不大于开始时间时，界面会弹窗提示，任务不会启动。
- **默认时间轴**：不勾选“片段时间轴从 0 开始”时，SRT 时间戳仍对应源媒体绝对时间——例如从 10 分钟处截取，首条字幕从 `00:10:00` 附近开始；
- **相对时间轴**：勾选后，输出 SRT 的 0 秒对应片段开始；Prompt 头部的“处理范围”会显示为 `00:00:00–片段时长（源 开始–结束）`，时间锚点随片段相对时间走；
- 未勾选时，Prompt 的“处理范围”显示源时间区间（如 `00:10:00–00:20:00`）；完整视频显示“全片”。

### 支持格式与多音轨

按文件后缀判断（`MEDIA_EXTS`，共 25 种）：

- 视频：`mp4`、`mkv`、`mov`、`avi`、`flv`、`ts`、`webm`、`m4v`、`wmv`、`mpg`、`mpeg`、`rmvb`
- 音频：`mp3`、`wav`、`m4a`、`aac`、`flac`、`ogg`、`opus`、`wma`、`amr`、`aiff`、`aif`、`ape`、`mka`

实际能否解码取决于内置 FFmpeg 与 PyAV 的构建；只有视频流、没有音轨的文件会在探测后报 `no audio stream in file`。界面固定使用第一条音轨（`audio_ordinal=0`）且语言固定为默认 `Chinese`；需要指定其他音轨序号或语言名，请使用下方命令行脚本。

### 命令行

> 以下 Python 命令均以项目根目录为当前目录，且先完成 `scripts\setup.ps1` 创建 `.venv`。

#### 单文件转写（`scripts/transcribe.py`）

```powershell
.venv\Scripts\python.exe scripts\transcribe.py "视频.mp4"
.venv\Scripts\python.exe scripts\transcribe.py "视频.mp4" -o "out\视频.srt" --model 0.6B --language Chinese --keep-wav
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `video`（位置参数） | 必填 | 输入媒体文件 |
| `-o` / `--out` | `None` | 输出 SRT；省略时写到源文件同目录、同基名的 `.srt` |
| `--language` | `Chinese` | 传给 ASR / 对齐器的语言名 |
| `--model` | `1.7B` | 可选 `1.7B`、`0.6B`；`1.7B` 同样受可用显存低于 4.6 GB 自动降级约束 |
| `--audio-ordinal` | `0` | 选择第几条音轨（0 起） |
| `--keep-wav` | 关 | 保留 `work\` 下抽取的 16 kHz WAV |

注意：**`transcribe.py` 没有 `--start` / `--end` / `--relative` 参数**；它总是处理整个文件（首条音轨）。该脚本会把部分进度打印为 `[阶段] 百分比% 说明`，最终打印 JSON 统计。由于模块顶层导入 `app.core.pipeline`，未安装 PyTorch、PyAV、Silero VAD 等依赖时，连 `--help` 也无法运行。

#### 片段转写（`scripts/worker.py`）

`worker.py` 是界面使用的子进程入口，也可在命令行直接调用；标准输出为 JSON 行事件（`progress` / `done` / `error`），便于脚本或上层集成：

```powershell
.venv\Scripts\python.exe scripts\worker.py "视频.mp4" --out "out\片段.srt" --start 600 --end 1200
.venv\Scripts\python.exe scripts\worker.py "视频.mp4" --out "out\片段.srt" --start 600 --end 1200 --model 0.6B --relative
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `video`（位置参数） | 必填 | 输入媒体文件 |
| `--out` | 必填 | 输出 SRT 路径 |
| `--model` | `1.7B` | 可选 `1.7B`、`0.6B` |
| `--language` | `Chinese` | 传给 ASR / 对齐器的语言名 |
| `--start` | `0.0` | 片段开始秒数 |
| `--end` | `None` | 片段结束秒数；省略表示到媒体结尾；超过总时长会被夹到总时长 |
| `--relative` | 关 | 输出时间轴从 0 开始（0 秒对应片段开始） |

`--start` 大于等于媒体时长或 `--end` 不大于 `--start` 时，pipeline 会抛出明确 `ValueError`，worker 以 `error` 事件输出并以非零码退出。片段 SRT 生成后同样会在同目录生成对应的 `*.summary-prompt.md`。与界面相同，该脚本未提供 `--audio-ordinal` 选项，始终处理第一条音轨。

#### 从已有 SRT 生成 Prompt（`scripts/make_prompt.py`）

```powershell
.venv\Scripts\python.exe scripts\make_prompt.py "视频.srt"
.venv\Scripts\python.exe scripts\make_prompt.py "视频.srt" --duration 1200 --start 600 --end 1200 --relative
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `srt`（位置参数） | 必填 | 已有 SRT 文件（UTF-8，带或不带 BOM 均可） |
| `--duration` | `0.0` | 源视频总时长（秒）；省略或为 0 时用最后一条字幕的结束时间 |
| `--start` | `0.0` | 只影响 Prompt 头部“处理范围”的起点 |
| `--end` | `None` | 只影响 Prompt 头部“处理范围”的终点；省略按总时长 |
| `--relative` | 关 | 配合 `--start`/`--end`，让头部“处理范围”显示相对区间并附带源区间 |

该脚本只读取 SRT 并生成 Prompt，**不会裁剪 SRT 内容或修改字幕时间**；`--start` / `--end` / `--relative` 仅改变头部“处理范围”的文案。需要真正截取片段，请先用界面或 `worker.py` 生成片段 SRT。`make_prompt.py` 只依赖 `app.core.prompt` 模块，不导入推理依赖；本次文档整理已在独立 Python 3.12.14 环境下用合成 SRT 实跑通过。

### 总结 Prompt

每个完成的 SRT 都会在同目录生成 `<基名>.summary-prompt.md`。Prompt 由 `prompt_template.md` 渲染（若模板读取失败则回退到 `prompt.py` 内置的 `DEFAULT_TEMPLATE`），占位符如下：

| 占位符 | 含义 |
| --- | --- |
| `{{title}}` | SRT 文件名去后缀 |
| `{{duration}}` | 媒体总时长，`HH:MM:SS` |
| `{{range}}` | 处理范围：`全片`，或源时间区间，或相对时间区间（附源区间） |
| `{{chars}}` | 清洗后的转写字数（去除空白后逐字符计数） |
| `{{transcript}}` | 清洗后的转写正文 |

转写正文的生成逻辑：

- 去掉“呃 / 嗯 / 额”等填充词，合并多余空格并去掉标点前多余空格；中文与 ASCII 字母数字相邻处补空格；
- 按字幕顺序合并为段落，段落累积达到 420 字符时另起一段；
- 以首条字幕时间为起点，按 300 秒间隔插入 `[HH:MM:SS]` 锚点（例如首条为 0 秒时，首个锚点是 `[00:05:00]`，之后每 5 分钟一个）；
- 若清洗后的转写字数超过 60,000，在开头追加 `> 注意：转写约 N 字，可能超出部分模型的上下文窗口，建议先确认模型限制或分段处理。`，但**不截断正文**；
- 生成时若目标文件已存在，依次尝试 `基名 (1).summary-prompt.md`、`基名 (2).summary-prompt.md`…，不覆盖旧文件；
- 内置模板按会议场景组织输出（主题、讨论要点、决议、待办表格）；课程、访谈等非会议内容会被要求按主题要点整理，决议与待办填“无”，原作者说明这类内容不适合直接当结构化笔记；
- 本工具**不调用任何 LLM API**。Prompt 文件包含字幕全文；第一次生成后界面会弹出一次隐私提示：“已生成 Prompt 文件，其中包含字幕全文。复制并发送给第三方 AI 时，内容会离开本机。”之后由用户自行复制并发送给任意 LLM。

## 工程设计与取舍

### 1. 6 GB 显存优先：两段式加载而非并行驻留

作者原 README 说明 1.7B 与对齐器不能同时驻留在 6 GB 显存，且 1.7B 峰值显存约 5.5 GB（作者本机实测）。因此 `asr.transcribe` 先加载 ASR 完成全部区间识别，`del asr` + `gc.collect()` + `torch.cuda.empty_cache()` 后再加载对齐器；代价是每个任务多一次模型加载，长视频总耗时增加。`_pick_asr_model` 把“可用显存低于 4.6 GB”作为自动切换到 0.6B 的阈值（`torch.cuda.mem_get_info()` 可用字节数除以 `1e9`），以便在显存被其他程序占用时仍能运行，代价是识别准确率可能下降。

### 2. 分段识别 + 分段对齐，而不是整片送入

VAD 把长音频压成语音区间，并按 45 s 上限切块。这样能显著降低单次推理的显存与长上下文漂移风险，也能减少大段静音进入识别；代价是跨块语境被切断，长句的标点判断可能受到影响。对齐阶段若某个区间抛异常，代码只发出 `warn` 进度并 `continue`，因此该区间的字幕会缺失，而其它区间与 SRT 仍照常产出。

### 3. 字幕后处理是启发式规则，不是硬性规范

`segmenter.py` 的目标是常见的 SRT 可读性约束：每行不超过 16 个字符、最多 2 行、单条至少 1 s、目标不超过 7 s、目标 CPS 不超过 9 字/秒、与下一条目标间隔 80 ms。实际实现是一组顺序规则（分组、拆分、合并短句、逐个 cue 修正、`_wrap`），边界组合下不保证每条都同时满足；`config.PAUSE_SPLIT_SEC = 0.45` 目前只是预留常量，**没有参与断句**——分组只使用标点与字符长度。作者本机统计长视频中：超 16 字行约 1.9%、CPS 超 9 约 1.9%、时间轴重叠 0（见[作者本机实测](#作者本机实测原-readme-保留)）。本次合成测试也复现了边界行为：连续英文术语在 30 字强制切分处可能被从中间切开（如 `ForcedAligner` → `ForcedAli` + `gner`）；`_wrap` 为保持英文单词完整可能让第一行超过 16 字（合成用例中为 19 字）。这些属于规则设定的已知取舍，而非渲染或模型问题。

### 4. UI 用子进程隔离推理任务

`JobRunner` 通过 `QProcess` 运行 `worker.py`，工作目录固定为仓库根；worker 每完成一小步就在标准输出写一行 JSON 进度，界面读取后映射成“抽音轨 / 切分语音 / 加载模型 / 识别 / 对齐 / 生成字幕 / 警告”。把模型加载和推理放在子进程里，可以避免阻塞界面线程，并让“取消当前”只需终止子进程。代价是每次任务重新启动子进程并重新加载模型；取消时不会执行 `pipeline` 的临时 WAV 清理，`work\` 下可能留下残留文件。

### 5. Prompt 生成放在本地并保留可编辑模板

Prompt 生成不依赖任何在线服务，只用 SRT、时间锚点与 `prompt_template.md`；模板是可编辑的普通文本，删掉 `{{transcript}}` 占位符时脚本会自动把转写正文追加到末尾。超长正文只提醒不截断，把“是否分段/换模型”的决定留给用户；这也意味着超长视频的 Prompt 可能超过某些模型的上下文窗口，需要用户自己判断。

## 项目结构

```text
mp4totxt/
├── 启动.bat                         # 双击启动 GUI（用 .venv\Scripts\pythonw.exe 执行 app\main.py）
├── README.md
├── LICENSE                          # MIT
├── requirements.txt                 # 运行依赖（PyTorch 由 setup.ps1 单独安装）
├── prompt_template.md               # 可编辑的总结 Prompt 模板
├── .gitignore / .gitattributes
├── app/
│   ├── main.py                      # QApplication 入口
│   ├── core/
│   │   ├── config.py                # 路径与字幕/流水线常量
│   │   ├── media.py                 # PyAV 探测 + ffmpeg 抽音轨
│   │   ├── vad.py                   # Silero VAD 语音区间切分
│   │   ├── asr.py                   # 两段式 ASR → 卸载 → ForcedAligner 对齐
│   │   ├── segmenter.py             # 字符时间映射、去重、分组、时间轴修正、折行
│   │   ├── srt.py                   # SRT 序列化（UTF-8 BOM）
│   │   ├── prompt.py                # 总结 Prompt 渲染与重名处理
│   │   ├── pipeline.py              # 单文件流水线与统计汇总
│   │   └── download.py              # ModelScope 三模型下载与完整性检查
│   └── ui/
│       └── main_window.py           # 主窗口、队列、QProcess worker、预览与设置
├── scripts/
│   ├── setup.ps1                    # 一键安装 uv / Python 3.12 / .venv / CUDA PyTorch / 依赖 / ffmpeg
│   ├── transcribe.py                # 整文件命令行转写
│   ├── worker.py                    # 供 GUI 与命令行复用的片段转写 worker（JSON 行事件）
│   └── make_prompt.py               # 从已有 SRT 单独生成 Prompt
└── docs/
    ├── research.md                  # 2026-10 的离线中英 STT 选型调研笔记
    └── screenshots/
        └── main-window.png          # 主界面截图
```

以下路径不入库、运行时生成：`.venv/`、`models/`、`tools/`、`work/`、`logs/`、`samples/`、`config.json`、`*.srt`、`*.summary-prompt.md`（均在 `.gitignore` 中；`logs/` 与 `samples/` 当前代码未使用）。`config.json` 保存界面设置（输出目录、模型偏好、相对时间轴、隐私提示已确认）。

## 验证与测试

### 作者本机实测（原 README 保留）

> 以下数据全部来自作者原 README 的“实测数据”，测试机为 **i9-12900H / RTX 3060 Laptop 6 GB / 32 GB 内存 / Windows 11**。本次文档整理没有重新运行这些性能测试，也未对数字做换算或外推。

| 场景 | 媒体时长 | 耗时 | RTF | 字幕条数 |
| --- | --- | --- | --- | --- |
| 1080p 课程视频 | 54:59 | 12 分 14 秒 | 0.212 | 720 |
| 30 秒片段（含模型加载） | 0:30 | 32.5 秒 | 0.32 | 8 |

作者原 README 同时记录：

- 1.7B 峰值显存约 **5.5 GB**；
- 1.7B 识别与对齐不能同时驻留，程序按“识别 → 卸载 → 对齐”两段式执行；
- 显存不足时自动降级到 0.6B：识别更快、准确率略低；
- 时间轴重叠 **0**；
- 超 16 字行约 **1.9%**；
- CPS 超 9 约 **1.9%**。

说明：代码统计中的 `rtf` 字段定义为 `(asr_infer_s + align_infer_s) / duration`，只包含识别与对齐推理时间，不含模型加载、抽音轨与 VAD；作者表中的耗时与 RTF 是其本机记录，这里原样保留，不做换算或重新解释。

### 本次文档整理时实际执行的检查

仓库当前**没有**自动化测试目录或测试框架。本次整理在仓库外的临时目录（不提交）用一个临时 Python 校验脚本做了以下检查，全部通过（CPython **3.12.14**，`PYTHONDONTWRITEBYTECODE=1`，未向仓库写入 `.pyc`）：

| 编号 | 检查项 | 方式 | 结果 |
| --- | --- | --- | --- |
| 1 | 全部 17 个 `.py` 文件语法编译 | 内置 `compile()`，不落盘字节码 | 通过 |
| 2 | 三个脚本的命令行参数与默认值 | 对 `scripts\transcribe.py`、`scripts\worker.py`、`scripts\make_prompt.py` 做 AST 静态解析 | 通过，与本 README 的参数表一致 |
| 3 | 配置常量核对 | 导入 `app.core.config` 读取阈值 | 通过 |
| 4 | 字幕分段与时间轴合成用例（含基础 6 句、无标点长句、重叠去重、ASCII 术语、34 字合并边界） | 直接调用 `segmenter.build_cues` / `_wrap` 等纯函数 | 通过（边界残余见[已知限制](#已知限制)） |
| 5 | SRT 序列化 | 合成 2 条字幕写出并读回 | 通过：UTF-8 BOM、LF、`00:00:00,000 --> 00:00:01,500` 格式 |
| 6 | Prompt 锚点、模板渲染、范围文案、重名、超 6 万字警告、空字幕、模板缺失回退 | 直接调用 `prompt.build_prompt` | 通过：36 条合成字幕（0–700 s）得到 2 个锚点 `[00:05:00]`/`[00:10:00]`；70,000 字正文完整未截断 |
| 7 | `make_prompt.py` 端到端 | 用独立 Python 子进程对合成 SRT 实跑，并检查 `--help` 与 `--duration/--start/--end` | 通过 |
| 8 | 界面时间解析 `parse_time` / `fmt_time` / `fmt_duration` | 从 `main_window.py` 抽取函数源码在隔离命名空间执行 | 通过：`00:10:00`、`10:00`、`59` 合法；`90`、`1:60:0`、`-1`、`a:b` 被拒绝 |

合计 **14 项检查全部 PASS**（脚本内部计数）。这些是**合成数据与静态核对**，不包含任何真实音频识别结果。

### 未运行的验证（明确说明）

以下验证本次**没有运行**，原因均为文档整理环境缺少重型依赖/模型/GPU，且本次只修改文档：

- 未运行 `scripts\setup.ps1`（会联网安装 CUDA 版 PyTorch 等大体积依赖）；
- 未启动 GUI（环境无 PySide6，也无 NVIDIA GPU）；
- 未下载 ModelScope 模型（约 8.4 GB），未验证真实下载速度与下载链路；
- 未运行 FFmpeg 抽音轨、Silero VAD、Qwen3-ASR 与 ForcedAligner 的真实推理（当前 Python 环境没有 `torch`、`av`、`soundfile`、`silero_vad`、`qwen_asr`、`PySide6`）；
- 未用真实视频/音频跑端到端，未重新测量耗时、RTF、显存、字幕条数、行宽/CPS 比例或任何准确率指标；作者本机实测数据未被本次改动复现，仅原样保留；
- `scripts\transcribe.py` 与 `scripts\worker.py` 仅做了源码阅读与 AST 参数核对，未实际启动运行（顶层导入推理依赖）；`app\main.py` 的 GUI 启动未运行。

## 已知限制与 Roadmap

### 已知限制

- **只保证 60 分钟以内的视频**（原作者说明）；更长视频可以运行，但当前没有断点续跑与分段持久化，中途崩溃或取消后整条任务需要重来。
- **字幕规则是启发式的**：作者实测仍有约 1.9% 超 16 字行、约 1.9% CPS 超 9；合成测试中 30 字强制切分可能把连续英文术语从词中截断（`ForcedAli` + `gner`），而 `_wrap` 为保持单词完整可能产出超过 16 字符的一行（合成用例 19 字）；34 字短句合并的合成边界用例还出现了 1 条 CPS 超 9 和 1 条时长不足 1 s。`config.PAUSE_SPLIT_SEC = 0.45` 与 `MAX_LINES = 2` 当前未参与逻辑（`_wrap` 自己保证最多一个换行）。
- **单个区间对齐失败会跳过该区间**：`asr.transcribe` 捕获异常后只记录 `warn` 并继续，最终该区间没有字幕；不会导致整条任务失败，但可能缺失片段。
- **时间格式**：界面建议填 `时:分:秒`；`分:秒` 与纯秒数仅在“分/秒均小于 60”时有效，纯秒数 `90` 会被拒绝。界面设置的结束时间若超过视频时长会被自动夹到时长上限，而不是报错。
- **“1.7B（更准）”不是强制 1.7B**：界面“自动（1.7B，显存不足降 0.6B）”与“1.7B（更准）”都传偏好值 `1.7B`；当 CUDA 可用显存低于 4.6 GB 时 `_pick_asr_model` 会改用 0.6B。选择 0.6B 才会固定用 0.6B。
- **不做说话人分离、翻译、字幕编辑器、热词表**；界面不支持手动切换语言或音轨序号；命令行 `transcribe.py` 与 `worker.py` 都提供 `--language`，而 `--audio-ordinal` 仅 `transcribe.py` 提供；界面固定使用默认语言 `Chinese`；仅适配 Windows + NVIDIA GPU，CPU 推理未适配。
- **会议模板面向会议纪要**：课程、访谈等素材会被要求按主题要点整理且决议/待办为“无”，不适合直接当作结构化课程笔记。
- **1.7B 与对齐器不能同时驻留 6 GB 显存**：每个任务（或成功完成的队列项）都会经历两段模型加载，长视频多一次加载开销。
- **取消与残留**：取消当前任务会直接终止 `worker.py` 子进程，`work\` 下已生成的临时 16 kHz WAV 可能保留；界面“重新处理选中”只重置状态为“等待”，需要再点“开始”才会执行。
- **首次下载对话框的“取消”按钮未接入中断下载线程**：点击不会停止后台下载；关闭主窗口会终止下载线程。下载失败后再次点击“开始”会重试，并跳过大小已匹配的已有文件。
- **环境依赖备注**：`requirements.txt` 列出了当前流水线未使用的 `librosa`，且未显式列出代码直接导入的 PyAV；`scripts\transcribe.py`、`scripts\worker.py` 在模块顶层导入推理流水线，因此缺少依赖时连 `--help` 都无法执行。
- **仓库没有自动化测试套件**；`docs/research.md` 是 2026-10 的调研笔记，其中的版本、速度、价格数据仅为当时选型记录，不能当作当前实测。

### Roadmap

- 按词边界切分，减少硬长度切分对中英文词组的破坏；
- 热词表与术语纠错；
- 字幕编辑器与时间轴微调；
- 可选的说话人分离；
- 批量任务合并总结、跨视频检索；
- CPU / Apple Silicon 推理后端。

（以上 Roadmap 沿用原作者 README 的规划。）

## 贡献

欢迎提交 Issue 或 Pull Request。作者原 README 建议的验证流程：

1. 从全新环境运行 `scripts\setup.ps1`，确认安装可复现；
2. 用一个 30 秒左右的样本确认 SRT 与 Prompt 正常产出；
3. 请勿提交 `models/`、`tools/`、`samples/` 或本地 `config.json`。

## 模型与许可

| 组件 | 用途 | 许可 |
| --- | --- | --- |
| Qwen3-ASR-1.7B / Qwen3-ASR-0.6B | 语音识别 | Apache-2.0 |
| Qwen3-ForcedAligner-0.6B | 字级时间戳对齐 | Apache-2.0 |
| Silero VAD | 语音活动检测 | MIT |
| PySide6 | 桌面界面 | LGPL-3.0 |
| FFmpeg | 音频解码与重采样 | 依构建而定（原作者 README 注明本项目使用 GPL 构建） |

模型、FFmpeg 与 Python 环境均不随仓库分发；使用与再分发时请分别遵守对应许可证。模型从 ModelScope 下载。

## License

本项目代码以 [MIT License](LICENSE) 发布，Copyright (c) 2026 mp4totxt contributors。
