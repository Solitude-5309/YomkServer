@echo off
setlocal EnableExtensions
REM ExtensionTemplate Windows one-shot build & install entry (interactive). Logic lives in
REM build_windows.ps1 - this shim stays pure ASCII: cmd batch parsing is unreliable for
REM long GBK lines (read-offset drift), and the Bypass invocation makes the script work
REM on any machine regardless of PowerShell execution policy. Usage mirrors
REM build_ubuntu.sh (interactive prompts inside the engine). Args pass through:
REM   build_windows.bat --toolset <ver>  (MSVC toolset version, e.g. 14.16/14.29/14.44/14.51;
REM                                       isolated build dir build-msvc-<ver>; the toolchain
REM                                       must match the one YomkServer was installed with)
REM Fast-fail guard: YOMK_PREFIX_PATH is mandatory (no interactive fallback in the engine).
if not defined YOMK_PREFIX_PATH (
    echo ERROR: env var YOMK_PREFIX_PATH not found. Install YomkServer via its build_windows.bat first,
    echo then open a NEW terminal ^(setx-written vars do not reach already-open ones^) and retry.
    exit /b 1
)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
exit /b %ERRORLEVEL%
