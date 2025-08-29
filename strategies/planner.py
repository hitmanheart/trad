from typing import Any, Dict, List, Optional

from core.data.structures import OrderRequest, Signal
from core.execution.i_portfolio import IPortfolio
from core.logging.log_config import get_logger
from core.signal_to_order import SignalConverter
from strategies.rebalance_policy import RebalancePolicy
from strategies.risk.risk_manager import RiskManager

# 配置日志
# 统一日志
logger = get_logger(__name__)


class Planner:
    """
    交易计划生成器
    负责根据再平衡策略和市场环境生成交易计划和纸面订单
    """

    def __init__(
        self,
        rebalance_policy: Optional[RebalancePolicy] = None,
        risk_manager: Optional[RiskManager] = None,
        signal_converter: Optional[SignalConverter] = None,
        transaction_cost_rate: float = 0.001,
        max_order_size: float = 0.1,
        min_order_size: float = 0.01,
        execution_batches: int = 3,
        cash_buffer_ratio: float = 0.05,
    ):  # 交易成本率
        """
        初始化交易计划生成器

        参数:
            rebalance_policy: 再平衡策略
            risk_manager: 风险管理器
            signal_converter: 信号转换器
            transaction_cost_rate: 交易成本率
            max_order_size: 单笔最大订单比例
            min_order_size: 单笔最小订单比例
            execution_batches: 执行批次
            cash_buffer_ratio: 现金缓冲比例
        """
        self.rebalance_policy = rebalance_policy
        self.risk_manager = risk_manager
        self.signal_converter = signal_converter
        self.transaction_cost_rate = transaction_cost_rate
        self.max_order_size = max_order_size
        self.min_order_size = min_order_size
        self.execution_batches = execution_batches
        self.cash_buffer_ratio = cash_buffer_ratio
        logger.info("交易计划生成器初始化完成")

    def generate_trading_plan(
        self,
        signals: List[Signal],
        portfolio: IPortfolio,
        latest_market_data: Dict[str, Dict[str, Any]],
    ) -> List[OrderRequest]:
        """
        生成交易计划。

        此方法将信号转换为订单请求，然后应用风险检查和执行优化。
        注意：风险检查和执行优化逻辑暂时简化，重点是集成SignalConverter。

        参数:
            signals: 交易信号列表。
            portfolio: 当前投资组合。
            latest_market_data: 最新的市场数据。

        返回:
            经过处理的交易订单请求列表。
        """
        logger.info("开始生成交易计划")

        if not self.signal_converter:
            logger.error("SignalConverter 未被初始化，无法生成订单。")
            return []

        # 1. 使用 SignalConverter 生成初步订单
        logger.info("使用 SignalConverter 生成订单...")
        order_requests = self.signal_converter.convert(signals, portfolio, latest_market_data)
        logger.info(f"生成了 {len(order_requests)} 个初步订单请求。")

        # 2. 应用风险检查 (TODO: 适配 OrderRequest 结构)
        # validated_orders = self._apply_risk_check(order_requests, portfolio)
        validated_orders = order_requests  # 暂时跳过

        # 3. 优化执行批次 (TODO: 适配 OrderRequest 结构)
        # batched_orders = self._optimize_execution_batches(validated_orders, latest_market_data)
        batched_orders = validated_orders  # 暂时跳过

        logger.info(f"生成交易计划成功，共 {len(batched_orders)} 笔订单")
        return batched_orders
