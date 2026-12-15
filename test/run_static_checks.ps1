# YomkServer static check runner (Windows port of test/run_static_checks.sh - one-to-one
# logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1; pairs with
# run_tests.ps1: dynamic tests + static checks).
# Usage:
#   run_static_checks.ps1              run both cppcheck + clang-tidy
#   run_static_checks.ps1 --cppcheck   cppcheck only
#   run_static_checks.ps1 --tidy       clang-tidy only
# Behavior (mirrors run_static_checks.sh):
#   1. cppcheck: full scan of src (all Modules) + include, zero-warning acceptance for
#      warning/style/performance/portability/information (--error-exitcode=1); prints the
#      file list first; full verbose log to disk; warning lines summarized after the scan
#      (.sh filters them line-by-line in real time - no line-buffered tee on Windows)
#   2. clang-tidy: check set aligned with _YOMK_TIDY_CHECKS in test/yomk_server/CMakeLists.txt,
#      per-file scan of all src translation units ([i/N] progress + per-file [FAIL] mark),
#      --warnings-as-errors strict gate, header-filter limited to this repo's headers
#   3. Any tool warning -> [FAIL] summary + non-zero exit; all clean -> [PASS]
#   4. Logs: test\test_logs\<timestamp>\cppcheck.log + clang-tidy.log + summary.log
# Dependencies: cppcheck, clang-tidy (error with install hints when missing) and the repo
# root compile_commands.json (exported natively by the Ninja generator during CMake
# configure and copied to the source root by the export_compile_commands build target)
# Platform mechanism notes:
#   - The .sh's libstdc++ -isystem injection self-heal is Linux-only (clang probing GCC
#     headers); on Windows clang-tidy consumes the MSVC args in compile_commands.json
#     directly, no injection needed
#   - All Windows toolchains build through the Ninja generator (single-config, natively
#     exports compile_commands.json), same as Linux — no VS multi-config workaround needed
#   - Install hints switch from apt to winget/choco
# Param names are lowercase to mirror the CLI flags (--cppcheck/--tidy);
# PowerShell binding is case-insensitive, so -Tidy and -tidy both work.
param([switch]$cppcheck, [switch]$tidy, [switch]$help)
$ErrorActionPreference = "Stop"

# 控制台输出码页固定为 UTF-8:cppcheck/clang-tidy 子进程经管道直接 & 调用,PS 5.1 按
# [Console]::OutputEncoding 解码其输出——conpty 终端 CP936 时工具输出的 UTF-8 中文字节
# （源码注释回显、诊断消息）会乱码（2026-12-15 rules.ninja 失踪案同源问题）。幂等无害
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ($help) {
    Write-Output "用法: run_static_checks.bat [--cppcheck] [--tidy]"
    Write-Output "  --cppcheck   仅跑 cppcheck"
    Write-Output "  --tidy       仅跑 clang-tidy"
    Write-Output "  （默认双跑 cppcheck + clang-tidy）"
    exit 0
}
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoDir = Split-Path -Parent $ScriptDir

# Build-time source path entry points (aligned with YOMK_SERVER_* in the top CMakeLists.txt)
$SrcDir = Join-Path $RepoDir "src"
$IncludeRoot = Join-Path $RepoDir "include"

if (-not $cppcheck -and -not $tidy) { $cppcheck = $true; $tidy = $true }

if ($cppcheck -and -not (Get-Command cppcheck -ErrorAction SilentlyContinue)) {
    Write-Output "错误: 未找到 cppcheck，请先安装: winget install cppcheck.cppcheck 或 choco install cppcheck"
    exit 1
}
if ($tidy) {
    if (-not (Get-Command clang-tidy -ErrorAction SilentlyContinue)) {
        Write-Output "错误: 未找到 clang-tidy，请先安装: winget install LLVM.LLVM 或 choco install llvm"
        exit 1
    }
    # 与 Linux 侧 run_static_checks.sh 一致:文件缺失即报错 + 一句构建命令提示,
    # 不做自愈/额外工具——构建由用户正常 CMake 配置+构建完成（Ninja 单配置生成器
    # 配置阶段原生导出，构建期经 export_compile_commands 目标复制到仓库根）
    $ccPath = Join-Path $RepoDir "compile_commands.json"
    if (-not (Test-Path $ccPath)) {
        Write-Output "错误: $RepoDir\compile_commands.json 不存在，请先运行 .\build_windows.bat 完成一次构建后重试。"
        exit 1
    }
}

$Failed = 0

