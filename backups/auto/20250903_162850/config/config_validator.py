import json
import os
import re

from datetime import datetime
from typing import Any, Dict, Tuple

# 导入自定义异常类
from core.exceptions import handle_exception

# 直接导入logger模块，避免循环导入
from core.logging.log_config import get_logger


class ConfigValidator:
"""配置验证器与版本管理器"""

    def __init__(self):
        self.logger = get_logger("ConfigValidator")
        self.valid_log_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        self.mongo_uri_pattern = re.compile(
r"^mongodb://(?:[a-zA-Z0-9]+:[a-zA-Z0-9]+@)?[a-zA-Z0-9.-]+:[0-9]+/[a-zA-Z0-9_]+$"
)

        # 配置版本信息
        self.current_version = "1.0.0"
        self.version_history_file = os.path.join(os.path.dirname(__file__), "config_version_history.json")

        # 确保版本历史文件存在
        if not os.path.exists(self.version_history_file):
            with open(self.version_history_file, "w", encoding="utf-8") as f:
                json.dump([], f, ensure_ascii=False, indent=2)

                def validate_backtest_config(self, config: Dict[str, Any]) -> bool:
"""专用于回测配置的轻量校验，匹配 backtest_config_template.json 结构。
仅返回布尔值以兼容调用方。
"""
                    try:
errors.append("缺少或无效的 backtest 配置")
                        else:
                            # 必填字段
                            for k in ["initial_capital", "start_date", "end_date"]:
                                if k not in backtest:
errors.append(f"backtest 配置缺少必填字段: {k}")

                                    # 类型与取值范围
                                    if "initial_capital" in backtest and not isinstance(backtest["initial_capital"], (int, float)):
errors.append("initial_capital 必须为数值类型")
                                        if "commission_rate" in backtest and not (0 <= backtest["commission_rate"] < 1):
errors.append("commission_rate 必须在[0,1) 区间")
                                            if "slippage_rate" in backtest and not (0 <= backtest["slippage_rate"] < 1):
errors.append("slippage_rate 必须在[0,1) 区间")
                                                if "max_workers" in backtest and not (
isinstance(backtest["max_workers"], int) and backtest["max_workers"] > 0
):
errors.append("max_workers 必须是正整数")
                                                        if "cache_data" in backtest and not isinstance(backtest["cache_data"], bool):
errors.append("cache_data 必须为布尔类型")

                                                            # 日期格式与先后
                                                            try:
errors.append("end_date 不能早于 start_date")
                                                                    except Exception:
errors.append("start_date/end_date 日期格式应为 YYYY-MM-DD")

                                                                        # 风险管理（可选）
errors.append("risk_level 必须在 1-5 之间的整数")
                                                                            if "max_position_per_stock" in risk and not (0 < risk["max_position_per_stock"] <= 1):
errors.append("max_position_per_stock 必须在 (0,1] 区间")
                                                                                for k in ["max_drawdown_limit", "value_at_risk", "stop_loss_threshold", "take_profit_threshold"]:
                                                                                    if k in risk and not (0 <= risk[k] < 1):
errors.append(f"{k} 必须在 [0,1) 区间")

                                                                                        # 策略（可选，注意此处为单数 strategy）
errors.append("strategy 节点必须为对象")
                                                                                        else:
                                                                                            if "name" in strategy and not isinstance(strategy["name"], str):
errors.append("strategy.name 必须为字符串")
                                                                                                if "parameters" in strategy and not isinstance(strategy["parameters"], dict):
errors.append("strategy.parameters 必须为对象")
                                                                                                    if "optimization" in strategy and not isinstance(strategy["optimization"], dict):
errors.append("strategy.optimization 必须为对象")

                                                                                                        # 报告（可选）
errors.append("reporting.output_dir 必须为字符串")
                                                                                                            for k in ["generate_plots", "save_detailed_trades"]:
                                                                                                                if k in reporting and not isinstance(reporting[k], bool):
errors.append(f"reporting.{k} 必须为布尔类型")
                                                                                                                    if "plot_types" in reporting:
errors.append("reporting.plot_types 必须为字符串列表")

                                                                                                                            if errors:
                                                                                                                                for e in errors:
self.logger.error(e)
return False
return True
                                                                                                                                    except Exception as e:
                                                                                                                                        handle_exception(e, self.logger, additional_context={"action": "validate_backtest_config"})
return False

                                                                                                                                        def validate_config(self, config: Dict[str, Any]) -> Tuple[bool, list]:
"""验证配置的有效性
:param config: 配置字典
:return: (是否有效, 错误信息列表)
"""
errors.append(f"配置版本不匹配: {config_version}，当前版本: {self.current_version}")

                                                                                                                                                # 验证日志级别
errors.append("log_level missing")
                                                                                                                                                elif log_level not in self.valid_log_levels:
errors.append(f"无效的日志级别: {log_level}, 有效选项: {', '.join(self.valid_log_levels)}")

                                                                                                                                                    # 验证Redis配置
                                                                                                                                                    if not isinstance(config.get("redis"), dict):
errors.append("Redis配置无效或缺失")
                                                                                                                                                    else:
                                                                                                                                                        if not config["redis"].get("host") or not isinstance(config["redis"]["host"], str):
errors.append(f"无效的Redis主机: {config['redis'].get('host')}")
                                                                                                                                                            if (
not isinstance(config["redis"].get("port"), int)
                                                                                                                                                                or config["redis"]["port"] <= 0
or config["redis"]["port"] > 65535
):
errors.append(f"无效的Redis端口: {config['redis'].get('port')}")

                                                                                                                                                                    # 验证MongoDB配置
                                                                                                                                                                    if not isinstance(config.get("mongodb"), dict):
