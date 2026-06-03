"""
文件路径：share/validation/__init__.py
文件名：__init__.py
文件职责：
- 暴露共享 DataFrame 契约层入口；
- 为现有验证体系提供 Pandera-backed schema/adapter/registry 能力；
- 保持对外仍使用项目既有 ValidationIssue / ValidationReport 口径。
"""

from .pandera_observability import append_pandera_readonly_alert, get_pandera_readonly_alerts_path
from .pandera_report_adapter import validate_dataframe_contract, validate_feature_matrix_contract
from .pandera_runtime import is_pandera_validation_enabled
from .pandera_schema_registry import get_registered_pandera_contract_names

__all__ = [
    "append_pandera_readonly_alert",
    "get_registered_pandera_contract_names",
    "get_pandera_readonly_alerts_path",
    "is_pandera_validation_enabled",
    "validate_dataframe_contract",
    "validate_feature_matrix_contract",
]
