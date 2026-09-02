"""
文件路径：ai_local/run_local_model_assistant.py
文件名：run_local_model_assistant.py
文件职责：通过统一任务信封调用本地模型，自动加载工作规范并校验 research-only 回执。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import cast
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

DEFAULT_MODEL = "qwen3.8-codefix:27b"
DEFAULT_ENDPOINT = "http://127.0.0.1:11434/api/chat"
DEFAULT_NUM_PREDICT = 2048
MIN_NUM_PREDICT = 128
MAX_NUM_PREDICT = 8192
POLICY_RELATIVE_PATH = Path("ai_local") / "本地模型助手运行规范.md"
RUNS_RELATIVE_PATH = Path("ai_local") / "runtime" / "runs"
MAX_INPUT_BYTES = 120_000
MAX_TOTAL_INPUT_BYTES = 600_000
RUN_LOCK_NAME = ".run.lock"
RUN_LOCK_STALE_SECONDS = 900.0
RUN_LOCK_PID_PATTERN = re.compile(r"(?:^|\n)pid=(\d+)(?:\n|$)")
ALLOWED_STATUS = {"ok", "partial", "unavailable", "rejected"}
REQUIRED_RESULT_KEYS = {
    "status",
    "facts",
    "derived_facts",
    "hypotheses",
    "unknowns",
    "findings",
    "recommendations",
    "validation_plan",
    "escalation",
    "confidence",
}
SENSITIVE_NAME_PARTS = ("token", "secret", "password", "credential")
SENSITIVE_SUFFIXES = {".key", ".pem", ".p12", ".pfx"}


@dataclass(frozen=True)
class InputMaterial:
    path: Path
    relative_path: str
    sha256: str
    size_bytes: int
    text: str
    truncated: bool


class LocalModelAssistantError(RuntimeError):
    """Raised when the local assistant cannot produce a contract-valid result."""


class LocalModelAssistantBusyError(LocalModelAssistantError):
    """Raised when another process is writing the same task run directory."""


def _project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def _sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _read_json(path: Path) -> dict[str, object]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise LocalModelAssistantError(f"invalid_json_file:{path}:{exc}") from exc
    if not isinstance(payload, dict):
        raise LocalModelAssistantError(f"json_object_required:{path}")
    return cast(dict[str, object], payload)


def _require_string(payload: Mapping[str, object], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not value.strip():
        raise LocalModelAssistantError(f"task_field_required:{key}")
    return value.strip()


def _validate_task_envelope(task: Mapping[str, object]) -> None:
    _require_string(task, "task_id")
    _require_string(task, "objective")
    risk_level = _require_string(task, "risk_level")
    if risk_level not in {"low", "medium", "high"}:
        raise LocalModelAssistantError(f"invalid_risk_level:{risk_level}")
    _require_string(task, "evidence_cutoff")
    _require_string(task, "output_format")
    allowed_inputs = task.get("allowed_inputs")
    if not isinstance(allowed_inputs, list):
        raise LocalModelAssistantError("task_field_required:allowed_inputs")
    for item in allowed_inputs:
        if not isinstance(item, str) or not item.strip():
            raise LocalModelAssistantError("allowed_inputs_must_be_nonempty_paths")


def _resolve_num_predict(task: Mapping[str, object]) -> int:
    value = task.get("max_output_tokens", DEFAULT_NUM_PREDICT)
    if isinstance(value, bool) or not isinstance(value, int):
        raise LocalModelAssistantError("max_output_tokens_must_be_integer")
    if value < MIN_NUM_PREDICT or value > MAX_NUM_PREDICT:
        raise LocalModelAssistantError(
            f"max_output_tokens_out_of_range:{MIN_NUM_PREDICT}-{MAX_NUM_PREDICT}"
        )
    return int(value)


def _safe_input_path(project_root: Path, raw_path: str) -> tuple[Path, str]:
    candidate = Path(raw_path)
    if not candidate.is_absolute():
        candidate = project_root / candidate
    resolved = candidate.resolve()
    try:
        relative = resolved.relative_to(project_root.resolve())
    except ValueError as exc:
        raise LocalModelAssistantError(f"input_outside_project:{raw_path}") from exc
    name_lower = resolved.name.lower()
    if resolved.name.lower() == ".env" or any(part in name_lower for part in SENSITIVE_NAME_PARTS):
        raise LocalModelAssistantError(f"sensitive_input_rejected:{raw_path}")
    if resolved.suffix.lower() in SENSITIVE_SUFFIXES:
        raise LocalModelAssistantError(f"sensitive_input_rejected:{raw_path}")
    return resolved, relative.as_posix()


def _load_input_materials(project_root: Path, task: Mapping[str, object]) -> list[InputMaterial]:
    raw_inputs = task.get("allowed_inputs")
    if not isinstance(raw_inputs, list):
        raise LocalModelAssistantError("task_field_required:allowed_inputs")
    materials: list[InputMaterial] = []
    total_bytes = 0
    for raw_path in cast(list[object], raw_inputs):
        if not isinstance(raw_path, str):
            raise LocalModelAssistantError("allowed_inputs_must_be_nonempty_paths")
        path, relative_path = _safe_input_path(project_root, raw_path.strip())
        if not path.is_file():
            raise LocalModelAssistantError(f"input_file_missing:{relative_path}")
        try:
            raw_bytes = path.read_bytes()
        except OSError as exc:
            raise LocalModelAssistantError(f"input_file_unreadable:{relative_path}:{exc}") from exc
        digest = _sha256_bytes(raw_bytes)
        total_bytes += len(raw_bytes)
        if total_bytes > MAX_TOTAL_INPUT_BYTES:
            raise LocalModelAssistantError("input_total_too_large:provide_excerpt")
        truncated = len(raw_bytes) > MAX_INPUT_BYTES
        visible_bytes = raw_bytes[:MAX_INPUT_BYTES]
        try:
            text = visible_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise LocalModelAssistantError(f"input_not_utf8:{relative_path}") from exc
        if truncated:
            text += f"\n[INPUT_TRUNCATED original_bytes={len(raw_bytes)} limit={MAX_INPUT_BYTES}]"
        materials.append(
            InputMaterial(
                path=path,
                relative_path=relative_path,
                sha256=digest,
                size_bytes=len(raw_bytes),
                text=text,
                truncated=truncated,
            )
        )
    return materials


def _policy_text_and_hash(project_root: Path) -> tuple[str, str]:
    policy_path = project_root / POLICY_RELATIVE_PATH
    try:
        raw = policy_path.read_bytes()
    except OSError as exc:
        raise LocalModelAssistantError(f"local_model_policy_unreadable:{policy_path}:{exc}") from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise LocalModelAssistantError(f"local_model_policy_not_utf8:{policy_path}") from exc
    return text, _sha256_bytes(raw)


def _build_user_prompt(task: Mapping[str, object], materials: list[InputMaterial]) -> str:
    task_json = json.dumps(task, ensure_ascii=False, indent=2, sort_keys=True)
    sections = [
        "你必须严格遵守 system 提示中的本地模型助手运行规范。",
        "以下任务信封是唯一任务范围；不得扩大 allowed_inputs，不得执行未列出的动作。",
        "TASK_ENVELOPE:",
        task_json,
        "INPUT_MATERIALS:",
    ]
    for material in materials:
        sections.extend(
            [
                f"--- {material.relative_path} sha256={material.sha256} as_bytes={material.size_bytes} ---",
                material.text,
            ]
        )
    sections.extend(
        [
            "只返回 output_format 要求的 JSON 对象，不要使用 Markdown 围栏，不要补写输入中不存在的事实。",
        ]
    )
    return "\n".join(sections)


def _validate_result(payload: object) -> dict[str, object]:
    if not isinstance(payload, dict):
        raise LocalModelAssistantError("local_model_result_must_be_object")
    result = cast(dict[str, object], payload)
    missing = sorted(REQUIRED_RESULT_KEYS.difference(result))
    if missing:
        raise LocalModelAssistantError(f"local_model_result_missing_keys:{','.join(missing)}")
    status = result.get("status")
    if not isinstance(status, str) or status not in ALLOWED_STATUS:
        raise LocalModelAssistantError(f"local_model_result_invalid_status:{status}")
    for key in REQUIRED_RESULT_KEYS - {"status", "confidence"}:
        if not isinstance(result.get(key), list):
            raise LocalModelAssistantError(f"local_model_result_field_must_be_list:{key}")
    confidence = result.get("confidence")
    if not isinstance(confidence, dict):
        raise LocalModelAssistantError("local_model_result_confidence_must_be_object")
    return result


def _parse_result_content(content: str) -> dict[str, object]:
    normalized = content.strip()
    if normalized.startswith("```") and normalized.endswith("```"):
        lines = normalized.splitlines()
        if len(lines) >= 3:
            normalized = "\n".join(lines[1:-1]).strip()
    try:
        payload = json.loads(normalized)
    except json.JSONDecodeError as exc:
        raise LocalModelAssistantError(f"local_model_result_invalid_json:{exc}") from exc
    return _validate_result(payload)


def _call_ollama(
    endpoint: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout: float,
    *,
    num_predict: int = DEFAULT_NUM_PREDICT,
) -> dict[str, object]:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "stream": False,
        "think": False,
        # The assistant contract is a compact JSON readout.  Keep the default
        # bounded, but large enough for a normal facts/hypotheses/findings
        # response; callers can explicitly request a larger budget for a
        # separately governed task.
        "options": {"temperature": 0.1, "num_predict": int(num_predict)},
    }
    request = Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise LocalModelAssistantError(f"ollama_request_failed:{exc}") from exc
    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LocalModelAssistantError(f"ollama_response_invalid_json:{exc}") from exc
    if not isinstance(decoded, dict):
        raise LocalModelAssistantError("ollama_response_must_be_object")
    return cast(dict[str, object], decoded)


def _tags_endpoint(chat_endpoint: str) -> str:
    parsed = urlparse(chat_endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise LocalModelAssistantError("invalid_ollama_endpoint")
    return f"{parsed.scheme}://{parsed.netloc}/api/tags"


def _probe_ollama(endpoint: str, timeout: float) -> list[str]:
    """探测显式配置的 Ollama 地址并返回服务端模型名。"""
    tags_url = _tags_endpoint(endpoint)
    request = Request(tags_url, headers={"Accept": "application/json"}, method="GET")
    try:
        with urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8")
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise LocalModelAssistantError(
            f"ollama_unavailable:{tags_url}:请启动 Ollama，或设置 TRAD_OLLAMA_ENDPOINT 为可访问的地址:{exc}"
        ) from exc
    try:
        decoded = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise LocalModelAssistantError(f"ollama_tags_invalid_json:{exc}") from exc
    if not isinstance(decoded, dict):
        raise LocalModelAssistantError("ollama_tags_must_be_object")
    models = decoded.get("models")
    if not isinstance(models, list):
        raise LocalModelAssistantError("ollama_tags_missing_models")
    names: list[str] = []
    for model in cast(list[object], models):
        if isinstance(model, dict):
            name = model.get("name")
            if isinstance(name, str) and name.strip():
                names.append(name.strip())
    return sorted(set(names))


def _raw_content(response: Mapping[str, object]) -> str:
    message = response.get("message")
    if not isinstance(message, dict):
        raise LocalModelAssistantError("ollama_response_missing_message")
    content = message.get("content")
    if not isinstance(content, str) or not content.strip():
        raise LocalModelAssistantError("ollama_response_missing_content")
    return content


def _write_json(path: Path, payload: Mapping[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _acquire_run_lock(run_root: Path) -> Path:
    """Prevent concurrent invocations from overwriting one task's receipt."""

    run_root.mkdir(parents=True, exist_ok=True)
    lock_path = run_root / RUN_LOCK_NAME
    try:
        descriptor = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError as exc:
        try:
            lock_text = lock_path.read_text(encoding="ascii")
            lock_stat = lock_path.stat()
        except OSError:
            lock_text = ""
            lock_stat = None
        lock_pid_match = RUN_LOCK_PID_PATTERN.search(lock_text)
        lock_pid = int(lock_pid_match.group(1)) if lock_pid_match else None
        process_alive: bool | None = None
        if lock_pid is not None:
            try:
                os.kill(lock_pid, 0)
            except ProcessLookupError:
                process_alive = False
            except (OSError, PermissionError):
                process_alive = None
            else:
                process_alive = True
        age_seconds = (
            time.time() - lock_stat.st_mtime
            if lock_stat is not None
            else 0.0
        )
        stale_reclaimable = (
            age_seconds > RUN_LOCK_STALE_SECONDS
            and process_alive is False
        )
        if stale_reclaimable:
            try:
                lock_path.unlink()
            except OSError as unlink_exc:
                raise LocalModelAssistantBusyError(
                    f"local_model_task_busy:{run_root.name}"
                ) from unlink_exc
            return _acquire_run_lock(run_root)
        raise LocalModelAssistantBusyError(f"local_model_task_busy:{run_root.name}") from exc
    try:
        os.write(descriptor, f"pid={os.getpid()}\ncreated_at_epoch={time.time():.6f}\n".encode("ascii"))
    except OSError:
        try:
            lock_path.unlink()
        except OSError:
            pass
        raise
    finally:
        os.close(descriptor)
    return lock_path


