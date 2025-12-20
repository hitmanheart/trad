# RFC: Retire gap_analysis_service.py and zservices/data/unified_download_core.py (Fix-8 Stage C)

## Summary
- Goal: Eliminate legacy services that duplicate logic and risk split-brain behavior.
- Scope: `zservices/data/gap_analysis_service.py` (legacy gap analysis) and `zservices/data/unified_download_core.py` (legacy download core).
- Approach: Three-stage plan (A: deprecate, B: replace/verify, C: delete with backups & rollback).

## Motivation
- Reduce duplicated logic and inconsistent contracts across modules.
- Enforce UnifiedSymbolService as single source of truth; prevent fallback paths.
- Align gap detection with `GapDetector` and DI-based `IGapDetectorService`.

## Stage Plan
### Stage A (Deprecation & DI alignment)
- Mark legacy services as deprecated; block new imports.
- Provide `get_gap_detector_service()` in `zui/services/shared_resources` that resolves `IGapDetectorService` from DI and falls back to `GapDetector`.
- Update documentation and tests to avoid direct use of `GapAnalysisService`.

### Stage B (Replacement & Verification)
- Replace production calls from `gap_analysis_service` to `zservices/data/gap_detector.py` or `IGapDetectorService`.
- Update callers: handlers and services in zservices/zui to use DI-resolved detector.
- Verify with minimal CI subset: `ruff`, `mypy` (changed modules), `pytest -q` safe subset (exclude mutants).
- Confirm no remaining imports/calls via grep.

### Stage C (Deletion Window)
- Create backup ZIP: `backups/fix-8_stageC_YYYYMMDD_HHMM_trace_<trace_id>.zip` including before/after file lists.
- Delete files:
  - `zservices/data/gap_analysis_service.py`
  - `zservices/data/unified_download_core.py`
- Run full CI: `ruff`, `mypy --strict .`, `pytest`, contracts, E2E, import-linter.
- Maintain rollback path: restore files from backup or previous commit if regressions occur.

## Risks & Mitigations
- Risk: Hidden imports or tests referencing legacy files.
  - Mitigation: Stage B grep and replacements; CI validation before removal.
- Risk: Cycle dependencies or DI misconfiguration.
  - Mitigation: Use DI container consistently; avoid direct instantiation.
- Risk: Behavior drift.
  - Mitigation: Contract matrix alignment (GateDecision/DataGap/GapAnalysisResult); log parity.

## Rollback
- Keep ZIP backups and commit IDs.
- On failure: restore legacy files, re-run minimal CI, investigate, and re-plan replacement.

## Acceptance Criteria
- No remaining imports/calls to legacy services (grep clean).
- Minimal CI subset green during Stage B.
- Full CI green post Stage C.
- Documented trace_id and backup artifacts archived.
