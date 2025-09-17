"""
实体关系抽取模块
实现公司-行业、公司-政策、政策-事件等实体关系的识别和构建
"""

import json
import logging
import pathlib
from dataclasses import dataclass
from datetime import datetime

import networkx as nx

# 配置日志
logger = logging.getLogger(__name__)


@dataclass
class Entity:
    """实体类"""

    name: str
    type: str  # 'company', 'industry', 'policy', 'event', 'sector'
    aliases: list[str] = None

    def __post_init__(self):
        if self.aliases is None:
            self.aliases = []


@dataclass
class Relation:
    """关系类"""

    source: str
    target: str
    relation_type: str  # 'belongs_to', 'affects', 'triggers', 'correlates_with'
    weight: float = 1.0
    timestamp: datetime = None
    evidence: list[str] = None

    def __post_init__(self):
        if self.timestamp is None:
            self.timestamp = datetime.now()
        if self.evidence is None:
            self.evidence = []


class EntityRelationExtractor:
    """实体关系抽取器"""

    def __init__(self, config_path: str = "news/config/news_entity_mapping.json"):
        self.config_path = config_path
        self.entities = {}  # name -> Entity
        self.relations = []  # List[Relation]
        self.graph = nx.DiGraph()  # 关系图

        # 加载配置
        self._load_config()

        # 预定义的行业映射
        self.industry_map = {
            "白酒": ["贵州茅台", "五粮液", "泸州老窖", "洋河股份"],
            "券商": ["中信证券", "华泰证券", "国泰君安", "海通证券"],
            "银行": ["工商银行", "建设银行", "农业银行", "中国银行"],
            "新能源": ["宁德时代", "比亚迪", "隆基绿能", "阳光电源"],
            "医药": ["恒瑞医药", "药明康德", "迈瑞医疗", "爱尔眼科"],
            "科技": ["腾讯控股", "阿里巴巴", "美团", "京东"],
            "房地产": ["万科A", "保利发展", "华润置地", "碧桂园"],
            "消费": ["海天味业", "伊利股份", "中国中免", "格力电器"],
        }

        # 政策关键词
        self.policy_keywords = {
            "货币政策": ["降准", "降息", "加息", "MLF", "LPR", "逆回购"],
            "财政政策": ["减税降费", "专项债", "基建投资", "转移支付"],
            "监管政策": ["反垄断", "数据安全", "金融监管", "房地产调控"],
            "产业政策": ["新能源补贴", "芯片扶持", "医药集采", "教育双减"],
        }

        # 事件类型
        self.event_types = {
            "业绩": ["预增", "预减", "亏损", "分红", "回购"],
            "并购": ["收购", "兼并", "重组", "资产注入"],
            "政策": ["新规", "调整", "发布", "征求意见"],
            "市场": ["涨停", "跌停", "突破", "破位"],
        }

    def _load_config(self):
        """加载实体配置文件"""
        try:
            with open(self.config_path, encoding="utf-8") as f:
                config = json.load(f)
                for entity_data in config.get("entities", []):
                    entity = Entity(**entity_data)
                    self.entities[entity.name] = entity
        except FileNotFoundError:
            logger.warning(f"配置文件 {self.config_path} 不存在，使用默认配置")

    def extract_entities(self, text: str, timestamp: datetime | None = None) -> list[Entity]:
        """从文本中抽取实体"""
        if timestamp is None:
            timestamp = datetime.now()

        entities = []
        text_lower = text.lower()

        # 1. 公司实体识别
        for company, aliases in self._get_company_aliases().items():
            for alias in aliases:
                if alias in text_lower:
                    entities.append(Entity(name=company, type="company", aliases=[alias]))
                    break

        # 2. 行业实体识别
        for industry in self.industry_map:
            if industry in text:
                entities.append(Entity(name=industry, type="industry"))

        # 3. 政策实体识别
        for policy, keywords in self.policy_keywords.items():
            for keyword in keywords:
                if keyword in text:
                    entities.append(Entity(name=policy, type="policy", aliases=[keyword]))
                    break

        # 4. 事件实体识别
        for event_type, keywords in self.event_types.items():
            for keyword in keywords:
                if keyword in text:
                    entities.append(
                        Entity(name=f"{event_type}_{keyword}", type="event", aliases=[keyword])
                    )
                    break

        # 去重
        seen = set()
        unique_entities = []
        for entity in entities:
            if entity.name not in seen:
                seen.add(entity.name)
                unique_entities.append(entity)

        return unique_entities

    def extract_relations(
        self, text: str, entities: list[Entity], timestamp: datetime | None = None
    ) -> list[Relation]:
        """从文本中抽取关系"""
        if timestamp is None:
            timestamp = datetime.now()

        relations = []

        # 1. 公司-行业关系
        companies = [e for e in entities if e.type == "company"]
        industries = [e for e in entities if e.type == "industry"]

        for company in companies:
            for industry in industries:
                if self._check_company_industry_relation(company.name, industry.name):
                    relations.append(
                        Relation(
                            source=company.name,
                            target=industry.name,
                            relation_type="belongs_to",
                            evidence=[text[:100]],
                        )
                    )

        # 2. 政策-行业关系
        policies = [e for e in entities if e.type == "policy"]

        for policy in policies:
            for industry in industries:
                if self._check_policy_industry_relation(policy.name, industry.name, text):
                    relations.append(
                        Relation(
                            source=policy.name,
                            target=industry.name,
                            relation_type="affects",
                            weight=self._calculate_policy_impact(policy.name, industry.name),
                            evidence=[text[:100]],
                        )
                    )

        # 3. 事件-公司关系
        events = [e for e in entities if e.type == "event"]

        for event in events:
            for company in companies:
                if self._check_event_company_relation(event.name, company.name, text):
                    relations.append(
                        Relation(
                            source=event.name,
                            target=company.name,
                            relation_type="affects",
                            weight=self._calculate_event_impact(event.name, company.name),
                            evidence=[text[:100]],
                        )
                    )

        # 4. 公司-公司关系（基于文本中的关联词）
        for i, company1 in enumerate(companies):
            for j, company2 in enumerate(companies):
                if i != j and self._check_company_company_relation(
                    company1.name, company2.name, text
                ):
                    relations.append(
                        Relation(
                            source=company1.name,
                            target=company2.name,
                            relation_type="correlates_with",
                            weight=0.8,
                            evidence=[text[:100]],
                        )
                    )

        return relations

    def build_graph(self, entities: list[Entity], relations: list[Relation]):
        """构建关系图"""
        # 添加节点
        for entity in entities:
            self.graph.add_node(entity.name, type=entity.type, aliases=entity.aliases)

        # 添加边
        for relation in relations:
            self.graph.add_edge(
                relation.source,
                relation.target,
                relation_type=relation.relation_type,
                weight=relation.weight,
                timestamp=relation.timestamp,
                evidence=relation.evidence,
            )

    def find_related_entities(self, entity_name: str, max_depth: int = 2) -> list[str]:
        """查找相关实体"""
        if entity_name not in self.graph:
            return []

        related = []
        for neighbor in nx.single_source_shortest_path_length(self.graph, entity_name, max_depth):
            if neighbor != entity_name:
                related.append(neighbor)

        return related

    def get_entity_impact_chain(self, entity_name: str) -> list[list[str]]:
        """获取实体影响链条"""
        if entity_name not in self.graph:
            return []

        # 查找所有从该实体出发的路径
        paths = []
        for target in self.graph.nodes():
            if target != entity_name and nx.has_path(self.graph, entity_name, target):
                try:
                    path = nx.shortest_path(self.graph, entity_name, target)
                    if len(path) > 1:
                        paths.append(path)
                except nx.NetworkXNoPath:
                    continue

        # 按路径长度排序
        paths.sort(key=len)
        return paths[:10]  # 返回前10条最短路径

    def calculate_entity_centrality(self, entity_name: str) -> dict[str, float]:
        """计算实体中心性"""
        if entity_name not in self.graph:
            return {}

        centrality = {
            "degree_centrality": nx.degree_centrality(self.graph).get(entity_name, 0),
            "betweenness_centrality": nx.betweenness_centrality(self.graph).get(entity_name, 0),
            "closeness_centrality": nx.closeness_centrality(self.graph).get(entity_name, 0),
        }

        return centrality

    def _get_company_aliases(self) -> dict[str, list[str]]:
        """获取公司别名映射"""
        aliases = {
            "贵州茅台": ["贵州茅台", "茅台", "600519"],
            "五粮液": ["五粮液", "000858"],
            "泸州老窖": ["泸州老窖", "1573", "000568"],
            "宁德时代": ["宁德时代", "CATL", "300750"],
            "比亚迪": ["比亚迪", "BYD", "002594"],
            "恒瑞医药": ["恒瑞医药", "600276"],
            "药明康德": ["药明康德", "603259"],
            "中信证券": ["中信证券", "600030"],
            "华泰证券": ["华泰证券", "601688"],
            "工商银行": ["工商银行", "ICBC", "601398"],
        }
        return aliases

    def _check_company_industry_relation(self, company: str, industry: str) -> bool:
        """检查公司是否属于某个行业"""
        return company in self.industry_map.get(industry, [])

    def _check_policy_industry_relation(self, policy: str, industry: str, text: str) -> bool:
        """检查政策是否影响某个行业"""
        policy_industry_map = {
            "货币政策": ["银行", "券商", "房地产"],
            "财政政策": ["基建", "房地产", "消费"],
            "新能源补贴": ["新能源"],
            "医药集采": ["医药"],
            "教育双减": ["教育"],
        }

        affected_industries = policy_industry_map.get(policy, [])
        return industry in affected_industries

    def _check_event_company_relation(self, event: str, company: str, text: str) -> bool:
        """检查事件是否影响某个公司"""
        # 简单实现：如果公司名和事件关键词同时出现
        company_lower = company.lower()
        event_parts = event.split("_")
        if len(event_parts) >= 2:
            event_keyword = event_parts[1]
            return company_lower in text.lower() and event_keyword in text
        return False

    def _check_company_company_relation(self, company1: str, company2: str, text: str) -> bool:
        """检查公司间的关系"""
        # 检查文本中是否包含表示关联的词汇
        correlation_keywords = [
            "跟涨",
            "跟跌",
            "联动",
            "同涨",
            "同跌",
            "一起",
            "共同",
            "同时",
            "也",
        ]

        # 检查公司是否在文本中（包括别名）
        company_aliases = self._get_company_aliases()

        company1_in_text = False
        company2_in_text = False

        # 检查company1及其别名
        if company1 in company_aliases:
            for alias in company_aliases[company1]:
                if alias in text:
                    company1_in_text = True
                    break
        else:
            company1_in_text = company1 in text

        # 检查company2及其别名
        if company2 in company_aliases:
            for alias in company_aliases[company2]:
                if alias in text:
                    company2_in_text = True
                    break
        else:
            company2_in_text = company2 in text

        # 确保两个公司都在文本中
        if not company1_in_text or not company2_in_text:
            return False

        # 检查是否有关联词汇
        for keyword in correlation_keywords:
            if keyword in text:
                return True

        return False

    def _calculate_policy_impact(self, policy: str, industry: str) -> float:
        """计算政策影响权重"""
        base_weights = {"货币政策": 0.8, "财政政策": 0.7, "监管政策": 0.9, "产业政策": 0.6}
        return base_weights.get(policy, 0.5)

    def _calculate_event_impact(self, event: str, company: str) -> float:
        """计算事件影响权重"""
        base_weights = {"业绩预增": 0.9, "业绩预减": -0.8, "并购收购": 0.7, "政策新规": 0.6}

        event_type = event.split("_")[0]
        return base_weights.get(event_type, 0.5)

    def save_graph(self, filepath: str):
        """保存关系图"""
        pathlib.Path(filepath).parent.mkdir(parents=True, exist_ok=True)
        data = {
            "nodes": [
                {
                    "name": node,
                    "type": self.graph.nodes[node]["type"],
                    "aliases": self.graph.nodes[node]["aliases"],
                }
                for node in self.graph.nodes()
            ],
            "edges": [
                {
                    "source": u,
                    "target": v,
                    "relation_type": self.graph.edges[u, v]["relation_type"],
                    "weight": self.graph.edges[u, v]["weight"],
                    "timestamp": self.graph.edges[u, v]["timestamp"].isoformat(),
                    "evidence": self.graph.edges[u, v]["evidence"],
                }
                for u, v in self.graph.edges()
            ],
        }

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_graph(self, filepath: str):
        """加载关系图"""
        try:
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            self.graph = nx.DiGraph()

            # 添加节点
            for node_data in data["nodes"]:
                self.graph.add_node(
                    node_data["name"], type=node_data["type"], aliases=node_data["aliases"]
                )

            # 添加边
            for edge_data in data["edges"]:
                self.graph.add_edge(
                    edge_data["source"],
                    edge_data["target"],
                    relation_type=edge_data["relation_type"],
                    weight=edge_data["weight"],
                    timestamp=datetime.fromisoformat(edge_data["timestamp"]),
                    evidence=edge_data["evidence"],
                )

        except FileNotFoundError:
            logger.warning(f"图文件 {filepath} 不存在，创建空图")


# 使用示例
if __name__ == "__main__":
    extractor = EntityRelationExtractor()

    # 示例文本
    text = "央行宣布降准0.5个百分点，预计将利好银行板块。工商银行、建设银行等银行股有望受益。"

    # 抽取实体
    entities = extractor.extract_entities(text)
    print("识别到的实体:")
    for entity in entities:
        print(f"- {entity.name} ({entity.type})")

    # 抽取关系
    relations = extractor.extract_relations(text, entities)
    print("\n识别到的关系:")
    for relation in relations:
        print(f"- {relation.source} → {relation.target} ({relation.relation_type})")

    # 构建图
    extractor.build_graph(entities, relations)

    # 查找相关实体
    related = extractor.find_related_entities("央行")
    print(f"\n与央行相关的实体: {related}")

    # 保存图
    extractor.save_graph("trad_data/news/entity_graph.json")
