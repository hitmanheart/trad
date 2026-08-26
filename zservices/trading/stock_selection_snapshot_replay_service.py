"""
文件路径：zservices/trading/stock_selection_snapshot_replay_service.py
文件名：stock_selection_snapshot_replay_service.py
文件职责：
- 使用本地历史数据按交易日重放正式选股快照。
- 校验快照的时间对齐、股票池来源和正式 top-k 契约。

设计约束（防脑裂/语义优先）：
- 全程本地离线：禁止隐式下载；
- 只写调用方显式传入的 snapshot 目录，不写正式计划、账户或模型产物。
- 复用正式 selector、股票池和候选生成契约，不实现第二套选股算法。
"""

from __future__ import annotations

import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, SupportsFloat, SupportsIndex, cast

from share.contracts.model_version_contracts import STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK
from share.utils.runtime_parse_utils import _TRADER_CANONICAL
from zinfra.logging import get_logger
from zservices.trading.selector_score_return_blend_service import (
    SCORE_RETURN_BLEND_VERSION,
    apply_score_return_blend_to_by_trader,
)
from zservices.trading.trading_plan_generation_shared import (
    resolve_workflow_visible_formal_team_plan_path,
)

if TYPE_CHECKING:
    from pandas import DataFrame

    from share.contracts.symbol_service_contracts import IUnifiedSymbolService
    from trad_data.stock_pool_factory import StockPoolManagerFactoryLike

logger = get_logger(__name__)

JsonDict = dict[str, object]
JsonList = list[object]


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


class _MarketDataManager(Protocol):
    def load_equity_market_data(self, *, as_of_date: str, universe: list[str]) -> object: ...


class _InitializableSymbolService(Protocol):
    is_initialized: bool

    def initialize(self) -> None: ...


class _HistoricalStockPoolManager(Protocol):
    is_initialized: bool

    def initialize(self) -> None: ...

    def build_stock_pool(self, *, as_of_date: str | None = None) -> DataFrame: ...

    def _get_unified_stock_daily_dir(self) -> Path: ...

    def _list_snapshot_files(
        self,
        *,
        directory: Path,
        suffix: str,
        end_yyyymmdd: str,
    ) -> list[Path]: ...

    def _compute_local_market_features(
        self,
        *,
        symbols: list[str],
        as_of_yyyymmdd: str,
    ) -> DataFrame: ...


RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _to_int(value: object, default: int = 0) -> int:
    if not isinstance(value, (str, int, float)):
        return int(default)
    try:
        return int(value)
    except (TypeError, ValueError, OverflowError):
        return int(default)


def _count_existing_paths(root: Path, pattern: str) -> int:
    try:
        return int(sum(1 for _ in root.glob(pattern)))
    except (OSError, ValueError):
        return 0


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _json_dumps_stable(payload: JsonDict) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _fingerprint_payload(payload: JsonDict) -> str:
    raw = _json_dumps_stable(payload).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _write_stage_progress(
    path: Path,
    *,
    stage: str,
    result: JsonDict,
    stage_input_fingerprint: str | None = None,
    artifact_summary: JsonDict | None = None,
) -> None:
    payload: JsonDict = {
        "stage": str(stage),
        "result": dict(result or {}),
        "generated_at": utc_now_iso(),
    }
    if stage_input_fingerprint:
        payload["stage_input_fingerprint"] = str(stage_input_fingerprint)
    if isinstance(artifact_summary, dict) and artifact_summary:
        payload["artifact_summary"] = dict(artifact_summary)
    _safe_write_json(path, payload)


def _load_stage_progress(path: Path) -> JsonDict | None:
    payload = _load_json(path)
    return payload if isinstance(payload, dict) else None


def _iter_workflow_visible_formal_plan_paths(
    root: Path,
    *,
    min_as_of_date: str | None = None,
) -> list[Path]:
    if not root.exists() or not root.is_dir():
        return []
    out: list[Path] = []
    min_day = str(min_as_of_date or "").strip()
    for day_dir in sorted((p for p in root.iterdir() if p.is_dir()), key=lambda p: p.name):
        day = str(day_dir.name or "").strip()
        if len(day) != 10:
            continue
        try:
            date.fromisoformat(day)
        except ValueError:
            continue
        if min_day and day < min_day:
            continue
        resolved = resolve_workflow_visible_formal_team_plan_path(day_dir)
        if resolved is not None:
            out.append(resolved)
    return out


def _is_stage_progress_reusable(
    path: Path,
    *,
    stage: str,
    stage_input_fingerprint: str,
) -> JsonDict | None:
    payload = _load_stage_progress(path)
    if not isinstance(payload, dict):
        return None
    if str(payload.get("stage") or "") != str(stage):
        return None
    if str(payload.get("stage_input_fingerprint") or "") != str(stage_input_fingerprint):
        return None
    return payload


def _parse_ymd(s: str) -> date:
    return date.fromisoformat(str(s)[:10])


def _ymd(d: date) -> str:
    return d.isoformat()


def _load_json(path: Path) -> JsonDict | None:
    try:
        if not path.exists():
            return None
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _dict_or_empty(value: object) -> JsonDict:
    return dict(value) if isinstance(value, dict) else {}


def _list_or_empty(value: object) -> JsonList:
    return list(value) if isinstance(value, list) else []


def _coerce_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        if isinstance(value, str | bytes | bytearray):
            return float(value)
        if isinstance(value, SupportsFloat):
            return float(value.__float__())
        if isinstance(value, SupportsIndex):
            return float(value.__index__())
    except (TypeError, ValueError, OverflowError):
        return None
    return None


def _load_current_formal_account_epoch_reset_at() -> str | None:
    payload = _load_json(Path("runtime_data") / "accounting" / "account_epoch.json")
    if not isinstance(payload, dict):
        return None
    reset_at = str(payload.get("reset_at") or "").strip()
    return reset_at[:10] if len(reset_at) >= 10 else None


@dataclass
class _SelectionRunnerContext:
    """仅为 Team Gate sandbox 回放复用重对象，避免长窗阶段重复初始化。"""

    universe: list[str]
    data_manager: _MarketDataManager
    stock_pool: DataFrame | None
    stock_pool_manager: _HistoricalStockPoolManager | None
    stock_pool_by_as_of: dict[str, DataFrame]
    stock_pool_source_by_as_of: dict[str, str]
    selector_cache: JsonDict
    selector_config: JsonDict
    selector_version_id: str
    candidate_generation_config_override: JsonDict | None
    lgbm_ranker_runtime_adapters: object | None


def _selector_lineage_from_context(runner_ctx: _SelectionRunnerContext) -> JsonDict:
    """Expose the selector identity already loaded by the formal registry."""
    config = dict(getattr(runner_ctx, "selector_config", {}) or {})
    registry_metadata: JsonDict = {}
    current_registry = _load_json(Path("runtime_data") / "stock_selector_registry__global.json")
    if isinstance(current_registry, dict):
        registry_metadata = _dict_or_empty(
            _dict_or_empty(current_registry.get("current")).get("metadata")
        )

    config_key_aliases = {
        "feature_set_version": "lgbm_ranker_feature_set_version",
        "feature_set_version_by_trader": "lgbm_ranker_feature_set_version_by_trader",
        "price_adjustment_semantics_by_trader": "lgbm_ranker_price_adjustment_semantics_by_trader",
        "price_input_identity_by_trader": "lgbm_ranker_price_input_identity_by_trader",
    }

    def _first_value(key: str) -> object:
        for source in (config, registry_metadata):
            for candidate_key in (key, config_key_aliases.get(key, "")):
                if not candidate_key:
                    continue
                value = source.get(candidate_key)
                if value not in (None, "", {}, []):
                    return value
        return None

    feature_set_by_trader = _dict_or_empty(_first_value("feature_set_version_by_trader"))
    price_semantics_by_trader = _dict_or_empty(
        _first_value("price_adjustment_semantics_by_trader")
    )
    price_identity_by_trader = _dict_or_empty(_first_value("price_input_identity_by_trader"))
    feature_scope_by_trader = _dict_or_empty(_first_value("feature_scope_by_trader"))
    return {
        "feature_set_version": str(_first_value("feature_set_version") or ""),
        "feature_set_version_by_trader": dict(feature_set_by_trader),
        "price_adjustment_semantics_by_trader": dict(price_semantics_by_trader),
        "price_input_identity_by_trader": dict(price_identity_by_trader),
        "feature_scope_by_trader": dict(feature_scope_by_trader),
        "stock_selector_manifest_path": str(_first_value("manifest_path") or ""),
    }


