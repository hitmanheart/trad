"""
文件路径：zui/pages/cloud_review_settings_page.py
文件名：cloud_review_settings_page.py
文件职责：
- 提供云端只读归因的统一 provider 配置入口，避免多厂商 / 多模型 API 散落在不同页面；
- 支持测试连接、测试一次完整云端归因，以及人工触发正式场景归因；
- 只负责配置与状态查看，不在此页直接展示正式复盘结论正文。
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from zservices.preflight.readout.index_service import (
    describe_cloud_review_scene,
    get_cloud_review_scene_catalog,
    humanize_cloud_review_scene,
    resolve_cloud_review_producer_task_type,
)
from zservices.review.cloud_review_auto_service import (
    run_cloud_review_auto,
    test_cloud_review_provider_connection,
)
from zservices.review.cloud_review_provider_config_service import (
    CONFIG_PATH,
    build_cloud_review_provider_config_summary,
    create_cloud_review_provider_profile,
    delete_cloud_review_provider_profile,
    load_cloud_review_provider_config,
    save_cloud_review_provider_config,
    set_active_cloud_review_provider_profile,
)
from zui.base import ZBasePage

CLOUD_REVIEW_UI_RECOVERABLE_EXCEPTIONS = (
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    KeyError,
    AttributeError,
)


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        raw = path.read_text(encoding="utf-8")
        payload = json.loads(raw) if raw.strip() else None
        return payload if isinstance(payload, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _batch_request_purposes(batch_obj: dict[str, Any] | None) -> set[str]:
    results = (
        batch_obj.get("results_by_trader_type")
        if isinstance(batch_obj, dict) and isinstance(batch_obj.get("results_by_trader_type"), dict)
        else {}
    )
    purposes: set[str] = set()
    for node in results.values():
        if not isinstance(node, dict):
            continue
        planned = node.get("planned") if isinstance(node.get("planned"), dict) else {}
        meta = planned.get("meta") if isinstance(planned.get("meta"), dict) else {}
        purpose = str(meta.get("request_purpose") or "").strip().lower()
        if purpose:
            purposes.add(purpose)
    return purposes


def _formal_batch_priority(batch_obj: dict[str, Any] | None) -> int:
    purposes = _batch_request_purposes(batch_obj)
    if "periodic_scratch_challenger" in purposes:
        return 0
    if "same_pool_paired_control" in purposes:
        return 3
    if any(purpose.endswith("_same_day_current_formal_baseline_evidence") for purpose in purposes):
        return 2
    if purposes:
        return 1
    return 1


def _select_preferred_formal_batch(runtime_root: Path) -> tuple[Path, dict[str, Any] | None]:
    latest_path = runtime_root / "tmp" / "rl_training_batch_last.json"
    latest_payload = _read_json(latest_path)
    batch_dir = runtime_root / "tmp" / "rl_training_batch"
    candidates: list[tuple[int, float, Path, dict[str, Any]]] = []
    if batch_dir.exists():
        for path in batch_dir.glob("*.json"):
            payload = _read_json(path)
            if not isinstance(payload, dict):
                continue
            if str(payload.get("mode") or "").strip().lower() != "formal":
                continue
            try:
                mtime = path.stat().st_mtime
            except OSError:
                mtime = 0.0
            candidates.append((_formal_batch_priority(payload), mtime, path, payload))
    if isinstance(latest_payload, dict):
        selected_path = latest_path
        selected_payload = latest_payload
        if candidates:
            candidates.sort(key=lambda item: (item[0], -item[1]))
            best_priority, _, best_path, best_payload = candidates[0]
            if best_priority < _formal_batch_priority(latest_payload):
                selected_path = best_path
                selected_payload = best_payload
        return selected_path, selected_payload
    if candidates:
        candidates.sort(key=lambda item: (item[0], -item[1]))
        _, _, best_path, best_payload = candidates[0]
        return best_path, best_payload
    return latest_path, latest_payload


def _list_scene_history_rows(*, review_root: Path, scene: str, limit: int = 5) -> list[dict[str, Any]]:
    scene_dir = review_root / "cloud_review_scene_history" / str(scene or "")
    if not scene_dir.exists():
        return []
    rows: list[dict[str, Any]] = []
    for path in sorted(scene_dir.glob("*.json"), reverse=True)[: max(int(limit), 1)]:
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        primary = payload.get("primary_cause") if isinstance(payload.get("primary_cause"), dict) else {}
        rows.append(
            {
                "generated_at": str(payload.get("generated_at") or ""),
                "as_of_date": str(payload.get("as_of_date") or ""),
                "window_end": str(payload.get("window_end") or ""),
                "status": str(payload.get("status") or ""),
                "guard_grade": str(payload.get("guard_grade") or ""),
                "primary_cause": str(primary.get("summary") or primary.get("code") or ""),
                "path": str(path.as_posix()),
            }
        )
    return rows


def _scene_options() -> list[dict[str, str]]:
    return get_cloud_review_scene_catalog()


def _humanize_scene(scene: str) -> str:
    return humanize_cloud_review_scene(scene)


def _describe_scene(scene: str) -> str:
    return describe_cloud_review_scene(scene)


def _format_scene_option(scene: str) -> str:
    label = _humanize_scene(scene)
    description = _describe_scene(scene)
    return f"{label}｜{description}" if description else label


_STATUS_FIELD_SPECS: tuple[tuple[str, str, str], ...] = (
    ("status", "状态", "这次最近一次云端归因投递的结果。"),
    ("review_scene", "归因场景", "说明这次归因是在看哪类业务问题。"),
    ("scene_label", "场景中文名", "给人看的场景名称，帮助快速理解这次归因在分析什么。"),
    ("as_of_date", "归因日期", "这次归因主要对应的业务日期。"),
    ("window_type", "窗口类型", "说明它看的是单次案卷还是一段时间窗口。"),
    ("window_start", "窗口开始", "如果是窗口归因，这里表示开始时间。"),
    ("window_end", "窗口结束", "如果是窗口归因，这里表示结束时间。"),
    ("producer_task_type", "来源任务", "说明这份归因是谁触发出来的。"),
    ("evidence_level", "证据级别", "说明它主要依据的是正式、纸面还是离线训练证据。"),
    ("active_profile", "当前云端 AI", "这次发送实际使用了哪个 provider profile。"),
    ("provider_kind", "接口类型", "说明走的是哪种云端 API 协议。"),
    ("model", "模型名称", "这次发送实际调用的云端模型。"),
    ("auto_send_enabled", "自动发送开关", "说明当时系统是否允许自动触发云端归因。"),
    ("provider_status_code", "云端返回码", "云端接口返回的状态码，帮助判断是不是网络/接口层失败。"),
    ("message", "补充说明", "失败、跳过或异常时，给出更直接的人话解释。"),
    ("generated_at", "生成时间", "这条最近状态写入本地的时间。"),
)

_AUTO_SEND_SCENES: tuple[str, ...] = (
    "governance_case",
    "training_post_eval",
    "paper_trading_window",
)

_PROFILE_COLUMN_LABELS: dict[str, str] = {
    "当前使用": "当前使用",
    "profile_id": "Profile ID",
    "标签": "标签",
    "provider_kind": "接口类型",
    "模型": "模型名称",
    "已启用": "已启用",
    "密钥来源": "密钥来源",
    "密钥": "密钥掩码",
}

_SCENE_HISTORY_COLUMN_LABELS: dict[str, str] = {
    "generated_at": "生成时间",
    "as_of_date": "归因日期",
    "window_end": "窗口终点",
    "status": "状态",
    "guard_grade": "保护等级",
    "primary_cause": "主因摘要",
    "path": "来源文件",
}

_PROFILE_KIND_LABELS: dict[str, str] = {
    "openai_responses": "OpenAI Responses",
    "anthropic_messages": "Anthropic Messages",
}

_API_KEY_SOURCE_LABELS: dict[str, str] = {
    "env_ref": "来自环境变量引用",
    "env_ref_missing": "环境变量未解析到真实值",
    "env_ref_invalid": "环境变量名非法",
    "legacy_inline_secret": "旧版明文密钥",
    "unknown": "未知",
}

_CLOUD_STATUS_LABELS: dict[str, str] = {
    "ok": "成功",
    "auto_send_disabled": "自动发送关闭，已跳过",
    "profile_disabled": "当前 Profile 被禁用",
    "duplicate_source_skipped": "同一来源已处理，自动跳过",
    "provider_request_failed": "云端请求失败",
    "provider_response_parse_failed": "云端返回无法解析",
    "missing_required_inputs": "上游材料不完整",
    "invalid_cloud_review_response": "云端返回格式不符合约定",
    "success": "成功",
    "completed": "已完成",
    "failed": "失败",
    "error": "错误",
    "unknown": "未知",
}


def _format_status_value(key: str, value: object) -> str:
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true（是）" if value else "false（否）"
    if isinstance(value, (list, dict)):
        try:
            return json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError, OverflowError):
            return str(value)
    text = str(value).strip()
    if not text:
        return "-"
    if key == "review_scene":
        return f"{text}（{_humanize_scene(text)}）"
    if key == "status":
        human = _CLOUD_STATUS_LABELS.get(text)
        return f"{text}（{human}）" if human else text
    return text


def _humanize_cloud_status(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "-"
    return _CLOUD_STATUS_LABELS.get(text, text)


def _humanize_provider_kind(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "-"
    return _PROFILE_KIND_LABELS.get(text, text)


def _humanize_api_key_source(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "-"
    return _API_KEY_SOURCE_LABELS.get(text, text)


def _build_delivery_status_rows(payload: dict[str, Any] | None) -> list[dict[str, str]]:
    if not isinstance(payload, dict):
        return []
    rows: list[dict[str, str]] = []
    for field_name, zh_name, desc in _STATUS_FIELD_SPECS:
        rows.append(
            {
                "字段名": field_name,
                "中文名": zh_name,
                "说明": desc,
                "值": _format_status_value(field_name, payload.get(field_name)),
            }
        )
    return rows


def _build_delivery_notice(payload: dict[str, Any] | None) -> dict[str, str] | None:
    if not isinstance(payload, dict):
        return None
    status = str(payload.get("status") or "").strip()
    if not status:
        return None
    generated_at = _format_time_like(payload.get("generated_at"))
    as_of_date = _format_time_like(payload.get("as_of_date"))
    scene = str(payload.get("review_scene") or "").strip()
    scene_label = str(payload.get("scene_label") or "").strip() or _humanize_scene(scene)
    provider_code = str(payload.get("provider_status_code") or "").strip()
    message = str(payload.get("message") or "").strip()
    model = str(payload.get("model") or "").strip()
    profile = str(payload.get("active_profile") or "").strip()
    status_text = _format_status_value("status", status)

    level = "info"
    if status == "ok":
        level = "success"
    elif status in {
        "provider_request_failed",
        "provider_response_parse_failed",
        "missing_required_inputs",
        "invalid_cloud_review_response",
    }:
        level = "warning"

    parts = [
        f"最近自动发送状态：{status_text}",
        f"发送记录时间：{generated_at}",
        f"归因日期：{as_of_date}",
        f"场景：{scene_label or '-'}",
    ]
    if provider_code:
        parts.append(f"云端返回码：{provider_code}")
    if profile:
        parts.append(f"云端 AI：{profile}")
    if model:
        parts.append(f"模型：{model}")

    detail = " / ".join(parts)
    if message:
        detail = f"{detail}\n\n失败信息：{message}"
    return {"level": level, "text": detail}


def _build_auto_send_help_text() -> str:
    auto_scene_labels = [
        f"{scene}（{_humanize_scene(scene)}）"
        for scene in _AUTO_SEND_SCENES
    ]
    return (
        "开启后，系统会在“上游材料刚生成且是新窗口”时自动尝试发送云端归因。\n"
        f"当前自动场景：{', '.join(auto_scene_labels)}。\n"
        "真正自动发送还必须同时满足：当前 active_profile 已启用、上游正式材料已生成、同一 source_signature（同一份来源窗口签名）还没处理过。\n"
        "如果材料没变化，系统会自动跳过，避免重复发同一份内容。"
    )


def _parse_time_like(value: object) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            return datetime.fromisoformat(text + "T00:00:00")
        if len(text) == 8 and text.isdigit():
            return datetime.strptime(text, "%Y%m%d")
        normalized = text.replace("Z", "+00:00")
        return datetime.fromisoformat(normalized)
    except (TypeError, ValueError):
        return None


def _format_time_like(value: object) -> str:
    parsed = _parse_time_like(value)
    if parsed is not None:
        return parsed.strftime("%Y-%m-%d %H:%M") if parsed.hour or parsed.minute or parsed.second else parsed.strftime("%Y-%m-%d")
    text = str(value or "").strip()
    return text or "-"


def _path_mtime_value(path: Path) -> float | None:
    try:
        return float(path.stat().st_mtime) if path.exists() else None
    except (OSError, ValueError):
        return None


def _path_mtime_display(path: Path) -> str:
    ts = _path_mtime_value(path)
    if ts is None:
        return "-"
    try:
        return datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except (OSError, OverflowError, ValueError):
        return "-"


def _first_present(payload: dict[str, Any] | None, *keys: str) -> str:
    if not isinstance(payload, dict):
        return ""
    for key in keys:
        value = payload.get(key)
        if str(value or "").strip():
            return str(value)
    return ""


def _semantic_sort_value(path: Path | None, payload: dict[str, Any] | None, *keys: str) -> float | None:
    semantic_text = _first_present(payload, *keys)
    semantic_dt = _parse_time_like(semantic_text)
    if semantic_dt is not None:
        try:
            return float(semantic_dt.timestamp())
        except (OSError, OverflowError, ValueError):
            pass
    if isinstance(path, Path):
        return _path_mtime_value(path)
    return None


def _scene_upstream_spec(*, runtime_root: Path, review_root: Path, scene: str) -> dict[str, Any]:
    if scene == "governance_case":
        path = review_root / "review_case_pack_last.json"
        payload = _read_json(path)
        return {
            "label": "治理案卷",
            "path": path,
            "payload": payload,
            "display_time": _first_present(payload, "generated_at", "as_of_date"),
            "ready": bool(path.exists() and isinstance(payload, dict)),
            "status": str((payload or {}).get("status") or ""),
        }
    if scene == "live_plan_case":
        path = runtime_root / "trading_plan_brief_last.json"
        payload = _read_json(path)
        return {
            "label": "正式计划摘要",
            "path": path,
            "payload": payload,
            "display_time": _first_present(payload, "as_of_date", "generated_at"),
            "ready": bool(path.exists() and isinstance(payload, dict)),
            "status": str((payload or {}).get("status") or ""),
        }
    if scene == "training_post_eval":
        path, payload = _select_preferred_formal_batch(runtime_root)
        if not isinstance(payload, dict):
            path = runtime_root / "tmp" / "rl_manual_compat_training_last.json"
            payload = _read_json(path)
        if not isinstance(payload, dict):
            path = runtime_root / "tmp" / "rl_high_budget_training_last.json"
            payload = _read_json(path)
        status = str((payload or {}).get("status") or "")
        return {
            "label": "最近正式训练批次结果",
            "path": path,
            "payload": payload,
            "display_time": _first_present(payload, "finished_at_utc", "started_at_utc"),
            "ready": bool(path.exists() and isinstance(payload, dict) and status in {"success", "completed", "finished", "ok"}),
            "status": status,
        }
    if scene == "paper_trading_window":
        path = runtime_root / "paper_trading_last.json"
        payload = _read_json(path)
        status = str((payload or {}).get("status") or "")
        return {
            "label": "纸面交易窗口",
            "path": path,
            "payload": payload,
            "display_time": _first_present(payload, "window_end", "generated_at"),
            "ready": bool(path.exists() and isinstance(payload, dict) and str((payload or {}).get("window_end") or "").strip() and status == "ok"),
            "status": status,
        }
    if scene == "live_trading_window":
        path = review_root / "review_case_pack_last.json"
        payload = _read_json(path)
        return {
            "label": "治理案卷（当前共用，真实交易窗口 SSOT 待独立）",
            "path": path,
            "payload": payload,
            "display_time": _first_present(payload, "generated_at", "as_of_date"),
            "ready": False,
            "status": str((payload or {}).get("status") or ""),
        }
    return {
        "label": "未识别上游",
        "path": runtime_root / "missing.json",
        "payload": None,
        "display_time": "",
        "ready": False,
        "status": "",
    }


def _build_scene_workbench_rows(*, runtime_root: Path, review_root: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in _scene_options():
        scene = str(item.get("scene") or "")
        trigger_mode = str(item.get("trigger_mode") or "")
        scene_last_path = review_root / "cloud_review_scene_last" / f"{scene}.json"
        scene_last = _read_json(scene_last_path)
        receipt_path = review_root / "cloud_review_auto_scene_receipts" / f"{scene}.json"
        receipt = _read_json(receipt_path)
        upstream = _scene_upstream_spec(runtime_root=runtime_root, review_root=review_root, scene=scene)
        upstream_path = Path(upstream.get("path")) if upstream.get("path") else None
        upstream_mtime = _semantic_sort_value(upstream_path, upstream.get("payload"), "window_end", "as_of_date", "finished_at_utc", "generated_at", "started_at_utc")
        scene_last_mtime = _semantic_sort_value(scene_last_path, scene_last, "window_end", "as_of_date", "generated_at")
        receipt_mtime = _semantic_sort_value(receipt_path, receipt, "result_window_end", "result_as_of_date", "generated_at")
        latest_consumed_mtime = max([x for x in [scene_last_mtime, receipt_mtime] if x is not None], default=None)

        recommend = False
        recommend_reason = "暂不建议（已是最新）"
        if scene == "live_trading_window":
            recommend_reason = "暂不建议（真实交易窗口独立上游 SSOT 尚未接好）"
        elif upstream_mtime is None:
            recommend_reason = "暂不建议（还没有可用上游数据）"
        elif not bool(upstream.get("ready")) and scene in {"training_post_eval", "paper_trading_window"}:
            recommend_reason = f"暂不建议（上游状态={str(upstream.get('status') or 'unknown')}）"
        elif latest_consumed_mtime is None:
            recommend = True
            recommend_reason = "建议（有上游数据，但该场景还没正式归因过）"
        elif upstream_mtime > latest_consumed_mtime + 1e-6:
            recommend = True
            recommend_reason = "建议（上游数据比最近场景归因更新）"

        scene_last_status = str((scene_last or {}).get("status") or "")
        scene_last_time = _first_present(scene_last, "window_end", "as_of_date", "generated_at")
        latest_summary = "暂无"
        if isinstance(scene_last, dict):
            latest_summary = (
                f"{_humanize_cloud_status(scene_last_status)} / "
                f"{_format_time_like(scene_last_time)}"
            )
        elif isinstance(receipt, dict):
            latest_summary = (
                f"{_humanize_cloud_status(receipt.get('result_status'))}"
                f" / {_format_time_like(receipt.get('result_window_end') or receipt.get('generated_at'))}"
            )

        upstream_display = upstream.get("display_time") or _path_mtime_display(upstream_path) if isinstance(upstream_path, Path) else "-"
        rows.append(
            {
                "scene": scene,
                "label": str(item.get("label") or scene),
                "description": str(item.get("description") or ""),
                "trigger_mode_label": "自动 + 手动" if trigger_mode == "auto_and_manual" else "手动",
                "latest_summary": latest_summary,
                "upstream_label": str(upstream.get("label") or "-"),
                "upstream_display": _format_time_like(upstream_display),
                "recommend_text": recommend_reason,
                "recommend": recommend,
            }
        )
    return rows


class CloudReviewSettingsPage(ZBasePage):
    def __init__(self) -> None:
        super().__init__(page_name="cloud_review_settings", title="☁️ 云端归因")

    def _initialize_impl(self) -> None:
        pass

    def _start_impl(self) -> None:
        pass

    def _stop_impl(self) -> None:
        pass

    def render_content(self) -> None:
        runtime_root = Path("runtime_data")
        review_root = runtime_root / "review"
        st.info(
            "本页只负责云端只读归因的 provider、测试连接、测试态完整归因，以及正式人工补跑入口；"
            "云端结果默认只读，不自动改正式交易计划、晋级或参数。"
        )

        scene_values = _scene_options()
        formal_cloud_review = _read_json(review_root / "cloud_review_last.json")
        formal_delivery = _read_json(review_root / "cloud_review_delivery_last.json")

        st.subheader("全局最近一次正式云端归因")
        if isinstance(formal_cloud_review, dict):
            st.write(
                "；".join(
                    [
                        f"场景={_humanize_scene(str(formal_cloud_review.get('review_scene') or ''))}",
                        f"证据级别={str(formal_cloud_review.get('evidence_level') or '-')}",
                        f"保护等级={str(formal_cloud_review.get('guard_grade') or '-')}",
                        f"归因日期={_format_time_like(formal_cloud_review.get('as_of_date'))}",
                    ]
                )
            )
            scene_desc = _describe_scene(str(formal_cloud_review.get("review_scene") or ""))
            if scene_desc:
                st.write(f"场景说明：{scene_desc}")
            primary = formal_cloud_review.get("primary_cause") if isinstance(formal_cloud_review.get("primary_cause"), dict) else {}
            if str(primary.get("summary") or "").strip():
                st.write(f"- 主因：{str(primary.get('summary') or '')}")
            for item in list(formal_cloud_review.get("attribution_breakdown") or [])[:3]:
                if not isinstance(item, dict):
                    continue
                st.write(
                    f"- 归因：{str(item.get('summary') or item.get('code') or '')}"
                    f"（权重={str(item.get('weight') or '-')}）"
                )
            for rec in list(formal_cloud_review.get("recommendations") or [])[:3]:
                if str(rec).strip():
                    st.write(f"- 建议：{str(rec)}")
        else:
            st.info("暂无正式云端归因正文。")
        delivery_notice = _build_delivery_notice(formal_delivery)
        if isinstance(delivery_notice, dict):
            notice_text = str(delivery_notice.get("text") or "")
            notice_level = str(delivery_notice.get("level") or "info")
            if notice_level == "success":
                st.success(notice_text)
            elif notice_level == "warning":
                st.warning(notice_text)
            else:
                st.info(notice_text)

        st.subheader("场景工作台（按场景看、按场景补触发）")
        st.write("这块回答 4 件事：每个场景最近有没有正式结果、上游数据是否已更新、现在是否建议补触发、以及独立的手动触发入口。")
        workbench_rows = _build_scene_workbench_rows(runtime_root=runtime_root, review_root=review_root)
        header_cols = st.columns([1.5, 1.6, 2.4, 1.2, 2.0, 1.8, 2.4, 1.2])
        header_titles = ["场景代号", "中文名称", "一句话说明", "触发方式", "最近正式结果", "上游最新数据", "是否建议触发", "操作"]
        for col, title in zip(header_cols, header_titles, strict=False):
            col.markdown(f"**{title}**")

        for row in workbench_rows:
            cols = st.columns([1.5, 1.6, 2.4, 1.2, 2.0, 1.8, 2.4, 1.2])
            cols[0].markdown(f"`{row['scene']}`")
            cols[1].write(str(row["label"]))
            cols[2].write(str(row["description"]))
            cols[3].write(str(row["trigger_mode_label"]))
            cols[4].write(str(row["latest_summary"]))
            cols[5].write(f"{str(row['upstream_label'])} / {str(row['upstream_display'])}")
            cols[6].write(str(row["recommend_text"]))
            if cols[7].button("手动触发", key=f"cloud_review_trigger_{row['scene']}", use_container_width=True):
                result = run_cloud_review_auto(
                    review_scene=str(row["scene"]),
                    producer_task_type=resolve_cloud_review_producer_task_type(str(row["scene"])),
                    force=True,
                )
                st.session_state["cloud_review_manual_trigger_result"] = dict(result)
                st.session_state["cloud_review_manual_trigger_scene"] = str(row["scene"])
                st.rerun()

        manual_trigger_scene = str(st.session_state.get("cloud_review_manual_trigger_scene") or "")
        manual_trigger_result = st.session_state.get("cloud_review_manual_trigger_result")
        if manual_trigger_scene and isinstance(manual_trigger_result, dict):
            status = str(manual_trigger_result.get("status") or "unknown")
            if status == "ok":
                st.success(f"场景“{_humanize_scene(manual_trigger_scene)}”手动触发成功。")
            else:
                st.warning(
                    f"场景“{_humanize_scene(manual_trigger_scene)}”手动触发状态：{_humanize_cloud_status(status)}"
                )
            st.json(manual_trigger_result)

        st.subheader("按场景查看最近历史（给未来 AI 连续看演化）")
        selected_history_scene = st.selectbox(
            "查看哪个场景的历史",
            options=[str(item.get("scene") or "") for item in scene_values],
            format_func=_format_scene_option,
            index=0,
            key="cloud_review_history_scene",
        )
        st.write(f"场景说明：{_describe_scene(selected_history_scene)}")
        st.caption(f"场景 latest：`runtime_data/review/cloud_review_scene_last/{selected_history_scene}.json`")
        st.caption(f"场景 history：`runtime_data/review/cloud_review_scene_history/{selected_history_scene}/*.json`")
        scene_last = _read_json(review_root / "cloud_review_scene_last" / f"{selected_history_scene}.json")
        if isinstance(scene_last, dict):
            st.write(
                "- 当前 latest："
                + "；".join(
                    [
                        f"状态={_humanize_cloud_status(scene_last.get('status'))}",
                        f"归因日期={_format_time_like(scene_last.get('as_of_date'))}",
                        f"窗口终点={_format_time_like(scene_last.get('window_end'))}",
                        f"保护等级={str(scene_last.get('guard_grade') or '-')}",
                    ]
                )
            )
            scene_context = scene_last.get("scene_context") if isinstance(scene_last.get("scene_context"), dict) else {}
            target = (
                scene_context.get("training_review_target")
                if isinstance(scene_context.get("training_review_target"), dict)
                else {}
            )
            if selected_history_scene == "training_post_eval" and target:
                st.write(
                    "- 复盘对象："
                    + "；".join(
                        [
                            f"来源边界={str(target.get('source_boundary') or '-')}",
                            f"来源文件=`{str(target.get('source_path') or '')}`",
                        ]
                    )
                )
            research_hint = (
                scene_context.get("latest_research_training_hint")
                if isinstance(scene_context.get("latest_research_training_hint"), dict)
                else {}
            )
            if selected_history_scene == "training_post_eval" and bool(research_hint.get("is_newer_than_reviewed_training")):
                st.warning(
                    "该 training_post_eval 复盘没有覆盖更新的 research-only 训练："
                    f"Trader={','.join(str(x) for x in list(research_hint.get('completed_traders') or []) if str(x).strip()) or '-'}；"
                    f"来源文件=`{str(research_hint.get('source_path') or '')}`"
                )
        else:
            st.info("该场景还没有 latest 结果。")

        scene_history_rows = _list_scene_history_rows(review_root=review_root, scene=selected_history_scene, limit=5)
        if scene_history_rows:
            st.write("最近 5 次场景归因摘要")
            scene_history_df = pd.DataFrame(scene_history_rows).rename(columns=_SCENE_HISTORY_COLUMN_LABELS)
            if "状态" in scene_history_df.columns:
                scene_history_df["状态"] = scene_history_df["状态"].map(_humanize_cloud_status)
            for column in ["生成时间", "归因日期", "窗口终点"]:
                if column in scene_history_df.columns:
                    scene_history_df[column] = scene_history_df[column].map(_format_time_like)
            st.dataframe(scene_history_df, use_container_width=True, hide_index=True)
        else:
            st.info("该场景还没有历史记录。")

        receipt = _read_json(review_root / "cloud_review_auto_scene_receipts" / f"{selected_history_scene}.json")
        if isinstance(receipt, dict):
            st.write(
                "自动触发回执："
                + "；".join(
                    [
                        f"来源签名={str(receipt.get('source_signature') or '-')}",
                        f"结果状态={_humanize_cloud_status(receipt.get('result_status'))}",
                        f"结果窗口终点={_format_time_like(receipt.get('result_window_end'))}",
                    ]
                )
            )
        else:
            st.write("自动触发回执：该场景暂未形成自动触发回执，可能还没自动跑过。")

        config = load_cloud_review_provider_config()
        summary = build_cloud_review_provider_config_summary(config=config)
        profiles = config.get("profiles") if isinstance(config.get("profiles"), dict) else {}
        active_profile = str(config.get("active_profile") or "")
        profile_ids = list(profiles.keys())
        if not profile_ids:
            st.error("当前没有可用 provider profile。")
            return
        state_key = "cloud_review_selected_profile_id"
        selected_default = (
            str(st.session_state.get(state_key) or "")
            if str(st.session_state.get(state_key) or "") in profile_ids
            else (active_profile if active_profile in profile_ids else profile_ids[0])
        )
        active_index = profile_ids.index(selected_default) if selected_default in profile_ids else 0
        st.subheader("已保存的云端 AI")
        st.caption("人话：这里先看当前正式用的是谁、每个 Profile 是否启用、密钥是不是已正确从环境变量解析出来。")
        rows: list[dict[str, Any]] = []
        summary_profiles = summary.get("profiles") if isinstance(summary.get("profiles"), dict) else {}
        for profile_id in profile_ids:
            payload = profiles.get(profile_id) if isinstance(profiles.get(profile_id), dict) else {}
            summary_profile = (summary_profiles.get(profile_id) or {}) if isinstance(summary_profiles.get(profile_id), dict) else {}
            masked = summary_profile.get("api_key_masked")
            rows.append(
                {
                    "当前使用": "是" if profile_id == active_profile else "",
                    "profile_id": profile_id,
                    "标签": str(payload.get("label") or profile_id),
                    "provider_kind": _humanize_provider_kind(payload.get("provider_kind")),
                    "模型": str(payload.get("model") or ""),
                    "已启用": "是" if bool(payload.get("enabled", False)) else "否",
                    "密钥来源": _humanize_api_key_source(summary_profile.get("api_key_source")),
                    "密钥": str(masked or ""),
                }
            )
        st.dataframe(
            pd.DataFrame(rows).rename(columns=_PROFILE_COLUMN_LABELS),
            use_container_width=True,
            hide_index=True,
        )
        governance_warnings: list[str] = []
        for profile_id in profile_ids:
            summary_profile = (summary_profiles.get(profile_id) or {}) if isinstance(summary_profiles.get(profile_id), dict) else {}
            source = str(summary_profile.get("api_key_source") or "")
            env_name = str(summary_profile.get("api_key_env") or "")
            if source == "env_ref_missing" and env_name:
                governance_warnings.append(f"{profile_id}：环境变量 `{env_name}` 还没解析到真实值。")
            elif source == "env_ref_invalid" and env_name:
                governance_warnings.append(f"{profile_id}：环境变量引用 `{env_name}` 非法，请改成可用 env 名称。")
            if bool(summary_profile.get("legacy_inline_secret_present")):
                governance_warnings.append(f"{profile_id}：仍检测到旧版明文 `api_key` 历史痕迹，建议尽快保存一次完成清理。")
        if governance_warnings:
            st.warning("密钥治理提示：\n- " + "\n- ".join(governance_warnings))

        selected_profile_id = st.selectbox(
            "当前编辑的 Profile",
            options=profile_ids,
            index=active_index,
            format_func=lambda x: str(((profiles.get(x) or {}) if isinstance(profiles.get(x), dict) else {}).get("label") or x),
        )
        st.session_state[state_key] = selected_profile_id
        selected_profile = profiles.get(selected_profile_id) if isinstance(profiles.get(selected_profile_id), dict) else {}

        mg1, mg2, mg3 = st.columns(3)
        with mg1:
            if st.button("设为当前正式使用", use_container_width=True, disabled=selected_profile_id == active_profile):
                saved = set_active_cloud_review_provider_profile(profile_id=selected_profile_id)
                st.success(f"已切换当前正式 Profile：{saved.get('active_profile')}")
                st.rerun()
        with mg2:
            new_profile_id = st.text_input("新增 Profile ID", value="", key="cloud_review_new_profile_id")
        with mg3:
            new_profile_label = st.text_input("新增 Profile 标签", value="", key="cloud_review_new_profile_label")
        mg4, mg5 = st.columns(2)
        with mg4:
            if st.button("新增空白 Profile", use_container_width=True):
                try:
                    saved = create_cloud_review_provider_profile(
                        profile_id=new_profile_id,
                        label=new_profile_label or new_profile_id,
                    )
                    profile_ids_new = list((saved.get("profiles") or {}).keys()) if isinstance(saved.get("profiles"), dict) else []
                    st.session_state[state_key] = profile_ids_new[-1] if profile_ids_new else selected_profile_id
                    st.success("已新增空白 Profile。")
                    st.rerun()
                except CLOUD_REVIEW_UI_RECOVERABLE_EXCEPTIONS as exc:
                    st.error(f"新增失败：{exc}")
        with mg5:
            if st.button("复制当前 Profile", use_container_width=True):
                try:
                    saved = create_cloud_review_provider_profile(
                        profile_id=new_profile_id,
                        label=new_profile_label or f"{str(selected_profile.get('label') or selected_profile_id)} 副本",
                        template_profile_id=selected_profile_id,
                    )
                    profile_ids_new = list((saved.get("profiles") or {}).keys()) if isinstance(saved.get("profiles"), dict) else []
                    st.session_state[state_key] = profile_ids_new[-1] if profile_ids_new else selected_profile_id
                    st.success("已复制当前 Profile。")
                    st.rerun()
                except CLOUD_REVIEW_UI_RECOVERABLE_EXCEPTIONS as exc:
                    st.error(f"复制失败：{exc}")
        mg6, mg7 = st.columns(2)
        with mg6:
            can_delete_current = len(profile_ids) > 1
            if st.button("删除当前 Profile", use_container_width=True, disabled=not can_delete_current):
                try:
                    deleted = delete_cloud_review_provider_profile(profile_id=selected_profile_id)
                    next_profile_ids = (
                        list((deleted.get("profiles") or {}).keys())
                        if isinstance(deleted.get("profiles"), dict)
                        else []
                    )
                    st.session_state[state_key] = str(deleted.get("active_profile") or (next_profile_ids[0] if next_profile_ids else ""))
                    st.success(f"已删除 Profile：{selected_profile_id}")
                    st.rerun()
                except CLOUD_REVIEW_UI_RECOVERABLE_EXCEPTIONS as exc:
                    st.error(f"删除失败：{exc}")
        with mg7:
            if not len(profile_ids) > 1:
                st.write("至少保留 1 个 Provider Profile，最后一个不能删除。")
            elif selected_profile_id == active_profile:
                st.write("删除当前正式使用的 Profile 后，会自动切换到其余可用 Profile。")
            else:
                st.write("删除非当前正式 Profile，不影响 active_profile。")

        st.write(
            f"当前正式使用：`{active_profile}`；当前编辑：`{selected_profile_id}`。"
            " 保存编辑不会自动切换正式使用的 Provider。"
        )

        c1, c2, c3 = st.columns(3)
        with c1:
            auto_send_enabled = st.checkbox(
                "启用自动发送",
                value=bool(config.get("auto_send_enabled", False)),
                help=_build_auto_send_help_text(),
            )
            st.caption(_build_auto_send_help_text())
        with c2:
            history_keep_limit = st.number_input(
                "归因历史保留条数",
                min_value=1,
                max_value=500,
                value=int(config.get("history_keep_limit") or 100),
                step=1,
            )
        with c3:
            st.write("配置文件")
            st.code(str(summary.get("config_path") or CONFIG_PATH.as_posix()))

        enabled = st.checkbox(
            "当前 Profile 可用",
            value=bool(selected_profile.get("enabled", False)),
            key=f"cloud_review_enabled_{selected_profile_id}",
        )
        provider_kind = st.selectbox(
            "接口类型（provider_kind）",
            options=["openai_responses", "anthropic_messages"],
            index=0 if str(selected_profile.get("provider_kind") or "") != "anthropic_messages" else 1,
            format_func=_humanize_provider_kind,
            key=f"cloud_review_kind_{selected_profile_id}",
        )
        label = st.text_input(
            "Profile 标签",
            value=str(selected_profile.get("label") or ""),
            key=f"cloud_review_label_{selected_profile_id}",
        )
        base_url = st.text_input(
            "Base URL（接口根地址）",
            value=str(selected_profile.get("base_url") or ""),
            key=f"cloud_review_base_url_{selected_profile_id}",
        )
        model = st.text_input(
            "模型名称",
            value=str(selected_profile.get("model") or ""),
            key=f"cloud_review_model_{selected_profile_id}",
        )
        timeout_seconds = st.number_input(
            "超时秒数",
            min_value=5,
            max_value=300,
            value=int(selected_profile.get("timeout_seconds") or 45),
            step=1,
            key=f"cloud_review_timeout_{selected_profile_id}",
        )
        api_key_env = st.text_input(
            "API Key 环境变量名",
            value=str(selected_profile.get("api_key_env") or ""),
            key=f"cloud_review_api_key_env_{selected_profile_id}",
        )
        summary_profile = (
            ((summary.get("profiles") or {}).get(selected_profile_id) or {})
            if isinstance(summary.get("profiles"), dict)
            else {}
        )
        masked = summary_profile.get("api_key_masked")
        if masked:
            st.caption(
                f"当前解析到的密钥掩码：`{masked}`"
                f"（来源：{str(summary_profile.get('api_key_source') or 'unknown')}）"
            )
        source = str(summary_profile.get("api_key_source") or "")
        if source == "env_ref_missing" and str(api_key_env or "").strip():
            st.warning(
                f"当前 Profile 只保存了环境变量名 `{str(api_key_env).strip()}`，"
                "但运行时还没解析到真实值。请把真实 API Key 放到 `.env` 或容器环境变量。"
            )
        elif source == "env_ref_invalid" and str(api_key_env or "").strip():
            st.error(f"当前环境变量名 `{str(api_key_env).strip()}` 非法，请改成标准 env 名称。")
        st.write("这里填写环境变量名，不填写真实 API Key；真实值应放 `.env` 或容器环境变量。")
        if bool(selected_profile.get("api_key")):
            st.warning(
                "检测到旧版明文 `api_key` 历史配置。请把真实值迁到 `.env`，"
                "保存本页后会按新规则只保留 `api_key_env` 引用。"
            )

        if st.button("保存配置", type="primary", use_container_width=True):
            saved = save_cloud_review_provider_config(
                active_profile=active_profile,
                auto_send_enabled=bool(auto_send_enabled),
                history_keep_limit=int(history_keep_limit),
                profiles={
                    selected_profile_id: {
                        "label": label,
                        "provider_kind": provider_kind,
                        "base_url": base_url,
                        "api_key_env": api_key_env,
                        "model": model,
                        "timeout_seconds": int(timeout_seconds),
                        "enabled": bool(enabled),
                    }
                },
            )
            st.success("当前 profile 配置已保存。")
            st.write(
                f"当前正式 Profile=`{saved.get('active_profile')}`；"
                f"自动发送开关=`{_format_status_value('auto_send_enabled', saved.get('auto_send_enabled'))}`"
            )

        tc1, tc2 = st.columns(2)
        scene_values = _scene_options()
        selected_test_scene = st.selectbox(
            "测试归因场景",
            options=[str(item.get("scene") or "") for item in scene_values],
            format_func=_format_scene_option,
            index=0,
            key="cloud_review_test_scene",
        )
        st.write(f"测试场景说明：{_describe_scene(selected_test_scene)}")
        with tc1:
            if st.button("测试连接", use_container_width=True):
                result = test_cloud_review_provider_connection(force_profile_id=selected_profile_id)
                if str(result.get("status") or "") == "ok":
                    st.success("测试连接成功。")
                else:
                    st.error(f"测试连接失败：{_humanize_cloud_status(result.get('status'))}")
                st.json(result)
        with tc2:
            if st.button("测试一次完整云端归因", use_container_width=True):
                result = run_cloud_review_auto(
                    output_root=runtime_root / "test",
                    review_scene=selected_test_scene,
                    producer_task_type=resolve_cloud_review_producer_task_type(selected_test_scene),
                    force=True,
                )
                if str(result.get("status") or "") == "ok":
                    st.success("测试态完整云端归因成功。")
                else:
                    st.warning(f"测试态完整云端归因状态：{_humanize_cloud_status(result.get('status'))}")
                st.json(result)

        st.subheader("正式结果入口（给未来 AI 继续读）")
        st.code("runtime_data/review/cloud_review_last.json")
        st.code("runtime_data/review/cloud_review_history/*.json")
        st.code("runtime_data/review/cloud_review_scene_last/<scene>.json")
        st.code("runtime_data/review/cloud_review_scene_history/<scene>/*.json")

        st.subheader("最近状态")
        test_delivery = _read_json(Path("runtime_data") / "test" / "review" / "cloud_review_delivery_last.json")
        formal_status_rows = _build_delivery_status_rows(formal_delivery)
        test_status_rows = _build_delivery_status_rows(test_delivery)
        cc1, cc2 = st.columns(2)
        with cc1:
            st.write("正式态最近状态：最近一次正式云端归因到底是谁触发的、看哪类业务、结果成功还是跳过。")
            if formal_status_rows:
                st.dataframe(formal_status_rows, use_container_width=True, hide_index=True)
            else:
                st.info("暂无正式态 delivery 状态。")
        with cc2:
            st.write("测试态最近状态：最近一次测试态云端归因有没有真正发出，以及失败或跳过原因是什么。")
            if test_status_rows:
                st.dataframe(test_status_rows, use_container_width=True, hide_index=True)
            else:
                st.info("暂无测试态 delivery 状态。")


__all__ = ["CloudReviewSettingsPage"]
