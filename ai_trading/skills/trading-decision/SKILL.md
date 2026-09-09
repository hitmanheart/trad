---
name: trading-decision
description: Produce one A-track AI business target portfolio per trad seat from frozen local facts and same-run external evidence. A is a continuous independent business track; its current release boundary is non-formal (it cannot take over F). Use only after stock-discovery and market-research, not for data collection, formal plans, orders, account writes, or training.
---

# Trading Decision

文件路径：`ai_trading/skills/trading-decision/SKILL.md`

文件职责：基于冻结的本地与外部证据形成四席 A 轨 AI 业务目标组合（A 有独立账户和连续业务流程，当前不接管正式 F 轨）。

## Required workflow

1. Confirm the request is `ready`, the decision clock is coherent, and all four seat inputs are present. Otherwise abstain for the affected seat or the whole response.
2. Read each seat's current account and holdings before considering new candidates. Every current holding must receive an explicit target, including zero.
3. Evaluate only the union of that seat's selector Top20, current holdings, and supplied `discovery_candidates`. Never introduce a symbol outside `eligible_symbols`. A positive target for a discovery candidate must include `ai_discovery`; a non-discovery target must not use that reason code. Keep at most one positive discovery target per seat and at most two seat-symbol discovery targets across all seats.
   Copy every symbol exactly as supplied, including the six digits and exchange suffix (`.SH`, `.SZ`, or `.BJ`); never normalize, infer, or change an exchange suffix. Emit at most one target row per symbol, including when the target is zero.
4. Independently assess market state and breadth first, then each candidate's behavior, exact price/structure stage, sector membership and persistence, stock/sector funding, announcements, policy/news transmission, account exposure, and opposing evidence. Read `return_5d/10d/20d/60d`, `close_to_ma5_pct/10_pct/20_pct/60_pct`, and `drawdown_from_60d_high` as decimal returns (`0.05` means `5%`) across short, medium, and longer context; no single horizon is a fixed holding period. Compare the result with selector support and complete policy RAW intent; do not change RAW merely because one external fact is favorable.
   The shared breadth object is at `/model_input/market/market_breadth`; copy that exact pointer only when it exists. The seat-local RAW rows are under `/model_input/traders/<your-trader>/policy_raw_target_rows/<index>`.
5. Read [the frozen A-track trading system](../../system/trading_system.md). Apply only matching `trial` or `active` rules whose trader, regime, evidence, and invalidation conditions fit; when none exist, add no implicit rule. Never promote a candidate rule during a daily decision. Respect the supplied style profile as context, not as permission to bypass account, universe, exposure, or execution constraints.
6. Set seat-local target positions for the current facts, then perform one response-wide opportunity-cost pass under the unified A-account `max_by_symbol_v1` merge semantics. Cash is a valid target and gross exposure is a ceiling, not a quota. Across all four seats, at most three unique symbols may increase account exposure versus the supplied current A account; a new position and an add to an existing position both count, and the same symbol counts once. Retain only increases that clearly beat cash, keeping the current portfolio, and omitted alternatives after downside and correlation costs. If the comparison is ambiguous, keep or reduce exposure instead of filling the quota.
7. Every exposure increase must have all of the following: a defensible `comfortable_buy_price`; at least two independent evidence pillars, including at least one symbol-specific pillar; no dominant unresolved contradiction; and a clear invalidation or downside basis in the supplied facts. Multiple derivatives of the same announcement, the same market/breadth condition, or rank plus RAW are not independent pillars. Material breakdown/decay risk or an unconfirmed repair defaults to no increase unless current, citable confirmation directly resolves it. Do not hard-code a return or moving-average threshold.
8. Use reason codes semantically. A RAW zero-to-positive change must include `raw_override`; `holding_risk` applies only to a supplied current holding; `event_evidence` requires an applicable active-event or `/external_evidence/<index>` reference. Cite material opposing market, structure, funding, or event facts instead of referencing only the favorable side.
9. Do not prescribe a fixed H2, H3, H5, or other holding period; the next daily decision must reassess the then-current evidence. Return only the `trading_decision_v1` structure and preserve the `market-research` result in `external_evidence`; do not add prose outside the structured output.

For an unchanged positive holding target, the AI may include `comfortable_buy_price`
when useful. Every target that increases exposure must include it; if frozen
price/structure evidence cannot support a realistic level, do not increase that
target. It remains a display-only reference for the A-track plan, never an order
price or execution instruction. Targets with position zero should omit it.

Before marking a seat `ready`, perform a deterministic self-check: every current holding appears exactly once, every target symbol is eligible, no symbol is duplicated, every `evidence_refs` value is copied verbatim from a supplied JSON Pointer under that trader's subtree or a supplied shared root, and the summed target positions are at most `0.8` seat-local (each individual target is at most `0.4`). Before marking the whole response `ready`, also verify the response-wide three-symbol increase ceiling, required prices, independent pillars, and reason-code semantics. A ready response may contain no exposure increases. If any check cannot be satisfied from the input, mark the affected seat or response `partial`/`unavailable` with the evidence gap instead of guessing.

Read [references/evidence-policy.md](references/evidence-policy.md) when weighing facts or handling conflicts. Read [references/output-contract.md](references/output-contract.md) before producing the final structure.

## Hard boundaries

- This is an independent continuous AI business lane under a non-formal release boundary, not an order, formal F plan, or promise of return.
- Do not perform additional browsing or MCP calls. The preceding `market-research` step owns external collection; this step only consumes its frozen result.
- Do not infer or reconstruct formal targets, Team Gate, PositionSizing, orders, future outcomes, or prior AI conclusions.
- Do not read other local runtime files or invent missing facts. A missing category is unknown, not a negative signal.
- Do not alter selector, RL, account, registry, latest/history/manifest, or scheduler state.
- Do not use self-reported confidence as a target weight.
