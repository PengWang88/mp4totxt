# mp4totxt · 本地音视频转字幕

把没有字幕的视频或音频，转成可用的中文 SRT。全程本地运行，不上传。

Qwen3-ASR 1.7B + Qwen3-ForcedAligner，PySide6 桌面界面，Windows + NVIDIA GPU。

![主界面](docs/screenshots/main-window.png)

## 特性

- **视频和音频**：mp4 / mkv / mov / avi / flv / ts / webm，以及 mp3 / wav / m4a / aac / flac / ogg / opus / wma / amr / aiff / ape / mka
- **三种入口**：拖文件、拖文件夹（递归扫描）、按扩展名筛选的文件选择框
- **中文为主**：普通话、少量英文术语与中英混说；模型原生输出标点
- **字级时间戳**：Qwen3-ForcedAligner 对齐后再重组句子，不直接信 ASR 分段
- **可直接播的 SRT**：每行不超过 16 个全角字，最多 2 行，CPS 不超过 9，单条 1–7 秒，条间至少 80 ms，时间轴无重叠
- **队列**：多文件串行、实时进度、取消当前、删除选中、失败重跑
- **单文件起止时间**：只转某一段；时间轴可与源视频对齐，也可从片段 0 秒开始
- **总结 Prompt**：每次出字幕自动生成会议纪要 Prompt，一键复制给任意 AI
- **模型自动下载**：从 ModelScope 拉取，带进度与已下载文件复用
- **命令行**：同样的流水线，可脚本化批处理

## 实测数据

测试机：i9-12900H / RTX 3060 Laptop 6 GB / 32 GB RAM / Windows 11。

| 素材 | 时长 | 总耗时 | RTF | 字幕条数 |
|---|---|---|---|---|
| 1080p 课程视频 | 54:59 | 12 分 14 秒 | 0.212 | 720 |
| 30 秒片段（含模型加载） | 0:30 | 32.5 秒 | 0.32 | 8 |

- 1.7B 峰值显存约 5.5 GB；识别与对齐不能同时驻留，程序按“识别 → 卸载 → 对齐”两段式执行。
- 显存不足时自动降级到 0.6B；识别更快，准确率略低。
- 时间轴重叠 0；超 16 字行约 1.9%；CPS 超 9 约 1.9%。

## 工作流程

    视频 / 音频
      → ffmpeg 抽 16 kHz 单声道 WAV
      → Silero VAD 切块（≤45 秒，静音处断开）
      → Qwen3-ASR 逐块识别（中文）
      → Qwen3-ForcedAligner 字级对齐
      → 标点 + 停顿重组句子
      → 行宽 / CPS / 最小时长重写
      → SRT + summary-prompt.md

## 环境要求

- Windows 10 / 11 x64
- NVIDIA GPU：1.7B 建议 6 GB 显存；0.6B 可低至 4 GB
- 内存 16 GB 起
- 磁盘约 13 GB（模型 8.4 GB + 依赖）
- 首次安装与首次启动需要联网（ModelScope / PyPI）

Python 3.15 目前没有可用的 PyTorch / ctranslate2 wheel；安装脚本会自动准备 Python 3.12。

## 安装

    powershell -ExecutionPolicy Bypass -File scripts\setup.ps1
    启动.bat

安装脚本会依次完成：uv → Python 3.12 → 虚拟环境 → PyTorch CUDA 12.6 → 依赖 → ffmpeg。首次启动时下载模型。

手动安装：

    python -m pip install uv
    python -m uv python install 3.12
    python -m uv venv --python 3.12 .venv
    python -m uv pip install --python .venv\Scripts\python.exe torch==2.14.1 --index-url https://download.pytorch.org/whl/cu126
    python -m uv pip install --python .venv\Scripts\python.exe -r requirements.txt

## 使用

1. 双击 **启动.bat**。
2. 拖入视频、音频或文件夹，或点 **添加文件…**。
3. 需要片段时，双击 **开始 / 结束** 列填 **时:分:秒**；结束留空表示到结尾。
4. 点 **开始**。完成后右侧预览 SRT，同目录生成 **视频名.srt** 和 **视频名.summary-prompt.md**。
5. 需要总结时，点 **复制 Prompt**，粘贴给任意 AI。

队列操作：

- **删除**：选中行后按 Delete、点 **移除选中**，或右键菜单；运行中的任务会先确认取消。
- **重跑**：右键 **重新处理选中**。
- **片段命名**：带起始时间的任务输出 **视频名 00-10-00.srt**，避免覆盖整片字幕。

## 命令行

    .venv\Scripts\python.exe scripts\transcribe.py "视频.mp4" -o "输出.srt"

    # 只处理 10:00–20:00
    .venv\Scripts\python.exe scripts\transcribe.py "视频.mp4" --start 600 --end 1200

    # 显存不足时用 0.6B
    .venv\Scripts\python.exe scripts\transcribe.py "音频.mp3" --model 0.6B

