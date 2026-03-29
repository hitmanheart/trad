# 项目根目录 Makefile（开发便捷入口）
#
# 职责：为本仓库提供少量“可复制、可记忆”的开发/验证快捷命令。
# 约束：不承载生产运行逻辑；生产/容器入口以 docker-compose / app.py / web_ui.py 为准。

.PHONY: help smoke safe governance governance-quick

help:
	@echo "Available targets:"
	@echo "  make smoke           # 快速冒烟：语法检查 + 2 个 contracts"
	@echo "  make safe            # safe pytest 配置跑一遍"
	@echo "  make governance      # 周治理正式入口（容器内执行）"
	@echo "  make governance-quick # 周治理轻量入口（容器内执行）"

smoke:
	python -m py_compile zservices/portfolio/position_repository.py zui/pages/system_overview_page.py
	pytest tests/contracts/test_data_download_facade_contract.py -q --no-cov
	pytest tests/contracts/test_cache_unification_contract.py -q --no-cov

safe:
	pytest -c pytest.safe.ini --maxfail=1 --disable-warnings

governance:
	docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/weekly_governance_review.py"

governance-quick:
	docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/weekly_governance_review.py --skip-policy-tuning --walk-forward-max-files 20"
