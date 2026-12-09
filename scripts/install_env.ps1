# YomkServerPy post-install system config engine (Windows port of scripts/install_env.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is scripts\install_env.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass; also keeps the manual-install CLI habit aligned with
# install_env.sh).
# Usage: scripts\install_env.bat [install path]   (default %LOCALAPPDATA%\yomk)
# Shared by build_windows.bat auto-install and README manual CMake installs so both
# converge to the same result:
#   1. Validate install: yomk/ 命名空间包就位（七域入口 + per-domain .pyd），
#      并做新包七域 import 冒烟（各域 __version__ 非源码树 "unknown"）
#   2. setx-persist user-level env var YOMK_PREFIX_PATH
#   3. Prepend install site-packages dir to user PYTHONPATH (idempotent) - counterpart
#      of the Linux-side /etc/profile.d/yomkpy.sh + /etc/bash.bashrc 双写:
#      新开任意终端即可直接 import yomk.*（无需手动 set PYTHONPATH）
# Env switch: YOMK_ENV_SKIP_SYSTEM=1 skips all env writes (validation only; used for
# install-tree comparison scenarios)
# 说明: PYTHONPATH 以用户级注册表写入持久化（不用 setx 写 PYTHONPATH 本体以外的
# 拼接路径——setx 单值覆盖会截断已有条目，注册表 API 写入可完整保留原有内容）
param([string]$InstallPrefix)
$ErrorActionPreference = "Stop"

