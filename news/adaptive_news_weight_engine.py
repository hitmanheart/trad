"""
新闻政策自适应权重引擎
基于贝叶斯更新和效果反馈的动态权重调整系统

核心功能：
1. 贝叶斯权重更新：基于预测效果动态调整来源权重
2. 多时间窗口训练：协调新闻/政策与股票的不同训练周期
3. 实时触发机制：重大事件即时响应
4. 效果反馈闭环：基于实际表现持续优化
"""

import json

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional

import numpy as np
import pandas as pd

from loguru import logger

from . import news_audit_trail


@dataclass
class WeightUpdateRecord:
    """权重更新记录"""

    source: str
    old_weight: float
    new_weight: float
    update_reason: str
    performance_score: float
    timestamp: datetime


@dataclass
class TrainingTrigger:
    """训练触发记录"""

    trigger_type: str  # 'news', 'policy', 'emergency'
    impact_score: float
    source_count: int
    trigger_time: datetime
    expected_effect: str


class AdaptiveNewsWeightEngine:
    """
    新闻政策自适应权重引擎

    核心算法：
    1. 贝叶斯更新：P(weight|performance) ∝ P(performance|weight) * P(weight)
    2. 滑动窗口：基于最近N天的预测效果
    3. 异常检测：识别权重异常波动
    4. 防过拟合：权重变化平滑和边界控制
    """

    def __init__(
        self,
        config_path: str = "news/config/adaptive_weights_config.json",
        cache_dir: str = "models/news_weights",
        window_size: int = 30,
    ):
        """
        初始化自适应权重引擎

        Args:
            config_path: 配置文件路径
            cache_dir: 权重缓存目录
            window_size: 滑动窗口大小（天）
        """
        self.config_path = config_path
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self.window_size = window_size
        self.weights_cache = {}
        self.performance_history = []
        self.training_triggers = []

        # 加载配置
        self.config = self._load_config()
        self.current_weights = self._load_initial_weights()

        # 审计追踪

        logger.info("AdaptiveNewsWeightEngine 初始化完成")

    def _load_config(self) -> Dict:
        """加载配置"""
        default_config = {
            "update_frequencies": {
                "news": 3,  # 天
                "policy": 14,  # 天
                "emergency": 0,  # 即时
            },
            "weight_bounds": {
                "min_weight": 0.1,
                "max_weight": 2.0,
                "max_daily_change": 0.1,  # 最大日变化幅度
            },
            "performance_metrics": {"sharpe_weight": 0.4, "win_rate_weight": 0.3, "max_drawdown_weight": 0.3},
            "emergency_threshold": 0.8,  # 紧急事件触发阈值
            "smoothing_factor": 0.1,  # 权重平滑系数
        }

        try:
            if Path(self.config_path).exists():
                with open(self.config_path, encoding="utf-8") as f:
                    config = json.load(f)
                # 合并默认配置
                default_config.update(config)
        except Exception as e:
            logger.warning(f"配置文件加载失败，使用默认配置: {e}")

        return default_config

    def _load_initial_weights(self) -> Dict[str, float]:
        """加载初始权重"""
        weights_path = self.cache_dir / "current_weights.json"

        # 如果存在缓存权重，使用缓存
        if weights_path.exists():
            try:
                with open(weights_path, encoding="utf-8") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"权重缓存加载失败: {e}")

        # 使用配置文件中的静态权重作为初始值
        try:
            with open("news/config/news_source_weights.json", encoding="utf-8") as f:
                weights_config = json.load(f)
                return weights_config.get("sources", {})
        except Exception as e:
            logger.error(f"初始权重加载失败: {e}")
            return {"default": 1.0}

    def _save_weights(self, weights: Dict[str, float]):
        """保存当前权重到缓存"""
        weights_path = self.cache_dir / "current_weights.json"
        try:
            with open(weights_path, "w", encoding="utf-8") as f:
                json.dump(weights, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"权重保存失败: {e}")

    def calculate_performance_score(self, predictions: pd.Series, actual_returns: pd.Series, source: str) -> float:
        """
        计算来源的预测表现评分

        Args:
            predictions: 预测值序列
            actual_returns: 实际收益序列
            source: 新闻来源

        Returns:
            float: 0-1之间的表现评分
        """
        if len(predictions) < 10:  # 数据量不足
            return 0.5

        try:
            # 计算夏普比率
            excess_returns = actual_returns * np.sign(predictions)
            sharpe_ratio = np.mean(excess_returns) / (np.std(excess_returns) + 1e-8)

            # 计算胜率
            correct_predictions = np.sign(predictions) == np.sign(actual_returns)
            win_rate = np.mean(correct_predictions)

            # 计算最大回撤
            cumulative = (1 + excess_returns).cumprod()
            running_max = cumulative.expanding().max()
            drawdown = (cumulative - running_max) / running_max
            max_drawdown = np.min(drawdown)

            # 综合评分
            sharpe_score = max(0, min(1, (sharpe_ratio + 2) / 4))  # 归一化到0-1
            drawdown_score = max(0, 1 + max_drawdown)  # 最大回撤越小分数越高

            # 加权综合
            weights = self.config["performance_metrics"]
            total_score = (
                sharpe_score * weights["sharpe_weight"]
                + win_rate * weights["win_rate_weight"]
                + drawdown_score * weights["max_drawdown_weight"]
            )

            return max(0, min(1, total_score))

        except Exception as e:
            logger.error(f"计算表现评分失败: {e}")
            return 0.5

    def update_weights_bayesian(
        self, performance_data: Dict[str, pd.DataFrame], learning_rate: float = 0.1
    ) -> List[WeightUpdateRecord]:
        """
        基于贝叶斯推断更新权重

        Args:
            performance_data: {source: {predictions, actual_returns}}
            learning_rate: 学习率

        Returns:
            List[WeightUpdateRecord]: 权重更新记录
        """
        updates = []

        for source, data in performance_data.items():
            if source not in self.current_weights:
                continue

            old_weight = self.current_weights[source]

            # 计算表现评分
            score = self.calculate_performance_score(data["predictions"], data["actual_returns"], source)

            # 贝叶斯更新：权重调整 ∝ 表现评分差异
            performance_diff = score - 0.5  # 以0.5为基准
            weight_change = learning_rate * performance_diff

            # 平滑处理和边界控制
            new_weight = old_weight * (1 + weight_change)
            new_weight = self._apply_weight_constraints(new_weight, old_weight)

            # 记录更新
            if abs(new_weight - old_weight) > 0.01:  # 最小变化阈值
                self.current_weights[source] = new_weight

                record = WeightUpdateRecord(
                    source=source,
                    old_weight=old_weight,
                    new_weight=new_weight,
                    update_reason=f"贝叶斯更新，表现评分: {score:.3f}",
                    performance_score=score,
                    timestamp=datetime.now(),
                )
                updates.append(record)

                # 审计记录
                news_audit_trail.log_weight_adjustment(
                    news_source=source,
                    old_weight=old_weight,
                    new_weight=new_weight,
                    adjustment_reason="performance_optimization",
                    performance_delta=score - 0.5,
                )

        if updates:
            self._save_weights(self.current_weights)
            logger.info(f"权重更新完成: {len(updates)} 个来源")

        return updates

    def _apply_weight_constraints(self, new_weight: float, old_weight: float) -> float:
        """应用权重约束"""
        bounds = self.config["weight_bounds"]

        # 边界约束
        new_weight = max(bounds["min_weight"], min(bounds["max_weight"], new_weight))

        # 日变化幅度约束
        max_change = bounds["max_daily_change"]
        change_limit = old_weight * max_change
        new_weight = max(old_weight - change_limit, min(old_weight + change_limit, new_weight))

        return new_weight

    def should_trigger_training(
        self, news_data: Dict[str, int], policy_data: Dict[str, int]
    ) -> Optional[TrainingTrigger]:
        """
        判断是否触发训练

        Args:
            news_data: 新闻统计数据 {source: count}
            policy_data: 政策统计数据 {source: count}

        Returns:
            Optional[TrainingTrigger]: 触发信息或None
        """
        now = datetime.now()

        # 检查紧急事件
        emergency_threshold = self.config["emergency_threshold"]
        total_urgent = sum(news_data.values()) + sum(policy_data.values())

        if total_urgent >= emergency_threshold:
            trigger = TrainingTrigger(
                trigger_type="emergency",
                impact_score=total_urgent,
                source_count=len(news_data) + len(policy_data),
                trigger_time=now,
                expected_effect="紧急事件响应",
            )
            self.training_triggers.append(trigger)
            return trigger

        # 检查定期更新
        last_update_file = self.cache_dir / "last_training_time.json"
        if last_update_file.exists():
            with open(last_update_file) as f:
                last_training = datetime.fromisoformat(json.load(f))
        else:
            last_training = now - timedelta(days=100)

        # 新闻数据更新检查
        days_since_news = (now - last_training).days
        if days_since_news >= self.config["update_frequencies"]["news"]:
            trigger = TrainingTrigger(
                trigger_type="news",
                impact_score=sum(news_data.values()),
                source_count=len(news_data),
                trigger_time=now,
                expected_effect="新闻数据更新",
            )
            self.training_triggers.append(trigger)
            return trigger

        # 政策数据更新检查
        if days_since_news >= self.config["update_frequencies"]["policy"]:
            trigger = TrainingTrigger(
                trigger_type="policy",
                impact_score=sum(policy_data.values()),
                source_count=len(policy_data),
                trigger_time=now,
                expected_effect="政策数据更新",
            )
            self.training_triggers.append(trigger)
            return trigger

        return None

    def get_weight_summary(self) -> Dict[str, float]:
        """获取当前权重摘要"""
        return self.current_weights.copy()

    def get_performance_history(self, days: int = 30) -> pd.DataFrame:
        """获取指定天数的表现历史"""
        datetime.now() - timedelta(days=days)

        # 这里应该从性能数据库获取
        # 暂时返回空DataFrame
        return pd.DataFrame()

    def reset_weights(self, reset_to_config: bool = False):
        """重置权重到初始值"""
        old_weights = self.current_weights.copy()

        if reset_to_config:
            self.current_weights = self._load_initial_weights()
        else:
            # 重置为平均权重
            avg_weight = 1.0
            self.current_weights = dict.fromkeys(self.current_weights.keys(), avg_weight)

        self._save_weights(self.current_weights)

        # 审计记录
        news_audit_trail.log_weight_reset(
            reset_type="config" if reset_to_config else "average",
            old_weights=old_weights,
            new_weights=self.current_weights,
        )

    def export_weights(self, filepath: str):
        """导出权重到文件"""
        export_data = {"weights": self.current_weights, "timestamp": datetime.now().isoformat(), "config": self.config}

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(export_data, f, ensure_ascii=False, indent=2)

    def import_weights(self, filepath: str):
        """从文件导入权重"""
        try:
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            self.current_weights = data.get("weights", {})
            self._save_weights(self.current_weights)

            logger.info(f"权重导入完成: {filepath}")

        except Exception as e:
            logger.error(f"权重导入失败: {e}")


