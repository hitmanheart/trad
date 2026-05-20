"""
文件路径：tests/unit/test_cloud_review_auto_service.py
文件名：test_cloud_review_auto_service.py
文件职责：保护 P3-Lite Auto 的自动云端归因闭环，避免后续把 provider 配置、历史轮转或失败不阻断主链口径改乱。
"""

from __future__ import annotations

import json
from pathlib import Path

import zservices.review.cloud_review_auto_service as auto_mod


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_build_openai_responses_url_accepts_root_or_v1_base_url() -> None:
    assert auto_mod._build_openai_responses_url("https://api.example.com") == "https://api.example.com/v1/responses"
    assert auto_mod._build_openai_responses_url("https://api.example.com/v1") == "https://api.example.com/v1/responses"
    assert auto_mod._build_openai_responses_url("https://api.example.com/v1/") == "https://api.example.com/v1/responses"


def test_post_openai_responses_ignores_environment_proxy(monkeypatch) -> None:
    captured: dict[str, object] = {}

    class _FakeResponse:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def read(self) -> bytes:
            return b'{"output":[]}'

    class _FakeOpener:
        def open(self, req, timeout):
            captured["url"] = req.full_url
            captured["timeout"] = timeout
            return _FakeResponse()

    def _fake_proxy_handler(proxies=None):
        captured["proxies"] = proxies
        return object()

    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:8888")
    monkeypatch.setattr(auto_mod.urllib.request, "ProxyHandler", _fake_proxy_handler)
    monkeypatch.setattr(auto_mod.urllib.request, "HTTPSHandler", lambda context=None: object())
    monkeypatch.setattr(auto_mod.urllib.request, "build_opener", lambda *handlers: _FakeOpener())

    status_code, payload, raw = auto_mod._post_openai_responses(
        base_url="https://api.example.com/v1",
        api_key="sk-test",
        body={"model": "gpt-5.5", "input": "ok"},
        timeout_seconds=12,
    )

    assert status_code == 200
    assert payload == {"output": []}
    assert raw == '{"output":[]}'
    assert captured["url"] == "https://api.example.com/v1/responses"
    assert captured["timeout"] == 12
    assert captured["proxies"] == {}


def test_run_cloud_review_auto_writes_formal_last_and_trims_history(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"
    cfg_path = runtime_root / "system" / "cloud_review_provider_config.json"
    monkeypatch.setenv("CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY", "sk-test")
    _write_json(
        cfg_path,
        {
            "schema_version": "cloud_review_provider_config_v1",
            "updated_at": "2026-04-03T00:00:00+00:00",
            "active_profile": "pengui_openai_response",
            "auto_send_enabled": True,
            "history_keep_limit": 3,
            "profiles": {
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
        },
    )
    hist_dir = runtime_root / "review" / "cloud_review_history"
    hist_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(5):
        _write_json(hist_dir / f"2026-03-2{idx}__20260403T00000{idx}Z.json", {"idx": idx})
    payload_hist_dir = runtime_root / "review" / "cloud_review_payload_history"
    payload_hist_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(5):
        _write_json(payload_hist_dir / f"2026-03-2{idx}__20260403T00000{idx}Z.json", {"idx": idx})
    scene_hist_dir = runtime_root / "review" / "cloud_review_scene_history" / "governance_case"
    scene_hist_dir.mkdir(parents=True, exist_ok=True)
    for idx in range(5):
        _write_json(scene_hist_dir / f"2026-03-2{idx}__20260403T00000{idx}Z.json", {"idx": idx})

    monkeypatch.setattr(
        auto_mod,
        "generate_cloud_review_payload",
        lambda **kwargs: {
            "status": "ok",
            "as_of_date": "2026-04-03",
            "review_scene": "governance_case",
            "scene_label": "治理案卷复盘",
            "evidence_level": "real",
            "window_type": "single_case",
            "window_start": "2026-04-03",
            "window_end": "2026-04-03",
            "producer_task_type": "review_case_pack",
            "prompt_bundle": {"system_prompt": "sys", "user_prompt": "usr"},
            "review_request": {},
        },
    )
    monkeypatch.setattr(
        auto_mod,
        "_post_openai_responses",
        lambda **kwargs: (
            200,
            {
                "output": [
                    {
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {
                                        "primary_cause": {"code": "x", "summary": "y", "evidence_refs": ["review_case_pack"]},
                                        "attribution_breakdown": [
                                            {"code": "x", "weight": 1.0, "summary": "y"}
                                        ],
                                        "guard_grade": "B",
                                        "read_only": True,
                                        "recommendations": ["先看 paper"],
                                        "missing_facts": [],
                                    },
                                    ensure_ascii=False,
                                ),
                            }
                        ]
                    }
                ]
            },
            "{}",
        ),
    )

    result = auto_mod.run_cloud_review_auto(
        as_of_date="2026-04-03",
        input_root=runtime_root,
        output_root=runtime_root,
        force=False,
        config_path=cfg_path,
    )

    assert result["status"] == "ok"
    assert (runtime_root / "review" / "cloud_review_last.json").exists()
    assert (runtime_root / "review" / "cloud_review_delivery_last.json").exists()
    assert len(list((runtime_root / "review" / "cloud_review_history").glob("*.json"))) == 3
    assert len(list((runtime_root / "review" / "cloud_review_scene_history" / "governance_case").glob("*.json"))) == 3
    assert len(list((runtime_root / "review" / "cloud_review_payload_history").glob("*.json"))) == 3


