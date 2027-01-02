# After a failed step: the first errors of its log as annotations. Reading a job's log takes a GitHub sign-in, reading its
# annotations does not. The logs are work\<name>.log in the order of the steps: errors.ps1 <name>...
$pattern = '\b(error|fatal)( \w+)*:|FAILED:|CMake Error|refus|does not apply|differs|moved$|CalledProcessError|Traceback|is missing|not found|FAIL: |ERROR: '
$found = @()
$last = $null
foreach ($log in $args) {
  $file = "work\$log.log"
  if (-not (Test-Path -LiteralPath $file)) { continue }
  $last = $log
  $found += @(Get-Content -LiteralPath $file | Select-String -Pattern $pattern | Select-Object -First 8 | ForEach-Object { "${log}: $_" })
}
if ($last) { $found += @(Get-Content -LiteralPath "work\$last.log" -Tail 6 | ForEach-Object { "end of ${last}: $_" }) }
foreach ($line in $found) { Write-Host ('::error::' + $line.Replace('%', '%25').Replace("`r", '%0D').Replace("`n", '%0A')) }
exit 0
