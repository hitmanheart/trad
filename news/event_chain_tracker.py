"""
事件链追踪模块
实现政策发布→市场反应→公司响应的完整事件链识别和追踪
"""

import json
import logging
import re

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

from entity_relation_extractor import Entity, EntityRelationExtractor

# 配置日志
logger = logging.getLogger(__name__)


@dataclass
class Event:
    """事件类"""

    id: str
    type: str  # 'policy_release', 'market_reaction', 'company_response', 'sector_impact'
    title: str
    content: str
    timestamp: datetime
    entities: List[str]  # 涉及的实体
    sentiment: float  # -1到1，负面到正面
    impact_score: float  # 0到1，影响强度
    source: str  # 新闻来源
    parent_id: Optional[str] = None  # 父事件ID


@dataclass
class EventChain:
    """事件链类"""

    id: str
    root_event: Event
    events: List[Event]  # 按时间排序的事件序列
    entities: Set[str]  # 涉及的所有实体
    duration: timedelta  # 事件链持续时间
    impact_strength: float  # 整体影响强度

    @property
    def start_time(self) -> datetime:
        return self.events[0].timestamp if self.events else self.root_event.timestamp

    @property
    def end_time(self) -> datetime:
        return self.events[-1].timestamp if self.events else self.root_event.timestamp


