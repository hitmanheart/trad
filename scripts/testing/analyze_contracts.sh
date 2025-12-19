#!/bin/bash

echo "=========================================="
echo "项目中的 Contracts 目录分析"
echo "=========================================="
echo ""

for dir in $(find . -type d -name "contracts" 2>/dev/null | grep -v "__pycache__" | grep -v ".git" | sort); do
    echo "📁 目录: $dir"
    echo "   文件数量: $(find "$dir" -name "*.py" -type f 2>/dev/null | wc -l)"
    echo "   文件列表:"
    find "$dir" -name "*.py" -type f 2>/dev/null | sed 's|.*/||' | sed 's/^/      - /'
    echo ""
done
