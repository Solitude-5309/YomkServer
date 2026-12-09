# YomkServer Windows one-shot build & install engine (Windows port of build_ubuntu.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is build_windows.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass, so it works on any machine regardless of execution policy
# and stays double-clickable; the shim also keeps the CLI habit aligned with
# build_ubuntu.sh).
# Usage: build_windows.bat [--toolset <ver>]   (interactive; prompts below)
#   --toolset <ver> 指定 MSVC 工具集版本（-vcvars_ver 语法，如 14.29/14.44/14.51）。
#                   指定后构建目录隔离为 build-msvc-<ver>，多版本产物互不覆盖；
#                   配合测试运行器的 --bin 参数逐版本验证:
#                     .\test\run_tests.bat   --bin build-msvc-14.29\bin
#                     .\test\run_example.bat --bin build-msvc-14.29\bin
#                   省略时使用默认工具集与 build\ 目录
# Steps (mirroring build_ubuntu.sh):
#   1. Dependency check (cmake), toolchain detection (MSVC / MinGW g++ / clang++),
#      interactive selection when multiple
#   2. Interactive install path (default %LOCALAPPDATA%\yomk, mirroring Linux /opt/yomk),
#      interactive internal-tests choice (default OFF, Y to build; tests are build-only,
#      never installed); builds & installs (DLL + Examples)
#   3. Calls scripts\install_env.ps1 for post-install system config (shared with manual
#      CMake installs so both paths converge to the same result):
#      - validates install (DLL + examples)
#      - setx-persists YOMK_PREFIX_PATH (user level)
#      - appends install bin dir to user PATH (the ldconfig counterpart on Windows)
# Notes:
#   - MSVC and MinGW/g++ products are ABI-incompatible; downstream must use the same
#     toolchain as this install
#   - Windows cannot auto-install dependencies like the Ubuntu script (apt); missing
#     tools print install hints instead
param([string]$toolset = "")
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = if ($toolset) { Join-Path $ScriptDir ("build-msvc-" + $toolset) } else { Join-Path $ScriptDir "build" }
$DefaultInstallPrefix = Join-Path $env:LOCALAPPDATA "yomk"
$ExampleTargets = @("ExampleYomkService", "ExampleYomkFunctionPool", "ExampleYomkContext",
                    "ExampleYomkEventLoop", "ExampleYomkLogger")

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
    Write-Output "   - 编译器:   MSVC (cl.exe)，由 CMake Visual Studio 生成器定位"
} elseif ($Toolchain -eq "MinGW") {
    Write-Output "   - 编译器:   g++ (MinGW-w64)"
} else {
    Write-Output "   - 编译器:   clang++"
}
Write-Output ("   - " + (& cmake --version | Select-Object -First 1))
Write-Output "-- 完整环境指纹将在 cmake 配置阶段输出并生成 abi_report.txt 随库安装"

