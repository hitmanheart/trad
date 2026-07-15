"""
文件路径：tests/unit/test_global_state_governance.py
文件名：test_global_state_governance.py
文件职责：锁定 zinfra/zservices/zcore/strategies 中现有 global 状态声明清单，防止绕过 DI 的进程内状态继续无登记扩散。
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

SCAN_ROOTS = ("zinfra", "zservices", "zcore", "strategies")

ALLOWED_GLOBAL_DECLARATIONS: list[tuple[str, str]] = [
    ("zinfra/config/unified_data_type_manager.py", "_lazy_audit_logger"),
    ("zinfra/config/unified_data_type_manager.py", "_lazy_data_type"),
    ("zinfra/config/unified_data_type_manager.py", "_lazy_generate_trace_id"),
    ("zinfra/config/unified_data_type_manager.py", "_lazy_get_logger"),
    ("zinfra/config/unified_data_type_manager.py", "_unified_data_type_manager"),
    ("zinfra/exception_handlers.py", "_default_handler"),
    ("zinfra/exception_handlers.py", "_default_handler"),
    ("zinfra/persistence/cache_strategy_manager.py", "_cache_strategy_manager"),
    ("zinfra/persistence/data_consistency_manager.py", "_data_consistency_manager"),
    ("zinfra/persistence/data_loader_factory.py", "_data_loader_factory"),
    ("zinfra/persistence/unified_data_access_service.py", "_unified_data_service"),
    ("zservices/jobs/data_update_scheduler/__init__.py", "_data_update_scheduler"),
    ("zservices/jobs/data_update_scheduler/__init__.py", "_data_update_scheduler"),
]

ALLOWED_GLOBAL_REASONS = {
    key: "legacy_process_local_singleton_or_lazy_import; must not expand without DI/canonical boundary review"
    for key in ALLOWED_GLOBAL_DECLARATIONS
}

CONTROLLED_PROVIDER_GLOBAL_DECLARATIONS: dict[tuple[str, str], int] = {
    ("zinfra/config/config_validator.py", "_config_validator_provider"): 4,
    ("zinfra/config/data_type_config_manager.py", "_data_type_config_manager_provider"): 2,
    ("zinfra/persistence/unified_data_manager_factory.py", "_default_factory_provider"): 2,
    ("zinfra/web_performance/di_lifecycle.py", "_container_provider"): 2,
    ("zservices/accounting/account_snapshot_service.py", "_configured_account_snapshot_service_provider"): 2,
    ("zservices/data/data_baseline_service.py", "_configured_data_baseline_service_provider"): 2,
    ("zservices/data/data_download_web_service.py", "_configured_web_service_provider"): 2,
    ("zservices/data/data_operation_service.py", "_configured_data_operation_service_provider"): 2,
    ("zservices/data/download_facade.py", "_configured_download_service_provider"): 2,
    ("zservices/data/gap_analysis_service.py", "_configured_gap_analysis_service_provider"): 2,
    ("zservices/data/unified_data_status_service.py", "_configured_unified_data_status_service_provider"): 2,
    ("zservices/data/unified_symbol_service.py", "_configured_unified_symbol_service_provider"): 2,
    ("zservices/events/unified_queue_processor.py", "_unified_queue_processor_provider"): 3,
    ("zservices/governance/service_factory.py", "_configured_service_factory"): 2,
    ("zservices/notification_service.py", "_configured_notification_service_provider"): 2,
    ("zservices/services/background_service_manager.py", "_background_service_manager_provider"): 2,
    ("zservices/settings.py", "_configured_settings"): 2,
    ("zservices/trading/calendar_service.py", "_configured_calendar_service_provider"): 2,
    ("zservices/trading/trade_gate_service.py", "_configured_trade_gate_factory"): 1,
    ("zservices/visualization/visualization_manager_factory.py", "_configured_visualization_manager_factory"): 2,
    ("zservices/visualization/visualization_service_factory.py", "_configured_visualization_service_factory"): 2,
}
CONTROLLED_PROVIDER_REASON = (
    "composition_root_configured_compatibility_provider_or_test_reset; "
    "must not resolve_container_or_construct_application_service"
)


def _collect_global_declarations() -> Counter[tuple[str, str]]:
    repo_root = Path(__file__).resolve().parents[2]
    found: Counter[tuple[str, str]] = Counter()
    for root_name in SCAN_ROOTS:
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                text = line.strip()
                if not text.startswith("global "):
                    continue
                for name in [part.strip() for part in text.removeprefix("global ").split(",")]:
                    if name:
                        found[(relpath, name)] += 1
    return found


def test_global_state_declarations_stay_explicitly_allowlisted() -> None:
    found = _collect_global_declarations()
    expected = Counter(ALLOWED_GLOBAL_DECLARATIONS)
    expected.update(CONTROLLED_PROVIDER_GLOBAL_DECLARATIONS)
    assert found == expected


def test_global_state_allowlist_entries_have_reasons() -> None:
    missing = sorted(
        f"{path}:{name}"
        for path, name in ALLOWED_GLOBAL_DECLARATIONS
        if not str(ALLOWED_GLOBAL_REASONS.get((path, name)) or "").strip()
    )
    assert missing == []
    assert all(CONTROLLED_PROVIDER_REASON for _ in CONTROLLED_PROVIDER_GLOBAL_DECLARATIONS)


def test_web_performance_production_code_uses_di_lifecycle_not_legacy_di_singletons() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    for path in sorted((repo_root / "zinfra" / "web_performance").rglob("*.py")):
        relpath = path.relative_to(repo_root).as_posix()
        if relpath == "zinfra/web_performance/di_singletons.py":
            continue
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "zinfra.web_performance.di_singletons" in source:
            offenders.append(relpath)

    assert offenders == []


def test_zui_production_code_uses_specific_web_performance_resolvers_not_root_manager() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    for path in sorted((repo_root / "zui").rglob("*.py")):
        relpath = path.relative_to(repo_root).as_posix()
        source = path.read_text(encoding="utf-8", errors="ignore")
        if "get_web_performance_manager" in source:
            offenders.append(relpath)

    assert offenders == []


def _imports_name_from_module(source: str, *, module: str, name: str) -> bool:
    tree = ast.parse(source)
    for node in ast.walk(tree):
        if not isinstance(node, ast.ImportFrom):
            continue
        if node.module != module:
            continue
        if any(alias.name == name for alias in node.names):
            return True
    return False


def test_background_service_manager_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zservices/services/background_service_manager.py",
    }
    for root_name in ("zservices", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if _imports_name_from_module(
                source,
                module="zservices.services.background_service_manager",
                name="get_service_manager",
            ):
                offenders.append(relpath)

    web_ui = repo_root / "web_ui.py"
    source = web_ui.read_text(encoding="utf-8", errors="ignore")
    if _imports_name_from_module(
        source,
        module="zservices.services.background_service_manager",
        name="get_service_manager",
    ):
        offenders.append("web_ui.py")

    assert offenders == []


def test_data_type_config_manager_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zinfra/config/data_type_config_manager.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui", "trad_data"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if _imports_name_from_module(
                source,
                module="zinfra.config.data_type_config_manager",
                name="get_data_type_config_manager",
            ):
                offenders.append(relpath)

    assert offenders == []


def test_config_validator_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zinfra/config/config_validator.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui", "trad_data"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if _imports_name_from_module(
                source,
                module="zinfra.config.config_validator",
                name="get_global_config_validator",
            ):
                offenders.append(relpath)

    assert offenders == []


def test_service_governance_factory_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zservices/governance/service_factory.py",
    }
    for root_name in ("zservices", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if _imports_name_from_module(
                source,
                module="zservices.governance.service_factory",
                name="get_service_factory",
            ):
                offenders.append(relpath)

    assert offenders == []


def test_unified_queue_processor_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zservices/events/__init__.py",
        "zservices/events/unified_queue_processor.py",
    }
    for root_name in ("zservices", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if _imports_name_from_module(
                source,
                module="zservices.events",
                name="get_unified_queue_processor",
            ) or _imports_name_from_module(
                source,
                module="zservices.events.unified_queue_processor",
                name="get_unified_queue_processor",
            ):
                offenders.append(relpath)

    web_ui = repo_root / "web_ui.py"
    source = web_ui.read_text(encoding="utf-8", errors="ignore")
    if _imports_name_from_module(
        source,
        module="zservices.events",
        name="get_unified_queue_processor",
    ) or _imports_name_from_module(
        source,
        module="zservices.events.unified_queue_processor",
        name="get_unified_queue_processor",
    ):
        offenders.append("web_ui.py")

    assert offenders == []


def test_stock_pool_factory_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            source = path.read_text(encoding="utf-8", errors="ignore")
            if "get_stock_pool_manager_factory" in source:
                offenders.append(relpath)

    assert offenders == []


def test_unified_data_manager_factory_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zinfra/persistence/__init__.py",
        "zinfra/persistence/unified_data_manager_factory.py",
    }
    for root_name in ("trad_data", "zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if "get_unified_data_manager_factory" in source:
                offenders.append(relpath)

    assert offenders == []


def test_model_persistence_factory_class_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zinfra/persistence/model_persistence_factory.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if "ModelPersistenceFactory" in source:
                offenders.append(relpath)

    assert offenders == []


def test_data_loader_factory_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zinfra/persistence/data_loader_factory.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if "get_data_loader_factory" in source:
                offenders.append(relpath)

    assert offenders == []


def test_data_consistency_manager_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zinfra/persistence/data_consistency_manager.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if "get_data_consistency_manager" in source:
                offenders.append(relpath)

    assert offenders == []


def test_persistence_cache_strategy_manager_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zinfra/persistence/cache_strategy_manager.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if _imports_name_from_module(
                source,
                module="zinfra.persistence.cache_strategy_manager",
                name="get_cache_strategy_manager",
            ):
                offenders.append(relpath)

    assert offenders == []


def test_data_baseline_service_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zservices/data/data_baseline_service.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if "get_data_baseline_service" in source:
                offenders.append(relpath)

    assert offenders == []


def test_task_queue_manager_global_getter_stays_behind_central_resolver() -> None:
    repo_root = Path(__file__).resolve().parents[2]
    offenders: list[str] = []
    allowed = {
        "zservices/jobs/task_queue_manager.py",
    }
    for root_name in ("zinfra", "zservices", "zcore", "strategies", "zui"):
        for path in sorted((repo_root / root_name).rglob("*.py")):
            relpath = path.relative_to(repo_root).as_posix()
            if relpath in allowed:
                continue
            source = path.read_text(encoding="utf-8", errors="ignore")
            if "from zservices.jobs.task_queue_manager import get_task_queue_manager" in source:
                offenders.append(relpath)

    assert offenders == []
