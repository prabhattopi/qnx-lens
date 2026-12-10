<#
.SYNOPSIS
  Build the QNX 8.0 workload + minimal IFS image, boot in Docker QEMU,
  capture .kev kernel traces, and decode them with traceprinter.
#>
param(
    [string]$QnxSdpDir = "$env:USERPROFILE\qnx800",
    [int]$TimeoutSeconds = 120
)

$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$TargetDir = Join-Path $RepoRoot "qnx-target"
$BinDir = Join-Path $TargetDir "bin"
$BuildDir = Join-Path $TargetDir "build"
$TracesDir = Join-Path $RepoRoot "sample-traces"
$SdpEnvBat = Join-Path $QnxSdpDir "qnxsdp-env.bat"

if (-not (Test-Path $SdpEnvBat)) {
    throw "QNX SDP 8.0 not found at $QnxSdpDir. Pass -QnxSdpDir <path>."
}

New-Item -ItemType Directory -Force -Path $BinDir, $TracesDir | Out-Null

Write-Host "[1/5] Compiling QNX 8.0 target binaries and minimal IFS image..." -ForegroundColor Cyan
$BuildBat = Join-Path $TargetDir "scripts\build_qnx.bat"
& cmd.exe /c "`"$BuildBat`" `"$QnxSdpDir`" `"$TargetDir`""
if ($LASTEXITCODE -ne 0) { throw "QNX build failed with exit code $LASTEXITCODE" }

$IfsFile = Join-Path $BuildDir "ifs-x86_64.bin"
$IfsSizeMB = [math]::Round((Get-Item $IfsFile).Length / 1MB, 2)
Write-Host "      Built ifs-x86_64.bin ($IfsSizeMB MB)" -ForegroundColor Green

Write-Host "[2/5] Ensuring Docker QEMU runner image (qnx-lens-qemu)..." -ForegroundColor Cyan
docker build -t qnx-lens-qemu -f (Join-Path $TargetDir "Dockerfile.qemu") $TargetDir
if ($LASTEXITCODE -ne 0) { throw "Docker build failed" }

$Ser1Log = Join-Path $BuildDir "ser1_console.log"
$Ser2Log = Join-Path $BuildDir "ser2_trace.log"
Remove-Item -Force -ErrorAction SilentlyContinue $Ser1Log, $Ser2Log

Write-Host "[3/5] Booting QNX 8.0 in headless QEMU (timeout ${TimeoutSeconds}s)..." -ForegroundColor Cyan
$ContainerName = "qnx-lens-runner-" + [guid]::NewGuid().ToString("N").Substring(0, 8)
$DockerArgs = @(
    "run", "--rm", "--name", $ContainerName,
    "-v", "${BuildDir}:/work",
    "qnx-lens-qemu",
    "-machine", "pc",
    "-cpu", "max",
    "-smp", "2",
    "-m", "512M",
    "-display", "none",
    "-monitor", "none",
    "-object", "rng-random,filename=/dev/urandom,id=rng0",
    "-device", "virtio-rng-pci,rng=rng0",
    "-kernel", "/work/ifs-x86_64.bin",
    "-serial", "file:/work/ser1_console.log",
    "-serial", "file:/work/ser2_trace.log"
)

$Proc = Start-Process -FilePath "docker" -ArgumentList $DockerArgs -NoNewWindow -PassThru
$Deadline = (Get-Date).AddSeconds($TimeoutSeconds)
$Completed = $false
$LastLen = 0

while ((Get-Date) -lt $Deadline) {
    Start-Sleep -Seconds 2
    if (Test-Path $Ser1Log) {
        $ConsoleText = Get-Content $Ser1Log -Raw -ErrorAction SilentlyContinue
        if ($ConsoleText -and $ConsoleText.Length -gt $LastLen) {
            $Delta = $ConsoleText.Substring($LastLen)
            Write-Host $Delta -NoNewline
            $LastLen = $ConsoleText.Length
        }
        if ($ConsoleText -match "===QNX_LENS_DONE===") {
            $Completed = $true
            break
        }
    }
    if ($Proc.HasExited) { break }
}

docker rm -f $ContainerName 2>$null | Out-Null
if (Test-Path $Ser1Log) {
    Write-Host "`n--- QNX 8.0 Serial Console Output ---" -ForegroundColor Yellow
    Get-Content $Ser1Log
    Write-Host "-------------------------------------`n" -ForegroundColor Yellow
}

if (-not $Completed) {
    throw "QEMU did not finish within ${TimeoutSeconds}s. Check ser1_console.log above."
}

Write-Host "[4/5] Extracting captured .kev traces from COM2..." -ForegroundColor Cyan
python (Join-Path $RepoRoot "scripts\extract_ser2.py") $Ser2Log $TracesDir
if ($LASTEXITCODE -ne 0) { throw "Failed to extract traces from ser2_trace.log" }

Write-Host "[5/5] Decoding .kev traces using QNX SDP 8.0 traceprinter..." -ForegroundColor Cyan
$DecodeBat = Join-Path $TargetDir "scripts\decode_traces.bat"
& cmd.exe /c "`"$DecodeBat`" `"$QnxSdpDir`" `"$TracesDir`""
if ($LASTEXITCODE -ne 0) { throw "traceprinter failed" }

Write-Host "`n[SUCCESS] Phase 2 complete! Captured & decoded traces in: $TracesDir" -ForegroundColor Green
Get-ChildItem $TracesDir | Format-Table Name, Length
