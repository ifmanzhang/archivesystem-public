param(
  [string]$EnvName = "archivesystem",
  [ValidateSet("runtime", "dev")]
  [string]$Profile = "runtime",
  [switch]$RecreateEnvironment
)

$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
$env:PYTHONNOUSERSITE = "1"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

if ($EnvName -notmatch '^[A-Za-z0-9_.-]+$') {
  throw "Conda environment names must contain only letters, numbers, '.', '_', or '-'."
}
if ($EnvName -eq "base") {
  throw "Refusing to install ArchiveSystem into the Conda base environment."
}

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$CondaLockFile = Join-Path $RepoRoot "conda-win-64.lock"
$PipLockName = if ($Profile -eq "dev") { "requirements-dev-windows.lock.txt" } else { "requirements-windows.lock.txt" }
$PipLockFile = Join-Path $RepoRoot "backend\$PipLockName"
$DependencyChecker = Join-Path $RepoRoot "scripts\check_dependency_locks.py"

foreach ($requiredPath in @($CondaLockFile, $PipLockFile, $DependencyChecker)) {
  if (!(Test-Path -LiteralPath $requiredPath)) {
    throw "Locked environment input is missing: $requiredPath"
  }
}
if (!(Get-Command conda -ErrorAction SilentlyContinue)) {
  throw "Conda is not available on PATH."
}

function Assert-NativeCommandSucceeded {
  param(
    [Parameter(Mandatory = $true)][string]$Step,
    [Parameter(Mandatory = $true)][int]$ExitCode
  )
  if ($ExitCode -ne 0) {
    throw "$Step failed with exit code $ExitCode"
  }
}

function Test-LockedEnvironment {
  conda run --no-capture-output -n $EnvName python $DependencyChecker --installed --profile $Profile | Out-Host
  $checkerExitCode = $LASTEXITCODE
  return $checkerExitCode -eq 0
}

$EnvironmentListJson = conda env list --json
Assert-NativeCommandSucceeded "List Conda environments" $LASTEXITCODE
$EnvironmentPaths = @(($EnvironmentListJson | ConvertFrom-Json).envs)
$MatchingEnvironmentPaths = @(
  $EnvironmentPaths | Where-Object { (Split-Path -Leaf ([string]$_)) -eq $EnvName }
)
if ($MatchingEnvironmentPaths.Count -gt 1) {
  throw "Multiple Conda environments resolve to the name '$EnvName'."
}
$EnvironmentExists = $MatchingEnvironmentPaths.Count -eq 1
$EnvironmentPath = if ($EnvironmentExists) {
  [IO.Path]::GetFullPath([string]$MatchingEnvironmentPaths[0]).TrimEnd(
    [IO.Path]::DirectorySeparatorChar,
    [IO.Path]::AltDirectorySeparatorChar
  )
} else {
  ""
}

if ($EnvironmentExists -and $RecreateEnvironment) {
  $CondaInfoJson = conda info --json
  Assert-NativeCommandSucceeded "Inspect Conda prefixes" $LASTEXITCODE
  $CondaInfo = $CondaInfoJson | ConvertFrom-Json
  $RootPrefix = [IO.Path]::GetFullPath([string]$CondaInfo.root_prefix).TrimEnd(
    [IO.Path]::DirectorySeparatorChar,
    [IO.Path]::AltDirectorySeparatorChar
  )
  $ActivePrefix = if ([string]::IsNullOrWhiteSpace([string]$CondaInfo.active_prefix)) {
    ""
  } else {
    [IO.Path]::GetFullPath([string]$CondaInfo.active_prefix).TrimEnd(
      [IO.Path]::DirectorySeparatorChar,
      [IO.Path]::AltDirectorySeparatorChar
    )
  }
  $EnvironmentPrefix = if ([string]::IsNullOrWhiteSpace($env:CONDA_PREFIX)) {
    ""
  } else {
    [IO.Path]::GetFullPath($env:CONDA_PREFIX).TrimEnd(
      [IO.Path]::DirectorySeparatorChar,
      [IO.Path]::AltDirectorySeparatorChar
    )
  }
  if ($EnvironmentPath.Equals($RootPrefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to recreate the Conda root environment at '$EnvironmentPath'."
  }
  if (
    ($ActivePrefix -and $EnvironmentPath.Equals($ActivePrefix, [StringComparison]::OrdinalIgnoreCase)) -or
    ($EnvironmentPrefix -and $EnvironmentPath.Equals($EnvironmentPrefix, [StringComparison]::OrdinalIgnoreCase))
  ) {
    throw "Refusing to recreate the currently active Conda environment '$EnvName'. Deactivate it first."
  }
  conda remove --prefix $EnvironmentPath --all --yes --override-channels --channel conda-forge
  Assert-NativeCommandSucceeded "Remove drifted Conda environment '$EnvName'" $LASTEXITCODE
  $RemainingEnvironmentListJson = conda env list --json
  Assert-NativeCommandSucceeded "Confirm removal of Conda environment '$EnvName'" $LASTEXITCODE
  $RemainingEnvironmentPaths = @(($RemainingEnvironmentListJson | ConvertFrom-Json).envs)
  if (
    $RemainingEnvironmentPaths |
      Where-Object {
        [IO.Path]::GetFullPath([string]$_).TrimEnd(
          [IO.Path]::DirectorySeparatorChar,
          [IO.Path]::AltDirectorySeparatorChar
        ).Equals($EnvironmentPath, [StringComparison]::OrdinalIgnoreCase)
      }
  ) {
    throw "Conda environment '$EnvName' still exists at '$EnvironmentPath' after removal."
  }
  $EnvironmentExists = $false
}

if ($EnvironmentExists) {
  if (!(Test-LockedEnvironment)) {
    throw "Conda environment '$EnvName' does not exactly match the '$Profile' dependency locks. Rerun setup.ps1 with -RecreateEnvironment to replace it safely."
  }
  conda run --no-capture-output -n $EnvName python -m pip check
  Assert-NativeCommandSucceeded "Check locked Python dependencies in '$EnvName'" $LASTEXITCODE
  Write-Host "Locked Conda environment already matches profile '$Profile': $EnvName"
  return
}

Write-Host "Creating Conda environment '$EnvName' from conda-win-64.lock..."
conda create -n $EnvName --file $CondaLockFile --no-default-packages --yes --override-channels --channel conda-forge
Assert-NativeCommandSucceeded "Create locked Conda environment '$EnvName'" $LASTEXITCODE

Write-Host "Installing the '$Profile' Python hash lock from backend\$PipLockName..."
conda run --no-capture-output -n $EnvName python -m pip install --require-hashes --no-deps --only-binary=:all: -r $PipLockFile
Assert-NativeCommandSucceeded "Install '$Profile' Python hash lock in '$EnvName'" $LASTEXITCODE

if (!(Test-LockedEnvironment)) {
  throw "Conda environment '$EnvName' still differs from the '$Profile' dependency locks after installation."
}
conda run --no-capture-output -n $EnvName python -m pip check
Assert-NativeCommandSucceeded "Check locked Python dependencies in '$EnvName'" $LASTEXITCODE

Write-Host "Locked Conda environment ready: $EnvName ($Profile)"