class EventChainTracker:
    """事件链追踪器"""

    def __init__(self, extractor: EntityRelationExtractor):
        self.extractor = extractor
        self.event_chains = {}  # chain_id -> EventChain
        self.events = {}  # event_id -> Event
        self.entity_events = defaultdict(list)  # entity -> List[event_id]

        # 事件类型映射
        self.event_patterns = {
            "policy_release": [
                r"央行.*?(降准|降息|加息)",
                r"财政部.*?(减税|降费)",
                r"证监会.*?(新规|调整)",
                r"国务院.*?(印发|发布).*?(政策|意见)",
            ],
            "market_reaction": [
                r"(银行|券商|地产|医药|新能源)板块.*?大涨",
                r"(沪指|深指|创业板)指数.*?上涨",
                r"(资金|主力).*?流入",
                r"(期货|期权).*?涨停",
            ],
            "company_response": [
                r"(公司|企业).*?回应",
                r"(公告|声明).*?(影响|利好|利空)",
                r"(预计|预期).*?受益",
                r"(计划|准备).*?调整",
            ],
            "sector_impact": [
                r"(行业|板块).*?(受益|受损)",
                r"(产业链|供应链).*?影响",
                r"(上下游|相关).*?波及",
                r"(整体|普遍).*?上涨",
            ],
        }

        # 时间窗口配置（分钟）
        self.time_windows = {
            "policy_to_market": 30,  # 政策到市场反应
            "market_to_company": 60,  # 市场到公司响应
            "company_to_sector": 120,  # 公司到行业影响
        }

    def process_news_batch(self, news_list: List[Dict]) -> List[Event]:
        """处理一批新闻，识别事件"""
        events = []

        for news in news_list:
            event = self._identify_event(news)
            if event:
                events.append(event)
                self.events[event.id] = event

                # 建立实体-事件映射
                for entity in event.entities:
                    self.entity_events[entity].append(event.id)

        return events

    def _identify_event(self, news: Dict) -> Optional[Event]:
        """从单条新闻识别事件"""
        title = news.get("title", "")
        content = news.get("content", "")
        timestamp = datetime.fromisoformat(news.get("publish_time", datetime.now().isoformat()))

        # 识别事件类型
        event_type = None
        for etype, patterns in self.event_patterns.items():
            for pattern in patterns:
                if re.search(pattern, title + content):
                    event_type = etype
                    break
            if event_type:
                break

        if not event_type:
            return None

        # 抽取实体
        entities = self.extractor.extract_entities(title + content)
        entity_names = [e.name for e in entities]

        # 计算情感得分
        sentiment = self._calculate_sentiment(title + content)

        # 计算影响得分
        impact_score = self._calculate_impact_score(event_type, entities, title + content)

        event = Event(
            id=f"{timestamp.strftime('%Y%m%d%H%M%S')}_{hash(title) % 10000}",
            type=event_type,
            title=title[:100],
            content=content[:500],
            timestamp=timestamp,
            entities=entity_names,
            sentiment=sentiment,
            impact_score=impact_score,
            source=news.get("source", "unknown"),
        )

        return event

    def build_event_chains(self, events: List[Event]) -> List[EventChain]:
        """构建事件链"""
        chains = []

        # 按时间排序事件
        events_sorted = sorted(events, key=lambda x: x.timestamp)

        # 已处理的事件
        processed = set()

        for event in events_sorted:
            if event.id in processed:
                continue

            # 查找相关事件
            related_events = self._find_related_events(event, events_sorted)

            if len(related_events) > 1:  # 至少包含2个事件才构成链
                chain = self._create_event_chain(event, related_events)
                chains.append(chain)

                # 标记为已处理
                for e in related_events:
                    processed.add(e.id)

        return chains

    def _find_related_events(self, root_event: Event, all_events: List[Event]) -> List[Event]:
        """查找与根事件相关的事件"""
        related = [root_event]

        # 基于实体和时间窗口查找
        for entity in root_event.entities:
            entity_events = self.entity_events.get(entity, [])

            for event_id in entity_events:
                event = self.events.get(event_id)
                if event and event.id != root_event.id:
                    # 检查时间关系
                    time_diff = abs((event.timestamp - root_event.timestamp).total_seconds() / 60)

                    # 根据事件类型确定时间窗口
                    if root_event.type == "policy_release" and event.type == "market_reaction":
                        max_diff = self.time_windows["policy_to_market"]
                    elif root_event.type == "market_reaction" and event.type == "company_response":
                        max_diff = self.time_windows["market_to_company"]
                    elif root_event.type == "company_response" and event.type == "sector_impact":
                        max_diff = self.time_windows["company_to_sector"]
                    else:
                        max_diff = max(self.time_windows.values())

                    if time_diff <= max_diff:
                        # 检查因果关系
                        if self._check_causal_relation(root_event, event):
                            related.append(event)

        # 去重并排序
        unique_events = list({e.id: e for e in related}.values())
        unique_events.sort(key=lambda x: x.timestamp)

        return unique_events

    def _check_causal_relation(self, cause_event: Event, effect_event: Event) -> bool:
        """检查因果关系"""
        # 1. 时间顺序检查
        if effect_event.timestamp <= cause_event.timestamp:
            return False

        # 2. 实体重叠检查
        entity_overlap = set(cause_event.entities) & set(effect_event.entities)
        if not entity_overlap:
            return False

        # 3. 情感一致性检查
        if cause_event.sentiment * effect_event.sentiment < 0:  # 情感相反
            return False

        # 4. 影响强度检查
        if effect_event.impact_score < cause_event.impact_score * 0.3:
            return False

        return True

    def _create_event_chain(self, root_event: Event, events: List[Event]) -> EventChain:
        """创建事件链"""
        chain_id = f"chain_{root_event.id}"

        # 确保根事件在首位
        if events[0] != root_event:
            events = [root_event] + [e for e in events if e != root_event]

        # 计算链属性
        all_entities = set()
        for event in events:
            all_entities.update(event.entities)

        duration = events[-1].timestamp - events[0].timestamp
        impact_strength = sum(e.impact_score for e in events) / len(events)

        chain = EventChain(
            id=chain_id,
            root_event=root_event,
            events=events,
            entities=all_entities,
            duration=duration,
            impact_strength=impact_strength,
        )

        self.event_chains[chain_id] = chain
        return chain

    def _calculate_sentiment(self, text: str) -> float:
        """计算文本情感得分"""
        positive_words = ["利好", "上涨", "大涨", "涨停", "突破", "受益", "增长", "提升", "优化"]
        negative_words = ["利空", "下跌", "大跌", "跌停", "破位", "受损", "减少", "下降", "恶化"]

        positive_count = sum(1 for word in positive_words if word in text)
        negative_count = sum(1 for word in negative_words if word in text)

        total = positive_count + negative_count
        if total == 0:
            return 0.0

        return (positive_count - negative_count) / total

    def _calculate_impact_score(self, event_type: str, entities: List[Entity], text: str) -> float:
        """计算事件影响得分"""
        base_scores = {"policy_release": 0.8, "market_reaction": 0.6, "company_response": 0.7, "sector_impact": 0.5}

        base_score = base_scores.get(event_type, 0.5)

        # 根据实体数量调整
        entity_factor = min(len(entities) / 5, 1.0)

        # 根据文本长度调整
        length_factor = min(len(text) / 200, 1.0)

        return base_score * entity_factor * length_factor

    def get_active_chains(self, time_window: timedelta = timedelta(hours=2)) -> List[EventChain]:
        """获取活跃的事件链"""
        now = datetime.now()
        active_chains = []

        for chain in self.event_chains.values():
            if now - chain.end_time <= time_window:
                active_chains.append(chain)

        return sorted(active_chains, key=lambda x: x.impact_strength, reverse=True)

    def get_chain_by_entity(self, entity_name: str) -> List[EventChain]:
        """获取涉及特定实体的事件链"""
        chains = []

        for chain in self.event_chains.values():
            if entity_name in chain.entities:
                chains.append(chain)

        return sorted(chains, key=lambda x: x.start_time, reverse=True)

    def predict_next_events(self, chain: EventChain) -> List[Dict]:
        """预测事件链的下一步发展"""
        if not chain.events:
            return []

        last_event = chain.events[-1]
        predictions = []

        # 基于历史模式预测
        if last_event.type == "policy_release":
            predictions.append(
                {
                    "type": "market_reaction",
                    "entities": last_event.entities,
                    "expected_time": last_event.timestamp + timedelta(minutes=15),
                    "confidence": 0.7,
                }
            )

        elif last_event.type == "market_reaction":
            predictions.append(
                {
                    "type": "company_response",
                    "entities": last_event.entities,
                    "expected_time": last_event.timestamp + timedelta(minutes=30),
                    "confidence": 0.6,
                }
            )

        elif last_event.type == "company_response":
            predictions.append(
                {
                    "type": "sector_impact",
                    "entities": last_event.entities,
                    "expected_time": last_event.timestamp + timedelta(minutes=60),
                    "confidence": 0.5,
                }
            )

        return predictions

    def export_chains(self, filepath: str):
        """导出事件链数据"""
        data = {"event_chains": [], "events": []}

        for chain in self.event_chains.values():
            chain_data = {
                "id": chain.id,
                "root_event_id": chain.root_event.id,
                "events": [e.id for e in chain.events],
                "entities": list(chain.entities),
                "duration_seconds": chain.duration.total_seconds(),
                "impact_strength": chain.impact_strength,
                "start_time": chain.start_time.isoformat(),
                "end_time": chain.end_time.isoformat(),
            }
            data["event_chains"].append(chain_data)

        for event in self.events.values():
            event_data = {
                "id": event.id,
                "type": event.type,
                "title": event.title,
                "content": event.content,
                "timestamp": event.timestamp.isoformat(),
                "entities": event.entities,
                "sentiment": event.sentiment,
                "impact_score": event.impact_score,
                "source": event.source,
            }
            data["events"].append(event_data)

        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def load_chains(self, filepath: str):
        """加载事件链数据"""
        try:
            with open(filepath, encoding="utf-8") as f:
                data = json.load(f)

            # 加载事件
            for event_data in data["events"]:
                event = Event(
                    id=event_data["id"],
                    type=event_data["type"],
                    title=event_data["title"],
                    content=event_data["content"],
                    timestamp=datetime.fromisoformat(event_data["timestamp"]),
                    entities=event_data["entities"],
                    sentiment=event_data["sentiment"],
                    impact_score=event_data["impact_score"],
                    source=event_data["source"],
                )
                self.events[event.id] = event

                # 建立实体-事件映射
                for entity in event.entities:
                    if event.id not in self.entity_events[entity]:
                        self.entity_events[entity].append(event.id)

            # 加载事件链
            for chain_data in data["event_chains"]:
                events = [self.events[eid] for eid in chain_data["events"] if eid in self.events]
                root_event = self.events.get(chain_data["root_event_id"])

                if root_event and events:
                    chain = EventChain(
                        id=chain_data["id"],
                        root_event=root_event,
                        events=events,
                        entities=set(chain_data["entities"]),
                        duration=timedelta(seconds=chain_data["duration_seconds"]),
                        impact_strength=chain_data["impact_strength"],
                    )
                    self.event_chains[chain.id] = chain

        except FileNotFoundError:
            logger.warning(f"事件链文件 {filepath} 不存在")


