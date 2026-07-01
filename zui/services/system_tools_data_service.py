"""
文件路径：zui/services/system_tools_data_service.py
文件名：system_tools_data_service.py
主要功能/职责：为 Web UI 的“系统工具页”提供只读、可追溯的真实运行时信息采集（禁止演示/模拟/硬编码业务指标）。
"""

from __future__ import annotations

import json
import os
import platform
import socket
import sys
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypedDict, cast
from urllib.error import URLError
from urllib.request import Request, urlopen

from share.contracts.model_version_contracts import get_stock_selection_feature_set_lifecycle
from share.utils.structure_intent_runtime_resolver import (
    FULLSCOPE_RELATIVE_PATH,
    load_structure_intent_live_latest,
    resolve_structure_intent_input_root_from_report_path,
)

try:
    import psutil
except ImportError:
    psutil = None  # type: ignore[assignment]

try:
    from zservices.jobs.data_update_scheduler.defaults import (
        DEFAULT_SCHEDULE_CONFIG as _SCHEDULER_DEFAULT_SCHEDULE_CONFIG,
        resolve_history_dir as _resolve_scheduler_history_dir,
    )
except ImportError:
    _SCHEDULER_DEFAULT_SCHEDULE_CONFIG = None
    _resolve_scheduler_history_dir = None

try:
    from zservices.services.background_service_manager import get_service_manager as _get_service_manager
except (ImportError, OSError, RuntimeError, TypeError, ValueError, AttributeError):
    _get_service_manager = None  # type: ignore[assignment]


class ServiceStatusRow(TypedDict, total=False):
    service_id: str
    display_name: str
    status: str
    service_type: str
    last_start_time: str | None
    last_stop_time: str | None
    restart_count: int
    error_message: str | None
    auto_start: bool
    restart_policy: str


@dataclass(frozen=True)
class SystemResourceSnapshot:
    collected_at: datetime
    cpu_percent: float | None
    memory_percent: float | None
    memory_total_bytes: int | None
    memory_available_bytes: int | None
    loadavg_1: float | None
    loadavg_5: float | None
    loadavg_15: float | None
    disk_total_bytes: int | None
    disk_used_bytes: int | None
    disk_free_bytes: int | None


_LEARNING_INTENT_SOURCE_LABELS_MINIMAL: dict[str, str] = {
    "learning_intent_successor_v1": "候选学习意图v1（仅隔离对照）",
    "learning_intent_successor_candidate_outputs": "候选学习意图输出（只读）",
    "learning_intent_independent_producer_shadow_v1": "独立学习意图影子源v1（当前正式读口）",
    "learning_intent_successor_v1_fallback": "历史候选学习意图v1来源（历史旧名兼容，仅隔离对照，不代表当前回退）",
    "local_intended_target_position_before_position_sizing": "学习意图主读口",
    "upstream_final_target_position": "上游最终目标仓位",
    "upstream_final_target_position_fallback": "上游最终目标仓位（历史旧名兼容，不代表当前回退）",
    "static_urgency_v1": "正式静态推进v1",
    "static_urgency_v1_baseline": "正式静态推进v1基线",
    "static_urgency_v1_fallback": "正式静态推进v1基线（历史旧名兼容，不代表当前回退）",
    "explicit_sell_bypass": "显式卖出直通",
}


def _iso_utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def _iso_from_epoch_seconds(ts: float | int | None) -> str | None:
    if ts is None:
        return None
    try:
        return _iso_utc(datetime.fromtimestamp(float(ts), tz=timezone.utc))
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def get_runtime_info() -> dict[str, Any]:
    """获取运行时信息（真实信息；不可用则返回尽量少的字段，不做模拟兜底）。"""
    info: dict[str, Any] = {
        "pid": os.getpid(),
        "python_version": sys.version.split()[0],
        "platform": platform.platform(),
        "executable": sys.executable,
        "cwd": os.getcwd(),
        "now_utc": _iso_utc(datetime.now(tz=timezone.utc)),
    }

    if psutil is not None:
        try:
            proc = psutil.Process()
            info["process_create_time_utc"] = _iso_from_epoch_seconds(proc.create_time())
            info["process_num_threads"] = proc.num_threads()
        except (PermissionError, OSError, AttributeError, TypeError, ValueError):
            # psutil 或权限不可用：不提供任何“看起来像真的”替代数据
            pass

    return info


def get_active_connections_count() -> int | None:
    """返回当前 inet 连接数（真实；不可用返回 None）。"""
    if psutil is None:
        return None
    try:
        return len(psutil.net_connections(kind="inet"))
    except (PermissionError, OSError, AttributeError, TypeError, ValueError):
        return None


def get_system_resource_snapshot(*, disk_path: str = "/app") -> SystemResourceSnapshot:
    """获取系统资源快照（真实；不可用字段返回 None）。"""
    collected_at = datetime.now(tz=timezone.utc)
    cpu_percent: float | None = None
    memory_percent: float | None = None
    memory_total_bytes: int | None = None
    memory_available_bytes: int | None = None
    loadavg_1: float | None = None
    loadavg_5: float | None = None
    loadavg_15: float | None = None
    disk_total_bytes: int | None = None
    disk_used_bytes: int | None = None
    disk_free_bytes: int | None = None

    if psutil is not None:
        try:
            cpu_percent = float(psutil.cpu_percent(interval=0.1))
            vm = psutil.virtual_memory()
            memory_percent = float(vm.percent)
            memory_total_bytes = int(vm.total)
            memory_available_bytes = int(vm.available)

            try:
                la1, la5, la15 = os.getloadavg()
                loadavg_1, loadavg_5, loadavg_15 = float(la1), float(la5), float(la15)
            except (OSError, AttributeError, TypeError, ValueError):
                pass

            try:
                du = psutil.disk_usage(disk_path)
                disk_total_bytes = int(du.total)
                disk_used_bytes = int(du.used)
                disk_free_bytes = int(du.free)
            except (OSError, AttributeError, TypeError, ValueError):
                pass
        except (PermissionError, OSError, AttributeError, TypeError, ValueError):
            # 不生成模拟数据：所有字段保持 None
            pass

    return SystemResourceSnapshot(
        collected_at=collected_at,
        cpu_percent=cpu_percent,
        memory_percent=memory_percent,
        memory_total_bytes=memory_total_bytes,
        memory_available_bytes=memory_available_bytes,
        loadavg_1=loadavg_1,
        loadavg_5=loadavg_5,
        loadavg_15=loadavg_15,
        disk_total_bytes=disk_total_bytes,
        disk_used_bytes=disk_used_bytes,
        disk_free_bytes=disk_free_bytes,
    )


def get_git_info(*, repo_root: Path | None = None) -> dict[str, str | None]:
    """从 .git 目录读取当前 ref/commit（无需执行 git 命令）。"""
    root = repo_root or Path("/app")
    git_dir = root / ".git"
    head_path = git_dir / "HEAD"
    if not head_path.exists():
        return {"ref": None, "commit": None}

    try:
        head = head_path.read_text(encoding="utf-8").strip()
    except (OSError, UnicodeDecodeError):
        return {"ref": None, "commit": None}

    if head.startswith("ref:"):
        ref = head.split(":", 1)[1].strip()
        ref_path = git_dir / ref
        commit: str | None = None
        try:
            if ref_path.exists():
                commit = ref_path.read_text(encoding="utf-8").strip() or None
        except (OSError, UnicodeDecodeError):
            commit = None
        return {"ref": ref, "commit": commit}

    # detached HEAD
    return {"ref": None, "commit": head or None}


