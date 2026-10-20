import subprocess
from pathlib import Path

import av

from .config import ffmpeg_exe


def probe(path: str) -> dict:
    """Return duration and audio stream info for a media file."""
    with av.open(str(path)) as container:
        duration = float(container.duration) / av.time_base if container.duration else 0.0
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            return {"duration": duration, "audio_streams": [], "has_audio": False}
        streams = []
        for s in audio_streams:
            cc = s.codec_context
            streams.append({
                "index": s.index,
                "codec": cc.name,
                "sample_rate": cc.sample_rate,
                "channels": cc.channels,
                "language": s.metadata.get("language"),
            })
        return {"duration": duration, "audio_streams": streams, "has_audio": True}


def extract_audio(src: str, dst: str, audio_ordinal: int = 0,
                  start: float = 0.0, end: float = None) -> str:
    """Extract one audio stream to 16 kHz mono PCM WAV, optionally trimmed."""
    Path(dst).parent.mkdir(parents=True, exist_ok=True)
    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error"]
    if start and start > 0:
        cmd += ["-ss", f"{float(start):.3f}"]
    cmd += ["-i", str(src)]
    if end is not None and end > start:
        cmd += ["-t", f"{float(end) - float(start):.3f}"]
    cmd += [
        "-map", f"0:a:{audio_ordinal}",
        "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
        str(dst),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if proc.returncode != 0:
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr.strip()[-800:]}")
    if not Path(dst).exists() or Path(dst).stat().st_size == 0:
        raise RuntimeError("ffmpeg produced no audio output")
    return str(dst)
