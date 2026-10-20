import gc
import time

import numpy as np
import soundfile as sf
import torch

from .config import ASR_MODEL_06B, ASR_MODEL_17B, ALIGNER_MODEL, model_path


def _pick_asr_model(preferred: str) -> str:
    if preferred == "0.6B":
        return str(model_path(ASR_MODEL_06B))
    if torch.cuda.is_available():
        free, _ = torch.cuda.mem_get_info()
        if free / 1e9 < 4.6:
            return str(model_path(ASR_MODEL_06B))
    return str(model_path(ASR_MODEL_17B))


def transcribe(wav_path: str, regions, language: str = "Chinese",
               preferred_model: str = "1.7B", progress=None):
    audio, sr = sf.read(wav_path, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    duration = len(audio) / sr

    from qwen_asr import Qwen3ASRModel, Qwen3ForcedAligner

    asr_dir = _pick_asr_model(preferred_model)
    if progress:
        progress("load", 0, 1, "loading ASR " + asr_dir.split(chr(92))[-1])

    t0 = time.time()
    asr = Qwen3ASRModel.from_pretrained(
        asr_dir, dtype=torch.bfloat16, device_map="cuda:0",
        max_inference_batch_size=1, max_new_tokens=768,
    )
    load_s = time.time() - t0

    texts = []
    t1 = time.time()
    for i, (s, e) in enumerate(regions):
        seg = audio[int(s * sr):int(e * sr)]
        if seg.size < sr * 0.05:
            texts.append("")
            continue
        res = asr.transcribe(audio=[(seg, sr)], language=[language], return_time_stamps=False)
        texts.append(res[0].text or "")
        if progress:
            progress("asr", i + 1, len(regions), "ASR %d/%d" % (i + 1, len(regions)))
    asr_s = time.time() - t1

    del asr
    gc.collect()
    torch.cuda.empty_cache()

    if progress:
        progress("load", 0, 1, "loading forced aligner")
    t2 = time.time()
    aligner = Qwen3ForcedAligner.from_pretrained(
        str(model_path(ALIGNER_MODEL)), dtype=torch.bfloat16, device_map="cuda:0")
    align_load_s = time.time() - t2

    pieces = []
    t3 = time.time()
    for i, ((s, e), text) in enumerate(zip(regions, texts)):
        if not text.strip():
            continue
        seg = audio[int(s * sr):int(e * sr)]
        if seg.size < sr * 0.05:
            continue
        items = []
        try:
            al = aligner.align(audio=(seg, sr), text=text, language=language)
            for it in al[0]:
                items.append({
                    "text": it.text,
                    "start": s + float(it.start_time),
                    "end": s + float(it.end_time),
                })
        except Exception as exc:
            if progress:
                progress("warn", i + 1, len(regions), "align failed on chunk %d: %s" % (i + 1, exc))
            continue
        pieces.append({"text": text, "start": s, "end": e, "items": items})
        if progress:
            progress("align", i + 1, len(regions), "align %d/%d" % (i + 1, len(regions)))
    align_s = time.time() - t3

    del aligner
    gc.collect()
    torch.cuda.empty_cache()

    stats = {
        "duration": round(duration, 2),
        "chunks": len(regions),
        "asr_model": asr_dir.split(chr(92))[-1],
        "asr_load_s": round(load_s, 1),
        "asr_infer_s": round(asr_s, 1),
        "align_load_s": round(align_load_s, 1),
        "align_infer_s": round(align_s, 1),
        "rtf": round((asr_s + align_s) / duration, 4) if duration else None,
        "n_items": sum(len(p["items"]) for p in pieces),
    }
    return pieces, stats
