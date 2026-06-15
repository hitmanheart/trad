"""
文件路径：zservices/review/cloud_review_provider_config_service.py
文件名：cloud_review_provider_config_service.py
文件职责：
- 统一管理云端只读归因的 provider 配置，避免未来多厂商 / 多版本 API 散落在不同页面与脚本里；
- 当前配置 SSOT 固定为 `runtime_data/system/cloud_review_provider_config.json`；
- 当前只保证 `openai_responses` provider_kind 可正式调用，其余 provider 先保留配置位；
- 自本次密钥治理起，运行时配置文件只允许保存 `api_key_env` 引用，不再保存真实 `api_key`。
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from zinfra.config.secret_provider import get_secret_provider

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
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return None


def _read_deleted_profiles(payload: dict[str, Any] | None) -> set[str]:
    if not isinstance(payload, dict) or not isinstance(payload.get("deleted_profiles"), list):
        return set()
    return {str(item).strip() for item in (payload.get("deleted_profiles") or []) if str(item).strip()}


def sanitize_cloud_review_profile_id(raw: object) -> str:
    text = str(raw or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text)
    return text.strip("_")


def default_cloud_review_api_key_env_name(profile_id: str) -> str:
    normalized = sanitize_cloud_review_profile_id(profile_id).upper()
    return f"CLOUD_REVIEW_{normalized}_API_KEY"


def _default_profiles() -> dict[str, dict[str, Any]]:
    return {
        "pengui_openai_response": {
            "label": "Pengui GPT / OpenAI-Response",
            "provider_kind": "openai_responses",
            "base_url": "https://api.penguinsaichat.dpdns.org",
            "api_key_env": default_cloud_review_api_key_env_name("pengui_openai_response"),
            "model": "gpt-5.5",
            "timeout_seconds": 45,
            "enabled": True,
        },
        "openai_official_responses": {
            "label": "OpenAI 官方 / Responses",
            "provider_kind": "openai_responses",
            "base_url": "https://api.openai.com",
            "api_key_env": default_cloud_review_api_key_env_name("openai_official_responses"),
            "model": "gpt-5.2",
            "timeout_seconds": 45,
            "enabled": False,
        },
        "mimo_anthropic_messages": {
            "label": "MiMo / Anthropic-compatible",
            "provider_kind": "anthropic_messages",
            "base_url": "",
            "api_key_env": default_cloud_review_api_key_env_name("mimo_anthropic_messages"),
            "model": "mimo-v2-pro",
            "timeout_seconds": 45,
            "enabled": False,
        },
    }


def _normalize_timeout(value: object) -> int:
    try:
        timeout = int(value)
    except (TypeError, ValueError):
        timeout = 45
    return max(5, min(timeout, 300))


def _normalize_history_keep_limit(value: object) -> int:
    try:
        keep = int(value)
    except (TypeError, ValueError):
        keep = 100
    return max(1, min(keep, 500))


def _normalize_profile(profile_id: str, raw: dict[str, Any] | None, default: dict[str, Any]) -> dict[str, Any]:
    payload = dict(default)
    if isinstance(raw, dict):
        payload.update(raw)
    provider_kind = str(payload.get("provider_kind") or default.get("provider_kind") or "").strip()
    if provider_kind not in _SUPPORTED_PROVIDER_KINDS:
        provider_kind = str(default.get("provider_kind") or "openai_responses")
    api_key_env = str(
        payload.get("api_key_env")
        or payload.get("secret_ref")
        or default.get("api_key_env")
        or default_cloud_review_api_key_env_name(profile_id)
    ).strip()
    return {
        "profile_id": str(profile_id),
        "label": str(payload.get("label") or default.get("label") or profile_id),
        "provider_kind": provider_kind,
        "base_url": str(payload.get("base_url") or "").strip(),
        "api_key_env": api_key_env,
        "api_key": str(payload.get("api_key") or "").strip(),
        "model": str(payload.get("model") or default.get("model") or "").strip(),
        "timeout_seconds": _normalize_timeout(payload.get("timeout_seconds")),
        "enabled": bool(payload.get("enabled", default.get("enabled", False))),
    }


def _serialize_profile_for_storage(profile: dict[str, Any]) -> dict[str, Any]:
    return {
        "profile_id": str(profile.get("profile_id") or ""),
        "label": str(profile.get("label") or ""),
        "provider_kind": str(profile.get("provider_kind") or "openai_responses"),
        "base_url": str(profile.get("base_url") or "").strip(),
        "api_key_env": str(profile.get("api_key_env") or "").strip(),
        "model": str(profile.get("model") or "").strip(),
        "timeout_seconds": _normalize_timeout(profile.get("timeout_seconds")),
        "enabled": bool(profile.get("enabled", False)),
    }


def _mask_secret(secret: str) -> str:
    raw = str(secret or "")
    if not raw:
        return ""
    if len(raw) <= 8:
        return "*" * len(raw)
    return f"{raw[:4]}***{raw[-4:]}"


def resolve_cloud_review_api_key(*, profile: dict[str, Any]) -> str:
    provider = get_secret_provider()
    api_key_env = str(profile.get("api_key_env") or "").strip()
    if api_key_env:
        try:
            resolved = provider.resolve_secret_ref(api_key_env, default="")
            if resolved:
                return resolved
        except ValueError:
            return ""
    return str(profile.get("api_key") or "").strip()


def _api_key_source(profile: dict[str, Any]) -> str:
    api_key_env = str(profile.get("api_key_env") or "").strip()
    inline_api_key = str(profile.get("api_key") or "").strip()
    if api_key_env:
        try:
            if get_secret_provider().resolve_secret_ref(api_key_env, default=""):
                return "env_ref"
        except ValueError:
            return "env_ref_invalid"
        return "env_ref_missing"
    if inline_api_key:
        return "legacy_inline"
    return "missing"


def load_cloud_review_provider_config(*, path: str | Path = CONFIG_PATH) -> dict[str, Any]:
    config_path = Path(path)
    payload = _try_read_json(config_path) or {}
    default_profiles = _default_profiles()
    deleted_profiles = _read_deleted_profiles(payload)
    raw_profiles = payload.get("profiles") if isinstance(payload.get("profiles"), dict) else None
    normalized_profiles: dict[str, dict[str, Any]] = {}
    if isinstance(raw_profiles, dict):
        for profile_id, raw in raw_profiles.items():
            if profile_id in deleted_profiles or not isinstance(raw, dict):
                continue
            default = default_profiles.get(str(profile_id)) if isinstance(default_profiles.get(str(profile_id)), dict) else raw
            normalized_profiles[str(profile_id)] = _normalize_profile(str(profile_id), raw, default)
    if not normalized_profiles:
        for profile_id, default in default_profiles.items():
            if profile_id in deleted_profiles:
                continue
            normalized_profiles[profile_id] = _normalize_profile(profile_id, None, default)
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
        "deleted_profiles": sorted(deleted_profiles),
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
    raw_payload = _try_read_json(config_path) or {}
    current = load_cloud_review_provider_config(path=config_path)
    default_profiles = _default_profiles()
    stored_profiles = raw_payload.get("profiles") if isinstance(raw_payload.get("profiles"), dict) else {}
    merged_profiles: dict[str, dict[str, Any]] = {}
    deleted_profiles = _read_deleted_profiles(raw_payload)
    for profile_id, payload in stored_profiles.items():
        if profile_id in deleted_profiles or not isinstance(payload, dict):
            continue
        default = (
            default_profiles.get(str(profile_id))
            if isinstance(default_profiles.get(str(profile_id)), dict)
            else payload
        )
        merged_profiles[str(profile_id)] = _normalize_profile(str(profile_id), payload, default)
    for profile_id, payload in (profiles or {}).items():
        deleted_profiles.discard(str(profile_id))
        visible_profiles = current.get("profiles") if isinstance(current.get("profiles"), dict) else {}
        base_default = (
            merged_profiles.get(str(profile_id))
            or (visible_profiles.get(str(profile_id)) if isinstance(visible_profiles.get(str(profile_id)), dict) else None)
            or (
                default_profiles.get(str(profile_id))
                if isinstance(default_profiles.get(str(profile_id)), dict)
                else None
            )
            or {
                "label": str(profile_id),
                "provider_kind": "openai_responses",
                "base_url": "",
                "api_key_env": default_cloud_review_api_key_env_name(str(profile_id)),
                "model": "",
                "timeout_seconds": 45,
                "enabled": False,
            }
        )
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
        "deleted_profiles": sorted(deleted_profiles),
        "profiles": {profile_id: _serialize_profile_for_storage(profile) for profile_id, profile in merged_profiles.items()},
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
        resolved_api_key = resolve_cloud_review_api_key(profile=payload)
        out_profiles[str(profile_id)] = {
            "label": str(payload.get("label") or ""),
            "provider_kind": str(payload.get("provider_kind") or ""),
            "base_url": str(payload.get("base_url") or ""),
            "api_key_env": str(payload.get("api_key_env") or ""),
            "api_key_masked": _mask_secret(resolved_api_key or str(payload.get("api_key") or "")),
            "api_key_source": _api_key_source(payload),
            "legacy_inline_secret_present": bool(str(payload.get("api_key") or "").strip()),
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
            "api_key_env": default_cloud_review_api_key_env_name(normalized_profile_id),
            "model": "",
            "timeout_seconds": 45,
            "enabled": False,
        }
    )
    payload = dict(template)
    payload["label"] = str(label or payload.get("label") or normalized_profile_id)
    payload["profile_id"] = normalized_profile_id
    payload["api_key_env"] = str(payload.get("api_key_env") or default_cloud_review_api_key_env_name(normalized_profile_id))
    saved = save_cloud_review_provider_config(
        active_profile=str(current.get("active_profile") or ""),
        auto_send_enabled=bool(current.get("auto_send_enabled", False)),
        history_keep_limit=int(current.get("history_keep_limit") or 100),
        profiles={normalized_profile_id: payload},
        path=config_path,
    )
    return saved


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


def delete_cloud_review_provider_profile(
    *,
    profile_id: str,
    path: str | Path = CONFIG_PATH,
) -> dict[str, Any]:
    config_path = Path(path)
    current = load_cloud_review_provider_config(path=config_path)
    profiles = current.get("profiles") if isinstance(current.get("profiles"), dict) else {}
    deleted_profiles = {
        str(item).strip()
        for item in (current.get("deleted_profiles") or [])
        if str(item).strip()
    }
    normalized_profile_id = str(profile_id or "")
    if normalized_profile_id not in profiles:
        raise ValueError(f"profile_not_found:{normalized_profile_id}")
    if len(profiles) <= 1:
        raise ValueError("profile_delete_requires_one_remaining")

    remaining_profiles = {
        key: value for key, value in profiles.items() if key != normalized_profile_id and isinstance(value, dict)
    }
    current_active = str(current.get("active_profile") or "")
    if current_active == normalized_profile_id:
        next_active = (
            _DEFAULT_ACTIVE_PROFILE
            if _DEFAULT_ACTIVE_PROFILE in remaining_profiles
            else next(iter(remaining_profiles.keys()), "")
        )
    else:
        next_active = current_active
    deleted_profiles.add(normalized_profile_id)

    payload = {
        "schema_version": SCHEMA_VERSION,
        "updated_at": _utc_now_iso(),
        "active_profile": next_active,
        "auto_send_enabled": bool(current.get("auto_send_enabled", False)),
        "history_keep_limit": _normalize_history_keep_limit(current.get("history_keep_limit")),
        "deleted_profiles": sorted(deleted_profiles),
        "profiles": {
            profile_key: _serialize_profile_for_storage(profile)
            for profile_key, profile in remaining_profiles.items()
        },
    }
    _safe_write_json(config_path, payload)
    return load_cloud_review_provider_config(path=config_path)


__all__ = [
    "CONFIG_PATH",
    "SCHEMA_VERSION",
    "build_cloud_review_provider_config_summary",
    "create_cloud_review_provider_profile",
    "delete_cloud_review_provider_profile",
    "default_cloud_review_api_key_env_name",
    "load_cloud_review_provider_config",
    "resolve_active_cloud_review_profile",
    "resolve_cloud_review_api_key",
    "sanitize_cloud_review_profile_id",
    "save_cloud_review_provider_config",
    "set_active_cloud_review_provider_profile",
]
