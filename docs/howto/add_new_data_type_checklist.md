# 新增数据类型工作清单

> 适用范围：本项目后续新增任意 `DataType`
> 目标：避免“能下载但没控频、能初始化但没日更、能落盘但没消费者、能跑宿主机但没做 Docker 正式验证”这类半接入假能力
> 更新时间：2026-03-13

## 1. 我们想做什么（目标）

- 把一个新数据类型，沿**正式主链**接完整：
  - `DataType`
  - `config/data_download_config.py`
  - `zservices/data/core/unified_storage_layout.py`
  - `zservices/data/core/metadata_manager.py`
  - `zservices/data/extensions/tushare_download_handler.py`
  - `zservices/data/core/unified_download_core.py`
  - `zservices/data/data_download_web_service.py`
  - `scheduler / UI / consumers / preflight / docs / tests`

## 2. 为什么要做（贴近炒股赚钱）

- 新数据如果只接一半，最直接后果不是“代码不优雅”，而是：
  - 下载看起来成功，实际因为频控漏接，数据缺口一大片；
  - UI 能点初始化，但每天不会自动更新，训练几天后就吃旧数据；
  - 数据能落盘，但消费者没接，等于白下；
  - 宿主机脚本能跑，但 Docker 正式链路没验证，生产照样掉链子。
- 这些问题最后都会变成：
  - 训练 observation 混日期、缺字段、缺 symbol；
  - 交易信号误判市场状态；
  - 回测和实盘口径不一致；
  - 影响收益、回撤和稳定性。

## 3. 做完如何判断有没有用（正式验收）

- 至少同时满足下面 8 条，才允许说“这个数据类型接完了”：
  - 能在 Docker 正式环境触发下载；
  - 正式频控已登记，不靠拍脑袋 sleep；
  - 落盘路径、文件名、metadata 都符合 SSOT；
  - UI 是否开放初始化下载，语义写清；
  - 是否纳入每日自动更新，口径写清；
  - 是否纳入“前一交易日 / 近几交易日缺口审计与自动补齐”，口径写清；
  - 至少有 1 个正式消费者或明确写“暂不消费”；
  - 相关 preflight / audit / coverage 口径已补；
  - 文档与 Docker 测试都已补齐。

## 4. 推荐工作顺序（最省心）

### Step A 业务语义先定死

- 必须先回答 6 个问题：
  - 这是什么业务数据？
  - 是按 `trade_date` 全市场快照，还是按 `symbol` 历史序列？
  - 默认是每日自动更新，还是仅初始化/按需补齐？
  - 是全市场范围，还是基础股票池/候选池范围？
  - 未来谁消费它？
  - 缺数据时是允许 best-effort，还是必须 fail-closed？

### Step B 类型与配置入表

- 文件：`share/types/business/data_types.py`
  - 新增 `DataType`
- 文件：`config/data_download_config.py`
  - 明确是否进入：
    - `DAILY_UPDATE_DATA_TYPES`
    - `MONTHLY_UPDATE_DATA_TYPES`
    - `QUARTERLY_UPDATE_DATA_TYPES`
    - `D_STAGE_REGISTERED_DATA_TYPES`
    - `D_STAGE_INITIAL_DOWNLOAD_SAFE_TYPES`
    - `D_STAGE_INITIAL_DOWNLOAD_OPTIONAL_TYPES`
  - 补：
    - `BATCH_API_CONFIG`
    - `STORAGE_MODE_CONFIG`
    - 注释中的业务语义

### Step C 路径与元数据 SSOT

- 文件：`zservices/data/core/unified_storage_layout.py`
  - 补目录映射
  - 补文件后缀映射
- 文件：`zservices/data/core/metadata_manager.py`
  - 确保该类型 metadata 能生成、读取、索引

### Step D 下载器与统一落盘

- 文件：`zservices/data/extensions/tushare_download_handler.py`
  - 补下载分支
  - 补重试逻辑
  - **若是低频接口，必须登记接口级独立频控**
- 文件：`zservices/data/core/unified_download_core.py`
  - 补 storage mode 分支
  - 补归一化
  - 补落盘与日期扫描

### Step E 正式入口与 UI

- 文件：`zservices/data/data_download_web_service.py`
  - 初始化下载是否开放
  - 每日更新是否纳入
  - symbol universe / 基础股票池口径是否明确
- 文件：`zui/pages/data_management_page_modules/simplified_download_tab.py`
  - 是否允许用户勾选
  - 文案是否明确“全市场 / 基础股票池 / 按需补齐”
  - 下载进行中按钮是否正确置灰

### Step F 消费者与门禁

- 至少检查：
  - `providers/*`
  - `trading_plan_generation_service.py`
  - `preflight/*`
  - `coverage audit / facts-only 报告`
- 若该数据在业务上属于“每个交易日都应产生日快照”的类型，还必须继续检查：
  - `zservices/preflight/raw_snapshot_coverage_audit_service.py`
  - `zservices/data/data_download_web_service.py::repair_recent_required_open_day_snapshot_gaps(...)`
  - `scheduler_handlers_mixin.py` 是否已复用同一条自动补齐主链
