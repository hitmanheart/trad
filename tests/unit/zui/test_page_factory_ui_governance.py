import ast
from pathlib import Path
from typing import Any, cast

from zui.page_factory import PageFactory


def _factory() -> Any:
    return cast(Any, PageFactory)()


def test_page_factory_hides_news_policy_training_from_formal_navigation() -> None:
    factory = _factory()
    pages = factory.get_available_pages()

    assert "news_policy_training" not in pages


def test_page_factory_renames_evolution_monitoring_to_strategy_monitoring() -> None:
    factory = _factory()
    pages = factory.get_available_pages()

    assert pages["evolution_monitoring"]["title"] == "策略监控"
    assert pages["evolution_monitoring"]["icon"] == "📡"


def test_page_factory_exposes_rl_training_workspace_in_selection_model_category() -> None:
    factory = _factory()
    pages = factory.get_available_pages()

    assert pages["rl_training_workspace"]["title"] == "RL训练总览"
    assert pages["rl_training_workspace"]["category"] == "选股与模型"


def test_page_factory_exposes_rl_research_in_selection_model_category() -> None:
    factory = _factory()
    pages = factory.get_available_pages()

    assert pages["rl_research"]["title"] == "RL研究专项"
    assert pages["rl_research"]["category"] == "选股与模型"


def test_page_factory_exposes_stock_selection_info_under_selection_model_category() -> None:
    factory = _factory()
    pages = factory.get_available_pages()
    selection_model_keys = [
        key for key, info in pages.items() if info.get("category") == "选股与模型"
    ]

    assert pages["stock_selection_info"]["title"] == "选股总览"
    assert pages["stock_selection_info"]["category"] == "选股与模型"
    assert pages["stock_selection_quality"]["title"] == "ICIR选股质量"
    assert pages["stock_selection_quality"]["category"] == "选股与模型"
    assert selection_model_keys == [
        "stock_selection_info",
        "stock_selection_quality",
        "rl_training_workspace",
        "rl_research",
        "evolution_monitoring",
        "backtest_training",
    ]


def test_page_factory_keeps_system_overview_first_in_system_tools() -> None:
    factory = _factory()
    pages = factory.get_available_pages()
    system_tool_keys = [key for key, info in pages.items() if info.get("category") == "系统工具"]

    assert system_tool_keys[0] == "system_overview"
    assert system_tool_keys[-3:] == ["tools_catalog", "optional_capabilities", "background_service"]


def test_page_factory_exposes_optional_capabilities_in_system_tools() -> None:
    factory = _factory()
    pages = factory.get_available_pages()

    assert pages["optional_capabilities"]["title"] == "外挂能力看板"
    assert pages["optional_capabilities"]["category"] == "系统工具"


def test_page_factory_renames_cloud_review_settings_to_cloud_review() -> None:
    factory = _factory()
    pages = factory.get_available_pages()

    assert pages["cloud_review_settings"]["title"] == "云端归因"


def test_page_factory_traceback_import_stays_top_level() -> None:
    path = Path("zui/page_factory.py")
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    parents: dict[ast.AST, ast.AST] = {}
    for node in ast.walk(tree):
        for child in ast.iter_child_nodes(node):
            parents[child] = node

    violations: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Import):
            continue
        if "traceback" not in {alias.name for alias in node.names}:
            continue
        parent = parents.get(node)
        while parent is not None:
            if isinstance(parent, (ast.FunctionDef, ast.AsyncFunctionDef)):
                violations.append(str(node.lineno))
                break
            parent = parents.get(parent)

    assert violations == []
