param(
  [string]$EnvName = "archivesystem"
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONNOUSERSITE = "1"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$ModelCache = Join-Path $RepoRoot "models\openclip"
$DownloadDir = Join-Path $RepoRoot ".downloads"
$DownloadScript = Join-Path $DownloadDir "download_openclip.py"

New-Item -ItemType Directory -Force $ModelCache, $DownloadDir | Out-Null

$env:ARCHIVE_OPENCLIP_CACHE_DIR = $ModelCache
$env:HF_HOME = Join-Path $ModelCache "huggingface"
$env:HUGGINGFACE_HUB_CACHE = Join-Path $env:HF_HOME "hub"
$env:OPENCLIP_CACHE_DIR = $ModelCache
$env:HF_HUB_OFFLINE = "0"
$env:KMP_DUPLICATE_LIB_OK = "TRUE"
$env:OMP_NUM_THREADS = "1"

$Python = @'
from pathlib import Path
import os

from PIL import Image
import open_clip

cache_dir = Path(os.environ["ARCHIVE_OPENCLIP_CACHE_DIR"])
cache_dir.mkdir(parents=True, exist_ok=True)

model_name = "ViT-bigG-14"
pretrained = "laion2b_s39b_b160k"

print(f"Downloading/caching OpenCLIP {model_name} ({pretrained}) into {cache_dir}")
model, _, _ = open_clip.create_model_and_transforms(
    model_name,
    pretrained=pretrained,
    cache_dir=str(cache_dir),
)
print(f"OpenCLIP cache ready. embed_dim={getattr(model, 'embed_dim', 'unknown')}")
'@

try {
  Set-Content -LiteralPath $DownloadScript -Value $Python -Encoding UTF8
  conda run --no-capture-output -n $EnvName python $DownloadScript
  if ($LASTEXITCODE -ne 0) {
    throw "Download OpenCLIP weights in conda environment '$EnvName' failed with exit code $LASTEXITCODE"
  }
} finally {
  if (Test-Path $DownloadScript) {
    Remove-Item -LiteralPath $DownloadScript -Force
  }
}
