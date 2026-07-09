# 日志治理契约

- **目标**
  - 统一项目日志入口、日志目录、日志清理口径与 Docker 容器日志限额。
  - 避免`不同模块各写一套日志器、各占一片目录、长期不清理`的脑裂治理。

- **正式唯一入口**
  - Python 代码正式统一入口：`zinfra/logging/log_config.py`
  - 兼容导入面：
    - `zinfra/logging/__init__.py`
  - 兼容层职责只允许：`re-export / alias / simple delegation`
  - 兼容层禁止：新增第二套日志规则、静默吞异常、追加第二套 handler 策略
  - 已退役导入面（2026-04-26）：`zservices/monitoring/logging/log_config.py`、`zservices/monitoring/logging/__init__.py`

- **正式目录**
  - 应用日志：`logs/app/app.log`
  - 审计日志：`logs/audit/governance_audit.log`
  - 临时研究日志：`runtime_data/tmp/logs/`
  - 历史旧路径 `logs/app.log`、`logs/governance_audit.log` 已退役；若未来再次出现，视为偏离正式治理口径

- **正式 API**
  - `configure_logging(...)`：初始化 root logger
  - `ensure_logging_configured(...)`：幂等确认日志已就绪
  - `get_logger(name, level=None)`：获取正式应用 logger
  - `get_audit_logger(logger_name="governance_audit", level=None)`：获取正式审计 logger
  - `purge_log_artifacts(base_dir=None)`：清理超期日志类产物

- **调用纪律**
  - 进程级入口必须先调用 `configure_logging()`，再创建模块 logger
  - 业务模块一律通过 `get_logger(...)` 或 `get_audit_logger(...)` 获取 logger
  - 例外：受 Import Linter 训练域隔离约束的 `strategies/ai_traders/**` 不得依赖 `zinfra`，只允许使用 `logging.getLogger(__name__)` 获取模块 logger；正式日志 handler 初始化仍由进程级入口负责
  - 禁止业务模块自行 new 第二套 root handler / rotating handler
  - 需要额外文件 handler 的场景，必须先评估是否属于正式目录；研究/临时产物优先落到 `runtime_data/tmp/logs/`

- **自动清理口径**
  - `logs/app/app.log.*`：默认保留 `14` 天
  - `logs/audit/governance_audit.log.*`：默认保留 `30` 天
  - `runtime_data/tmp/**/*.log`：默认保留 `7` 天
  - `temp/**/*.log`：默认保留 `7` 天
  - `reports/*.log`：默认保留 `14` 天
  - `tests/.logs/**/*.log`：默认保留 `7` 天
  - 当前统一由 `zservices/jobs/data_update_scheduler/__main__.py` 每日 best-effort 触发

- **Docker 日志口径**
  - Compose 服务统一使用 `json-file`
  - 正式限额：
    - `max-size: 20m`
    - `max-file: 5`
  - 人话：容器标准输出日志最多保留约 `100MB`/服务，防止 Docker 自己把磁盘吃满
  - 注意：Compose 改完后，必须 `recreate` 容器才会真正生效

- **正式验证命令**
  - 定点单测：
    - `docker compose --project-directory G:\gp\trad -f G:\gp\trad\docker-compose.yml exec -T app sh -lc "cd /app && pytest -q -o addopts='' tests/unit/zinfra/test_logging_governance.py"`
  - 静态编译：
    - `docker compose --project-directory G:\gp\trad -f G:\gp\trad\docker-compose.yml exec -T app sh -lc "cd /app && python -m py_compile zinfra/logging/log_config.py app.py web_ui.py zservices/jobs/data_update_scheduler/__main__.py zapi/main.py strategies/risk/risk_manager.py"`

- **验收标准**
  - 入口进程启动后，`logs/app/app.log` 能持续写入
  - 风险治理审计能写入 `logs/audit/governance_audit.log`
  - 重复调用 `configure_logging()/get_logger()` 不会重复挂同类 handler
  - 调度器每日清理会删除过期临时日志，但不会误删正式 base log
  - Docker 容器重建后，`docker inspect` 能看到 `json-file + 20m * 5` 限额
