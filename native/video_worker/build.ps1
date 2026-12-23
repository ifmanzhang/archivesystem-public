param(
  [string]$Configuration = "Release",
  [string]$FfmpegPrefix = ""
)

$ErrorActionPreference = "Stop"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$OutDir = Join-Path $PSScriptRoot "build\$Configuration"
$OutExe = Join-Path $OutDir "archive-video-worker.exe"
$Source = Join-Path $PSScriptRoot "archive_video_worker.cu"
$VsWhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"

if (!(Get-Command nvcc -ErrorAction SilentlyContinue)) {
  throw "nvcc was not found. Install CUDA Toolkit or add it to PATH."
}

if (!(Test-Path $VsWhere)) {
  throw "vswhere.exe was not found. Install Visual Studio Build Tools with MSVC C++ tools."
}

$VsPath = & $VsWhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$VsPath) {
  throw "MSVC C++ tools were not found. Install Visual Studio Build Tools."
}

$VcVars = Join-Path $VsPath "VC\Auxiliary\Build\vcvars64.bat"
if (!(Test-Path $VcVars)) {
  throw "vcvars64.bat was not found under $VsPath"
}

New-Item -ItemType Directory -Force -Path $OutDir | Out-Null

if (!$FfmpegPrefix) {
  $GyanRoot = Join-Path $RepoRoot ".downloads\ffmpeg_gyan\extract\ffmpeg-8.1.1-full_build-shared"
  if (Test-Path (Join-Path $GyanRoot "include\libavcodec\avcodec.h")) {
    $FfmpegPrefix = $GyanRoot
  } else {
    $FfmpegPrefix = "$env:USERPROFILE\miniconda3\envs\archivesystem\Library"
  }
}

$FfmpegInclude = Join-Path $FfmpegPrefix "include"
$FfmpegLib = Join-Path $FfmpegPrefix "lib"
$FfmpegBin = Join-Path $FfmpegPrefix "bin"
if (!(Test-Path (Join-Path $FfmpegInclude "libavcodec\avcodec.h"))) {
  throw "FFmpeg development headers were not found under $FfmpegInclude"
}
if (!(Test-Path (Join-Path $FfmpegLib "avcodec.lib"))) {
  throw "FFmpeg import libraries were not found under $FfmpegLib"
}
$env:PATH = "$FfmpegBin;$env:PATH"

$NvccArgs = @(
  "--use-local-env",
  "--allow-unsupported-compiler",
  "-std=c++17",
  "-O3",
  "-DNOMINMAX",
  "-I", "`"$FfmpegInclude`"",
  "-L", "`"$FfmpegLib`"",
  "-Xcompiler", "/EHsc",
  "-Xcompiler", "/O2",
  "-o", "`"$OutExe`"",
  "`"$Source`"",
  "avformat.lib",
  "avcodec.lib",
  "avutil.lib",
  "swscale.lib"
) -join " "

$Command = "`"$VcVars`" && nvcc $NvccArgs"
cmd.exe /c $Command
if ($LASTEXITCODE -ne 0) {
  throw "native video worker build failed"
}

Get-ChildItem -Path $OutDir -File -ErrorAction SilentlyContinue |
  Where-Object {
    $_.Name -like "avcodec*.dll" -or
    $_.Name -like "avformat*.dll" -or
    $_.Name -like "avutil*.dll" -or
    $_.Name -like "avfilter*.dll" -or
    $_.Name -like "avdevice*.dll" -or
    $_.Name -like "swscale*.dll" -or
    $_.Name -like "swresample*.dll" -or
    $_.Name -like "postproc*.dll"
  } |
  Remove-Item -Force
Get-ChildItem -Path $FfmpegBin -Filter "*.dll" | Copy-Item -Destination $OutDir -Force

Write-Host "Built $OutExe"
