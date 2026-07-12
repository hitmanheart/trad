"""
文件路径：tests/unit/test_cloud_review_provider_config_service.py
文件名：test_cloud_review_provider_config_service.py
文件职责：保护云端归因 provider 配置的统一管理口径，避免未来多厂商 / 多版本 API 配置再次散乱。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from zservices.review.cloud_review_provider_config_service import (
    build_cloud_review_provider_config_summary,
    create_cloud_review_provider_profile,
    default_cloud_review_api_key_env_name,
    delete_cloud_review_provider_profile,
    load_cloud_review_provider_config,
    save_cloud_review_provider_config,
    set_active_cloud_review_provider_profile,
)


def _require_object(value: object) -> dict[str, object]:
    assert isinstance(value, dict)
    assert all(isinstance(key, str) for key in value)
    return {key: item for key, item in value.items() if isinstance(key, str)}


def _require_profiles(value: object) -> dict[str, dict[str, object]]:
    profiles = _require_object(value)
    return {profile_id: _require_object(profile) for profile_id, profile in profiles.items()}


def test_cloud_review_provider_config_roundtrip_and_masking(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cfg_path = tmp_path / "runtime_data" / "system" / "cloud_review_provider_config.json"
    monkeypatch.setenv("CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY", "sk-test-12345678")
    saved = save_cloud_review_provider_config(
        active_profile="pengui_openai_response",
        auto_send_enabled=True,
        history_keep_limit=123,
        profiles={
            "pengui_openai_response": {
                "label": "Pengui GPT",
                "provider_kind": "openai_responses",
                "base_url": "https://api.example.com",
                "api_key_env": "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY",
                "model": "gpt-5.5",
                "timeout_seconds": 66,
                "enabled": True,
            }
        },
        path=cfg_path,
    )
    saved_profiles = _require_profiles(saved["profiles"])

    assert saved["active_profile"] == "pengui_openai_response"
    assert saved["auto_send_enabled"] is True
    assert saved["history_keep_limit"] == 123
    assert saved_profiles["pengui_openai_response"]["api_key_env"] == "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY"
    assert saved_profiles["pengui_openai_response"]["api_key"] == ""

    loaded = load_cloud_review_provider_config(path=cfg_path)
    summary = build_cloud_review_provider_config_summary(config=loaded)
    summary_profiles = _require_profiles(summary["profiles"])
    api_key_masked = summary_profiles["pengui_openai_response"]["api_key_masked"]
    assert isinstance(api_key_masked, str)
    assert api_key_masked.startswith("sk-t")
    assert api_key_masked.endswith("5678")
    assert summary_profiles["pengui_openai_response"]["api_key_source"] == "env_ref"


def test_create_clone_and_set_active_profile(tmp_path: Path) -> None:
    cfg_path = tmp_path / "runtime_data" / "system" / "cloud_review_provider_config.json"
    save_cloud_review_provider_config(
        active_profile="pengui_openai_response",
        auto_send_enabled=True,
        history_keep_limit=100,
        profiles={
            "pengui_openai_response": {
                "label": "Pengui GPT",
                "provider_kind": "openai_responses",
                "base_url": "https://api.example.com",
                "api_key_env": "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY",
                "model": "gpt-5.5",
                "timeout_seconds": 66,
                "enabled": True,
            }
        },
        path=cfg_path,
    )

    created = create_cloud_review_provider_profile(
        profile_id="Mimo Prod",
        label="MiMo 正式",
        path=cfg_path,
    )
    created_profiles = _require_profiles(created["profiles"])
    assert "mimo_prod" in created_profiles
    assert created_profiles["mimo_prod"]["label"] == "MiMo 正式"
    assert created_profiles["mimo_prod"]["api_key_env"] == default_cloud_review_api_key_env_name("mimo_prod")
    assert created["active_profile"] == "pengui_openai_response"

    cloned = create_cloud_review_provider_profile(
        profile_id="pengui backup",
        label="Pengui 备份",
        template_profile_id="pengui_openai_response",
        path=cfg_path,
    )
    cloned_profiles = _require_profiles(cloned["profiles"])
    assert cloned_profiles["pengui_backup"]["base_url"] == "https://api.example.com"
    assert cloned_profiles["pengui_backup"]["api_key_env"] == "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY"

    switched = set_active_cloud_review_provider_profile(
        profile_id="pengui_backup",
        path=cfg_path,
    )
    assert switched["active_profile"] == "pengui_backup"


def test_delete_cloud_review_provider_profile_switches_active_and_keeps_one_remaining(tmp_path: Path) -> None:
    cfg_path = tmp_path / "runtime_data" / "system" / "cloud_review_provider_config.json"
    save_cloud_review_provider_config(
        active_profile="pengui_openai_response",
        auto_send_enabled=True,
        history_keep_limit=100,
        profiles={
            "pengui_openai_response": {
                "label": "Pengui GPT",
                "provider_kind": "openai_responses",
                "base_url": "https://api.example.com",
                "api_key_env": "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY",
                "model": "gpt-5.5",
                "timeout_seconds": 66,
                "enabled": True,
            },
            "mimo_anthropic_messages": {
                "label": "MiMo",
                "provider_kind": "anthropic_messages",
                "base_url": "https://api.mimo.example.com",
                "api_key_env": "CLOUD_REVIEW_MIMO_ANTHROPIC_MESSAGES_API_KEY",
                "model": "mimo-v2-pro",
                "timeout_seconds": 45,
                "enabled": False,
            },
        },
        path=cfg_path,
    )

    deleted = delete_cloud_review_provider_profile(
        profile_id="pengui_openai_response",
        path=cfg_path,
    )
    deleted_profiles = _require_profiles(deleted["profiles"])

    assert "pengui_openai_response" not in deleted_profiles
    assert "mimo_anthropic_messages" in deleted_profiles
    assert deleted["active_profile"] == "mimo_anthropic_messages"


def test_delete_cloud_review_provider_profile_rejects_last_remaining_profile(tmp_path: Path) -> None:
    cfg_path = tmp_path / "runtime_data" / "system" / "cloud_review_provider_config.json"
    save_cloud_review_provider_config(
        active_profile="pengui_openai_response",
        auto_send_enabled=True,
        history_keep_limit=100,
        profiles={
            "pengui_openai_response": {
                "label": "Pengui GPT",
                "provider_kind": "openai_responses",
                "base_url": "https://api.example.com",
                "api_key_env": "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY",
                "model": "gpt-5.5",
                "timeout_seconds": 66,
                "enabled": True,
            }
        },
        path=cfg_path,
    )

    try:
        delete_cloud_review_provider_profile(
            profile_id="pengui_openai_response",
            path=cfg_path,
        )
    except ValueError as exc:
        assert str(exc) == "profile_delete_requires_one_remaining"
    else:
        raise AssertionError("expected delete last profile to fail")


def test_cloud_review_provider_config_loads_legacy_inline_key_but_save_strips_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY", raising=False)
    cfg_path = tmp_path / "runtime_data" / "system" / "cloud_review_provider_config.json"
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(
        """
{
  "schema_version": "cloud_review_provider_config_v1",
  "updated_at": "2026-04-03T00:00:00+00:00",
  "active_profile": "pengui_openai_response",
  "auto_send_enabled": true,
  "history_keep_limit": 100,
  "profiles": {
    "pengui_openai_response": {
      "label": "Pengui GPT",
      "provider_kind": "openai_responses",
      "base_url": "https://api.example.com",
      "api_key": "sk-inline-legacy",
      "model": "gpt-5.5",
      "timeout_seconds": 30,
      "enabled": true
    }
  }
}
""".strip()
        + "\n",
        encoding="utf-8",
    )

    loaded = load_cloud_review_provider_config(path=cfg_path)
    summary = build_cloud_review_provider_config_summary(config=loaded)
    loaded_profiles = _require_profiles(loaded["profiles"])
    summary_profiles = _require_profiles(summary["profiles"])
    assert loaded_profiles["pengui_openai_response"]["api_key"] == "sk-inline-legacy"
    assert (
        loaded_profiles["pengui_openai_response"]["api_key_env"]
        == default_cloud_review_api_key_env_name("pengui_openai_response")
    )
    assert summary_profiles["pengui_openai_response"]["api_key_source"] == "env_ref_missing"
    legacy_api_key_masked = summary_profiles["pengui_openai_response"]["api_key_masked"]
    assert isinstance(legacy_api_key_masked, str)
    assert legacy_api_key_masked.startswith("sk-i")
    assert legacy_api_key_masked.endswith("gacy")
    assert summary_profiles["pengui_openai_response"]["legacy_inline_secret_present"] is True

    saved = save_cloud_review_provider_config(
        active_profile="pengui_openai_response",
        auto_send_enabled=True,
        history_keep_limit=100,
        profiles={
            "pengui_openai_response": {
                "label": "Pengui GPT",
                "provider_kind": "openai_responses",
                "base_url": "https://api.example.com",
                "api_key_env": "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY",
                "model": "gpt-5.5",
                "timeout_seconds": 30,
                "enabled": True,
            }
        },
        path=cfg_path,
    )

    assert _require_profiles(saved["profiles"])["pengui_openai_response"]["api_key"] == ""
    raw = cfg_path.read_text(encoding="utf-8")
    assert '"api_key":' not in raw
    assert '"api_key_env": "CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY"' in raw
