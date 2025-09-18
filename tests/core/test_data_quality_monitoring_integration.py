#!/usr/bin/env python3
"""
数据质量监控和验证集成测试

测试数据质量监控系统的完整功能，包括：
- 数据质量规则引擎
- 质量指标计算和监控
- 数据异常检测和告警
- 质量报告生成
- 数据修复和清洗
"""

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Any

import pytest


class QualityLevel(Enum):
    """数据质量等级"""

    EXCELLENT = "excellent"
    GOOD = "good"
    FAIR = "fair"
    POOR = "poor"
    CRITICAL = "critical"


class QualityRuleType(Enum):
    """质量规则类型"""

    COMPLETENESS = "completeness"  # 完整性
    ACCURACY = "accuracy"  # 准确性
    CONSISTENCY = "consistency"  # 一致性
    VALIDITY = "validity"  # 有效性
    UNIQUENESS = "uniqueness"  # 唯一性
    TIMELINESS = "timeliness"  # 及时性


@dataclass
class QualityRule:
    """数据质量规则"""

    rule_id: str
    name: str
    rule_type: QualityRuleType
    description: str
    condition: str  # 规则条件表达式
    threshold: float  # 阈值
    weight: float = 1.0  # 权重
    enabled: bool = True


@dataclass
class QualityMetric:
    """质量指标"""

    metric_id: str
    name: str
    value: float
    threshold: float
    rule_type: QualityRuleType
    timestamp: datetime
    passed: bool
    details: dict[str, Any]


@dataclass
class QualityReport:
    """质量报告"""

    report_id: str
    dataset_id: str
    timestamp: datetime
    overall_score: float
    quality_level: QualityLevel
    metrics: list[QualityMetric]
    issues: list[dict[str, Any]]
    recommendations: list[str]


