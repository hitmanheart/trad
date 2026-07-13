"""
文件路径：tests/unit/share/test_utc_time.py
文件名：test_utc_time.py
文件职责：保护共享 UTC 时间工具及基础契约不再生成 naive UTC 时间。
"""

from __future__ import annotations

from datetime import datetime, timezone

from share.exceptions.core_exceptions import BaseError
from share.types.validation_types import ValidationResult
from share.utils.utc_time import utc_now
from zcore.kernel.contracts import DataContract


def test_utc_now_returns_aware_utc_datetime() -> None:
    assert utc_now().tzinfo is timezone.utc


def test_base_error_and_validation_result_default_to_aware_utc() -> None:
    assert BaseError("failure").timestamp.tzinfo is timezone.utc
    assert ValidationResult().validation_time.tzinfo is timezone.utc


def test_data_contract_accepts_legacy_naive_utc_expiry() -> None:
    expires_at = datetime.now()  # Legacy persisted timestamps are interpreted as UTC.
    contract = DataContract(name="legacy", version="1", expires_at=expires_at)

    assert contract.is_expired is True
