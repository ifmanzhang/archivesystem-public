function Get-OwnedProcessRecordPath {
  param(
    [Parameter(Mandatory = $true)][string]$RepoRoot,
    [Parameter(Mandatory = $true)][string]$Role
  )

  return Join-Path (Join-Path $RepoRoot "archive_data\run") "$Role.pid"
}

function Test-SameOwnedExecutable {
  param(
    [Parameter(Mandatory = $true)][string]$Expected,
    [Parameter(Mandatory = $true)][string]$Actual
  )

  return [string]::Equals(
    [IO.Path]::GetFullPath($Expected),
    [IO.Path]::GetFullPath($Actual),
    [StringComparison]::OrdinalIgnoreCase
  )
}

function Get-OwnedProcessFingerprint {
  param([Parameter(Mandatory = $true)][int]$ProcessId)

  $process = Get-Process -Id $ProcessId -ErrorAction Stop
  try {
    return [pscustomobject][ordered]@{
      pid                 = [int]$process.Id
      executable          = [IO.Path]::GetFullPath([string]$process.Path)
      creation_time_100ns = [UInt64]$process.StartTime.ToFileTimeUtc()
      command_line        = Get-OwnedProcessCommandLine -ProcessId $ProcessId
    }
  } finally {
    $process.Dispose()
  }
}

function Get-OwnedProcessCommandLine {
  param([Parameter(Mandatory = $true)][int]$ProcessId)

  for ($attempt = 0; $attempt -lt 10; $attempt += 1) {
    try {
      $processInfo = Get-CimInstance Win32_Process -Filter "ProcessId=$ProcessId" -ErrorAction Stop
      $commandLine = [string]$processInfo.CommandLine
      if ($commandLine) {
        return $commandLine
      }
    } catch {
      # A just-spawned child can take a moment to become visible through CIM.
    }
    Start-Sleep -Milliseconds 50
  }
  throw "process $ProcessId command line could not be inspected"
}

function Test-OwnedProcessFingerprint {
  param(
    [Parameter(Mandatory = $true)]$Expected,
    [Parameter(Mandatory = $true)][Diagnostics.Process]$Process
  )

  $actualExecutable = [IO.Path]::GetFullPath([string]$Process.Path)
  $actualCreationTime = [UInt64]$Process.StartTime.ToFileTimeUtc()
  return (
    [int]$Expected.pid -eq [int]$Process.Id -and
    (Test-SameOwnedExecutable -Expected ([string]$Expected.executable) -Actual $actualExecutable) -and
    [UInt64]$Expected.creation_time_100ns -eq $actualCreationTime
  )
}

function Test-OwnedFingerprintsEqual {
  param(
    [Parameter(Mandatory = $true)]$Expected,
    [Parameter(Mandatory = $true)]$Actual
  )

  return (
    [int]$Expected.pid -eq [int]$Actual.pid -and
    (Test-SameOwnedExecutable -Expected ([string]$Expected.executable) -Actual ([string]$Actual.executable)) -and
    [UInt64]$Expected.creation_time_100ns -eq [UInt64]$Actual.creation_time_100ns
  )
}

function Test-OwnedProcessCommandLine {
  param(
    [Parameter(Mandatory = $true)]$Expected,
    [Parameter(Mandatory = $true)][int]$ProcessId
  )

  $actual = Get-OwnedProcessCommandLine -ProcessId $ProcessId
  return [string]::Equals(
    [string]$Expected.command_line,
    $actual,
    [StringComparison]::Ordinal
  )
}

function Read-OwnedProcessRecordFile {
  param(
    [Parameter(Mandatory = $true)][string]$RecordPath,
    [Parameter(Mandatory = $true)][string]$Role
  )

  if (!(Test-Path -LiteralPath $RecordPath)) {
    return $null
  }

  try {
    $record = Get-Content -LiteralPath $RecordPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $version = [int]$record.version
    $recordRole = [string]$record.role
    $processId = [int]$record.process.pid
    $processExecutable = [IO.Path]::GetFullPath([string]$record.process.executable)
    $processCreationTime = [UInt64]$record.process.creation_time_100ns
    $processCommandLine = [string]$record.process.command_line
    $ownerId = [int]$record.owner.pid
    $ownerExecutable = [IO.Path]::GetFullPath([string]$record.owner.executable)
    $ownerCreationTime = [UInt64]$record.owner.creation_time_100ns
    $ownerCommandLine = [string]$record.owner.command_line
    if (
      $version -ne 1 -or $recordRole -cne $Role -or
      $processId -le 0 -or !$processExecutable -or $processCreationTime -eq 0 -or !$processCommandLine -or
      $ownerId -le 0 -or !$ownerExecutable -or $ownerCreationTime -eq 0 -or !$ownerCommandLine
    ) {
      throw "required ownership fields are missing or invalid"
    }
  } catch {
    throw "invalid $Role ownership record $RecordPath ($($_.Exception.Message))"
  }

  return [pscustomobject][ordered]@{
    version = 1
    role    = $Role
    process = [pscustomobject][ordered]@{
      pid                 = $processId
      executable          = $processExecutable
      creation_time_100ns = $processCreationTime
      command_line        = $processCommandLine
    }
    owner   = [pscustomobject][ordered]@{
      pid                 = $ownerId
      executable          = $ownerExecutable
      creation_time_100ns = $ownerCreationTime
      command_line        = $ownerCommandLine
    }
  }
}

