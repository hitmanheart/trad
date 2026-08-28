# Evidence Policy

文件路径：`ai_trading/skills/trading-decision/references/evidence-policy.md`

文件职责：定义四席组合裁决时的证据优先级、冲突处理和引用边界。

## Priority

1. Decision clock, per-seat account, holdings, sellable quantities, and deterministic execution contract.
2. Same-day selector TopN and complete policy RAW rows.
3. Same-day market and breadth facts, then exact-date stock behavior, structure intent, sector resonance, and funding facts in the frozen local projection.
4. Timestamped external facts frozen by `market-research`, only when their source, time, applicable symbols, and source tier are valid.

Higher priority means stronger factual authority, not an automatic buy or sell direction. A policy mapping, sector move, or historical relationship does not prove a company order, profit impact, or price catalyst.

## Conflicts and gaps

- Cite JSON Pointer paths under `/model_input` or `/external_evidence/<index>` in `evidence_refs`, including opposing facts when material.
- Prefer symbol-specific local paths when present. Global sector facts are context, not proof that a stock belongs to or benefits from a sector.
- External evidence with non-empty `symbols` may support only a target whose symbol is listed. Market-wide evidence uses an empty symbol list.
- Prefer dated primary facts and account constraints. Record `evidence_conflict` rather than silently choosing the favorable interpretation.
- Missing news, sector, or funding detail is not negative evidence. Record `evidence_gap` when it could change the target.
- `secondary` evidence must not be the sole basis for a material RAW override.
- Abstain when account, eligible universe, complete RAW rows, or decision-time identity is missing or inconsistent.