def _symbols_from_stock_pool(stock_pool: object | None) -> list[str]:
    """Extract ordered symbols from the canonical stock pool object."""
    raw: JsonList = []
    if stock_pool is None:
        return []

    if hasattr(stock_pool, "columns"):
        try:
            cols = {str(c) for c in list(getattr(stock_pool, "columns", []))}
            for col in ("ts_code", "symbol"):
                if col in cols:
                    column_getter = getattr(stock_pool, "__getitem__", None)
                    column = column_getter(col) if callable(column_getter) else None
                    tolist = getattr(column, "tolist", None)
                    raw = list(tolist()) if callable(tolist) else []
                    break
        except (TypeError, ValueError, AttributeError, KeyError):
            raw = []
    elif isinstance(stock_pool, dict):
        raw = list(stock_pool.keys())
    elif isinstance(stock_pool, list):
        raw = list(stock_pool)

    out: list[str] = []
    seen: set[str] = set()
    for item in raw:
        value: object = item
        if isinstance(item, dict):
            value = item.get("ts_code") or item.get("symbol") or item.get("code")
        sym = str(value or "").strip()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        out.append(sym)
    return out


def _get_stock_pool_factory(
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
) -> StockPoolManagerFactoryLike:
    from trad_data.stock_pool_factory import resolve_stock_pool_manager_factory

    return resolve_stock_pool_manager_factory(stock_pool_factory)


def _build_selection_runner_context(
    *,
    trace_id: str,
    symbol_service_provider: Callable[[], IUnifiedSymbolService],
    stock_pool_factory: StockPoolManagerFactoryLike | None = None,
    selector_config_override: Mapping[str, object] | None = None,
    selector_version_id_override: str | None = None,
    candidate_generation_config_override: Mapping[str, object] | None = None,
    style_fit_shadow_metadata_override: Mapping[str, object] | None = None,
    style_fit_formal_blend_weight_override: float | None = None,
) -> _SelectionRunnerContext:
    from config import get_config_value
    from share.contracts.symbol_service_contracts import SymbolServiceConfig, SymbolSource
    from zinfra.persistence.unified_data_manager_factory import resolve_unified_data_manager_factory

    symbol_service = symbol_service_provider()
    initializable_symbol_service = cast(_InitializableSymbolService, symbol_service)
    if not initializable_symbol_service.is_initialized:
        initializable_symbol_service.initialize()
    cfg = SymbolServiceConfig(
        source=SymbolSource.STOCK_POOL_MANAGER,
        filter_st_stocks=True,
        config_manager=None,
    )
    res = symbol_service.get_stock_symbols(cfg)
    universe = [str(x) for x in list(res.symbols or []) if str(x).strip()]

    dm_factory = resolve_unified_data_manager_factory()
    data_manager = dm_factory.get_instance(source="local")

    stock_pool = None
    stock_pool_manager: _HistoricalStockPoolManager | None = None
    try:
        factory = _get_stock_pool_factory(stock_pool_factory)
        spm = factory.get_stock_pool_manager(config_manager=None)
        stock_pool_manager = cast(_HistoricalStockPoolManager, spm)
        if not spm.is_initialized:
            spm.initialize()
        if not universe:
            # Normal replay obtains its universe from the symbol SSOT. Only the
            # compatibility fallback needs a current pool before a date is known.
            stock_pool = spm.build_stock_pool()
            universe = _symbols_from_stock_pool(stock_pool)
    except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        logger.warning("Team Gate stock pool 初始化失败，回退到 SSOT universe 截断: %s [trace_id=%s]", exc, trace_id)

    selector_config = get_config_value("stock_selector", {})
    if not isinstance(selector_config, dict):
        selector_config = {}
    selector_version_id = str(selector_version_id_override or "").strip()
    if isinstance(selector_config_override, Mapping) and selector_config_override:
        selector_config = dict(selector_config_override)
    else:
        try:
            from zservices.trading.stock_selector_config_registry import load_effective_stock_selector_config

            selector_config, resolved_version_id = load_effective_stock_selector_config(
                selector_config,
                env_tag="global",
            )
            selector_version_id = str(resolved_version_id or "")
        except (ImportError, RuntimeError, TypeError, ValueError, AttributeError) as exc:
            logger.warning(
                "Team Gate replay 加载 StockSelector 配置版本失败，将继续使用基础配置: %s [trace_id=%s]",
                exc,
                trace_id,
            )

    lgbm_ranker_runtime_adapters: object | None = None
    if (
        isinstance(style_fit_shadow_metadata_override, Mapping)
        or style_fit_formal_blend_weight_override is not None
    ):
        from zservices.trading.lgbm_ranker_runtime_adapters import (
            create_zservices_lgbm_ranker_runtime_adapters,
        )

        lgbm_ranker_runtime_adapters = create_zservices_lgbm_ranker_runtime_adapters(
            style_fit_shadow_metadata_override=style_fit_shadow_metadata_override,
            style_fit_formal_blend_weight_override=style_fit_formal_blend_weight_override,
        )

    return _SelectionRunnerContext(
        universe=universe,
        data_manager=data_manager,
        stock_pool=stock_pool,
        stock_pool_manager=stock_pool_manager,
        stock_pool_by_as_of={},
        stock_pool_source_by_as_of={},
        selector_cache={},
        selector_config=dict(selector_config),
        selector_version_id=str(selector_version_id),
        candidate_generation_config_override=(
            dict(candidate_generation_config_override)
            if isinstance(candidate_generation_config_override, Mapping) and candidate_generation_config_override
            else None
        ),
        lgbm_ranker_runtime_adapters=lgbm_ranker_runtime_adapters,
    )


def _resolve_stock_pool_for_as_of(
    *,
    runner_ctx: _SelectionRunnerContext,
    as_of_date: str,
) -> DataFrame | None:
    """Build one point-in-time Layer-1 pool per replay day, then reuse it per seat."""
    key = str(as_of_date)
    cached = runner_ctx.stock_pool_by_as_of.get(key)
    if cached is not None:
        return cached
    build_pool = getattr(runner_ctx.stock_pool_manager, "build_stock_pool", None)
    if not callable(build_pool):
        return None
    stock_pool = cast("DataFrame", build_pool(as_of_date=key))
    runner_ctx.stock_pool_by_as_of[key] = stock_pool
    source_by_as_of = getattr(runner_ctx, "stock_pool_source_by_as_of", None)
    if isinstance(source_by_as_of, dict):
        source_by_as_of[key] = "stock_pool_manager.build_stock_pool(as_of_date)"
    return stock_pool


