#!/usr/bin/env bash
set -euo pipefail

# 0) 目录准备
mkdir -p _audit_out/{reports,artifacts,logs}

# 1) 依赖与环境画像
python -V                | tee _audit_out/reports/python_version.txt || true
pip freeze               > _audit_out/reports/pip_freeze.txt  || true
pip list --format=freeze > _audit_out/reports/pip_list.txt    || true

# 2) 代码静态体检（风格/可疑用法/安全）
ruff format --check .                         || true
ruff check --output-format=github .           | tee _audit_out/reports/ruff.txt || true
mypy --ignore-missing-imports .               | tee _audit_out/reports/mypy.txt || true
bandit -r . -q                                | tee _audit_out/reports/bandit.txt || true
pip-audit --require-hashes --strict           | tee _audit_out/reports/pip_audit.txt || pip-audit | tee _audit_out/reports/pip_audit.txt
deptry .                                      | tee _audit_out/reports/deptry.txt || true
detect-secrets scan                           > _audit_out/reports/secrets.json || true

# 3) 依赖许可证合规（可选）
licensecheck -r . | tee _audit_out/reports/licensecheck.txt || true

# 4) 结构/依赖图 & 进口规范
pydeps . --noshow --max-bacon=2 -o _audit_out/artifacts/deps.svg || true
import-linter  | tee _audit_out/reports/import_linter.txt || true

# 5) 单测&覆盖率（如有）
pytest -q --maxfail=1 --disable-warnings --durations=20 \
  --cov=. --cov-report=term-missing --cov-report=html:_audit_out/artifacts/htmlcov \
  | tee _audit_out/reports/pytest.txt || true

# 6) 文档与接口
interrogate -c pyproject.toml -r -f 1.0 . | tee _audit_out/reports/interrogate.txt || true
pydocstyle . | tee _audit_out/reports/pydocstyle.txt || true

# 7) 容器与配置
docker compose config      > _audit_out/reports/docker_compose_resolved.yaml || true
[ -f requirements.txt ] && cp requirements.txt _audit_out/artifacts/ || true
[ -f docker-compose.yml ] && cp docker-compose.yml _audit_out/artifacts/ || true

# 8) 运行日志（如有）
[ -d logs ] && tar -czf _audit_out/artifacts/logs.tgz logs || true

echo "DONE. Evidence packed under _audit_out/"
