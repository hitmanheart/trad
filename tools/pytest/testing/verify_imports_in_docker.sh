#!/bin/bash
# 文件路径：tools/pytest/testing/verify_imports_in_docker.sh
# 文件名：verify_imports_in_docker.sh
# 主要职责：在 Docker 容器内验证关键模块导入链与导入修复结果（可选运行契约测试）。
# 用法: docker compose exec -T app sh -lc "bash tools/pytest/testing/verify_imports_in_docker.sh"

set -e  # 遇到错误立即退出

echo "=========================================="
echo "Docker环境导入修复验证"
echo "=========================================="
echo ""

# 颜色定义
GREEN='\033[0;32m'
RED='\033[0;31m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

# 测试计数器
PASSED=0
FAILED=0

# 测试函数
run_test() {
    local test_name="$1"
    local test_command="$2"

    echo "测试: $test_name"
    if eval "$test_command" > /dev/null 2>&1; then
        echo -e "${GREEN}✓ 通过${NC}"
        PASSED=$((PASSED + 1))
    else
        echo -e "${RED}✗ 失败${NC}"
        FAILED=$((FAILED + 1))
        # 显示错误详情
        eval "$test_command" 2>&1 | head -10 || true
    fi
    echo ""
}

# 1. 检查Python环境
echo "1️⃣ 检查Python环境..."
python --version
echo "PYTHONPATH: $PYTHONPATH"
echo ""

# 2. 运行验证脚本
echo "2️⃣ 运行导入验证脚本..."
if [ -f "tools/checks/verify_import_fixes.py" ]; then
    python tools/checks/verify_import_fixes.py
else
    echo -e "${YELLOW}⚠ 验证脚本不存在,跳过${NC}"
fi
echo ""

# 3. 测试核心模块导入
echo "3️⃣ 测试核心模块导入..."

run_test "share.types 导入" \
    "python -c 'from share.types import DataType, OperationType, ValidationSeverity, CacheLevel; print(\"OK\")'"

run_test "ServiceRegistration 泛型支持" \
    "python -c 'from share.types.service_types import ServiceRegistration; t = ServiceRegistration[str]; print(\"OK\")'"

run_test "LifecycleHooksMixin 导入" \
    "python -c 'from zinfra.base.lifecycle_hooks_mixin import LifecycleHooksMixin; print(\"OK\")'"

run_test "UnifiedManager 导入" \
    "python -c 'from zinfra.base.unified_base_manager import BaseManager, UnifiedManager; print(\"OK\")'"

# 4. 测试关键导入链
echo "4️⃣ 测试关键导入链..."

run_test "share.interfaces 导入" \
    "python -c 'import sys; sys.path.insert(0, \"/app\"); import importlib.util; spec = importlib.util.spec_from_file_location(\"i_cache\", \"share/interfaces/i_cache_manager.py\"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); print(\"OK\")'"

run_test "zinfra.base 导入" \
    "python -c 'from zinfra.base import UnifiedManager; print(\"OK\")'"

# 5. 检查错误导入残留
echo "5️⃣ 检查错误导入残留..."
ERROR_IMPORTS=$(grep -rn "from share\.types\.data_types import" --include="*.py" . 2>/dev/null | wc -l || echo "0")
if [ "$ERROR_IMPORTS" -eq "0" ]; then
    echo -e "${GREEN}✓ 无错误导入残留${NC}"
    ((PASSED++))
else
    echo -e "${RED}✗ 发现 $ERROR_IMPORTS 个错误导入${NC}"
    ((FAILED++))
    grep -rn "from share\.types\.data_types import" --include="*.py" . 2>/dev/null | head -5
fi
echo ""

# 6. 尝试导入 Web UI 入口模块（最终测试）
echo "6️⃣ 测试 web_ui.py 导入..."
run_test "web_ui.py 导入" \
    "python -c 'import sys; sys.path.insert(0, \"/app\"); import web_ui; print(\"OK\")'"

# 7. 契约测试（下载管道入口）
echo "7️⃣ 运行下载管道契约测试..."
if [ -f "tests/contracts/test_data_download_facade_contract.py" ]; then
    run_test "DataDownloadFacade 契约测试" \
        "pytest --no-cov -q -p no:cacheprovider tests/contracts/test_data_download_facade_contract.py"
else
    echo -e "${YELLOW}⚠ 契约测试文件不存在,跳过${NC}"
fi

# 总结
echo "=========================================="
echo "验证结果总结"
echo "=========================================="
echo -e "通过: ${GREEN}$PASSED${NC}"
echo -e "失败: ${RED}$FAILED${NC}"
echo "=========================================="

if [ $FAILED -eq 0 ]; then
    echo -e "${GREEN}🎉 所有验证通过!导入修复成功!${NC}"
    exit 0
else
    echo -e "${RED}❌ 部分验证失败,请检查错误详情${NC}"
    exit 1
fi
