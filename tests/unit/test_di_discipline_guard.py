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

# Filled from the first no-write inventory run; changes require DI_GOVERNANCE.md 同步说明。
_EXPECTED_LOCATOR_CALLS: Counter[str] = Counter()
_EXPECTED_SERVICE_CALL_CATEGORIES: Counter[str] = Counter()


def _iter_python_files(root: Path) -> list[Path]:
    paths: list[Path] = []
    for scan_root in _SCAN_ROOTS:
        path = root / scan_root
        if path.is_file():
            paths.append(path)
        elif path.is_dir():
            paths.extend(path.rglob("*.py"))
    return sorted(paths)


def _service_call_category(relative_path: str) -> str:
    if relative_path in {"bootstrap_app_services.py", "web_ui.py"} or relative_path.startswith("zapi/"):
        return "composition_root"
    if relative_path.endswith("_factory.py") or "/factory_" in relative_path:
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
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            if isinstance(node.func, ast.Name) and node.func.id == "get_container":
                locator_calls[relative_path] += 1
            if isinstance(node.func, ast.Name) and node.func.id.endswith("Service"):
                service_calls[_service_call_category(relative_path)] += 1
    return locator_calls, service_calls


def test_di_locator_calls_stay_at_the_explicit_baseline() -> None:
    root = Path(__file__).resolve().parents[2]
    locator_calls, _service_calls = _collect_di_calls(root)

    assert locator_calls == _EXPECTED_LOCATOR_CALLS, (
        "生产代码出现未登记 get_container() 调用，必须先按 DI_GOVERNANCE.md 分类、"
        f"记录理由和退出条件。actual={dict(locator_calls)}"
    )


def test_direct_service_calls_stay_classified_at_the_explicit_baseline() -> None:
    root = Path(__file__).resolve().parents[2]
    _locator_calls, service_calls = _collect_di_calls(root)

    assert set(service_calls) <= _ALLOWED_SERVICE_CALL_CATEGORIES
    assert all(_CATEGORY_REASONS.get(category) for category in service_calls)
    assert service_calls == _EXPECTED_SERVICE_CALL_CATEGORIES, (
        "直接 XxxService() 构造基线发生变化，必须先按 DI_GOVERNANCE.md 分类并说明生命周期。"
        f"actual={dict(service_calls)}"
    )
