# YomkServer Windows one-shot build & packaging engine (Windows port of build_ubuntu.sh,
# merged with the former scripts\build_zip.ps1 portable-packaging flow; save as UTF-8
# with BOM for Windows PowerShell 5.1).
# Entry point is build_windows.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass, so it works on any machine regardless of execution policy
# and stays double-clickable; the shim also keeps the CLI habit aligned with
# build_ubuntu.sh).
# Usage: build_windows.bat [--toolset <ver>] [--install]
#   --toolset <ver> 指定 MSVC 工具集版本（经 vcvarsall -vcvars_ver 导入，如 14.29/14.44/14.51）。
#                   指定后构建目录隔离为 build-msvc-<ver>，多版本产物互不覆盖；
#                   省略时使用默认工具集与 build\ 目录
#   --install       打包完成后把安装树安装到本地（交互确定安装路径），规则:
#                     - YOMK_PREFIX_PATH 未设置 -> 默认 %LOCALAPPDATA%\yomk，询问可修改；
#                       最终路径写入 YOMK_PREFIX_PATH 永久生效
#                     - 已设置 -> 安装路径固定为其值，仅询问确认 [Y/n]，不支持修改，
#                       也不写入环境变量；n 取消并提示手动改 YOMK_PREFIX_PATH 后重跑
#                   缺省仅打包不安装
# Steps:
#   1. Dependency check (cmake; ninja missing -> interactive winget auto-install),
#      toolchain detection (MSVC / MinGW g++ / clang++), interactive selection when
#      multiple; interactive internal-tests choice (default OFF, Y to build; tests are
#      build-only, never packaged)
#   2. cmake configure/build/install into a STAGING tree under disk\zip-stage\yomk —
#      the script no longer installs to the system prefix directly
#      (compile_commands.json is exported natively by the Ninja generator and copied
#      to the source root by the CMakeLists.txt export_compile_commands custom target)
#   3. Portable zip assembly (merged from scripts\build_zip.ps1): parse version / arch /
#      MSVC toolset tag from the staged abi_report.txt, bundle vc_redist.x64.exe (MSVC
#      builds only, always bundled), generate setup / install / uninstall loaders,
#      compress to disk\yomkserver_<ver>_<arch>_<toolset>_win.zip
#   4. --install only: interactive install-path decision (rules above), then copy the
#      staged install tree to the chosen prefix and run scripts\install_env.ps1
#      (validates DLL + examples, registers user env + PATH)
# Notes:
#   - All toolchains build through the Ninja generator (MSBuild / VS generator and
#     MinGW Makefiles are fully retired); MSVC additionally imports the full compile
#     environment via vcvarsall.bat (Ninja does no VS environment probing on its own)
#   - MSVC and MinGW/g++ products are ABI-incompatible; downstream must use the same
#     toolchain as this install (the zip is likewise bound to its build toolchain)
#   - cmake / C++ toolchains cannot be auto-installed like the Ubuntu script's apt;
#     ninja is the one dependency auto-installable on user consent (winget Ninja-build.Ninja)
param([string]$toolset = "", [switch]$install)
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = if ($toolset) { Join-Path $ScriptDir ("build-msvc-" + $toolset) } else { Join-Path $ScriptDir "build" }
$DefaultInstallPrefix = Join-Path $env:LOCALAPPDATA "yomk"

# Prompt helper: interactive console -> Read-Host (nicely echoed);
# redirected stdin (CI pipes) -> [Console]::ReadLine, EOF -> default.
# Mirrors the .sh runners' `read -p ... || true` EOF tolerance under set -e.
function Read-Prompt {
    param([string]$PromptText)
    if ([Console]::IsInputRedirected) {
        $v = [Console]::ReadLine()
        if ($null -eq $v) { return "" }
        return $v.TrimEnd()
    }
    return (Read-Host $PromptText)
}

# ============ sl 1. dependency check ============
if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) {
    Write-Output "错误: 未找到 cmake，请先安装: winget install Kitware.CMake 或 https://cmake.org/download/"
    exit 1
}
Write-Output "-- 依赖检查通过: cmake"

