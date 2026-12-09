# YomkServerPy example smoke gate (Windows port of test/run_examples.sh - one-to-one
# logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Usage:
#   run_examples.bat              default 300s per-example timeout
#   run_examples.bat --prefix DIR test product directory (default <repo>\build\prefix)
#   run_examples.bat --timeout N  per-example timeout seconds (default 300)
# Scope (mirrors run_examples.sh):
#   1. Examples are not installed with the library (run straight from the source tree,
#      CMakeLists §10); existence checks have nothing to verify, so this gate is a
#      RUN-LEVEL smoke: all six examples run to completion one by one with
#      PYTHONPATH=build\prefix in isolated temp workdirs (stdin EOF; the trailing
#      input() in examples has an isatty guard)
#   2. Examples are the user's first entry point referenced by the "complete example"
#      sections of every doc; a break in the runtime face (helper expansion, import
#      wiring, non-interactive exit) counts as a regression, fail-fast
#   3. Logs: test\test_logs\<timestamp>_examples\<Example>.log + summary.log
#   4. Separate gate from unit regression (run_tests.bat, 29 items): this script is NOT
#      merged into the TESTS list; acceptance = 29/29 and 6/6
#   5. Scope: runtime correctness + no regression of the label-chaining end state
# Param names are lowercase to mirror the CLI flags (--prefix/--timeout);
# PowerShell binding is case-insensitive, so -Prefix and -prefix both work.
param(
    [string]$prefix,
    [int]$timeout,
    [switch]$help
)
$ErrorActionPreference = "Stop"

if ($help) {
    Write-Output "用法: run_examples.bat [--prefix DIR] [--timeout N]"
    Write-Output "  --prefix DIR 指定测试库产物目录（默认 build\prefix）"
    Write-Output "  --timeout N  单示例超时秒数（默认 300）"
    exit 0
}
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoDir = Split-Path -Parent $ScriptDir

if ($timeout -eq 0) { $timeout = 300 }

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

# ------------- sl 2. product directory and PYTHONPATH (same rule as run_tests.ps1,
#                no system-install fallback) -------------
$buildHint = "cmake -S $RepoDir -B $RepoDir\build -DCMAKE_BUILD_TYPE=Release; cmake --build $RepoDir\build --parallel"

if (-not $prefix) { $prefix = Join-Path $RepoDir "build\prefix" }
if ($prefix.StartsWith("~")) { $prefix = Join-Path $env:USERPROFILE $prefix.Substring(1) }

$siteCandidates = @(Get-ChildItem (Join-Path $prefix "lib\python*") -Directory -ErrorAction SilentlyContinue |
                    ForEach-Object { Join-Path $_.FullName "site-packages" } |
                    Where-Object { Test-Path $_ })