def _build_historical_replay_stock_pool(
    *,
    runner_ctx: _SelectionRunnerContext,
    as_of_date: str,
) -> tuple[DataFrame | None, JsonDict]:
    """Rebuild a missing historical Layer-1 pool from date-aligned raw facts only."""
    try:
        import pandas as pd

        from zservices.training.stock_selection_lgbm_ranker_ssot_dataset_service import (
            SSOTRankerDatasetConfig,
            _build_historical_stock_pool_evaluator,
        )
    except ImportError as exc:  # pragma: no cover
        return None, {"status": "rejected", "reason": f"historical_pool_import_error:{exc}"}

    manager = runner_ctx.stock_pool_manager
    yyyymmdd = str(as_of_date).replace("-", "")[:8]
    if manager is None or len(yyyymmdd) != 8:
        return None, {"status": "rejected", "reason": "historical_pool_context_unavailable"}
    try:
        daily_dir = manager._get_unified_stock_daily_dir()
        paths = manager._list_snapshot_files(
            directory=daily_dir,
            suffix="stock_daily",
            end_yyyymmdd=yyyymmdd,
        )
        current = next((path for path in reversed(paths) if path.name[:8] == yyyymmdd), None)
        if current is None:
            return None, {"status": "rejected", "reason": "historical_pool_daily_snapshot_missing"}
        evaluator, readiness = _build_historical_stock_pool_evaluator(
            cfg=SSOTRankerDatasetConfig(
                end_yyyymmdd=yyyymmdd,
                universe_policy_id="historical_stock_pool_v1",
            ),
            daily_paths_before_window=[path for path in paths if path.name < current.name],
            daily_paths_in_window=[current],
        )
        if evaluator is None:
            return None, {"status": "rejected", "reason": str(readiness.get("reason") or "historical_pool_not_ready")}
        day_frame = pd.read_csv(current, usecols=["symbol", "amount", "close"])
        eligible_symbols, membership = evaluator.eligible_symbols(
            df_day=day_frame,
            as_of_yyyymmdd=yyyymmdd,
        )
        if not eligible_symbols:
            return None, {"status": "rejected", "reason": "historical_pool_empty", "membership": membership}
        features = manager._compute_local_market_features(
            symbols=sorted(eligible_symbols),
            as_of_yyyymmdd=yyyymmdd,
        )
        if features is None or features.empty or "symbol" not in features.columns:
            return None, {"status": "rejected", "reason": "historical_pool_features_unavailable", "membership": membership}
        pool = features[features["symbol"].astype(str).isin(eligible_symbols)].copy()
        if pool.empty:
            return None, {"status": "rejected", "reason": "historical_pool_features_empty", "membership": membership}
        stock_behavior_diag: JsonDict = {"status": "not_available"}
        try:
            from zservices.data.stock_behavior_runtime import (
                STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS,
                load_stock_behavior_daily_frame,
            )

            behavior_frame, stock_behavior_diag = load_stock_behavior_daily_frame(trade_date=yyyymmdd)
            if isinstance(behavior_frame, pd.DataFrame) and not behavior_frame.empty and "symbol" in behavior_frame.columns:
                behavior = behavior_frame.copy()
                behavior["symbol"] = behavior["symbol"].astype(str)
                missing_columns = [
                    column
                    for column in STOCK_BEHAVIOR_EXTENDED_FEATURE_COLUMNS
                    if column not in pool.columns and column in behavior.columns
                ]
                keep_cols = [
                    column
                    for column in ("symbol", *missing_columns)
                    if column in behavior.columns
                ]
                if len(keep_cols) > 1:
                    pool = pool.merge(behavior.loc[:, keep_cols], on="symbol", how="left")
        except (ImportError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
            stock_behavior_diag = {
                "status": "unavailable",
                "reason": f"{type(exc).__name__}:{exc}",
            }
        return pool, {
            "status": "ok",
            "source": "historical_stock_pool_v1_replay_adapter",
            "policy_version": "historical_stock_pool_v1",
            "membership": membership,
            "readiness": readiness,
            "stock_behavior": stock_behavior_diag,
        }
    except (RuntimeError, OSError, TypeError, ValueError, KeyError, AttributeError) as exc:
        return None, {"status": "rejected", "reason": f"historical_pool_build_error:{type(exc).__name__}"}


def _try_get_local_stock_daily_max_date_yyyymmdd() -> str | None:
    """优先读本地 preflight 事实；缺失时再扫描本地 raw 日线。"""
    p = Path("runtime_data") / "local_market_data_preflight_last.json"
    if p.exists():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                mx = raw.get("max_date_global")
                if isinstance(mx, str) and len(mx) >= 8 and mx[:8].isdigit():
                    return mx[:8]
        except (OSError, json.JSONDecodeError):
            pass

    try:
        from config.path_manager import PathManager

        pm = PathManager()
        raw_root = pm.get_data_dir("raw")
        daily_dir = Path(raw_root) / "stock" / "stock_daily" / "daily"
        if not daily_dir.exists():
            return None
        snaps = sorted([p for p in daily_dir.glob("*_stock_daily.csv") if p.name[:8].isdigit()], key=lambda x: x.name)
        if not snaps:
            return None
        return snaps[-1].name[:8]
    except (ImportError, OSError, TypeError, ValueError):
        return None


def _apply_execution_history_gate_to_ranked_symbols(
    *,
    ranked_symbols: list[str],
    ranked_scores: list[float],
    top_k: int,
    as_of_date: str,
    calendar_lookback_days: int,
) -> tuple[list[str], list[float], JsonDict]:
    """Mirror the formal scheduler's bounded facts-only history gate."""
    from zservices.preflight.local_data_coverage_service import (
        classify_symbols_by_local_stock_daily_history_window,
    )

    fill_target = int(top_k)
    fill_multiplier = 3
    fill_max_scan = 1200
    fill_scanned = min(len(ranked_symbols), max(fill_target, fill_target * fill_multiplier))
    fill_iterations = 0
    selected: list[str] = []
    scores: list[float] = []
    selected_diag: JsonDict = {}
    excluded_selected: set[str] = set()

    while True:
        fill_iterations += 1
        candidate_symbols = [str(s) for s in ranked_symbols[:fill_scanned] if str(s)]
        candidate_scores = ranked_scores[: len(candidate_symbols)] if ranked_scores else []
        selected_diag = _dict_or_empty(
            classify_symbols_by_local_stock_daily_history_window(
                symbols=candidate_symbols,
                window_end=str(as_of_date),
                calendar_lookback_days=int(calendar_lookback_days),
            )
        )
        excluded_selected = {
            str(x)
            for x in list(selected_diag.get("excluded_symbols") or [])
            if str(x)
        }
        kept_symbols: list[str] = []
        kept_scores: list[float] = []
        for i, symbol in enumerate(candidate_symbols):
            if symbol in excluded_selected:
                continue
            kept_symbols.append(symbol)
            if i < len(candidate_scores):
                kept_scores.append(float(candidate_scores[i]))
        if fill_target <= 0:
            break
        if len(kept_symbols) >= fill_target:
            selected = kept_symbols[:fill_target]
            scores = kept_scores[:fill_target]
            break
        cap = min(len(ranked_symbols), fill_max_scan)
        if fill_scanned >= cap:
            selected = kept_symbols
            scores = kept_scores
            break
        fill_scanned = min(cap, max(fill_scanned * 2, fill_target))

    gate_diag: JsonDict = {
        "enabled": True,
        "calendar_lookback_days": int(calendar_lookback_days),
        "fill_target_top_k": int(fill_target),
        "fill_multiplier": int(fill_multiplier),
        "fill_scanned": int(fill_scanned),
        "fill_max_scan": int(fill_max_scan),
        "fill_iterations": int(fill_iterations),
        "fill_status": "full" if fill_target > 0 and len(selected) >= fill_target else "shortfall",
        "selected": selected_diag,
        "selected_excluded_short_history": int(
            sum(1 for symbol in ranked_symbols[:fill_target] if str(symbol) in excluded_selected)
        ),
    }
    return selected, scores, gate_diag


def _run_sl_selection(
    *,
    as_of_date: str,
    trader_type: str,
    trace_id: str,
    runner_ctx: _SelectionRunnerContext | None = None,
    symbol_service_provider: Callable[[], IUnifiedSymbolService] | None = None,
    max_candidates_by_trader: Mapping[str, object] | None = None,
) -> JsonDict:
    """复用正式 SL 选股链生成可回放快照，避免 Team Gate 继续依赖退役 MOE service。"""
    try:
        from share.contracts.candidate_generation_contracts import CandidateGenerationRequest
        from strategies.stock_selector import create_stock_selector
        from zservices.trading.candidate_generation_config.index_service import (
            load_effective_candidate_generation_config,
        )
        from zservices.trading.candidate_generation_service import generate_candidates_by_trader
        from zservices.trading.stock_selection_service import (
            build_stock_selection_request,
            coerce_market_snapshot_df,
            filter_universe_tradable_as_of_snapshot,
            run_stock_selection,
        )
    except ImportError as exc:  # pragma: no cover
        return {"success": False, "error": f"import_error:{exc}", "selected_symbols": []}

    if runner_ctx is None:
        if symbol_service_provider is None:
            return {"success": False, "error": "symbol_service_provider_required", "selected_symbols": []}
        ctx = _build_selection_runner_context(
            trace_id=str(trace_id),
            symbol_service_provider=symbol_service_provider,
        )
    else:
        ctx = runner_ctx
    candidate_universe: list[str] = []
    stock_pool_source = "stock_pool_manager.build_stock_pool(as_of_date)"
    try:
        stock_pool = _resolve_stock_pool_for_as_of(
            runner_ctx=ctx,
            as_of_date=str(as_of_date),
        )
        if stock_pool is None or bool(getattr(stock_pool, "empty", False)):
            stock_pool, historical_pool_diag = _build_historical_replay_stock_pool(
                runner_ctx=ctx,
                as_of_date=str(as_of_date),
            )
            if str(historical_pool_diag.get("status") or "") != "ok":
                return {
                    "success": False,
                    "error": str(historical_pool_diag.get("reason") or "historical_pool_unavailable"),
                    "selected_symbols": [],
                }
            if stock_pool is None:
                return {
                    "success": False,
                    "error": "historical_pool_missing_after_ok",
                    "selected_symbols": [],
                }
            stock_pool_source = str(historical_pool_diag.get("source") or stock_pool_source)
            ctx.stock_pool_by_as_of[str(as_of_date)] = stock_pool
            source_by_as_of = getattr(ctx, "stock_pool_source_by_as_of", None)
            if isinstance(source_by_as_of, dict):
                source_by_as_of[str(as_of_date)] = stock_pool_source
        else:
            source_by_as_of = getattr(ctx, "stock_pool_source_by_as_of", {})
            if isinstance(source_by_as_of, dict):
                stock_pool_source = str(source_by_as_of.get(str(as_of_date)) or stock_pool_source)
        if stock_pool is None:
            return {
                "success": False,
                "error": "stock_pool_as_of_build_unavailable",
                "selected_symbols": [],
            }
        point_in_time_universe = _symbols_from_stock_pool(stock_pool)
        if not point_in_time_universe:
            return {
                "success": False,
                "error": "stock_pool_as_of_universe_empty",
                "selected_symbols": [],
            }
        candidate_limit = 200
        if isinstance(max_candidates_by_trader, Mapping) and str(trader_type) in max_candidates_by_trader:
            raw_candidate_limit = max_candidates_by_trader[str(trader_type)]
            if isinstance(raw_candidate_limit, bool) or not isinstance(raw_candidate_limit, (str, int, float)):
                raise ValueError(f"invalid_replay_candidate_limit:{trader_type}")
            try:
                candidate_limit = int(raw_candidate_limit)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"invalid_replay_candidate_limit:{trader_type}") from exc
            if candidate_limit <= 0 or candidate_limit > 1200:
                raise ValueError(f"invalid_replay_candidate_limit:{trader_type}")
        req_cg = CandidateGenerationRequest(
            as_of_date=str(as_of_date),
            universe_symbols=point_in_time_universe,
            trader_types=[str(trader_type)],
            max_candidates_by_trader={str(trader_type): int(candidate_limit)},
            market_env=None,
            trace_id=str(trace_id),
        )
        candidate_config_override = getattr(ctx, "candidate_generation_config_override", None)
        if isinstance(candidate_config_override, Mapping) and candidate_config_override:
            candidate_config = dict(candidate_config_override)
        else:
            candidate_config, candidate_config_version_id = load_effective_candidate_generation_config(
                {},
                env_tag="global",
            )
            if candidate_config_version_id:
                candidate_config = dict(candidate_config)
                candidate_config["config_version_id"] = str(candidate_config_version_id)
        cg_res = generate_candidates_by_trader(req_cg, stock_pool=stock_pool, config=candidate_config)
        candidate_generation_diagnostics = (
            dict(cg_res.diagnostics) if cg_res is not None and isinstance(cg_res.diagnostics, dict) else {}
        )
        by_tt = cg_res.candidate_symbols_by_trader if cg_res is not None else None
        if isinstance(by_tt, dict):
            cand = by_tt.get(str(trader_type)) or by_tt.get(str(trader_type).lower())
            if isinstance(cand, list):
                candidate_universe = [str(x) for x in cand if str(x).strip()]
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        return {
            "success": False,
            "error": f"candidate_generation_failed:{exc}",
            "selected_symbols": [],
        }

    if not candidate_universe:
        return {
            "success": False,
            "error": "candidate_generation_empty_as_of_pool",
            "selected_symbols": [],
        }

    try:
        market_data = ctx.data_manager.load_equity_market_data(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
        )
    except (RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:
        return {"success": False, "error": f"load_market_data_failed:{exc}", "selected_symbols": []}

    candidate_universe_raw = [str(x) for x in list(candidate_universe or []) if str(x).strip()]
    raw_universe_size = int(len(candidate_universe))
    universe_exclusions: JsonDict | None = None

    try:
        snap = coerce_market_snapshot_df(market_data)
        from share.utils.tradability_snapshot_loaders import load_stk_limit_snapshot, load_suspend_snapshot

        yyyymmdd = str(as_of_date).replace("-", "")
        kept, excl_diag = filter_universe_tradable_as_of_snapshot(
            as_of_date=str(as_of_date),
            universe=list(candidate_universe),
            market_snapshot=snap,
            stk_limit=load_stk_limit_snapshot(yyyymmdd),
            suspended=load_suspend_snapshot(yyyymmdd),
            side="buy",
            price_field="open",
        )
        candidate_universe = list(kept)
        universe_exclusions = dict(excl_diag)
    except (ImportError, RuntimeError, OSError, TypeError, ValueError, AttributeError) as exc:  # pragma: no cover
        universe_exclusions = {
            "status": "error",
            "as_of_date": str(as_of_date),
            "reason": f"tradability_filter_error:{exc}",
            "facts_only": True,
            "source": "zservices.trading.stock_selection_snapshot_replay_service",
        }

    candidate_universe_tradable = [str(x) for x in list(candidate_universe or []) if str(x).strip()]

    execution_history_gate_enabled = True
    execution_history_gate_days = 180
    execution_history_gate_diag_universe: JsonDict = {}
    excluded_short_history_universe = 0
    if execution_history_gate_enabled and candidate_universe and len(candidate_universe) <= 1200:
        from zservices.preflight.local_data_coverage_service import (
            classify_symbols_by_local_stock_daily_history_window,
        )

        execution_history_gate_diag_universe = _dict_or_empty(
            classify_symbols_by_local_stock_daily_history_window(
                symbols=[str(s) for s in candidate_universe if str(s)],
                window_end=str(as_of_date),
                calendar_lookback_days=execution_history_gate_days,
            )
        )
        excluded = {
            str(x)
            for x in list(execution_history_gate_diag_universe.get("excluded_symbols") or [])
            if str(x)
        }
        if excluded:
            before = len(candidate_universe)
            candidate_universe = [s for s in candidate_universe if str(s) not in excluded]
            excluded_short_history_universe = before - len(candidate_universe)

    selector = ctx.selector_cache.get("sl")
    if selector is None:
        selector_cfg = dict(getattr(ctx, "selector_config", {}) or {})
        selector = create_stock_selector(
            selector_cfg,
            data_manager=ctx.data_manager,
            lgbm_ranker_runtime_adapters=getattr(
                ctx,
                "lgbm_ranker_runtime_adapters",
                None,
            ),
        )
        ctx.selector_cache["sl"] = selector

    req = build_stock_selection_request(
        trader_type=str(trader_type),
        as_of_date=str(as_of_date),
        risk_profile="neutral",
        universe=list(candidate_universe),
        trace_id=str(trace_id),
    )
    try:
        res = run_stock_selection(selector, req, market_data)
    except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
        return {"success": False, "error": f"run_stock_selection_failed:{exc}", "selected_symbols": []}

    full_syms = list(res.selected_symbols or [])
    full_scores = list(res.scores or [])
    requested_topk = int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK)
    ranked_scores: list[float] = []
    if full_scores and len(full_scores) == len(full_syms):
        try:
            ranked_scores = [float(x) for x in full_scores]
        except (TypeError, ValueError, OverflowError):
            ranked_scores = []

    selected, scores, execution_history_gate = _apply_execution_history_gate_to_ranked_symbols(
        ranked_symbols=full_syms,
        ranked_scores=ranked_scores,
        top_k=requested_topk,
        as_of_date=str(as_of_date),
        calendar_lookback_days=execution_history_gate_days,
    )
    effective_topk = len(selected)

    diagnostics = dict(res.diagnostics or {})
    diagnostics.setdefault(
        "topk_policy",
        {
            "source": "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK",
            "topk": requested_topk,
            "effective_topk": effective_topk,
            "selected_full": int(len(full_syms)),
        },
    )
    diagnostics["candidate_generation"] = candidate_generation_diagnostics
    execution_history_gate["universe"] = execution_history_gate_diag_universe or None
    execution_history_gate["universe_excluded_short_history"] = int(
        excluded_short_history_universe
    )
    diagnostics["execution_history_gate"] = execution_history_gate

    return {
        "success": True,
        "as_of_date": str(as_of_date),
        "trader_type": str(trader_type),
        "mode": "sl",
        "candidate_pool_source": stock_pool_source,
        "candidate_universe_source": "stock_pool_as_of_symbols",
        "candidate_limit_requested": int(candidate_limit),
        "universe_size_raw": int(raw_universe_size),
        "universe_excluded_not_tradable": int(max(0, raw_universe_size - len(candidate_universe_tradable))),
        "universe_excluded_short_history": int(excluded_short_history_universe),
        "universe_exclusions": dict(universe_exclusions or {}),
        "candidate_universe": list(candidate_universe_raw),
        "candidate_universe_tradable": list(candidate_universe_tradable),
        "selected_symbols": list(selected),
        "scores": list(scores),
        "used_moe": bool(getattr(res, "used_moe", False)),
        "trace_id": str(trace_id),
        "diagnostics": diagnostics,
    }


