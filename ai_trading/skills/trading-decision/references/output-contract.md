# Output Contract

文件路径：`ai_trading/skills/trading-decision/references/output-contract.md`

文件职责：解释当前 `trading_decision_v2` 的业务语义和旧 v1 历史兼容边界；机器校验以 schema 为准。

The current executable schema is `config/schemas/trading_decision_v2.schema.json`. `trading_decision_v1` is immutable history-only. This reference explains semantics and must not duplicate or override the current schema.

## Correlation

- Echo only the supplied `ai_input_fingerprint` to correlate this untrusted response with its compact request.
- Date, cutoff, upstream identities, model, skill bundle, policy version, and CLI identity belong to the trusted request or runner receipt.
- `ready` means all four seats have defensible candidate targets and the response has one complete unified A-account `portfolio_targets` decision. `partial` means at least one seat abstained or the account portfolio has a material gap. `unavailable` means no defensible A decision can be produced.
- The result remains an untrusted A-track candidate until Docker validation succeeds.

## External evidence

- `external_evidence` contains only facts adopted by the preceding `market-research` step. An empty list is valid when local evidence is sufficient or external sources are unavailable.
- Retrieval status is never external evidence. Tool failures, search misses, inaccessible sources, permission/quota errors, empty results, and "no evidence adopted" statements must be omitted from this list.
- `evidence_time` is a timezone-aware publication or observed time no later than the trusted cutoff.
- `source_url` is the adopted HTTPS source. Search snippets, undated claims, and inaccessible pages are not evidence.
- `symbols` is empty for market-wide facts and contains only directly applicable eligible symbols for stock facts.

## Seat candidate decisions

- Every current holding and every positive `policy_raw_target_rows` symbol appears in `targets`, including when the AI target is zero. Other non-held eligible symbols may be omitted when their target is zero.
- A positive target drawn from the seat's `discovery_candidates` includes `ai_discovery`; other targets do not. The compiler does not impose a fixed discovery or exposure-increase count; all targets still obey the eligible universe, evidence, account and exposure contracts.
- `target_position_seat_local` reuses the existing RL seat-local semantic for candidate intent and attribution. It is not an A-account weight and is never mechanically merged into a validated final account portfolio.
- `comfortable_buy_price` is semantically optional and only for a positive target. The strict Responses schema requires the key on every target, so emit JSON `null` when no defensible level is available. It is an AI-read display reference derived from frozen price/structure evidence; it is not a limit price, order instruction, or execution guarantee.
- `external_evidence.event` is semantically optional and must be JSON `null` for non-event facts. When present, the nested event object includes all declared keys; use `null` for unavailable optional event attributes. This keeps the provider's strict schema and the compiler's facts-only semantics aligned.
- Use `/model_input/...` or `/external_evidence/<index>` for concrete reasons. Seat-local local evidence stays under the matching trader subtree.
- Every reason code must have a matching evidence category: selector reasons cite selector rows, RAW reasons cite RAW rows, holding risk cites the account position, and market/sector/price/event reasons cite the corresponding supplied local or external fact.
- `evidence_gap` has a distinct machine-checkable category: the target must cite at least one exact `/model_input/evidence_gaps/<index>` JSON Pointer in `evidence_refs`. A concrete path whose value is partial or missing does not satisfy this reason by itself. If no matching gap pointer exists, use `partial`/`unavailable` instead of emitting an unsupported `ready` target.
- `abstain_reason` is null only when the seat decision is usable.

## Unified A-account decision

- Top-level `portfolio_targets` is the only current validated A-account target view. It contains exactly one row for every supplied A holding and every symbol with a positive target from any seat. A rejected proposal remains present with `target_position_account=0`.
- The AI emits final account weights directly within the supplied single-symbol and gross-exposure caps. The compiler rejects excess exposure; it does not scale or merge seat weights.
- `source_traders` contains only seats that emitted a positive candidate target for that symbol. A seat with a zero target is not a source.
- Every account exposure increase relative to the supplied A account must include a non-null `comfortable_buy_price`, at least two `supporting_evidence_refs` from independent evidence families, and at least one symbol-specific supporting reference. Selector plus RAW is one model-intent family, and multiple market/breadth pointers are one market family.
- Any unified account target carrying `cash_constraint`, including an explicit zero target, must copy at least one supplied account-cash or execution-contract pointer into that final target's own `evidence_refs`; a seat-level cash reference does not satisfy the final account row.
- Every increase records material `opposing_evidence_refs`, an `opposing_evidence_status` of `no_dominant_opposition` or `resolved`, and a concise `opposing_evidence_assessment`. A RED or deteriorating supplied market state must be included among opposing references.
- Every increase records an actionable `invalidation_condition` with `invalidation_evidence_refs` and a `cash_comparison` backed by `cash_comparison_evidence_refs`. `cash_comparison_status` must be `beats_cash`; otherwise the target may not increase.
- The number of positive targets is a decision outcome, not a quota. Zero, concentrated, or broad exposure is valid only when every increase passes the same evidence and cash-opportunity-cost checks.

## Deterministic identity checks

- Copy each target symbol byte-for-byte from the supplied input. The exchange suffix is part of the identity; `603626.SH` and `603626.SZ` are different symbols.
- Build the final seat output as a symbol-keyed map before serializing it. When the same symbol occurs in RAW, account positions, selector, or discovery input, merge its relevant evidence into one decision row; never serialize one row per source occurrence. Current holdings and positive RAW targets must each appear exactly once, even when the target is zero.
- Copy `evidence_refs` verbatim from supplied JSON Pointer paths. Do not invent, shorten, or move a seat-local path to another trader subtree. When a required pointer is absent, use `partial`/`unavailable` rather than guessing.
- Build `portfolio_targets` as a second symbol-keyed map after all four seat decisions. Recheck coverage, source attribution, evidence-family independence, opposing facts, invalidation, cash comparison, individual cap, and gross cap before returning `ready`.

Never output orders, quantities, formal targets, confidence, or free-form text outside the schema.
