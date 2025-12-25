#!/usr/bin/env python3
"""架构监控脚本
定期运行架构检查,生成趋势报告,监控架构健康度变化
1. 定期 import-linter 检查
2. 定期复杂度分析
3. 生成架构健康度趋势报告
4. 发送架构健康度预警报告
"""

import json
import logging
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

# 添加项目根目录到Python路径
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from zcore.domain.kernel.exception_handler import ExceptionHandlingStrategy, exception_handler
from zinfra.trace_context import TraceContext, with_trace

from zcore.domain.kernel.exceptions import TradingSystemError
from zcore.error_response import ErrorResponse
from zinfra.base.audit import generate_trace_id


class ArchitectureMonitor:
    """架构监控器"""

    def __init__(self, project_root: str = "."):
        self.project_root = Path(project_root)
        self.reports_dir = self.project_root / "reports"
        self.monitor_dir = self.reports_dir / "monitor"
        self.monitor_dir.mkdir(parents=True, exist_ok=True)

        # 配置日志记录器
        self.logger = logging.getLogger("architecture_monitor")
        self.logger.setLevel(logging.INFO)

        # 确保trace_id 上下文
        if not TraceContext.get_trace_id():
            TraceContext.set_trace_id(generate_trace_id())

    @with_trace()
    def run_monitoring_cycle(self) -> dict[str, Any]:
        """运行一轮完整的监控周期"""
        print("开始架构监控周期...")

        # 运行各项检查
        results = {
            "timestamp": datetime.now().isoformat(),
            "import_linter": self._run_import_linter(),
            "complexity_analysis": self._run_complexity_analysis(),
            "architecture_report": self._run_architecture_report(),
            "health_score": 0,
            "alerts": [],
        }

        # 计算健康度评分
        results["health_score"] = self._calculate_health_score(results)

        # 生成警报
        results["alerts"] = self._generate_alerts(results)

        # 保存监控结果
        monitor_file = self.monitor_dir / f"monitor_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        with open(monitor_file, "w", encoding="utf-8") as f:
            json.dump(results, f, indent=2, ensure_ascii=False)

        # 更新趋势数据
        self._update_trend_data(results)

        print(f"监控周期完成,结果保存至: {monitor_file}")
        print(f"架构健康度评分 {results['health_score']}/100")

        if results["alerts"]:
            print(f"发现 {len(results['alerts'])} 个警报")
            for alert in results["alerts"]:
                print(f" - {alert['level']}: {alert['message']}")

        return results

    def _run_import_linter(self) -> dict[str, Any]:
        """运行 import-linter 检查"""
        try:
            result = subprocess.run(
                ["lint-imports"],
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )
            return {
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "success": result.returncode == 0,
                "violation_count": self._count_violations(result.stdout),
            }
        except Exception as e:
            # 使用统一异常处理
            error_response = self._handle_architecture_exception(e, "import_linter_check")
            return {
                "exit_code": -1,
                "error": error_response.message,
                "success": False,
                "violation_count": 0,
                "trace_id": error_response.trace_id,
            }

    def _count_violations(self, output: str) -> int:
        """统计 import-linter 输出中的违规数量"""
        violation_count = 0
        lines = output.split("\n")
        for line in lines:
            if "imports" in line and "->" in line:
                violation_count += 1
        return violation_count

    def _run_complexity_analysis(self) -> dict[str, Any]:
        """运行复杂度分析"""
        try:
            result = subprocess.run(
                [sys.executable, "scripts/complexity_analyzer.py"],
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            # 尝试加载生成的复杂度报告
            complexity_dir = self.reports_dir / "complexity"
            if complexity_dir.exists():
                reports = list(complexity_dir.glob("complexity_report_*.json"))
                if reports:
                    latest_report = max(reports, key=lambda x: x.stat().st_mtime)
                    try:
                        with open(latest_report, encoding="utf-8") as f:
                            report_data = json.load(f)
                        return {
                            "exit_code": result.returncode,
                            "success": result.returncode == 0,
                            "report_data": report_data,
                        }
                    except Exception as file_error:
                        # 文件读取失败,记录但不中断主流程
                        self._handle_architecture_exception(file_error, "complexity_report_load")

            return {
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "success": result.returncode == 0,
            }
        except Exception as e:
            # 使用统一异常处理
            error_response = self._handle_architecture_exception(e, "complexity_analysis")
            return {
                "error": error_response.message,
                "success": False,
                "trace_id": error_response.trace_id,
            }

    def _run_architecture_report(self) -> dict[str, Any]:
        """运行架构报告生成"""
        try:
            result = subprocess.run(
                [sys.executable, "scripts/architecture_report.py"],
                check=False,
                capture_output=True,
                text=True,
                cwd=self.project_root,
            )

            # 尝试加载生成的架构报告
            arch_dir = self.reports_dir / "architecture"
            if arch_dir.exists():
                reports = list(arch_dir.glob("architecture_report_*.json"))
                if reports:
                    latest_report = max(reports, key=lambda x: x.stat().st_mtime)
                    try:
                        with open(latest_report, encoding="utf-8") as f:
                            report_data = json.load(f)
                        return {
                            "exit_code": result.returncode,
                            "success": True,
                            "report_data": report_data,
                        }
                    except Exception as file_error:
                        # 文件读取失败,记录但不中断主流程
                        self._handle_architecture_exception(file_error, "architecture_report_load")

            return {
                "exit_code": result.returncode,
                "stdout": result.stdout,
                "stderr": result.stderr,
                "success": result.returncode == 0,
            }
        except Exception as e:
            # 使用统一异常处理
            error_response = self._handle_architecture_exception(
                e,
                "architecture_report_generation",
            )
            return {
                "error": error_response.message,
                "success": False,
                "trace_id": error_response.trace_id,
            }

    def _calculate_health_score(self, results: dict[str, Any]) -> int:
        """计算架构健康度评分(0-100)"""
        score = 100

        # import-linter 违规扣分
        import_linter = results.get("import_linter", {})
        if import_linter.get("success"):
            # 无违规,满分
            pass
        else:
            violation_count = import_linter.get("violation_count", 0)
            # 每个违规扣2分,最多扣40分
            score -= min(violation_count * 2, 40)

        # 复杂度分析扣分
        complexity = results.get("complexity_analysis", {})
        if complexity.get("success") and complexity.get("report_data"):
            report_data = complexity["report_data"]

            # 高复杂度函数扣分
            complexity_data = report_data.get("cyclomatic_complexity", {})
            high_complexity = complexity_data.get("high_complexity", [])
            score -= min(len(high_complexity), 20)  # 最多扣20分

            # 高认知复杂度扣分
            cognitive_data = report_data.get("cognitive_complexity", {})
            high_cognitive = cognitive_data.get("high_cognitive", [])
            score -= min(len(high_cognitive) // 10, 15)  # 每10个扣1分,最多扣15分

            # 重复代码扣分
            duplicate_data = report_data.get("duplicate_code", {})
            duplicates = duplicate_data.get("total_duplicates", 0)
            score -= min(duplicates // 100, 15)  # 每100个重复扣1分,最多扣15分

        # 架构报告评分
        arch_report = results.get("architecture_report", {})
        if arch_report.get("success") and arch_report.get("report_data"):
            report_data = arch_report["report_data"]
            health_score = report_data.get("summary", {}).get("health_score", 100)
            # 使用架构报告健康度评分作为上限
            score = min(score, health_score)

        return max(0, score)  # 确保不低于0

    @exception_handler(
        "handle_architecture_exception",
        "architecture_monitor",
        strategy=ExceptionHandlingStrategy.FALLBACK,
        fallback_value=None,
    )
    def _handle_architecture_exception(self, e: Exception, operation_context: str) -> ErrorResponse:
        """统一架构监控异常处理

        Args:
            e: 捕获的异常
            operation_context: 操作上下文描述

        Returns:
            ErrorResponse: 统一错误响应对象

        """
        # 记录异常详细日志
        trace_id = TraceContext.get_or_create_trace_id()
        self.logger.error(
            f"架构监控异常 - {operation_context}: {e}",
            extra={
                "trace_id": trace_id,
                "operation_context": operation_context,
                "exception_type": type(e).__name__,
            },
            exc_info=True,
        )

        # 构建标准错误响应
        if isinstance(e, TradingSystemError):
            return ErrorResponse(
                error_code=e.error_code,
                message=e.message,
                details=e.details,
                trace_id=trace_id,
            )
        return ErrorResponse(
            error_code="SYSTEM_001",
            message=f"架构监控{operation_context}失败: {type(e).__name__}",
            details={
                "original_exception": str(e),
                "operation_context": operation_context,
            },
            trace_id=trace_id,
        )

    def _generate_alerts(self, results: dict[str, Any]) -> list[dict[str, Any]]:
        """生成警报"""
        alerts = []

        # 健康度评分警报
        health_score = results.get("health_score", 100)
        if health_score < 60:
            alerts.append(
                {
                    "level": "critical",
                    "type": "health_score",
                    "message": f"架构健康度评分过低: {health_score}/100",
                    "threshold": 60,
                    "current_value": health_score,
                },
            )
        elif health_score < 80:
            alerts.append(
                {
                    "level": "warning",
                    "type": "health_score",
                    "message": f"架构健康度评分偏低: {health_score}/100",
                    "threshold": 80,
                    "current_value": health_score,
                },
            )

        # import-linter 违规警报
        import_linter = results.get("import_linter", {})
        violation_count = import_linter.get("violation_count", 0)
        if violation_count > 20:
            alerts.append(
                {
                    "level": "critical",
                    "type": "architecture_violations",
                    "message": f"架构违规数量过多: {violation_count} 个",
                    "threshold": 20,
                    "current_value": violation_count,
                },
            )
        elif violation_count > 10:
            alerts.append(
                {
                    "level": "warning",
                    "type": "architecture_violations",
                    "message": f"架构违规数量偏多: {violation_count} 个",
                    "threshold": 10,
                    "current_value": violation_count,
                },
            )

        # 复杂度警报
        complexity = results.get("complexity_analysis", {})
        if complexity.get("success") and complexity.get("report_data"):
            report_data = complexity["report_data"]

            # 高复杂度函数警报
            complexity_data = report_data.get("cyclomatic_complexity", {})
            high_complexity = complexity_data.get("high_complexity", [])
            if len(high_complexity) > 50:
                alerts.append(
                    {
                        "level": "warning",
                        "type": "high_complexity",
                        "message": f"高复杂度函数过多: {len(high_complexity)} 个",
                        "threshold": 50,
                        "current_value": len(high_complexity),
                    },
                )

            # 重复代码警报
            duplicates = report_data.get("duplicate_code", {}).get("total_duplicates", 0)
            if duplicates > 1000:
                alerts.append(
                    {
                        "level": "warning",
                        "type": "duplicate_code",
                        "message": f"重复代码过多: {duplicates} 个",
                        "threshold": 1000,
                        "current_value": duplicates,
                    },
                )

        return alerts

    def _update_trend_data(self, results: dict[str, Any]):
        """更新趋势数据"""
        trend_file = self.monitor_dir / "trend_data.json"

        # 加载现有趋势数据
        trend_data = {"history": []}
        if trend_file.exists():
            try:
                with open(trend_file, encoding="utf-8") as f:
                    trend_data = json.load(f)
            except Exception as e:
                # 趋势数据文件损坏,记录异常但使用默认值
                self._handle_architecture_exception(e, "trend_data_load")

        # 添加新的数据点
        data_point = {
            "timestamp": results["timestamp"],
            "health_score": results["health_score"],
            "violation_count": results.get("import_linter", {}).get("violation_count", 0),
            "alert_count": len(results["alerts"]),
            "critical_alerts": len([a for a in results["alerts"] if a["level"] == "critical"]),
            "warning_alerts": len([a for a in results["alerts"] if a["level"] == "warning"]),
        }

        # 添加复杂度指标
        complexity = results.get("complexity_analysis", {})
        if complexity.get("success") and complexity.get("report_data"):
            report_data = complexity["report_data"]

            # 拆分长行以避免E501规范
            cyclomatic_data = report_data.get("cyclomatic_complexity", {})
            cognitive_data = report_data.get("cognitive_complexity", {})
            duplicate_data = report_data.get("duplicate_code", {})
            large_functions_data = report_data.get("large_functions", {})

            data_point.update(
                {
                    "high_complexity_functions": len(cyclomatic_data.get("high_complexity", [])),
                    "high_cognitive_functions": len(cognitive_data.get("high_cognitive", [])),
                    "duplicate_code_blocks": duplicate_data.get("total_duplicates", 0),
                    "large_functions": large_functions_data.get("total_large", 0),
                },
            )

        trend_data["history"].append(data_point)

        # 保留最近30天的数据
        cutoff_date = datetime.now() - timedelta(days=30)
        trend_data["history"] = [
            point
            for point in trend_data["history"]
            if datetime.fromisoformat(point["timestamp"]) > cutoff_date
        ]

        # 保存趋势数据
        with open(trend_file, "w", encoding="utf-8") as f:
            json.dump(trend_data, f, indent=2, ensure_ascii=False)

    def generate_trend_report(self) -> dict[str, Any]:
        """生成趋势报告"""
        trend_file = self.monitor_dir / "trend_data.json"

        if not trend_file.exists():
            return {"error": "没有趋势数据"}

        try:
            with open(trend_file, encoding="utf-8") as f:
                trend_data = json.load(f)
        except Exception as e:
            # 使用统一异常处理
            error_response = self._handle_architecture_exception(e, "trend_report_data_load")
            return {"error": f"加载趋势数据失败: {error_response.message}"}

        history = trend_data.get("history", [])
        if len(history) < 2:
            return {"error": "趋势数据不足"}

        # 计算趋势
        latest = history[-1]
        previous = history[-2] if len(history) > 1 else history[0]

        trend_report = {
            "timestamp": datetime.now().isoformat(),
            "period": {
                "start": history[0]["timestamp"],
                "end": history[-1]["timestamp"],
                "data_points": len(history),
            },
            "current_metrics": latest,
            "trends": {
                "health_score": {
                    "current": latest["health_score"],
                    "previous": previous["health_score"],
                    "change": latest["health_score"] - previous["health_score"],
                    "trend": (
                        "improving"
                        if latest["health_score"] > previous["health_score"]
                        else (
                            "declining"
                            if latest["health_score"] < previous["health_score"]
                            else "stable"
                        )
                    ),
                },
                "violation_count": {
                    "current": latest["violation_count"],
                    "previous": previous["violation_count"],
                    "change": latest["violation_count"] - previous["violation_count"],
                    "trend": (
                        "improving"
                        if latest["violation_count"] < previous["violation_count"]
                        else (
                            "declining"
                            if latest["violation_count"] > previous["violation_count"]
                            else "stable"
                        )
                    ),
                },
            },
            "summary": self._generate_trend_summary(history),
        }

        # 保存趋势报告
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        report_file = self.monitor_dir / f"trend_report_{timestamp}.json"
        with open(report_file, "w", encoding="utf-8") as f:
            json.dump(trend_report, f, indent=2, ensure_ascii=False)

        return trend_report

    def _generate_trend_summary(self, history: list[dict[str, Any]]) -> dict[str, Any]:
        """生成趋势摘要"""
        if len(history) < 2:
            return {}

        # 计算平均值和变化趋势
        health_scores = [point["health_score"] for point in history]
        violation_counts = [point["violation_count"] for point in history]

        return {
            "health_score": {
                "average": sum(health_scores) / len(health_scores),
                "min": min(health_scores),
                "max": max(health_scores),
                "trend_direction": (
                    "improving"
                    if health_scores[-1] > health_scores[0]
                    else "declining"
                    if health_scores[-1] < health_scores[0]
                    else "stable"
                ),
            },
            "violation_count": {
                "average": sum(violation_counts) / len(violation_counts),
                "min": min(violation_counts),
                "max": max(violation_counts),
                "trend_direction": (
                    "improving"
                    if violation_counts[-1] < violation_counts[0]
                    else "declining"
                    if violation_counts[-1] > violation_counts[0]
                    else "stable"
                ),
            },
            "overall_assessment": self._assess_overall_trend(history),
        }

    def _assess_overall_trend(self, history: list[dict[str, Any]]) -> str:
        """评估总体趋势"""
        if len(history) < 3:
            return "数据不足"

        recent_health = [point["health_score"] for point in history[-3:]]
        recent_violations = [point["violation_count"] for point in history[-3:]]

        health_improving = recent_health[-1] > recent_health[0]
        violations_improving = recent_violations[-1] < recent_violations[0]

        if health_improving and violations_improving:
            return "架构质量持续改善"
        if health_improving or violations_improving:
            return "架构质量有所改善"
        if not health_improving and not violations_improving:
            return "架构质量需要关注"
        return "架构质量保持稳定"


def main():
    """主函数"""
    import argparse

    parser = argparse.ArgumentParser(description="架构监控脚本")
    parser.add_argument(
        "--mode",
        choices=["monitor", "trend"],
        default="monitor",
        help="运行模式: monitor (监控) 或 trend (趋势报告)",
    )
    args = parser.parse_args()

    monitor = ArchitectureMonitor()

    if args.mode == "monitor":
        results = monitor.run_monitoring_cycle()
        return 1 if results.get("health_score", 0) < 60 else 0  # 健康度低于60时返回非零退出码
    if args.mode == "trend":
        trend_report = monitor.generate_trend_report()
        if "error" in trend_report:
            print(f"生成趋势报告失败: {trend_report['error']}")
            return 1
        print("趋势报告生成成功")
        print(f"总体评估: {trend_report.get('summary', {}).get('overall_assessment', '未知')}")
        return 0


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
