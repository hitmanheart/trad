# 文件路径：docs/architecture/SECRET_GOVERNANCE.md
# 文件名：SECRET_GOVERNANCE.md
# 文件职责：定义项目敏感密钥（API Key / Token / 凭证连接串）的唯一治理口径，避免散落、明文泄露与读取脑裂。

# 密钥治理（SSOT）

## 结论小结

- 目标：把项目里“会决定外部访问权限、额度、身份”的敏感信息统一收口，避免 `.env`、`config/config.json`、`runtime_data/*.json`、脚本临时写法各管一套。
- 为什么要做：密钥一旦散落，最直接的后果有两类——一类是泄露后别人能直接调用接口、消耗额度；另一类是模块读错来源后，下载、归因、云端调用会静默失效，影响数据链路和策略判断。
- 做完如何判断有没有用：看 4 件事——真实密钥不再落在 Git 跟踪文件或运行时明文 JSON、业务代码只认统一入口、缺密钥时明确报错、以后新增密钥必须先登记再接入。

## 1）范围与定义

- 本文治理对象：
  - API Key
  - Access Token
  - Bearer Token
  - 可能内含认证信息的连接串（如带用户名/密码的 DB URI）
  - 第三方 Provider 的鉴权字段
- 不属于本文治理对象：
  - 非敏感布尔开关
  - 纯业务阈值
  - 不带认证能力的普通 URL

## 2）当前项目密钥范围（首批纳管）

- 当前首批纳管的敏感项：
  - `TUSHARE_TOKEN`
  - `OPENAI_API_KEY`
  - `TRADING_ACCOUNT_RESET_PASSWORD`
  - Cloud Review Provider 的 `api_key`
  - `TRAD_MONGO_URI`（若未来带用户名/密码，按敏感项治理）
  - 其他未来新增的第三方 Provider Key / Token
- 当前事实说明：
  - `.env` / 容器环境变量：允许承载真实敏感值
  - `.env.example`：只允许保留空模板或示例占位，禁止写真实值
  - `config/config.json`：作为基础配置 SSOT，只允许放非敏感默认配置；敏感字段默认应留空或只保留引用信息
  - `runtime_data/system/*.json`：默认视为运行时事实文件，禁止存真实密钥；若必须描述 provider，只允许存引用字段，如 `secret_ref` / `api_key_env`

## 3）唯一读取规则（强约束）

- 所有业务代码读取敏感项时，必须走统一 Secret Provider（密钥统一入口，人话：所有钥匙只从同一个门口拿）。
- 禁止以下做法：
  - 在业务模块里到处直接 `os.getenv(...)`
  - 直接从 `config/config.json` 读取真实密钥
  - 直接从 `runtime_data/system/*.json` 读取真实 `api_key`
  - 新增脚本把真实密钥再写入新的 JSON、Markdown、日志文件
- 允许的唯一来源优先级：
  - 第 1 优先级：容器环境变量 / `.env`
  - 第 2 优先级：Secret Provider 对 `secret_ref` 的解析结果
  - 第 3 优先级：无。禁止再发明其他旁路来源

## 4）唯一落盘规则（强约束）

- 允许落盘真实敏感值的位置：
  - `.env`（本地私有、Git 忽略）
  - 容器运行环境变量
- 禁止落盘真实敏感值的位置：
  - `config/config.json`
  - `runtime_data/**/*.json`
  - `docs/**/*.md`
  - `README.md`
  - `tests/fixtures/**`
  - 任何 Git 跟踪文件
- 允许落盘的“非真实值表达”：
  - 空字符串
  - 掩码值（如 `***` 或 `sk-xxxx...abcd`）
  - 引用名（如 `api_key_env`、`secret_ref`）

## 5）配置契约

- `config/config.json`
  - 职责：保存非敏感基础配置与正式默认值
  - 规则：敏感字段只允许为空、缺失，或只保留引用名；禁止真实值
- `.env`
  - 职责：本地/容器环境的敏感值注入入口
  - 规则：允许真实值；必须被 Git 忽略；备份时默认不打包
- `.env.example`
  - 职责：模板与字段清单
  - 规则：只保留空值、示例；不得出现真实值
