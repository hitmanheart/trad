#!/bin/sh
# ============================================================================
# 统一的开发/CI脚本，确保环境一致性
# 使用 set -e，任何命令失败则脚本立即退出
# ============================================================================

set -e

# 确保在Docker容器内运行
echo "=> 确保在Docker容器内运行..."
if [ ! -f /.dockerenv ]; then
  echo "错误: 请在Docker容器内运行此脚本！"
  echo "使用命令: docker compose exec app sh tools/dev/dev.sh"
  exit 1
fi

# 1. 运行pre-commit钩子检查
echo "\n=> 步骤1/5: 运行所有pre-commit钩子..."
pre-commit run --all-files

# 2. 运行Ruff检查（详细模式）
echo "\n=> 步骤2/5: 运行Ruff代码检查..."
python -m ruff check --config pyproject.toml .

# 3. 运行Ruff格式化
echo "\n=> 步骤3/5: 运行Ruff代码格式化..."
python -m ruff format --config pyproject.toml .

# 4. 运行类型检查
echo "\n=> 步骤4/5: 运行mypy类型检查..."
python -m mypy .

# 5. 运行单元测试
echo "\n=> 步骤5/5: 运行pytest单元测试..."
pytest

# 完成提示
echo "\n✅ 所有代码质量检查已完成！"
echo "建议: 提交前运行 'docker compose exec app sh tools/dev/dev.sh' 确保代码质量"
