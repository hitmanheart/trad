"""
文件路径：tests/unit/zservices/market_env_training_runtime_test_helpers.py
文件名：market_env_training_runtime_test_helpers.py
文件职责：承接 market_env_training_runtime 测试共用的概率分布样例和本地 index daily 样本路径解析，减少超长测试文件重复样板。
"""

from __future__ import annotations

from pathlib import Path

_MARKET_ENV_PROBABILITY_JSON = (
    '{"high_volatility":0.05,"low_volatility":0.15,'
    '"trend_up":0.65,"trend_down":0.05,"neutral":0.10}'
)


def market_env_probability_json() -> str:
    return _MARKET_ENV_PROBABILITY_JSON


def load_index_daily_sample_path() -> Path:
    repo_root = Path(__file__).resolve().parents[3]
    return repo_root / "trad_data" / "unified" / "raw" / "index" / "daily" / "000300.SH_daily.csv"
