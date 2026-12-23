Set-StrictMode -Version Latest

$script:ArtifactIntegrityFailureKey = "ArchiveSystemArtifactIntegrityFailure"

function Import-ToolArtifactManifest {
  param(
    [Parameter(Mandatory = $true)][string]$Path
  )

  $resolvedPath = (Resolve-Path -LiteralPath $Path).Path
  $manifest = Get-Content -LiteralPath $resolvedPath -Raw -Encoding UTF8 | ConvertFrom-Json
  if ([int]$manifest.schema_version -ne 1) {
    throw "Unsupported tool artifact manifest schema_version '$($manifest.schema_version)' in $resolvedPath"
  }
  if ([string]$manifest.platform -ne "windows-x86_64") {
    throw "Tool artifact manifest must target windows-x86_64: $resolvedPath"
  }

  $artifacts = @($manifest.artifacts)
  if ($artifacts.Count -eq 0) {
    throw "Tool artifact manifest contains no artifacts: $resolvedPath"
  }

  $seenIds = @{}
  foreach ($artifact in $artifacts) {
    foreach ($property in @("id", "version", "file_name", "url", "sha256", "sha256_source")) {
      if ([string]::IsNullOrWhiteSpace([string]$artifact.$property)) {
        throw "Tool artifact is missing '$property' in $resolvedPath"
      }
    }
    if ($seenIds.ContainsKey([string]$artifact.id)) {
      throw "Duplicate tool artifact id '$($artifact.id)' in $resolvedPath"
    }
    $seenIds[[string]$artifact.id] = $true
    if ([IO.Path]::GetFileName([string]$artifact.file_name) -ne [string]$artifact.file_name) {
      throw "Tool artifact '$($artifact.id)' file_name must not contain a directory"
    }
    if ([string]$artifact.sha256 -notmatch '^[0-9a-fA-F]{64}$') {
      throw "Tool artifact '$($artifact.id)' must declare a 64-character SHA256"
    }
    foreach ($property in @("url", "sha256_source")) {
      $uri = [Uri]([string]$artifact.$property)
      if (!$uri.IsAbsoluteUri -or $uri.Scheme -ne "https") {
        throw "Tool artifact '$($artifact.id)' $property must be an absolute HTTPS URL"
      }
    }
    if ([string]$artifact.url -match '/latest(?:/|$)' -or [string]$artifact.url -match '/releases/latest') {
      throw "Tool artifact '$($artifact.id)' URL must identify an immutable release"
    }
  }

  return $manifest
}

function Get-ToolArtifact {
  param(
    [Parameter(Mandatory = $true)]$Manifest,
    [Parameter(Mandatory = $true)][string]$Id
  )

  $matches = @($Manifest.artifacts | Where-Object { [string]$_.id -eq $Id })
  if ($matches.Count -ne 1) {
    throw "Expected exactly one tool artifact '$Id', found $($matches.Count)"
  }
  return $matches[0]
}

function Assert-ToolArtifactCompatibility {
  param(
    [Parameter(Mandatory = $true)]$Artifact,
    [string]$RequestedVersion = "",
    [string]$RequestedUrl = "",
    [string]$VersionParameterName = "Version",
    [string]$UrlParameterName = "Url"
  )

  if ($RequestedVersion -and $RequestedVersion -ne [string]$Artifact.version) {
    throw "-$VersionParameterName '$RequestedVersion' is not present in the selected complete tool manifest. Use a complete -ToolManifestPath instead of overriding one version."
  }
  if ($RequestedUrl -and $RequestedUrl -ne [string]$Artifact.url) {
    throw "-$UrlParameterName '$RequestedUrl' is not present in the selected complete tool manifest. Use a complete -ToolManifestPath instead of overriding one URL."
  }
}

