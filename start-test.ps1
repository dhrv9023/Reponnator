# Starts everything needed to try CodeAutopsy x Repponator locally with the real Ollama model.
#
#   .\start-test.ps1                 the folder in CODEAUTOPSY_TEST_DATA if that is set, else your real data folder
#   .\start-test.ps1 -RealData       always use your real data folder (analyse any public GitHub repo from the home page)
#   .\start-test.ps1 -DataRoot D:\x  use any folder you choose as the data folder (created if missing)
#   .\start-test.ps1 -Model qwen2.5:3b  another installed Ollama model
#   .\start-test.ps1 -Stop           stop what this script started (anything listening on ports 8000 and 5173)
#
# Backend and frontend each open in their own window; close the window (or Ctrl+C in it) to stop that one.

param(
    [switch]$RealData,
    [string]$DataRoot = "",
    [switch]$Stop,
    [switch]$Force,
    [string]$Model = "phi4-mini",
    [int]$BackendPort = 8000,
    [int]$FrontendPort = 5173
)

$ErrorActionPreference = "Stop"
$root    = $PSScriptRoot
$backend = Join-Path $root "codeautopsy"
$web     = Join-Path $root "codeautopsy-web"
$python  = Join-Path $backend "venv\Scripts\python.exe"
$ollama  = Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe"
$scratch = $env:CODEAUTOPSY_TEST_DATA

function Stop-Port($port) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | ForEach-Object {
        $p = Get-Process -Id $_.OwningProcess -ErrorAction SilentlyContinue
        if ($p) { Write-Host "Stopping $($p.ProcessName) (pid $($p.Id)) on port $port"; Stop-Process -Id $p.Id -Force }
    }
}

function Get-RunningJobs {
    try {
        $j = Invoke-RestMethod "http://localhost:$BackendPort/api/jobs" -TimeoutSec 3
        $list = if ($j.jobs) { $j.jobs } else { $j }
        @($list | Where-Object { $_.status -in @("running", "queued") })
    } catch { @() }
}
if ($Stop) {
    $busy = Get-RunningJobs
    if ($busy.Count -gt 0 -and -not $Force) {
        Write-Warning ("{0} analysis job(s) are still running ({1}). Stopping now would kill them and you would have to restart them. Wait for them to finish, or run .\start-test.ps1 -Stop -Force." -f $busy.Count, (($busy | ForEach-Object { "$($_.phase) $($_.repo_key)" }) -join ", "))
        return
    }
    Stop-Port $BackendPort; Stop-Port $FrontendPort; return
}

# --- checks ------------------------------------------------------------------------------------------------------------
if (-not (Test-Path $python)) { throw "Python venv not found: $python" }
if (-not (Test-Path $ollama)) { $found = Get-Command ollama -ErrorAction SilentlyContinue; if ($found) { $ollama = $found.Source } else { throw "Ollama not found. Install it from https://ollama.com" } }
foreach ($port in $BackendPort, $FrontendPort) {
    if (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) { throw "Port $port is already in use. Run .\start-test.ps1 -Stop first." }
}

# --- Ollama --------------------------------------------------------------------------------------------------------------
function Test-Ollama { try { Invoke-RestMethod "http://localhost:11434/api/tags" -TimeoutSec 3 } catch { $null } }
$tags = Test-Ollama
if (-not $tags) {
    Write-Host "Starting Ollama server..."
    Start-Process -FilePath $ollama -ArgumentList "serve" -WindowStyle Minimized
    for ($i = 0; $i -lt 30 -and -not $tags; $i++) { Start-Sleep -Seconds 1; $tags = Test-Ollama }
}
if (-not $tags) { throw "Ollama does not answer on http://localhost:11434" }
if (-not ($tags.models | Where-Object { $_.name -in $Model, "${Model}:latest" })) {
    $have = ($tags.models | ForEach-Object { $_.name }) -join ", "
    throw "Model '$Model' is not installed (installed: $have). Install it yourself with:  ollama pull $Model"
}
Write-Host "Ollama OK, model $Model is installed."

# --- data folder ---------------------------------------------------------------------------------------------------------
if ($DataRoot) {
    $dataRoot = $DataRoot
    New-Item -ItemType Directory -Force $dataRoot | Out-Null
    Write-Host "Data: $dataRoot"
} elseif (-not $RealData -and $scratch -and (Test-Path (Join-Path $scratch "repos"))) {
    $dataRoot = $scratch
    Write-Host "Data: test repositories in $dataRoot (your real data is not touched)"
} else {
    $dataRoot = $null
    Write-Host "Data: your real data folder (analyse a repository from the home page; the first question can take a while)"
}

# --- frontend dependencies -----------------------------------------------------------------------------------------------
if (-not (Test-Path (Join-Path $web "node_modules"))) { Write-Host "Installing frontend packages (first run)..."; Push-Location $web; npm install; Pop-Location }

# --- backend window ------------------------------------------------------------------------------------------------------
$dataLine = if ($dataRoot) { "`$env:CODEAUTOPSY_DATA_ROOT = '$dataRoot'; " } else { "" }
$backendCmd = "`$host.UI.RawUI.WindowTitle = 'CodeAutopsy backend'; cd '$backend'; $dataLine`$env:LLM_PROVIDER = 'ollama'; `$env:OLLAMA_MODEL = '$Model'; & '$python' -m uvicorn api.main:app --port $BackendPort"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $backendCmd

# --- frontend window -----------------------------------------------------------------------------------------------------
$webCmd = "`$host.UI.RawUI.WindowTitle = 'CodeAutopsy frontend'; cd '$web'; npx vite --port $FrontendPort"
Start-Process powershell -ArgumentList "-NoExit", "-Command", $webCmd

# --- wait until both answer ----------------------------------------------------------------------------------------------
function Wait-Url($name, $url, $seconds) {
    $t = [Diagnostics.Stopwatch]::StartNew()
    while ($t.Elapsed.TotalSeconds -lt $seconds) {
        try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 3 | Out-Null; Write-Host ("  {0} answers after {1:N0} s" -f $name, $t.Elapsed.TotalSeconds); return $true } catch { Start-Sleep -Seconds 2 }
    }
    Write-Warning "$name did not answer within $seconds s. Look at its window for the error."
    $false
}
Write-Host "Waiting for the servers (the backend can take a minute or two to load its models)..."
$ok1 = Wait-Url "Backend" "http://localhost:$BackendPort/api/health" 300
$ok2 = Wait-Url "Frontend" "http://localhost:$FrontendPort/" 120
if (-not ($ok1 -and $ok2)) { return }

Write-Host ""
Write-Host "Ready."
Write-Host "  App:      http://localhost:$FrontendPort"
Write-Host "  Backend:  http://localhost:$BackendPort/api/health"
Write-Host "  Stop:     .\start-test.ps1 -Stop"
Start-Process "http://localhost:$FrontendPort"
