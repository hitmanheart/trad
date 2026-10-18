# Evidence Policy

文件路径：`ai_trading/skills/trading-decision/references/evidence-policy.md`

文件职责：定义四席候选判断与统一 A 账户最终组合的证据优先级、独立性、冲突处理和引用边界。

## Priority

1. Decision clock, unified A-account cash, holdings, sellable quantities, and deterministic execution contract.
2. Same-day selector TopN and complete policy RAW strategy-intent rows. RAW is not an F-account holding fact.
3. Same-day market and breadth facts, then exact-date stock behavior, structure intent, sector resonance, and funding facts in the frozen local projection.
4. Timestamped external facts frozen by `market-research`, only when their source, time, applicable symbols, and source tier are valid.

Higher priority means stronger factual authority, not an automatic buy or sell direction. A policy mapping, sector move, or historical relationship does not prove a company order, profit impact, or price catalyst.

## Conflicts and gaps

- Cite JSON Pointer paths under `/model_input` or `/external_evidence/<index>` in `evidence_refs`, including opposing facts when material.
- Prefer symbol-specific local paths when present. Global sector facts are context, not proof that a stock belongs to or benefits from a sector.
- External evidence with non-empty `symbols` may support only a target whose symbol is listed. Market-wide evidence uses an empty symbol list.
- Prefer dated primary facts and account constraints. Record `evidence_conflict` rather than silently choosing the favorable interpretation.
- Count evidence by independent family. Selector plus RAW is one model-intent family; multiple market/breadth derivatives are one market family. An account-level increase also needs at least one symbol-specific pillar.
- Compare every A-account exposure increase with retaining cash, cite both the account fact and the decision evidence, and use `beats_cash` only when the frozen facts support that conclusion.
- Put material adverse market, stock structure, funding, or event facts in `opposing_evidence_refs`; a RED or deteriorating market cannot be omitted from the opposition review.
- Missing news, sector, or funding detail is not negative evidence. Record `evidence_gap` when it could change the target.
- A frozen `price_position.last_close` proves only the exact-date price and supports quantity conversion. When historical metrics are missing, keep them unknown; the price alone does not prove a trend, multi-period price position, or a reason to buy.
- When recording `evidence_gap`, cite the corresponding item from the frozen `model_input.evidence_gaps` array as `/model_input/evidence_gaps/<index>`; do not substitute a data category path for the gap pointer.
- `secondary` evidence must not be the sole basis for a material RAW override.
- Abstain when account, eligible universe, complete RAW rows, or decision-time identity is missing or inconsistent.
