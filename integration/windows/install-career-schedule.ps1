$root = 'C:\Users\slang\OneDrive\Desktop\_Active\jobhunt'
$python = (Get-Command python).Source
$action = New-ScheduledTaskAction -Execute $python -Argument "-m jobhunt.worker" -WorkingDirectory $root
$trigger1 = New-ScheduledTaskTrigger -Daily -At 8:00am
$trigger2 = New-ScheduledTaskTrigger -Daily -At 1:00pm
$trigger3 = New-ScheduledTaskTrigger -Daily -At 6:00pm
$trigger4 = New-ScheduledTaskTrigger -AtLogOn
Register-ScheduledTask -TaskName 'Rhobear Career Agent Morning' -Action $action -Trigger $trigger1 -RunLevel Highest -Force
Register-ScheduledTask -TaskName 'Rhobear Career Agent Midday' -Action $action -Trigger $trigger2 -RunLevel Highest -Force
Register-ScheduledTask -TaskName 'Rhobear Career Agent Evening' -Action $action -Trigger $trigger3 -RunLevel Highest -Force
Register-ScheduledTask -TaskName 'Rhobear Career Agent Catchup' -Action $action -Trigger $trigger4 -RunLevel Highest -Force
