param(
  [int]$VitePort = 5173
)

$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new()

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
. (Join-Path $PSScriptRoot "process_ownership.ps1")

& (Join-Path $PSScriptRoot "stop.ps1")

$report = $null
for ($attempt = 0; $attempt -lt 20; $attempt += 1) {
  $report = Stop-VerifiedOwnedOrphanPortProcess -RepoRoot $RepoRoot -Role "vite" -Port $VitePort
  $listeners = @(Get-LoopbackListeningProcessIds -Port $VitePort)
  if ($listeners.Count -eq 0 -or $report.Terminated) {
    break
  }
  Start-Sleep -Milliseconds 250
}

$remainingListeners = @(Get-LoopbackListeningProcessIds -Port $VitePort)
$viteRecordPath = Get-OwnedProcessRecordPath -RepoRoot $RepoRoot -Role "vite"
if ($remainingListeners.Count -gt 0) {
  Write-Warning "Vite port $VitePort remains occupied and was left untouched. $($report.Message)"
} elseif (Test-Path -LiteralPath $viteRecordPath) {
  Write-Warning "Vite has no listener, but its process or ownership record remains. $($report.Message)"
} elseif ($null -ne $report -and ($report.Terminated -or $report.RecordCleared)) {
  Write-Host $report.Message
}

Write-Host "Tracked ArchiveSystem desktop services were stopped; untracked dev processes were not modified."
