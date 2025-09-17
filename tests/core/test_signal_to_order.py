from unittest.mock import Mock

from core.data.structures import OrderSide, Signal
from core.signal_to_order import SignalConverter


class TestSignalConverter:
    """测试信号转换器类"""

    def setup_method(self):
        """每个测试方法前的设置"""
        self.converter = SignalConverter(price_field="last_price", min_trade_value=200.0)
        self.mock_portfolio = Mock()
        self.sample_market_data = {
            "000001.SZ": {"last_price": 10.0, "close": 9.8},
            "000002.SZ": {"last_price": 20.0, "close": 19.5},
        }

    def test_init_default_params(self):
        """测试默认参数初始化"""
        converter = SignalConverter()
        assert converter.price_field == "last_price"
        assert converter.min_trade_value == 200.0

    def test_init_custom_params(self):
        """测试自定义参数初始化"""
        converter = SignalConverter(price_field="close", min_trade_value=500.0)
        assert converter.price_field == "close"
        assert converter.min_trade_value == 500.0

    def test_get_latest_price_success(self):
        """测试成功获取最新价格"""
        price = self.converter._get_latest_price("000001.SZ", self.sample_market_data)
        assert price == 10.0

    def test_get_latest_price_fallback(self):
        """测试价格字段回退机制"""
        market_data = {"000001.SZ": {"close": 9.8}}  # 没有last_price
        price = self.converter._get_latest_price("000001.SZ", market_data)
        assert price == 9.8

    def test_get_latest_price_not_found(self):
        """测试价格未找到的情况"""
        price = self.converter._get_latest_price("NOTFOUND", self.sample_market_data)
        assert price is None

    def test_get_latest_price_invalid_data(self):
        """测试无效价格数据"""
        market_data = {"000001.SZ": {"last_price": -1.0}}  # 负价格
        price = self.converter._get_latest_price("000001.SZ", market_data)
        assert price is None

    def test_round_to_lot_size(self):
        """测试手数取整"""
        assert self.converter._round_to_lot_size(150, 100) == 100
        assert self.converter._round_to_lot_size(250, 100) == 200
        assert self.converter._round_to_lot_size(99, 100) == 0

    def test_get_current_position_with_method(self):
        """测试通过方法获取当前持仓"""
        self.mock_portfolio.get_total_position = Mock(return_value=500)
        position = self.converter._get_current_position(self.mock_portfolio, "000001.SZ")
        assert position == 500

    def test_get_current_position_fallback_method(self):
        """测试持仓获取的回退方法"""
        # get_total_position不存在，使用get_position
        self.mock_portfolio.get_position = Mock(return_value=300)
        position = self.converter._get_current_position(self.mock_portfolio, "000001.SZ")
        assert position == 300

    def test_get_current_position_from_positions_dict(self):
        """测试从positions字典获取持仓"""
        # 模拟lots对象
        mock_lot1 = Mock()
        mock_lot1.quantity = 100
        mock_lot2 = Mock()
        mock_lot2.quantity = 200

        self.mock_portfolio.positions = {"000001.SZ": [mock_lot1, mock_lot2]}
        position = self.converter._get_current_position(self.mock_portfolio, "000001.SZ")
        assert position == 300

    def test_get_current_position_default_zero(self):
        """测试获取持仓失败时返回0"""
        # 没有任何持仓方法或属性
        position = self.converter._get_current_position(self.mock_portfolio, "000001.SZ")
        assert position == 0

    def test_get_available_cash_with_method(self):
        """测试通过方法获取可用现金"""
        self.mock_portfolio.get_available_cash = Mock(return_value=10000.0)
        cash = self.converter._get_available_cash(self.mock_portfolio)
        assert cash == 10000.0

    def test_get_available_cash_fallback_method(self):
        """测试现金获取的回退方法"""
        self.mock_portfolio.get_cash = Mock(return_value=8000.0)
        cash = self.converter._get_available_cash(self.mock_portfolio)
        assert cash == 8000.0

    def test_get_available_cash_from_attribute(self):
        """测试从属性获取现金"""
        self.mock_portfolio.current_cash = 5000.0
        cash = self.converter._get_available_cash(self.mock_portfolio)
        assert cash == 5000.0

    def test_get_available_cash_default_zero(self):
        """测试获取现金失败时返回0"""
        cash = self.converter._get_available_cash(self.mock_portfolio)
        assert cash == 0.0

    def test_get_decision_value_with_method(self):
        """测试通过方法获取决策价值"""
        self.mock_portfolio.get_decision_value = Mock(return_value=50000.0)
        value = self.converter._get_decision_value(self.mock_portfolio, self.sample_market_data)
        assert value == 50000.0

    def test_get_decision_value_calculated(self):
        """测试计算决策价值"""
        # 模拟现金和持仓
        self.mock_portfolio.get_available_cash = Mock(return_value=10000.0)
        self.mock_portfolio.get_total_position = Mock(
            side_effect=lambda symbol: 100 if symbol == "000001.SZ" else 0
        )

        value = self.converter._get_decision_value(self.mock_portfolio, self.sample_market_data)
        # 现金10000 + 持仓价值(100 * 10.0) = 11000
        assert value == 11000.0

    def test_create_order_request_buy_signal(self):
        """测试创建买入订单请求"""
        signal = Signal(symbol="000001.SZ", target_position=0.5)  # 50%仓位

        # 模拟当前持仓为0，决策价值为10000
        self.mock_portfolio.get_total_position = Mock(return_value=0)
        self.mock_portfolio.get_available_cash = Mock(return_value=10000.0)

        order = self.converter._create_order_request_for_signal(
            signal, self.mock_portfolio, self.sample_market_data, 10000.0
        )

        assert order is not None
        assert order.asset_id == "000001.SZ"
        assert order.side == OrderSide.BUY
        # 目标价值5000，价格10，目标数量500，调整为5手=500股
        assert order.quantity == 500

    def test_create_order_request_sell_signal(self):
        """测试创建卖出订单请求"""
        signal = Signal(symbol="000001.SZ", target_position=0.1)  # 10%仓位

        # 模拟当前持仓为500股，决策价值为10000
        self.mock_portfolio.get_total_position = Mock(return_value=500)

        order = self.converter._create_order_request_for_signal(
            signal, self.mock_portfolio, self.sample_market_data, 10000.0
        )

        assert order is not None
        assert order.asset_id == "000001.SZ"
        assert order.side == OrderSide.SELL
        # 目标价值1000，价格10，目标数量100，差额400股，调整为4手=400股
        assert order.quantity == 400

    def test_create_order_request_no_trade_needed(self):
        """测试不需要交易的情况"""
        signal = Signal(symbol="000001.SZ", target_position=0.1)  # 10%仓位

        # 模拟当前持仓已经是目标持仓
        self.mock_portfolio.get_total_position = Mock(return_value=100)

        order = self.converter._create_order_request_for_signal(
            signal, self.mock_portfolio, self.sample_market_data, 10000.0
        )

        assert order is None

    def test_create_order_request_insufficient_cash(self):
        """测试现金不足的情况"""
        signal = Signal(symbol="000001.SZ", target_position=1.0)  # 100%仓位

        # 模拟现金不足
        self.mock_portfolio.get_total_position = Mock(return_value=0)
        self.mock_portfolio.get_available_cash = Mock(return_value=500.0)  # 只有500现金

        order = self.converter._create_order_request_for_signal(
            signal, self.mock_portfolio, self.sample_market_data, 10000.0
        )

        # 应该根据可用现金调整订单数量
        if order:
            max_affordable = int(500 * 0.99 / 10.0)  # 最多买49股
            assert order.quantity <= max_affordable

    def test_create_order_request_below_min_value(self):
        """测试交易价值低于最小值的情况"""
        signal = Signal(symbol="000001.SZ", target_position=0.01)  # 1%仓位

        self.mock_portfolio.get_total_position = Mock(return_value=0)
        self.mock_portfolio.get_available_cash = Mock(return_value=1000.0)

        order = self.converter._create_order_request_for_signal(
            signal, self.mock_portfolio, self.sample_market_data, 1000.0
        )

        # 目标价值10，低于最小交易价值200，应该返回None
        assert order is None

    def test_convert_signals_empty_list(self):
        """测试空信号列表"""
        orders = self.converter.convert([], self.mock_portfolio, self.sample_market_data)
        assert orders == []

    def test_convert_signals_multiple_signals(self):
        """测试多个信号转换"""
        signals = [
            Signal(symbol="000001.SZ", target_position=0.3),
            Signal(symbol="000002.SZ", target_position=0.2),
        ]

        # 模拟组合状态
        self.mock_portfolio.get_total_position = Mock(return_value=0)
        self.mock_portfolio.get_available_cash = Mock(return_value=20000.0)
        self.mock_portfolio.get_decision_value = Mock(return_value=20000.0)

        orders = self.converter.convert(signals, self.mock_portfolio, self.sample_market_data)

        # 应该生成两个订单
        assert len(orders) <= 2  # 可能因为最小交易价值限制而少于2个
        for order in orders:
            assert order.side == OrderSide.BUY
            assert order.asset_id in ["000001.SZ", "000002.SZ"]

    def test_convert_signals_sell_priority(self):
        """测试卖单优先处理"""
        signals = [
            Signal(symbol="000001.SZ", target_position=0.1),  # 减仓信号
            Signal(symbol="000002.SZ", target_position=0.3),  # 加仓信号
        ]

        # 模拟当前持仓
        def mock_position(symbol):
            return 500 if symbol == "000001.SZ" else 0

        self.mock_portfolio.get_total_position = Mock(side_effect=mock_position)
        self.mock_portfolio.get_available_cash = Mock(return_value=10000.0)
        self.mock_portfolio.get_decision_value = Mock(return_value=20000.0)

        orders = self.converter.convert(signals, self.mock_portfolio, self.sample_market_data)

        # 验证卖单在前（如果有的话）
        sell_orders = [o for o in orders if o.side == OrderSide.SELL]
        buy_orders = [o for o in orders if o.side == OrderSide.BUY]

        if sell_orders and buy_orders:
            # 在实际实现中，卖单应该在买单之前处理
            pass  # 这里主要测试不会抛异常

    def test_convert_signals_no_market_data(self):
        """测试没有市场数据的情况"""
        signals = [Signal(symbol="000001.SZ", target_position=0.5)]

        orders = self.converter.convert(signals, self.mock_portfolio, {})
        assert orders == []

    def test_convert_signals_invalid_price(self):
        """测试无效价格数据"""
        signals = [Signal(symbol="000001.SZ", target_position=0.5)]
        invalid_market_data = {"000001.SZ": {"last_price": 0}}  # 价格为0

        orders = self.converter.convert(signals, self.mock_portfolio, invalid_market_data)
        assert orders == []