class MockQualityRuleEngine:
    """模拟质量规则引擎"""

    def __init__(self):
        self.rules: dict[str, QualityRule] = {}
        self.rule_processors = {
            QualityRuleType.COMPLETENESS: self._check_completeness,
            QualityRuleType.ACCURACY: self._check_accuracy,
            QualityRuleType.CONSISTENCY: self._check_consistency,
            QualityRuleType.VALIDITY: self._check_validity,
            QualityRuleType.UNIQUENESS: self._check_uniqueness,
            QualityRuleType.TIMELINESS: self._check_timeliness,
        }

    def register_rule(self, rule: QualityRule) -> None:
        """注册质量规则"""
        self.rules[rule.rule_id] = rule

    def get_rule(self, rule_id: str) -> QualityRule | None:
        """获取质量规则"""
        return self.rules.get(rule_id)

    def list_rules(self, rule_type: QualityRuleType | None = None) -> list[QualityRule]:
        """列出质量规则"""
        if rule_type:
            return [rule for rule in self.rules.values() if rule.rule_type == rule_type]
        return list(self.rules.values())

    async def evaluate_rule(self, rule_id: str, data: dict[str, Any]) -> QualityMetric:
        """评估质量规则"""
        rule = self.rules.get(rule_id)
        if not rule or not rule.enabled:
            raise ValueError(f"Rule {rule_id} not found or disabled")

        processor = self.rule_processors.get(rule.rule_type)
        if not processor:
            raise ValueError(f"No processor for rule type {rule.rule_type}")

        return await processor(rule, data)

    async def _check_completeness(self, rule: QualityRule, data: dict[str, Any]) -> QualityMetric:
        """检查完整性"""
        total_records = data.get("total_records", 0)
        null_records = data.get("null_records", 0)
        completeness = (total_records - null_records) / total_records if total_records > 0 else 0

        return QualityMetric(
            metric_id=f"{rule.rule_id}_metric",
            name=f"{rule.name} Metric",
            value=completeness,
            threshold=rule.threshold,
            rule_type=rule.rule_type,
            timestamp=datetime.now(),
            passed=completeness >= rule.threshold,
            details={
                "total_records": total_records,
                "null_records": null_records,
                "completeness_rate": completeness,
            },
        )

    async def _check_accuracy(self, rule: QualityRule, data: dict[str, Any]) -> QualityMetric:
        """检查准确性"""
        correct_records = data.get("correct_records", 0)
        total_records = data.get("total_records", 0)
        accuracy = correct_records / total_records if total_records > 0 else 0

        return QualityMetric(
            metric_id=f"{rule.rule_id}_metric",
            name=f"{rule.name} Metric",
            value=accuracy,
            threshold=rule.threshold,
            rule_type=rule.rule_type,
            timestamp=datetime.now(),
            passed=accuracy >= rule.threshold,
            details={
                "correct_records": correct_records,
                "total_records": total_records,
                "accuracy_rate": accuracy,
            },
        )

    async def _check_consistency(self, rule: QualityRule, data: dict[str, Any]) -> QualityMetric:
        """检查一致性"""
        consistent_records = data.get("consistent_records", 0)
        total_records = data.get("total_records", 0)
        consistency = consistent_records / total_records if total_records > 0 else 0

        return QualityMetric(
            metric_id=f"{rule.rule_id}_metric",
            name=f"{rule.name} Metric",
            value=consistency,
            threshold=rule.threshold,
            rule_type=rule.rule_type,
            timestamp=datetime.now(),
            passed=consistency >= rule.threshold,
            details={
                "consistent_records": consistent_records,
                "total_records": total_records,
                "consistency_rate": consistency,
            },
        )

    async def _check_validity(self, rule: QualityRule, data: dict[str, Any]) -> QualityMetric:
        """检查有效性"""
        valid_records = data.get("valid_records", 0)
        total_records = data.get("total_records", 0)
        validity = valid_records / total_records if total_records > 0 else 0

        return QualityMetric(
            metric_id=f"{rule.rule_id}_metric",
            name=f"{rule.name} Metric",
            value=validity,
            threshold=rule.threshold,
            rule_type=rule.rule_type,
            timestamp=datetime.now(),
            passed=validity >= rule.threshold,
            details={
                "valid_records": valid_records,
                "total_records": total_records,
                "validity_rate": validity,
            },
        )

    async def _check_uniqueness(self, rule: QualityRule, data: dict[str, Any]) -> QualityMetric:
        """检查唯一性"""
        unique_records = data.get("unique_records", 0)
        total_records = data.get("total_records", 0)
        uniqueness = unique_records / total_records if total_records > 0 else 0

        return QualityMetric(
            metric_id=f"{rule.rule_id}_metric",
            name=f"{rule.name} Metric",
            value=uniqueness,
            threshold=rule.threshold,
            rule_type=rule.rule_type,
            timestamp=datetime.now(),
            passed=uniqueness >= rule.threshold,
            details={
                "unique_records": unique_records,
                "total_records": total_records,
                "uniqueness_rate": uniqueness,
            },
        )

    async def _check_timeliness(self, rule: QualityRule, data: dict[str, Any]) -> QualityMetric:
        """检查及时性"""
        timely_records = data.get("timely_records", 0)
        total_records = data.get("total_records", 0)
        timeliness = timely_records / total_records if total_records > 0 else 0

        return QualityMetric(
            metric_id=f"{rule.rule_id}_metric",
            name=f"{rule.name} Metric",
            value=timeliness,
            threshold=rule.threshold,
            rule_type=rule.rule_type,
            timestamp=datetime.now(),
            passed=timeliness >= rule.threshold,
            details={
                "timely_records": timely_records,
                "total_records": total_records,
                "timeliness_rate": timeliness,
            },
        )


