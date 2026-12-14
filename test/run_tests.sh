#!/bin/bash
# YomkServerPy 全量测试运行器
# 用法:
#   ./test/run_tests.sh              快速模式（压测规模缩为 10000）——默认测试环境中的 YomkServerPy
#   ./test/run_tests.sh --full       完整规模（测试内部默认，10 万级投递）
#   ./test/run_tests.sh --prefix DIR 显式测试指定产物目录（本地产物，如 <仓库根>/build/prefix）
#   ./test/run_tests.sh --timeout N  单测试超时秒数（默认 300，--full 默认 900）
#   ./test/run_tests.sh -h|--help    打印本说明
# 测试对象:
#   默认 = 环境中的 YomkServerPy（两种安装形态均可达）:
#     CMake 前缀安装: install_env.sh 持久化 PYTHONPATH（如 /opt/yomk/...）后新开终端可达
#     whl 安装:       pip install 后进当前环境 site-packages，天然可达
#   环境未安装时报错并给出安装命令；--prefix DIR 显式测试指定产物目录（构建即可测闭环）
#   两种模式都打印实际加载源与版本号——测试对象显式可见，
#   多份产物不同步（如改源码后未同步环境）导致的测试失真一目了然
# 行为:
#   1. 探测测试对象加载源（环境或 --prefix 产物）并打印（不静默）
#   2. 逐个运行 TESTS 清单（快->慢，stress 类压尾），测试文件按模块子目录分类
#      （TESTS 项带模块前缀），每个测试在独立临时工作目录运行
#   3. 任一测试失败（退出码非 0 / 超时）-> 立即停止，输出 [FAIL] 行摘要与日志路径
#   4. 日志落盘: test/test_logs/<时间戳>/<测试名>.log + summary.log
#   5. 测试临时产物统一落 test/test_logs/tmp（经 YOMK_TEST_TMP_ROOT 注入测试进程，
#      测试内取根、独立运行回退系统临时目录）；启动时整目录重建（兜底上次崩溃遗留），
#      退出（含失败/中断/超时）时整目录删除，不留任何临时产物
# 测试程序风格约定: 退出码 0=全部通过，非 0=存在失败用例（[FAIL] 行输出）

set -u

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 测试文件定位：TESTS 项带模块子目录前缀（yomk_server/TestYomkPkg 形态），
# 完整路径 = test/<TESTS 项>.py
REPO_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"

PREFIX=""
TIMEOUT_SECS=300
FULL_MODE=0
USER_TIMEOUT=0

usage() {
    sed -n '2,23p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
    exit 0
}

fail() {
    echo "错误: $1" >&2
    exit 1
}

# -------------sl 1. 解析参数 ----------------
while [ $# -gt 0 ]; do
    case "$1" in
        --full)    FULL_MODE=1 ;;
        --prefix)  [ $# -ge 2 ] || fail "--prefix 需要目录参数"
                   PREFIX="$2"; shift ;;
        --timeout) [ $# -ge 2 ] || fail "--timeout 需要秒数参数"
                   TIMEOUT_SECS="$2"; USER_TIMEOUT=1; shift ;;
        -h|--help) usage ;;
        *) fail "未知参数: $1（用法: ./test/run_tests.sh [--full] [--prefix DIR] [--timeout N]）" ;;
    esac
    shift
done

# --full 未显式指定超时时放宽到 900s
if [ "${FULL_MODE}" -eq 1 ] && [ "${USER_TIMEOUT}" -eq 0 ]; then
    TIMEOUT_SECS=900
fi
# -------------el 1. 解析参数 ----------------

# 测试临时根（固定共享目录，test_logs 已 gitignore）：启动整目录重建 + 导出注入，
# 退出整目录删除（幂等；失败/超时/中断路径经 EXIT trap 全覆盖）
TEST_TMP_ROOT="${SCRIPT_DIR}/test_logs/tmp"
ensure_test_tmp_root() {
    rm -rf "${TEST_TMP_ROOT}"
    mkdir -p "${TEST_TMP_ROOT}"
    export YOMK_TEST_TMP_ROOT="${TEST_TMP_ROOT}"
}

