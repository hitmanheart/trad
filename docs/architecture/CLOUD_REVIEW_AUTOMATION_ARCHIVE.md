# 文件路径：docs/architecture/CLOUD_REVIEW_AUTOMATION_ARCHIVE.md
# 文件名：CLOUD_REVIEW_AUTOMATION_ARCHIVE.md
# 文件职责：归档 `fix-ai-1.md` 的阶段结论、已落地自动化能力、冻结边界与固定入口，替代根目录历史实施文档。

创建日期：2026-04-03
归档日期：2026-04-05
状态：🟩 已归档（`P3-Lite Auto` 已形成正式自动闭环；`governance_case / training_post_eval / paper_trading_window` 已落自动触发；多 provider fallback / 多模型 A-B 仍冻结）

---

## 1）结论小结

- 我们想做什么（目标）
  - 把 `fix-new-3` 里的 `P3 云端只读归因` 收口成一条最小自动闭环：
    - 本地自动整理正式只读事实
    - 自动发送给云端 AI
    - 自动接收结构化结果
    - 自动保存到固定目录，供未来 AI 与新人继续读取

- 为什么要做（贴近炒股赚钱）
  - 人工很难稳定地从 `review_case_pack / review_memory / strategy_quality / trading_plan_brief / market_env_regime_similarity` 多份材料里快速提炼“为什么没赚钱、重复错在哪、下一步先改什么”。
  - 云端 AI 更适合做这类只读归因汇总；如果把结果稳定保存，未来 AI 继续接手开发时就能直接复用这些总结，减少重复摸索，把精力更集中在真正能提升收益/降低回撤的改进上。

- 做完如何判断有没有用（可执行验收）
  - `runtime_data/review/cloud_review_last.json` 稳定生成；
  - `runtime_data/review/cloud_review_history/*.json` 自动轮转，最多保留最近 `100` 份；
  - `runtime_data/review/cloud_review_scene_history/<scene>/*.json` 也能按场景自动轮转，默认最多保留最近 `100` 份；
  - UI 能配置 `provider / base_url / api_key / model`，并能测试连通；
  - 云端 AI 不可用时，不影响本地 `review_case_pack / review_memory / strategy_quality` 主链生成；
  - 后续 AI 能明确知道固定读取入口就是：
    - `runtime_data/review/cloud_review_last.json`
    - `runtime_data/review/cloud_review_history/*.json`

- 当前活跃入口
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - `zui/pages/cloud_review_settings_page.py`

- 当前归档定位
  - 这份文档保留阶段实施细节、冻结边界与历史决策来路
  - 不再作为根目录活跃施工文档

---

## 1.1）当前实施结果（2026-04-05）

- 已完成
  - `R1`：统一 provider 配置层已落地，固定配置入口：
    - `runtime_data/system/cloud_review_provider_config.json`
    - 支持多个 provider profile 共存，由 `active_profile` 决定当前正式自动发送使用哪一个
  - `R2`：自动执行链已落地，且当前自动触发已覆盖：
    - `governance_case`：认知主链自动触发
    - `training_post_eval`：正式训练批次收尾点自动触发
    - `paper_trading_window`：`paper_trading_last.json` 刷新后自动触发
    - 同一 `source_signature` 自动去重，避免同一窗口重复发送
  - `R3`：UI 已新增：
    - `云端归因设置`
    - 支持保存配置、测试连接、测试一次完整云端归因
    - 支持新增空白 profile、复制现有 profile、手动切换当前正式使用的 profile
    - 支持正式手动触发各场景，并查看：
      - `cloud_review_last.json`
      - `cloud_review_scene_last/<scene>.json`
      - `cloud_review_scene_history/<scene>/*.json`
      - 自动触发回执
  - `R4`：`README.md` 与 `docs/architecture/PROJECT_CONTRACTS.md` 已写明固定读取入口与只读边界
  - `R5`：云端归因已支持按场景写入统一元信息，并额外生成：
    - `runtime_data/review/cloud_review_scene_last/<scene>.json`
    - `runtime_data/review/cloud_review_scene_history/<scene>/*.json`
    - 方便未来 AI 按“训练后复盘 / 纸面窗口 / 治理案卷”直接定位最新结果

