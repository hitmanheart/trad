"""
文件路径：zservices/review/cloud_review_provider_config_service.py
文件名：cloud_review_provider_config_service.py
文件职责：
- 统一管理云端只读归因的 provider 配置，避免未来多厂商 / 多版本 API 散落在不同页面与脚本里；
- 当前配置 SSOT 固定为 `runtime_data/system/cloud_review_provider_config.json`；
- 当前只保证 `openai_responses` provider_kind 可正式调用，其余 provider 先保留配置位。
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


SCHEMA_VERSION = "cloud_review_provider_config_v1"
CONFIG_PATH = Path("runtime_data") / "system" / "cloud_review_provider_config.json"
_DEFAULT_ACTIVE_PROFILE = "pengui_openai_response"
_SUPPORTED_PROVIDER_KINDS = {"openai_responses", "anthropic_messages"}


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _safe_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _try_read_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return payload if isinstance(payload, dict) else None
    except Exception:
        return None


def _default_profiles() -> dict[str, dict[str, Any]]:
    return {
        "pengui_openai_response": {
            "label": "Pengui GPT / OpenAI-Response",
            "provider_kind": "openai_responses",
            "base_url": "https://api.penguinsaichat.dpdns.org",
            "api_key": "",
            "model": "gpt-5.4",
            "timeout_seconds": 45,
            "enabled": True,
        },
        "openai_official_responses": {
            "label": "OpenAI 官方 / Responses",
            "provider_kind": "openai_responses",
            "base_url": "https://api.openai.com",
            "api_key": "",
            "model": "gpt-5.2",
            "timeout_seconds": 45,
            "enabled": False,
        },
        "mimo_anthropic_messages": {
            "label": "MiMo / Anthropic-compatible",
            "provider_kind": "anthropic_messages",
            "base_url": "",
            "api_key": "",
            "model": "mimo-v2-pro",
            "timeout_seconds": 45,
            "enabled": False,
        },
    }


def _normalize_timeout(value: Any) -> int:
    try:
        timeout = int(value)
    except Exception:
        timeout = 45
    return max(5, min(timeout, 300))


def _normalize_history_keep_limit(value: Any) -> int:
    try:
        keep = int(value)
    except Exception:
        keep = 100
    return max(1, min(keep, 500))


def _normalize_profile(profile_id: str, raw: dict[str, Any] | None, default: dict[str, Any]) -> dict[str, Any]:
    payload = dict(default)
    if isinstance(raw, dict):
        payload.update(raw)
    provider_kind = str(payload.get("provider_kind") or default.get("provider_kind") or "").strip()
    if provider_kind not in _SUPPORTED_PROVIDER_KINDS:
        provider_kind = str(default.get("provider_kind") or "openai_responses")
    return {
        "profile_id": str(profile_id),
        "label": str(payload.get("label") or default.get("label") or profile_id),
        "provider_kind": provider_kind,
        "base_url": str(payload.get("base_url") or "").strip(),
        "api_key": str(payload.get("api_key") or ""),
        "model": str(payload.get("model") or default.get("model") or "").strip(),
        "timeout_seconds": _normalize_timeout(payload.get("timeout_seconds")),
        "enabled": bool(payload.get("enabled", default.get("enabled", False))),
    }


def _mask_secret(secret: str) -> str:
    raw = str(secret or "")
    if not raw:
        return ""
    if len(raw) <= 8:
        return "*" * len(raw)
    return f"{raw[:4]}***{raw[-4:]}"


def sanitize_cloud_review_profile_id(raw: Any) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def load_cloud_review_provider_config(*, path: str | Path = CONFIG_PATH) -> dict[str, Any]:
    config_path = Path(path)
    payload = _try_read_json(config_path) or {}
    default_profiles = _default_profiles()
    raw_profiles = payload.get("profiles") if isinstance(payload.get("profiles"), dict) else {}
    normalized_profiles: dict[str, dict[str, Any]] = {}
    for profile_id, default in default_profiles.items():
        normalized_profiles[profile_id] = _normalize_profile(
            profile_id,
            raw_profiles.get(profile_id) if isinstance(raw_profiles.get(profile_id), dict) else None,
            default,
        )
    for profile_id, raw in raw_profiles.items():
        if profile_id in normalized_profiles or not isinstance(raw, dict):
            continue
        normalized_profiles[str(profile_id)] = _normalize_profile(str(profile_id), raw, raw)
    active_profile = str(payload.get("active_profile") or _DEFAULT_ACTIVE_PROFILE)
    if active_profile not in normalized_profiles:
        active_profile = _DEFAULT_ACTIVE_PROFILE if _DEFAULT_ACTIVE_PROFILE in normalized_profiles else next(iter(normalized_profiles.keys()), "")
    return {
        "schema_version": SCHEMA_VERSION,
        "updated_at": str(payload.get("updated_at") or _utc_now_iso()),
        "config_path": config_path.as_posix(),
        "active_profile": active_profile,
        "auto_send_enabled": bool(payload.get("auto_send_enabled", False)),
        "history_keep_limit": _normalize_history_keep_limit(payload.get("history_keep_limit")),
        "profiles": normalized_profiles,
    }


def save_cloud_review_provider_config(
    *,
    active_profile: str,
    auto_send_enabled: bool,
    history_keep_limit: int,
    profiles: dict[str, dict[str, Any]],
    path: str | Path = CONFIG_PATH,
) -> dict[str, Any]:
    config_path = Path(path)
    current = load_cloud_review_provider_config(path=config_path)
    merged_profiles = dict(current.get("profiles") or {})
    for profile_id, payload in (profiles or {}).items():
        base_default = merged_profiles.get(str(profile_id)) or {
            "label": str(profile_id),
            "provider_kind": "openai_responses",
            "base_url": "",
            "api_key": "",
            "model": "",
            "timeout_seconds": 45,
            "enabled": False,
        }
        merged_profiles[str(profile_id)] = _normalize_profile(str(profile_id), payload, base_default)
    active = str(active_profile or current.get("active_profile") or _DEFAULT_ACTIVE_PROFILE)
    if active not in merged_profiles:
        active = current.get("active_profile") if str(current.get("active_profile") or "") in merged_profiles else next(iter(merged_profiles.keys()), "")
    payload = {
        "schema_version": SCHEMA_VERSION,
        "updated_at": _utc_now_iso(),
        "active_profile": active,
        "auto_send_enabled": bool(auto_send_enabled),
        "history_keep_limit": _normalize_history_keep_limit(history_keep_limit),
        "profiles": merged_profiles,
    }
    _safe_write_json(config_path, payload)
    return load_cloud_review_provider_config(path=config_path)


def resolve_active_cloud_review_profile(
    *,
    config: dict[str, Any] | None = None,
    path: str | Path = CONFIG_PATH,
) -> dict[str, Any]:
    loaded = config if isinstance(config, dict) else load_cloud_review_provider_config(path=path)
    active_profile = str(loaded.get("active_profile") or "")
    profiles = loaded.get("profiles") if isinstance(loaded.get("profiles"), dict) else {}
    profile = profiles.get(active_profile) if isinstance(profiles.get(active_profile), dict) else {}
    return {
        "active_profile": active_profile,
        "auto_send_enabled": bool(loaded.get("auto_send_enabled", False)),
        "history_keep_limit": _normalize_history_keep_limit(loaded.get("history_keep_limit")),
        **dict(profile),
    }


def build_cloud_review_provider_config_summary(
    *,
    config: dict[str, Any] | None = None,
    path: str | Path = CONFIG_PATH,
) -> dict[str, Any]:
    loaded = config if isinstance(config, dict) else load_cloud_review_provider_config(path=path)
    profiles = loaded.get("profiles") if isinstance(loaded.get("profiles"), dict) else {}
    out_profiles: dict[str, dict[str, Any]] = {}
    for profile_id, payload in profiles.items():
        if not isinstance(payload, dict):
            continue
        out_profiles[str(profile_id)] = {
            "label": str(payload.get("label") or ""),
            "provider_kind": str(payload.get("provider_kind") or ""),
            "base_url": str(payload.get("base_url") or ""),
            "api_key_masked": _mask_secret(str(payload.get("api_key") or "")),
            "model": str(payload.get("model") or ""),
            "timeout_seconds": int(payload.get("timeout_seconds") or 45),
            "enabled": bool(payload.get("enabled", False)),
        }
    return {
        "schema_version": SCHEMA_VERSION,
        "updated_at": str(loaded.get("updated_at") or ""),
        "config_path": str(loaded.get("config_path") or ""),
        "active_profile": str(loaded.get("active_profile") or ""),
        "auto_send_enabled": bool(loaded.get("auto_send_enabled", False)),
        "history_keep_limit": _normalize_history_keep_limit(loaded.get("history_keep_limit")),
        "profiles": out_profiles,
    }


def create_cloud_review_provider_profile(
    *,
    profile_id: str,
    label: str | None = None,
    template_profile_id: str | None = None,
    path: str | Path = CONFIG_PATH,
) -> dict[str, Any]:
    config_path = Path(path)
    current = load_cloud_review_provider_config(path=config_path)
    normalized_profile_id = sanitize_cloud_review_profile_id(profile_id)
    if not normalized_profile_id:
        raise ValueError("profile_id_empty")
    profiles = current.get("profiles") if isinstance(current.get("profiles"), dict) else {}
    if normalized_profile_id in profiles:
        raise ValueError(f"profile_already_exists:{normalized_profile_id}")
    template = (
        profiles.get(str(template_profile_id))
        if str(template_profile_id or "") in profiles and isinstance(profiles.get(str(template_profile_id)), dict)
        else {
            "label": str(label or normalized_profile_id),
            "provider_kind": "openai_responses",
            "base_url": "",
            "api_key": "",
            "model": "",
            "timeout_seconds": 45,
            "enabled": False,
        }
    )
    payload = dict(template)
    payload["label"] = str(label or payload.get("label") or normalized_profile_id)
    payload["profile_id"] = normalized_profile_id
    return save_cloud_review_provider_config(
        active_profile=str(current.get("active_profile") or ""),
        auto_send_enabled=bool(current.get("auto_send_enabled", False)),
        history_keep_limit=int(current.get("history_keep_limit") or 100),
        profiles={normalized_profile_id: payload},
        path=config_path,
    )


def set_active_cloud_review_provider_profile(
    *,
    profile_id: str,
    path: str | Path = CONFIG_PATH,
) -> dict[str, Any]:
    config_path = Path(path)
    current = load_cloud_review_provider_config(path=config_path)
    profiles = current.get("profiles") if isinstance(current.get("profiles"), dict) else {}
    normalized_profile_id = str(profile_id or "")
    if normalized_profile_id not in profiles:
        raise ValueError(f"profile_not_found:{normalized_profile_id}")
    return save_cloud_review_provider_config(
        active_profile=normalized_profile_id,
        auto_send_enabled=bool(current.get("auto_send_enabled", False)),
        history_keep_limit=int(current.get("history_keep_limit") or 100),
        profiles={},
        path=config_path,
    )


__all__ = [
    "CONFIG_PATH",
    "SCHEMA_VERSION",
    "build_cloud_review_provider_config_summary",
    "create_cloud_review_provider_profile",
    "load_cloud_review_provider_config",
    "resolve_active_cloud_review_profile",
    "sanitize_cloud_review_profile_id",
    "save_cloud_review_provider_config",
    "set_active_cloud_review_provider_profile",
]
