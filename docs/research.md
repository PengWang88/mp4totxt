# Offline STT → SRT for Chinese+English on a 6 GB RTX 3060 Laptop (state: late Oct 2026)

Machine verified: RTX 3060 Laptop 6144 MiB, driver 546.30; Python 3.15.0; Node v24.21.0; 339.6 GB free; no ffmpeg.

## Comparison

| Engine (version) | Chinese CER (published) | Punctuation | Timestamps | Fits 6 GB | Speed on 3060L (est.) | License | Py 3.15 |
|---|---|---|---|---|---|---|---|
| **faster-whisper 1.2.1** + large-v3 | 20.0% (Chinese meeting set) | native, erratic | segment only; word via alignment | yes, int8_float16 ≈5 GB | ~10× RT (int8) | MIT | **No** (ct2 4.8.3 ≤ cp314) |
| same + large-v3-turbo | 21.7% | native | segment | yes, ~3 GB | ~20–25× RT | MIT | **No** |
| **whisper.cpp 1.9.5** (ggml q5/q8) | = Whisper weights | native | token-level, clunky | yes | ~5–8× RT | MIT | n/a (CLI) |
| **WhisperX 3.8.7** | = Whisper | native | wav2vec2 **char-level** (zh = chars) | tight with diarization | ~8× RT | BSD/MIT | **No** (requires <3.14) |
| **FunASR 1.4.16** SenseVoice-Small | **7.81%** | native | utterance-level | **yes, <1 GB** | ~30–40× RT | Apache-2.0 | 3.12 |
| FunASR Paraformer-Large + CT-punc | 10.18% | **no → CT-punc** | char-level predictor | yes, ~2 GB | ~25× RT | MIT code / per-card | 3.12 |
| FunASR **Fun-ASR-Nano-2512** (800 M) | 8.06% | native | yes | yes, ~3.9 GB peak | ~15–20× RT | per-card | 3.12 |
| **Qwen3-ASR-1.7B / 0.6B** (Jan 2026) | SOTA zh; beats GPT-4o-Transcribe, Gemini, Doubao | native, incl. code-switch | chunk + **ForcedAligner** | 1.7B bf16 ≈4 GB; 0.6B ≈1.5 GB | ~15–25× / ~50× RT | **Apache-2.0** | 3.12 |
| **Qwen3-ForcedAligner-0.6B** | — | — | char/word, beats WhisperX + NFA, RTF 0.0089 | yes ~1.2 GB | very fast | Apache-2.0 | 3.12 |
| **FireRedASR2-AED** (1B) + FireRedPunc | 2.89% (8B LLM variant) / 11.55% dialects | FireRedPunc 78.9 F1 ≫ FunASR-Punc 62.8 | segment | AED yes; 8B no | ~10× RT | Apache-2.0 | 3.12 |
| NVIDIA Parakeet-TDT-0.6B-v3 | **no Mandarin** (25 EU langs) | — | — | — | — | CC-BY-4.0 | 3.12 |
| NVIDIA Parakeet CTC zh-CN / Canary-1B-v2 | zh only in NIM container; Canary zh weaker | yes | segment | yes | ~10× | CC-BY-4.0 | 3.12 |

Key point: Whisper-family CER on real Mandarin meeting audio is ~2–3× worse than FunASR/Qwen3. Whisper is your *fallback*, not your primary.

## Punctuation & segmentation
Whisper, SenseVoice, Qwen3-ASR, Fun-ASR-Nano emit punctuation natively. **Paraformer-Large does not** — pair it with CT-punc (`punc_ct-transformer_zh-cn-common-vocab272727`, or `cn-en-common-vocab471067-large` for code-switching). FireRedPunc is the strongest standalone punctuator. Never trust ASR segment boundaries for subtitles: rebuild sentences from punctuation + pause gaps >0.4 s, then enforce CPS/length.

## Diarization on 6 GB
**pyannote 3.3.2 + speaker-diarization-3.1**: 1.59 GB peak — fits easily; ~2–4 min per 30 min of audio. **pyannote.audio 4.0.x (community-1) has an open, unfixed VRAM regression: 9.54 GB peak vs 1.59 GB** → OOM on 6 GB for long files (mitigate with `embedding_batch_size=4`). 3D-Speaker (CAM++/ERes2Net) ≈1 GB, faster, higher DER. WhisperX diarization is just pyannote wrapped. For "single or few speakers", run diarization only when you need speaker labels.

## Cloud fallback (15 h of audio ≈ $3–4)
- **gpt-transcribe** $0.0045/min ($0.27/h) — `verbose_json` + `timestamp_granularities` (word/segment) supported. **whisper-1 and gpt-4o-transcribe were deprecated 2026-08-26, shutdown 2027-02-26.** gpt-live-transcribe $0.017/min.
- Gemini "3.5 Transcribe" ≈ $0.005/min blended.
- ElevenLabs **Scribe v2** $0.22/h, 90+ languages, word timestamps, no-training policy.
- Alibaba paraformer-v2 ¥0.00008/s ≈ ¥0.29/h; fun-asr ¥0.00022/s ≈ ¥0.79/h. Tencent ¥1.75/h. iFlytek ¥1.2–3.9/h.