if (-not $InstallPrefix) { $InstallPrefix = Join-Path $env:LOCALAPPDATA "yomk" }
$InstallPrefix = $InstallPrefix.TrimEnd('\')

# ============ sl 1. validate install result ============
# 自动探测 lib\pythonX.Y\site-packages（X.Y 由构建时解释器版本决定）
$siteCandidates = @(Get-ChildItem (Join-Path $InstallPrefix "lib\python*") -Directory -ErrorAction SilentlyContinue |
                    ForEach-Object { Join-Path $_.FullName "site-packages" } |
                    Where-Object { Test-Path $_ })
if ($siteCandidates.Count -eq 0) {
    Write-Output "错误: 未找到 $InstallPrefix\lib\pythonX.Y\site-packages，请先完成 cmake install"
    exit 1
}
$PySiteDir = $siteCandidates[0]

# 产物校验（L13 起新包为唯一 Python 面）：yomk/ 命名空间包就位
foreach ($f in @("yomk\server\__init__.py", "yomk\server\py.typed", "yomk\server\YomkServer.pyd",
                 "yomk\server\builder.py", "yomk\ctx\_version.py",
                 "yomk\msgs\server\ServerMsg.pyd", "yomk\msgs\ctx\ContextMsg.pyd")) {
    if (-not (Test-Path (Join-Path $PySiteDir $f))) {
        Write-Output "错误: 未找到 $PySiteDir\$f，请先完成 cmake install"
        exit 1
    }
}

# 新包 import 冒烟：七域入口可导入且各域 __version__ 非源码树 "unknown"
# 解释器取当前 PATH 中的 python（与构建时解释器主次版本须一致，跨版本属 ABI 不兼容）
$pyExe = Get-Command python -ErrorAction SilentlyContinue
if (-not $pyExe) { $pyExe = Get-Command py -ErrorAction SilentlyContinue }
if (-not $pyExe) {
    Write-Output "错误: 未找到 python，无法执行 import 冒烟（请安装 python.org 官方安装包）"
    exit 1
}
$env:PYTHONPATH = "$PySiteDir;$env:PYTHONPATH"
$smokeCode = @'
import yomk.boot, yomk.server, yomk.ctx, yomk.event_loop, yomk.fn_pool, yomk.log, yomk.srv_info
mods = (yomk.boot, yomk.server, yomk.ctx, yomk.event_loop, yomk.fn_pool, yomk.log, yomk.srv_info)
bad = [m.__name__ for m in mods if getattr(m, "__version__", "unknown") == "unknown"]
assert not bad, bad
print("ok")
'@
# 冒烟经临时 .py 文件 + Process API 运行:PS 5.1 下 $ErrorActionPreference=Stop 时
# 原生命令 2>&1 合并会在首个 stderr 行抛 NativeCommandError 终止错误，不可用
$pyPath = $pyExe.Source
$pyExtra = if ($pyExe.Name -eq "py.exe") { @("-3") } else { @() }
$smokeFile = Join-Path $env:TEMP ("yomk_smoke_" + [guid]::NewGuid().ToString("N") + ".py")
[System.IO.File]::WriteAllText($smokeFile, $smokeCode, [System.Text.Encoding]::UTF8)
try {
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $pyPath
    $psi.Arguments = (($pyExtra + @('"' + $smokeFile + '"')) -join " ")
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $p = [System.Diagnostics.Process]::Start($psi)
    $out = $p.StandardOutput.ReadToEnd()
    $err = $p.StandardError.ReadToEnd()
    $p.WaitForExit() | Out-Null
} finally {
    Remove-Item -LiteralPath $smokeFile -Force -ErrorAction SilentlyContinue
}
if ($p.ExitCode -ne 0 -or $out -notmatch "ok") {
    Write-Output "错误: 新包 yomk 七域 import 冒烟失败（__version__ 缺失或为 unknown）:"
    Write-Output ($err + $out)
    exit 1
}
Write-Output "-- 新包 yomk 七域 import 冒烟: ok"

# 相对安装前缀的 site-packages 路径（持久化写入用）
$PyRelSite = $PySiteDir.Substring($InstallPrefix.Length).TrimStart('\')
Write-Output "-- 安装结果校验通过: $PySiteDir"

# ============ sl 2. system-level config (env var + PYTHONPATH) ============
if ($env:YOMK_ENV_SKIP_SYSTEM -eq "1") {
    Write-Output "-- YOMK_ENV_SKIP_SYSTEM=1: 跳过环境变量写入（仅执行安装校验）"
} else {
    # setx writes a user-level env var (effective in new terminals)
    & setx YOMK_PREFIX_PATH $InstallPrefix | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Output "警告: setx 写入 YOMK_PREFIX_PATH 失败，请手动设置"
    } else {
        Write-Output "-- 已写入用户环境变量: YOMK_PREFIX_PATH=$InstallPrefix"
    }

    # User PYTHONPATH prepend (idempotent, mirrors the .sh's case-guard append):
    # registry write keeps existing entries intact (setx would overwrite/truncate);
    # mirrors the .sh profile script's 运行时 case 完整路径段判断
    $userPyPath = [Environment]::GetEnvironmentVariable("PYTHONPATH", "User")
    if ($null -eq $userPyPath) { $userPyPath = "" }
    $entries = $userPyPath -split ';' | Where-Object { $_ -ne "" }
    if ($entries -notcontains $PySiteDir) {
        $newPyPath = (@($PySiteDir) + $entries) -join ';'
        [Environment]::SetEnvironmentVariable("PYTHONPATH", $newPyPath, "User")
        Write-Output "-- 用户 PYTHONPATH 已前置: $PySiteDir"
    } else {
        Write-Output "-- 用户 PYTHONPATH 已包含安装 site-packages，跳过: $PySiteDir"
    }
}

# ============ sl 3. summary ============
Write-Output "-- 安装后配置完成:"
Write-Output "   - 环境变量:   YOMK_PREFIX_PATH=$InstallPrefix"
Write-Output "   - PYTHONPATH: $PySiteDir"
Write-Output "   - 新包目录:   $PySiteDir\yomk\{server,ctx,event_loop,fn_pool,log,srv_info,msgs\*}"
if ($env:YOMK_ENV_SKIP_SYSTEM -ne "1") {
    Write-Output "   - 生效范围:   新开任意终端免配置直接 import yomk.*"
    # 按当前 shell 给出对应写法（cmd 的 set ...;%VAR% 形态在 PowerShell 里 %VAR% 不展开）
    Write-Output "   - 当前终端立即生效需手动执行（按你的 shell 选一种）:"
    Write-Output "       PowerShell:"
    Write-Output ('         $env:YOMK_PREFIX_PATH = "' + $InstallPrefix + '"')
    Write-Output ('         $env:PYTHONPATH = "' + $PySiteDir + '"   # 如已有其他条目，值改为 "<site>;$env:PYTHONPATH"')
    Write-Output "       cmd:"
    Write-Output "         set YOMK_PREFIX_PATH=$InstallPrefix"
    Write-Output "         set PYTHONPATH=$PySiteDir;%PYTHONPATH%"
}
exit 0
