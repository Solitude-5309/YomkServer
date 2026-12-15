# YomkServer full test-suite runner (Windows port of test/run_tests.sh - one-to-one
# logic translation; this file must be saved as UTF-8 with BOM so Windows PowerShell
# 5.1 decodes it correctly).
# Usage:
#   run_tests.ps1              fast mode (EventLoop stress scale shrunk to 10000)
#   run_tests.ps1 --full       full scale (tests' internal defaults, ~100k posts)
#   run_tests.ps1 --bin DIR    test exe directory (default build\bin, matching the
#                              single-config build/bin output on Linux)
#   run_tests.ps1 --timeout N  per-test timeout seconds (default 300, --full default 900)
# Behavior (mirrors run_tests.sh):
#   1. Test temp products go to test\test_logs\tmp (injected via YOMK_TEST_TMP_ROOT;
#      tests getenv it, standalone runs fall back to the system temp dir); the whole
#      directory is rebuilt at startup (guards against leftovers from a previous crash)
#   2. Runs 29 tests one by one (fast->slow, stress last), each in its own temp workdir
#   3. Any test failure (non-zero exit / timeout) stops immediately, prints a [FAIL]
#      summary and the log path
#   4. Logs: test\test_logs\<timestamp>\<TestName>.log + summary.log
#   5. On exit (incl. failure) the whole test_logs\tmp directory is removed
# Test program convention: main() returns 0 = all passed, non-zero = failed cases ([FAIL] lines)
# Platform mechanism notes (vs run_tests.sh):
#   - bash timeout -> Process.WaitForExit + Kill, timeout exit code 124 (same as bash timeout)
#   - --sanitizer asan/tsan (GCC instrumentation + setarch ASLR-off) is a Linux-only
#     pipeline; on Windows this script errors out explicitly (mirroring the .sh's
#     platform-dependency error behavior)
#   - Ctrl+C may leave tmp behind (no EXIT trap in PS); the next run rebuilds it anyway
# Param names are lowercase to mirror the CLI flags (--full/--bin/--timeout/--sanitizer);
# PowerShell binding is case-insensitive, so -Full and -full both work.
param(
    [switch]$full,
    [string]$bin,
    [int]$timeout,
    [string]$sanitizer = "off",
    [switch]$help
)
$ErrorActionPreference = "Stop"

# 控制台输出码页固定为 UTF-8:测试 exe 输出 UTF-8 字节流,conpty 终端 CP936 下终端渲染
# 与 PS 解码均会乱码（2026-12-15 rules.ninja 失踪案同源问题）。幂等无害，UTF-8 终端不受影响
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ($help) {
    Write-Output "用法: run_tests.bat [--full] [--bin DIR] [--timeout N] [--sanitizer off]"
    Write-Output "  --full       完整规模（默认快速模式: EventLoop 压测规模缩为 10000）"
    Write-Output "  --bin DIR    指定测试可执行目录（默认 build\bin）"
    Write-Output "  --timeout N  单测试超时秒数（默认 300，--full 默认 900）"
    exit 0
}
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoDir = Split-Path -Parent $ScriptDir

if ($sanitizer -ne "off") {
    Write-Output "错误: --sanitizer 仅支持 off（asan/tsan 依赖 GCC 插桩与 setarch 禁 ASLR，为 Linux 专属链路）"
    exit 1
}
if ($full -and $timeout -eq 0) { $timeout = 900 }
if ($timeout -eq 0) { $timeout = 300 }

# Default test exe directory: multi-config generator output build\bin\Release
if (-not $bin) { $bin = Join-Path $RepoDir "build\bin" }

# Test temp root: rebuild whole directory at startup (guards leftovers) + env injection
$TestTmpRoot = Join-Path $ScriptDir "test_logs\tmp"
if (Test-Path $TestTmpRoot) { Remove-Item -Recurse -Force $TestTmpRoot }
New-Item -ItemType Directory -Path $TestTmpRoot | Out-Null
$env:YOMK_TEST_TMP_ROOT = $TestTmpRoot

