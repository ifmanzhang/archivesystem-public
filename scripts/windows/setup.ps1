param(
  [string]$EnvName = "archivesystem",
  [string]$QdrantVersion = "v1.17.1",
  [string]$ExifToolVersion = "13.58",
  [string]$MpvRelease = "20260517",
  [string]$ToolManifestPath = "",
  [switch]$Dev,
  [switch]$RecreateEnvironment
)

$ErrorActionPreference = "Stop"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONNOUSERSITE = "1"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$ArchiveData = Join-Path $RepoRoot "archive_data"
$DownloadDir = Join-Path $RepoRoot ".downloads"
$ReceiptDir = Join-Path $DownloadDir "tool-receipts"
$ExtractRoot = Join-Path $DownloadDir "tool-extract"
$ToolsRoot = Join-Path $RepoRoot "tools"
$ToolArtifactFunctions = Join-Path $PSScriptRoot "tool-artifacts.ps1"
. $ToolArtifactFunctions

if (!$ToolManifestPath) {
  $ToolManifestPath = Join-Path $RepoRoot "config\windows-tool-artifacts.json"
}
$ToolManifestPath = (Resolve-Path -LiteralPath $ToolManifestPath).Path
$ToolManifest = Import-ToolArtifactManifest -Path $ToolManifestPath
$QdrantArtifact = Get-ToolArtifact -Manifest $ToolManifest -Id "qdrant"
$ExifToolArtifact = Get-ToolArtifact -Manifest $ToolManifest -Id "exiftool"
$MpvArtifact = Get-ToolArtifact -Manifest $ToolManifest -Id "mpv"
$RequestedQdrantVersion = if ($PSBoundParameters.ContainsKey("QdrantVersion")) { $QdrantVersion } else { "" }
$RequestedExifToolVersion = if ($PSBoundParameters.ContainsKey("ExifToolVersion")) { $ExifToolVersion } else { "" }
$RequestedMpvRelease = if ($PSBoundParameters.ContainsKey("MpvRelease")) { $MpvRelease } else { "" }
Assert-ToolArtifactCompatibility -Artifact $QdrantArtifact -RequestedVersion $RequestedQdrantVersion -VersionParameterName "QdrantVersion"
Assert-ToolArtifactCompatibility -Artifact $ExifToolArtifact -RequestedVersion $RequestedExifToolVersion -VersionParameterName "ExifToolVersion"
Assert-ToolArtifactCompatibility -Artifact $MpvArtifact -RequestedVersion $RequestedMpvRelease -VersionParameterName "MpvRelease"

$SevenZipDir = Join-Path $RepoRoot "tools\7zip"
$SevenZipExe = Join-Path $SevenZipDir "7z.exe"

$QdrantDir = Join-Path $RepoRoot "tools\qdrant"
$QdrantExe = Join-Path $QdrantDir "qdrant.exe"

$ExifToolDir = Join-Path $RepoRoot "tools\exiftool"
$ExifToolExe = Join-Path $ExifToolDir "exiftool.exe"

$MpvDir = Join-Path $RepoRoot "tools\mpv"
$MpvExe = Join-Path $MpvDir "mpv.exe"

function Assert-NativeCommandSucceeded {
  param(
    [Parameter(Mandatory = $true)][string]$Step,
    [Parameter(Mandatory = $true)][int]$ExitCode
  )
  if ($ExitCode -ne 0) {
    throw "$Step failed with exit code $ExitCode"
  }
}

Set-Location $RepoRoot
New-Item -ItemType Directory -Force $ArchiveData, $DownloadDir, $ExtractRoot, $ToolsRoot | Out-Null