# EXIT/INT/TERM 兜底清理临时工作目录与整个测试临时根（幂等）
CURRENT_WORKDIR=""
cleanup_workdir() {
    [ -n "${CURRENT_WORKDIR}" ] && rm -rf "${CURRENT_WORKDIR}"
    CURRENT_WORKDIR=""
}
cleanup_all() {
    cleanup_workdir
    rm -rf "${TEST_TMP_ROOT}"
}
trap cleanup_all EXIT
trap 'echo ""; echo "被用户中断"; exit 130' INT TERM

# 启动即整目录重建测试临时根（兜底上次崩溃遗留），并注入测试进程
ensure_test_tmp_root

# -------------sl 2. 确定测试对象：环境中的 YomkServerPy（默认）或 --prefix 指定产物 ----------------
# 默认测试环境中的 YomkServerPy（CMake 前缀安装经 PYTHONPATH 持久化可达 / whl 安装进
# site-packages 天然可达）；--prefix DIR 显式切换指定产物目录（构建即可测闭环）。
# 两种模式都打印实际加载源与版本号——测试对象显式可见，
# 多份产物不同步（如改源码后未同步环境）导致的测试失真一目了然。
build_hint() {
    echo "cmake -S ${REPO_DIR} -B ${REPO_DIR}/build -DCMAKE_BUILD_TYPE=Release && cmake --build ${REPO_DIR}/build -j"
}

if [ -n "${PREFIX}" ]; then
    # --prefix 显式产物目录模式：只消费该目录产物，无环境回退
    PREFIX="${PREFIX/#\~/$HOME}"
    PY_SITE_DIR=$(ls -d "${PREFIX}"/lib/python*[0-9].[0-9]*/site-packages 2>/dev/null | head -1)
    [ -n "${PY_SITE_DIR}" ] \
        || fail "未找到 ${PREFIX}/lib/pythonX.Y/site-packages，请先构建: $(build_hint)"
    # 产物校验（新包为唯一 Python 面）：纯 Python 面就位
    for f in yomk/boot/YomkBoot.py yomk/server/__init__.py yomk/server/py.typed yomk/server/YomkServer.py \
             yomk/server/builder.py yomk/ctx/_version.py \
             yomk/msgs/server/ServerMsg.py yomk/msgs/ctx/ContextMsg.py; do
        [ -f "${PY_SITE_DIR}/${f}" ] || fail "未找到 ${PY_SITE_DIR}/${f}，请先构建: $(build_hint)"
    done
    export PYTHONPATH="${PY_SITE_DIR}:${PYTHONPATH}"
    YOMK_SITE_DIR="${PY_SITE_DIR}"
    YOMK_TARGET_DESC="--prefix 产物: ${PY_SITE_DIR}"
    YOMK_ORIGIN=$(python3 -c "import importlib.util; print(importlib.util.find_spec('yomk.server').origin)")
else
    # 环境模式（默认）：探测当前环境可达的 YomkServerPy，不注入本地产物（环境原样）
    YOMK_ORIGIN=$(python3 - <<'EOF'
import importlib.util
try:
    spec = importlib.util.find_spec("yomk.server")
except (ImportError, ValueError):
    spec = None
print(spec.origin if spec is not None and spec.origin else "")
EOF
)
    [ -n "${YOMK_ORIGIN}" ] || fail "环境中未找到 YomkServerPy，请先安装（两种方式任选其一）:
  ./build_ubuntu.sh                                                          CMake 前缀安装（PYTHONPATH 持久化，新开终端可达）
  ./build_whl.sh && python3 -m pip install dist/yomkserverpy-*.whl    whl 安装（进当前环境 site-packages）
或用 --prefix DIR 显式指定本地产物目录测试"
    YOMK_SITE_DIR="${YOMK_ORIGIN%/yomk/server/__init__.py}"
    YOMK_TARGET_DESC="环境安装: ${YOMK_SITE_DIR}"
fi

