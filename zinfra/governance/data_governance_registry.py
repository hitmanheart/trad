#!/usr/bin/env python3
"""Data governance registry module
Manages data types, consumer relationships, and governance policies
Core components:
- Data type registration and management
- Consumer relationship mapping
- Access control and audit management
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from share.types.data_types import DataType

logger = logging.getLogger(__name__)


class DataPriority(Enum):
    """Data priority enumeration"""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class DataFrequency(Enum):
    """Data update frequency enumeration"""

    REAL_TIME = "REAL_TIME"      # Real-time data
    HOURLY = "HOURLY"            # Hourly updates
    DAILY = "DAILY"              # Daily updates
    WEEKLY = "WEEKLY"            # Weekly updates
    MONTHLY = "MONTHLY"          # Monthly updates
    ON_DEMAND = "ON_DEMAND"      # On-demand updates


class ConsumerType(Enum):
    """Data consumer type enumeration"""

    AI_ROLE = "ai_role"           # AI role/analyst
    STRATEGY = "strategy"         # Trading strategy
    INDICATOR = "indicator"       # Technical indicator
    MONITOR = "monitor"           # Monitoring service
    REPORT = "report"             # Report generation
    BACKTEST = "backtest"         # Backtesting engine
    SYSTEM_COMPONENT = "system_component"  # System component


@dataclass(frozen=True)
class TushareApiInfo:
    """Tushare API interface information"""

    api_name: str                    # API interface name, e.g. 'daily'
    description: str                 # Interface description
    required_params: list[str]       # Required parameter list
    optional_params: list[str]       # Optional parameter list
    output_fields: list[str]         # Output field list
    field_descriptions: dict[str, str] # Field descriptions
    rate_limit: int | None = None # Call frequency limit (times/minute)
    points_cost: int | None = None # Points cost

    def __post_init__(self):
        """Validate API information completeness"""
        if not self.api_name or not self.description:
            raise ValueError("API name and description cannot be empty")
        if not self.output_fields:
            raise ValueError("Output field list cannot be empty")


@dataclass(frozen=True)
class DataRegistryEntry:
    """Data registry entry
    
    Defines complete information for a data type including API interface,
    field mapping, quality rules, etc.
    """

    data_type: DataType              # Data type
    api_info: TushareApiInfo         # API interface information
    standard_fields: list[str]       # Standardized field list
    field_mapping: dict[str, str]    # Original field to standard field mapping
    priority: DataPriority           # Data priority
    frequency: DataFrequency         # Update frequency
    quality_rules: dict[str, Any]    # Data quality rules

    def __post_init__(self):
        """Validate registry entry completeness"""
        if not self.standard_fields:
            raise ValueError(
                f"Standard field list for data type {self.data_type.value} cannot be empty",
            )
        if not self.field_mapping:
            raise ValueError(
                f"Field mapping for data type {self.data_type.value} cannot be empty",
            )

        # Validate field mapping completeness
        standard_fields_set = set(self.standard_fields)
        mapped_fields = set(self.field_mapping.values())
        if not mapped_fields.issubset(standard_fields_set):
            missing = mapped_fields - standard_fields_set
            raise ValueError(
                f"Target fields {missing} in field mapping are not in standard field list",
            )


@dataclass(frozen=True)
class DataConsumerInfo:
    """Data consumer information"""

    consumer_id: str                 # Consumer unique identifier
    consumer_name: str               # Consumer name
    consumer_type: ConsumerType      # Consumer type
    description: str                 # Consumer description
    required_fields: list[str]       # Required data fields
    optional_fields: list[str] = field(default_factory=list)  # Optional data fields
    data_requirements: dict[str, Any] = field(default_factory=dict)  # Data requirements

    def __post_init__(self):
        """Validate consumer information completeness"""
        if not self.consumer_id or not self.consumer_name:
            raise ValueError("Consumer ID and name cannot be empty")
        if not self.required_fields:
            raise ValueError(f"Consumer {self.consumer_id} required fields list cannot be empty")


@dataclass(frozen=True)
class DataConsumerMapping:
    """Data consumer relationship mapping entry
    
    Defines the relationship between data consumers and data types,
    including usage patterns, access frequency, performance requirements, etc.
    """

    data_type: DataType              # Data type
    consumer: DataConsumerInfo       # Consumer information
    usage_pattern: str               # Usage pattern description
    access_frequency: DataFrequency  # Access frequency
    data_volume_estimate: str        # Data volume estimate
    # Performance requirements
    performance_requirements: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        """Validate consumer relationship mapping completeness"""
        if not self.usage_pattern:
            raise ValueError("Usage pattern description cannot be empty")
        if not self.data_volume_estimate:
            raise ValueError("Data volume estimate cannot be empty")


class DataGovernanceManager:
    """Data governance manager
    
    Core class for data governance system, responsible for:
    - Data type registration and management
    - Consumer relationship management
    - Access control and permission management
    - Audit and monitoring
    """

    def __init__(self):
        """Initialize data governance manager"""
        self._tushare_registry: dict[DataType, DataRegistryEntry] = {}
        self._consumer_mapping: dict[str, DataConsumerMapping] = {}
        # Access permission mapping
        self._access_permissions: dict[str, dict[DataType, set[str]]] = {}
        # Audit rule configuration
        self._audit_rules: dict[DataType, dict[str, Any]] = {}

        # Initialize access permissions and audit rules for new data types
        self._initialize_new_data_types_config()

        # Record initialization audit log
        self._log_audit_event(
            event_type="system_init",
            details={"component": "DataGovernanceManager", "timestamp": datetime.now().isoformat()},
        )

    def _generate_trace_id(self) -> str:
        """Generate trace ID"""
        return str(uuid.uuid4())

    def register_tushare_data_type(self, registry_entry: DataRegistryEntry) -> None:
        """Register Tushare data type
        
        Args:
            registry_entry: Tushare data registry entry

        """
        data_type = registry_entry.data_type

        if data_type in self._tushare_registry:
            logger.warning(f"Data type {data_type.value} already exists, will be overwritten")

        # Validate registry entry
        registry_entry.__post_init__()

        self._tushare_registry[data_type] = registry_entry
        logger.info(f"Register Tushare data type: {data_type.value}")

        # Record registration audit log
        self._log_audit_event(
            event_type="data_type_registration",
            data_type=data_type,
            details={
                "api_name": registry_entry.api_info.api_name,
                "priority": registry_entry.priority.value,
                "frequency": registry_entry.frequency.value,
            },
        )

    def register_data_consumer(self, consumer_mapping: DataConsumerMapping) -> None:
        """Register data consumption relationship
        
        Args:
            consumer_mapping: Data consumption relationship mapping

        """
        consumer_id = consumer_mapping.consumer.consumer_id

        # Validate consumer mapping
        consumer_mapping.__post_init__()

        self._consumer_mapping[consumer_id] = consumer_mapping
        logger.info(f"Register data consumer {consumer_id}")

        # Record registration audit log
        self._log_audit_event(
            event_type="consumer_registration",
            consumer_id=consumer_id,
            data_type=consumer_mapping.data_type,
            details={
                "consumer_type": consumer_mapping.consumer.consumer_type.value,
                "access_frequency": consumer_mapping.access_frequency.value,
            },
        )

    def get_tushare_registry_entry(self, data_type: DataType) -> DataRegistryEntry | None:
        """Get Tushare data registration information
        
        Args:
            data_type: Data type
            
        Returns:
            Tushare data registry entry or None if not exists

        """
        return self._tushare_registry.get(data_type)

    def get_consumers_by_data_type(self, data_type: DataType) -> list[DataConsumerMapping]:
        """Get all consumers using specified data type
        
        Args:
            data_type: Data type
            
        Returns:
            Consumer mapping list

        """
        return [
            mapping for mapping in self._consumer_mapping.values()
            if mapping.data_type == data_type
        ]

    def get_all_consumer_mappings(self) -> list[DataConsumerMapping]:
        """Get all consumer mappings
        
        Returns:
            All consumer mapping list

        """
        return list(self._consumer_mapping.values())

    def get_registered_data_types(self) -> list[DataType]:
        """Get all registered data types"""
        return list(self._tushare_registry.keys())

    def get_data_governance_summary(self) -> dict[str, Any]:
        """Get data governance overview information
        
        Returns:
            Dictionary containing registration statistics and consumer relationship statistics

        """
        from datetime import datetime

        total_data_types = len(self._tushare_registry)
        total_consumers = len(self._consumer_mapping)

        # Statistics by data type
        data_type_stats = {}
        for data_type in self._tushare_registry.keys():
            consumers = self.get_consumers_by_data_type(data_type)
            data_type_stats[data_type.value] = {
                "consumer_count": len(consumers),
                "priority": self._tushare_registry[data_type].priority.value,
                "frequency": self._tushare_registry[data_type].frequency.value,
            }

        # Statistics by consumer type
        consumer_type_stats = {}
        for mapping in self._consumer_mapping.values():
            consumer_type = mapping.consumer.consumer_type.value
            if consumer_type not in consumer_type_stats:
                consumer_type_stats[consumer_type] = 0
            consumer_type_stats[consumer_type] += 1

        return {
            "summary": {
                "total_data_types": total_data_types,
                "total_consumers": total_consumers,
                "generated_at": datetime.now().isoformat(),
            },
            "data_type_statistics": data_type_stats,
            "consumer_type_statistics": consumer_type_stats,
        }

    def validate_data_coverage(self) -> dict[str, Any]:
        """Validate data coverage
        
        Check if there are data types needed by consumers but not registered,
        or registered data types with no consumers
        
        Returns:
            Validation result dictionary

        """
        registered_types = set(self._tushare_registry.keys())
        consumed_types = set(mapping.data_type for mapping in self._consumer_mapping.values())

        # Data types with consumers but not registered
        missing_registrations = consumed_types - registered_types

        # Registered data types with no consumers
        unused_registrations = registered_types - consumed_types

        return {
            "validation_passed": len(missing_registrations) == 0,
            "missing_registrations": [dt.value for dt in missing_registrations],
            "unused_registrations": [dt.value for dt in unused_registrations],
            "total_registered": len(registered_types),
            "total_consumed": len(consumed_types),
            "coverage_rate": len(consumed_types & registered_types) / max(len(consumed_types), 1),
        }

    def _initialize_new_data_types_config(self):
        """Initialize access permissions and audit rules for new data types"""
        # Dragon Tiger List data access permission configuration
        self._access_permissions.setdefault("dragon_tiger_consumer", {}).setdefault(
            DataType.DRAGON_TIGER_LIST, {"read", "analyze"},
        )

        # Enhanced money flow data access permission configuration
        self._access_permissions.setdefault("money_flow_analyst", {}).setdefault(
            DataType.ENHANCED_MONEY_FLOW, {"read", "analyze", "aggregate"},
        )

        # Institutional money flow data access permission configuration
        self._access_permissions.setdefault("institutional_analyst", {}).setdefault(
            DataType.INSTITUTIONAL_FLOW, {"read", "analyze"},
        )

        # Audit rule configuration
        for data_type in [
            DataType.DRAGON_TIGER_LIST,
            DataType.ENHANCED_MONEY_FLOW,
            DataType.INSTITUTIONAL_FLOW,
        ]:
            self._audit_rules[data_type] = {
                "log_all_access": True,
                "retention_days": 90,
                "alert_on_unusual_volume": True,
                "max_daily_requests": 10000,
                "require_justification": False,
            }

    def configure_data_access_permission(
        self,
        consumer_id: str,
        data_type: DataType,
        permissions: set[str],
    ) -> None:
        """Configure data access permissions
        
        Args:
            consumer_id: Consumer ID
            data_type: Data type
            permissions: Permission set (read, write, delete, admin)

        """
        if consumer_id not in self._access_permissions:
            self._access_permissions[consumer_id] = {}

        self._access_permissions[consumer_id][data_type] = permissions

        # Record permission configuration audit log
        self._log_audit_event(
            event_type="permission_config",
            consumer_id=consumer_id,
            data_type=data_type,
            details={
                "permissions": list(permissions),
                "configured_by": "system",
                "timestamp": datetime.now().isoformat(),
            },
        )

        logger.info(
            f"Configure access permissions for consumer {consumer_id} "
            f"on data type {data_type.value}: {permissions}",
        )

    def check_data_access_permission(
        self,
        consumer_id: str,
        data_type: DataType,
        operation: str,
    ) -> bool:
        """Check data access permissions
        
        Args:
            consumer_id: Consumer ID
            data_type: Data type
            operation: Operation type (read, write, delete, admin)
            
        Returns:
            Whether permission exists

        """
        # Check if consumer exists
        if consumer_id not in self._consumer_mapping:
            self._log_access_denied(consumer_id, data_type, operation, "Consumer not registered")
            return False

        # Check data type permissions
        consumer_permissions = self._access_permissions.get(consumer_id, {})
        data_permissions = consumer_permissions.get(data_type, set())

        # Check specific operation permissions
        if operation in data_permissions or "admin" in data_permissions:
            self._log_access_granted(consumer_id, data_type, operation)
            return True

        self._log_access_denied(consumer_id, data_type, operation, "Insufficient permissions")
        return False

    def _log_access_granted(self, consumer_id: str, data_type: DataType, operation: str):
        """Record access granted log"""
        self._log_audit_event(
            event_type="access_granted",
            consumer_id=consumer_id,
            data_type=data_type,
            details={
                "operation": operation,
                "timestamp": datetime.now().isoformat(),
                "trace_id": self._generate_trace_id(),
            },
        )

    def _log_access_denied(
        self, consumer_id: str, data_type: DataType, operation: str, reason: str,
    ):
        """Record access denied log"""
        self._log_audit_event(
            event_type="access_denied",
            consumer_id=consumer_id,
            data_type=data_type,
            details={
                "operation": operation,
                "reason": reason,
                "timestamp": datetime.now().isoformat(),
                "trace_id": self._generate_trace_id(),
            },
        )

        logger.warning(
            f"Access denied: {consumer_id} attempted {operation} "
            f"on {data_type.value}, reason: {reason}",
        )

    def configure_audit_rule(self, data_type: DataType, rule_config: dict[str, Any]) -> None:
        """Configure audit rules
        
        Args:
            data_type: Data type
            rule_config: Audit rule configuration

        """
        self._audit_rules[data_type] = rule_config

        # Record audit rule configuration log
        self._log_audit_event(
            event_type="audit_rule_config",
            data_type=data_type,
            details={
                "rule_config": rule_config,
                "configured_by": "system",
                "timestamp": datetime.now().isoformat(),
            },
        )

        logger.info(f"Configure audit rules for data type {data_type.value}: {rule_config}")

    def get_audit_rules(self, data_type: DataType) -> dict[str, Any]:
        """Get audit rules
        
        Args:
            data_type: Data type
            
        Returns:
            Audit rule configuration

        """
        return self._audit_rules.get(data_type, {})

    def monitor_data_access_patterns(self) -> dict[str, Any]:
        """Monitor data access patterns
        
        Returns:
            Access pattern analysis report

        """
        # Here more complex access pattern analysis can be implemented
        # Currently returns basic statistical information

        # Statistics by consumer
        consumer_stats = {}
        for consumer_id in self._consumer_mapping.keys():
            consumer_stats[consumer_id] = {
                "registered_data_types": len([
                    mapping for mapping in self._consumer_mapping.values()
                    if mapping.consumer.consumer_id == consumer_id
                ]),
            }

        # Statistics by data type consumer count
        data_type_consumer_count = {}
        for data_type in self._tushare_registry.keys():
            consumers = self.get_consumers_by_data_type(data_type)
            data_type_consumer_count[data_type.value] = len(consumers)

        # Record monitoring report generation log
        self._log_audit_event(
            event_type="monitoring_report_generated",
            details={
                "report_type": "access_patterns",
                "timestamp": datetime.now().isoformat(),
                "consumer_count": len(consumer_stats),
                "data_type_count": len(data_type_consumer_count),
            },
        )

        return {
            "consumer_statistics": consumer_stats,
            "data_type_consumer_count": data_type_consumer_count,
            "generated_at": datetime.now().isoformat(),
        }

    def get_access_permission_overview(self) -> dict[str, Any]:
        """Get access permission overview
        
        Returns:
            Access permission overview information

        """
        permission_summary = {
            "total_consumers_with_permissions": len(self._access_permissions),
            "total_permission_entries": sum(
                len(perms) for perms in self._access_permissions.values()
            ),
            "permissions_by_consumer": {},
        }

        # Build permission mapping overview
        for consumer_id, data_permissions in self._access_permissions.items():
            permission_summary["permissions_by_consumer"][consumer_id] = {
                data_type.value: list(permissions)
                for data_type, permissions in data_permissions.items()
            }

        return permission_summary

    def _log_audit_event(self, event_type: str, **kwargs):
        """Record audit event"""
        audit_entry = {
            "event_type": event_type,
            "timestamp": datetime.now().isoformat(),
            "trace_id": self._generate_trace_id(),
            **kwargs,
        }

        # Here audit log can be written to database or file
        # Currently only log to application log
        logger.info(f"Audit event: {audit_entry}")