function Read-OwnedProcessRecord {
  param(
    [Parameter(Mandatory = $true)][string]$RepoRoot,
    [Parameter(Mandatory = $true)][string]$Role
  )

  $recordPath = Get-OwnedProcessRecordPath -RepoRoot $RepoRoot -Role $Role
  return Read-OwnedProcessRecordFile -RecordPath $recordPath -Role $Role
}

function Write-OwnedProcessRecord {
  param(
    [Parameter(Mandatory = $true)][string]$RepoRoot,
    [Parameter(Mandatory = $true)][string]$Role,
    [Parameter(Mandatory = $true)][int]$ProcessId,
    [Parameter(Mandatory = $true)][int]$OwnerProcessId
  )

  $record = [pscustomobject][ordered]@{
    version = 1
    role    = $Role
    process = Get-OwnedProcessFingerprint -ProcessId $ProcessId
    owner   = Get-OwnedProcessFingerprint -ProcessId $OwnerProcessId
  }
  $recordPath = Get-OwnedProcessRecordPath -RepoRoot $RepoRoot -Role $Role
  $runDirectory = Split-Path -Parent $recordPath
  New-Item -ItemType Directory -Force -Path $runDirectory | Out-Null
  $temporaryPath = "$recordPath.$PID.$ProcessId.tmp"
  $encoding = [Text.UTF8Encoding]::new($false)
  try {
    [IO.File]::WriteAllText($temporaryPath, ($record | ConvertTo-Json -Depth 5), $encoding)
    # File.Move is the ownership claim: it fails instead of replacing a record
    # created by a concurrent dev session.
    if (Test-Path -LiteralPath $recordPath) {
      throw "$Role ownership record already exists: $recordPath"
    }
    [IO.File]::Move($temporaryPath, $recordPath)
  } catch {
    throw "failed to claim $Role ownership ($($_.Exception.Message))"
  } finally {
    Remove-Item -LiteralPath $temporaryPath -Force -ErrorAction SilentlyContinue
  }
  return $record
}

function Remove-OwnedProcessRecordIfMatches {
  param(
    [Parameter(Mandatory = $true)][string]$RepoRoot,
    [Parameter(Mandatory = $true)][string]$Role,
    [Parameter(Mandatory = $true)]$ExpectedProcess
  )

  $recordPath = Get-OwnedProcessRecordPath -RepoRoot $RepoRoot -Role $Role
  $claimedPath = "$recordPath.remove.$PID.$([guid]::NewGuid().ToString('N'))"
  try {
    [IO.File]::Move($recordPath, $claimedPath)
  } catch {
    return $false
  }

  try {
    try {
      $claimed = Read-OwnedProcessRecordFile -RecordPath $claimedPath -Role $Role
    } catch {
      $claimed = $null
    }
    if ($null -ne $claimed -and (Test-OwnedFingerprintsEqual -Expected $ExpectedProcess -Actual $claimed.process)) {
      Remove-Item -LiteralPath $claimedPath -Force
      return $true
    }

    # The claimed file was not ours. Restore it only when no newer session has
    # already established its own record; otherwise preserve both as evidence.
    if (!(Test-Path -LiteralPath $recordPath)) {
      [IO.File]::Move($claimedPath, $recordPath)
    }
    return $false
  } catch {
    return $false
  }
}

function Get-LoopbackListeningProcessIds {
  param([Parameter(Mandatory = $true)][int]$Port)

  $netstat = Join-Path $env:SystemRoot "System32\netstat.exe"
  $lines = & $netstat -ano -p tcp 2>&1
  if ($LASTEXITCODE -ne 0) {
    throw "netstat failed while inspecting port $Port"
  }

  $processIds = @()
  foreach ($line in $lines) {
    $parts = @(([string]$line -split "\s+") | Where-Object { $_ })
    if ($parts.Count -lt 5 -or $parts[0] -cne "TCP" -or $parts[3] -cne "LISTENING") {
      continue
    }
    $localEndpoint = [string]$parts[1]
    $separator = $localEndpoint.LastIndexOf(":")
    if ($separator -lt 0) {
      continue
    }
    $localPort = 0
    $listenerProcessId = 0
    $localAddress = $localEndpoint.Substring(0, $separator).Trim("[", "]")
    if (
      $localAddress -notin @("127.0.0.1", "::1", "0.0.0.0", "::") -or
      ![int]::TryParse($localEndpoint.Substring($separator + 1), [ref]$localPort) -or
      $localPort -ne $Port -or
      ![int]::TryParse([string]$parts[4], [ref]$listenerProcessId)
    ) {
      continue
    }
    if ($listenerProcessId -gt 0 -and $processIds -notcontains $listenerProcessId) {
      $processIds += $listenerProcessId
    }
  }
  return @($processIds)
}

