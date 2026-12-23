param(
  [int]$BackendPort = 8001,
  [int]$QdrantPort = 6333
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$RunDir = Join-Path $RepoRoot "archive_data\run"

function Test-SameExecutable([string]$Expected, [string]$Actual) {
  if (!$Expected -or !$Actual) {
    return $false
  }
  return [string]::Equals(
    [IO.Path]::GetFullPath($Expected),
    [IO.Path]::GetFullPath($Actual),
    [StringComparison]::OrdinalIgnoreCase
  )
}

function Stop-FromOwnershipRecord([string]$Role) {
  $recordPath = Join-Path $RunDir "$Role.pid"
  if (!(Test-Path -LiteralPath $recordPath)) {
    Write-Host "${Role}: no ownership record; nothing was stopped."
    return
  }

  try {
    $record = Get-Content -LiteralPath $recordPath -Raw -Encoding UTF8 | ConvertFrom-Json
  } catch {
    Write-Warning "${Role}: invalid or legacy PID record; process was left untouched ($($_.Exception.Message))."
    return
  }

  try {
    $recordVersion = [int]$record.version
    $recordRole = [string]$record.role
    $processId = [int]$record.process.pid
    $recordExecutable = [string]$record.process.executable
    $recordCreationTime = [UInt64]$record.process.creation_time_100ns
    if ($recordVersion -ne 1 -or $recordRole -cne $Role -or $processId -le 0 -or
      !$recordExecutable -or $recordCreationTime -eq 0) {
      throw "required ownership fields are missing or invalid"
    }
    # Resolve now so malformed paths fail before any process handle is opened.
    $recordExecutable = [IO.Path]::GetFullPath($recordExecutable)
  } catch {
    Write-Warning "${Role}: invalid ownership fingerprint; process and record were left untouched ($($_.Exception.Message))."
    return
  }

  $process = $null
  try {
    $process = Get-Process -Id $processId -ErrorAction Stop
  } catch {
    Write-Warning "${Role}: recorded process $processId could not be opened; process and record were left untouched."
    return
  }

  try {
    try {
      $actualExecutable = [string]$process.Path
      $actualCreationTime = [UInt64]$process.StartTime.ToFileTimeUtc()
      $sameExecutable = Test-SameExecutable $recordExecutable $actualExecutable
    } catch {
      Write-Warning "${Role}: process $processId identity could not be inspected; process was left untouched."
      return
    }

    if (!$sameExecutable -or $actualCreationTime -ne $recordCreationTime) {
      Write-Warning "${Role}: PID $processId was reused or its identity changed; process was left untouched."
      return
    }

    if ($Role -ceq "desktop") {
      try {
        if ($process.CloseMainWindow()) {
          Write-Host "desktop: requested graceful window shutdown for verified process $processId."
          if ($process.WaitForExit(40000)) {
            Remove-Item -LiteralPath $recordPath -Force -ErrorAction SilentlyContinue
            Write-Host "desktop: verified process $processId completed graceful shutdown."
            return
          }
          Write-Warning "desktop: graceful shutdown timed out; falling back to the verified process handle."
        }
      } catch {
        Write-Warning "desktop: graceful shutdown request failed; falling back to the verified process handle ($($_.Exception.Message))."
      }
    }

    # Kill through the inspected Process object/handle, not by looking the numeric PID up again.
    $process.Kill()
    if (!$process.WaitForExit(8000)) {
      Write-Warning "${Role}: verified owned process $processId did not exit; ownership record was retained."
      return
    }
    Remove-Item -LiteralPath $recordPath -Force
    Write-Host "${Role}: stopped verified owned process $processId."
  } catch {
    Write-Warning "${Role}: failed to stop verified owned process $processId; ownership record was retained ($($_.Exception.Message))."
  } finally {
    if ($null -ne $process) {
      $process.Dispose()
    }
  }
}

function Test-LoopbackPort([int]$Port) {
  $client = [Net.Sockets.TcpClient]::new()
  try {
    $pending = $client.BeginConnect("127.0.0.1", $Port, $null, $null)
    if (!$pending.AsyncWaitHandle.WaitOne(250)) {
      return $false
    }
    $client.EndConnect($pending)
    return $true
  } catch {
    return $false
  } finally {
    $client.Dispose()
  }
}

# Stopping the desktop first closes its Windows job object, which also cleans up its
# assigned children. Child records are checked afterward for crash/fallback cleanup.
Stop-FromOwnershipRecord "desktop"
Stop-FromOwnershipRecord "backend"
Stop-FromOwnershipRecord "qdrant"
Remove-Item -LiteralPath (Join-Path $RunDir "desktop.heartbeat") -Force -ErrorAction SilentlyContinue

foreach ($service in @(
    @{ Name = "backend"; Port = $BackendPort },
    @{ Name = "qdrant"; Port = $QdrantPort }
  )) {
  if (Test-LoopbackPort ([int]$service.Port)) {
    Write-Warning "$($service.Name) port $($service.Port) is still occupied by an unverified process; it was left untouched."
  }
}

Write-Host "ArchiveSystem verified owned processes have been stopped; untracked listeners were not modified."
