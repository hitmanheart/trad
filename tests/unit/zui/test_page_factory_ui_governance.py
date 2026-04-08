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
