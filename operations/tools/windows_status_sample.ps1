# Read-only local Windows status snapshot. No writes, network requests or SMS.
# Run only on an authorized Windows device after checking the remote tool quota.
# Use an external command deadline (e.g. 60 seconds); do not repeat an ambiguous run.
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][ValidateNotNullOrEmpty()][string]$ExpectedHost
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0

function KstNow {
    return [DateTimeOffset]::UtcNow.ToOffset([TimeSpan]::FromHours(9)).ToString('o')
}
$hostName = [Environment]::MachineName
if ($hostName -ine $ExpectedHost) {
    [pscustomobject]@{ status='host_mismatch'; measured=$false; kst=KstNow } |
        ConvertTo-Json -Depth 4 -Compress
    exit 2
}

$issues = New-Object 'System.Collections.Generic.List[string]'
$watch = [Diagnostics.Stopwatch]::StartNew()
$start = KstNow
$logical = $null
try {
    $logical = [int](Get-CimInstance -ClassName Win32_ComputerSystem -OperationTimeoutSec 8).NumberOfLogicalProcessors
    if ($logical -le 0) { throw 'invalid logical CPU count' }
} catch { $logical = $null; $issues.Add('logical_cpu_count_unavailable') }

function ReadCpu {
    $items = @(Get-CimInstance -ClassName Win32_PerfRawData_PerfOS_Processor -Filter "Name='_Total'" -OperationTimeoutSec 8)
    if ($items.Count -ne 1) { throw 'total CPU counter unavailable' }
    return [pscustomobject]@{
        n=[decimal]$items[0].PercentProcessorTime
        t=[decimal]$items[0].Timestamp_Sys100NS
        kst=KstNow
    }
}

function ReadProcesses {
    $begin = $watch.Elapsed.TotalSeconds
    $rows = @{}
    $names = New-Object 'System.Collections.Generic.List[string]'
    $visible = New-Object 'System.Collections.Generic.List[string]'
    $unavailable = 0
    foreach ($p in @(Get-Process -ErrorAction Stop)) {
        try {
            $name = [string]$p.ProcessName
            if ($name) { $names.Add($name) }
        } catch { continue }
        try {
            if ($p.MainWindowHandle -ne [IntPtr]::Zero) { $visible.Add($name) }
        } catch { }
        if ($p.Id -eq 0) { continue } # Idle is not a workload.
        try {
            $cpuTime = $p.TotalProcessorTime
            $started = $p.StartTime
            if ($null -eq $cpuTime -or $null -eq $started) { throw 'unavailable process data' }
            $rows[[string]$p.Id] = [pscustomobject]@{
                name=$name; started=$started.ToUniversalTime().Ticks
                seconds=[double]$cpuTime.TotalSeconds
            }
        } catch { $unavailable++ }
    }
    $end = $watch.Elapsed.TotalSeconds
    return [pscustomobject]@{
        rows=$rows; midpoint=($begin+$end)/2; kst=KstNow
        names=@($names | Sort-Object -Unique)
        visible=@($visible | Sort-Object -Unique)
        inaccessible=$unavailable
    }
}

$c1=$null; $c2=$null; $p1=$null; $p2=$null
try { $c1=ReadCpu } catch { $issues.Add('total_cpu_first_sample_unavailable') }
try { $p1=ReadProcesses } catch { $issues.Add('process_first_sample_unavailable') }
Start-Sleep -Seconds 3
try { $c2=ReadCpu } catch { $issues.Add('total_cpu_second_sample_unavailable') }
try { $p2=ReadProcesses } catch { $issues.Add('process_second_sample_unavailable') }

$total=$null
$cpuInterval=$null
if ($null -ne $c1 -and $null -ne $c2) {
    $dn=$c2.n-$c1.n; $dt=$c2.t-$c1.t
    if ($dt -gt 0 -and $dn -ge 0 -and $dn -le $dt) {
        $total=[math]::Round([double](100*(1-$dn/$dt)),1)
        $cpuInterval=[math]::Round([double]($dt/10000000),3)
    } else { $issues.Add('total_cpu_invalid_counter_delta') }
}

