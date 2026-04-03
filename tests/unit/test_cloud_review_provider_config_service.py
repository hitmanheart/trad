"""
文件路径：tests/unit/test_cloud_review_provider_config_service.py
文件名：test_cloud_review_provider_config_service.py
文件职责：保护云端归因 provider 配置的统一管理口径，避免未来多厂商 / 多版本 API 配置再次散乱。
"""

from __future__ import annotations

from pathlib import Path

from zservices.review.cloud_review_provider_config_service import (
    build_cloud_review_provider_config_summary,
    create_cloud_review_provider_profile,
    load_cloud_review_provider_config,
    save_cloud_review_provider_config,
    set_active_cloud_review_provider_profile,
)


def test_cloud_review_provider_config_roundtrip_and_masking(tmp_path: Path) -> None:
    cfg_path = tmp_path / "runtime_data" / "system" / "cloud_review_provider_config.json"
    saved = save_cloud_review_provider_config(
        active_profile="pengui_openai_response",
        auto_send_enabled=True,
        history_keep_limit=123,
        profiles={
            "pengui_openai_response": {
                "label": "Pengui GPT",
                "provider_kind": "openai_responses",
                "base_url": "https://api.example.com",
                "api_key": "sk-test-12345678",
                "model": "gpt-5.4",
                "timeout_seconds": 66,
                "enabled": True,
            }
        },
        path=cfg_path,
    )

    assert saved["active_profile"] == "pengui_openai_response"
    assert saved["auto_send_enabled"] is True
    assert saved["history_keep_limit"] == 123
    assert saved["profiles"]["pengui_openai_response"]["api_key"] == "sk-test-12345678"

    loaded = load_cloud_review_provider_config(path=cfg_path)
    summary = build_cloud_review_provider_config_summary(config=loaded)
    assert summary["profiles"]["pengui_openai_response"]["api_key_masked"].startswith("sk-t")
    assert summary["profiles"]["pengui_openai_response"]["api_key_masked"].endswith("5678")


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
                "api_key": "sk-test-12345678",
                "model": "gpt-5.4",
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
    assert "mimo_prod" in created["profiles"]
    assert created["profiles"]["mimo_prod"]["label"] == "MiMo 正式"
    assert created["active_profile"] == "pengui_openai_response"

    cloned = create_cloud_review_provider_profile(
        profile_id="pengui backup",
        label="Pengui 备份",
        template_profile_id="pengui_openai_response",
        path=cfg_path,
    )
    assert cloned["profiles"]["pengui_backup"]["base_url"] == "https://api.example.com"
    assert cloned["profiles"]["pengui_backup"]["api_key"] == "sk-test-12345678"

    switched = set_active_cloud_review_provider_profile(
        profile_id="pengui_backup",
        path=cfg_path,
    )
    assert switched["active_profile"] == "pengui_backup"
