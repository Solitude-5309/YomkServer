# YomkServerPy static check runner (Windows port of test/run_static_checks.sh - one-to-one
# logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1; pairs with
# run_tests.ps1: dynamic tests + static checks).
# Usage:
#   run_static_checks.bat            run both ruff + mypy
#   run_static_checks.bat --ruff     ruff only
#   run_static_checks.bat --mypy     mypy only
# Behavior (mirrors run_static_checks.sh):
#   1. ruff: scan the new package src\yomk (the only Python face from L13), --isolated to
#      avoid user-level config interference, rule set E4/E7/E9/F zero-warning acceptance
#   2. mypy: check the new package (MYPYPATH=src + --namespace-packages
#      --explicit-package-bases -p yomk, PEP 420 namespace package form, no error-code
#      exemptions)
#   3. Any tool finding -> [FAIL] summary + non-zero exit; all clean -> [PASS]
#   4. Logs: test\test_logs\<timestamp>\ruff_yomk.log + mypy_yomk.log + summary.log
# Dependencies: ruff, mypy (error with install hint: python -m pip install --user ruff mypy
# when missing; both are invoked via interpreter module form so user-site Scripts being
# off PATH doesn't matter)
# Param names are lowercase to mirror the CLI flags (--ruff/--mypy);
# PowerShell binding is case-insensitive, so -Ruff and -ruff both work.
param([switch]$ruff, [switch]$mypy, [switch]$help)
$ErrorActionPreference = "Stop"

if ($help) {
    Write-Output "用法: run_static_checks.bat [--ruff] [--mypy]"
    Write-Output "  --ruff   仅跑 ruff"
    Write-Output "  --mypy   仅跑 mypy"
    Write-Output "  （默认双跑 ruff + mypy）"
    exit 0
}
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$RepoDir = Split-Path -Parent $ScriptDir

$PyExe = Get-Command python -ErrorAction SilentlyContinue
if ($PyExe) {
    $PyExe = $PyExe.Source
    $PyArgs = @()
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    $PyExe = (Get-Command py).Source
    $PyArgs = @("-3")
} else {
    Write-Output "错误: 未找到 python，请安装 python.org 官方安装包"
    exit 1
}
$PyCmdTail = ($PyArgs -join ' ')

# 原生命令经 cmd 层执行（stderr 重定向写在 cmd 命令串里）:PS 5.1 在控制台宿主 +
# $ErrorActionPreference=Stop 下，stderr 一经 PS 层重定向（*> / 2>&1），首条 stderr
# 输出即升级为终止 NativeCommandError（工具缺模块时 python 把报错打在 stderr，探测
# 必触发）。cmd 层重定向让 PS 进程收不到 stderr 记录，宿主模式无关

if (-not $ruff -and -not $mypy) { $ruff = $true; $mypy = $true }

if ($ruff) {
    & cmd.exe /d /s /c ('"{0}" {1} -m ruff --version >nul 2>nul' -f $PyExe, $PyCmdTail)
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 未找到 ruff，请先安装: python -m pip install --user ruff"
        exit 1
    }
}
if ($mypy) {
    & cmd.exe /d /s /c ('"{0}" {1} -m mypy --version >nul 2>nul' -f $PyExe, $PyCmdTail)
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 未找到 mypy，请先安装: python -m pip install --user mypy"
        exit 1
    }
}

$Failed = 0

# 日志落盘: test_logs\<timestamp>\（与 run_tests.ps1 的 test_logs\tmp 同居一层）
$LogRoot = Join-Path $ScriptDir ("test_logs\" + (Get-Date -Format "yyyyMMdd_HHmmss"))
New-Item -ItemType Directory -Path $LogRoot | Out-Null
$Summary = Join-Path $LogRoot "summary.log"
Write-Output "-- 日志目录: $LogRoot"

# ---------- ruff: new package src\yomk zero-warning acceptance ----------
if ($ruff) {
    Write-Output "-- ruff 开始扫描新包 src\yomk ..."
    $RuffOut = Join-Path $LogRoot "ruff_yomk.log"
    $out = & cmd.exe /d /s /c ('"{0}" {1} -m ruff check --isolated --select E4,E7,E9,F "{2}" 2>&1' -f $PyExe, $PyCmdTail, (Join-Path $RepoDir "src\yomk"))
    $rc = $LASTEXITCODE
    [System.IO.File]::WriteAllText($RuffOut, ($out -join "`r`n"), [System.Text.Encoding]::UTF8)
    Write-Output $out
    if ($rc -ne 0) {
        Write-Output "[FAIL] ruff 检出告警（退出码 $rc）:"
        Get-Content -LiteralPath $RuffOut -Encoding UTF8 | Where-Object { $_ -match ":\d+:\d+: " } | Select-Object -First 20
        [System.IO.File]::AppendAllText($Summary, "[FAIL] ruff 退出码 $rc" + "`r`n", [System.Text.Encoding]::UTF8)
        $Failed = 1
    } else {
        Write-Output "[PASS] ruff 零告警"
        [System.IO.File]::AppendAllText($Summary, "[PASS] ruff 零告警" + "`r`n", [System.Text.Encoding]::UTF8)
    }
}

# ---------- mypy: new package type check zero-warning acceptance ----------
if ($mypy) {
    Write-Output "-- mypy 开始扫描新包 -p yomk ..."
    $MypyOut = Join-Path $LogRoot "mypy_yomk.log"
    $env:MYPYPATH = Join-Path $RepoDir "src"
    $out = & cmd.exe /d /s /c ('"{0}" {1} -m mypy --namespace-packages --explicit-package-bases --no-incremental --cache-dir "{2}" -p yomk 2>&1' -f $PyExe, $PyCmdTail, (Join-Path $LogRoot "mypy_cache_yomk"))
    $rc = $LASTEXITCODE
    [System.IO.File]::WriteAllText($MypyOut, ($out -join "`r`n"), [System.Text.Encoding]::UTF8)
    Write-Output $out
    if ($rc -ne 0) {
        Write-Output "[FAIL] mypy 检出告警（退出码 $rc）:"
        Get-Content -LiteralPath $MypyOut -Encoding UTF8 | Where-Object { $_ -match "error:" } | Select-Object -First 20
        [System.IO.File]::AppendAllText($Summary, "[FAIL] mypy 退出码 $rc" + "`r`n", [System.Text.Encoding]::UTF8)
        $Failed = 1
    } else {
        Write-Output "[PASS] mypy 零告警"
        [System.IO.File]::AppendAllText($Summary, "[PASS] mypy 零告警" + "`r`n", [System.Text.Encoding]::UTF8)
    }
}

if ($Failed -ne 0) {
    Write-Output "==========================================="
    Write-Output " 静态代码检查未通过（日志目录: $LogRoot）"
    Write-Output "==========================================="
    [System.IO.File]::AppendAllText($Summary, "YomkServerPy 静态代码检查未通过" + "`r`n", [System.Text.Encoding]::UTF8)
    exit 1
}
Write-Output "==========================================="
Write-Output " 静态代码检查全部通过（日志目录: $LogRoot）"
Write-Output "==========================================="
[System.IO.File]::AppendAllText($Summary, "YomkServerPy 静态代码检查全部通过" + "`r`n", [System.Text.Encoding]::UTF8)
exit 0