def _release_run_lock(lock_path: Path) -> None:
    try:
        lock_path.unlink()
    except FileNotFoundError:
        return
    except OSError:
        return


def run(task_path: Path, *, endpoint: str, model: str, timeout: float, output_root: Path | None = None) -> dict[str, object]:
    project_root = _project_root()
    task = _read_json(task_path)
    _validate_task_envelope(task)
    task_id = _require_string(task, "task_id")
    num_predict = _resolve_num_predict(task)
    policy_text, policy_hash = _policy_text_and_hash(project_root)
    materials = _load_input_materials(project_root, task)
    run_root = output_root or (project_root / RUNS_RELATIVE_PATH / task_id)
    run_root = run_root.resolve()
    try:
        run_root.relative_to((project_root / RUNS_RELATIVE_PATH).resolve())
    except ValueError as exc:
        raise LocalModelAssistantError("output_root_outside_local_model_runs") from exc
    lock_path = _acquire_run_lock(run_root)
    available_models: list[str] = []
    input_manifest = [
        {
            "path": material.relative_path,
            "sha256": material.sha256,
            "size_bytes": material.size_bytes,
            "truncated": material.truncated,
        }
        for material in materials
    ]
    request_meta: dict[str, object] = {
        "task": task,
        "model": model,
        "endpoint": endpoint,
        "network_mode": "ollama_endpoint_only",
        "endpoint_discovery": "explicit_endpoint_api_tags",
        "available_models": available_models,
        "num_predict": num_predict,
        "policy_path": POLICY_RELATIVE_PATH.as_posix(),
        "policy_sha256": policy_hash,
        "input_manifest": input_manifest,
        "created_at_epoch": time.time(),
    }
    try:
        _write_json(run_root / "request.json", request_meta)
        user_prompt = _build_user_prompt(task, materials)
        started = time.time()
        try:
            available_models = _probe_ollama(endpoint, timeout)
            if model not in available_models:
                candidate_text = ",".join(available_models) if available_models else "none"
                raise LocalModelAssistantError(
                    f"local_model_not_found:requested={model}:available_models={candidate_text}:"
                    "请明确设置 TRAD_LOCAL_MODEL 或 --model，不自动切换模型"
                )
            request_meta["available_models"] = available_models
            _write_json(run_root / "request.json", request_meta)
            response = _call_ollama(
                endpoint,
                model,
                policy_text,
                user_prompt,
                timeout,
                num_predict=num_predict,
            )
            raw_content = _raw_content(response)
            result = _parse_result_content(raw_content)
            _write_json(run_root / "response.raw.json", response)
            _write_json(run_root / "result.json", result)
            receipt: dict[str, object] = {
                "status": "success",
                "task_id": task_id,
                "model": model,
                "policy_path": POLICY_RELATIVE_PATH.as_posix(),
                "policy_sha256": policy_hash,
                "network_mode": "ollama_endpoint_only",
                "available_models": available_models,
                "num_predict": num_predict,
                "input_manifest": input_manifest,
                "elapsed_seconds": round(time.time() - started, 3),
            }
            _write_json(run_root / "receipt.json", receipt)
            return {"run_dir": run_root.as_posix(), "receipt": receipt, "result": result}
        except LocalModelAssistantError as exc:
            receipt = {
                "status": "failed",
                "task_id": task_id,
                "model": model,
                "policy_path": POLICY_RELATIVE_PATH.as_posix(),
                "policy_sha256": policy_hash,
                "network_mode": "ollama_endpoint_only",
                "available_models": available_models,
                "input_manifest": input_manifest,
                "elapsed_seconds": round(time.time() - started, 3),
                "error": str(exc),
            }
            _write_json(run_root / "receipt.json", receipt)
            raise
    finally:
        _release_run_lock(lock_path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="按 trad 本地模型助手规范调用 Ollama。")
    parser.add_argument("--task", required=True, type=Path, help="任务信封 JSON 文件")
    parser.add_argument("--endpoint", default=os.getenv("TRAD_OLLAMA_ENDPOINT", DEFAULT_ENDPOINT))
    parser.add_argument("--model", default=os.getenv("TRAD_LOCAL_MODEL", DEFAULT_MODEL))
    parser.add_argument("--timeout", type=float, default=120.0)
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    try:
        output = run(args.task, endpoint=str(args.endpoint), model=str(args.model), timeout=float(args.timeout))
    except LocalModelAssistantError as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 2
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
