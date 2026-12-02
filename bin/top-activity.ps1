$activityDump = & adb shell -n dumpsys activity activities
if ($LASTEXITCODE -ne 0) { exit 1 }

foreach ($field in @('ResumedActivity', 'topResumedActivity', 'mResumedActivity')) {
    $pattern = '^ *' + $field + ' *[:=] *ActivityRecord\{\S+ +u\d+ +([\w.]+/[\w.$]+)(?=[\s}])'
    $candidates = @(
        foreach ($line in $activityDump) {
            if ($line -cmatch $pattern) { $Matches[1] }
        }
    )
    $components = @($candidates | Sort-Object -CaseSensitive -Unique)
    if ($components.Count -eq 1) {
        $components
        exit 0
    }
    if ($components.Count -gt 1) { exit 1 }
}
exit 1
