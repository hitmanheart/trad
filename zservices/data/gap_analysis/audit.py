"""
文件路径：zservices/data/gap_analysis/audit.py
文件名：audit.py
主要职责：GapAnalysisService 的最小审计日志器（供测试/运行时注入）。
"""


from zinfra.logging import get_logger

_module_logger = get_logger(__name__)


class _AuditLogger:
    """最小审计日志器（测试可 monkeypatch audit_logger.log）。"""

    def log(self, *args: object, **kwargs: object) -> None:
        _module_logger.info("audit_log", extra={"args": args, "kwargs": kwargs})


audit_logger = _AuditLogger()
