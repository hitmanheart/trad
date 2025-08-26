# 兼容层：将风险模块异常统一到核心异常体系
# 保留原有导入路径 strategies.risk.exceptions 的可用性，避免大规模改动
from core.exceptions import RiskError as RiskException, handle_exception

__all__ = ["RiskException", "handle_exception"]
