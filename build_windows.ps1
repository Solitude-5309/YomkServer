# YomkServerPy Windows one-shot build & install engine (Windows port of build_ubuntu.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is build_windows.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass, so it works on any machine regardless of execution policy
# and stays double-clickable; the shim also keeps the CLI habit aligned with
# build_ubuntu.sh).
# Usage: build_windows.bat [--toolset <ver>]   (interactive; prompts below)
#   --toolset <ver> 指定 MSVC 工具集版本（-vcvars_ver 语法，如 14.29/14.44/14.51）。
#                   指定后构建目录隔离为 build-msvc-<ver>，多版本产物互不覆盖；
#                   配合测试运行器的 --prefix 参数逐版本验证:
#                     .\test\run_tests.bat --prefix build-msvc-14.29\prefix
#                   省略时使用默认工具集与 build\ 目录
# Steps (mirroring build_ubuntu.sh):
#   1. Dependency check (cmake/python/cython + Python.h + readerwriterlock):
#      pip 类依赖（cython/readerwriterlock）缺失时可交互自动 pip 安装（与 .sh 口径一致）；
#      系统级依赖（cmake/python/编译工具链）无法自动安装，报错给安装提示
#      （Windows 无 apt，对齐 main 分支 build_windows.ps1 的处理方式）
#   2. Toolchain detection (MSVC / MinGW gcc / clang++), interactive pick when several
#   3. Interactive install path (default %LOCALAPPDATA%\yomk, mirroring Linux /opt/yomk);
#      fixed Release build; builds & installs (yomk 命名空间包 + per-domain .pyd)
#   4. Calls scripts\install_env.ps1 for post-install system config (shared with manual
#      CMake installs so both paths converge to the same result):
#      - validates install (yomk 包七域 import 冒烟)
#      - setx-persists YOMK_PREFIX_PATH (user level)
#      - prepends install site-packages dir to user PYTHONPATH (the profile.d counterpart
#        on Windows: 新开任意终端免 source 直接 import yomk.*)
# Notes:
#   - Python C 扩展绑定构建时解释器主次版本（X.Y），运行解释器须与构建时一致
#     （abi_report.txt 环境指纹报告双平台生成，随库安装于 share\YomkServerPy\abi_report.txt）
#   - 测试为运行时面（.py），不随本脚本编译——产物落 build\prefix，
#     构建完成后直接 .\test\run_tests.bat 即测（构建即可测，无需 install）
param([string]$toolset = "")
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

# 原生命令统一经 cmd 层执行（stderr 重定向写在 cmd 命令串里）:
# PS 5.1 在控制台宿主 + $ErrorActionPreference=Stop 下，stderr 一经 PS 层重定向
# （2>$null / 2>&1 / *>），首条 stderr 输出即升级为终止 NativeCommandError
# （cython 把版本号打在 stderr，探测必触发），且该行为随宿主模式漂移——重定向
# 管道宿主下不复现（非交互验证漏网）。cmd 层重定向让 PS 进程收不到 stderr 记录，
# 宿主模式无关。返回二元组 [输出行数组, 退出码]
function Invoke-NativeCmd {
    param([string]$CmdText)
    $out = & cmd.exe /d /s /c $CmdText
    return ,@(@($out), $LASTEXITCODE)
}

# ============ sl 1. dependency check ============
# 分两档（对齐 build_ubuntu.sh 的 missing_pkgs/missing_pips）:
#   - 系统级命令（cmake/python）缺失 -> 报错给安装提示（Windows 无 apt 自动安装）
#   - pip 类依赖（cython/readerwriterlock）缺失 -> 交互询问自动 pip 安装（默认 Y）
$MissingPkgs = @()
$MissingPips = @()

if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) { $MissingPkgs += "cmake" }

# python 命令检测:优先 PATH 中的 python，回退 py 启动器（python.org 安装默认不带 python.exe 入 PATH 时）
# PyExe/PyArgs 拆分后统一以 & $PyExe @PyArgs <args> 形态调用（py 启动器带 -3 参数）
$PyExe = ""
$PyArgs = @()
if (Get-Command python -ErrorAction SilentlyContinue) {
    $PyExe = (Get-Command python).Source
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $PyExe = (Get-Command py).Source
    $PyArgs = @("-3")
}
if (-not $PyExe) { $MissingPkgs += "python" }
$PyCmdTail = ($PyArgs -join ' ')

