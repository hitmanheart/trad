from core.trading_context import TradingContext


def adjust_for_rebalance(context: TradingContext, target_position: dict) -> dict:
    """
    根据交易上下文调整目标仓位。
    
    Args:
        context (TradingContext): 包含当前市场状态、风险偏好和交易成本的上下文对象。
        target_position (dict): 目标仓位字典，键为标的代码，值为仓位比例。
    
    Returns:
        dict: 调整后的目标仓位字典。
    """
    # 示例逻辑：根据市场波动率调整仓位
    adjusted_position = {}
    for symbol, position in target_position.items():
        # 简单示例：如果市场波动率高，则减少仓位
        if context.market_volatility > 0.2:
            adjusted_position[symbol] = position * 0.9
        else:
            adjusted_position[symbol] = position
    
    return adjusted_position
