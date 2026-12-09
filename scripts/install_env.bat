@echo off
setlocal EnableExtensions
REM YomkServerPy post-install system config entry. Logic lives in install_env.ps1 (pure
REM ASCII shim: cmd parsing hazards + execution-policy robustness). Usage mirrors
REM scripts/install_env.sh: install_env.bat [install path] (default %%LOCALAPPDATA%%\yomk);
REM env switch YOMK_ENV_SKIP_SYSTEM=1 skips env writes (validation only).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_env.ps1" %*
exit /b %ERRORLEVEL%
