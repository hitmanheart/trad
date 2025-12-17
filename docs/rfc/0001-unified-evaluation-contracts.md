# RFC-0001: Unified Evaluation Contracts and Method Naming

## Background

Current evaluator implementations expose multiple method names and return shapes for RL enhanced evaluation (e.g., `evaluate_rl_enhanced` returning `EvaluationResult` and a legacy expectation of `evaluate_rl_model_enhanced` returning a flattened dict). This divergence increases coupling across modules and complicates contract tests and maintenance.

## Goals

- Unify method naming and I/O contracts across evaluators.
- Ensure `PerformanceMetrics`, `EvaluationResult`, and `EvaluationConfig` have a consistent field matrix and stable semantics.
- Maintain backward compatibility during a deprecation window.
- Reduce adapters/legacy wrappers after migration completes.

## Proposed Changes

1. Method Naming and Entry Points
   - Standardize external RL enhanced entry to: `UnifiedTrainingEvaluator.evaluate_rl_model_enhanced(request)`.
   - Internally, allow `evaluate_rl_enhanced` to remain as an implementation detail. Public usage and tests should prefer `evaluate_rl_model_enhanced`.
   - `evaluate(request)` remains the unified dispatcher supporting `EvaluationRequest`, `EvaluationConfig`, and dict for backward compatibility.

2. Return Type and Flattening Strategy
   - Canonical return: `EvaluationResult` object.
   - Legacy compatibility: `evaluate_rl_model_enhanced` MAY return a flattened dict for existing tests that expect dicts. This should be time-boxed and phased out after migration (see Timeline).
   - Flattened keys include: `success`, `evaluator_type`, `evaluation_mode`, `performance_metrics` (nested fields), `metadata`. Historical/trade data may be included under `portfolio_history` and `trade_history` if present.

3. Field Matrix Alignment
   - `PerformanceMetrics` must consistently cover:
     - Gains: average_return, cumulative_return, win_rate.
     - Risk: volatility (annualized), downside_deviation (annualized), max_drawdown.
     - Efficiency: sharpe_ratio, sortino_ratio, calmar_ratio.
     - Trade Stats: total_trades, avg_trade_return, profit_factor.
     - Relative: alpha, beta, tracking_error (vs benchmark returns when provided).
     - RL: mean_episode_reward, std_episode_reward.
   - `EvaluationResult` must include: success, evaluator_type, evaluation_mode, performance_metrics, portfolio_history (optional), trade_history (optional), metadata.
   - `EvaluationConfig` must include: evaluator_type, evaluation_mode, dataset/configuration hooks, and RL-specific parameters when applicable.

4. Deprecations
   - Mark direct external usage of `evaluate_rl_enhanced` as deprecated in favor of `evaluate_rl_model_enhanced`.
   - Maintain compatibility wrapper for two minor releases before removal.

5. Cross-Module Contract Enforcement
   - Align contract tests under `tests/contracts/` to call the unified entry and check field matrix consistency.
   - Maintain IO alignment matrix in `share/contracts` and ensure evaluator implementations honor it.
   - Add import-linter rules to prevent divergent evaluators from exposing inconsistent external APIs.

## Migration Plan

- Phase 1 (Immediate): Provide `evaluate_rl_model_enhanced` wrapper calling internal implementation and flattening for legacy tests. Update contract tests to prefer unified entry.
- Phase 2: Gradually migrate modules to consume `EvaluationResult` objects instead of flattened dicts; reduce reliance on legacy keys.
- Phase 3: Remove legacy flattening behavior and adapter after coverage and contract gates pass consistently (>85% coverage, mutation kill >60%).

## Rollback Path

- If regressions occur, re-enable the wrapper with flattening and restrict new changes to internal implementations until contract alignment is restored.

## Risks and Impact

- Low risk: wrapper adds only a compatibility layer without altering core evaluator logic.
- Impact: improves consistency, reduces maintenance overhead, clarifies IO contracts.

## Timeline

- Week 1–2: Implement wrapper, align tests, publish contract matrix.
- Week 3–4: Migrate call sites to `EvaluationResult` object consumption.
- Week 5–6: Remove legacy flattening; finalize docs and deprecation notices.

## Appendix: IO Alignment Matrix (Summary)

- Input: `EvaluationConfig` with `EvaluatorType` and `EvaluationMode`.
- Output: `EvaluationResult` containing `PerformanceMetrics` and optional histories.
- Compatibility: optionally flattened dict through `evaluate_rl_model_enhanced` during migration.