- `runtime_data/system/cloud_review_provider_config.json`
  - 职责：描述当前启用的 provider profile
  - 规则：只允许存 `provider_kind / base_url / model / enabled / secret_ref` 等引用信息；禁止真实 `api_key`

## 6）新增密钥的准入流程（强约束）

- 任何新增第三方能力若需要密钥，必须按以下顺序执行：
  - 第一步：先在本文档登记密钥名、用途、消费者模块、是否关键链路
  - 第二步：接入统一 Secret Provider
  - 第三步：更新 `.env.example`
  - 第四步：补最小单测或 smoke test
  - 第五步：再允许业务模块消费
- 禁止“先在代码里读起来再补文档”。

## 7）缺失密钥时的行为（强约束）

- 关键链路密钥缺失时必须 fail-fast（快速失败，人话：立刻明确报错，不允许假装还能继续）。
- 非关键增强链路若允许关闭，必须满足：
  - 明确记录 `status=disabled` 或 `status=skipped`
  - 明确记录缺失原因
  - 不得伪装成“调用成功但无结果”
- 禁止 silent fallback（静默回退，人话：系统自己偷偷换一条路继续跑，但不告诉你）。

## 8）日志与展示规则

- 日志中禁止打印真实密钥。
- 诊断输出只允许：
  - 打印密钥是否存在
  - 打印来源（如 `env` / `secret_ref`）
  - 打印掩码值
- UI、报告、文档中不得展示真实值。

## 9）当前治理方向（迁移目标）

- Tushare：
  - 真实 `TUSHARE_TOKEN` 仅允许存在于 `.env` / 容器环境变量
  - `config/config.json::data_sources.tushare.token` 作为正式默认配置时应为空或改为引用，不再承载真实值
  - 正式消费者（如 `TushareLoader` / `TushareDownloadHandler` / `TushareNewsLoader` / 交易日历 Tushare 回退）只允许通过统一 Secret Provider 读取 `TUSHARE_TOKEN`
  - 禁止再通过 `config/config.json::data_sources.tushare.token` 或统一配置对象回灌真实 token 到正式运行链路
- Cloud Review Provider：
  - `runtime_data/system/cloud_review_provider_config.json` 不再保存真实 `api_key`
  - 改为保存 `secret_ref` 或 `api_key_env`
  - UI 只允许新增 / 修订 / 删除 provider profile 的“引用信息”（如 `api_key_env / base_url / model`），不允许在 UI 中保存真实 API Key
  - 删除 provider profile 只删除运行期引用，不自动删除 `.env` / 容器环境变量中的真实值；真实值生命周期仍由环境管理
- Trading Account Reset：
  - `TRADING_ACCOUNT_RESET_PASSWORD` 只允许存在于 `.env` / 容器环境变量；
  - UI 只允许用密码框读取用户输入并与环境变量做本次校验，禁止把真实口令写入 `runtime_data/**/*.json`、请求 payload、日志或文档；
  - 未配置该环境变量时，UI 必须禁用正式重置提交。
- OpenAI / 其他未来 Provider：
  - 一律按同一规则接入，不允许单独开旁路

## 10）验收标准

- 验收 1：仓库 Git 跟踪文件中不再出现真实 API Key / Token
- 验收 2：运行时 JSON 不再落真实 `api_key`
- 验收 3：主链消费者只通过统一 Secret Provider 取值
- 验收 4：缺失关键密钥时，Docker 内测试能明确报错
- 验收 5：新增密钥接入时，本文档与 `.env.example` 同步更新

## 11）回滚与边界

- 若本轮仅涉及文档与配置消费路径收口，默认回滚方式为 `git revert HEAD`
- 本文是项目级密钥治理契约，不负责替代外部专业 Secret Manager
- 若未来引入 Vault / 云 Secret Manager，可在不破坏本文“唯一入口”原则下扩展 Secret Provider 实现

## 12）并入的密钥登记清单

- 已并入：
  - 密钥登记清单（已并入）
- 本文现在同时承担：
  - 密钥治理规则
  - 已登记密钥 / 敏感项台账
  - 正式消费者与来源说明
  - 待未来接入项的登记边界
