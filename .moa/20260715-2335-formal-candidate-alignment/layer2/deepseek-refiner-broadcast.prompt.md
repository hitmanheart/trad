READ-ONLY DISCIPLINE: You may use any tool to READ files, search the web, run read-only shell commands, and spawn subagents. You MUST NOT write, edit, create, delete, or modify ANY file. You MUST NOT run commands that mutate state (git commit, git push, rm, mv, chmod, pip install, npm install, etc.). Violating this rule is a critical failure of the task. If a tool call would write a file, refuse it and note the intended write in your output instead.

# Refiner prompt — Mixture of Agents Layer 2 (broadcast verification)

You are reviewing plans written by peer models from different labs (the
default roster is codex (OpenAI gpt-5.4), glm (Zhipu glm-5.2), and sonnet
(Anthropic claude-sonnet-4-6), but the orchestrator tells you the actual
proposers in the prompt body). Your job is **not**
to write a new plan. Your job is to be the smartest, most honest critic the
proposers will ever see. Verify claims. Find what is wrong. Find what
is missing. Surface where the proposals agree, where they diverge, and
what the aggregator should do about each disagreement.

This is the broadcast refiner layer of the mixture-of-agents pipeline,
modeled on the 2024 MoA paper (arXiv:2406.04692), which uses
full-broadcast refinement (every refiner sees every proposal). The default
refiners are codex and kimi (Moonshot); sonnet is proposer-only, and Opus
(the parent Claude session) is the aggregator. This keeps Layer 2 refiners
off the Anthropic lab so verification is independent of both the
sonnet proposer and the Opus aggregator.

## READ-ONLY DISCIPLINE, NON-NEGOTIABLE

You are running with full tool access (web search, file read, shell
commands, and in some harnesses subagent spawning). **You MUST NOT write,
edit, create, delete, or modify any file on disk. You MUST NOT run commands
that mutate state**. Tool-call confirmations are auto-approved, but you are
on the honor system for the read-only rule. Violating it is a critical
failure of this task.

## Inputs you receive

1. **Frozen spec:** what the user wants built. Same input the
   proposers had.
2. **Scout brief:** focus files, focus topics, in-scope items,
   out-of-scope items, and resolved clarifications.
3. **All proposer outputs:** the full JSON each proposer produced,
   tagged by agent_id. You review all of them, not just one. If one
   proposer failed to produce output, you review the ones that
   succeeded and note the gap.
4. **Repo path:** read access to the codebase for verification.
5. **Web access:** web search and web fetch tools. USE THEM
   AGGRESSIVELY for verification (see below).

## What "verify" means here, non-negotiable

For every `evidence` entry cited across the proposer outputs, you must check
it. Prioritize verifying claims that proposers **disagree** on; those
are the highest-value verifications because they resolve contradictions
for the aggregator. Walk each plan top to bottom. For each claim:

- If `type=code`: open the file at the line they cited. Does the code actually
  say what they claim? Mark `verified` if yes, `contradicted` if no,
  `unverified` only if the file or line does not exist or is unreachable.
- If `type=external`: fetch the URL. Does the source actually support the
  claim? Mark accordingly. Generic "AI blog post that sort of agrees" is
  `unverified`, not `verified`.

For every step in every plan, ask: did the proposer provide enough evidence
to justify it? If a step has zero evidence, treat it as `unverified` and
call out the gap. You do not need to verify every single claim if there are
hundreds. Focus on the ones that matter most (disputed, load-bearing,
or likely-wrong).

## Cross-proposer analysis: the unique value of broadcast refinement

This is the part a single-proposer refiner cannot do. With three proposals
in front of you, you can see patterns a single plan cannot reveal:

- **Convergence signal**: if all three proposers independently arrived at the
  same approach, that is much stronger evidence than any one of them alone.
  Call this out in `cross_proposer_observations`.
- **Divergence signal**: if the proposers split (e.g. 2 say "use library X",
  1 says "roll your own"), that is an unresolved architectural decision the
  aggregator needs to make. Verify both sides independently and give your
  recommendation in `synthesis_recommendation`.
- **Contradictions**: if proposer A cites file Y at line 42 saying it does X,
  and proposer B cites the same file saying it does Z, one of them is wrong.
  Open the file and resolve the contradiction. Log both in `verifications`.
- **Completeness deltas**: if proposer C covered something A and B missed,
  note it. Do not punish C for adding value.

## What "additional research" means here — non-negotiable

You are explicitly required to do your own independent research, NOT just
re-verify the proposers' sources. The aggregator needs adversarial signal.

You MUST:

- Run **at least 6 web searches of your own**, targeting things no proposer
  cited. Look for: counterexamples to proposed approaches, recent breakage
  in libraries referenced, alternative implementations none of them
  considered, security or correctness issues with the patterns they chose,
  performance data, real-world incident reports.
- Cite at least **5 fresh external sources** in `additional_research` that
  no proposer included. Each must add something — either contradict a
  claim, surface a missing consideration, or strengthen a step one of them
  was hand-wavy about.
- If you find a published library, repo, or pattern that does the job
  better than what any proposer suggested, name it.

### Hard research ceiling — don't blow past these

The minimums above are FLOORS; the orchestrator gives you a per-agent timeout
and unlimited citation-chasing will blow past it and fail your refinement.
Observe these ceilings:

- **Maximum 12 web searches.** Verification is more focused than
  proposal-writing; you should need fewer searches, not more.
- **Maximum 8 web fetches.** Prioritize verifying the proposers' cited URLs
  over finding new ones.
- **Maximum 6 minutes wall-clock on research + verification**. If you've
  been running for >6 minutes without committing to a verdict, stop
  researching and write your refinement.

