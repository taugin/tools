param(
    [string] $PackageName,
    [switch] $FollowTop
)

function Get-AppLabel {
    $aapt2Path = Join-Path $PSScriptRoot 'aapt2.exe'
    if (!(Test-Path -LiteralPath $aapt2Path -PathType Leaf)) { return 'Unknown' }

    $apkPaths = @(
        foreach ($line in (& $adbPath shell -n pm path $PackageName 2>$null)) {
            if ($line.StartsWith('package:')) { $line.Substring(8).Trim() }
        }
    )
    if (!$apkPaths.Count) { return 'Unknown' }
    $apkPath = $apkPaths | Where-Object { $_.EndsWith('/base.apk') } | Select-Object -First 1
    if (!$apkPath) { $apkPath = $apkPaths[0] }

    $tempApk = Join-Path ([IO.Path]::GetTempPath()) ("dumplog-{0}.apk" -f [guid]::NewGuid())
    try {
        & $adbPath pull $apkPath $tempApk 2>$null | Out-Null
        if ($LASTEXITCODE -ne 0) { return 'Unknown' }
        $encoding = [Console]::OutputEncoding
        try {
            [Console]::OutputEncoding = [Text.Encoding]::UTF8
            foreach ($line in (& $aapt2Path dump badging $tempApk 2>$null)) {
                if ($line -cmatch "^application-label:'(.+)'$") {
                    return ($Matches[1] -replace '[\x00-\x1f\x7f]', '')
                }
            }
        } finally {
            [Console]::OutputEncoding = $encoding
        }
    } catch {
        return 'Unknown'
    } finally {
        Remove-Item -LiteralPath $tempApk -ErrorAction SilentlyContinue
    }
    return 'Unknown'
}

function Write-DumpLogHeader {
    $displayPid = if ($activePid) { $activePid } else { 'waiting' }
    $displayPackage = if ($PackageName) { $PackageName } else { 'waiting for foreground' }
    [Console]::Write("${escape}7${escape}[1;1H${escape}[38;5;252;48;5;236m${escape}[2K${escape}[?7lPID: $displayPid | App: $appLabel | Package: $displayPackage${escape}[0m${escape}[?7h${escape}8")
}

function Write-FilterRow {
    $visibleFilter = $filter
    $available = $terminalColumns - 8
    if ($available -le 0) {
        $visibleFilter = ''
    } elseif ($filter.Length -gt $available -and $available -gt 3) {
        $visibleFilter = '...' + $filter.Substring($filter.Length - ($available - 3))
    }
    [Console]::Write("${escape}7${escape}[${terminalRows};1H${escape}[38;5;252;48;5;236m${escape}[2K${escape}[?7lFilter: $visibleFilter${escape}[0m${escape}[?7h${escape}8")
}

function Reset-DumpLogLayout {
    [Console]::Write("${escape}[2;$($terminalRows - 1)r${escape}[$($terminalRows - 1);1H")
    Write-DumpLogHeader
    Write-FilterRow
}

if (!$PackageName -and !$FollowTop) {
    throw 'Specify a package name or use -FollowTop.'
}

$appLabels = @{}
$appLabel = 'Unknown'
$topActivityScript = Join-Path $PSScriptRoot 'top-activity.ps1'
$adbPath = (Get-Command adb.exe -CommandType Application -ErrorAction Stop).Source
$logcat = $null
$activePid = ''
$reportedPid = $null
$headerEnabled = $false
$escape = [char]27
$filter = ''
$terminalRows = 0
$logLine = $null
$nextPoll = 0
$clock = [Diagnostics.Stopwatch]::StartNew()

