[CmdletBinding()]
param(
    [string]$WebMode = ""
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path.TrimEnd('\')
$DesktopRoot = Join-Path $Root "desktop"
Set-Location -LiteralPath $Root

$RuntimeDir = Join-Path $Root ".playwright-cli"
$StatePath = Join-Path $RuntimeDir "active-instance.json"
$BackendStart = 8077
$BackendEnd = 8176
$DesktopStart = 8078
$DesktopEnd = 8177
$WebHost = if ($WebMode -ieq "tailscale") { "0.0.0.0" } else { "127.0.0.1" }
$TailscaleIp = $null
if ($WebMode -ieq "tailscale") {
    if (-not (Get-Command tailscale -ErrorAction SilentlyContinue)) {
        throw "Tailscale CLI was not found or returned no IPv4 address."
    }
    $TailscaleIp = (& tailscale ip -4 | Select-Object -First 1)
    if ($LASTEXITCODE -ne 0 -or [string]::IsNullOrWhiteSpace($TailscaleIp)) {
        throw "Tailscale CLI was not found or returned no IPv4 address."
    }
}

New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null

function Get-State {
    if (-not (Test-Path -LiteralPath $StatePath)) { return $null }
    try {
        return Get-Content -LiteralPath $StatePath -Raw | ConvertFrom-Json
    } catch {
        return $null
    }
}

function Test-Backend {
    param([int]$Port)
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:$Port/api/health" -TimeoutSec 2
        return ($health.status -eq "ok" -and -not [string]::IsNullOrWhiteSpace([string]$health.database))
    } catch {
        return $false
    }
}

function Test-Desktop {
    param([int]$Port)
    try {
        $response = Invoke-WebRequest -Uri "http://127.0.0.1:$Port/" -UseBasicParsing -TimeoutSec 2
        return ($response.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function Test-FreePort {
    param([int]$Port)
    $listener = New-Object -TypeName System.Net.Sockets.TcpListener -ArgumentList ([System.Net.IPAddress]::Loopback, $Port)
    try {
        $listener.Start()
        return $true
    } catch {
        return $false
    } finally {
        $listener.Stop()
    }
}

function Find-FreePort {
    param(
        [int]$Start,
        [int]$End,
        [int]$Exclude = -1
    )
    for ($port = $Start; $port -le $End; $port++) {
        if ($port -ne $Exclude -and (Test-FreePort -Port $port)) { return $port }
    }
    throw "No free port between $Start and $End."
}

function Get-ListeningPorts {
    try {
        return @(Get-NetTCPConnection -State Listen -ErrorAction Stop |
            Where-Object { $_.LocalPort -ge $BackendStart -and $_.LocalPort -le $BackendEnd } |
            Select-Object -ExpandProperty LocalPort -Unique)
    } catch {
        return @()
    }
}

function Get-HealthyBackends {
    $ports = @(Get-ListeningPorts)
    if ($ports.Count -eq 0) { $ports = @($BackendStart) }
    $healthy = @()
    foreach ($port in $ports) {
        if (Test-Backend -Port ([int]$port)) { $healthy += [int]$port }
    }
    return @($healthy | Sort-Object -Unique)
}

function Write-CommandFile {
    param(
        [string]$Path,
        [string[]]$Lines
    )
    Set-Content -LiteralPath $Path -Value ($Lines -join [Environment]::NewLine) -Encoding ASCII
}

function Start-Backend {
    param(
        [int]$Port,
        [string]$CommandPath,
        [string]$LogPath
    )
    $python = Join-Path $Root ".venv\Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $python)) {
        throw "Python virtual environment was not found at $python."
    }
    Write-CommandFile -Path $CommandPath -Lines @(
        "@echo off",
        "cd /d `"$Root`"",
        ".\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port $Port > `"$LogPath`" 2>&1"
    )
    Start-Process -FilePath "cmd.exe" -ArgumentList @("/d", "/s", "/c", "call `"$CommandPath`"") -WindowStyle Hidden | Out-Null
}

function Start-Desktop {
    param(
        [int]$BackendPort,
        [int]$Port,
        [string]$CommandPath,
        [string]$LogPath
    )
    if (-not (Test-Path -LiteralPath (Join-Path $DesktopRoot "node_modules"))) {
        Push-Location $DesktopRoot
        try {
            npm install
            if ($LASTEXITCODE -ne 0) { throw "npm install failed." }
        } finally {
            Pop-Location
        }
    }
    Write-CommandFile -Path $CommandPath -Lines @(
        "@echo off",
        "cd /d `"$DesktopRoot`"",
        "set `"VITE_BACKEND_ORIGIN=http://127.0.0.1:$BackendPort`"",
        "set `"VITE_API_BASE=http://127.0.0.1:$BackendPort/api`"",
        "npm run dev -- --host $WebHost --port $Port --strictPort > `"$LogPath`" 2>&1"
    )
    Start-Process -FilePath "cmd.exe" -ArgumentList @("/d", "/s", "/c", "call `"$CommandPath`"") -WindowStyle Hidden | Out-Null
}

function Start-Electron {
    param(
        [int]$BackendPort,
        [int]$DesktopPort,
        [string]$CommandPath,
        [string]$LogPath
    )
    Write-CommandFile -Path $CommandPath -Lines @(
        "@echo off",
        "cd /d `"$DesktopRoot`"",
        "set `"VITE_BACKEND_ORIGIN=http://127.0.0.1:$BackendPort`"",
        "set `"VITE_API_BASE=http://127.0.0.1:$BackendPort/api`"",
        "set `"VITE_DEV_SERVER_URL=http://127.0.0.1:$DesktopPort`"",
        "npx --no-install electron . > `"$LogPath`" 2>&1"
    )
    Start-Process -FilePath "cmd.exe" -ArgumentList @("/d", "/s", "/c", "call `"$CommandPath`"") -WindowStyle Hidden | Out-Null
}

function Test-ElectronForPort {
    param([int]$Port)
    $marker = "run-electron-$Port.cmd"
    $processes = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*$marker*" })
    return ($processes.Count -gt 0)
}

function Test-ElectronWindow {
    $windows = @(Get-Process -Name "electron" -ErrorAction SilentlyContinue |
        Where-Object { $_.MainWindowHandle -ne 0 -and ($_.MainWindowTitle -eq "OmniSession" -or $_.Path -like "$DesktopRoot\node_modules\electron\*") })
    return ($windows.Count -gt 0)
}

function Wait-Until {
    param(
        [scriptblock]$Condition,
        [int]$Attempts = 60,
        [int]$DelayMs = 500,
        [string]$FailureMessage
    )
    for ($i = 0; $i -lt $Attempts; $i++) {
        if (& $Condition) { return }
        Start-Sleep -Milliseconds $DelayMs
    }
    throw $FailureMessage
}

$state = Get-State
$healthyBackends = @(Get-HealthyBackends)
$backendPort = $null
$stateDesktopMatches = $true
if ($WebMode -ieq "tailscale") {
    $stateDesktopMatches = $state -and ([string]$state.webHost -eq $WebHost)
}

if ($state -and $state.backendPort -and (Test-Backend -Port ([int]$state.backendPort))) {
    $backendPort = [int]$state.backendPort
} elseif ($healthyBackends.Count -gt 1) {
    $portsText = $healthyBackends -join ", "
    throw "Detected multiple healthy OmniSession backends on ports $portsText. Stop the old duplicate instances first; no new backend was started."
} elseif ($healthyBackends.Count -eq 1) {
    $backendPort = [int]$healthyBackends[0]
} elseif ($env:AIMEM_BACKEND_PORT) {
    $backendPort = [int]$env:AIMEM_BACKEND_PORT
} elseif (Test-FreePort -Port $BackendStart) {
    $backendPort = $BackendStart
} else {
    $backendPort = Find-FreePort -Start $BackendStart -End $BackendEnd
}

$backendLog = Join-Path $RuntimeDir "backend-$backendPort.log"
$backendCommand = Join-Path $RuntimeDir "run-backend-$backendPort.cmd"
if (-not (Test-Backend -Port $backendPort)) {
    Start-Backend -Port $backendPort -CommandPath $backendCommand -LogPath $backendLog
    Wait-Until -Condition { Test-Backend -Port $backendPort } -FailureMessage "Backend did not become ready. See $backendLog"
}

$desktopPort = $null
if ($stateDesktopMatches -and $state -and $state.desktopPort -and (Test-Desktop -Port ([int]$state.desktopPort))) {
    $desktopPort = [int]$state.desktopPort
} elseif ($stateDesktopMatches -and $env:AIMEM_DESKTOP_PORT -and (Test-Desktop -Port ([int]$env:AIMEM_DESKTOP_PORT))) {
    $desktopPort = [int]$env:AIMEM_DESKTOP_PORT
} elseif ($stateDesktopMatches -and (Test-Desktop -Port $DesktopStart)) {
    $desktopPort = $DesktopStart
} elseif (Test-FreePort -Port $DesktopStart) {
    $desktopPort = $DesktopStart
} else {
    $desktopPort = Find-FreePort -Start $DesktopStart -End $DesktopEnd -Exclude $backendPort
}

$desktopLog = Join-Path $RuntimeDir "desktop-$desktopPort.log"
$desktopCommand = Join-Path $RuntimeDir "run-desktop-$desktopPort.cmd"
if (-not (Test-Desktop -Port $desktopPort)) {
    Start-Desktop -BackendPort $backendPort -Port $desktopPort -CommandPath $desktopCommand -LogPath $desktopLog
    Wait-Until -Condition { Test-Desktop -Port $desktopPort } -FailureMessage "Desktop dev server did not become ready. See $desktopLog"
}

$electronLog = Join-Path $RuntimeDir "electron-$desktopPort.log"
$electronCommand = Join-Path $RuntimeDir "run-electron-$desktopPort.cmd"
if (-not ((Test-ElectronForPort -Port $desktopPort) -or (Test-ElectronWindow))) {
    Start-Electron -BackendPort $backendPort -DesktopPort $desktopPort -CommandPath $electronCommand -LogPath $electronLog
    Start-Sleep -Milliseconds 750
}

$newState = [ordered]@{
    version = 1
    backendPort = $backendPort
    desktopPort = $desktopPort
    webHost = $WebHost
    backendUrl = "http://127.0.0.1:$backendPort/api"
    desktopUrl = "http://127.0.0.1:$desktopPort"
    updatedAt = [DateTime]::UtcNow.ToString("o")
}
$newState | ConvertTo-Json | Set-Content -LiteralPath $StatePath -Encoding UTF8

Write-Host "AI Conversation Memory is running."
Write-Host "Backend: http://127.0.0.1:$backendPort/api"
Write-Host "Desktop: http://127.0.0.1:$desktopPort"
if ($WebMode -ieq "tailscale") {
    Write-Host "Tailscale direct access: http://$TailscaleIp`:$desktopPort"
}
Write-Host "Logs: $RuntimeDir"
