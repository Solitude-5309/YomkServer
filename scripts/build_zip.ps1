# YomkServer portable zip packaging engine (Windows counterpart of scripts/build_deb.sh -
# save as UTF-8 with BOM for Windows PowerShell 5.1).
# Packages the framework into a self-contained portable zip so others can download,
# extract and install with zero build toolchain on the target machine:
#   Usage: scripts\build_zip.ps1 [-o <dir>] [--toolset <ver>] [--noredist]
# Steps (mirroring build_deb.sh):
#   1. Full source build via build_windows.ps1 --installprefix <stage>\yomk
#      (non-interactive: toolchain EOF->default, tests off; YOMK_ENV_SKIP_SYSTEM=1
#      keeps install_env.ps1 validation-only, no env writes on the BUILD machine)
#   2. Parse version / arch / MSVC toolset tag from the staged abi_report.txt
#   3. Bundle vc_redist.x64.exe (VC++ 2015-2026 x64 runtime, freely redistributable)
#      - the deb's apt auto-dependency counterpart; target machine installs it
#        silently on first install run (one UAC consent) when missing
#   4. Assemble package dir: yomk install tree + setup/session loaders +
#      install (persistent env + runtime install) + README.md
#   5. Compress-Archive -> <outdir>\yomkserver_<ver>_<arch>_<cc>_win.zip
# ABI note (mirrors the deb's per-compiler variants): the zip is bound to the MSVC
# toolset it was built with; downstream projects must use the same toolchain. The
# runtime VC++ Redistributable is auto-installed on the target machine.
param(
    [Parameter()][Alias("o")][string]$outdir = "",
    [string]$toolset = "",
    [switch]$noredist
)
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
if (-not $outdir) { $outdir = Join-Path $RepoRoot "tmp" }
New-Item -ItemType Directory -Force $outdir | Out-Null

# ============ sl 1. full source build into a staging install tree ============
# Non-interactive: the engine's prompts resolve via EOF defaults (toolchain candidate 1,
# tests OFF); -installprefix bypasses the install-path prompt. YOMK_ENV_SKIP_SYSTEM=1
# keeps install_env.ps1 to validation only - the BUILD machine's user env is untouched.
$StageRoot = Join-Path $outdir "zip-stage"
if (Test-Path $StageRoot) { Remove-Item $StageRoot -Recurse -Force }
$StageYomk = Join-Path $StageRoot "yomk"
Write-Output "-- 源码构建并安装到暂存树: $StageYomk"
$env:YOMK_ENV_SKIP_SYSTEM = "1"
try {
    $engineArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass",
                    "-File", (Join-Path $RepoRoot "build_windows.ps1"),
                    "--installprefix", $StageYomk)
    if ($toolset) { $engineArgs += @("--toolset", $toolset) }
    # stdin 重定向为 EOF:引擎交互提示全部走默认值（工具链候选 1 / 测试 OFF）
    & cmd /c "powershell $($engineArgs -join ' ') < NUL"
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 构建安装失败（exit $LASTEXITCODE），打包中止"
        exit 1
    }
} finally {
    Remove-Item Env:YOMK_ENV_SKIP_SYSTEM -ErrorAction SilentlyContinue
}

# ============ sl 2. parse version / arch / toolset tag from abi_report ============
$abiPath = Join-Path $StageYomk "share\YomkServer\abi_report.txt"
if (-not (Test-Path $abiPath)) {
    Write-Output "错误: 未找到 abi_report.txt（$abiPath），打包中止"
    exit 1
}
$abi = Get-Content $abiPath -Encoding UTF8
$ver = (($abi | Where-Object { $_ -match "项目版本:\s+(\S+)" }) -replace ".*项目版本:\s+", "").Trim()
$arch = (($abi | Where-Object { $_ -match "架构:\s+(\S+)" }) -replace ".*架构:\s+", "").Trim()
$archTag = if ($arch -eq "AMD64") { "x64" } else { $arch.ToLower() }
$ccTag = "msvc"
foreach ($line in $abi) {
    # cl.exe 安装路径形如 .../VC/Tools/MSVC/14.51.36231/bin/...，取工具集版本段
    if ($line -match "Tools[/\\]MSVC[/\\](14\.\d+)\.\d+") {
        $ccTag = "msvc-$($Matches[1])"
        break
    }
}
if (-not $ver) { Write-Output "错误: abi_report 未解析到版本号，打包中止"; exit 1 }
$PkgName = "yomkserver_${ver}_${archTag}_${ccTag}_win"
Write-Output "-- 包名: $PkgName"
# abi_report 的编译器行区分 MSVC / MinGW / clang++（MinGW 构建无需捆绑 MSVC 运行时）
$isMsvcBuild = [bool](($abi | Where-Object { $_ -match "编译器:\s+MSVC" }))