class MockQualityMonitor:
    """模拟质量监控器"""

    def __init__(self, rule_engine: MockQualityRuleEngine):
        self.rule_engine = rule_engine
        self.monitoring_jobs: dict[str, dict[str, Any]] = {}
        self.alerts: list[dict[str, Any]] = []

    def start_monitoring(self, dataset_id: str, rules: list[str], interval: int = 300) -> str:
        """开始监控"""
        job_id = f"monitor_{dataset_id}_{datetime.now().timestamp()}"
        self.monitoring_jobs[job_id] = {
            "dataset_id": dataset_id,
            "rules": rules,
            "interval": interval,
            "started_at": datetime.now(),
            "status": "running",
        }
        return job_id

    def stop_monitoring(self, job_id: str) -> None:
        """停止监控"""
        if job_id in self.monitoring_jobs:
            self.monitoring_jobs[job_id]["status"] = "stopped"
            self.monitoring_jobs[job_id]["stopped_at"] = datetime.now()

    async def check_quality(self, dataset_id: str, data: dict[str, Any]) -> QualityReport:
        """检查数据质量"""
        metrics = []
        issues = []

        # 评估所有规则
        for rule in self.rule_engine.list_rules():
            try:
                metric = await self.rule_engine.evaluate_rule(rule.rule_id, data)
                metrics.append(metric)

                if not metric.passed:
                    issues.append(
                        {
                            "rule_id": rule.rule_id,
                            "rule_name": rule.name,
                            "issue_type": "quality_violation",
                            "severity": self._calculate_severity(metric),
                            "description": (
                                f"{rule.name} failed: " f"{metric.value} < {metric.threshold}"
                            ),
                            "details": metric.details,
                        }
                    )
            except Exception as e:
                issues.append(
                    {
                        "rule_id": rule.rule_id,
                        "rule_name": rule.name,
                        "issue_type": "evaluation_error",
                        "severity": "high",
                        "description": f"Failed to evaluate rule: {str(e)}",
                        "details": {},
                    }
                )

        # 计算总体质量分数
        overall_score = self._calculate_overall_score(metrics)
        quality_level = self._determine_quality_level(overall_score)

        # 生成建议
        recommendations = self._generate_recommendations(metrics, issues)

        return QualityReport(
            report_id=f"report_{dataset_id}_{datetime.now().timestamp()}",
            dataset_id=dataset_id,
            timestamp=datetime.now(),
            overall_score=overall_score,
            quality_level=quality_level,
            metrics=metrics,
            issues=issues,
            recommendations=recommendations,
        )

    def _calculate_severity(self, metric: QualityMetric) -> str:
        """计算问题严重程度"""
        gap = metric.threshold - metric.value
        if gap > 0.5:
            return "critical"
        elif gap > 0.3:
            return "high"
        elif gap > 0.1:
            return "medium"
        else:
            return "low"

    def _calculate_overall_score(self, metrics: list[QualityMetric]) -> float:
        """计算总体质量分数"""
        if not metrics:
            return 0.0

        total_score = sum(metric.value for metric in metrics)
        return total_score / len(metrics)

    def _determine_quality_level(self, score: float) -> QualityLevel:
        """确定质量等级"""
        if score >= 0.95:
            return QualityLevel.EXCELLENT
        elif score >= 0.85:
            return QualityLevel.GOOD
        elif score >= 0.70:
            return QualityLevel.FAIR
        elif score >= 0.50:
            return QualityLevel.POOR
        else:
            return QualityLevel.CRITICAL

    def _generate_recommendations(
        self, metrics: list[QualityMetric], issues: list[dict[str, Any]]
    ) -> list[str]:
        """生成改进建议"""
        recommendations = []

        # 基于问题类型生成建议
        issue_types = set(issue["issue_type"] for issue in issues)

        if "quality_violation" in issue_types:
            recommendations.append("Review and improve data collection processes")
            recommendations.append("Implement data validation at source")

        if "evaluation_error" in issue_types:
            recommendations.append("Check rule configurations and data formats")
            recommendations.append("Review rule evaluation logic")

        # 基于质量指标生成建议
        failed_metrics = [m for m in metrics if not m.passed]
        if failed_metrics:
            rule_types = set(m.rule_type for m in failed_metrics)

            if QualityRuleType.COMPLETENESS in rule_types:
                recommendations.append("Address missing data issues")

            if QualityRuleType.ACCURACY in rule_types:
                recommendations.append("Improve data accuracy through validation")

            if QualityRuleType.CONSISTENCY in rule_types:
                recommendations.append("Standardize data formats and values")

        return recommendations

    async def trigger_alert(self, report: QualityReport) -> None:
        """触发告警"""
        if report.quality_level in [QualityLevel.POOR, QualityLevel.CRITICAL]:
            alert = {
                "alert_id": f"alert_{report.report_id}",
                "dataset_id": report.dataset_id,
                "timestamp": datetime.now(),
                "severity": "high" if report.quality_level == QualityLevel.CRITICAL else "medium",
                "message": f"Data quality issue detected: {report.quality_level.value}",
                "details": {
                    "overall_score": report.overall_score,
                    "issues_count": len(report.issues),
                    "failed_metrics": len([m for m in report.metrics if not m.passed]),
                },
            }
            self.alerts.append(alert)


