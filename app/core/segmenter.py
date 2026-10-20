import difflib
import re

from .config import (CUE_GAP_SEC, MAX_CPS, MAX_CUE_CHARS, MAX_CUE_SEC,
                     MAX_LINE_CHARS, MIN_CUE_SEC, PAUSE_SPLIT_SEC)

END_PUNCT = set("。！？!?…")
SOFT_PUNCT = set("，,、；;：:")
SPLIT_PUNCT = set("，,；;：:")
SOFT_BREAK = set("的了呢吗啊吧着过是在和与就都也还很把被让给对从向于中上下里后前时候个们么")


def _clean(text: str) -> str:
    text = text.replace("\r", " ").replace("\n", " ")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"[呃嗯]+", "", text)
    text = re.sub(r"啊(?=[，,。！？!?、；;：:])", "", text)
    text = re.sub(r"(?<=[\u4e00-\u9fff])(?=[A-Za-z0-9])", " ", text)
    text = re.sub(r"(?<=[A-Za-z0-9])(?=[\u4e00-\u9fff])", " ", text)
    text = re.sub(r"[，,]{2,}", "，", text)
    text = re.sub(r"\s+([，。！？；：])", r"\1", text)
    text = re.sub(r"^[，,、；;：:]+", "", text).strip()
    text = re.sub(r"[、，,；;：:]+$", "", text).strip()
    return text.strip()


def _map_piece(piece):
    """Map ASR text (with punctuation) onto aligner item timings."""
    text = piece["text"]
    items = piece["items"]
    spoken = []
    times = []
    for it in items:
        start = float(it["start"])
        end = float(it["end"])
        if end < start:
            end = start
        for ch in it["text"]:
            spoken.append(ch)
            times.append((start, end))
    spoken_s = "".join(spoken)
    out = [None] * len(text)
    if spoken_s:
        sm = difflib.SequenceMatcher(None, text, spoken_s, autojunk=False)
        for tag, i1, i2, j1, j2 in sm.get_opcodes():
            if tag == "equal":
                for k in range(i2 - i1):
                    out[i1 + k] = times[j1 + k]
            elif tag == "replace":
                n_t = i2 - i1
                n_s = j2 - j1
                if n_s <= 0:
                    continue
                for k in range(n_t):
                    idx = j1 + min(n_s - 1, int(k * n_s / n_t))
                    out[i1 + k] = times[idx]
    p_start = float(piece["start"])
    p_end = float(piece["end"])
    for i in range(len(text)):
        if out[i] is None and i > 0 and out[i - 1] is not None:
            out[i] = (out[i - 1][1], out[i - 1][1])
    for i in range(len(text) - 1, -1, -1):
        if out[i] is None:
            if i + 1 < len(text) and out[i + 1] is not None:
                out[i] = (out[i + 1][0], out[i + 1][0])
            else:
                out[i] = (p_start, p_start)
    chars = []
    for i, ch in enumerate(text):
        s, e = out[i]
        s = max(p_start, min(p_end, float(s)))
        e = max(s, min(p_end, float(e)))
        chars.append({"t": ch, "s": s, "e": e})
    return chars