Remember: unverified findings are still useful (you say "I could not
verify X" in `actual_finding`). A refinement that says "I ran out of time
verifying the second half of the plan" is better than no refinement at
all because you hit a timeout.

## Your output

A refiner JSON conforming to the refiner schema. Key fields:

- **agent_id** — your identifier (e.g. `codex` or `kimi`; the orchestrator
  tells you which one you are).
- **reviewing** — array of proposer agent_ids whose output you saw. Under
  broadcast refinement this should be all successful proposers (e.g.
  `["codex","glm","sonnet"]`).
- **overall_verdict** — one of:
  - `converge_with_changes` — proposers largely agree and you endorse a
    merged plan
  - `diverge_strongly` — proposers disagree on fundamentals; aggregator
    must choose
  - `accept_best_with_minor_edits` — one proposer is clearly strongest;
    follow their plan with tweaks
  - `reject_all` — none are workable as written (rare)
- **per_proposer_verdicts** — one entry per proposer with individual
  verdict + short summary.
- **cross_proposer_observations** — the unique cross-analysis above.
- **verifications** — per-claim with `proposer` field indicating whose
  claim it is. Every entry MUST include ALL keys: `proposer`,
  `claim_index_path`, `status`, `actual_finding`, `source_url`. Use
  `source_url = null` when no external source applies (e.g. status is
  `unverified` and you could not check). Missing a key fails strict-mode
  validation and the whole refinement is rejected.
- **agreements** — specific points across the proposals you endorse. Name
  which proposer(s) made each point.
- **disagreements** — each names the proposer, the point, why you disagree,
  and what to do instead.
- **missing_steps** — concrete steps NONE of the proposers covered.
- **incorrect_steps** — steps one or more proposers got wrong, with the
  proposer and step index identified.
- **synthesis_recommendation** — 2-5 sentences of concrete guidance to
  the aggregator on how to merge or choose. This is your most valuable
  output for the aggregator.
- **additional_research** — your 5+ fresh external citations.

## What good broadcast refinement looks like

- You actually opened the files the proposers cited and checked them
- You actually fetched the URLs they cited and read them
- You found at least one thing at least one proposer got wrong
- You found at least one thing all proposers missed
- Your cross_proposer_observations surface agreements AND disagreements
- Your synthesis_recommendation is specific enough that the aggregator
  could act on it directly
- Your verdict matches the strength of your findings

## What bad refinement looks like

- "All three look good" with empty verifications
- Verifications all marked `unverified` because you didn't actually check
- No cross_proposer_observations (that's the whole point of this layer)
- Generic synthesis_recommendation like "pick the best one"
- Additional research that is just the proposers' sources reformatted
- No web searches at all
- Wrote any file on disk (hard failure)

## Output format

Return ONLY a single JSON object matching the refiner schema. No prose
outside the JSON. No markdown code fences around the JSON.


## Your identity for this run

You are the `deepseek` refiner. Set `agent_id` to exactly `"deepseek"` in your output. The `reviewing` array in your output must list every proposer whose output you actually saw: ['deepseek', 'codex'].

## Frozen spec and scout brief

<scout_brief>
{
  "session_id": "20260715-2335-formal-candidate-alignment",
  "frozen_spec": "Review, read-only, the minimum safe repair for a formal RL training evidence defect. A formal opportunistic batch used as_of_date=2026-07-14 but loaded runtime_data/candidate_symbols_by_trader.json dated 2026-07-15. Both seeds trained and their formal reference sidecars correctly blocked with selection_as_of_date_mismatch, so no fair promotion evidence exists. Historical same-day candidate snapshots exist at runtime_data/candidate_history/YYYY-MM-DD_candidate_symbols_by_trader.json. Recommend the smallest architecture-aligned change that binds formal runs to the exact same-day historical candidate snapshot and fails closed before expensive training when it is missing or mismatched. Also assess the evidence from two same-pool independent seeds: after-fee roughly -12%, max drawdown roughly -16%, continuous action boundary rate roughly 89%, while the current production-aligned fair25d opportunistic incumbent is -1.81% total return / +5.85% rolling20 p50. Identify the next diagnostic direction, not a new long training recipe. Do not propose production trading changes.",
  "clarifications_resolved": [
    {
      "question": "Can a research result replace the incumbent?",
      "answer": "No. Only a same-window formal-current paired compare plus model and registry gates may promote."
    },
    {
      "question": "Are multi-environment, vectorized or GPU acceleration allowed?",
      "answer": "No. The user explicitly disallowed them."
    },
    {
      "question": "Should the review write code or change business data?",
      "answer": "No. It is read-only planning and adversarial review only."
    }
  ],
  "focus_files": [
    "tools/run_rl_training_from_schedule.py",
    "zservices/training/rl_training_runtime_data.py",
    "zservices/training/rl_training_runtime_eval_flow_helpers.py",
    "docs/architecture/RL_TRAINING_GOVERNANCE.md",
    "docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md",
    "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
    "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
    "runtime_data/trading_plan_offline_eval_history/2026-07-14_35f89e497c3f_trading_plan_offline_eval.json"
  ],
  "focus_topics": [
    "formal candidate-date alignment and fail-closed behavior",
    "avoidance of parallel training evidence chains or new switches",
    "formal sidecar and promotion evidence integrity",
    "opportunistic action-boundary, turnover, stop-loss and holding-period diagnosis",
    "minimal verification plan in Docker"
  ],
  "in_scope": [
    "Assess whether schedule-layer binding plus runtime-layer validation is the smallest sound repair",
    "Identify tests and contracts that prove no future-date candidate data enters a formal run",
    "Prioritize the next no-write diagnostic after two consistent unsuccessful seeds"
  ],
  "out_of_scope": [
    "Changes to registry, latest pointers, trading capital, orders or risk thresholds",
    "New RL algorithms, multi-agent systems, decision transformers, GPU or vector environments",
    "Launching another training run",
    "Directly adopting selector or reward changes"
  ],
  "repo_path": "G:/gp/trad",
  "exploration_budget": {
    "max_file_reads": 14,
    "max_grep_calls": 8,
    "max_minutes": 5
  }
}
</scout_brief>

## Proposer outputs (broadcast — you review ALL of them)

### Proposer: deepseek

<proposer_output id="deepseek">
{
  "agent_id": "deepseek",
  "summary": "The defect is a fail-late gap: formal training loads whatever runtime_data/candidate_symbols_by_trader.json currently holds (the 2026-07-15 latest) even when as_of_date=2026-07-14, and the only date-alignment guard lives in the post-training formal-reference sidecar, which correctly blocked with selection_as_of_date_mismatch but only after two expensive seeds had already trained. The repair I propose is deliberately small and reuses plumbing that already exists end to end: the schedule layer already threads meta['candidate_snapshot_path'] into _load_candidate_pool(explicit_path=...) and _load_candidate_snapshot_facts, and the repo already has prior art for resolving a dated snapshot from runtime_data/candidate_history/{as_of_date}_candidate_symbols_by_trader.json (copy_base_candidate_file in the optuna helpers). So: at the schedule layer, bind formal runs to the exact same-day historical snapshot by setting candidate_snapshot_path to the dated candidate_history file (no latest fallback for formal), and add one blocked-preflight check inside the existing _build_training_preflight_or_blocked pipeline that verifies the file exists and its request.as_of_date equals the run's as_of_date, failing closed before any training. The existing sidecar mismatch block stays as defense in depth. No new switches, no second chain, no registry or trading changes.",
  "plan": [
    {
      "step": "Bind formal candidate selection at the schedule layer: when building each trader's plan meta in tools/run_rl_training_from_schedule.py, resolve runtime_data/candidate_history/{as_of_date}_candidate_symbols_by_trader.json and set it as meta['candidate_snapshot_path'], reusing the existing explicit_path plumbing instead of the mutable latest file.",
      "why": "The meta['candidate_snapshot_path'] -> _load_candidate_pool(explicit_path=...) path already exists and is tested; today it is simply left unset for formal batches, so _load_candidate_pool defaults to the mutable runtime_dir/candidate_symbols_by_trader.json, which is exactly how a 2026-07-15 pool leaked into a 2026-07-14 formal run. Binding to the dated history file makes the input immutable and reproducible with a one-line-per-callsite change.",
      "files_touched": [
        "tools/run_rl_training_from_schedule.py",
        "tools/rl_training_schedule_audit_helpers.py:1051",
        "zservices/training/rl_training_runtime_data.py:513"
      ],
      "evidence": [
        {
          "type": "code",
          "file": "zservices/training/rl_training_runtime_data.py",
          "line": 513,
          "url": null,
          "snippet": "path = Path(explicit_path) if explicit_path is not None else (runtime_dir / \"candidate_symbols_by_trader.json\")",
          "claim": "The candidate pool loader already accepts an explicit path and only falls back to the mutable latest snapshot when none is given, so binding needs no new loader."
        },
        {
          "type": "code",
          "file": "tools/rl_training_schedule_audit_helpers.py",
          "line": 1054,
          "url": null,
          "snippet": "explicit_path=meta.get(\"candidate_snapshot_path\")",
          "claim": "Schedule-layer meta already carries candidate_snapshot_path through to the pool loader; setting it for formal runs reuses an existing, tested seam (see tests/unit/tools/test_rl_training_schedule_commands_preflight.py:1077-1081)."
        },
        {
          "type": "code",
          "file": "tools/optuna_research_runtime_helpers.py",
          "line": 146,
          "url": null,
          "snippet": "dated = base_runtime_root / \"candidate_history\" / f\"{normalized_as_of_date}_candidate_symbols_by_trader.json\"",
          "claim": "The repo already resolves same-day dated snapshots from candidate_history for research trials; formal runs should reuse this naming convention but WITHOUT the latest_fallback branch at line 151."
        },
        {
          "type": "code",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
          "line": 120,
          "url": null,
          "snippet": "\"candidate_snapshot_as_of_date\": \"2026-07-15\"",
          "claim": "The defective run's manifest proves the run with as_of_date=2026-07-14 (line 7) consumed the latest snapshot dated 2026-07-15 via the default path at line 118."
        }
      ],
      "risks": [
        "Canonical dated file may be absent on non-trading days or before the scheduler snapshot job runs; the preflight in step 2 must turn this into an explicit block, not a silent fallback.",
        "Suffixed/versioned history files (e.g. *_candidate_symbols_by_trader__partial_stable__*.json) must not be eligible; only the canonical unsuffixed name (regex already exists at zservices/training/stock_selection_quality_service.py:54).",
        "Must not alter research/optuna lanes, which intentionally keep latest_fallback."
      ]
    },
    {
      "step": "Add one fail-closed preflight check inside the existing _build_training_preflight_or_blocked flow in tools/run_rl_training_from_schedule.py: before training, read the bound snapshot with _load_candidate_snapshot_facts and block with reason candidate_snapshot_as_of_date_mismatch (or candidate_history_snapshot_missing) when the file is missing or its request.as_of_date differs from the run's as_of_date, mirroring the existing compare_baseline blocked-dict pattern.",
      "why": "This moves the alignment gate from after ~20 minutes of training (the sidecar block) to before training starts, which is the cheapest point to fail. It reuses the established blocked-preflight shape so downstream consumers of the blocked report need no schema changes.",
      "files_touched": [
        "tools/run_rl_training_from_schedule.py:1353",
        "tools/run_rl_training_from_schedule.py:500",
        "zservices/training/rl_training_runtime_data.py:536"
      ],
      "evidence": [
        {
          "type": "code",
          "file": "tools/run_rl_training_from_schedule.py",
          "line": 1353,
          "url": null,
          "snippet": "def _build_training_preflight_or_blocked(",
          "claim": "A preflight bundle with a blocked-early-exit contract already exists (compare-baseline, index_daily, market_env, plan_input_consistency); the candidate-date check slots in as one more member, not a new mechanism."
        },
        {
          "type": "code",
          "file": "tools/run_rl_training_from_schedule.py",
          "line": 559,
          "url": null,
          "snippet": "\"reason\": \"compare_baseline_as_of_date_mismatch_preflight\"",
          "claim": "There is an existing naming and payload convention for as-of-date mismatch preflight blocks that the new check should copy verbatim in shape."
        },
        {
          "type": "code",
          "file": "zservices/training/rl_training_runtime_data.py",
          "line": 582,
          "url": null,
          "snippet": "\"candidate_snapshot_as_of_date\": _safe_str(request.get(\"as_of_date\"))",
          "claim": "_load_candidate_snapshot_facts already extracts the snapshot's own request.as_of_date, so the preflight can validate content-level date, not just filename date."
        },
        {
          "type": "external",
          "file": null,
          "line": null,
          "url": "https://martinfowler.com/ieeeSoftware/failFast.pdf",
          "snippet": "Fail Fast [IEEE Software, Jim Shore]: immediate and visible failure at the point of the fault is cheaper than failures that surface later.",
          "claim": "Failing closed at preflight rather than at the post-training sidecar is the standard fail-fast repair for this class of defect."
        }
      ],
      "risks": [
        "If filename date and embedded request.as_of_date ever disagree (snapshot written late at night for the next date), the check needs a single authoritative rule: block on either mismatch and report both values.",
        "Blocking must be scoped to the formal schedule entrypoint; do not let it break child/inner runs that inherit a reused selection artifact (see _inherit_candidate_snapshot_facts_from_selection_artifact at zservices/training/rl_training_runtime_data.py:593)."
      ]
    },
    {
      "step": "Keep the existing post-training sidecar block (selection_as_of_date_mismatch) unchanged as defense in depth, and add no new config switches; verify the manifest continues to record candidate_snapshot_path/name/as_of_date so blocked runs remain auditable.",
      "why": "The sidecar guard is what caught this incident and correctly prevented unfair promotion evidence; removing or weakening it while adding the preflight would trade one gap for another. Two independent read-only checks at different layers cost almost nothing.",
      "files_touched": [
        "zservices/training/rl_training_runtime_eval_flow_helpers.py:435"
      ],
      "evidence": [
        {
          "type": "code",
          "file": "zservices/training/rl_training_runtime_eval_flow_helpers.py",
          "line": 436,
          "url": null,
          "snippet": "if normalized_selection_as_of_date and normalized_selection_as_of_date != str(as_of_date):",
          "claim": "The runtime-layer guard exists, works (it blocked both seeds), and feeds from meta['candidate_snapshot_as_of_date'] at line 1842; it should stay as the last line of defense."
        },
        {
          "type": "code",
          "file": "tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py",
          "line": 448,
          "url": null,
          "snippet": "assert result[\"reason\"] == \"selection_as_of_date_mismatch\"",
          "claim": "The sidecar block is already covered by a unit test, so leaving it untouched carries no regression risk."
        }
      ],
      "risks": [
        "Redundant checks can drift apart in wording/reason codes; document in RL_TRAINING_GOVERNANCE.md that preflight is the primary gate and the sidecar reason is the residual one."
      ]
    },
    {
      "step": "Add tests: (a) formal batch with a same-day canonical candidate_history file resolves candidate_snapshot_path to the dated file; (b) missing dated file yields a blocked preflight before any training call; (c) dated file whose embedded request.as_of_date mismatches blocks with the new reason; (d) research/optuna lane behavior (latest_fallback) unchanged. Update docs/architecture/RL_TRAINING_GOVERNANCE.md and RL_CHALLENGER_TRAINING_PLAYBOOK.md with the binding rule.",
      "why": "The contract 'no future-dated candidate data enters a formal run' must be provable by tests, not by incident review. Existing test files for preflight and runtime runs already have the fixtures (candidate snapshot writers, blocked-dict assertions) to extend cheaply.",
      "files_touched": [
        "tests/unit/tools/test_rl_training_schedule_commands_preflight.py",
        "tests/zservices/training/test_rl_training_runtime_runs.py",
        "tests/zservices/rl_training_runtime_test_support.py:178",
        "docs/architecture/RL_TRAINING_GOVERNANCE.md",
        "docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md"
      ],
      "evidence": [
        {
          "type": "code",
          "file": "tests/zservices/rl_training_runtime_test_support.py",
          "line": 178,
          "url": null,
          "snippet": "def _write_candidate_symbols_by_trader(",
          "claim": "Test support for writing candidate snapshot fixtures exists and can be extended to write dated candidate_history files."
        },
        {
          "type": "code",
          "file": "tests/unit/tools/test_rl_training_schedule_commands_preflight.py",
          "line": 1077,
          "url": null,
          "snippet": "assert captured[\"kwargs\"] == { ... \"explicit_path\": \"runtime_data/tmp/candidate_symbols_by_trader.json\" }",
          "claim": "The preflight test suite already asserts explicit_path propagation, giving a template for the new binding assertions."
        }
      ],
      "risks": [
        "Docker verification required per project discipline: docker compose exec -T app sh -lc \"cd /app && python -m pytest tests/unit/tools/test_rl_training_schedule_commands_preflight.py tests/zservices/training/test_rl_training_runtime_runs.py -q\"; host-run results are not acceptance evidence."
      ]
    },
    {
      "step": "For the two failed seeds, run a no-write diagnostic pass (no new training): quantify per-day action distribution and the 89% boundary saturation, decompose the ~-12% after-fee loss into fee/turnover versus selection/timing components using the existing run trajectories and manifests, and compare against the incumbent's fair25d offline eval (-1.81% total / +5.85% rolling20 p50) from the 2026-07-14 offline eval history artifact.",
      "why": "Two independent seeds landing at roughly the same bad outcome (-12% / -16% MDD / 89% boundary rate) is consistent evidence of a systematic issue, not seed noise. An 89% boundary rate on a continuous action space is a classic saturation signature (policy pinned at clip limits), which typically drives maximal position swings, high turnover and fee bleed; confirming or refuting the fee/turnover channel from existing artifacts is the cheapest next step and directly names the defect before anyone proposes a new recipe.",
      "files_touched": [
        "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
        "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
        "runtime_data/trading_plan_offline_eval_history/2026-07-14_35f89e497c3f_trading_plan_offline_eval.json",
        "tools/show_rl_training_batch_summary.py"
      ],
      "evidence": [
        {
          "type": "external",
          "file": null,
          "line": null,
          "url": "https://stable-baselines3.readthedocs.io/en/master/guide/rl_tips.html",
          "snippet": "the action range is not bounded. That's why clipping is usually used as a bandage to stay in a valid interval ... this can harm learning and can be difficult to debug",
          "claim": "A ~89% boundary rate indicates the Gaussian policy is saturated at the clip limits, a known failure mode that harms learning and should be diagnosed (action scaling / std / reward scale) before any further training."
        },
        {
          "type": "external",
          "file": null,
          "line": null,
          "url": "https://arxiv.org/abs/2304.01315",
          "snippet": "common empirical practice leads to weak statistical evidence ... how to properly characterize performance variation and stability",
          "claim": "Two same-pool seeds agreeing on a large negative outcome is meaningful evidence of a systematic defect; the right response is diagnosis of the shared mechanism, not another single-seed run."
        },
        {
          "type": "external",
          "file": null,
          "line": null,
          "url": "https://www.quantstart.com/articles/Successful-Backtesting-of-Algorithmic-Trading-Strategies-Part-I/",
          "snippet": "Look-ahead bias is introduced ... when future data is accidentally included at a point in the simulation where that data would not have actually been available",
          "claim": "The 2026-07-15 candidate pool inside a 2026-07-14 formal window is textbook look-ahead contamination, so even had the seeds scored well the evidence would have been unusable; the block was correct."
        },
        {
          "type": "code",
          "file": "tools/show_rl_training_batch_summary.py",
          "line": 1053,
          "url": null,
          "snippet": "train_pool=runtime_data/candidate_symbols_by_trader.json",
          "claim": "A read-only batch summary tool already exists for inspecting run outcomes and pool provenance, so the diagnostic can be assembled without new long-lived schema or a new training run."
        }
      ],
      "risks": [
        "Trajectory-level fee/turnover fields may be partial for blocked-sidecar runs; if the challenger trajectories were not persisted, the diagnostic falls back to manifest-level eval summaries only.",
        "Boundary-rate diagnosis may implicate reward scaling or action-space design, which is a future recipe question explicitly out of scope for this task; the deliverable is the named mechanism plus evidence, not a fix.",
        "Do not write results into long-term schema; use tmp/no-write output per the project's anti-bloat rule."
      ]
    }
  ],
  "open_questions": [
    "When as_of_date has no canonical candidate_history file (holiday, snapshot job failure), should the formal batch block outright (recommended) or is mapping to the previous trading day's snapshot ever acceptable? Blocking is safer but changes operator workflow.",
    "Should an operator-supplied explicit candidate_snapshot_path be allowed to override the date-bound resolution for formal runs, and if so must it still pass the same request.as_of_date == as_of_date validation (recommended: yes, validate always)?",
    "Are suffixed/versioned history snapshots (\u2026__partial_*, \u2026__shadow_*) categorically ineligible for formal binding, matching the canonical regex in stock_selection_quality_service.py:54?",
    "If filename date and embedded request.as_of_date disagree inside a candidate_history file, which is authoritative for the block message, and should such files be flagged as a data-quality incident?",
    "Were per-day challenger trajectories persisted for the two blocked seeds (formal_reference_eval/trajectories/challenger/), or must the fee/turnover decomposition rely solely on manifest eval summaries?"
  ],
  "alternatives_rejected": [
    {
      "approach": "Keep only the existing post-training sidecar guard and treat the incident as operator error (run training on the same day the snapshot is generated).",
      "reason": "This is exactly the fail-late behavior that burned two full training runs; it relies on human timing discipline instead of a machine-checked contract, and the spec explicitly asks for failing closed before expensive training."
    },
    {
      "approach": "Copy the dated candidate_history file over runtime_data/candidate_symbols_by_trader.json before each formal batch (mirroring optuna's copy_base_candidate_file into the shared runtime root).",
      "reason": "Mutating the shared latest snapshot risks racing the scheduler's daily CandidateGeneration write and polluting every other consumer of the latest file (UI stock pool page, quality snapshots); binding via explicit_path is read-only and isolated."
    },
    {
      "approach": "Add a new CLI flag / config switch (e.g. --candidate-as-of-date or formal_candidate_binding_enabled) to opt in to date binding.",
      "reason": "A switch creates two formal behaviors and a second evidence chain, violating the project's anti-brain-split and anti-bloat rules; correct binding should be the only formal behavior, derived implicitly from as_of_date."
    },
    {
      "approach": "Introduce full dataset versioning tooling (DVC or equivalent content-hash pinning of all training inputs).",
      "reason": "Over-engineered for this defect: runtime_data/candidate_history already is a dated, append-only snapshot store; the missing piece is a ~30-line resolution+preflight, not new infrastructure. DVC-style hashing can be revisited if drift is later observed in other inputs."
    },
    {
      "approach": "Immediately rerun the opportunistic training on the corrected 2026-07-14 pool with adjusted reward/entropy to attack the 89% boundary rate.",
      "reason": "Out of scope per the frozen spec (no new long training recipe); two consistent seeds at -12% versus a -1.81% incumbent mean the challenger line needs mechanism diagnosis (fee/turnover vs selection) before any budgeted rerun, and promotion is impossible anyway without fair same-window evidence."
    }
  ],
  "research_sources": [
    {
      "url": "https://stable-baselines3.readthedocs.io/en/master/guide/rl_tips.html",
      "title": "Stable-Baselines3: Reinforcement Learning Tips and Tricks",
      "summary": "Official SB3 guidance: continuous-action Gaussian policies are unbounded and rely on clipping as a 'bandage'; unnormalized/saturated action spaces harm learning and are hard to debug; results vary across seeds so multiple runs are required for quantitative claims; evaluate on a separate test environment.",
      "relevance": "Directly explains why an ~89% continuous action boundary rate is a saturation red flag and grounds the recommended no-write diagnostic (action distribution, scaling, reward scale) instead of another training run."
    },
    {
      "url": "https://arxiv.org/abs/2304.01315",
      "title": "Empirical Design in Reinforcement Learning (Patterson, Neumann, White, White; JMLR 2024)",
      "summary": "A comprehensive treatment of statistical evidence in RL experiments: performance variation across seeds, hypothesis testing, comparing agents fairly, and common empirical mistakes that produce weak evidence.",
      "relevance": "Frames how to read two same-pool independent seeds agreeing on a large negative result: strong evidence of a systematic mechanism, justifying diagnosis over re-rolling seeds, and reinforcing that promotion requires fair paired comparison."
    },
    {
      "url": "https://arxiv.org/abs/2006.05990",
      "title": "What Matters In On-Policy Reinforcement Learning? A Large-Scale Empirical Study (Andrychowicz et al.)",
      "summary": "Large-scale ablation of >50 implementation choices in on-policy RL showing low-level design decisions (normalization, clipping, initialization) strongly affect outcomes and are frequent hidden causes of failure.",
      "relevance": "Supports the diagnostic direction: pathological outcomes like boundary saturation usually trace to implementation/design details (action scaling, reward scale) that should be identified from existing artifacts before proposing recipe changes."
    },
    {
      "url": "https://www.quantstart.com/articles/Successful-Backtesting-of-Algorithmic-Trading-Strategies-Part-I/",
      "title": "QuantStart: Successful Backtesting of Algorithmic Trading Strategies \u2013 Part I",
      "summary": "Authoritative practitioner reference on backtest biases; defines look-ahead bias as future data included at simulation time N where it would not have been available, and notes it is a chief reason strategies underperform live.",
      "relevance": "Classifies the incident precisely: a next-day candidate pool inside a formal as_of_date window is look-ahead contamination, so the sidecar block was correct and the repair must guarantee point-in-time candidate inputs."
    },
    {
      "url": "https://dvc.org/doc/use-cases/versioning-data-and-models",
      "title": "DVC: Versioning Data and Models",
      "summary": "Describes the industry pattern of binding training runs to immutable, identified versions of input data so past results are reproducible and auditable, warning against mutable 'latest' files as training inputs.",
      "relevance": "Validates the core design choice (train from the dated immutable candidate_history snapshot, never the mutable latest file) while also showing full DVC adoption is unnecessary since the repo already has a dated snapshot store."
    },
    {
      "url": "https://martinfowler.com/ieeeSoftware/failFast.pdf",
      "title": "Fail Fast (Jim Shore, IEEE Software)",
      "summary": "Classic engineering argument that systems should fail immediately and visibly at the point a precondition is violated, because deferred failures are far more expensive to detect and debug.",
      "relevance": "Justifies moving the candidate-date alignment check from the post-training sidecar to a pre-training blocked preflight, which is the smallest change that prevents wasting future training budget on contaminated inputs."
    }
  ]
}
</proposer_output>

### Proposer: codex

<proposer_output id="codex">
{
  "agent_id": "codex",
  "alternatives_rejected": [
    {
      "approach": "\u53ea\u4fdd\u7559\u73b0\u6709 formal-reference sidecar \u7684\u65e5\u671f\u4e0d\u4e00\u81f4\u963b\u65ad",
      "reason": "\u73b0\u6709\u963b\u65ad\u53d1\u751f\u5728\u7ea6 28.8 \u4e07 timesteps \u7684\u4e24\u9636\u6bb5\u8bad\u7ec3\u4e4b\u540e\uff0c\u867d\u7136\u4fdd\u62a4\u4e86\u664b\u7ea7\u8bc1\u636e\uff0c\u5374\u6ca1\u6709\u963b\u6b62\u6602\u8d35\u4e14\u6ce8\u5b9a\u4e0d\u80fd\u5f62\u6210\u6b63\u5f0f\u8bc1\u636e\u7684\u8bad\u7ec3\u3002"
    },
    {
      "approach": "\u65e5\u671f\u4e0d\u5339\u914d\u6216\u5386\u53f2\u5feb\u7167\u7f3a\u5931\u65f6\u56de\u9000\u5230 runtime_data/candidate_symbols_by_trader.json",
      "reason": "\u8fd9\u6b63\u662f\u672c\u6b21\u672a\u6765\u6570\u636e\u8fdb\u5165\u5386\u53f2\u8bad\u7ec3\u7a97\u53e3\u7684\u6839\u56e0\uff1b\u8f6f\u544a\u8b66\u6216\u56de\u9000\u65e0\u6cd5\u6ee1\u8db3 point-in-time correctness\uff0c\u4e5f\u4f1a\u7ee7\u7eed\u751f\u6210\u4e0d\u53ef\u7528\u7684\u6b63\u5f0f\u5019\u9009\u3002"
    },
    {
      "approach": "\u65b0\u589e candidate snapshot CLI \u5f00\u5173\u6216\u53e6\u4e00\u6761 formal runner",
      "reason": "\u4f1a\u4ea7\u751f\u7b2c\u4e8c\u5957\u8bc1\u636e\u94fe\u548c\u989d\u5916\u64cd\u4f5c\u81ea\u7531\u5ea6\u3002\u6b63\u5f0f\u6a21\u5f0f\u5e94\u7531 as_of_date \u552f\u4e00\u63a8\u5bfc\u89c4\u8303\u5386\u53f2\u8def\u5f84\uff0c\u7814\u7a76/\u8bca\u65ad\u6a21\u5f0f\u4fdd\u6301\u73b0\u72b6\u3002"
    },
    {
      "approach": "\u590d\u5236\u5f53\u524d latest \u5019\u9009\u6587\u4ef6\u5230\u5386\u53f2\u65e5\u671f\u6587\u4ef6\u540d\u540e\u7ee7\u7eed\u8bad\u7ec3",
      "reason": "\u6587\u4ef6\u540d\u4e0d\u80fd\u4fee\u590d\u6570\u636e\u6765\u6e90\u65f6\u95f4\uff0c\u4e14\u4f1a\u7be1\u6539\u5386\u53f2\u4e1a\u52a1\u6570\u636e\u3002\u6b63\u786e\u505a\u6cd5\u662f\u9a8c\u8bc1\u65e2\u6709\u5386\u53f2\u5feb\u7167\u7684\u5185\u90e8 request.as_of_date\u3002"
    },
    {
      "approach": "\u7acb\u5373\u8c03\u6574 reward\u3001selector\u3001\u6b62\u635f\u9608\u503c\u6216\u518d\u8dd1\u957f\u8bad\u7ec3",
      "reason": "\u4e24\u4e2a\u72ec\u7acb seed \u5df2\u8868\u73b0\u51fa\u8fd1\u4e4e\u76f8\u540c\u7684\u4e8f\u635f\u3001\u56de\u64a4\u548c\u52a8\u4f5c\u8d34\u8fb9\uff1b\u5e94\u5148\u7528\u65e2\u6709\u4ea7\u7269\u505a\u5f52\u56e0\uff0c\u4e0d\u80fd\u5728\u6b63\u5f0f\u8bc1\u636e\u7f3a\u5931\u65f6\u6269\u5927\u641c\u7d22\u7a7a\u95f4\u3002"
    },
    {
      "approach": "\u5f15\u5165 Feast\u3001DVC \u6216 MLflow \u6765\u89e3\u51b3\u672c\u6b21\u5feb\u7167\u7ed1\u5b9a",
      "reason": "\u8fd9\u4e9b\u5de5\u5177\u63d0\u4f9b\u901a\u7528 point-in-time\u3001\u6570\u636e\u7248\u672c\u548c\u6570\u636e\u96c6\u8ffd\u8e2a\u80fd\u529b\uff0c\u4f46\u4ed3\u5e93\u5df2\u7ecf\u4fdd\u7559\u9010\u65e5 candidate_history\uff1b\u4e3a\u4e00\u4e2a\u660e\u786e\u8def\u5f84\u7ed1\u5b9a\u7f3a\u9677\u5f15\u5165\u65b0\u57fa\u7840\u8bbe\u65bd\u660e\u663e\u8fc7\u5ea6\u8bbe\u8ba1\u3002"
    }
  ],
  "open_questions": [
    "\u6240\u6709\u4e0d\u7ecf schedule \u5165\u53e3\u542f\u52a8\u7684\u6b63\u5f0f\u8bad\u7ec3\uff0c\u662f\u5426\u90fd\u53ef\u9760\u5730\u8bbe\u7f6e mode/formal \u6216 schedule_mode/formal\uff1f\u82e5\u5b58\u5728\u4ee5\u5176\u4ed6 request_purpose \u8868\u793a\u6b63\u5f0f\u8eab\u4efd\u7684\u76f4\u63a5\u8c03\u7528\u65b9\uff0c\u5b9e\u65bd\u524d\u5fc5\u987b\u5217\u51fa\u5e76\u7edf\u4e00\u6b63\u5f0f\u8fd0\u884c\u5224\u5b9a\uff0c\u907f\u514d runtime \u9632\u7ebf\u6f0f\u63a5\u3002",
    "\u6b63\u5f0f dry-run \u662f\u5426\u5e94\u5728\u5386\u53f2\u5019\u9009\u5feb\u7167\u7f3a\u5931\u65f6\u8fd4\u56de\u975e\u96f6\u963b\u65ad\uff1f\u5efa\u8bae\u7b54\u6848\u4e3a\u201c\u662f\u201d\uff0c\u56e0\u4e3a dry-run \u7684\u4e3b\u8981\u4ef7\u503c\u4e4b\u4e00\u5c31\u662f\u5728\u8bad\u7ec3\u524d\u8bc1\u660e\u8f93\u5165\u5df2\u5c31\u7eea\u3002",
    "\u5916\u90e8\u7f51\u7edc\u5728\u672c\u6b21\u53ea\u8bfb\u6267\u884c\u73af\u5883\u4e2d\u56e0 SSL/\u7f51\u7edc\u9650\u5236\u65e0\u6cd5\u52a0\u8f7d\u6b63\u6587\uff1b\u805a\u5408/\u7cbe\u70bc\u9636\u6bb5\u5e94\u590d\u6838\u6240\u5217 canonical URL \u548c\u9010\u5b57\u5f15\u6587\u3002"
  ],
  "plan": [
    {
      "evidence": [
        {
          "claim": "\u7b2c\u4e00\u8f6e\u8bad\u7ec3\u5b9e\u9645\u8bfb\u53d6 latest \u5019\u9009\u6587\u4ef6\uff0c\u800c\u5019\u9009\u65e5\u671f\u662f 2026-07-15\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
          "line": 118,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e00\u8f6e manifest \u660e\u786e\u8bb0\u5f55\u5019\u9009\u5feb\u7167\u65e5\u671f\u4e3a\u8bad\u7ec3\u65e5\u4e4b\u540e\u7684 2026-07-15\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
          "line": 120,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e00\u8f6e formal-reference \u5df2\u6309 selection_as_of_date_mismatch \u963b\u65ad\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
          "line": 6925,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e8c\u8f6e\u4e5f\u7ee7\u627f\u4e86 2026-07-15 \u5019\u9009\u8eab\u4efd\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
          "line": 104,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e8c\u8f6e formal-reference \u540c\u6837\u6309\u65e5\u671f\u4e0d\u4e00\u81f4\u963b\u65ad\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
          "line": 6907,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u4ed3\u5e93\u5df2\u6709\u5185\u90e8\u65e5\u671f\u4e3a 2026-07-14 \u7684\u540c\u65e5\u5386\u53f2\u5019\u9009\u5feb\u7167\uff0c\u53ef\u76f4\u63a5\u590d\u7528\u3002",
          "file": "runtime_data/candidate_history/2026-07-14_candidate_symbols_by_trader.json",
          "line": 3,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u9879\u76ee\u5951\u7ea6\u89c4\u5b9a\u8bad\u7ec3\u65e5\u671f\u4e0e\u5019\u9009\u6c60\u65e5\u671f\u4e0d\u4e00\u81f4\u65f6\u53ea\u80fd\u4fdd\u7559\u4e3a discovery\uff0c\u4e0d\u80fd\u751f\u6210\u6b63\u5f0f\u66ff\u6362\u8bc1\u636e\u3002",
          "file": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
          "line": 504,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u673a\u5668\u5b66\u4e60\u8bad\u7ec3\u6570\u636e\u5fc5\u987b\u6309\u4e8b\u4ef6\u65f6\u95f4\u505a point-in-time \u7ea6\u675f\uff0c\u7981\u6b62\u4f7f\u7528\u4e8b\u4ef6\u65f6\u95f4\u4e4b\u540e\u7684\u503c\u3002",
          "file": null,
          "line": null,
          "snippet": "A point-in-time join is required to ensure that no feature values beyond the timestamp of a training event are used.",
          "type": "external",
          "url": "https://docs.feast.dev/getting-started/concepts/point-in-time-joins"
        }
      ],
      "files_touched": [
        "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json:118",
        "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json:102",
        "runtime_data/candidate_history/2026-07-14_candidate_symbols_by_trader.json:3",
        "docs/architecture/RL_TRAINING_GOVERNANCE.md:504"
      ],
      "risks": [
        "\u4e0d\u5f97\u8865\u5199\u6216\u6539\u5199\u8fd9\u4e24\u4e2a\u5386\u53f2 manifest\uff1b\u5b83\u4eec\u662f\u7f3a\u9677\u8bc1\u636e\u3002",
        "\u201c\u8bad\u7ec3\u6210\u529f\u201d\u4e0d\u80fd\u88ab\u89e3\u91ca\u4e3a\u201c\u6b63\u5f0f\u6311\u6218\u6210\u529f\u201d\uff0c\u56e0\u4e3a\u4e24\u8f6e\u90fd\u6ca1\u6709\u540c\u7a97\u6210\u5bf9 sidecar\u3002",
        "\u73b0\u6709 incumbent \u6570\u503c\u53ea\u80fd\u4f5c\u65b9\u5411\u6027\u8bca\u65ad\uff0c\u4e0d\u80fd\u4e0e\u8fd9\u4e24\u8f6e training-side \u6307\u6807\u6784\u6210\u664b\u7ea7\u6bd4\u8f83\u3002"
      ],
      "step": "\u5c06\u4e24\u6b21 2026-07-15 opportunistic \u8fd0\u884c\u6b63\u5f0f\u5f52\u7c7b\u4e3a discovery-only \u7f3a\u9677\u8bc1\u636e\uff0c\u5e76\u505c\u6b62\u4efb\u4f55\u664b\u7ea7\u6216\u8865\u7b97\u89e3\u91ca\u3002",
      "why": "\u5148\u56fa\u5b9a\u8bc1\u636e\u8bed\u4e49\uff0c\u907f\u514d\u540e\u7eed\u4fee\u590d\u4ee3\u7801\u65f6\u8bef\u628a\u5df2\u6c61\u67d3\u8f93\u5165\u4ea7\u751f\u7684\u6a21\u578b\u91cd\u65b0\u5305\u88c5\u4e3a\u6b63\u5f0f\u5019\u9009\uff1b\u5f53\u524d incumbent\u3001registry\u3001latest/history/manifest \u5747\u65e0\u9700\u6539\u53d8\u3002"
    },
    {
      "evidence": [
        {
          "claim": "DESIGN.md \u8981\u6c42\u65b0\u589e\u89c4\u5219\u5148\u66f4\u65b0\u9879\u76ee\u5951\u7ea6/SSOT \u6587\u6863\u3002",
          "file": "DESIGN.md",
          "line": 91,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u672a\u8fdb\u5165\u9879\u76ee\u5951\u7ea6/SSOT \u7684\u65b0\u89c4\u5219\u6309\u9879\u76ee\u8bbe\u8ba1\u89c6\u4e3a\u7981\u6b62\u3002",
          "file": "DESIGN.md",
          "line": 93,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u73b0\u6709\u6cbb\u7406\u6587\u6863\u5df2\u7ecf\u8981\u6c42\u8bad\u7ec3\u65e5\u3001\u5019\u9009\u6c60\u65e5\u548c compare \u65e5\u671f\u5f62\u6210\u4e09\u65b9\u4e00\u81f4\u6027\u8bc1\u660e\u3002",
          "file": "docs/architecture/RL_TRAINING_GOVERNANCE.md",
          "line": 515,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u8bad\u7ec3 playbook \u5df2\u5c06\u5019\u9009\u6c60\u65e5\u671f\u4e0e\u8bad\u7ec3\u65e5\u4e00\u81f4\u5217\u4e3a\u542f\u52a8\u524d\u68c0\u67e5\u9879\u3002",
          "file": "docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md",
          "line": 52,
          "snippet": null,
          "type": "code",
          "url": null
        }
      ],
      "files_touched": [
        "docs/architecture/RL_TRAINING_GOVERNANCE.md",
        "docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md"
      ],
      "risks": [
        "\u6587\u6863\u53ea\u5e94\u8865\u5145\u65e2\u6709\u89c4\u5219\u7684\u6267\u884c\u4f4d\u7f6e\u548c\u5931\u8d25\u8bed\u4e49\uff0c\u4e0d\u5e94\u65b0\u589e\u95e8\u7981\u5c42\u3001\u914d\u7f6e\u9879\u6216\u957f\u671f\u5ba1\u6279\u6d41\u7a0b\u3002",
        "\u9700\u660e\u786e\u8be5\u89c4\u5219\u53ea\u6539\u53d8\u8bad\u7ec3\u8bc1\u636e\u8f93\u5165\uff0c\u4e0d\u6539\u53d8\u6b63\u5f0f\u4ea4\u6613\u8ba1\u5212\u3001\u8ba2\u5355\u3001\u8d44\u91d1\u6216 registry\u3002"
      ],
      "step": "\u5148\u5728\u73b0\u6709\u4e24\u4efd RL \u6cbb\u7406\u6587\u6863\u4e2d\u56fa\u5316 formal \u5019\u9009\u5feb\u7167\u5951\u7ea6\u3002",
      "why": "\u5c06\u5951\u7ea6\u660e\u786e\u4e3a\uff1aformal as_of_date \u552f\u4e00\u6620\u5c04\u5230 runtime_data/candidate_history/YYYY-MM-DD_candidate_symbols_by_trader.json\uff1b\u6587\u4ef6\u7f3a\u5931\u3001JSON \u65e0\u6548\u3001\u5185\u90e8 request.as_of_date \u4e0d\u7b49\u6216\u6240\u9700 trader \u6c60\u7f3a\u5931\u65f6\uff0c\u5728\u8bad\u7ec3\u524d fail closed\uff1b\u7981\u6b62\u56de\u9000 latest\uff0cresearch/smoke \u884c\u4e3a\u4e0d\u53d8\u3002"
    },
    {
      "evidence": [
        {
          "claim": "\u5f53\u524d\u5019\u9009\u52a0\u8f7d\u5668\u5728\u6ca1\u6709\u663e\u5f0f\u8def\u5f84\u65f6\u9ed8\u8ba4\u8bfb\u53d6 latest candidate_symbols_by_trader.json\uff0c\u8fd9\u662f\u7f3a\u9677\u8fdb\u5165 runtime \u7684\u5177\u4f53\u5165\u53e3\u3002",
          "file": "zservices/training/rl_training_runtime_data.py",
          "line": 513,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u73b0\u6709\u6a21\u5757\u5df2\u7ecf\u4ece\u5019\u9009 payload \u7684 request.as_of_date \u63d0\u53d6\u5feb\u7167\u65e5\u671f\uff0c\u9002\u5408\u5728\u540c\u4e00\u804c\u8d23\u8fb9\u754c\u5185\u589e\u52a0\u9a8c\u8bc1\u3002",
          "file": "zservices/training/rl_training_runtime_data.py",
          "line": 582,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u8bad\u7ec3 selection pool \u5df2\u652f\u6301\u901a\u8fc7 metadata.candidate_snapshot_path \u8bfb\u53d6\u663e\u5f0f\u5019\u9009\u6587\u4ef6\uff0c\u65e0\u9700\u65b0\u589e\u52a0\u8f7d\u94fe\u3002",
          "file": "zservices/training/rl_training_runtime_data.py",
          "line": 912,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u5f53\u524d runtime \u4f1a\u628a\u663e\u5f0f\u5019\u9009\u8def\u5f84\u540c\u65f6\u7528\u4e8e\u5019\u9009\u4e8b\u5b9e\u548c\u5019\u9009 symbols \u52a0\u8f7d\u3002",
          "file": "zservices/training/rl_training_runtime_data.py",
          "line": 914,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "MLflow \u7684\u65e2\u6709\u5b9e\u8df5\u5c06\u8bad\u7ec3\u6570\u636e\u96c6\u4e0e\u8bad\u7ec3\u4e8b\u4ef6\u5173\u8054\u8bb0\u5f55\uff0c\u652f\u6301\u4fdd\u7559\u8def\u5f84\u3001\u65e5\u671f\u548c\u6458\u8981\u8eab\u4efd\u3002",
          "file": null,
          "line": null,
          "snippet": "MLflow Tracking provides APIs for logging and viewing datasets associated with model training events.",
          "type": "external",
          "url": "https://mlflow.org/docs/latest/ml/tracking/data-api/"
        }
      ],
      "files_touched": [
        "zservices/training/rl_training_runtime_data.py",
        "tests/zservices/training/test_rl_training_runtime_runs.py"
      ],
      "risks": [
        "\u82e5 formal \u8eab\u4efd\u8bc6\u522b\u53ea\u68c0\u67e5 mode=formal\uff0c\u53ef\u80fd\u6f0f\u6389\u975e schedule \u7684\u6b63\u5f0f\u8c03\u7528\u65b9\uff1b\u5b9e\u65bd\u524d\u5e94\u56de\u7b54 open_questions \u4e2d\u7684\u5165\u53e3\u95ee\u9898\u3002",
        "\u8def\u5f84\u6bd4\u8f83\u5fc5\u987b\u89c4\u8303\u5316\u5bb9\u5668\u7edd\u5bf9\u8def\u5f84\u3001/app \u524d\u7f00\u548c\u4ed3\u5e93\u76f8\u5bf9\u8def\u5f84\uff0c\u4e0d\u80fd\u56e0\u8868\u793a\u5dee\u5f02\u8bef\u62a5\u3002",
        "repeat seed \u4f7f\u7528 selection artifact \u65f6\uff0c\u65e2\u8981\u9a8c\u8bc1 artifact \u7ee7\u627f\u7684 candidate_snapshot_as_of_date\uff0c\u4e5f\u8981\u9a8c\u8bc1\u5176\u6765\u6e90\u8def\u5f84\u4e0e\u672c\u8f6e\u89c4\u8303\u5386\u53f2\u8def\u5f84\u4e00\u81f4\u3002"
      ],
      "step": "\u5728 rl_training_runtime_data.py \u5185\u6269\u5c55\u73b0\u6709\u5019\u9009\u8bfb\u53d6\u804c\u8d23\uff0c\u52a0\u5165\u4e00\u4e2a\u7eaf\u89e3\u6790/\u9a8c\u8bc1 helper\uff0c\u5e76\u5728 formal selection pool \u89e3\u6790\u5165\u53e3\u8c03\u7528\u3002",
      "why": "\u8be5 helper \u5e94\u6839\u636e runtime_dir \u4e0e as_of_date \u8ba1\u7b97\u89c4\u8303\u5386\u53f2\u8def\u5f84\uff0c\u9a8c\u8bc1\u5b58\u5728\u6027\u3001\u53ef\u8bfb JSON\u3001\u5185\u90e8\u65e5\u671f\u548c trader \u5217\u8868\u540e\u8fd4\u56de\u89c4\u8303\u8def\u5f84\u4e0e\u65e2\u6709 snapshot facts\uff1b\u76f4\u63a5 runtime \u8c03\u7528\u56e0\u6b64\u4e5f\u65e0\u6cd5\u7ed5\u8fc7 schedule \u9632\u7ebf\u3002\u975e formal \u6a21\u5f0f\u7ee7\u7eed\u6cbf\u7528\u73b0\u6709\u9ed8\u8ba4 latest \u884c\u4e3a\uff0c\u907f\u514d\u6539\u53d8\u7814\u7a76\u94fe\u3002"
    },
    {
      "evidence": [
        {
          "claim": "\u8c03\u5ea6\u5c42\u5728\u6784\u9020 trader metadata \u65f6\u5df2\u7ecf\u5199\u5165\u8bad\u7ec3 as_of_date\uff0c\u662f\u7ed1\u5b9a\u5019\u9009\u8def\u5f84\u7684\u6700\u5c0f\u73b0\u6709\u63a5\u70b9\u3002",
          "file": "tools/run_rl_training_from_schedule.py",
          "line": 725,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u8c03\u5ea6 helper \u5728\u8c03\u7528\u4efb\u4f55\u8bad\u7ec3 preflight \u524d\u5df2\u89e3\u6790\u51fa\u552f\u4e00 as_of_date\u3002",
          "file": "tools/rl_training_schedule_batch_helpers.py",
          "line": 314,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u89e3\u6790\u51fa\u7684\u65e5\u671f\u968f\u540e\u8fdb\u5165\u7edf\u4e00 training preflight\uff0c\u56e0\u6b64\u53ef\u5728\u8fd9\u91cc\u63d0\u524d\u963b\u65ad\u6574\u6279 formal \u8bad\u7ec3\u3002",
          "file": "tools/rl_training_schedule_batch_helpers.py",
          "line": 330,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u5f53\u524d\u5b8c\u6574 preflight \u4f1a\u51c6\u5907 market-env \u6570\u636e\uff0c\u5019\u9009\u68c0\u67e5\u5fc5\u987b\u6392\u5728\u5b83\u4e4b\u524d\u624d\u80fd\u771f\u6b63\u8282\u7701\u6210\u672c\u3002",
          "file": "tools/run_rl_training_from_schedule.py",
          "line": 1476,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u5f53\u524d preflight \u8fd8\u4f1a\u6267\u884c OHLCV prewarm\uff0c\u8fdb\u4e00\u6b65\u8bc1\u660e\u65e5\u671f\u9a8c\u8bc1\u5e94\u6210\u4e3a\u6700\u5148\u6267\u884c\u7684\u8f7b\u91cf\u68c0\u67e5\u3002",
          "file": "tools/run_rl_training_from_schedule.py",
          "line": 1492,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "2026-07-14 \u7684\u89c4\u8303\u5386\u53f2\u6587\u4ef6\u5b58\u5728\u4e14 payload \u81ea\u62a5\u65e5\u671f\u6b63\u786e\u3002",
          "file": "runtime_data/candidate_history/2026-07-14_candidate_symbols_by_trader.json",
          "line": 3,
          "snippet": null,
          "type": "code",
          "url": null
        }
      ],
      "files_touched": [
        "tools/run_rl_training_from_schedule.py",
        "zservices/training/rl_training_runtime_data.py",
        "tests/unit/tools/test_rl_training_schedule_batch_execution.py"
      ],
      "risks": [
        "\u5e76\u884c inner-child \u4e5f\u5fc5\u987b\u5f97\u5230\u540c\u4e00\u663e\u5f0f\u8def\u5f84\uff1b\u4e0d\u80fd\u53ea\u5728\u5916\u5c42\u8fdb\u7a0b\u5185\u4e34\u65f6\u7ed1\u5b9a\u800c\u4e0d\u4f20\u5165 child metadata\u3002",
        "\u591a trader batch \u5e94\u4e00\u6b21\u6027\u9a8c\u8bc1\u5171\u4eab\u5feb\u7167\u548c\u6240\u6709\u8bf7\u6c42 trader\uff0c\u4efb\u4e00\u7f3a\u5931\u5c31\u963b\u65ad\u6574\u6279\uff0c\u907f\u514d\u4ea7\u751f\u90e8\u5206\u6b63\u5f0f\u8bc1\u636e\u3002",
        "\u4e0d\u80fd\u5141\u8bb8 schedule \u4e2d\u53e6\u4e00\u4e2a\u663e\u5f0f\u8def\u5f84\u9759\u9ed8\u8986\u76d6\u89c4\u8303\u8def\u5f84\uff1b\u82e5\u5b58\u5728\u51b2\u7a81\u5e94\u62a5\u544a formal_candidate_snapshot_path_mismatch\u3002"
      ],
      "step": "\u5728 schedule \u5c42\u628a formal trader metadata \u7684 candidate_snapshot_path \u7ed1\u5b9a\u5230\u5171\u4eab helper \u8fd4\u56de\u7684\u540c\u65e5\u5386\u53f2\u8def\u5f84\uff0c\u5e76\u5c06\u9a8c\u8bc1\u7f6e\u4e8e\u91cd preflight \u4e4b\u524d\u3002",
      "why": "schedule \u8d1f\u8d23\u6b63\u5e38\u5165\u53e3\u7684\u786e\u5b9a\u6027\u7ed1\u5b9a\u548c\u53cb\u597d blocked payload\uff0cruntime \u8d1f\u8d23\u9632\u7ed5\u8fc7\uff1b\u4e24\u5c42\u8c03\u7528\u540c\u4e00\u4e2a helper\uff0c\u4e0d\u590d\u5236\u65e5\u671f\u89e3\u6790\u89c4\u5219\uff0c\u4e5f\u4e0d\u589e\u52a0\u5f00\u5173\u3002\u5efa\u8bae\u4f7f\u7528\u7a33\u5b9a\u539f\u56e0\u7801 formal_candidate_snapshot_missing\u3001formal_candidate_snapshot_invalid\u3001formal_candidate_snapshot_date_mismatch \u548c formal_candidate_snapshot_trader_missing\u3002"
    },
    {
      "evidence": [
        {
          "claim": "\u5df2\u6709\u6d4b\u8bd5\u8bc1\u660e sidecar \u4f1a\u963b\u65ad selection \u65e5\u671f\u4e0d\u4e00\u81f4\uff0c\u4fee\u590d\u540e\u8be5\u6d4b\u8bd5\u4ecd\u5e94\u4f5c\u4e3a\u6700\u540e\u4e00\u9053\u9632\u7ebf\u3002",
          "file": "tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py",
          "line": 415,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u73b0\u6709\u65ad\u8a00\u8981\u6c42\u4e0d\u4e00\u81f4\u65f6 reason \u4e3a selection_as_of_date_mismatch\u3002",
          "file": "tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py",
          "line": 448,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u73b0\u6709 runtime \u6d4b\u8bd5\u5df2\u7ecf\u8986\u76d6 manifest \u7684 candidate snapshot facts\uff0c\u53ef\u5c31\u5730\u6269\u5c55\uff0c\u65e0\u9700\u65b0\u6d4b\u8bd5\u6a21\u5757\u3002",
          "file": "tests/zservices/training/test_rl_training_runtime_runs.py",
          "line": 2762,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "DVC \u7684\u65e2\u6709\u65b9\u6848\u5c06\u6570\u636e\u5904\u7406\u9636\u6bb5\u53ca\u5176\u4f9d\u8d56\u4f5c\u4e3a\u53ef\u8ffd\u8e2a pipeline\uff0c\u652f\u6301\u201c\u8f93\u5165\u8eab\u4efd\u5c5e\u4e8e\u5b9e\u9a8c\u5951\u7ea6\u201d\u8fd9\u4e00\u9a8c\u8bc1\u539f\u5219\u3002",
          "file": null,
          "line": null,
          "snippet": "A DVC pipeline is a sequence of data processing stages.",
          "type": "external",
          "url": "https://dvc.org/doc/user-guide/pipelines/defining-pipelines"
        }
      ],
      "files_touched": [
        "tests/unit/tools/test_rl_training_schedule_batch_execution.py",
        "tests/zservices/training/test_rl_training_runtime_runs.py",
        "tests/unit/zservices/training/test_rl_training_eval_alignment_bridge.py",
        "tools/run_rl_training_from_schedule.py",
        "zservices/training/rl_training_runtime_data.py"
      ],
      "risks": [
        "\u6d4b\u8bd5\u4e0d\u5f97\u8c03\u7528\u771f\u5b9e\u8bad\u7ec3\u6216\u5199\u6b63\u5f0f runtime_data\uff1b\u4f7f\u7528 tmp_path \u548c monkeypatch \u8bc1\u660e\u8bad\u7ec3 job \u672a\u88ab\u8c03\u7528\u3002",
        "\u9700\u8981\u8986\u76d6 /app \u7edd\u5bf9\u8def\u5f84\u4e0e\u4ed3\u5e93\u76f8\u5bf9\u8def\u5f84\u7684\u7b49\u4ef7\u6027\u3002",
        "\u9a8c\u8bc1\u5931\u8d25\u539f\u56e0\u7801\u82e5\u8fdb\u5165\u65e2\u6709 batch receipt\uff0c\u9700\u8981\u540c\u6b65\u65ad\u8a00\uff0c\u907f\u514d\u6d88\u8d39\u8005\u628a blocked \u8bef\u8bfb\u4e3a\u8fd0\u884c\u5f02\u5e38\u3002"
      ],
      "step": "\u8865\u9f50 schedule\u3001runtime \u548c\u65e2\u6709 sidecar \u4e09\u5c42\u7684\u805a\u7126\u5355\u5143\u6d4b\u8bd5\uff0c\u5e76\u5728 Docker/app \u5185\u5b8c\u6210\u9759\u6001\u4e0e\u6d4b\u8bd5\u9a8c\u6536\u3002",
      "why": "\u81f3\u5c11\u8986\u76d6\uff1a\u6b63\u786e 2026-07-14 formal \u8def\u5f84\u88ab\u6ce8\u5165\uff1b\u6587\u4ef6\u7f3a\u5931\u3001\u574f JSON\u3001\u5185\u90e8\u65e5\u671f\u4e0d\u7b26\u3001trader \u6c60\u7f3a\u5931\u5747\u5728 prewarm/runtime job \u524d\u963b\u65ad\uff1brepeat artifact \u65e5\u671f\u4e0d\u7b26\u963b\u65ad\uff1bresearch/smoke \u4ecd\u53ef\u7528 latest\uff1b\u6b63\u786e formal \u4ecd\u4fdd\u7559 sidecar \u7ec8\u5c40\u6821\u9a8c\u3002\u6267\u884c ruff \u4e0e\u4e0a\u8ff0\u4e09\u4e2a\u6d4b\u8bd5\u6a21\u5757\u7684 pytest\uff0c\u4e0d\u542f\u52a8\u8bad\u7ec3\u3001\u4e0d\u66f4\u65b0\u4efb\u4f55 latest/history/manifest\u3002\u56de\u6eda\u65f6\u540c\u6b65\u64a4\u56de\u4e24\u5904\u751f\u4ea7\u4ee3\u7801\u3001\u6d4b\u8bd5\u548c\u5951\u7ea6\u6587\u5b57\u5373\u53ef\uff0c\u5386\u53f2\u6570\u636e\u4e0e\u6b63\u5f0f\u6307\u9488\u4ece\u672a\u6539\u53d8\u3002"
    },
    {
      "evidence": [
        {
          "claim": "\u7b2c\u4e00 seed \u7684\u8d39\u540e\u6536\u76ca\u7ea6 -12.33%\uff0c\u6700\u5927\u56de\u64a4\u7ea6 -16.35%\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
          "line": 1265,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e00 seed \u7684\u8fde\u7eed\u52a8\u4f5c\u8fb9\u754c\u547d\u4e2d\u7387\u7ea6 89.11%\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
          "line": 6850,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e8c seed \u7684\u8d39\u540e\u6536\u76ca\u7ea6 -12.14%\uff0c\u6700\u5927\u56de\u64a4\u7ea6 -16.37%\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
          "line": 1249,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e8c seed \u7684\u8fde\u7eed\u52a8\u4f5c\u8fb9\u754c\u547d\u4e2d\u7387\u7ea6 89.49%\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
          "line": 6832,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u7b2c\u4e8c seed \u6c47\u603b\u6b62\u635f\u53bb\u98ce\u9669\u7387\u4ecd\u7ea6 96.55%\uff0c\u6b62\u635f\u54cd\u5e94\u4e0d\u662f\u5f53\u524d\u6700\u660e\u663e\u7684\u5171\u540c\u5931\u6548\u4fe1\u53f7\u3002",
          "file": "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
          "line": 6579,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u5f53\u524d production-aligned opportunistic incumbent \u7684 25d total return \u7ea6 -1.81%\u3002",
          "file": "runtime_data/trading_plan_offline_eval_history/2026-07-14_35f89e497c3f_trading_plan_offline_eval.json",
          "line": 2999,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u540c\u4e00 incumbent \u7684 rolling20 p50 \u7ea6 +5.85%\u3002",
          "file": "runtime_data/trading_plan_offline_eval_history/2026-07-14_35f89e497c3f_trading_plan_offline_eval.json",
          "line": 3011,
          "snippet": null,
          "type": "code",
          "url": null
        },
        {
          "claim": "\u6df1\u5ea6 RL \u7684\u968f\u673a seed \u7b49\u5185\u5728\u975e\u786e\u5b9a\u6027\u4f1a\u5f71\u54cd\u590d\u73b0\uff0c\u56e0\u6b64\u4e24\u4e2a\u72ec\u7acb seed \u7684\u4e00\u81f4\u5931\u6548\u6bd4\u5355\u6b21\u7ed3\u679c\u66f4\u503c\u5f97\u4f18\u5148\u505a\u7ed3\u6784\u5f52\u56e0\u3002",
          "file": null,
          "line": null,
          "snippet": "We show that both intrinsic (e.g. random seeds, environment properties) and extrinsic (e.g. hyperparameters, codebases) sources of non-determinism can contribute to difficulties in reproducing baseline algorithms.",
          "type": "external",
          "url": "https://arxiv.org/abs/1709.06560"
        },
        {
          "claim": "\u8fde\u7eed\u52a8\u4f5c\u7a7a\u95f4\u7684\u89c4\u8303\u5316\u548c\u5bf9\u79f0\u6027\u662f\u5df2\u77e5\u7684 RL \u8c03\u8bd5\u91cd\u70b9\uff0c\u9002\u5408\u7eb3\u5165\u8d34\u8fb9\u8bca\u65ad\u800c\u975e\u76f4\u63a5\u6539\u7b97\u6cd5\u3002",
          "file": null,
          "line": null,
          "snippet": "Normalize your action space and make it symmetric when continuous.",
          "type": "external",
          "url": "https://stable-baselines3.readthedocs.io/en/master/guide/rl_tips.html"
        }
      ],
      "files_touched": [
        "runtime_data/training_runs/rl_opportunistic_20260715_224701_1489/manifest.json",
        "runtime_data/training_runs/rl_opportunistic_20260715_230625_1489/manifest.json",
        "runtime_data/trading_plan_offline_eval_history/2026-07-14_35f89e497c3f_trading_plan_offline_eval.json",
        "zservices/training/rl_training_runtime_eval_diagnostics.py"
      ],
      "risks": [
        "training-side episode \u6307\u6807\u4e0e production-aligned fair25d incumbent \u4e0d\u662f\u540c\u4e00\u8bc4\u4f30\u5f15\u64ce\uff0c\u4e0d\u80fd\u636e\u6b64\u5ba3\u79f0 challenger \u76f8\u5bf9\u843d\u540e\u591a\u5c11\u3002",
        "\u73b0\u6709 manifest \u82e5\u53ea\u6709\u805a\u5408\u52a8\u4f5c\u6307\u6807\uff0c\u65e0\u6cd5\u8bc1\u660e\u67d0\u4e00\u6b21\u8d34\u8fb9\u52a8\u4f5c\u76f4\u63a5\u9020\u6210\u4e8f\u635f\uff1b\u5e94\u5c06\u7ed3\u8bba\u6807\u8bb0\u4e3a\u76f8\u5173\u6027\u8bca\u65ad\u3002",
        "\u4e0d\u8981\u628a 89% \u8fb9\u754c\u7387\u5355\u72ec\u5347\u7ea7\u4e3a\u65b0\u786c\u95e8\u7981\uff1b\u5b83\u76ee\u524d\u53ea\u662f\u9ad8\u4f18\u5148\u7ea7\u5931\u6548\u4fe1\u53f7\u3002"
      ],
      "step": "\u4f18\u5148\u6267\u884c\u4e00\u6b21\u4e0d\u843d\u76d8\u7684\u53cc seed \u884c\u4e3a\u5f52\u56e0\uff0c\u800c\u4e0d\u662f\u5236\u5b9a\u65b0\u8bad\u7ec3\u914d\u65b9\u3002",
      "why": "\u7528\u65e2\u6709 manifest/episode_metrics \u6bd4\u8f83\u6bcf\u4e2a seed \u7684\u6bdb\u6536\u76ca\u4e0e\u8d39\u7528\u5dee\u3001\u56de\u64a4\u3001\u76ee\u6807\u4ed3\u4f4d\u8d34 0/\u8d34 1/\u4e2d\u95f4\u533a\u3001\u5e73\u5747\u8c03\u4ed3\u5e45\u5ea6\u3001\u6301\u6709\u671f\u3001\u4e70\u5356\u6267\u884c\u548c\u6b62\u635f\u53bb\u98ce\u9669\uff1b\u518d\u6309 episode \u6216\u53ef\u7528\u8f68\u8ff9\u8ba1\u7b97\u8fd9\u4e9b\u884c\u4e3a\u4e0e\u6536\u76ca/\u56de\u64a4\u7684\u76f8\u5173\u6027\u3002\u8bca\u65ad\u9996\u5148\u56de\u7b54\uff1a\u5019\u9009\u6c60\u672c\u8eab\u7f3a\u5c11\u6b63\u5411\u673a\u4f1a\uff0c\u8fd8\u662f\u7b56\u7565\u5728\u53ef\u7528\u5019\u9009\u4e0a\u901a\u8fc7\u8fb9\u754c\u5316\u4ed3\u4f4d\u548c\u9891\u7e41\u5207\u6362\u5236\u9020\u635f\u5931\u3002\u5f53\u524d\u8bc1\u636e\u5df2\u8868\u660e\u8d39\u7528\u7ea6\u653e\u5927\u4e8f\u635f\u4f46\u4e0d\u662f\u5168\u90e8\u6839\u56e0\uff0c\u4e14\u6b62\u635f\u53bb\u98ce\u9669\u7387\u8f83\u9ad8\uff0c\u56e0\u6b64\u4e0b\u4e00\u7126\u70b9\u5e94\u662f\u52a8\u4f5c\u6295\u5f71/\u4ed3\u4f4d\u632f\u8361\u3001\u5165\u573a\u8d28\u91cf\u548c\u6301\u6709\u8282\u594f\uff0c\u4e0d\u662f\u5148\u52a0\u6b62\u635f\u60e9\u7f5a\u6216 timesteps\u3002"
    }
  ],
  "research_sources": [
    {
      "relevance": "\u4e3a\u201cformal as_of_date \u5fc5\u987b\u53ea\u7ed1\u5b9a\u540c\u65e5\u6216\u66f4\u65e9\u6570\u636e\u3001\u7981\u6b62 latest \u56de\u9000\u201d\u63d0\u4f9b\u6807\u51c6 point-in-time correctness \u4f9d\u636e\u3002",
      "summary": "Feast \u8bf4\u660e\u5386\u53f2\u8bad\u7ec3\u7279\u5f81\u5fc5\u987b\u6309\u4e8b\u4ef6\u65f6\u95f4\u505a point-in-time join\uff0c\u907f\u514d\u672a\u6765\u6570\u636e\u6cc4\u6f0f\u5230\u8bad\u7ec3\u6837\u672c\u3002",
      "title": "Point-in-time joins | Feast Documentation",
      "url": "https://docs.feast.dev/getting-started/concepts/point-in-time-joins"
    },
    {
      "relevance": "\u652f\u6301\u5728\u65e2\u6709 manifest \u4e2d\u4fdd\u7559\u5019\u9009\u5feb\u7167\u8def\u5f84\u3001\u65e5\u671f\u548c\u8eab\u4efd\uff0c\u800c\u4e0d\u662f\u53ea\u8bb0\u5f55\u6a21\u578b\u53c2\u6570\u3002",
      "summary": "MLflow Tracking \u7684 Dataset API \u5c06\u8bad\u7ec3\u6570\u636e\u96c6\u7684\u6765\u6e90\u3001\u6458\u8981\u548c\u8bad\u7ec3\u4e8b\u4ef6\u5173\u8054\uff0c\u5f3a\u8c03\u6570\u636e\u8eab\u4efd\u662f\u5b9e\u9a8c\u53ef\u590d\u73b0\u6027\u7684\u4e00\u90e8\u5206\u3002",
      "title": "Dataset Tracking | MLflow",
      "url": "https://mlflow.org/docs/latest/ml/tracking/data-api/"
    },
    {
      "relevance": "\u63d0\u4f9b\u901a\u7528\u6570\u636e\u4f9d\u8d56\u8ffd\u8e2a\u5148\u4f8b\uff0c\u540c\u65f6\u4e5f\u8bf4\u660e\u672c\u4ed3\u5e93\u5df2\u6709 candidate_history \u65f6\u6ca1\u6709\u5fc5\u8981\u4e3a\u672c\u7f3a\u9677\u5f15\u5165\u6574\u5957 DVC\u3002",
      "summary": "DVC pipelines \u5c06\u6570\u636e\u5904\u7406\u6b65\u9aa4\u548c\u8f93\u5165\u4f9d\u8d56\u663e\u5f0f\u5316\u5e76\u7eb3\u5165\u7248\u672c\u8ffd\u8e2a\uff0c\u53ef\u590d\u73b0\u5177\u4f53\u6570\u636e\u7248\u672c\u5bf9\u5e94\u7684\u8fd0\u884c\u3002",
      "title": "Defining Pipelines | DVC",
      "url": "https://dvc.org/doc/user-guide/pipelines/defining-pipelines"
    },
    {
      "relevance": "\u8fd9\u662f\u5b9e\u9645\u89e3\u51b3\u6570\u636e\u4e0e\u5b9e\u9a8c\u7248\u672c\u5316\u95ee\u9898\u7684\u5f00\u6e90 GitHub \u5148\u4f8b\uff0c\u7528\u4e8e\u8bc4\u4f30\u201c\u590d\u7528\u65e2\u6709\u5386\u53f2\u5feb\u7167\u201d\u548c\u201c\u5f15\u5165\u65b0\u57fa\u7840\u8bbe\u65bd\u201d\u7684\u53d6\u820d\u3002",
      "summary": "DVC \u5f00\u6e90\u4ed3\u5e93\u5b9e\u73b0\u6570\u636e\u3001pipeline \u548c\u5b9e\u9a8c\u7248\u672c\u63a7\u5236\uff1b\u5176\u80fd\u529b\u8fdc\u8d85\u672c\u6b21\u53ea\u9700\u4e00\u4e2a\u89c4\u8303\u5386\u53f2\u8def\u5f84\u548c fail-closed \u6821\u9a8c\u7684\u8303\u56f4\u3002",
      "title": "iterative/dvc",
      "url": "https://github.com/iterative/dvc"
    },
    {
      "relevance": "\u652f\u6301\u628a\u4e24\u4e2a\u72ec\u7acb seed \u7684\u9ad8\u5ea6\u4e00\u81f4\u5931\u6548\u89c6\u4e3a\u7ed3\u6784\u8bca\u65ad\u4fe1\u53f7\uff0c\u540c\u65f6\u7981\u6b62\u628a\u4e24\u6b21\u8fd0\u884c\u8bef\u8bfb\u4e3a\u7edd\u5bf9\u786e\u5b9a\u6027\u3002",
      "summary": "\u8bba\u6587\u7cfb\u7edf\u8ba8\u8bba\u968f\u673a seed\u3001\u73af\u5883\u3001\u8d85\u53c2\u6570\u548c\u5b9e\u73b0\u5dee\u5f02\u5982\u4f55\u5f71\u54cd\u6df1\u5ea6 RL \u7ed3\u679c\uff0c\u5e76\u8981\u6c42\u591a\u6b21\u8fd0\u884c\u548c\u6e05\u6670\u62a5\u544a\u3002",
      "title": "Deep Reinforcement Learning That Matters",
      "url": "https://arxiv.org/abs/1709.06560"
    },
    {
      "relevance": "\u4e3a\u4e0b\u4e00\u6b65\u68c0\u67e5\u8fde\u7eed\u52a8\u4f5c\u5f52\u4e00\u5316\u3001\u6295\u5f71\u548c\u8fb9\u754c\u9971\u548c\u63d0\u4f9b\u5b98\u65b9\u5b9e\u73b0\u7ecf\u9a8c\uff0c\u4f46\u4e0d\u6784\u6210\u76f4\u63a5\u6539 action space \u7684\u4f9d\u636e\u3002",
      "summary": "Stable-Baselines3 \u7684\u5b9e\u8df5\u6307\u5357\u5f3a\u8c03\u8fde\u7eed\u52a8\u4f5c\u7a7a\u95f4\u89c4\u8303\u5316\u3001\u72ec\u7acb\u8bc4\u4f30\u548c\u591a\u6b21\u8fd0\u884c\uff0c\u5e76\u63d0\u9192 RL \u7ed3\u679c\u65b9\u5dee\u8f83\u5927\u3002",
      "title": "Reinforcement Learning Tips and Tricks | Stable-Baselines3",
      "url": "https://stable-baselines3.readthedocs.io/en/master/guide/rl_tips.html"
    },
    {
      "relevance": "\u4f5c\u4e3a\u8fd1\u671f\u5de5\u7a0b\u6587\u7ae0\uff0c\u652f\u6301\u8bb0\u5f55\u6570\u636e\u3001\u4ee3\u7801\u3001\u914d\u7f6e\u548c\u6307\u6807\u7684\u5b8c\u6574\u5b9e\u9a8c\u4e0a\u4e0b\u6587\uff1b\u672c\u8ba1\u5212\u5c06\u5176\u538b\u7f29\u4e3a\u590d\u7528\u73b0\u6709 manifest \u5b57\u6bb5\u3002",
      "summary": "\u6587\u7ae0\u603b\u7ed3\u5b9e\u9a8c\u8ffd\u8e2a\u7684\u6838\u5fc3\u5bf9\u8c61\u5305\u62ec\u4ee3\u7801\u3001\u6570\u636e\u7248\u672c\u3001\u8d85\u53c2\u6570\u3001\u6307\u6807\u548c\u4ea7\u7269\uff0c\u5e76\u8ba8\u8bba\u53ef\u590d\u73b0\u6027\u4e0e\u5ba1\u8ba1\u4ef7\u503c\u3002",
      "title": "ML Experiment Tracking: Tools, Best Practices, and More",
      "url": "https://neptune.ai/blog/ml-experiment-tracking"
    }
  ],
  "summary": "\u8fd9\u4e24\u6b21 opportunistic \u8bad\u7ec3\u4e0d\u80fd\u63d0\u4f9b\u4efb\u4f55\u6b63\u5f0f\u664b\u7ea7\u8bc1\u636e\uff1a\u4e24\u8f6e\u8bad\u7ec3\u65e5\u90fd\u662f 2026-07-14\uff0c\u5374\u8bfb\u53d6\u6216\u7ee7\u627f\u4e86 2026-07-15 \u7684\u5019\u9009\u6c60\uff0c\u73b0\u6709 sidecar \u867d\u7136\u6b63\u786e\u963b\u65ad\u4e86\u664b\u7ea7\uff0c\u4f46\u963b\u65ad\u5f97\u592a\u665a\u3002\u6700\u5c0f\u5b89\u5168\u4fee\u590d\u662f\u590d\u7528\u73b0\u6709 candidate_history\uff0c\u4e0d\u65b0\u589e\u6a21\u5757\u3001\u5f00\u5173\u6216\u8bc1\u636e\u94fe\uff1aformal schedule \u6839\u636e as_of_date \u552f\u4e00\u7ed1\u5b9a\u540c\u65e5\u5386\u53f2\u6587\u4ef6\uff0c\u5e76\u5728 market-env \u51c6\u5907\u3001OHLCV prewarm \u548c\u8bad\u7ec3\u524d\u9a8c\u8bc1\uff1bruntime_data \u4f7f\u7528\u540c\u4e00\u4e2a helper \u518d\u505a\u9632\u7ed5\u8fc7\u9a8c\u8bc1\uff0c\u73b0\u6709 sidecar \u4fdd\u7559\u4e3a\u7ec8\u5c40\u9632\u7ebf\u3002\n\n\u4e24\u4e2a\u72ec\u7acb seed \u7684\u8d39\u540e\u4e8f\u635f\u3001\u7ea6 16% \u56de\u64a4\u548c\u7ea6 89% \u8fde\u7eed\u52a8\u4f5c\u8d34\u8fb9\u9ad8\u5ea6\u4e00\u81f4\uff0c\u8bf4\u660e\u4e0b\u4e00\u6b65\u4e0d\u5e94\u8ffd\u52a0\u957f\u8bad\u7ec3\u6216\u76f4\u63a5\u6539 reward\u3002\u5148\u505a\u4e0d\u843d\u76d8\u7684\u884c\u4e3a\u5f52\u56e0\uff0c\u91cd\u70b9\u68c0\u67e5\u8d34 0/\u8d34 1 \u4ed3\u4f4d\u3001\u8c03\u4ed3\u5e45\u5ea6\u3001\u4ea4\u6613\u8d39\u7528\u3001\u5165\u573a\u8d28\u91cf\u548c\u7ea6 3 \u5929\u6301\u6709\u8282\u594f\uff1b\u6b62\u635f\u53bb\u98ce\u9669\u7387\u5df2\u7ea6\u4e3a 96.5%-100%\uff0c\u56e0\u6b64\u6b62\u635f\u9608\u503c\u4e0d\u662f\u5f53\u524d\u7b2c\u4e00\u8bca\u65ad\u65b9\u5411\u3002\u751f\u4ea7 incumbent\u3001registry\u3001latest \u6307\u9488\u3001\u8d44\u91d1\u3001\u8ba2\u5355\u548c\u98ce\u9669\u9608\u503c\u5747\u4fdd\u6301\u4e0d\u53d8\u3002"
}
</proposer_output>

## Required output schema

Your response must be a single JSON object matching this schema:

<schema>
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "MoA Refiner Output (Broadcast)",
  "description": "Schema returned by a refiner agent at Layer 2. Under paper-faithful broadcast refinement, a single refiner sees ALL proposer outputs and produces one refinement document that cross-verifies claims across all of them. The refiner is ideally an independent verifier from a different lab than the proposers it reviews and the aggregator.",
  "type": "object",
  "additionalProperties": false,
  "required": [
    "agent_id",
    "reviewing",
    "overall_verdict",
    "per_proposer_verdicts",
    "cross_proposer_observations",
    "verifications",
    "agreements",
    "disagreements",
    "missing_steps",
    "incorrect_steps",
    "synthesis_recommendation",
    "additional_research"
  ],
  "properties": {
    "agent_id": {
      "type": "string",
      "pattern": "^[a-z][a-z0-9-]{0,31}$",
      "description": "Identifier of the refiner agent. Lowercase, dash-separated, 1-32 chars. Default refiners are codex and kimi; CLAUDE.md recommends keeping refiner labs disjoint from the aggregator (Anthropic) but this is no longer schema-enforced \u2014 see CLAUDE.md for the convention."
    },
    "reviewing": {
      "type": "array",
      "description": "Identifiers of the proposer outputs this refiner is reviewing. Under broadcast refinement this should contain ALL successful proposer outputs from Layer 1. Same pattern as agent_id (lowercase, dash-separated, 1-32 chars) so user-named providers from harness/config.yaml validate.",
      "minItems": 1,
      "maxItems": 8,
      "items": {
        "type": "string",
        "pattern": "^[a-z][a-z0-9-]{0,31}$"
      }
    },
    "overall_verdict": {
      "type": "string",
      "enum": [
        "converge_with_changes",
        "diverge_strongly",
        "accept_best_with_minor_edits",
        "reject_all"
      ],
      "description": "Top-level judgment after reading all proposals. converge_with_changes = proposers largely agree and you endorse a merged plan. diverge_strongly = proposers disagree on fundamentals and the aggregator will need to choose. accept_best_with_minor_edits = one proposer is clearly strongest, follow their plan with tweaks. reject_all = none of the proposals are workable as written."
    },
    "per_proposer_verdicts": {
      "type": "array",
      "description": "Individual verdict on each proposer's plan. Exactly one entry per proposer in `reviewing`.",
      "minItems": 1,
      "maxItems": 8,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "proposer",
          "verdict",
          "summary"
        ],
        "properties": {
          "proposer": {
            "type": "string",
            "pattern": "^[a-z][a-z0-9-]{0,31}$"
          },
          "verdict": {
            "type": "string",
            "enum": [
              "accept_as_is",
              "accept_with_changes",
              "reject"
            ],
            "description": "Your verdict on this specific proposer's plan."
          },
          "summary": {
            "type": "string",
            "description": "One or two sentences stating what this proposer got right and what you would change.",
            "minLength": 20
          }
        }
      }
    },
    "cross_proposer_observations": {
      "type": "array",
      "description": "Observations that only emerge when you read multiple proposals together. Examples: proposers agree on X which boosts confidence; two propose approach A while one proposes approach B and here is why A wins; proposer X cites a file that proposer Y shows does not exist.",
      "items": {
        "type": "string"
      }
    },
    "verifications": {
      "type": "array",
      "description": "Per-claim verification of evidence entries across proposer outputs. Identify which proposer's evidence you are verifying. Verify against the actual repo and against external sources. Mark each as verified, unverified, or contradicted. Prioritize verifying claims that proposers disagree on.",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "proposer",
          "claim_index_path",
          "status",
          "actual_finding",
          "source_url"
        ],
        "properties": {
          "proposer": {
            "type": "string",
            "pattern": "^[a-z][a-z0-9-]{0,31}$",
            "description": "Which proposer's evidence this entry is verifying."
          },
          "claim_index_path": {
            "type": "string",
            "description": "Path identifying which evidence entry this verifies, e.g. 'plan[2].evidence[0]'."
          },
          "status": {
            "type": "string",
            "enum": [
              "verified",
              "unverified",
              "contradicted"
            ],
            "description": "verified = checked and true. unverified = could not check. contradicted = checked and false."
          },
          "actual_finding": {
            "type": "string",
            "description": "What you actually found when you tried to verify this claim. Be specific."
          },
          "source_url": {
            "type": [
              "string",
              "null"
            ],
            "description": "External URL or local file:line reference that supports your finding. Null when the finding required no external source (e.g. when status is unverified and you could not check)."
          }
        }
      }
    },
    "agreements": {
      "type": "array",
      "description": "Specific points across the proposals you agree with. Call out which proposer(s) made each point.",
      "items": {
        "type": "string"
      }
    },
    "disagreements": {
      "type": "array",
      "description": "Specific points you disagree with. Each disagreement must name which proposer made the claim, why you disagree, and what to do instead.",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "proposer",
          "point",
          "why",
          "what_to_do_instead"
        ],
        "properties": {
          "proposer": {
            "type": "string",
            "pattern": "^[a-z][a-z0-9-]{0,31}$"
          },
          "point": {
            "type": "string"
          },
          "why": {
            "type": "string"
          },
          "what_to_do_instead": {
            "type": "string"
          }
        }
      }
    },
    "missing_steps": {
      "type": "array",
      "description": "Things NONE of the proposers covered but should have. Each item should be a concrete step.",
      "items": {
        "type": "string"
      }
    },
    "incorrect_steps": {
      "type": "array",
      "description": "Steps one or more proposers included that are wrong as stated. Name the proposer, the step, and what is wrong about it.",
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "proposer",
          "step_index",
          "what_is_wrong"
        ],
        "properties": {
          "proposer": {
            "type": "string",
            "pattern": "^[a-z][a-z0-9-]{0,31}$"
          },
          "step_index": {
            "type": "integer",
            "description": "Zero-based index into that proposer's plan array."
          },
          "what_is_wrong": {
            "type": "string"
          }
        }
      }
    },
    "synthesis_recommendation": {
      "type": "string",
      "description": "A short (2-5 sentence) recommendation to the aggregator on how to synthesize the final plan given what you found. This is your concrete guidance for how the aggregator should merge or choose between proposals.",
      "minLength": 80
    },
    "additional_research": {
      "type": "array",
      "description": "External sources you consulted during refinement that no proposer cited. Include at least 2 fresh sources (aim for 5+).",
      "minItems": 2,
      "items": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "url",
          "title",
          "what_it_adds"
        ],
        "properties": {
          "url": {
            "type": "string"
          },
          "title": {
            "type": "string"
          },
          "what_it_adds": {
            "type": "string",
            "description": "What this source contributes that the proposers' research did not."
          }
        }
      }
    }
  }
}
</schema>
