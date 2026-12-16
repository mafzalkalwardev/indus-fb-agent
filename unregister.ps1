$ErrorActionPreference = 'Stop'
$task = Get-ScheduledTask -TaskName 'Indus Outreach' -ErrorAction SilentlyContinue
if ($task) {
    Stop-ScheduledTask -InputObject $task
    Unregister-ScheduledTask -InputObject $task -Confirm:$false
}
