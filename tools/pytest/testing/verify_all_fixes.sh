#!/bin/bash
# 文件路径：tools/pytest/testing/verify_all_fixes.sh
# 文件名：verify_all_fixes.sh
# 文件职责：保留弃用入口，避免旧汇总输出被当作验证通过。

cat >&2 <<'EOF'
此检查已弃用，退出码不能作为验证通过的依据。
导入契约使用 Docker 内的 lint-imports --config pyproject.toml。
应用状态使用 docker compose ps app。
随机用法和硬编码指标分别直接运行 tools/checks/random_usage_gate.py 和 tools/checks/fake_metrics_gate.py。
EOF
exit 2
