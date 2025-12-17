# RFC: Unify IUnifiedMapper naming and signatures

## Summary
- Baseline: share/interfaces/i_unified_mapper.py defines the canonical contract.
- Goal: unify naming/signatures across zcore and zservices, add compatibility aliases, and define deprecation schedule without breaking backward compatibility.

## Scope
- Modules: zcore/mapping/*, zservices/utils/mapping/*, share/interfaces/i_unified_mapper.py.
- Methods (contract baseline):
  - map_data_fields(df, source, mapping_type="default") -> DataFrame
  - batch_map_data_fields(data_input, source=None, mapping_type="default") -> list[DataFrame] | dict[str, DataFrame]
  - map_akshare_fields(df), map_tushare_fields(df), map_baostock_fields(df), map_tushare_minute_fields(df), map_tushare_financial_fields(df)
  - map_general_fields(df, source)
  - standardize_dataframe(df, field_spec) -> DataFrame
  - map_market_state(raw_state, market="A股") -> str; map_trading_session(current_time, market="A股") -> str; is_trading_time(current_time, market="A股") -> bool
  - map_environment_to_threshold(env_indicators, strategy="default") -> dict[str, float]; batch_map_thresholds(environments, strategy="default") -> list[dict[str, float]]
  - get_data_source_mapping(source) -> dict[str, str]; get_supported_data_sources() -> list[str]
  - get_supported_threshold_strategies() -> list[str]
  - validate_data_mapping(df, source) -> dict[str, Any]; validate_environment_indicators(env_indicators) -> dict[str, Any]
  - get_mapping_stats() -> dict[str, Any]

## Changes
1) Canonical methods (keep):
   - get_supported_threshold_strategies(), get_mapping_stats()
   - reload_configs()
2) Compatibility aliases (temporary, deprecate later):
   - get_supported_strategies() -> get_supported_threshold_strategies() [deprecated]
   - get_mapping_statistics() -> get_mapping_stats() [deprecated]
   - reload_config() -> reload_configs() [deprecated]
3) Validation unification:
   - zcore.UnifiedMapper currently has duplicate `validate_data_mapping` with signature `(source, fields)`; rename to `validate_mapping_coverage(source, fields)` and keep contract method `validate_data_mapping(df, source)`.
   - Add `validate_environment_indicators(env_indicators)` to zcore.UnifiedMapper (wrapper to threshold_mapper).
4) Health check messages unify to English strings only.

## Deprecation plan
- Phase A (now): add aliases + warnings in English; no removals.
- Phase B (after CI green for two consecutive releases):
  - Mark aliases as deprecated in docs and log only once per process (rate-limited).
  - Encourage callers to migrate to canonical names.
- Phase C (RFC follow-up, requires acceptance): remove aliases.

## Backward compatibility
- All changes preserve existing call paths via aliases.
- Statistics payload: provide superset structure in alias `get_mapping_statistics()` to avoid consumer breakage.

## Rollback
- If regressions occur: revert alias warnings and method renames; restore previous behavior using backups and recoverable commits.

## Tasks
- Implement alias warnings in zcore/zservices.
- Rename zcore `validate_data_mapping(source, fields)` to `validate_mapping_coverage`.
- Add zcore `validate_environment_indicators` wrapper.
- Standardize health_check messages to English.
- Verify mypy Protocol compliance for both implementations.

## Risks
- Low: changes are additive with alias fallbacks; message text changes only.
