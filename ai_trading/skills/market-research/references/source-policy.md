# Source Policy

文件路径：`ai_trading/skills/market-research/references/source-policy.md`

文件职责：定义 A 轨外部补证的数据源分工、采用标准和降级方式。

## Source routing

1. Local compact facts remain the reproducible baseline. Do not query MCP merely to duplicate complete local OHLCV, breadth, stock behavior, or structure facts.
2. Tushare MCP is the structured supplement:
   - market and liquidity: `index_dailybasic`, `moneyflow_mkt_dc`, `moneyflow_hsgt`, `margin`;
   - sector mapping and strength: `ths_index`, `ths_daily`, `ths_member`, `dc_index`, `dc_daily`, `dc_member`, `moneyflow_ind_ths`, `moneyflow_ind_dc`, `moneyflow_cnt_ths`;
   - stock funding and behavior: `moneyflow`, `moneyflow_dc`, `margin_detail`, `cyq_perf`, `cyq_chips`, `top_list`, `top_inst`;
   - company hard events: `forecast`, `express`, `income`, `fina_indicator`, `share_float`, `stk_holdertrade`, `repurchase`, `anns_d`, `stk_shock`, `stk_high_shock`, `stk_alert`;
   - macro and text indexes: `npr`, `cn_schedule`, `news`.
3. WebSearch supplies source semantics and current public information. Prefer regulators, exchanges, company filings, government sites, and primary releases; then authoritative financial media. Search snippets alone are not evidence.

## Decision-oriented routing

Use external calls only where the answer could change ranking, sizing, portfolio risk, liquidity, turnover, or the choice to hold cash. The categories below are common routes, not an exhaustive checklist or fixed query order. Allocate the bounded call and evidence budget to the unresolved questions with the highest expected decision impact; skip a category when frozen local facts already answer it, and use another allowlisted, obtainable source when it is more material.

1. Resolve a target company's actual sector or industry membership with `ths_member` or `dc_member`; use company filings when a theme mapping depends on its real business.
2. Assess recent sector strength and persistence with `ths_daily` or `dc_daily`, then sector funding with `moneyflow_ind_ths`, `moneyflow_ind_dc`, or `moneyflow_cnt_ths` when those facts can distinguish candidates.
3. Assess stock-level funding and crowding with `moneyflow`, `moneyflow_dc`, `margin_detail`, `cyq_perf`, `cyq_chips`, `top_list`, and `top_inst` when they can change the decision. One-day inflow alone is not a trend.
   - `margin_detail` must first pass the local coverage audit for the requested date and exchange universe. If an exchange or material symbol segment is missing, record `partial`/`unknown`; do not build a complete market leverage aggregate or trigger a trade from the incomplete sample. A same-day MCP lookup may still corroborate a named candidate, but must be labeled symbol-level and cannot be generalized to the market.
4. Check current holdings and material RAW overrides for hard events: unlocks, reductions, repurchases, earnings, regulatory actions, suspension/resumption, or other dated announcements.
5. Keep adopted broad macro, policy, and event-calendar evidence to zero through three high-signal items. A direction statement is not company-order or earnings evidence.
6. Use valuation and financial endpoints only when they can distinguish otherwise similar targets or materially change risk for the relevant trader style.

## Overnight transmission

Tushare MCP is not the source of record for US overnight prices. When the trusted external-evidence cutoff reaches the execution morning, use official exchange/company releases or attributable first-party market data, with authoritative financial media only as a fallback.

Adopt an overnight-to-A-share claim only when the evidence chain supports:

```text
overnight catalyst or price move
  -> affected industry link
  -> target company's actual business relevance
  -> prior-day A-share sector or stock funding
  -> target's current price/structure stage
```

Keep only significant zero through three directions. Do not produce a fixed daily ranking of foreign sectors, infer orders from historical cooperation, or use an overseas ETF move as direct proof of an A-share company's profit impact.

## Adoption rules

- `official`: regulator, exchange, government, or official statistical source.
- `primary`: company filing, investor relations, or first-party market-data source.
- `authoritative_media`: established financial/news organization with a dated report.
- `secondary`: other attributable source; never the sole basis for a material RAW override.

Structured data and narrative sources answer different questions. A policy-to-industry mapping does not prove a company order or profit impact. A sector flow does not prove every member benefits. A missing announcement query does not prove no announcement exists.

Judge catalyst freshness by decision relevance, not age alone. Historical corporate actions may establish background, but a completed small shareholder increase, routine equity incentive, old cooperation announcement, or concept label cannot independently justify new exposure. Treat it as target-changing only when its present materiality is still unresolved or newly advancing and independent current price, sector, funding, earnings, or supply evidence confirms the transmission. Record both the announcement/event date and the evidence time so `trading-decision` can distinguish a live catalyst from stale context.

For funding claims, identify the metric and observation window. Distinguish market liquidity, northbound flow, margin activity, sector flow, stock order flow, and crowding; they are not interchangeable and must not be merged into a generic positive or negative `funding` claim.

## Failure handling

- Prefer batched date/symbol filters and request only fields needed for the decision.
- On quota or permission failure, do not loop. Use one official-web fallback when available, otherwise record the gap.
- `anns_d` and minute endpoints may be entitlement or frequency limited. Their failure must not block local-only analysis or be restated as a clean result.
- `external_evidence` is a fact table, not a tool log. Omit failed calls, unavailable searches, missing permissions, empty results, and statements that no claim was adopted; express their decision impact only through seat status, `abstain_reason`, or `evidence_gap`.
