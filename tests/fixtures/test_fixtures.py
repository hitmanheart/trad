"""
Test fixtures

Provide reusable test data and Mock objects
"""

from datetime import datetime, timedelta
from decimal import Decimal

import pytest


class MockDataService:
    """Mock data service"""

    def __init__(self):
        self.market_data = {}
        self.signals = []
        self.positions = {}

    def get_market_data(
        self, symbol: str, start_date: datetime | None = None, end_date: datetime | None = None
    ):
        """Get market data"""
        return self.market_data.get(symbol, [])

    def save_market_data(self, symbol: str, data: list[dict]):
        """Save market data"""
        self.market_data[symbol] = data
        return True

    def get_signals(self, symbol: str | None = None):
        """Get signals"""
        if symbol:
            return [s for s in self.signals if s.get("symbol") == symbol]
        return self.signals

    def save_signals(self, signals: list[dict]):
        """Save signals"""
        self.signals.extend(signals)
        return True

    def get_positions(self, symbol: str | None = None):
        """Get positions"""
        if symbol:
            return self.positions.get(symbol)
        return list(self.positions.values())

    def update_position(self, position: dict):
        """Update position"""
        symbol = position.get("symbol")
        if symbol:
            self.positions[symbol] = position
        return True


class MockTradingService:
    """Mock trading service"""

    def __init__(self):
        self.orders = {}
        self.order_counter = 1000
        self.account_balance = Decimal("100000")
        self.available_balance = Decimal("50000")

    def place_order(self, order: dict):
        """Place order"""
        order_id = f"ORDER_{self.order_counter}"
        self.order_counter += 1

        self.orders[order_id] = {
            **order,
            "order_id": order_id,
            "status": "filled",
            "filled_time": datetime.now(),
        }

        return {"order_id": order_id, "status": "filled"}

    def cancel_order(self, order_id: str):
        """Cancel order"""
        if order_id in self.orders:
            self.orders[order_id]["status"] = "cancelled"
            return True
        return False

    def get_order_status(self, order_id: str):
        """Get order status"""
        return self.orders.get(order_id, {})

    def get_account_info(self):
        """Get account information"""
        return {
            "balance": float(self.account_balance),
            "available": float(self.available_balance),
            "currency": "CNY",
        }


class MockRiskService:
    """Mock risk management service"""

    def __init__(self):
        self.risk_rules = {
            "max_position_size": 0.1,
            "max_portfolio_risk": 0.02,
            "stop_loss_pct": 0.05,
        }

    def check_risk(self, order: dict):
        """Risk check"""
        # Simple risk check logic
        quantity = order.get("quantity", 0)
        if quantity > 10000:
            return {"status": "block", "reason": "Position size too large"}

        return {"status": "pass", "risk_score": 0.3}

    def calculate_position_size(self, symbol: str, risk_params: dict):
        """Calculate position size"""
        max_risk = risk_params.get("max_risk", 0.02)
        volatility = risk_params.get("volatility", 0.15)

        # Simplified position calculation
        position_size = int(max_risk / volatility * 100000)
        return min(position_size, 10000)

    def validate_order(self, order: dict):
        """Validate order"""
        required_fields = ["symbol", "quantity", "side"]
        for field in required_fields:
            if field not in order:
                return False

        if order["quantity"] <= 0:
            return False

        return True


@pytest.fixture
def mock_data_service():
    """Mock data service fixture"""
    return MockDataService()


@pytest.fixture
def mock_trading_service():
    """Mock trading service fixture"""
    return MockTradingService()


@pytest.fixture
def mock_risk_service():
    """Mock risk management service fixture"""
    return MockRiskService()


@pytest.fixture
def sample_market_data():
    """Sample market data"""
    base_price = Decimal("100.0")
    data = []

    for i in range(30):
        date = datetime.now() - timedelta(days=30 - i)
        price_change = Decimal(str((i % 10 - 5) * 0.01))  # ±5% fluctuation

        open_price = base_price + price_change
        high_price = open_price * Decimal("1.02")
        low_price = open_price * Decimal("0.98")
        close_price = open_price + price_change * Decimal("0.5")

        data.append(
            {
                "symbol": "000001.SZ",
                "timestamp": date,
                "open": float(open_price),
                "high": float(high_price),
                "low": float(low_price),
                "close": float(close_price),
                "volume": 1000000 + i * 10000,
            }
        )

        base_price = close_price

    return data


@pytest.fixture
def sample_signals():
    """Sample signal data"""
    signals = []
    signal_types = ["BUY", "SELL", "HOLD"]
    symbols = ["000001.SZ", "600000.SH", "000858.SZ"]

    for i in range(10):
        signals.append(
            {
                "symbol": symbols[i % len(symbols)],
                "signal_type": signal_types[i % len(signal_types)],
                "strength": 0.1 + (i % 9) * 0.1,
                "timestamp": datetime.now() - timedelta(minutes=i * 30),
                "source": "test_generator",
            }
        )

    return signals


