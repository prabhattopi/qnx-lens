@echo off
setlocal enabledelayedexpansion

set "QNX_SDP_DIR=%~1"
set "TARGET_DIR=%~2"
set "BIN_DIR=%TARGET_DIR%\bin"
set "BUILD_DIR=%TARGET_DIR%\build"

if "%QNX_SDP_DIR%"=="" (
    echo Usage: build_qnx.bat ^<QNX_SDP_DIR^> ^<TARGET_DIR^>
    exit /b 1
)

call "%QNX_SDP_DIR%\qnxsdp-env.bat"
if errorlevel 1 exit /b 1

set "MKIFS_PATH=%QNX_TARGET%/x86_64/boot/sys;%QNX_TARGET%/x86_64;%MKIFS_PATH%"

echo [build_qnx] Compiling qnx_lens_workload...
qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -std=gnu11 -o "%BIN_DIR%\qnx_lens_workload" "%TARGET_DIR%\src\qnx_lens_workload.c"
if errorlevel 1 exit /b 1

echo [build_qnx] Compiling b64_dump...
qcc -Vgcc_ntox86_64 -O2 -Wall -Wextra -std=gnu11 -o "%BIN_DIR%\b64_dump" "%TARGET_DIR%\src\b64_dump.c"
if errorlevel 1 exit /b 1

echo [build_qnx] Building minimal QNX 8.0 IFS image...
pushd "%BUILD_DIR%"
mkifs -v qnx-lens-x86_64.build ifs-x86_64.bin
set "MKIFS_RC=%ERRORLEVEL%"
popd
exit /b %MKIFS_RC%
