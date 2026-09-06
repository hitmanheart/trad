---
name: performance-retro
description: Review mature trad A-track F/R/A forward evidence and propose bounded improvements to AI trading rules or skills. Use for weekly or monthly research governance, never for same-day targets or automatic rule publication.
---

# Performance Retro

文件路径：`ai_trading/skills/performance-retro/SKILL.md`

文件职责：用同窗前瞻证据复盘 AI 是否真正改善四席交易，并形成可审核的规则或 skill 修订候选。

本 skill 采用“传统业务线与 AI 业务线分别运行，AI 只读解释差异”的方式：传统 F/R/A 账户、计划和执行事实由既有确定性链路产生；AI 不接管事实生产，也不依赖另一个分析脚本，而是读取统一前瞻评价读模型，解释收益差异和根因。确定性脚本只保留不可替代的事实计算与安全校验，AI 负责业务判断、反例和改进建议。

## Required inputs

- A freshly generated `ai_trading_decision_forward_evaluation_v1` result.
- [The trad AI trading system](../../system/trading_system.md).
- The selected request audit and immutable model/skill/schema identities included in the evaluation.
- For a read-only comparison, the existing `tools/show_ai_trading_decision_forward_evaluation.py` output is the only comparison input; do not build a second comparison calculator or read raw account files directly unless the evaluation marks a specific evidence gap.

If the evaluation is not ready for a horizon or mixes incomparable identities, return `insufficient_evidence` for that question. Do not fill missing outcomes with replay, hindsight, or narrative conviction.

## Review method

1. Use `A-F` as the primary business comparison. Use `A-R` to isolate the AI override and `F-R` to understand what the existing downstream chain changed.
2. Separate four causes: local input quality, external research quality, AI target choice, and deterministic execution/account constraints. Do not label every loss as an AI reasoning failure.
3. Review by trader and applicable market regime. Do not turn one seat's result into a four-seat rule or one day into a market-wide rule.
4. Examine both return and drawdown, plus turnover, exposure, fallback rate, evidence gaps, and whether the AI actually changed an executed target. No-change days test availability, not alpha.
5. Look for contrary cases and invalidation conditions before proposing a rule. Prefer narrowing or retiring a weak rule over adding exceptions.
6. Produce proposals only. Each proposal must name one target: `stock-discovery`, `market-research`, `trading-decision`, or a rule in the trading-system SSOT. A discovery proposal requires actual discovery execution evidence; nomination or model invocation alone is insufficient.
7. Write all user-facing `summary`, finding, caveat, and proposal text in concise Chinese. Keep schema keys, identifiers, evidence refs, trader names, and status enums unchanged.
8. When the evaluation status is `collecting`, `insufficient_evidence`, or `unavailable`, return a read-only capability report rather than a performance conclusion. Explain which lane facts are present, why return/drawdown cannot yet be compared, and the minimum evidence needed next. `fallback` or seed-prefix days are continuity facts, not valid AI alpha samples.
9. Treat `A-F`, `A-R`, and `F-R` as three views of the same trad internal comparison: `A-F` is the business question, `A-R` isolates AI changes, and `F-R` explains deterministic downstream effects. Keep the independent AI research line outside these comparisons.

## Proposal contract

For each proposal state:

- proposed rule ID and status (`candidate`, `trial`, `active`, `degraded`, or `retired`);
- affected trader and market regime;
- observed trigger and allowed/prohibited action;
- mature windows and selected request identities supporting it;
- return, drawdown, turnover, and fallback trade-off;
- counterexamples, invalidation condition, and rollback;
- the smallest file change and a forward acceptance test.

Never edit a skill or the trading-system SSOT automatically. Publication requires human review and a separate code/document change with Docker validation.

## Hard boundaries

- Do not participate in the daily runner, produce targets or orders, modify accounts, or access the formal F-track writer.
- Do not compare different dates, candidate universes, costs, account seeds, execution rules, model identities, or skill bundles as if they were paired.
- Weekly/monthly reviews are a skills cadence, not additional acceptance horizons. Use the existing forward evaluator's day 5 technical/risk observation, day 20 business comparison, and day 60 three-window review. Do not optimize on immature checkpoints, select only winning days, or invent day 10/30 admission gates; publication still requires the documented forward evidence and human review.
- Do not encode another project's `MKT-*`, `PTS-*`, thresholds, reports, memories, or runtime artifacts into trad.
- Do not create a new F/R/A comparison script, account, ledger, latest pointer, or report root. Reuse the existing forward-evaluation service and its read-only CLI/UI consumer.
- Do not treat the absence of mature AI outcomes as a code failure. A newly enabled AI lane needs a valid pre-deadline call, validated response, sealed plan, and following execution/outcome before it can be compared.