def test_run_cloud_review_auto_fail_closed_when_auto_send_disabled(tmp_path: Path) -> None:
    runtime_root = tmp_path / "runtime_data"
    cfg_path = runtime_root / "system" / "cloud_review_provider_config.json"
    _write_json(
        cfg_path,
        {
            "schema_version": "cloud_review_provider_config_v1",
            "updated_at": "2026-04-03T00:00:00+00:00",
            "active_profile": "pengui_openai_response",
            "auto_send_enabled": False,
            "history_keep_limit": 100,
            "profiles": {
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
        },
    )

    result = auto_mod.run_cloud_review_auto(
        as_of_date="2026-04-03",
        input_root=runtime_root,
        output_root=runtime_root,
        force=False,
        config_path=cfg_path,
    )

    assert result["status"] == "auto_send_disabled"
    assert (runtime_root / "review" / "cloud_review_delivery_last.json").exists()
    assert not (runtime_root / "review" / "cloud_review_last.json").exists()


def test_run_cloud_review_auto_accepts_realistic_model_json_shape(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"
    cfg_path = runtime_root / "system" / "cloud_review_provider_config.json"
    monkeypatch.setenv("CLOUD_REVIEW_PENGUI_OPENAI_RESPONSE_API_KEY", "sk-test")
    _write_json(
        cfg_path,
        {
            "schema_version": "cloud_review_provider_config_v1",
            "updated_at": "2026-04-03T00:00:00+00:00",
            "active_profile": "pengui_openai_response",
            "auto_send_enabled": True,
            "history_keep_limit": 10,
            "profiles": {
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
        },
    )
    monkeypatch.setattr(
        auto_mod,
        "generate_cloud_review_payload",
        lambda **kwargs: {
            "status": "ok",
            "as_of_date": "2026-04-03",
            "prompt_bundle": {"system_prompt": "sys", "user_prompt": "usr"},
            "review_request": {},
        },
    )
    monkeypatch.setattr(
        auto_mod,
        "_post_openai_responses",
        lambda **kwargs: (
            200,
            {
                "output": [
                    {
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {
                                        "primary_cause": {"summary": "主要问题是没信号", "evidence_refs": ["review_case_pack"]},
                                        "attribution_breakdown": [
                                            {"factor": "无有效信号", "weight": 0.7, "detail": "主因"},
                                            {"factor": "证据不足", "weight": 0.3, "detail": "次因"},
                                        ],
                                        "guard_grade": "A",
                                        "read_only": True,
                                        "recommendations": {"D": [{"recommended": "先补 paper"}]},
                                        "missing_facts": [{"point": "缺少更多 real case"}],
                                    },
                                    ensure_ascii=False,
                                ),
                            }
                        ]
                    }
                ]
            },
            "{}",
        ),
    )

    result = auto_mod.run_cloud_review_auto(
        as_of_date="2026-04-03",
        input_root=runtime_root,
        output_root=runtime_root,
        force=False,
        config_path=cfg_path,
    )

    assert result["status"] == "ok"
    assert (runtime_root / "review" / "cloud_review_last.json").exists()