# Test list: grouped by module, fast->slow, stress last (1:1 with test/ CMakeLists targets)
$Tests = @(
    # YomkServer 模块
    "TestYomkSimpleThreadPool", "TestYomkWeakFunc", "TestYomkAPINotInit", "TestYomkAPILifecycle",
    "TestYomkBoot", "TestYomkServer", "TestYomkService", "TestYomkShutdownSeq",
    "TestYomkConcurrency", "TestYomkMsg", "TestYomkIntegration",
    # 退出路径（atexit 闸门回归）
    "TestYomkExitPath", "TestYomkExitPathShutdown",
    # ServerInfo 模块
    "TestYomkServerInfoLifecycle",
    # FunctionPool 模块
    "TestYomkFunctionPoolLifecycle", "TestYomkFunctionPoolConcurrency", "TestYomkFunctionPoolStress",
    # Context 模块
    "TestYomkContextCRUD", "TestYomkContextCheckerMonitor", "TestYomkContextLifecycle", "TestYomkContextConcurrency",
    # EventLoop 模块
    "TestYomkEventLoopLifecycle", "TestYomkEventLoopConcurrency", "TestYomkEventLoopStress",
    # Logger 模块（含大量文件 IO 的 stress，压尾）
    "TestYomkLoggerLifecycle", "TestYomkLoggerDirect", "TestYomkLoggerLoc",
    "TestYomkLoggerConcurrency", "TestYomkLoggerStress"
)

# Gate check: directory exists and all test exes present
if (-not (Test-Path $bin)) {
    Write-Output "错误: 测试可执行目录不存在: $bin"
    Write-Output "请先构建（三选一）:"
    Write-Output "  1) 重跑 .\build_windows.bat，在『编译内部测试』处输入 Y（推荐）"
    Write-Output "  2) 在 VS 开发者命令行手动执行:"
    Write-Output "     cmake -S $RepoDir -B $RepoDir\build -DYOMK_BUILD_TESTS=ON && cmake --build $RepoDir\build --parallel"
    # 已构建的工具集目录（build-windows --toolset 产物）作为 --bin 候选列出
    $toolsetBins = @(Get-ChildItem (Join-Path $RepoDir "build-msvc-*") -Directory -ErrorAction SilentlyContinue |
                     ForEach-Object { Join-Path $_.FullName "bin" } | Where-Object { Test-Path $_ })
    if ($toolsetBins.Count -gt 0) {
        Write-Output "  3) 或用 --bin 指定工具集构建产物（检测到以下目录）:"
        foreach ($b in $toolsetBins) { Write-Output ("       --bin " + $b) }
    }
    exit 1
}
$Missing = @($Tests | Where-Object { -not (Test-Path (Join-Path $bin "$_.exe")) })
if ($Missing.Count -gt 0) {
    Write-Output "错误: $bin 缺少以下测试可执行（共 $($Missing.Count) 个）:"
    foreach ($m in $Missing) { Write-Output "   - $m" }
    Write-Output "请先构建（三选一）:"
    Write-Output "  1) 重跑 .\build_windows.bat，在『编译内部测试』处输入 Y（推荐）"
    Write-Output "  2) 在 VS 开发者命令行手动执行:"
    Write-Output "     cmake -S $RepoDir -B $RepoDir\build -DYOMK_BUILD_TESTS=ON && cmake --build $RepoDir\build --parallel"
    # 已构建的工具集目录（build-windows --toolset 产物）作为 --bin 候选列出
    $toolsetBins = @(Get-ChildItem (Join-Path $RepoDir "build-msvc-*") -Directory -ErrorAction SilentlyContinue |
                     ForEach-Object { Join-Path $_.FullName "bin" } | Where-Object { Test-Path $_ })
    if ($toolsetBins.Count -gt 0) {
        Write-Output "  3) 或用 --bin 指定工具集构建产物（检测到以下目录）:"
        foreach ($b in $toolsetBins) { Write-Output ("       --bin " + $b) }
    }
    exit 1
}

# Stress scale: fast mode shrinks EventLoop stress scale; --full keeps tests' internal default
if ($full) {
    Remove-Item Env:YOMK_TEST_STRESS_SCALE -ErrorAction SilentlyContinue
    Write-Output "-- 模式: 完整规模（--full），单测试超时 ${timeout}s"
} else {
    $env:YOMK_TEST_STRESS_SCALE = "10000"
    Write-Output "-- 模式: 快速（YOMK_TEST_STRESS_SCALE=10000，--full 可切完整规模），单测试超时 ${timeout}s"
}