def _split_group(group):
    parts = []
    cur = group
    while len(cur) > 1 and (
        sum(len(x["t"]) for x in cur) > MAX_CUE_CHARS
        or (cur[-1]["e"] - cur[0]["s"]) > MAX_CUE_SEC
    ):
        total = sum(len(x["t"]) for x in cur)
        target = max(1, total // 2)
        acc = 0
        idx = len(cur) // 2
        for j, x in enumerate(cur[:-1]):
            acc += len(x["t"])
            if acc >= target:
                idx = j + 1
                break
        best = idx
        found = False
        for k in range(max(1, idx - 5), min(len(cur), idx + 5)):
            if cur[k - 1]["t"][-1] in SOFT_PUNCT or cur[k - 1]["t"][-1] in END_PUNCT:
                best = k
                found = True
                break
        if not found:
            for k in range(max(1, idx - 5), min(len(cur), idx + 5)):
                if cur[k - 1]["t"][-1] in SOFT_BREAK:
                    best = k
                    break
        best = max(1, min(best, len(cur) - 1))
        parts.append(cur[:best])
        cur = cur[best:]
    parts.append(cur)
    return parts


def _is_boundary(text: str, k: int) -> bool:
    if k <= 0 or k >= len(text):
        return True
    a, b = text[k - 1], text[k]
    return not (a.isascii() and a.isalnum() and b.isascii() and b.isalnum())


def _wrap(text: str) -> str:
    if len(text) <= MAX_LINE_CHARS:
        return text
    lo = max(1, len(text) - MAX_LINE_CHARS)
    hi = min(MAX_LINE_CHARS, len(text) - 1)
    mid = len(text) // 2
    best = None
    for k in range(max(lo, mid - 4), min(hi, mid + 4) + 1):
        if not _is_boundary(text, k):
            continue
        if text[k - 1] in SOFT_PUNCT or text[k - 1] in END_PUNCT or text[k - 1] == " ":
            if best is None or abs(k - mid) < abs(best - mid):
                best = k
    if best is None:
        candidates = [k for k in range(lo, hi + 1) if _is_boundary(text, k)]
        if not candidates:
            candidates = [k for k in range(1, len(text)) if _is_boundary(text, k)]
        if not candidates:
            return text
        best = min(candidates, key=lambda k: abs(k - mid))
    a, b = text[:best].strip(), text[best:].strip()
    if not a:
        return b
    if not b:
        return a
    return a + "\n" + b


PUNCT = END_PUNCT | SOFT_PUNCT | set("“”‘’（）()《》【】—…·")


def _spoken(chars):
    return "".join(c["t"] for c in chars if c["t"] not in PUNCT and not c["t"].isspace())


def build_cues(pieces):
    chars = []
    for piece in pieces:
        pchars = _map_piece(piece)
        if chars and pchars:
            overlap = pchars[0]["s"] < chars[-1]["e"] + 0.05
            left_all = _spoken(chars)
            pidx = [i for i, c in enumerate(pchars) if c["t"] not in PUNCT and not c["t"].isspace()]
            max_k = min(8, len(left_all), len(pidx))
            for k in range(max_k, 0, -1):
                if left_all[-k:] == _spoken(pchars[:pidx[k - 1] + 1])[-k:] and (k > 1 or overlap):
                    removed = 0
                    cut = len(chars)
                    while cut > 0 and removed < k:
                        cut -= 1
                        if chars[cut]["t"] not in PUNCT and not chars[cut]["t"].isspace():
                            removed += 1
                    while cut > 0 and chars[cut - 1]["t"] in PUNCT:
                        cut -= 1
                    chars = chars[:cut]
                    break
        chars.extend(pchars)
    chars = [c for c in chars if c["t"] and not c["t"].isspace()]
    chars.sort(key=lambda x: x["s"])

    groups = []
    cur = []
    for i, c in enumerate(chars):
        cur.append(c)
        nxt = chars[i + 1] if i + 1 < len(chars) else None
        length = sum(len(x["t"]) for x in cur)
        is_end = c["t"][-1] in END_PUNCT
        is_split = c["t"][-1] in SPLIT_PUNCT
        if is_end or (is_split and length >= 20) or length >= MAX_CUE_CHARS + 2:
            groups.append(cur)
            cur = []
    if cur:
        groups.append(cur)

    cues = []
    for g in groups:
        for part in _split_group(g):
            text = _clean("".join(x["t"] for x in part))
            if not text:
                continue
            start = part[0]["s"]
            end = max(x["e"] for x in part)
            cues.append({"start": start, "end": end, "text": text})

    cues.sort(key=lambda c: c["start"])

    merged = []
    for cue in cues:
        if (merged and cue["end"] - cue["start"] < 0.6
                and len(merged[-1]["text"].replace("\n", "")) + len(cue["text"].replace("\n", "")) <= 34):
            merged[-1]["text"] = merged[-1]["text"].rstrip() + cue["text"].strip()
            merged[-1]["end"] = max(merged[-1]["end"], cue["end"])
        else:
            merged.append(cue)
    cues = merged

    for i, cue in enumerate(cues):
        nxt = cues[i + 1]["start"] if i + 1 < len(cues) else None
        if cue["end"] - cue["start"] < MIN_CUE_SEC:
            cue["end"] = cue["start"] + MIN_CUE_SEC
        if nxt is not None and cue["end"] > nxt - CUE_GAP_SEC:
            cue["end"] = nxt - CUE_GAP_SEC
        if cue["end"] <= cue["start"]:
            cue["end"] = cue["start"] + 0.2
        chars_n = len(cue["text"].replace("\n", ""))
        need = chars_n / MAX_CPS
        if cue["end"] - cue["start"] < need:
            limit = (nxt - CUE_GAP_SEC) if nxt is not None else cue["start"] + need
            cue["end"] = min(cue["start"] + need, limit) if limit > cue["start"] else cue["start"] + need

    for cue in cues:
        cue["text"] = _wrap(cue["text"])
    return cues
