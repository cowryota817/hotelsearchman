param(
    [string]$Hotel = "下呂温泉 小川屋",
    [string]$City = "下呂",
    [string]$WindowStart = "2026-09-13",
    [string]$WindowEnd = "2026-09-18",
    [int]$Nights = 2,
    [string]$Time = "09:00",
    [string]$TaskName = "HotelSearchman-PriceMonitor"
)

$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
$monitor = Join-Path $repoRoot "scripts\monitor_date_window.py"

if (-not (Test-Path $python)) {
    throw "Python virtual environment not found: $python"
}

$arguments = @(
    "`"$monitor`"",
    "--hotel", "`"$Hotel`"",
    "--city", "`"$City`"",
    "--window-start", $WindowStart,
    "--window-end", $WindowEnd,
    "--nights", $Nights
) -join " "

$action = New-ScheduledTaskAction `
    -Execute $python `
    -Argument $arguments `
    -WorkingDirectory $repoRoot
$trigger = New-ScheduledTaskTrigger -Daily -At $Time
$settings = New-ScheduledTaskSettingsSet -StartWhenAvailable

Register-ScheduledTask `
    -TaskName $TaskName `
    -Action $action `
    -Trigger $trigger `
    -Settings $settings `
    -Description "Monitor hotel prices with hotelsearchman" `
    -Force

Write-Host "Registered task: $TaskName (daily at $Time)"