# ============ sl 2.5 interactive install path ============
$InstallPrefix = Read-Prompt "请输入安装路径 [默认: $DefaultInstallPrefix]"
if (-not $InstallPrefix) { $InstallPrefix = $DefaultInstallPrefix }
$InstallPrefix = $InstallPrefix.TrimEnd('\')
Write-Output "-- 安装路径: $InstallPrefix"

# ============ sl 2.7 interactive internal-tests choice ============
# non-interactive (EOF) answers "" -> OFF, mirroring the .sh runner's fallback
$answer = Read-Prompt "是否编译框架内部测试？输入 Y 编译，直接回车默认不编译 [y/N]"
$BuildTests = if ($answer -match '^[yY]') { "ON" } else { "OFF" }
Write-Output "-- 编译内部测试: $BuildTests"

# ============ sl 3. configure, build, install ============
# Installing under the user directory needs no elevation, unlike the Ubuntu script's
# sudo cmake --install
Write-Output "-- 开始配置..."
# 生成器切换防护（非破坏式）:旧 build/ 缓存为其他生成器时,提示手动删除后重跑,
# 不自动清空——build/ 内可能有用户自留的产物
$cacheGenPath = Join-Path $BuildDir "CMakeCache.txt"
if (Test-Path $cacheGenPath) {
    $genLine = (Select-String -LiteralPath $cacheGenPath -Pattern "CMAKE_GENERATOR:INTERNAL=(.+)" | Select-Object -First 1).Matches[0].Groups[1].Value
    $wantGen = if ($Toolchain -eq "MSVC") { "Ninja" } elseif ($Toolchain -eq "MinGW") { "MinGW Makefiles" } else { "Ninja" }
    if ($genLine -ne $wantGen) {
        Write-Output "错误: build\ 缓存的生成器（$genLine）与本轮工具链所需（$wantGen）不一致。"
        Write-Output "请手动删除 $BuildDir 目录后重新运行本脚本。"
        exit 1
    }
}
if ($Toolchain -eq "MSVC") {
    # MSVC 经 Ninja 单配置生成器构建——与 Linux 流程完全对齐:build/ 导出
    # compile_commands.json（clang-tidy/clangd 前置物）、产物落 <build-dir>\bin。
    # vcvars 将 cl.exe 置入 PATH（Ninja 无 VS 自动探测,与 VS 生成器不同）
    $vsRoot = ""
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $vsRoot = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
    }
    if (-not $vsRoot -or -not (Test-Path (Join-Path $vsRoot "VC\Auxiliary\Build\vcvarsall.bat"))) {
        Write-Output "错误: 未找到 Visual Studio（含 C++ 工具链），无法配置 Ninja 构建"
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
    & cmake -S $ScriptDir -B $BuildDir -G Ninja -DCMAKE_BUILD_TYPE=Release "-DCMAKE_INSTALL_PREFIX=$InstallPrefix" "-DYOMK_BUILD_TESTS=$BuildTests"
} else {
    # MinGW / clang++: pin the MinGW Makefiles generator (single-config, exports
    # compile_commands.json like Linux) so a locally installed VS does not make
    # CMake default to the Visual Studio generator and pick cl.exe;
    # requires mingw32-make (bundled with MinGW-w64)
    $cxx = (Get-Command g++ -ErrorAction SilentlyContinue)
    if ($Toolchain -eq "Clang") { $cxx = (Get-Command clang++ -ErrorAction SilentlyContinue) }
    $make = (Get-Command mingw32-make -ErrorAction SilentlyContinue)
    if (-not $make) { $make = (Get-Command make -ErrorAction SilentlyContinue) }
    if (-not $make) {
        Write-Output "错误: 未找到 mingw32-make，请安装 MinGW-w64 工具链"
        exit 1
    }
    & cmake -S $ScriptDir -B $BuildDir -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release `
        "-DCMAKE_CXX_COMPILER=$($cxx.Source)" "-DCMAKE_MAKE_PROGRAM=$($make.Source)" `
        "-DCMAKE_INSTALL_PREFIX=$InstallPrefix" "-DYOMK_BUILD_TESTS=$BuildTests"
}
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: cmake 配置失败"
    exit 1
}

Write-Output "-- 开始编译..."
& cmake --build $BuildDir --parallel $env:NUMBER_OF_PROCESSORS
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 编译失败"
    exit 1
}

Write-Output "-- 开始安装..."
& cmake --install $BuildDir
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 安装失败"
    exit 1
}

# ============ sl 4. post-install system config (shared script) ============
# Validation / env var / PATH logic lives in scripts\install_env.ps1, shared by this
# script and manual CMake installs so both converge (counterpart of install_env.sh)
Write-Output "-- 执行安装后系统级配置（环境变量 / 用户 PATH / 安装校验）..."
& (Join-Path $ScriptDir "scripts\install_env.ps1") $InstallPrefix
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 安装后环境配置失败"
    exit 1
}
# setx/PATH writes do not propagate back into this session; sync here (idempotent PATH)
$env:YOMK_PREFIX_PATH = $InstallPrefix
$env:PATH = "$InstallPrefix\bin;$env:PATH"

# ============ sl 5. success banner ============
Write-Output ""
Write-Output "==========================================="
Write-Output " YomkServer 安装成功!"
Write-Output "-------------------------------------------"
Write-Output " 安装路径:         $InstallPrefix"
Write-Output " YOMK_PREFIX_PATH: $env:YOMK_PREFIX_PATH (已 setx 持久化，新终端生效)"
Write-Output " 工具链:           $Toolchain (下游工程请使用相同工具链，MSVC/MinGW 产物 ABI 不通用)"
Write-Output " 产物:             $InstallPrefix\bin\YomkServer.dll"
Write-Output " 环境指纹报告:     $InstallPrefix\share\YomkServer\abi_report.txt"
Write-Output " 示例程序列表（安装于 $InstallPrefix\bin，可直接运行）:"
foreach ($t in $ExampleTargets) { Write-Output "   - $t.exe" }
Write-Output "==========================================="
Write-Output ""
Write-Output "说明:"
Write-Output "  - 当前终端已立即生效（PATH 已叠加），可直接运行 ExampleYomkService 等命令验证安装"
Write-Output "  - Windows 无 ldconfig 机制，下游工程运行时查找 YomkServer.dll 依赖用户 PATH（install_env.ps1 已注册）"
Write-Output "  - CMake 下游引用: find_package(YomkServer) 后链接 YomkServer::YomkServer，"
Write-Output "    需设置 CMAKE_PREFIX_PATH=$InstallPrefix"
if ($BuildTests -eq "ON") {
    # Ninja 单配置输出落 <build-dir>\bin（与 Linux run_tests.sh 默认目录一致）
    Write-Output "内部测试程序已编译于 $BuildDir\bin（仅供开发验证，不随安装部署）"
}
exit 0