def get_background_services_status() -> list[ServiceStatusRow]:
    """后台服务状态（真实事实源优先；不可用时显式空态）。

    设计目标（fail-fast/真能力）：
    - 不依赖“占位线程服务”制造假运行态；
    - 优先读取本地 SSOT（例如 scheduler 心跳文件）；
    - 对 docker compose 内服务只做容器内探活（不触外网）。
    """

    def _probe_tcp(service: str, port: int, *, timeout_seconds: float = 1.0) -> tuple[bool, str | None]:
        try:
            with socket.create_connection((service, port), timeout=timeout_seconds):
                return True, None
        except (OSError, TimeoutError, ValueError) as e:
            return False, f"{type(e).__name__}: {e}"

    def _probe_http_health(
        service: str,
        port: int,
        path: str,
        *,
        timeout_seconds: float = 1.5,
    ) -> tuple[bool, str | None]:
        url = f"http://{service}:{port}{path}"
        try:
            req = Request(url, method="GET")
            with urlopen(req, timeout=timeout_seconds) as resp:
                code = int(getattr(resp, "status", 0) or 0)
                if 200 <= code < 300:
                    return True, None
                return False, f"HTTP {code}"
        except URLError as e:
            return False, f"URLError: {e}"
        except (OSError, TimeoutError, ValueError) as e:
            return False, f"{type(e).__name__}: {e}"

    def _read_scheduler_heartbeat(*, stale_seconds: int = 120) -> ServiceStatusRow:
        hb_path = Path("/app/runtime_data/background_services/scheduler.json")
        if not hb_path.exists():
            return {
                "service_id": "scheduler",
                "display_name": "调度器（scheduler 容器）",
                "status": "error",
                "service_type": "heartbeat",
                "restart_count": 0,
                "error_message": f"no_data: {hb_path.as_posix()} not found",
            }
        try:
            raw = json.loads(hb_path.read_text(encoding="utf-8"))
            last = str(raw.get("last_heartbeat_utc") or "")
            started = str(raw.get("started_at_utc") or "")

            status = "running"
            err: str | None = None
            if last:
                try:
                    ts = datetime.fromisoformat(last.replace("Z", "+00:00"))
                    age = (
                        datetime.now(tz=timezone.utc) - ts.astimezone(timezone.utc)
                    ).total_seconds()
                    if age > float(stale_seconds):
                        status = "error"
                        err = f"stale heartbeat: {int(age)}s > {stale_seconds}s"
                except (TypeError, ValueError, AttributeError):
                    status = "error"
                    err = f"invalid heartbeat timestamp: {last}"
            else:
                status = "error"
                err = "missing last_heartbeat_utc"

            return {
                "service_id": str(raw.get("service_id") or "scheduler"),
                "display_name": str(raw.get("display_name") or "调度器（scheduler 容器）"),
                "status": status,
                "service_type": "heartbeat",
                "restart_count": 0,
                "last_start_time": started or None,
                "error_message": err,
            }
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            return {
                "service_id": "scheduler",
                "display_name": "调度器（scheduler 容器）",
                "status": "error",
                "service_type": "heartbeat",
                "restart_count": 0,
                "error_message": f"invalid heartbeat json: {type(e).__name__}: {e}",
            }

    rows: list[ServiceStatusRow] = []

    # A) 旧实现：BackgroundServiceManager（若可用则补充，但不强依赖）
    if _get_service_manager is not None:
        try:
            sm = _get_service_manager()
            status_map = sm.get_all_services_status()
            if isinstance(status_map, dict):
                for service_id, raw in status_map.items():
                    if not isinstance(raw, dict):
                        continue
                    info = cast(dict[str, Any], raw)
                    rows.append(
                        {
                            "service_id": str(info.get("service_id") or service_id),
                            "display_name": str(info.get("display_name") or service_id),
                            "status": str(info.get("status") or "unknown"),
                            "service_type": str(info.get("service_type") or ""),
                            "last_start_time": _iso_from_epoch_seconds(info.get("last_start_time")),
                            "last_stop_time": _iso_from_epoch_seconds(info.get("last_stop_time")),
                            "restart_count": int(info.get("restart_count") or 0),
                            "error_message": cast(str | None, info.get("error_message")),
                            "auto_start": bool(info.get("auto_start", False)),
                            "restart_policy": str(info.get("restart_policy") or ""),
                        }
                    )
        except (OSError, RuntimeError, TypeError, ValueError, KeyError, AttributeError):
            pass

    # B) 新事实源：scheduler 心跳 SSOT
    rows.append(_read_scheduler_heartbeat(stale_seconds=120))

    # C) 新事实源：容器内探活（只探 compose 网络；不触外网）
    ok, err = _probe_http_health("api", 8000, "/health")
    rows.append(
        {
            "service_id": "api",
            "display_name": "API（api 容器）",
            "status": "running" if ok else "error",
            "service_type": "docker_probe",
            "restart_count": 0,
            "error_message": err,
        }
    )
    ok, err = _probe_tcp("mongo", 27017)
    rows.append(
        {
            "service_id": "mongo",
            "display_name": "MongoDB（mongo 容器）",
            "status": "running" if ok else "error",
            "service_type": "docker_probe",
            "restart_count": 0,
            "error_message": err,
        }
    )
    ok, err = _probe_tcp("redis", 6379)
    rows.append(
        {
            "service_id": "redis",
            "display_name": "Redis（redis 容器）",
            "status": "running" if ok else "error",
            "service_type": "docker_probe",
            "restart_count": 0,
            "error_message": err,
        }
    )

    # 去重：以 service_id 为 key，后来的覆盖前面的（优先保留更严格的事实源）
    dedup: dict[str, ServiceStatusRow] = {}
    for r in rows:
        sid = str(r.get("service_id") or "").strip()
        if not sid:
            continue
        dedup[sid] = r
    return list(dedup.values())


def get_data_update_schedule_config() -> dict[str, str]:
    """返回 DataUpdateScheduler 的 cron 配置（配置事实，不代表已执行）。"""
    if isinstance(_SCHEDULER_DEFAULT_SCHEDULE_CONFIG, dict):
        return {str(k): str(v) for k, v in _SCHEDULER_DEFAULT_SCHEDULE_CONFIG.items()}
    return {}


def get_data_update_history_entries(*, limit: int = 20) -> list[dict[str, Any]]:
    """读取 data_update_history 目录中的任务落盘记录（真实；解析失败会标注 error）。"""
    if _resolve_scheduler_history_dir is not None:
        history_dir = Path(str(_resolve_scheduler_history_dir())).expanduser()
        if not history_dir.is_absolute():
            history_dir = (Path("/app") / history_dir).resolve()
    else:
        history_dir = Path("/app/data_cache/data_update_history")

    if not history_dir.exists() or not history_dir.is_dir():
        return []

    files = [p for p in history_dir.glob("*.json")]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    entries: list[dict[str, Any]] = []
    for p in files:
        if len(entries) >= limit:
            break
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                for item in raw:
                    if len(entries) >= limit:
                        break
                    if isinstance(item, dict):
                        row = dict(item)
                        row["_file"] = p.name
                        entries.append(row)
                continue
            if isinstance(raw, dict):
                row = dict(raw)
                row["_file"] = p.name
                entries.append(row)
                continue
            entries.append({"_file": p.name, "error": "unsupported json type"})
        except (OSError, json.JSONDecodeError, TypeError, ValueError) as e:
            entries.append({"_file": p.name, "error": f"json parse failed: {e!s}"})

    return entries


def _resolve_project_file(relative_path: str) -> Path:
    normalized = str(relative_path or "").replace("\\", "/").lstrip("/")
    candidates = [
        Path("/app") / normalized,
        Path.cwd() / normalized,
    ]
    for candidate in candidates:
        if candidate.exists():
            return candidate
    return candidates[0]


def _read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        payload = json.loads(raw) if raw.strip() else None
        return payload if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _round_float(value: object, digits: int = 4) -> float:
    try:
        return round(float(value), digits)
    except (TypeError, ValueError, OverflowError):
        return 0.0


def _build_factor_governance_human_summary(
    factor_governance_payload: dict[str, Any] | None,
) -> dict[str, Any]:
    payload = factor_governance_payload if isinstance(factor_governance_payload, dict) else {}
    status = str(payload.get("status") or "missing")
    summary = dict(payload.get("summary") or {})
    groups = [
        dict(item)
        for item in (payload.get("group_rollups") or [])
        if isinstance(item, dict)
    ]
    market_context = (
        dict(payload.get("current_market_context") or {})
        if isinstance(payload.get("current_market_context"), dict)
        else {}
    )
    if status != "ok" or not groups:
        return {
            "status": status,
            "headline": "当前还没有足够的因子治理结论，先补质量快照后再看这里。",
            "quick_takeaways": [],
            "keep_observe_groups": [],
            "data_attention_groups": [],
            "risk_groups": [],
            "market_context_summary": "",
        }

    def _pick_groups(code: str, *, reverse: bool) -> list[dict[str, Any]]:
        matched = [item for item in groups if str(item.get("readonly_governance_code") or "") == code]
        matched.sort(key=lambda item: float(item.get("avg_rank_ic_mean") or 0.0), reverse=reverse)
        out: list[dict[str, Any]] = []
        for item in matched[:3]:
            out.append(
                {
                    "group_name": str(item.get("group_name") or ""),
                    "avg_rank_ic_mean": _round_float(item.get("avg_rank_ic_mean")),
                    "avg_ic_ir": _round_float(item.get("avg_ic_ir")),
                    "latest_as_of_date": str(item.get("latest_as_of_date") or ""),
                    "detail_row_count": int(item.get("detail_row_count") or 0),
                }
            )
        return out

    keep_observe_groups = _pick_groups("keep_observe", reverse=True)
    data_attention_groups = _pick_groups("data_readiness_attention", reverse=True)
    risk_groups = _pick_groups("degrade_watch", reverse=False)
    keep_names = "、".join(item["group_name"] for item in keep_observe_groups)
    data_names = "、".join(item["group_name"] for item in data_attention_groups)
    risk_names = "、".join(item["group_name"] for item in risk_groups)
    market_context_summary = ""
    market_context_hidden_reason = ""
    if market_context:
        probability_top1 = market_context.get("probability_top1") or market_context.get("probability_market_top1")
        direction_top1 = market_context.get("probability_direction_top1")
        direction_margin = market_context.get("probability_direction_top2_margin")
        volatility_top1 = market_context.get("probability_volatility_top1")
        volatility_margin = market_context.get("probability_volatility_top2_margin")
        combined_state = market_context.get("probability_combined_state")
        combined_confidence = market_context.get("probability_combined_confidence")
        combined_margin = market_context.get("probability_combined_margin")
        top2_margin_scope = str(market_context.get("probability_market_top2_margin_scope") or "").strip()
        probability_top1_prob = (
            market_context.get("probability_top1_probability")
            or market_context.get("probability_market_top1_probability")
            or market_context.get("market_env_probability_top1")
        )
        top2_margin = market_context.get("probability_top2_margin") or market_context.get("market_env_probability_top2_margin")
        entropy = market_context.get("probability_entropy") or market_context.get("market_env_probability_entropy")
        try:
            top1_prob_float = float(probability_top1_prob) if probability_top1_prob not in {None, ""} else None
        except (TypeError, ValueError):
            top1_prob_float = None
        try:
            top2_margin_float = float(top2_margin) if top2_margin not in {None, ""} else None
        except (TypeError, ValueError):
            top2_margin_float = None
        if (
            not str(probability_top1 or "").strip()
            or top1_prob_float is None
            or top1_prob_float <= 0.0
            or top2_margin_float is None
            or top2_margin_float <= 0.0
        ):
            market_context_hidden_reason = "市场上下文缺失或低置信，已隐藏；它只服务只读复盘，不参与选股、训练或删因子。"
        else:
            axis_text = ""
            if str(direction_top1 or "").strip() or str(volatility_top1 or "").strip():
                axis_text = (
                    f"方向轴=`{str(direction_top1 or '-')}`"
                    f"(差距=`{str(direction_margin if direction_margin not in {None, ''} else '-')}`)，"
                    f"波动轴=`{str(volatility_top1 or '-')}`"
                    f"(差距=`{str(volatility_margin if volatility_margin not in {None, ''} else '-')}`)，"
                    f"组合=`{str(combined_state or '-')}`"
                    f"(置信=`{str(combined_confidence if combined_confidence not in {None, ''} else '-')}`，"
                    f"差距=`{str(combined_margin if combined_margin not in {None, ''} else '-')}`)；"
                )
            market_context_summary = (
                f"{axis_text}"
                f"兼容Top1=`{str(probability_top1)}`，"
                f"Top1强度=`{str(probability_top1_prob)}`，"
                f"Top2差距=`{str(top2_margin)}`"
                f"（{top2_margin_scope or 'legacy_cross_axis_five_label_compatibility'}），"
                f"entropy=`{str(entropy or 'unknown')}`；"
                "旧 market_environment / trend / risk 只作历史兼容；五标签Top1/Top2只作跨轴兼容摘要，"
                "当前市场答案与置信度优先读方向轴+波动轴组合。"
            )

    quick_takeaways: list[str] = []
    if keep_names:
        quick_takeaways.append(f"优先继续观察：{keep_names}。这些组最近整体偏正，更值得继续看是否能稳定转成赚钱证据。")
    if data_names:
        quick_takeaways.append(f"优先补数据：{data_names}。这些组不一定无效，更可能是数据就绪度还不够。")
    if risk_names:
        quick_takeaways.append(f"优先排查：{risk_names}。这些组最近偏弱，可能在拖累候选排序质量。")
    if not quick_takeaways:
        quick_takeaways.append("当前大多数组别还在混合观察阶段，暂时不建议仅凭这一页做删组决定。")
    if market_context_summary:
        quick_takeaways.append(f"市场上下文：{market_context_summary}")

    headline = (
        f"当前共观察到 `{int(summary.get('group_rollup_count') or len(groups))}` 个特征组；"
        "这页重点不是自动裁决，而是帮你更快决定“先继续研究谁、先补谁、先排查谁”。"
    )
    return {
        "status": status,
        "headline": headline,
        "quick_takeaways": quick_takeaways,
        "keep_observe_groups": keep_observe_groups,
        "data_attention_groups": data_attention_groups,
        "risk_groups": risk_groups,
        "market_context_summary": market_context_summary,
        "market_context_hidden_reason": market_context_hidden_reason,
    }