# Launch one test exe with stdin-EOF, capture stdout/stderr to log files, kill on timeout.
# Returns @{ Code; Elapsed; Stdout; Stderr }. (Start-Process loses ExitCode with output
# redirection, so the raw ProcessStartInfo API is used; async output drain avoids pipe
# deadlock; StandardInput.Close() = immediate EOF, mirroring the .sh runners' </dev/null.)
function Invoke-Proc {
    param([string]$Exe, [string]$WorkDir, [int]$TimeoutSecs, [string]$OutPath, [string]$ErrPath)
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $Exe
    $psi.WorkingDirectory = $WorkDir
    $psi.UseShellExecute = $false
    $psi.CreateNoWindow = $true
    $psi.RedirectStandardInput = $true
    $psi.RedirectStandardOutput = $true
    $psi.RedirectStandardError = $true
    $psi.StandardOutputEncoding = [System.Text.Encoding]::UTF8
    $psi.StandardErrorEncoding = [System.Text.Encoding]::UTF8
    $p = [System.Diagnostics.Process]::Start($psi)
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
    [System.IO.File]::WriteAllText($OutPath, $ot.Result)
    [System.IO.File]::WriteAllText($ErrPath, $et.Result)
    return @{ Code = $code; Elapsed = [int]$sw.Elapsed.TotalSeconds }
}

$LogRoot = Join-Path $ScriptDir ("test_logs\" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $LogRoot | Out-Null
$Summary = Join-Path $LogRoot "summary.log"
[System.IO.File]::AppendAllText($Summary, "[MODE] bin=$bin" + "`r`n", [System.Text.Encoding]::UTF8)
Write-Output "-- 测试可执行目录: $bin"
Write-Output "-- 日志目录:       $LogRoot"
Write-Output "-- 测试总数:       $($Tests.Count)"
Write-Output ""

$Total = $Tests.Count
$Passed = 0
$Idx = 0
$WdSeq = 0
$OverallStart = Get-Date

foreach ($t in $Tests) {
    $Idx++
    $Log = Join-Path $LogRoot "$t.log"
    $ErrLog = Join-Path $LogRoot "$t.err.log"
    $WdSeq++
    $WorkDir = Join-Path $TestTmpRoot "w$WdSeq"
    New-Item -ItemType Directory -Path $WorkDir | Out-Null
    Write-Host ("[{0,2}/{1,2}] {2,-32} " -f $Idx, $Total, $t) -NoNewline
    $r = Invoke-Proc -Exe (Join-Path $bin "$t.exe") -WorkDir $WorkDir -TimeoutSecs $timeout -OutPath $Log -ErrPath $ErrLog
    # Merge stderr into the log (mirrors the .sh's 2>&1 single file) and clean the workdir
    $errText = [System.IO.File]::ReadAllText($ErrLog, [System.Text.Encoding]::UTF8)
    [System.IO.File]::AppendAllText($Log, $errText, [System.Text.Encoding]::UTF8)
    Remove-Item -LiteralPath $ErrLog -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $WorkDir -ErrorAction SilentlyContinue
    if ($r.Code -eq 0) {
        Write-Output "PASS ($($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[PASS] {0,-32} {1}s" -f $t, $r.Elapsed) + "`r`n", [System.Text.Encoding]::UTF8)
        $Passed++
    } else {
        $reason = "退出码 $($r.Code)"
        if ($r.Code -eq 124) { $reason = "超时(>${timeout}s)" }
        Write-Output "FAIL ($reason, $($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[FAIL] {0,-32} {1}" -f $t, $reason) + "`r`n", [System.Text.Encoding]::UTF8)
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

Remove-Item -Recurse -Force $TestTmpRoot -ErrorAction SilentlyContinue
$ElapsedTotal = [int]((Get-Date) - $OverallStart).TotalSeconds
Write-Output ""
Write-Output "==========================================="
Write-Output " YomkServer 全量测试通过: $Passed/$Total"
Write-Output " 总耗时: ${ElapsedTotal}s"
Write-Output " 日志目录: $LogRoot"
Write-Output "==========================================="
[System.IO.File]::AppendAllText($Summary, "YomkServer 全量测试通过: $Passed/$Total" + "`r`n", [System.Text.Encoding]::UTF8)
exit 0
