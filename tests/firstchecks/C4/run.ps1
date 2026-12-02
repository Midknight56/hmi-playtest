$ErrorActionPreference = 'Stop'
$ollama = "$env:LOCALAPPDATA\Programs\Ollama\ollama.exe"
$probeFolder = Join-Path $env:TEMP 'hmi-c4'
New-Item -ItemType Directory -Force -Path $probeFolder | Out-Null
$env:OLLAMA_HOST = '127.0.0.1:11435'
$env:OLLAMA_MODELS = Join-Path $probeFolder 'models'
$env:OLLAMA_NO_CLOUD = '1'
$base = 'http://127.0.0.1:11435'
$model = 'huggingface.co/Qwen/Qwen3-VL-2B-Instruct-GGUF:Q4_K_M'

function Wait-ForGpu {
    do {
        $busy = $false
        foreach ($sample in 1..3) {
            $reading = nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits
            if ($LASTEXITCODE -ne 0 -or $reading -notmatch '^\s*\d+,\s*\d+,\s*\d+\s*$') {
                throw "GPU reading failed: $reading"
            }
            Write-Host "GPU sample (percent, used MiB, total MiB): $reading"
            $busy = $busy -or ([int]($reading -split ',')[0] -gt 40)
            Start-Sleep -Seconds 1
        }
        if ($busy) { Start-Sleep -Seconds 15 }
    } while ($busy)
}

if (Get-NetTCPConnection -LocalPort 11435 -State Listen -ErrorAction SilentlyContinue) {
    throw 'Port 11435 is already in use.'
}
Wait-ForGpu
$server = Start-Process -FilePath $ollama -ArgumentList 'serve' -WindowStyle Hidden -PassThru `
    -RedirectStandardOutput (Join-Path $probeFolder 'server.out.log') `
    -RedirectStandardError (Join-Path $probeFolder 'server.err.log')
try {
    $ready = $null
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        $server.Refresh()
        if ($server.HasExited) { throw "Server exited: $($server.ExitCode)" }
        try { $ready = Invoke-RestMethod -Uri "$base/api/version" -TimeoutSec 2 }
        catch { Start-Sleep -Milliseconds 500 }
        if ($ready) { break }
    }
    if (-not $ready) { throw 'Server did not become ready.' }
    "Runtime version: $($ready.version)"
    $pullBody = @{ model = $model; stream = $false } | ConvertTo-Json -Compress
    $pull = Invoke-RestMethod -Method Post -Uri "$base/api/pull" -ContentType 'application/json' `
        -Body $pullBody -TimeoutSec 600
    "Pull status: $($pull.status)"
    $tag = (Invoke-RestMethod -Uri "$base/api/tags").models | Where-Object name -eq $model
    if ($pull.status -ne 'success' -or -not $tag) { throw 'Model download did not finish.' }
    $tag | Select-Object name, size, digest | ConvertTo-Json -Compress
    Wait-ForGpu
    python -B (Join-Path $PSScriptRoot 'ask.py') --model $model
    if ($LASTEXITCODE -ne 0) { throw "Probe exited: $LASTEXITCODE" }
    & $ollama ps
}
finally {
    $server.Refresh()
    if (-not $server.HasExited) {
        taskkill.exe /PID $server.Id /T /F
    }
    for ($attempt = 0; $attempt -lt 20; $attempt++) {
        $listener = Get-NetTCPConnection -LocalPort 11435 -State Listen -ErrorAction SilentlyContinue
        if (-not $listener) { break }
        Start-Sleep -Milliseconds 250
    }
    if ($listener) {
        throw 'Probe server still listening.'
    }
    'Probe server stopped. Port 11435 has no listener.'
}
