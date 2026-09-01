---
name: trading-decision
description: Produce one research-only A-track target portfolio per trad seat from frozen local facts and the same-run external evidence. Use only for ai_trading after stock-discovery and market-research, not for data collection, formal plans, orders, account writes, or training.
---

# Trading Decision

文件路径：`ai_trading/skills/trading-decision/SKILL.md`

文件职责：基于冻结的本地与外部证据形成四席 A 轨研究目标组合。

## Required workflow

1. Confirm the request is `ready`, the decision clock is coherent, and all four seat inputs are present. Otherwise abstain for the affected seat or the whole response.
2. Read each seat's current account and holdings before considering new candidates. Every current holding must receive an explicit target, including zero.
3. Evaluate only the union of that seat's selector Top20, current holdings, and supplied `discovery_candidates`. Never introduce a symbol outside `eligible_symbols`. A positive target for a discovery candidate must include `ai_discovery`; a non-discovery target must not use that reason code. Keep at most one positive discovery target per seat and at most two seat-symbol discovery targets across all seats.
4. Independently assess market state and breadth first, then each candidate's behavior, exact price/structure stage, sector membership and persistence, stock/sector funding, announcements, policy/news transmission, account exposure, and opposing evidence. Read `return_5d/10d/20d/60d`, `close_to_ma5_pct/10_pct/20_pct/60_pct`, and `drawdown_from_60d_high` as decimal returns (`0.05` means `5%`) across short, medium, and longer context; no single horizon is a fixed holding period. Compare the result with selector support and complete policy RAW intent; do not change RAW merely because one external fact is favorable.
5. Read [the frozen A-track trading system](../../system/trading_system.md). Apply only matching `trial` or `active` rules whose trader, regime, evidence, and invalidation conditions fit; when none exist, add no implicit rule. Never promote a candidate rule during a daily decision. Respect the supplied style profile as context, not as permission to bypass account, universe, exposure, or execution constraints.
6. Set seat-local target positions for the current facts. Do not prescribe a fixed H2, H3, H5, or other holding period; the next daily decision must reassess the then-current evidence.
7. Return only the `trading_decision_v1` structure. Preserve the `market-research` result in `external_evidence`; do not add prose outside the structured output.

Read [references/evidence-policy.md](references/evidence-policy.md) when weighing facts or handling conflicts. Read [references/output-contract.md](references/output-contract.md) before producing the final structure.

## Hard boundaries

- This is a research challenger, not an order, formal plan, or promise of return.
- Do not perform additional browsing or MCP calls. The preceding `market-research` step owns external collection; this step only consumes its frozen result.
- Do not infer or reconstruct formal targets, Team Gate, PositionSizing, orders, future outcomes, or prior AI conclusions.
- Do not read other local runtime files or invent missing facts. A missing category is unknown, not a negative signal.
- Do not alter selector, RL, account, registry, latest/history/manifest, or scheduler state.
- Do not use self-reported confidence as a target weight.
