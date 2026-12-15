# ExtensionTemplate Windows one-shot build & install engine (Windows port of build_ubuntu.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is build_windows.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass, so it works on any machine regardless of execution policy;
# the shim also keeps the CLI habit aligned with build_ubuntu.sh).
# Usage: build_windows.bat [--toolset <ver>]   (interactive; prompts below)
#   --toolset <ver> 指定 MSVC 工具集版本（经 vcvarsall -vcvars_ver 导入，如 14.29/14.44/14.51）。
#                   指定后构建目录隔离为 build-msvc-<ver>，多版本产物互不覆盖；
#                   工具链需与 YomkServer 安装时一致（MSVC/MinGW 产物 ABI 不通用）
# Steps (mirroring build_ubuntu.sh):
#   1. Dependency check (cmake; ninja missing -> interactive winget auto-install),
#      toolchain detection (MSVC / MinGW g++ /
#      clang++), interactive selection when multiple; all toolchains build through the
#      Ninja generator (MSBuild / VS generator and MinGW Makefiles fully retired; MSVC
#      imports the compile environment via vcvarsall.bat first — Ninja does no VS
#      environment probing on its own)
#   2. Interactive YomkServer install path (default from env YOMK_PREFIX_PATH) and
#      extension install path (default = YomkServer prefix: the extension installs
#      together with the framework, mirroring the .sh script's two prompts)
#   3. cmake configure (CMAKE_PREFIX_PATH points at YomkServer) -> build --target install;
#      then registers the extension lib dir to the user PATH (Windows counterpart of the
#      .sh's ld.so.conf append + ldconfig refresh; the framework's bin dir is already
#      registered by its own install_env.ps1 when the extension shares the prefix)
#   4. Interactive test-program choice (default ON, mirroring the .sh's [Y/n]); the test
#      builds in a nested tree build\test (parity with the .sh's TEST_BUILD_DIR,
#      build-only, never installed)
# Notes:
#   - MSVC and MinGW/g++ products are ABI-incompatible; downstream must use the same
#     toolchain as the YomkServer install
#   - Windows has no ldconfig; runtime lookup of extension.dll depends on the user PATH
#     (registered in step 3), so downstream programs find it without manual setup
param([string]$toolset = "")
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = if ($toolset) { Join-Path $ScriptDir ("build-msvc-" + $toolset) } else { Join-Path $ScriptDir "build" }
# 测试程序复用扩展根下唯一的构建目录（build\test），test\ 下不再生成 build/
$TestBuildDir = Join-Path $BuildDir "test"

# Prompt helper: interactive console -> Read-Host (nicely echoed);
# redirected stdin (CI pipes) -> [Console]::ReadLine, EOF -> default.
# Mirrors the .sh runners' `read -p ... || true` EOF tolerance.
function Read-Prompt {
    param([string]$PromptText)
    if ([Console]::IsInputRedirected) {
        $v = [Console]::ReadLine()
        if ($null -eq $v) { return "" }
        return $v.TrimEnd()
    }
    return (Read-Host $PromptText)
}

