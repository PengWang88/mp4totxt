import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.pipeline import process_file


def emit(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--out", required=True)
    ap.add_argument("--model", default="1.7B", choices=["1.7B", "0.6B"])
    ap.add_argument("--language", default="Chinese")
    ap.add_argument("--start", type=float, default=0.0)
    ap.add_argument("--end", type=float, default=None)
    ap.add_argument("--relative", action="store_true")
    args = ap.parse_args()

    def progress(stage, done, total, msg):
        emit({"event": "progress", "stage": stage, "done": done, "total": total, "msg": msg})

    try:
        stats = process_file(args.video, args.out, language=args.language,
                             model=args.model, progress=progress,
                             start=args.start, end=args.end,
                             relative_timeline=args.relative)
        emit({"event": "done", "stats": stats})
    except Exception as exc:
        emit({"event": "error", "message": str(exc)})
        sys.exit(1)


if __name__ == "__main__":
    main()
