# YomkServer post-install system config engine (Windows port of scripts/install_env.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is scripts\install_env.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass; also keeps the manual-install CLI habit aligned with
# install_env.sh).
# Usage: scripts\install_env.bat [install path]   (default %LOCALAPPDATA%\yomk)
# Shared by build_windows.bat auto-install and README manual CMake installs so both
# converge to the same result:
#   1. Validate install: YomkServer.dll and all example programs exist
#   2. Record install path in user-level env var YOMK_PREFIX_PATH (setx; skipped when
#      the existing user-level value already equals the install path - the env var is
#      the persistent record of the install path, not a per-run echo of it)
#   3. Append install bin dir to user PATH - counterpart of Linux-side
#      /etc/ld.so.conf.d + ldconfig: Windows resolves YomkServer.dll via PATH at
#      runtime; examples live next to the DLL in bin so they run directly too
# Env switch: YOMK_ENV_SKIP_SYSTEM=1 skips all env writes (validation only; used for
# install-tree comparison scenarios)
param([string]$installPrefix)
$ErrorActionPreference = "Stop"

if (-not $installPrefix) { $installPrefix = Join-Path $env:LOCALAPPDATA "yomk" }
$installPrefix = $installPrefix.TrimEnd('\')

# ============ sl 1. validate install result ============
if (-not (Test-Path (Join-Path $installPrefix "bin\YomkServer.dll"))) {
    Write-Output "错误: 未找到 $installPrefix\bin\YomkServer.dll，请先完成 cmake install"
    exit 1
}
$ExampleTargets = @("ExampleYomkService", "ExampleYomkFunctionPool", "ExampleYomkContext",
                    "ExampleYomkEventLoop", "ExampleYomkLogger")
foreach ($t in $ExampleTargets) {
    if (-not (Test-Path (Join-Path $installPrefix "bin\$t.exe"))) {
        Write-Output "错误: 未找到示例程序 $installPrefix\bin\$t.exe，请先完成 cmake install"
        exit 1
    }
}
Write-Output "-- 安装结果校验通过: YomkServer.dll + $($ExampleTargets.Count) 个示例程序"

# ============ sl 2. system-level config (env var + PATH) ============
if ($env:YOMK_ENV_SKIP_SYSTEM -eq "1") {
    Write-Output "-- YOMK_ENV_SKIP_SYSTEM=1: 跳过环境变量写入（仅执行安装校验）"
} else {
    # setx writes a user-level env var (effective in new terminals); never use setx for
    # PATH - it truncates at 1024 chars and mixes machine PATH in; the registry write
    # below is the safe equivalent
    # 写入策略: 用户级已有值且与本次安装路径一致 -> 不重写（YOMK_PREFIX_PATH 是安装
    # 路径的持久记录，一致即幂等，对应构建脚本"已记录路径仅确认不修改"的分支）；
    # 不一致或未设置 -> setx 写入（首次安装记录，或手动 CMake 安装更换了路径）
    $existingPrefix = [Environment]::GetEnvironmentVariable("YOMK_PREFIX_PATH", "User")
    if ($existingPrefix -eq $installPrefix) {
        Write-Output "-- YOMK_PREFIX_PATH 已存在且一致，跳过写入: $installPrefix"
    } else {
        & setx YOMK_PREFIX_PATH $installPrefix | Out-Null
        if ($LASTEXITCODE -ne 0) {
            Write-Output "警告: setx 写入 YOMK_PREFIX_PATH 失败，请手动设置"
        } else {
            Write-Output "-- 已写入用户环境变量: YOMK_PREFIX_PATH=$installPrefix"
        }
    }

    # User PATH append (idempotent): registry write avoids setx's 1024-char truncation
    # and machine-PATH pollution; mirrors the .sh's PATH append in the generated profile
    $binDir = Join-Path $installPrefix "bin"
    $userPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($null -eq $userPath) { $userPath = "" }
    if ($userPath -notlike "*$binDir*") {
        $newPath = $userPath.TrimEnd(';') + ";" + $binDir
        [Environment]::SetEnvironmentVariable("Path", $newPath, "User")
        Write-Output "-- 用户 PATH 已追加: $binDir"
    } else {
        Write-Output "-- 用户 PATH 已包含安装 bin 目录，跳过: $binDir"
    }
}

# ============ sl 3. summary ============
Write-Output "-- 安装后配置完成:"
Write-Output "   - 环境变量:   YOMK_PREFIX_PATH=$installPrefix"
Write-Output "   - 动态库:     $installPrefix\bin\YomkServer.dll"
Write-Output "   - 示例程序:   $installPrefix\bin\{$($ExampleTargets -join ',')}.exe"
if ($env:YOMK_ENV_SKIP_SYSTEM -ne "1") {
    Write-Output "   - 生效范围:   新开任意终端免配置直接可用"
    Write-Output "   - 当前终端立即生效需手动执行（按所用 shell 二选一；新开终端已由 setx 自动生效）:"
    Write-Output "       cmd:        set YOMK_PREFIX_PATH=$installPrefix"
    Write-Output "                   set PATH=$installPrefix\bin;%PATH%"
    Write-Output "       PowerShell: `$env:YOMK_PREFIX_PATH = `"$installPrefix`""
    Write-Output "                   `$env:PATH = `"$installPrefix\bin;`" + `$env:PATH"
}
exit 0
