#!/bin/sh
# 统一的开发/CI脚本，确保环境一致性
# 使用 set -e，任何命令失败则脚本立即退出

set -e

echo "=> Running all pre-commit hooks..."
pre-commit run --all-files

echo "=> Running pytest..."
pytest
