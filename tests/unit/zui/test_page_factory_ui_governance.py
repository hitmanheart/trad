from zui.page_factory import PageFactory


def test_page_factory_hides_news_policy_training_from_formal_navigation() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()

    assert "news_policy_training" not in pages


def test_page_factory_renames_evolution_monitoring_to_strategy_monitoring() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()

    assert pages["evolution_monitoring"]["title"] == "策略监控"
    assert pages["evolution_monitoring"]["icon"] == "📡"


def test_page_factory_exposes_rl_training_workspace_in_training_category() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()

    assert pages["rl_training_workspace"]["title"] == "RL训练总览"
    assert pages["rl_training_workspace"]["category"] == "训练"


def test_page_factory_exposes_stock_selection_info_under_data_category() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()
    data_keys = [key for key, info in pages.items() if info.get("category") == "数据"]

    assert pages["stock_selection_info"]["title"] == "选股信息"
    assert pages["stock_selection_info"]["category"] == "数据"
    assert pages["stock_selection_quality"]["title"] == "ICIR选股质量"
    assert pages["stock_selection_quality"]["category"] == "数据"
    assert data_keys[:4] == ["data_management", "stock_pool_stats", "stock_selection_info", "stock_selection_quality"]


def test_page_factory_keeps_system_overview_first_in_system_tools() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()
    system_tool_keys = [key for key, info in pages.items() if info.get("category") == "系统工具"]

    assert system_tool_keys[0] == "system_overview"
    assert system_tool_keys[-2:] == ["alert_center", "background_service"]


def test_page_factory_renames_cloud_review_settings_to_cloud_review() -> None:
    factory = PageFactory()
    pages = factory.get_available_pages()

    assert pages["cloud_review_settings"]["title"] == "云端归因"
