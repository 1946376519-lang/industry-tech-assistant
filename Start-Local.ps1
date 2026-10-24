param(
    [switch]$CheckOnly,
    [switch]$LibraryOnly,
    [ValidateRange(5, 600)][int]$ReadyTimeoutSeconds = 180
)

# Local startup only: no installation, downloads, model generation or autostart registration.
Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$script:LocalProjectRoot = $PSScriptRoot
$script:LocalReadyTimeout = $ReadyTimeoutSeconds
Add-Type -AssemblyName System.Net.Http

function Get-LocalJson($Uri) {
    $handler = [System.Net.Http.HttpClientHandler]::new()
    $handler.UseProxy = $false
    $client = [System.Net.Http.HttpClient]::new($handler)
    $client.Timeout = [TimeSpan]::FromSeconds(2)
    try {
        $response = $client.GetAsync($Uri).GetAwaiter().GetResult()
        if (-not $response.IsSuccessStatusCode) { return $null }
        return $response.Content.ReadAsStringAsync().GetAwaiter().GetResult() | ConvertFrom-Json
    } catch { return $null }
    finally { $client.Dispose() }
}

function Test-LocalBge($Health) {
    try {
        return ($null -ne $Health -and $Health.status -eq 'ready' -and
            $Health.model -eq 'BAAI/bge-reranker-v2-m3' -and
            $Health.revision -eq '953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e')
    } catch { return $false }
}

function Test-LocalWeb($Health) {
    try { return ($null -ne $Health -and $Health.status -eq 'ok') }
    catch { return $false }
}

function Wait-LocalHealth($Uri, [switch]$Bge) {
    $deadline = [DateTime]::UtcNow.AddSeconds($script:LocalReadyTimeout)
    do {
        $health = Get-LocalJson $Uri
        $ready = if ($Bge) { Test-LocalBge $health } else { Test-LocalWeb $health }
        if ($ready) { return }
        Start-Sleep -Milliseconds 300
    } while ([DateTime]::UtcNow -lt $deadline)
    throw "Local service is not ready: $Uri. Check outputs/local-services/*.log; no model API request was made."
}

function Get-LocalState($Started = @()) {
    return [pscustomobject][ordered]@{
        web_url = 'http://127.0.0.1:8000/'
        bge_url = 'http://127.0.0.1:8765'
        web_ready = (Test-LocalWeb (Get-LocalJson 'http://127.0.0.1:8000/healthz'))
        bge_ready = (Test-LocalBge (Get-LocalJson 'http://127.0.0.1:8765/healthz'))
        app_bge_ready = (Test-LocalBge (Get-LocalJson 'http://127.0.0.1:8000/api/retrieval-status'))
        ready = $false
        started_services = @($Started)
    }
}

function Start-LocalServices([switch]$CheckOnly) {
    if ($CheckOnly) {
        $state = Get-LocalState
        $state.ready = $state.web_ready -and $state.bge_ready -and $state.app_bge_ready
        return $state
    }
    $root = $script:LocalProjectRoot
    $output = Join-Path $root 'outputs/local-services'
    [void](New-Item -ItemType Directory -Force -Path $output)
    # An OS-released file handle prevents concurrent launchers; a leftover file is harmless.
    $lock = [System.IO.File]::Open((Join-Path $output 'startup.lock'),
        [System.IO.FileMode]::OpenOrCreate, [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
    $started = @()
    try {
        $bge = Get-LocalJson 'http://127.0.0.1:8765/healthz'
        if (-not (Test-LocalBge $bge)) {
            if ($null -eq $bge) {
                $python = Join-Path $root 'outputs/bge-probe/.venv/Scripts/python.exe'
                $assets = Join-Path $root 'outputs/bge-probe/model'
                if (-not (Test-Path -LiteralPath $python -PathType Leaf) -or
                    -not (Test-Path -LiteralPath $assets -PathType Container)) {
                    throw 'Verified local BGE runtime/assets are missing. This launcher does not install or download them.'
                }
                $oldModelPath = [Environment]::GetEnvironmentVariable('BGE_MODEL_PATH', 'Process')
                try {
                    $env:BGE_MODEL_PATH = $assets
                    $process = Start-Process -FilePath $python -ArgumentList @('-m', 'bge_service.main') -WorkingDirectory $root -WindowStyle Hidden `
                        -RedirectStandardOutput (Join-Path $output 'bge.stdout.log') -RedirectStandardError (Join-Path $output 'bge.stderr.log') -PassThru
                    $process.Id | Set-Content -LiteralPath (Join-Path $output 'bge.pid')
                    $started += 'bge'
                } finally { [Environment]::SetEnvironmentVariable('BGE_MODEL_PATH', $oldModelPath, 'Process') }
            }
            Wait-LocalHealth 'http://127.0.0.1:8765/healthz' -Bge
        }
        # Never call the workbench ready just because the web port responds.
        if (-not (Test-LocalWeb (Get-LocalJson 'http://127.0.0.1:8000/healthz'))) {
            $python = Join-Path $root '.venv/Scripts/python.exe'
            if (-not (Test-Path -LiteralPath $python -PathType Leaf)) { throw 'Local application Python runtime is missing.' }
            $process = Start-Process -FilePath $python -ArgumentList @('-m', 'uvicorn', 'app.main:create_app', '--factory', '--host', '127.0.0.1', '--port', '8000') `
                -WorkingDirectory $root -WindowStyle Hidden -RedirectStandardOutput (Join-Path $output 'app.stdout.log') -RedirectStandardError (Join-Path $output 'app.stderr.log') -PassThru
            $process.Id | Set-Content -LiteralPath (Join-Path $output 'app.pid')
            $started += 'web'
            Wait-LocalHealth 'http://127.0.0.1:8000/healthz'
        }
        $state = Get-LocalState $started
        $state.ready = $state.web_ready -and $state.bge_ready -and $state.app_bge_ready
        if (-not $state.ready) { throw 'Web/BGE adapter check failed. Check RERANKER_BASE_URL and local service logs; no model API request was made.' }
        return $state
    } finally { $lock.Dispose() }
}

if (-not $LibraryOnly) {
    $result = Start-LocalServices -CheckOnly:$CheckOnly
    $result | ConvertTo-Json -Depth 4
    if (-not $result.ready) { exit 1 }
}
