# Output Contract

The executable schema is `config/schemas/trading_decision_v1.schema.json`. This reference explains semantics and must not duplicate or override that file.

## Correlation

- Echo only the supplied `ai_input_fingerprint` to correlate this untrusted response with its compact request.
- Date, cutoff, upstream identities, model, skill bundle, policy version, and CLI identity belong to the trusted request or runner receipt. They must not be restated as model-generated facts.
- `ready` means all four seats have defensible complete targets. `partial` means at least one seat abstained or has a material evidence gap. `unavailable` means no defensible A decision can be produced.
- The result is always an untrusted A-track research candidate until deterministic validation succeeds.

## Seat decisions

- Every current holding must appear in `targets`, even when its target is zero.
- A non-held eligible symbol may be omitted only when its target is zero. Any positive target must be in that seat's `eligible_symbols`.
- `target_position_seat_local` reuses the existing RL seat-local position semantic. The target compiler applies seat-local position and gross-exposure caps. A later isolated execution stage applies cash, T+1, lot, tradability, and fee constraints; this response and the target compiler do not claim orders or fills.
- Each target's `reason_codes` are broad attribution categories. Use `/model_input/...` evidence paths for the concrete basis instead of inventing new reason labels.
- Seat-specific evidence must stay under that seat's `/model_input/traders/<trader>/...` subtree. Shared decision-context, market, execution-contract, and evidence-gap paths may be cited by every seat.
- `abstain_reason` is null only when the seat decision is usable; otherwise state the blocking gap briefly.

Never output orders, quantities, formal targets, or free-form text outside the schema.
