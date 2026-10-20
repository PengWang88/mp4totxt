import numpy as np
import soundfile as sf
import torch

from .config import MAX_CHUNK_SEC, SAMPLE_RATE, VAD_MIN_SILENCE_MS, VAD_PAD_SEC


def load_audio(path: str):
    audio, sr = sf.read(path, dtype="float32", always_2d=False)
    if audio.ndim > 1:
        audio = audio.mean(axis=1)
    if sr != SAMPLE_RATE:
        raise ValueError(f"expected {SAMPLE_RATE} Hz audio, got {sr}")
    return audio, sr


def speech_chunks(path: str, max_chunk: float = MAX_CHUNK_SEC, pad: float = VAD_PAD_SEC):
    """Return [(start, end)] speech regions, snapped to VAD and capped in length."""
    from silero_vad import get_speech_timestamps, load_silero_vad

    audio, sr = load_audio(path)
    duration = len(audio) / sr
    model = load_silero_vad()
    stamps = get_speech_timestamps(
        torch.from_numpy(audio),
        model,
        sampling_rate=sr,
        threshold=0.5,
        min_speech_duration_ms=250,
        min_silence_duration_ms=VAD_MIN_SILENCE_MS,
        speech_pad_ms=100,
        max_speech_duration_s=max_chunk,
        return_seconds=True,
    )
    regions = []
    for s in stamps:
        a = max(0.0, float(s["start"]) - pad)
        b = min(duration, float(s["end"]) + pad)
        if b - a < 0.2:
            continue
        if regions and a - regions[-1][1] < 0.30:
            regions[-1] = (regions[-1][0], b)
        else:
            regions.append((a, b))
    if not regions:
        regions = [(0.0, min(duration, max_chunk))]
    # split any region still longer than the cap (e.g. VAD merged around noise)
    out = []
    for a, b in regions:
        while b - a > max_chunk:
            out.append((a, a + max_chunk))
            a += max_chunk
        if b - a > 0.2:
            out.append((a, b))
    return out
