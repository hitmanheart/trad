import json
import os

from datetime import datetime

from core.logging.log_config import get_logger


class BacktestConfigLoader:
"""
    pass
回测配置加载器，负责加载和验证回测配置
"""

    def __init__(self, config_dir=None):
        self.logger = get_logger("backtest_config_loader")
        self.config_dir = config_dir or os.path.dirname(__file__)
        self.config_validator = ConfigValidator()
        self.default_config_path = os.path.join(self.config_dir, "backtest_config_template.json")

        def load_config(self, config_path=None):
"""
加载回测配置

Args:

Returns:
验证后的配置字典
"""
                    if config_path is None:
self.logger.info(f"使用默认配置: {config_path}")
                    else:
self.logger.info(f"加载配置: {config_path}")

                        if not os.path.exists(config_path):
self.logger.error(f"配置文件不存在: {config_path}")
return None

                            try:
                                with open(config_path) as f:
self.logger.error(f"加载配置文件失败: {e}")
return None

                                        # 验证配置
                                        if not self._validate_config(config):
self.logger.error("配置验证失败")
return None

                                            # 确保输出目录存在
                                            if "reporting" in config and "output_dir" in config["reporting"]:
                                                    os.makedirs(output_dir, exist_ok=True)

return config

                                                    def _validate_config(self, config):
"""
验证配置

Args:
config: 配置字典

Returns:
是否有效
"""
                                                                # 基本验证
                                                                if not isinstance(config, dict):
self.logger.error("配置必须是字典类型")
return False

                                                                    # 验证回测配置
                                                                    if "backtest" not in config:
self.logger.error("缺少回测配置")
return False

self.logger.error(f"回测配置缺少必填字段: {field}")
return False

                                                                                # 验证日期格式
                                                                                try:
datetime.strptime(backtest_config["start_date"], "%Y-%m-%d")
datetime.strptime(backtest_config["end_date"], "%Y-%m-%d")
                                                                                    except ValueError:
self.logger.error("日期格式无效，应为YYYY-MM-DD")
return False

                                                                                        # 验证风险配置
                                                                                        if "risk_management" in config:
self.logger.error("风险级别必须在1-5之间")
return False

                                                                                                # 验证仓位限制
                                                                                                if "max_position_per_stock" in risk_config and not (0 < risk_config["max_position_per_stock"] <= 1):
self.logger.error("单股最大仓位必须在0-1之间")
return False

                                                                                                    # 使用配置验证器进行更详细的验证
return self.config_validator.validate_backtest_config(config)

                                                                                                    def save_config(self, config, output_path):
"""
保存配置

Args:
config: 配置字典
output_path: 输出路径

Returns:
是否保存成功
"""
                                                                                                                try:
                                                                                                                    with open(output_path, "w") as f:
                                                                                                                        json.dump(config, f, ensure_ascii=False, indent=4)
self.logger.info(f"配置已保存至: {output_path}")
return True
                                                                                                                        except Exception as e:
self.logger.error(f"保存配置失败: {e}")
return False

                                                                                                                            def create_custom_config(self, base_config_path=None, **kwargs):
"""
创建自定义配置

Args:
base_config_path: 基础配置路径
**kwargs: 自定义参数

Returns:
自定义配置字典
"""
                                                                                                                                        # 加载基础配置
self.logger.error("加载基础配置失败")
return None

                                                                                                                                            # 更新配置
self._update_config(base_config, kwargs)

return base_config

                                                                                                                                            def _update_config(self, config, updates):
"""
更新配置

Args:
config: 配置字典
updates: 更新字典
"""
                                                                                                                                                    for key, value in updates.items():
                                                                                                                                                        if isinstance(value, dict) and key in config and isinstance(config[key], dict):
self._update_config(config[key], value)
                                                                                                                                                        else:
                                                                                                                                                            config[key] = value


                                                                                                                                                            if __name__ == "__main__":
                                                                                                                                                                # 测试配置加载器
                                                                                                                                                                if config:
print("配置加载成功")
                                                                                                                                                                    print(json.dumps(config, ensure_ascii=False, indent=2))