# ============ sl 1.1 ninja dependency check（缺失经用户同意 winget 独立安装） ============
# 全部工具链统一走 Ninja 生成器（彻底弃用 MSBuild/VS 生成器与 MinGW Makefiles），
# ninja 是硬依赖；缺失时交互询问是否 winget 安装（Ninja-build.Ninja，用户级），同意则装完
# 刷新本会话 PATH 后继续，拒绝则给出手动安装提示退出
if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) {
    Write-Output "未找到 ninja（本机构建统一使用 Ninja 生成器，不再依赖 MSBuild）"
    $ans = Read-Prompt "是否自动安装 ninja？将执行 winget install Ninja-build.Ninja [y/N]"
    if ($ans -match '^[yY]') {
        # --source winget: 本机 msstore 源常不可达，固定走 winget 源避免搜索失败
        & winget install Ninja-build.Ninja --source winget --accept-source-agreements --accept-package-agreements
        if ($LASTEXITCODE -ne 0) {
            Write-Output "错误: winget 安装 ninja 失败，可手动安装: winget install Ninja-build.Ninja 或 https://github.com/ninja-build/ninja/releases"
            exit 1
        }
        # winget 用户级独立安装落 WinGet Links 别名目录或包目录（用户 PATH 仅新终端生效），
        # 本会话手动叠加使当前进程立即可见；Links 别名可能缺失，兜底直接扫包目录
        $wingetDirs = @((Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links"))
        $wingetDirs += @(Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") -Directory -Filter "Ninja-build.Ninja_*" -ErrorAction SilentlyContinue |
                         ForEach-Object { $_.FullName })
        foreach ($p in $wingetDirs) {
            if ($p -and (Test-Path (Join-Path $p "ninja.exe")) -and ($env:PATH -notlike "*$p*")) {
                $env:PATH = "$p;$env:PATH"
            }
        }
        if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) {
            Write-Output "错误: 安装完成但仍找不到 ninja.exe，请新开终端重试，或手动安装: https://github.com/ninja-build/ninja/releases"
            exit 1
        }
        Write-Output "-- ninja 安装完成: $((Get-Command ninja).Source)"
    } else {
        Write-Output "  可手动安装: winget install Ninja-build.Ninja 或 https://github.com/ninja-build/ninja/releases"
        exit 1
    }
}
Write-Output "-- 依赖检查通过: ninja"

# ============ sl 1.5 toolchain detection ============
# MSVC: native Windows toolchain, the CMake Visual Studio generator locates VS on its
# own (no vcvars needed). Priority: MSVC > MinGW g++ > clang++; interactive pick when
# several are present. Candidates are @{Key; Desc} records.
$Candidates = @()
$MsvcPath = ""
if (Get-Command cl -ErrorAction SilentlyContinue) {
    $MsvcPath = "(PATH 中的 cl.exe，开发者命令行环境)"
} else {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $inst = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
        # validate via vcvarsall.bat presence (filters hint text when nothing matches)
        if ($inst -and (Test-Path (Join-Path $inst "VC\Auxiliary\Build\vcvarsall.bat"))) {
            $MsvcPath = $inst
        }
    }
}
if ($MsvcPath) {
    $Candidates += @{ Key = "MSVC"; Desc = "MSVC (Visual Studio: $MsvcPath)" }
}
if (Get-Command g++ -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "MinGW"; Desc = "MinGW-w64 g++ (" + (Get-Command g++).Source + ")" }
}
if (Get-Command clang++ -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "Clang"; Desc = "clang++ (" + (Get-Command clang++).Source + ")" }
}
if ($Candidates.Count -eq 0) {
    Write-Output "错误: 未检测到任何 C++ 编译工具链，请安装其一:"
    Write-Output "   - Visual Studio 2022 (含 C++ 桌面开发工作负载): https://visualstudio.microsoft.com/"
    Write-Output "   - MinGW-w64: https://www.mingw-w64.org/ 或 MSYS2: https://www.msys2.org/"
    exit 1
}

# ============ sl 1.6 interactive toolchain selection ============
# invalid input (non-numeric / out of range) falls back to candidate 1, mirroring .bat
$Toolchain = $Candidates[0].Key
if ($Candidates.Count -gt 1) {
    Write-Output "-- 检测到多个编译工具链:"
    for ($i = 0; $i -lt $Candidates.Count; $i++) {
        Write-Output ("   {0}. {1}" -f ($i + 1), $Candidates[$i].Desc)
    }
    $idx = Read-Prompt "请选择工具链 [1-$($Candidates.Count)]，默认: 1"
    $n = 0
    if ([int]::TryParse($idx, [ref]$n) -and $n -ge 1 -and $n -le $Candidates.Count) {
        $Toolchain = $Candidates[$n - 1].Key
    }
    Write-Output "-- 已选择: $Toolchain"
} else {
    Write-Output "-- 使用工具链: $($Candidates[0].Desc)"
}
if ($Toolchain -ne "MSVC") {
    Write-Output "   - 注意: 非 MSVC 工具链产物与 MSVC 产物 ABI 不通用，下游工程请使用相同工具链"
}

