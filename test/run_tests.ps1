# YomkServerPy full test-suite runner (Windows port of test/run_tests.sh - one-to-one
# logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Usage:
#   run_tests.bat                 fast mode (stress scale shrunk to 10000)
#   run_tests.bat --full          full scale (tests' internal defaults, 10 万级投递)
#   run_tests.bat --prefix DIR    test product directory (default <repo>\build\prefix;
#                                 build-msvc-<ver> toolset builds use --prefix
#                                 build-msvc-<ver>\prefix)
#   run_tests.bat --timeout N     per-test timeout seconds (default 300, --full default 900)
# Test product directory: consumes repo-local products only, no system-install fallback:
#   default <repo>\build\prefix; --prefix DIR overrides; missing products error out with
#   the build command (never silently falls back to a system install - avoids running
#   a stale library when multiple product copies are out of sync)
# Behavior (mirrors run_tests.sh):
#   1. Auto-detects lib\pythonX.Y\site-packages under the product dir and sets PYTHONPATH
#   2. Runs the TESTS list one by one (fast->slow, stress last), each test file located by
#      its module subdirectory (TESTS items carry the module prefix), each in its own
#      temp workdir
#   3. Any test failure (non-zero exit / timeout) stops immediately, prints a [FAIL]
#      summary and the log path
#   4. Logs: test\test_logs\<timestamp>\<TestName>.log + summary.log
#   5. Test temp products go to test\test_logs\tmp (injected via YOMK_TEST_TMP_ROOT;
#      tests take the root from the env, standalone runs fall back to the system temp
#      dir); the whole directory is rebuilt at startup and removed on exit (incl.
#      failure/timeout); Ctrl+C may leave tmp behind (no EXIT trap in PS) - the next
#      run rebuilds it anyway
# Test program convention: exit code 0 = all passed, non-zero = failed cases ([FAIL] lines)
# Platform mechanism notes (vs run_tests.sh):
#   - bash timeout -> Process.WaitForExit + Kill, timeout exit code 124 (same as bash timeout)
#   - test files are .py and run by the PATH python interpreter (must match the build
#     interpreter's major.minor version - C extensions are ABI-bound to it)
#   - stdin feeds two newlines then EOF (mirrors the .sh's `printf '\n\n' |`), so
#     demo-style tests' input() pauses auto-continue unattended
#   - PYTHONIOENCODING=utf-8 forces UTF-8 test output: Windows console default codepage
#     is GBK, and logs are captured/decoded as UTF-8 (mirrors the .sh's single UTF-8 stream)
# Param names are lowercase to mirror the CLI flags (--full/--prefix/--timeout);
# PowerShell binding is case-insensitive, so -Full and -full both work.
param(
    [switch]$full,
    [string]$prefix,
    [int]$timeout,
    [switch]$help
)
$ErrorActionPreference = "Stop"

if ($help) {
    Write-Output "用法: run_tests.bat [--full] [--prefix DIR] [--timeout N]"
    Write-Output "  --full       完整规模（默认快速模式: 压测规模缩为 10000）"
    Write-Output "  --prefix DIR 指定测试库产物目录（默认 build\prefix）"
    Write-Output "  --timeout N  单测试超时秒数（默认 300，--full 默认 900）"
    exit 0
}
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoDir = Split-Path -Parent $ScriptDir

if ($full -and $timeout -eq 0) { $timeout = 900 }
if ($timeout -eq 0) { $timeout = 300 }

# python interpreter (PATH; py launcher fallback - must match the build interpreter)
$PyExe = Get-Command python -ErrorAction SilentlyContinue
if ($PyExe) {
    $PyExe = $PyExe.Source
    $PyArgs = @()
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $PyExe = (Get-Command py).Source
    $PyArgs = @("-3")
} else {
    Write-Output "错误: 未找到 python，请安装 python.org 官方安装包（与构建时解释器主次版本一致）"
    exit 1
}

