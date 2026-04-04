# 文件路径：docs/architecture/SECRET_INVENTORY.md
# 文件名：SECRET_INVENTORY.md
# 文件职责：登记项目当前各类敏感密钥/凭证的消费者、存放位置、治理状态与后续动作，避免未来新增外部能力时再次散落。

# 密钥登记清单（Inventory）

## 结论小结

- 目标：把项目当前真实会影响外部访问权限、额度、身份的密钥做成一张总表，避免“以为已经纳管，实际还有漏网之鱼”。
- 为什么要做：密钥台账不清楚，最直接的后果是两类——一类是新功能接入时重复发明取值方式；另一类是旧入口没清干净，导致云端调用、数据下载、数据库连接在不同链路读到不同来源。
- 做完如何判断有没有用：看 3 件事——正式密钥是否都有登记、每个密钥是否有唯一读取入口、待整改项是否已经收敛到明确文件而不是一团模糊风险。

## 1）当前已登记密钥/敏感项

- `TUSHARE_TOKEN`
  - 用途：Tushare 数据下载、新闻加载、交易日历回退、诊断/探索工具
  - 正式消费者：
    - `trad_data/sources/tushare/tushare_config.py`
    - `trad_data/sources/tushare/tushare_loader.py`
    - `zservices/data/extensions/tushare_download_handler.py`
    - `news/loaders/tushare_news_loader.py`
    - `zservices/trading/calendar_service.py`
  - 工具消费者：
    - `tools/diagnostics/tushare_connection_check.py`
    - `tools/diagnostics/data_types_download_all_10_check.py`
    - `tools/diagnostics/mode_b_data_types_check.py`
    - `tools/checks/check_tushare_token.py`
    - `trad_data/tushare_explorer.py`
  - 正式来源：`Secret Provider -> TUSHARE_TOKEN`
  - 允许落盘：`.env` / 容器环境变量
  - 治理状态：已纳管

- `OPENAI_API_KEY`
  - 用途：OpenAI 官方调用
  - 正式消费者：
    - `zservices/utils/ai_assistant.py`
    - `aicommit/lightweight_gpt_client.py`
  - 正式来源：`Secret Provider -> OPENAI_API_KEY`
  - 允许落盘：`.env` / 容器环境变量
  - 治理状态：已纳管

- `CLOUD_REVIEW_*_API_KEY`
  - 用途：Cloud Review 多 provider 云端归因
  - 正式消费者：
    - `zservices/review/cloud_review_provider_config_service.py`
    - `zservices/review/cloud_review_auto_service.py`
    - `zui/pages/cloud_review_settings_page.py`
  - 运行期引用文件：`runtime_data/system/cloud_review_provider_config.json`
  - 正式来源：`Secret Provider -> api_key_env`
  - 允许落盘：`.env` / 容器环境变量
  - 治理状态：已纳管

- `TRAD_MONGO_URI`
  - 用途：Mongo 连接串
  - 正式消费者：
    - `zinfra/config/mongo_settings.py`
    - `zapi/adapters/mongo_persistence.py`
    - `zinfra/persistence/mongodb_model_persistence.py`
    - `zservices/jobs/task_queue_manager.py`
  - 正式来源：`mongo_settings -> TRAD_MONGO_URI`
  - 允许落盘：`.env` / 容器环境变量
  - 治理状态：敏感项已纳入治理，但不走 `Secret Provider`

- `TRAD_MONGO_DB_NAME`
  - 用途：Mongo 库名
  - 正式消费者：同 `TRAD_MONGO_URI` 系列连接逻辑
  - 正式来源：环境变量
  - 治理状态：配置项，非核心 secret

- `TRAD_REDIS_HOST / TRAD_REDIS_PORT / TRAD_REDIS_DB`
  - 用途：Redis 连接
  - 正式消费者：`zinfra/config/redis_settings.py` 及其调用链
  - 正式来源：环境变量
  - 治理状态：配置项，默认不按 secret 管理

## 2）测试/诊断环境敏感项

- `MONGO_ROOT_PASSWORD`
  - 用途：`docker-compose.test.yml` 测试 Mongo root 密码
  - 治理状态：测试环境敏感项，未进入正式业务密钥体系

- `MONGO_EXPRESS_PASSWORD`
  - 用途：`docker-compose.test.yml` 测试管理界面密码
  - 治理状态：测试环境敏感项，未进入正式业务密钥体系

## 3）当前未形成正式消费者的候选项

- `ANTHROPIC_API_KEY`
  - 当前状态：只在历史修复文档中出现，未发现正式代码消费者
  - 结论：暂不纳入首批正式密钥，但未来如接入 Anthropic 官方直连，必须先更新本文档与 `.env.example`

## 4）当前治理状态总览

- 已纳管：
  - `TUSHARE_TOKEN`
  - `OPENAI_API_KEY`
  - `CLOUD_REVIEW_*_API_KEY`

- 已按敏感连接项治理：
  - `TRAD_MONGO_URI`

- 测试环境专用：
  - `MONGO_ROOT_PASSWORD`
  - `MONGO_EXPRESS_PASSWORD`

- 待未来接入时再登记：
  - `ANTHROPIC_API_KEY`
  - 其他新增第三方云 AI / 数据源密钥

## 5）当前剩余纪律

- 未来新增任何外部云 AI，必须先更新：
  - `docs/architecture/SECRET_GOVERNANCE.md`
  - 本文档
  - `.env.example`
- Cloud Review UI 当前只管理 provider profile 的引用信息，不直接保存真实 API Key。
- 若删除某个 Cloud Review profile，只会删除运行期引用；`.env` / 容器环境中的真实值需按环境管理流程单独清理。
