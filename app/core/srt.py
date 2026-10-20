from typing import Iterable


def _ts(sec: float) -> str:
    if sec < 0:
        sec = 0.0
    ms = int(round(sec * 1000))
    h, rem = divmod(ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(cues: Iterable[dict], path: str) -> None:
    lines = []
    for i, cue in enumerate(cues, 1):
        text = cue["text"].strip()
        if not text:
            continue
        lines.append(str(i))
        lines.append(f"{_ts(cue['start'])} --> {_ts(cue['end'])}")
        lines.append(text)
        lines.append("")
    with open(path, "w", encoding="utf-8-sig", newline="\n") as f:
        f.write("\n".join(lines))
