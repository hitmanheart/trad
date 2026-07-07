"""
文件路径：zservices/review/cloud_review_auto_service.py
文件名：cloud_review_auto_service.py
文件职责：
- 承接 `P3-Lite Auto` 的正式自动云端只读归因闭环；
- 复用本地 `cloud_review_payload` 与 `cloud_review_reasoning` 契约，不再造第二套输入输出链；
- 当前第一实现只支持 `openai_responses` provider_kind（如 Pengui OpenAI-Response）。
"""

from __future__ import annotations

import json
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from zservices.preflight.cloud_review_payload_service import generate_cloud_review_payload
from zservices.review.cloud_review_provider_config_service import (
    build_cloud_review_provider_config_summary,
    load_cloud_review_provider_config,
    resolve_active_cloud_review_profile,
    resolve_cloud_review_api_key,
)
from zservices.review.cloud_review_reasoning_service import materialize_cloud_review_reasoning

SCHEMA_VERSION = "cloud_review_delivery_v1"
DEFAULT_OUTPUT_ROOT = Path("runtime_data")
_TMP_RESPONSE_FILE_NAME = "cloud_review_response_auto_last.json"
_SCENE_AUTO_TRIGGER_RECEIPTS_DIR = Path("review") / "cloud_review_auto_scene_receipts"
JsonDict = dict[str, object]
JsonRows = list[JsonDict]


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _dict_value(value: object) -> JsonDict:
    return {str(key): item for key, item in value.items()} if isinstance(value, dict) else {}


def _list_value(value: object) -> list[object]:
    return value if isinstance(value, list) else []


