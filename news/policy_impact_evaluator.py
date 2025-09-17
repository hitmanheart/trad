"""
政策影响评估模型
量化分析政策事件对股票价格的直接影响和长期效应

核心功能:
1. 政策语义解析：提取政策关键词和影响方向
2. 行业映射：政策到受影响行业的智能映射
3. 影响量化：基于历史数据计算政策影响系数
4. 时间衰减：政策影响的随时间衰减模型
5. 组合效应：多项政策的叠加影响计算
"""

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

import jieba
import numpy as np
from loguru import logger

# 假设 news_audit_trail 在上层目录
from . import news_audit_trail


@dataclass
class PolicyKeyword:
    """政策关键词"""

    word: str
    category: str
    sentiment: float
    weight: float
    related_industries: list[str]


@dataclass
class PolicyEvent:
    """政策事件"""

    event_id: str
    title: str
    publish_time: datetime
    source: str
    keywords: list[PolicyKeyword] = field(default_factory=list)
    related_industries: set[str] = field(default_factory=set)
    composite_score: float = 0.0
    content: str = ""


@dataclass
class StockImpact:
    """股票影响评估"""

    stock_code: str
    stock_name: str
    industry: str
    initial_impact: float
    time_decay_impact: float
    confidence: float


class PolicyImpactEvaluator:
    """
    政策影响评估模型

    核心算法:
    1. 政策语义解析：NLP提取政策关键词和情感
    2. 行业映射：基于关键词-行业关联矩阵
    3. 影响量化：历史回归分析得到影响系数
    4. 时间衰减：指数衰减模型
    5. 组合效应：向量叠加计算
    """

    def __init__(
        self,
        config_path: str = "news/config/policy_keywords.json",
        industry_mapping_path: str = "news/config/industry_policy_mapping.json",
        model_cache_dir: str = "models/policy_impact",
    ):
        """
        初始化政策影响评估模型

        Args:
            config_path: 政策关键词配置文件
            industry_mapping_path: 行业映射配置文件
            model_cache_dir: 模型缓存目录
        """
        self.config_path = config_path
        self.industry_mapping_path = industry_mapping_path
        self.model_cache_dir = Path(model_cache_dir)
        self.model_cache_dir.mkdir(parents=True, exist_ok=True)

        self._init_jieba()
        self.policy_keywords = self._load_policy_keywords()
        self.industry_mapping = self._load_industry_mapping()

        self.impact_coefficients: dict[str, float] = {}
        self.load_coefficients()

        logger.info("PolicyImpactEvaluator 初始化完成")

    def _init_jieba(self):
        """初始化jieba分词器"""
        custom_words = [
            "货币政策",
            "财政政策",
            "产业政策",
            "监管政策",
            "降准",
            "降息",
            "加息",
            "加息周期",
            "量化宽松",
            "供给侧改革",
            "碳中和",
            "新能源",
            "数字经济",
            "房地产调控",
            "双减政策",
            "反垄断",
            "平台经济",
        ]
        for word in custom_words:
            jieba.add_word(word)

    def _load_policy_keywords(self) -> list[PolicyKeyword]:
        """加载政策关键词"""
        default_keywords = [
            PolicyKeyword("降息", "monetary", 0.7, 1.3, ["银行", "房地产", "消费"]),
            PolicyKeyword("加息", "monetary", -0.6, 1.4, ["银行", "房地产", "科技"]),
            PolicyKeyword("减税", "fiscal", 0.8, 1.4, ["制造业", "中小企业", "消费"]),
            PolicyKeyword("新能源", "industry", 0.9, 1.5, ["新能源", "电池", "汽车"]),
            PolicyKeyword("反垄断", "regulation", -0.7, 1.5, ["互联网", "平台"]),
        ]
        try:
            if Path(self.config_path).exists():
                with open(self.config_path, encoding="utf-8") as f:
                    keywords_data = json.load(f)
                    return [PolicyKeyword(**item) for item in keywords_data]
            return default_keywords
        except Exception as e:
            logger.warning(f"政策关键词加载失败，使用默认配置: {e}")
            return default_keywords

    def _load_industry_mapping(self) -> dict[str, list[str]]:
        """加载行业映射配置"""
        default_mapping = {
            "房地产": ["降准", "降息", "房地产调控", "货币政策"],
            "券商": ["降准", "量化宽松", "金融监管"],
            "新能源": ["新能源", "碳中和", "环保政策"],
        }
        try:
            if Path(self.industry_mapping_path).exists():
                with open(self.industry_mapping_path, encoding="utf-8") as f:
                    return json.load(f)
            return default_mapping
        except Exception as e:
            logger.warning(f"行业映射加载失败，使用默认配置: {e}")
            return default_mapping

    def parse_policy_content(
        self, title: str, content: str, publish_time: datetime, source: str
    ) -> PolicyEvent:
        """解析政策内容，提取关键词和影响信息"""
        event_id = f"{source}_{publish_time.strftime('%Y%m%d%H%M%S')}"
        full_text = title + " " + content

        event = PolicyEvent(
            event_id=event_id,
            title=title,
            publish_time=publish_time,
            source=source,
            content=content,
        )

        words = set(jieba.cut(full_text))
        for keyword in self.policy_keywords:
            if keyword.word in words:
                event.keywords.append(keyword)
                event.related_industries.update(keyword.related_industries)
                event.composite_score += keyword.sentiment * keyword.weight

        # 审计记录
        news_audit_trail.log_policy_evaluation(
            event_id=event_id,
            stage="parse",
            details={
                "title": title,
                "found_keywords": [k.word for k in event.keywords],
                "composite_score": event.composite_score,
            },
        )

        return event

    def evaluate_impact_on_stock(
        self, event: PolicyEvent, stock_list: list[dict[str, str]]
    ) -> list[StockImpact]:
        """评估政策事件对一组股票的影响"""
        impacts = []
        for stock in stock_list:
            stock_code, stock_name, industry = stock["code"], stock["name"], stock["industry"]

            if industry in event.related_industries:
                # 基础影响分
                base_impact = event.composite_score

                # 行业特定影响系数
                industry_coeff = self.get_impact_coefficient(industry)
                initial_impact = base_impact * industry_coeff

                # 时间衰减
                time_decay_impact = self.apply_time_decay(initial_impact, event.publish_time)

                # 置信度
                confidence = self.calculate_confidence(event)

                impact = StockImpact(
                    stock_code=stock_code,
                    stock_name=stock_name,
                    industry=industry,
                    initial_impact=initial_impact,
                    time_decay_impact=time_decay_impact,
                    confidence=confidence,
                )
                impacts.append(impact)

                news_audit_trail.log_policy_evaluation(
                    event_id=event.event_id,
                    stage="evaluate_stock",
                    details={
                        "stock_code": stock_code,
                        "industry": industry,
                        "initial_impact": initial_impact,
                        "time_decay_impact": time_decay_impact,
                        "confidence": confidence,
                    },
                )

        return impacts

    def get_impact_coefficient(self, industry: str) -> float:
        """获取行业影响系数（可从缓存或模型获取）"""
        return self.impact_coefficients.get(industry, 1.0)

    def apply_time_decay(
        self, impact: float, publish_time: datetime, decay_rate: float = 0.05
    ) -> float:
        """应用时间衰减效应"""
        days_passed = (datetime.now() - publish_time).days
        decay_factor = np.exp(-decay_rate * days_passed)
        return impact * decay_factor

    def calculate_confidence(self, event: PolicyEvent) -> float:
        """计算评估结果的置信度"""
        # 基于关键词数量、权重、来源可靠性等
        confidence = 0.5
        if event.keywords:
            confidence += len(event.keywords) * 0.05
            confidence += sum(k.weight for k in event.keywords) / len(event.keywords) * 0.1

        # 来源可靠性
        source_reliability = {"新华社": 0.2, "财联社": 0.15, "中国政府网": 0.25}
        confidence += source_reliability.get(event.source, 0.0)

        return min(confidence, 1.0)

    def save_coefficients(self):
        """保存影响系数到文件"""
        path = self.model_cache_dir / "impact_coefficients.json"
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.impact_coefficients, f, ensure_ascii=False, indent=4)
            logger.info(f"影响系数已保存到 {path}")
        except Exception as e:
            logger.error(f"保存影响系数失败: {e}")

    def load_coefficients(self):
        """从文件加载影响系数"""
        path = self.model_cache_dir / "impact_coefficients.json"
        if path.exists():
            try:
                with open(path, encoding="utf-8") as f:
                    self.impact_coefficients = json.load(f)
                logger.info(f"从 {path} 加载了影响系数")
            except Exception as e:
                logger.error(f"加载影响系数失败: {e}")


