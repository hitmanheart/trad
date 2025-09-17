# Catalog构建刷新周期系统测试报告

生成时间: 2025-09-13 08:44:28

## 总体统计

- 总测试数: 5
- 通过: 2
- 失败: 3
- 成功率: 40.0%

## UNIT测试

- 通过: 2
- 失败: 3

### 错误详情

- tests/config/test_path_manager_unified.py: 2025-09-13 08:44:04,776 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,911 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,915 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,920 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,924 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,955 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,960 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,991 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,996 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:04,997 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:05,012 - config.path_manager - INFO - 路径管理器初始化完成: {'project_root': '/app', 'in_docker': True, 'is_testing': True, 'data_dir': '/app/data/trad_data/unified', 'config_dir': '/app/config', 'log_dir': '/app/logs/test', 'model_dir': '/app/models/test', 'results_dir': '/app/results/test'}
2025-09-13 08:44:05,021 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:05,025 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:05,031 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:05,035 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:05,064 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:05,068 - config.path_manager - INFO - 路径管理器已重置
2025-09-13 08:44:05,078 - config.path_manager - INFO - 路径管理器初始化完成: {'project_root': '/app', 'in_docker': True, 'is_testing': False, 'data_dir': '/app/data/trad_data/unified', 'config_dir': '/app/config', 'log_dir': '/app/logs', 'model_dir': '/app/models', 'results_dir': '/app/results'}
2025-09-13 08:44:05,104 - config.path_manager - INFO - 路径管理器已重置

- tests/services/test_gap_analysis_service.py: 2025-09-13 08:44:11,402 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:11,425 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:11,425 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:11,428 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:11,429 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:11,431 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:11,432 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:11,432 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:11,433 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:11,433 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:11,438 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:11,439 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:11,439 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:11,440 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:11,440 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:11,441 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:11,442 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:11,443 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:11,444 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:11,444 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:11,445 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:11,445 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:11,453 - StockPoolFileCache - INFO - 股票池文件缓存初始化完成，缓存目录: /app/cache/stock
2025-09-13 08:44:11,458 - BaselineResultCache - INFO - BaselineResultCache初始化: 文件TTL=24h, 内存TTL=2h
2025-09-13 08:44:11,459 - DataBaselineService - INFO - DataBaselineService 初始化完成
2025-09-13 08:44:11,491 - config.path_manager - INFO - 路径管理器初始化完成: {'project_root': '/app', 'in_docker': True, 'is_testing': True, 'data_dir': '/app/data/trad_data/unified', 'config_dir': '/app/config', 'log_dir': '/app/logs/test', 'model_dir': '/app/models/test', 'results_dir': '/app/results/test'}
2025-09-13 08:44:11,500 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:11,500 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:11,514 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:11,515 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:11,515 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:11,517 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:11,518 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:11,519 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:11,520 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:11,520 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:11,521 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:11,521 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:11,526 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:11,527 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:11,527 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:11,536 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:11,536 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,164 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,166 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,166 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,168 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,169 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,170 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,171 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,171 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,172 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,172 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,176 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,177 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,177 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,186 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,186 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,195 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,196 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,196 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,197 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,198 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,199 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,201 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,201 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,202 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,202 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,206 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,207 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,207 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,215 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,215 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,335 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,336 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,336 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,338 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,339 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,340 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,342 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,342 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,343 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,343 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,348 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,349 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,349 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,358 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,358 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,367 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,368 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,368 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,370 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,371 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,372 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,373 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,373 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,374 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,374 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,378 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,379 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,379 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,388 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,388 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,396 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,397 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,397 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,399 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,401 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,402 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,403 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,403 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,404 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,404 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,408 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,409 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,409 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,418 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,418 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,471 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,472 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,472 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,473 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,474 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,475 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,476 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,476 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,477 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,477 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,482 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,483 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,483 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,492 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,492 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,499 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,500 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,500 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,502 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,503 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,504 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,505 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,505 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,506 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,506 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,510 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,511 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,511 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,520 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,520 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,523 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,524 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,524 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,525 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,527 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,528 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,529 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,529 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,530 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,530 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,535 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,536 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,536 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,544 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,544 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,552 - IndexListCache - INFO - 指数列表文件缓存初始化完成，缓存目录: /app/cache/index
2025-09-13 08:44:12,553 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,553 - StockPoolManager - INFO - 配置已更新: ['stock_pool']
2025-09-13 08:44:12,555 - apscheduler.scheduler - INFO - Adding job tentatively -- it will be properly scheduled when the scheduler starts
2025-09-13 08:44:12,556 - apscheduler.scheduler - INFO - Added job "StockPoolManager._auto_retry_task" to job store "default"
2025-09-13 08:44:12,557 - apscheduler.scheduler - INFO - Scheduler started
2025-09-13 08:44:12,558 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,558 - StockPoolManager - INFO - 股票池自动重试调度器已启动，间隔: 60分钟
2025-09-13 08:44:12,559 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,559 - StockPoolManager - INFO - StockPoolManager 初始化成功
2025-09-13 08:44:12,563 - services.universe_resolver - INFO - UniverseResolver使用数据源: tushare
2025-09-13 08:44:12,564 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,564 - UniverseResolver - INFO - UniverseResolver 初始化成功
2025-09-13 08:44:12,573 - GapAnalysisService - INFO - GapAnalysisService 初始化成功
2025-09-13 08:44:12,573 - GapAnalysisService - INFO - GapAnalysisService 初始化成功

- tests/core/data/test_catalog_refresh_service.py:
