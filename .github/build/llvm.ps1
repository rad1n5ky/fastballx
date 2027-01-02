# LLVM 22.1.3 into $env:FBX_LLVM, as in Kyty's own release workflow
$ErrorActionPreference = 'Stop'
$installer = Join-Path $env:RUNNER_TEMP 'LLVM-22.1.3-win64.exe'
$address = 'https://github.com/llvm/llvm-project/releases/download/llvmorg-22.1.3/LLVM-22.1.3-win64.exe'
Invoke-WebRequest -Uri $address -OutFile $installer -MaximumRetryCount 4 -RetryIntervalSec 5
$process = Start-Process -FilePath $installer -ArgumentList '/S', "/D=$env:FBX_LLVM" -Wait -PassThru
if ($process.ExitCode -ne 0) { throw "the LLVM installer ended with $($process.ExitCode)" }
foreach ($tool in 'clang-cl.exe', 'lld-link.exe', 'llvm-lib.exe') {
  if (-not (Test-Path -LiteralPath "$env:FBX_LLVM\bin\$tool")) { throw "$tool is missing" }
}
& "$env:FBX_LLVM\bin\clang-cl.exe" --version