$DependencyProfile = if ($Dev) { "dev" } else { "runtime" }
& (Join-Path $PSScriptRoot "install-locked-environment.ps1") `
  -EnvName $EnvName `
  -Profile $DependencyProfile `
  -RecreateEnvironment:$RecreateEnvironment

$RustToolchainFile = Join-Path $RepoRoot "rust-toolchain.toml"
$RustToolchainText = Get-Content -LiteralPath $RustToolchainFile -Raw
$RustChannelMatch = [regex]::Match($RustToolchainText, '(?m)^\s*channel\s*=\s*"([^"]+)"\s*$')
if (!$RustChannelMatch.Success) {
  throw "rust-toolchain.toml must declare an exact channel."
}
$ExpectedRustVersion = $RustChannelMatch.Groups[1].Value
$ExpectedRustTarget = "x86_64-pc-windows-msvc"
$Rustup = Get-Command rustup -ErrorAction SilentlyContinue
if (!$Rustup) {
  throw "rustup was not found. Install rustup with the MSVC toolchain from https://rustup.rs, reopen PowerShell, and rerun setup.ps1."
}

& $Rustup.Source toolchain install $ExpectedRustVersion --profile minimal --component rustfmt --target $ExpectedRustTarget
Assert-NativeCommandSucceeded "Install Rust toolchain $ExpectedRustVersion" $LASTEXITCODE

$RustcVersion = (& $Rustup.Source run $ExpectedRustVersion rustc --version).Trim()
Assert-NativeCommandSucceeded "Check rustc $ExpectedRustVersion" $LASTEXITCODE
$CargoVersion = (& $Rustup.Source run $ExpectedRustVersion cargo --version).Trim()
Assert-NativeCommandSucceeded "Check cargo $ExpectedRustVersion" $LASTEXITCODE
$RustfmtVersion = (& $Rustup.Source run $ExpectedRustVersion rustfmt --version).Trim()
Assert-NativeCommandSucceeded "Check rustfmt for Rust $ExpectedRustVersion" $LASTEXITCODE
$InstalledRustTargets = @(& $Rustup.Source target list --installed --toolchain $ExpectedRustVersion)
Assert-NativeCommandSucceeded "Check Rust target $ExpectedRustTarget" $LASTEXITCODE
$EscapedRustVersion = [regex]::Escape($ExpectedRustVersion)
if ($RustcVersion -notmatch "^rustc $EscapedRustVersion(\s|$)") {
  throw "Expected rustc $ExpectedRustVersion, received $RustcVersion"
}
if ($CargoVersion -notmatch "^cargo $EscapedRustVersion(\s|$)") {
  throw "Expected cargo $ExpectedRustVersion, received $CargoVersion"
}
if ($RustfmtVersion -notmatch '^rustfmt ') {
  throw "rustfmt was not installed for Rust $ExpectedRustVersion"
}
if ($ExpectedRustTarget -notin $InstalledRustTargets) {
  throw "Rust target $ExpectedRustTarget was not installed for toolchain $ExpectedRustVersion"
}
if (!(Get-Command cargo -ErrorAction SilentlyContinue)) {
  throw "cargo was installed through rustup but is not available on PATH. Reopen PowerShell and rerun setup.ps1."
}

& (Join-Path $PSScriptRoot "install-7zip.ps1") -ToolManifestPath $ToolManifestPath

$QdrantReceipt = Get-ToolArtifactReceiptPath -ReceiptDirectory $ReceiptDir -Artifact $QdrantArtifact
if (!(Test-ToolArtifactReceipt -Artifact $QdrantArtifact -ReceiptPath $QdrantReceipt -InstalledFile $QdrantExe)) {
  $QdrantArchive = Get-VerifiedToolArtifact -Artifact $QdrantArtifact -DownloadDirectory $DownloadDir
  $QdrantExtractDir = Reset-ManagedDirectory -Path (Join-Path $ExtractRoot "qdrant") -AllowedRoot $ExtractRoot
  Expand-Archive -LiteralPath $QdrantArchive -DestinationPath $QdrantExtractDir -Force
  $found = Get-ChildItem -Path $QdrantExtractDir -Recurse -Filter "qdrant.exe" | Select-Object -First 1
  if (!$found) {
    throw "qdrant.exe was not found after extracting $QdrantArchive"
  }
  $QdrantDir = Reset-ManagedDirectory -Path $QdrantDir -AllowedRoot $ToolsRoot
  Copy-Item -LiteralPath $found.FullName -Destination $QdrantExe -Force
  Write-ToolArtifactReceipt -Artifact $QdrantArtifact -ReceiptPath $QdrantReceipt -InstalledFile $QdrantExe
}

$ExifToolReceipt = Get-ToolArtifactReceiptPath -ReceiptDirectory $ReceiptDir -Artifact $ExifToolArtifact
if (!(Test-ToolArtifactReceipt -Artifact $ExifToolArtifact -ReceiptPath $ExifToolReceipt -InstalledFile $ExifToolExe)) {
  try {
    $ExifToolArchive = Get-VerifiedToolArtifact -Artifact $ExifToolArtifact -DownloadDirectory $DownloadDir
    $ExifToolExtractDir = Reset-ManagedDirectory -Path (Join-Path $ExtractRoot "exiftool") -AllowedRoot $ExtractRoot
    Expand-Archive -LiteralPath $ExifToolArchive -DestinationPath $ExifToolExtractDir -Force
    $found = Get-ChildItem -Path $ExifToolExtractDir -Recurse -Filter "exiftool(-k).exe" | Select-Object -First 1
    if (!$found) {
      throw "exiftool(-k).exe was not found after extracting $ExifToolArchive"
    }
    $filesDir = Get-ChildItem -Path $ExifToolExtractDir -Recurse -Directory -Filter "exiftool_files" | Select-Object -First 1
    $ExifToolDir = Reset-ManagedDirectory -Path $ExifToolDir -AllowedRoot $ToolsRoot
    Copy-Item -LiteralPath $found.FullName -Destination $ExifToolExe -Force
    if ($filesDir) {
      Copy-Item -LiteralPath $filesDir.FullName -Destination (Join-Path $ExifToolDir "exiftool_files") -Recurse -Force
    }
    Write-ToolArtifactReceipt -Artifact $ExifToolArtifact -ReceiptPath $ExifToolReceipt -InstalledFile $ExifToolExe
  } catch {
    if (Test-ToolArtifactIntegrityFailure -Exception $_.Exception) {
      throw
    }
    try {
      $ExifToolDir = Reset-ManagedDirectory -Path $ExifToolDir -AllowedRoot $ToolsRoot
      if (Test-Path -LiteralPath $ExifToolReceipt) {
        Remove-Item -LiteralPath $ExifToolReceipt -Force -ErrorAction Stop
      }
    } catch {
      throw "Portable ExifTool installation is invalid and could not be quarantined safely: $($_.Exception.Message)"
    }
    Write-Warning "Portable ExifTool download failed; setup will use the conda-forge exiftool package instead."
  }
}

$MpvReceipt = Get-ToolArtifactReceiptPath -ReceiptDirectory $ReceiptDir -Artifact $MpvArtifact
if (!(Test-ToolArtifactReceipt -Artifact $MpvArtifact -ReceiptPath $MpvReceipt -InstalledFile $MpvExe)) {
  $MpvArchive = Get-VerifiedToolArtifact -Artifact $MpvArtifact -DownloadDirectory $DownloadDir
  $MpvExtractDir = Reset-ManagedDirectory -Path (Join-Path $ExtractRoot "mpv") -AllowedRoot $ExtractRoot
  $SystemTar = Join-Path $env:WINDIR "System32\tar.exe"
  if (Test-Path $SystemTar) {
    & $SystemTar -xf $MpvArchive -C $MpvExtractDir
    Assert-NativeCommandSucceeded "Extract verified mpv artifact" $LASTEXITCODE
  } else {
    & $SevenZipExe x $MpvArchive "-o$MpvExtractDir" -y | Out-Host
    Assert-NativeCommandSucceeded "Extract verified mpv artifact" $LASTEXITCODE
  }
  $found = Get-ChildItem -Path $MpvExtractDir -Recurse -Filter "mpv.exe" | Select-Object -First 1
  if (!$found) {
    throw "mpv.exe was not found after extracting $MpvArchive"
  }
  $MpvDir = Reset-ManagedDirectory -Path $MpvDir -AllowedRoot $ToolsRoot
  Copy-Item -Path (Join-Path $found.DirectoryName "*") -Destination $MpvDir -Recurse -Force
  Write-ToolArtifactReceipt -Artifact $MpvArtifact -ReceiptPath $MpvReceipt -InstalledFile $MpvExe
}

& (Join-Path $PSScriptRoot "download-openclip.ps1") -EnvName $EnvName
& (Join-Path $PSScriptRoot "download-video-luts.ps1")
conda run --no-capture-output -n $EnvName npm --prefix (Join-Path $RepoRoot "frontend") ci --no-audit
Assert-NativeCommandSucceeded "Install frontend dependencies with npm ci" $LASTEXITCODE
if ($Dev) {
  Write-Host "Installing the pinned Playwright Chromium browser for full development verification..."
  conda run --no-capture-output -n $EnvName npm --prefix (Join-Path $RepoRoot "frontend") run test:install-browser
  Assert-NativeCommandSucceeded "Install Playwright Chromium" $LASTEXITCODE
}
conda run --no-capture-output -n $EnvName npm --prefix (Join-Path $RepoRoot "frontend") run build
Assert-NativeCommandSucceeded "Build frontend" $LASTEXITCODE
conda run --no-capture-output -n $EnvName npm --prefix (Join-Path $RepoRoot "frontend") run tauri -- --version
Assert-NativeCommandSucceeded "Check Tauri CLI version" $LASTEXITCODE

Write-Host "ArchiveSystem Windows setup complete."
Write-Host "Qdrant: $QdrantExe"
Write-Host "7zip: $SevenZipExe"
$ExifToolLocation = if (Test-Path -LiteralPath $ExifToolExe) { $ExifToolExe } else { "conda-forge environment '$EnvName'" }
Write-Host "ExifTool: $ExifToolLocation"
Write-Host "mpv: $MpvExe"
Write-Host "Dependency profile: $(if ($Dev) { 'development (hashed Python lock + Playwright Chromium)' } else { 'runtime (hashed Python lock)' })"
Write-Host "Start command: scripts\windows\start.ps1"
Write-Host "Desktop dev command: conda run -n $EnvName npm --prefix frontend run tauri:dev"
