# YomkServer Windows one-shot build & install engine (Windows port of build_ubuntu.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is build_windows.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass, so it works on any machine regardless of execution policy
# and stays double-clickable; the shim also keeps the CLI habit aligned with
# build_ubuntu.sh).
# Usage: build_windows.bat [--toolset <ver>]   (interactive; prompts below)
#   --toolset <ver> 指定 MSVC 工具集版本（经 vcvarsall -vcvars_ver 导入，如 14.29/14.44/14.51）。
#                   指定后构建目录隔离为 build-msvc-<ver>，多版本产物互不覆盖；
#                   配合测试运行器的 --bin 参数逐版本验证:
#                     .\test\run_tests.bat   --bin build-msvc-14.29\bin
#                     .\test\run_example.bat --bin build-msvc-14.29\bin
#                   省略时使用默认工具集与 build\ 目录
# Steps (mirroring build_ubuntu.sh):
#   1. Dependency check (cmake; ninja missing -> interactive winget auto-install),
#      toolchain detection (MSVC / MinGW g++ /
#      clang++), interactive selection when multiple
#   2. Interactive install path (default %LOCALAPPDATA%\yomk, mirroring Linux /opt/yomk),
#      interactive internal-tests choice (default OFF, Y to build; tests are build-only,
#      never installed); builds & installs (DLL + Examples)
#   3. compile_commands.json is exported natively by the Ninja generator (single-config,
#      all toolchains) and copied to the source root by the CMakeLists.txt
#      export_compile_commands custom target — no extra step here
#   4. Calls scripts\install_env.ps1 for post-install system config (shared with manual
#      CMake installs so both paths converge to the same result):
#      - validates install (DLL + examples)
#      - setx-persists YOMK_PREFIX_PATH (user level)
#      - appends install bin dir to user PATH (the ldconfig counterpart on Windows)
# Notes:
#   - All toolchains build through the Ninja generator (MSBuild / VS generator and
#     MinGW Makefiles are fully retired); MSVC additionally imports the full compile
#     environment via vcvarsall.bat (Ninja does no VS environment probing on its own)
#   - MSVC and MinGW/g++ products are ABI-incompatible; downstream must use the same
#     toolchain as this install
#   - cmake / C++ toolchains cannot be auto-installed like the Ubuntu script's apt;
#     ninja is the one dependency auto-installable on user consent (winget Ninja-build.Ninja)
param([string]$toolset = "", [string]$installPrefix = "")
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

# ============ sl 2.5 interactive install path ============
# --installprefix 参数指定时跳过交互（打包脚本 build_zip.ps1 安装进暂存目录用）
if ($installPrefix) {
    $InstallPrefix = $installPrefix
    Write-Output "-- 安装路径(参数指定): $InstallPrefix"
} else {
    $InstallPrefix = Read-Prompt "请输入安装路径 [默认: $DefaultInstallPrefix]"
    if (-not $InstallPrefix) { $InstallPrefix = $DefaultInstallPrefix }
}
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
                   "-DCMAKE_INSTALL_PREFIX=$InstallPrefix", "-DYOMK_BUILD_TESTS=$BuildTests")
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
Write-Output "  - 本脚本进程内已叠加 PATH（无法回传你的终端）；当前终端按上方『需手动执行』命令操作，"
Write-Output "    新开终端已由 setx 自动生效，可直接运行 ExampleYomkService 等命令验证安装"
Write-Output "  - Windows 无 ldconfig 机制，下游工程运行时查找 YomkServer.dll 依赖用户 PATH（install_env.ps1 已注册）"
Write-Output "  - CMake 下游引用: find_package(YomkServer) 后链接 YomkServer::YomkServer，"
Write-Output "    需设置 CMAKE_PREFIX_PATH=$InstallPrefix"
if ($BuildTests -eq "ON") {
    # 单配置/多配置生成器统一经 CMAKE_*_OUTPUT_DIRECTORY=$<1:.../bin> 落 <build-dir>\bin
    # （与 Linux run_tests.sh 默认目录一致）
    Write-Output "内部测试程序已编译于 $BuildDir\bin（仅供开发验证，不随安装部署）"
}
exit 0