# 使用示例
if __name__ == "__main__":
    # 初始化
    extractor = EntityRelationExtractor()
    tracker = EventChainTracker(extractor)

    # 示例新闻数据
    news_data = [
        {
            "title": "央行宣布降准0.5个百分点，释放长期资金约1万亿元",
            "content": "中国人民银行决定于2024年1月15日下调金融机构存款准备金率0.5个百分点，预计将释放长期资金约1万亿元。",
            "publish_time": "2024-01-15T09:00:00",
            "source": "央行官网",
        },
        {
            "title": "银行板块集体大涨，工商银行涨超5%",
            "content": "受降准消息刺激，银行板块今日集体大涨，工商银行、建设银行等龙头股涨幅居前。",
            "publish_time": "2024-01-15T09:30:00",
            "source": "新浪财经",
        },
        {
            "title": "工商银行回应：降准将改善银行盈利能力",
            "content": "工商银行表示，央行降准有助于降低银行资金成本，改善盈利能力，对银行业构成实质性利好。",
            "publish_time": "2024-01-15T10:00:00",
            "source": "工商银行公告",
        },
    ]

    # 处理新闻
    events = tracker.process_news_batch(news_data)

    # 构建事件链
    chains = tracker.build_event_chains(events)

    # 输出结果
    print(f"识别到 {len(events)} 个事件")
    print(f"构建 {len(chains)} 条事件链")

    for chain in chains:
        print(f"\n事件链 {chain.id}:")
        print(f"  持续时间: {chain.duration}")
        print(f"  影响强度: {chain.impact_strength}")
        print(f"  涉及实体: {chain.entities}")

        for event in chain.events:
            print(f"    {event.timestamp} - {event.type}: {event.title}")

    # 保存数据
    tracker.export_chains("trad_data/news/event_chains.json")
