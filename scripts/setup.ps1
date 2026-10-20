$ErrorActionPreference = "Stop"
Set-Location (Split-Path $PSScriptRoot -Parent)

Write-Host "==> 安装 uv"
python -m pip install --disable-pip-version-check -q uv

Write-Host "==> 安装 Python 3.12"
python -m uv python install 3.12

Write-Host "==> 创建虚拟环境 .venv"
python -m uv venv --python 3.12 .venv
$py = ".venv\Scripts\python.exe"

Write-Host "==> 安装 PyTorch (CUDA 12.6)"
python -m uv pip install --python $py torch==2.14.1 --index-url https://download.pytorch.org/whl/cu126

Write-Host "==> 安装 qwen-asr / PySide6 / 音频依赖"
python -m uv pip install --python $py -r requirements.txt

Write-Host "==> 准备 ffmpeg"
New-Item -ItemType Directory -Force tools | Out-Null
if (-not (Test-Path "tools\ffmpeg.exe")) {
    $src = & $py -c "import imageio_ffmpeg; print(imageio_ffmpeg.get_ffmpeg_exe())"
    Copy-Item $src "tools\ffmpeg.exe" -Force
}

Write-Host "==> 验证 CUDA"
& $py -c "import torch; print('torch', torch.__version__, 'cuda', torch.cuda.is_available(), torch.cuda.get_device_name(0) if torch.cuda.is_available() else '')"

Write-Host "==> 完成。双击 启动.bat 打开界面，首次启动会下载模型。"