# ============ sl 3. bundle VC++ x64 runtime (download once, cache in outdir) ============
$PkgDir = Join-Path $outdir $PkgName
if (Test-Path $PkgDir) { Remove-Item $PkgDir -Recurse -Force }
New-Item -ItemType Directory -Force $PkgDir | Out-Null
Move-Item $StageYomk (Join-Path $PkgDir "yomk")
Remove-Item $StageRoot -Recurse -Force -ErrorAction SilentlyContinue

if (-not $noredist) {
    if (-not $isMsvcBuild) {
        Write-Output "-- 非 MSVC 构建（$ccTag）不依赖 MSVC 运行时，跳过捆绑"
    } else {
        # 运行时安装包解析顺序：本地 VS Redist（与构建工具集版本对齐，本地即有无需联网）
        # > aka.ms 联网下载（缓存复用）。打包机必有 VS，第一级几乎必命中
        $redistSrc = ""
        $srcDesc = ""
        $vsRoot = ""
        $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
        if (Test-Path $vswhere) {
            $vsRoot = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
        }
        if ($vsRoot -and (Test-Path (Join-Path $vsRoot "VC\Redist\MSVC"))) {
            $redistDirs = Get-ChildItem (Join-Path $vsRoot "VC\Redist\MSVC") -Directory |
                          Where-Object { Test-Path (Join-Path $_.FullName "vc_redist.x64.exe") } |
                          Sort-Object Name
            # 优先与构建工具集同版本的目录（ccTag 形如 msvc-14.51），否则取版本最高者
            $ccVer = if ($ccTag -match "msvc-(14\.\d+)") { $Matches[1] } else { "" }
            $pick = $redistDirs | Where-Object { $_.Name -like "$ccVer.*" } | Select-Object -Last 1
            if (-not $pick) { $pick = $redistDirs | Select-Object -Last 1 }
            if ($pick) {
                $redistSrc = Join-Path $pick.FullName "vc_redist.x64.exe"
                $srcDesc = "本地 VS Redist ($($pick.Name))"
            }
        }
        if (-not $redistSrc) {
            $redistCache = Join-Path $outdir "redist-cache\vc_redist.x64.exe"
            if (-not (Test-Path $redistCache) -or (Get-Item $redistCache).Length -lt 5MB) {
                Write-Output "-- 本地未找到 VS Redist，联网下载 VC++ 运行时安装包（缓存复用）..."
                New-Item -ItemType Directory -Force (Split-Path $redistCache) | Out-Null
                Invoke-WebRequest -Uri "https://aka.ms/vs/17/release/vc_redist.x64.exe" `
                    -OutFile $redistCache -UseBasicParsing
            }
            if ((Get-Item $redistCache).Length -ge 5MB) {
                $redistSrc = $redistCache
                $srcDesc = "aka.ms 下载缓存"
            }
        }
        if ((-not $redistSrc) -or (Get-Item $redistSrc).Length -lt 5MB) {
            Write-Output "警告: 运行时安装包不可得，跳过捆绑（install 将在目标机联网下载）"
        } else {
            New-Item -ItemType Directory -Force (Join-Path $PkgDir "redist") | Out-Null
            Copy-Item $redistSrc (Join-Path $PkgDir "redist\vc_redist.x64.exe")
            Write-Output "-- 已捆绑 VC++ 运行时安装包 (redist\vc_redist.x64.exe, 来源: $srcDesc)"
        }
    }
}

# ============ sl 4. assemble setup / register / docs ============
# 会话环境加载（点源/call 生效，与模板 setup.* 同形态，bin 落点为包内 yomk\bin）
$setupPs1 = @'
# Portable zip session environment loader. Usage (PowerShell, DOT-SOURCE it):
#   . .\setup.ps1
#   ExampleYomkServerInfo      (or any installed example / your own program)
# The dot is mandatory - running .\setup.ps1 without it spawns a child whose
# PATH change dies with it (same semantics as `call` for setup.bat).
$root = $PSScriptRoot
$env:YOMK_PREFIX_PATH = Join-Path $root "yomk"
$env:PATH = "$env:YOMK_PREFIX_PATH\bin;$env:PATH"
Write-Output "environment loaded."
Write-Output "  YOMK_PREFIX_PATH: $env:YOMK_PREFIX_PATH"
'@
$setupBat = @'
@echo off
REM Portable zip session environment loader. Usage: call setup.bat
set "YOMK_ROOT=%~dp0"
set "YOMK_PREFIX_PATH=%YOMK_ROOT%yomk"
set "PATH=%YOMK_PREFIX_PATH%bin;%PATH%"
echo environment loaded.
echo   YOMK_PREFIX_PATH: %YOMK_PREFIX_PATH%
'@
# 持久注册：VC 运行时检测/静默装（缺时一次 UAC）→ 安装校验 → setx + 用户 PATH
$registerPs1 = @'
# Persistent registration for the extracted portable zip:
#   1. VC++ x64 runtime: detect, silent-install from redist\ (or download) when missing
#   2. Validate the install tree, setx YOMK_PREFIX_PATH, append bin to user PATH
# Equivalent of the deb's dpkg postinst. Usage: right-click -> Run with PowerShell,
# or: powershell -ExecutionPolicy Bypass -File install.ps1
$root = $PSScriptRoot
& (Join-Path $root "scripts\install_vcredist.ps1") `
    -RedistExe (Join-Path $root "redist\vc_redist.x64.exe")
if ($LASTEXITCODE -ne 0) { exit 1 }
& (Join-Path $root "scripts\install_env.ps1") (Join-Path $root "yomk")
exit $LASTEXITCODE
'@
$registerBat = @'
@echo off
REM Persistent registration (VC++ runtime + YOMK_PREFIX_PATH + user PATH). Usage:
REM   double-click install.bat (one UAC consent when the runtime is missing)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1"
exit /b %ERRORLEVEL%
'@
# VC++ x64 运行时检测/静默装：仅目标机使用，由本脚本生成（构建机有 VS，运行时天然
# 存在，不需要此逻辑）。deb 侧对应物是 apt 自动补依赖
$vcredistPs1 = @'
# VC++ Redistributable x64 detection & silent install (packed into the portable zip).
# Behaviour:
#   1. Already installed (registry Runtimes\x64 Installed=1) -> skip, zero action
#   2. Bundled redist\vc_redist.x64.exe -> run silently (one UAC consent, machine-wide)
#   3. Not bundled -> download from the official aka.ms link, then same silent run
#   4. Offline and not bundled -> error with the manual install hint, non-silent fallback
param([string]$RedistExe = "")
$ErrorActionPreference = "Stop"

$RuntimeKey = "HKLM:\SOFTWARE\Microsoft\VisualStudio\14.0\VC\Runtimes\x64"
$DownloadUrl = "https://aka.ms/vs/17/release/vc_redist.x64.exe"

# ---- sl 1. detect installed runtime ----
$installed = $false
try {
    $rt = Get-ItemProperty -Path $RuntimeKey -ErrorAction Stop
    if ($rt.Installed -eq 1 -and $rt.Major -ge 14) { $installed = $true }
} catch { }
if ($installed) {
    Write-Output "-- VC++ 运行时已安装（x64），跳过"
    exit 0
}
Write-Output "-- 未检测到 VC++ 2015-2026 运行时（x64），需要安装（msvcp140/vcruntime140 等）"

# ---- sl 2. resolve installer source: bundled > download ----
if (-not $RedistExe) { $RedistExe = Join-Path $PSScriptRoot "redist\vc_redist.x64.exe" }
if (-not (Test-Path $RedistExe)) {
    Write-Output "-- zip 内未捆绑运行时安装包，尝试联网下载: $DownloadUrl"
    $RedistExe = Join-Path $env:TEMP "vc_redist.x64.exe"
    try {
        Invoke-WebRequest -Uri $DownloadUrl -OutFile $RedistExe -UseBasicParsing -ErrorAction Stop
    } catch {
        Write-Output "错误: 运行时安装包下载失败（$($_.Exception.Message)）"
        Write-Output "  请手动安装 VC++ Redistributable x64 后重试:"
        Write-Output "    $DownloadUrl"
        exit 1
    }
}
Write-Output "-- 运行时安装包: $RedistExe ($([math]::Round((Get-Item $RedistExe).Length / 1MB, 1)) MB)"

# ---- sl 3. silent install (one UAC consent, machine-wide) ----
Write-Output "-- 静默安装 VC++ 运行时（将弹出一次管理员确认框）..."
$p = Start-Process -FilePath $RedistExe -ArgumentList "/install", "/quiet", "/norestart" -Verb RunAs -Wait -PassThru
if ($p.ExitCode -ne 0) {
    Write-Output "错误: VC++ 运行时安装退出码 $($p.ExitCode)（3010=需重启属成功；UAC 取消或安装失败）"
    Write-Output "  可双击 $RedistExe 手动安装后重试本步骤"
    if ($p.ExitCode -ne 3010) { exit 1 }
}

# ---- sl 4. verify ----
$rt = $null
try { $rt = Get-ItemProperty -Path $RuntimeKey -ErrorAction Stop } catch { }
if ($rt -and $rt.Installed -eq 1) {
    Write-Output "-- VC++ 运行时安装完成"
    if ($p.ExitCode -eq 3010) { Write-Output "-- 提示: 安装器请求重启（3010），重启后生效" }
    exit 0
}
Write-Output "错误: 安装后仍未检测到运行时，请手动安装: $DownloadUrl"
exit 1
'@
# 彻底卸载：只清除本包写入的环境条目并自删解压目录。仅包内使用，由本脚本生成
# （不进仓库 scripts\——构建机/开发者不需要卸载包的能力）
$uninstallPs1 = @'
# Portable zip full uninstall. Removes exactly what install.bat wrote for THIS
# extracted package - nothing else:
#   1. User env YOMK_PREFIX_PATH - removed ONLY if it points into this package
#      (a framework installed separately via build_windows.bat to another prefix is
#      left untouched)
#   2. User PATH - entries located under this package dir are scrubbed; others kept
#   3. Current session env - best-effort unset in this process
#   4. The extracted directory itself - self-delete via a detached delayed command
# VC++ runtime is intentionally NOT removed: it is a shared machine-wide component
# other applications may depend on (how to remove it manually is printed instead).
$ErrorActionPreference = "Continue"

$pkgRoot = Split-Path -Parent $PSScriptRoot   # package root (this script lives in scripts\)
$pkgYomk = Join-Path $pkgRoot "yomk"
if (-not (Test-Path $pkgYomk)) {
    # 允许直接放在包根运行（未按 scripts\ 布局时退化用脚本所在目录）
    $pkgRoot = $PSScriptRoot
    $pkgYomk = Join-Path $pkgRoot "yomk"
}
$pkgRootN = $pkgRoot.TrimEnd('\').ToLower()

Write-Output "== YomkServer 便携包彻底卸载 =="
Write-Output "   包目录: $pkgRoot"

# ---- sl 1. user env YOMK_PREFIX_PATH（仅当指向本包时移除） ----
$prefix = [Environment]::GetEnvironmentVariable("YOMK_PREFIX_PATH", "User")
if ($prefix) {
    $pN = $prefix.TrimEnd('\').ToLower()
    if ($pN -eq ($pkgYomk.TrimEnd('\').ToLower())) {
        [Environment]::SetEnvironmentVariable("YOMK_PREFIX_PATH", $null, "User")
        Write-Output "-- 已移除用户环境变量 YOMK_PREFIX_PATH（指向本包）"
    } else {
        Write-Output "-- YOMK_PREFIX_PATH 指向其他位置，保留不动: $prefix"
    }
} else {
    Write-Output "-- 用户环境变量 YOMK_PREFIX_PATH 不存在，跳过"
}

# ---- sl 2. user PATH（仅清除位于本包目录内的条目） ----
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if ($userPath) {
    $kept = @()
    $removed = 0
    foreach ($e in ($userPath -split ';')) {
        if (-not $e) { continue }
        $eN = $e.TrimEnd('\').ToLower()
        if ($eN.StartsWith($pkgRootN)) { $removed++; continue }
        $kept += $e
    }
    if ($removed -gt 0) {
        [Environment]::SetEnvironmentVariable("Path", ($kept -join ';'), "User")
        Write-Output "-- 已从用户 PATH 移除 $removed 个本包条目"
    } else {
        Write-Output "-- 用户 PATH 中无本包条目，跳过"
    }
}

# ---- sl 3. current session (best-effort, dies with this process anyway) ----
if ([Environment]::GetEnvironmentVariable("YOMK_PREFIX_PATH", "Process") -eq $pkgYomk) {
    Remove-Item Env:YOMK_PREFIX_PATH -ErrorAction SilentlyContinue
}
$env:PATH = ($env:PATH -split ';' | Where-Object { $_ -and ($_.TrimEnd('\').ToLower() -notlike "$pkgRootN*") }) -join ';'

# ---- sl 4. VC++ runtime: shared machine-wide component, intentionally kept ----
Write-Output "-- VC++ 运行时为共享系统组件（其他程序可能依赖），保留不动"
Write-Output "   如确需卸载: 设置 > 应用 > Microsoft Visual C++ 2015-2022 Redistributable (x64)"

# ---- sl 5. self-delete the extracted directory (detached delayed command) ----
Write-Output "-- 本目录 2 秒后自动删除，本窗口可关闭"
Start-Process cmd.exe -WindowStyle Hidden -ArgumentList "/c", "timeout /t 2 /nobreak > NUL & rd /s /q `"$pkgRoot`""
exit 0
'@
$uninstallBat = @'
@echo off
REM Full uninstall: scrub env entries written by install.bat, then delete this
REM extracted directory. VC++ runtime (shared component) is kept.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\uninstall.ps1"
exit /b %ERRORLEVEL%
'@
$readmeTxt = @'
YomkServer portable package (Windows, x64)
==========================================

## 安装

目标机：Windows 10/11 x64，无需任何编译工具链。

双击 install.bat，一步完成安装：
- VC++ 运行时缺失时自动静默安装（包内已捆绑官方安装包，离线可装；弹一次 UAC 管理员确认）
- YOMK_PREFIX_PATH 与安装 bin 目录写入用户环境
- 完成后重开终端即可：ExampleYomkServerInfo

卸载：双击 uninstall.bat——彻底卸载本包（自动清除本包写入的 YOMK_PREFIX_PATH 与
用户 PATH 条目，并自动删除本解压目录），就像从未安装过一样；VC++ 运行时为共享
系统组件（其他程序可能依赖）保留不动，如需卸载见「说明」。

## 试用

不写任何持久环境，仅当前会话有效（关终端即失效），适合安装前快速体验：

cmd:        call setup.bat
PowerShell: . .\setup.ps1        （必须点源加载，普通运行是子进程不回传）

然后可直接运行：ExampleYomkServerInfo
（若已执行过上面的安装，点源也可让已打开的终端立即生效，无需重开）

## 说明

包内容：
  yomk\        安装树（bin=DLL+示例 / include / lib=CMake 包配置 / share=abi_report）
  scripts\     install_env(环境注册) / install_vcredist(运行时) / uninstall(卸载) 引擎
  install.bat  持久注册（安装本体）    uninstall.bat  彻底卸载
  setup.*      会话环境加载
  redist\      VC++ 运行时官方安装包（微软可再分发许可允许随包分发）

ABI 注意（对应 deb 的按编译器变体分发）：本包由 MSVC 工具集构建，下游工程须使用
相同工具链（MSVC/MinGW 产物 ABI 不通用）；各编译器变体请下载对应 tag 的包。
精确指纹见 yomk\share\YomkServer\abi_report.txt。

CMake 下游引用：
  find_package(YomkServer REQUIRED) 后链接 YomkServer::YomkServer
  （-DCMAKE_PREFIX_PATH=<解压目录>\yomk）
'@
Set-Content (Join-Path $PkgDir "setup.ps1") $setupPs1 -Encoding UTF8
Set-Content (Join-Path $PkgDir "setup.bat") $setupBat -Encoding ASCII
Set-Content (Join-Path $PkgDir "install.ps1") $registerPs1 -Encoding UTF8
Set-Content (Join-Path $PkgDir "install.bat") $registerBat -Encoding ASCII
New-Item -ItemType Directory -Force (Join-Path $PkgDir "scripts") | Out-Null
Set-Content (Join-Path $PkgDir "scripts\install_vcredist.ps1") $vcredistPs1 -Encoding UTF8
Set-Content (Join-Path $PkgDir "scripts\uninstall.ps1") $uninstallPs1 -Encoding UTF8
Set-Content (Join-Path $PkgDir "uninstall.bat") $uninstallBat -Encoding ASCII
Set-Content (Join-Path $PkgDir "README.md") $readmeTxt -Encoding UTF8
# 复用仓库侧引擎（持久注册逻辑单一来源，不内联两份）
Copy-Item (Join-Path $RepoRoot "scripts\install_env.ps1") (Join-Path $PkgDir "scripts\")
Copy-Item (Join-Path $RepoRoot "scripts\install_env.bat") (Join-Path $PkgDir "scripts\")

# ============ sl 5. compress ============
$zipPath = Join-Path $outdir "$PkgName.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path $PkgDir -DestinationPath $zipPath
$zipSize = [math]::Round((Get-Item $zipPath).Length / 1MB, 1)
Write-Output ""
Write-Output "==========================================="
Write-Output " 便携包打包完成!"
Write-Output "-------------------------------------------"
Write-Output " 产物:     $zipPath ($zipSize MB)"
Write-Output " 包目录:   $PkgDir (校验用，分发只需 zip)"
Write-Output " 运行时:   $(if (Test-Path (Join-Path $PkgDir 'redist\vc_redist.x64.exe')) { '已捆绑' } else { '目标机联网下载' })"
Write-Output " 指纹:     v$ver / $archTag / $ccTag"
Write-Output "==========================================="
exit 0
