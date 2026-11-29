# Starts only the private engine and local backend. PostgreSQL must already run.
[CmdletBinding()]
param([ValidateRange(1024, 65535)][int]$EnginePort = 8091, [switch]$ConfigureMail)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
$python = Join-Path $repo '.venv-engine/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $python)) { throw 'Create the pinned .venv-engine environment using code/docs/ENGINE_SERVICE.md first.' }
foreach ($port in @(8080, $EnginePort)) {
    if (Get-NetTCPConnection -State Listen -LocalPort $port -ErrorAction SilentlyContinue) {
        throw "Port $port is occupied. Stop only the existing project process before starting this helper."
    }
}
$names = @('ENGINE_SERVICE_TOKEN', 'ENGINE_BASE_URL', 'ENGINE_ENABLED', 'ENGINE_PORT')
$previous = @{}
foreach ($name in $names) { $previous[$name] = [Environment]::GetEnvironmentVariable($name, 'Process') }
$engine = $null
try {
    if ([string]::IsNullOrWhiteSpace($env:ENGINE_SERVICE_TOKEN)) {
        $bytes = New-Object byte[] 32
        $random = [Security.Cryptography.RandomNumberGenerator]::Create()
        try { $random.GetBytes($bytes) } finally { $random.Dispose() }
        $env:ENGINE_SERVICE_TOKEN = [Convert]::ToBase64String($bytes)
        [Array]::Clear($bytes, 0, $bytes.Length)
    }
    if ($env:ENGINE_SERVICE_TOKEN -notmatch '^[\x21-\x7E]{32,4096}$') { throw 'Engine service credential must be 32–4096 non-whitespace ASCII characters.' }
    $env:ENGINE_ENABLED = 'true'
    $env:ENGINE_BASE_URL = "http://127.0.0.1:$EnginePort"
    $env:ENGINE_PORT = [string]$EnginePort
    $logs = Join-Path $PSScriptRoot '.local'
    New-Item -ItemType Directory -Path $logs -Force | Out-Null
    $reference = [Guid]::NewGuid().ToString('N')
    $engineScript = Join-Path $repo 'code/engine_service.py'
    $engine = Start-Process -FilePath $python -ArgumentList ('"' + $engineScript + '"') -WorkingDirectory $repo -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logs "engine-$reference.stdout.log") -RedirectStandardError (Join-Path $logs "engine-$reference.stderr.log")
    $deadline = [DateTime]::UtcNow.AddSeconds(20)
    while ($true) {
        if ($engine.HasExited) { throw 'Private engine exited during startup. Inspect its local log without sharing credentials.' }
        try {
            $health = Invoke-RestMethod "$env:ENGINE_BASE_URL/health" -TimeoutSec 1
            if ($health.status -eq 'UP') { break }
        } catch { }
        if ([DateTime]::UtcNow -ge $deadline) { throw 'Private engine readiness deadline exceeded.' }
        Start-Sleep -Milliseconds 200
    }
    Write-Host "Private engine ready on loopback port $EnginePort (PID $($engine.Id)); credential remains environment-only."
    # This helper preserves the existing encrypted Gmail/Google settings and auth flow.
    & (Join-Path $PSScriptRoot 'start-local.ps1') -ConfigureMail:$ConfigureMail
} finally {
    if ($null -ne $engine -and -not $engine.HasExited) {
        # Allow the engine's bounded worker/cleanup to finish after backend exit.
        Start-Sleep -Seconds 2
        # Windows venv launchers can have a separate interpreter child. Stop only
        # the tree rooted at the process this helper created, including workers.
        & taskkill.exe /PID $engine.Id /T /F 2>$null | Out-Null
    }
    foreach ($name in $names) { [Environment]::SetEnvironmentVariable($name, $previous[$name], 'Process') }
}
