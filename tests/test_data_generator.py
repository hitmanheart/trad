"""
业务数据生成器
为集成测试提供标准化的业务数据生成工具。
"""

import random
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any


@dataclass
class MarketData:
    """市场数据结构"""

    symbol: str
    timestamp: datetime
    open_price: Decimal
    high_price: Decimal
    low_price: Decimal
    close_price: Decimal
    volume: int
    turnover: Decimal = field(default_factory=lambda: Decimal("0"))


@dataclass
class SignalData:
    """信号数据结构"""

    symbol: str
    signal_type: str  # BUY, SELL, HOLD
    strength: float  # 0.0 - 1.0
    timestamp: datetime
    source: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass
class PositionData:
    """持仓数据结构"""

    symbol: str
    quantity: int
    avg_cost: Decimal
    current_price: Decimal
    unrealized_pnl: Decimal
    timestamp: datetime


class BusinessDataGenerator:
    """业务数据生成器"""

    def __init__(self, seed: int | None = None):
        """初始化生成器

        Args:
            seed: 随机种子，用于可重复的测试
        """
        if seed is not None:
            random.seed(seed)

        self.symbols = ["000001.SZ", "000002.SZ", "600000.SH", "600036.SH", "000858.SZ"]

    def generate_market_data(
        self, symbol: str = None, days: int = 30, base_price: float = 100.0
    ) -> list[MarketData]:
        """生成市场数据

        Args:
            symbol: 股票代码，默认随机选择
            days: 生成天数
            base_price: 基础价格

        Returns:
            市场数据列表
        """
        if symbol is None:
            symbol = random.choice(self.symbols)

        data = []
        current_price = Decimal(str(base_price))
        start_date = datetime.now() - timedelta(days=days)

        for i in range(days):
            date = start_date + timedelta(days=i)

            # 生成价格波动
            change_pct = random.uniform(-0.05, 0.05)  # ±5%波动
            open_price = current_price

            high_price = open_price * Decimal(str(1 + abs(change_pct) * random.uniform(0.5, 1.5)))
            low_price = open_price * Decimal(str(1 - abs(change_pct) * random.uniform(0.5, 1.5)))
            close_price = open_price * Decimal(str(1 + change_pct))

            volume = random.randint(1000000, 10000000)
            turnover = close_price * volume

            market_data = MarketData(
                symbol=symbol,
                timestamp=date,
                open_price=open_price,
                high_price=high_price,
                low_price=low_price,
                close_price=close_price,
                volume=volume,
                turnover=turnover,
            )

            data.append(market_data)
            current_price = close_price

        return data

    def generate_signals(self, symbols: list[str] = None, count: int = 10) -> list[SignalData]:
        """生成交易信号

        Args:
            symbols: 股票代码列表
            count: 信号数量

        Returns:
            信号数据列表
        """
        if symbols is None:
            symbols = self.symbols[:3]

        signals = []
        signal_types = ["BUY", "SELL", "HOLD"]
        sources = ["technical", "fundamental", "sentiment", "quantitative"]

        for _ in range(count):
            signal = SignalData(
                symbol=random.choice(symbols),
                signal_type=random.choice(signal_types),
                strength=random.uniform(0.1, 1.0),
                timestamp=datetime.now() - timedelta(minutes=random.randint(1, 1440)),
                source=random.choice(sources),
                metadata={
                    "confidence": random.uniform(0.5, 0.95),
                    "risk_level": random.choice(["low", "medium", "high"]),
                    "expected_return": random.uniform(-0.1, 0.2),
                },
            )
            signals.append(signal)

        return signals

    def generate_positions(self, symbols: list[str] = None, count: int = 5) -> list[PositionData]:
        """生成持仓数据

        Args:
            symbols: 股票代码列表
            count: 持仓数量

        Returns:
            持仓数据列表
        """
        if symbols is None:
            symbols = self.symbols[:count]

        positions = []

        for symbol in symbols:
            quantity = random.randint(100, 10000)
            avg_cost = Decimal(str(random.uniform(50, 200)))
            current_price = avg_cost * Decimal(str(random.uniform(0.8, 1.2)))
            unrealized_pnl = (current_price - avg_cost) * quantity

            position = PositionData(
                symbol=symbol,
                quantity=quantity,
                avg_cost=avg_cost,
                current_price=current_price,
                unrealized_pnl=unrealized_pnl,
                timestamp=datetime.now(),
            )
            positions.append(position)

        return positions

    def generate_config_data(self) -> dict[str, Any]:
        """生成配置数据"""
        return {
            "trading": {
                "max_position_size": 0.1,
                "stop_loss_pct": 0.05,
                "take_profit_pct": 0.15,
                "max_daily_trades": 10,
            },
            "risk": {
                "max_portfolio_risk": 0.02,
                "correlation_threshold": 0.7,
                "var_confidence": 0.95,
            },
            "data": {"update_frequency": "1min", "lookback_days": 252, "cache_ttl": 300},
        }

    def generate_error_scenarios(self) -> list[dict[str, Any]]:
        """生成错误场景数据"""
        return [
            {
                "scenario": "network_timeout",
                "error_type": "ConnectionError",
                "message": "Connection timeout after 30 seconds",
                "retry_count": 3,
            },
            {
                "scenario": "invalid_data",
                "error_type": "ValidationError",
                "message": "Invalid price data: negative value",
                "data": {"price": -10.5},
            },
            {
                "scenario": "rate_limit",
                "error_type": "RateLimitError",
                "message": "API rate limit exceeded",
                "retry_after": 60,
            },
            {
                "scenario": "insufficient_funds",
                "error_type": "InsufficientFundsError",
                "message": "Insufficient funds for trade execution",
                "required": 10000,
                "available": 5000,
            },
        ]


class TestDataFactory:
    """测试数据工厂"""

    @staticmethod
    def create_complete_workflow_data(seed: int = 42) -> dict[str, Any]:
        """创建完整工作流测试数据"""
        generator = BusinessDataGenerator(seed=seed)

        symbols = ["000001.SZ", "600000.SH", "000858.SZ"]

        return {
            "market_data": {
                symbol: generator.generate_market_data(symbol, days=30) for symbol in symbols
            },
            "signals": generator.generate_signals(symbols, count=15),
            "positions": generator.generate_positions(symbols),
            "config": generator.generate_config_data(),
            "error_scenarios": generator.generate_error_scenarios(),
        }

    @staticmethod
    def create_performance_test_data(scale: str = "medium") -> dict[str, Any]:
        """创建性能测试数据

        Args:
            scale: 数据规模 small/medium/large
        """
        scales = {
            "small": {"symbols": 10, "days": 30, "signals": 100},
            "medium": {"symbols": 50, "days": 90, "signals": 500},
            "large": {"symbols": 200, "days": 252, "signals": 2000},
        }

        config = scales.get(scale, scales["medium"])

        symbols = [f"{str(i).zfill(6)}.SZ" for i in range(1, config["symbols"] + 1)]

        return {
            "symbols": symbols,
            "market_data_count": config["days"] * len(symbols),
            "signals_count": config["signals"],
            "estimated_memory_mb": len(symbols) * config["days"] * 0.001,  # 估算内存使用
        }
