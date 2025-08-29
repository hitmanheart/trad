import unittest
from unittest.mock import Mock
from datetime import datetime, date

from core.data.structures import Signal, OrderRequest, OrderSide
from core.execution.paper_trading import PaperTradingPortfolio, PositionLot
from core.signal_to_order import SignalConverter


class TestSignalConverter(unittest.TestCase):
    def setUp(self):
        """Set up test fixtures, if any."""
        self.converter = SignalConverter(price_field='last_price')
        
        # 使用 PaperTradingPortfolio 并正确初始化
        self.current_portfolio = PaperTradingPortfolio(initial_capital=10000.0)
        
        # 使用 PositionLot 对象初始化持仓
        today = datetime.now().date()
        self.current_portfolio.positions = {
            "stock_a": [PositionLot(quantity=100.0, purchase_date=today, cost_price=10.0)],
            "stock_b": [PositionLot(quantity=200.0, purchase_date=today, cost_price=15.0)],
        }
        
        # 创建市场数据
        self.latest_market_data = {
            'stock_a': {'last_price': 12.0},
            'stock_b': {'last_price': 18.0},
            'stock_c': {'last_price': 30.0}
        }
        
        # 更新投资组合的总价值
        self.current_portfolio.update_market_value(self.latest_market_data, 'last_price')


    def test_generate_buy_order(self):
        """测试目标仓位为百分比时，生成买单"""
        # 目标: stock_a 占总资产 30% -> 11800 * 0.3 = 3540 -> 3540/12 = 295股
        # 当前: 100股. 需要买入 195股, 取整后 100股
        signals = [Signal(
            symbol="stock_a",
            target_position=0.3,
            signal_source="test_strategy"
        )]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 1)
        order = orders[0]
        self.assertEqual(order.asset_id, "stock_a")
        self.assertEqual(order.side, OrderSide.BUY)
        self.assertEqual(order.quantity, 100)

    def test_generate_sell_order(self):
        """测试目标仓位为百分比时，生成卖单"""
        # 目标: stock_b 占总资产 5% -> 500元 -> 500/18 = 27.77股
        # 当前: 200股. 需要卖出 172.23股, 取整后 100股
        signals = [Signal(
            symbol="stock_b",
            target_position=0.05,
            signal_source="test_strategy"
        )]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 1)
        order = orders[0]
        self.assertEqual(order.asset_id, "stock_b")
        self.assertEqual(order.side, OrderSide.SELL)
        self.assertEqual(order.quantity, 100)

    def test_no_order_when_position_difference_is_small(self):
        """测试当仓位差异过小时，不应生成订单"""
        # 目标: stock_a 占总资产 12.5% -> 1250元 -> 1250/12 = 104.16股
        # 当前: 100股. 差异为 4.16股 < 100, 不应生成订单
        signals = [Signal(
            symbol="stock_a",
            target_position=0.125,
            signal_source="test_strategy"
        )]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 0)

    def test_ashare_lot_size_rounding_sell(self):
        """测试卖单的A股百股取整规则"""
        # 目标: stock_b 占总资产 1% -> 100元 -> 100/18 = 5.5股
        # 当前: 200股. 需要卖出 194.5股, 取整后 100股
        signals = [Signal(
            symbol="stock_b",
            target_position=0.01,
            signal_source="test_strategy"
        )]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0].quantity, 100)

    def test_ashare_lot_size_rounding_buy(self):
        """测试买单的A股百股取整规则"""
        # 目标: stock_a 占总资产 25% -> 2500元 -> 2500/12 = 208.33股
        # 当前: 100股. 需要买入 108.33股, 取整后 100股
        signals = [Signal(
            symbol="stock_a",
            target_position=0.25,
            signal_source="test_strategy"
        )]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 1)
        self.assertEqual(orders[0].quantity, 100)

    def test_min_trade_value_filter(self):
        """测试最小交易金额过滤规则"""
        # 目标: stock_c 占总资产 35% -> 3500元 -> 3500/30 = 116.6股, 买入100股. 价值 3000 > 200
        signals = [Signal(
            symbol="stock_c",
            target_position=0.35,
            signal_source="test_strategy"
        )]
        
        # 默认 min_trade_value=200, 应该生成订单
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        self.assertEqual(len(orders), 1)

        # 提高 min_trade_value, 订单价值3000 < 3500, 不应生成订单
        converter = SignalConverter(price_field='last_price', min_trade_value=3500.0)
        orders = converter.convert(signals, self.current_portfolio, self.latest_market_data)
        self.assertEqual(len(orders), 0)

    def test_new_stock_buy_order(self):
        """测试为投资组合中没有的新股票生成买单"""
        # 目标: stock_c 占总资产 40% -> 4000元 -> 4000/30 = 133.33股, 买入100股
        signals = [Signal(
            symbol="stock_c",
            target_position=0.4,
            signal_source="test_strategy"
        )]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 1)
        order = orders[0]
        self.assertEqual(order.asset_id, "stock_c")
        self.assertEqual(order.side, OrderSide.BUY)
        self.assertEqual(order.quantity, 100)

    def test_missing_price_data(self):
        """测试缺少价格数据时，不应生成订单"""
        signals = [Signal(
            symbol="stock_d_no_price",
            target_position=0.1,
            signal_source="test_strategy"
        )]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 0)

    def test_multiple_signals(self):
        """测试同时处理多个信号"""
        signals = [
            Signal(symbol="stock_a", target_position=0.3, signal_source="test_strategy"),  # Buy 100
            Signal(symbol="stock_b", target_position=0.05, signal_source="test_strategy"), # Sell 100
            Signal(symbol="stock_c", target_position=0.4, signal_source="test_strategy")   # Buy 100
        ]
        
        orders = self.converter.convert(signals, self.current_portfolio, self.latest_market_data)
        
        self.assertEqual(len(orders), 3)
        
        symbols_in_orders = {order.asset_id for order in orders}
        self.assertEqual(symbols_in_orders, {"stock_a", "stock_b", "stock_c"})

        # 检查卖单是否优先
        self.assertEqual(orders[0].side, OrderSide.SELL)



if __name__ == '__main__':
    unittest.main()