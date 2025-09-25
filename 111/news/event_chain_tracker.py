"""
事件链追踪模块
实现政策发布→市场反应→公司响应的完整事件链识别和追踪
"""

import re

from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Set

from .entity_relation_extractor import Entity, EntityRelationExtractor


@dataclass
class Event:
    """事件类"""

    id: str
    type: str  # 事件类型：policy_release, market_reaction, company_response, sector_impact
    title: str
    content: str
    timestamp: datetime
    entities: Set[str]  # 涉及的实体
    sentiment: float  # 情感得分：-1.0 到 1.0
    impact_score: float  # 影响力得分：0.0 到 1.0
    parent_id: Optional[str] = None  # 父事件ID


@dataclass
class EventChain:
    """事件链类"""

    id: str
    root_event: Event
    events: List[Event]
    entities: Set[str]  # 涉及的所有实体
    impact_strength: float  # 事件链整体影响力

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
        self.events: Dict[str, Event] = {}  # event_id -> Event
        self.entity_events = defaultdict(list)  # entity -> List[event_id]
        self.event_chains: Dict[str, EventChain] = {}  # chain_id -> EventChain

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
        event_type = None

        # 识别事件类型
        for type_name, patterns in self.event_patterns.items():
            for pattern in patterns:
                if re.search(pattern, title + content):
                    event_type = type_name
                    break
            if event_type:
                break

        if not event_type:
            return None

        # 抽取实体
        entities = self.extractor.extract_entities(title + content)
        entity_names = {e.name for e in entities}

        # 计算情感得分
        sentiment = self._calculate_sentiment(title + content)

        # 计算影响得分
        impact_score = self._calculate_impact_score(event_type, entities, title + content)

        return Event(
            id=f"event_{hash(title + content)}",
            type=event_type,
            title=title,
            content=content,
            timestamp=datetime.fromisoformat(news.get("timestamp")),
            entities=entity_names,
            sentiment=sentiment,
            impact_score=impact_score,
        )

    def build_event_chains(self, events: List[Event]) -> List[EventChain]:
        """构建事件链"""
        chains = []
        processed = set()

        for event in events:
            if event.id in processed:
                continue

            if event.type == "policy_release":
                related_events = self._find_related_events(event, events)
                chain = self._create_event_chain(event, related_events)
                chains.append(chain)

                # 标记为已处理
                processed.add(event.id)
                for e in related_events:
                    processed.add(e.id)

        return chains

    def _find_related_events(self, root_event: Event, all_events: List[Event]) -> List[Event]:
        """查找与根事件相关的事件"""
        related_events = []
        max_diff = max(self.time_windows.values())

        # 基于实体和时间窗口查找
        for entity in root_event.entities:
            entity_events = self.entity_events[entity]
            for event_id in entity_events:
                event = self.events[event_id]
                if event.id != root_event.id:
                    # 检查时间关系
                    time_diff = (event.timestamp - root_event.timestamp).total_seconds() / 60
                    if time_diff <= max_diff and self._check_causal_relation(root_event, event):
                        related_events.append(event)

        # 去重并排序
        unique_events = list(set(related_events))
        return sorted(unique_events, key=lambda x: x.timestamp)

    def _check_causal_relation(self, cause_event: Event, effect_event: Event) -> bool:
        """检查因果关系"""
        # 1. 时间顺序检查
        if effect_event.timestamp <= cause_event.timestamp:
            return False

        # 2. 实体重叠检查
        if not (cause_event.entities & effect_event.entities):
            return False

        # 3. 情感一致性检查
        if cause_event.sentiment * effect_event.sentiment < 0:  # 情感相反
            return False

        # 4. 影响强度检查
        return not effect_event.impact_score < cause_event.impact_score * 0.3

    def _create_event_chain(self, root_event: Event, events: List[Event]) -> EventChain:
        """创建事件链"""
        # 确保根事件在首位
        if events and events[0] != root_event:
            events.insert(0, root_event)
        elif not events:
            events = [root_event]

        # 计算事件链影响力
        impact_strength = sum(e.impact_score for e in events) / len(events)

        # 收集所有实体
        all_entities = set()
        for event in events:
            all_entities.update(event.entities)

        chain_id = f"chain_{hash(root_event.id)}"
        chain = EventChain(
            id=chain_id,
            root_event=root_event,
            events=events,
            entities=all_entities,
            impact_strength=impact_strength,
        )

        self.event_chains[chain_id] = chain
        return chain

    def _calculate_sentiment(self, text: str) -> float:
        """计算文本情感得分"""
        # 简单实现，实际项目中应使用更复杂的情感分析
        positive_words = {"利好", "上涨", "增长", "提升", "支持", "优化"}
        negative_words = {"利空", "下跌", "减少", "下降", "限制", "收紧"}

        words = set(re.findall(r"\w+", text))
        positive_count = len(words & positive_words)
        negative_count = len(words & negative_words)
        total = positive_count + negative_count

        if total == 0:
            return 0.0

        return (positive_count - negative_count) / total

    def _calculate_impact_score(self, event_type: str, entities: List[Entity], text: str) -> float:
        """计算事件影响得分"""
        # 基础分数
        base_scores = {
            "policy_release": 0.8,
            "market_reaction": 0.6,
            "company_response": 0.4,
            "sector_impact": 0.5,
        }
        base_score = base_scores.get(event_type, 0.3)

        # 实体因子
        entity_factor = min(1.0, len(entities) / 5)

        # 文本长度因子
        length_factor = min(1.0, len(text) / 500)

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

        # 根据最后一个事件类型预测下一步
        next_types = {
            "policy_release": ["market_reaction"],
            "market_reaction": ["company_response", "sector_impact"],
            "company_response": ["sector_impact"],
            "sector_impact": ["market_reaction"],
        }

        for next_type in next_types.get(last_event.type, []):
            predictions.append(
                {
                    "type": next_type,
                    "probability": 0.7,  # 简单固定概率，实际应基于历史数据计算
                    "expected_time": last_event.timestamp
                    + timedelta(minutes=self.time_windows.get(f"{last_event.type}_to_{next_type}", 30)),
                }
            )

        return predictions
