#!/bin/bash

# 运行MarketEnvJudge测试和演示

# 确保脚本在正确的目录执行
cd "$(dirname "$0")"

# 打印当前环境信息
echo "======= 环境信息 ======="
python --version
pip list | grep -E 'pandas|numpy|torch|matplotlib|scikit-learn'
echo "=======================
"

# 运行单元测试
echo "======= 运行单元测试 ======="
python -m unittest tests.test_market_env_judge
if [ $? -ne 0 ]; then
    echo "单元测试失败，请检查代码"
    exit 1
fi
echo "==========================
"

# 运行演示脚本
echo "======= 运行功能演示 ======="
python demo_market_env_judge.py
if [ $? -ne 0 ]; then
    echo "演示脚本运行失败"
    exit 1
fi
echo "==========================
"

# 检查生成的结果文件
echo "======= 生成的结果文件 ======="
ls -l *.png models/market_env_judge_demo/
echo "=============================
"

echo "MarketEnvJudge测试和演示完成！"
echo "请查看生成的图表文件(.png)以了解分析结果"