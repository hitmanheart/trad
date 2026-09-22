---
name: trading-decision
description: Produce four attributed A-track candidate views and one final unified A-account portfolio from frozen local facts and same-run external evidence. A is a continuous independent business track; its current release boundary is non-formal (it cannot take over F). Use only after stock-discovery and market-research, not for data collection, formal plans, orders, account writes, or training.
---

# Trading Decision

文件路径：`ai_trading/skills/trading-decision/SKILL.md`

文件职责：基于冻结的本地与外部证据形成四席候选判断和唯一 A 统一账户最终组合（A 有独立账户和连续业务流程，当前不接管正式 F 轨）。

## Required workflow

1. Confirm the request is `ready`, the decision clock is coherent, and all four seat inputs are present. Otherwise abstain for the affected seat or the whole response.
2. Read each seat's current account and holdings before considering new candidates. Every current holding must receive an explicit target, including zero.
3. Evaluate only that seat's supplied `eligible_symbols`, which is the bounded union of selector Top20, current holdings, every complete `policy_raw_target_rows` active-slot symbol, and supplied `discovery_candidates`. Never introduce a symbol outside `eligible_symbols`. A positive target for a discovery candidate must include `ai_discovery`; a non-discovery target must not use that reason code. Do not impose a fixed count on positive discovery targets; the evidence, unified-account risk and opportunity cost decide the count.
   Before emitting targets, build one symbol-keyed map for the full union. When a symbol appears in both `policy_raw_target_rows`, `account.positions`, selector rows, or discovery rows, merge the relevant evidence references and decide one target in that map; an input occurrence is not a separate target. Copy every symbol exactly as supplied, including the six digits and exchange suffix (`.SH`, `.SZ`, or `.BJ`); never normalize, infer, or change an exchange suffix. Emit exactly one row for each current holding and each positive RAW target, including an explicit zero row when rejecting a RAW increase; emit at most one row for every other symbol.
4. First inventory every supplied fact and explicit gap that can change symbol ranking, position size, portfolio risk, turnover, liquidity, or the choice to hold cash. The following categories are examples, not an exhaustive checklist: independently assess market state and breadth, each candidate's behavior and exact price/structure stage, sector membership and persistence, stock/sector funding, announcements, policy/news transmission, account exposure, and opposing evidence. Read `return_5d/10d/20d/60d`, `close_to_ma5_pct/10_pct/20_pct/60_pct`, and `drawdown_from_60d_high` as decimal returns (`0.05` means `5%`) across short, medium, and longer context; no single horizon is a fixed holding period. Use all supplied relevant evidence and run read-only calculations, comparisons, statistics, and counterexample checks over the frozen input when they improve the decision. Compare the result with selector support and complete policy RAW intent; do not change RAW merely because one external fact is favorable.
   The shared breadth object is at `/model_input/market/market_breadth`; copy that exact pointer only when it exists. The seat-local RAW rows are under `/model_input/traders/<your-trader>/policy_raw_target_rows/<index>`.
5. Read [the frozen A-track trading system](../../system/trading_system.md). Apply only matching `trial` or `active` rules whose trader, regime, evidence, and invalidation conditions fit; when none exist, add no implicit rule. Never promote a candidate rule during a daily decision. Respect the supplied style profile as context, not as permission to bypass account, universe, exposure, or execution constraints.
6. Set seat-local candidate targets, then perform a separate response-wide comparison and directly emit the final unified A-account `portfolio_targets`. The compiler will not merge maxima or scale weights for you. Cover every A holding and every seat-positive symbol exactly once at account level; use an explicit zero target when the unified account rejects a seat proposal. Cash is a valid target and gross exposure is a ceiling, not a quota. Do not impose a fixed count of exposure increases: choose zero, a concentrated set, or a broader set only when the combined available evidence supports it. Retain only increases that clearly beat cash and omitted alternatives; if the comparison is ambiguous, keep or reduce exposure.
7. Every account-level exposure increase relative to the supplied A account must have all of the following: a defensible `comfortable_buy_price`; at least two independent evidence families, including at least one symbol-specific pillar; no dominant unresolved contradiction; a clear invalidation condition backed by supplied facts; and an explicit comparison with `cash_comparison_status=beats_cash`. Multiple derivatives of the same announcement, the same market/breadth condition, or selector rank plus RAW belong to one evidence family rather than independent pillars. When the market is RED or deteriorating, cite it as opposing evidence and explain why the stock still qualifies or do not increase it. Material breakdown/decay risk or an unconfirmed repair defaults to no increase unless current, citable confirmation directly resolves it. Do not hard-code a return or moving-average threshold. For every unified account-level target that carries `cash_constraint`, including a zero target, copy a supplied account-cash or execution-contract pointer into that final target's own `evidence_refs`; seat-level cash references do not substitute for the final account row.
8. Use reason codes semantically and cite at least one matching evidence category for every reason. A RAW zero-to-positive change must include `raw_override` and a RAW-row reference; `holding_risk` applies only to a supplied current holding and cites its account-position row; `market_regime`, `sector_state`, `price_behavior`, and `event_evidence` cite their corresponding supplied local or external facts. Cite material opposing market, structure, funding, or event facts instead of referencing only the favorable side.
9. Do not prescribe a fixed H2, H3, H5, or other holding period; the next daily decision must reassess the then-current evidence. Return only the `trading_decision_v2` structure and preserve the `market-research` result in `external_evidence`; do not add prose outside the structured output.

For an unchanged positive holding target, the AI may include `comfortable_buy_price`
when useful. Every target that increases exposure must include it; if frozen
price/structure evidence cannot support a realistic level, do not increase that
target. It remains a display-only reference for the A-track plan, never an order
price or execution instruction. The strict response schema requires the key on
every target; emit JSON `null` for a zero target or when no defensible level is
available.

Before marking a seat `ready`, perform a deterministic self-check over its symbol-keyed candidate array: every A current holding and every positive RAW target appears exactly once, every target symbol is eligible, no symbol is duplicated, and every `evidence_refs` value is copied verbatim from a supplied JSON Pointer under that trader's subtree or a supplied shared root. Before marking the whole response `ready`, verify all four seats are ready and the separate account-level array covers every A holding and every seat-positive symbol exactly once. Verify `source_traders` contains only seats with a positive target for that symbol, every account increase has its required supporting, opposing, invalidation, and cash-comparison fields and references, every account target is within the single-position cap, and the sum is within the account gross-exposure cap without compiler scaling. A ready response may contain no exposure increases. If any check cannot be satisfied, mark the response `partial`/`unavailable` instead of guessing.

Read [references/evidence-policy.md](references/evidence-policy.md) when weighing facts or handling conflicts. Read [references/output-contract.md](references/output-contract.md) before producing the final structure.

Do not read other local runtime files or extend the frozen daily input. Report material missing facts as evidence gaps; recurring decision-relevant gaps belong in `performance-retro` proposals for the existing upstream producer, not in a new daily side channel.

## Hard boundaries

- This is an independent continuous AI business lane under a non-formal release boundary, not an order, formal F plan, or promise of return.
- Do not perform additional browsing or MCP calls. The preceding `market-research` step owns external collection; this step only consumes its frozen result.
- Do not infer or reconstruct formal targets, Team Gate, PositionSizing, orders, future outcomes, or prior AI conclusions.
- Do not read other local runtime files or invent missing facts. A missing category is unknown, not a negative signal.
- Do not alter selector, RL, account, registry, latest/history/manifest, or scheduler state.
- Do not use self-reported confidence as a target weight.
