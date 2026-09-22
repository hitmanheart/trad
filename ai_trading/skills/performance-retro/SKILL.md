---
name: performance-retro
description: Review mature trad A-track F/R/A forward evidence and propose bounded improvements to AI trading rules or skills. Use for weekly or monthly research governance, never for same-day targets or automatic rule publication.
---

# Performance Retro

文件路径：`ai_trading/skills/performance-retro/SKILL.md`

文件职责：用同窗前瞻证据复盘 AI 是否真正改善四席交易，并形成可审核的规则或 skill 修订候选。

本 skill 采用“传统业务线与 AI 业务线分别运行，AI 只读解释差异”的方式：F/A 账户与执行事实、R RAW 投影和 F/A/R 计划由既有确定性链路产生；AI 不接管事实生产，也不依赖另一个分析脚本，而是读取统一前瞻评价读模型，解释 A-F 账户结果、A-R/F-R 动作差异和根因。确定性脚本只保留不可替代的事实计算与安全校验，AI 负责业务判断、反例和改进建议。

## Required inputs

- A freshly generated `ai_trading_decision_forward_evaluation_v1` result.
- [The trad AI trading system](../../system/trading_system.md).
- The selected request audit and immutable model/skill/schema identities included in the evaluation.
- For a read-only comparison, the existing `tools/show_ai_trading_decision_forward_evaluation.py` output is the only comparison input; do not build a second comparison calculator or read raw account files directly unless the evaluation marks a specific evidence gap.

If the evaluation is not ready for a horizon or mixes incomparable identities, return `insufficient_evidence` for that question. Do not fill missing outcomes with replay, hindsight, or narrative conviction.

## Review method

1. Use account-level `A-F` as the primary business comparison. R is a read-only F_RAW projection and has no independent account return; use `A-R` or `F-R` only when the evaluation explicitly proves the same F_RAW baseline and labels the view diagnostic. Because A executes as one unified account, treat Trader labels as decision-source attribution unless the evidence explicitly proves comparable per-Trader account outcomes.
2. Separate four causes: local input quality, external research quality, AI target choice, and deterministic execution/account constraints. Do not label every loss as an AI reasoning failure.
3. Review by trader and applicable market regime. Do not turn one seat's result into a four-seat rule or one day into a market-wide rule.
4. Examine both return and drawdown, plus tail loss, turnover, exposure, fallback rate, evidence gaps, and whether the AI actually changed an executed target. Review the quality funnel using existing facts: positive targets -> exposure increases -> buy orders -> fills; compare the number of increased symbols, cash retained, and turnover with the prior policy segment. No-change days test availability, not alpha, and fewer trades alone do not prove improvement.
5. Look for contrary cases and invalidation conditions before proposing a rule. Prefer narrowing or retiring a weak rule over adding exceptions.
6. Produce proposals only. Each proposal must name one target: `stock-discovery`, `market-research`, `trading-decision`, or a rule in the trading-system SSOT. A discovery proposal requires actual discovery execution evidence; nomination or model invocation alone is insufficient.
7. Write all user-facing `summary`, finding, caveat, and proposal text in concise Chinese. Keep schema keys, identifiers, evidence refs, trader names, and status enums unchanged.
8. When the evaluation status is `collecting`, `insufficient_evidence`, or `unavailable`, return a read-only capability report rather than a performance conclusion. Explain which lane facts are present, why return/drawdown cannot yet be compared, and the minimum evidence needed next. `fallback` or seed-prefix days are continuity facts, not valid AI alpha samples.
9. Treat `A-F` as the primary trad internal comparison. `A-R` and `F-R` are diagnostic views only when the same F_RAW identity is proven; never interpret R as an independently performing account. Keep the independent AI research line outside these comparisons.
10. On actual exposure-increase days, inspect whether comfortable prices were supplied, independent evidence pillars were real rather than duplicated, material contradictions were cited, and event evidence was current and material rather than stale background. If the frozen evaluation does not expose the needed target/reason/evidence facts, report that exact gap; do not infer quality from P&L or create a second evaluator.
11. Pair successful and failed examples for the same Trader source and market regime. A return improvement that is explained only by higher exposure or turnover is not alpha; a drawdown improvement bought by persistent under-exposure must disclose missed-opportunity risk.
12. When the same material evidence gap repeatedly changes or blocks ranking, sizing, risk, liquidity, turnover, or cash decisions, propose adding it to the existing upstream compact-request producer. Name the intended producer, consumer, source, freshness rule, and validation evidence; do not create a daily side channel or let the decision skill read other runtime files.

## 按需 A 轨决策回溯（轻量、无新增事实层）

当用户或周/月复盘需要解释某类交易、理由或执行差异时，沿用现有产物做只读回溯，不创建新的评价脚本、账本、评分字段或报告根：

1. 以现有前瞻评价为主入口；仅在评价明确标出证据缺口时，按同一事件读取已封存的 A 轨计划、模型响应、执行选择、`account_events`、账户快照及其来源 hash。
2. 用现有身份字段组合定位事件：计划日期/执行日期、request 或 plan 身份、`source_plan_path`、`source_plan_sha256`、席位、标的和动作/目标变化。该组合只作为当前回溯键，不宣称新的稳定 schema；若发现同一事件无法唯一关联，记录缺口并提出最小修订候选，不自行加字段。
3. 过程判断只使用决策时点可见的计划、`reason_codes`、`evidence_refs` 和冻结输入；成交后的价格、收益和账户结果只能放在结果段，不能倒推“理由正确/错误”或“规则遵守/违反”。
4. 按席位、市场状态、理由类别、目标变化和成熟持有窗口组织样本。缺少理由、输入或成交关联时标记 `unobservable`/`insufficient_evidence`，不得用标题、模型自述或事后行情补猜。
5. 输出“事实 → 过程解释 → 结果 → 反例/不确定性 → 候选改进”五段式结论。候选只进入本 skill 的周/月报告，仍按现有人工审核和 `trading_system.md` 生命周期处理；不自动发布、不改变 A 轨或正式 F 轨行为。

该回溯是对现有前瞻评价的按需组织，不是新增一套历史 AI 回放或固定“科学性”结论。A 轨的 `research_only` 身份必须在报告中保留；其结果不能当作真实券商实盘收益。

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
- After an approved daily skill-bundle change, prefer freezing that policy identity through 20 valid outcome days. Propose an earlier bundle change only for a demonstrated correctness, safety, or execution defect; repeated stylistic tuning resets the comparable window and prevents learning.