# 实际加载源与版本显式打印（两模式统一口径）
YOMK_VER=$(python3 -c "import yomk.server; print(yomk.server.__version__)" 2>/dev/null) \
    || fail "导入 yomk.server 失败（环境不完整，如依赖 readerwriterlock 缺失）"
echo "-- 测试对象: YomkServerPy ${YOMK_VER}（${YOMK_TARGET_DESC}）"
echo "   加载源: ${YOMK_ORIGIN}"
# -------------el 2. 确定测试对象 ----------------

# 测试清单：按模块分组、快->慢，stress 类压尾（项带模块子目录前缀，test/<模块>/<名>.py；
# 新增测试在此登记；模块轮测试追加对应模块分组与条目）
# 当前登记总数: 29 项（数组闭合后有自检守卫，声明与清单漂移即报错退出，
# 作为登记数漂移的结构性防御）
TESTS=(
    # YomkMsg 模块（标准工具层 + 标准内置集）
    yomk_msg/TestYomkMsg
    # YomkServer 模块（基础服务框架）
    yomk_server/TestYomkUmbrella
    yomk_server/TestYomkExportSurface
    yomk_server/TestYomkPkg
    yomk_server/TestYomkService
    yomk_server/TestYomkServer
    yomk_server/TestYomkAPINotInit
    yomk_server/TestYomkAPILifecycle
    yomk_server/TestYomkBoot
    yomk_server/TestYomkShutdownSeq
    yomk_server/TestYomkWeakFunc
    yomk_server/TestYomkConcurrency
    yomk_server/TestYomkIntegration
    # YomkContext 模块
    yomk_context/TestYomkContextCRUD
    yomk_context/TestYomkContextCheckerMonitor
    yomk_context/TestYomkContextLifecycle
    yomk_context/TestYomkContextConcurrency
    # YomkFunctionPool 模块
    yomk_function_pool/TestYomkFunctionPoolLifecycle
    yomk_function_pool/TestYomkFunctionPoolConcurrency
    yomk_function_pool/TestYomkFunctionPoolStress
    # YomkServerInfo 模块
    yomk_server_info/TestYomkServerInfoLifecycle
    # YomkEventLoop 模块
    yomk_event_loop/TestYomkEventLoopLifecycle
    yomk_event_loop/TestYomkEventLoopConcurrency
    yomk_event_loop/TestYomkEventLoopStress
    # YomkLogger 模块
    yomk_logger/TestYomkLoggerDirect
    yomk_logger/TestYomkLoggerLoc
    yomk_logger/TestYomkLoggerLifecycle
    yomk_logger/TestYomkLoggerConcurrency
    yomk_logger/TestYomkLoggerStress
)

# -------------sl 2b. 总数自检守卫 ----------------
DECLARED_TEST_COUNT=29
if [ "${#TESTS[@]}" -ne "${DECLARED_TEST_COUNT}" ]; then
    echo "错误: TESTS 登记数 ${#TESTS[@]} 与声明总数 ${DECLARED_TEST_COUNT} 不一致，登记新测试时须同步更新本文件声明"
    exit 1
fi
# -------------el 2b. 总数自检守卫 ----------------

# -------------sl 3. 门禁检查 ----------------
MISSING=()
for t in "${TESTS[@]}"; do
    [ -f "${SCRIPT_DIR}/${t}.py" ] || MISSING+=("${t}.py")
