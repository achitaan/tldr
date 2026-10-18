[CmdletBinding()]
param([string]$Python = '', [string]$ConfigurationFile = '', [switch]$CheckOnly)
. (Join-Path $PSScriptRoot 'common.ps1')
if ($Python) { $PythonExe = (Resolve-Path -LiteralPath $Python).Path }
if (-not (Test-Path -LiteralPath $PythonExe)) { throw 'Run setup.ps1 -WithRenderer here, or pass -Python with an existing TLDR virtual environment.' }
$liveData = Join-Path $ProjectRoot 'artifacts\live-data'
if (-not (Test-Path -LiteralPath (Join-Path $liveData 'study.sqlite3'))) { throw 'Prepare the isolated database with prepare_live_workspace.py first.' }
$viteEntry = Join-Path $FrontendRoot 'node_modules\vite\bin\vite.js'
if (-not (Test-Path -LiteralPath $viteEntry)) { throw 'Run npm ci in frontend/tldr-frontend first.' }
if ($CheckOnly) { Write-Host "Ready: $PythonExe; isolated data: $liveData; ports: 8766/5174"; return }
$occupied = Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -in @(8766,5174) }
if ($occupied) { throw 'Port 8766 or 5174 is already in use. Stop the existing isolated instance before starting another.' }
$previousData = $env:TLDR_DATA_DIR
$previousPort = $env:TLDR_BACKEND_PORT
# Configuration may be shared with the original checkout; data and ports cannot.
Import-LocalConfiguration -Path $ConfigurationFile
$env:TLDR_DATA_DIR = $liveData
$env:TLDR_BACKEND_PORT = '8766'
$logDirectory = Join-Path $ProjectRoot 'artifacts\live-logs'
New-Item -ItemType Directory -Force -Path $logDirectory | Out-Null
$processes = @()
try {
    Push-Location $BackendRoot
    try { & $PythonExe manage.py migrate --noinput; Assert-ExitCode 'Copied database migration' } finally { Pop-Location }
    $processes += Start-Process -FilePath $PythonExe -ArgumentList @('manage.py','runserver','127.0.0.1:8766','--noreload') -WorkingDirectory $BackendRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDirectory 'api.log') -RedirectStandardError (Join-Path $logDirectory 'api-error.log')
    $processes += Start-Process -FilePath $PythonExe -ArgumentList @('manage.py','study_worker') -WorkingDirectory $BackendRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDirectory 'worker.log') -RedirectStandardError (Join-Path $logDirectory 'worker-error.log')
    $nodeExe = (Get-Command node.exe).Source
    $processes += Start-Process -FilePath $nodeExe -ArgumentList @(('"' + $viteEntry + '"'),'--host','127.0.0.1','--port','5174','--strictPort') -WorkingDirectory $FrontendRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logDirectory 'web.log') -RedirectStandardError (Join-Path $logDirectory 'web-error.log')
    Write-Host 'Live study: http://127.0.0.1:5174/?reader=1&course=8. Ctrl+C stops only these processes.'
    while ($true) {
        foreach ($child in $processes) { if ($child.HasExited) { throw "An isolated TLDR process exited. See $logDirectory." } }
        Start-Sleep -Seconds 1
    }
} finally {
    foreach ($child in $processes) { if (-not $child.HasExited) { & taskkill.exe /PID $child.Id /T /F 2>$null | Out-Null } }
    $env:TLDR_DATA_DIR = $previousData
    $env:TLDR_BACKEND_PORT = $previousPort
}
