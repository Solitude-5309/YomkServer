# YomkServer example runner (Windows port of test/run_example.sh - one-to-one logic
# translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Usage:
#   run_example.ps1             default mode (run all examples, per-example timeout 300s)
#   run_example.ps1 --bin DIR   example exe directory (default build\bin, Linux-aligned)
#   run_example.ps1 --timeout N per-example timeout seconds (default 300)
#   run_example.ps1 Name...     run only the named examples (multiple allowed)
# Behavior (mirrors run_example.sh):
#   1. Runs 6 examples one by one (examples exit via getchar() on Enter; stdin is closed
#      immediately so they hit EOF and return normally - mirrors </dev/null)
#   2. Each example runs in its own temp workdir to avoid log clobbering
#   3. Any failure (non-zero exit / timeout) stops immediately with [FAIL] summary
#   4. Logs: test\test_logs\<timestamp>_example\<Name>.log + summary.log
#   5. On exit (incl. failure) test_logs\tmp is removed entirely
# Example program convention: main() returns 0 = demo ran without exceptions
# Param names are lowercase to mirror the CLI flags (--bin/--timeout);
# PowerShell binding is case-insensitive, so -Bin and -bin both work.
param(
    [string]$bin,
    [int]$timeout,
    [switch]$help,
    [Parameter(Position = 0, ValueFromRemainingArguments = $true)][string[]]$names
)
$ErrorActionPreference = "Stop"

# 控制台输出码页固定为 UTF-8:示例 exe 输出 UTF-8 字节流,conpty 终端 CP936 下终端渲染
# 与 PS 解码均会乱码（2026-12-15 rules.ninja 失踪案同源问题）。幂等无害，UTF-8 终端不受影响
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