class MockDataCleaner:
    """模拟数据清洗器"""

    def __init__(self):
        self.cleaning_strategies = {
            "remove_duplicates": self._remove_duplicates,
            "fill_missing": self._fill_missing,
            "standardize_format": self._standardize_format,
            "validate_range": self._validate_range,
            "correct_outliers": self._correct_outliers,
        }

    async def clean_data(
        self, data: dict[str, Any], strategy: str, params: dict[str, Any] = None
    ) -> dict[str, Any]:
        """清洗数据"""
        if strategy not in self.cleaning_strategies:
            raise ValueError(f"Unknown cleaning strategy: {strategy}")

        cleaner = self.cleaning_strategies[strategy]
        return await cleaner(data, params or {})

    async def _remove_duplicates(
        self, data: dict[str, Any], params: dict[str, Any]
    ) -> dict[str, Any]:
        """去除重复数据"""
        # 模拟去重逻辑
        original_count = data.get("total_records", 0)
        duplicate_count = data.get("duplicate_records", 0)
        cleaned_count = original_count - duplicate_count

        return {
            "original_records": original_count,
            "duplicate_records": duplicate_count,
            "cleaned_records": cleaned_count,
            "cleaning_rate": duplicate_count / original_count if original_count > 0 else 0,
        }

    async def _fill_missing(self, data: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
        """填充缺失数据"""
        # 模拟填充逻辑
        original_count = data.get("total_records", 0)
        missing_count = data.get("null_records", 0)
        fill_method = params.get("method", "mean")

        return {
            "original_records": original_count,
            "missing_records": missing_count,
            "filled_records": missing_count,
            "fill_method": fill_method,
            "cleaning_rate": missing_count / original_count if original_count > 0 else 0,
        }

    async def _standardize_format(
        self, data: dict[str, Any], params: dict[str, Any]
    ) -> dict[str, Any]:
        """标准化格式"""
        # 模拟格式标准化逻辑
        original_count = data.get("total_records", 0)
        non_standard_count = data.get("non_standard_records", 0)

        return {
            "original_records": original_count,
            "non_standard_records": non_standard_count,
            "standardized_records": non_standard_count,
            "cleaning_rate": non_standard_count / original_count if original_count > 0 else 0,
        }

    async def _validate_range(self, data: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
        """验证数据范围"""
        # 模拟范围验证逻辑
        original_count = data.get("total_records", 0)
        out_of_range_count = data.get("out_of_range_records", 0)

        return {
            "original_records": original_count,
            "out_of_range_records": out_of_range_count,
            "corrected_records": out_of_range_count,
            "cleaning_rate": out_of_range_count / original_count if original_count > 0 else 0,
        }

    async def _correct_outliers(
        self, data: dict[str, Any], params: dict[str, Any]
    ) -> dict[str, Any]:
        """修正异常值"""
        # 模拟异常值修正逻辑
        original_count = data.get("total_records", 0)
        outlier_count = data.get("outlier_records", 0)

        return {
            "original_records": original_count,
            "outlier_records": outlier_count,
            "corrected_records": outlier_count,
            "cleaning_rate": outlier_count / original_count if original_count > 0 else 0,
        }


class TestQualityRuleEngine:
    """质量规则引擎测试"""

    @pytest.fixture
    def rule_engine(self):
        return MockQualityRuleEngine()

    @pytest.fixture
    def sample_rules(self):
        return [
            QualityRule(
                rule_id="completeness_001",
                name="Data Completeness Check",
                rule_type=QualityRuleType.COMPLETENESS,
                description="Check data completeness",
                condition="null_rate < 0.05",
                threshold=0.95,
            ),
            QualityRule(
                rule_id="accuracy_001",
                name="Data Accuracy Check",
                rule_type=QualityRuleType.ACCURACY,
                description="Check data accuracy",
                condition="accuracy_rate >= 0.90",
                threshold=0.90,
            ),
        ]

    def test_rule_registration(self, rule_engine, sample_rules):
        """测试规则注册"""
        for rule in sample_rules:
            rule_engine.register_rule(rule)

        assert len(rule_engine.rules) == 2
        assert rule_engine.get_rule("completeness_001") is not None
        assert rule_engine.get_rule("accuracy_001") is not None

    def test_rule_listing(self, rule_engine, sample_rules):
        """测试规则列表"""
        for rule in sample_rules:
            rule_engine.register_rule(rule)

        all_rules = rule_engine.list_rules()
        assert len(all_rules) == 2

        completeness_rules = rule_engine.list_rules(QualityRuleType.COMPLETENESS)
        assert len(completeness_rules) == 1
        assert completeness_rules[0].rule_id == "completeness_001"

    @pytest.mark.asyncio
    async def test_completeness_evaluation(self, rule_engine, sample_rules):
        """测试完整性评估"""
        rule_engine.register_rule(sample_rules[0])

        # 测试通过的情况
        data = {
            "total_records": 1000,
            "null_records": 30,  # 3% null rate
        }

        metric = await rule_engine.evaluate_rule("completeness_001", data)
        assert metric.passed is True
        assert metric.value == 0.97  # (1000-30)/1000

        # 测试失败的情况
        data = {
            "total_records": 1000,
            "null_records": 80,  # 8% null rate
        }

        metric = await rule_engine.evaluate_rule("completeness_001", data)
        assert metric.passed is False
        assert metric.value == 0.92  # (1000-80)/1000

    @pytest.mark.asyncio
    async def test_accuracy_evaluation(self, rule_engine, sample_rules):
        """测试准确性评估"""
        rule_engine.register_rule(sample_rules[1])

        # 测试通过的情况
        data = {
            "total_records": 1000,
            "correct_records": 950,  # 95% accuracy
        }

        metric = await rule_engine.evaluate_rule("accuracy_001", data)
        assert metric.passed is True
        assert metric.value == 0.95

        # 测试失败的情况
        data = {
            "total_records": 1000,
            "correct_records": 850,  # 85% accuracy
        }

        metric = await rule_engine.evaluate_rule("accuracy_001", data)
        assert metric.passed is False
        assert metric.value == 0.85


class TestQualityMonitor:
    """质量监控器测试"""

    @pytest.fixture
    def rule_engine(self):
        engine = MockQualityRuleEngine()
        # 注册测试规则
        engine.register_rule(
            QualityRule(
                rule_id="completeness_001",
                name="Completeness Check",
                rule_type=QualityRuleType.COMPLETENESS,
                description="Check completeness",
                condition="null_rate < 0.05",
                threshold=0.95,
            )
        )
        engine.register_rule(
            QualityRule(
                rule_id="accuracy_001",
                name="Accuracy Check",
                rule_type=QualityRuleType.ACCURACY,
                description="Check accuracy",
                condition="accuracy_rate >= 0.90",
                threshold=0.90,
            )
        )
        return engine

    @pytest.fixture
    def quality_monitor(self, rule_engine):
        return MockQualityMonitor(rule_engine)

    def test_monitoring_lifecycle(self, quality_monitor):
        """测试监控生命周期"""
        # 开始监控
        job_id = quality_monitor.start_monitoring(
            dataset_id="test_dataset", rules=["completeness_001", "accuracy_001"], interval=300
        )

        assert job_id in quality_monitor.monitoring_jobs
        job = quality_monitor.monitoring_jobs[job_id]
        assert job["status"] == "running"
        assert job["dataset_id"] == "test_dataset"

        # 停止监控
        quality_monitor.stop_monitoring(job_id)
        assert quality_monitor.monitoring_jobs[job_id]["status"] == "stopped"

    @pytest.mark.asyncio
    async def test_quality_check_success(self, quality_monitor):
        """测试质量检查成功情况"""
        data = {
            "total_records": 1000,
            "null_records": 20,  # 2% null rate
            "correct_records": 950,  # 95% accuracy
        }

        report = await quality_monitor.check_quality("test_dataset", data)

        assert report.dataset_id == "test_dataset"
        assert len(report.metrics) == 2
        assert all(metric.passed for metric in report.metrics)
        assert report.overall_score > 0.9
        assert report.quality_level in [QualityLevel.EXCELLENT, QualityLevel.GOOD]
        assert len(report.issues) == 0

    @pytest.mark.asyncio
    async def test_quality_check_failure(self, quality_monitor):
        """测试质量检查失败情况"""
        data = {
            "total_records": 1000,
            "null_records": 100,  # 10% null rate
            "correct_records": 800,  # 80% accuracy
        }

        report = await quality_monitor.check_quality("test_dataset", data)

        assert report.dataset_id == "test_dataset"
        assert len(report.metrics) == 2
        assert not all(metric.passed for metric in report.metrics)
        assert report.overall_score < 0.9
        assert len(report.issues) > 0
        assert len(report.recommendations) > 0

    @pytest.mark.asyncio
    async def test_alert_triggering(self, quality_monitor):
        """测试告警触发"""
        # 创建低质量报告
        data = {
            "total_records": 1000,
            "null_records": 300,  # 30% null rate
            "correct_records": 600,  # 60% accuracy
        }

        report = await quality_monitor.check_quality("test_dataset", data)
        await quality_monitor.trigger_alert(report)

        assert len(quality_monitor.alerts) == 1
        alert = quality_monitor.alerts[0]
        assert alert["dataset_id"] == "test_dataset"
        assert alert["severity"] in ["high", "medium"]


class TestDataCleaner:
    """数据清洗器测试"""

    @pytest.fixture
    def data_cleaner(self):
        return MockDataCleaner()

    @pytest.mark.asyncio
    async def test_remove_duplicates(self, data_cleaner):
        """测试去重功能"""
        data = {"total_records": 1000, "duplicate_records": 50}

        result = await data_cleaner.clean_data(data, "remove_duplicates")

        assert result["original_records"] == 1000
        assert result["duplicate_records"] == 50
        assert result["cleaned_records"] == 950
        assert result["cleaning_rate"] == 0.05

    @pytest.mark.asyncio
    async def test_fill_missing(self, data_cleaner):
        """测试填充缺失值"""
        data = {"total_records": 1000, "null_records": 80}

        params = {"method": "median"}
        result = await data_cleaner.clean_data(data, "fill_missing", params)

        assert result["original_records"] == 1000
        assert result["missing_records"] == 80
        assert result["filled_records"] == 80
        assert result["fill_method"] == "median"
        assert result["cleaning_rate"] == 0.08

    @pytest.mark.asyncio
    async def test_standardize_format(self, data_cleaner):
        """测试格式标准化"""
        data = {"total_records": 1000, "non_standard_records": 120}

        result = await data_cleaner.clean_data(data, "standardize_format")

        assert result["original_records"] == 1000
        assert result["non_standard_records"] == 120
        assert result["standardized_records"] == 120
        assert result["cleaning_rate"] == 0.12

    @pytest.mark.asyncio
    async def test_validate_range(self, data_cleaner):
        """测试范围验证"""
        data = {"total_records": 1000, "out_of_range_records": 25}

        result = await data_cleaner.clean_data(data, "validate_range")

        assert result["original_records"] == 1000
        assert result["out_of_range_records"] == 25
        assert result["corrected_records"] == 25
        assert result["cleaning_rate"] == 0.025

    @pytest.mark.asyncio
    async def test_correct_outliers(self, data_cleaner):
        """测试异常值修正"""
        data = {"total_records": 1000, "outlier_records": 15}

        result = await data_cleaner.clean_data(data, "correct_outliers")

        assert result["original_records"] == 1000
        assert result["outlier_records"] == 15
        assert result["corrected_records"] == 15
        assert result["cleaning_rate"] == 0.015

    @pytest.mark.asyncio
    async def test_unknown_strategy(self, data_cleaner):
        """测试未知清洗策略"""
        data = {"total_records": 1000}

        with pytest.raises(ValueError, match="Unknown cleaning strategy"):
            await data_cleaner.clean_data(data, "unknown_strategy")


class TestDataQualityIntegration:
    """数据质量监控集成测试"""

    @pytest.fixture
    def quality_system(self):
        """创建完整的质量监控系统"""
        rule_engine = MockQualityRuleEngine()
        quality_monitor = MockQualityMonitor(rule_engine)
        data_cleaner = MockDataCleaner()

        # 注册质量规则
        rules = [
            QualityRule(
                rule_id="completeness_001",
                name="Data Completeness",
                rule_type=QualityRuleType.COMPLETENESS,
                description="Check data completeness",
                condition="null_rate < 0.05",
                threshold=0.95,
            ),
            QualityRule(
                rule_id="accuracy_001",
                name="Data Accuracy",
                rule_type=QualityRuleType.ACCURACY,
                description="Check data accuracy",
                condition="accuracy_rate >= 0.90",
                threshold=0.90,
            ),
            QualityRule(
                rule_id="uniqueness_001",
                name="Data Uniqueness",
                rule_type=QualityRuleType.UNIQUENESS,
                description="Check data uniqueness",
                condition="duplicate_rate < 0.02",
                threshold=0.98,
            ),
        ]

        for rule in rules:
            rule_engine.register_rule(rule)

        return {
            "rule_engine": rule_engine,
            "quality_monitor": quality_monitor,
            "data_cleaner": data_cleaner,
        }

    @pytest.mark.asyncio
    async def test_end_to_end_quality_workflow(self, quality_system):
        """测试端到端质量监控工作流"""
        quality_system["rule_engine"]
        quality_monitor = quality_system["quality_monitor"]
        data_cleaner = quality_system["data_cleaner"]

        # 1. 原始数据质量检查
        original_data = {
            "total_records": 1000,
            "null_records": 100,  # 10% null
            "correct_records": 800,  # 80% accuracy
            "unique_records": 950,  # 95% uniqueness
            "duplicate_records": 50,
        }

        initial_report = await quality_monitor.check_quality("test_dataset", original_data)
        assert initial_report.quality_level in [QualityLevel.POOR, QualityLevel.FAIR]
        assert len(initial_report.issues) > 0

        # 2. 数据清洗
        # 填充缺失值
        fill_result = await data_cleaner.clean_data(original_data, "fill_missing")
        assert fill_result["filled_records"] == 100

        # 去除重复数据
        dedup_result = await data_cleaner.clean_data(original_data, "remove_duplicates")
        assert dedup_result["duplicate_records"] == 50

        # 3. 清洗后数据质量检查
        cleaned_data = {
            "total_records": 950,  # 去重后
            "null_records": 0,  # 填充后
            "correct_records": 900,  # 改善后
            "unique_records": 950,  # 去重后
        }

        final_report = await quality_monitor.check_quality("test_dataset", cleaned_data)
        assert final_report.overall_score > initial_report.overall_score
        assert final_report.quality_level.value != QualityLevel.CRITICAL.value

        # 4. 验证改善效果
        assert len(final_report.issues) < len(initial_report.issues)
        assert final_report.overall_score >= 0.9

    @pytest.mark.asyncio
    async def test_quality_monitoring_with_alerts(self, quality_system):
        """测试带告警的质量监控"""
        quality_monitor = quality_system["quality_monitor"]

        # 开始监控
        job_id = quality_monitor.start_monitoring(
            dataset_id="critical_dataset",
            rules=["completeness_001", "accuracy_001", "uniqueness_001"],
        )

        # 模拟质量问题数据
        problematic_data = {
            "total_records": 1000,
            "null_records": 400,  # 40% null - 严重问题
            "correct_records": 500,  # 50% accuracy - 严重问题
            "unique_records": 700,  # 70% uniqueness - 问题
        }

        # 执行质量检查
        report = await quality_monitor.check_quality("critical_dataset", problematic_data)

        # 验证报告
        assert report.quality_level == QualityLevel.CRITICAL
        assert len(report.issues) >= 2  # 至少有完整性和准确性问题

        # 触发告警
        await quality_monitor.trigger_alert(report)

        # 验证告警
        assert len(quality_monitor.alerts) == 1
        alert = quality_monitor.alerts[0]
        assert alert["severity"] == "high"
        assert alert["dataset_id"] == "critical_dataset"

        # 停止监控
        quality_monitor.stop_monitoring(job_id)
        assert quality_monitor.monitoring_jobs[job_id]["status"] == "stopped"

    @pytest.mark.asyncio
    async def test_multi_dataset_quality_monitoring(self, quality_system):
        """测试多数据集质量监控"""
        quality_monitor = quality_system["quality_monitor"]

        datasets = {
            "dataset_a": {
                "total_records": 1000,
                "null_records": 20,
                "correct_records": 950,
                "unique_records": 980,
            },
            "dataset_b": {
                "total_records": 500,
                "null_records": 50,
                "correct_records": 400,
                "unique_records": 480,
            },
            "dataset_c": {
                "total_records": 2000,
                "null_records": 200,
                "correct_records": 1600,
                "unique_records": 1900,
            },
        }

        reports = {}
        for dataset_id, data in datasets.items():
            report = await quality_monitor.check_quality(dataset_id, data)
            reports[dataset_id] = report

            # 如果质量差，触发告警
            if report.quality_level in [QualityLevel.POOR, QualityLevel.CRITICAL]:
                await quality_monitor.trigger_alert(report)

        # 验证结果
        assert len(reports) == 3
        assert reports["dataset_a"].quality_level in [QualityLevel.EXCELLENT, QualityLevel.GOOD]
        assert reports["dataset_b"].quality_level in [QualityLevel.POOR, QualityLevel.FAIR]
        assert reports["dataset_c"].quality_level in [QualityLevel.POOR, QualityLevel.FAIR]

        # 验证告警数量
        assert len(quality_monitor.alerts) >= 1  # 至少dataset_b会触发告警

    def test_quality_rule_configuration(self, quality_system):
        """测试质量规则配置"""
        rule_engine = quality_system["rule_engine"]

        # 测试规则启用/禁用
        rule = rule_engine.get_rule("completeness_001")
        assert rule.enabled is True

        # 禁用规则
        rule.enabled = False
        rule_engine.register_rule(rule)  # 重新注册

        updated_rule = rule_engine.get_rule("completeness_001")
        assert updated_rule.enabled is False

        # 测试规则阈值调整
        accuracy_rule = rule_engine.get_rule("accuracy_001")
        original_threshold = accuracy_rule.threshold

        accuracy_rule.threshold = 0.85  # 降低阈值
        rule_engine.register_rule(accuracy_rule)

        updated_accuracy_rule = rule_engine.get_rule("accuracy_001")
        assert updated_accuracy_rule.threshold == 0.85
        assert updated_accuracy_rule.threshold != original_threshold

    @pytest.mark.asyncio
    async def test_quality_trend_analysis(self, quality_system):
        """测试质量趋势分析"""
        quality_monitor = quality_system["quality_monitor"]

        # 模拟一周的数据质量变化
        daily_data = [
            {
                "total_records": 1000,
                "null_records": 50,
                "correct_records": 900,
                "unique_records": 950,
            },
            {
                "total_records": 1000,
                "null_records": 60,
                "correct_records": 890,
                "unique_records": 940,
            },
            {
                "total_records": 1000,
                "null_records": 80,
                "correct_records": 870,
                "unique_records": 920,
            },
            {
                "total_records": 1000,
                "null_records": 100,
                "correct_records": 850,
                "unique_records": 900,
            },
            {
                "total_records": 1000,
                "null_records": 120,
                "correct_records": 830,
                "unique_records": 880,
            },
            {
                "total_records": 1000,
                "null_records": 90,
                "correct_records": 860,
                "unique_records": 910,
            },
            {
                "total_records": 1000,
                "null_records": 70,
                "correct_records": 880,
                "unique_records": 930,
            },
        ]

        daily_reports = []
        for i, data in enumerate(daily_data):
            report = await quality_monitor.check_quality(f"trend_dataset_day_{i + 1}", data)
            daily_reports.append(report)

        # 分析趋势
        scores = [report.overall_score for report in daily_reports]

        # 验证质量变化趋势
        assert len(scores) == 7

        # 前5天质量下降
        assert scores[4] < scores[0]  # 第5天比第1天差

        # 后2天质量回升
        assert scores[6] > scores[4]  # 第7天比第5天好

        # 验证质量等级变化
        levels = [report.quality_level for report in daily_reports]
        assert len(set(levels)) > 1  # 质量等级有变化


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
