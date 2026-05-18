Title: RFC - Stage C deletion plan for legacy gap analysis and unused download methods
ID: fix-8-deletion-phaseC
Owner: Data Services Team
Status: Superseded historical draft (do not execute)
Trace: stage=rebalance_signals

Current status (2026-05-18)
- This RFC is retained only as historical context.
- Do not execute the deletion plan in this file.
- Current code and contracts show `zservices/data/gap_analysis_service.py` and `zservices/data/core/unified_download_core.py` are still active data-chain entry points.
- Current governance source of truth is `docs/tech_debt_governance.md`, `README.md`, and `docs/architecture/PROJECT_CONTRACTS.md`.

Summary
- Goal: Safely delete legacy gap analysis files and unused methods identified in fix-8, while preserving backward compatibility via DI Factory and minimal stubs until removal.
- Scope: files/methods flagged as legacy and unused during fix-8. Exact list to be finalized after Anti-Split audit.

Compatibility
- No contract changes for active callers. DI/Factory ensures resolution to maintained implementations.
- Minimal stubs are present only to satisfy imports. Runtime should not call legacy paths.

Risk and Rollback
- Risks: accidental removal of still-referenced files; hidden test dependencies.
- Rollback: restore from backup zip and revert commit; re-run syntax/ruff/mypy/pytest.

Backup Plan
- Create backup zip before any deletion:
  - Command (in container):
    - docker compose exec -T app sh -lc "cd /app && mkdir -p backups && zip -r backups/fix8_deletion_$(date +%Y%m%d_%H%M).zip zservices/data/gap_analysis_service.py zservices/data/core zservices/data/unified_download_service.py zservices/data/unified_data_downloader_factory.py"
  - Adjust paths once the final deletion list is confirmed.

Pre-Deletion Checks
- python tools/checks/no_pyc_syntax_gate.py must pass (no *.pyc artifacts).
- ruff check --select E,F,B,I,UP . must pass.
- mypy --strict . must pass.
- pytest (targeted) must remain green for the affected modules (required before deletion).

Deletion Steps (to be executed only after approval)
1) Confirm final legacy file list via Anti-Split audit and grep references.
2) Create backup ZIP as above.
3) Remove files/methods; keep DI exports stable.
4) Run syntax gate, ruff, mypy, pytest; if any failure, STOP and restore from backup.

Post-Deletion Validation
- Full CI must be green: ruff, mypy, pytest, contracts, E2E, mutation, import-linter.
- Produce audit log: before/after, parameters, trace_id.

Appendix: Reference audits performed
- unified_download_core: no code references found.
- gap_analysis_service: references point to DI/Factory and tests; minimal stub retained for import compatibility.
