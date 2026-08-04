[CmdletBinding()]
param()

$ErrorActionPreference = "Continue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path.TrimEnd('\')
$rootPattern = [regex]::Escape($Root)
$processes = @(Get-CimInstance Win32_Process -ErrorAction SilentlyContinue)
$roots = @($processes | Where-Object {
    $_.CommandLine -and
    $_.CommandLine -match $rootPattern -and
    $_.CommandLine -match 'start-ai-memory\.bat|run-(backend|desktop|electron)-\d+\.cmd|uvicorn app\.main:app|npm.*run dev|desktop\\node_modules.*vite|electron'
})

$targets = @{}
function Add-Descendants {
    param([int]$ParentId)
    foreach ($process in @($processes | Where-Object { $_.ParentProcessId -eq $ParentId })) {
        if (-not $targets.ContainsKey([int]$process.ProcessId)) {
            $targets[[int]$process.ProcessId] = $process
            Add-Descendants -ParentId ([int]$process.ProcessId)
        }
    }
}

function Add-RelatedAncestors {
    param([int]$ChildId)
    $child = $processes | Where-Object { $_.ProcessId -eq $ChildId } | Select-Object -First 1
    while ($child -and $child.ParentProcessId) {
        $parent = $processes | Where-Object { $_.ProcessId -eq $child.ParentProcessId } | Select-Object -First 1
        if (-not $parent -or -not $parent.CommandLine) { break }
        if ($parent.CommandLine -notmatch 'start-ai-memory\.bat|run-(backend|desktop|electron)-\d+\.cmd|uvicorn app\.main:app|npm.*run dev|desktop\\node_modules.*vite|electron|VITE_BACKEND_ORIGIN') { break }
        if (-not $targets.ContainsKey([int]$parent.ProcessId)) {
            $targets[[int]$parent.ProcessId] = $parent
        }
        $child = $parent
    }
}

foreach ($rootProcess in $roots) {
    $targets[[int]$rootProcess.ProcessId] = $rootProcess
    Add-Descendants -ParentId ([int]$rootProcess.ProcessId)
    Add-RelatedAncestors -ChildId ([int]$rootProcess.ProcessId)
}

if ($targets.Count -eq 0) {
    Write-Host "No ALL-ai-in launcher processes found."
    exit 0
}

$remaining = @($targets.Keys)
while ($remaining.Count -gt 0) {
    $leaf = @($remaining | Where-Object {
        $id = [int]$_
        -not ($remaining | Where-Object {
            $candidate = $targets[[int]$_]
            $candidate.ParentProcessId -eq $id
        })
    })
    if ($leaf.Count -eq 0) { $leaf = @($remaining) }
    foreach ($id in $leaf) {
        Stop-Process -Id ([int]$id) -Force -ErrorAction SilentlyContinue
        Write-Host "Stopped process $id"
        $remaining = @($remaining | Where-Object { [int]$_ -ne [int]$id })
    }
}

$statePath = Join-Path $Root ".playwright-cli\active-instance.json"
if (Test-Path -LiteralPath $statePath) {
    Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue
}
Write-Host "ALL-ai-in processes stopped. Database files were not deleted."
