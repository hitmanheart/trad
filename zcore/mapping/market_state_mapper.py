"""市场状态映射器

统一处理市场状态相关的映射逻辑
替代原有的MarketStateMapper等实现
"""

import logging
from collections.abc import Mapping
from datetime import datetime, time

from .config_manager import JsonDict, MappingConfigManager
from .exceptions import MappingError, MappingNotFoundError

logger = logging.getLogger(__name__)

MarketStateInput = str | int | Mapping[str, object]


def _json_dict(value: object, *, config_name: str) -> JsonDict:
    if not isinstance(value, Mapping):
        raise MappingError(f"市场状态配置 '{config_name}' 必须是字典")
    return {str(key): item for key, item in value.items()}


def _string_mapping(value: object, *, config_name: str) -> dict[str, str]:
    if not isinstance(value, Mapping):
        raise MappingError(f"市场状态配置 '{config_name}' 必须是字符串映射字典")
    return {str(key): str(item) for key, item in value.items()}


class MarketStateMapper:
    """市场状态映射器"""

    def __init__(self, config_manager: MappingConfigManager | None = None) -> None:
        """初始化市场状态映射器

        Args:
            config_manager: 配置管理器实例, 如果为None则创建新实例

        """
        self.config_manager = config_manager or MappingConfigManager()
        self._market_config = self.config_manager.get_config("market_state")
        logger.info("市场状态映射器初始化完成")

    def _market_info(self, market: str) -> JsonDict:
        if market not in self._market_config:
            raise MappingNotFoundError(f"不支持的市场类型: {market}")
        return _json_dict(self._market_config[market], config_name=f"market_state.{market}")

    def map_market_state(self, raw_state: MarketStateInput, market: str = "A股") -> str:
        """映射市场状态到标准格式

        Args:
            raw_state: 原始市场状态（可能是字符串、数字或字典）
            market: 市场类型（A股/港股/美股等）

        Returns:
            标准化的市场状态字符串

        Raises:
            MappingNotFoundError: 找不到对应的映射
            MappingError: 映射过程中的错误

        """
        try:
            # 获取市场配置
            market_info = self._market_info(market)
            market_mapping = _string_mapping(
                market_info["state_mapping"],
                config_name=f"market_state.{market}.state_mapping",
            )

            # 处理不同类型的输入
            if isinstance(raw_state, Mapping):
                # 从字典中提取状态信息
                state_key = self._extract_state_from_dict(raw_state)
            else:
                state_key = str(raw_state).strip()

            # 查找映射
            if state_key in market_mapping:
                mapped_state = market_mapping[state_key]
                logger.debug("市场状态映射: %s -> %s (市场: %s)", state_key, mapped_state, market)
                return mapped_state

            # 尝试模糊匹配
            fuzzy_match = self._fuzzy_match_state(state_key, market_mapping)
            if fuzzy_match:
                logger.warning(
                    "使用模糊匹配映射市场状态: %s -> %s (市场: %s)",
                    state_key,
                    fuzzy_match,
                    market,
                )
                return fuzzy_match

            # 找不到映射, 返回默认状态
            default_state = str(market_info.get("default_state", "未知"))
            logger.warning(
                "未找到市场状态映射: %s, 使用默认状态: %s (市场: %s)",
                state_key,
                default_state,
                market,
            )
            return default_state

        except (MappingNotFoundError, KeyError, AttributeError, TypeError, ValueError) as e:
            logger.error("映射市场状态失败: %s", e)
            raise MappingError(f"映射市场状态失败: {e}", source=market) from e

    def _extract_state_from_dict(self, state_dict: Mapping[str, object]) -> str:
        """从字典中提取状态信息

        Args:
            state_dict: 包含状态信息的字典

        Returns:
            提取的状态字符串

        """
        # 常见的状态字段名
        state_fields = [
            "state",
            "status",
            "market_state",
            "trading_state",
            "session_state",
            "phase",
            "trading_phase",
        ]

        for field in state_fields:
            if field in state_dict:
                return str(state_dict[field]).strip()

        # 如果没有找到标准字段, 尝试使用第一个值
        if state_dict:
            first_value = next(iter(state_dict.values()))
            return str(first_value).strip()

        return "未知"

    def _fuzzy_match_state(self, state_key: str, mapping: dict[str, str]) -> str | None:
        """模糊匹配市场状态

        Args:
            state_key: 待匹配的状态键
            mapping: 映射字典

        Returns:
            匹配到的状态, 如果没有匹配则返回None

        """
        state_key_lower = state_key.lower()

        # 尝试包含匹配
        for key, value in mapping.items():
            if state_key_lower in key.lower() or key.lower() in state_key_lower:
                return value

        # 尝试关键词匹配
        keywords_mapping = {
            "开盘": ["open", "opening", "start"],
            "收盘": ["close", "closing", "end"],
            "交易": ["trading", "trade", "active"],
            "暂停": ["pause", "suspend", "halt"],
            "休市": ["closed", "holiday", "break"],
        }

        for standard_state, keywords in keywords_mapping.items():
            if any(keyword in state_key_lower for keyword in keywords):
                # 在映射中查找对应的标准状态
                for key, value in mapping.items():
                    if standard_state in value:
                        logger.debug("Found mapping for key %s: %s", key, value)
                        return value

        return None

    def map_trading_session(self, current_time: datetime | time | str, market: str = "A股") -> str:
        """根据时间映射交易时段

        Args:
            current_time: 当前时间
            market: 市场类型

        Returns:
            交易时段字符串

        """
        try:
            # 获取市场交易时间配置
            market_info = self._market_info(market)
            trading_hours = _json_dict(
                market_info["trading_hours"],
                config_name=f"market_state.{market}.trading_hours",
            )

            # 标准化时间格式
            if isinstance(current_time, str):
                current_time = datetime.strptime(current_time, "%H:%M:%S").time()
            elif isinstance(current_time, datetime):
                current_time = current_time.time()

            # 判断交易时段
            for session_name, time_range in trading_hours.items():
                time_range_dict = _json_dict(
                    time_range,
                    config_name=f"market_state.{market}.trading_hours.{session_name}",
                )
                start_time = datetime.strptime(str(time_range_dict["start"]), "%H:%M:%S").time()
                end_time = datetime.strptime(str(time_range_dict["end"]), "%H:%M:%S").time()

                if start_time <= current_time <= end_time:
                    logger.debug(
                        "时间 %s 映射到交易时段: %s (市场: %s)",
                        current_time,
                        session_name,
                        market,
                    )
                    return session_name

            # 不在任何交易时段内, 返回CLOSED
            return "CLOSED"

        except (MappingNotFoundError, KeyError, TypeError, ValueError) as e:
            logger.error("映射交易时段失败: %s", e)
            return "未知时段"

    def is_trading_time(self, current_time: datetime | time | str, market: str = "A股") -> bool:
        """判断是否为交易时间

        Args:
            current_time: 当前时间
            market: 市场类型

        Returns:
            是否为交易时间

        """
        session = self.map_trading_session(current_time, market)
        return session not in ["非交易时间", "未知时段"]

    def get_market_info(self, market: str) -> JsonDict:
        """获取市场信息

        Args:
            market: 市场类型

        Returns:
            市场信息字典

        """
        return self._market_info(market).copy()

    def get_supported_markets(self) -> list[str]:
        """获取支持的市场列表

        Returns:
            支持的市场列表

        """
        return list(self._market_config.keys())

    def validate_market_state(self, state: str, market: str = "A股") -> bool:
        """验证市场状态是否有效

        Args:
            state: 市场状态
            market: 市场类型

        Returns:
            状态是否有效

        """
        if market not in self._market_config:
            return False

        market_info = self._market_info(market)
        valid_states = set(
            _string_mapping(
                market_info["state_mapping"],
                config_name=f"market_state.{market}.state_mapping",
            ).values()
        )
        return state in valid_states

    def get_state_transitions(self, market: str = "A股") -> dict[str, list[str]]:
        """获取状态转换规则

        Args:
            market: 市场类型

        Returns:
            状态转换规则字典

        """
        market_info = self._market_info(market)
        transitions_raw = market_info.get("state_transitions", {})
        if not isinstance(transitions_raw, Mapping):
            return {}

        transitions: dict[str, list[str]] = {}
        for state, targets in transitions_raw.items():
            if isinstance(targets, list):
                transitions[str(state)] = [str(target) for target in targets]
        return transitions

    def can_transition(self, from_state: str, to_state: str, market: str = "A股") -> bool:
        """检查状态转换是否允许

        Args:
            from_state: 状态
            to_state: 目标状态
            market: 市场类型

        Returns:
            是否允许转换

        """
        try:
            transitions = self.get_state_transitions(market)

            if from_state not in transitions:
                # 如果没有定义转换规则, 默认允许
                return True

            return to_state in transitions[from_state]

        except (MappingNotFoundError, KeyError, TypeError, ValueError) as e:
            logger.warning("检查状态转换失败: %s", e)
            return True  # 默认允许转换
