import time
from pathlib import Path

from .config import WORK
from .media import extract_audio, probe
from .asr import transcribe
from .prompt import build_prompt
from .segmenter import build_cues
from .srt import write_srt
from .vad import speech_chunks


def process_file(video: str, out_srt: str = None, language: str = "Chinese",
                 model: str = "1.7B", audio_ordinal: int = 0,
                 keep_wav: bool = False, progress=None,
                 start: float = 0.0, end: float = None,
                 relative_timeline: bool = False) -> dict:
    video = str(Path(video))
    t0 = time.time()
    info = probe(video)
    if not info["has_audio"]:
        raise RuntimeError("no audio stream in file")
    total = float(info["duration"] or 0)
    start = max(0.0, float(start or 0.0))
    end = total if end is None else min(total, float(end))
    if total and start >= total:
        raise ValueError("start time is beyond the video duration")
    if end <= start:
        raise ValueError("end time must be greater than start time")
    if not out_srt:
        out_srt = str(Path(video).with_suffix(".srt"))

    WORK.mkdir(parents=True, exist_ok=True)
    wav = WORK / ("%s.%d-%d.16k.wav" % (Path(video).stem, int(start), int(end)))
    if progress:
        progress("extract", 0, 1, "extracting audio")
    extract_audio(video, str(wav), audio_ordinal, start=start, end=end)
    extract_s = time.time() - t0

    if progress:
        progress("vad", 0, 1, "detecting speech")
    t1 = time.time()
    regions = speech_chunks(str(wav))
    vad_s = time.time() - t1

    items, stats = transcribe(str(wav), regions, language=language,
                              preferred_model=model, progress=progress)

    if progress:
        progress("cues", 0, 1, "building subtitles")
    cues = build_cues(items)
    offset = 0.0 if relative_timeline else start
    if offset:
        for cue in cues:
            cue["start"] = float(cue["start"]) + offset
            cue["end"] = float(cue["end"]) + offset
    Path(out_srt).parent.mkdir(parents=True, exist_ok=True)
    write_srt(cues, out_srt)

    prompt_info = None
    prompt_error = None
    try:
        prompt_info = build_prompt(out_srt, cues, Path(video).stem, total,
                                   start=start, end=end,
                                   relative=relative_timeline)
    except Exception as exc:
        prompt_error = str(exc)

    if not keep_wav:
        try:
            wav.unlink()
        except OSError:
            pass

    stats.update({
        "video": video,
        "srt": str(out_srt),
        "duration": round(info["duration"], 1),
        "segment_start": round(start, 2),
        "segment_end": round(end, 2),
        "regions": len(regions),
        "cues": len(cues),
        "extract_s": round(extract_s, 1),
        "vad_s": round(vad_s, 1),
        "total_s": round(time.time() - t0, 1),
        "prompt": prompt_info["path"] if prompt_info else None,
        "prompt_chars": prompt_info["chars"] if prompt_info else 0,
        "prompt_anchors": prompt_info["anchors"] if prompt_info else 0,
        "prompt_over_limit": bool(prompt_info and prompt_info.get("over_limit")),
        "prompt_error": prompt_error,
    })
    return stats