function Assert-ToolArtifactSha256 {
  param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)]$Artifact
  )

  $actual = (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash.ToLowerInvariant()
  $expected = ([string]$Artifact.sha256).ToLowerInvariant()
  if ($actual -ne $expected) {
    $exception = [IO.InvalidDataException]::new(
      "SHA256 mismatch for tool artifact '$($Artifact.id)': expected $expected, received $actual at $Path"
    )
    $exception.Data[$script:ArtifactIntegrityFailureKey] = $true
    throw $exception
  }
}

function Test-ToolArtifactIntegrityFailure {
  param(
    [Parameter(Mandatory = $true)][Exception]$Exception
  )

  $current = $Exception
  while ($null -ne $current) {
    if ($current.Data.Contains($script:ArtifactIntegrityFailureKey)) {
      return $true
    }
    $current = $current.InnerException
  }
  return $false
}

function Get-VerifiedToolArtifact {
  param(
    [Parameter(Mandatory = $true)]$Artifact,
    [Parameter(Mandatory = $true)][string]$DownloadDirectory,
    [string]$UserAgent = "ArchiveSystem-Setup"
  )

  New-Item -ItemType Directory -Force $DownloadDirectory | Out-Null
  $targetPath = Join-Path $DownloadDirectory ([string]$Artifact.file_name)
  $partialPath = "$targetPath.partial"
  if (Test-Path -LiteralPath $targetPath) {
    if (Test-Path -LiteralPath $partialPath) {
      Remove-Item -LiteralPath $partialPath -Force
    }
    try {
      Assert-ToolArtifactSha256 -Path $targetPath -Artifact $Artifact
    } catch {
      if (Test-ToolArtifactIntegrityFailure -Exception $_.Exception) {
        Remove-Item -LiteralPath $targetPath -Force
      }
      throw
    }
    return (Get-Item -LiteralPath $targetPath).FullName
  }

  if (Test-Path -LiteralPath $partialPath) {
    Remove-Item -LiteralPath $partialPath -Force
  }
  try {
    Invoke-WebRequest -Uri ([string]$Artifact.url) -OutFile $partialPath -UseBasicParsing -Headers @{ "User-Agent" = $UserAgent }
    Assert-ToolArtifactSha256 -Path $partialPath -Artifact $Artifact
    Move-Item -LiteralPath $partialPath -Destination $targetPath
  } finally {
    if (Test-Path -LiteralPath $partialPath) {
      Remove-Item -LiteralPath $partialPath -Force
    }
  }
  return (Get-Item -LiteralPath $targetPath).FullName
}

function Get-ToolArtifactReceiptPath {
  param(
    [Parameter(Mandatory = $true)][string]$ReceiptDirectory,
    [Parameter(Mandatory = $true)]$Artifact
  )

  return (Join-Path $ReceiptDirectory "$($Artifact.id).json")
}

