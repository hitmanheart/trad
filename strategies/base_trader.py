import logging
from typing import Dict, Any, Optional, Tuple

class BaseTrader:
    """交易员基类，所有交易员类型的抽象基类"""

    def __init__(self, config=None):
        """初始化交易员"""
        self.config = config or {}
        self.name = self.__class__.__name__
        self.risk_manager = None  # 子类负责初始化具体的风险管理器
        self.logger = logging.getLogger(self.name)
        
        # 决策统计（用于性能监控）
        self._decision_stats = {
            "total_decisions": 0,
            "buy_decisions": 0,
            "sell_decisions": 0,
            "hold_decisions": 0,
            "risk_blocked_decisions": 0
        }

    def initialize(self):
        """初始化交易员，子类可以重写此方法"""
        pass

    def make_decision(self, market_data):
        """根据市场数据做出交易决策，子类必须重写此方法"""
        raise NotImplementedError("Subclasses must implement make_decision method")

    def make_decision_with_template(self, market_data: Any) -> Dict[str, Any]:
        """
        统一的决策模板方法 - 可选的标准决策流程
        
        子类可以选择使用此模板方法获得标准化的风控和统计功能
        模板方法模式：定义决策算法骨架，子类实现具体步骤
        1. 前置风控检查
        2. 数据预处理  
        3. 核心决策逻辑（子类实现）
        4. 后置风控验证
        5. 决策统计更新
        """
        self._decision_stats["total_decisions"] += 1
        
        try:
            # 步骤1：前置风控检查
            if not self._pre_decision_risk_check(market_data):
                self._decision_stats["risk_blocked_decisions"] += 1
                self.logger.warning("前置风控检查失败，返回空决策")
                return self.generate_empty_decision()
            
            # 步骤2：数据预处理
            processed_data = self._preprocess_market_data(market_data)
            
            # 步骤3：核心决策逻辑（子类实现）
            decision = self._core_decision_logic(processed_data)
            
            # 步骤4：后置风控验证与调整
            validated_decision = self._post_decision_risk_validation(decision, processed_data)
            
            # 步骤5：更新决策统计
            self._update_decision_stats(validated_decision)
            
            return validated_decision
            
        except Exception as e:
            self.logger.error(f"决策过程出现异常: {e}")
            return self.generate_empty_decision()

    def _core_decision_logic(self, processed_data: Any) -> Dict[str, Any]:
        """
        核心决策逻辑 - 子类重写此方法使用模板模式
        
        Args:
            processed_data: 预处理后的市场数据
            
        Returns:
            Dict[str, Any]: 交易决策字典
        """
        raise NotImplementedError("Subclasses using template method must implement _core_decision_logic")

    def _pre_decision_risk_check(self, market_data: Any) -> bool:
        """
        前置风控检查钩子
        
        Args:
            market_data: 原始市场数据
            
        Returns:
            bool: True表示通过风控检查，False表示拒绝交易
        """
        # 基础检查：数据有效性
        if market_data is None:
            return False
            
        # 如果有风险管理器，调用其检查方法
        if self.risk_manager and hasattr(self.risk_manager, 'check_risk_conditions'):
            try:
                return self.risk_manager.check_risk_conditions(market_data)
            except Exception as e:
                self.logger.error(f"风险管理器检查失败: {e}")
                return False
        
        return True

    def _preprocess_market_data(self, market_data: Any) -> Any:
        """
        数据预处理钩子 - 子类可以重写以实现特定的数据处理逻辑
        
        Args:
            market_data: 原始市场数据
            
        Returns:
            Any: 预处理后的数据
        """
        # 默认实现：直接返回原数据
        return market_data

    def _post_decision_risk_validation(self, decision: Dict[str, Any], processed_data: Any) -> Dict[str, Any]:
        """
        后置风控验证钩子 - 对生成的决策进行风险校验和调整
        
        Args:
            decision: 初始决策
            processed_data: 预处理后的数据
            
        Returns:
            Dict[str, Any]: 风控调整后的决策
        """
        # 基础校验：决策格式正确性
        required_fields = ["action", "amount", "price", "confidence"]
        for field in required_fields:
            if field not in decision:
                self.logger.warning(f"决策缺少必要字段: {field}，返回空决策")
                return self.generate_empty_decision()
        
        # 基础约束：confidence范围检查
        confidence = decision.get("confidence", 0.0)
        if not (0.0 <= confidence <= 1.0):
            decision["confidence"] = max(0.0, min(1.0, confidence))
            self.logger.warning(f"置信度超出范围，已调整为: {decision['confidence']}")
        
        # 基础约束：数量非负检查
        if decision.get("amount", 0) < 0:
            decision["amount"] = 0
            decision["action"] = "hold"
            self.logger.warning("交易数量为负，调整为持有")
        
        return decision

    def _update_decision_stats(self, decision: Dict[str, Any]) -> None:
        """更新决策统计信息"""
        action = decision.get("action", "hold")
        if action == "buy":
            self._decision_stats["buy_decisions"] += 1
        elif action == "sell":
            self._decision_stats["sell_decisions"] += 1
        else:
            self._decision_stats["hold_decisions"] += 1

    def get_decision_stats(self) -> Dict[str, int]:
        """获取决策统计信息"""
        return self._decision_stats.copy()

    def generate_empty_decision(self):
        """生成空决策（不进行任何交易）"""
        return {"action": "hold", "amount": 0, "price": 0.0, "confidence": 0.0}

    def load_model(self):
        """加载模型，子类可以重写此方法"""
        pass

    def save_model(self):
        """保存模型，子类可以重写此方法"""
        pass
