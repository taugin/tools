param(
    [Parameter(Mandatory = $true)]
    [string] $PackageName
)

function Get-AppLabel {
    $aapt2Path = Join-Path $PSScriptRoot 'aapt2.exe'
    if (!(Test-Path -LiteralPath $aapt2Path -PathType Leaf)) { return 'Unknown' }

    $apkPaths = @(
        foreach ($line in (& $adbPath shell pm path $PackageName 2>$null)) {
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

$adbPath = (Get-Command adb.exe -CommandType Application -ErrorAction Stop).Source
$processPattern = '^\s*\S+\s+(\d+)\s+.*\s' + [regex]::Escape($PackageName) + '\s*$'
$logcat = $null
$activePid = ''
$reportedPid = $null
$headerEnabled = $false
$escape = [char]27

try {
    if (![Console]::IsOutputRedirected -and $env:TERM -ne 'dumb') {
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
        $appLabel = Get-AppLabel
        [Console]::Write("${escape}[2J${escape}[2;r${escape}[2;1H")
    }

    while ($true) {
        $appPid = ''
        foreach ($line in (& $adbPath shell ps -A)) {
            if ($line -cmatch $processPattern) {
                $appPid = $Matches[1]
                break
            }
        }

        if ($appPid -ne $activePid) {
            if ($logcat) {
                if (!$logcat.HasExited) { Stop-Process -InputObject $logcat -ErrorAction SilentlyContinue }
                $logcat.Dispose()
                $logcat = $null
            }
            $activePid = $appPid
        }

        if ($appPid -ne $reportedPid) {
            if ($headerEnabled) {
                $displayPid = if ($appPid) { $appPid } else { 'waiting' }
                [Console]::Write("${escape}7${escape}[1;1H${escape}[38;5;252;48;5;236m${escape}[2K${escape}[?7lPID: $displayPid | App: $appLabel | Package: $PackageName${escape}[0m${escape}[?7h${escape}8")
            } elseif (!$appPid) {
                Write-Host "[Logging...] Waiting for [$PackageName] to start..."
            }
            $reportedPid = $appPid
        }

        if ($appPid -and (!$logcat -or $logcat.HasExited)) {
            if ($logcat) { $logcat.Dispose() }
            Write-Host "[Logging...] Log start: [$PackageName] PID [$appPid]"
            $logcat = Start-Process -FilePath $adbPath -ArgumentList @('logcat', "--pid=$appPid") -NoNewWindow -PassThru
        }

        Start-Sleep -Seconds 1
    }
} finally {
    if ($logcat) {
        if (!$logcat.HasExited) { Stop-Process -InputObject $logcat -ErrorAction SilentlyContinue }
        $logcat.Dispose()
    }
    if ($headerEnabled) {
        [Console]::Write("${escape}[r${escape}[?7h`r`n")
        [void][DumpLog.ConsoleMode]::SetConsoleMode($outputHandle, $originalMode)
    }
}
