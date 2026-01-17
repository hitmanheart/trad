from zservices.data.handlers.index_data_handler import IndexDataHandler


def test_get_coverage_status_smoke() -> None:
    handler = IndexDataHandler()
    result = handler.get_coverage_status(["000001.SH"], "2024-01-01", "2024-01-10")
    assert isinstance(result, dict)
