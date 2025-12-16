#!/bin/bash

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
status=$(docker-compose ps app --format "{{.Status}}" 2>/dev/null)
if echo "$status" | grep -q "healthy"; then
    echo "   ✅ 容器状态: healthy"
else
    echo "   ⚠️  容器状态: $status"
fi

# 5. 检查应用日志错误
echo "5. 检查应用日志..."
errors=$(docker-compose logs app --tail 100 2>/dev/null | grep -E "(Error|Traceback|ModuleNotFoundError|ImportError|MRO)" | wc -l)
if [ "$errors" -eq 0 ]; then
    echo "   ✅ 无错误日志"
else
    echo "   ⚠️  发现 $errors 条错误日志"
fi

echo ""
echo "=========================================="
echo "验证完成！"
echo "=========================================="