# 示例用法
def main():
    """示例和测试"""
    evaluator = PolicyImpactEvaluator()

    # 模拟政策新闻
    policy_title = "央行宣布降准0.5个百分点"
    policy_content = (
        "为支持实体经济发展，促进综合融资成本稳中有降，"
        "中国人民银行决定于2023年12月15日下调金融机构存款准备金率0.5个百分点。"
    )
    publish_time = datetime.now() - timedelta(days=1)
    source = "新华社"

    # 1. 解析政策
    policy_event = evaluator.parse_policy_content(
        policy_title, policy_content, publish_time, source
    )
    print(f"解析政策事件: {policy_event.title}")
    print(f"综合评分: {policy_event.composite_score:.2f}")
    print(f"关联行业: {policy_event.related_industries}")

    # 2. 评估对股票的影响
    stock_list = [
        {"code": "601398", "name": "工商银行", "industry": "银行"},
        {"code": "000002", "name": "万科A", "industry": "房地产"},
        {"code": "600519", "name": "贵州茅台", "industry": "消费"},
        {"code": "300750", "name": "宁德时代", "industry": "新能源"},
    ]

    impacts = evaluator.evaluate_impact_on_stock(policy_event, stock_list)

    print("\n股票影响评估:")
    for impact in impacts:
        print(
            f"  {impact.stock_name}({impact.stock_code}): {impact.time_decay_impact:.3f} "
            f"(置信度: {impact.confidence:.2f})"
        )


if __name__ == "__main__":
    main()