def test_run_cloud_review_auto_accepts_legacy_inline_api_key_for_transition(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"
    cfg_path = runtime_root / "system" / "cloud_review_provider_config.json"
    _write_json(
        cfg_path,
        {
            "schema_version": "cloud_review_provider_config_v1",
            "updated_at": "2026-04-03T00:00:00+00:00",
            "active_profile": "pengui_openai_response",
            "auto_send_enabled": True,
            "history_keep_limit": 10,
            "profiles": {
                "pengui_openai_response": {
                    "label": "Pengui GPT",
                    "provider_kind": "openai_responses",
                    "base_url": "https://api.example.com",
                    "api_key": "sk-inline-legacy",
                    "model": "gpt-5.5",
                    "timeout_seconds": 30,
                    "enabled": True,
                }
            },
        },
    )
    monkeypatch.setattr(
        auto_mod,
        "generate_cloud_review_payload",
        lambda **kwargs: {
            "status": "ok",
            "as_of_date": "2026-04-03",
            "prompt_bundle": {"system_prompt": "sys", "user_prompt": "usr"},
            "review_request": {},
        },
    )
    monkeypatch.setattr(
        auto_mod,
        "_post_openai_responses",
        lambda **kwargs: (
            200,
            {
                "output": [
                    {
                        "content": [
                            {
                                "type": "output_text",
                                "text": json.dumps(
                                    {
                                        "primary_cause": {"summary": "主要问题是没信号", "evidence_refs": ["review_case_pack"]},
                                        "attribution_breakdown": [{"factor": "无有效信号", "weight": 1.0, "detail": "主因"}],
                                        "guard_grade": "A",
                                        "read_only": True,
                                        "recommendations": [],
                                        "missing_facts": [],
                                    },
                                    ensure_ascii=False,
                                ),
                            }
                        ]
                    }
                ]
            },
            "{}",
        ),
    )

    result = auto_mod.run_cloud_review_auto(
        as_of_date="2026-04-03",
        input_root=runtime_root,
        output_root=runtime_root,
        force=False,
        config_path=cfg_path,
    )

    assert result["status"] == "ok"


def test_run_cloud_review_auto_if_source_fresh_skips_duplicate_signature(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"
    calls: list[dict[str, str | None]] = []

    def _fake_run(**kwargs):
        calls.append(
            {
                "review_scene": kwargs.get("review_scene"),
                "producer_task_type": kwargs.get("producer_task_type"),
                "as_of_date": kwargs.get("as_of_date"),
            }
        )
        return {
            "status": "ok",
            "as_of_date": "2026-04-04",
            "review_scene": kwargs.get("review_scene"),
            "window_end": "2026-04-04",
        }

    monkeypatch.setattr(auto_mod, "run_cloud_review_auto", _fake_run)

    first = auto_mod.run_cloud_review_auto_if_source_fresh(
        as_of_date="2026-04-04",
        output_root=runtime_root,
        review_scene="paper_trading_window",
        producer_task_type="paper_trading_window",
        source_signature="2026-04-04|ok",
        source_meta={"window_end": "2026-04-04"},
    )
    second = auto_mod.run_cloud_review_auto_if_source_fresh(
        as_of_date="2026-04-04",
        output_root=runtime_root,
        review_scene="paper_trading_window",
        producer_task_type="paper_trading_window",
        source_signature="2026-04-04|ok",
        source_meta={"window_end": "2026-04-04"},
    )

    receipt_path = runtime_root / "review" / "cloud_review_auto_scene_receipts" / "paper_trading_window.json"
    assert first["status"] == "ok"
    assert second["status"] == "duplicate_source_skipped"
    assert len(calls) == 1
    assert receipt_path.exists()


def test_run_cloud_review_auto_if_source_fresh_does_not_persist_receipt_when_auto_send_disabled(tmp_path: Path, monkeypatch) -> None:
    runtime_root = tmp_path / "runtime_data"

    monkeypatch.setattr(
        auto_mod,
        "run_cloud_review_auto",
        lambda **kwargs: {
            "status": "auto_send_disabled",
            "review_scene": kwargs.get("review_scene"),
            "as_of_date": kwargs.get("as_of_date"),
        },
    )

    result = auto_mod.run_cloud_review_auto_if_source_fresh(
        as_of_date="2026-04-04",
        output_root=runtime_root,
        review_scene="training_post_eval",
        producer_task_type="training_post_eval",
        source_signature="batch-1|2026-04-04|stable,trend",
        source_meta={"batch_id": "batch-1"},
    )

    receipt_path = runtime_root / "review" / "cloud_review_auto_scene_receipts" / "training_post_eval.json"
    assert result["status"] == "auto_send_disabled"
    assert not receipt_path.exists()
