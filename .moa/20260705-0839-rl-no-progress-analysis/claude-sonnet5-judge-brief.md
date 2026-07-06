# Claude Sonnet 5 judge brief

You are the final judge for a MoA-X review of the trad RL /goal.

User intent:
- codex gpt-5.5 high and deepseek/deepseek-v4-pro high should provide independent opinions.
- claude-sonnet-5 should judge and synthesize the final result.
- Do not replace the existing /goal prompt wholesale. Preserve correct existing /goal rules and absorb only useful MoA-X conclusions.
- Output in Chinese. Focus on improving the /goal prompt so future RL work has a higher chance to improve model capability.

Existing /goal essentials to preserve:
- Continue RL mainline in G:/gp/trad until a formal-current same-window challenger can promote.
- Do not silently replace incumbents/latest/registry. Promotion requires formal-current evidence.
- Fair compare: alignment_mode=formal-current, latest consecutive 25 trading days, same account snapshot, replay/offline_eval pair readable, plan_coverage_ratio=1.0.
- Primary gate: rolling_20d_profitability_after_fee_p50 over recent rolling 20d after-fee distribution; mean is retired.
- Research chain capital should use 200000 initial capital.
- Docker validation: app for formal validation, scheduler_iofast for long runs.
- If training fails, do not only say continue Optuna. Do full-chain reflection: selector, plan generation, risk/stop semantics, production-research drift, reward/observation/action, training budget.
- No destructive git, no production code changes without confirmation, no second main chain.

MoA-X proposer/refiner convergence:
1. Strong convergence: stale formal-current evidence is a top blocker. The 200k trend training-side challenger is strong, but old formal-current sidecar used stale selector snapshots. New current-selector 25d official4 snapshots exist and should be used before judging it failed or promotable.
2. Strong convergence: trend problem is likely not no-alpha selector. Hindsight indicates trend candidates had positive 10d/20d alpha, but RL held around 3.5-4d and failed to capture 10d/20d trend. Focus on holding, sell timing, risk/stop response, turnover, production-aligned execution.
3. Strong convergence: explorer blocker is more upstream. Current registry uses structural_repair_v1_h5 and candidate front ranks had negative forward alpha. More RL timesteps alone is low probability. Need date-controlled rank monotonicity and candidate-pool/LGBM label diagnostics before more explorer training.
4. Strong convergence: do not add timesteps/trials before evidence freshness and structural diagnostics. Training budget is a multiplier, not a direction fixer.
5. Refiner correction: do not immediately adopt explorer repair_horizon_confirmation into formal registry based only on selector delta. Fixed-pool RL improved fill but returns stayed negative, so adoption requires current-window candidate alpha plus RL execution evidence and user-approved governed workflow.
6. Refiner correction: formal-current rerun writes runtime artifacts, so it requires approval; but the /goal should require preparing and then executing the minimal approved evidence completion when evidence is stale.
7. Refiner missing checks: include stable/opportunistic sanity checks for broad drift, observation/serving compatibility, as_of_date alignment, VecNormalize/train-eval normalization, PPO GAE lambda/horizon bias, stop-loss/take-profit active semantics, inter-trader seat/capital interference, reward ablations.

Requested output:
- First give your final judgment on what should be absorbed into the /goal prompt.
- Then produce a revised generic /goal prompt, not tied to this exact run's paths/round numbers.
- Keep it concise enough to be practical as a prompt. Prefer under 3850 Chinese characters if possible.