$top=@(); $matched=0; $unmatched=0; $invalid=0; $procInterval=$null
if ($null -ne $p1 -and $null -ne $p2 -and $null -ne $logical) {
    $procInterval=$p2.midpoint-$p1.midpoint
    if ($procInterval -gt 0) {
        $cpuRows = foreach ($pidKey in $p2.rows.Keys) {
            $new=$p2.rows[$pidKey]
            if (-not $p1.rows.ContainsKey($pidKey)) { $unmatched++; continue }
            $old=$p1.rows[$pidKey]
            if ($new.started -ne $old.started -or $new.name -ne $old.name) { $unmatched++; continue }
            $percent=100*($new.seconds-$old.seconds)/($procInterval*$logical)
            if ($percent -lt 0 -or $percent -gt 100) { $invalid++; continue }
            $matched++
            [pscustomobject]@{ name=$new.name; cpu_percent=[math]::Round($percent,2) }
        }
        $top=@($cpuRows | Sort-Object cpu_percent -Descending | Select-Object -First 10)
        $procInterval=[math]::Round($procInterval,3)
        if ($matched -eq 0) { $issues.Add('no_valid_process_cpu_samples') }
    } else { $issues.Add('process_invalid_elapsed_interval'); $procInterval=$null }
}

# Names only: do not read command lines, task actions, arguments, window titles or paths.
$relatedPattern='(?i)bid|procurement|desktop.?commander|tailscale|ssh|python|node|onedrive|backup|sync|remote|chrome|edge|firefox|defend|update'
$runningServiceCount=$null; $services=@()
try {
    $running=@(Get-Service | Where-Object { $_.Status -eq 'Running' })
    $runningServiceCount=$running.Count
    $services=@($running | Where-Object { $_.Name -match $relatedPattern -or $_.DisplayName -match $relatedPattern } |
        Select-Object -ExpandProperty Name | Sort-Object -Unique)
} catch { $issues.Add('running_services_unavailable') }
$runningTaskCount=$null; $tasks=@()
try {
    $runningTasks=@(Get-ScheduledTask -ErrorAction Stop | Where-Object { $_.State -eq 'Running' })
    $runningTaskCount=$runningTasks.Count
    $tasks=@($runningTasks | Where-Object { $_.TaskName -match $relatedPattern } |
        Select-Object -ExpandProperty TaskName | Sort-Object -Unique)
} catch { $issues.Add('running_tasks_unavailable') }

$complete = $null -ne $total -and $matched -gt 0 -and $null -ne $p2 -and
    $null -ne $runningServiceCount -and $null -ne $runningTaskCount
[pscustomobject]@{
    status=$(if ($complete) {'sampled'} else {'partial'})
    host=$hostName
    started_kst=$start; completed_kst=KstNow
    cpu_sample_start_kst=$(if ($null -ne $c1) {$c1.kst} else {$null})
    cpu_sample_end_kst=$(if ($null -ne $c2) {$c2.kst} else {$null})
    cpu_percent=$total; cpu_sample_seconds=$cpuInterval; logical_cpus=$logical
    process_sample_end_kst=$(if ($null -ne $p2) {$p2.kst} else {$null})
    process_sample_seconds=$procInterval; process_samples_matched=$matched
    process_samples_unmatched_or_reused=$unmatched; process_samples_invalid=$invalid
    process_first_inaccessible=$(if ($null -ne $p1) {$p1.inaccessible} else {$null})
    process_second_inaccessible=$(if ($null -ne $p2) {$p2.inaccessible} else {$null})
    top_processes=$top
    running_process_names=$(if ($null -ne $p2) {@($p2.names)} else {$null})
    visible_window_process_names=$(if ($null -ne $p2) {@($p2.visible)} else {$null})
    running_service_count=$runningServiceCount; related_running_service_names=$services
    running_scheduled_task_count=$runningTaskCount; related_running_task_names=$tasks
    issues=@($issues.ToArray())
} | ConvertTo-Json -Depth 6 -Compress
