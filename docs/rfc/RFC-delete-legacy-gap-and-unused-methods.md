Title: RFC - Stage C deletion plan for legacy gap analysis and unused download methods
ID: fix-8-deletion-phaseC
Owner: Data Services Team
Status: Draft (ready for review)
Trace: stage=rebalance_signals

Summary
- Goal: Safely delete legacy gap analysis files and unused methods identified in fix-8, while preserving backward compatibility via DI Factory and minimal stubs until removal.
- Scope: files/methods flagged as legacy and unused during fix-8. Exact list to be finalized after Anti-Split audit.

Compatibility
- No contract changes for active callers. DI/Factory ensures resolution to maintained implementations.
- Minimal stubs are present only to satisfy imports. Runtime should not call legacy paths.

Risk and Rollback
- Risks: accidental removal of still-referenced files; hidden test dependencies.
- Rollback: restore from backup zip and revert commit; re-run compile/lint/tests.

Backup Plan
- Create backup zip before any deletion:
  - Command (in container):
    - docker compose exec app sh -lc "cd /app && mkdir -p backups && zip -r backups/fix8_deletion_$(date +%Y%m%d_%H%M).zip zservices/data/gap_analysis_service.py zservices/data/core zservices/data/unified_download_service.py zservices/data/unified_data_downloader_factory.py"
  - Adjust paths once the final deletion list is confirmed.

Pre-Deletion Checks
- ruff check --select E,F,B,I,UP must pass.
- compileall for zservices/, zui/, trad_data/ must pass.
- mypy --strict . known issues limited to tools/ module; do not expand scope as part of this RFC.
- pytest -q --cov=. --cov-branch should remain green with coverage thresholds (>=85% lines, >=70% branches) unchanged.

Deletion Steps (to be executed only after approval)
1) Confirm final legacy file list via Anti-Split audit and grep references.
2) Create backup ZIP as above.
3) Remove files/methods; keep DI exports stable.
4) Run Lint, compile, tests; if any failure, STOP and restore from backup.

Post-Deletion Validation
- Full CI must be green: ruff, mypy, pytest, contracts, E2E, mutation, import-linter.
- Produce audit log: before/after, parameters, trace_id.

Appendix: Reference audits performed
- unified_download_core: no code references found.
- gap_analysis_service: references point to DI/Factory and tests; minimal stub retained for import compatibility.
