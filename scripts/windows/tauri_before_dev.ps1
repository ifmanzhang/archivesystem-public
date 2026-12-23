param(
  [int]$VitePort = 5173
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$FrontendRoot = Join-Path $RepoRoot "frontend"
$DevUrl = "http://127.0.0.1:$VitePort"
. (Join-Path $PSScriptRoot "process_ownership.ps1")

function Get-ViteIndexHtml {
  try {
    $response = Invoke-WebRequest -Uri $DevUrl -UseBasicParsing -TimeoutSec 2
    if ($response.StatusCode -ge 200 -and $response.StatusCode -lt 500) {
      return [string]$response.Content
    }
    return $null
  } catch {
    return $null
  }
}

function Test-ArchiveSystemVite {
  param([string]$Html)
  return $Html -match "<title>ArchiveSystem</title>" -and $Html -match "/src/main.tsx"
}

function Wait-ForOwnedArchiveSystemVite {
  param(
    [Parameter(Mandatory = $true)][Diagnostics.Process]$Process,
    [int]$TimeoutSeconds = 30
  )

  $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
  while ([DateTime]::UtcNow -lt $deadline) {
    $Process.Refresh()
    if ($Process.HasExited) {
      throw "Vite exited before $DevUrl became ready (exit code $($Process.ExitCode))."
    }
    $listenerProcessIds = @(Get-LoopbackListeningProcessIds -Port $VitePort)
    if ($listenerProcessIds -contains $Process.Id) {
      $html = Get-ViteIndexHtml
      if ($html -and (Test-ArchiveSystemVite -Html $html)) {
        return
      }
    }
    Start-Sleep -Milliseconds 200
  }
  throw "Timed out waiting for the verified Vite process $($Process.Id) at $DevUrl."
}

$cleanup = Stop-VerifiedOwnedOrphanPortProcess -RepoRoot $RepoRoot -Role "vite" -Port $VitePort
$existingListeners = @(Get-LoopbackListeningProcessIds -Port $VitePort)
if ($existingListeners.Count -gt 0) {
  $html = Get-ViteIndexHtml
  $serverKind = if ($html -and (Test-ArchiveSystemVite -Html $html)) { "ArchiveSystem Vite" } else { "another service" }
  throw "Port $VitePort is already serving $serverKind and was not reused. $($cleanup.Message)"
}

$recordPath = Get-OwnedProcessRecordPath -RepoRoot $RepoRoot -Role "vite"
if (Test-Path -LiteralPath $recordPath) {
  throw "A Vite ownership record remains after safe cleanup: $recordPath. $($cleanup.Message)"
}

$nodeCommand = Get-Command node -ErrorAction Stop
$viteEntry = Join-Path $FrontendRoot "node_modules\vite\bin\vite.js"
if (!(Test-Path -LiteralPath $viteEntry)) {
  throw "Vite entrypoint was not found: $viteEntry"
}

$viteProcess = Start-Process `
  -FilePath $nodeCommand.Source `
  -ArgumentList @("`"$viteEntry`"", "--host", "127.0.0.1", "--port", "$VitePort", "--strictPort") `
  -WorkingDirectory $FrontendRoot `
  -NoNewWindow `
  -PassThru
$ownedRecord = $null
try {
  $ownedRecord = Write-OwnedProcessRecord `
    -RepoRoot $RepoRoot `
    -Role "vite" `
    -ProcessId $viteProcess.Id `
    -OwnerProcessId $PID
  Wait-ForOwnedArchiveSystemVite -Process $viteProcess
  Write-Host "Verified ArchiveSystem Vite process $($viteProcess.Id) is ready at $DevUrl."
  $viteProcess.WaitForExit()
  exit $viteProcess.ExitCode
} finally {
  if (!$viteProcess.HasExited) {
    try {
      $viteProcess.Kill()
      $viteProcess.WaitForExit(8000) | Out-Null
    } catch {
      Write-Warning "Failed to stop the Vite child through its verified launch handle ($($_.Exception.Message))."
    }
  }
  if ($null -ne $ownedRecord) {
    Remove-OwnedProcessRecordIfMatches `
      -RepoRoot $RepoRoot `
      -Role "vite" `
      -ExpectedProcess $ownedRecord.process | Out-Null
  }
  $viteProcess.Dispose()
}
