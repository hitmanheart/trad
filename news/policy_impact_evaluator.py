"""
政策影响评估模型
量化分析政策事件对股票价格的直接影响和长期效应

核心功能：
1. 政策语义解析：提取政策关键词和影响方向
2. 行业映射：政策到受影响行业的智能映射
3. 影响量化：基于历史数据计算政策影响系数
4. 时间衰减：政策影响的随时间衰减模型
5. 组合效应：多项政策的叠加影响计算
"""

import json

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Set

import jieba
import jieba.posseg as pseg
import numpy as np
import pandas as pd

from loguru import logger

from . import news_audit_trail


@dataclass
class PolicyKeyword:
    """政策关键词"""

    word: str
    category: str  # 'monetary', 'fiscal', 'industry', 'regulation'
    sentiment: float  # -1到1，负向到正向
    weight: float  # 关键词权重
    industry_tags: List[str]  # 相关行业标签


@dataclass
class PolicyEvent:
    """政策事件"""

    title: str
    content: str
    publish_time: datetime
    source: str
    policy_type: str  # 'monetary', 'fiscal', 'industry', 'regulation'
    keywords: List[PolicyKeyword]
    impact_score: float  # 综合影响分数
    affected_industries: Set[str]
    time_decay_factor: float  # 时间衰减因子


@dataclass
class StockImpact:
    """股票影响评估"""

    stock_code: str
    stock_name: str
    industry: str
    policy_impact: float  # 政策直接影响
    sentiment_impact: float  # 情绪影响
    time_decay_impact: float  # 时间衰减后的影响
    confidence: float  # 评估置信度
    factors: Dict[str, float]  # 各因子贡献