def _resolve_local_stock_daily_end_date() -> str:
    """Prefer local max_date from existing preflight SSOT; fallback to scanning raw daily snapshots."""
    mx = _try_get_local_stock_daily_max_date_yyyymmdd()
    if not mx or len(mx) < 8:
        raise RuntimeError("cannot_resolve_local_stock_daily_max_date")
    return f"{mx[:4]}-{mx[4:6]}-{mx[6:8]}"


def _ensure_trading_days(*, start_date: str, end_date: str) -> list[str]:
    from zinfra.utils.offline_mode import enforce_offline_env
    from zservices.preflight.data_readiness_service import ensure_trading_calendar_ready

    with enforce_offline_env(reason="stock_selection_snapshot_replay_calendar", enabled=True):
        days = ensure_trading_calendar_ready(
            start_date=str(start_date),
            end_date=str(end_date),
            context={"tool": "stock_selection_snapshot_replay"},
        )
    out = [str(d) for d in (days or []) if isinstance(d, str) and str(d)]
    if not out:
        raise RuntimeError("trading_calendar_empty")
    return out


def _replay_stock_selection_history_for_days(
    *,
    trading_days: list[str],
    trader_types: list[str],
    snapshot_out_dir: Path,
    overwrite: bool,
    progress_path: Path | None,
    symbol_service_provider: Callable[[], IUnifiedSymbolService],
    stage_input_fingerprint: str | None = None,
    selector_config_override: Mapping[str, object] | None = None,
    selector_version_id_override: str | None = None,
    candidate_generation_config_override: Mapping[str, object] | None = None,
    max_candidates_by_trader: Mapping[str, object] | None = None,
    style_fit_shadow_metadata_override: Mapping[str, object] | None = None,
    style_fit_formal_blend_weight_override: float | None = None,
    replay_request_identity: Mapping[str, object] | None = None,
    apply_formal_score_return_blend: bool = False,
    score_return_blend_calibration_snapshot_root: Path | None = None,
    score_return_blend_stock_daily_symbol_root: Path | None = None,
) -> JsonDict:
    """复用正式选股链，将指定交易日写入调用方隔离的历史快照目录。"""
    t0 = time.perf_counter()
    trace_id = f"stock_selection_snapshot_replay:{utc_now_iso()}"
    style_fit_override_requested = bool(
        isinstance(style_fit_shadow_metadata_override, Mapping)
        or style_fit_formal_blend_weight_override is not None
    )
    request_identity = (
        dict(replay_request_identity)
        if isinstance(replay_request_identity, Mapping)
        else {}
    )
    raw_expected_market_env_bindings = request_identity.get(
        "selector_market_env_model_version_ids"
    )
    expected_market_env_bindings = (
        {
            str(trader).strip().lower(): str(version_id or "").strip()
            for trader, version_id in raw_expected_market_env_bindings.items()
            if str(trader).strip() and str(version_id or "").strip()
        }
        if isinstance(raw_expected_market_env_bindings, Mapping)
        else {}
    )
    if expected_market_env_bindings:
        missing_expected_bindings = sorted(
            set(trader_types).difference(expected_market_env_bindings)
        )
        if missing_expected_bindings:
            raise ValueError(
                "selector_research_market_env_identity_missing_traders:"
                + ",".join(missing_expected_bindings)
            )
        raw_config_bindings = (
            selector_config_override.get(
                "lgbm_ranker_market_env_model_version_ids"
            )
            if isinstance(selector_config_override, Mapping)
            else None
        )
        config_market_env_bindings = (
            {
                str(trader).strip().lower(): str(version_id or "").strip()
                for trader, version_id in raw_config_bindings.items()
                if str(trader).strip() and str(version_id or "").strip()
            }
            if isinstance(raw_config_bindings, Mapping)
            else {}
        )
        if config_market_env_bindings != expected_market_env_bindings:
            raise ValueError("selector_research_market_env_identity_config_mismatch")
    if style_fit_override_requested:
        if snapshot_out_dir.resolve() == Path("runtime_data/stock_selection_history").resolve():
            raise ValueError("style_fit_research_override_requires_isolated_snapshot_root")
        if str(request_identity.get("alignment_mode") or "") != "research-compare":
            raise ValueError("style_fit_research_override_requires_research_compare_identity")
        if not isinstance(style_fit_shadow_metadata_override, Mapping):
            raise ValueError("style_fit_research_override_requires_frozen_metadata")
        if style_fit_formal_blend_weight_override is None:
            raise ValueError("style_fit_research_override_requires_blend_weight")
        if isinstance(style_fit_formal_blend_weight_override, bool):
            raise ValueError("style_fit_research_override_blend_weight_invalid")
        blend_weight = float(style_fit_formal_blend_weight_override)
        if not 0.0 <= blend_weight <= 0.25:
            raise ValueError("style_fit_research_override_blend_weight_invalid")
        required_metadata = (
            "style_fit_source_mode",
            "style_fit_shadow_version_id",
            "style_fit_shadow_label_version",
            "style_fit_shadow_artifact_path",
            "style_fit_shadow_trained_at",
            "style_fit_shadow_status",
        )
        missing_metadata = [
            key
            for key in required_metadata
            if not str(style_fit_shadow_metadata_override.get(key) or "").strip()
        ]
        if missing_metadata:
            raise ValueError(
                "style_fit_research_override_metadata_missing:" + ",".join(missing_metadata)
            )
    request_fingerprint = (
        _fingerprint_payload(request_identity)
        if request_identity
        else str(stage_input_fingerprint or "")
    )
    if style_fit_override_requested and stage_input_fingerprint and stage_input_fingerprint != request_fingerprint:
        raise ValueError("style_fit_research_request_fingerprint_mismatch")
    snapshot_out_dir.mkdir(parents=True, exist_ok=True)
    runner_ctx = _build_selection_runner_context(
        trace_id=trace_id,
        symbol_service_provider=symbol_service_provider,
        selector_config_override=selector_config_override,
        selector_version_id_override=selector_version_id_override,
        candidate_generation_config_override=candidate_generation_config_override,
        style_fit_shadow_metadata_override=style_fit_shadow_metadata_override,
        style_fit_formal_blend_weight_override=style_fit_formal_blend_weight_override,
    )
    selector_version_id = str(getattr(runner_ctx, "selector_version_id", "") or "")
    selector_lineage = _selector_lineage_from_context(runner_ctx)
    errors: list[JsonDict] = []
    res: JsonDict = {
        "success": True,
        "generated_at": utc_now_iso(),
        "trace_id": str(trace_id),
        "trading_days": {"count": int(len(trading_days))},
        "trader_types": list(trader_types),
        "overwrite": bool(overwrite),
        "include_moe_shadow": False,
        "written": {"sl": 0, "moe_shadow": 0},
        "skipped": {"sl": 0, "moe_shadow": 0},
        "failed_days": 0,
        "errors": errors,
        "stage": "replay_stock_selection_history",
        "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
        **(
            {
                "replay_request_identity": request_identity,
                "replay_request_fingerprint": request_fingerprint,
            }
            if request_identity
            else {}
        ),
    }

    def _dedup_keep_order(items: list[str], *, cap: int | None = None) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for item in [str(x).strip() for x in (items or []) if str(x).strip()]:
            if item in seen:
                continue
            seen.add(item)
            out.append(item)
            if cap is not None and len(out) >= int(cap):
                break
        return out

    for day in [str(x) for x in trading_days if str(x).strip()]:
        sl_path = snapshot_out_dir / f"{day}_stock_selection_by_trader.json"
        if sl_path.exists() and not overwrite:
            skipped = _dict_or_empty(res.get("skipped"))
            skipped["sl"] = _to_int(skipped.get("sl")) + 1
            res["skipped"] = skipped
            continue

        by_trader_sl: JsonDict = {}
        cand_union_raw: list[str] = []
        cand_union_tradable: list[str] = []
        candidate_generation_version_ids: set[str] = set()
        candidate_pool_sources: set[str] = set()
        candidate_universe_sources: set[str] = set()
        day_ok = True
        market_env_binding_mismatch = False

        for trader_type in trader_types:
            try:
                trader_res = _run_sl_selection(
                    as_of_date=str(day),
                    trader_type=str(trader_type),
                    trace_id=f"{trace_id}:{day}:{trader_type}:sl",
                    runner_ctx=runner_ctx,
                    max_candidates_by_trader=max_candidates_by_trader,
                )
            except RECOVERABLE_TEAM_GATE_COMPARE_EXCEPTIONS as exc:  # noqa: BLE001
                trader_res = {"success": False, "error": f"runner_exception:{exc}", "selected_symbols": []}

            if not isinstance(trader_res, dict) or not bool(trader_res.get("success", False)):
                day_ok = False
                errors.append(
                    {
                        "as_of_date": str(day),
                        "trader_type": str(trader_type),
                        "mode": "sl",
                        "error": str((trader_res or {}).get("error") if isinstance(trader_res, dict) else "runner_failed"),
                    }
                )
                continue

            selected_raw = trader_res.get("selected_symbols")
            selected = [str(x) for x in selected_raw if str(x).strip()] if isinstance(selected_raw, list) else []
            raw_scores = trader_res.get("scores") or []
            scores = [float(x) for x in raw_scores] if isinstance(raw_scores, list) else []
            aligned_scores = scores[: len(selected)]
            if len(aligned_scores) < len(selected):
                aligned_scores.extend([0.0] * (len(selected) - len(aligned_scores)))
            diagnostics = _dict_or_empty(trader_res.get("diagnostics"))
            candidate_generation_diag = _dict_or_empty(diagnostics.get("candidate_generation"))
            candidate_generation_by_trader = _dict_or_empty(
                candidate_generation_diag.get("per_trader")
            )
            candidate_generation_trader_diag = _dict_or_empty(
                candidate_generation_by_trader.get(str(trader_type))
            )
            candidate_generation_policy = _dict_or_empty(
                candidate_generation_trader_diag.get("policy")
            )
            if bool(candidate_generation_policy.get("degraded")):
                day_ok = False
                errors.append(
                    {
                        "as_of_date": str(day),
                        "trader_type": str(trader_type),
                        "mode": "sl",
                        "error": "candidate_generation_degraded_for_replay",
                        "degrade_reason": str(
                            candidate_generation_policy.get("degrade_reason") or ""
                        ),
                    }
                )
            candidate_generation_config = _dict_or_empty(candidate_generation_diag.get("config"))
            candidate_generation_version = str(
                candidate_generation_config.get("config_version_id") or ""
            ).strip()
            if candidate_generation_version:
                candidate_generation_version_ids.add(candidate_generation_version)
            expected_market_env_version = expected_market_env_bindings.get(
                str(trader_type).strip().lower(), ""
            )
            if expected_market_env_version:
                market_env_diagnostics = _dict_or_empty(
                    diagnostics.get("market_env_daily_facts")
                )
                actual_market_env_version = str(
                    market_env_diagnostics.get("model_version_id") or ""
                ).strip()
                if (
                    str(market_env_diagnostics.get("status") or "") != "ready"
                    or actual_market_env_version != expected_market_env_version
                ):
                    day_ok = False
                    market_env_binding_mismatch = True
                    errors.append(
                        {
                            "as_of_date": str(day),
                            "trader_type": str(trader_type),
                            "mode": "sl",
                            "error": "selector_research_market_env_runtime_binding_mismatch",
                            "expected_model_version_id": expected_market_env_version,
                            "actual_model_version_id": actual_market_env_version,
                            "market_env_status": str(
                                market_env_diagnostics.get("status") or "missing"
                            ),
                        }
                    )
                    continue
            row: JsonDict = {
                "trader_type": str(trader_type),
                "selection_count": int(len(selected)),
                "selected_symbols": selected,
                "scores": aligned_scores,
                "score_schema_version": "v2_float_aligned",
                "diagnostics": diagnostics,
                "used_moe": bool(trader_res.get("used_moe", False)),
                "trace_id": str(trader_res.get("trace_id") or f"{trace_id}:{day}:{trader_type}"),
            }
            trader_key = str(trader_type)
            feature_set_by_trader = _dict_or_empty(
                selector_lineage.get("feature_set_version_by_trader")
            )
            feature_scope_by_trader = _dict_or_empty(selector_lineage.get("feature_scope_by_trader"))
            price_semantics_by_trader = _dict_or_empty(
                selector_lineage.get("price_adjustment_semantics_by_trader")
            )
            price_identity_by_trader = _dict_or_empty(
                selector_lineage.get("price_input_identity_by_trader")
            )
            row_feature_set = str(
                feature_set_by_trader.get(trader_key)
                or selector_lineage.get("feature_set_version")
                or ""
            )
            row_scope = str(feature_scope_by_trader.get(trader_key) or "").strip()
            row_price_semantics = str(price_semantics_by_trader.get(trader_key) or "").strip()
            row_price_identity = _dict_or_empty(price_identity_by_trader.get(trader_key))
            if row_feature_set:
                row["feature_set_version"] = row_feature_set
            if row_scope:
                row["feature_scope_id"] = row_scope
                row["feature_scope_signature"] = row_scope
            if row_price_semantics:
                row["price_adjustment_semantics"] = row_price_semantics
            if row_price_identity:
                row["price_input_identity"] = row_price_identity
            candidate_pool_sources.add(
                str(
                    trader_res.get("candidate_pool_source")
                    or "stock_pool_manager.build_stock_pool(as_of_date)"
                )
            )
            candidate_universe_sources.add(str(trader_res.get("candidate_universe_source") or ""))
            candidate_universe = trader_res.get("candidate_universe")
            if isinstance(candidate_universe, list):
                cand = [str(x) for x in candidate_universe if str(x).strip()]
                row["candidate_universe"] = cand
                cand_union_raw.extend(cand)
            candidate_universe_tradable = trader_res.get("candidate_universe_tradable")
            if isinstance(candidate_universe_tradable, list):
                kept = [str(x) for x in candidate_universe_tradable if str(x).strip()]
                row["candidate_universe_tradable"] = kept
                cand_union_tradable.extend(kept)
            if "universe_size_raw" in trader_res:
                row["universe_size_raw"] = _to_int(trader_res.get("universe_size_raw"))
            if "universe_excluded_not_tradable" in trader_res:
                row["universe_excluded_not_tradable"] = _to_int(trader_res.get("universe_excluded_not_tradable"))
            if "universe_exclusions" in trader_res and isinstance(trader_res.get("universe_exclusions"), dict):
                row["universe_exclusions"] = _dict_or_empty(trader_res.get("universe_exclusions"))
            if "candidate_limit_requested" in trader_res:
                row["candidate_limit_requested"] = _to_int(
                    trader_res.get("candidate_limit_requested")
                )

            by_trader_sl[str(trader_type)] = row

        if market_env_binding_mismatch:
            by_trader_sl = {}
        if not day_ok:
            # A replay day is an all-seat evidence unit. Never persist a partial
            # four-seat snapshot after an input, identity, or runner failure.
            by_trader_sl = {}

        if by_trader_sl:
            if len(candidate_pool_sources) != 1 or candidate_universe_sources != {"stock_pool_as_of_symbols"}:
                day_ok = False
                errors.append(
                    {
                        "as_of_date": str(day),
                        "mode": "sl",
                        "error": "candidate_pool_provenance_inconsistent",
                    }
                )
                continue
            score_return_blend_summary: JsonDict = {
                "status": "not_requested",
                "version": SCORE_RETURN_BLEND_VERSION,
            }
            if apply_formal_score_return_blend:
                requested_canonical = {str(item).strip().lower() for item in trader_types}
                required_canonical = {str(item).strip().lower() for item in _TRADER_CANONICAL}
                if requested_canonical != required_canonical:
                    day_ok = False
                    errors.append(
                        {
                            "as_of_date": str(day),
                            "mode": "sl",
                            "error": "score_return_blend_requires_complete_canonical_traders",
                        }
                    )
                    continue
                try:
                    score_return_blend_summary = apply_score_return_blend_to_by_trader(
                        by_trader_sl,
                        calibration_snapshot_root=(
                            score_return_blend_calibration_snapshot_root
                            or Path("runtime_data") / "stock_selection_history"
                        ),
                        as_of_date=str(day),
                        requested_trader_types=list(trader_types),
                        update_latest=True,
                        latest_policy={"research_isolated": True},
                        stock_daily_symbol_root=score_return_blend_stock_daily_symbol_root,
                    )
                except RuntimeError as exc:
                    day_ok = False
                    errors.append(
                        {
                            "as_of_date": str(day),
                            "mode": "sl",
                            "error": str(exc),
                        }
                    )
                    continue

            payload: JsonDict = {
                "as_of_date": str(day),
                "generated_at": utc_now_iso(),
                "trace_id": str(trace_id),
                "snapshot_schema_version": "v2",
                "candidate_pool_time_alignment": {
                    "status": "ok",
                    "policy_version": "candidate_pool_point_in_time_v1",
                    "as_of_date": str(day),
                    "stock_pool_source": next(iter(candidate_pool_sources)),
                    "universe_source": "stock_pool_as_of_symbols",
                    "reuse_scope": "same_as_of_date_only",
                    "facts_only": True,
                },
                "stock_selector_version_id": selector_version_id,
                **selector_lineage,
                "candidate_generation_version_id": (
                    next(iter(candidate_generation_version_ids))
                    if len(candidate_generation_version_ids) == 1
                    else ""
                ),
                "candidate_generation_version_ids": sorted(candidate_generation_version_ids),
                "score_policy_version": (
                    SCORE_RETURN_BLEND_VERSION
                    if str(score_return_blend_summary.get("status") or "") == "applied"
                    else "v2_float_aligned"
                ),
                "score_return_blend": score_return_blend_summary,
                "candidate_universe": _dedup_keep_order(cand_union_raw, cap=600),
                "candidate_universe_tradable": _dedup_keep_order(cand_union_tradable, cap=600),
                "stock_selection_by_trader": by_trader_sl,
                "replay": {
                    "mode": "sl",
                    "trader_types": list(trader_types),
                    **(
                        {
                            "request_identity": request_identity,
                            "request_fingerprint": request_fingerprint,
                        }
                        if request_identity
                        else {}
                    ),
                    **(
                        {
                            "max_candidates_by_trader": {
                                trader: _to_int(
                                    _dict_or_empty(by_trader_sl.get(trader)).get(
                                        "candidate_limit_requested"
                                    )
                                )
                                for trader in trader_types
                            }
                        }
                        if isinstance(max_candidates_by_trader, Mapping)
                        else {}
                    ),
                },
            }
            try:
                ue_by_trader: JsonDict = {}
                for trader_type, trader_row in dict(by_trader_sl).items():
                    if not isinstance(trader_row, dict):
                        continue
                    universe_exclusions = trader_row.get("universe_exclusions")
                    if isinstance(universe_exclusions, dict) and universe_exclusions:
                        ue_by_trader[str(trader_type)] = dict(universe_exclusions)
                if ue_by_trader:
                    payload["universe_exclusions"] = {
                        "status": "by_trader",
                        "facts_only": True,
                        "by_trader": ue_by_trader,
                        "source": "zservices.trading.stock_selection_snapshot_replay_service",
                    }
            except (TypeError, ValueError):
                pass
            sl_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            written = _dict_or_empty(res.get("written"))
            written["sl"] = _to_int(written.get("sl")) + 1
            res["written"] = written
        else:
            day_ok = False

        if not day_ok:
            res["failed_days"] = _to_int(res.get("failed_days")) + 1

    res["elapsed_sec"] = float(time.perf_counter() - t0)
    if progress_path is not None:
        _write_stage_progress(
            progress_path,
            stage="replay_stock_selection_history",
            result=res,
            stage_input_fingerprint=request_fingerprint or stage_input_fingerprint,
            artifact_summary={
                "snapshot_count": _count_existing_paths(snapshot_out_dir, "*_stock_selection_by_trader.json"),
                "snapshot_out_dir": str(snapshot_out_dir).replace("\\", "/"),
            },
        )
    return res