def _build_stock_selection_intervention_summary(
    *,
    quality_payload: dict[str, Any] | None,
    factor_governance_human_summary: dict[str, Any] | None,
    repair_payload: dict[str, Any] | None,
    repair_path: Path,
) -> dict[str, Any]:
    if isinstance(repair_payload, dict):
        summary = repair_payload.get("intervention_summary")
        if isinstance(summary, dict) and summary:
            out = dict(summary)
            out.setdefault("report_path", str(repair_path.as_posix()))
            out.setdefault("status", str(repair_payload.get("status") or "unknown"))
            return out

    payload = quality_payload if isinstance(quality_payload, dict) else {}
    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    weak_traders: list[str] = []
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        rank_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
        topk_map = trader_payload.get("topk_quality_by_horizon") if isinstance(trader_payload.get("topk_quality_by_horizon"), dict) else {}
        for horizon in ("20d", "10d", "5d"):
            rank_payload = rank_map.get(horizon) if isinstance(rank_map.get(horizon), dict) else {}
            if int(rank_payload.get("sample_days") or 0) <= 0:
                continue
            topk_payload = topk_map.get(horizon) if isinstance(topk_map.get(horizon), dict) else {}
            if float(rank_payload.get("rank_ic_mean") or 0.0) < 0.0 and float(topk_payload.get("avg_return") or 0.0) < 0.0:
                weak_traders.append(str(trader_type))
            break

    human_summary = factor_governance_human_summary if isinstance(factor_governance_human_summary, dict) else {}
    risk_groups = [str(item.get("group_name") or "") for item in list(human_summary.get("risk_groups") or []) if isinstance(item, dict)]
    if weak_traders or risk_groups:
        reasons: list[str] = []
        if weak_traders:
            reasons.append("这些 Trader 最近排序和 TopK 收益同时偏弱：" + "、".join(weak_traders[:4]) + "。")
        if risk_groups:
            reasons.append("这些特征组被标成拖后腿候选：" + "、".join(risk_groups[:4]) + "。")
        return {
            "status": "watch",
            "severity": "warning",
            "title": "当前已经能看出 selector 偏弱信号，建议尽快人工介入排查。",
            "summary": reasons[0] if reasons else "当前建议人工介入排查 selector。",
            "reasons": reasons,
            "next_actions": [
                "先看拖后腿的特征组，再决定是否重训 selector。",
                "不要直接把问题全甩给 RL trader。",
            ],
            "report_path": str(repair_path.as_posix()),
        }

    return {
        "status": "healthy",
        "severity": "success",
        "title": "当前没有看到明显的 selector 人工介入信号。",
        "summary": "继续自动监控即可；若后续真钱门禁转弱，再回到这里排查。",
        "reasons": [],
        "next_actions": ["保持自动监控，异常时再人工介入。"],
        "report_path": str(repair_path.as_posix()),
    }


def get_tools_readme_snapshot() -> dict[str, Any]:
    """读取 tools/readme-tools.md 的只读快照。"""
    path = _resolve_project_file("tools/readme-tools.md")
    if not path.exists():
        return {
            "status": "missing",
            "path": str(path.as_posix()),
            "content": "",
            "last_modified_utc": None,
        }
    try:
        stat = path.stat()
        content = _filter_retired_tools_catalog_ui_sections(path.read_text(encoding="utf-8"))
        return {
            "status": "ready",
            "path": str(path.as_posix()),
            "content": content,
            "last_modified_utc": _iso_from_epoch_seconds(stat.st_mtime),
        }
    except (OSError, UnicodeDecodeError) as exc:
        return {
            "status": "error",
            "path": str(path.as_posix()),
            "content": "",
            "last_modified_utc": None,
            "error": str(exc),
        }


def _filter_retired_tools_catalog_ui_sections(content: str) -> str:
    """Hide retired/research-only tool entries from the UI catalog without deleting docs."""
    lines = str(content or "").splitlines()
    out: list[str] = []
    skip = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("- `tools/run_light_formal_vs_raw_compare_standard.py`"):
            skip = True
            continue
        if skip and line.startswith("  - `"):
            skip = False
        if skip:
            continue
        out.append(line)
    return "\n".join(out) + ("\n" if content.endswith("\n") else "")


def _extract_snapshot_history_bounds(root: Path) -> dict[str, Any]:
    if not root.exists() or not root.is_dir():
        return _build_missing_date_bounds()
    return _build_date_bounds(
        str(path.name).split("_stock_selection_by_trader.json", 1)[0].strip()
        for path in sorted(root.glob("*_stock_selection_by_trader.json"))
    )


def _extract_plan_root_bounds(root: Path) -> dict[str, Any]:
    if not root.exists() or not root.is_dir():
        return _build_missing_date_bounds()
    return _build_date_bounds(str(path.name).strip() for path in sorted(root.iterdir()) if path.is_dir())


def _build_missing_date_bounds() -> dict[str, Any]:
    return {"status": "missing", "first_date": None, "last_date": None, "count": 0}


def _build_date_bounds(raw_dates: object) -> dict[str, Any]:
    dates: list[str] = []
    for raw in raw_dates:
        text = str(raw or "").strip()
        if not text:
            continue
        try:
            date.fromisoformat(text)
        except (TypeError, ValueError):
            continue
        dates.append(text)
    if not dates:
        return _build_missing_date_bounds()
    return {
        "status": "ready",
        "first_date": dates[0],
        "last_date": dates[-1],
        "count": int(len(dates)),
    }


def _build_default_replay_date_range(snapshot_bounds: dict[str, Any]) -> dict[str, Any]:
    last_date = str(snapshot_bounds.get("last_date") or "").strip()
    first_date = str(snapshot_bounds.get("first_date") or "").strip()
    if not last_date:
        return {"start_date": None, "end_date": None}
    try:
        end_day = date.fromisoformat(last_date)
        start_day = end_day - timedelta(days=30)
        if first_date:
            start_day = max(start_day, date.fromisoformat(first_date))
    except (TypeError, ValueError):
        return {"start_date": last_date, "end_date": last_date}
    return {
        "start_date": start_day.isoformat(),
        "end_date": end_day.isoformat(),
    }


