"""
文件路径：tests/unit/test_di_string_key_governance.py
文件名：test_di_string_key_governance.py
文件职责：治理主 DI 容器字符串 key 的存量兼容面，防止未登记扩散。
"""

from __future__ import annotations

import ast
from collections import Counter
from pathlib import Path

_DI_METHODS = {
    "register",
    "register_instance",
    "register_factory",
    "resolve",
    "try_resolve",
    "has",
    "is_registered",
}

_SCAN_ROOTS = (
    Path("bootstrap_app_services.py"),
    Path("zinfra"),
    Path("zservices"),
    Path("zcore"),
    Path("share"),
    Path("strategies"),
    Path("tools"),
    Path("zui"),
)

_AllowedKey = tuple[str, str, str]

_ALLOWED_STRING_DI_KEYS: dict[_AllowedKey, int] = {
    ("bootstrap_app_services.py", "register", "zoned_evolution_runner"): 1,
    ("bootstrap_app_services.py", "register", "IIndicatorCalculator"): 1,
    ("bootstrap_app_services.py", "try_resolve", "IDataManager"): 1,
    ("bootstrap_app_services.py", "try_resolve", "ICacheManager"): 1,
    ("zinfra/app_config.py", "register_instance", "IConfigManager"): 1,
    ("zinfra/app_config.py", "register_factory", "ICacheManager"): 1,
    ("zinfra/app_config.py", "register_factory", "IDataLoader"): 1,
    ("zinfra/app_config.py", "register_factory", "IDataManager"): 1,
    ("zinfra/app_config.py", "resolve", "ICacheManager"): 2,
    ("zinfra/app_config.py", "resolve", "IConfigManager"): 1,
    ("zinfra/app_config.py", "resolve", "IDataLoader"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IConfigManager"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IDataTypeConfigManager"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "ICacheManager"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IDataManager"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "ICatalogService"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IDataIntegrityService"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IMarketDataProvider"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IValidationCacheManager"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IIndicatorCalculator"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IDataDownloadAdapter"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IDataStatusChecker"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IBacktestService"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IEnhancedTrainingService"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IEvolutionVisualizationService"): 1,
    ("zinfra/di/service_bootstrap.py", "register", "IVisualizationService"): 1,
    ("zservices/bootstrap/service_registration.py", "register", "ICatalogService"): 1,
    ("zservices/bootstrap/service_registration.py", "register", "IDataIntegrityService"): 1,
    ("zservices/bootstrap/service_registration.py", "register", "IMarketDataProvider"): 1,
    ("zservices/bootstrap/service_registration.py", "register", "IValidationCacheManager"): 1,
    ("zservices/bootstrap/service_registration.py", "register", "evolution_monitor"): 1,
    ("zui/pages/evolution_monitoring_page.py", "try_resolve", "evolution_monitor"): 1,
}

