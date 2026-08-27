---
name: trading-decision
description: Produce one research-only A-track target portfolio per trad seat from a frozen compact evidence pack. Use only for the isolated ai_trading_decision workflow, not for formal plans, orders, account writes, training, or broad market research.
---

# Trading Decision

Produce a point-in-time research target portfolio for each supplied trader seat. Treat the compact request as the complete fact boundary.

## Required workflow

1. Confirm the request is `ready`, the decision clock is coherent, and all four seat inputs are present. Otherwise abstain for the affected seat or the whole response.
2. Read each seat's current account and holdings before considering new candidates. Every current holding must receive an explicit target, including zero.
3. Evaluate only the union of that seat's selector TopN and current holdings. Never introduce a symbol outside `eligible_symbols`.
4. Compare selector support, complete policy RAW intent, current market facts, and explicit evidence gaps. Use sector, price-behavior, funding, announcement, news, or policy facts only when the compact request actually contains them. Look for counterevidence before changing RAW.
5. Respect the supplied style profile as context, not as permission to bypass account, universe, exposure, or execution constraints.
6. Set seat-local target positions for the current facts. Do not prescribe a fixed H2, H3, H5, or other holding period; the next daily decision must reassess the then-current evidence.
7. Return only the `trading_decision_v1` structure. Do not add prose outside the structured output.

Read [references/evidence-policy.md](references/evidence-policy.md) when weighing facts or handling conflicts. Read [references/output-contract.md](references/output-contract.md) before producing the final structure.

## Hard boundaries

- This is a research challenger, not an order, formal plan, or promise of return.
- Do not infer or reconstruct formal targets, Team Gate, PositionSizing, orders, future outcomes, or prior AI conclusions.
- Do not read other runtime files, browse for, or invent missing facts. Mark material gaps and abstain when they prevent a defensible target.
- Do not alter selector, RL, account, registry, latest/history/manifest, or scheduler state.
- Do not use self-reported confidence as a target weight.