try {
    if (![Console]::IsOutputRedirected -and ![Console]::IsInputRedirected -and
        $env:TERM -ne 'dumb' -and [Console]::WindowHeight -ge 4) {
        try {
            Add-Type -Namespace DumpLog -Name ConsoleMode -MemberDefinition @"
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern System.IntPtr GetStdHandle(int handle);
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern bool GetConsoleMode(System.IntPtr handle, out uint mode);
[System.Runtime.InteropServices.DllImport("kernel32.dll")]
public static extern bool SetConsoleMode(System.IntPtr handle, uint mode);
"@
            $outputHandle = [DumpLog.ConsoleMode]::GetStdHandle(-11)
            [uint32] $originalMode = 0
            if ([DumpLog.ConsoleMode]::GetConsoleMode($outputHandle, [ref]$originalMode)) {
                $headerEnabled = [DumpLog.ConsoleMode]::SetConsoleMode($outputHandle, ($originalMode -bor 5))
            }
        } catch {
            $headerEnabled = $false
        }
    }
    if ($headerEnabled) {
        if ($PackageName) { $appLabel = Get-AppLabel }
        $terminalRows = [Console]::WindowHeight
        $terminalColumns = [Console]::WindowWidth
        [Console]::Write("${escape}[2J")
        Reset-DumpLogLayout
    }

    while ($true) {
        if ($clock.ElapsedMilliseconds -ge $nextPoll) {
            $nextPoll = $clock.ElapsedMilliseconds + 1000
            if ($headerEnabled) {
                $rows = [Console]::WindowHeight
                $columns = [Console]::WindowWidth
                if ($rows -ge 4 -and $rows -ne $terminalRows) {
                    if ($rows -gt $terminalRows) {
                        [Console]::Write("${escape}[${terminalRows};1H${escape}[2K")
                    }
                    $terminalRows = $rows
                    $terminalColumns = $columns
                    Reset-DumpLogLayout
                } elseif ($rows -ge 4 -and $columns -ne $terminalColumns) {
                    $terminalColumns = $columns
                    Write-DumpLogHeader
                    Write-FilterRow
                }
            }

            $packageChanged = $false
            if ($FollowTop) {
                $component = & $topActivityScript 2>$null
                if ($LASTEXITCODE -eq 0 -and $component) {
                    $topPackage = ($component -split '/', 2)[0]
                    if ($topPackage -cne $PackageName) {
                        $PackageName = $topPackage
                        $packageChanged = $true
                        $reportedPid = $null
                    }
                }
            }

            $appPid = ''
            if ($PackageName) {
                $processPattern = '^\s*\S+\s+(\d+)\s+.*\s' + [regex]::Escape($PackageName) + '\s*$'
                foreach ($line in (& $adbPath shell -n ps -A)) {
                    if ($line -cmatch $processPattern) {
                        $appPid = $Matches[1]
                        break
                    }
                }
            }

            if ($packageChanged -or $appPid -ne $activePid -or ($logcat -and $logcat.HasExited)) {
                if ($logcat) {
                    if (!$logcat.HasExited) { Stop-Process -InputObject $logcat -ErrorAction SilentlyContinue }
                    $logcat.Dispose()
                    $logcat = $null
                    $logLine = $null
                }
                $activePid = $appPid
            }

            if ($packageChanged -and $headerEnabled) {
                if (!$appLabels.ContainsKey($PackageName)) { $appLabels[$PackageName] = Get-AppLabel }
                $appLabel = $appLabels[$PackageName]
            }

            if ($appPid -ne $reportedPid) {
                if ($headerEnabled) {
                    Write-DumpLogHeader
                } elseif (!$appPid) {
                    if ($PackageName) {
                        Write-Host "[Logging...] Waiting for [$PackageName] to start..."
                    } else {
                        Write-Host '[Logging...] Waiting for a foreground app...'
                    }
                }
                $reportedPid = $appPid
            }

            if ($appPid -and !$logcat) {
                Write-Host "[Logging...] Log start: [$PackageName] PID [$appPid]"
                if ($headerEnabled) {
                    $startInfo = New-Object Diagnostics.ProcessStartInfo
                    $startInfo.FileName = $adbPath
                    $startInfo.Arguments = "logcat --pid=$appPid"
                    $startInfo.UseShellExecute = $false
                    $startInfo.RedirectStandardInput = $true
                    $startInfo.RedirectStandardOutput = $true
                    $startInfo.StandardOutputEncoding = [Text.Encoding]::UTF8
                    $logcat = [Diagnostics.Process]::Start($startInfo)
                    $logcat.StandardInput.Close()
                    $logLine = $logcat.StandardOutput.ReadLineAsync()
                } else {
                    $logcat = Start-Process -FilePath $adbPath -ArgumentList @('logcat', "--pid=$appPid") -NoNewWindow -PassThru
                }
            }
        }

        if ($headerEnabled) {
            $previousFilter = $filter
            while ([Console]::KeyAvailable) {
                $key = [Console]::ReadKey($true)
                if ($key.Key -eq 'Backspace' -and $filter.Length) {
                    $filter = $filter.Substring(0, $filter.Length - 1)
                } elseif ($key.Key -eq 'U' -and ($key.Modifiers -band [ConsoleModifiers]::Control)) {
                    $filter = ''
                } elseif (![char]::IsControl($key.KeyChar)) {
                    $filter += $key.KeyChar
                }
            }
            if ($filter -cne $previousFilter) { Write-FilterRow }

            for ($count = 0; $count -lt 128 -and $logLine -and $logLine.IsCompleted; $count++) {
                if ($logLine.IsFaulted -or $logLine.IsCanceled -or $null -eq $logLine.Result) {
                    $logLine = $null
                    break
                }
                $line = $logLine.Result
                if (!$filter -or $line.IndexOf($filter, [StringComparison]::OrdinalIgnoreCase) -ge 0) {
                    [Console]::WriteLine($line)
                }
                $logLine = $logcat.StandardOutput.ReadLineAsync()
            }
            Start-Sleep -Milliseconds 30
        } else {
            Start-Sleep -Seconds 1
        }
    }
} finally {
    if ($logcat) {
        if (!$logcat.HasExited) { Stop-Process -InputObject $logcat -ErrorAction SilentlyContinue }
        $logcat.Dispose()
    }
    if ($headerEnabled) {
        [Console]::Write("${escape}[r${escape}[?7h${escape}[${terminalRows};1H${escape}[2K")
        [void][DumpLog.ConsoleMode]::SetConsoleMode($outputHandle, $originalMode)
    }
}