- 原则：
  - 没有消费者，不代表不能先下载；
  - 但必须明确写“当前仅积累，不进交易语义”。

### Step G 文档与测试

- 必补文档：
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `trad_data/unified/raw/DATA_CATALOG.md`
  - 当前阶段主线实施文档（当前 RL 为 `docs/architecture/RL_MAINLINE_GUIDE.md`）
- 必补测试：
  - Docker 内正式测试
  - 下载器/频控测试
  - Web 服务契约测试
  - 若 UI 状态有变化，补最小状态测试

## 5. 高频漏项清单（这次 D 阶段真实踩过的坑）

### 5.1 频控漏接

- 风险：
  - 接口表面能调通，但大量 symbol/date 因频控被丢掉。
- 必查：
  - `zservices/data/extensions/tushare_download_handler.py::_API_RATE_LIMITS_PER_MINUTE`
  - 是否同时复用共享频控 + 接口级独立频控
- 验收：
  - Docker 正式日志里没有持续性的 `每分钟最多访问 / 429 / too many requests`

### 5.2 初始化下载有，自动日更没有

- 风险：
  - 你第一次下得很全，几天后自动链路不更新，训练开始吃旧数据。
- 必查：
  - 是否进入 `DAILY_UPDATE_DATA_TYPES`
  - `scheduler_handlers_mixin.py` 是否真的消费这份列表
- 验收：
  - 正式 daily 任务后，下载状态库里能看到该类型的成功记录

### 5.2.1 基础股票池新增标的没有自动补历史

- 风险：
  - 某只股票一开始不在基础池，后来进池了；如果系统只下当天一条，训练看到的筹码/特征历史会太短。
- 必查：
  - 若数据类型是“基础股票池范围 + symbol_based”（例如 `cyq_perf`），是否有“新进池标的自动补一段历史”的正式主链能力。
- 验收：
  - 新进池股票第一次进入正式 daily 主链时，会自动补一段历史窗口，而不是只拿当天一条。

### 5.3 UI 文案与真实范围不一致

- 风险：
  - 用户以为是一键全市场，实际只是基础股票池；
  - 或以为每天自动更，实际只是初始化补齐。
- 必查：
  - 页面文案是否写清范围与频率
- 验收：
  - 非程序用户只看 UI 说明，也不会误解

### 5.4 消费者没接，数据白下

- 风险：
  - 数据落盘很多，但训练 / trader 根本看不到。
- 必查：
  - provider / preflight / observation / audit 是否补齐
- 验收：
  - 至少 1 条正式消费链路能读到它

### 5.5 宿主机验证冒充正式结论

- 风险：
  - 宿主机脚本能跑，不代表 Docker 正式环境能跑。
- 必查：
  - 所有正式结论必须来自 Docker
- 验收：
  - 用 `docker compose exec -T ...` 给出正式验证结果

## 6. 新增数据类型时必须回答的决策表

| 问题 | 必答项 |
|------|--------|
| 下载范围 | 全市场 / 基础股票池 / 候选池 |
| 更新频率 | 每日 / 月度 / 季度 / 初始化-only |
| 存储模式 | date_based / symbol_based / global_versioned / period_based |
| 是否低频接口 | 是 / 否 |
| 独立频控值 | 必填（低频接口） |
| 是否进 UI 初始化下载 | 是 / 否 |
| 是否进自动日更 | 是 / 否 |
| 正式消费者 | 文件路径 + 字段名 |
| 缺数据策略 | fail-closed / best-effort |
| 正式验证命令 | Docker 命令 |

## 7. Docker 正式验证模板

- 语法检查：
  - `docker compose exec -T app sh -lc "cd /app && python -m py_compile <files>"`
- 精确测试：
  - `docker compose exec -T app sh -lc "cd /app && python -m pytest -c pytest.safe.ini <tests> -q"`
- 运行时检查：
  - `docker compose exec -T scheduler sh -lc "cd /app && python - <<'PY' ... PY"`

## 8. 本次 D 阶段三类数据的经验结论

- `cyq_perf`
  - 已完成：
    - 初始化下载
    - 正式 daily 增量更新（基础股票池）
    - 消费者接线
    - preflight 门禁
    - 独立频控
  - 踩坑：
    - 独立频控初版漏接

- `moneyflow_ind_ths / moneyflow_cnt_ths`
  - 已完成：
    - 初始化下载
    - 正式每日自动更新
    - 正式消费者接线
    - preflight 门禁
    - 存储路径与 metadata
  - 当前注意点：
    - 若后续确认这两个接口存在共享频控之外的更低频限制，要补接口级独立频控与对应 Docker 回归

## 9. 一句话红线

- **任何新增数据类型，如果没有同时回答“频控、日更、范围、消费者、Docker 正式验证、文档”这 6 件事，就不能对外说“已经接完”。**
