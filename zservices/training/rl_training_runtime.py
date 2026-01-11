"""
Path: zservices/training/rl_training_runtime.py
File: rl_training_runtime.py
Role: Trader RL training runtime (Phase C1)
Notes:
- Local SSOT only; no network I/O.
- Randomness allowed but must be reproducible (seed recorded).
- Produces facts-only artifacts; does not change production trading behavior.

中文说明：
- 主要功能/职责：Trader RL 训练 runtime（Phase C1，二级火箭落地）
- 约束（DESIGN.md）：
  - 严禁触网取数；训练/评估只允许读取本地 SSOT（最小：本地 OHLCV + 交易日历）。
  - 允许训练算法内部随机性，但必须可复现：seed/超参/数据窗口/采样策略必须写入 run manifest（SSOT）。
  - 训练默认不改变生产交易行为：仅产出可回放事实与模型工件指针，后续按 governed artifacts/enforce 推进。
- 训练思想（参考 README 两级火箭）：
  - 二级火箭本批先落地：broad（多股票泛化训练）→ fine（按 trader 候选池/风格适配微调）。
  - 一级火箭（autogen 策略孵化）本批只做“事实快照记录”（active/pending 策略ID），不强行耦合进 RL 训练语义。
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import subprocess
from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:
    import gymnasium as gym
except Exception as exc:  # pragma: no cover
    raise RuntimeError("gymnasium is required for rl_training_runtime") from exc

from stable_baselines3 import A2C, PPO
from stable_baselines3.common.base_class import BaseAlgorithm

from config.path_manager import get_path_manager
from zinfra.persistence.model_artifact_store import ModelArtifactStore

logger = logging.getLogger(__name__)


_TRADER_CANONICAL = ("stable", "trend", "opportunistic", "explorer")


def _normalize_trader_type(raw: str) -> str:
    s = str(raw or "").strip()
    if not s:
        return "stable"
    low = s.lower()
    if low.endswith("trader"):
        low = low[: -len("trader")]
    low = low.strip("_- ")
    for k in _TRADER_CANONICAL:
        if low == k or low.startswith(k):
            return k
    return low or "stable"


def _safe_int(v: Any, default: int) -> int:
    try:
        return int(v)
    except Exception:
        return int(default)


def _safe_float(v: Any, default: float) -> float:
    try:
        return float(v)
    except Exception:
        return float(default)


def _utc_now_iso() -> str:
    return datetime.utcnow().isoformat() + "Z"


def _git_head() -> str | None:
    try:
        out = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=str(Path.cwd()))
        return out.decode("utf-8").strip()
    except Exception:
        return None


def _hash_symbols(symbols: list[str]) -> str:
    h = hashlib.md5()
    for s in symbols:
        h.update(str(s).encode("utf-8"))
        h.update(b"\n")
    return h.hexdigest()


def _read_json_dict(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8").strip()
        if not raw:
            return None
        obj = json.loads(raw)
        return obj if isinstance(obj, dict) else None
    except Exception:
        return None


def _append_history(*, history_path: Path, entry: dict[str, Any], max_keep: int = 200) -> None:
    history: list[dict[str, Any]] = []
    if history_path.exists():
        try:
            obj = json.loads(history_path.read_text(encoding="utf-8"))
            if isinstance(obj, list):
                history = [x for x in obj if isinstance(x, dict)]
        except Exception:
            history = []
    # Migration cleanup:
    # - Older code/tests may have written "scheduled" placeholders without `trainer`.
    #   They are not replayable and confuse UI, so drop them on the next real append.
    history = [
        x
        for x in history
        if str(x.get("trainer") or "").strip() or str(x.get("run_id") or "").strip()
    ]
    history.append(entry)
    if len(history) > int(max_keep):
        history = history[-int(max_keep) :]
    history_path.parent.mkdir(parents=True, exist_ok=True)
    history_path.write_text(json.dumps(history, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _load_candidate_pool(
    *,
    runtime_dir: Path,
    trader_type: str,
    explicit_path: str | Path | None = None,
) -> list[str]:
    path = Path(explicit_path) if explicit_path is not None else (runtime_dir / "candidate_symbols_by_trader.json")
    payload = _read_json_dict(path) or {}
    by_trader = payload.get("candidate_symbols_by_trader") if isinstance(payload, dict) else None
    if not isinstance(by_trader, dict):
        return []
    raw_syms = by_trader.get(trader_type)
    if not isinstance(raw_syms, list):
        return []
    out: list[str] = []
    for s in raw_syms:
        sym = str(s).strip()
        if sym:
            out.append(sym)
    seen: set[str] = set()
    uniq: list[str] = []
    for s in out:
        if s in seen:
            continue
        seen.add(s)
        uniq.append(s)
    return uniq


def _load_universe_symbols_from_stock_pool() -> list[str]:
    # Reuse existing Universe generation to avoid brainsplit.
    try:
        from trad_data.stock_pool_factory import StockPoolManagerFactory

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager(config_manager=None)
        if not spm.is_initialized:
            spm.initialize()
        df = spm.get_stock_pool()
        if df is None or getattr(df, "empty", True):
            return []
        if "symbol" in df.columns:
            syms = df["symbol"].astype(str).tolist()
        else:
            syms = [str(s) for s in list(df.index)]
        out = [s.strip() for s in syms if isinstance(s, str) and s.strip()]
        seen: set[str] = set()
        uniq: list[str] = []
        for s in out:
            if s in seen:
                continue
            seen.add(s)
            uniq.append(s)
        return uniq
    except Exception:
        return []


def _load_universe_symbols_from_local_daily_dir(*, data_root: Path) -> list[str]:
    """Fallback: derive universe from locally available OHLCV files (local SSOT)."""
    if not data_root.exists():
        return []
    symbols: list[str] = []
    for p in sorted(data_root.glob("*_daily.csv")):
        name = p.name
        if not name.endswith("_daily.csv"):
            continue
        sym = name[: -len("_daily.csv")].strip()
        if sym:
            symbols.append(sym)
    # de-dup
    seen: set[str] = set()
    uniq: list[str] = []
    for s in symbols:
        if s in seen:
            continue
        seen.add(s)
        uniq.append(s)
    return uniq


def _deterministic_sample_symbols(*, symbols: list[str], seed: int, max_count: int) -> list[str]:
    if max_count <= 0:
        return []
    if len(symbols) <= max_count:
        return list(symbols)
    rng = np.random.default_rng(int(seed))
    idx = rng.choice(len(symbols), size=int(max_count), replace=False)
    picked = [symbols[int(i)] for i in idx]
    return sorted(set(picked))


def _load_ohlcv_df(
    *,
    data_root: Path,
    symbol: str,
    window_days: int,
    as_of_date: str | None,
    min_rows_required: int,
) -> pd.DataFrame | None:
    path = data_root / f"{symbol}_daily.csv"
    if not path.exists():
        return None
    df = pd.read_csv(path)
    if "date" not in df.columns:
        return None
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"])
    df = df.sort_values("date").reset_index(drop=True)
    if as_of_date is not None:
        try:
            aod = pd.to_datetime(as_of_date)
            df = df[df["date"] <= aod]
        except Exception:
            pass
    if df.empty:
        return None
    # 默认按“日历天数”切片；若结果不足以支撑训练（指标 warmup/window_size），则自动扩窗到至少 min_rows_required 行，
    # 并由上游把 requested window_days / 实际行数写入 manifest（避免 silently 失败）。
    end = df["date"].max()
    start = end - pd.Timedelta(days=int(window_days))
    df_slice = df[df["date"] >= start].copy()
    if df_slice.empty:
        return None
    if len(df_slice) < int(min_rows_required) and len(df) >= int(min_rows_required):
        df_slice = df.tail(int(min_rows_required)).copy()
    df = df_slice
    df = df.set_index("date", drop=True)
    for col in ("open", "high", "low", "close", "volume"):
        if col not in df.columns:
            return None
    return df


class _MultiSymbolTradingEnv(gym.Env):
    """Episode-level symbol sampling wrapper around TradingEnv."""

    metadata = {"render_modes": ["human"]}

    def __init__(
        self,
        *,
        symbol_to_df: dict[str, pd.DataFrame],
        window_size: int,
        initial_balance: float,
        trader_id: str,
        seed: int,
        risk_params_override: dict[str, Any] | None = None,
        risk_manager: Any | None = None,
    ) -> None:
        super().__init__()
        if not symbol_to_df:
            raise ValueError("symbol_to_df is empty")
        self._symbols = sorted(symbol_to_df.keys())
        self._symbol_to_df = symbol_to_df
        self._window_size = int(window_size)
        self._initial_balance = float(initial_balance)
        self._trader_id = str(trader_id)
        self._rng = np.random.default_rng(int(seed))
        self._risk_params_override = dict(risk_params_override or {})
        self._episode_count = 0
        self._risk_manager = risk_manager

        from strategies.ai_traders.trader_stable import TradingEnv
        from strategies.risk.risk_manager import RiskManager
        self._risk_manager = self._risk_manager or RiskManager()

        sample_df = next(iter(symbol_to_df.values()))
        env = TradingEnv(
            data=sample_df,
            window_size=self._window_size,
            initial_balance=self._initial_balance,
            trader_id=self._trader_id,
            risk_manager=self._risk_manager,
            enable_fundamental=False,
            fundamental_analyzer=None,
        )
        env.risk_params.update(self._risk_params_override)
        self._env = env
        self.observation_space = env.observation_space
        self.action_space = env.action_space
        self._current_symbol = self._symbols[0]

    def reset(self, seed: int | None = None, options: dict[str, Any] | None = None):
        _ = options
        self._episode_count += 1
        if seed is not None:
            idx = int(np.random.default_rng(int(seed)).integers(0, len(self._symbols)))
        else:
            idx = int(self._rng.integers(0, len(self._symbols)))
        sym = self._symbols[idx]
        self._current_symbol = sym

        from strategies.ai_traders.trader_stable import TradingEnv

        df = self._symbol_to_df[sym]
        env = TradingEnv(
            data=df,
            window_size=self._window_size,
            initial_balance=self._initial_balance,
            trader_id=self._trader_id,
            risk_manager=self._risk_manager,
            enable_fundamental=False,
            fundamental_analyzer=None,
        )
        env.risk_params.update(self._risk_params_override)
        self._env = env
        obs, info = env.reset(seed=seed)
        info = dict(info or {})
        info["symbol"] = sym
        info["episode"] = int(self._episode_count)
        return obs, info

    def step(self, action):
        obs, reward, terminated, truncated, info = self._env.step(action)
        info = dict(info or {})
        info["symbol"] = self._current_symbol
        if bool(terminated) or bool(truncated):
            try:
                info["episode_metrics"] = dict(self._env.get_performance_metrics())
            except Exception:
                info["episode_metrics"] = {}
        return obs, reward, terminated, truncated, info


def _select_algo(trader_type: str) -> tuple[type[BaseAlgorithm], dict[str, Any]]:
    tt = _normalize_trader_type(trader_type)
    if tt == "opportunistic":
        return A2C, {"gamma": 0.99, "ent_coef": 0.02}
    if tt == "explorer":
        return PPO, {"gamma": 0.99, "ent_coef": 0.03}
    if tt == "trend":
        return PPO, {"gamma": 0.995, "ent_coef": 0.01}
    return PPO, {"gamma": 0.99, "ent_coef": 0.005}


def _detach_env(model: BaseAlgorithm) -> None:
    # Default artifact store uses pickle; detach env refs to avoid serializing large OHLCV payloads.
    try:
        if hasattr(model, "env"):
            model.env = None  # type: ignore[attr-defined]
    except Exception:
        pass
    try:
        if hasattr(model, "_vec_normalize_env"):
            model._vec_normalize_env = None  # type: ignore[attr-defined]
    except Exception:
        pass


@dataclass
class TraderRLTrainingRunManifest:
    run_id: str
    created_at_utc: str
    finished_at_utc: str | None
    status: str  # running | completed | failed
    trader_type: str
    as_of_date: str | None
    window_days: int
    seed: int
    git_commit: str | None
    trigger_source: str
    stages: dict[str, Any]
    selection: dict[str, Any]
    strategy_registry_snapshot: dict[str, Any]
    metrics: dict[str, Any]
    error: str | None
    metadata: dict[str, Any]


def run_scheduled_trader_rl_training_job(
    *,
    trader_type: str,
    window_days: int | None = None,
    trigger_source: str | None = None,
    extra_metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    meta = dict(extra_metadata or {})
    pm = get_path_manager()
    runtime_dir = Path(str(meta.get("runtime_dir") or pm.get_runtime_dir()))
    data_root = Path(str(meta.get("data_root") or (Path("trad_data") / "unified" / "raw" / "stock" / "daily")))

    tt = _normalize_trader_type(trader_type)
    window = int(window_days) if window_days is not None else _safe_int(meta.get("window_days"), 365)
    trigger = str(trigger_source or meta.get("trigger_source") or "manual")
    seed = _safe_int(meta.get("seed"), 42)
    as_of_date = str(meta.get("as_of_date") or date.today().isoformat())

    max_broad = _safe_int(meta.get("max_broad_symbols"), 200)
    max_fine = _safe_int(meta.get("max_fine_symbols"), 300)
    stage1_steps = _safe_int(meta.get("stage1_timesteps"), 50_000)
    stage2_steps = _safe_int(meta.get("stage2_timesteps"), 20_000)
    window_size = _safe_int(meta.get("window_size"), 30)
    # 最小所需行数：至少覆盖 ma60 + window_size。缺失时 fallback 会扩窗到该行数（见 _load_ohlcv_df）。
    min_rows_required = _safe_int(meta.get("min_rows_required"), max(int(window_size) + 2, 70))
    eval_episodes = _safe_int(meta.get("eval_episodes"), 6)
    initial_balance = _safe_float(meta.get("initial_balance"), 100000.0)
    device = str(meta.get("device") or "cpu")

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    pid = os.getpid()
    run_id = f"rl_{tt}_{ts}_{pid}"
    run_dir = runtime_dir / "training_runs" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    started_at = _utc_now_iso()
    git_commit = _git_head()

    strategy_snapshot: dict[str, Any] = {"active": [], "pending": []}
    try:
        from strategies.strategy_registry import StrategyStatus, get_registry

        reg = get_registry()
        active = reg.list_strategies(status=StrategyStatus.ACTIVE)
        pending = reg.list_strategies(status=StrategyStatus.PENDING)
        strategy_snapshot["active"] = [s.strategy_id for s in active]
        strategy_snapshot["pending"] = [s.strategy_id for s in pending]
        strategy_snapshot["registry_path"] = getattr(reg, "registry_path", None)
    except Exception as exc:  # pragma: no cover
        strategy_snapshot["error"] = str(exc)

    universe_symbols: list[str] = []
    universe_source = "unknown"
    if isinstance(meta.get("universe_symbols"), list):
        universe_symbols = [str(s).strip() for s in meta["universe_symbols"] if str(s).strip()]
        if universe_symbols:
            universe_source = "metadata.universe_symbols"
    if not universe_symbols:
        universe_symbols = _load_universe_symbols_from_local_daily_dir(data_root=data_root)
        if universe_symbols:
            universe_source = "local_daily_dir"
    if not universe_symbols:
        universe_symbols = _load_universe_symbols_from_stock_pool()
        if universe_symbols:
            universe_source = "stock_pool_manager"

    candidate_path = meta.get("candidate_snapshot_path")
    candidate_symbols_full = _load_candidate_pool(runtime_dir=runtime_dir, trader_type=tt, explicit_path=candidate_path)
    fine_fallback_reason: str | None = None

    def _pick_symbols_with_data(*, pool: list[str], max_loaded: int, seed0: int) -> tuple[list[str], dict[str, pd.DataFrame], dict[str, Any]]:
        ordered = [str(s).strip() for s in pool if str(s).strip()]
        if not ordered:
            return [], {}, {"pool_size": 0, "scanned": 0, "loaded": 0, "missing": 0, "invalid": 0, "too_short": 0}

        # Deterministic ordering: shuffle by seed, then scan until enough loaded.
        rng = np.random.default_rng(int(seed0))
        perm = list(rng.permutation(len(ordered)))
        picked: list[str] = []
        loaded: dict[str, pd.DataFrame] = {}
        missing = 0
        invalid = 0
        too_short = 0
        scanned = 0
        for i in perm:
            sym = ordered[int(i)]
            scanned += 1
            df = _load_ohlcv_df(
                data_root=data_root,
                symbol=sym,
                window_days=window,
                as_of_date=as_of_date,
                min_rows_required=min_rows_required,
            )
            if df is None:
                missing += 1
                continue
            if df.empty:
                invalid += 1
                continue
            if len(df) < int(min_rows_required):
                too_short += 1
                continue
            loaded[sym] = df
            picked.append(sym)
            if len(loaded) >= int(max_loaded):
                break
        stats = {
            "pool_size": int(len(ordered)),
            "scanned": int(scanned),
            "loaded": int(len(loaded)),
            "missing": int(missing),
            "invalid": int(invalid),
            "too_short": int(too_short),
            "max_loaded": int(max_loaded),
        }
        return picked, loaded, stats

    broad_symbols, broad_map, broad_stats = _pick_symbols_with_data(pool=universe_symbols, max_loaded=max_broad, seed0=seed)
    if not broad_map:
        raise RuntimeError("no_broad_ohlcv_loaded")

    if candidate_symbols_full:
        fine_symbols, fine_map, fine_stats = _pick_symbols_with_data(pool=candidate_symbols_full, max_loaded=max_fine, seed0=seed + 1)
    else:
        fine_symbols, fine_map, fine_stats = ([], {}, {"pool_size": 0, "scanned": 0, "loaded": 0})
        fine_fallback_reason = "candidate_pool_missing_or_empty"

    if not fine_map:
        fine_fallback_reason = fine_fallback_reason or "no_fine_ohlcv_loaded_fallback_to_broad"
        fine_symbols = list(broad_symbols)
        fine_map = dict(broad_map)
        fine_stats = dict(broad_stats)

    selection_fact = {
        "data_root": str(data_root.as_posix()),
        "universe_source": universe_source,
        "universe_symbol_count": int(len(universe_symbols)),
        "broad_symbol_count": int(len(broad_symbols)),
        "fine_symbol_count": int(len(fine_symbols)),
        "broad_symbols_hash": _hash_symbols(broad_symbols),
        "fine_symbols_hash": _hash_symbols(fine_symbols),
        "broad_data_stats": broad_stats,
        "fine_data_stats": fine_stats,
        "candidate_snapshot_path": str(Path(candidate_path).as_posix())
        if candidate_path
        else str((runtime_dir / "candidate_symbols_by_trader.json").as_posix()),
        "fine_fallback_reason": fine_fallback_reason,
        "sampling": {
            "seed": int(seed),
            "max_broad_symbols": int(max_broad),
            "max_fine_symbols": int(max_fine),
        },
    }

    manifest = TraderRLTrainingRunManifest(
        run_id=run_id,
        created_at_utc=started_at,
        finished_at_utc=None,
        status="running",
        trader_type=tt,
        as_of_date=as_of_date,
        window_days=int(window),
        seed=int(seed),
        git_commit=git_commit,
        trigger_source=trigger,
        stages={},
        selection=selection_fact,
        strategy_registry_snapshot=strategy_snapshot,
        metrics={},
        error=None,
        metadata=meta,
    )
    (run_dir / "manifest.json").write_text(
        json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    history_path = runtime_dir / "training_history.json"

    try:
        algo_cls, algo_cfg = _select_algo(tt)
        risk_params_override: dict[str, Any] = {"buy_step_ratio": 0.15}
        if tt == "stable":
            risk_params_override["buy_step_ratio"] = 0.10
        elif tt == "opportunistic":
            risk_params_override["buy_step_ratio"] = 0.20
        elif tt == "trend":
            risk_params_override["buy_step_ratio"] = 0.15
        elif tt == "explorer":
            risk_params_override["buy_step_ratio"] = 0.18

        env1 = _MultiSymbolTradingEnv(
            symbol_to_df=broad_map,
            window_size=window_size,
            initial_balance=initial_balance,
            trader_id=f"{tt}_rl_trainer",
            seed=seed,
            risk_params_override=risk_params_override,
        )
        model = algo_cls("MlpPolicy", env1, verbose=0, seed=seed, device=device, **algo_cfg)
        model.learn(total_timesteps=int(stage1_steps))

        env2 = _MultiSymbolTradingEnv(
            symbol_to_df=fine_map,
            window_size=window_size,
            initial_balance=initial_balance,
            trader_id=f"{tt}_rl_trainer",
            seed=seed + 7,
            risk_params_override=risk_params_override,
        )
        model.set_env(env2)
        model.learn(total_timesteps=int(stage2_steps), reset_num_timesteps=False)

        def _eval_once(seed0: int) -> dict[str, Any]:
            env_eval = _MultiSymbolTradingEnv(
                symbol_to_df=fine_map,
                window_size=window_size,
                initial_balance=initial_balance,
                trader_id=f"{tt}_rl_trainer",
                seed=seed0,
                risk_params_override=risk_params_override,
            )
            metrics_list: list[dict[str, Any]] = []
            for i in range(int(eval_episodes)):
                obs, _info = env_eval.reset(seed=seed0 + i)
                done = False
                while not done:
                    action, _ = model.predict(obs, deterministic=True)
                    obs, _reward, terminated, truncated, info = env_eval.step(action)
                    done = bool(terminated) or bool(truncated)
                    if done:
                        m = info.get("episode_metrics") if isinstance(info, dict) else None
                        if isinstance(m, dict):
                            metrics_list.append(dict(m))
            if not metrics_list:
                return {"episodes": int(eval_episodes), "collected": 0}

            def _mean(key: str) -> float | None:
                vals = []
                for m in metrics_list:
                    v = m.get(key)
                    if v is None:
                        continue
                    try:
                        vals.append(float(v))
                    except Exception:
                        continue
                return float(np.mean(vals)) if vals else None

            return {
                "episodes": int(eval_episodes),
                "collected": int(len(metrics_list)),
                "profitability_mean": _mean("profitability"),
                "max_drawdown_mean": _mean("max_drawdown"),
                "risk_adjusted_return_mean": _mean("risk_adjusted_return"),
                "win_rate_mean": _mean("win_rate"),
            }

        eval_metrics = _eval_once(seed + 99)

        store = ModelArtifactStore()
        model_key = f"trader_rl_{tt}_{as_of_date}_{run_id}"
        _detach_env(model)
        artifact_id = store.save_model(
            model_key=model_key,
            model_obj=model,
            metadata={
                "trainer": "trader_rl_runtime",
                "trader_type": tt,
                "run_id": run_id,
                "as_of_date": as_of_date,
                "window_days": int(window),
                "seed": int(seed),
                "stage": "broad_then_fine",
                "algo": algo_cls.__name__,
                "algo_cfg": dict(algo_cfg),
                "broad_stats": broad_stats,
                "fine_stats": fine_stats,
                "manifest_path": str((run_dir / "manifest.json").as_posix()),
            },
        )

        manifest.status = "completed"
        manifest.finished_at_utc = _utc_now_iso()
        manifest.stages = {
            "stage1": {"timesteps": int(stage1_steps), "broad_stats": broad_stats},
            "stage2": {"timesteps": int(stage2_steps), "fine_stats": fine_stats},
            "artifact": {"model_key": model_key, "artifact_id": str(artifact_id)},
        }
        manifest.metrics = {"eval": eval_metrics}
        (run_dir / "manifest.json").write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        hist_entry = {
            "timestamp": manifest.finished_at_utc,
            "status": "completed",
            "trainer": "trader_rl_runtime",
            "trader_type": tt,
            "window_days": int(window),
            "as_of_date": as_of_date,
            "run_id": run_id,
            "run_dir": str(run_dir.as_posix()),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "artifact_id": str(artifact_id),
            "metrics": {"eval": eval_metrics},
            "selection": selection_fact,
            "metadata": meta,
        }
        _append_history(history_path=history_path, entry=hist_entry)

        return {
            "success": True,
            "run_id": run_id,
            "trader_type": tt,
            "artifact_id": str(artifact_id),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "history_path": str(history_path.as_posix()),
            "metrics": {"eval": eval_metrics},
        }

    except Exception as exc:
        manifest.status = "failed"
        manifest.finished_at_utc = _utc_now_iso()
        manifest.error = str(exc)
        (run_dir / "manifest.json").write_text(
            json.dumps(asdict(manifest), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        hist_entry = {
            "timestamp": manifest.finished_at_utc,
            "status": "failed",
            "trainer": "trader_rl_runtime",
            "trader_type": tt,
            "window_days": int(window),
            "as_of_date": as_of_date,
            "run_id": run_id,
            "run_dir": str(run_dir.as_posix()),
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "error": str(exc),
            "selection": selection_fact,
            "metadata": meta,
        }
        try:
            _append_history(history_path=history_path, entry=hist_entry)
        except Exception:
            pass
        return {
            "success": False,
            "error": str(exc),
            "run_id": run_id,
            "trader_type": tt,
            "manifest_path": str((run_dir / "manifest.json").as_posix()),
            "history_path": str(history_path.as_posix()),
        }


__all__ = ["run_scheduled_trader_rl_training_job", "TraderRLTrainingRunManifest"]
