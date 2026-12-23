param(
  [string]$ManifestPath,
  [string]$OutputDir,
  [switch]$Strict
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
if (!$ManifestPath) {
  $ManifestPath = Join-Path $RepoRoot "config\video_luts_manifest.json"
}
if (!$OutputDir) {
  $OutputDir = Join-Path $RepoRoot "archive_data\video_luts"
}

$DownloadDir = Join-Path $RepoRoot ".downloads\video_luts"
$ExtractDir = Join-Path $DownloadDir "extracted"
New-Item -ItemType Directory -Force $OutputDir, $DownloadDir, $ExtractDir | Out-Null

$manifest = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$installed = New-Object System.Collections.Generic.List[object]
$missing = New-Object System.Collections.Generic.List[object]

function ConvertTo-SafeName([string]$value) {
  $safe = $value -replace '[\\/:*?"<>|]+', '_'
  return $safe.Trim()
}

function Save-Download {
  param(
    [Parameter(Mandatory=$true)][string]$Url,
    [Parameter(Mandatory=$true)][string]$Target
  )
  New-Item -ItemType Directory -Force (Split-Path -Parent $Target) | Out-Null
  Invoke-WebRequest -Uri $Url -OutFile $Target -TimeoutSec 180 -Headers @{ "User-Agent" = "ArchiveSystem LUT setup" }
}

foreach ($item in $manifest.downloads) {
  try {
    if ($item.kind -eq "cube") {
      $target = Join-Path $OutputDir $item.target
      if (!(Test-Path $target)) {
        Save-Download -Url $item.url -Target $target
      }
      if ((Test-Path $target) -and ((Get-Item $target).Length -gt 0)) {
        $installed.Add([pscustomobject]@{
          id = $item.id
          vendor = $item.vendor
          file = $item.target
          source_page = $item.source_page
          url = $item.url
          status = "installed"
          sha256 = (Get-FileHash -LiteralPath $target -Algorithm SHA256).Hash
        }) | Out-Null
      } else {
        throw "Downloaded LUT is empty: $target"
      }
      continue
    }

    if ($item.kind -eq "zip") {
      $zipName = "$(ConvertTo-SafeName $item.id).zip"
      $zipPath = Join-Path $DownloadDir $zipName
      $targetDir = Join-Path $OutputDir $item.target_dir
      $tempExtract = Join-Path $ExtractDir (ConvertTo-SafeName $item.id)
      if (!(Test-Path $zipPath)) {
        Save-Download -Url $item.url -Target $zipPath
      }
      if (Test-Path $tempExtract) {
        Remove-Item -LiteralPath $tempExtract -Recurse -Force
      }
      New-Item -ItemType Directory -Force $tempExtract, $targetDir | Out-Null
      Expand-Archive -LiteralPath $zipPath -DestinationPath $tempExtract -Force
      $cubeFiles = @(Get-ChildItem -LiteralPath $tempExtract -Recurse -Filter "*.cube")
      foreach ($cube in $cubeFiles) {
        Copy-Item -LiteralPath $cube.FullName -Destination (Join-Path $targetDir $cube.Name) -Force
        $relative = "$($item.target_dir)/$($cube.Name)"
        $installed.Add([pscustomobject]@{
          id = $item.id
          vendor = $item.vendor
          file = $relative
          source_page = $item.source_page
          url = $item.url
          status = "installed"
          sha256 = (Get-FileHash -LiteralPath (Join-Path $targetDir $cube.Name) -Algorithm SHA256).Hash
        }) | Out-Null
      }
      if ($cubeFiles.Count -eq 0) {
        $missing.Add([pscustomobject]@{
          id = $item.id
          vendor = $item.vendor
          source_page = $item.source_page
          url = $item.url
          status = "no_cube_files_found"
        }) | Out-Null
      }
      continue
    }
  } catch {
    $missing.Add([pscustomobject]@{
      id = $item.id
      vendor = $item.vendor
      source_page = $item.source_page
      url = $item.url
      status = "download_failed"
      error = $_.Exception.Message
    }) | Out-Null
    if ($Strict -and -not $item.optional) {
      throw
    }
  }
}

$rules = @()
foreach ($rule in $manifest.rules) {
  $ruleFile = Join-Path $OutputDir $rule.file
  if (Test-Path $ruleFile) {
    $rules += $rule
  } else {
    $missing.Add([pscustomobject]@{
      id = "rule:$($rule.name)"
      vendor = $rule.vendor
      file = $rule.file
      status = "rule_file_missing"
    }) | Out-Null
  }
}

$catalog = [ordered]@{
  version = $manifest.version
  generated_at = (Get-Date).ToUniversalTime().ToString("o")
  rules = $rules
  sources = $installed
}
$catalog | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath (Join-Path $OutputDir "luts.json") -Encoding UTF8
$missing | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath (Join-Path $OutputDir "missing_luts.json") -Encoding UTF8

Write-Host "Video LUT setup complete."
Write-Host "LUT directory: $OutputDir"
Write-Host "Installed files: $($installed.Count)"
Write-Host "Active rules: $($rules.Count)"
if ($missing.Count -gt 0) {
  Write-Warning "Some LUTs were not installed. See $(Join-Path $OutputDir "missing_luts.json")"
}