if ($PyExe) {
    # Cython 检测与 CMake 侧同语义:解释器模块调用（cython.exe 装在 user-site Scripts
    # 且不在 PATH 时 Get-Command cython 会误判缺失）
    $rc = (Invoke-NativeCmd ('"{0}" {1} -m cython --version >nul 2>nul' -f $PyExe, $PyCmdTail))[1]
    if ($rc -ne 0) { $MissingPips += "cython" }
    # Python 开发头文件（Python.h，编译 C 扩展必需；python.org Windows 安装器自带）
    $hdrCode = "import sysconfig, os, sys; sys.exit(0 if os.path.exists(os.path.join(sysconfig.get_paths()['include'], 'Python.h')) else 1)"
    $rc = (Invoke-NativeCmd ('"{0}" {1} -c "{2}" >nul 2>nul' -f $PyExe, $PyCmdTail, $hdrCode))[1]
    if ($rc -ne 0) { $MissingPkgs += "python-dev(Python.h)" }
    # Python 运行时依赖（YomkServerPy import readerwriterlock）
    $rc = (Invoke-NativeCmd ('"{0}" {1} -c "import readerwriterlock" >nul 2>nul' -f $PyExe, $PyCmdTail))[1]
    if ($rc -ne 0) { $MissingPips += "readerwriterlock" }
}

if ($MissingPkgs.Count -eq 0 -and $MissingPips.Count -eq 0) {
    Write-Output "-- 依赖检查通过: cmake, python, Python.h, cython, readerwriterlock 均已安装"
} else {
    Write-Output "-- 检测到缺失以下依赖:"
    foreach ($p in $MissingPkgs) { Write-Output "   - $p" }
    foreach ($p in $MissingPips) { Write-Output "   - $p (pip)" }

    if ([Console]::IsInputRedirected) {
        Write-Output "错误: 非交互环境无法自动安装依赖，请手动执行:"
        foreach ($p in $MissingPips) { Write-Output ("   python -m pip install {0}" -f $p) }
        exit 1
    }
    $answer = Read-Prompt "是否自动安装缺失的 pip 依赖（$($MissingPips -join ', ')）？[Y/n]，默认: Y "
    if ($answer -match '^[nN]') {
        Write-Output "已取消自动安装，请手动执行以下命令后重新运行本脚本:"
        foreach ($p in $MissingPips) { Write-Output ("   python -m pip install {0}" -f $p) }
        exit 1
    }
    if ($MissingPips.Count -gt 0) {
        Write-Output "-- 开始自动安装依赖: $($MissingPips -join ', ')"
        & $PyExe @PyArgs -m pip install @MissingPips
        if ($LASTEXITCODE -ne 0) { Write-Output "错误: 依赖安装失败"; exit 1 }
        # 安装后再次校验（与检测同语义:解释器模块调用）
        & $PyExe @PyArgs -c "import cython, readerwriterlock"
        if ($LASTEXITCODE -ne 0) { Write-Output "错误: 依赖 cython/readerwriterlock 安装后仍不可用"; exit 1 }
        Write-Output "-- 依赖安装完成"
    }
    if ($MissingPkgs.Count -gt 0) {
        Write-Output "错误: 系统级依赖无法自动安装（Windows 无 apt），请手动安装后重新运行:"
        if ($MissingPkgs -contains "cmake") { Write-Output "   - cmake: winget install Kitware.CMake 或 https://cmake.org/download/" }
        if ($MissingPkgs -contains "python") { Write-Output "   - python: winget install Python.Python.3.12 或 https://www.python.org/downloads/" }
        if (($MissingPkgs | Where-Object { $_ -like "python-dev*" }).Count -gt 0) {
            Write-Output "   - Python.h 缺失: 重装 python.org 官方安装包（默认自带头文件），勿用嵌入式发行版(embeddable)"
        }
        exit 1
    }
}

