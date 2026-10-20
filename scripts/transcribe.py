import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.pipeline import process_file


def main():
    ap = argparse.ArgumentParser(description="Transcribe a video to SRT with Qwen3-ASR")
    ap.add_argument("video")
    ap.add_argument("-o", "--out", default=None)
    ap.add_argument("--language", default="Chinese")
    ap.add_argument("--model", default="1.7B", choices=["1.7B", "0.6B"])
    ap.add_argument("--audio-ordinal", type=int, default=0)
    ap.add_argument("--keep-wav", action="store_true")
    args = ap.parse_args()

    def progress(stage, done, total, msg):
        pct = int(done * 100 / total) if total else 0
        print("[%s] %3d%% %s" % (stage, pct, msg), flush=True)

    stats = process_file(args.video, args.out, language=args.language,
                         model=args.model, audio_ordinal=args.audio_ordinal,
                         keep_wav=args.keep_wav, progress=progress)
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