# Test temp root: rebuild whole directory at startup (guards leftovers) + env injection.
# Windows 常态:刚结束的测试文件句柄被 AV/索引器短暂占住 → Remove-Item IOException。
# 重试 3 次（间隔 1s）吸收短暂锁；仍失败则降级继续（本轮新建的 w<N> 前先逐目录清旧，
# 陈旧目录留待后续运行自然清走，不因卫生清理失败而终止测试）
$TestTmpRoot = Join-Path $ScriptDir "test_logs\tmp"
function Remove-TreeResilient {
    param([string]$Path)
    for ($i = 0; $i -lt 3; $i++) {
        try {
            if (Test-Path $Path) { Remove-Item -Recurse -Force $Path -ErrorAction Stop }
            return $true
        } catch [System.IO.IOException], [System.UnauthorizedAccessException] {
            Start-Sleep -Seconds 1
        }
    }
    return -not (Test-Path $Path)
}
if (-not (Remove-TreeResilient $TestTmpRoot)) {
    Write-Output "警告: 测试临时根清理失败（文件被占用），降级继续: $TestTmpRoot"
}
if (-not (Test-Path $TestTmpRoot)) { New-Item -ItemType Directory -Path $TestTmpRoot | Out-Null }
$env:YOMK_TEST_TMP_ROOT = $TestTmpRoot

# ------------- sl 2. test product directory and PYTHONPATH -------------
# Consumes repo-local products only (<repo>\build\prefix, --prefix overrides), no system
# install fallback - avoids testing a stale library when products are out of sync;
# missing products error with the build command (build-first gate: build\prefix already
# holds test products straight from the build, no install step needed)
$buildHint = "cmake -S $RepoDir -B $RepoDir\build -DCMAKE_BUILD_TYPE=Release; cmake --build $RepoDir\build --parallel"

if (-not $prefix) { $prefix = Join-Path $RepoDir "build\prefix" }
if ($prefix.StartsWith("~")) { $prefix = Join-Path $env:USERPROFILE $prefix.Substring(1) }

$siteCandidates = @(Get-ChildItem (Join-Path $prefix "lib\python*") -Directory -ErrorAction SilentlyContinue |
                    ForEach-Object { Join-Path $_.FullName "site-packages" } |
                    Where-Object { Test-Path $_ })
if ($siteCandidates.Count -eq 0) {
    Write-Output "错误: 未找到 $prefix\lib\pythonX.Y\site-packages，请先构建: $buildHint（或用 --prefix 指定产物目录）"
    # 工具集构建目录（build_windows.bat --toolset 的隔离构建 build-msvc-<ver>\prefix）
    # 作为 --prefix 候选列出（对齐 main 分支 run_tests.ps1 的 --bin 候选列举行为）
    $toolsetPrefixes = @(Get-ChildItem (Join-Path $RepoDir "build-msvc-*") -Directory -ErrorAction SilentlyContinue |
                         ForEach-Object { Join-Path $_.FullName "prefix" } |
                         Where-Object { Test-Path (Join-Path $_ "lib") })
    if ($toolsetPrefixes.Count -gt 0) {
        Write-Output "检测到工具集构建产物目录，可用 --prefix 指定:"
        foreach ($p in $toolsetPrefixes) { Write-Output ("       --prefix " + $p) }
    }
    exit 1
}
$PySiteDir = $siteCandidates[0]

# Product check (L13 起新包为唯一 Python 面): per-domain .pyd + pure-python face in place
foreach ($f in @("yomk\boot\YomkBoot.pyd", "yomk\server\__init__.py", "yomk\server\py.typed",
                 "yomk\server\YomkServer.pyd", "yomk\server\builder.py", "yomk\ctx\_version.py",
                 "yomk\msgs\server\ServerMsg.pyd", "yomk\msgs\ctx\ContextMsg.pyd")) {
    if (-not (Test-Path (Join-Path $PySiteDir $f))) {
        Write-Output "错误: 未找到 $PySiteDir\$f，请先构建: $buildHint"
        exit 1
    }
}

$env:PYTHONPATH = "$PySiteDir;$env:PYTHONPATH"
# Windows 控制台默认代码页 GBK，测试输出统一强制 UTF-8（与 .sh 的 UTF-8 单流口径一致），
# 日志捕获与 Select-String/Get-Content 解码均按 UTF-8
$env:PYTHONIOENCODING = "utf-8"
# ------------- el 2 -------------