class PolicyImpactEvaluator:
    """
    政策影响评估模型

    核心算法：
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

        # 加载配置
        self.policy_keywords = self._load_policy_keywords()
        self.industry_mapping = self._load_industry_mapping()

        # 初始化分词器
        self._init_jieba()

        # 影响系数缓存
        self.impact_coefficients = {}
        self.load_coefficients()

        # 审计追踪

        logger.info("PolicyImpactEvaluator 初始化完成")

    def _init_jieba(self):
        """初始化jieba分词器"""
        # 添加自定义词汇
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

    def _load_policy_keywords(self) -> List[PolicyKeyword]:
        """加载政策关键词"""
        default_keywords = [
            # 货币政策
            PolicyKeyword("降准", "monetary", 0.8, 1.5, ["银行", "房地产", "券商"]),
            PolicyKeyword("降息", "monetary", 0.7, 1.3, ["银行", "房地产", "消费"]),
            PolicyKeyword("加息", "monetary", -0.6, 1.4, ["银行", "房地产", "科技"]),
            PolicyKeyword("量化宽松", "monetary", 0.9, 1.6, ["券商", "房地产", "周期"]),
            # 财政政策
            PolicyKeyword("减税", "fiscal", 0.8, 1.4, ["制造业", "中小企业", "消费"]),
            PolicyKeyword("基建", "fiscal", 0.6, 1.2, ["建筑", "建材", "机械"]),
            PolicyKeyword("消费券", "fiscal", 0.5, 1.0, ["零售", "餐饮", "旅游"]),
            # 产业政策
            PolicyKeyword("新能源", "industry", 0.9, 1.5, ["新能源", "电池", "汽车"]),
            PolicyKeyword("碳中和", "industry", 0.8, 1.4, ["新能源", "环保", "电力"]),
            PolicyKeyword("数字经济", "industry", 0.7, 1.3, ["科技", "通信", "软件"]),
            PolicyKeyword("双减", "industry", -0.8, 1.6, ["教育", "培训"]),
            # 监管政策
            PolicyKeyword("反垄断", "regulation", -0.7, 1.5, ["互联网", "平台"]),
            PolicyKeyword("房地产调控", "regulation", -0.6, 1.4, ["房地产", "银行"]),
            PolicyKeyword("金融监管", "regulation", -0.5, 1.2, ["金融", "券商"]),
        ]

        try:
            if Path(self.config_path).exists():
                with open(self.config_path, encoding="utf-8") as f:
                    data = json.load(f)
                    # 从配置文件加载关键词
                    keywords = []
                    for item in data.get("keywords", []):
                        keywords.append(
                            PolicyKeyword(
                                word=item["word"],
                                category=item["category"],
                                sentiment=item["sentiment"],
                                weight=item["weight"],
                                industry_tags=item["industry_tags"],
                            )
                        )
                    return keywords if keywords else default_keywords
        except Exception as e:
            logger.warning(f"政策关键词加载失败，使用默认配置: {e}")

        return default_keywords

    def _load_industry_mapping(self) -> Dict[str, List[str]]:
        """加载行业映射配置"""
        default_mapping = {
            "银行": ["降准", "降息", "加息", "金融监管", "房地产调控"],
            "房地产": ["降准", "降息", "房地产调控", "货币政策"],
            "券商": ["降准", "量化宽松", "金融监管"],
            "新能源": ["新能源", "碳中和", "环保政策"],
            "科技": ["数字经济", "反垄断", "平台经济"],
            "教育": ["双减", "教育政策"],
            "消费": ["减税", "消费券", "消费升级"],
            "医药": ["医保政策", "集采", "医疗改革"],
            "制造业": ["减税", "产业升级", "供给侧改革"],
        }

        try:
            if Path(self.industry_mapping_path).exists():
                with open(self.industry_mapping_path, encoding="utf-8") as f:
                    return json.load(f)
        except Exception as e:
            logger.warning(f"行业映射加载失败，使用默认配置: {e}")

        return default_mapping

    def parse_policy_content(self, title: str, content: str, publish_time: datetime, source: str) -> PolicyEvent:
        """
        解析政策内容，提取关键词和影响信息

        Args:
            title: 政策标题
            content: 政策内容
            publish_time: 发布时间
            source: 来源

        Returns:
            PolicyEvent: 解析后的政策事件
        """
        full_text = f"{title} {content}"

        # 分词和词性标注
        pseg.cut(full_text)

        # 提取关键词
        found_keywords = []
        for keyword in self.policy_keywords:
            if keyword.word in full_text:
                found_keywords.append(keyword)

        # 确定政策类型
        policy_type = self._determine_policy_type(found_keywords)

        # 计算综合影响分数
        impact_score = self._calculate_impact_score(found_keywords, full_text)

        # 确定受影响行业
        affected_industries = self._get_affected_industries(found_keywords)

        # 计算时间衰减因子
        time_decay_factor = self._calculate_time_decay(publish_time)

        event = PolicyEvent(
            title=title,
            content=content,
            publish_time=publish_time,
            source=source,
            policy_type=policy_type,
            keywords=found_keywords,
            impact_score=impact_score,
            affected_industries=affected_industries,
            time_decay_factor=time_decay_factor,
        )

        # 审计记录
        news_audit_trail.log_policy_evaluation(
            policy_id=f"policy_{title[:20]}_{publish_time.strftime('%Y%m%d')}",
            policy_content=title,
            affected_stocks=[],  # 此时还未关联具体股票
            impact_scores={},
        )

        return event

    def _determine_policy_type(self, keywords: List[PolicyKeyword]) -> str:
        """确定政策类型"""
        if not keywords:
            return "other"

        type_counts = {}
        for keyword in keywords:
            type_counts[keyword.category] = type_counts.get(keyword.category, 0) + 1

        return max(type_counts.items(), key=lambda x: x[1])[0]

    def _calculate_impact_score(self, keywords: List[PolicyKeyword], text: str) -> float:
        """计算综合影响分数"""
        if not keywords:
            return 0.0

        # 关键词权重和情感分数
        weighted_sentiment = sum(k.sentiment * k.weight for k in keywords)
        total_weight = sum(k.weight for k in keywords)

        # 文本长度调整
        length_factor = min(1.0, len(text) / 1000)  # 归一化文本长度

        # 关键词密度
        keyword_density = len(keywords) / max(1, len(text.split()))
        density_factor = min(1.0, keyword_density * 10)

        # 综合计算
        base_score = weighted_sentiment / max(1, total_weight)
        impact_score = base_score * (0.6 + 0.2 * length_factor + 0.2 * density_factor)

        return max(-1.0, min(1.0, impact_score))

    def _get_affected_industries(self, keywords: List[PolicyKeyword]) -> Set[str]:
        """获取受影响的行业"""
        industries = set()

        for keyword in keywords:
            industries.update(keyword.industry_tags)

        return industries

    def _calculate_time_decay(self, publish_time: datetime) -> float:
        """计算时间衰减因子"""
        days_elapsed = (datetime.now() - publish_time).days

        # 指数衰减模型
        decay_rate = 0.1  # 每天衰减10%
        decay_factor = np.exp(-decay_rate * days_elapsed)

        return max(0.01, decay_factor)  # 最小保留1%

    def evaluate_stock_impact(self, policy_event: PolicyEvent, stock_info: Dict[str, str]) -> StockImpact:
        """
        评估政策对具体股票的影响

        Args:
            policy_event: 政策事件
            stock_info: 股票信息 {code, name, industry}

        Returns:
            StockImpact: 股票影响评估
        """
        stock_industry = stock_info.get("industry", "")

        # 政策直接影响
        policy_impact = self._calculate_industry_impact(policy_event, stock_industry)

        # 情绪影响
        sentiment_impact = policy_event.impact_score * 0.3  # 情绪放大系数

        # 时间衰减后的影响
        time_decay_impact = (policy_impact + sentiment_impact) * policy_event.time_decay_factor

        # 计算置信度
        confidence = self._calculate_confidence(policy_event, stock_industry)

        # 各因子贡献
        factors = {
            "policy_direct": policy_impact,
            "sentiment": sentiment_impact,
            "time_decay": policy_event.time_decay_factor,
            "industry_match": 1.0 if stock_industry in policy_event.affected_industries else 0.0,
        }

        impact = StockImpact(
            stock_code=stock_info["code"],
            stock_name=stock_info["name"],
            industry=stock_industry,
            policy_impact=policy_impact,
            sentiment_impact=sentiment_impact,
            time_decay_impact=time_decay_impact,
            confidence=confidence,
            factors=factors,
        )

        # 使用新的新闻政策专用审计模块
        news_audit_trail.log_policy_evaluation(
            policy_id=f"policy_{policy_event.title[:20]}_{policy_event.publish_time.strftime('%Y%m%d')}",
            policy_content=policy_event.title,
            affected_stocks=[stock_info["code"]],
            impact_scores={stock_info["code"]: time_decay_impact},
        )

        return impact

    def _calculate_industry_impact(self, policy_event: PolicyEvent, industry: str) -> float:
        """计算行业特定影响"""
        if industry not in policy_event.affected_industries:
            return 0.0

        # 获取行业影响系数
        coefficient = self.impact_coefficients.get(industry, {}).get(policy_event.policy_type, 0.1)

        # 行业特定影响
        industry_impact = policy_event.impact_score * coefficient

        return industry_impact

    def _calculate_confidence(self, policy_event: PolicyEvent, industry: str) -> float:
        """计算评估置信度"""
        base_confidence = 0.5

        # 关键词匹配度
        keyword_match = len([k for k in policy_event.keywords if industry in k.industry_tags]) / max(
            1, len(policy_event.keywords)
        )

        # 政策类型匹配
        type_match = 1.0 if industry in self.industry_mapping.get(policy_event.policy_type, []) else 0.5

        # 历史数据支持
        historical_support = min(1.0, len(self.impact_coefficients.get(industry, {})) / 10)

        confidence = base_confidence + 0.3 * keyword_match + 0.2 * type_match + 0.3 * historical_support

        return max(0.1, min(1.0, confidence))

    def load_coefficients(self):
        """加载影响系数"""
        coeff_file = self.model_cache_dir / "impact_coefficients.json"

        try:
            if coeff_file.exists():
                with open(coeff_file, encoding="utf-8") as f:
                    self.impact_coefficients = json.load(f)
            else:
                # 使用默认系数
                self.impact_coefficients = self._generate_default_coefficients()
                self.save_coefficients()
        except Exception as e:
            logger.warning(f"影响系数加载失败: {e}")
            self.impact_coefficients = self._generate_default_coefficients()

    def _generate_default_coefficients(self) -> Dict[str, Dict[str, float]]:
        """生成默认影响系数"""
        return {
            "银行": {"monetary": 0.8, "fiscal": 0.3, "regulation": 0.6},
            "房地产": {"monetary": 0.9, "fiscal": 0.4, "regulation": 0.8},
            "券商": {"monetary": 0.7, "fiscal": 0.2, "regulation": 0.5},
            "新能源": {"industry": 0.8, "fiscal": 0.6, "regulation": 0.4},
            "科技": {"industry": 0.7, "regulation": 0.8, "fiscal": 0.3},
            "教育": {"industry": 0.9, "regulation": 0.8, "fiscal": 0.2},
            "消费": {"fiscal": 0.7, "monetary": 0.5, "industry": 0.3},
            "医药": {"regulation": 0.8, "industry": 0.6, "fiscal": 0.4},
        }

    def save_coefficients(self):
        """保存影响系数"""
        coeff_file = self.model_cache_dir / "impact_coefficients.json"
        try:
            with open(coeff_file, "w", encoding="utf-8") as f:
                json.dump(self.impact_coefficients, f, ensure_ascii=False, indent=2)
        except Exception as e:
            logger.error(f"影响系数保存失败: {e}")

    def train_coefficients(self, historical_data: pd.DataFrame):
        """
        基于历史数据训练影响系数

        Args:
            historical_data: DataFrame包含政策事件和股票表现
            需要列: ['date', 'policy_type', 'industry', 'stock_return', 'policy_sentiment']
        """
        try:
            # 按行业和政策类型分组
            grouped = historical_data.groupby(["industry", "policy_type"])

            new_coefficients = {}
            for (industry, policy_type), group in grouped:
                if industry not in new_coefficients:
                    new_coefficients[industry] = {}

                # 计算回归系数
                if len(group) >= 10:  # 最小样本量
                    correlation = group["policy_sentiment"].corr(group["stock_return"])
                    new_coefficients[industry][policy_type] = max(-1, min(1, correlation))
                else:
                    # 样本不足，使用默认值
                    new_coefficients[industry][policy_type] = 0.1

            self.impact_coefficients.update(new_coefficients)
            self.save_coefficients()

            logger.info(f"影响系数训练完成，更新 {len(new_coefficients)} 个行业")

        except Exception as e:
            logger.error(f"影响系数训练失败: {e}")

    def batch_evaluate_stocks(
        self, policy_events: List[PolicyEvent], stocks: List[Dict[str, str]]
    ) -> List[StockImpact]:
        """
        批量评估股票影响

        Args:
            policy_events: 政策事件列表
            stocks: 股票信息列表

        Returns:
            List[StockImpact]: 股票影响评估列表
        """
        impacts = []

        for stock in stocks:
            # 计算组合影响（多项政策的叠加）
            total_impact = 0
            total_confidence = 0

            for event in policy_events:
                impact = self.evaluate_stock_impact(event, stock)
                total_impact += impact.time_decay_impact * impact.confidence
                total_confidence += impact.confidence

            if total_confidence > 0:
                avg_impact = total_impact / total_confidence

                combined_impact = StockImpact(
                    stock_code=stock["code"],
                    stock_name=stock["name"],
                    industry=stock["industry"],
                    policy_impact=avg_impact,
                    sentiment_impact=0,  # 已在total_impact中考虑
                    time_decay_impact=avg_impact,
                    confidence=min(1.0, total_confidence / len(policy_events)),
                    factors={"combined_impact": avg_impact},
                )

                impacts.append(combined_impact)

        return impacts

    def export_model_config(self, filepath: str):
        """导出模型配置"""
        config = {
            "policy_keywords": [
                {
                    "word": kw.word,
                    "category": kw.category,
                    "sentiment": kw.sentiment,
                    "weight": kw.weight,
                    "industry_tags": kw.industry_tags,
                }
                for kw in self.policy_keywords
            ],
            "industry_mapping": self.industry_mapping,
            "impact_coefficients": self.impact_coefficients,
            "last_updated": datetime.now().isoformat(),
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(config, f, ensure_ascii=False, indent=2)

    def get_policy_summary(self, days: int = 7) -> Dict:
        """获取政策摘要"""
        # 这里应该从数据库获取最近的政策事件
        return {"recent_policies": [], "top_impact_industries": [], "sentiment_trend": 0.0, "coverage": 0}


# 使用示例和测试函数
def demo_policy_evaluator():
    """演示政策影响评估"""
    evaluator = PolicyImpactEvaluator()

    # 示例政策事件
    policy_event = evaluator.parse_policy_content(
        title="央行宣布降准0.5个百分点",
        content="中国人民银行决定于2024年1月15日下调金融机构存款准备金率0.5个百分点，预计将释放长期资金约1万亿元。",
        publish_time=datetime.now() - timedelta(days=1),
        source="央行官网",
    )

    print("政策解析结果:")
    print(f"  类型: {policy_event.policy_type}")
    print(f"  影响分数: {policy_event.impact_score}")
    print(f"  影响行业: {policy_event.affected_industries}")
    print(f"  关键词: {[k.word for k in policy_event.keywords]}")

    # 评估股票影响
    stocks = [
        {"code": "000001", "name": "平安银行", "industry": "银行"},
        {"code": "000002", "name": "万科A", "industry": "房地产"},
        {"code": "300750", "name": "宁德时代", "industry": "新能源"},
    ]

    impacts = evaluator.batch_evaluate_stocks([policy_event], stocks)

    print("\n股票影响评估:")
    for impact in impacts:
        print(
            f"  {impact.stock_name}({impact.stock_code}): {impact.time_decay_impact:.3f} (置信度: {impact.confidence:.2f})"
        )

    return evaluator


if __name__ == "__main__":
    evaluator = demo_policy_evaluator()
