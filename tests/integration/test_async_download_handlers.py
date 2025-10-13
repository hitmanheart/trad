#!/usr/bin/env python3
from datetime import datetime, timedelta

import pytest

# æ¿¡å‚›ç‰ç¼‚å“„çš¯æ¸šæ¿Šç�?å î›�?pymongo å¤›ç´ç’ºå® ç�?î„æƒæµ å‰æ®‘å¨´å¬­ç˜�?pytest.importorskip("pymongo")
from zservices.data.handlers.fund_data_handler import FundDataHandler
from zservices.data.handlers.stock_data_handler import StockDataHandler
from zservices.handlers.index_data_handler import IndexDataHandler


@pytest.mark.asyncio
async def test_stock_download_async_no_typeerror():
    handler = StockDataHandler()
    symbols = ["000001.SZ"]
    start = datetime.now() - timedelta(days=5)
    end = datetime.now()

    result = await handler.download_data(symbols, start, end, dry_run=True)

    assert isinstance(result, dict)
    assert "status" in result
    assert result.get("success") in [True, False]


@pytest.mark.asyncio
async def test_fund_download_async_no_typeerror():
    handler = FundDataHandler()
    symbols = ["000001.SZ"]
    start = datetime.now() - timedelta(days=5)
    end = datetime.now()

    result = await handler.download_data(symbols, start, end, dry_run=True)

    assert isinstance(result, dict)
    assert "status" in result
    assert result.get("success") in [True, False]


@pytest.mark.asyncio
async def test_index_download_async_no_typeerror():
    handler = IndexDataHandler()
    symbols = ["000001.SH"]
    start = datetime.now() - timedelta(days=5)
    end = datetime.now()

    result = await handler.download_data(symbols, start, end, dry_run=True)

    assert isinstance(result, dict)
    assert "status" in result
    assert result.get("success") in [True, False]