function Get-InstalledToolTreeSha256 {
  param(
    [Parameter(Mandatory = $true)][string]$InstalledFile
  )

  $root = [IO.Path]::GetFullPath((Split-Path -Parent $InstalledFile)).TrimEnd(
    [IO.Path]::DirectorySeparatorChar,
    [IO.Path]::AltDirectorySeparatorChar
  )
  $requiredPrefix = "$root$([IO.Path]::DirectorySeparatorChar)"
  $files = @(Get-ChildItem -LiteralPath $root -Recurse -File | Sort-Object FullName)
  if ($files.Count -eq 0) {
    throw "Installed tool directory contains no files: $root"
  }
  $entries = @(
    foreach ($file in $files) {
      $fullPath = [IO.Path]::GetFullPath($file.FullName)
      if (!$fullPath.StartsWith($requiredPrefix, [StringComparison]::OrdinalIgnoreCase)) {
        throw "Installed tool file escaped its managed directory: $fullPath"
      }
      $relativePath = $fullPath.Substring($requiredPrefix.Length).Replace("\", "/")
      $fileHash = (Get-FileHash -LiteralPath $fullPath -Algorithm SHA256).Hash.ToLowerInvariant()
      "$relativePath`0$($file.Length)`0$fileHash"
    }
  )
  $payload = [Text.Encoding]::UTF8.GetBytes(($entries -join "`n"))
  $algorithm = [Security.Cryptography.SHA256]::Create()
  try {
    $digest = $algorithm.ComputeHash($payload)
  } finally {
    $algorithm.Dispose()
  }
  return ([BitConverter]::ToString($digest)).Replace("-", "").ToLowerInvariant()
}

function Test-ToolArtifactReceipt {
  param(
    [Parameter(Mandatory = $true)]$Artifact,
    [Parameter(Mandatory = $true)][string]$ReceiptPath,
    [Parameter(Mandatory = $true)][string]$InstalledFile
  )

  if (!(Test-Path -LiteralPath $InstalledFile) -or !(Test-Path -LiteralPath $ReceiptPath)) {
    return $false
  }
  try {
    $receipt = Get-Content -LiteralPath $ReceiptPath -Raw -Encoding UTF8 | ConvertFrom-Json
    if (
      [int]$receipt.schema_version -ne 1 -or
      [string]$receipt.artifact_id -ne [string]$Artifact.id -or
      [string]$receipt.version -ne [string]$Artifact.version -or
      [string]$receipt.file_name -ne [string]$Artifact.file_name -or
      [string]$receipt.url -ne [string]$Artifact.url -or
      [string]$receipt.archive_sha256 -ne ([string]$Artifact.sha256).ToLowerInvariant() -or
      [string]$receipt.installed_file_name -ne [IO.Path]::GetFileName($InstalledFile)
    ) {
      return $false
    }
    $installedHash = (Get-FileHash -LiteralPath $InstalledFile -Algorithm SHA256).Hash.ToLowerInvariant()
    $installedTreeHash = Get-InstalledToolTreeSha256 -InstalledFile $InstalledFile
    return (
      $installedHash -eq [string]$receipt.installed_file_sha256 -and
      $installedTreeHash -eq [string]$receipt.installed_tree_sha256
    )
  } catch {
    return $false
  }
}

function Write-ToolArtifactReceipt {
  param(
    [Parameter(Mandatory = $true)]$Artifact,
    [Parameter(Mandatory = $true)][string]$ReceiptPath,
    [Parameter(Mandatory = $true)][string]$InstalledFile
  )

  New-Item -ItemType Directory -Force (Split-Path -Parent $ReceiptPath) | Out-Null
  $receipt = [ordered]@{
    schema_version = 1
    artifact_id = [string]$Artifact.id
    version = [string]$Artifact.version
    file_name = [string]$Artifact.file_name
    url = [string]$Artifact.url
    archive_sha256 = ([string]$Artifact.sha256).ToLowerInvariant()
    installed_file_name = [IO.Path]::GetFileName($InstalledFile)
    installed_file_sha256 = (Get-FileHash -LiteralPath $InstalledFile -Algorithm SHA256).Hash.ToLowerInvariant()
    installed_tree_sha256 = Get-InstalledToolTreeSha256 -InstalledFile $InstalledFile
  }
  $receipt | ConvertTo-Json | Set-Content -LiteralPath $ReceiptPath -Encoding UTF8
}

function Reset-ManagedDirectory {
  param(
    [Parameter(Mandatory = $true)][string]$Path,
    [Parameter(Mandatory = $true)][string]$AllowedRoot
  )

  $fullPath = [IO.Path]::GetFullPath($Path).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
  $fullRoot = [IO.Path]::GetFullPath($AllowedRoot).TrimEnd([IO.Path]::DirectorySeparatorChar, [IO.Path]::AltDirectorySeparatorChar)
  $requiredPrefix = "$fullRoot$([IO.Path]::DirectorySeparatorChar)"
  if (!$fullPath.StartsWith($requiredPrefix, [StringComparison]::OrdinalIgnoreCase)) {
    throw "Refusing to reset managed directory outside $fullRoot`: $fullPath"
  }
  if (Test-Path -LiteralPath $fullPath) {
    Remove-Item -LiteralPath $fullPath -Recurse -Force
  }
  New-Item -ItemType Directory -Force $fullPath | Out-Null
  return $fullPath
}
