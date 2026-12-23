param(
  [string]$EnvName = "archivesystem"
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $RepoRoot

$CargoBin = Join-Path $env:USERPROFILE ".cargo\bin"
if (Test-Path (Join-Path $CargoBin "cargo.exe")) {
  $env:PATH = "$CargoBin;$env:PATH"
}

Write-Host "Starting ArchiveSystem desktop app..."
Write-Host "Mode: Tauri + React"
Write-Host "Backend and Qdrant will be started by the desktop shell."
Write-Host ""

conda run -n $EnvName npm --prefix frontend run tauri:dev