# ============ sl 1.5 toolchain detection ============
# MSVC: native Windows toolchain, the CMake Ninja generator + vcvars locates VS on its
# own. Priority: MSVC > MinGW gcc > clang++; interactive pick when several are present.
$Candidates = @()
$MsvcPath = ""
$vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
if (Get-Command cl -ErrorAction SilentlyContinue) {
    $MsvcPath = "(PATH 中的 cl.exe，开发者命令行环境)"
} else {
    $inst = ""
    if (Test-Path $vswhere) {
        $inst = (Invoke-NativeCmd ('"{0}" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>nul' -f $vswhere))[0] |
            Select-Object -First 1
    }
    # vswhere 查询为空时的兜底:glob 约定安装根（覆盖 VS 未注册/绿色部署等 vswhere
    # 查询不到的场景），按目录名倒序取最新
    if (-not $inst) {
        $inst = @(Get-ChildItem "C:\Program Files\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvarsall.bat",
                           "C:\Program Files (x86)\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvarsall.bat" `
                           -ErrorAction SilentlyContinue |
                  ForEach-Object { Split-Path (Split-Path (Split-Path (Split-Path $_.FullName)) ) } |
                  Sort-Object -Descending | Select-Object -First 1)
        if ($inst.Count -gt 0) { $inst = $inst[0] } else { $inst = "" }
    }
    # validate via vcvarsall.bat presence (filters hint text when nothing matches)
    if ($inst -and (Test-Path (Join-Path $inst "VC\Auxiliary\Build\vcvarsall.bat"))) {
        $MsvcPath = $inst
    }
}
if ($MsvcPath) {
    $Candidates += @{ Key = "MSVC"; Desc = "MSVC (Visual Studio: $MsvcPath)" }
}
if (Get-Command gcc -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "MinGW"; Desc = "MinGW-w64 gcc (" + (Get-Command gcc).Source + ")" }
}
if (Get-Command clang -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "Clang"; Desc = "clang (" + (Get-Command clang).Source + ")" }
}
if ($Candidates.Count -eq 0) {
    Write-Output "错误: 未检测到任何 C 编译工具链（Python C 扩展编译必需），请安装其一:"
    Write-Output "   - Visual Studio 2022+ (含 C++ 桌面开发工作负载): https://visualstudio.microsoft.com/"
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
    Write-Output "   - 注意: 非 MSVC 工具链产物与 MSVC 产物 ABI 不通用，运行解释器请使用相同工具链构建的 .pyd"
}

# ============ sl 2. build environment detection ============
Write-Output "-- 检测编译环境..."
Write-Output "   - 系统:     Windows $env:PROCESSOR_ARCHITECTURE"
if ($Toolchain -eq "MSVC") {
    Write-Output "   - 编译器:   MSVC (cl.exe)，由 vcvars + Ninja 生成器定位"
} elseif ($Toolchain -eq "MinGW") {
    Write-Output "   - 编译器:   gcc (MinGW-w64)"
} else {
    Write-Output "   - 编译器:   clang"
}
Write-Output ("   - Python:   " + ((Invoke-NativeCmd ('"{0}" {1} --version 2>&1' -f $PyExe, $PyCmdTail))[0] -join ' '))
Write-Output ("   - Cython:   " + ((Invoke-NativeCmd ('"{0}" {1} -m cython --version 2>&1' -f $PyExe, $PyCmdTail))[0] -join ' '))
Write-Output ("   - " + (& cmake --version | Select-Object -First 1))
Write-Output "-- abi_report.txt 环境指纹将在 cmake 配置阶段输出并生成 abi_report.txt 随库安装（与 Linux 口径一致）"

# ============ sl 2.5 interactive install path ============
$InstallPrefix = Read-Prompt "请输入安装路径 [默认: $DefaultInstallPrefix]"
if (-not $InstallPrefix) { $InstallPrefix = $DefaultInstallPrefix }
$InstallPrefix = $InstallPrefix.TrimEnd('\')
Write-Output "-- 安装路径: $InstallPrefix"

# ============ sl 3. configure, build, install ============
# Installing under the user directory needs no elevation, unlike the Ubuntu script's
# sudo cmake --install
Write-Output "-- 开始配置..."
# 生成器切换防护（非破坏式）:旧 build\ 缓存为其他生成器时,提示手动删除后重跑,
# 不自动清空——build\ 内可能有用户自留的产物
$cacheGenPath = Join-Path $BuildDir "CMakeCache.txt"
if (Test-Path $cacheGenPath) {
    $genLine = (Select-String -LiteralPath $cacheGenPath -Pattern "CMAKE_GENERATOR:INTERNAL=(.+)" | Select-Object -First 1).Matches[0].Groups[1].Value
    $wantGen = if ($Toolchain -eq "MinGW") { "MinGW Makefiles" } else { "Ninja" }
    if ($genLine -ne $wantGen) {
        Write-Output "错误: $BuildDir 缓存的生成器（$genLine）与本轮工具链所需（$wantGen）不一致。"
        Write-Output "请手动删除 $BuildDir 目录后重新运行本脚本。"
        exit 1
    }
}
if ($Toolchain -eq "MSVC") {
    # MSVC 经 Ninja 单配置生成器构建——与 Linux 流程完全对齐:build\ 导出
    # compile_commands.json（clang-tidy/clangd 前置物）、产物落 <build-dir>\prefix。
    # vcvars 将 cl.exe 置入 PATH（Ninja 无 VS 自动探测,与 VS 生成器不同）
    $vsRoot = ""
    if (Get-Command cl -ErrorAction SilentlyContinue) {
        # 开发者命令行环境:环境已就绪，无需 vcvars 导入
        $vsRoot = $null
    } else {
        if (Test-Path $vswhere) {
            $vsRoot = (Invoke-NativeCmd ('"{0}" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>nul' -f $vswhere))[0] |
                Select-Object -First 1
        }
        if (-not $vsRoot) {
            # 同 sl 1.5 的 glob 兜底（VS 未注册/绿色部署等 vswhere 查询不到的场景）
            $vsRoot = @(Get-ChildItem "C:\Program Files\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvarsall.bat",
                               "C:\Program Files (x86)\Microsoft Visual Studio\*\*\VC\Auxiliary\Build\vcvarsall.bat" `
                               -ErrorAction SilentlyContinue |
                        ForEach-Object { Split-Path (Split-Path (Split-Path (Split-Path $_.FullName)) ) } |
                        Sort-Object -Descending | Select-Object -First 1)
            if ($vsRoot.Count -gt 0) { $vsRoot = $vsRoot[0] } else { $vsRoot = "" }
        }
        if ($vsRoot -and -not (Test-Path (Join-Path $vsRoot "VC\Auxiliary\Build\vcvarsall.bat"))) { $vsRoot = "" }
    }
    if ($vsRoot -eq "" -and -not (Get-Command cl -ErrorAction SilentlyContinue)) {
        Write-Output "错误: 未找到 Visual Studio（含 C 工具链），无法配置 Ninja 构建"
        exit 1
    }
    # 指定工具集版本时先校验已安装（VC/Tools/MSVC/<版本前缀>），给出友好错误
    if ($toolset -and $vsRoot) {
        $installed = @(Get-ChildItem (Join-Path $vsRoot "VC\Tools\MSVC") -Directory -ErrorAction SilentlyContinue |
                       Where-Object { $_.Name -like ($toolset + "*") })
        if ($installed.Count -eq 0) {
            Write-Output "错误: 未安装 MSVC 工具集 $toolset（已安装: $((Get-ChildItem (Join-Path $vsRoot 'VC\Tools\MSVC') -Directory | ForEach-Object Name) -join ', ')）"
            Write-Output "  请经 VS 安装器『单个组件』补装对应 MSVC v141/v142/v143 生成工具后重试"
            exit 1
        }
    }
    if ($vsRoot) {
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
    }
    # ninja 定位:vcvars 通常已置入 PATH；缺失时回退 VS 自带 ninja（glob 取最新），
    # 再缺失则报错给安装提示（winget/choco）
    $ninjaArgs = @()
    $ninja = Get-Command ninja -ErrorAction SilentlyContinue
    if (-not $ninja -and $vsRoot) {
        $bundled = @(Get-ChildItem (Join-Path $vsRoot "Common7\IDE\CommonExtensions\Microsoft\CMake\Ninja\ninja.exe") -ErrorAction SilentlyContinue)
        if ($bundled.Count -gt 0) { $ninja = $bundled[0] }
    }
    if (-not $ninja) {
        Write-Output "错误: 未找到 ninja，请安装: winget install Ninja-build.Ninja 或 choco install ninja"
        exit 1
    }
    $ninjaArgs = "-DCMAKE_MAKE_PROGRAM=$($ninja.Source)"
    & cmake -S $ScriptDir -B $BuildDir -G Ninja $ninjaArgs -DCMAKE_BUILD_TYPE=Release "-DCMAKE_INSTALL_PREFIX=$InstallPrefix"
} else {
    # MinGW / clang: pin the MinGW Makefiles generator (single-config, exports
    # compile_commands.json like Linux) so a locally installed VS does not make
    # CMake default to the Visual Studio generator and pick cl.exe;
    # requires mingw32-make (bundled with MinGW-w64)
    $cc = (Get-Command gcc -ErrorAction SilentlyContinue)
    if ($Toolchain -eq "Clang") { $cc = (Get-Command clang -ErrorAction SilentlyContinue) }
    $make = (Get-Command mingw32-make -ErrorAction SilentlyContinue)
    if (-not $make) { $make = (Get-Command make -ErrorAction SilentlyContinue) }
    if (-not $make) {
        Write-Output "错误: 未找到 mingw32-make，请安装 MinGW-w64 工具链"
        exit 1
    }
    & cmake -S $ScriptDir -B $BuildDir -G "MinGW Makefiles" -DCMAKE_BUILD_TYPE=Release `
        "-DCMAKE_C_COMPILER=$($cc.Source)" "-DCMAKE_MAKE_PROGRAM=$($make.Source)" `
        "-DCMAKE_INSTALL_PREFIX=$InstallPrefix"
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
# Validation / env var / PYTHONPATH logic lives in scripts\install_env.ps1, shared by this
# script and manual CMake installs so both converge (counterpart of install_env.sh)
Write-Output "-- 执行安装后系统级配置（环境变量 / PYTHONPATH / 安装校验）..."
& (Join-Path $ScriptDir "scripts\install_env.ps1") $InstallPrefix
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 安装后环境配置失败"
    exit 1
}
# setx/PYTHONPATH writes do not propagate back into this session; sync here (idempotent)
$env:YOMK_PREFIX_PATH = $InstallPrefix

