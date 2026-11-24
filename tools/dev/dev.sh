#!/bin/sh
# 文件路径：tools/dev/dev.sh
# 文件名：dev.sh
# 文件职责：保留已停用的开发脚本路径，提示现行检查入口。

printf '%s\n' \
  '旧开发脚本已停用，完整质量检查见 .github/workflows/ci.yml。' \
  '本地 lint 使用 docker compose exec -T app sh -lc "cd /app && ruff check ."' \
  '本地测试使用 docker compose exec -T app sh -lc "cd /app && pytest --maxfail=1 --disable-warnings"' >&2
exit 2