- 已验证
  - `Pengui + OpenAI-Response + gpt-5.4` 最小联通已成功
  - Docker 定向测试已通过
  - 云端失败不阻断本地认知主链
  - `scheduler` 正式口径下已成功生成有效 `cloud_review_last.json`
  - `cloud_review_last.json` 已稳定携带：
    - `review_scene / scene_label / evidence_level / window_type / window_start / window_end / producer_task_type`
  - `tests/unit/test_cloud_review_auto_service.py` 已覆盖：
    - 自动闭环
    - history 自动轮转
    - `auto_send_enabled=false` fail-closed
    - `source_signature` 去重回执
  - 当前人工排障发现：`app` 容器里直连部分云端 API 可能出现 TLS 握手异常，但 `scheduler / scheduler_iofast / api` 容器当前可用；正式验收仍以 `scheduler` 为准

- 当前仍冻结
  - 多 provider 自动 fallback（回退，人话：主服务失败自动切备用）
  - 多模型自动 A/B 对照
  - 云端结果自动反写正式计划 / 参数 / 晋级 / 长期记忆

## 1.2）当前场景口径（2026-04-04）

- 我们想做什么（目标）
  - 把不同来源的云端归因结果统一收口到同一目录体系里，但保留“这次归因到底是在看训练、纸面交易，还是治理案卷”的场景标签。

- 为什么要做（贴近炒股赚钱）
  - 这样未来 AI 接手时，不会把“训练后的复盘”误当成“真实交易复盘”，能更快找到真正对应的证据，减少错误调参，把注意力集中在更可能提升收益、降低回撤的地方。

- 做完如何判断有没有用（可执行验收）
  - `runtime_data/review/cloud_review_last.json` 里能看到：
    - `review_scene`
    - `evidence_level`
    - `window_end`
  - `runtime_data/review/cloud_review_scene_last/<scene>.json` 能按场景直接拿到最新一份
  - UI 的系统总览 / 晋升审核页能直接看到“场景 + 证据强度 + 关键归因 top3”

  - 当前支持场景
  - `governance_case`：治理案卷复盘
  - `live_plan_case`：正式计划/执行案卷
  - `training_post_eval`：训练后复盘
  - `paper_trading_window`：纸面交易窗口复盘
  - `live_trading_window`：真实交易窗口复盘

- 当前正式自动链默认场景
  - `governance_case`
  - 说明：
    - 它仍是“默认最稳定、最核心”的正式自动主线
    - 但不再是唯一自动场景

- 历史保留口径
  - `cloud_review_history/*.json`
    - 保留跨场景总历史，兼容旧入口
  - `cloud_review_scene_history/<scene>/*.json`
    - 保留该场景自己的历史序列，方便未来 AI 回看“这个场景最近连续发生了什么”

- 当前触发方式
  - `governance_case`
    - 自动：保留为 scheduler 正式自动主线
    - 手动：UI 也允许人工再触发一次正式归因
  - `training_post_eval`
    - 自动：已接在“正式训练批任务成功结束后”的统一批次收尾点
    - 手动：UI 仍允许人工正式补跑
  - `paper_trading_window`
    - 自动：已接在 `paper_trading_last.json` 刷新且 `window_end` 成熟后
    - 手动：UI 仍允许人工正式补跑
  - `live_plan_case`
    - 手动：用于正式计划/执行链专项排查
  - `live_trading_window`
    - 手动：用于真实交易窗口专项复盘

- 当前推荐自动化边界（低风险）
  - `governance_case`
    - 保持正式自动主线
  - `training_post_eval`
    - 已按“统一批次收尾点”自动触发
    - 仍不建议接在每个 trader 单独训练完成点，避免一轮周训刷出多份相近云端反馈
  - `paper_trading_window`
    - 已按 `paper_trading_last.json` 刷新且 `window_end` 成熟后自动触发
  - 两者共同护栏
    - 同一 source_signature 不重复触发
    - 自动发送仍受全局 `auto_send_enabled` 控制

---

## 2）Step 1：需求理解

- 业务目标
  - 让系统自动把正式只读复盘材料发给云端 AI，拿回结构化归因结果，用于后续 AI/新人继续分析，不把它做成“第二套交易决策链”。

- 影响模块
  - `zservices/preflight/cloud_review_payload_service.py`
  - `zservices/review/cloud_review_reasoning_service.py`
  - `tools/diagnostics/build_cloud_review_payload.py`
  - `tools/diagnostics/materialize_cloud_review_result.py`
  - 新增：云端发送 adapter / runtime / UI 设置页
  - 只读展示页：
    - `zui/pages/system_overview_page.py`
    - `zui/pages/promotion_review_page.py`

- 输入
  - 必需：
    - `review_case_pack_last.json`
    - `review_memory_last.json`
    - `strategy_quality_last.json`
  - 可选增强：
    - `trading_plan_brief_last.json`
    - `market_env_regime_similarity_last.json`