## Toolchain (the trap)
**Python 3.15 is a dead end today**: torch 2.14.1, ctranslate2 4.8.3, onnxruntime 1.31.0 ship cp310–**cp314** only (no cp315); WhisperX pins `<3.14`. Use:
```
winget install -e --id Gyan.FFmpeg
uv python install 3.12 && uv venv --python 3.12
uv pip install faster-whisper funasr
```
(PyTorch 2.13 announced experimental 3.15 torch wheels, but the CT2/ONNX stack still blocks you.)

## Pitfalls
- **Silence/music hallucination** ("Thanks for watching") — faster-whisper 1.2.1 ships Silero-VAD v6: enable `vad_filter=True`, `condition_on_previous_text=False`, drop segments with `no_speech_prob>0.6`, guard `compression_ratio>2.4`.
- **Timestamp drift** over 30 min chunks — chunk on VAD, never feed hour-long files whole; Whisper segment ends are unreliable, prefer char-level alignment.
- **SRT**: ms precision, but snap to VAD edges; Chinese CPS ≤9 (children 7), ≤16 chars/line, max 2 lines (23 hard limit), min 1 s / max 7 s per cue, ≥2-frame gap.

## Bottom line
Run **Python 3.12 (uv) + Gyan.FFmpeg**, and treat accuracy as a two-model problem:
1. **Qwen3-ASR-1.7B (Apache-2.0, bf16 ≈4 GB) + Qwen3-ForcedAligner-0.6B** as the accuracy core — best Mandarin + zh/en code-switch accuracy, native punctuation, and the most trustworthy timestamps (explicitly beats WhisperX/NFA).
2. **FunASR 1.4.16 SenseVoice-Small (+CT-punc)** as the fast draft/pass-2 judge — 7.8% CER, <1 GB, ~35× RT, so you can transcribe everything twice and diff.
3. **faster-whisper large-v3 int8** only as fallback for English-heavy or when Qwen tooling breaks; skip large-v3-turbo for Chinese (it is *less* accurate than v3 and its speed win is wasted at this scale).
4. Diarization optional via **pyannote 3.3.2 / diarization-3.1** (never 4.0.x on 6 GB).
5. Deterministic post-processor: VAD-snap → punctuation-based sentence merge → CPS/line-length rewrite → SRT.

## Sources
- FunASR vs Whisper Chinese benchmark — https://github.com/modelscope/FunASR/discussions/2947
- FunASR benchmark page — https://modelscope.github.io/FunASR/benchmark.html
- faster-whisper releases (1.2.1, Silero v6) — https://github.com/SYSTRAN/faster-whisper/releases
- whisper.cpp releases (v1.9.5) — https://github.com/ggml-org/whisper.cpp/releases
- WhisperX releases — https://github.com/m-bain/whisperX/releases
- Qwen3-ASR + ForcedAligner (open weights, Apache-2.0) — https://qwen.ai/blog?id=qwen3asr
- FireRedASR2S paper (CER, FireRedPunc F1) — https://arxiv.org/abs/2603.10420
- pyannote 4.x VRAM regression — https://github.com/pyannote/pyannote-audio/issues/1963
- pyannote community-1 (CC-BY-4.0) — https://www.pyannote.ai/blog/community-1
- NVIDIA Parakeet/Canary docs — https://docs.nvidia.com/nim/speech/latest/asr/deploy-asr-models/canary.html
- OpenAI gpt-transcribe pricing — https://developers.openai.com/api/docs/models/gpt-transcribe
- OpenAI Whisper→GPT-Transcribe migration — https://developers.openai.com/cookbook/examples/migrating_from_whisper_to_gpt_transcribe
- ElevenLabs API pricing (Scribe v2 $0.22/h) — https://elevenlabs.io/pricing/api
- Gemini API pricing — https://ai.google.dev/gemini-api/docs/pricing
- Alibaba paraformer-v2 / fun-asr pricing — https://developer.aliyun.com/article/1763163
- Tencent ASR pricing — https://cloud.tencent.com.cn/document/product/436/84601
- iFlytek 录音文件转写 — https://www.xfyun.cn/services/lfasr
- Netflix Chinese Timed Text Style Guide (9 CPS) — https://partnerhelp.netflixstudios.com/hc/en-us/articles/215986007-Chinese-Simplified-Timed-Text-Style-Guide
- Fun-ASR-Nano VRAM measurement — https://github.com/fengin/Fun-ASR-Nano-2512-Deploy
- PyTorch 2.13 release (3.15 wheels experiment) — https://pytorch.org/blog/pytorch-2-13-release-blog/