# 路径规范化（镜像 .sh 的 _normalize_path）：展开 ~ 开头、相对路径补全为绝对路径
function Resolve-UserPath {
    param([string]$Path)
    if (-not $Path) { return "" }
    if ($Path.StartsWith("~")) { $Path = $HOME + $Path.Substring(1) }
    if (-not [IO.Path]::IsPathRooted($Path)) { $Path = Join-Path (Get-Location).Path $Path }
    return $Path.TrimEnd('\')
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
    Write-Output "未找到 ninja（本机工程统一使用 Ninja 生成器，不再依赖 MSBuild）"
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
# MSVC: native Windows toolchain. Priority: MSVC > MinGW g++ > clang++; interactive pick
# when several are present. Candidates are @{Key; Desc} records.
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
# invalid input (non-numeric / out of range) falls back to candidate 1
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
    Write-Output "   - 注意: 非 MSVC 工具链产物与 MSVC 产物 ABI 不通用，须与 YomkServer 安装时使用的工具链一致"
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

# ============ sl 2.5 interactive YomkServer install path ============
if (-not $env:YOMK_PREFIX_PATH) {
    Write-Output "警告: 未检测到环境变量 YOMK_PREFIX_PATH，可能未通过 build_windows.bat 安装 YomkServer，请手动输入安装路径"
}
$YomkServerPath = Read-Prompt "请输入 YomkServer 安装路径 [默认: ${env:YOMK_PREFIX_PATH}; 未配置则无默认]"
if (-not $YomkServerPath) { $YomkServerPath = $env:YOMK_PREFIX_PATH }
$YomkServerPath = Resolve-UserPath $YomkServerPath
if (-not $YomkServerPath) {
    Write-Output "错误: 未指定 YomkServer 安装路径"
    exit 1
}
Write-Output "-- YomkServer 安装路径: $YomkServerPath"

# ============ sl 2.7 interactive extension install path ============
# 扩展库与 YomkServer 安装到一起（镜像 .sh 的第二个询问，默认同取 YOMK_PREFIX_PATH）
$InstallDir = Read-Prompt "请输入扩展安装路径 [默认: ${env:YOMK_PREFIX_PATH}; 未配置则无默认]"
if (-not $InstallDir) { $InstallDir = $env:YOMK_PREFIX_PATH }
$InstallDir = Resolve-UserPath $InstallDir
if (-not $InstallDir) {
    Write-Output "错误: 未指定扩展安装路径"
    exit 1
}
Write-Output "-- 扩展安装路径: $InstallDir"

# ============ sl 2.9 interactive test-program choice ============
# 默认编译（镜像 .sh 的 BUILD_TEST=${BUILD_TEST:-y}）；non-interactive (EOF) 答案 "" 亦落 ON
$answer = Read-Prompt "是否编译测试程序？直接回车默认编译，输入 n 跳过 [Y/n]"
$BuildTests = if ($answer -match '^[nN]') { "OFF" } else { "ON" }
Write-Output "-- 编译测试程序: $BuildTests"

# ============ sl 3. configure, build, install ============
# 清除历史运行可能遗留的暂存安装目录（镜像 .sh 的 rm -rf build/install）——其中陈旧的
# 包配置/头文件会经 find_package 缓存（extension_DIR）或目录搜索遮蔽真实安装路径
$StagedInstall = Join-Path $BuildDir "install"
if (Test-Path $StagedInstall) { Remove-Item $StagedInstall -Recurse -Force }

Write-Output "-- 开始配置..."
# 生成器切换防护（非破坏式）: 旧 build\ 缓存为其他生成器时，提示手动删除后重跑，
# 不自动清空——build\ 内可能有用户自留的产物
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
                   "-DCMAKE_INSTALL_PREFIX=$InstallDir", "-DCMAKE_PREFIX_PATH=$YomkServerPath")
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
# CMakeFiles\rules.ninja 找不到，与重试双兜底）；仍失败则为真实配置错误。
# 环境变量 YOMK_DEBUG_TRYCOMPILE=1 时追加 --debug-trycompile，保留 try_compile 暂存目录
# 供诊断（正常使用不受影响）
$DebugTryCompileArgs = if ($env:YOMK_DEBUG_TRYCOMPILE -eq "1") { @("--debug-trycompile") } else { @() }
$ConfigureOk = $false
for ($attempt = 1; $attempt -le 2 -and -not $ConfigureOk; $attempt++) {
    if ($attempt -gt 1) {
        Write-Output "-- 配置失败，疑似杀软/文件系统瞬时抢占（若见 ninja 报 CMakeFiles\\rules.ninja 找不到即此症），重试一次..."
    }
    # 合并成单数组再调用（PS 5.1 对原生命令双数组 splat 会碎参）
    & cmake @($ConfigureArgs + $DebugTryCompileArgs)
    $ConfigureOk = ($LASTEXITCODE -eq 0)
}
if (-not $ConfigureOk) {
    Write-Output "错误: cmake 配置失败"
    exit 1
}

Write-Output "-- 开始编译安装..."
& cmake --build $BuildDir --config Release --parallel $env:NUMBER_OF_PROCESSORS --target install
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 编译失败"
    exit 1
}

