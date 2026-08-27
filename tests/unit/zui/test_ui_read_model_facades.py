"""
文件路径：tests/unit/zui/test_ui_read_model_facades.py
文件名：test_ui_read_model_facades.py
文件职责：验证 UI 只读读模型 facade 保持薄转发，并防止页面回流直接依赖已迁移的服务模块。
"""

from __future__ import annotations

import ast
from pathlib import Path

from zservices.data import data_download_web_service
from zservices.trading import promotion_evidence_service as promotion_shared
from zui.services import (
    background_service_operations,
    data_download_operations,
    data_management_operations,
    promotion_review_read_model,
    system_overview_operations,
    trading_plan_operations,
)


def test_promotion_review_read_model_reexports_display_helpers() -> None:
    assert promotion_review_read_model.OUT_LAST == promotion_shared.OUT_LAST
    assert promotion_review_read_model.describe_execution_sanity_scope_caption is (
        promotion_shared.describe_execution_sanity_scope_caption
    )
    assert promotion_review_read_model.humanize_rejection_reason_category is (
        promotion_shared.humanize_rejection_reason_category
    )


def test_data_download_operations_reexports_web_service_entries() -> None:
    assert data_download_operations.DataDownloadWebService is data_download_web_service.DataDownloadWebService
    assert data_download_operations.get_web_service is data_download_web_service.get_web_service


def test_operation_facades_expose_expected_entries() -> None:
    assert callable(background_service_operations.get_service_manager)
    assert callable(data_management_operations.submit_task_request)
    assert callable(data_management_operations.try_read_task_request_receipt)
    assert callable(system_overview_operations.generate_context_hub_manifest)
    assert callable(system_overview_operations.list_active_training_tasks)
    assert callable(trading_plan_operations.load_formal_account_events)
    assert callable(trading_plan_operations.validate_formal_account_snapshot)
    assert callable(trading_plan_operations.resolve_current_fair25d_evidence)
    assert callable(trading_plan_operations.current_fair25d_opportunity_bundle_path)
    assert callable(trading_plan_operations.resolve_history_dir)


def test_operation_facades_do_not_swallow_errors_or_render_ui() -> None:
    facade_paths = [
        Path("zui/services/background_service_operations.py"),
        Path("zui/services/data_download_operations.py"),
        Path("zui/services/data_management_operations.py"),
        Path("zui/services/system_overview_operations.py"),
        Path("zui/services/trading_plan_operations.py"),
    ]
    violations: list[str] = []
    for path in facade_paths:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Try):
                violations.append(f"{path}: facade must not catch/swallow service errors")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "streamlit" or alias.name.startswith("streamlit."):
                        violations.append(f"{path}: facade must not render Streamlit UI")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module is not None
                and (node.module == "streamlit" or node.module.startswith("streamlit."))
            ):
                violations.append(f"{path}: facade must not render Streamlit UI")

    assert not violations, "operation facades should stay thin and fail visibly:\n" + "\n".join(violations)


def test_zui_pages_do_not_import_zservices_directly() -> None:
    violations: list[str] = []
    for path in sorted(Path("zui/pages").rglob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "zservices" not in src:
            continue
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "zservices" or alias.name.startswith("zservices."):
                        violations.append(f"{path}: import {alias.name}")
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module is not None
                and (node.module == "zservices" or node.module.startswith("zservices."))
            ):
                violations.append(f"{path}: from {node.module} import ...")

    assert not violations, "zui/pages should use zui.services facades:\n" + "\n".join(violations)
