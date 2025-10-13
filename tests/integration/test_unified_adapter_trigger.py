#!/usr/bin/env python3
from datetime import datetime, timedelta

# æ¿¡å‚›ç‰ç¼‚å“„çš¯æ¸šæ¿Šç�?å î›�?pymongo å¤›ç´ç’ºå® ç�?î„æƒæµ å‰æ®‘å¨´å¬­ç˜�?pytest.importorskip("pymongo")
from zservices.data.data_download_adapter import DataDownloadAdapter


def test_adapter_trigger_stock_dry_run_has_trace_id():
    adapter = DataDownloadAdapter()
    symbols = ["000001.SZ"]
    start = datetime.now() - timedelta(days=5)
    end = datetime.now()

    result = adapter.trigger_unified_download(
        dry_run=True, data_type="stock", symbols=symbols, start_date=start, end_date=end
    )

    assert isinstance(result, dict)
    assert result.get("trace_id") is not None
    assert result.get("success") in [True, False]


def test_adapter_trigger_fund_dry_run_has_trace_id():
    adapter = DataDownloadAdapter()
    symbols = ["000001.SZ"]
    start = datetime.now() - timedelta(days=5)
    end = datetime.now()

    result = adapter.trigger_unified_download(
        dry_run=True, data_type="fund_data", symbols=symbols, start_date=start, end_date=end
    )

    assert isinstance(result, dict)
    assert result.get("trace_id") is not None
    assert result.get("success") in [True, False]


def test_adapter_trigger_index_dry_run_has_trace_id():
    adapter = DataDownloadAdapter()
    symbols = ["000001.SH"]
    start = datetime.now() - timedelta(days=5)
    end = datetime.now()

    result = adapter.trigger_unified_download(
        dry_run=True, data_type="index_daily", symbols=symbols, start_date=start, end_date=end
    )

    assert isinstance(result, dict)
    assert result.get("trace_id") is not None
    assert result.get("success") in [True, False]