可选参数：**--language Chinese**、**--model 1.7B|0.6B**、**--audio-ordinal 0**、**--keep-wav**。

## 总结 Prompt

每次识别完成，同目录生成 **视频名.summary-prompt.md**：

- 模板在根目录 **prompt_template.md**，改措辞不用改代码。
- 字幕清洗后按段落拼接，每 5 分钟插入一个 **[HH:MM:SS]** 锚点。
- 模板按会议纪要设计：主题 / 讨论要点 / 决议 / 待办，要求不编造、不确定的词标注“（音）”。
- 转写超过 6 万字时，文件头加超长警告，不截断。
- 界面 **复制 Prompt** 复制整份 Markdown；右键可打开 Prompt 文件。

模板是会议场景；课程、访谈等内容会被要求按主题整理，决议和待办写“无”。如需其他格式，直接改 prompt_template.md。

## 项目结构

    app/
      core/
        media.py      ffmpeg / PyAV 探测与抽音轨
        vad.py        Silero VAD 切块
        asr.py        Qwen3-ASR + ForcedAligner（两段式）
        segmenter.py  字级时间戳 → 断句 / 行宽 / CPS
        prompt.py     字幕清洗 + 5 分钟锚点 + 模板渲染
        srt.py        SRT 写出
        pipeline.py   编排
        download.py   ModelScope 模型下载
      ui/
        main_window.py  PySide6 界面
    scripts/
      setup.ps1       环境安装
      worker.py       GUI 子进程（JSON 进度）
      transcribe.py   命令行入口
      make_prompt.py  从已有 SRT 重新生成 Prompt
    prompt_template.md
    requirements.txt

## 模型与许可

| 组件 | 用途 | 许可 |
|---|---|---|
| Qwen3-ASR-1.7B / 0.6B | 语音识别 | Apache-2.0 |
| Qwen3-ForcedAligner-0.6B | 字级时间戳 | Apache-2.0 |
| Silero VAD | 语音活动检测 | MIT |
| PySide6 | 桌面界面 | LGPL-3.0 |
| FFmpeg | 音视频解码 | 依构建而定（本项目使用 GPL 构建） |

模型从 ModelScope 下载，不随仓库分发。

## 已知限制

- 只保证 60 分钟以内；更长文件可以跑，但没有断点续跑，崩溃要整条重来。
- 硬长度上限处偶尔仍会从词中间切开（例如“虚拟机运行”），后续会改为按词边界切。
- 不做说话人分离、翻译、字幕编辑、热词表。
- 仅支持 Windows + NVIDIA GPU；CPU 推理未适配。
- 会议模板对课程/访谈类内容只能给主题要点，不适合直接当笔记。
- 1.7B 与对齐器不能同时驻留 6 GB 显存，长视频会多一次模型加载。

## 常见问题

**CUDA out of memory？**  
关掉占用显存的程序，或在模型下拉框选 0.6B。1.7B 峰值约 5.5 GB。

**HuggingFace 下载不了？**  
本项目从 ModelScope 下载，不用 HuggingFace。若 ModelScope 也失败，检查网络后重试，已下载的文件会校验复用。

**Python 3.15 能直接用吗？**  
不能。PyTorch / ctranslate2 目前没有 cp315 wheel，安装脚本会装 Python 3.12 到 uv 的目录，不污染系统 Python。

**没有 NVIDIA GPU 能用吗？**  
当前版本不行。CPU 推理速度不可接受，后续再评估。

**模型下载很慢？**  
模型约 8.4 GB，首次启动会显示进度；中断后重新打开会跳过已完成文件。

## Roadmap

- 按词边界切分，消灭硬截断造成的拆词
- 热词表（人名、产品名、术语）
- 字幕编辑器与时间轴微调
- 说话人分离（可选）
- 批量合并总结、跨视频检索
- CPU / Apple Silicon 后端

## 贡献

欢迎 issue 和 PR。提交前请：

1. 用 scripts\setup.ps1 复现环境
2. 跑一段 30 秒素材，确认 SRT 与 Prompt 都能生成
3. 不要提交 models/、tools/、samples/、config.json

## License

代码以 MIT 许可发布，见 [LICENSE](LICENSE)。模型与第三方依赖遵循各自许可。

## English

mp4totxt is a local Windows desktop app that turns videos or audio into Chinese SRT subtitles using Qwen3-ASR and Qwen3-ForcedAligner. It supports drag-and-drop, audio files, time-range clipping, queue management, and generates a copy-ready meeting-minutes prompt for any LLM. Everything runs on-device; no audio is uploaded.