# ============ sl 2. build environment detection ============
Write-Output "-- 检测编译环境..."
Write-Output "   - 系统:     Windows $env:PROCESSOR_ARCHITECTURE"
if ($Toolchain -eq "MSVC") {
    Write-Output "   - 编译器:   MSVC (cl.exe)，经 vcvarsall 导入环境后由 CMake Ninja 生成器构建"
} elseif ($Toolchain -eq "MinGW") {
    Write-Output "   - 编译器:   g++ (MinGW-w64)"
} else {
    Write-Output "   - 编译器:   clang++"
}
Write-Output ("   - " + (& cmake --version | Select-Object -First 1))
Write-Output "-- 完整环境指纹将在 cmake 配置阶段输出并生成 abi_report.txt 随库安装"

# ============ sl 2.5 staging install tree (packaging source) ============
# 本脚本不再直接安装到系统前缀: cmake --install 落到仓库 disk\ 下的暂存树（打包源），
# 是否安装到系统由 --install 参数决定（sl 5，落到 YOMK_PREFIX_PATH）。纯打包路径
# 不触碰任何用户环境变量
$DiskDir = Join-Path $ScriptDir "disk"
$StageRoot = Join-Path $DiskDir "zip-stage"
$StageYomk = Join-Path $StageRoot "yomk"
# 暂存树整树清空重建，避免上一轮构建残留文件混入本轮包
if (Test-Path $StageRoot) { Remove-Item $StageRoot -Recurse -Force }
New-Item -ItemType Directory -Force $DiskDir | Out-Null
Write-Output "-- 安装树暂存目录: $StageYomk"

# ============ sl 2.7 interactive internal-tests choice ============
# non-interactive (EOF) answers "" -> OFF, mirroring the .sh runner's fallback
$answer = Read-Prompt "是否编译框架内部测试？输入 Y 编译，直接回车默认不编译 [y/N]"
$BuildTests = if ($answer -match '^[yY]') { "ON" } else { "OFF" }
Write-Output "-- 编译内部测试: $BuildTests"

