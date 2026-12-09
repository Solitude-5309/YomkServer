@echo off
setlocal EnableExtensions
REM YomkServer runner shim (Windows). Logic lives in run_tests.ps1 - cmd batch parsing is
REM unreliable for long GBK lines (read-offset drift), so this file stays pure ASCII.
REM Usage mirrors test/run_tests.sh: [--full] [--bin DIR] [--timeout N] [--sanitizer off]
REM -h/--help are translated to --help here (engine's help switch; PS binding is case-insensitive)
if /i "%~1"=="-h" goto help_shim
if /i "%~1"=="--help" goto help_shim
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_tests.ps1" %*
exit /b %ERRORLEVEL%
:help_shim
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run_tests.ps1" --help
exit /b %ERRORLEVEL%
