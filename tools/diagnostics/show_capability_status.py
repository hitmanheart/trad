"""
文件路径：tools/diagnostics/show_capability_status.py
文件名：show_capability_status.py
文件职责：
- 汇总 Pandera / RL Optuna / LGBM Optuna / QuantStats 可插拔能力的当前状态、边界与查看入口；
- 输出旧 HPO 入口的只读审计结论，帮助新人或新 AI 窗口先判断"旧入口还能不能用"；
- 可选把状态摘要写入 runtime_data/tmp/capability_status_overview.json，不写正式 latest/history/manifest。
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from importlib.util import find_spec
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parents[2]
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

from share.validation.pandera_observability import get_pandera_readonly_alerts_path
from share.validation.pandera_runtime import is_pandera_validation_enabled

_STATUS_ARTIFACT_NAME = "capability_status_overview.json"
_ACTIVE_OPTUNA_PARAM_SECTION = "ppo_train_config"
_ACTIVE_OPTUNA_ALLOWED_KEYS = ("learning_rate", "batch_size", "n_epochs")
_SUPPORTED_OPTUNA_RESEARCH_KEYS = (
    "learning_rate",
    "batch_size",
    "n_epochs",
    "gamma",
    "ent_coef",
    "gae_lambda",
    "vf_coef",
    "max_grad_norm",
    "clip_range",
    "n_steps",
)


def _utc_now_iso() -> str:
    return datetime.now(tz=timezone.utc).replace(microsecond=0).isoformat()


def _normalize_path(path: Path) -> str:
    return str(path).replace("\\", "/")


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _read_json_object(path: Path) -> dict[str, Any]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {}
    return payload if isinstance(payload, dict) else {}


def _contains(path: Path, needle: str) -> bool:
    return needle in _read_text(path)


def _requirements_declares(repo_root: Path, package_name: str) -> bool:
    req_path = repo_root / "requirements.txt"
    lowered = package_name.strip().lower()
    for raw_line in _read_text(req_path).splitlines():
        line = raw_line.strip().lower()
        if not line or line.startswith("#"):
            continue
        if line.startswith(lowered):
            return True
    return False


def _iter_candidate_files(
    repo_root: Path,
    *,
    roots: tuple[str, ...],
    suffixes: tuple[str, ...],
) -> list[Path]:
    candidates: list[Path] = []
    for raw_root in roots:
        target = repo_root / raw_root
        if target.is_file() and target.suffix.lower() in suffixes:
            candidates.append(target)
            continue
        if not target.is_dir():
            continue
        for path in target.rglob("*"):
            if path.is_file() and path.suffix.lower() in suffixes:
                candidates.append(path)
    return candidates


def _find_text_hits(
    repo_root: Path,
    needle: str,
    *,
    roots: tuple[str, ...],
    suffixes: tuple[str, ...] = (".py",),
) -> list[str]:
    hits: list[str] = []
    for path in _iter_candidate_files(repo_root, roots=roots, suffixes=suffixes):
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        if needle in text:
            hits.append(_normalize_path(path.relative_to(repo_root)))
    hits.sort()
    return hits


def _module_available(module_name: str) -> bool:
    try:
        return find_spec(module_name) is not None
    except (ImportError, AttributeError, ValueError):
        return False


def _build_legacy_hpo_physical_delete_candidates(hpo_config_path: Path) -> dict[str, list[str]]:
    payload = _read_json_object(hpo_config_path)
    hpo_settings = payload.get("hpo_settings") if isinstance(payload.get("hpo_settings"), dict) else {}
    param_space = payload.get("param_space") if isinstance(payload.get("param_space"), dict) else {}
    ppo_train_config = (
        param_space.get(_ACTIVE_OPTUNA_PARAM_SECTION)
        if isinstance(param_space.get(_ACTIVE_OPTUNA_PARAM_SECTION), dict)
        else {}
    )

    keep_for_research_reuse: list[str] = []
    if "direction" in hpo_settings:
        keep_for_research_reuse.append(
            "config/optuna_research_config.json::hpo_settings.direction 当前仍被 Optuna research-only runner 用来决定 maximize/minimize。"
        )
    kept_training_keys = [key for key in _ACTIVE_OPTUNA_ALLOWED_KEYS if key in ppo_train_config]
    if kept_training_keys:
        keep_for_research_reuse.append(
            "config/optuna_research_config.json::param_space.ppo_train_config."
            + " / ".join(kept_training_keys)
            + " 当前仍是 Optuna research-only 第一试点实际消费的训练域参数空间。"
        )
    kept_supported_research_keys = [
        key
        for key in ppo_train_config.keys()
        if key in _SUPPORTED_OPTUNA_RESEARCH_KEYS and key not in _ACTIVE_OPTUNA_ALLOWED_KEYS
    ]
    if kept_supported_research_keys:
        keep_for_research_reuse.append(
            "config/optuna_research_config.json::param_space.ppo_train_config."
            + " / ".join(kept_supported_research_keys)
            + " 当前属于 RL training runtime 正式白名单内的 research-only 可扩展参数；默认 runner 不会自动放开，需显式传 allowed-keys。"
        )

    candidate_config_field_cleanup: list[str] = []
    unused_hpo_setting_keys = [
        key
        for key in ("study_name", "storage", "n_trials", "timeout", "n_jobs", "load_if_exists", "results_path")
        if key in hpo_settings
    ]
    if unused_hpo_setting_keys:
        candidate_config_field_cleanup.append(
            "config/optuna_research_config.json::hpo_settings."
            + " / ".join(unused_hpo_setting_keys)
            + " 当前未被 run_optuna_research_once.py 消费，可在确认无人依赖后清理。"
        )
    if "strategy_to_optimize" in payload:
        candidate_config_field_cleanup.append(
            "config/optuna_research_config.json::strategy_to_optimize 当前未被 Optuna research-only runner 消费，可列为物理删除候选。"
        )
    if isinstance(param_space.get("env_config"), dict):
        candidate_config_field_cleanup.append(
            "config/optuna_research_config.json::param_space.env_config 当前未接入 Optuna 研究链，可列为物理删除候选。"
        )
    if isinstance(param_space.get("action_discretization"), dict):
        candidate_config_field_cleanup.append(
            "config/optuna_research_config.json::param_space.action_discretization 当前未接入 Optuna 研究链，可列为物理删除候选。"
        )
    unused_training_keys = [key for key in ppo_train_config.keys() if key not in _SUPPORTED_OPTUNA_RESEARCH_KEYS]
    if unused_training_keys:
        candidate_config_field_cleanup.append(
            "config/optuna_research_config.json::param_space.ppo_train_config."
            + " / ".join(unused_training_keys)
            + " 当前不在 Optuna research-only allowlist 内，可在确认研究边界后决定是否清理。"
        )

    return {
        "keep_for_research_reuse": keep_for_research_reuse,
        "keep_as_retired_compat_surface": [],
        "candidate_config_field_cleanup": candidate_config_field_cleanup,
        "candidate_cli_cleanup_after_confirmation": [],
    }


def get_capability_status_artifact_path(*, runtime_root: Path | None = None) -> Path:
    root = Path(runtime_root) if runtime_root is not None else (_REPO_ROOT / "runtime_data")
    return root / "tmp" / _STATUS_ARTIFACT_NAME


def _build_legacy_hpo_audit(repo_root: Path) -> dict[str, Any]:
    app_path = repo_root / "app.py"
    zinfra_interfaces_path = repo_root / "zinfra" / "interfaces" / "__init__.py"
    zcore_interface_path = repo_root / "zcore" / "interfaces" / "i_strategy_service.py"
    unified_config_path = repo_root / "config" / "unified_config_v2.py"
    hpo_config_path = repo_root / "config" / "optuna_research_config.json"
    guard_path = repo_root / "tests" / "unit" / "zservices" / "test_production_import_surface_guard.py"
    physical_delete_candidates = _build_legacy_hpo_physical_delete_candidates(hpo_config_path)
    cli_entrypoint_exists = bool(_contains(app_path, "--generate-strategy"))
    legacy_entry_function_exists = bool(_contains(app_path, "def start_strategy_generation("))

    iservice_hits = _find_text_hits(
        repo_root,
        "IStrategyService",
        roots=("app.py", "zinfra", "zcore", "tests/unit"),
        suffixes=(".py",),
    )
    known_surface_hits = {
        "app.py",
        "zcore/interfaces/__init__.py",
        "zcore/interfaces/i_strategy_service.py",
        "tests/unit/test_zcore_interfaces_surface.py",
    }
    additional_python_hits = [path for path in iservice_hits if path not in known_surface_hits]

    optuna_import_hits = _find_text_hits(
        repo_root,
        "import optuna",
        roots=("app.py", "bootstrap_app_services.py", "config", "zinfra", "zcore", "zservices", "strategies"),
        suffixes=(".py",),
    )
    legacy_optimizer_hits = _find_text_hits(
        repo_root,
        "strategies.hyperparameter_optimizer",
        roots=("app.py", "zservices", "strategies", "tests/unit"),
        suffixes=(".py",),
    )

    retired_marker_detected = bool(_contains(app_path, "legacy_hpo_entrypoint_retired"))
    interface_export_missing = (
        _contains(app_path, "from zinfra.interfaces import IStrategyService")
        and not _contains(zinfra_interfaces_path, "IStrategyService")
    )
    broken_surface_detected = bool(
        cli_entrypoint_exists
        and interface_export_missing
    )

    status = "retired_entrypoint" if retired_marker_detected else "needs_manual_review"
    if broken_surface_detected:
        status = "broken_surface_detected"
    if not cli_entrypoint_exists:
        status = "retired_entrypoint"

    still_referenced = []
    if cli_entrypoint_exists:
        still_referenced.append("app.py --generate-strategy / --hpo-config CLI 暴露仍在")
    if bool(_contains(unified_config_path, 'config_data["hpo"] = hpo_data')):
        still_referenced.append("config/unified_config_v2.py 仍会合并 config/optuna_research_config.json，这属于待清理旧兼容面")

    retired_but_retained = []
    if retired_marker_detected and cli_entrypoint_exists:
        retired_but_retained.append(
            "app.py::start_strategy_generation 已改为 fail-fast 退役提示，但 CLI flag 仍保留以防旧调用静默失效"
        )

    keep_as_retired_compat_surface = []
    if cli_entrypoint_exists:
        keep_as_retired_compat_surface.append(
            "app.py::--generate-strategy / --hpo-config CLI flag 当前只保留 fail-fast 退役兼容面，先不要直接硬删。"
        )
    if legacy_entry_function_exists:
        keep_as_retired_compat_surface.append(
            "app.py::start_strategy_generation 当前承担旧入口 fail-fast 提示职责，仍属于兼容面。"
        )

    candidate_cli_cleanup_after_confirmation = []
    if cli_entrypoint_exists:
        candidate_cli_cleanup_after_confirmation.append(
            "app.py::--generate-strategy / --hpo-config 参数声明可在确认无旧脚本、无外部调用后物理删除。"
        )
    if legacy_entry_function_exists:
        candidate_cli_cleanup_after_confirmation.append(
            "app.py::start_strategy_generation fail-fast 兼容函数可在确认无 CLI 消费者后物理删除。"
        )
    physical_delete_candidates["keep_as_retired_compat_surface"] = keep_as_retired_compat_surface
    physical_delete_candidates["candidate_cli_cleanup_after_confirmation"] = candidate_cli_cleanup_after_confirmation

    return {
        "status": status,
        "entrypoint_kind": "legacy_cli_generate_strategy",
        "facts": {
            "cli_entrypoint_exists": cli_entrypoint_exists,
            "retired_marker_detected": retired_marker_detected,
            "app_imports_zinfra_interface": bool(
                _contains(app_path, "from zinfra.interfaces import IStrategyService")
            ),
            "zinfra_exports_istrategyservice": bool(_contains(zinfra_interfaces_path, "IStrategyService")),
            "zcore_interface_exists": zcore_interface_path.exists(),
            "hpo_config_declared": hpo_config_path.exists(),
            "hpo_config_merged_into_unified_config": bool(
                _contains(unified_config_path, 'config_data["hpo"] = hpo_data')
            ),
            "optuna_declared_in_requirements": _requirements_declares(repo_root, "optuna"),
            "optuna_import_hits": optuna_import_hits,
            "iservice_python_hits": iservice_hits,
            "additional_python_hits_outside_known_surface": additional_python_hits,
            "legacy_optimizer_surface_hits": legacy_optimizer_hits,
            "guard_mentions_hyperparameter_optimizer": bool(
                _contains(guard_path, "strategies.hyperparameter_optimizer")
            ),
        },
        "classification": {
            "still_referenced": still_referenced,
            "broken_but_retained": (
                [
                    "app.py::start_strategy_generation 仍从 zinfra.interfaces 导入 IStrategyService，但当前导出面缺失",
                ]
                if broken_surface_detected
                else []
            ),
            "retired_but_retained": retired_but_retained,
            "retained_for_research_reuse": [
                "config/optuna_research_config.json 当前只保留给 Optuna research-only runner 直接读取",
            ],
            "delete_now": [],
        },
        "physical_delete_candidates": physical_delete_candidates,
        "guidance": (
            "旧 HPO 当前应按已退役历史入口理解：app.py 旧 CLI 已删除或已退役；"
            "config/optuna_research_config.json 只保留给 Optuna research-only runner 直接读取；"
            "若 unified_config 仍合并它，应视为待清理旧兼容面。"
        ),
    }


def _build_capabilities(repo_root: Path, runtime_root: Path) -> list[dict[str, Any]]:
    pandera_alerts_path = get_pandera_readonly_alerts_path(runtime_root=runtime_root)
    optuna_declared = _requirements_declares(repo_root, "optuna")
    lightgbm_declared = _requirements_declares(repo_root, "lightgbm")
    quantstats_declared = _requirements_declares(repo_root, "quantstats")

    return [
        {
            "capability_id": "pandera_dataframe_validation",
            "status": "available",
            "default_enabled": True,
            "current_effective_enabled": bool(is_pandera_validation_enabled()),
            "dependency_declared": True,
            "dependency_available": _module_available("pandera"),
            "switches": [
                "env: TRAD_PANDERA_VALIDATION_ENABLED=false 可关闭默认启用",
                "部分入口允许显式传 pandera_enabled=False",
            ],
            "allowed_scenarios": [
                "DataFrame 契约校验",
                "只读告警汇总",
                "正式或研究入口的只读脏数据发现",
            ],
            "forbidden_scenarios": [
                "自动修业务逻辑",
                "写正式 latest/history/manifest",
                "把只读告警包装成第二套正式评估主链",
            ],
            "artifact_paths": [
                _normalize_path(pandera_alerts_path),
            ],
            "view_commands": [
                "python tools/diagnostics/show_pandera_alert_summary.py --json",
                "python tools/diagnostics/show_capability_status.py --capability pandera_dataframe_validation --json",
            ],
            "formal_consumers": [
                "统一 validation 入口与已接入的 DataFrame choke points",
            ],
            "research_consumers": [
                "DataFrame 契约排障",
                "研究入口的只读脏数据复核",
            ],
            "newcomer_hint": "先看 pandera_readonly_alerts.jsonl 和 show_pandera_alert_summary；Pandera 只负责发现并统一报出来，不自动修。",
        },
        {
            "capability_id": "optuna_research_hpo",
            "status": "available_research_only",
            "default_enabled": False,
            "current_effective_enabled": False,
            "dependency_declared": optuna_declared,
            "dependency_available": _module_available("optuna"),
            "switches": [
                "默认关闭；只允许显式 CLI / research-only runner 触发",
            ],
            "allowed_scenarios": [
                "research-only 参数搜索",
                "第一试点仅限 config/optuna_research_config.json::param_space.ppo_train_config 训练域参数",
                "runner 默认只放开 learning_rate / batch_size / n_epochs；若要做更接近正式训练默认值的研究，可显式扩到 gamma / ent_coef / gae_lambda / vf_coef / max_grad_norm / clip_range / n_steps",
            ],
            "forbidden_scenarios": [
                "直接改正式交易计划阈值",
                "直接写正式 latest/history/manifest",
                "直接影响资金/订单/仓位/晋级裁决",
            ],
            "artifact_paths": [
                "runtime_data/experiments/optuna/...",
                "runtime_data/experiments/optuna_batch/...",
                "reports/research/optuna/...",
                "reports/research/optuna_batch/...",
            ],
            "view_commands": [
                "python tools/diagnostics/show_capability_status.py --capability optuna_research_hpo --json",
                "python tools/diagnostics/check_rl_optuna_batch_readiness.py --json",
                "python tools/run_optuna_research_once.py --trader-type stable --symbols 000001.SZ,000002.SZ --n-trials 2 --json",
                "python tools/run_optuna_research_batch.py --trader-types stable,trend,opportunistic,explorer --max-parallel-traders 4 --n-trials 2 --json",
            ],
            "formal_consumers": [
                "无；当前不得接入正式主链",
            ],
            "research_consumers": [
                "tools/run_optuna_research_once.py",
                "tools/run_optuna_research_batch.py",
                "人工复核候选参数包",
            ],
            "newcomer_hint": "先看旧 HPO 审计结论；较重的 4-trader batch 前先跑 check_rl_optuna_batch_readiness.py，再决定是否开跑。",
        },
        {
            "capability_id": "optuna_lgbm_research_hpo",
            "status": "available_research_only",
            "default_enabled": False,
            "current_effective_enabled": False,
            "dependency_declared": bool(optuna_declared and lightgbm_declared),
            "dependency_available": bool(_module_available("optuna") and _module_available("lightgbm")),
            "switches": [
                "默认关闭；只允许显式 CLI / research-only runner 触发",
            ],
            "allowed_scenarios": [
                "LGBM research-only 参数搜索",
                "当前第一试点只开放 learning_rate / num_leaves / max_depth / min_child_samples / feature_fraction",
            ],
            "forbidden_scenarios": [
                "直接改正式 selector registry/current",
                "自动 adopt 候选模型",
                "绕过 stock_selection_quality / paired-control / 正式证据链",
            ],
            "artifact_paths": [
                "runtime_data/experiments/optuna_lgbm/...",
                "reports/research/optuna_lgbm/...",
            ],
            "view_commands": [
                "python tools/diagnostics/show_capability_status.py --capability optuna_lgbm_research_hpo --json",
                "python tools/run_optuna_lgbm_research_once.py --as-of-date 2026-06-03 --trader-types stable --n-trials 2 --json",
                (
                    "docker compose exec -T scheduler_iofast sh -lc "
                    "\"cd /app && python tools/run_optuna_lgbm_research_once.py "
                    "--as-of-date 2026-06-03 --trader-types stable --n-trials 1 "
                    "--train-window-months 4 --val-window-months 1 --test-window-months 1 "
                    "--smoke-profile readonly_minimal --json\""
                ),
            ],
            "formal_consumers": [
                "无；当前不得接入正式 selector registry/current",
            ],
            "research_consumers": [
                "tools/run_optuna_lgbm_research_once.py",
                "人工复核 stock_selection_quality 与 paired-control 证据后再决定是否 adopt",
            ],
            "newcomer_hint": (
                "LGBM Optuna 当前只允许 research-only 调参；常规研究建议在 scheduler 容器执行。"
                "若只想做 scheduler_iofast 真实 smoke，使用 readonly_minimal，"
                "它会排除 stock_behavior_daily_frame 并把窗口自动抬到 7/2/1。"
            ),
        },
        {
            "capability_id": "quantstats_readonly_report",
            "status": "available_readonly_only",
            "default_enabled": False,
            "current_effective_enabled": False,
            "dependency_declared": quantstats_declared,
            "dependency_available": _module_available("quantstats"),
            "switches": [
                "默认关闭；只允许显式 CLI / readonly renderer 调用",
            ],
            "allowed_scenarios": [
                "只读增强报告",
                "基于 daily_returns / portfolio_history 渲染 tear sheet",
            ],
            "forbidden_scenarios": [
                "改写 offline_eval 正式指标口径",
                "生成第二套更权威的正式收益结论",
                "回写正式评估 JSON",
            ],
            "artifact_paths": [
                "runtime_data/experiments/quantstats/...",
                "reports/research/quantstats/...",
            ],
            "view_commands": [
                "python tools/diagnostics/show_capability_status.py --capability quantstats_readonly_report --json",
                "python tools/render_quantstats_report.py --report-path runtime_data/trading_plan_offline_eval_last.json --result-key default__60 --section candidate --json",
            ],
            "formal_consumers": [
                "无；当前不得接入正式评估主链",
            ],
            "research_consumers": [
                "tools/render_quantstats_report.py",
                "人工复核回测可视化",
            ],
            "newcomer_hint": "QuantStats 当前只允许读 daily_returns / portfolio_history 生成只读 tear sheet，不要拿 offline_eval 摘要标量重算一套正式指标。",
        },
    ]


def build_capability_status(
    *,
    repo_root: Path | None = None,
    runtime_root: Path | None = None,
    capability_filter: str = "",
) -> dict[str, Any]:
    resolved_repo_root = Path(repo_root) if repo_root is not None else _REPO_ROOT
    resolved_runtime_root = Path(runtime_root) if runtime_root is not None else (resolved_repo_root / "runtime_data")
    capabilities = _build_capabilities(resolved_repo_root, resolved_runtime_root)
    filter_value = str(capability_filter or "").strip()
    if filter_value:
        capabilities = [item for item in capabilities if item.get("capability_id") == filter_value]

    return {
        "status": "ok",
        "generated_at_utc": _utc_now_iso(),
        "repo_root": _normalize_path(resolved_repo_root),
        "status_artifact_path": _normalize_path(get_capability_status_artifact_path(runtime_root=resolved_runtime_root)),
        "capability_count": int(len(capabilities)),
        "legacy_hpo_audit": _build_legacy_hpo_audit(resolved_repo_root),
        "capabilities": capabilities,
        "guidance": "新人或新 AI 先看 legacy_hpo_audit，再按 capabilities 里的 view_commands 找入口。",
    }


def write_capability_status_artifact(
    summary: dict[str, Any],
    *,
    runtime_root: Path | None = None,
) -> Path:
    artifact_path = get_capability_status_artifact_path(runtime_root=runtime_root)
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    artifact_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return artifact_path


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _as_list(value: Any) -> list[Any]:
    return value if isinstance(value, list) else []


def _print_human_summary(summary: dict[str, Any]) -> None:
    print(f"status: {summary.get('status')}")
    print(f"generated_at_utc: {summary.get('generated_at_utc')}")
    print(f"status_artifact_path: {summary.get('status_artifact_path')}")

    audit = _as_dict(summary.get("legacy_hpo_audit"))
    print("legacy_hpo_audit:")
    print(f"  - status: {audit.get('status')}")
    print(f"  - guidance: {audit.get('guidance')}")
    facts = _as_dict(audit.get("facts"))
    print(f"  - cli_entrypoint_exists: {facts.get('cli_entrypoint_exists')}")
    print(f"  - zinfra_exports_istrategyservice: {facts.get('zinfra_exports_istrategyservice')}")
    print(f"  - optuna_declared_in_requirements: {facts.get('optuna_declared_in_requirements')}")
    print(f"  - optuna_import_hits: {len(_as_list(facts.get('optuna_import_hits')))}")
    print(f"  - additional_python_hits_outside_known_surface: {len(_as_list(facts.get('additional_python_hits_outside_known_surface')))}")
    candidate_groups = _as_dict(audit.get("physical_delete_candidates"))
    print(f"  - candidate_config_field_cleanup: {len(_as_list(candidate_groups.get('candidate_config_field_cleanup')))}")
    print(f"  - candidate_cli_cleanup_after_confirmation: {len(_as_list(candidate_groups.get('candidate_cli_cleanup_after_confirmation')))}")

    print("capabilities:")
    for item in _as_list(summary.get("capabilities")):
        node = _as_dict(item)
        print(
            "  - "
            f"{node.get('capability_id')} | status={node.get('status')} | "
            f"default_enabled={node.get('default_enabled')} | dependency_declared={node.get('dependency_declared')}"
        )
        for cmd in _as_list(node.get("view_commands")):
            print(f"      view: {cmd}")


def main() -> int:
    parser = argparse.ArgumentParser(description="汇总可插拔能力状态与旧 HPO 审计结论")
    parser.add_argument("--json", action="store_true", help="输出 JSON")
    parser.add_argument("--write-json", action="store_true", help="把摘要写入 runtime_data/tmp/capability_status_overview.json")
    parser.add_argument("--capability", default="", help="只看单个 capability_id")
    parser.add_argument("--repo-root", default="", help="默认使用仓库根目录；测试或排障时可显式覆盖")
    parser.add_argument("--runtime-root", default="", help="默认使用 <repo_root>/runtime_data；测试或排障时可显式覆盖")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve() if str(args.repo_root).strip() else _REPO_ROOT
    runtime_root = (
        Path(args.runtime_root).resolve()
        if str(args.runtime_root).strip()
        else (repo_root / "runtime_data")
    )
    summary = build_capability_status(
        repo_root=repo_root,
        runtime_root=runtime_root,
        capability_filter=str(args.capability).strip(),
    )
    if args.write_json:
        artifact_path = write_capability_status_artifact(summary, runtime_root=runtime_root)
        summary["status_artifact_path"] = _normalize_path(artifact_path)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        _print_human_summary(summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
