param(
  [string]$EnvName = "archivesystem",
  [switch]$Dev,
  [string]$LogPath = ""
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$LogDir = Join-Path $RepoRoot "archive_data\logs"
if (!$LogPath) {
  $LogPath = Join-Path $LogDir "launcher.log"
}
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
try {
  Start-Transcript -Path $LogPath -Append | Out-Null
} catch {
  # Transcript is best-effort; direct command output still works in visible debug sessions.
}

function Resolve-CondaCommand {
  $command = Get-Command conda -ErrorAction SilentlyContinue
  if ($command) {
    return $command.Source
  }
  $candidates = @(
    (Join-Path $env:USERPROFILE "miniconda3\Library\bin\conda.bat"),
    (Join-Path $env:USERPROFILE "miniconda3\Scripts\conda.exe"),
    (Join-Path $env:USERPROFILE "anaconda3\Library\bin\conda.bat"),
    (Join-Path $env:USERPROFILE "anaconda3\Scripts\conda.exe"),
    (Join-Path $env:USERPROFILE "miniforge3\Library\bin\conda.bat"),
    (Join-Path $env:USERPROFILE "miniforge3\Scripts\conda.exe"),
    (Join-Path $env:LOCALAPPDATA "miniconda3\Library\bin\conda.bat"),
    (Join-Path $env:LOCALAPPDATA "miniconda3\Scripts\conda.exe")
  )
  foreach ($candidate in $candidates) {
    if (Test-Path $candidate) {
      return $candidate
    }
  }
  throw "Cannot find conda. Install Miniconda/Anaconda or add conda to PATH."
}

$DesktopLauncher = Join-Path $PSScriptRoot "start_desktop.ps1"
$DesktopExe = Join-Path $RepoRoot "src-tauri\target\debug\archivesystem-desktop.exe"
$CargoBin = Join-Path $env:USERPROFILE ".cargo\bin"

function Test-DesktopBuildNeeded {
  param(
    [Parameter(Mandatory = $true)][string]$ExePath,
    [Parameter(Mandatory = $true)][string]$RepoRoot
  )

  if (!(Test-Path $ExePath)) {
    return $true
  }

  $exeTime = (Get-Item $ExePath).LastWriteTimeUtc
  $sourcePaths = @(
    (Join-Path $RepoRoot "src-tauri\Cargo.toml"),
    (Join-Path $RepoRoot "src-tauri\tauri.conf.json"),
    (Join-Path $RepoRoot "src-tauri\build.rs"),
    (Join-Path $RepoRoot "frontend\package.json"),
    (Join-Path $RepoRoot "frontend\package-lock.json"),
    (Join-Path $RepoRoot "frontend\dist\index.html")
  )

  foreach ($sourcePath in $sourcePaths) {
    if ((Test-Path $sourcePath) -and ((Get-Item $sourcePath).LastWriteTimeUtc -gt $exeTime)) {
      return $true
    }
  }

  $sourceRoots = @(
    (Join-Path $RepoRoot "src-tauri\src"),
    (Join-Path $RepoRoot "frontend\src"),
    (Join-Path $RepoRoot "frontend\dist")
  )

  foreach ($sourceRoot in $sourceRoots) {
    if (!(Test-Path $sourceRoot)) {
      continue
    }
    $newerSource = Get-ChildItem -Path $sourceRoot -Recurse -File |
    Where-Object { $_.LastWriteTimeUtc -gt $exeTime } |
    Select-Object -First 1
    if ($newerSource) {
      return $true
    }
  }

  return $false
}

try {
  Set-Location $RepoRoot

  if (Test-Path (Join-Path $CargoBin "cargo.exe")) {
    $env:PATH = "$CargoBin;$env:PATH"
  }

  Write-Host "Cleaning up stale ArchiveSystem desktop services..."
  & (Join-Path $PSScriptRoot "stop.ps1") -BackendPort 8001 -QdrantPort 6333

  if ($Dev) {
    Write-Host "Starting ArchiveSystem desktop dev window..."
    & $DesktopLauncher -EnvName $EnvName
    exit $LASTEXITCODE
  }

  if (Test-DesktopBuildNeeded -ExePath $DesktopExe -RepoRoot $RepoRoot) {
    $CondaCommand = Resolve-CondaCommand
    Write-Host "Desktop executable is missing or stale. Building frontend and desktop executable..."
    Write-Host "Using conda: $CondaCommand"
    & $CondaCommand run -n $EnvName npm --prefix frontend run build
    Push-Location (Join-Path $RepoRoot "src-tauri")
    try {
      cargo clean -p archivesystem-desktop
      cargo build
    } finally {
      Pop-Location
    }
    if (!(Test-Path $DesktopExe)) {
      throw "Desktop executable was not produced: $DesktopExe"
    }
  }

  Write-Host "Starting ArchiveSystem desktop window..."
  Write-Host "Default mode: Tauri + React independent desktop executable"
  Write-Host "This script does not open the default web browser."
  Write-Host ""

  Start-Process -FilePath $DesktopExe -WorkingDirectory $RepoRoot
} catch {
  $message = "ArchiveSystem launcher failed: $($_.Exception.Message)"
  Write-Host $message
  Add-Content -Path $LogPath -Value $message
  exit 1
} finally {
  try {
    Stop-Transcript | Out-Null
  } catch {
  }
}
