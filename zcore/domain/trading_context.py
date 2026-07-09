from collections.abc import Mapping


class TradingContext:
    def __init__(self, config: Mapping[str, object]) -> None:
        self.config = config

    def size_positions(self, positions: dict[str, float], cash: float) -> dict[str, float]:
        """根据可用现金调整仓位大小

        :param positions: 原仓位字典，为标的代码，值为仓位大小
        :param cash: 可用现金
        :return: 调整后的仓位字典
        """
        # 注意：positions 在系统中通常表示"目标仓位权重"(0~1)，不应被某个隐含的
        # "基准现金"比例缩放（这会导致口径脑裂）。
        #
        # 当前实现保持为 deterministic no-op：仅做类型归一化，保留扩展点以便未来
        # 结合本地 SSOT（portfolio/价格）做真正的现金约束调整。
        _ = cash
        adjusted_positions: dict[str, float] = {}
        for symbol, position in positions.items():
            try:
                adjusted_positions[str(symbol)] = float(position)
            except (TypeError, ValueError, OverflowError):
                adjusted_positions[str(symbol)] = 0.0
        return adjusted_positions
