param(
  [string]$Version = "26.02",
  [string]$Url = "",
  [string]$ToolManifestPath = ""
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$ToolsRoot = Join-Path $RepoRoot "tools"
$DownloadDir = Join-Path $RepoRoot ".downloads"
$ReceiptDir = Join-Path $DownloadDir "tool-receipts"
$SevenZipDir = Join-Path $RepoRoot "tools\7zip"
$SevenZipExe = Join-Path $SevenZipDir "7z.exe"
$ToolArtifactFunctions = Join-Path $PSScriptRoot "tool-artifacts.ps1"
. $ToolArtifactFunctions

if (!$ToolManifestPath) {
  $ToolManifestPath = Join-Path $RepoRoot "config\windows-tool-artifacts.json"
}
$ToolManifestPath = (Resolve-Path -LiteralPath $ToolManifestPath).Path
$ToolManifest = Import-ToolArtifactManifest -Path $ToolManifestPath
$SevenZipArtifact = Get-ToolArtifact -Manifest $ToolManifest -Id "7zip"
$RequestedVersion = if ($PSBoundParameters.ContainsKey("Version")) { $Version } else { "" }
$RequestedUrl = if ($PSBoundParameters.ContainsKey("Url")) { $Url } else { "" }
Assert-ToolArtifactCompatibility `
  -Artifact $SevenZipArtifact `
  -RequestedVersion $RequestedVersion `
  -RequestedUrl $RequestedUrl `
  -VersionParameterName "Version" `
  -UrlParameterName "Url"
$ReceiptPath = Get-ToolArtifactReceiptPath -ReceiptDirectory $ReceiptDir -Artifact $SevenZipArtifact

if (Test-ToolArtifactReceipt -Artifact $SevenZipArtifact -ReceiptPath $ReceiptPath -InstalledFile $SevenZipExe) {
  Write-Host "7zip already installed: $SevenZipExe"
  return
}

New-Item -ItemType Directory -Force $DownloadDir, $ToolsRoot | Out-Null
$Installer = Get-VerifiedToolArtifact -Artifact $SevenZipArtifact -DownloadDirectory $DownloadDir

$TempInstall = Join-Path $DownloadDir "7zip-install-$([Guid]::NewGuid().ToString('N'))"
$TempInstall = Reset-ManagedDirectory -Path $TempInstall -AllowedRoot $DownloadDir

try {
  $process = Start-Process -FilePath $Installer -ArgumentList "/S", "/D=$TempInstall" -Wait -PassThru -WindowStyle Hidden
  if ($process.ExitCode -ne 0) {
    throw "7zip installer failed with exit code $($process.ExitCode)"
  }

  $found = Get-ChildItem -Path $TempInstall -Recurse -Filter "7z.exe" | Select-Object -First 1
  if (!$found) {
    throw "7z.exe was not found after installing $Installer"
  }

  $SevenZipDir = Reset-ManagedDirectory -Path $SevenZipDir -AllowedRoot $ToolsRoot
  Copy-Item -Path (Join-Path $found.DirectoryName "*") -Destination $SevenZipDir -Recurse -Force
  if (!(Test-Path -LiteralPath $SevenZipExe)) {
    throw "7z.exe was not installed at $SevenZipExe"
  }
  Write-ToolArtifactReceipt -Artifact $SevenZipArtifact -ReceiptPath $ReceiptPath -InstalledFile $SevenZipExe
  Write-Host "7zip installed: $SevenZipExe"
} finally {
  if (Test-Path -LiteralPath $TempInstall) {
    try {
      Remove-Item -LiteralPath $TempInstall -Recurse -Force -ErrorAction Stop
    } catch {
      Write-Warning "Could not clean the isolated 7zip staging directory '$TempInstall': $($_.Exception.Message)"
    }
  }
}
