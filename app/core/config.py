from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
MODELS = ROOT / "models"
WORK = ROOT / "work"
LOGS = ROOT / "logs"

SAMPLE_RATE = 16000
MAX_CHUNK_SEC = 45.0
VAD_PAD_SEC = 0.20
VAD_MIN_SILENCE_MS = 300
PAUSE_SPLIT_SEC = 0.45

MAX_LINE_CHARS = 16
MAX_LINES = 2
MAX_CUE_CHARS = 28
MAX_CPS = 9.0
MIN_CUE_SEC = 1.0
MAX_CUE_SEC = 7.0
CUE_GAP_SEC = 0.08

ASR_MODEL_17B = "Qwen3-ASR-1.7B"
ASR_MODEL_06B = "Qwen3-ASR-0.6B"
ALIGNER_MODEL = "Qwen3-ForcedAligner-0.6B"

def ffmpeg_exe() -> str:
    p = TOOLS / "ffmpeg.exe"
    if p.exists():
        return str(p)
    return "ffmpeg"

def model_path(name: str) -> Path:
    return MODELS / name
