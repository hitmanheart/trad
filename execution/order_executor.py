import logging
import threading
import time
from collections import defaultdict
from datetime import datetime

# 配置日志
logger = logging.getLogger(__name__)


class OrderExecutor:
    """
    订单执行器类，负责15分钟批量交易的执行与管理
    """

    def __init__(self, trader_id, config=None):
        self.trader_id = trader_id
        self.config = config or {}
        self.order_queue = []  # 订单队列
        self.executed_orders = []  # 已执行订单
        self.is_running = False  # 执行器运行状态
        self.execution_thread = None  # 执行线程
        self.market_open_time = datetime.strptime("09:30", "%H:%M").time()
        self.market_close_time = datetime.strptime("15:00", "%H:%M").time()
        self.batch_interval = self.config.get("batch_interval_minutes", 15)  # 批量交易间隔，分钟
        self.last_execution_time = None
        self.min_order_size = self.config.get("min_order_size", 100)  # 最小交易数量
        self.max_order_size = self.config.get("max_order_size", 10000)  # 最大交易数量
        self.order_book = {}

    def start(self):
        """启动订单执行器"""
        if self.is_running:
            logger.warning(f"订单执行器 {self.trader_id} 已经在运行中")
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
        if not self._validate_order(order):
            logger.warning(f"订单验证失败: {order}")
            return False

        self.order_queue.append(order)
        logger.info(f"添加订单到队列: {order}")
        return True

    def _validate_order(self, order):
        """验证订单合法性"""
        required_fields = ["ticker", "action", "quantity", "order_type"]
        for field in required_fields:
            if field not in order:
                logger.error(f"订单缺少必要字段: {field}")
                return False

        if not isinstance(order["quantity"], (int, float)) or not (
            self.min_order_size <= order["quantity"] <= self.max_order_size
        ):
            logger.error(f"订单数量无效: {order['quantity']}")
            return False

        if order["action"] not in ["buy", "sell"]:
            logger.error(f"订单操作类型无效: {order['action']}")
            return False

        if order["order_type"] not in ["market", "limit", "stop"]:
            logger.error(f"订单类型无效: {order['order_type']}")
            return False

        return True

    def _execution_loop(self):
        """执行循环"""
        while self.is_running:
            now = datetime.now()
            current_time = now.time()

            if self.market_open_time <= current_time <= self.market_close_time:
                if (
                    self.last_execution_time is None
                    or (now - self.last_execution_time).total_seconds() >= self.batch_interval * 60
                ):
                    self._execute_batch_orders(now.date(), current_time)
                    self.last_execution_time = now
            else:
                if self.order_queue:
                    logger.info(f"非交易时间，清空订单队列，共 {len(self.order_queue)} 个订单")
                    self.order_queue = []

            time.sleep(10)  # 等待10秒后再次检查

    def _execute_batch_orders(self, current_date, current_time):
        """执行批量订单"""
        if not self.order_queue:
            logger.info("没有待执行的订单")
            return

        logger.info(f"开始执行批量订单，共 {len(self.order_queue)} 个订单")

        # 按股票代码分组订单
        orders_by_ticker = defaultdict(list)
        for order in self.order_queue:
            orders_by_ticker[order["ticker"]].append(order)

        executed_count = 0
        failed_count = 0

        # 模拟获取数据并执行
        for _, orders in orders_by_ticker.items():
            # 模拟获取流动性
            liquidity_score = 0.8  # 假设流动性评分
            # 模拟获取价格
            price = orders[0].get("price", 10.0)  # 使用订单价格或模拟市价

            for order in orders:
                try:
                    # 模拟执行
                    execution_result = self._execute_order(order, order["quantity"], price)
                    if execution_result["success"]:
                        executed_count += 1
                        self.executed_orders.append(
                            {
                                **order,
                                "execution_time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                                "executed_price": execution_result["price"],
                                "liquidity_score": liquidity_score,
                            }
                        )
                        self.order_queue.remove(order)
                    else:
                        failed_count += 1
                except Exception as e:
                    logger.error(f"执行订单失败: {order}, 错误: {e}")
                    failed_count += 1

        logger.info(f"批次订单执行完成，成功: {executed_count}, 失败: {failed_count}")

    def _execute_order(self, order, quantity, price):
        """模拟执行单个订单"""
        try:
            logger.info(
                f"执行订单: {order['ticker']}, 操作: {order['action']}, "
                f"数量: {quantity}, 价格: {price}"
            )
            # 实际应该接入交易接口
            success = True  # 模拟成功
            executed_price = price  # 模拟成交价

            # 更新订单簿（简单模拟）
            if order["ticker"] not in self.order_book:
                self.order_book[order["ticker"]] = []

            self.order_book[order["ticker"]].append(
                {
                    "order": order,
                    "executed_quantity": quantity,
                    "executed_price": executed_price,
                    "status": "filled" if success else "failed",
                    "timestamp": datetime.now(),
                }
            )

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
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )

    # 创建订单执行器
    executor = OrderExecutor(trader_id="test_trader")

    # 启动执行器
    executor.start()

    # 添加一些测试订单
    test_orders = [
        {
            "ticker": "000001.SZ",
            "action": "buy",
            "quantity": 1000,
            "price": 10.0,
            "order_type": "market",
        },
        {
            "ticker": "000002.SZ",
            "action": "sell",
            "quantity": 500,
            "price": 20.0,
            "order_type": "limit",
        },
    ]

    for order in test_orders:
        executor.add_order(order)

    # 运行一段时间后停止
    try:
        logger.info("主线程等待60秒...")
        time.sleep(60)
    finally:
        logger.info("停止执行器...")
        executor.stop()

    # 打印执行历史
    print("\n执行历史:")
    for order in executor.get_execution_history():
        print(order)

    print("\n订单簿:")
    print(executor.get_order_book())
