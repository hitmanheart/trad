import logging
import threading
import time

from datetime import datetime, timedelta

import pandas as pd

from trad_data.data_processor import DataProcessor
from trad_data.loader.data_loader import DataLoader

# 配置日志
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s")
logger = logging.getLogger(__name__)


class OrderExecutor:
    """
    订单执行器类，负责15分钟成交率监控与分批下单
    """

    def __init__(self, trader_id, config=None):
        self.trader_id = trader_id
        self.config = config or {}
        self.data_loader = DataLoader(config=self.config)
        self.data_processor = DataProcessor()
        self.order_queue = []  # 订单队列
        self.executed_orders = []  # 已执行订单
        self.is_running = False  # 执行器运行状态
        self.execution_thread = None  # 执行线程
        self.market_open_time = datetime.strptime("09:30", "%H:%M").time()
        self.market_close_time = datetime.strptime("15:00", "%H:%M").time()
        self.batch_interval = 15  # 分批下单间隔（分钟）
        self.last_execution_time = None
        self.min_order_size = self.config.get("min_order_size", 100)  # 最小下单数量
        self.max_order_size = self.config.get("max_order_size", 10000)  # 最大下单数量
        self.order_book = {}

    def start(self):
        """启动订单执行器"""
        if self.is_running:
            logger.warning(f"订单执行器 {self.trader_id} 已在运行中")
            return

        self.is_running = True
        self.execution_thread = threading.Thread(target=self._execution_loop)
        self.execution_thread.daemon = True
        self.execution_thread.start()
        logger.info(f"订单执行器 {self.trader_id} 已启动")

    def stop(self):
        """停止订单执行器"""
        if not self.is_running:
            logger.warning(f"订单执行器 {self.trader_id} 未运行")
            return

        self.is_running = False
        if self.execution_thread and self.execution_thread.is_alive():
            self.execution_thread.join(timeout=5.0)
        logger.info(f"订单执行器 {self.trader_id} 已停止")

    def add_order(self, order):
        """添加订单到队列"""
        # 验证订单
        if not self._validate_order(order):
            logger.warning(f"订单验证失败: {order}")
            return False

        self.order_queue.append(order)
        logger.info(f"添加订单到队列: {order}")
        return True

    def _validate_order(self, order):
        """验证订单合法性"""
        required_fields = ["ticker", "action", "quantity", "price", "order_type"]
        for field in required_fields:
            if field not in order:
                return False

        # 验证数量
        if order["quantity"] < self.min_order_size or order["quantity"] > self.max_order_size:
            return False

        # 验证操作类型
        if order["action"] not in ["buy", "sell"]:
            return False

        # 验证订单类型
        return order["order_type"] in ["market", "limit", "stop"]

    def _execution_loop(self):
        """执行循环"""
        while self.is_running:
            now = datetime.now()
            current_time = now.time()
            current_date = now.date()

            # 检查是否在交易时间内
            if self.market_open_time <= current_time <= self.market_close_time:
                # 检查是否到了执行时间
                if (
                    self.last_execution_time is None
                    or (now - self.last_execution_time).total_seconds() >= self.batch_interval * 60
                ):
                    self._execute_batch_orders(current_date, current_time)
                    self.last_execution_time = now
            else:
                # 非交易时间，清理队列
                if self.order_queue:
                    logger.info(f"非交易时间，清空订单队列，共 {len(self.order_queue)} 个订单")
                    self.order_queue = []

            # 等待10秒后再次检查
            time.sleep(10)

    def _execute_batch_orders(self, current_date, current_time):
        """执行一批订单"""
        if not self.order_queue:
            logger.info("没有待执行的订单")
            return

        logger.info(f"开始执行一批订单，共 {len(self.order_queue)} 个订单")

        # 获取最新15分钟数据用于成交率监控
        tickers = list({order["ticker"] for order in self.order_queue})
        latest_15min_data = {}

        for ticker in tickers:
            try:
                # 获取今天的15分钟数据
                end_date = current_date.strftime("%Y-%m-%d")
                start_date = (current_date - timedelta(days=1)).strftime("%Y-%m-%d")
                data = self.data_loader.load_stock_data(ticker, start_date, end_date, frequency="15min")
                if data.empty:
                    logger.warning(f"没有获取到 {ticker} 的15分钟数据")
                    continue

                # 过滤今天的数据
                data["trade_date"] = pd.to_datetime(data.index).date
                today_data = data[data["trade_date"] == current_date]
                if today_data.empty:
                    logger.warning(f"没有获取到 {ticker} 今天的15分钟数据")
                    continue

                # 获取最新一根K线
                latest_bar = today_data.iloc[-1]
                latest_15min_data[ticker] = latest_bar
            except Exception as e:
                logger.error(f"获取 {ticker} 的15分钟数据失败: {e}")
                continue

        # 按股票分组订单
        orders_by_ticker = {}
        for order in self.order_queue:
            ticker = order["ticker"]
            if ticker not in orders_by_ticker:
                orders_by_ticker[ticker] = []
            orders_by_ticker[ticker].append(order)

        # 执行订单
        executed_count = 0
        failed_count = 0

        for ticker, orders in orders_by_ticker.items():
            if ticker not in latest_15min_data:
                logger.warning(f"没有 {ticker} 的15分钟数据，跳过该股票的所有订单")
                failed_count += len(orders)
                continue

            # 计算成交率
            latest_bar = latest_15min_data[ticker]
            volume = latest_bar["volume"]
            amount = latest_bar["amount"]
            average_price = amount / volume if volume > 0 else 0

            # 计算15分钟成交率 (假设我们有历史数据来计算平均成交量)
            # 这里简化处理，实际应用中应该使用历史数据
            liquidity_score = min(1.0, volume / 1000000)  # 假设100万是平均成交量

            # 根据成交率调整下单数量
            for order in orders:
                try:
                    # 调整下单数量
                    adjusted_quantity = int(order["quantity"] * liquidity_score)
                    adjusted_quantity = max(self.min_order_size, adjusted_quantity)

                    # 执行订单
                    execution_result = self._execute_order(order, adjusted_quantity, average_price)
                    if execution_result["success"]:
                        executed_count += 1
                        # 从队列中移除已执行的订单
                        self.order_queue.remove(order)
                        # 添加到已执行订单列表
                        self.executed_orders.append(
                            {
                                **order,
                                "executed_quantity": adjusted_quantity,
                                "executed_price": execution_result["price"],
                                "execution_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            }
                        )
                    else:
                        failed_count += 1
                except Exception as e:
                    logger.error(f"执行订单失败: {order}, 错误: {e}")
                    failed_count += 1

        logger.info(f"批次订单执行完成，成功: {executed_count}, 失败: {failed_count}")

    def _execute_order(self, order, quantity, price):
        """执行单个订单"""
        try:
            logger.info(f"执行订单: {order['ticker']}, 操作: {order['action']}, 数量: {quantity}, 价格: {price}")

            # 这里是订单执行逻辑，实际应用中应该连接到交易接口
            # 模拟订单执行
            success = True
            executed_price = price

            # 更新订单簿
            if order["ticker"] not in self.order_book:
                self.order_book[order["ticker"]] = {}

            # 记录订单
            order_id = f"{self.trader_id}_{int(time.time())}"
            self.order_book[order["ticker"]][order_id] = {
                "order": order,
                "executed_quantity": quantity,
                "executed_price": executed_price,
                "status": "filled" if success else "failed",
                "timestamp": datetime.now(),
            }

            return {"success": success, "price": executed_price}
        except Exception as e:
            logger.error(f"执行订单异常: {e}")
            return {"success": False, "price": 0}

    def get_execution_history(self):
        """获取执行历史"""
        return self.executed_orders

    def get_order_book(self):
        """获取订单簿"""
        return self.order_book


# 示例用法
if __name__ == "__main__":
    # 创建订单执行器
    executor = OrderExecutor(trader_id="B")

    # 启动执行器
    executor.start()

    # 添加一些测试订单
    test_orders = [
        {"ticker": "000001.SZ", "action": "buy", "quantity": 1000, "price": 10.0, "order_type": "market"},
        {"ticker": "000002.SZ", "action": "sell", "quantity": 500, "price": 20.0, "order_type": "limit"},
    ]

    for order in test_orders:
        executor.add_order(order)

    # 运行一段时间后停止
    try:
        time.sleep(60)
    finally:
        executor.stop()

    # 打印执行历史
    print("执行历史:")
    for order in executor.get_execution_history():
        print(order)
