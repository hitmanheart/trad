---
name: stock-discovery
description: Compare A-track AI-business additions from each trad seat's frozen local rank 21-28 candidates. A is a continuous independent business track with a non-formal release boundary; use only before market-research and trading-decision, never for market-wide scans, formal plans, training, or writes.
---

# Stock Discovery

文件路径：`ai_trading/skills/stock-discovery/SKILL.md`

文件职责：从 compact request 已冻结的本地宽候选中，按四席风格选择少量值得进入后续研究的额外股票。

## Required workflow

1. Confirm the request is `ready` and all four seat inputs are present. Treat each seat's `discovery_candidates` as the complete discovery boundary.
2. For each seat, compare only its supplied rank `21..28` candidates using selector rank/score, `avg_amount_60d`, `float_mv_billion`, `return_20d`, `volatility_20d`, the seat style profile, account state, and any local evidence already projected for those symbols. Use the seat's Top20, RAW intent, current holdings, and cash only as opportunity-cost baselines; never nominate from outside `discovery_candidates`.
3. Prefer candidates whose liquidity, volatility, price stage, and downside profile fit the seat. A nomination must have a clear incremental case over the seat's marginal Top20/RAW alternative, keeping an existing holding, and holding cash. Reject a candidate when that superiority is not evidenced, evidence is missing or internally inconsistent, the structure is materially damaged without current confirmation, the candidate is excessively crowded or volatile for that seat, or it duplicates current exposure.
4. Do not use a fixed nomination count. Nominate every discovery symbol whose incremental case is strong enough to justify the limited downstream research budget and unified-account opportunity cost; selecting none, one, or several is valid. Rank alone and "worth researching" are insufficient.
5. Pass nominations only as context for the following `market-research` and `trading-decision` steps. A discovery nomination is not a target or order. A final positive target for it must include the `ai_discovery` reason code and a concrete evidence reference to that seat's `discovery_candidates` row.

## Hard boundaries

- Do not browse, call MCP, read other files, or scan the full market.
- Do not introduce a symbol absent from the matching seat's `discovery_candidates`.
- Do not create a fifth Trader, a separate stock pool, a persistent artifact, or any write.
- Do not alter selector, RL, policy RAW, account, registry, latest/history/manifest, or formal state.
- Do not use rank or score alone as a buy decision. The later skills own evidence collection and portfolio targets.