def _load_production_replay_history_rows(*, history_dir: Path, limit: int = 12) -> list[dict[str, Any]]:
    if not history_dir.exists() or not history_dir.is_dir():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(history_dir.glob("*.json"), key=lambda item: item.stat().st_mtime, reverse=True)[: max(int(limit), 1)]:
        payload = _read_json_file(path)
        if not isinstance(payload, dict):
            continue
        request = payload.get("request") if isinstance(payload.get("request"), dict) else {}
        replay = payload.get("results", {}).get("offline_eval_replay")
        replay_dict = replay if isinstance(replay, dict) else {}
        rows.append(
            {
                "generated_at": str(payload.get("generated_at") or ""),
                "status": str(payload.get("status") or ""),
                "reason": str(payload.get("reason") or ""),
                "start_date": str(request.get("start_date") or ""),
                "end_date": str(request.get("end_date") or ""),
                "replay_mode": str(request.get("replay_mode") or ""),
                "window_sampling": str(request.get("window_sampling") or ""),
                "duration_seconds": payload.get("duration_seconds"),
                "resume_hits": int(replay_dict.get("resume_hits") or 0),
                "ok_count": int(replay_dict.get("ok_count") or 0),
                "error_count": int(replay_dict.get("error_count") or 0),
                "effective_plan_root": str((payload.get("results") or {}).get("effective_plan_root") or ""),
                "path": str(path.as_posix()),
            }
        )
    return rows


