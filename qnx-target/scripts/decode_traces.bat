@echo off
setlocal enabledelayedexpansion

set "QNX_SDP_DIR=%~1"
set "TRACES_DIR=%~2"

if "%QNX_SDP_DIR%"=="" (
    echo Usage: decode_traces.bat ^<QNX_SDP_DIR^> ^<TRACES_DIR^>
    exit /b 1
)

call "%QNX_SDP_DIR%\qnxsdp-env.bat"
if errorlevel 1 exit /b 1

echo [decode_traces] Running traceprinter on demo_inversion.kev...
traceprinter -f "%TRACES_DIR%\demo_inversion.kev" -o "%TRACES_DIR%\demo_inversion.kev.txt"
if errorlevel 1 exit /b 1

echo [decode_traces] Running traceprinter on demo_fixed.kev...
traceprinter -f "%TRACES_DIR%\demo_fixed.kev" -o "%TRACES_DIR%\demo_fixed.kev.txt"
if errorlevel 1 exit /b 1

exit /b 0
