# ติดตั้ง Scheduled Task "DurianScraper": ดึงข้อมูลทุเรียนทุก 6 ชม. (00:05 06:05 12:05 18:05) รันด้วย SYSTEM
# รอบที่พลาดเพราะเครื่องปิด จะรันทันทีที่เปิดเครื่อง (StartWhenAvailable)
# รัน:  powershell -ExecutionPolicy Bypass -File install_task.ps1   (ต้องเป็น Administrator)
# ลบ:   Unregister-ScheduledTask -TaskName DurianScraper -Confirm:$false
$dir = $PSScriptRoot
$cmd = Join-Path $dir 'run_update.cmd'
$a = New-ScheduledTaskAction -Execute 'cmd.exe' -Argument "/c `"$cmd`"" -WorkingDirectory $dir
$tr = New-ScheduledTaskTrigger -Once -At ((Get-Date).Date.AddMinutes(5)) -RepetitionInterval (New-TimeSpan -Hours 6)
$p = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$s = New-ScheduledTaskSettingsSet -ExecutionTimeLimit (New-TimeSpan -Minutes 30) -MultipleInstances IgnoreNew `
    -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable
Register-ScheduledTask -TaskName 'DurianScraper' -Action $a -Trigger $tr -Principal $p -Settings $s -Force `
    -Description 'durian (__durian_project_30_11): fetch xiaoju365 durian-daily + fx + build data/ ทุก 6 ชม.' | Out-Null
Start-ScheduledTask -TaskName 'DurianScraper'
Start-Sleep 20
Get-ScheduledTask -TaskName 'DurianScraper' | Get-ScheduledTaskInfo | Select-Object LastRunTime, LastTaskResult, NextRunTime
Get-Content (Join-Path $dir 'logs_update.txt') -Encoding UTF8 -Tail 12
