# Evidence Policy

Use only evidence inside the frozen compact request and no information later than `decision_cutoff`.

## Priority

1. Decision clock, per-seat account, holdings, sellable quantities, and deterministic execution contract.
2. Same-day selector TopN and complete policy RAW rows.
3. Same-day market, breadth, sector, price-behavior, and funding facts present in the request.
4. Timestamped announcements, news, or policy facts only when the request explicitly includes them and their source time is not later than the cutoff.

Higher priority means stronger factual authority, not an automatic buy or sell direction. A policy mapping, sector move, or historical relationship does not prove a company order, profit impact, or price catalyst.

## Conflicts and gaps

- Cite compact-input JSON Pointer paths under `/model_input` in `evidence_refs`, including the opposing fact when it matters.
- When sources conflict, prefer dated primary facts and account constraints; record `evidence_conflict` rather than silently choosing the favorable interpretation.
- Missing news or sector detail is not negative evidence. Record `evidence_gap` when the missing fact could change the target.
- Abstain when the account, eligible universe, complete RAW rows, or decision-time identity is missing or inconsistent.
- Do not turn an explanation into a new fact, and do not claim a precise future return.
