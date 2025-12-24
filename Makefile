smoke:
	python -m py_compile zservices/portfolio/position_repository.py zui/pages/system_overview_page.py
	pytest tests/contracts/test_data_download_contract.py -q --no-cov
	pytest tests/contracts/test_unified_downloader_token_alias_consistency.py -q --no-cov

safe:
	pytest -c pytest.safe.ini --maxfail=1 --disable-warnings

governance:
	docker compose exec app sh -lc "cd /app && python tools/architecture/governance_runner.py"

governance-quick:
	docker compose exec app sh -lc "cd /app && python tools/architecture/governance_runner.py --quick"
