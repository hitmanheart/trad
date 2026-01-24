#!/bin/bash
# 文件路径：tools/pytest/testing/verify_all_fixes.sh
# 文件名：verify_all_fixes.sh
# 主要职责：在 Docker/本地快速检查历史修复项是否回归（导入残留、MRO 冲突、容器健康、最近日志错误）。
# 用法（宿主机）：bash tools/pytest/testing/verify_all_fixes.sh
# 备注：包含 docker-compose/docker compose 检查；如在容器内运行，将自动跳过第 4/5 步。


echo "=========================================="
echo "全面验证修复结果"
echo "=========================================="
echo ""

# 1. 检查 share.types 导入
echo "1. 检查 share.types 导入路径..."
count=$(grep -rn "from share\.types\.data_types" --include="*.py" . 2>/dev/null | wc -l)
if [ "$count" -eq 0 ]; then
    echo "   ✅ 无 share.types.data_types 残留"
else
    echo "   ❌ 发现 $count 处 share.types.data_types"
fi

# 2. 检查 web_performance.share 导入
echo "2. 检查 web_performance 模块路径..."
count=$(grep -rn "\.share\.contracts" --include="*.py" . 2>/dev/null | wc -l)
if [ "$count" -eq 0 ]; then
    echo "   ✅ 无 .share.contracts 残留"
else
    echo "   ❌ 发现 $count 处 .share.contracts"
fi

# 3. 检查 MRO 冲突
echo "3. 检查 MRO 冲突..."
count=$(grep -rn "LifecycleHooksMixin.*BasePage\|LifecycleHooksMixin.*ZBasePage" zui/pages/*.py 2>/dev/null | wc -l)
if [ "$count" -eq 0 ]; then
    echo "   ✅ 无 MRO 冲突残留"
else
    echo "   ❌ 发现 $count 处 MRO 冲突"
fi

# 4. 检查 Docker 容器状态
echo "4. 检查 Docker 容器状态..."
DC=""
if command -v docker-compose >/dev/null 2>&1; then
    DC="docker-compose"
elif command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    DC="docker compose"
fi

if [ -z "$DC" ]; then
    echo "   ⚠️  未检测到 docker-compose/docker compose，跳过"
else
    status=$($DC ps app 2>/dev/null | tr -d "\r" | tail -n +2 | head -n 1)
    if echo "$status" | grep -qi "healthy"; then
        echo "   ✅ 容器状态: healthy"
    else
        echo "   ⚠️  容器状态: $status"
    fi
fi

# 5. 检查应用日志错误
echo "5. 检查应用日志..."
if [ -z "$DC" ]; then
    echo "   ⚠️  未检测到 docker-compose/docker compose，跳过"
else
    errors=$($DC logs app --tail 100 2>/dev/null | grep -E "(Error|Traceback|ModuleNotFoundError|ImportError|MRO)" | wc -l)
    if [ "$errors" -eq "0" ]; then
        echo "   ✅ 无错误日志"
    else
        echo "   ⚠️  发现 $errors 条错误日志"
    fi
fi

# 6. Check random usage does not leak into production/evidence paths
echo "6. 检查随机污染（生产/证据链路禁止 random/np.random）..."
if command -v python >/dev/null 2>&1; then
    if python tools/checks/random_usage_gate.py >/dev/null 2>&1; then
        echo "   ✅ 随机污染检查通过"
    else
        echo "   ❌ 发现随机污染（请运行：python tools/checks/random_usage_gate.py 查看明细）"
    fi
else
    echo "   ⚠️  未检测到 python，跳过"
fi

# 7. Check hardcoded metrics do not appear in production/evidence buckets
echo "7. 检查假能力（生产/证据链路禁止硬编码指标）..."
if command -v python >/dev/null 2>&1; then
    if python tools/checks/fake_metrics_gate.py >/dev/null 2>&1; then
        echo "   ✅ 假能力检查通过"
    else
        echo "   ❌ 发现硬编码指标（请运行：python tools/checks/fake_metrics_gate.py 查看明细）"
    fi
else
    echo "   ⚠️  未检测到 python，跳过"
fi
echo ""
echo "=========================================="
echo "验证完成！"
echo "=========================================="