# ============ sl 3. configure, build, install (into the staging tree) ============
Write-Output "-- 开始配置..."
# 生成器切换防护（非破坏式）:旧 build/ 缓存为其他生成器时,提示手动删除后重跑,
# 不自动清空——build/ 内可能有用户自留的产物
$cacheGenPath = Join-Path $BuildDir "CMakeCache.txt"
if (Test-Path $cacheGenPath) {
    $genLine = (Select-String -LiteralPath $cacheGenPath -Pattern "CMAKE_GENERATOR:INTERNAL=(.+)" | Select-Object -First 1).Matches[0].Groups[1].Value
    # 三种工具链统一走 Ninja 生成器（彻底弃用 MSBuild/VS 生成器与 MinGW Makefiles）
    if ($genLine -ne "Ninja") {
        Write-Output "错误: $BuildDir 缓存的生成器（$genLine）与本轮所需（Ninja）不一致。"
        Write-Output "请手动删除 $BuildDir 目录后重新运行本脚本。"
        exit 1
    }
}
# MSVC: 经 vcvarsall 导入完整编译环境（cl.exe / INCLUDE / LIB / PATH）——Ninja 生成器
# 不做 VS 环境自动探测，须先行导入；指定工具集时以 -vcvars_ver 选中对应 MSVC 版本。
# MinGW / clang++: 显式指定编译器路径，避免多编译器共存时的选择歧义
$ConfigureArgs = @("-S", $ScriptDir, "-B", $BuildDir, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                   "-DCMAKE_INSTALL_PREFIX=$StageYomk", "-DYOMK_BUILD_TESTS=$BuildTests")
if ($Toolchain -eq "MSVC") {
    $vsRoot = ""
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $vsRoot = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
    }
    if (-not $vsRoot -or -not (Test-Path (Join-Path $vsRoot "VC\Auxiliary\Build\vcvarsall.bat"))) {
        Write-Output "错误: 未找到 Visual Studio（含 C++ 工具链），无法配置构建"
        exit 1
    }
    # 指定工具集版本时先校验已安装（VC/Tools/MSVC/<版本前缀>），给出友好错误
    if ($toolset) {
        $installed = @(Get-ChildItem (Join-Path $vsRoot "VC\Tools\MSVC") -Directory -ErrorAction SilentlyContinue |
                       Where-Object { $_.Name -like ($toolset + "*") })
        if ($installed.Count -eq 0) {
            Write-Output "错误: 未安装 MSVC 工具集 $toolset（已安装: $((Get-ChildItem (Join-Path $vsRoot 'VC\Tools\MSVC') -Directory | ForEach-Object Name) -join ', ')）"
            Write-Output "  请经 VS 安装器『单个组件』补装对应 MSVC v141/v142/v143 生成工具后重试"
            exit 1
        }
    }
    $vcvarsVer = if ($toolset) { " -vcvars_ver=$toolset" } else { "" }
    & cmd /c "call `"$vsRoot\VC\Auxiliary\Build\vcvarsall.bat`" x64$vcvarsVer >nul 2>&1 && set" | ForEach-Object {
        # 把 vcvars 环境导入当前 PS 进程:configure/build/install 是独立进程,
        # Ninja 构建期 cl.exe 需要完整 INCLUDE/LIB/PATH 环境
        $eq = $_.IndexOf("=")
        if ($eq -gt 0 -and -not $_.StartsWith("_")) {
            $k = $_.Substring(0, $eq)
            if ($k -ne "PROMPT") { Set-Item -Path ("env:" + $k) -Value $_.Substring($eq + 1) }
        }
    }
} else {
    $cxx = (Get-Command g++ -ErrorAction SilentlyContinue)
    if ($Toolchain -eq "Clang") { $cxx = (Get-Command clang++ -ErrorAction SilentlyContinue) }
    $ConfigureArgs += "-DCMAKE_CXX_COMPILER=$($cxx.Source)"
}
# 控制台输出码页固定为 UTF-8:cl.exe 子进程的 showIncludes/诊断输出编码随控制台 CP 走，
# conpty 终端 CP936 时中文环境会令 cmake 内部按 UTF-8 解码出不一致字节流（2026-12-15
# rules.ninja 失踪案定位，见会话级 GBK/UTF-8 差异）。幂等无害，UTF-8 终端不受影响
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
# 配置失败自动重试一次: 覆盖 Windows 下瞬时文件系统抢占类故障（历史症状为 ninja 报
# CMakeFiles\rules.ninja 找不到，重试兜底；已确证与杀软无关，见 2026-12-15 破案记录）；仍失败则为真实配置错误
$ConfigureOk = $false
for ($attempt = 1; $attempt -le 2 -and -not $ConfigureOk; $attempt++) {
    if ($attempt -gt 1) {
        Write-Output "-- 配置失败，疑似杀软/文件系统瞬时抢占（若见 ninja 报 CMakeFiles\\rules.ninja 找不到即此症），重试一次..."
    }
    & cmake @ConfigureArgs
    $ConfigureOk = ($LASTEXITCODE -eq 0)
}
if (-not $ConfigureOk) {
    Write-Output "错误: cmake 配置失败"
    exit 1
}

Write-Output "-- 开始编译..."
# Ninja 单配置生成器忽略 --config Release，保留以兼容多配置历史的调用习惯
& cmake --build $BuildDir --config Release --parallel $env:NUMBER_OF_PROCESSORS
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 编译失败"
    exit 1
}

Write-Output "-- 开始安装..."
& cmake --install $BuildDir --config Release
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 安装失败"
    exit 1
}

# ============ sl 3.5 compile_commands.json（无需额外步骤） ============
# Ninja 单配置生成器配置阶段原生导出到构建目录，CMakeLists 的 export_compile_commands
# 自定义目标（ALL）在构建期将其复制到源码根目录，供 clangd / run_static_checks.ps1 直接消费

# ============ sl 4. portable zip assembly (merged from scripts\build_zip.ps1) ============
# ---- sl 4.1 parse version / arch / toolset tag from the staged abi_report.txt ----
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

# ---- sl 4.2 bundle VC++ x64 runtime (download once, cache in disk\) ----
# 固定捆绑（无 --noredist 开关）：MSVC 构建必带官方运行时安装包，目标机离线可装
$PkgDir = Join-Path $DiskDir $PkgName
if (Test-Path $PkgDir) { Remove-Item $PkgDir -Recurse -Force }
New-Item -ItemType Directory -Force $PkgDir | Out-Null
Move-Item $StageYomk (Join-Path $PkgDir "yomk")
Remove-Item $StageRoot -Recurse -Force -ErrorAction SilentlyContinue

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
        $redistCache = Join-Path $DiskDir "redist-cache\vc_redist.x64.exe"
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

# ---- sl 4.3 assemble setup / install / uninstall loaders + docs ----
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
#      (a framework installed separately via build_windows.bat --install to another
#      prefix is left untouched)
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
Copy-Item (Join-Path $ScriptDir "scripts\install_env.ps1") (Join-Path $PkgDir "scripts\")
Copy-Item (Join-Path $ScriptDir "scripts\install_env.bat") (Join-Path $PkgDir "scripts\")

# ---- sl 4.4 compress ----
$zipPath = Join-Path $DiskDir "$PkgName.zip"
if (Test-Path $zipPath) { Remove-Item $zipPath -Force }
Compress-Archive -Path $PkgDir -DestinationPath $zipPath
$zipSize = [math]::Round((Get-Item $zipPath).Length / 1MB, 1)

# ============ sl 5. optional --install: staged tree -> install prefix ============
if ($install) {
    # 安装路径决策（交互）:
    #   1. YOMK_PREFIX_PATH 未设置 -> 默认 %LOCALAPPDATA%\yomk，询问允许修改；
    #      最终路径由 install_env.ps1 setx 写入 YOMK_PREFIX_PATH 永久生效
    #   2. 已存在 -> 安装路径固定为其值，仅询问确认，不支持修改，也不写入；
    #      n 取消并提示手动修改 YOMK_PREFIX_PATH 后重跑
    # 读取顺序: 用户级注册表（setx 持久层）优先，回落当前进程环境
    $PrefixPreExisted = $false
    $UserPrefix = [Environment]::GetEnvironmentVariable("YOMK_PREFIX_PATH", "User")
    if (-not $UserPrefix) { $UserPrefix = $env:YOMK_PREFIX_PATH }
    if ($UserPrefix) {
        $PrefixPreExisted = $true
        $InstallPrefix = $UserPrefix.TrimEnd('\')
        Write-Output "-- 检测到已记录的安装路径: YOMK_PREFIX_PATH=$InstallPrefix"
        $answer = Read-Prompt "确认安装到该路径?（已记录路径不支持修改）[Y/n]"
        if ($answer -match '^[nN]') {
            Write-Output "已取消安装（zip 包已产出，可分发或解压后双击 install.bat 手动安装）。"
            Write-Output "更换安装路径请手动修改用户环境变量 YOMK_PREFIX_PATH 后重新运行 --install。"
            exit 1
        }
    } else {
        Write-Output "-- 未检测到 YOMK_PREFIX_PATH，所选安装路径将写入该变量永久生效"
        $InstallPrefix = Read-Prompt "请输入安装路径 [默认: $DefaultInstallPrefix]"
        if (-not $InstallPrefix) { $InstallPrefix = $DefaultInstallPrefix }
    }
    $InstallPrefix = $InstallPrefix.TrimEnd('\')
    Write-Output "-- 安装到: $InstallPrefix"
    # 覆盖式复制（与 cmake --install 同语义:只增改,不清理前缀内陈旧文件）
    New-Item -ItemType Directory -Force $InstallPrefix | Out-Null
    Copy-Item (Join-Path $PkgDir "yomk\*") $InstallPrefix -Recurse -Force
    & (Join-Path $ScriptDir "scripts\install_env.ps1") $InstallPrefix
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 安装后环境配置失败"
        exit 1
    }
    # setx/PATH writes do not propagate back into this session; sync here (idempotent PATH)
    $env:YOMK_PREFIX_PATH = $InstallPrefix
    $env:PATH = "$InstallPrefix\bin;$env:PATH"
}

# ============ sl 6. success banner ============
Write-Output ""
Write-Output "==========================================="
Write-Output " YomkServer 便携包打包完成!"
Write-Output "-------------------------------------------"
Write-Output " 产物:     $zipPath ($zipSize MB)"
Write-Output " 包目录:   $PkgDir (校验用，分发只需 zip)"
Write-Output " 运行时:   $(if (Test-Path (Join-Path $PkgDir 'redist\vc_redist.x64.exe')) { '已捆绑' } else { '目标机联网下载' })"
Write-Output " 指纹:     v$ver / $archTag / $ccTag"
Write-Output " 工具链:   $Toolchain (下游工程请使用相同工具链，MSVC/MinGW 产物 ABI 不通用)"
if ($install) {
    Write-Output "-------------------------------------------"
    Write-Output " 本机安装: $InstallPrefix"
    # 注记与 sl 5 分支对应: 已存在仅确认不改写 / 首次安装 setx 持久化
    $PrefixNote = if ($PrefixPreExisted) { "(已存在，未修改)" } else { "(已写入用户环境，新终端生效)" }
    Write-Output " YOMK_PREFIX_PATH: $($env:YOMK_PREFIX_PATH) $PrefixNote"
    Write-Output " 验证: 新开终端直接运行 ExampleYomkServerInfo 等示例程序"
}
if ($BuildTests -eq "ON") {
    Write-Output "内部测试程序已编译于 $BuildDir\bin（仅供开发验证，不随包部署）"
}
Write-Output "==========================================="
exit 0