function New-OwnedCleanupReport {
  param(
    [bool]$Terminated,
    [bool]$RecordCleared,
    [string]$Message
  )

  return [pscustomobject][ordered]@{
    Terminated   = $Terminated
    RecordCleared = $RecordCleared
    Message      = $Message
  }
}

function Stop-VerifiedOwnedOrphanPortProcess {
  param(
    [Parameter(Mandatory = $true)][string]$RepoRoot,
    [Parameter(Mandatory = $true)][string]$Role,
    [Parameter(Mandatory = $true)][int]$Port
  )

  try {
    $record = Read-OwnedProcessRecord -RepoRoot $RepoRoot -Role $Role
  } catch {
    return New-OwnedCleanupReport $false $false "Port $Port was left untouched: $($_.Exception.Message)"
  }
  if ($null -eq $record) {
    return New-OwnedCleanupReport $false $false "Port $Port was left untouched: no $Role ownership record"
  }

  $process = Get-Process -Id ([int]$record.process.pid) -ErrorAction SilentlyContinue
  if ($null -eq $process) {
    $cleared = Remove-OwnedProcessRecordIfMatches -RepoRoot $RepoRoot -Role $Role -ExpectedProcess $record.process
    return New-OwnedCleanupReport $false $cleared "Recorded $Role process $($record.process.pid) is no longer running"
  }

  try {
    try {
      if (
        !(Test-OwnedProcessFingerprint -Expected $record.process -Process $process) -or
        !(Test-OwnedProcessCommandLine -Expected $record.process -ProcessId $process.Id)
      ) {
        return New-OwnedCleanupReport $false $false "Port $Port was left untouched: recorded $Role PID was reused or changed identity"
      }
    } catch {
      return New-OwnedCleanupReport $false $false "Port $Port was left untouched: $Role process identity could not be inspected"
    }

    $owner = Get-Process -Id ([int]$record.owner.pid) -ErrorAction SilentlyContinue
    if ($null -ne $owner) {
      try {
        try {
          if (Test-OwnedProcessFingerprint -Expected $record.owner -Process $owner) {
            return New-OwnedCleanupReport $false $false "Port $Port was left untouched: recorded $Role owner is still running"
          }
        } catch {
          return New-OwnedCleanupReport $false $false "Port $Port was left untouched: $Role owner identity could not be inspected"
        }
      } finally {
        $owner.Dispose()
      }
    }

    try {
      $listenerProcessIds = @(Get-LoopbackListeningProcessIds -Port $Port)
    } catch {
      return New-OwnedCleanupReport $false $false "Port $Port was left untouched: listener identity could not be inspected"
    }
    $recordedProcessIsListener = $listenerProcessIds -contains [int]$record.process.pid

    try {
      $currentRecord = Read-OwnedProcessRecord -RepoRoot $RepoRoot -Role $Role
      $process.Refresh()
      $recordStillMatches = (
        $null -ne $currentRecord -and
        (Test-OwnedFingerprintsEqual -Expected $record.process -Actual $currentRecord.process) -and
        (Test-OwnedProcessFingerprint -Expected $record.process -Process $process) -and
        (Test-OwnedProcessCommandLine -Expected $record.process -ProcessId $process.Id)
      )
    } catch {
      $recordStillMatches = $false
    }
    if (!$recordStillMatches) {
      return New-OwnedCleanupReport $false $false "Port $Port was left untouched: $Role identity changed before termination"
    }

    $process.Kill()
    if (!$process.WaitForExit(8000)) {
      return New-OwnedCleanupReport $false $false "Verified $Role process $($record.process.pid) did not exit"
    }
    $cleared = Remove-OwnedProcessRecordIfMatches -RepoRoot $RepoRoot -Role $Role -ExpectedProcess $record.process
    $remainingListeners = @(Get-LoopbackListeningProcessIds -Port $Port)
    if ($remainingListeners.Count -gt 0) {
      return New-OwnedCleanupReport $true $cleared "Stopped verified $Role process $($record.process.pid), but port $Port remains occupied"
    }
    $listenerDetail = if ($recordedProcessIsListener) { " on port $Port" } else { " before it acquired port $Port" }
    return New-OwnedCleanupReport $true $cleared "Stopped verified owned orphan $Role process $($record.process.pid)$listenerDetail"
  } catch {
    return New-OwnedCleanupReport $false $false "Port $Port was left untouched: verified $Role termination failed ($($_.Exception.Message))"
  } finally {
    $process.Dispose()
  }
}
