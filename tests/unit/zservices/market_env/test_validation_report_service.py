"""
文件路径：tests/unit/zservices/market_env/test_validation_report_service.py
文件名：test_validation_report_service.py
文件职责：
- 验证 MarketEnv 验证闭环报告服务能稳定生成 latest/history；
- 验证多指数分歧、转折点捕获与低置信度统计的核心回归口径。
"""

from __future__ import annotations

from pathlib import Path

from tests.unit.zservices.market_env import (
    validation_report_service_extracted_tests as extracted_tests,
)
from tests.unit.zservices.market_env.validation_report_test_helpers import (
    _build_facts_csv,
    _build_index_daily,
    _build_index_minute_30m,
    _write_pointer,
    _write_probability_top1_only_facts_csv,
)
