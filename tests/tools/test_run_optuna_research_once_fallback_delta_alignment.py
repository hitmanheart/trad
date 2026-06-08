"""
文件路径：tests/tools/test_run_optuna_research_once_fallback_delta_alignment.py
文件名：test_run_optuna_research_once_fallback_delta_alignment.py
文件职责：
- 锁住 `formal_delta_anchor_v1` 在缺少 `model_gate_metric_breakdown.deltas` 时的 fallback 读法；
- 确保 Optuna fallback 会优先沿用正式 promotion gate 的 20d after-fee `p50` 口径，而不是被 `mean` 抢先。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tools import run_optuna_research_once as m


class _FakeTrial:
    def __init__(self, number: int) -> None:
        self.number = int(number)

    def suggest_float(
        self,
        name: str,
        low: float,
        high: float,
        *,
        step: float | None = None,
        log: bool = False,
    ) -> float:
        del name, high, step, log
        return float(low)


class _FakeStudy:
    def optimize(self, objective, n_trials: int, timeout: int | None = None) -> None:
        del timeout
        for idx in range(int(n_trials)):
            objective(_FakeTrial(idx))


class _FakeOptunaModule:
    def create_study(self, **kwargs: Any) -> _FakeStudy:
        del kwargs
        return _FakeStudy()


def test_formal_delta_anchor_fallback_prefers_p50_over_mean(tmp_path: Path, monkeypatch) -> None:
    repo_root = tmp_path / "repo"
    runtime_root = repo_root / "runtime_data"
    data_root = repo_root / "trad_data" / "unified" / "raw" / "stock" / "stock_daily" / "symbol"
    config_root = repo_root / "config"
    data_root.mkdir(parents=True, exist_ok=True)
    runtime_root.mkdir(parents=True, exist_ok=True)
    config_root.mkdir(parents=True, exist_ok=True)

    (config_root / "optuna_research_config.json").write_text(
        json.dumps(
            {
                "hpo_settings": {"direction": "maximize"},
                "param_space": {
                    "ppo_train_config": {
                        "learning_rate": {"type": "float", "low": 1e-5, "high": 1e-5, "log": True},
                    }
                },
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    def _fake_training_runner(
        *,
        trader_type: str,
        window_days: int | None = None,
        trigger_source: str | None = None,
        extra_metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        del window_days, trigger_source
        meta = dict(extra_metadata or {})
        trial_runtime_root = Path(str(meta.get("runtime_dir") or ""))
        run_id = f"rl_{trader_type}_fallback"
        run_dir = trial_runtime_root / "training_runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest_path = run_dir / "manifest.json"
        manifest_path.write_text(
            json.dumps(
                {
                    "run_id": run_id,
                    "metadata": {
                        "algo_overrides_effective": dict(meta.get("algo_overrides") or {}),
                        "training_mode": str(meta.get("schedule_mode") or ""),
                    },
                    "metrics": {
                        "quality_gate": {"passed": True},
                        "evidence_gate": {"passed": True},
                        "compare": {
                            "promotion_decision": {
                                "challenger_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.12,
                                    "rolling_20d_profitability_after_fee_mean": 0.08,
                                    "trader_window_band_eval_summaries": {
                                        "band_20d": {
                                            "min_window_days": 18,
                                            "max_window_days": 22,
                                            "profitability_after_fee": 0.10,
                                        }
                                    },
                                    "position_holding_days": {"p50": 20.0, "mean": 20.0},
                                    "max_drawdown_mean": -0.10,
                                    "profitability_mean": 0.11,
                                },
                                "incumbent_compare_summary": {
                                    "rolling_20d_profitability_after_fee_p50": 0.09,
                                    "rolling_20d_profitability_after_fee_mean": 0.07,
                                    "max_drawdown_mean": -0.09,
                                },
                                "model_gate_metric_breakdown": {
                                    "max_drawdown_gate": {
                                        "passed": True,
                                        "reason": "drawdown_gate_passed",
                                    }
                                },
                            }
                        },
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
        history_path = run_dir / "history.json"
        history_path.write_text("[]\n", encoding="utf-8")
        return {
            "success": True,
            "run_id": run_id,
            "manifest_path": manifest_path.as_posix(),
            "history_path": history_path.as_posix(),
            "metrics": {
                "eval": {
                    "rolling_20d_profitability_after_fee": {
                        "p50": 0.12,
                        "mean": 0.08,
                    }
                }
            },
        }

    monkeypatch.setattr(m, "_load_optuna_module", lambda: _FakeOptunaModule())
    monkeypatch.setattr(m, "run_scheduled_trader_rl_training_job", _fake_training_runner)

    summary = m.run_optuna_research_once(
        config_path=config_root / "optuna_research_config.json",
        base_runtime_root=runtime_root,
        data_root=data_root,
        trader_type="stable",
        section="ppo_train_config",
        allowed_keys=["learning_rate"],
        n_trials=1,
        timeout_sec=None,
        schedule_mode="smoke",
        stage1_timesteps=8,
        stage2_timesteps=4,
        eval_episodes=1,
        window_days=90,
        window_size=20,
        initial_balance=10000.0,
        max_broad_symbols=2,
        max_fine_symbols=2,
        base_seed=123,
        symbols=[],
        objective_mode="formal_delta_anchor_v1",
    )

    assert summary["best_value"] == 0.03
    assert summary["best_trial"]["objective_source"] == (
        "fallback_delta:"
        "challenger_compare_summary.rolling_20d_profitability_after_fee_p50-"
        "incumbent_compare_summary.rolling_20d_profitability_after_fee_p50"
    )
