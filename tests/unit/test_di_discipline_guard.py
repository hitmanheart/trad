"""
文件路径：tests/unit/test_di_discipline_guard.py
文件名：test_di_discipline_guard.py
文件职责：锁定生产代码中的 DI locator 与直接服务构造基线，防止未分类调用继续扩散。
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

_SCAN_ROOTS = (
    Path("bootstrap_app_services.py"),
    Path("web_ui.py"),
    Path("zapi"),
    Path("zcore"),
    Path("zinfra"),
    Path("zservices"),
    Path("zui"),
    Path("strategies"),
    Path("share"),
    Path("config"),
    Path("trad_data"),
)

_ALLOWED_SERVICE_CALL_CATEGORIES = {
    "composition_root",
    "factory_internal",
    "presentation_adapter",
    "short_lived_candidate",
    "long_lived_candidate",
}

_CATEGORY_REASONS = {
    "composition_root": "跨层组合根只负责注册和装配。",
    "factory_internal": "技术工厂内部创建必须由 factory 生命周期边界负责。",
    "presentation_adapter": "UI/展示适配器需要单独评估其短生命周期。",
    "short_lived_candidate": "离线比较或一次性工作流候选，需保持显式生命周期。",
    "long_lived_candidate": "应用服务候选，后续必须迁移到显式注入或版本化 provider。",
}

_LOCATOR_CATEGORY_METADATA = {
    "composition_root": ("architecture", "跨层装配入口", "保持薄装配后仅允许组合根保留"),
    "container_internal": ("zinfra", "容器 bootstrap/服务注册内部", "容器 API 稳定后减少兼容入口"),
    "factory_compat": ("zinfra/zservices", "已登记工厂或兼容 factory", "迁移到显式 factory 注入"),
    "runtime_compat": ("zinfra/zservices/zui", "存量运行时兼容或 facade", "所属服务改造时消除 locator"),
    "pending_injection": ("domain owners", "业务代码中的待迁移 locator", "按批次改为显式注入"),
}
_LOCATOR_CATEGORIES = {
    "bootstrap_app_services.py": "composition_root",
    "web_ui.py": "composition_root",
    "zapi/main.py": "composition_root",
    "zinfra/di/bootstrap.py": "container_internal",
    "zinfra/di/service_bootstrap.py": "container_internal",
}
_EXPECTED_LOCATOR_CALLS: Counter[str] = Counter(
    {
        "bootstrap_app_services.py": 1,
        "web_ui.py": 1,
        "zapi/main.py": 1,
        "zinfra/di/bootstrap.py": 2,
        "zinfra/di/service_bootstrap.py": 1,
    }
)
_EXPECTED_SERVICE_CALL_CATEGORIES: Counter[str] = Counter(
    {
        "composition_root": 16,
        "factory_internal": 5,
        "presentation_adapter": 3,
        "short_lived_candidate": 7,
        "long_lived_candidate": 10,
    }
)
_ServiceConstructorKey = tuple[str, str]
_EXPECTED_SERVICE_CONSTRUCTOR_CALLS: Counter[_ServiceConstructorKey] = Counter(
    {
        ("bootstrap_app_services.py", "AuditService"): 1,
        ("bootstrap_app_services.py", "DataOperationService"): 1,
        ("bootstrap_app_services.py", "NotificationService"): 1,
        ("bootstrap_app_services.py", "UnifiedSymbolService"): 1,
        ("bootstrap_app_services.py", "GapAnalysisService"): 1,
        ("bootstrap_app_services.py", "UnifiedDataStatusService"): 1,
        ("bootstrap_app_services.py", "UnifiedDataDownloadService"): 1,
        ("bootstrap_app_services.py", "DataDownloadWebService"): 1,
        ("bootstrap_app_services.py", "DataBaselineService"): 1,
        ("bootstrap_app_services.py", "MarketEnvJudgeService"): 1,
        ("bootstrap_app_services.py", "CatalogService"): 1,
        ("bootstrap_app_services.py", "EvolutionMonitorService"): 1,
        ("bootstrap_app_services.py", "DataIntegrityService"): 1,
        ("bootstrap_app_services.py", "AccountSnapshotService"): 1,
        ("bootstrap_app_services.py", "SeatLedgerService"): 1,
        ("bootstrap_app_services.py", "TradingCalendarService"): 1,
        ("strategies/stock_selector.py", "LocalDailyBasicFundamentalService"): 1,
        ("zcore/introspection/system_introspector.py", "UnifiedDataAccessService"): 1,
        ("zcore/rules/governance/service_base.py", "_NullAuditService"): 1,
        ("zinfra/di/service_bootstrap.py", "AuditService"): 1,
        ("zservices/accounting/account_reconciliation_service.py", "AccountSnapshotService"): 1,
        ("zservices/accounting/account_snapshot_service.py", "SeatLedgerService"): 1,
        ("zservices/data/data_download_web_service.py", "UnifiedDataStatusService"): 1,
        ("zservices/data/unified_data_downloader_factory.py", "UnifiedDataDownloadService"): 1,
        ("zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_trading_plan_offline_eval.py", "EvolutionMonitorService"): 1,
        ("zservices/market_env/market_env_judge_service.py", "MarketEnvJudgeService"): 1,
        ("zservices/trading/held_action_replay_sandbox_service.py", "SeatLedgerService"): 1,
        ("zservices/trading/max_position_size_offline_compare_service.py", "SeatLedgerService"): 1,
        ("zservices/trading/max_position_size_offline_compare_service.py", "AccountSnapshotService"): 1,
        ("zservices/trading/phase0_offline_compare_service.py", "AccountSnapshotService"): 1,
        ("zservices/trading/position_sizing_mode_offline_compare_service.py", "AccountSnapshotService"): 1,
        ("zservices/trading/production_aligned_replay_account_timeline.py", "SeatLedgerService"): 1,
        ("zservices/trading/production_aligned_replay_account_timeline.py", "AccountSnapshotService"): 1,
        ("zservices/trading/trade_gate_service.py", "TradeGateService"): 1,
        ("zservices/validation/validation_service_factory.py", "UnifiedDataValidationService"): 1,
        ("zservices/visualization/visualization_manager.py", "VisualizationService"): 1,
        ("zservices/visualization/visualization_service.py", "VisualizationService"): 1,
        ("zservices/visualization/visualization_service_factory.py", "VisualizationService"): 1,
        ("zui/services/optimized_status_service.py", "OptimizedStatusService"): 1,
        ("zui/services/shared_resources.py", "CatalogUIDataService"): 1,
        ("zui/services/unified_status_query_service.py", "UnifiedStatusQueryService"): 1,
    }
)
_EXPECTED_MARKET_ENV_JUDGE_CONSTRUCTORS: Counter[str] = Counter(
    {
        "bootstrap_app_services.py": 1,
        "zservices/market_env/market_env_judge_service.py": 1,
    }
)
_GovernanceFactoryCallKey = tuple[str, str]
_GOVERNANCE_FACTORY_ENTRY_METHODS = frozenset(
    {
        "create_service",
        "get_service_instance",
        "create_unified_data_downloader_adapter",
        "create_data_operation_service_adapter",
        "create_data_orchestrator_adapter",
    }
)
_EXPECTED_GOVERNANCE_FACTORY_ENTRY_CALLS: Counter[_GovernanceFactoryCallKey] = Counter()
_SingletonFactoryServiceCallKey = tuple[str, str, str]
_EXPECTED_SINGLETON_FACTORY_SERVICE_CONSTRUCTORS: Counter[_SingletonFactoryServiceCallKey] = Counter(
    {
        (
            "zservices/visualization/visualization_service_factory.py",
            "VisualizationServiceFactory",
            "VisualizationService",
        ): 1,
    }
)
_MARKET_ENV_JUDGE_CONSTRUCTOR_METADATA = {
    "bootstrap_app_services.py": (
        "architecture",
        "主 DI 组合根创建默认 singleton。",
        "组合根保留。",
    ),
    "zservices/market_env/market_env_judge_service.py": (
        "market_env",
        "版本化 provider 创建 isolated transient。",
        "factory 保持唯一版本化创建边界。",
    ),
}


def _iter_python_files(root: Path) -> list[Path]:
    paths: list[Path] = []
    for scan_root in _SCAN_ROOTS:
        path = root / scan_root
        if path.is_file():
            paths.append(path)
        elif path.is_dir():
            paths.extend(path.rglob("*.py"))
    return sorted(paths)


def _service_call_category(relative_path: str, enclosing_class_name: str | None = None) -> str:
    if relative_path in {"bootstrap_app_services.py", "web_ui.py"} or relative_path.startswith("zapi/"):
        return "composition_root"
    if (
        relative_path.endswith("_factory.py")
        or "/factory_" in relative_path
        or str(enclosing_class_name or "").endswith("Factory")
    ):
        return "factory_internal"
    if relative_path.startswith("zui/"):
        return "presentation_adapter"
    if any(token in relative_path for token in ("offline_compare", "replay", "diagnostic")):
        return "short_lived_candidate"
    return "long_lived_candidate"


def _collect_di_calls(root: Path) -> tuple[Counter[str], Counter[str]]:
    locator_calls: Counter[str] = Counter()
    service_calls: Counter[str] = Counter()
    for path in _iter_python_files(root):
        relative_path = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"), filename=relative_path)
        parents = {
            id(child): parent
            for parent in ast.walk(tree)
            for child in ast.iter_child_nodes(parent)
        }
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id == "get_container":
                locator_calls[relative_path] += 1
            if isinstance(node.func, ast.Name) and node.func.id.endswith("Service"):
                enclosing_class_name: str | None = None
                parent = parents.get(id(node))
                while parent is not None:
                    if isinstance(parent, ast.ClassDef):
                        enclosing_class_name = parent.name
                        break
                    parent = parents.get(id(parent))
                service_calls[_service_call_category(relative_path, enclosing_class_name)] += 1
    return locator_calls, service_calls


def _collect_constructor_calls(root: Path, constructor_name: str) -> Counter[str]:
    calls: Counter[str] = Counter()
    for path in _iter_python_files(root):
        relative_path = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"), filename=relative_path)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == constructor_name
            ):
                calls[relative_path] += 1
    return calls


def _collect_service_constructor_calls(root: Path) -> Counter[_ServiceConstructorKey]:
    calls: Counter[_ServiceConstructorKey] = Counter()
    for path in _iter_python_files(root):
        relative_path = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"), filename=relative_path)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id.endswith("Service")
            ):
                calls[(relative_path, node.func.id)] += 1
    return calls


def _collect_governance_factory_entry_calls(root: Path) -> Counter[_GovernanceFactoryCallKey]:
    calls: Counter[_GovernanceFactoryCallKey] = Counter()
    for path in _iter_python_files(root):
        relative_path = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"), filename=relative_path)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _GOVERNANCE_FACTORY_ENTRY_METHODS
                and _is_governance_factory_receiver(node.func.value)
            ):
                calls[(relative_path, node.func.attr)] += 1
    return calls


def _is_governance_factory_receiver(node: ast.expr) -> bool:
    if isinstance(node, ast.Name):
        return node.id in {"service_factory", "_service_factory"}
    if isinstance(node, ast.Attribute):
        return node.attr in {"service_factory", "_service_factory"}
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id in {"get_service_factory", "resolve_service_factory"}
    return False


def _is_singleton_factory_subclass(node: ast.ClassDef) -> bool:
    for base in node.bases:
        candidate = base.value if isinstance(base, ast.Subscript) else base
        if isinstance(candidate, ast.Name) and candidate.id == "SingletonFactory":
            return True
    return False


def _collect_singleton_factory_service_constructors(
    root: Path,
) -> Counter[_SingletonFactoryServiceCallKey]:
    calls: Counter[_SingletonFactoryServiceCallKey] = Counter()
    for path in _iter_python_files(root):
        relative_path = path.relative_to(root).as_posix()
        tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"), filename=relative_path)
        for class_node in ast.walk(tree):
            if not isinstance(class_node, ast.ClassDef) or not _is_singleton_factory_subclass(class_node):
                continue
            for node in ast.walk(class_node):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id.endswith("Service")
                ):
                    calls[(relative_path, class_node.name, node.func.id)] += 1
    return calls


def test_di_locator_calls_stay_at_the_explicit_baseline() -> None:
    root = Path(__file__).resolve().parents[2]
    locator_calls, _service_calls = _collect_di_calls(root)

    assert set(_LOCATOR_CATEGORIES) == set(_EXPECTED_LOCATOR_CALLS)
    assert all(
        _LOCATOR_CATEGORY_METADATA.get(category)
        for category in _LOCATOR_CATEGORIES.values()
    )
    assert locator_calls == _EXPECTED_LOCATOR_CALLS, (
        "生产代码出现未登记 get_container() 调用，必须先按 DI_GOVERNANCE.md 分类、"
        f"记录理由和退出条件。actual={dict(locator_calls)}"
    )


def test_direct_service_calls_stay_classified_at_the_explicit_baseline() -> None:
    root = Path(__file__).resolve().parents[2]
    _locator_calls, service_calls = _collect_di_calls(root)
    constructor_calls = _collect_service_constructor_calls(root)

    assert set(service_calls) <= _ALLOWED_SERVICE_CALL_CATEGORIES
    assert all(_CATEGORY_REASONS.get(category) for category in service_calls)
    assert constructor_calls == _EXPECTED_SERVICE_CONSTRUCTOR_CALLS, (
        "生产代码直接 XxxService() 构造发生路径、类型或次数变化，必须先在 "
        "DI_GOVERNANCE.md 记录生命周期理由、消费者与退出条件。"
        f"actual={dict(constructor_calls)}"
    )
    assert service_calls == _EXPECTED_SERVICE_CALL_CATEGORIES, (
        "直接 XxxService() 构造基线发生变化，必须先按 DI_GOVERNANCE.md 分类并说明生命周期。"
        f"actual={dict(service_calls)}"
    )


def test_governance_factory_creation_entries_remain_internal_only() -> None:
    root = Path(__file__).resolve().parents[2]
    calls = _collect_governance_factory_entry_calls(root)

    assert calls == _EXPECTED_GOVERNANCE_FACTORY_ENTRY_CALLS, (
        "生产代码不得调用 ServiceGovernanceFactory 的通用创建入口；"
        "治理 adapter 必须由组合根显式装配，或先在 DI_GOVERNANCE.md 记录受控边界。"
        f"actual={dict(calls)}"
    )


def test_singleton_factories_do_not_gain_service_construction() -> None:
    root = Path(__file__).resolve().parents[2]
    calls = _collect_singleton_factory_service_constructors(root)

    assert calls == _EXPECTED_SINGLETON_FACTORY_SERVICE_CONSTRUCTORS, (
        "SingletonFactory 子类新增 XxxService() 构造会形成 DI 外生命周期所有者；"
        "仅展示 factory 的既有例外已在 DI_GOVERNANCE.md 登记。"
        f"actual={dict(calls)}"
    )


def _class_method_names(root: Path, relative_path: str, class_name: str) -> set[str]:
    tree = ast.parse((root / relative_path).read_text(encoding="utf-8"), filename=relative_path)
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            return {
                item.name
                for item in node.body
                if isinstance(item, ast.FunctionDef | ast.AsyncFunctionDef)
            }
    raise AssertionError(f"missing class: {relative_path}:{class_name}")


def test_factory_and_registry_retirement_contracts_do_not_regress() -> None:
    root = Path(__file__).resolve().parents[2]
    governance_methods = _class_method_names(
        root, "zservices/governance/service_factory.py", "ServiceGovernanceFactory"
    )
    registry_methods = _class_method_names(
        root, "zservices/facade/service_registry_facade.py", "ServiceRegistryFacade"
    )

    assert governance_methods.isdisjoint(_GOVERNANCE_FACTORY_ENTRY_METHODS)
    assert registry_methods.isdisjoint({"get_service", "get_service_by_type"})

    registration_tree = ast.parse(
        (root / "zservices/interfaces/i_unified_service_registry.py").read_text(encoding="utf-8")
    )
    registration_fields = {
        item.target.id
        for node in ast.walk(registration_tree)
        if isinstance(node, ast.ClassDef) and node.name == "ServiceRegistration"
        for item in node.body
        if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name)
    }
    assert "service_instance" not in registration_fields

    loader_tree = ast.parse(
        (root / "zinfra/persistence/data_loader_factory.py").read_text(encoding="utf-8")
    )
    loader_bases = {
        base.id
        for node in ast.walk(loader_tree)
        if isinstance(node, ast.ClassDef) and node.name == "DataLoaderFactory"
        for base in node.bases
        if isinstance(base, ast.Name)
    }
    assert "SingletonFactory" not in loader_bases


def test_lifecycle_compatibility_facades_do_not_reintroduce_container_access() -> None:
    root = Path(__file__).resolve().parents[2]
    facade_paths = (
        "zservices/settings.py",
        "zservices/governance/service_factory.py",
        "zservices/notification_service.py",
        "zservices/data/unified_symbol_service.py",
        "zservices/data/gap_analysis_service.py",
        "zservices/data/unified_data_status_service.py",
        "zservices/data/data_download_web_service.py",
        "zservices/data/data_baseline_service.py",
        "zservices/data/download_facade.py",
        "zservices/visualization/visualization_service_factory.py",
        "zservices/visualization/visualization_manager_factory.py",
        "zui/services/data_management_operations.py",
        "zui/services/background_service_operations.py",
        "zui/services/shared_resources.py",
        "zinfra/persistence/unified_data_manager_factory.py",
        "zinfra/web_performance/di_lifecycle.py",
        "zapi/endpoints/evolution.py",
    )

    for relative_path in facade_paths:
        source = (root / relative_path).read_text(encoding="utf-8")
        tree = ast.parse(source, filename=relative_path)
        assert not any(
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "get_container"
            for node in ast.walk(tree)
        ), relative_path


def test_market_env_judge_constructors_stay_at_lifecycle_baseline() -> None:
    root = Path(__file__).resolve().parents[2]
    calls = _collect_constructor_calls(root, "MarketEnvJudgeService")

    assert set(calls) == set(_MARKET_ENV_JUDGE_CONSTRUCTOR_METADATA)
    assert calls == _EXPECTED_MARKET_ENV_JUDGE_CONSTRUCTORS