- 输出
  - `runtime_data/review/cloud_review_last.json`
  - `runtime_data/review/cloud_review_history/*.json`
  - 可选补充状态文件：
    - `runtime_data/review/cloud_review_delivery_last.json`

- 与系统长期演化的关系
  - 属于认知层（人话：帮助看懂和复盘），不是正式交易行为层；
  - 未来允许替换云端模型/提供商，但不改变：
    - 输入材料口径
    - 输出 JSON 契约
    - 只读边界

---

## 3）Step 2：方案对比

- 推荐方案（最省心）：`P3-Lite Auto`
  - 内容：
    - 自动构建 payload
    - 自动发送给云端 AI
    - 自动校验并落盘结果
    - 自动轮转保留最近 `100` 份历史
    - UI 提供配置与测试按钮
  - 优点：
    - 能尽快形成可用闭环
    - 复杂度可控
    - 对未来 AI 接力最有帮助
  - 缺点：
    - 第一阶段只做一个主 provider，暂不做多模型自动切换

- 备选方案（更强但更复杂）：`P3-Multi Provider`
  - 内容：
    - 同时支持 `Pengui / OpenAI 官方 / Mimo`
    - 支持失败自动 fallback（回退，人话：主模型失败自动换备用）
    - 支持模型 A/B 对照
  - 优点：
    - 长期更灵活
  - 缺点：
    - 开发和排障复杂度明显更高
    - 当前不利于快速收敛主线

- 当前推荐结论
  - 先实施 `P3-Lite Auto`
  - 第一实际 provider 先接：`pengui_openai_response`
  - 后续再评估是否补：
    - `openai_official_responses`
    - `mimo_anthropic_messages`

---

## 4）Step 3：关键确认点

- 已确认
  - 结果要自动发送、自动保存；
  - 历史结果自动轮转，保留最近 `100` 次；
  - 结果是给未来 AI / 新人继续读取分析，不是给人看热闹的重复报告；
  - 当前优先接 `Pengui GPT 类 OpenAI-Response`；
  - 文档先放根目录，后续归档时再迁移。

- 仍需保持的硬边界
  - 云端结果只读，不自动改：
    - 正式交易计划
    - 正式训练参数
    - 正式晋级结果
    - `review_memory / strategy_quality`

---

## 5）Step 4：反脑裂调研

- 使用的检索关键词
  - `cloud_review`
  - `review_case_pack`
  - `review_memory`
  - `strategy_quality`
  - `OpenAI-Response`
  - `api_key`
  - `base_url`
  - `market_env_auto_rollback_last`
  - `system_overview`

- 关键命中摘要
  - 项目已存在 payload 构建层：
    - `zservices/preflight/cloud_review_payload_service.py`
  - 项目已存在结果校验落盘层：
    - `zservices/review/cloud_review_reasoning_service.py`
  - 项目已存在 CLI 入口：
    - `tools/diagnostics/build_cloud_review_payload.py`
    - `tools/diagnostics/materialize_cloud_review_result.py`
  - 项目已存在只读展示页：
    - `zui/pages/system_overview_page.py`
    - `zui/pages/promotion_review_page.py`
  - 当前主缺口已基本收口，剩余更偏：
    - 文档状态与代码现状同步
    - UI 状态读板体验优化

- 当前判断
  - 本次属于：**扩展现有能力**
  - 不是：重写认知层主链

---

## 6）Step 5：契约优先（Contract First）

- 输入契约
  - 继续复用：
    - `cloud_review_payload_v1`
  - 默认读取：
    - `runtime_data/review/review_case_pack_last.json`
    - `runtime_data/review/review_memory_last.json`
    - `runtime_data/review/strategy_quality_last.json`
    - `runtime_data/trading_plan_brief_last.json`
    - `runtime_data/market_env_regime_similarity_last.json`

- 输出契约
  - 继续复用：
    - `cloud_review_v1`
  - 关键字段至少包括：
    - `schema_version`
    - `generated_at`
    - `as_of_date`
    - `read_only`
    - `primary_cause`
    - `attribution_breakdown`
    - `guard_grade`
    - `recommendations`
    - `missing_facts`
    - `input_sources`

- 发送配置契约（新增）
  - `provider`
  - `base_url`
  - `api_key_env`
  - `model`
  - `timeout_seconds`
  - `auto_send_enabled`
  - `history_keep_limit`