def validate_stock_selection_snapshot_time_alignment(
    *,
    snapshot_root: Path,
    current_selector_activation: Mapping[str, object] | None = None,
) -> JsonDict:
    """Accept only causal point-in-time snapshots using the formal selection quota."""
    activation = _dict_or_empty(current_selector_activation)
    if current_selector_activation is not None and str(activation.get("status") or "") != "ok":
        return {
            "status": "rejected",
            "reason": "current_selector_registry_activation_unavailable",
        }
    activation_boundary = str(activation.get("plan_dates_must_be_strictly_after") or "").strip()
    expected_selector_version = str(activation.get("version_id") or "").strip()
    expected_model_paths = _dict_or_empty(activation.get("model_path_by_trader"))
    try:
        paths = sorted(snapshot_root.glob("*_stock_selection_by_trader.json"))
    except (OSError, ValueError) as exc:
        return {
            "status": "rejected",
            "reason": f"candidate_pool_time_alignment_read_error:{type(exc).__name__}",
        }
    if not paths:
        return {
            "status": "rejected",
            "reason": "candidate_pool_time_alignment_snapshots_missing",
        }
    invalid_dates: list[str] = []
    invalid_topk_dates: list[str] = []
    pre_activation_dates: list[str] = []
    selector_identity_mismatches: list[JsonDict] = []
    for path in paths:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            invalid_dates.append(path.name[:10])
            continue
        as_of_date = str(payload.get("as_of_date") or "") if isinstance(payload, dict) else ""
        alignment = _dict_or_empty(payload.get("candidate_pool_time_alignment")) if isinstance(payload, dict) else {}
        by_trader = _dict_or_empty(payload.get("stock_selection_by_trader")) if isinstance(payload, dict) else {}
        if activation_boundary and (not as_of_date or as_of_date <= activation_boundary):
            pre_activation_dates.append(as_of_date or path.name[:10])
        if expected_selector_version and (
            not isinstance(payload, dict)
            or str(payload.get("stock_selector_version_id") or "").strip() != expected_selector_version
        ):
            selector_identity_mismatches.append(
                {
                    "as_of_date": as_of_date or path.name[:10],
                    "trader_type": "",
                    "expected_version_id": expected_selector_version,
                    "actual_version_id": (
                        str(payload.get("stock_selector_version_id") or "").strip()
                        if isinstance(payload, dict)
                        else ""
                    ),
                }
            )
        for trader, expected_path_raw in expected_model_paths.items():
            trader_key = str(trader).strip()
            expected_path = str(expected_path_raw).strip().replace("\\", "/")
            trader_row = _dict_or_empty(by_trader.get(trader_key))
            diagnostics = _dict_or_empty(trader_row.get("diagnostics"))
            actual_path = str(diagnostics.get("model_path") or "").strip().replace("\\", "/")
            if trader_key and expected_path and actual_path != expected_path:
                selector_identity_mismatches.append(
                    {
                        "as_of_date": as_of_date or path.name[:10],
                        "trader_type": trader_key,
                        "expected_model_path": expected_path,
                        "actual_model_path": actual_path,
                    }
                )
        source = str(alignment.get("stock_pool_source") or "").strip()
        universe_source = str(alignment.get("universe_source") or "").strip()
        source_is_historical_adapter = source == "historical_stock_pool_v1_replay_adapter"
        source_is_standard_pool = source == "stock_pool_manager.build_stock_pool(as_of_date)"
        standard_pool_available = False
        if source_is_standard_pool:
            try:
                from share.utils.stock_basic_snapshot import load_latest_stock_basic_snapshot

                as_of_yyyymmdd = as_of_date.replace("-", "")[:8]
                stock_basic, _ = load_latest_stock_basic_snapshot(as_of_yyyymmdd=as_of_yyyymmdd)
                standard_pool_available = not stock_basic.empty
            except (ImportError, OSError, RuntimeError, TypeError, ValueError):
                standard_pool_available = False
        if (
            str(alignment.get("status") or "") != "ok"
            or str(alignment.get("policy_version") or "") != "candidate_pool_point_in_time_v1"
            or str(alignment.get("as_of_date") or "") != as_of_date
            or universe_source != "stock_pool_as_of_symbols"
            or not (source_is_historical_adapter or (source_is_standard_pool and standard_pool_available))
        ):
            invalid_dates.append(as_of_date or path.name[:10])
        topk_contract_ready = bool(by_trader)
        for row in by_trader.values():
            diagnostics = _dict_or_empty(_dict_or_empty(row).get("diagnostics"))
            topk_policy = _dict_or_empty(diagnostics.get("topk_policy"))
            if (
                str(topk_policy.get("source") or "")
                != "model_version_contracts.STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK"
                or _to_int(topk_policy.get("topk")) != int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK)
            ):
                topk_contract_ready = False
                break
        if not topk_contract_ready:
            invalid_topk_dates.append(as_of_date or path.name[:10])
    if pre_activation_dates:
        return {
            "status": "rejected",
            "reason": "selector_snapshot_predates_registry_activation",
            "registry_updated_at": str(activation.get("registry_updated_at") or ""),
            "plan_dates_must_be_strictly_after": activation_boundary,
            "invalid_snapshot_count": int(len(pre_activation_dates)),
            "invalid_dates": pre_activation_dates[:20],
        }
    if selector_identity_mismatches:
        return {
            "status": "rejected",
            "reason": "selector_snapshot_current_identity_mismatch",
            "mismatch_count": int(len(selector_identity_mismatches)),
            "mismatch_samples": selector_identity_mismatches[:20],
        }
    if invalid_dates:
        return {
            "status": "rejected",
            "reason": "candidate_pool_time_alignment_invalid",
            "invalid_snapshot_count": int(len(invalid_dates)),
            "invalid_dates": invalid_dates[:20],
        }
    if invalid_topk_dates:
        return {
            "status": "rejected",
            "reason": "formal_selection_topk_invalid",
            "invalid_snapshot_count": int(len(invalid_topk_dates)),
            "invalid_dates": invalid_topk_dates[:20],
            "required_topk": int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK),
        }
    return {
        "status": "ok",
        "policy_version": "candidate_pool_point_in_time_v1",
        "formal_selection_topk": int(STOCK_SELECTION_LGBM_FORMAL_SELECTION_TOPK),
        "snapshot_count": int(len(paths)),
        "selector_activation": activation,
        "facts_only": True,
    }
