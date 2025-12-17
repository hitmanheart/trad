# Fix-8 Stage C Snapshot (2025-11-04 13:50)

This snapshot records the execution status of the Fix-8 deletion window and compatibility rationale.

Summary
- Deleted/Absent (confirmed):
  - zservices/data/core/unified_download_core.py
  - zservices/data/unified_data_downloader.py
  - zservices/data/simplified_download_service.py
  - zservices/utils/mapping/data_field_mapper.py
  - trad_data/data_mapper.py
  - trad_data/unified/field_mapper.py
  - Legacy download scripts (download_3month_data_sample.py, download_initial_3month_data.py, download_real_data_single_mode.py)

- Retained (by design for backward compatibility):
  - zservices/data/gap_analysis_service.py (minimal stub + factory get_gap_analysis_service)
    - Reason: Provides import compatibility and DI-backed fallback to IGapDetectorService; multiple modules import this symbol.

Risk and follow-ups
- Dangling references:
  - UnifiedDataDownloadCore is still referenced by zservices/data/unified_download_service.py and several tests.
  - Package zservices.data.core no longer exports UnifiedDataDownloadCore; runtime import will be missing.
  - Action: Migrate callers to canonical service path zservices.services.unified_data_downloader via service_interfaces, or restore a thin compatibility export in zservices/data/core/__init__.py (temporary) with clear deprecation notice. Requires RFC approval.

- DI alignment:
  - IGapAnalysisService is routed to IGapDetectorService in zservices/bootstrap/service_registration.py; get_gap_analysis_service() prefers DI and detector fallback.
  - Action: Keep gap_analysis_service.py until all direct imports migrate to DI contract or detector-backed path.

Validation notes
- Targeted py_compile passed for zservices/data/unified_download_service.py.
- Repo-wide compileall reports pre-existing failures unrelated to Fix-8 deletions.
- Ruff check output not available in container environment; CI to run full gates.

Rollback
- If required, the removed files can be restored from VCS.
- No data schema changes in this window.

Next steps
1) Audit and replace residual UnifiedDataDownloadCore imports with canonical interfaces.
2) Plan retirement of gap_analysis_service.py after import migration completes.
3) Run CI: ruff, mypy, pytest; address only contract-aligned failures.