if ($help) {
    Write-Output "用法: run_example.bat [--bin DIR] [--timeout N] [名字...]"
    Write-Output "  --bin DIR    指定示例可执行目录（默认 build\bin）"
    Write-Output "  --timeout N  单示例超时秒数（默认 300）"
    Write-Output "  [名字...]    只跑指定示例（如 ExampleYomkService，支持多个）"
    exit 0
}
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoDir = Split-Path -Parent $ScriptDir
if (-not $bin) { $bin = Join-Path $RepoDir "build\bin" }
if ($timeout -eq 0) { $timeout = 300 }
if ($bin.EndsWith("\")) { $bin = $bin.TrimEnd('\') }

# Example list: 1:1 with examples/ CMakeLists targets
$Examples = @("ExampleYomkContext", "ExampleYomkEventLoop", "ExampleYomkFunctionPool",
              "ExampleYomkLogger", "ExampleYomkServerInfo", "ExampleYomkService")

# Selected examples (all if none given; validate names to catch typos, mirroring .sh)
if ($names) {
    $RunList = @()
    foreach ($want in $names) {
        if ($Examples -notcontains $want) {
            Write-Output "错误: 未知示例 '$want'（可选: $($Examples -join ' ')）"
            exit 1
        }
        $RunList += $want
    }
} else {
    $RunList = $Examples
}

# Gate check: directory exists and selected exes present
if (-not (Test-Path $bin)) {
    Write-Output "错误: 示例可执行目录不存在: $bin"
    Write-Output "请先构建（三选一）:"
    Write-Output "  1) 重跑 .\build_windows.bat（示例默认随构建产出）"
    Write-Output "  2) 在 VS 开发者命令行手动执行:"
    Write-Output "     cmake -S $RepoDir -B $RepoDir\build && cmake --build $RepoDir\build --config Release --parallel"
    # 已构建的工具集目录（build-windows --toolset 产物）作为 --bin 候选列出
    $toolsetBins = @(Get-ChildItem (Join-Path $RepoDir "build-msvc-*") -Directory -ErrorAction SilentlyContinue |
                     ForEach-Object { Join-Path $_.FullName "bin" } | Where-Object { Test-Path $_ })
    if ($toolsetBins.Count -gt 0) {
        Write-Output "  3) 或用 --bin 指定工具集构建产物（检测到以下目录）:"
        foreach ($b in $toolsetBins) { Write-Output ("       --bin " + $b) }
    }
    exit 1
}
$Missing = @($RunList | Where-Object { -not (Test-Path (Join-Path $bin "$_.exe")) })
if ($Missing.Count -gt 0) {
    Write-Output "错误: $bin 缺少以下示例可执行（共 $($Missing.Count) 个）:"
    foreach ($m in $Missing) { Write-Output "   - $m" }
    Write-Output "请先构建（三选一）:"
    Write-Output "  1) 重跑 .\build_windows.bat（示例默认随构建产出）"
    Write-Output "  2) 在 VS 开发者命令行手动执行:"
    Write-Output "     cmake -S $RepoDir -B $RepoDir\build && cmake --build $RepoDir\build --config Release --parallel"
    # 已构建的工具集目录（build-windows --toolset 产物）作为 --bin 候选列出
    $toolsetBins = @(Get-ChildItem (Join-Path $RepoDir "build-msvc-*") -Directory -ErrorAction SilentlyContinue |
                     ForEach-Object { Join-Path $_.FullName "bin" } | Where-Object { Test-Path $_ })
    if ($toolsetBins.Count -gt 0) {
        Write-Output "  3) 或用 --bin 指定工具集构建产物（检测到以下目录）:"
        foreach ($b in $toolsetBins) { Write-Output ("       --bin " + $b) }
    }
    exit 1
}

# Example temp root: rebuild whole directory at startup + env injection
$TestTmpRoot = Join-Path $ScriptDir "test_logs\tmp"
if (Test-Path $TestTmpRoot) { Remove-Item -Recurse -Force $TestTmpRoot }
New-Item -ItemType Directory -Path $TestTmpRoot | Out-Null
$env:YOMK_TEST_TMP_ROOT = $TestTmpRoot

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

$LogRoot = Join-Path $ScriptDir ("test_logs\" + (Get-Date -Format "yyyyMMdd_HHmmss") + "_example")
New-Item -ItemType Directory -Path $LogRoot | Out-Null
$Summary = Join-Path $LogRoot "summary.log"
[System.IO.File]::AppendAllText($Summary, "[MODE] bin=$bin timeout=${timeout}s" + "`r`n", [System.Text.Encoding]::UTF8)
Write-Output "-- 示例可执行目录: $bin"
Write-Output "-- 日志目录:       $LogRoot"
Write-Output "-- 示例总数:       $($RunList.Count) （单示例超时 ${timeout}s）"
Write-Output ""

$Total = $RunList.Count
$Passed = 0
$Idx = 0
$WdSeq = 0
$OverallStart = Get-Date

foreach ($e in $RunList) {
    $Idx++
    $Log = Join-Path $LogRoot "$e.log"
    $ErrLog = Join-Path $LogRoot "$e.err.log"
    $WdSeq++
    $WorkDir = Join-Path $TestTmpRoot "w$WdSeq"
    New-Item -ItemType Directory -Path $WorkDir | Out-Null
    Write-Host ("[{0,2}/{1,2}] {2,-32} " -f $Idx, $Total, $e) -NoNewline
    $r = Invoke-Proc -Exe (Join-Path $bin "$e.exe") -WorkDir $WorkDir -TimeoutSecs $timeout -OutPath $Log -ErrPath $ErrLog
    $errText = [System.IO.File]::ReadAllText($ErrLog, [System.Text.Encoding]::UTF8)
    [System.IO.File]::AppendAllText($Log, $errText, [System.Text.Encoding]::UTF8)
    Remove-Item -LiteralPath $ErrLog -ErrorAction SilentlyContinue
    Remove-Item -Recurse -Force $WorkDir -ErrorAction SilentlyContinue
    if ($r.Code -eq 0) {
        Write-Output "PASS ($($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[PASS] {0,-32} {1}s" -f $e, $r.Elapsed) + "`r`n", [System.Text.Encoding]::UTF8)
        $Passed++
    } else {
        $reason = "退出码 $($r.Code)"
        if ($r.Code -eq 124) { $reason = "超时(>${timeout}s)" }
        Write-Output "FAIL ($reason, $($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[FAIL] {0,-32} {1}" -f $e, $reason) + "`r`n", [System.Text.Encoding]::UTF8)
        Write-Output "-------------------------------------------"
        Write-Output "示例 $e 失败: $reason"
        Write-Output "完整日志: $Log"
        Write-Output "日志末尾 30 行:"
        Get-Content -LiteralPath $Log -Encoding UTF8 -Tail 30
        Write-Output "-------------------------------------------"
        Remove-Item -Recurse -Force $TestTmpRoot -ErrorAction SilentlyContinue
        exit 1
    }
}

Remove-Item -Recurse -Force $TestTmpRoot -ErrorAction SilentlyContinue
$ElapsedTotal = [int]((Get-Date) - $OverallStart).TotalSeconds
Write-Output ""
Write-Output "==========================================="
Write-Output " YomkServer 全部示例运行通过: $Passed/$Total"
Write-Output " 总耗时: ${ElapsedTotal}s"
Write-Output " 日志目录: $LogRoot"
Write-Output "==========================================="
[System.IO.File]::AppendAllText($Summary, "YomkServer 全部示例运行通过: $Passed/$Total" + "`r`n", [System.Text.Encoding]::UTF8)
exit 0
