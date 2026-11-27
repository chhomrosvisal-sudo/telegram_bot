$ErrorActionPreference = 'Stop'
$projectDirectory = $PSScriptRoot
$pythonExecutable = Join-Path $projectDirectory '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $pythonExecutable)) {
    throw 'Python virtual environment was not found. Install the project dependencies first.'
}
$taskName = 'Telegram Video Bot'
$currentUser = [System.Security.Principal.WindowsIdentity]::GetCurrent().Name
$action = New-ScheduledTaskAction -Execute $pythonExecutable -Argument '-u Video_bot.py' -WorkingDirectory $projectDirectory
$trigger = New-ScheduledTaskTrigger -AtLogOn -User $currentUser
$principal = New-ScheduledTaskPrincipal -UserId $currentUser -LogonType Interactive -RunLevel Limited
$settings = New-ScheduledTaskSettingsSet -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName $taskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Description 'Start the Telegram video bot when this user logs in and restart after failure.' -Force | Out-Null
$task = Get-ScheduledTask -TaskName $taskName
Write-Output "Installed: $($task.TaskName) ($($task.State)). It will start at your next Windows login."
Write-Output 'To run now, close any manually started bot, then run: Start-ScheduledTask -TaskName "Telegram Video Bot"'