# Test list: grouped by module, fast->slow, stress last (items carry the module prefix,
# test\<module>\<Name>.py; register new tests here; keep the declared count in sync).
# Current registered total: 29 (guarded below - declaration/list drift fails fast).
$Tests = @(
    # YomkMsg 模块（标准工具层 + 标准内置集）
    "yomk_msg/TestYomkMsg",
    # YomkServer 模块（基础服务框架）
    "yomk_server/TestYomkUmbrella",
    "yomk_server/TestYomkExportSurface",
    "yomk_server/TestYomkPkg",
    "yomk_server/TestYomkService",
    "yomk_server/TestYomkServer",
    "yomk_server/TestYomkAPINotInit",
    "yomk_server/TestYomkAPILifecycle",
    "yomk_server/TestYomkBoot",
    "yomk_server/TestYomkShutdownSeq",
    "yomk_server/TestYomkWeakFunc",
    "yomk_server/TestYomkConcurrency",
    "yomk_server/TestYomkIntegration",
    # YomkContext 模块
    "yomk_context/TestYomkContextCRUD",
    "yomk_context/TestYomkContextCheckerMonitor",
    "yomk_context/TestYomkContextLifecycle",
    "yomk_context/TestYomkContextConcurrency",
    # YomkFunctionPool 模块
    "yomk_function_pool/TestYomkFunctionPoolLifecycle",
    "yomk_function_pool/TestYomkFunctionPoolConcurrency",
    "yomk_function_pool/TestYomkFunctionPoolStress",
    # YomkServerInfo 模块
    "yomk_server_info/TestYomkServerInfoLifecycle",
    # YomkEventLoop 模块
    "yomk_event_loop/TestYomkEventLoopLifecycle",
    "yomk_event_loop/TestYomkEventLoopConcurrency",
    "yomk_event_loop/TestYomkEventLoopStress",
    # YomkLogger 模块
    "yomk_logger/TestYomkLoggerDirect",
    "yomk_logger/TestYomkLoggerLoc",
    "yomk_logger/TestYomkLoggerLifecycle",
    "yomk_logger/TestYomkLoggerConcurrency",
    "yomk_logger/TestYomkLoggerStress"
)

# ------------- sl 2b. declared-count guard -------------
$DeclaredTestCount = 29
if ($Tests.Count -ne $DeclaredTestCount) {
    Write-Output "错误: TESTS 登记数 $($Tests.Count) 与声明总数 $DeclaredTestCount 不一致，登记新测试时须同步更新本文件声明"
    exit 1
}
# ------------- el 2b -------------