done
if [ ${#MISSING[@]} -gt 0 ]; then
    echo "错误: ${SCRIPT_DIR} 缺少以下测试文件（共 ${#MISSING[@]} 个）:"
    for t in "${MISSING[@]}"; do echo "   - ${t}"; done
    exit 1
fi
# -------------el 3. 门禁检查 ----------------

# -------------sl 4. 压测规模 ----------------
if [ "${FULL_MODE}" -eq 1 ]; then
    unset YOMK_TEST_STRESS_SCALE
    echo "-- 模式: 完整规模（--full），单测试超时 ${TIMEOUT_SECS}s"
else
    export YOMK_TEST_STRESS_SCALE=10000
    echo "-- 模式: 快速（YOMK_TEST_STRESS_SCALE=10000，--full 可切完整规模），单测试超时 ${TIMEOUT_SECS}s"
fi
# -------------el 4. 压测规模 ----------------

# -------------sl 5. 运行测试（失败即停） ----------------
# 日志根保持在脚本目录（test/）下
LOG_ROOT="${SCRIPT_DIR}/test_logs/$(date +%Y%m%d_%H%M%S)"
mkdir -p "${LOG_ROOT}"
SUMMARY="${LOG_ROOT}/summary.log"
printf "[MODE] prefix=%s scale=%s\n" "${PREFIX}" "${YOMK_TEST_STRESS_SCALE:-full}" >> "${SUMMARY}"

echo "-- 包根（测试对象）: ${YOMK_SITE_DIR}"
echo "-- 日志目录:   ${LOG_ROOT}"
echo "-- 测试总数:   ${#TESTS[@]}"
echo ""

TOTAL=${#TESTS[@]}
PASS=0
IDX=0
START_TS=${SECONDS}

for t in "${TESTS[@]}"; do
    IDX=$((IDX + 1))
    # 显示名/日志名取纯测试名，路径按模块前缀定位
    T_NAME="${t##*/}"
    log="${LOG_ROOT}/${T_NAME}.log"
    # mktemp -p 不创建父目录，tmp 根若被上次运行清理须先补建
    mkdir -p "${TEST_TMP_ROOT}"
    CURRENT_WORKDIR="$(mktemp -d -p "${TEST_TMP_ROOT}")"
    printf "[%2d/%2d] %-32s " "${IDX}" "${TOTAL}" "${T_NAME}"
    T0=${SECONDS}
    # stdin 喂入换行：兼容演示型测试中的 input() 人工暂停交互（无人值守时自动继续）
    ( cd "${CURRENT_WORKDIR}" && printf '\n\n' | timeout "${TIMEOUT_SECS}" python3 "${SCRIPT_DIR}/${t}.py" ) > "${log}" 2>&1
    RC=$?
    ELAPSED=$((SECONDS - T0))
    cleanup_workdir
    if [ ${RC} -eq 0 ]; then
        echo "PASS (${ELAPSED}s)"
        printf "[PASS] %-32s %ds\n" "${T_NAME}" "${ELAPSED}" >> "${SUMMARY}"
        PASS=$((PASS + 1))
    else
        REASON="退出码 ${RC}"
        [ ${RC} -eq 124 ] && REASON="超时(>${TIMEOUT_SECS}s)"
        echo "FAIL (${REASON}, ${ELAPSED}s)"
        printf "[FAIL] %-32s %s\n" "${T_NAME}" "${REASON}" >> "${SUMMARY}"
        echo "-------------------------------------------"
        echo "测试 ${t} 失败: ${REASON}"
        echo "完整日志: ${log}"
        FAIL_COUNT=$(grep -c "\[FAIL\]" "${log}" 2>/dev/null || true)
        if [ -n "${FAIL_COUNT}" ] && [ "${FAIL_COUNT}" -gt 0 ]; then
            echo "失败用例（共 ${FAIL_COUNT} 行 [FAIL]，摘要如下）:"
            grep "\[FAIL\]" "${log}" | head -20
        else
            echo "（无 [FAIL] 行，可能为崩溃/超时，请查看完整日志）"
            tail -30 "${log}"
        fi
        echo "-------------------------------------------"
        exit 1
    fi
done
# -------------el 5. 运行测试（失败即停） ----------------

# -------------sl 6. 结果摘要 ----------------
TOTAL_ELAPSED=$((SECONDS - START_TS))
echo "YomkServerPy 全量测试通过: ${PASS}/${TOTAL}" >> "${SUMMARY}"

echo ""
echo "==========================================="
echo " YomkServerPy 全量测试通过: ${PASS}/${TOTAL}"
echo " 总耗时: ${TOTAL_ELAPSED}s"
echo " 日志目录: ${LOG_ROOT}"
echo "==========================================="
exit 0
# -------------el 6. 结果摘要 ----------------
