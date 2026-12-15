@echo off
setlocal EnableExtensions
REM YomkServer portable zip packaging entry. Logic lives in build_zip.ps1 - this shim
REM stays pure ASCII (cmd batch parsing is unreliable for long GBK lines) and bypasses
REM PowerShell execution policy. Usage:
REM   build_zip.bat [-o <dir>] [--toolset <ver>] [--noredist]
REM Builds from source, bundles the official VC++ x64 runtime into redist\vc_redist.x64.exe,
REM and emits yomkserver_<ver>_<arch>_<toolset>_win.zip (default output: repo tmp\).
REM Windows counterpart of scripts\build_deb.sh.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_zip.ps1" %*
exit /b %ERRORLEVEL%