# ------------- sl 3. gate check -------------
$Missing = @($Tests | Where-Object { -not (Test-Path (Join-Path $ScriptDir ($_.Replace('/', '\') + ".py"))) })
if ($Missing.Count -gt 0) {
    Write-Output "错误: $ScriptDir 缺少以下测试文件（共 $($Missing.Count) 个）:"
    foreach ($t in $Missing) { Write-Output "   - $t" }
    exit 1
}
# ------------- el 3 -------------

# ------------- sl 4. stress scale -------------
if ($full) {
    Remove-Item Env:YOMK_TEST_STRESS_SCALE -ErrorAction SilentlyContinue
    Write-Output "-- 模式: 完整规模（--full），单测试超时 ${timeout}s"
} else {
    $env:YOMK_TEST_STRESS_SCALE = "10000"
    Write-Output "-- 模式: 快速（YOMK_TEST_STRESS_SCALE=10000，--full 可切完整规模），单测试超时 ${timeout}s"
}
# ------------- el 4 -------------

# Launch one test with two newline-fed stdin lines then EOF, capture stdout/stderr to
# one log file (mirrors the .sh's 2>&1 merge), kill on timeout with exit code 124.
# (Start-Process loses ExitCode with output redirection, so the raw ProcessStartInfo API
# is used; async output drain avoids pipe deadlock.)
function Invoke-Proc {
    param([string]$PyExe, [string[]]$PyArgs, [string]$TestPath, [string]$WorkDir,
          [int]$TimeoutSecs, [string]$OutPath)
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $PyExe
    $psi.Arguments = (($PyArgs + @("`"$TestPath`"")) -join " ")
    $psi.WorkingDirectory = $WorkDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $p = [System.Diagnostics.Process]::Start($psi)
    $p.StandardInput.WriteLine()
    $p.StandardInput.WriteLine()
    $p.StandardInput.Close()
    $sw = [System.Diagnostics.Stopwatch]::StartNew()
    $ot = $p.StandardOutput.ReadToEndAsync()
    $et = $p.StandardError.ReadToEndAsync()
    $code = $p.ExitCode
    if (-not $p.WaitForExit($TimeoutSecs * 1000)) {
        $p.Kill() | Out-Null
        $p.WaitForExit() | Out-Null
        $code = 124
    } else {
        $code = $p.ExitCode
    }
    [System.IO.File]::WriteAllText($OutPath, $ot.Result + $et.Result, [System.Text.Encoding]::UTF8)
    return @{ Code = $code; Elapsed = [int]$sw.Elapsed.TotalSeconds }
}

$LogRoot = Join-Path $ScriptDir ("test_logs\" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $LogRoot | Out-Null
$Summary = Join-Path $LogRoot "summary.log"
$ScaleShown = if ($env:YOMK_TEST_STRESS_SCALE) { $env:YOMK_TEST_STRESS_SCALE } else { "full" }
[System.IO.File]::AppendAllText($Summary, "[MODE] prefix=$prefix scale=$ScaleShown" + "`r`n", [System.Text.Encoding]::UTF8)

Write-Output "-- PYTHONPATH: $PySiteDir"
Write-Output "-- 日志目录:   $LogRoot"
Write-Output "-- 测试总数:   $($Tests.Count)"
Write-Output ""

$Total = $Tests.Count
$Passed = 0
$Idx = 0
$WdSeq = 0
$OverallStart = Get-Date

foreach ($t in $Tests) {
    $Idx++
    $TName = Split-Path -Leaf $t
    $Log = Join-Path $LogRoot "$TName.log"
    $WdSeq++
    $WorkDir = Join-Path $TestTmpRoot "w$WdSeq"
    if (Test-Path $WorkDir) { Remove-Item -Recurse -Force $WorkDir -ErrorAction SilentlyContinue }
    New-Item -ItemType Directory -Path $WorkDir | Out-Null
    Write-Host ("[{0,2}/{1,2}] {2,-32} " -f $Idx, $Total, $TName) -NoNewline
    $r = Invoke-Proc -PyExe $PyExe -PyArgs $PyArgs -TestPath (Join-Path $ScriptDir ($t.Replace('/', '\') + ".py")) `
                     -WorkDir $WorkDir -TimeoutSecs $timeout -OutPath $Log
    Remove-Item -Recurse -Force $WorkDir -ErrorAction SilentlyContinue
    if ($r.Code -eq 0) {
        Write-Output "PASS ($($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[PASS] {0,-32} {1}s" -f $TName, $r.Elapsed) + "`r`n", [System.Text.Encoding]::UTF8)
        $Passed++
    } else {
        $reason = "退出码 $($r.Code)"
        if ($r.Code -eq 124) { $reason = "超时(>${timeout}s)" }
        Write-Output "FAIL ($reason, $($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[FAIL] {0,-32} {1}" -f $TName, $reason) + "`r`n", [System.Text.Encoding]::UTF8)
        Write-Output "-------------------------------------------"
        Write-Output "测试 $t 失败: $reason"
        Write-Output "完整日志: $Log"
        $failLines = @(Select-String -LiteralPath $Log -Encoding UTF8 -Pattern '\[FAIL\]' -ErrorAction SilentlyContinue)
        if ($failLines.Count -gt 0) {
            Write-Output "失败用例（共 $($failLines.Count) 行 [FAIL]，摘要如下）:"
            $failLines | Select-Object -First 20 | ForEach-Object { Write-Output $_.Line }
        } else {
            Write-Output "（无 [FAIL] 行，可能为崩溃/超时，请查看完整日志）"
            Get-Content -LiteralPath $Log -Encoding UTF8 -Tail 30
        }
        Write-Output "-------------------------------------------"
        Remove-Item -Recurse -Force $TestTmpRoot -ErrorAction SilentlyContinue
        exit 1
    }
}
# ------------- el 5 -------------

# ------------- sl 6. result summary -------------
Remove-Item -Recurse -Force $TestTmpRoot -ErrorAction SilentlyContinue
$ElapsedTotal = [int]((Get-Date) - $OverallStart).TotalSeconds
Write-Output ""
Write-Output "==========================================="
Write-Output " YomkServerPy 全量测试通过: $Passed/$Total"
Write-Output " 总耗时: ${ElapsedTotal}s"
Write-Output " 日志目录: $LogRoot"
Write-Output "==========================================="
[System.IO.File]::AppendAllText($Summary, "YomkServerPy 全量测试通过: $Passed/$Total" + "`r`n", [System.Text.Encoding]::UTF8)
exit 0
