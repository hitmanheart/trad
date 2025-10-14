#!/bin/bash
# 监控Tushare API测试进度

echo "=== Tushare API测试进度监控 ==="
echo "按 Ctrl+C 停止监控"
echo ""

while true; do
    clear
    echo "=== 测试输出（最后50行） ==="
    docker compose exec app sh -lc "tail -50 /tmp/tushare_test_output.txt" 2>/dev/null || echo "等待测试启动..."
    echo ""
    echo "=== 刷新时间: $(date '+%Y-%m-%d %H:%M:%S') ==="
    echo "等待10秒后刷新..."
    sleep 10
done
