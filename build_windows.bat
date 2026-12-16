@echo off
setlocal EnableExtensions
REM YomkServer Windows one-shot build & packaging entry (interactive). Logic lives in
REM build_windows.ps1 - this shim stays pure ASCII: cmd batch parsing is unreliable for
REM long GBK lines (read-offset drift), and the Bypass invocation makes the script work
REM on any machine regardless of PowerShell execution policy. Args pass through:
REM   build_windows.bat                  build + package portable zip into disk\ (no install)
REM   build_windows.bat --install        also install locally (interactive: default
REM                                       %LOCALAPPDATA%\yomk / editable when YOMK_PREFIX_PATH
REM                                       is unset; pinned to it, confirm-only, when set)
REM   build_windows.bat --toolset <ver>  (MSVC toolset version, e.g. 14.16/14.29/14.44/14.51;
REM                                       isolated build dir build-msvc-<ver>)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
exit /b %ERRORLEVEL%