# Logs: test_logs/<timestamp>/cppcheck.log + clang-tidy.log + summary.log
$LogRoot = Join-Path $ScriptDir ("test_logs\" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $LogRoot | Out-Null
$Summary = Join-Path $LogRoot "summary.log"
Write-Output "-- 日志目录: $LogRoot"

# PS 5.1: native stderr lines arrive as ErrorRecords (source prefix + formatted position
# blocks);还原为原始文本行,报告/日志保持与 .sh 的 2>&1 tee 同形态
function Convert-NativeOutput {
    param([object[]]$Items)
    $lines = @()
    foreach ($i in $Items) {
        if ($i -is [System.Management.Automation.ErrorRecord]) {
            $lines += [string]$i.Exception.Message
        } else {
            $lines += [string]$i
        }
    }
    return ,$lines
}

# ---------- cppcheck: zero-warning acceptance over the whole library sources ----------
# -I include is the header include base dir (#include "yomk/..." resolves against it);
# suppressions align with the cppcheck target in test/yomk_server/CMakeLists.txt
if ($cppcheck) {
    Write-Output "-- cppcheck 检测文件清单（src + include，排除 build/ 生成物）:"
    $Files = @(Get-ChildItem -Recurse -Path $SrcDir, $IncludeRoot -Include *.cpp, *.h, *.hpp |
        Where-Object { $_.FullName -notmatch '\\build\\' } | Sort-Object FullName)
    foreach ($f in $Files) {
        Write-Output ("--   " + $f.FullName.Substring($RepoDir.Length + 1))
    }
    Write-Output "-- cppcheck 开始扫描（共 $($Files.Count) 个文件，完整 verbose 日志落盘，告警行扫描结束后汇总）..."
    $CppcheckOut = Join-Path $LogRoot "cppcheck.log"
    $args = @(
        "--enable=warning,style,performance,portability,information",
        "--std=c++17", "--language=c++", "--verbose", "-j$env:NUMBER_OF_PROCESSORS",
        "--inline-suppr", "--suppress=missingInclude", "--suppress=noExplicitConstructor",
        # 信息类提示为新版 cppcheck 专属（分支数上限/checkers 报告），Linux 侧版本不产生，平台分支豁免
        "--suppress=normalCheckLevelMaxBranches", "--suppress=checkersReport",
        "--suppress=useStlAlgorithm", "--suppress=unmatchedSuppression",
        "--template=gcc",
        "-I", $IncludeRoot, "-I", $SrcDir,
        "--error-exitcode=1",
        $SrcDir, $IncludeRoot
    )
    # stderr is part of cppcheck's report stream (mirrors the .sh's 2>&1 tee);
    # PS 5.1 promotes native stderr to ErrorRecords, which aborts under
    # $ErrorActionPreference=Stop - temporarily downgrade around the native call
    $prevEap = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    $out = & cppcheck @args 2>&1
    $rc = $LASTEXITCODE
    $ErrorActionPreference = $prevEap
    # PS 5.1 stderr 行以 ErrorRecord 承载（含来源前缀与位置块），还原为原始文本行
    $out = @(Convert-NativeOutput $out)
    [System.IO.File]::WriteAllLines($CppcheckOut, @($out | ForEach-Object { "$_" }), (New-Object System.Text.UTF8Encoding($false)))
    if ($rc -ne 0) {
        Write-Output "[FAIL] cppcheck 检出告警（退出码 $rc）:"
        $out | Where-Object { $_ -match 'warning:|performance:|portability:|style:|information:|error:' } |
            Select-Object -First 20 | ForEach-Object { Write-Output $_ }
        [System.IO.File]::AppendAllText($Summary, "[FAIL] cppcheck 退出码 $rc" + "`r`n", [System.Text.Encoding]::UTF8)
        $Failed = 1
    } else {
        Write-Output "[PASS] cppcheck 零告警"
        [System.IO.File]::AppendAllText($Summary, "[PASS] cppcheck 零告警" + "`r`n", [System.Text.Encoding]::UTF8)
    }
}

# ---------- clang-tidy: per-file scan of src + this repo's headers ----------
# Check set is the _YOMK_TIDY_CHECKS verbatim string (exclusions are calibrated, e.g.
# bugprone-macro-parentheses from framework macro conventions); keep aligned with
# test/yomk_server/CMakeLists.txt when modifying
if ($tidy) {
    $TidyFiles = @(Get-ChildItem -Recurse -Path $SrcDir -Include *.cpp | Sort-Object FullName)
    $TidyTotal = $TidyFiles.Count
    Write-Output "-- clang-tidy 扫描 src 全部编译单元（共 $TidyTotal 个，检查集: _YOMK_TIDY_CHECKS）..."
    $TidyOut = Join-Path $LogRoot "clang-tidy.log"
    $TidyFail = 0
    if (Test-Path $TidyOut) { Remove-Item -LiteralPath $TidyOut }
    $TidyIdx = 0
    # 检查集为 _YOMK_TIDY_CHECKS 原串 + 两条版本漂移豁免:VS 自带 clang-tidy(20.x)较
    # Linux 校准版本新增的两项检查——unchecked operator[]（18+ 新增）与 exceptions 诊断
    # （析构内诊断宏的潜在抛出分析），Linux 侧旧版不产生,属平台工具链差异豁免
    $Checks = "bugprone-*,-bugprone-macro-parentheses,-bugprone-easily-swappable-parameters,-bugprone-exception-escape,cppcoreguidelines-*,-cppcoreguidelines-owning-memory,-cppcoreguidelines-macro-usage,-cppcoreguidelines-pro-bounds-array-to-pointer-decay,-cppcoreguidelines-special-member-functions,-cppcoreguidelines-explicit-virtual-functions,-cppcoreguidelines-non-private-member-variables-in-classes,-cppcoreguidelines-avoid-non-const-global-variables,-cppcoreguidelines-avoid-do-while,clang-analyzer-*,performance-*,-performance-unnecessary-value-param,portability-*,-cppcoreguidelines-pro-bounds-avoid-unchecked-container-access,-clang-diagnostic-exceptions"
    foreach ($f in $TidyFiles) {
        $TidyIdx++
        Write-Output ("-- [{0}/{1}] {2}" -f $TidyIdx, $TidyTotal, $f.FullName.Substring($RepoDir.Length + 1))
        # PS 5.1: native stderr -> ErrorRecords aborts under EAP=Stop; downgrade locally
        $prevEap = $ErrorActionPreference
        $ErrorActionPreference = "Continue"
        # 注意:PS 变量名大小写不敏感,捕获变量不可命名 $tidyOut(与日志路径 $tidyOut 冲突)
        $tidyCapture = & clang-tidy -p $RepoDir --checks=$Checks --header-filter='.*/(include|src)/.*' --warnings-as-errors='*' $f.FullName 2>&1
        $ErrorActionPreference = $prevEap
        # 同 cppcheck:ErrorRecord 还原为原始文本行（避免 PS 格式化位置块污染日志）
        # 累加模式:每文件报告追加落盘（Set-Content 会覆盖前序文件）
    [System.IO.File]::AppendAllText($TidyOut, ((@(Convert-NativeOutput $tidyCapture) | ForEach-Object { "$_" }) -join "`r`n") + "`r`n", [System.Text.Encoding]::UTF8)
        if ($LASTEXITCODE -ne 0) {
            Write-Output ("    [FAIL] " + $f.FullName.Substring($RepoDir.Length + 1) + " 检出告警或编译错误")
            $TidyFail = 1
        }
    }
    if ($TidyFail -ne 0) {
        Write-Output "[FAIL] clang-tidy 检出告警:"
        Get-Content -LiteralPath $TidyOut -Encoding UTF8 | Where-Object { $_ -match 'warning:|error:' } |
            Select-Object -First 20 | ForEach-Object { Write-Output $_ }
        [System.IO.File]::AppendAllText($Summary, "[FAIL] clang-tidy 告警" + "`r`n", [System.Text.Encoding]::UTF8)
        $Failed = 1
    } else {
        Write-Output "[PASS] clang-tidy 零告警"
        [System.IO.File]::AppendAllText($Summary, "[PASS] clang-tidy 零告警" + "`r`n", [System.Text.Encoding]::UTF8)
    }
}

if ($Failed -ne 0) {
    Write-Output "==========================================="
    Write-Output " 静态代码检查未通过（日志目录: $LogRoot）"
    Write-Output "==========================================="
    [System.IO.File]::AppendAllText($Summary, "YomkServer 静态代码检查未通过" + "`r`n", [System.Text.Encoding]::UTF8)
    exit 1
}
Write-Output "==========================================="
Write-Output " 静态代码检查全部通过（日志目录: $LogRoot）"
Write-Output "==========================================="
[System.IO.File]::AppendAllText($Summary, "YomkServer 静态代码检查全部通过" + "`r`n", [System.Text.Encoding]::UTF8)
exit 0