class WeightPerformanceMonitor:
    """权重表现监控器"""

    def __init__(self, engine: AdaptiveNewsWeightEngine):
        self.engine = engine
        self.alert_thresholds = {"max_weight_change": 0.5, "min_performance_score": 0.3, "max_consecutive_losses": 5}

    def check_weight_health(self) -> Dict[str, List[str]]:
        """检查权重健康状态"""
        alerts = {"warnings": [], "errors": []}

        # 检查权重异常变化
        for source, weight in self.engine.current_weights.items():
            if weight > 1.5 or weight < 0.3:
                alerts["warnings"].append(f"{source} 权重异常: {weight:.3f}")

        # 检查表现评分
        # 这里应该查询性能数据库

        return alerts

    def generate_health_report(self) -> str:
        """生成健康报告"""
        health = self.check_weight_health()

        report = f"""
# 新闻权重健康报告

## 当前权重分布
{json.dumps(self.engine.current_weights, indent=2, ensure_ascii=False)}

## 健康检查结果
- 警告: {len(health["warnings"])}
- 错误: {len(health["errors"])}

## 建议
"""

        if health["warnings"]:
            report += "\n### 警告项\n" + "\n".join(f"- {w}" for w in health["warnings"])

        if health["errors"]:
            report += "\n### 错误项\n" + "\n".join(f"- {e}" for e in health["errors"])

        return report


# 使用示例和测试函数
def demo_adaptive_engine():
    """演示自适应权重引擎"""
    engine = AdaptiveNewsWeightEngine()

    # 模拟性能数据
    np.random.seed(42)
    performance_data = {}

    sources = ["央视", "新华社", "证券时报", "财新", "雪球"]
    for source in sources:
        if source in engine.current_weights:
            predictions = pd.Series(np.random.randn(100) * 0.1)
            actual_returns = predictions + np.random.randn(100) * 0.05
            performance_data[source] = {"predictions": predictions, "actual_returns": actual_returns}

    # 更新权重
    updates = engine.update_weights_bayesian(performance_data)

    print("权重更新结果:")
    for update in updates:
        print(f"  {update.source}: {update.old_weight:.3f} → {update.new_weight:.3f}")

    # 检查训练触发
    news_data = {"央视": 5, "新华社": 3}
    policy_data = {"央行": 2, "财政部": 1}

    trigger = engine.should_trigger_training(news_data, policy_data)
    if trigger:
        print(f"训练触发: {trigger.trigger_type}, 影响分数: {trigger.impact_score}")

    return engine


if __name__ == "__main__":
    engine = demo_adaptive_engine()
    print("\n当前权重:", engine.get_weight_summary())