# ============ sl 5. success banner ============
$SiteDir = @(Get-ChildItem (Join-Path $InstallPrefix "lib\python*") -Directory -ErrorAction SilentlyContinue |
             ForEach-Object { Join-Path $_.FullName "site-packages" } | Where-Object { Test-Path $_ })
$PySite = if ($SiteDir.Count -gt 0) { $SiteDir[0] } else { "$InstallPrefix\lib\pythonX.Y\site-packages" }
if ($env:PYTHONPATH -notlike "*$PySite*") { $env:PYTHONPATH = "$PySite;$env:PYTHONPATH" }

Write-Output ""
Write-Output "==========================================="
Write-Output " YomkServerPy 安装成功!"
Write-Output "-------------------------------------------"
Write-Output " 安装路径:         $InstallPrefix"
Write-Output " YOMK_PREFIX_PATH: $env:YOMK_PREFIX_PATH (已 setx 持久化，新终端生效)"
Write-Output " PYTHONPATH:       $PySite"
Write-Output " 工具链:           $Toolchain (运行解释器须与构建时 Python 主次版本一致)"
Write-Output " 环境指纹报告:     $InstallPrefix\share\YomkServerPy\abi_report.txt"
Write-Output " 新包命名空间包（安装于 $PySite\yomk）:"
foreach ($d in @("boot", "server", "ctx", "event_loop", "fn_pool", "log", "srv_info")) {
    Write-Output "   - yomk/$d/"
}
Write-Output "   - yomk/msgs/{server,ctx,event_loop,fn_pool,log,srv_info}/"
Write-Output " 示例（不随库安装，位于源码树 examples\ 目录，进入源码目录直接运行）:"
foreach ($e in @("ExampleYomkService", "ExampleYomkContext", "ExampleYomkEventLoop",
                 "ExampleYomkFunctionPool", "ExampleYomkLogger", "ExampleYomkServerInfo")) {
    Write-Output "   - examples\$e.py"
}
Write-Output "==========================================="
Write-Output ""
Write-Output "新开任意终端即可直接使用（无需手动 source）:"
Write-Output "  - echo %YOMK_PREFIX_PATH% 查看安装路径"
Write-Output "  - python -c 'import yomk.server; import yomk.msgs.server' 验证安装"
# 工具集隔离构建（--toolset）时产物落 build-msvc-<ver>\prefix，测试运行器需 --prefix 指向
$TestCmd = if ($toolset) { ".\test\run_tests.bat --prefix $BuildDir\prefix" } else { ".\test\run_tests.bat" }
Write-Output "  - $TestCmd 运行全量测试（构建即可测，消费 $(if ($toolset) { $BuildDir } else { "$ScriptDir\build" })\prefix 产物）"
# 按当前 shell 给出对应写法（cmd 的 set ...;%VAR% 形态在 PowerShell 里 %VAR% 不展开）
Write-Output "当前终端立即生效请执行（按你的 shell 选一种）:"
Write-Output "  PowerShell:"
Write-Output ('    $env:YOMK_PREFIX_PATH = "' + $InstallPrefix + '"')
Write-Output ('    $env:PYTHONPATH = "' + $PySite + '"   # 如已有其他 PYTHONPATH 条目，值改为 "<site>;$env:PYTHONPATH"')
Write-Output "  cmd:"
Write-Output "    set YOMK_PREFIX_PATH=$InstallPrefix"
Write-Output "    set PYTHONPATH=$PySite;%PYTHONPATH%"
exit 0