def _int_or_default(value: object, *, default: int) -> int:
    try:
        if isinstance(value, bool):
            return int(value)
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        if isinstance(value, (str, bytes, bytearray)):
            return int(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return default


def _safe_write_json(path: Path, payload: JsonDict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _trim_history_dir(history_dir: Path, max_keep: int) -> int:
    files = sorted([p for p in history_dir.glob("*.json") if p.is_file()])
    keep = max(1, int(max_keep))
    removed = 0
    for path in files[:-keep]:
        try:
            path.unlink()
            removed += 1
        except OSError:
            continue
    return removed


def _extract_response_text(payload: JsonDict) -> str:
    output = _list_value(payload.get("output"))
    parts: list[str] = []
    for item in output:
        if not isinstance(item, dict):
            continue
        content = _list_value(item.get("content"))
        for row in content:
            if not isinstance(row, dict):
                continue
            if str(row.get("type") or "") != "output_text":
                continue
            text = str(row.get("text") or "")
            if text:
                parts.append(text)
    return "\n".join([part for part in parts if part]).strip()


def _strip_json_fence(text: str) -> str:
    raw = str(text or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if len(lines) >= 3 and lines[-1].strip().startswith("```"):
            return "\n".join(lines[1:-1]).strip()
    return raw


def _parse_json_output(text: str) -> tuple[JsonDict | None, str | None]:
    cleaned = _strip_json_fence(text)
    if not cleaned:
        return None, "empty_response_text"
    try:
        payload = json.loads(cleaned)
        return (_dict_value(payload) if isinstance(payload, dict) else None), (
            None if isinstance(payload, dict) else "response_not_json_object"
        )
    except (json.JSONDecodeError, TypeError, ValueError):
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        try:
            payload = json.loads(cleaned[start : end + 1])
            return (_dict_value(payload) if isinstance(payload, dict) else None), (
                None if isinstance(payload, dict) else "response_not_json_object"
            )
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            return None, f"response_json_parse_failed:{exc}"
    return None, "response_json_parse_failed:no_object_found"


def _build_json_only_instruction() -> str:
    return (
        "你必须只返回一个 JSON 对象，不要 markdown，不要代码块，不要任何额外解释。"
        " JSON 顶层字段固定为：primary_cause, attribution_breakdown, guard_grade, read_only, recommendations, missing_facts。"
        " 其中 read_only 必须为 true；guard_grade 只能是 A/B/C；attribution_breakdown 的 weight 总和必须等于 1.0。"
    )


def _build_openai_responses_url(base_url: str) -> str:
    root = str(base_url or "").strip().rstrip("/")
    if root.endswith("/v1"):
        return root + "/responses"
    return root + "/v1/responses"


def _post_openai_responses(
    *, base_url: str, api_key: str, body: JsonDict, timeout_seconds: int
) -> tuple[int | str, JsonDict | None, str]:
    req = urllib.request.Request(
        _build_openai_responses_url(base_url),
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=ssl.create_default_context()),
        )
        with opener.open(req, timeout=int(timeout_seconds)) as resp:
            body_text = resp.read().decode("utf-8", errors="replace")
            payload = json.loads(body_text)
            return int(resp.status), (_dict_value(payload) if isinstance(payload, dict) else None), body_text
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        try:
            payload = json.loads(body_text)
        except (json.JSONDecodeError, TypeError, ValueError):
            payload = None
        return int(exc.code), (_dict_value(payload) if isinstance(payload, dict) else None), body_text
    except (urllib.error.URLError, TimeoutError, OSError, ssl.SSLError, ValueError) as exc:
        return "ERR", None, repr(exc)


def test_cloud_review_provider_connection(
    *,
    force_profile_id: str | None = None,
    config_path: str | Path | None = None,
) -> JsonDict:
    config = load_cloud_review_provider_config(path=config_path) if config_path is not None else load_cloud_review_provider_config()
    if force_profile_id:
        config["active_profile"] = str(force_profile_id)
    profile = resolve_active_cloud_review_profile(config=config)
    provider_kind = str(profile.get("provider_kind") or "")
    base_url = str(profile.get("base_url") or "").strip()
    api_key = resolve_cloud_review_api_key(profile=profile)
    model = str(profile.get("model") or "").strip()
    timeout_seconds = _int_or_default(profile.get("timeout_seconds"), default=45)
    out: JsonDict = {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": "unsupported_provider_kind",
        "provider_kind": provider_kind,
        "active_profile": str(profile.get("active_profile") or ""),
        "model": model,
        "base_url": base_url,
        "message": "",
    }
    if not base_url or not api_key or not model:
        out["status"] = "missing_provider_config"
        out["message"] = "缺少 base_url / api_key_env / model"
        return out
    if provider_kind != "openai_responses":
        out["message"] = f"当前未实现 provider_kind={provider_kind}"
        return out
    request_body = {
        "model": model,
        "input": "请只回复ok",
        "max_output_tokens": 16,
    }
    status_code, payload, raw = _post_openai_responses(
        base_url=base_url,
        api_key=api_key,
        body=request_body,
        timeout_seconds=timeout_seconds,
    )
    if status_code == 200 and isinstance(payload, dict):
        text = _extract_response_text(payload)
        out["status"] = "ok" if text.strip().lower() == "ok" else "unexpected_response_text"
        out["message"] = text[:200]
        out["provider_status_code"] = 200
        return out
    out["status"] = "provider_request_failed"
    out["message"] = str(raw)[:400]
    out["provider_status_code"] = status_code
    return out


def _build_delivery_payload(
    *,
    status: str,
    output_root: Path,
    payload_path: Path | None,
    cloud_review_path: Path | None,
    config_summary: JsonDict,
    profile: JsonDict,
    as_of_date: str,
    message: str = "",
    provider_status_code: int | str | None = None,
    validation_issues: list[str] | None = None,
    payload: JsonDict | None = None,
) -> JsonDict:
    payload_obj = payload if isinstance(payload, dict) else {}
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": _utc_now_iso(),
        "status": str(status or "unknown"),
        "as_of_date": str(as_of_date or ""),
        "review_scene": str(payload_obj.get("review_scene") or ""),
        "scene_label": str(payload_obj.get("scene_label") or ""),
        "evidence_level": str(payload_obj.get("evidence_level") or ""),
        "window_type": str(payload_obj.get("window_type") or ""),
        "window_start": str(payload_obj.get("window_start") or ""),
        "window_end": str(payload_obj.get("window_end") or ""),
        "producer_task_type": str(payload_obj.get("producer_task_type") or ""),
        "read_only": True,
        "active_profile": str(profile.get("active_profile") or ""),
        "provider_kind": str(profile.get("provider_kind") or ""),
        "model": str(profile.get("model") or ""),
        "base_url": str(profile.get("base_url") or ""),
        "auto_send_enabled": bool(config_summary.get("auto_send_enabled", False)),
        "history_keep_limit": _int_or_default(config_summary.get("history_keep_limit"), default=100),
        "input_sources": {
            "provider_config": str(config_summary.get("config_path") or ""),
            "cloud_review_payload_json": payload_path.as_posix() if isinstance(payload_path, Path) else "",
            "cloud_review_last_json": cloud_review_path.as_posix() if isinstance(cloud_review_path, Path) else "",
        },
        "provider_status_code": provider_status_code,
        "message": str(message or ""),
        "validation_issues": [str(x) for x in (validation_issues or []) if str(x)],
        "output_root": output_root.as_posix(),
    }


def _write_delivery_status(*, output_root: Path, payload: JsonDict, max_keep: int) -> None:
    review_root = output_root / "review"
    out_last = review_root / "cloud_review_delivery_last.json"
    out_hist = review_root / "cloud_review_delivery_history"
    _safe_write_json(out_last, payload)
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    _safe_write_json(out_hist / f"{str(payload.get('as_of_date') or 'unknown')}__{stamp}.json", payload)
    _trim_history_dir(out_hist, max_keep)


def _ensure_payload_materialized(*, output_root: Path, payload: JsonDict) -> Path:
    payload_last = output_root / "review" / "cloud_review_payload_last.json"
    payload_hist = output_root / "review" / "cloud_review_payload_history"
    if payload_last.exists():
        return payload_last
    _safe_write_json(payload_last, payload)
    stamp = datetime.now(tz=timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    _safe_write_json(payload_hist / f"{str(payload.get('as_of_date') or 'unknown')}__{stamp}.json", payload)
    return payload_last


def _scene_auto_trigger_receipt_path(*, output_root: Path, review_scene: str) -> Path:
    return output_root / _SCENE_AUTO_TRIGGER_RECEIPTS_DIR / f"{str(review_scene or 'unknown')}.json"


def _scene_history_dir_path(*, output_root: Path, review_scene: str) -> Path | None:
    scene = str(review_scene or "").strip()
    if not scene:
        return None
    return output_root / "review" / "cloud_review_scene_history" / scene


def _load_scene_auto_trigger_receipt(*, output_root: Path, review_scene: str) -> JsonDict | None:
    path = _scene_auto_trigger_receipt_path(output_root=output_root, review_scene=review_scene)
    if not path.exists():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
        return _dict_value(payload) if isinstance(payload, dict) else None
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _write_scene_auto_trigger_receipt(
    *,
    output_root: Path,
    review_scene: str,
    producer_task_type: str,
    source_signature: str,
    source_meta: JsonDict | None,
    result: JsonDict,
) -> None:
    path = _scene_auto_trigger_receipt_path(output_root=output_root, review_scene=review_scene)
    nested_result_raw = result.get("result")
    nested_result = _dict_value(nested_result_raw)
    payload: JsonDict = {
        "schema_version": "cloud_review_scene_auto_trigger_receipt_v1",
        "generated_at": _utc_now_iso(),
        "review_scene": str(review_scene or ""),
        "producer_task_type": str(producer_task_type or ""),
        "source_signature": str(source_signature or ""),
        "source_meta": _dict_value(source_meta),
        "result_status": str(result.get("status") or ""),
        "result_as_of_date": str(result.get("as_of_date") or ""),
        "result_window_end": str(result.get("window_end") or nested_result.get("window_end") or ""),
    }
    _safe_write_json(path, payload)


def run_cloud_review_auto_if_source_fresh(
    *,
    review_scene: str,
    producer_task_type: str,
    source_signature: str,
    source_meta: JsonDict | None = None,
    as_of_date: str | None = None,
    input_root: str | Path = Path("runtime_data"),
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    force: bool = False,
    config_path: str | Path | None = None,
) -> JsonDict:
    output_root_path = Path(output_root)
    normalized_scene = str(review_scene or "").strip()
    normalized_task_type = str(producer_task_type or "").strip()
    normalized_signature = str(source_signature or "").strip()
    receipt = _load_scene_auto_trigger_receipt(output_root=output_root_path, review_scene=normalized_scene)
    if (
        not force
        and normalized_signature
        and isinstance(receipt, dict)
        and str(receipt.get("source_signature") or "") == normalized_signature
    ):
        return {
            "schema_version": SCHEMA_VERSION,
            "generated_at": _utc_now_iso(),
            "status": "duplicate_source_skipped",
            "review_scene": normalized_scene,
            "producer_task_type": normalized_task_type,
            "source_signature": normalized_signature,
            "source_meta": _dict_value(source_meta),
            "message": "same_source_signature_already_processed",
            "output_root": output_root_path.as_posix(),
        }
    result = run_cloud_review_auto(
        as_of_date=as_of_date,
        input_root=input_root,
        output_root=output_root_path,
        force=False,
        config_path=config_path,
        review_scene=normalized_scene,
        producer_task_type=normalized_task_type,
    )
    if str(result.get("status") or "") not in {"auto_send_disabled", "profile_disabled"}:
        _write_scene_auto_trigger_receipt(
            output_root=output_root_path,
            review_scene=normalized_scene,
            producer_task_type=normalized_task_type,
            source_signature=normalized_signature,
            source_meta=_dict_value(source_meta),
            result=result,
        )
    return result


def run_cloud_review_auto(
    *,
    as_of_date: str | None = None,
    input_root: str | Path = Path("runtime_data"),
    output_root: str | Path = DEFAULT_OUTPUT_ROOT,
    force: bool = False,
    config_path: str | Path | None = None,
    review_scene: str | None = None,
    producer_task_type: str | None = None,
) -> JsonDict:
    output_root_path = Path(output_root)
    input_root_path = Path(input_root)
    config = load_cloud_review_provider_config(path=config_path) if config_path is not None else load_cloud_review_provider_config()
    config_summary = build_cloud_review_provider_config_summary(config=config)
    profile = resolve_active_cloud_review_profile(config=config)
    history_keep_limit = _int_or_default(
        profile.get("history_keep_limit") or config.get("history_keep_limit"), default=100
    )
    if not bool(profile.get("enabled", False)):
        out = _build_delivery_payload(
            status="profile_disabled",
            output_root=output_root_path,
            payload_path=None,
            cloud_review_path=None,
            config_summary=config_summary,
            profile=profile,
            as_of_date=str(as_of_date or ""),
            message="当前 active_profile 已禁用",
            payload={
                "review_scene": str(review_scene or ""),
                "producer_task_type": str(producer_task_type or ""),
            },
        )
        _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
        return out
    if not bool(profile.get("auto_send_enabled", False)) and not bool(force):
        out = _build_delivery_payload(
            status="auto_send_disabled",
            output_root=output_root_path,
            payload_path=None,
            cloud_review_path=None,
            config_summary=config_summary,
            profile=profile,
            as_of_date=str(as_of_date or ""),
            message="auto_send_enabled=false，当前跳过自动云端归因",
            payload={
                "review_scene": str(review_scene or ""),
                "producer_task_type": str(producer_task_type or ""),
            },
        )
        _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
        return out
    payload = generate_cloud_review_payload(
        input_root=input_root_path,
        output_root=output_root_path,
        review_scene=review_scene,
        producer_task_type=producer_task_type,
        write=True,
    )
    payload_path = _ensure_payload_materialized(output_root=output_root_path, payload=payload)
    _trim_history_dir(output_root_path / "review" / "cloud_review_payload_history", history_keep_limit)
    if str(payload.get("status") or "") != "ok":
        out = _build_delivery_payload(
            status="missing_required_inputs",
            output_root=output_root_path,
            payload_path=payload_path,
            cloud_review_path=None,
            config_summary=config_summary,
            profile=profile,
            as_of_date=str(payload.get("as_of_date") or as_of_date or ""),
            message="本地认知层材料不完整，跳过云端归因",
            payload=payload,
        )
        _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
        return out
    provider_kind = str(profile.get("provider_kind") or "")
    base_url = str(profile.get("base_url") or "").strip()
    api_key = resolve_cloud_review_api_key(profile=profile)
    model = str(profile.get("model") or "").strip()
    timeout_seconds = _int_or_default(profile.get("timeout_seconds"), default=45)
    if not base_url or not api_key or not model:
        out = _build_delivery_payload(
            status="missing_provider_config",
            output_root=output_root_path,
            payload_path=payload_path,
            cloud_review_path=None,
            config_summary=config_summary,
            profile=profile,
            as_of_date=str(payload.get("as_of_date") or ""),
            message="缺少 base_url / api_key_env / model",
            payload=payload,
        )
        _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
        return out
    if provider_kind != "openai_responses":
        out = _build_delivery_payload(
            status="unsupported_provider_kind",
            output_root=output_root_path,
            payload_path=payload_path,
            cloud_review_path=None,
            config_summary=config_summary,
            profile=profile,
            as_of_date=str(payload.get("as_of_date") or ""),
            message=f"当前未实现 provider_kind={provider_kind}",
            payload=payload,
        )
        _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
        return out
    prompt_bundle = _dict_value(payload.get("prompt_bundle"))
    system_prompt = str(prompt_bundle.get("system_prompt") or "").strip()
    user_prompt = str(prompt_bundle.get("user_prompt") or "").strip()
    request_body: JsonDict = {
        "model": model,
        "instructions": (system_prompt + "\n\n" + _build_json_only_instruction()).strip(),
        "input": user_prompt,
        "max_output_tokens": 1600,
        "temperature": 0.1,
        "text": {"verbosity": "low"},
    }
    provider_status_code, provider_payload, raw = _post_openai_responses(
        base_url=base_url,
        api_key=api_key,
        body=request_body,
        timeout_seconds=timeout_seconds,
    )
    if provider_status_code != 200 or not isinstance(provider_payload, dict):
        out = _build_delivery_payload(
            status="provider_request_failed",
            output_root=output_root_path,
            payload_path=payload_path,
            cloud_review_path=None,
            config_summary=config_summary,
            profile=profile,
            as_of_date=str(payload.get("as_of_date") or ""),
            message=str(raw)[:400],
            provider_status_code=provider_status_code,
            payload=payload,
        )
        _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
        return out
    output_text = _extract_response_text(provider_payload)
    response_json, parse_error = _parse_json_output(output_text)
    if not isinstance(response_json, dict):
        out = _build_delivery_payload(
            status="provider_response_parse_failed",
            output_root=output_root_path,
            payload_path=payload_path,
            cloud_review_path=None,
            config_summary=config_summary,
            profile=profile,
            as_of_date=str(payload.get("as_of_date") or ""),
            message=str(parse_error or "response_parse_failed"),
            provider_status_code=provider_status_code,
            payload=payload,
        )
        _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
        return out
    tmp_response_path = output_root_path / "tmp" / _TMP_RESPONSE_FILE_NAME
    _safe_write_json(tmp_response_path, response_json)
    result = materialize_cloud_review_reasoning(
        response_json_path=tmp_response_path,
        payload_json_path=payload_path,
        output_root=output_root_path,
        write=True,
    )
    _trim_history_dir(output_root_path / "review" / "cloud_review_history", history_keep_limit)
    scene_hist_dir = _scene_history_dir_path(
        output_root=output_root_path,
        review_scene=str(result.get("review_scene") or payload.get("review_scene") or ""),
    )
    if scene_hist_dir is not None:
        _trim_history_dir(scene_hist_dir, history_keep_limit)
    out = _build_delivery_payload(
        status=str(result.get("status") or "unknown"),
        output_root=output_root_path,
        payload_path=payload_path,
        cloud_review_path=output_root_path / "review" / "cloud_review_last.json",
        config_summary=config_summary,
        profile=profile,
        as_of_date=str(result.get("as_of_date") or payload.get("as_of_date") or ""),
        message="cloud_review_auto_ok" if str(result.get("status") or "") == "ok" else "cloud_review_auto_invalid",
        provider_status_code=provider_status_code,
        validation_issues=[],
        payload=payload,
    )
    validation_raw = result.get("validation")
    if isinstance(validation_raw, dict):
        issues_raw = validation_raw.get("issues")
        if isinstance(issues_raw, list):
            out["validation_issues"] = [str(x) for x in issues_raw if str(x)]
    _write_delivery_status(output_root=output_root_path, payload=out, max_keep=history_keep_limit)
    out["result"] = result
    return out


__all__ = [
    "DEFAULT_OUTPUT_ROOT",
    "SCHEMA_VERSION",
    "run_cloud_review_auto",
    "run_cloud_review_auto_if_source_fresh",
    "test_cloud_review_provider_connection",
]
