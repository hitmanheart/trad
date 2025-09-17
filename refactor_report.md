# 异常处理重构报告

重构时间: 2025-09-07 13:41:44.704933

已重构文件数量: 5

## 已重构文件列表

- trad_data/data_mapper.py
- strategies/strategy_manager.py
- core/base/unified_base_manager.py
- core/position_sizing/sizer_engines.py
- trad_data/sources/baostock/baostock_loader.py

## 重构内容
- 将重复的try-except模式替换为统一的异常处理框架
- 添加了场景化的异常处理装饰器
- 使用上下文管理器提供更好的异常追踪
- 统一了异常处理策略和审计日志
