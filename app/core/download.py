import json
import os
import urllib.request
from concurrent.futures import ThreadPoolExecutor

API = "https://modelscope.cn/api/v1/models/{}/repo/files?Revision=master&Root="
BASE = "https://modelscope.cn/models/{}/resolve/master/{}"
UA = {"User-Agent": "Mozilla/5.0"}
MODEL_IDS = [
    "Qwen/Qwen3-ASR-0.6B",
    "Qwen/Qwen3-ForcedAligner-0.6B",
    "Qwen/Qwen3-ASR-1.7B",
]


def list_files(mid):
    req = urllib.request.Request(API.format(mid), headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = json.load(r)
    files = data["Data"]["Files"]
    return [(f["Name"], int(f["Size"])) for f in files
            if f["Name"] not in ("README.md", ".gitattributes")]


def _download(mid, name, size, dest, on_bytes):
    path = os.path.join(dest, name)
    if os.path.exists(path) and os.path.getsize(path) == size:
        on_bytes(size)
        return
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    req = urllib.request.Request(BASE.format(mid, name), headers=UA)
    tmp = path + ".part"
    got = 0
    with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1024 * 1024)
            if not chunk:
                break
            f.write(chunk)
            got += len(chunk)
            on_bytes(len(chunk))
    os.replace(tmp, path)


def ensure_models(root, progress_cb=None):
    """Download all models missing from root. progress_cb(model, done_bytes, total_bytes)."""
    os.makedirs(root, exist_ok=True)
    for mid in MODEL_IDS:
        files = list_files(mid)
        total = sum(s for _, s in files)
        dest = os.path.join(root, mid.split("/")[-1])
        have = sum(os.path.getsize(os.path.join(dest, n))
                   for n, s in files if os.path.exists(os.path.join(dest, n)))
        if have >= total:
            if progress_cb:
                progress_cb(mid, total, total)
            continue
        done = {"n": 0}

        def on_bytes(k, total=total, mid=mid):
            done["n"] += k
            if progress_cb:
                progress_cb(mid, min(done["n"], total), total)

        with ThreadPoolExecutor(max_workers=3) as ex:
            futs = [ex.submit(_download, mid, n, s, dest, on_bytes) for n, s in files]
            for f in futs:
                f.result()


def models_ready(root) -> bool:
    checks = [
        ("Qwen3-ASR-1.7B", "model.safetensors.index.json"),
        ("Qwen3-ASR-0.6B", "model.safetensors"),
        ("Qwen3-ForcedAligner-0.6B", "model.safetensors"),
    ]
    return all(os.path.exists(os.path.join(root, a, b)) for a, b in checks)