if ($siteCandidates.Count -eq 0) {
    Write-Output "错误: 未找到 $prefix\lib\pythonX.Y\site-packages，请先构建: $buildHint（或用 --prefix 指定产物目录）"
    # 工具集构建目录（build_windows.bat --toolset 的隔离构建 build-msvc-<ver>\prefix）
    # 作为 --prefix 候选列出（对齐 main 分支 run_example.ps1 的 --bin 候选列举行为）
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
$env:PYTHONIOENCODING = "utf-8"
# ------------- el 2 -------------

# ------------- sl 3. example list and declared-count guard -------------
$Examples = @(
    "ExampleYomkContext",
    "ExampleYomkFunctionPool",
    "ExampleYomkLogger",
    "ExampleYomkServerInfo",
    "ExampleYomkService",
    "ExampleYomkEventLoop"
)
$DeclaredExampleCount = 6
if ($Examples.Count -ne $DeclaredExampleCount) {
    Write-Output "错误: EXAMPLES 登记数 $($Examples.Count) 与声明总数 $DeclaredExampleCount 不一致，新增示例须同步更新本文件声明"
    exit 1
}
$Missing = @($Examples | Where-Object { -not (Test-Path (Join-Path $RepoDir ("examples\" + $_ + ".py"))) })
if ($Missing.Count -gt 0) {
    Write-Output "错误: $RepoDir\examples 缺少以下示例（共 $($Missing.Count) 个）:"
    foreach ($e in $Missing) { Write-Output "   - $e" }
    exit 1
}
# ------------- el 3 -------------

# Example temp root: rebuild at startup, remove on exit (examples' logs\ etc. side
# products land there, not in the repo). Windows 常态:残留文件句柄被 AV/索引器短暂
# 占住 → Remove-Item IOException，重试 3 次吸收；仍失败降级继续（不因卫生清理终止）
$TmpRoot = Join-Path $ScriptDir "test_logs\tmp_examples"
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
if (-not (Remove-TreeResilient $TmpRoot)) {
    Write-Output "警告: 示例临时根清理失败（文件被占用），降级继续: $TmpRoot"
}
if (-not (Test-Path $TmpRoot)) { New-Item -ItemType Directory -Path $TmpRoot | Out-Null }

# Launch one example with stdin EOF (examples' trailing input() has an isatty guard,
# mirroring the .sh's </dev/null), capture stdout/stderr merged to one log, kill on
# timeout with exit code 124 (same as bash timeout).
function Invoke-Proc {
    param([string]$PyExe, [string[]]$PyArgs, [string]$ExamplePath, [string]$WorkDir,
          [int]$TimeoutSecs, [string]$OutPath)
    $psi = New-Object System.Diagnostics.ProcessStartInfo
    $psi.FileName = $PyExe
    $psi.Arguments = (($PyArgs + @("`"$ExamplePath`"")) -join " ")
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
    [System.IO.File]::WriteAllText($OutPath, $ot.Result + $et.Result, [System.Text.Encoding]::UTF8)
    return @{ Code = $code; Elapsed = [int]$sw.Elapsed.TotalSeconds }
}

# ------------- sl 4. run examples one by one (fail-fast) -------------
$LogRoot = Join-Path $ScriptDir ("test_logs\" + (Get-Date -Format "yyyyMMdd_HHmmss") + "_examples")
New-Item -ItemType Directory -Path $LogRoot | Out-Null
$Summary = Join-Path $LogRoot "summary.log"
[System.IO.File]::AppendAllText($Summary, "[MODE] prefix=$prefix" + "`r`n", [System.Text.Encoding]::UTF8)

Write-Output "-- PYTHONPATH: $PySiteDir"
Write-Output "-- 日志目录:   $LogRoot"
Write-Output "-- 示例总数:   $($Examples.Count)"
Write-Output ""

$Total = $Examples.Count
$Passed = 0
$Idx = 0
$WdSeq = 0
$OverallStart = Get-Date

foreach ($e in $Examples) {
    $Idx++
    $Log = Join-Path $LogRoot "$e.log"
    $WdSeq++
    $WorkDir = Join-Path $TmpRoot "w$WdSeq"
    if (Test-Path $WorkDir) { Remove-Item -Recurse -Force $WorkDir -ErrorAction SilentlyContinue }
    New-Item -ItemType Directory -Path $WorkDir | Out-Null
    Write-Host ("[{0,2}/{1,2}] {2,-28} " -f $Idx, $Total, $e) -NoNewline
    $r = Invoke-Proc -PyExe $PyExe -PyArgs $PyArgs -ExamplePath (Join-Path $RepoDir ("examples\" + $e + ".py")) `
                     -WorkDir $WorkDir -TimeoutSecs $timeout -OutPath $Log
    Remove-Item -Recurse -Force $WorkDir -ErrorAction SilentlyContinue
    if ($r.Code -eq 0) {
        Write-Output "PASS ($($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[PASS] {0,-28} {1}s" -f $e, $r.Elapsed) + "`r`n", [System.Text.Encoding]::UTF8)
        $Passed++
    } else {
        $reason = "退出码 $($r.Code)"
        if ($r.Code -eq 124) { $reason = "超时(>${timeout}s)" }
        Write-Output "FAIL ($reason, $($r.Elapsed)s)"
        [System.IO.File]::AppendAllText($Summary, ("[FAIL] {0,-28} {1}" -f $e, $reason) + "`r`n", [System.Text.Encoding]::UTF8)
        Write-Output "-------------------------------------------"
        Write-Output "示例 $e 失败: $reason（非守护线程滞留会把崩溃表现为超时）"
        Write-Output "完整日志: $Log"
        Get-Content -LiteralPath $Log -Encoding UTF8 -Tail 30
        Write-Output "-------------------------------------------"
        Remove-Item -Recurse -Force $TmpRoot -ErrorAction SilentlyContinue
        exit 1
    }
}
# ------------- el 4 -------------

# ------------- sl 5. result summary -------------
Remove-Item -Recurse -Force $TmpRoot -ErrorAction SilentlyContinue
$ElapsedTotal = [int]((Get-Date) - $OverallStart).TotalSeconds
Write-Output ""
Write-Output "==========================================="
Write-Output " YomkServerPy 示例冒烟通过: $Passed/$Total（总耗时 ${ElapsedTotal}s）"
Write-Output " 日志目录: $LogRoot"
Write-Output "==========================================="
[System.IO.File]::AppendAllText($Summary, ("YomkServerPy 示例冒烟通过: {0}/{1} ({2}s)" -f $Passed, $Total, $ElapsedTotal) + "`r`n", [System.Text.Encoding]::UTF8)
exit 0