# ============ sl 3.5 register extension DLL dir to user PATH ============
# Windows 无 ldconfig 机制（对应 .sh 的 /etc/ld.so.conf.d/yomk.conf 追加 + ldconfig 刷新）:
# 扩展 DLL 的运行时查找依赖用户 PATH。扩展 DLL 随框架布局落 bin\（框架安装时该目录已由
# 其 install_env.ps1 注册）；lib\ 仅含导入库与 CMake 包配置，无需注册
$BinDir = Join-Path $InstallDir "bin"
if (Test-Path (Join-Path $BinDir "extension.dll")) {
    $userPath = [Environment]::GetEnvironmentVariable("PATH", "User")
    if ($userPath -notlike "*$BinDir*") {
        [Environment]::SetEnvironmentVariable("PATH", "$BinDir;$userPath", "User")
        Write-Output "-- 扩展 DLL 目录已写入用户 PATH（新终端生效）: $BinDir"
    } else {
        Write-Output "-- 用户 PATH 已包含扩展 DLL 目录，跳过: $BinDir"
    }
    # setx/PATH 写入不回传本会话，手动叠加使当前进程立即可用
    if ($env:PATH -notlike "*$BinDir*") { $env:PATH = "$BinDir;$env:PATH" }
} else {
    Write-Output "警告: 未找到 $BinDir\extension.dll，跳过 PATH 注册（安装布局可能变化，请检查）"
}

# ============ sl 4. optional test-program build (build\test) ============
if ($BuildTests -eq "ON") {
    Write-Output "-- 编译测试程序..."
    # -U 清除上次运行缓存下来的包定位（extension_DIR/YomkServer_DIR），强制按本次
    # CMAKE_PREFIX_PATH 重新查找，避免 find_package 钉死在陈旧安装目录（镜像 .sh）
    $TestArgs = @("-S", (Join-Path $ScriptDir "test"), "-B", $TestBuildDir, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                  "-DCMAKE_PREFIX_PATH=$InstallDir;$YomkServerPath", "-Uextension_DIR", "-UYomkServer_DIR")
    if ($Toolchain -ne "MSVC") {
        # 非 MSVC 工具链同样显式指定编译器（MSVC 沿用 vcvars 导入的 cl.exe 环境）
        $cxx = (Get-Command g++ -ErrorAction SilentlyContinue)
        if ($Toolchain -eq "Clang") { $cxx = (Get-Command clang++ -ErrorAction SilentlyContinue) }
        $TestArgs += "-DCMAKE_CXX_COMPILER=$($cxx.Source)"
    }
    & cmake @TestArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 测试程序 cmake 配置失败"
        exit 1
    }
    & cmake --build $TestBuildDir --config Release --parallel $env:NUMBER_OF_PROCESSORS
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 测试程序编译失败"
        exit 1
    }
}

# ============ sl 5. success banner ============
Write-Output ""
Write-Output "==========================================="
Write-Output " extension 编译安装成功!"
Write-Output "-------------------------------------------"
Write-Output " 安装路径:           $InstallDir"
Write-Output " YomkServer 前置路径: $YomkServerPath"
Write-Output " 工具链:             $Toolchain (须与 YomkServer 安装时一致，MSVC/MinGW 产物 ABI 不通用)"
Write-Output " 产物:               $InstallDir\lib\extension.dll"
Write-Output "==========================================="
Write-Output ""
if ($BuildTests -eq "ON") {
    Write-Output "运行测试程序验证（新终端 PATH 已注册扩展 DLL 与框架 bin；当前终端可手动叠加后直接运行）:"
    Write-Output "    cmd:        set PATH=$BinDir;%PATH%"
    Write-Output "                $TestBuildDir\TestExtension.exe"
    Write-Output "    PowerShell: `$env:PATH = `"$BinDir;`$env:PATH`""
    Write-Output "                $TestBuildDir\TestExtension.exe"
}
Write-Output "说明:"
Write-Output "  - 下游工程 CMake 引用: find_package(extension REQUIRED) 后链接 extension::extension，"
Write-Output "    需设置 CMAKE_PREFIX_PATH=$InstallDir（扩展头文件与 YomkServer 共用 include 根 <prefix>/include）"
Write-Output "  - Windows 无 ldconfig，extension.dll 的运行时查找依赖用户 PATH（本脚本已注册 lib 目录，"
Write-Output "    新开终端生效）"
exit 0