def _build_production_replay_window_rows(payload: dict[str, Any] | None) -> list[dict[str, Any]]:
    report = payload if isinstance(payload, dict) else {}
    replay = ((report.get("results") or {}).get("offline_eval_replay") if isinstance(report.get("results"), dict) else {})
    replay_dict = replay if isinstance(replay, dict) else {}
    items = replay_dict.get("items") if isinstance(replay_dict.get("items"), list) else []
    rows: list[dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        artifacts = item.get("artifacts") if isinstance(item.get("artifacts"), dict) else {}
        rows.append(
            {
                "window_end": str(item.get("window_end") or ""),
                "status": str(item.get("status") or ""),
                "summary": str(item.get("summary") or ""),
                "resumed": bool(item.get("resumed")),
                "artifact_last": str(artifacts.get("last") or ""),
                "artifact_history": str(artifacts.get("history") or ""),
            }
        )
    return rows


def _resolve_report_artifact_path(path_text: str) -> Path:
    raw = str(path_text or "").strip()
    if not raw:
        return Path()
    path = Path(raw)
    if path.is_absolute():
        return path
    return _resolve_project_file(raw)


def _label_production_replay_role(role: str) -> str:
    key = str(role or "").strip().lower()
    mapping = {
        "default": "团队融合(default)",
        "stable": "稳健席位(stable)",
        "trend": "趋势席位(trend)",
        "opportunistic": "机会席位(opportunistic)",
        "explorer": "探索席位(explorer)",
    }
    return mapping.get(key, key or "未知")


def _is_rl_mainline_signal_minimal(row: dict[str, Any] | None) -> bool:
    payload = row if isinstance(row, dict) else {}
    if str(payload.get("decision_source") or "").strip() == "trader_rl_incumbent_serving":
        return True
    if str(payload.get("rl_manifest_path") or "").strip():
        return True
    if str(payload.get("rl_artifact_id") or "").strip():
        return True
    return isinstance(payload.get("rl_signature_summary"), dict)


def _fmt_pct_text_or_unknown(value: object) -> str:
    try:
        if value is None or value == "":
            return "未知"
        return f"{float(value) * 100.0:.2f}%"
    except (TypeError, ValueError, OverflowError):
        return str(value or "未知")


def _humanize_budget_block_reason_minimal(reason: object) -> str:
    raw = str(reason or "").strip()
    if not raw:
        return "未记录"
    mapping = {
        "approved_buying_power_exhausted": "席位可买资金已耗尽",
        "deployable_cash_exhausted": "可动用现金已耗尽",
    }
    parts = [mapping.get(part, part) for part in raw.split("+") if str(part).strip()]
    return "；".join(parts) if parts else raw


def _learning_intent_source_label_minimal(row: dict[str, Any] | None) -> str:
    payload = row if isinstance(row, dict) else {}
    source = (
        payload.get("learning_intent_behavior_source")
        or payload.get("local_intended_target_position_source")
        or payload.get("local_urgency_source")
    )
    key = str(source or "").strip()
    if not key:
        return "未知"
    return _LEARNING_INTENT_SOURCE_LABELS_MINIMAL.get(key, key)


def _pick_representative_signal_row(plan_payload: dict[str, Any] | None) -> dict[str, Any] | None:
    payload = plan_payload if isinstance(plan_payload, dict) else {}
    rows = payload.get("signals") if isinstance(payload.get("signals"), list) else []
    candidates = [row for row in rows if isinstance(row, dict)]
    if not candidates:
        return None
    rl_candidates = [row for row in candidates if _is_rl_mainline_signal_minimal(row)]
    effective = rl_candidates or candidates

    def _score(row: dict[str, Any]) -> tuple[int, float, float]:
        seat_budget_ok = row.get("seat_budget_ok")
        blocked_first = 0 if seat_budget_ok is False else 1
        try:
            gap = abs(float(row.get("delta_target_position") or 0.0))
        except (TypeError, ValueError, OverflowError):
            gap = 0.0
        try:
            entry = float(row.get("policy_entry_score") or 0.0)
        except (TypeError, ValueError, OverflowError):
            entry = 0.0
        return (blocked_first, -gap, -entry)

    return sorted(effective, key=_score)[0]


def _build_replay_curve_dates(*, effective_plan_root: str, window_start: str, window_end: str, point_count: int) -> list[str]:
    if point_count <= 0:
        return []
    root = Path(str(effective_plan_root or "").strip())
    rows: list[str] = []
    if root.exists() and root.is_dir():
        for child in sorted(root.iterdir(), key=lambda item: item.name):
            if not child.is_dir():
                continue
            day = str(child.name or "").strip()
            if window_start and day < window_start:
                continue
            if window_end and day > window_end:
                continue
            rows.append(day)
    if len(rows) == point_count:
        return rows
    if len(rows) > point_count:
        return rows[-point_count:]
    return [f"D{i + 1}" for i in range(point_count)]


def _build_cumulative_return_curve_rows(
    *,
    daily_returns: list[Any],
    effective_plan_root: str,
    window_start: str,
    window_end: str,
    role_label: str,
) -> list[dict[str, Any]]:
    values: list[float] = [0.0]
    nav = 1.0
    for item in daily_returns:
        try:
            ret = float(item)
        except (TypeError, ValueError, OverflowError):
            ret = 0.0
        nav *= 1.0 + ret
        values.append(nav - 1.0)
    dates = _build_replay_curve_dates(
        effective_plan_root=effective_plan_root,
        window_start=window_start,
        window_end=window_end,
        point_count=len(values),
    )
    if len(dates) != len(values):
        dates = [f"D{i + 1}" for i in range(len(values))]
    return [
        {"date": str(dates[idx]), "role": str(role_label), "cumulative_return": float(values[idx])}
        for idx in range(len(values))
    ]


def _build_production_replay_compare_payload(
    *,
    offline_eval_payload: dict[str, Any] | None,
    effective_plan_root: str,
    preferred_horizon: int = 20,
) -> dict[str, Any]:
    payload = offline_eval_payload if isinstance(offline_eval_payload, dict) else {}
    results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
    roles = ["default", "stable", "trend", "opportunistic", "explorer"]
    compare_rows: list[dict[str, Any]] = []
    curve_rows: list[dict[str, Any]] = []
    for role in roles:
        key = f"{role}__{int(preferred_horizon)}"
        node = results.get(key) if isinstance(results.get(key), dict) else {}
        candidate = node.get("candidate") if isinstance(node.get("candidate"), dict) else {}
        metrics = candidate.get("metrics") if isinstance(candidate.get("metrics"), dict) else {}
        raw = candidate.get("raw") if isinstance(candidate.get("raw"), dict) else {}
        window_start = str(node.get("window_start") or raw.get("start_date") or "")
        window_end = str(node.get("window_end") or raw.get("end_date") or "")
        plan_path = _pick_production_replay_sample_plan_path(
            effective_plan_root=effective_plan_root,
            window_end=window_end,
            trader_type=role,
        ) if effective_plan_root and window_end else Path()
        plan_payload = _read_json_file(plan_path) if isinstance(plan_path, Path) and str(plan_path) else None
        representative = _pick_representative_signal_row(plan_payload)
        seat_budget_ok = representative.get("seat_budget_ok") if isinstance(representative, dict) else None
        budget_status = (
            "通过"
            if seat_budget_ok is True
            else f"受阻｜{_humanize_budget_block_reason_minimal(representative.get('budget_block_reason'))}"
            if seat_budget_ok is False and isinstance(representative, dict)
            else "未知"
        )
        target_position = (
            representative.get("local_intended_target_position_before_position_sizing")
            if isinstance(representative, dict)
            and representative.get("local_intended_target_position_before_position_sizing") is not None
            else None
        )
        urgency_value = (
            representative.get("local_urgency_before_rebalance_scheduler")
            if isinstance(representative, dict)
            else None
        )
        urgency_source = (
            _learning_intent_source_label_minimal(
                {
                    "local_urgency_source": representative.get("local_urgency_source"),
                    "learning_intent_behavior_source": representative.get("learning_intent_behavior_source"),
                }
            )
            if isinstance(representative, dict)
            else ""
        )
        exec_diag = candidate.get("execution_diagnostics") if isinstance(candidate.get("execution_diagnostics"), dict) else {}
        cash_utilization = exec_diag.get("cash_utilization") if isinstance(exec_diag.get("cash_utilization"), dict) else {}
        compare_rows.append(
            {
                "角色": _label_production_replay_role(role),
                "近20交易日最终收益（含成本）": _fmt_pct_text_or_unknown(metrics.get("total_return")),
                "平均仓位": _fmt_pct_text_or_unknown(cash_utilization.get("avg_invested_ratio")),
                "最大回撤": _fmt_pct_text_or_unknown(metrics.get("max_drawdown")),
                "交易次数": int(metrics.get("trade_count") or 0) if metrics.get("success") is True else 0,
                "样本标的": str((representative or {}).get("symbol") or "无样本"),
                "当前仓位": _fmt_pct_text_or_unknown((representative or {}).get("current_position")),
                "学习意图仓位": _fmt_pct_text_or_unknown(target_position),
                "意图来源": _learning_intent_source_label_minimal(representative),
                "意图缺口": _fmt_pct_text_or_unknown((representative or {}).get("delta_target_position")),
                "推进速度": (
                    f"{_fmt_pct_text_or_unknown(urgency_value)}｜{urgency_source or '未知'}"
                    if isinstance(representative, dict)
                    else "未知"
                ),
                "预算状态": budget_status,
                "模型工件": str((representative or {}).get("rl_artifact_id") or "未知"),
                "分数来源": str((representative or {}).get("policy_entry_score_source") or "未知"),
                "计划状态": "ready" if isinstance(plan_payload, dict) and plan_payload else "missing",
            }
        )
        daily_returns = raw.get("daily_returns") if isinstance(raw.get("daily_returns"), list) else []
        if daily_returns:
            curve_rows.extend(
                _build_cumulative_return_curve_rows(
                    daily_returns=daily_returns,
                    effective_plan_root=effective_plan_root,
                    window_start=window_start,
                    window_end=window_end,
                    role_label=_label_production_replay_role(role),
                )
            )

    available_count = int(sum(1 for row in compare_rows if str(row.get("近20交易日最终收益（含成本）") or "") != "未知"))
    return {
        "preferred_horizon_days": int(preferred_horizon),
        "compare_rows": compare_rows,
        "curve_rows": curve_rows,
        "available_role_count": available_count,
    }


def _pick_production_replay_sample_plan_path(
    *,
    effective_plan_root: str,
    window_end: str,
    trader_type: str = "default",
) -> Path:
    day_dir = Path(str(effective_plan_root)) / str(window_end).strip()
    trader_key = str(trader_type or "default").strip() or "default"
    if trader_key == "default":
        from zservices.trading.trading_plan_generation_shared import (
            resolve_current_formal_team_plan_path,
        )

        return resolve_current_formal_team_plan_path(day_dir) or (day_dir / "trading_plan_final.json")
    return day_dir / f"trading_plan_{trader_key}.json"


def build_production_aligned_replay_report_detail(
    report_path: str,
    *,
    sample_trader_type: str = "default",
) -> dict[str, Any]:
    path = Path(str(report_path or "").strip())
    payload = _read_json_file(path)
    if not isinstance(payload, dict) or not payload:
        return {
            "status": "missing",
            "report_path": str(path.as_posix()),
            "window_rows": [],
            "sample_plan_status": "missing_report",
        }

    request = payload.get("request") if isinstance(payload.get("request"), dict) else {}
    results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
    effective_plan_root = str(results.get("effective_plan_root") or "").strip()
    selected_window_ends = [str(x) for x in (results.get("selected_window_ends") or []) if str(x).strip()]
    sample_window_end = selected_window_ends[-1] if selected_window_ends else ""
    window_rows = _build_production_replay_window_rows(payload)
    if not sample_window_end and window_rows:
        sample_window_end = str(window_rows[-1].get("window_end") or "")

    sample_plan_payload: dict[str, Any] | None = None
    sample_plan_path: Path | None = None
    sample_plan_status = "missing_effective_plan_root"
    if effective_plan_root and sample_window_end:
        sample_plan_path = _pick_production_replay_sample_plan_path(
            effective_plan_root=effective_plan_root,
            window_end=sample_window_end,
            trader_type=sample_trader_type,
        )
        sample_plan_payload = _read_json_file(sample_plan_path)
        sample_plan_status = "ready" if isinstance(sample_plan_payload, dict) and sample_plan_payload else "missing_plan"

    offline_eval_payload: dict[str, Any] | None = None
    artifact_history_path = ""
    for row in reversed(window_rows):
        if str(row.get("window_end") or "") == sample_window_end and str(row.get("artifact_history") or "").strip():
            artifact_history_path = str(row.get("artifact_history") or "").strip()
            break
    if artifact_history_path:
        offline_eval_payload = _read_json_file(_resolve_report_artifact_path(artifact_history_path))
    compare_payload = _build_production_replay_compare_payload(
        offline_eval_payload=offline_eval_payload,
        effective_plan_root=effective_plan_root,
        preferred_horizon=20,
    )

    return {
        "status": "ready",
        "report_path": str(path.as_posix()),
        "generated_at": str(payload.get("generated_at") or ""),
        "request": dict(request),
        "summary": str(payload.get("summary") or ""),
        "result_status": str(payload.get("status") or ""),
        "result_reason": str(payload.get("reason") or ""),
        "effective_plan_root": effective_plan_root,
        "selected_window_ends": list(selected_window_ends),
        "window_rows": window_rows,
        "sample_window_end": sample_window_end,
        "sample_trader_type": str(sample_trader_type),
        "sample_plan_status": sample_plan_status,
        "sample_plan_path": str(sample_plan_path.as_posix()) if isinstance(sample_plan_path, Path) else "",
        "sample_plan": dict(sample_plan_payload) if isinstance(sample_plan_payload, dict) else None,
        "offline_eval_artifact_history_path": artifact_history_path,
        "compare_horizon_days": int(compare_payload.get("preferred_horizon_days") or 20),
        "compare_rows": list(compare_payload.get("compare_rows") or []),
        "curve_rows": list(compare_payload.get("curve_rows") or []),
        "compare_available_role_count": int(compare_payload.get("available_role_count") or 0),
    }


def build_production_aligned_replay_view_model() -> dict[str, Any]:
    runtime_path = _resolve_project_file("runtime_data/production_aligned_replay_runtime.json")
    last_path = _resolve_project_file("runtime_data/production_aligned_replay_last.json")
    history_dir = _resolve_project_file("runtime_data/production_aligned_replay_history")
    lock_path = _resolve_project_file("runtime_data/locks/production_aligned_replay.lock")
    snapshot_root = _resolve_project_file("runtime_data/stock_selection_history")
    plan_root = _resolve_project_file("reports/trader_plans")

    runtime_payload = _read_json_file(runtime_path)
    last_payload = _read_json_file(last_path)
    snapshot_bounds = _extract_snapshot_history_bounds(snapshot_root)
    plan_bounds = _extract_plan_root_bounds(plan_root)
    default_dates = _build_default_replay_date_range(snapshot_bounds)

    status = "missing"
    if isinstance(runtime_payload, dict) and runtime_payload:
        status = str(runtime_payload.get("status") or "unknown")
    elif isinstance(last_payload, dict) and last_payload:
        status = str(last_payload.get("status") or "ready")

    return {
        "status": status,
        "runtime_path": str(runtime_path.as_posix()),
        "last_path": str(last_path.as_posix()),
        "history_dir": str(history_dir.as_posix()),
        "lock_path": str(lock_path.as_posix()),
        "runtime": runtime_payload if isinstance(runtime_payload, dict) else {},
        "last": last_payload if isinstance(last_payload, dict) else {},
        "history_rows": _load_production_replay_history_rows(history_dir=history_dir),
        "snapshot_bounds": snapshot_bounds,
        "plan_bounds": plan_bounds,
        "default_start_date": default_dates.get("start_date"),
        "default_end_date": default_dates.get("end_date"),
        "supported_replay_modes": [
            "historical_artifacts_only",
            "rebuild_missing_artifacts",
            "rebuild_all_with_current_incumbents",
        ],
        "supported_window_sampling": ["latest_only", "weekly"],
        "default_replay_mode": "rebuild_all_with_current_incumbents",
        "default_window_sampling": "latest_only",
        "default_trader_types": ["default", "stable", "trend", "opportunistic", "explorer"],
        "default_horizons": [5, 20, 60],
    }


def build_stock_selection_quality_view_model() -> dict[str, Any]:
    """读取 ICIR 结果快照并生成 UI 只读摘要。"""
    path = _resolve_project_file("runtime_data/stock_selection_quality_last.json")
    weekly_rollup_path = _resolve_project_file("runtime_data/stock_selection_quality_weekly_rollup_last.json")
    regime_slice_path = _resolve_project_file("runtime_data/stock_selection_quality_regime_slice_last.json")
    structure_intent_path = _resolve_project_file((Path("runtime_data") / FULLSCOPE_RELATIVE_PATH).as_posix())
    factor_governance_path = _resolve_project_file("runtime_data/stock_selection_factor_governance_last.json")
    selector_quality_repair_path = _resolve_project_file("runtime_data/stock_selector_quality_repair_last.json")
    payload = _read_json_file(path)
    weekly_rollup_payload = _read_json_file(weekly_rollup_path)
    regime_slice_payload = _read_json_file(regime_slice_path)
    structure_intent_live_latest = load_structure_intent_live_latest(
        input_root=resolve_structure_intent_input_root_from_report_path(structure_intent_path)
    )
    structure_intent_payload = (
        structure_intent_live_latest.get("payload")
        if isinstance(structure_intent_live_latest.get("payload"), dict) and structure_intent_live_latest.get("payload")
        else None
    )
    factor_governance_payload = _read_json_file(factor_governance_path)
    selector_quality_repair_payload = _read_json_file(selector_quality_repair_path)
    fix_jiaqiang_rootcause_path = _resolve_project_file("runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json")
    fix_jiaqiang_rootcause_payload = _read_json_file(fix_jiaqiang_rootcause_path)
    factor_governance_human_summary = _build_factor_governance_human_summary(factor_governance_payload)
    intervention_summary = _build_stock_selection_intervention_summary(
        quality_payload=payload,
        factor_governance_human_summary=factor_governance_human_summary,
        repair_payload=selector_quality_repair_payload,
        repair_path=selector_quality_repair_path,
    )
    selector_acceptance_protocol = (
        selector_quality_repair_payload.get("acceptance_protocol")
        if isinstance(selector_quality_repair_payload, dict) and isinstance(selector_quality_repair_payload.get("acceptance_protocol"), dict)
        else {}
    )
    selector_acceptance_summary = (
        selector_quality_repair_payload.get("acceptance_summary")
        if isinstance(selector_quality_repair_payload, dict) and isinstance(selector_quality_repair_payload.get("acceptance_summary"), dict)
        else {}
    )
    selector_acceptance_rows = (
        ((selector_acceptance_summary.get("weighted_money_layer") or {}).get("by_trader") or [])
        if isinstance(selector_acceptance_summary, dict)
        else []
    )
    paired_control_plan = (
        selector_quality_repair_payload.get("paired_control_plan")
        if isinstance(selector_quality_repair_payload, dict) and isinstance(selector_quality_repair_payload.get("paired_control_plan"), dict)
        else {}
    )
    reference_classification = (
        selector_quality_repair_payload.get("reference_classification")
        if isinstance(selector_quality_repair_payload, dict)
        and isinstance(selector_quality_repair_payload.get("reference_classification"), dict)
        else {}
    )
    retrain_result = (
        selector_quality_repair_payload.get("retrain_result")
        if isinstance(selector_quality_repair_payload, dict) and isinstance(selector_quality_repair_payload.get("retrain_result"), dict)
        else {}
    )
    training_parameter_snapshot = (
        retrain_result.get("training_parameter_snapshot")
        if isinstance(retrain_result.get("training_parameter_snapshot"), dict)
        else {}
    )
    selector_scope_by_trader = (
        retrain_result.get("feature_scope_by_trader")
        if isinstance(retrain_result.get("feature_scope_by_trader"), dict)
        else training_parameter_snapshot.get("feature_scope_by_trader")
        if isinstance(training_parameter_snapshot.get("feature_scope_by_trader"), dict)
        else {}
    )
    selector_scope_details_by_trader = (
        retrain_result.get("feature_scope_details_by_trader")
        if isinstance(retrain_result.get("feature_scope_details_by_trader"), dict)
        else training_parameter_snapshot.get("feature_scope_details_by_trader")
        if isinstance(training_parameter_snapshot.get("feature_scope_details_by_trader"), dict)
        else {}
    )
    selector_scope_rows: list[dict[str, Any]] = []
    for trader_type, scope_id in dict(selector_scope_by_trader or {}).items():
        detail = selector_scope_details_by_trader.get(trader_type) if isinstance(selector_scope_details_by_trader, dict) else {}
        detail = detail if isinstance(detail, dict) else {}
        selector_scope_rows.append(
            {
                "trader_type": str(trader_type),
                "scope_id": str(scope_id or ""),
                "excluded_group_count": int(len(list(detail.get("excluded_feature_groups") or []))),
                "excluded_feature_count": int(len(list(detail.get("excluded_features") or []))),
                "fit_reason": str(detail.get("fit_reason") or ""),
                "expected_money_improvement": str(detail.get("expected_money_improvement") or ""),
                "risk_guardrail": str(detail.get("risk_guardrail") or ""),
            }
        )
    selector_scope_summary = {
        "reference_kind": str(reference_classification.get("reference_kind") or ""),
        "paired_control_enabled": bool(paired_control_plan.get("enabled")),
        "paired_control_role": str(paired_control_plan.get("paired_control_role") or ""),
        "paired_control_run_id": str(paired_control_plan.get("paired_control_run_id") or ""),
        "target_trader": str(paired_control_plan.get("target_trader") or ""),
        "target_traders": [str(item) for item in list(paired_control_plan.get("target_traders") or []) if str(item).strip()],
        "scope_decision_note": str(
            (
                (selector_quality_repair_payload.get("inputs") or {}).get("retrain_effective_feature_scope_spec_by_trader", {}).get(
                    "scope_decision_note"
                )
                if isinstance((selector_quality_repair_payload.get("inputs") or {}).get("retrain_effective_feature_scope_spec_by_trader"), dict)
                else ""
            )
            or training_parameter_snapshot.get("scope_decision_note")
            or ""
        ),
        "scope_evidence_run_ids": [
            str(item) for item in list(training_parameter_snapshot.get("scope_evidence_run_ids") or []) if str(item).strip()
        ],
    }
    selector_cache_root = selector_quality_repair_path.parent / "tmp" / "selector_quality_repair" / "shared_dataset_build_cache"
    selector_cache_rows: list[dict[str, Any]] = []
    selector_cache_total_size_bytes = 0
    if selector_cache_root.exists() and selector_cache_root.is_dir():
        for item in sorted(selector_cache_root.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
            if not item.is_dir():
                continue
            item_bytes = 0
            try:
                for root, _dirs, files in os.walk(item):
                    for file_name in files:
                        file_path = Path(root) / file_name
                        try:
                            item_bytes += int(file_path.stat().st_size)
                        except OSError:
                            continue
            except OSError:
                continue
            selector_cache_total_size_bytes += int(item_bytes)
            selector_cache_rows.append(
                {
                    "cache_key": str(item.name),
                    "size_bytes": int(item_bytes),
                }
            )
    paired_control_retention = (
        selector_quality_repair_payload.get("paired_control_retention")
        if isinstance(selector_quality_repair_payload, dict) and isinstance(selector_quality_repair_payload.get("paired_control_retention"), dict)
        else {}
    )
    selector_cache_summary = {
        "cache_root": str(selector_cache_root.as_posix()),
        "keep_run_count": int(
            ((selector_quality_repair_payload.get("inputs") or {}).get("paired_control_history_keep_runs") if isinstance(selector_quality_repair_payload, dict) else 0)
            or paired_control_retention.get("keep_run_count")
            or 0
        ),
        "cache_dir_count": int(len(selector_cache_rows)),
        "total_size_bytes": int(selector_cache_total_size_bytes),
        "rows": selector_cache_rows[:6],
        "pruned_shared_dataset_cache_dirs": list(paired_control_retention.get("pruned_shared_dataset_cache_dirs") or []),
        "kept_paired_control_run_ids": list(paired_control_retention.get("kept_paired_control_run_ids") or []),
    }
    homogeneity_section = (
        fix_jiaqiang_rootcause_payload.get("homogeneity_section")
        if isinstance(fix_jiaqiang_rootcause_payload, dict) and isinstance(fix_jiaqiang_rootcause_payload.get("homogeneity_section"), dict)
        else {}
    )
    divergence_facts = (
        homogeneity_section.get("trader_style_divergence_facts")
        if isinstance(homogeneity_section.get("trader_style_divergence_facts"), dict)
        else {}
    )
    divergence_readiness = (
        homogeneity_section.get("trader_style_divergence_review_readiness")
        if isinstance(homogeneity_section.get("trader_style_divergence_review_readiness"), dict)
        else {}
    )
    latest_signal_homogeneity = (
        homogeneity_section.get("latest_signal_homogeneity")
        if isinstance(homogeneity_section.get("latest_signal_homogeneity"), dict)
        else {}
    )
    homogeneity_summary = {
        "path": str(fix_jiaqiang_rootcause_path.as_posix()),
        "status": str((fix_jiaqiang_rootcause_payload or {}).get("status") or "missing"),
        "selector_divergence_status": str(divergence_facts.get("selector_divergence_status") or ""),
        "official_divergence_status": str(divergence_facts.get("official_divergence_status") or ""),
        "review_readiness_status": str(divergence_readiness.get("status") or ""),
        "summary_line": str(divergence_readiness.get("summary_line") or ""),
        "next_focus": str(divergence_readiness.get("next_focus") or ""),
        "official_latest_symbol_count_total": int(divergence_readiness.get("official_latest_symbol_count_total") or 0),
        "latest_informative_sample_as_of_date": str(divergence_readiness.get("latest_informative_sample_as_of_date") or ""),
        "latest_informative_sample_total_symbol_count": int(
            divergence_readiness.get("latest_informative_sample_total_symbol_count") or 0
        ),
        "avg_pairwise_jaccard": float(latest_signal_homogeneity.get("avg_pairwise_jaccard") or 0.0)
        if latest_signal_homogeneity
        else 0.0,
        "trader_count": int(latest_signal_homogeneity.get("trader_count") or 0),
    }

    def _build_structure_intent_summary(raw: dict[str, Any] | None) -> dict[str, Any]:
        if not isinstance(raw, dict):
            return {
                "status": "missing",
                "research_only": True,
                "formal_use_allowed": False,
                "path": str(structure_intent_live_latest.get("source_path") or structure_intent_path.as_posix()),
            }
        results = raw.get("results") if isinstance(raw.get("results"), dict) else {}
        score_acceptance = (
            results.get("score_acceptance_read") if isinstance(results.get("score_acceptance_read"), dict) else {}
        )
        score_rows = (
            score_acceptance.get("score_rows") if isinstance(score_acceptance.get("score_rows"), dict) else {}
        )
        artifacts = raw.get("artifacts") if isinstance(raw.get("artifacts"), dict) else {}
        summary_rows: dict[str, dict[str, Any]] = {}
        for score_name in (
            "pullback_quality",
            "startup_strength",
            "distribution_risk_score",
            "breakdown_risk_score",
        ):
            row = score_rows.get(score_name) if isinstance(score_rows.get(score_name), dict) else {}
            summary_rows[score_name] = {
                "high_bucket_sample_count": int(row.get("high_bucket_sample_count") or 0),
                "very_low_bucket_sample_count": int(row.get("very_low_bucket_sample_count") or 0),
                "mean_return_spread_5d_pct": row.get("mean_return_spread_5d_pct"),
                "path_stat_confidence": row.get("path_stat_confidence"),
                "path_stat_confidence_bucket": str(row.get("path_stat_confidence_bucket") or "unknown"),
            }
        return {
            "status": str(structure_intent_live_latest.get("status") or raw.get("status") or ""),
            "mode": str(raw.get("mode") or ""),
            "research_only": bool(raw.get("research_only", True)),
            "formal_use_allowed": bool(raw.get("formal_use_allowed", False)),
            "phase1c_allowed": bool(score_acceptance.get("phase1c_allowed", False)),
            "score_acceptance_status": str(score_acceptance.get("status") or ""),
            "window_count_ready": int(results.get("window_count_ready") or 0),
            "window_count_requested": int(results.get("window_count_requested") or 0),
            "coverage_ratio": raw.get("coverage_ratio"),
            "missing_required_features": list(raw.get("missing_required_features") or []),
            "quality_status": str(raw.get("quality_status") or ("ready" if bool(score_acceptance.get("phase1c_allowed", False)) else "degraded")),
            "producer_task_type": str(raw.get("producer_task_type") or ""),
            "producer_trace_id": str(raw.get("producer_trace_id") or ""),
            "report_last": str(artifacts.get("report_last") or ""),
            "manifest_last": str(artifacts.get("manifest_last") or ""),
            "score_rows": summary_rows,
            "path": str(structure_intent_live_latest.get("source_path") or structure_intent_path.as_posix()),
        }

    structure_intent_summary = _build_structure_intent_summary(structure_intent_payload)
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "path": str(path.as_posix()),
            "traders": [],
            "raw": None,
            "weekly_rollup_path": str(weekly_rollup_path.as_posix()),
            "weekly_rollup_status": str((weekly_rollup_payload or {}).get("status") or "missing"),
            "weekly_rollup_summary": dict((weekly_rollup_payload or {}).get("summary") or {}),
            "weekly_rollup_rows": list((weekly_rollup_payload or {}).get("weekly_rows") or []),
            "weekly_rollup_windows": list((weekly_rollup_payload or {}).get("window_summaries") or []),
            "regime_slice_path": str(regime_slice_path.as_posix()),
            "regime_slice_status": str((regime_slice_payload or {}).get("status") or "missing"),
            "regime_slice_summary": dict((regime_slice_payload or {}).get("summary") or {}),
            "regime_slice_kinds": list((regime_slice_payload or {}).get("kind_summaries") or []),
            "regime_slice_rows": list((regime_slice_payload or {}).get("slice_rows") or []),
            "factor_governance_path": str(factor_governance_path.as_posix()),
            "factor_governance_status": str((factor_governance_payload or {}).get("status") or "missing"),
            "factor_governance_summary": dict((factor_governance_payload or {}).get("summary") or {}),
            "factor_governance_groups": list((factor_governance_payload or {}).get("group_rollups") or []),
            "factor_governance_details": list((factor_governance_payload or {}).get("detail_rows") or []),
            "factor_governance_human_summary": factor_governance_human_summary,
            "structure_intent_summary": structure_intent_summary,
            "selector_quality_repair_path": str(selector_quality_repair_path.as_posix()),
            "selector_quality_repair_status": str((selector_quality_repair_payload or {}).get("status") or "missing"),
            "selector_acceptance_protocol": dict(selector_acceptance_protocol or {}),
            "selector_acceptance_summary": dict(selector_acceptance_summary or {}),
            "selector_acceptance_rows": list(selector_acceptance_rows or []),
            "selector_scope_summary": dict(selector_scope_summary or {}),
            "selector_scope_rows": list(selector_scope_rows or []),
            "selector_cache_summary": dict(selector_cache_summary or {}),
            "intervention_summary": intervention_summary,
            "homogeneity_summary": dict(homogeneity_summary or {}),
        }

    by_trader = payload.get("by_trader") if isinstance(payload.get("by_trader"), dict) else {}
    trader_rows: list[dict[str, Any]] = []
    horizon_rows: list[dict[str, Any]] = []
    feature_group_rows: list[dict[str, Any]] = []
    for trader_type, trader_payload in by_trader.items():
        if not isinstance(trader_payload, dict):
            continue
        pool = trader_payload.get("candidate_pool_stats") if isinstance(trader_payload.get("candidate_pool_stats"), dict) else {}
        ic_map = trader_payload.get("rank_ic_by_horizon") if isinstance(trader_payload.get("rank_ic_by_horizon"), dict) else {}
        decile_map = (
            trader_payload.get("decile_spread_by_horizon")
            if isinstance(trader_payload.get("decile_spread_by_horizon"), dict)
            else {}
        )
        topk_map = (
            trader_payload.get("topk_quality_by_horizon")
            if isinstance(trader_payload.get("topk_quality_by_horizon"), dict)
            else {}
        )
        feature_group_map = (
            trader_payload.get("feature_group_ic_by_horizon")
            if isinstance(trader_payload.get("feature_group_ic_by_horizon"), dict)
            else {}
        )
        trader_rows.append(
            {
                "trader_type": str(trader_type),
                "coverage_days": int(pool.get("coverage_days") or 0),
                "avg_candidate_count": float(pool.get("avg_candidate_count") or 0.0),
                "min_candidate_count": int(pool.get("min_candidate_count") or 0),
                "max_candidate_count": int(pool.get("max_candidate_count") or 0),
                "ic_decay_summary": str(trader_payload.get("ic_decay_summary") or ""),
            }
        )
        for horizon_key, ic_payload in ic_map.items():
            if not isinstance(ic_payload, dict):
                continue
            decile_payload = decile_map.get(horizon_key) if isinstance(decile_map.get(horizon_key), dict) else {}
            topk_payload = topk_map.get(horizon_key) if isinstance(topk_map.get(horizon_key), dict) else {}
            horizon_rows.append(
                {
                    "trader_type": str(trader_type),
                    "horizon": str(horizon_key),
                    "rank_ic_mean": float(ic_payload.get("rank_ic_mean") or 0.0),
                    "ic_ir": float(ic_payload.get("ic_ir") or 0.0),
                    "positive_rate": float(ic_payload.get("positive_rate") or 0.0),
                    "coverage": float(ic_payload.get("coverage") or 0.0),
                    "sample_days": int(ic_payload.get("sample_days") or 0),
                    "decile_spread": float(decile_payload.get("spread") or 0.0),
                    "topk_avg_return": float(topk_payload.get("avg_return") or 0.0),
                    "topk_q10_return": float(topk_payload.get("q10_return") or 0.0),
                    "topk_max_loss": float(topk_payload.get("max_loss") or 0.0),
                }
            )
        for horizon_key, group_payload in feature_group_map.items():
            if not isinstance(group_payload, dict):
                continue
            for group_name, summary in group_payload.items():
                if not isinstance(summary, dict):
                    continue
                feature_group_rows.append(
                    {
                        "trader_type": str(trader_type),
                        "horizon": str(horizon_key),
                        "group_name": str(group_name),
                        "feature_count": int(summary.get("feature_count") or 0),
                        "rank_ic_mean": float(summary.get("rank_ic_mean") or 0.0),
                        "ic_ir": float(summary.get("ic_ir") or 0.0),
                        "positive_rate": float(summary.get("positive_rate") or 0.0),
                    }
                )

    def _sorted_horizon_keys(raw_keys: list[str]) -> list[str]:
        def _sort_key(text: str) -> tuple[int, str]:
            digits = "".join(ch for ch in str(text or "") if ch.isdigit())
            return (int(digits or 0), str(text or ""))

        deduped = []
        seen: set[str] = set()
        for item in list(raw_keys or []):
            text = str(item or "").strip()
            if not text or text in seen:
                continue
            seen.add(text)
            deduped.append(text)
        return sorted(deduped, key=_sort_key)

    def _build_source_human_summary(
        *,
        source: str,
        execution_mode: str,
        feature_group_supported: bool,
        missing_horizons: list[str],
    ) -> dict[str, Any]:
        source_text = str(source or "").strip()
        execution_text = str(execution_mode or "").strip()
        if source_text == "candidate_history_live_scores":
            return {
                "source_label": "live 候选历史",
                "primary_question": "最近线上候选排序有没有信息含量",
                "usage_hint": "先看这份，适合判断最近真实候选池是不是越来越会选股。",
                "feature_group_hint": (
                    "这类来源通常只有分数和未来收益，没有完整特征矩阵，所以一般不支持特征组 IC。"
                    if not feature_group_supported
                    else "这类来源当前已带到特征组 IC。"
                ),
                "horizon_hint": (
                    "latest 如果暂时缺少 "
                    + " / ".join(missing_horizons)
                    + "，通常表示未来收益窗口还没走满、sample_days 不够，不表示这些 horizon 被废弃。"
                    if missing_horizons
                    else "当前 canonical horizon 都已有样本。"
                ),
                "execution_mode_label": execution_text,
            }
        if source_text in {"training_manifest_full_features", "ssot_cross_section_ranker_groups"}:
            return {
                "source_label": "training_manifest 全特征重建",
                "primary_question": "训练域全特征里哪组特征更有解释力",
                "usage_hint": "这类来源更适合看 feature_group_ic、训练域解释和历史研究，不等于线上最近候选质量。",
                "feature_group_hint": (
                    "这类来源通常带完整特征矩阵，更适合看特征组 IC。"
                    if feature_group_supported
                    else "这次来源虽然来自训练域，但当前仍没拿到可用的特征组 IC。"
                ),
                "horizon_hint": (
                    "如果缺少 "
                    + " / ".join(missing_horizons)
                    + "，先看该 horizon 的 sample_days，不要直接怀疑主链失效。"
                    if missing_horizons
                    else "当前 canonical horizon 都已有样本。"
                ),
                "execution_mode_label": execution_text,
            }
        return {
            "source_label": source_text or "unknown",
            "primary_question": "这份快照在回答哪类问题，需要结合 source 再判断",
            "usage_hint": "先看 source / execution_mode，再决定它更接近线上候选质量还是训练域解释。",
            "feature_group_hint": "特征组 IC 是否可用，要结合本次快照内容判断。",
            "horizon_hint": (
                "若缺少 " + " / ".join(missing_horizons) + "，先看 sample_days 是否不足。"
                if missing_horizons
                else "当前 canonical horizon 都已有样本。"
            ),
            "execution_mode_label": execution_text,
        }

    feature_set_lifecycle = get_stock_selection_feature_set_lifecycle(payload.get("feature_set_version"))
    canonical_horizon_keys = _sorted_horizon_keys(
        [f"{int(x)}d" for x in list(payload.get("canonical_horizons_days") or []) if str(x).strip()]
    )
    available_horizon_keys = _sorted_horizon_keys(
        [str(row.get("horizon") or "") for row in horizon_rows if int(row.get("sample_days") or 0) > 0]
    )
    missing_horizon_keys = [key for key in canonical_horizon_keys if key not in set(available_horizon_keys)]
    metadata = dict(payload.get("metadata") or {})
    feature_group_supported = not bool(str(metadata.get("feature_group_ic_unavailable_reason") or "").strip())
    source_human_summary = _build_source_human_summary(
        source=str(payload.get("source") or ""),
        execution_mode=str(payload.get("execution_mode") or ""),
        feature_group_supported=feature_group_supported,
        missing_horizons=missing_horizon_keys,
    )
    return {
        "status": "ready",
        "path": str(path.as_posix()),
        "weekly_rollup_path": str(weekly_rollup_path.as_posix()),
        "weekly_rollup_status": str((weekly_rollup_payload or {}).get("status") or "missing"),
        "weekly_rollup_summary": dict((weekly_rollup_payload or {}).get("summary") or {}),
        "weekly_rollup_rows": list((weekly_rollup_payload or {}).get("weekly_rows") or []),
        "weekly_rollup_windows": list((weekly_rollup_payload or {}).get("window_summaries") or []),
        "regime_slice_path": str(regime_slice_path.as_posix()),
        "regime_slice_status": str((regime_slice_payload or {}).get("status") or "missing"),
        "regime_slice_summary": dict((regime_slice_payload or {}).get("summary") or {}),
        "regime_slice_kinds": list((regime_slice_payload or {}).get("kind_summaries") or []),
        "regime_slice_rows": list((regime_slice_payload or {}).get("slice_rows") or []),
        "factor_governance_path": str(factor_governance_path.as_posix()),
        "factor_governance_status": str((factor_governance_payload or {}).get("status") or "missing"),
        "factor_governance_summary": dict((factor_governance_payload or {}).get("summary") or {}),
        "factor_governance_groups": list((factor_governance_payload or {}).get("group_rollups") or []),
        "factor_governance_details": list((factor_governance_payload or {}).get("detail_rows") or []),
        "factor_governance_human_summary": factor_governance_human_summary,
        "structure_intent_summary": structure_intent_summary,
        "selector_quality_repair_path": str(selector_quality_repair_path.as_posix()),
        "selector_quality_repair_status": str((selector_quality_repair_payload or {}).get("status") or "missing"),
        "selector_acceptance_protocol": dict(selector_acceptance_protocol or {}),
        "selector_acceptance_summary": dict(selector_acceptance_summary or {}),
        "selector_acceptance_rows": list(selector_acceptance_rows or []),
        "selector_scope_summary": dict(selector_scope_summary or {}),
        "selector_scope_rows": list(selector_scope_rows or []),
        "selector_cache_summary": dict(selector_cache_summary or {}),
        "intervention_summary": intervention_summary,
        "homogeneity_summary": dict(homogeneity_summary or {}),
        "generated_at": str(payload.get("generated_at") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "window_start": str(payload.get("window_start") or ""),
        "window_end": str(payload.get("window_end") or ""),
        "design_version": str(payload.get("design_version") or ""),
        "feature_set_version": str(payload.get("feature_set_version") or ""),
        "feature_set_lifecycle": str(feature_set_lifecycle.get("lifecycle") or "unknown"),
        "feature_set_history_only": bool(feature_set_lifecycle.get("history_only")),
        "label_family_version": str(payload.get("label_family_version") or ""),
        "training_profile_id": str(payload.get("training_profile_id") or ""),
        "execution_mode": str(payload.get("execution_mode") or ""),
        "source": str(payload.get("source") or ""),
        "canonical_horizons": canonical_horizon_keys,
        "available_horizons": available_horizon_keys,
        "missing_horizons": missing_horizon_keys,
        "source_human_summary": source_human_summary,
        "traders": trader_rows,
        "horizons": horizon_rows,
        "feature_groups": feature_group_rows,
        "metadata": metadata,
        "raw": payload,
    }


def build_profit_path_diagnostics_view_model(*, scene_type: str = "official_offline_eval_latest") -> dict[str, Any]:
    selected_scene = str(scene_type or "official_offline_eval_latest").strip() or "official_offline_eval_latest"
    scene_path = _resolve_project_file(
        f"runtime_data/profit_path_diagnostics_scene_last/{selected_scene}.json"
    )
    compat_path = _resolve_project_file("runtime_data/profit_path_diagnostics_last.json")
    path = (
        scene_path
        if scene_path.exists()
        else compat_path
        if selected_scene == "official_offline_eval_latest"
        else scene_path
    )
    history_dir = _resolve_project_file("runtime_data/profit_path_diagnostics_history")
    payload = _read_json_file(path)
    history_rows: list[dict[str, Any]] = []
    if history_dir.exists() and history_dir.is_dir():
        for item in sorted(history_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:5]:
            row = _read_json_file(item)
            if not isinstance(row, dict):
                continue
            if str(row.get("scene_type") or "") != selected_scene:
                continue
            summary = row.get("summary") if isinstance(row.get("summary"), dict) else {}
            history_rows.append(
                {
                    "generated_at": str(row.get("generated_at") or ""),
                    "scene_type": str(row.get("scene_type") or ""),
                    "window_end": str(row.get("window_end") or ""),
                    "status": str(row.get("status") or ""),
                    "headline": str(summary.get("headline") or ""),
                    "path": str(item.as_posix()),
                }
            )
    if not isinstance(payload, dict):
        return {
            "status": "missing",
            "path": str(path.as_posix()),
            "scene_path": str(scene_path.as_posix()),
            "compat_path": str(compat_path.as_posix()),
            "history_dir": str(history_dir.as_posix()),
            "selected_scene_type": selected_scene,
            "history_rows": history_rows,
            "team_value_add": {},
            "trader_style_authenticity": {},
            "buy_path_dilution": {},
            "seat_capacity_pressure": {},
            "behavior_quality_watch": {},
        }
    results = payload.get("results") if isinstance(payload.get("results"), dict) else {}
    return {
        "status": str(payload.get("status") or "ready"),
        "path": str(path.as_posix()),
        "scene_path": str(scene_path.as_posix()),
        "compat_path": str(compat_path.as_posix()),
        "history_dir": str(history_dir.as_posix()),
        "selected_scene_type": selected_scene,
        "generated_at": str(payload.get("generated_at") or ""),
        "scene_type": str(payload.get("scene_type") or ""),
        "scene_id": str(payload.get("scene_id") or ""),
        "as_of_date": str(payload.get("as_of_date") or ""),
        "window_end": str(payload.get("window_end") or ""),
        "summary": dict(payload.get("summary") or {}),
        "history_rows": history_rows,
        "team_value_add": dict(results.get("team_value_add") or {}),
        "trader_style_authenticity": dict(results.get("trader_style_authenticity") or {}),
        "buy_path_dilution": dict(results.get("buy_path_dilution") or {}),
        "seat_capacity_pressure": dict(results.get("seat_capacity_pressure") or {}),
        "behavior_quality_watch": dict(results.get("behavior_quality_watch") or {}),
        "missing_inputs": list(((payload.get("diagnostics") or {}).get("missing_inputs")) or []),
        "source_refs": dict(payload.get("source_refs") or {}),
        "raw": payload,
    }