- 只读边界
  - 云端结果只能写入 `cloud_review_*`
  - 禁止直接写回：
    - `review_case_pack`
    - `review_memory`
    - `strategy_quality`
    - 任意正式交易/训练/晋级产物

---

## 7）Step 6：集成设计

### 7.1 当前结构 → 目标结构

- 当前结构
  - 本地认知层已有：
    - `review_case_pack`
    - `review_memory`
    - `strategy_quality`
    - `trading_plan_brief`
    - `market_env_regime_similarity`
  - `cloud_review` 目前只完成：
    - payload 打包
    - 返回结果校验落盘
    - 结果只读展示

- 目标结构
  - `review_case_pack / review_memory / strategy_quality (+ 可选 brief / regime_similarity)`
    -> `cloud_review_payload`
    -> `provider adapter`
    -> `cloud_review response`
    -> `cloud_review_last + history`
    -> `SystemOverview / PromotionReview`

### 7.2 当前工作项状态（按现状收口）

- `R1`：配置与 provider adapter（已完成）
  - 已有统一 provider 配置读取层
  - 当前正式主 provider：`pengui_openai_response`
  - 已预留：
    - `openai_official_responses`
    - `mimo_anthropic_messages`

- `R2`：自动执行链（已完成，且较原计划超前）
  - 已实现本地正式认知材料就绪后自动构建 payload
  - 已实现自动调用 provider、自动校验结果、自动落盘
  - 已实现：
    - `cloud_review_last.json`
    - `cloud_review_history/*.json`
    - `cloud_review_scene_last/<scene>.json`
    - `cloud_review_scene_history/<scene>/*.json`
    - `cloud_review_delivery_last.json`
  - 已实现 history 自动轮转，默认保留最近 `100` 份
  - 已实现自动场景：
    - `governance_case`
    - `training_post_eval`
    - `paper_trading_window`

- `R3`：UI 设置页（主能力已完成）
  - 已有“云端归因设置”页
  - 已支持配置项：
    - `provider_kind`
    - `base_url`
    - `api_key_env`
    - `model`
    - `timeout_seconds`
    - `history_keep_limit`
  - 已支持：
    - `测试连接`
    - `测试一次完整云端归因`
    - 正式手动触发各场景
    - 查看 latest / history / 场景 latest / 自动触发回执
  - 仅剩可选体验优化：
    - 把“最近成功时间 / 最近失败原因 / 当前 history 数量”做成更清晰的摘要卡，而不是只通过 JSON 和表格间接展示

- `R4`：结果可读性与接班友好（已完成）
  - `README / PROJECT_CONTRACTS` 已明确：
    - `cloud_review_last.json` 是未来 AI 继续读的最新归因入口
    - `cloud_review_history/*.json` 是历史归因累积入口
  - 当前结果展示继续复用：
    - `system_overview_page.py`
    - `promotion_review_page.py`

### 7.3 默认冻结项（当前不做）

- 多 provider 自动 fallback
- 多模型自动 A/B 对照
- 云端结果自动提升为正式决策依据
- 云端结果自动反写长期记忆
- 基于云端结论自动改参数/改晋级/改交易计划
  - 说明：
    - 这些不是“本轮漏做的待办”
    - 而是“当前明确冻结、不建议继续推进”的复杂项

---

## 8）Step 7：验证与提交

- 单元测试
  - provider 配置校验测试
  - payload -> provider mock -> response -> materialize 闭环测试
  - history 自动轮转 `100` 份测试
  - AI 不可用时 fail-closed（失败即关闭，人话：失败只记状态，不影响主链）测试

- 关键路径测试（必须走 Docker）
  - 生成 payload
  - 调用 provider mock / 测试 provider
  - 写出 `cloud_review_last.json`
  - 写出 `cloud_review_history/*.json`
  - 结果页只读展示正常

- 业务验收标准
  - 未来 AI 能明确知道去哪里读：
    - `runtime_data/review/cloud_review_last.json`
    - `runtime_data/review/cloud_review_history/*.json`
  - 云端结果能稳定回答：
    - 主要原因是什么
    - 证据来自哪些正式材料
    - 下一步最小可执行优化项是什么
  - 云端失败不影响本地认知主链

---

## 9）停止条件

- 若以下条件同时满足，则本轮停止：
  - `P3-Lite Auto` 自动闭环跑通
  - history 自动轮转生效
  - UI 配置与测试可用
  - Docker 验证通过
  - 未来 AI 能从固定路径继续读取 `cloud_review` 结果

- 若后续要扩展到多 provider / 多模型路由
  - 需单独立项，不在本文件继续扩写大包路线