@pytest.fixture
def sample_positions():
    """Sample position data"""
    positions = []
    symbols = ["000001.SZ", "600000.SH", "000858.SZ"]

    for i, symbol in enumerate(symbols):
        avg_cost = Decimal("100.0") + i * Decimal("10.0")
        current_price = avg_cost * Decimal("1.05")  # 5% profit
        quantity = 1000 * (i + 1)

        positions.append(
            {
                "symbol": symbol,
                "quantity": quantity,
                "avg_cost": float(avg_cost),
                "current_price": float(current_price),
                "unrealized_pnl": float((current_price - avg_cost) * quantity),
                "timestamp": datetime.now(),
            }
        )

    return positions


@pytest.fixture
def sample_config():
    """Sample config data"""
    return {
        "trading": {
            "max_position_size": 0.1,
            "stop_loss_pct": 0.05,
            "take_profit_pct": 0.15,
            "max_daily_trades": 10,
        },
        "risk": {"max_portfolio_risk": 0.02, "correlation_threshold": 0.7, "var_confidence": 0.95},
        "data": {"update_frequency": "1min", "lookback_days": 252, "cache_ttl": 300},
        "database": {"host": "localhost", "port": 27017, "name": "test_db"},
    }


@pytest.fixture
def integration_services(mock_data_service, mock_trading_service, mock_risk_service):
    """Integration services fixture"""
    return {"data": mock_data_service, "trading": mock_trading_service, "risk": mock_risk_service}


@pytest.fixture
def populated_test_environment(
    integration_services, sample_market_data, sample_signals, sample_positions, sample_config
):
    """Populated test data"""
    # Populated test data
    data_service = integration_services["data"]

    # Add market data
    data_service.save_market_data("000001.SZ", sample_market_data)

    # Add signal data
    data_service.save_signals(sample_signals)

    # Add position data
    for position in sample_positions:
        data_service.update_position(position)

    return {
        "services": integration_services,
        "config": sample_config,
        "test_data": {
            "market_data": sample_market_data,
            "signals": sample_signals,
            "positions": sample_positions,
        },
    }


class TestDataValidator:
    """Test data validator"""

    @staticmethod
    def validate_test_data(data) -> bool:
        """Validate test DataFrame/list data used in integration tests."""
        try:
            import pandas as pd

            if isinstance(data, pd.DataFrame):
                if data.empty:
                    return False
                required_columns = ["open", "high", "low", "close", "volume"]
                if any(col not in data.columns for col in required_columns):
                    return False
                if any(data[col].isna().all() for col in required_columns):
                    return False

                for _idx, row in data.iterrows():
                    if row["high"] < row["open"] or row["high"] < row["close"]:
                        return False
                    if row["low"] > row["open"] or row["low"] > row["close"]:
                        return False
                    if row["volume"] < 0:
                        return False
                return True
        except (TypeError, ValueError, KeyError, AttributeError):
            return False

        if isinstance(data, list):
            return TestDataValidator.validate_market_data(data)
        return data is not None

    @staticmethod
    def validate_market_data(data: list[dict]) -> bool:
        """Validate market data format"""
        required_fields = ["symbol", "timestamp", "open", "high", "low", "close", "volume"]

        for item in data:
            for field in required_fields:
                if field not in item:
                    return False

            # 验证价格逻辑
            if not (item["low"] <= item["open"] <= item["high"]):
                return False
            if not (item["low"] <= item["close"] <= item["high"]):
                return False

            # 验证数值类型
            if item["volume"] < 0:
                return False

        return True

    @staticmethod
    def validate_signal_data(signals: list[dict]) -> bool:
        """Validate signal data format"""
        required_fields = ["symbol", "signal_type", "strength", "timestamp"]
        valid_signal_types = ["BUY", "SELL", "HOLD"]

        for signal in signals:
            for field in required_fields:
                if field not in signal:
                    return False

            if signal["signal_type"] not in valid_signal_types:
                return False

            if not (0.0 <= signal["strength"] <= 1.0):
                return False

        return True

    @staticmethod
    def validate_position_data(positions: list[dict]) -> bool:
        """Validate position data format"""
        required_fields = ["symbol", "quantity", "avg_cost", "current_price"]

        for position in positions:
            for field in required_fields:
                if field not in position:
                    return False

            if position["quantity"] <= 0:
                return False

            if position["avg_cost"] <= 0:
                return False

            if position["current_price"] <= 0:
                return False

        return True


@pytest.fixture
def test_data_validator():
    """Test data validator fixture"""
    validator = TestDataValidator()
    assert validator.validate_test_data({"demo": "value"}) is True
    return validator


def test_data_validator_fixture_contract(test_data_validator: TestDataValidator) -> None:
    """Test data validator fixture returns the reusable validator object."""
    assert isinstance(test_data_validator, TestDataValidator)
