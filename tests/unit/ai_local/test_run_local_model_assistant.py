"""
文件路径：tests/unit/ai_local/test_run_local_model_assistant.py
文件名：test_run_local_model_assistant.py
文件职责：验证本地模型助手统一调用入口的规范加载、输入隔离和回执契约。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai_local import run_local_model_assistant as assistant


def _task(*, task_id: str = "task_demo") -> dict[str, object]:
    return {
        "task_id": task_id,
        "objective": "核对给定材料",
        "risk_level": "low",
        "allowed_inputs": ["evidence.txt"],
        "evidence_cutoff": "2026-09-01T12:00:00+08:00",
        "allowed_actions": ["read_provided_evidence", "draft_findings"],
        "forbidden_actions": ["write_files", "network", "formal_decision"],
        "output_format": "fixed_json",
        "escalation_conditions": ["证据冲突"],
    }


def _result() -> dict[str, object]:
    return {
        "status": "ok",
        "facts": [],
        "derived_facts": [],
        "hypotheses": [],
        "unknowns": [],
        "findings": [],
        "recommendations": [],
        "validation_plan": [],
        "escalation": [],
        "confidence": {"level": "low", "reason": "仅有一份输入"},
    }


def test_parse_result_accepts_json_code_fence() -> None:
    parsed = assistant._parse_result_content(f"```json\n{json.dumps(_result(), ensure_ascii=False)}\n```")
    assert parsed["status"] == "ok"


def test_parse_result_rejects_missing_contract_key() -> None:
    payload = _result()
    del payload["facts"]
    with pytest.raises(assistant.LocalModelAssistantError, match="local_model_result_missing_keys:facts"):
        assistant._validate_result(payload)


def test_safe_input_path_rejects_outside_and_sensitive_paths(tmp_path: Path) -> None:
    with pytest.raises(assistant.LocalModelAssistantError, match="input_outside_project"):
        assistant._safe_input_path(tmp_path, str(tmp_path.parent / "outside.txt"))

    secret = tmp_path / "api_token.txt"
    secret.write_text("secret", encoding="utf-8")
    with pytest.raises(assistant.LocalModelAssistantError, match="sensitive_input_rejected"):
        assistant._safe_input_path(tmp_path, str(secret))


def test_run_injects_policy_and_writes_only_local_run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    (tmp_path / "ai_local").mkdir()
    (tmp_path / assistant.POLICY_RELATIVE_PATH).write_text("# qwen policy\n", encoding="utf-8")
    (tmp_path / "evidence.txt").write_text("fact: 1\n", encoding="utf-8")
    task_path = tmp_path / "task.json"
    task_path.write_text(json.dumps(_task(), ensure_ascii=False), encoding="utf-8")
    captured: dict[str, str] = {}

    def fake_call(
        endpoint: str,
        model: str,
        system_prompt: str,
        user_prompt: str,
        timeout: float,
        *,
        num_predict: int,
    ) -> dict[str, object]:
        captured.update({"endpoint": endpoint, "model": model, "system": system_prompt, "user": user_prompt})
        assert num_predict == assistant.DEFAULT_NUM_PREDICT
        return {"message": {"content": json.dumps(_result(), ensure_ascii=False)}}

    monkeypatch.setattr(assistant, "_project_root", lambda: tmp_path)
    monkeypatch.setattr(assistant, "_probe_ollama", lambda endpoint, timeout: [assistant.DEFAULT_MODEL])
    monkeypatch.setattr(assistant, "_call_ollama", fake_call)
    output = assistant.run(task_path, endpoint=assistant.DEFAULT_ENDPOINT, model=assistant.DEFAULT_MODEL, timeout=2)

    run_dir = Path(str(output["run_dir"]))
    assert run_dir == tmp_path / assistant.RUNS_RELATIVE_PATH / "task_demo"
    assert captured["system"] == "# qwen policy\n"
    assert "evidence.txt" in captured["user"]
    assert (run_dir / "request.json").exists()
    assert (run_dir / "response.raw.json").exists()
    assert (run_dir / "result.json").exists()
    receipt = json.loads((run_dir / "receipt.json").read_text(encoding="utf-8"))
    assert receipt["status"] == "success"
    assert receipt["network_mode"] == "ollama_endpoint_only"
    assert receipt["num_predict"] == assistant.DEFAULT_NUM_PREDICT


def test_resolve_num_predict_supports_bounded_explicit_override() -> None:
    assert assistant._resolve_num_predict({"max_output_tokens": 2048}) == 2048
    with pytest.raises(assistant.LocalModelAssistantError, match="max_output_tokens_out_of_range"):
        assistant._resolve_num_predict({"max_output_tokens": 64})
