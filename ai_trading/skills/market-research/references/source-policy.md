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
3. The unattended daily runner may perform one bounded native web-search pass in addition to Tushare MCP. For an adopted Tushare structured fact:
   - use `https://tushare.pro/` as `source_url` unless the MCP result supplies another attributable HTTPS source;
   - use `secondary` as `source_tier` for Tushare-hosted structured data;
   - state the endpoint, observation or trade date, metric and window, and applicable market or symbol scope in `fact` so the generic URL does not hide the actual query lineage;
   - when the MCP result supplies an attributable official, company, exchange, government, first-party market-data, or authoritative-media HTTPS source, use that source and classify its tier normally.
   - web-search results must be opened/validated at the source URL; snippets alone are leads, not evidence. Prefer regulators, exchanges, company filings, government sites and primary releases.

## Decision-oriented routing

Use external calls only where the answer could change ranking, sizing, portfolio risk, liquidity, turnover, or the choice to hold cash. The categories below are common routes, not an exhaustive checklist or fixed query order. Allocate the bounded call and evidence budget to the unresolved questions with the highest expected decision impact; skip a category when frozen local facts already answer it, and use another allowlisted, obtainable source when it is more material.

1. Resolve a target company's actual sector or industry membership with `ths_member` or `dc_member`; use company filings when a theme mapping depends on its real business.
2. Assess recent sector strength and persistence with `ths_daily` or `dc_daily`, then sector funding with `moneyflow_ind_ths`, `moneyflow_ind_dc`, or `moneyflow_cnt_ths` when those facts can distinguish candidates.
   - For the few decision-relevant sectors, separate absolute price performance from changes in relative strength against the same available benchmark. Use the same sector classification, dates, and return window across observations; disclose comparison scope and do not infer a market-wide rank from a selected subset.
   - Check whether relative strength persists across available observations. A one-period jump followed by reversal does not establish sustained rotation; a sector falling less than the market is relatively defensive, not sufficient evidence of an advancing market leader.
   - When attributable constituent-price evidence is available, distinguish strength concentrated in a few leaders from broad participation. A rising sector index alone does not prove that most constituents are strengthening; global market breadth or concentration cannot substitute for that sector's constituent evidence.
   - Keep unavailable sector history, benchmark comparisons, or constituent breadth unknown. Use this analysis to prioritize bounded research and compare eligible candidates; it creates no automatic buy, exposure threshold, mandatory extra calls, or full-market scan. Preserve the existing source, cutoff, evidence-budget, and gap requirements.
3. Assess stock-level funding and crowding with `moneyflow`, `moneyflow_dc`, `margin_detail`, `cyq_perf`, `cyq_chips`, `top_list`, and `top_inst` when they can change the decision. One-day inflow alone is not a trend.
   - `margin_detail` must first pass the local coverage audit for the requested date and exchange universe. If an exchange or material symbol segment is missing, record `partial`/`unknown`; do not build a complete market leverage aggregate or trigger a trade from the incomplete sample. A same-day MCP lookup may still corroborate a named candidate, but must be labeled symbol-level and cannot be generalized to the market.
4. Check current holdings and material RAW overrides for hard events: unlocks, reductions, repurchases, earnings, regulatory actions, suspension/resumption, or other dated announcements.
   - When the compact request marks `event_risk.scan_due=true`, the local event ledger's `no_matching_events` status is not a fresh scan result. Make one bounded allowlisted MCP or web-search attempt first; if both are unavailable, preserve the gap rather than treating the ledger status as a clean result.
5. Keep adopted broad macro, policy, and event-calendar evidence to zero through three high-signal items. A direction statement is not company-order or earnings evidence.
6. Use valuation and financial endpoints only when they can distinguish otherwise similar targets or materially change risk for the relevant trader style.

## Overnight transmission

Tushare MCP is not the source of record for US overnight prices. Adopt an overnight US fact only when the frozen local input, an allowlisted MCP result, or a validated bounded web-search result supplies a dated, attributable HTTPS official, first-party, or authoritative-media source. Otherwise keep overnight transmission as an explicit evidence gap; do not infer it from model memory or invent a source.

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

For funding claims, identify the metric, unit, and observation window. Local `funding` comes from Tushare `moneyflow`: `net_mf_amount` and the large/medium/small net amounts are in 10,000 CNY, while `net_mf_vol` is in lots (100 shares per lot). The tier amounts are buy minus sell within each tier; do not add them to reconstruct the separately supplied total or mix these values with yuan, shares, or another endpoint without unit normalization. One day's order flow does not establish a persistent funding trend or a change in actual holdings. Distinguish market liquidity, northbound flow, margin activity, sector flow, stock order flow, and crowding; they are not interchangeable and must not be merged into a generic positive or negative `funding` claim.

## Failure handling

- Prefer batched date/symbol filters and request only fields needed for the decision.
- On quota or permission failure, do not loop. Use one bounded web-search fallback only for the same material question when available; otherwise retain the gap.
- `anns_d` and minute endpoints may be entitlement or frequency limited. Their failure must not block local-only analysis or be restated as a clean result.
- `external_evidence` is a fact table, not a tool log. Omit failed calls, unavailable searches, missing permissions, empty results, and statements that no claim was adopted; express their decision impact only through seat status, `abstain_reason`, or `evidence_gap`.