_ALLOW_REASONS: dict[_AllowedKey, str] = {
    ("bootstrap_app_services.py", "register", "zoned_evolution_runner"): "legacy autogen runner alias in composition root",
    ("bootstrap_app_services.py", "register", "IIndicatorCalculator"): "string alias delegating to typed IIndicatorCalculator",
    ("bootstrap_app_services.py", "try_resolve", "IDataManager"): "optional indicator calculator factory dependency",
    ("bootstrap_app_services.py", "try_resolve", "ICacheManager"): "optional indicator calculator factory dependency",
    ("zinfra/app_config.py", "register_instance", "IConfigManager"): "legacy AppConfig string service alias",
    ("zinfra/app_config.py", "register_factory", "ICacheManager"): "legacy AppConfig string service alias",
    ("zinfra/app_config.py", "register_factory", "IDataLoader"): "legacy AppConfig string service alias",
    ("zinfra/app_config.py", "register_factory", "IDataManager"): "legacy AppConfig string service alias",
    ("zinfra/app_config.py", "resolve", "ICacheManager"): "legacy AppConfig factory dependency",
    ("zinfra/app_config.py", "resolve", "IConfigManager"): "legacy AppConfig factory dependency",
    ("zinfra/app_config.py", "resolve", "IDataLoader"): "legacy AppConfig factory dependency",
    ("zinfra/di/service_bootstrap.py", "register", "IConfigManager"): "bootstrap compatibility alias",
    ("zinfra/di/service_bootstrap.py", "register", "IDataTypeConfigManager"): "bootstrap compatibility alias",
    ("zinfra/di/service_bootstrap.py", "register", "ICacheManager"): "bootstrap compatibility alias",
    ("zinfra/di/service_bootstrap.py", "register", "IDataManager"): "bootstrap compatibility alias",
    ("zinfra/di/service_bootstrap.py", "register", "ICatalogService"): "zservices override placeholder alias",
    ("zinfra/di/service_bootstrap.py", "register", "IDataIntegrityService"): "zservices override placeholder alias",
    ("zinfra/di/service_bootstrap.py", "register", "IMarketDataProvider"): "zservices override placeholder alias",
    ("zinfra/di/service_bootstrap.py", "register", "IValidationCacheManager"): "zservices override placeholder alias",
    ("zinfra/di/service_bootstrap.py", "register", "IIndicatorCalculator"): "legacy indicator placeholder alias",
    ("zinfra/di/service_bootstrap.py", "register", "IDataDownloadAdapter"): "legacy adapter placeholder alias",
    ("zinfra/di/service_bootstrap.py", "register", "IDataStatusChecker"): "legacy adapter placeholder alias",
    ("zinfra/di/service_bootstrap.py", "register", "IBacktestService"): "legacy adapter placeholder alias",
    (
        "zinfra/di/service_bootstrap.py",
        "register",
        "IEnhancedTrainingService",
    ): "legacy training placeholder alias; no current consumer; remove when a typed interface owns it",
    (
        "zinfra/di/service_bootstrap.py",
        "register",
        "IEvolutionVisualizationService",
    ): "legacy visualization placeholder alias; no current consumer; remove when a typed interface owns it",
    (
        "zinfra/di/service_bootstrap.py",
        "register",
        "IVisualizationService",
    ): "legacy visualization placeholder alias; no current consumer; remove when a typed interface owns it",
    ("zservices/bootstrap/service_registration.py", "register", "ICatalogService"): "zservices adapter override alias",
    ("zservices/bootstrap/service_registration.py", "register", "IDataIntegrityService"): "zservices adapter override alias",
    ("zservices/bootstrap/service_registration.py", "register", "IMarketDataProvider"): "zservices adapter override alias",
    ("zservices/bootstrap/service_registration.py", "register", "IValidationCacheManager"): "zservices adapter override alias",
    ("zservices/bootstrap/service_registration.py", "register", "evolution_monitor"): "UI evolution monitor compatibility alias",
    ("zui/pages/evolution_monitoring_page.py", "try_resolve", "evolution_monitor"): "UI consumer of evolution monitor compatibility alias",
}


def _is_di_receiver(node: ast.AST) -> bool:
    if isinstance(node, ast.Name):
        return node.id in {"container", "c"}
    if isinstance(node, ast.Attribute):
        return node.attr in {"container", "_container"} or _is_di_receiver(node.value)
    return False


def _iter_python_files(root: Path) -> list[Path]:
    out: list[Path] = []
    for scan_root in _SCAN_ROOTS:
        path = root / scan_root
        if path.is_file():
            out.append(path)
        elif path.exists():
            out.extend(path.rglob("*.py"))
    return sorted(out)


def _collect_string_di_keys(root: Path) -> Counter[_AllowedKey]:
    hits: Counter[_AllowedKey] = Counter()
    for path in _iter_python_files(root):
        rel = path.relative_to(root).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            if not isinstance(func, ast.Attribute) or func.attr not in _DI_METHODS:
                continue
            if not _is_di_receiver(func.value) or not node.args:
                continue
            first = node.args[0]
            if isinstance(first, ast.Constant) and isinstance(first.value, str):
                hits[(rel, func.attr, first.value)] += 1
    return hits


def test_production_string_di_keys_are_allowlisted_with_reasons() -> None:
    root = Path(__file__).resolve().parents[2]

    missing_reasons = sorted(set(_ALLOWED_STRING_DI_KEYS) - set(_ALLOW_REASONS))
    assert not missing_reasons, f"字符串 DI allowlist 缺少保留原因: {missing_reasons}"

    actual = _collect_string_di_keys(root)
    expected: Counter[_AllowedKey] = Counter(_ALLOWED_STRING_DI_KEYS)

    unexpected = actual - expected
    missing = expected - actual
    assert not unexpected and not missing, (
        "生产代码出现未登记的字符串 DI key，或存量 key 已变化。\n"
        "新增前请优先使用类型 key；若必须保留字符串 key，需要同步 allowlist、保留原因、"
        f"消费者和迁移条件。\nunexpected={dict(unexpected)}\nmissing={dict(missing)}"
    )
