import math
import re
from pathlib import Path

from .config import ROOT

ANCHOR_INTERVAL = 300
FILLERS = re.compile(r"[呃嗯额]")

DEFAULT_TEMPLATE = """# 角色
你是会议记录助手。下面是一段视频的自动语音转写文本，可能包含同音字、漏字和口语重复。请只依据这段文本整理会议纪要。

# 输入信息
- 标题：{{title}}
- 时长：{{duration}}
- 处理范围：{{range}}
- 转写字数：约 {{chars}} 字

# 输出要求
用中文输出 Markdown，全文 400–700 字，固定四节，不要添加其他章节：

## 主题
一句话说明会议主题与目的。

## 讨论要点
3–6 条，每条 1–2 句；关键结论后用 [HH:MM:SS] 标注依据位置。

## 决议
列出明确达成的决定；没有就写“无明确决议”。

## 待办
| 事项 | 负责人 | 时间 | 依据 |
没有就写“无明确待办”；负责人或时间未提及写“未指定”。

# 约束
- 只使用转写文本中的信息，不补充外部知识，不编造人名、数字、结论。
- 转写可能有同音字错误；明显不通的词可按上下文谨慎修正，无法确定就保留原词并标注“（音）”。
- 时间锚点只能使用文本中出现的 [HH:MM:SS] 标记，不要自己计算时间。
- 若内容并非会议，按主题要点整理，决议和待办写“无”，不要硬凑。

# 转写文本
{{transcript}}
"""


def fmt_time(sec):
    sec = max(0, int(round(float(sec))))
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return "%02d:%02d:%02d" % (h, m, s)


def _clean(text):
    text = (text or "").replace("\r", " ").replace("\n", "")
    text = FILLERS.sub("", text)
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(r"\s+([，。！？；：、])", r"\1", text)
    return text


def _join(a, b):
    if not a:
        return b
    if not b:
        return a
    x, y = a[-1], b[0]
    if x.isascii() and x.isalnum() and not (y.isascii() and y.isalnum()):
        return a + " " + b
    if y.isascii() and y.isalnum() and not (x.isascii() and x.isalnum()):
        return a + " " + b
    return a + b


def build_transcript(cues):
    """Join cues into paragraphs and insert a [HH:MM:SS] anchor every 5 minutes."""
    items = []
    for cue in cues:
        text = _clean(cue.get("text"))
        if text:
            items.append((float(cue.get("start") or 0.0), text))
    if not items:
        return "", 0

    first = items[0][0]
    next_anchor = ANCHOR_INTERVAL * max(1, math.ceil(first / ANCHOR_INTERVAL))
    lines = []
    anchors = 0
    para = ""
    for start, text in items:
        while next_anchor <= start + 0.05:
            if para:
                lines.append(para)
                lines.append("")
                para = ""
            lines.append("[%s]" % fmt_time(next_anchor))
            lines.append("")
            anchors += 1
            next_anchor += ANCHOR_INTERVAL
        para = _join(para, text)
        if len(para) >= 420:
            lines.append(para)
            lines.append("")
            para = ""
    if para:
        lines.append(para)
    return "\n".join(lines).strip(), anchors


def _unique_prompt_path(srt_path):
    srt = Path(srt_path)
    base = srt.with_suffix("")
    cand = base.parent / (base.name + ".summary-prompt.md")
    if not cand.exists():
        return cand
    n = 1
    while True:
        alt = base.parent / ("%s (%d).summary-prompt.md" % (base.name, n))
        if not alt.exists():
            return alt
        n += 1


def build_prompt(srt_path, cues, title, duration, start=0.0, end=None, relative=False):
    """Render the prompt file. Returns dict with path/chars/anchors or None."""
    if not cues:
        return None
    transcript, anchors = build_transcript(cues)
    if not transcript:
        return None

    total = float(duration or 0.0)
    start = float(start or 0.0)
    end = total if end is None else float(end)
    plain_chars = len(re.sub(r"\s", "", "".join(_clean(c.get("text")) for c in cues)))

    if start <= 0.5 and (not total or end >= total - 0.5):
        range_text = "全片"
    elif relative:
        range_text = "%s–%s（源 %s–%s）" % (
            fmt_time(0), fmt_time(end - start), fmt_time(start), fmt_time(end))
    else:
        range_text = "%s–%s" % (fmt_time(start), fmt_time(end))

    template_path = ROOT / "prompt_template.md"
    try:
        template = template_path.read_text(encoding="utf-8")
    except Exception:
        template = DEFAULT_TEMPLATE

    warning = ""
    if plain_chars > 60000:
        warning = ("> 注意：转写约 %d 字，可能超出部分模型的上下文窗口，"
                   "建议先确认模型限制或分段处理。\n\n" % plain_chars)

    rendered = template
    for key, value in {
        "{{title}}": title,
        "{{duration}}": fmt_time(total),
        "{{range}}": range_text,
        "{{chars}}": str(plain_chars),
        "{{transcript}}": transcript,
    }.items():
        rendered = rendered.replace(key, value)
    if "{{transcript}}" not in template:
        rendered = rendered.rstrip() + "\n\n" + transcript

    out = _unique_prompt_path(srt_path)
    out.write_text(warning + rendered, encoding="utf-8")
    return {"path": str(out), "chars": plain_chars, "anchors": anchors,
            "over_limit": plain_chars > 60000}