errors.append("MongoDB配置无效或缺失")
                                                                                                                                                                    else:

errors.append(f"无效的MongoDB连接信息: {mongo_uri}")

                                                                                                                                                                            # 验证Tushare Token
                                                                                                                                                                            if not config.get("data_sources", {}).get("tushare", {}).get("api_key"):
self.logger.warning("Tushare API Key为空，可能导致数据获取失败")
                                                                                                                                                                            elif len(config["data_sources"]["tushare"]["api_key"]) < 32:
errors.append(f"Tushare API Key长度不足: {len(config['data_sources']['tushare']['api_key'])}, 应为32位以上")

                                                                                                                                                                                return len(errors) == 0, errors

                                                                                                                                                                                def validate_and_fix_config(self, config: Dict[str, Any]) -> Tuple[bool, list, Dict[str, Any]]:
"""验证并尝试修复配置
:param config: 配置字典
:return: (是否有效, 错误信息列表, 修复后的配置)
"""
                                                                                                                                                                                    try:
                                                                                                                                                                                        # 检查并升级配置版本
self.logger.info(f"正在将配置从版本 {config_version} 升级到 {self.current_version}")
                                                                                                                                                                                            is_valid, errors = self.validate_config(config)
                                                                                                                                                                                                fixed_config["log_level"] = "INFO"
self.logger.warning("修复无效的日志级别为 'INFO'")

                                                                                                                                                                                                # 重新验证修复后的配置
                                                                                                                                                                                                is_valid, errors = self.validate_config(fixed_config)

                                                                                                                                                                                                # 记录版本历史
                                                                                                                                                                                                if is_valid:
self._record_version_history(fixed_config)

return is_valid, errors, fixed_config
                                                                                                                                                                                                    except Exception as e:
handle_exception(
e,
self.logger,
)
return False, [str(e)], config.copy()

                                                                                                                                                                                                        def _upgrade_config(self, config: Dict[str, Any], from_version: str) -> Dict[str, Any]:
"""升级配置到最新版本
:param config: 配置字典
:param from_version: 原始版本
:return: 升级后的配置字典
"""
                                                                                                                                                                                                            # 设置当前版本
                                                                                                                                                                                                            config["version"] = self.current_version

                                                                                                                                                                                                            # 处理不同版本的升级逻辑
                                                                                                                                                                                                            if from_version == "0.0.0":
                                                                                                                                                                                                                # 从0.0.0升级到1.0.0
                                                                                                                                                                                                                # 重构数据库配置
                                                                                                                                                                                                                if "mongo_uri" in config:
                                                                                                                                                                                                                    # 解析旧的mongo_uri
                                                                                                                                                                                                                    try:
                                                                                                                                                                                                                        # 简单解析，实际应用中可能需要更复杂的解析

                                                                                                                                                                                                                        config["mongodb"] = {"host": host, "port": int(port), "database": database}
del config["mongo_uri"]
                                                                                                                                                                                                                        except Exception as e:
self.logger.error(f"解析MongoDB URI失败: {e}")
                                                                                                                                                                                                                            config["mongodb"] = {"host": "localhost", "port": 27017, "database": "trading_system"}
                                                                                                                                                                                                                        else:
                                                                                                                                                                                                                            config["mongodb"] = {"host": "localhost", "port": 27017, "database": "trading_system"}

return config

                                                                                                                                                                                                                            def _record_version_history(self, config: Dict[str, Any]) -> None:
"""记录配置版本历史
:param config: 配置字典
"""
                                                                                                                                                                                                                                try:
                                                                                                                                                                                                                                    # 读取现有历史
                                                                                                                                                                                                                                    with open(self.version_history_file, encoding="utf-8") as f:
"version": self.current_version,
"config_summary": {
"log_level": config.get("log_level"),
"default_strategy": config.get("strategies", {}).get("default"),
},
}

                                                                                                                                                                                                                                        # 添加新记录

                                                                                                                                                                                                                                        # 只保留最近10条记录

                                                                                                                                                                                                                                            # 保存历史
                                                                                                                                                                                                                                            with open(self.version_history_file, "w", encoding="utf-8") as f:
                                                                                                                                                                                                                                                json.dump(history, f, ensure_ascii=False, indent=2)

self.logger.info(f"已记录配置版本历史: {self.current_version}")
                                                                                                                                                                                                                                                except Exception as e:
self.logger.error(f"记录配置版本历史时出错: {e}")


                                                                                                                                                                                                                                                    # 测试代码
                                                                                                                                                                                                                                                    if __name__ == "__main__":
from env_loader import config

print(f"当前配置版本: {config.get('version', '未知')}")

                                                                                                                                                                                                                                                        if is_valid:
print("配置验证通过!")
                                                                                                                                                                                                                                                        else:
print("配置验证失败!")
                                                                                                                                                                                                                                                            for error in errors:
print(f"- {error}")

                                                                                                                                                                                                                                                                # 测试修复功能
print("\n尝试修复配置...")
                                                                                                                                                                                                                                                                is_valid, errors, fixed_config = validator.validate_and_fix_config(config)
                                                                                                                                                                                                                                                                if is_valid:
print("配置修复成功!")
print(f"修复后的配置版本: {fixed_config.get('version', '未知')}")
                                                                                                                                                                                                                                                                else:
print("配置修复失败!")
                                                                                                                                                                                                                                                                    for error in errors:
print(f"- {error}")
