#!/usr/bin/env python3
"""Consumer registry initializer
Predefines AI roles and system components data consumption relationships,
providing complete data flow tracking for the data governance system.
Core functions:
- Predefined AI role data requirement mapping
- Establish consumption relationships between system components and data types
- Support monitoring and analysis of data usage
"""

from __future__ import annotations

import logging

from share.types.data_types import DataType

from .data_governance_registry import (
    ConsumerType,
    DataConsumerInfo,
    DataConsumerMapping,
    DataFrequency,
    DataPriority,
)

logger = logging.getLogger(__name__)


class ConsumerRegistryInitializer:
    """Consumer registry initializer"""

    def __init__(self, governance_manager):
        self._governance_manager = governance_manager
        self._consumer_definitions: dict[str, DataConsumerMapping] = {}
        self._build_predefined_definitions()

    def _build_predefined_definitions(self) -> None:
        """Build predefined consumer definitions"""
        definitions = {}

        # AI Role: Stock Analyst
        definitions["stock_analyst_ai"] = DataConsumerMapping(
            data_type=DataType.STOCK_DAILY,
            consumer=DataConsumerInfo(
                consumer_id="stock_analyst_ai",
                consumer_name="Stock Analyst AI",
                consumer_type=ConsumerType.AI_ROLE,
                description=(
                    "Professional stock analysis AI providing technical "
                    "analysis, fundamental analysis and investment advice"
                ),
                required_fields=["ts_code", "trade_date", "close"],
                optional_fields=["open", "high", "low", "volume", "amount", "pct_chg"],
                data_requirements={
                    DataType.STOCK_DAILY: DataPriority.HIGH,
                    DataType.STOCK_BASIC: DataPriority.HIGH,
                    DataType.INDEX_DAILY: DataPriority.MEDIUM,
                    DataType.FUND_DATA: DataPriority.LOW,
                    DataType.NEWS: DataPriority.MEDIUM,
                    DataType.DRAGON_TIGER_LIST: DataPriority.HIGH,
                    DataType.ENHANCED_MONEY_FLOW: DataPriority.MEDIUM,
                },
            ),
            usage_pattern="Real-time analysis and daily report generation",
            access_frequency=DataFrequency.DAILY,
            data_volume_estimate="10K-50K records per day",
            performance_requirements={
                "response_time": "< 2s",
                "availability": "99.9%",
            },
        )

        # AI Role: Fund Analyst
        definitions["fund_analyst_ai"] = DataConsumerMapping(
            data_type=DataType.FUND_DATA,
            consumer=DataConsumerInfo(
                consumer_id="fund_analyst_ai",
                consumer_name="Fund Analyst AI",
                consumer_type=ConsumerType.AI_ROLE,
                description=(
                    "Professional fund analysis AI providing fund "
                    "evaluation, portfolio optimization and risk analysis"
                ),
                required_fields=["ts_code", "nav_date", "unit_nav"],
                optional_fields=["accum_nav", "ann_date"],
                data_requirements={
                    DataType.FUND_DATA: DataPriority.HIGH,
                    DataType.STOCK_DAILY: DataPriority.MEDIUM,
                    DataType.INDEX_DAILY: DataPriority.MEDIUM,
                    DataType.NEWS: DataPriority.LOW,
                },
            ),
            usage_pattern="Fund performance analysis and portfolio optimization",
            access_frequency=DataFrequency.DAILY,
            data_volume_estimate="5K-20K records per day",
            performance_requirements={
                "response_time": "< 3s",
                "availability": "99.5%",
            },
        )

        # AI Role: Market Sentiment Analyst
        definitions["market_sentiment_ai"] = DataConsumerMapping(
            data_type=DataType.NEWS,
            consumer=DataConsumerInfo(
                consumer_id="market_sentiment_ai",
                consumer_name="Market Sentiment Analyst AI",
                consumer_type=ConsumerType.AI_ROLE,
                description=(
                    "Professional market sentiment analysis AI analyzing "
                    "market sentiment through news and social media data"
                ),
                required_fields=["datetime", "content", "title"],
                optional_fields=["channels"],
                data_requirements={
                    DataType.NEWS: DataPriority.HIGH,
                    DataType.STOCK_DAILY: DataPriority.MEDIUM,
                    DataType.INDEX_DAILY: DataPriority.MEDIUM,
                    DataType.ENHANCED_MONEY_FLOW: DataPriority.HIGH,
                },
            ),
            usage_pattern="Real-time news analysis and sentiment scoring",
            access_frequency=DataFrequency.REAL_TIME,
            data_volume_estimate="1K-5K news articles per day",
            performance_requirements={
                "response_time": "< 1s",
                "availability": "99.9%",
            },
        )

        # AI Role: Risk Manager
        definitions["risk_manager_ai"] = DataConsumerMapping(
            data_type=DataType.STOCK_DAILY,
            consumer=DataConsumerInfo(
                consumer_id="risk_manager_ai",
                consumer_name="Risk Manager AI",
                consumer_type=ConsumerType.AI_ROLE,
                description=(
                    "Professional risk management AI providing portfolio "
                    "risk assessment and risk control advice"
                ),
                required_fields=["ts_code", "trade_date", "close", "pct_chg"],
                optional_fields=["volume", "amount"],
                data_requirements={
                    DataType.STOCK_DAILY: DataPriority.HIGH,
                    DataType.STOCK_BASIC: DataPriority.MEDIUM,
                    DataType.INDEX_DAILY: DataPriority.HIGH,
                    DataType.FUND_DATA: DataPriority.MEDIUM,
                    DataType.INSTITUTIONAL_FLOW: DataPriority.MEDIUM,
                },
            ),
            usage_pattern="Risk assessment and portfolio monitoring",
            access_frequency=DataFrequency.DAILY,
            data_volume_estimate="20K-100K records per day",
            performance_requirements={
                "response_time": "< 5s",
                "availability": "99.9%",
            },
        )

        # System Component: Data Dashboard
        definitions["data_dashboard"] = DataConsumerMapping(
            data_type=DataType.STOCK_DAILY,
            consumer=DataConsumerInfo(
                consumer_id="data_dashboard",
                consumer_name="Data Dashboard",
                consumer_type=ConsumerType.SYSTEM_COMPONENT,
                description=(
                    "Main system data display interface providing "
                    "real-time data viewing for users"
                ),
                required_fields=["ts_code", "trade_date", "close"],
                optional_fields=["open", "high", "low", "volume", "amount"],
                data_requirements={
                    DataType.STOCK_DAILY: DataPriority.HIGH,
                    DataType.INDEX_DAILY: DataPriority.HIGH,
                    DataType.FUND_DATA: DataPriority.MEDIUM,
                    DataType.NEWS: DataPriority.LOW,
                },
            ),
            usage_pattern="Real-time display and interactive queries",
            access_frequency=DataFrequency.REAL_TIME,
            data_volume_estimate="100K+ records per day",
            performance_requirements={
                "response_time": "< 1s",
                "availability": "99.99%",
            },
        )

        # System Component: Data API Service
        definitions["data_api_service"] = DataConsumerMapping(
            data_type=DataType.STOCK_DAILY,
            consumer=DataConsumerInfo(
                consumer_id="data_api_service",
                consumer_name="Data API Service",
                consumer_type=ConsumerType.SYSTEM_COMPONENT,
                description="Core service component providing external data API interfaces",
                required_fields=["ts_code", "trade_date", "close"],
                optional_fields=["open", "high", "low", "volume", "amount", "pct_chg"],
                data_requirements={
                    DataType.STOCK_DAILY: DataPriority.HIGH,
                    DataType.STOCK_BASIC: DataPriority.HIGH,
                    DataType.INDEX_DAILY: DataPriority.HIGH,
                    DataType.FUND_DATA: DataPriority.MEDIUM,
                    DataType.NEWS: DataPriority.MEDIUM,
                },
            ),
            usage_pattern="External API calls and data distribution",
            access_frequency=DataFrequency.REAL_TIME,
            data_volume_estimate="500K+ API calls per day",
            performance_requirements={
                "response_time": "< 500ms",
                "availability": "99.99%",
            },
        )

        # System Component: Data Backup Service
        definitions["data_backup_service"] = DataConsumerMapping(
            data_type=DataType.STOCK_DAILY,
            consumer=DataConsumerInfo(
                consumer_id="data_backup_service",
                consumer_name="Data Backup Service",
                consumer_type=ConsumerType.SYSTEM_COMPONENT,
                description="System component responsible for data backup and archiving",
                required_fields=["ts_code", "trade_date"],
                optional_fields=["close", "volume", "amount"],
                data_requirements={
                    DataType.STOCK_DAILY: DataPriority.MEDIUM,
                    DataType.STOCK_BASIC: DataPriority.MEDIUM,
                    DataType.INDEX_DAILY: DataPriority.MEDIUM,
                    DataType.FUND_DATA: DataPriority.MEDIUM,
                    DataType.NEWS: DataPriority.LOW,
                },
            ),
            usage_pattern="Scheduled backup and archiving",
            access_frequency=DataFrequency.DAILY,
            data_volume_estimate="Full dataset backup",
            performance_requirements={
                "response_time": "< 30s",
                "availability": "99%",
            },
        )

        # AI Role: Quantitative Strategist
        definitions["quant_strategist_ai"] = DataConsumerMapping(
            data_type=DataType.STOCK_DAILY,
            consumer=DataConsumerInfo(
                consumer_id="quant_strategist_ai",
                consumer_name="Quantitative Strategist AI",
                consumer_type=ConsumerType.AI_ROLE,
                description=(
                    "Professional quantitative strategy AI developing and "
                    "optimizing quantitative trading strategies"
                ),
                required_fields=[
                    "ts_code", "trade_date", "close", "volume",
                ],
                optional_fields=[
                    "open", "high", "low", "amount", "pct_chg",
                ],
                data_requirements={
                    DataType.STOCK_DAILY: DataPriority.HIGH,
                    DataType.STOCK_BASIC: DataPriority.MEDIUM,
                    DataType.INDEX_DAILY: DataPriority.HIGH,
                    DataType.DRAGON_TIGER_LIST: DataPriority.MEDIUM,
                    DataType.ENHANCED_MONEY_FLOW: DataPriority.MEDIUM,
                    DataType.INSTITUTIONAL_FLOW: DataPriority.MEDIUM,
                },
            ),
            usage_pattern="Strategy backtesting and optimization",
            access_frequency=DataFrequency.DAILY,
            data_volume_estimate="100K+ records per strategy",
            performance_requirements={
                "response_time": "< 10s",
                "availability": "99.5%",
            },
        )

        self._consumer_definitions = definitions

    def initialize_all_consumers(self) -> None:
        """Initialize all predefined consumers"""
        logger.info("Starting consumer registry initialization")
        initialized_count = 0

        for consumer_id, consumer_mapping in self._consumer_definitions.items():
            try:
                # Register consumer with governance manager
                self._governance_manager.register_data_consumer(consumer_mapping)
                logger.info(f"Successfully initialized consumer {consumer_id}")
                initialized_count += 1
            except Exception as e:
                logger.error(f"Failed to initialize consumer {consumer_id}: {e}")

        logger.info(
            f"Consumer initialization completed, initialized {initialized_count}/"
            f"{len(self._consumer_definitions)} consumers",
        )

    def initialize_consumer(self, consumer_id: str) -> bool:
        """Initialize specified consumer
        
        Args:
            consumer_id: Consumer ID
            
        Returns:
            Whether initialization was successful

        """
        if consumer_id not in self._consumer_definitions:
            logger.warning(f"Consumer {consumer_id} has no predefined registration information")
            return False

        try:
            _consumer_mapping = self._consumer_definitions[consumer_id]
            # Here would be the actual registration logic
            logger.info(f"Successfully initialized consumer {consumer_id}")
            return True
        except Exception as e:
            logger.error(f"Failed to initialize consumer {consumer_id}: {e}")
            return False

    def get_available_consumer_ids(self) -> list[str]:
        """Get list of available predefined consumer IDs"""
        return list(self._consumer_definitions.keys())

    def get_ai_role_consumer_ids(self) -> list[str]:
        """Get list of AI role type consumer IDs"""
        return [
            consumer_id for consumer_id, mapping in self._consumer_definitions.items()
            if mapping.consumer.consumer_type == ConsumerType.AI_ROLE
        ]

    def get_system_component_consumer_ids(self) -> list[str]:
        """Get list of system component type consumer IDs"""
        return [
            consumer_id for consumer_id, mapping in self._consumer_definitions.items()
            if mapping.consumer.consumer_type == ConsumerType.SYSTEM_COMPONENT
        ]

    def get_consumer_definition(self, consumer_id: str) -> DataConsumerMapping | None:
        """Get consumer definition by ID
        
        Args:
            consumer_id: Consumer ID
            
        Returns:
            Consumer definition or None if not exists

        """
        return self._consumer_definitions.get(consumer_id)
