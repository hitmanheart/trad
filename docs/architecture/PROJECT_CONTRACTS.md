# 项目级契约与约束索引（Trad）

> 目的：存放项目级高成本约束/契约/SSOT 索引/阶段门禁等内容，供长期维护与反脑裂使用。
>
> 迁移说明：原 DESIGN.md 中的项目特定内容已按用户口径迁出（2026-01-23）。
> 本文件作为项目契约索引的 canonical 入口之一；DESIGN.md 仅保留工作规范。
>
> 文档分层补充（2026-04-01）：
> - 当前正式入口优先级：`README.md` → `docs/architecture/PROJECT_CONTRACTS.md` → README 明确点名的当前阶段文档/正式 howto。
> - 历史长文统一归入 `docs/archive/`；除 README 明确点名者外，不得默认视为当前正式实施入口。
> - 若历史文档与 README / 本文件冲突，以 README / 本文件 / 代码事实为准。
> - 配置层治理、缓存治理与逐文件清单入口：`docs/architecture/CONFIG_GOVERNANCE.md`。
> - 异常处理策略治理入口：`docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md`。
> - Scheduler 渐进委托化治理与 Phase 1 核心拆分入口：`docs/architecture/SCHEDULER_GRADUAL_DELEGATION_GOVERNANCE.md`。

---

0.0 历史归档文档治理口径（2026-06-04，强约束）

- 当前正式语义
  - 历史阶段长文统一迁入 `docs/archive/`，不再保留 `my/` 作为长期文档入口。
  - 除根 README 明确点名外，`docs/archive/*.md` 不得作为当前正式实施入口，避免过期口径误改训练、选股、Team Gate 或回放主链。

- 当前正式规则
  - `docs/architecture/TEAM_DECISION_FUSION_GUIDE.md`：当前 Team 决策融合正式说明入口。
  - `docs/archive/*.md`：只保留历史背景、阶段判断与迁移来路；其中的 `SSOT / canonical / 当前 / 已完成 / 必须` 只按当时阶段语境理解。

- 禁止事项
  - 禁止恢复 `my/README.md` 或重新把 `my/` 作为长期文档入口。
  - 禁止把 `docs/archive/*.md` 中的旧待办直接当当前开发任务。
  - 禁止从已删除或已退役文档名继续推导当前入口，例如 `fix-ai-moe.md`、`fix-shuli-1-2.md`、`fix-xunlian-1.md`、`fix-metric1.md`。
  - 若历史文档仍有长期有效契约，必须先迁入根 README、本文件或 README 点名的正式专题文档，再允许进入实现。

0.0A `apply_path=readonly_or_zero_behavior` 通用放行原则（2026-04-21，强约束）

- 当前正式语义
  - `apply_path=readonly_or_zero_behavior` 只表示允许做只读或零行为影响的输入瘦身、字段清理、诊断字段搬迁、兼容字段退场。
  - 固定就绪状态为 `apply_path_status=ready_for_zero_behavior_cleanup`。
  - 该路径不得被解读为“允许改变交易结果”“职责迁移完成”或“已经证明更赚钱”；正式信号、订单、目标仓位、动作提示、候选投影和风险暴露必须不变。

- 适用范围
  - 适用于不改变正式交易行为的改动：
    - 字段删除 / 输入瘦身；
    - 诊断字段搬迁；
    - 兼容字段退场；
    - shadow 能力仅以只读读板方式替代旧解释字段。
  - 不适用于会改变正式交易行为的改动：
    - 改 `signals / orders / target_position / action_hint / projection`；
    - 改资金规模、仓位、Team Gate 正式裁决、执行门禁；
    - 改 reward / observation / serving 默认行为并导致输出变化；
    - 引入新模型正式裁决。

- 固定通过条件
  - `apply_path=readonly_or_zero_behavior`：本次只做只读或零行为清理。
  - `apply_path_status=ready_for_zero_behavior_cleanup`：没有零行为阻断。
  - 正式行为骨架不变：至少覆盖 `signals / orders / target_position / action_hint / projection / seat_action_mode`。
  - 差异若存在，只能落在诊断、解释、可读分数、字段留痕等非交易行为层。
  - 有明确回滚路径，可恢复旧输入或旧字段。

- 与 Money Gate 的关系
  - `apply_path=readonly_or_zero_behavior` 不需要证明本次改动单独更赚钱。
  - Money Gate（资金门，人话：真钱收益证据提醒）只提供赚钱健康软提醒，不单独阻断任何改动。
  - Money Gate 不得阻断零行为影响的字段瘦身、输入瘦身、诊断字段搬迁。
  - 若后续发现行为输出变化，必须降级为 `apply_path=bounded_responsibility_transfer` 或 `apply_path=capital_behavior_change` 路径，重新走对应证据。

- 禁止事项
  - 禁止把 `apply_path=readonly_or_zero_behavior` 包装成“收益已改善”。
  - 禁止把 `apply_path=readonly_or_zero_behavior` 包装成“RL 职责已完成迁移”。
  - 禁止用零行为路径偷偷改变订单、仓位、交易方向、资金暴露。
  - 禁止只凭人工直觉声明零行为；必须有审批卡或测试证据。

0.0B `apply_path=bounded_responsibility_transfer` 通用职责迁移原则（2026-04-21，强约束）

- 当前正式语义
  - `apply_path=bounded_responsibility_transfer` 只表示新模块可在约定边界内申请接手 RL 或旧模块的一部分业务职责，并允许可解释的小范围输出变化。
  - 固定就绪状态为 `apply_path_status=ready_for_bounded_transfer_review`。
  - 该路径不得被解读为“允许无限改交易行为”或“已经通过真钱晋级”；正式资金、订单、仓位、Team Gate 或 held 主裁决放权仍看对应发布级边界。

- 适用范围
  - `style_fit` 接手风格排序/角色适配职责。
  - `held_action_score` 从解释层申请进入同方向辅助或更高阶 held 职责。
  - `position_sizing_posterior` 接手 trader 可信度、仓位可信度、regime 解释职责。
  - `Team Gate` 接手团队调权、市场状态下更该信谁的职责。
  - 上游候选池 / 角色题库接手“哪些股票更适合哪个 trader”的职责。

- 固定通过条件
  - `owner_module` 明确：谁接手、接手哪一段职责。
  - `responsibility_scope` 明确：本次只验收该层要迁移的职责，不得用与该职责无关的整条交易链路、最终组合收益、下游仓位、执行约束或其他层损耗一票否决。
  - `source_of_truth` 明确：latest/history/manifest/版本/读板入口齐全。
  - `behavior_delta_scope` 明确：允许哪些输出变化，禁止哪些输出变化。
  - `risk_bounds` 明确：不得扩大未授权资金暴露、不得绕过 seat / reentry / execution gate。
  - `rollback_plan` 明确：可回到上一版正式行为。
  - `system_evidence_status` 至少不强烈反对：不要求单次更赚钱，但不得出现明确收益质量、回撤、换手、费用、执行损耗强阻断。
  - 人话：迁移 selector 职责就看“找票/分票/修题优先级”有没有接住；迁移 held 职责就看“解释/同方向辅助”有没有接住；只有申请真钱订单、仓位、团队权重或 held 主裁决时，才用完整交易链和最终收益做发布级硬门。

- 与 Money Gate 的关系
  - 有界职责迁移不要求每次单独证明收益提高。
  - 单窗口或少量窗口的轻微收益 / 回撤劣化，只能作为后续优化和真钱放权谨慎信号，不得单独写成职责迁移 blocker；职责迁移第一验收仍是接手模块、职责范围、SSOT、允许变化范围、风险边界和回滚是否成立。
  - 若迁移会改变正式订单、仓位、资金暴露或执行裁决，必须同时读取 Money Gate 软提醒和发布级行为门；是否硬挡由数据完整性、风控、执行、回滚、人工确认等安全门决定。
  - 若迁移只改变解释、排序小权重、同方向辅助摘要等有限输出，可先进入 shadow/apply_candidate/preview，再按周期进入系统级赚钱复核。

- 禁止事项
  - 禁止用 `apply_path=readonly_or_zero_behavior` 代替有界职责迁移审批。
  - 禁止把有界迁移包装成“RL 已整体减负完成”；只能按五层职责矩阵逐层声明。
  - 禁止新模块还没有 latest/history/manifest/读板，就宣称已经接手职责。
  - 禁止为了绕过 Money Gate，把真钱行为变化伪装成解释层变化。

0.0C 历史证据优先替代自然等待原则（2026-04-29，强约束）

- 当前正式语义
  - 项目研发、职责迁移、观察项收口和模型/门禁成熟度判断，默认优先使用已有历史数据、正式历史产物、生产对齐回放、reset archive、official-like history 来补证据。
  - 任一观察项或成熟度门槛若写“连续 N 个有效样本 / 足够样本 / 等证据成熟”，必须优先说明是否可从历史 official-like 数据中取样。
  - 若可取样，应直接给出历史样本窗口、样本来源、是否覆盖 4 trader、是否 governed-safe、是否污染正式 latest/history/manifest；不得把“等未来自然时间产生样本”作为默认推进方式。

- 适用范围
  - `signal_homogeneity`、trader 风格分化、selector 修题观察项。
  - `position_sizing_posterior / Bayes-Kelly` 的 governed enforce 成熟度。
  - `held_action_score` 的 H1/H2/H3 样本补齐与 readiness。
  - Step C / Step D 的只读能力评估、消费者边界验证、candidate lane 历史复核。
  - promotion / profit_path / paper-equivalent release evidence 的样本缺口复核。

- 固定取样优先级
  - 第一优先：正式 official 历史产物，例如 `reports/trader_plans/*`、`runtime_data/trading_plan_offline_eval_history/*` 中 official-like / real_weekly 样本。
  - 第二优先：reset archive 中的正式语义历史产物，例如 `runtime_data/reset_archives/**/reports__trader_plans`。
  - 第三优先：生产对齐回放或 replay_weekly 样本；必须隔离目录、带 trace/source_lane，并明确是否 governed-safe。
  - 第四优先：research-only sandbox；只能做诊断或研究补样本，不得写入正式 release / governed enforce 结论。

0.0D `PROJECT_CONTRACTS.md` 内容边界（2026-04-29，强约束）

- 当前正式语义
  - 本文件只承载稳定契约：规则、边界、读板入口、禁止事项、字段语义。
  - 当前窗口数字、一次性 compare 结果、阶段流水不得继续写进长期契约，避免旧运行快照被误读为当前可放大仓位、改 Team Gate、删 RL 输入或推进 held 主裁决的依据。
  - 最新数值、当前完成度、某次 compare 结果必须去当前阶段文档、正式 runtime 读板或专门实验账本读取。

- 允许保留在本文件的内容
  - 稳定规则：`apply_path` 分级、Money Gate 关系、正式/只读/影子边界。
  - 稳定字段语义：字段代表什么、能不能删除、能不能迁移、能不能影响正式行为。
  - 稳定消费者边界：谁生产、谁消费、失败怎么回退、latest/history/manifest 或正式读板入口在哪里。
  - 稳定禁止事项：不得静默 adopt、不得回灌 RL、不得绕过真钱仓位/订单/Team Gate/H3 主裁决门禁。

- 应迁移或压缩的内容
  - 运行时 latest 数字、窗口数、样本数、单次 compare 收益/回撤/交易次数：迁到 runtime JSON、正式 review/brief 读板或专门实验账本；RL 职责迁移当前状态看 `docs/architecture/RL_MAINLINE_GUIDE.md` 的 `RL 职责迁移当前唯一读法`。
  - 阶段完成流水：本文件只保留长期有效完成卡读法；细节进度放到当前阶段文档。
  - 被证伪假设、完整实验结果、历史权重草案：放到对应实验账本或机器矩阵，不在本文件继续扩写。

- 可删除或归档的内容
  - 已被 README、正式读板、测试或代码不再引用的历史流水、重复阶段说明、过期临时读板描述，可以在完成 `rg` 引用检查、Git 追踪状态确认和必要 Docker 守卫后删除或迁到归档。
  - 删除前必须能说明：谁不再生产、谁不再消费、删除后哪个正式入口仍能回答同一问题。

- 人话
  - 本文件回答“规则是什么”；`RL_MAINLINE_GUIDE.md` 回答“RL 主线和职责迁移当前怎么读”；runtime 读板回答“今天跑到哪、数字是多少”。不得把一次运行结果写成长久规则，也不得把长期规则降级成一次运行意见。

- 正式/研究边界
  - 历史数据可以替代自然时间等待，但不能替代正式发布边界。
  - 若用于正式资金行为、仓位 enforce、Team Gate apply、H3 held override 或 RL 主线 serving/reward/observation 变更，必须区分 `official_like / governed_safe / research_only`。
  - research-only 样本不得覆盖正式 latest/history/manifest，不得写官方账本，不得绕过 `promotion_evidence / profit_path_diagnostics / ready_for_governed_enforce`。
  - 历史证据只能回答“能力是否有证据、是否可继续研发、是否可以进入候选评审”；是否真钱接线仍看对应发布级门禁。

- posterior / Bayes-Kelly 补样本附加纪律
  - `position_sizing_posterior` 的 governed 窗口轴仍按 `window_end` 去重，但同一窗口内必须按 `trader__horizon` 选择正式样本；同一窗口新增 replay history 不得挤掉既有 reset archive 或 official 厚样本。补样本前必须先 dry-run 或 `write=False` 核对：目标 trader/horizon 是否真的能提取 `candidate.total_return - equal_weight.total_return` edge、会不会降低现有 `n`、会不会改变 `ready_for_governed_enforce` 的原因。
  - 若 `reports/trader_plans` 或 reset archive 重算只能生成更薄样本，或只能补 `stable__5` 但不能补 `default__5/20/60`，不得写入 `runtime_data/trading_plan_offline_eval_history`；只能记录为“历史 official-like 数据暂不足以解除 posterior enforce 冻结”。
  - 人话：补 posterior 证据不是“多跑几条 history”就一定更好；如果新样本把旧的厚证据顶掉，反而会让仓位可信度更不成熟，增加真钱仓位误放大的风险。

- Score→Return calibration / Bayes-Kelly plan_root 纪律
  - `score_return_calibration` 在基于 `trading_plan_offline_eval_history` 生成 governed 证据时，允许优先复用每个 `window_end` 的 governed-safe history 绑定计划根，包括 `reports/trader_plans` 与 `runtime_data/reset_archives/**/reports__trader_plans`；显式输入 `plan_root` 只作为缺省回退。
  - governed-safe 只允许 `real_weekly / replay_weekly`。`held_action_replay_sandboxes`、`production_aligned_replay_generated_plans`、未知 plan_root 或 research-only history 不得抢占正式 calibration 的 latest/history/manifest，只能进入诊断或 paper 视角。
  - calibration 输出必须留痕实际使用的 `plan_root_by_window_end` 或同等摘要，便于解释“为什么历史样本可用 / 为什么仍不足”。
  - 人话：如果历史评估已经说明某个窗口来自正式或 reset archive 计划，就应按这条历史来源去读计划；不能因为当前 `reports/trader_plans` 没有旧计划，就误判“只能等未来样本”。

- 禁止事项
  - 禁止默认写“等待后续真实时间观察”而不先检查历史样本是否足够。
  - 禁止把 research sandbox 历史样本伪装成 official governed-safe 样本。
  - 禁止为了补样本覆盖正式 `reports/trader_plans/*`、官方 accounting 账本、正式 latest/history/manifest。
  - 禁止用历史证据直接绕过人工发布签出、资金行为门禁或回滚要求。

0.0E 轻量治理分级落地口径（2026-05-01，强约束）

- 当前正式语义
  - 文档、兼容层、依赖、低风险代码整理统一落到现有 `apply_path` 分级，不新增快速审批通道、research/hotfix 目录或第二套流程。
  - 任一治理建议先写清属于哪一类：`readonly_or_zero_behavior`、`bounded_responsibility_transfer`、`capital_behavior_change`。
  - 能用现有测试、读板、日志、契约和人工确认证明的，不新增流程或门禁，避免低风险治理反而制造真钱订单、仓位和模型接线的判断混乱。

- 固定分类
  - 文档入口收敛、README 顶部入口维护、历史说明迁移、只读治理记录：默认归为 `readonly_or_zero_behavior`。
  - 兼容层 / shim / legacy / adapter / 依赖瘦身：只有在不改变正式信号、订单、仓位、模型产物、latest/history/manifest、调度入口时，才可归为 `readonly_or_zero_behavior`。
  - 新模块接手 selector、posterior、Team Gate、RL 或 held 的部分职责：归为 `bounded_responsibility_transfer`，必须说明生产者、消费者、版本/产物、回滚。
  - 会改变资金、订单、仓位、正式裁决、reward、observation、action、label、target 或模型 serving 默认行为：归为 `capital_behavior_change`，不得用轻量治理名义推进。

- 禁止事项
  - 禁止为了“小变更提速”绕过模型治理、资金门禁、产物留痕或 Docker 验证。
  - 禁止把关键词命中（legacy / shim / compat / adapter）直接等同于可删除。
  - 禁止把一次性研究目录、临时文档或手工通道包装成长期流程；若需要保留，只能先进入 `docs/tech_debt_governance.md` 的候选观察。
  - 禁止修改 `DESIGN.md` 或 `AGENTS.md` 来承载项目特定治理细节；除非用户另行逐条审核并明确同意。

0.0E1 出货风险 research-only / formal-candidate 契约边界（2026-05-30，2026-05-31 更新，强约束）

- 当前正式语义
  - `distribution_risk_fact` 当前仍只允许作为 `fix-yj-1` 的 research-only 共享契约。
  - `distribution_plan_adjustment` 当前允许 3 档边界语义：
    - `research_only`：只做 diff / history / UI 对照
    - `formal_candidate`：允许生成候选正式语义，但 `default` 仍保持 `baseline`
    - `formal_active`：仅在明确签出后，才允许 `default = final`
  - `distribution_risk_daily_snapshot` 是 `P0-M4.2` 的 research-only 上游快照，只负责把 `structure_intent` 同源 `distribution_risk_score` 抽成逐票逐日 SSOT 前置快照。
  - 这两份契约的目标是先统一 `T/S/R/D` 四轨字段名、latest/history 语义和 `NULL` 解释，避免各轨各写一套。
  - 在 `T轨` 正式签出前，`distribution_risk_fact` 不得直接改变正式交易计划、订单、仓位、scheduler 主循环、RL observation/reward/action/label/serving、模型 latest/history/manifest。
  - `distribution_plan_adjustment` 即使已支持 `formal_candidate / formal_active` 代码语义，也不得被未签出的调度入口自动调用；当前若无显式签出，默认仍按 `research_only` 理解。
  - 当前允许新增的最小正式化前复核产物仅限：
    - `runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_last.json`
    - `runtime_data/research/distribution_t_track/distribution_t_track_formal_pre_review_history/*.json`
  - 该产物固定是 `research-only / pre-review`：
    - 只回答“当前 `T轨` 是否已具备进入 `formal_candidate` 的人工复核条件”
    - 允许只读模拟 `formal_candidate / formal_active` 两档边界
    - 不允许自动切 `default`
    - 不允许替代正式人工签出
    - 不允许单独得出 `formal_active` 自动放行结论
    - 固定只读承接消费者：
      - `runtime_data/trading_plan_brief_last.json.distribution_t_track_formal_pre_review`
      - `runtime_data/review/review_case_pack_last.json.governance_summary.distribution_t_track_formal_pre_review`
      - `runtime_data/review/review_case_pack_last.json.governance_summary.analysis_appendix_references[*].key=distribution_t_track_formal_pre_review`
      - `人工审核中心 pending item: distribution_t_track_formal_pre_review:{report_id}`
    - 上述消费者只允许摘录：
      - `review_status / recommended_usage_boundary / formal_candidate_ready / formal_active_ready`
      - `manual_signoff_required / summary_line / blocking_reasons`
      - `candidate_preview_status / active_preview_status`
    - 不得把上述只读摘要解释成：
      - `formal_active` 已自动放行
      - `default` 已可自动切换
      - 人工签出已可省略
    - 当前允许的最小正式受控入口：
      - `task_request_inbox -> trader_plan_export request -> TRADER_PLAN_EXPORT handler`
      - 当前 `zui/pages/trading_plan_page.py` 可作为该 request 的显式 UI 提交端
    - 仅当 task metadata 显式带上以下开关时，才允许触发 `distribution_plan_adjustment`：
      - `distribution_t_track_adjustment_enabled=true`
      - `distribution_t_track_usage_boundary=research_only | formal_candidate | formal_active`
      - 可选：
        - `distribution_t_track_refresh_trading_plan_brief=true|false`
        - `distribution_t_track_refresh_daily_signals=true|false`
    - 默认关闭；不得因为 `TRADER_PLAN_EXPORT` 正常执行就隐式跑 `T轨` 修订。
    - 该入口复用既有 `TRADER_PLAN_EXPORT` 主链，不新增第二套正式计划导出任务类型。
    - 当前允许的最小自动生产入口：
      - `schedule_job_id=distribution_t_track_pre_open_adjustment`
      - 固定 `09:00 mon-fri`
      - 固定只在当日 `trading_plan_default.json` 已存在时才创建 `TRADER_PLAN_EXPORT`
      - 固定 `plan_generation.mode=read_only`
      - 固定 `distribution_t_track_usage_boundary=formal_active`
      - 固定 `distribution_t_track_formal_active_auto_signoff_approved=true`
      - 固定不自动刷新 `trading_plan_brief / daily_signals`
    - 该自动入口在 `formal_pre_review` ready 时会自动切到 `formal_active`，否则仍 fail-closed 到 `formal_candidate`，但不再停留在纯 `research_only` 留痕。
  - 当前允许新增的最小 `R轨` 隔离训练实验规格承接产物仅限：
    - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_spec_review_last.json`
    - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_spec_review_history/*.json`
  - 该产物固定是 `research-only / spec-review`：
    - 只回答“如果下一步要开 `R轨` 隔离训练实验，首轮 trader 范围、候选 observation 草案、产物隔离、验证指标和 rollback 边界是什么”
    - 只允许复用 `distribution_r_track_isolated_ablation_pre_review` 与 `distribution_r_track_no_write_ablation_readout` 的只读结论
    - 不允许启动训练
    - 不允许写 candidate artifact
    - 不允许注册 runtime profile
    - 不允许改正式 `observation / reward / action / label / serving`
    - 不允许改正式 `latest / history / manifest / incumbent registry`
    - 若当前还没有显式 candidate observation runtime / isolated writer / rollback trace 实现，必须输出阻断原因，且 `ready_for_training_run=false`
  - 当且仅当 `distribution_r_track_isolated_training_spec_review.status=isolated_training_spec_ready` 且用户显式批准后，当前允许新增的最小 `R轨` research-only 隔离运行骨架仅限：
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_observation_runtime_last.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_observation_runtime_history/*.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_manifest_last.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_manifest_history/*.json`
  - 该隔离运行骨架固定是 `research-only / isolated-runtime`：
    - 只回答“候选 observation runtime 是否已可供人工显式发起隔离训练实验，以及 rollback trace 是否齐”
    - 必须只复用 `distribution_r_track_observation_candidate + distribution_r_track_isolated_training_spec_review`
    - 只允许写入 `runtime_data/tmp/rl_distribution_risk_isolated_training/`
    - 必须输出 `baseline_observation_schema_version / candidate_observation_schema_version_draft / candidate_feature_set_id_draft / recommended_feature_names / rollback_observation_schema_version / validation_scope_traders`
    - 必须输出 `source_no_write_readout_path / source_spec_review_path / source_observation_candidate_path`
    - 必须保留 `ready_for_runtime_profile=false / ready_for_training_run=false / ready_for_formal_promotion=false`
    - 不允许注册 runtime profile
    - 不允许启动训练
    - 不允许写正式 candidate model、正式 `latest / history / manifest` 或 incumbent registry
    - 不允许改正式 `observation / reward / action / label / serving`
    - `candidate_implementation_ready=true` 只表示 research-only runtime/writer 骨架已齐，不代表训练已启动或允许正式切换
  - 当且仅当 `distribution_r_track_isolated_training_spec_review.shadow_run_preflight_readiness.status=manual_isolated_run_approval_prereqs_ready` 且用户显式批准后，当前允许新增的最小 `R轨` research-only 手动隔离训练入口仅限：
    - `tools/run_distribution_r_track_isolated_training.py`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_run_last.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/distribution_r_track_isolated_training_run_history/*.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/training_runs/<run_id>/manifest.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/training_history.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/tmp/rl_training_progress/*.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/tmp/run_receipts/*.json`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/model_artifacts/models/*`
    - `runtime_data/tmp/rl_distribution_risk_isolated_training/model_artifacts/metadata/*`
  - 该手动隔离训练入口固定是 `research-only / manual-isolated-runner`：
    - 只允许首轮 `stable + trend`
    - 必须直接复用 `distribution_r_track_isolated_training_spec_review + run_scheduled_trader_rl_training_job`
    - 必须强制 `runtime_dir=runtime_data/tmp/rl_distribution_risk_isolated_training`
    - 必须强制 `registry_write_enabled=false`
    - 必须强制 `disable_incumbent_resolution=true`
    - 必须把模型 artifact root 与 run receipt root 都重定向到 `runtime_data/tmp/rl_distribution_risk_isolated_training/`
    - 必须把训练结果汇总写入 `distribution_r_track_isolated_training_run_last.json + history`
    - 不允许写 `runtime_data/training_history.json`
    - 不允许写 `runtime_data/tmp/rl_training_batch_last.json`
    - 不允许写 `runtime_data/trader_rl_incumbent_registry.json`
    - 不允许更新正式 serving snapshot
    - 不允许改正式 `observation / reward / action / label / serving`
  - 当前允许新增的最小 `R轨` research-only 隔离训练结果读板仅限：
    - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_last.json`
    - `runtime_data/research/distribution_r_track/distribution_r_track_isolated_training_result_readout_history/*.json`
  - 该结果读板固定是 `research-only / isolated-training-result-readout`：
    - 只允许复用 `distribution_r_track_isolated_training_spec_review + distribution_r_track_isolated_training_run + training_runs/<run_id>/manifest.json`
    - 只回答“首轮 stable+trend 隔离训练是否已完成、是否仍保持隔离边界、当前是否值得进入人工结果复核/扩圈讨论”
    - 必须显式输出每个 trader 的 `manifest_path / history_path / quality_gate_passed / compare_quality_gate_passed / promotion_decision / registry_write_skip_reason / serving_model_snapshots`
    - 必须显式输出隔离边界检查：`model_artifact_root / run_receipt_root / manifest_path / history_path` 是否都留在 `runtime_data/tmp/rl_distribution_risk_isolated_training/`
    - `ready_for_manual_result_review=true` 只表示“结果已齐且隔离边界仍成立”，不代表正式 RL 放行
    - `ready_for_expansion_discussion=true` 只表示“当前可人工讨论是否继续扩圈”，不代表正式 `observation` 采用或正式训练切换
    - 当 `ready_for_manual_result_review=true` 时，允许进入 `人工审核中心 pending item: distribution_r_track_isolated_training_result:{report_id}`
    - 不允许写正式 `training_history / latest / history / manifest / incumbent registry / serving snapshot`
    - 不允许改正式 `observation / reward / action / label / serving`
  - 当前允许新增的最小 `D轨` 正式化前复核产物仅限：
    - `runtime_data/research/distribution_d_track/distribution_d_track_formal_pre_review_last.json`
    - `runtime_data/research/distribution_d_track/distribution_d_track_formal_pre_review_history/*.json`
  - 该产物固定是 `research-only / pre-review`：
    - 只回答“当前 `D轨` 长窗 research-only 证据，是否已具备进入人工正式复核的条件”
    - 只允许复用 `distribution_d_track_exit_compare + distribution_d_track_backfill + distribution_phase5_gate_review`
    - 只允许把 `D轨` 解释层证据包装成未来 formal review 输入，不允许直接接正式 held / exit 执行链
    - 不允许自动生成正式减仓、退出、清仓、订单或仓位动作
    - 不允许替代人工签出
    - 不允许单独得出正式执行放行结论
    - `ready_for_formal_execution` 必须固定为 `false`
    - 固定只读承接消费者：
      - `runtime_data/trading_plan_brief_last.json.distribution_d_track_formal_pre_review`
      - `runtime_data/review/review_case_pack_last.json.governance_summary.distribution_d_track_formal_pre_review`
      - `runtime_data/review/review_case_pack_last.json.governance_summary.analysis_appendix_references[*].key=distribution_d_track_formal_pre_review`
      - `人工审核中心 pending item: distribution_d_track_formal_pre_review:{report_id}`
    - 上述消费者只允许摘录：
      - `review_status / ready_for_manual_formal_review / ready_for_formal_execution`
      - `manual_signoff_required / recommended_usage_boundary / summary_line / blocking_reasons`
      - `phase5_promotion_view / replayed_window_count / actionable_window_count / delta_future_return_5d_mean / medium_reduce_hint_dominant`
    - 不得把上述只读摘要解释成：
      - `held / exit` 已正式接线
      - 正式减仓 / 退出已自动放行
      - 人工签出已可省略
  - 当前允许复用的最小 `Phase 5` 分轨门槛摘要承接仅限既有产物：
    - `runtime_data/research/distribution_phase5/distribution_phase5_gate_review_last.json`
    - `runtime_data/research/distribution_phase5/distribution_phase5_gate_review_history/*.json`
  - 该承接固定是 `research-only / gate-review`：
    - 只回答“当前 `T/S/R/D` 哪些轨仍被阻断、哪些轨仅可继续收证、哪些轨已具备进入下一步人工研究复核的条件”
    - 固定只读承接消费者：
      - `runtime_data/review/review_case_pack_last.json.governance_summary.distribution_phase5_gate_review`
      - `runtime_data/review/review_case_pack_last.json.governance_summary.analysis_appendix_references[*].key=distribution_phase5_gate_review`
      - `晋升审核页 promotion_review` 的只读复盘摘要
      - `人工审核中心 pending item: distribution_phase5_track_manual_review:{track_id}:{report_id}`
    - 上述消费者只允许摘录：
      - `summary_line / decision_hint`
      - `positive_tracks / blocker_tracks / caution_tracks / ready_for_manual_review_tracks`
      - `track_reviews[*].promotion_view / summary_line`
    - 不得把上述只读摘要解释成：
      - 任一轨已正式放行
      - 任一轨已自动进入正式 selector / RL / held/exit 消费者
      - `ready_for_manual_review_tracks` 已等同人工签出完成
      - `formal_promotion_allowed=false` 可以被页面或人工审核中心自行覆盖

- 当前契约落点
  - 共享代码契约：
    - `share/contracts/distribution_risk_contracts.py`
  - research-only 上游快照：
    - `zservices/preflight/distribution_risk_daily_snapshot_service.py`
  - research-only 事实 producer：
    - `zservices/preflight/distribution_risk_fact_service.py`
  - research-only `T轨` 盘前修订：
    - `zservices/preflight/distribution_t_track_plan_adjustment_service.py`
  - research-only `R轨` 隔离训练规格读板：
    - `zservices/preflight/distribution_r_track_isolated_training_spec_review_service.py`
  - research-only `R轨` 隔离训练 runtime / writer：
    - `zservices/preflight/distribution_r_track_isolated_training_runtime_service.py`
  - research-only `R轨` 手动隔离训练入口：
    - `tools/run_distribution_r_track_isolated_training.py`
  - research-only `R轨` 隔离训练结果读板：
    - `zservices/preflight/distribution_r_track_isolated_training_result_readout_service.py`
  - research-only `D轨` 正式化前复核：
    - `zservices/preflight/distribution_d_track_formal_pre_review_service.py`
  - research-only `Phase 5` 分轨门槛摘要：
    - `zservices/preflight/distribution_phase5_gate_review_service.py`
  - 版本锚点：
    - `DISTRIBUTION_RISK_FACT_SCHEMA_VERSION`
    - `DISTRIBUTION_PLAN_ADJUSTMENT_SCHEMA_VERSION`

- 当前固定边界
  - `distribution_risk_daily_snapshot`
    - 回答“某日某票的结构派发风险原始快照是什么”
    - 当前固定来源优先级：
      - `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json + history`
      - 仅当 `trade_date < 2026-05-15` 时，才允许回退 `runtime_data/tmp/structure_intent_report_last.json + history`
      - `2026-05-15` 及之后的窗口若缺 `fullscope`，必须显式落成缺失窗口，不得静默退回 legacy tmp
    - 允许 latest/history、只读展示、研究对照
    - 不允许直接替代正式 selector 特征计算、正式交易动作或 RL 正式输入
  - `distribution_risk_fact`
    - 回答“某日某票的出货风险事实是什么”
    - `P1-M1` 当前最小实现只允许生成 structure-only facts，watch_list 优先显式入参，缺省回退“候选池 + 当前持仓”聚合
    - 允许 latest/history、只读展示、研究对照
    - 不允许直接替代 selector 内部特征、RL 正式输入、或正式交易动作
  - `distribution_plan_adjustment`
    - 回答“某次盘前修订引用了哪份 baseline/final/default 与哪些风险摘要”
    - 当前固定支持 3 档边界：
      - `research_only`
        - 只允许 research-only 留痕，不允许冒充正式计划主链结果
      - `formal_candidate`
        - 允许生成 formal-candidate `final`
        - `default` 仍保持 `baseline`
        - 只允许 UI / diff / 历史 / 人工评审读取
      - `formal_active`
        - 仅在明确签出后，允许 `default = final`
        - 失败或无调整时必须 fail-closed 到 `baseline`
    - `T轨` 第一版研究实现只允许：
      - 读取 `baseline/default` 既有计划；
      - 生成 research-only `final_candidate`；
      - 写 `distribution_plan_adjustment_last/history`；
      - 对每次 adjustment 同步冻结一份实际使用的 `distribution_risk_fact` 副本，供历史人工复核与手动重放使用；
      - `default_plan_path_after_apply` 继续指向 baseline
    - `T轨` 第一版研究实现不允许：
      - 改正式 `daily_signals` 消费路径；
      - 改 scheduler 主循环；
      - `09:00` 重跑正式全链；
      - 直接把 research-only `final_candidate` 覆盖成正式 `default`
    - 龙虎榜到齐的第一版最小硬条件固定为：
      - 前一交易日 `trad_data/unified/raw/dragon_tiger/YYYYMMDD_dragon_tiger.csv` 已存在且非 0 字节
      - 若文件是 header-only 空快照，也视为“空榜已显式完成”，允许 research-only 继续
      - `cache.json` 同步状态当前只作诊断摘要，不作为第一版 research-only 硬阻断，避免把现有 metadata 欠账误读成业务失败

- 禁止事项
  - 禁止把 `risk_score=NULL` 解释成低风险。
  - 禁止把 `research_only` 或 `formal_candidate` adjustment 结果直接写成正式 `default`。
  - 禁止四轨绕过共享契约，各自发明第二套同义字段名。

0.0F PositionSizing 正式单票仓位 overlay 口径（2026-05-12，强约束）

- 当前正式语义
  - `position_sizing` 是正式交易计划里的单票仓位管理层；它可以有多个模式，但不得新增第二套仓位主链。
  - 当前正式默认模式为 `market_regime_position_overlay_v1`。
  - 该模式当前正式只认 upstream 已给出的安全 `target_position`，再按四档风险 floor 给单票目标仓位设置上限；`learning_intent_successor_v1` 在 PositionSizing 内只保留候选读数与 diagnostics，不再接班正式 target 所有权。
  - 人话：RL / 学习意图先给出原始想法，但正式仓位层现在只负责“上限裁剪”和“风险压降”，不再替它把正式目标往上改。

- 当前正式规则
  - 数据源：`trad_data/unified/raw/index/daily/399006.SZ_daily.csv`（创业板指日线）。
  - 计算口径：只使用 `as_of_date` 之前已经存在的交易日收盘价，禁止用回放窗口结束后的未来价格。
  - 默认单票上限：`0.30`。
  - 短期风险：`3` 个交易日收益 `<= 0` 且 `10` 个交易日收益 `<= -0.03`，单票上限 `0.20`。
  - 极端风险：`30` 个交易日收益 `<= -0.10` 或 `60` 个交易日收益 `<= -0.15`，单票上限 `0.15`。
  - 极端风险优先于短期风险。

- 消费者边界
  - 直接消费者：交易计划生成 `position_sizing` diagnostics 与后续订单构建。
  - 下游仍可继续缩小仓位：TradingPolicy、RebalanceScheduler、risk hard limits、订单构建的一手/现金/风控约束。
  - 下游不得把最终裁剪后的仓位回灌为 RL 原始意图；`local_intended_target_position_before_position_sizing` 仍代表 position_sizing 前的本地学习意图。
  - 不接入低置信 MarketEnv 五轴标签，不改变 RL observation、reward、action_space、training label 或 serving 默认输入。
  - 2026-05-13 起，`position_sizing` 正式市场仓位口径升级为四档：顶层 `position_cap_4_state_read` 以及每票 `market_regime_position_bucket_4_state / market_regime_position_cap_4_state / market_regime_position_cap_4_state_used_for_behavior=true` 是正式字段。旧 `market_regime_position_bucket / market_regime_position_cap` 已从新计划产物退役，不得继续写入；历史计划读取可做 UI fallback，但禁止下游继续把旧字段理解为正式入口。四档必须采用 split-only 口径，`short_risk / extreme_risk` 风险 floor 不得被多指数 raw 读法放松，`normal` 风险 floor 也不得被多指数 raw 读法收紧。
  - `market_regime_position_overlay_4state_candidate_v1` 退为历史/隔离兼容入口，不是另一套风险裁决；只能在显式 `position_sizing_mode_offline_compare` 或隔离计划根中请求。该 candidate 使用与正式 `market_regime_position_overlay_v1` 相同的 split-only 四档 cap，并必须写出 `position_cap_4_state_candidate.used_for_behavior=true` 与每票 `market_regime_position_cap_4_state_used_for_behavior=true`；由于 split-only 继承风险 floor，当前不允许用多指数 raw 风险重判制造收益差异。正式 `config/config.json`、auto policy、scheduler 默认任务不得引用该 candidate；若正式主链误请求，必须显式阻断并回退到 `market_regime_position_overlay_v1`。

- Bayes/Kelly 边界
  - `bayes_kelly` 与 `bayes_kelly_sizing_overlay_v0` 保留为研究/对比链，不静默覆盖当前正式模式。
  - 若正式主链显式请求这两种候选模式，而没有显式 research/compare 放行，则必须 fail-closed 回到 `kelly_cap_only`；只有隔离对比/诊断在显式 `position_sizing_candidate_behavior_allowed_override=true` 时，才允许候选模式真正改动 `target_position`。
  - 若未来申请替换当前正式模式，必须与 `market_regime_position_overlay_v1` 对比收益、最大回撤、闲置资金、换手、手续费/滑点，并保留回滚路径。
  - 人话：当前 30/20/15 是正式上岗仓位规则；Bayes/Kelly 不是废弃，而是继续用成绩单竞争上岗。

- RebalanceScheduler 候选边界
  - 正式默认主路径固定为 `static_urgency_v1(enforce)`；`learning_intent_successor_v1` 只保留给隔离 compare/diagnostics。
  - 若正式主链显式请求 `learning_intent_successor_v1`，而没有显式 research/compare 放行，则必须显式阻断并返回原信号；只有隔离对比/诊断在显式 `rebalance_scheduler_candidate_behavior_allowed_override=true` 时，才允许 successor urgency 真正进入执行节奏。
  - 即使显式请求 successor 做隔离 compare，它也只能改 urgency，不得接管 `target_position` owner；`per_symbol[*].target_position_source` 仍必须读成 `upstream_final_target_position`。
  - 人话：执行层可以在隔离研究里比较“今天推进快一点还是慢一点”，但正式默认不能把 successor 半发布地挂回主链。

- 失败回退
  - 指数文件缺失、字段缺失、历史不足或计算异常时，模式必须显式降级为 no-cap-change / shadow 语义，保留原目标仓位，并在 diagnostics 写明原因。
  - 禁止静默切到 15% 或 20%，也禁止用低置信 MarketEnv 标签替代指数事实。
  - `zservices/market_env/market_index_risk_facts_service.py` 可作为市场层 facts-only 事实生产者，输出与当前 `399006.SZ` 30/20/15 行为等价的风险 floor，以及 `399006.SZ / 000300.SH / 000001.SH` 多指数正式四档读法；`PositionSizing` 正式消费 split-only 后的四档 cap，并把四档写入诊断、UI 和报告。四档必须先应用 `compat_3state_first_then_split_normal_to_strong_or_normal`：风险 floor 原样继承，`normal` 风险 floor 只允许被多指数确认成 `strong` 或保持 `normal`；多指数 raw 风险读法只能留在 `raw_multi_index_read` 诊断，不得自动放大/收缩仓位。cap 行为仍必须保持 `strong=normal=0.30 / short_risk=0.20 / extreme_risk=0.15`。旧三档公开字段不得在新计划产物中继续写入，历史读取只允许 UI fallback；隔离 candidate 可临时让同一套 split-only 四档 cap 生效以生成字段迁移和对照证据，但产物必须落在隔离计划根，不得覆盖正式 `reports/trader_plans` 或正式账本。`strong` 的正式仓位上限必须等同 `normal=0.30`，不得因 strong 自动加仓。第一阶段不得写正式 latest/history/manifest，不得接调度，不得反向改变订单、仓位、RL observation/reward/action、训练 label 或 selector registry。若未来要让多指数 raw 风险重判接管正式 cap，必须另起迁移任务并证明多窗口收益、回撤、换手和手续费/滑点证据胜出。

0.0F1 `INDEX_MINUTE_30M` 指数 30 分钟退役契约（2026-06-11，强约束）

- 当前正式语义
  - `INDEX_MINUTE_30M` 是历史遗留数据类型。由于 Tushare `idx_mins` 当前账号无权限，已退出默认日更、专项补数、数据检查、研究候选和正式/影子消费者。
  - 保留 DataType、历史路径和 metadata 读法只为兼容旧产物、旧测试和人工追溯；新链路不得再依赖该数据。
  - 该数据不得直接或间接改变正式交易计划、资金、订单、仓位、Team Gate、RL observation/reward/action/training label、MarketEnv active model serving 或任何模型 latest/history/manifest。

- 数据类型与 SSOT 路径
  - DataType：`DataType.INDEX_MINUTE_30M = "index_minute_30m"`。
  - 频率固定：`30min`；第一阶段不得扩成 1/5/15/60 分钟可配置族。
  - SSOT 路径：`trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`。
  - 存储模式：`symbol_based`。
  - 首批固定指数 universe：
    - `000300.SH`：沪深300。
    - `000905.SH`：中证500。
    - `000852.SH`：中证1000。
    - `399006.SZ`：创业板指。
  - 不得新增未验证消费者需要的指数集合；如未来新增指数，必须先说明消费者、验收指标和停止条件。

  - 生产者与下载链路
    - 默认日更：禁止纳入 `DAILY_UPDATE_DATA_TYPES`。
    - 非阻断日更：禁止纳入 `DAILY_UPDATE_NON_BLOCKING_DATA_TYPES`；不再以“失败但不阻断”的方式反复请求无权限接口。
    - 专项补数 / 回填 / 数据检查：不得触发 `idx_mins`；只允许历史只读工具展示已存在文件覆盖情况，且必须标记 retired。
    - `INDEX_MINUTE_30M_SYMBOLS` 仅作为历史遗留 universe 说明，不代表未来会自动维护。
    - 允许修改/注册点：
      - `share/types/business/data_types.py`
      - `share/contracts/unified_storage_layout.py`
      - `config/data_download_config.py`
    - `zservices/data/extensions/tushare_download_handler.py`
    - `zservices/data/core/unified_download_core.py`
    - `zservices/data/core/metadata_manager.py`
    - `zservices/data/data_download_web_service.py`
    - `zservices/data/unified_data_status_service.py`
  - 禁止新建第二套下载器、第二套 Tushare client、MarketEnv 专属下载器、独立 scheduler、UI 专属下载路径或绕过统一下载服务的 runtime 开关。
  - Tushare 接口当前按 `idx_mins` 口径理解；已确认当前账号无权限。除非未来另起高风险任务并先更新本契约，否则不得重新启用该接口。

- 落盘字段与 metadata
  - 最小稳定 CSV 字段：
    - `ts_code`
    - `trade_time`
    - `open`
    - `high`
    - `low`
    - `close`
    - `vol`
    - `amount`
  - 稳定写入规则：
    - 合并键：`(ts_code, trade_time)`。
    - 重复记录：保留最后一次拉取结果。
    - 排序：按 `trade_time` 升序。
    - 禁止按日线的 `date/trade_date` 去重逻辑处理分钟数据。
  - metadata 必须至少能表达：
    - `start_date / end_date`：日级覆盖范围，用于兼容现有 symbol_based metadata。
    - `latest_trade_time`：分钟级最新覆盖时间。
    - `bars_per_day_min`：最近检查窗口内单日最少 bar 数。
    - `bars_per_day_median`：最近检查窗口内单日 bar 数中位数。
    - `time_grid_version`：分钟时间网格版本，当前固定为 `cn_a_share_index_30m_v1`。
  - 每个完整交易日应以约 8 根 30 分钟 bar 作为基础完整性原子；低于阈值时不得视为完整。第一阶段不要求自动修复逐 bar 缺口，但必须显式诊断。

- 消费者边界
  - 允许保留兼容壳：
    - `zservices/market_env/market_index_risk_facts_service.py` 只允许输出 `index_minute_30m_read.status=retired`。
    - `zservices/market_env/validation_report_service.py` 只允许输出 retired/unavailable 诊断。
    - `zservices/preflight/distribution_risk_fact_service.py` 的 30 分钟确认候选必须为 retired，不得读取分钟文件生成分数。
    - `zservices/data/unified_data_status_service.py` 默认 metadata 状态检查不得包含 `INDEX_MINUTE_30M`；只有显式传入该类型时，才允许做历史只读 metadata 展示。
  - 禁止读取并改变行为：
    - `stock selection`
    - `TradingPolicy`
    - `PositionSizing`
    - `Team Gate`
    - 订单构建
    - scheduler 主循环
    - RL observation/reward/action/training label
    - MarketEnv active 模型训练与 serving
  - 禁止新增 `index_30m_facts_` 或 `index_minute_30m_shadow_` 新字段；历史字段只能作为 retired 诊断展示。

- 缺失、异常与回退
  - 文件不存在、列缺失、`trade_time` 全部不可解析、权限不可用导致空结果，均必须映射为 `retired/unavailable`。
  - 只读报告必须暴露 `status=retired`、`index_minute_30m_available=false` 和 `reason=idx_mins_permission_unavailable_retired` 或等价诊断。
  - 缺失不得填 0，不得冒充正常样本，不得导致正式交易计划生成失败。
  - 不得因该数据退役而清空既有 latest/history/manifest，也不得阻断正式每日数据采集和交易计划生成。

  - 验收与停止原则
    - 验收重点改为证明默认日更不再请求 `index_minute_30m`，监控/报告不再提示补 `idx_mins`，研究和预检消费者只输出 retired 诊断。
  - 若未来要恢复该数据或替换为其他日内数据源，必须另起高风险任务，补齐数据权限、生产者、消费者、模型版本、feature profile、latest/history/manifest、失败回退、离线对照和人工确认。

0.0G `fix-learn-1` 结构意图 research-only 产物口径（2026-05-13，强约束）

- 当前正式语义
  - `fix-learn-1` 当前定位仍是结构数据服务；除已明确晋级的 LGBM v11 两个结构字段外，默认仍按 research-only 读法处理，不是正式交易信号、仓位输入或 RL 输入。
  - 当前 Phase 1c 只允许把 `Phase 1b` 已验证过的结构研究结果，写入 `runtime_data/tmp` 下的 latest/history/manifest。
  - 人话：这是把“股票结构看得更清楚”的研究结果固定存档，方便后续复盘和只读消费，但还不能直接拿来下单。

- 生产者
  - 服务：`zservices/preflight/structure_intent_phase1a_probe_service.py`
  - CLI：`tools/diagnostics/build_structure_intent_phase1a_probe.py --mode phase1b_scores --write`

- 产物位置
  - latest：`runtime_data/tmp/structure_intent_report_last.json`
  - history：`runtime_data/tmp/structure_intent_report_history/*.json`
  - manifest：`runtime_data/tmp/structure_intent_manifest_last.json`

- 当前字段语义
  - `label_spec_version / score_spec_version`：本轮结构标签和连续分数口径版本。
  - `score_acceptance_read`：连续结构分数在历史窗口上的收益/回撤分层结论。
  - `bucket_mode / bucket_thresholds`：当前研究分桶方式；若为 `adaptive_quantile_v1`，表示按该分数自己的历史分布做四分位分桶。
  - `phase1c_allowed`：当前研究结论是否允许进入 Phase 1c 产物沉淀，不代表正式交易放行。

  - 消费者边界
  - 允许：命令行诊断、后续 research-only 读板、style_fit/RebalanceScheduler 的候选研究评估，以及 LGBM selector 明确晋级字段消费。
  - LGBM 正式边界：自 `2026-05-17` 起，当前正式特征集为 `stock_selection_features_v11_1_energy_profile_trader_specific`；`structure_pullback_quality / structure_distribution_risk_score` 仍是四个 trader 共享正式结构字段，stable 继续使用 `relative_strength_20d / volume_ratio_10d` 并排除 5 个 energy profile 字段，trend/opportunistic/explorer 启用 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / energy_stall_risk / quiet_pullback_quality` 并排除 stable 专用热度字段。结构字段训练读取优先使用 `runtime_data/tmp/structure_intent_fullscope/` 下同日 `symbol_readout_map[*].structure_scores`，缺 fullscope 时才兼容旧 `runtime_data/tmp/structure_intent_report_last.json` 与 history；缺日期或缺单票时保留 `NaN`，不得用未来收益/回撤补值。该授权只覆盖 LGBM selector 特征，不等于结构报告或 energy profile 可进入订单、仓位、TradingPolicy、PositionSizing、RebalanceScheduler 正式裁决或 RL。
  - 禁止：RL observation/reward/action/label、TradingPolicy、PositionSizing、RebalanceScheduler 正式裁决、订单、计划生成；结构意图除 v11 明确字段外不得被解释为正式 LGBM 默认特征。
  - 自动刷新：允许复用正式 `stock_selection` canonical 快照成功后的 best-effort refresh 挂点，自动刷新 `runtime_data/tmp/structure_intent_report_last.json`、history 与 manifest；该刷新必须保持 `research_only=true / formal_use_allowed=false`，失败时只能写 task metadata 或 research-only 状态，不得阻断正式 `stock_selection` 主链。
  - full-scope 自动刷新：自 `2026-05-15` 起，允许在同一挂点 best-effort 追加 full-scope 刷新，固定写 `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json`、`runtime_data/tmp/structure_intent_fullscope/structure_intent_report_history/*.json`、`runtime_data/tmp/structure_intent_fullscope/structure_intent_manifest_last.json`，并固定 `symbol_scope=stock_daily_symbols`。该链服务 LGBM v11 两个正式结构字段、持仓续航 / 止盈节奏 shadow 历史分析、单票结构联动研究与只读读板；若正式 `stock_selection` 只是 partial snapshot，则必须与默认候选池版一起跳过 latest 更新。失败时只能写 task metadata 或 research-only 状态，不得阻断正式 `stock_selection` 主链，不得清空上一版 latest/history/manifest。实现状态：2026-05-15 已完成路径契约收口，调度挂点与消费路径已统一到 `structure_intent_fullscope/` 子目录。
  - UI/AI 展示：允许 `StockSelectionInfoPage`、`TradingPlan diagnostics`、`context_hub` 只读展示该 research-only 产物；展示时必须同时给出中文名、英文字段名和人话解释，避免页面读法与底层字段脱节。
  - `trading_plan_brief` 摘要边界：允许 `trading_plan_brief_last.json.structure_intent_research_summary` 只读复制 `status / mode / phase1c_allowed / window_count_ready / score_acceptance_status / producer_task_type / producer_trace_id / report_last / manifest_last`，以及 `pullback_quality / startup_strength / distribution_risk_score / breakdown_risk_score` 的最小样本数与 5 日收益差摘要；不得在 `trading_plan_brief` 内重算第二套结构结论，不得改变订单、仓位、Team Gate、PositionSizing、TradingPolicy 或 RL 字段。
  - `ICIR / 选股质量` 摘要边界：允许 `build_stock_selection_quality_view_model()` 与 `StockSelectionQualityPage` 只读复制同一份 `structure_intent` research 摘要，作为“解释为什么候选质量强/弱”的补充证据；不得改写 `stock_selection_quality_last.json` 主评分、不得影响 selector adopt、不得变成自动删因子或自动切正式模型的裁决输入。
  - `style_fit shadow / 选股信息` 候选解释边界：允许 `zservices/preflight/style_fit_shadow_report_service.py` 只读复用 `runtime_data/tmp/structure_intent_report_last.json` 最新窗口的 `symbol_readout_map`，缺字段时才回退 `sample_rows_preview`，把单票 `structure_intent_label / structure_intent_risk_flags / structure_intent_label_confidence / structure_intent_score_confidence / structure_intent_pullback_quality / structure_intent_startup_strength / structure_intent_distribution_risk_score / structure_intent_breakdown_risk_score / structure_intent_candidate_readout / structure_intent_source_trade_date` 挂到 `runtime_data/tmp/style_fit_shadow_report_last.json.per_trader[*].top_candidates[*]`；允许 `StockSelectionInfoPage` 只读展示这些字段，回答“候选股票当前结构更像高质量回踩还是派发风险”。`symbol_readout_map` 只是完整候选股票索引，用于避免 `sample_rows_preview` 20 条预览造成覆盖不足，不得被解释成正式排序、selector adopt、订单、仓位、TradingPolicy、PositionSizing、RebalanceScheduler 或 RL 输入。`structure_intent_candidate_readout` 只允许作为候选级研究读法，例如 `pullback_confirmed / distribution_risk_warning / mixed_structure / insufficient_structure_evidence`；这些字段固定 `structure_intent_research_only=true / structure_intent_formal_use_allowed=false`，不得回写正式 style_fit 主分、正式排序、selector registry、订单、仓位、TradingPolicy、PositionSizing、RebalanceScheduler 或 RL 输入。
  - `structure_intent research readout` 边界：允许 `zservices/preflight/structure_intent_research_readout_service.py` 与 `tools/diagnostics/build_structure_intent_research_readout.py` 只读汇总 `runtime_data/tmp/structure_intent_report_last.json.score_rows` 和 `runtime_data/tmp/style_fit_shadow_report_last.json.structure_candidate_readout_counts`，写入 `runtime_data/tmp/structure_intent_research_readout_last.json` 与 history；该产物只能回答“是否值得进入更深 LGBM/stock_selection research-only 候选”，不得读作正式 LGBM 特征已启用、selector adopt、交易信号、仓位或订单依据。UI 复用 `zui/pages/structure_intent_display.py` 统一展示结构意图摘要；独立专题 UI 是后续工作项，不得用临时入口替代正式页面治理。
  - `structure_intent` 质量层边界：允许 `zservices/preflight/structure_intent_phase1a_probe_service.py` 在 report/manifest/sample_rows_preview 中补充 research-only 质量字段，例如 `coverage_ratio / missing_required_features / freshness_days / row_status / forward_path_stability_score / path_stat_confidence / path_stat_confidence_bucket`，回答“这次结构判断的数据覆盖率、缺字段、新鲜度、历史稳定性，以及这类路径统计证据本身靠不靠谱”。这些字段只允许被 `TradingPlan diagnostics`、`ICIR / 选股质量`、`StockSelectionInfoPage`、`context_hub` 只读展示；禁止把它们解释成正式交易放行、正式排序晋升、订单放宽或仓位提升依据。

0.0H 板块日级 resonance facts-only 链（2026-05-15，强约束）

- 当前正式语义
  - `sector_resonance_daily` 是 research-only 的板块连续事实底座，不是 `sector_env_validation_last` 的替代物，也不是正式交易、仓位、RL 或 selector 输入。
  - 该链只回答“当天板块热度共振、广度、集中度这些连续事实是什么”，用于后续持仓续航 / 止盈节奏 shadow、research-only LGBM 候选与只读诊断联动分析。

- 生产者
  - 服务：`zservices/sector/sector_resonance_daily_service.py`
  - 底层事实来源：`zservices/sector/sector_feature_provider.py::SectorFeatureProvider.build_global_sector_summary_feature_frame()`
  - 调度挂点：`zservices/jobs/data_update_scheduler/scheduler_training_mixin_modules/scheduler_training_mixin_market_env_training.py` 的 `facts_refresh_only` sidecar

- 产物位置
  - latest：`runtime_data/sector_resonance_daily_last.json`
  - history：`runtime_data/sector_resonance_daily_history/<date>_sector_resonance_daily.json`
  - manifest：`runtime_data/sector_resonance_daily_manifest_last.json`

- 当前字段语义
  - 核心连续事实：`sector_heat_resonance_score / sector_breadth_ratio / sector_concentration_hhi`
  - 数据留痕：`source_trade_date / as_of_date / freshness / coverage / source_path`
  - 固定边界：`research_only=true / facts_only=true / no_behavior_change=true / formal_use_allowed=false`

- 消费者边界
  - 允许：持仓续航 / 止盈节奏 shadow 设计、research-only LGBM 候选、只读诊断、后续板块+个股联动研究

0.0I `fix-theme-1` 主线结构 research-only 读板原型口径（2026-05-27，强约束）

- 当前正式语义
  - `fix-theme-1` 批次 3 当前只允许落一个 `theme_structure` research-only 当前读板原型，用来回答“今天更像广泛退潮、局部活口、情绪修复、扩散尝试，还是混合轮动”。
  - 该原型只读复用 `market_breadth_daily`、`sector_resonance_daily`、`ths_daily`、`moneyflow_ind_ths`、`moneyflow_cnt_ths` 和 `ths_member` 快照边界，不生成正式交易行为字段，不改正式 `trading_plan_brief_last.json`。
  - 人话：先做一张只读研究卡片，把主线结构今天怎么看说清楚；先不给正式交易简报主链加新负担。

- 生产者
  - 服务：`zservices/preflight/theme_structure_research_readout_service.py`
  - CLI：`tools/diagnostics/build_theme_structure_research_readout.py`

- 产物位置
  - latest：`runtime_data/tmp/theme_structure_research_readout_last.json`
  - history：`runtime_data/tmp/theme_structure_research_readout_history/*.json`

- 当前字段语义
  - `theme_structure_status`：当前研究读法，固定候选为 `risk_off_broad_decline / localized_resilience / emotional_repair / diffusion_attempt / mixed_rotation`。
  - `selected_themes`：按当天 `ths_daily + moneyflow_ind_ths + moneyflow_cnt_ths` 汇总出的前排主题样本，只读表达价格与资金是否共振，不是正式候选池或交易指令。
  - `member_window_segment / member_snapshot_anchor_date / member_lookahead_risk`：只用于标记 `ths_member` 快照边界；当前原型不做龙头历史验证，不得把该字段读成已完成 safe/anchored forward-return 结论。
  - `theme_structure_brief_preview`：未来 `default briefing` 可复用的摘要原型，只做预览，不等于正式 `trading_plan_brief_last.json` 已接线。

- 消费者边界
  - 允许：人工复盘、`fix-theme-1` 批次 3 调试、只读诊断、后续 `default briefing` 原型对齐、validation/review 材料摘录。
  - 禁止：正式 `trading_plan_brief_last.json` 主产物、team briefing、Team Gate、TradingPolicy、PositionSizing、selector registry、订单、仓位、RL observation/reward/action/label/serving、模型 latest/history/manifest。
  - 若未来要把 `theme_structure_brief_preview` 接入正式 `trading_plan_brief_last.json`，必须另起后续批次，先补最小摘要契约和对应 Docker/app 验证；当前批次不得直接把研究原型塞进正式 brief。
  - 自 `2026-05-27` 批次 3.2 起，允许 `trading_plan_brief_last.json.theme_structure_brief` 只读复制 `runtime_data/tmp/theme_structure_research_readout_last.json.theme_structure_brief_preview` 及其最小边界字段 `member_window_segment / member_snapshot_anchor_date / member_lookahead_risk`；不得在 `trading_plan_brief` 内重算第二套主线结构结论，不得改写订单、仓位、TradingPolicy、PositionSizing、Team Gate、selector registry 或 RL 字段。
  - 禁止：正式订单、仓位、TradingPolicy、PositionSizing、selector registry、RL observation/reward/action/label/serving、正式 `sector_env` active pointer

- 失败回退
  - sidecar 刷新失败时只能写 task metadata 或 research-only 状态，不得阻断 `daily_workflow` 主链
  - 不得清空上一版 latest，不得覆盖 `sector_env_validation_last.json`

- 失败回退
  - `write=false` 时必须保持完全 no-write。
  - 缺快照、缺日线、样本不足或验收未通过时，允许写出 research-only 状态和原因，但不得覆盖任何正式 latest/history/manifest。
  - 不得写 `reports/trader_plans/**`、`runtime_data/accounting/**`、`selector_registry`、`rl_serving_current`。

0.1 `share/contracts` 当前正式治理口径（2026-04-10，强约束）

- 当前正式语义
  - `share/contracts` 只承载真正被正式主链消费的共享契约层。
  - `RL 评估 / UI 类型 / GapAnalysis` 都只有单一正式入口；历史草稿、测试专用契约、重复类型定义不得形成第二套标准。
  - 删除旧契约前必须确认正式消费者和 Docker 定向测试，避免训练、回放、计划生成、UI 读板各自读取不同字段口径。

- 当前正式事实
  - `share/contracts/` 只保留正式共享契约文件；文件数量与目录清单以当前仓库事实为准，不在本文件固化易过期数字。
  - 业务子目录不得作为第二套共享契约入口；`__pycache__/` 等运行缓存不属于正式源码，也不应入 Git。
  - 若未来增删正式共享契约文件，必须先更新 `README.md` / 本文件或对应专题契约，再改代码。

- 当前单一正式入口
  - RL 评估契约：`share/contracts/evaluation_contracts.py`
    - `EvaluationConfig / EvaluationResult / RLEvaluationConfig / EnhancedIndividualConfig`
  - UI 正式类型：
    - `share/types/ui_types.py`：`ComponentStatus / ComponentMetadata / RenderContext`
    - `share/contracts/ui_components.py`：`SubPageComponent / ExtendedPageFactory`
  - GapAnalysis：
    - 接口：`share/interfaces/i_gap_analysis_service.py`
    - 类型：`zservices/data/gap_analysis/types.py`
  - 统一数据原始落盘布局契约：`share/contracts/unified_storage_layout.py`
    - `RAW_SUBDIR_BY_TYPE / FILE_SUFFIX_BY_TYPE / get_raw_subdir / get_file_suffix`
    - 语义：只描述 `trad_data/unified/raw` 的目录布局和文件后缀事实，不承载下载、metadata、训练、选股或调度业务逻辑。
    - 兼容入口：`zservices/data/core/unified_storage_layout.py` 只允许薄委托 re-export；不得再新增路径映射或业务规则。
    - 禁止事项：不得借该契约迁移改变路径映射值、文件后缀、DataType、metadata、download core、UnifiedDataManager 读取行为、正式数据产物位置、latest/history/manifest 或训练/选股数据源。

- 变更纪律（强约束）
  - 新增共享契约前，必须先做仓内检索，确认是“复用 / 扩展 / 替换”，禁止未调研直接新建。
  - 禁止为了单个测试、单个页面、单次迁移临时再造一份 `share/contracts/*` 契约文件。
  - 若只是类型复用，优先并入现有正式文件；若只是历史 patch 路径兼容，只允许做极薄 shim（人话：只转发名字，不加新逻辑），并写明移除窗口。

0.2 `share/interfaces` 与 `share/types` 当前正式口径（2026-04-10，强约束）

- 当前正式语义
  - 本节固定共享接口层和共享类型层的正式入口、兼容保留项和新增纪律。
  - 新人或 AI 只看本文件与 `share/README-share-layer.md`，应能知道应该从哪里导入、哪些只是兼容保留、哪些位置不应该再扩张，避免训练、回放、交易计划、治理服务读取不同字段定义。

- `share/interfaces` 当前正式口径
  - `share/interfaces/` 当前以“接口聚合层”方式存在；`__init__.py` 仍是正式对外入口之一。
  - 现阶段不做大删文件，因为大部分接口仍有正式消费者。
  - 当前已从聚合入口收口、不得回流的零正式消费者导出类别：
    - `ILogger`
    - `IServiceContainer`
    - `IServiceFactoryAdapter`
    - `IUnifiedServiceRegistry`（正式运行态注册表只保留 `zservices/interfaces/i_unified_service_registry.py`）
    - `ValidationLevel`
  - 正式推荐：
    - 业务/服务实现若只需要消费接口，优先从 `share.interfaces` 或对应 `share/interfaces/i_*.py` 导入。
    - 涉及关键单一接口源时，优先看接口文件本体，而不是猜测历史 shim。
  - 当前单一正式示例：
    - GapAnalysis 接口：`share/interfaces/i_gap_analysis_service.py`
    - UI 组件接口：`share/interfaces/i_ui_component.py`
    - ModelEvaluator 接口：`share/interfaces/i_model_evaluator.py`
  - 禁止事项：
    - 禁止为了单个实现、单个测试、单次迁移，在 `share/interfaces/` 再造一份平行接口定义。
    - 禁止把 `zservices/interfaces/*`、`zcore/interfaces/*` 里的历史接口直接包装成第二套共享真值源。
  - 当前统一服务注册表特别说明：
    - 当前正式运行态服务注册表接口只保留：`zservices/interfaces/i_unified_service_registry.py`

- `share/types` 当前正式口径
  - `share/types/__init__.py` 仍是“统一类型导入入口”，但只应暴露当前正式主链常用类型。
  - 当前正式推荐：
    - 通用常用类型：`share.types`
    - UI 类型：`share/types/ui_types.py`
    - 数据类型：`share/types/business/data_types.py`
    - 系统服务类型：`share/types/system/service_types.py`
    - 验证结果类型：`share/types/validation_types.py`
  - 当前兼容保留但不建议继续扩张：
    - `share/types/system_types.py`
  - 当前收口后的高层业务枚举入口：
    - `share/types/business_types.py`：只保留 `StrategyStatus / StrategyType / TraderType`

- 当前收口规则
  - `share.types` 顶层只暴露当前正式主链常用类型；历史 contract 类型即使保留在 `share/types/contracts/`，也不得重新扩张为顶层正式推荐入口。

- 后续新增纪律（强约束）
  - 新增共享类型前，先判断它属于：
    - 业务类型：放 `share/types/business/*`
    - 系统服务类型：放 `share/types/system/*`
    - UI 类型：放 `share/types/ui_types.py`
    - 验证结果：放 `share/types/validation_types.py`
  - 禁止为了省事，把新类型继续堆到 `business_types.py` 或 `system_types.py` 这种兼容壳里。
  - 若某类型只被单个模块局部使用，优先留在该模块，不要硬提到共享层。

0.3 `zservices/interfaces` 当前正式口径（2026-04-10，强约束）

- 当前正式语义
  - `zservices/interfaces` 只承载服务层当前仍在消费的最小接口面。
  - 历史数据编排壳不得继续冒充正式标准；零正式消费者文件退役后，Docker 相关测试必须继续通过。

- 当前正式保留
  - `zservices/interfaces/i_unified_service_registry.py`
    - 这是当前正式运行态统一服务注册表接口
  - `zservices/interfaces/i_data_orchestrator.py`
    - 当前只保留最小正式契约：`IDataService / IDataValidationService`

- 边界
  - `zservices/interfaces` 不再承诺完整数据编排接口家族；正式保留运行态服务注册表接口和数据验证服务最小接口。

0.4 `zinfra/interfaces` 当前正式口径（2026-04-10，强约束）

- 当前正式语义
  - `zinfra/interfaces` 只承载基础设施层当前正式仍在消费的最小接口面。
  - 历史 shim 与无人使用旧接口不得继续误导数据下载、数据管理、完整性校验入口；零正式消费者文件退役后，Docker 相关测试必须继续通过。

- 当前正式保留
  - `zinfra/interfaces/data_catalog_service.py`
  - `zinfra/interfaces/i_data_download_service.py`
  - `zinfra/interfaces/i_data_integrity_service.py`
  - `zinfra/interfaces/i_data_manager.py`
  - `zinfra/interfaces/i_data_operation_service.py`

- 边界
  - 缓存契约统一从 `share.interfaces.i_cache_manager` 导入；`zinfra/interfaces` 正式底层接口围绕目录、下载、完整性、数据管理、数据操作。

0.5 `zcore/interfaces` 当前正式口径（2026-04-10，强约束）

- 当前正式语义
  - `zcore/interfaces` 只承载核心层当前正式仍在消费的最小接口面。
  - 历史命令总线、依赖容器、新闻服务、统一下载器空壳不得继续误导核心策略、规则、下载抽象入口；零正式消费者文件退役后，Docker 相关测试必须继续通过。

- 当前正式保留
  - `zcore/interfaces/i_strategy_service.py`

- 边界
  - `zcore/interfaces` 正式保留策略接口；指标标准入口收口到 `zcore.kernel.interfaces`。
  - `zcore/interfaces/i_indicator_calculator.py` 迁移 shim 已退役删除；历史路径不得恢复，测试与消费者必须改读 `zcore.kernel.interfaces.indicator_calculator` 或 `share.interfaces.IIndicatorCalculator`。

0.6 重 I/O 默认落盘纪律（2026-04-16，强约束）

- 当前正式语义
  - 重 I/O 临时产物默认不得写慢盘或 `/app/runtime_data/tmp`。
  - 新增 cache/临时中间产物时必须先选对落盘层；正式证据仍稳定回写，训练、回测、选股对照、compare 的大 cache 优先走 `/tmp` 或 Docker named volume。

- 当前正式约束
  - `/app`（宿主机 bind mount，共享开发层）默认只承载：
    - 源码、文档、Git 资产
    - 正式小文件证据与可审计 latest/history
    - 需要被宿主机直接查看的模型/报告
  - `/tmp` 或 Docker named volume 默认承载：
    - 可重建的大体量临时 cache
    - prepared dataset / shared build cache
    - 长跑/回测/compare 中间产物
    - 研究型临时日志
    - 例如：
      - `RL_TRAINING_PREPARED_CACHE_ROOT`
  - `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT`
    - 共享数据集缓存支持两层复用：第一层用内容寻址全局缓存保留完整扫描生成的宽特征矩阵；第二层允许把宽特征矩阵按请求特征列投影成窄特征视图并重算/复用标签。该能力只用于 paired-control / research training 加速，不改变正式 manifest、quality history 或 selector registry。
    - 复用方向必须是“宽到窄”：例如 v9/v10.1.1/v11 宽缓存可投影给 v6；v6 缓存不能反向生成 v9/v10.1.1/v11 缺失列。命中事件必须显式留痕 `hit_projected_feature_view` 或 `cache_scope=global_content`，正式 adopt 仍只能看 manifest / frozen quality snapshot / repair history。
      - `SECTOR_FEATURE_PROVIDER_CACHE_ROOT`
      - `POSITION_SIZING_MODE_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT`
      - `MAX_POSITION_SIZE_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT`
      - `EXIT_POLICY_OFFLINE_COMPARE_OFF_EVAL_CACHE_ROOT`
  - 任何新增重 I/O 产物，必须优先提供显式根路径配置（如 `*_CACHE_ROOT / *_TMP_ROOT / *_ARTIFACT_ROOT`），禁止把默认路径直接写死到 `/app/runtime_data/tmp`
  - 正式结果与 adopt 证据仍只能看 manifest / registry / repair history / frozen snapshot，禁止把临时 cache 当正式事实源
  - `sector_feature_provider` 属于当前已确认的小文件重 I/O 热点；相关调用容器必须统一注入 `SECTOR_FEATURE_PROVIDER_CACHE_ROOT`，禁止让部分容器继续静默回写 `/app/cache/sector_feature_provider`
  - 测试隔离目录（如 `cache/test`、`temp/test`）默认不属于正式证据层；若确认无正在运行的测试依赖，可按“测试残留”清理，不得误把它们当成正式缓存能力保留理由
  - `tmpfs` 只允许先用于“短命、可重建、收益最高”的窄目录；当前试点只允许：
    - `/tmp/selector_quality_repair/shared_dataset_build_cache`
    - `/tmp/rl_training_prepared`
    - 禁止直接把整个 `/tmp` 作为正式 `tmpfs` 主链
  - 当 `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT` 落在受限 `tmpfs` 时，运行时允许在写缓存遇到 `ENOSPC` 后，自动清理“当前 `paired_control_run_id` 以外”的旧批次临时目录，并仅重试一次；禁止清理正式 `manifest / history / frozen snapshot`。全局内容缓存仍是可重建临时缓存，不得作为正式证据源；若空间不足，优先调大 cache root 或迁到 Docker named volume。
  - 新增重 I/O 功能优先写容器本地快层；只有正式审计结果回写慢盘。
  - 项目默认不把超大内存盘或宿主机 `D:` bind mount 作为正式主链前提；长期复用且文件多的 cache 优先评估 Docker named volume。

---

0. 目录边界：`trad-old-backup/`（旧设计参考，强约束）

- `trad-old-backup/` 是本项目的早期备份，仅用于“旧设计参考”；它不属于当前项目的有效目录边界。
- 禁止任何生产/测试代码对其产生数据交互或依赖（包括但不限于：import 其代码、读取其文件作为运行时输入、向其写入产物）。
- 允许的唯一用法：人工对照阅读；若对照得到结论，必须把“结论与可验证证据”写回 `README.md` 或 `docs/` 的当前文档中，而不是把 `trad-old-backup/` 当成可运行的一部分。
- 可执行验收：在仓库根目录执行 `rg -n \"trad-old-backup\"`，除 `.gitignore` 外不应命中任何业务代码/脚本/测试。

1. TradeGate（门禁）边界（文档约束）

TradeGate 的目标不是“预测”，而是把“是否允许交易/为何允许/证据是什么”变为可回放事实，并可被离线对照验证。

- Gate 的职责（允许）
  - 输出稳定契约的“门禁决策事实”：`trade_enabled/decision/reason/evidence/gate_version_id`；
  - 写入落盘事实（SSOT），供回放、对照、审计与后续进化使用；
  - 默认不改变生产交易行为（例如默认 PASS），直到离线对照（W10）证据充分。
- 进化路径（强约束）
  - 允许按 `gate_version_id` 演进版本：`gate_v0`（facts-only）→ `gate_v1_preview`（输出更强 evidence，但不改变行为）→ `gate_v1_governed_artifacts`（输出治理版并行产物，不破坏默认消费者）→ `gate_v1_enforce`（真正影响交易行为）。
  - 禁止“开关级回滚/开关级回灌”作为方案前提：门禁启用与回滚只能通过
    - `gate_version_id` 的版本推进/回退（代码发布级），以及
    - Git 提交回滚（默认 `git revert`）。
  - 任何会影响交易行为的 `gate_v*_enforce`，必须以“离线对照证据充分”为前置条件；否则视为违反进化边界。
  - 离线对照证据的最小交付物（强约束）：
    - 必须生成可回放的“离线对照报告”并落盘为 SSOT（例如 `runtime_data/trade_gate_offline_compare_last.json`、`runtime_data/trading_plan_offline_eval_last.json` + history）；
    - TradeGate 离线对照必须按同一 `as_of_date + workflow_id` 精确配对 post-signal 与 pre-execution 事实；禁止用 date-only 或 prefix-latest 近似拼接不同 workflow 的证据。人话：研究对照可以隔离数据和产物，但不能把两次不同流水的 A/B 证据拼成一次“看起来完整”的结果。
    - 报告只用于“人工审核与发布级决策”，禁止自动切换/自动晋升/自动启用 enforce；
    - Web/UI 只能做“提示与跳转 + 记录审核确认（ack）”，不得在 UI 内发明门禁规则或绕过发布级流程。
- 实现边界（强约束）
  - canonical 实现必须位于 `zservices`（或更下层）且遵守分层合约；`scripts/*` 只允许作为 CLI / migration shim。
  - 禁止 `zservices/*` 反向依赖 `scripts/*`（否则会引入不可控的导入面与分层污染）。
- Trader/TradingPlan 生成服务的职责（禁止越界）
  - Trader 不得依赖“隐式门禁/口头约定”；必须以落盘事实与契约为唯一依据；
  - 正式交易计划生成服务不得在 UI/脚本层发明新门禁规则绕开 Gate 契约。
 - 失效策略（强约束）
  - 禁止静默降级：门禁依赖缺失/导入失败必须被健康检查与测试捕获；
  - 对生产链路的影响必须可被回归验证（单测/集成/容器健康检查至少其一）。

2. 日常闭环的“信号/计划”统一入口（强约束）

目标：把每日工作流的关键产物（signals / trading_plan）收敛到稳定契约与唯一入口，避免调度器
硬依赖某个 `strategies/*` 或 `scripts/*` 的“临时实现文件”而导致闭环不可验证、不可演进。

- 调度器运行形态（强约束）
  - 生产调度器唯一进程：使用独立 `scheduler` 容器常驻运行（`python -m zservices.jobs.data_update_scheduler`）。
  - Web/UI 禁止内嵌启动 `DataUpdateScheduler`；UI 只读展示与触发稳定入口，不得启动第二个调度器进程污染 SSOT。
  - 心跳 SSOT（仅代表进程存活）：`runtime_data/background_services/scheduler.json`。


- Web/UI 触发任务的跨进程请求契约（强约束）
  - 目标：UI 不直接执行“下载/生成计划/离线评估”等任务；UI 只写入请求事实（SSOT inbox），由 `scheduler` 容器消费并创建 canonical `DataUpdateTaskType` 任务，再写入回执事实（SSOT receipts）。
  - 唯一入口（共享卷 SSOT）：
    - 请求 inbox：`runtime_data/task_requests/inbox/*.json`
    - 回执 receipts：`runtime_data/task_requests/receipts/{request_id}.json`
    - 已处理请求归档：`runtime_data/task_requests/processed/{request_id}.json`
    - 失败请求归档：`runtime_data/task_requests/failed/{request_id}.json`
  - request JSON schema（稳定字段；可扩展但不得改语义）：
    - `request_id`（str，建议 uuid hex）
    - `request_type`（str，白名单：`data_download` / `trader_plan_export` / `trading_plan_offline_eval` / `trade_gate_offline_compare` / `team_gate_long_window_compare` / `trading_account_reset`）
    - `source`（str，例如 `ui:data_management` / `ui:trading_plan` / `cli`）
    - `requested_at`（str，UTC ISO8601）
    - `not_before`（str，可选，UTC ISO8601；仅表示“这个 request 最早何时允许被 scheduler 消费”）
    - `payload`（dict，不同 request_type 的参数体；未知字段允许但必须被 scheduler 忽略或显式拒绝，禁止静默改变生产语义）
    - `payload_hash`（str，sha256；由 `request_type + payload` 的稳定 JSON 计算；用于幂等去重）
  - receipt JSON schema（稳定字段；可扩展但不得改语义）：
    - 透传 `request_id/request_type/source/requested_at/payload/payload_hash`
    - `status`（str：`accepted` / `rejected` / `skipped`）
    - `reasons`（list[str]，仅在 `rejected/skipped` 场景出现）
    - `created_task_ids`（list[str]，accepted 时可能为空：例如“已满足/无需重复创建任务”的幂等优化）
    - `resolved`（dict，scheduler 对 payload 的解析/默认补齐结果；用于可观测性与契约对齐）
    - `processed_at`（str，UTC ISO8601）
    - `processed_at_ts`（float，unix epoch seconds）
  - UI 触发白名单（当前只开放 2 类，强约束）
    - `data_download`：创建 `DataUpdateTaskType.STOCK_PRICE`（支持 `download_mode=initial_download/daily/weekly_redownload`）
    - `trader_plan_export`：创建 `DataUpdateTaskType.TRADER_PLAN_EXPORT`（默认 `plan_generation.mode=generate_if_missing`，避免覆盖 daily_workflow 的当日计划）
    - `trading_account_reset`：创建 `DataUpdateTaskType.TRADING_ACCOUNT_RESET`；UI 只允许提交请求，禁止在 UI 进程内直接归档/删除/播种账户。请求必须带 `confirm_text="确认重置"` 和基于 `TRADING_ACCOUNT_RESET_PASSWORD` 计算的 `auth_proof`；口令只允许来自环境变量/`.env`，不得写入 Git 跟踪文件、runtime JSON 或请求 payload。
  - `data_download` 延迟/补缺语义（发布级，确定性）
    - `not_before` 只用于“稍后再消费同一条正式 request”，不是第二套调度系统；scheduler 在 `not_before > now_utc` 时必须保留 inbox 原文件，等未来 tick 再消费。
    - `margin` 若出现“当日空返回/空表”且其余日更硬依赖已满足，允许 scheduler 自动追加当日定向补拉 request：先延迟 `2` 小时，再延迟 `3` 小时；只补 `margin`，不阻断其余正式日更主链。
    - `margin` 同日补拉仍必须走 `data_download` 正式入口，且正式写盘执行者只能是 `scheduler`；`scheduler_iofast/heavy` 只负责长跑读快照，禁止消费写盘型正式 request。
  - `data_download` 的并发/可观测性约束（新增硬约束，防脑裂/防误点）
    - `scheduler` 必须把 `data_download` 任务的 `pending/running/completed/failed` 快照持续写入统一任务历史目录，禁止只在任务结束后才落盘，否则 UI 无法可靠判断“后台是否仍在下载”。
    - 对 `data_download` 新请求，若当前已有 `pending/running` 的正式下载任务，必须先做“数据类型重叠检查”。
      - 若 `data_types` 有交集，必须 `skipped` 并写回 receipt（例如 `active_data_download_conflict`）；禁止让相同数据类型并行跑两份下载任务。
      - 若任一侧 `data_types` 为空（表示“默认集合/不透明全集”），按保守口径视为“可能重叠”，同样必须 `skipped`。
    - Web/UI 的“初始化数据下载”按钮必须读取上述正式任务快照，在检测到后台仍有 `data_download` 任务活跃时自动置灰；按钮状态切换不得依赖用户手工刷新页面。
    - 活跃任务判断必须只认“当前 `scheduler` 进程启动之后”的 `pending/running` 快照，禁止把旧进程残留的历史快照误判成当前仍在执行。
    - 自 `2026-04-08` 起，活跃任务判断还必须同时满足“与当前 scheduler 启动代际一致 + 未超过运行超时窗口”：
      - scheduler 心跳 SSOT 必须稳定暴露 `boot_id`（每次启动唯一值），新建 `data_download` 任务快照也必须透传同一个 `scheduler_boot_id`，用于排除旧进程遗留的 `running` 假快照。
      - 若 `running` 下载任务快照已超过 `task_timeout` 仍无完成/失败收口，冲突判断不得再把它当作“仍在执行”的正式活任务，避免后续补缺 request 被历史残留任务长期挡住。
  - 运维/CLI 补跑触发（UI 不提供按钮，强约束）
    - `trading_plan_offline_eval`：创建 `DataUpdateTaskType.TRADING_PLAN_OFFLINE_EVAL`（facts-only，对照/评估证据；默认由 scheduler 周末 cron 生成）
    - `trade_gate_offline_compare`：创建 `DataUpdateTaskType.TRADE_GATE_OFFLINE_COMPARE`（facts-only，对照/评估证据；默认由 scheduler 周末 cron 生成）
    - `team_gate_long_window_compare`：创建 `DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE`（sandbox-only，长窗研究/决策证据；正式 request 统一由 `scheduler` / `DataUpdateScheduler` 消费；长跑/长测/重 I/O 推荐走 `scheduler_iofast` 执行环境；仅 CLI/运维补跑，不进 UI）
    - `trading_plan_offline_eval` 前置补链（2026-04-07 起，强约束）
      - scheduler 允许在真正生成 `runtime_data/trading_plan_offline_eval_last.json` 之前，自动补齐最近窗口内缺失的 `reports/trader_plans/{day}/trading_plan_{default|stable|trend|opportunistic|explorer}.json`
      - 触发前提：对应 `runtime_data/stock_selection_history/{day}_stock_selection_by_trader.json` 已存在
      - 执行方式：固定 `generate_if_missing` 语义，只补缺、不覆盖既有历史证据
      - 默认窗口：最近 `60` 个交易日；默认 trader：`default/stable/trend/opportunistic/explorer`
      - 语义：周度离线评估前允许补齐“当天已有选股快照、但漏导出的计划文件”，避免把流程缺口误判成策略没赚钱。
  - 研究入口（正式口径）
    - 长窗 Team Gate 研究已统一纳入 `DataUpdateTaskType.TEAM_GATE_LONG_WINDOW_COMPARE` + `team_gate_long_window_compare`；历史脚本不得恢复为第二套研究或门禁入口。
    - 同一正式入口允许模式参数（强约束：不新增第二入口）：
      - `payload.mode`：`full_research | decision_fast | summary_only`
      - `payload.resume`：bool
      - `payload.reuse_existing_artifacts`：bool
      - `payload.stop_after_stage`：str，可选阶段名；用于阶段性落盘后即停
      - `payload.request_purpose`：str，可选；用于声明这次重研究到底服务哪个业务目的（例如 D0 能力复核）
      - `payload.request_preset`：str，可选；用于声明这次是否命中固定 preset（例如 `opportunistic_held_add_c2`）
      - `payload.full_research_reason`：str；当 `payload.mode=full_research` 时必填，说明为何现在值得启动重研究
      - `payload.operator_acknowledged_heavy_run`：bool；当 `payload.mode=full_research` 时必须为 true，表示操作者已确认这是重型任务
      - `payload.estimated_duration_hint`：str；由提交脚本按当前口径写入，用于提示大致时长，避免把小时级与天级任务混为一谈
    - 模式语义（稳定口径）：
      - `full_research`：完整长窗研究链；必须按两档理解，禁止再把它简化成单一 on/off 对照
        - `capability_validation`：能力复核，确认分批加减仓、目标仓位字段、收益/回撤/换手指标是否贯通；当前命中 `request_purpose/request_preset=opportunistic_held_add_c2` 时，按这档执行，不默认要求 off/apply 多窗口 compare
        - `publish_compare`：发布级对照，确认多窗口后是否优于当前基线；这档才保留 off/apply、多窗口 compare、双路 paper replay 等重型要求
      - `decision_fast`：只读现有正式 SSOT（如 `trading_plan_offline_eval_last.json` / `promotion_evidence_last.json` / `paper_trading_last.json`），生成当前版本是否值得继续投入的轻量结论
      - `summary_only`：只整理当前 sandbox 已有产物；若缺少最终重报告，允许输出 `status=partial` 的阶段总结
    - 统一结果口径（强约束）：
      - 不论哪种 mode，结果都写回同一路径 `.../final_summary.json`
      - `final_summary.json.inputs.mode` 必须保留本次模式
      - `final_summary.json.status=partial` 只能表示“阶段产物已汇总，但完整研究尚未完成”，禁止伪装成完整结论

2.1 `LGBM` 周度自动晋级（强约束）

- 当前正式语义
  - `LGBM` 周度正式训练成功后，允许自动把新 manifest 绑定进 `stock_selector_registry`，避免正式候选池、RL 训练、正式计划生成继续吃旧股票池。
  - 正式选股主链固定为当前 `stock_selector_registry` 指向的 LGBM ranker；若 `lgbm_ranker_enabled=True` 但模型、registry、as_of_date、data_manager 或 stock pool 不可用，必须 fail-fast，禁止回旧规则继续产正式选股。旧规则选股 fallback 入口已退役，旧 `allow_legacy_traditional_fallback` 口径不得恢复或接入 scheduler 正式 `STOCK_SELECTION`。
  - 验收锚点：周训任务 metadata 包含 `auto_promotion`；`runtime_data/stock_selector_registry__global.json` 指向最新正式 manifest；`runtime_data/stock_selector_auto_promotion_last.json` 留下“已生效、待人工知悉”的通知快照。

- 业务语义
  - 只要是覆盖 `stable / trend / opportunistic / explorer` 四个 trader 的正式周训，并且四个 trader 都成功产出模型，就允许自动晋级。
  - 跨 `design_version / feature_set_version / label_family_version / training_profile_id` 也允许自动晋级，但必须在 UI 给出“已知悉”通知。
  - UI 的 ack 仅表示“人已看到”，不阻塞已生效版本，也不回退已生效版本。
  - 自 `2026-04-17` 起，正式 selector manifest / registry metadata 还必须继续绑定 `style_fit shadow` 的最小追踪字段：
    - manifest：`style_fit_source_mode / style_fit_shadow_version_id / style_fit_shadow_label_version / style_fit_shadow_artifact_path / style_fit_shadow_trained_at / style_fit_shadow_status`
    - registry `current.metadata`：在上述字段基础上继续追加 `style_fit_shadow_refreshed_at`
    - 当前 `style_fit_source_mode` 只允许写 `supervised`；历史旧值或缺字段必须在 registry bootstrap / adopt 时规范化到监督式 shadow 元数据；旧人工规则不得作为正式技术选项。
  - 当前自动维护纪律（2026-04-17 起）：
    - 正式 `stock_selection` 成功写出完整 4-trader canonical 快照后，必须自动刷新 `runtime_data/tmp/style_fit_shadow_report_last.json`
    - 若当天只是 partial trader 快照，必须显式跳过刷新，禁止用半成品覆盖正式 `last`
    - 周训阶段若监督式 shadow 尚未刷新，必须写明 `supervised_shadow_pending_refresh_wait_daily_stock_selection`，不得把“旧选股快照 + 新 selector registry”硬拼成新的影子读板
    - full-scope 正式周训成功后，允许复用正式 `stock_selection_history` 与统一监督特征工具重训监督式 `style_fit shadow`；成功时必须把 `style_fit_source_mode` 切到 `supervised` 并更新 `style_fit_shadow_version_id / style_fit_shadow_label_version / style_fit_shadow_artifact_path / style_fit_shadow_trained_at / style_fit_shadow_status`
    - 若当前 formal selector current 来自 `runtime_data/stock_selector_registry__global.json::current` 的 4-trader mixed context，则这次 formal `style_fit shadow` retrain 也必须以该 mixed context 为训练上下文：按 current 的 per-trader `model_path / feature_scope / label_version / metadata` 一次性产出 `stable / trend / opportunistic / explorer` 四个 trader 的监督式 shadow。禁止默认降级成“只吃某个 targeted manifest”的单 trader retrain，并把结果覆盖 formal current 对应的正式 shadow。
    - 若某次监督式 `style_fit shadow` 重训失败，必须保留上一版成功 shadow 元数据并显式写 `style_fit_shadow_status=stale_previous_version_kept`；禁止清空 registry / manifest 里的 shadow 追踪字段
    - 自 `2026-04-18` 起，正式 registry / manifest 若缺少上述 `style_fit shadow` 追踪字段，必须在下一次 registry bootstrap / adopt 时自动补齐，禁止让 UI、读板或 AI 只能靠运行时猜测当前 shadow 来源
    - 自 `2026-04-19` 起，监督式 `style_fit` 已进入正式排序小权重混分：只允许消费 `supervised_shadow_model` 来源，默认 `style_fit_formal_blend_weight=0.10`，正式 `scores` 表示混分后的最终排序分；原始 LGBM 分、LGBM 分位、`style_fit` 分、最终分和缺失原因必须留在 diagnostics。若正式 blend 权重 > 0 但对应 trader 的 shadow 模型或逐票预测缺失，正式选股必须返回明确错误并阻断本次排序，禁止保留纯 LGBM 排序冒充混分结果。禁止再保留 `style_fit` 专用 compare 总分服务。
    - 正式混分缺失策略：当前 trader 没有监督式模型、单票特征缺失、标定缺失或来源不是 `supervised_shadow_model` 时，候选票必须 fail-fast，不得回退纯 LGBM 分位排序，不得回退旧人工启发式 `_style_fit`，不得把缺证据包装成 `fit`。
    - `stock_basic` 行业快照属于按时间点读取的事实源：正式推理、训练数据集和账户暴露读板默认只能使用 `snapshot_yyyymmdd <= as_of_yyyymmdd` 的最新快照。近未来版本只允许显式研究/测试兼容参数打开，正式链不得用未来快照补缺，否则会形成时间穿越数据污染。
    - `supervised_source_guard` 为硬前置：`runtime_data/stock_selector_registry__global.json` 的 `current.metadata.style_fit_source_mode`、`style_fit_shadow_artifact_path` 与 `runtime_data/tmp/style_fit_shadow_report_last.json.style_fit_source_mode` 必须同时指向 `supervised`；任一缺失、非监督式或互相矛盾，都只允许视为研究线索，禁止做正式晋级判断。
    - `style_fit_shadow_report(supervised_bound)` 只回答候选是否符合对应 trader 风格：先看 4 个 trader 的 `style_fit_bucket`，再看各自 `top_candidates[*].style_fit_bucket` 分布。
    - 自 `2026-04-18` 起，`style_fit_shadow_report(supervised_bound)` 必须消费监督式 shadow 模型推理结果，并在候选项写明 `style_fit_score_source=supervised_shadow_model`；监督式模型缺失、加载失败或单票特征不可用时，只能显式写 `missing_supervised_shadow_model`，不得回退旧人工规则。
    - 自 `2026-04-18` 起，监督式 `style_fit shadow` 的训练标签升级为 `style_fit_shadow_label_trader_aligned_v1`：每个 trader 的 shadow 模型必须按自身 LGBM 标签语义构造训练目标，`opportunistic` 对齐 `asymmetric_offense_v2`，`explorer` 对齐 `structural_repair_v1`；禁止继续把 4 个 trader 都当成普通 `open_open_return_v1` 回归。
    - 自 `2026-04-19` 下午起，监督式 `style_fit shadow` 训练还必须显式留痕 `sample_weight_policy_by_trader / sample_weight_summary_by_trader`：默认 `stable / trend / opportunistic=uniform_v1`，`explorer=explorer_repair_focus_v1`。`explorer_repair_focus_v1` 只允许在现有监督式训练链里通过样本权重强调“修复区间、止跌回稳、适度错杀后修复”的历史样本，并压低“过热追涨、未止跌前接入、过于平滑的稳健强票”样本；禁止为此新开第二套 selector 或第二套风格总分。
    - 自 `2026-04-18` 起，监督式 `style_fit shadow` 继续保持“4 个 trader = 4 个独立影子模型”的结构：允许共享基础特征主干，但必须允许按 trader 补个性化特征列，并在模型 artifact / manifest 写明 `feature_cols_by_trader` 与 `label_spec_by_trader`。
    - `style_fit_shadow_report(supervised_bound)` 读取监督式分数时，必须优先按该 trader 模型自己的训练分布做分数标定；artifact 缺少 trader 级标定信息时，只能显式写 `missing_supervised_calibration` 并降低证据等级，不得回退固定人工归一化。
    - `selector_money_first_v2_aux_read` 只做辅助真钱读板，不得替代风格主证据：统一复用正式 `stock_selection_quality` 的 `acceptance_summary.final_score_layer.by_trader[*].weighted_total_score`、`weighted_money_layer.by_trader[*].weighted_top10_avg_return`、`breadth_layer` 与 `pool_health_layer`。
    - 旧的 `style_fit` 专用 compare 入口与计划层专项复核入口均已退役；不得为 `style_fit` 保留第二套选股评分口径，也不得把交易计划、仓位、执行门禁等后续干扰混进第一证据链。
    - 旧人工规则 `style_fit` 已退役，当前代码与文档只保留监督式 shadow 路线；后续增强只能围绕监督式标签、特征、样本质量、标定和小权重生产验证推进。
    - `style_fit` 影子报告只在正式选股快照落盘成功后刷新；周训刚结束但当天尚未重新选股时，不得硬拼新影子读板。
  - 自 `2026-04-18` 起，`held_action_score shadow` 只允许作为已持仓动作解释资产存在：
    - 固定输出：`runtime_data/tmp/held_action_score_report_last.json` 与 `runtime_data/tmp/held_action_score_report_history/*.json`
    - 固定输入：正式交易计划中的 `signals[*].held_reasoning_snapshot`、`signals[*].seat_action_mode`、`signals[*].owner_trader`、`diagnostics.trader.seat_state_action_summary` 与 `trader_evidence.diagnostics.trader.seat_state_action_summary`
    - 固定字段：`schema_version=held_action_score_v0`、`evidence_mode=shadow`、`formal_use_allowed=false`、`rl_visibility=readonly_candidate`
    - 允许追加只读冲突诊断：`formal_action_semantics / same_sell_family_with_formal_plan / strong_formal_action_semantics_conflict` 只用于提示“正式 plan 已明确减仓/清仓，但监督式 shadow 仍唱反调”的样本；不得据此直接改正式持仓裁决或下单。
    - 允许在 `shadow / formal_candidate / H2 same_direction_assist` 范围内追加有界语义桥接：若正式 plan 已给出强 `exit/reduce` 语义，而监督式 shadow 仍输出 `keep`，可以只读方式补 `raw_model_action_hint / action_bridge_applied / action_bridge_version / action_bridge_reason`，并把最终 `action_hint` 有界收口到正式卖方家族；该桥接只能服务同向辅助证据，不得直接改正式订单或把 shadow 升级成主裁决。
    - 固定刷新入口：`zservices/jobs/data_update_scheduler/scheduler_trader_plan_export.py::execute_trader_plan_export`；正式计划文件成功落盘后，必须 best-effort 调用 `generate_held_action_score_report(...)` 刷新 `held_action_score_refresh` metadata，失败只允许记日志与 metadata，不得阻断计划导出主链
    - 禁止事项：不得输出最终下单指令；不得输出最终目标仓位作为裁决；不得作为 RL 训练 label；不得进入 Team Gate 正式权重；不得覆盖 `held_reasoning_snapshot` 原始事实
    - 边界：`held_action_score shadow` 只能整理已持仓动作解释证据，不能升级成新的买卖决策中心。
  - 自 `2026-04-20` 起，`held_action_score` 若继续升级为监督学习 shadow，必须遵守以下生产化治理：
    - 训练频率默认只允许 `weekly shadow retrain`；禁止挂到每日计划导出后做日更重训。
    - 训练前必须先刷新 `runtime_data/tmp/held_action_label_learnability_last.json`，并显式判断本周是否有足够新增有效样本；样本不足时允许跳过重训，只刷新读板。
    - 训练样本来源只允许来自正式语义一致的三层：`reports/trader_plans` official 历史、正式语义 replay/alignment 历史、`runtime_data/reset_archives/trading_reset_*/reports__trader_plans`；禁止混入无法确认语义的一次性 sandbox 计划。
    - 训练 artifact / manifest 必须显式留痕：
      - `held_action_source_mode=supervised_shadow`
      - `held_action_shadow_version_id`
      - `held_action_shadow_label_version`
      - `held_action_shadow_artifact_path`
      - `held_action_shadow_trained_at`
      - `sample_window_months`
      - `sample_sources`
      - `sample_count_by_trader`
      - `label_horizons`
      - `feature_cols_by_trader`
    - 保留策略：至少保留 `latest + 最近 3 次成功版本`；若本轮重训失败，只允许写 `held_action_shadow_status=stale_previous_version_kept` 并继续保留上一版成功 artifact，禁止清空 `latest`。
    - 4 个 trader 必须共用同一训练入口、同一 manifest 结构与同一读板协议；允许成熟度不同，但不得长期拆成两套体系。
    - 4 个 trader 的成熟度和回退必须写入同一份 artifact；样本不足时显式写 `insufficient_samples / fallback_reason` 并允许读板回退 `rule_shadow_baseline`；不得按 trader 拆成两套训练/回退轨道。
    - 标签策略允许因 trader 而不同：`explorer` 可先进入第一版 supervised shadow，`trend` 若类别仍严重偏向 `keep`，只允许先做 `keep_vs_nonkeep` 或 `hold_quality_score`，不得硬上失衡三分类。
    - 监督式 held 当前只允许做 `shadow / formal_candidate / H2 same_direction_assist 只读辅助` 消费：可进入读板/解释/UI/AI 归因，可在正式主链已有同方向 held 动作时写辅助摘要；禁止直接进入正式持仓裁决、最终下单、Team Gate 正式权重或 RL 训练标签。
    - `formal_candidate` 历史证据只允许作为只读汇总资产存在：
      - 固定输出：`runtime_data/tmp/held_action_formal_candidate_evidence_last.json` 与 `runtime_data/tmp/held_action_formal_candidate_evidence_history/*.json`
      - 固定输入：`reports/trader_plans` official 历史、`runtime_data/reset_archives/trading_reset_*/reports__trader_plans`、以及“带历史账户持仓快照”的 replay/alignment 历史；其中自动 latest 默认只聚合 `official + reset_archive`，replay 仅允许在手工研究入口显式开启；禁止把缺持仓上下文的 replay 空计划当作 held 能力失败证据
      - `reports/trader_plans` 作为 official 根时，天然包含 `trading_plan_default.json` 与 4 个 per-trader `trading_plan_{stable|trend|opportunistic|explorer}.json`；禁止为了“放开 per-trader 样本”再复制出 4 份平行根目录。
      - 固定刷新入口：正式 `trader_plan_export` 成功落盘计划文件后，允许 best-effort 刷新一次 evidence latest；失败只允许写 task metadata，不得阻断计划导出主链
      - 固定口径：内部逐日复用 `generate_held_action_score_report(..., evidence_mode=formal_candidate, write=False)`，只统计 `same_direction_with_formal_plan` 与 `formal_candidate_allowed`，不得新建第二套评分算法
      - 固定边界：汇总产物必须保持 `formal_use_allowed=false`，不得触发下单、不得进入正式持仓裁决、不得作为 RL 训练 label
      - 固定解释消费：`held_action_formal_candidate_evidence_last.json` 必须进入 `formal_evidence_summary.held_action_formal_candidate_evidence` 与 `review_case_pack.governance_summary.analysis_appendix_references`；云端 AI / 新窗口复盘必须能看到样本覆盖、扫描窗口和各 trader 同向候选。
      - 边界：该产物只证明历史监督式 held 是否与正式计划同方向，不是新的卖出主裁决。
    - `held_action_score` 若未来申请进入生产持仓链路，必须按以下阶梯推进，禁止从 shadow 一步跳到独立买卖主脑：
      - `H0 shadow`：只读解释，`formal_use_allowed=false`。
      - `H1 formal_candidate`：只读正式候选证据，只统计与正式计划同方向，不改交易。
      - `H2 same_direction_assist`：只能在正式主链已经给出同方向 held 动作时做有界辅助；冲突时不得覆盖正式主链，只能写 conflict diagnostics。
      - `H3 independent_override`：独立覆盖正式 held 动作属于重大行为变更；2026-05-01 起允许 SSOT 默认 `h3_formal_apply_mode=all_held_signals` 的四个正式 trader 一致 held 行为源，H3 会从 learning-intent successor 自动生成 `h3_candidate_held_action / h3_candidate_target_position`，候选仍缺失时自动 no-op。无边界资金放权仍禁止；若未来申请扩大到非 held 动作、席位预算或风险硬线，必须另走正式方案、行为范围签出和可归因新伤害检查。
    - `H3 independent_override` 实施工作项（2026-04-21，强约束）
      - 第 1 步：保持第 2 层当前完成状态，固定读 `formal_evidence_summary.responsibility_layer_2_completion`；该卡只表示 H0-H2 只读/同方向辅助闭环完成且 H3 冻结，不得借此打开正式 H3。
        - 固定读板同步（2026-04-21）：同一完成卡必须同步出现在 `trading_plan_brief_last.json.responsibility_layer_2_completion` 与 `review_case_pack_last.json.governance_summary.responsibility_layer_2_completion`；新人或新 AI 可直接按该卡判断第 2 层当前阶段完成，不得把 H3 冻结误读成第 2 层未完成。
      - 第 2 步：新增统一 H3 准入研究卡，建议键名 `held_action_h3_independent_override_readiness`；必须覆盖 `stable / trend / opportunistic / explorer` 四个 trader，必须共用同一 schema、服务入口、latest/history、读板、测试和全局启用开关，只允许 `readiness_by_trader`、样本证据和特征列清单不同。
        - 固定产物：`runtime_data/tmp/held_action_h3_independent_override_readiness_last.json`
        - 固定历史：`runtime_data/tmp/held_action_h3_independent_override_readiness_history/`
        - 固定 CLI：`tools/diagnostics/build_held_action_h3_independent_override_readiness.py`
        - 固定默认：`apply_path=capital_behavior_change / global_h3_enable_allowed=false / formal_apply_allowed=false / behavior_changed=false / formal_holding_decision_override=false`
        - 固定读板消费者：`formal_evidence_summary.held_action_h3_independent_override_readiness`、`trading_plan_brief_last.json.held_action_h3_independent_override_readiness`、`review_case_pack_last.json.governance_summary.held_action_h3_independent_override_readiness`
      - 第 3 步：新增 Team Gate held 聚合 shadow，建议键名 `held_quality_for_team_gate_shadow`；只能聚合 trader 级 held 稳定度、冲突率、同向率、样本覆盖度，不得把单票 held 建议直接变成 Team Gate 正式权重。
        - 固定产物：`runtime_data/tmp/held_quality_for_team_gate_shadow_last.json`
        - 固定历史：`runtime_data/tmp/held_quality_for_team_gate_shadow_history/`
        - 固定 CLI：`tools/diagnostics/build_held_quality_for_team_gate_shadow.py`
        - 固定默认：`team_gate_shadow_allowed=true / team_gate_formal_weight_allowed=false / behavior_changed=false / formal_holding_decision_override=false`
        - 固定读板消费者：`formal_evidence_summary.held_quality_for_team_gate_shadow`、`trading_plan_brief_last.json.held_quality_for_team_gate_shadow`、`review_case_pack_last.json.governance_summary.held_quality_for_team_gate_shadow`
        - 固定禁止：不得输出单票 held 建议、不得改变 Team Gate 正式权重、不得进入 RL reward / observation / label / serving。
        - 指标语义：`same_direction_rate / conflict_rate` 只表示监督式 held 建议与“当前正式计划原始 held 方向”的相容性/冲突度，不代表正确性、收益能力或正式计划原始方向一定合理；若原始正式动作本身错误，同向率高只说明“和错误基线一致”，不能作为放行 H3、RL 训练或 Team Gate 正式权重的证据。
      - 第 4 步：禁止把 `held_action_score` 作为 RL 主 label；若要研究，只能做 `auxiliary_context_experiment`，不得改默认 reward、observation、训练 label 或 serving，不得把最终 held 裁决回灌给 RL。
        - 固定代码契约：`share/contracts/model_version_contracts.py::get_held_action_rl_feedback_policy_contract()` 与 `validate_held_action_rl_feedback_request(...)`
        - 固定策略：`policy_id=forbid_direct_feedback_except_auxiliary_context_experiment`
        - 固定禁止面：`reward / observation / training_label / serving`
        - 固定允许面：仅显式 `research_mode=auxiliary_context_experiment` 的只读研究上下文；不得改变默认训练、默认推理、正式动作、Team Gate 正式权重或 held 主裁决。
        - 边界：held 模块接走职责后，禁止把其答案回灌给 RL 当标准答案。
      - 第 5 步：H3 小范围正式申请必须拆成“职责承接准入”和“真钱发布安全”两层，不得混用。职责承接准入只看 owner/scope 是否明确、`held_keep/reduce/exit/add` 四类动作是否同一 schema 覆盖 4 trader、latest/history/manifest/读板和消费者契约是否齐、允许/禁止行为差异是否写清、冲突样本是否可解释、是否禁止回灌 RL、是否能用既有备份/开关回滚。`offline_eval / promotion_evidence / profit_path_diagnostics` 只作为真钱发布安全提醒：不要求每次职责迁移都更赚钱，不要求所有窗口同时改善，不得用单窗口 profit fail 阻断职责承接；只有出现 H3 可归因的明确新增收益质量、回撤、换手、费用或执行损耗伤害，或申请无边界资金放权时，才可作为硬停止。若进入正式行为申请，仍必须隔离 compare，不得覆盖正式计划和账户账本；申请范围只能按 action scope / 资金隔离 / 时间窗口缩小，不能按 trader 单独启用。
      - 统一 4 trader 纪律：4 个 trader 必须一齐启用或一齐不启用，不允许 per-trader H3 正式启用开关；业务核心方法、训练入口、服务入口、CLI、读板、测试入口和 gate 口径必须一致；特征不要求完全一致，必须采用“共享 held 因子 + trader 个性化特征”结构，并在 artifact/manifest 写明 `shared_feature_cols / feature_cols_by_trader`。
      - H3 当前阶段完成卡（2026-04-29 更新，强约束）：固定读板为 `formal_evidence_summary.held_action_h3_stage_completion`、`trading_plan_brief_last.json.held_action_h3_stage_completion`、`review_case_pack_last.json.governance_summary.held_action_h3_stage_completion`；固定状态锚点为 `complete_readonly_h3_research_scaffold_formal_override_frozen`；完成卡只表示研究卡、shadow、回灌禁止或职责承接 checklist 已齐，不表示正式 override 放权。`formal_apply_allowed=false / global_h3_enable_allowed=false / team_gate_formal_weight_allowed=false / rl_mainline_feedback_allowed=false` 必须保持；不得读成订单/仓位字段可变、真钱主裁决已放权或 RL 主线可删除。
      - 边界：H3 可研究，但必须四个正式 trader 共用同一套制度；任一 trader 未准备好时，不得让 H3 接管真钱 held 主裁决。
    - `H2 same_direction_assist` 的最低门槛：
      - 统一框架内 4 个 trader 都必须有 readiness 留痕；允许按 trader 显示 readiness 和候选状态差异，但正式启用必须走统一 gate，不得只给某个 trader 单独开正式开关；未成熟 trader 只能 `formal_disabled_with_reason`，不得拆成第二套实现。
      - 目标 trader 不能处于 `insufficient_samples`；样本必须来自 official、reset archive 或带隔离账户快照的 replay。
      - 必须有连续版本 evidence：`same_direction_rate / conflict_rate / formal_candidate_allowed_rate / by_trader`，并保留 trace_id。
      - 必须通过系统级复核：`offline_eval / promotion_evidence / profit_path_diagnostics` 不新增明显收益、回撤、换手、费用损害。
      - UI / AI 读板必须显示当前处于 `shadow | formal_candidate | same_direction_assist` 哪一档。
      - 固定正式读板聚合键：
      - `formal_evidence_summary.held_action_same_direction_assist_apply_request`
      - `trading_plan_brief_last.json.held_action_same_direction_assist_apply_request`
      - `review_case_pack_last.json.governance_summary.held_action_same_direction_assist_apply_request`
      - 该摘要只回答“是否已具备最小自动接线条件、当前是否已自动进入正式同方向辅助层”；只有总 gate 与 apply_candidate compare 同时通过，才允许 `auto_apply_enabled=true`。compare 单卡通过只代表证据来源可用，不能绕过总 gate；若总 gate blocked，headline 必须写“未自动进入”，禁止一边 blocked 一边说已经生效。
      - H2 总 gate 必须区分“compare 未跑”和“compare 已跑但未通过”：只有没有 `held_action_same_direction_assist_apply_candidate_compare.system_review_status` 时，才允许写 `same_direction_assist_compare_not_run`；若 compare 已存在但状态为 `blocked / failed / pending`，必须写 `same_direction_assist_compare_not_passed` 或保留更具体的 `promotion_recommendation_blocked / profit_path_has_dominant_loss_layers / compare_*` 原因，避免重复补同一张证据。
      - H2 总 gate 与 apply_candidate compare 必须输出 `soft_gate_readout`：当 `profitability_gate.status=fail` 但 `decision_level=advisory` 且 `blocks_formal_capital_action=false` 时，只能写成赚钱健康软提醒；不得写入 `promotion_recommendation_blocked`、不得阻断第 2 层当前阶段只读完成、不得阻断 H2 只读辅助证据。
      - 交易简报、复盘包和 UI 证据页必须把 `soft_gate_readout` 展示为“软提醒 / 继续观察”，不得显示成失败、硬阻断或正式放权；UI 只能展示 `blocks_h2_readonly_assist_evidence=false / blocks_layer_2_current_phase_readonly_completion=false` 等只读事实，不得据此改订单、仓位或 held 主裁决。
      - H2 总 gate 若读到 `profit_path_has_dominant_loss_layers`，必须在 `blocking_attribution` 只读字段里透出 `dominant_loss_layers` 及对应 `metric_key / metric_value / loss_signal / headline`；该字段只服务排障、发布降级与下一步优先级，不得作为 H2 同方向辅助自动接线的硬阻断。H2 是否接线看同方向安全护栏：正式主链已经给出同方向 held 动作、H2 不覆盖正式主链、冲突只写 diagnostics、不改订单/仓位/held 主裁决、可回滚。
      - 当前没有正式 `H4` 定义；后续若要新增 H4，必须先写清是否接管 held 主裁决、是否改变真钱行为、对应 `apply_path`、回滚方式和 Docker 验证命令。
      - 第 2 层当前阶段完成卡固定入口：`formal_evidence_summary.responsibility_layer_2_completion`
        - 固定状态锚点：`complete_h0_to_h2_readonly_assist_h3_frozen`。
        - 完成范围：`style_fit` 正式辅助排序 + `held_action_score` 的 `H0 shadow / H1 formal_candidate / H2 same_direction_assist` 只读或同方向辅助闭环。
        - 固定读法：若 `style_fit`、held shadow、formal_candidate、H2 读板均存在，即可判定第 2 层当前阶段完成且 H3 仍冻结；具体状态值以 runtime 读板为准。
        - 若最新正式计划窗口暂时没有 held 动作，`held_action_score_report_last` 可以显示无 held 样本；这不否定第 2 层当前阶段完成。完成卡看的是 held shadow 资产、formal_candidate 历史证据和 H2 读板是否齐备，而不是要求每个最新交易日都出现持仓动作。
        - 固定边界：`H3 independent_override` 必须写 `h3_independent_override_allowed=false`，不算当前阶段缺口；未来若要打开，必须另走 `apply_path=capital_behavior_change`。H3 评审不得要求每次工程改动都单独证明更赚钱；它必须证明的是 held 主裁决职责是否被新模块接住、边界是否清楚、是否不回灌 RL、是否有回滚与隔离 compare，且不得出现可归因的明确收益质量/回撤/换手/执行损耗新伤害。
        - 边界：第 2 层当前只证明非 RL 层已接住“能看、能解释、能同方向辅助”的职责，不得直接改买卖主裁决。
    - `held_action_score` 的 replay 补样本只能走隔离账户快照：
      - 现有 `production_aligned_replay(rebuild_all_with_current_incumbents)` 只能读取 `runtime_data/accounting/account_snapshot_history` 中已有历史快照；如果该目录没有对应日期持仓，它不会凭空知道“那天手里拿着什么票”。
      - 历史账户快照必须包含有效账户上下文：`cash/current_portfolio_value/positions` 至少一项为正。`status=ok` 但现金、总资产、持仓全为 0 的空快照只能视为缺失/无效上下文；回放和离线 compare 必须跳过该日或显式计入缺失，禁止继续生成 `rl_serving_no_actionable_signals` 伪空仓计划。
      - 现有 `paper_trading_last` 能从计划序列生成 `portfolio_history / trade_history`，但非 official plan root 只能做 evidence-only，禁止写官方账户账本。
      - 推荐新增或扩展一条隔离研究链：`replay plan root -> paper trading portfolio_history -> isolated account_snapshot_history -> replay rebuild with account_snapshot_root`；所有产物必须落在独立 trace 目录，不得覆盖 `runtime_data/accounting/*` 或 `reports/trader_plans/*`。
      - 边界：回放模拟历史持仓必须使用独立沙盒账户快照，禁止污染正式账户和正式交易历史。
    - 当前代码已落地的最小实现（2026-04-20，北京时间）：
      - 稳定入口：训练 CLI `tools/diagnostics/train_held_action_shadow_supervised.py`、formal_candidate 证据 CLI `tools/diagnostics/build_held_action_formal_candidate_evidence.py`、训练服务 `zservices/training/held_action_shadow_training_service.py`、formal_candidate 证据服务 `zservices/preflight/held_action_formal_candidate_evidence_service.py`、共享特征/标签/标定 `zservices/training/held_action_shadow_shared.py`、读板服务 `zservices/preflight/held_action_score_report_service.py`。
      - 当前动态状态、最新 artifact、某次 research 数字和 `stable_exit_protection_semantics_v1` 细节以正式 runtime 读板和对应 research 输出为准；RL 职责迁移边界以 `RL_MAINLINE_GUIDE.md` 为准；本文件只保留稳定入口与边界。
      - 研究版 held shadow 特征/标签修法只属于第 2 层 `research-only` 训练/读板能力；禁止直接包装成正式 latest、正式 bridge 或第 5 层 held 主裁决迁移。
      - 边界：该能力已落地最小实现，但仍只属于解释层和同方向辅助层；最新 artifact 与研究样本数不在长期契约中固化。
      - 当前最小验证命令必须走 Docker：
        - `docker compose exec -T app sh -lc "cd /app && pytest -q --no-cov tests/unit/test_held_action_score_report_service.py"`
        - `docker compose exec -T app sh -lc "cd /app && pytest -q --no-cov tests/unit/zservices/training/test_held_action_shadow_training_service.py"`
      - 验收边界：Docker 测试只证明读板和训练服务未破坏，不表示正式交易主裁决已放权。

- 主门禁
  - 正式自动晋级主门禁优先看最近 `8` 周上下文。
  - MoE weekly compare、MoE training/canary 枚举与 `MoESelector` 调度条目均只按历史退役事实理解；禁止恢复为 `12` 个月正式晋级门禁、默认研究入口或训练入口。当前正式周训只认 4 个 trader 的 RL/LGBM 主链。


- 信号生成（Signals）
  - canonical：`zservices/trading/signal_generation_service.py`
  - 输出契约（最小稳定口径）：CSV/DF 至少包含 `symbol` 与 `position_size`（供治理与下游
    兼容使用），其余字段可扩展但不得破坏既有字段含义。

- 交易计划生成（Trading Plan）
  - canonical：`zservices/trading/trading_plan_generation_service.py`
  - 禁止：`zservices/*` 反向依赖 `scripts/*`（若存在，必须迁移为 canonical 入口）
  - 输出契约（最小稳定口径）：在 `output_dir` 内生成 `trading_plan_{trader_type}.json`
    或 `trading_plan_default.json`，并保证 `trading_plan.status` 取值受控（例如 `ok` /
    `no_signals` / `risk_blocked` / `error`）。
    - 证据字段（不改变交易行为，仅用于可回放/可评估）：落盘 JSON 允许包含 `signals`（list），每行至少含 `symbol` 与 `target_position`。
      - Phase A 席位制扩展（最小稳定口径，先 contract-first）：
        - `signals[*].owner_trader`：主责任 trader；兼容期允许缺失，但一旦计划进入席位制语义，该字段必须稳定存在。
        - `signals[*].seat_id`：席位标识；Phase A v1 推荐与 `owner_trader` 相同。
        - `signals[*].supporting_traders`：可选解释字段，仅表示还有哪些 trader 对该 symbol 有支持证据；不得替代 `owner_trader`。
        - `trading_plan.orders[*].owner_trader / seat_id`：执行预览层透传字段；若计划已进入席位制语义，订单与 signal 的责任归属必须一致。
        - `trading_plan.orders[*].policy_scope`：`seat | global`；`seat` 表示 trader 自主动作，`global` 表示全局 policy/团队席位管理层覆盖。
        - `trading_plan.orders[*].override_reason`：当 `policy_scope=global` 时必须显式写入；禁止“系统强制动作”无留痕。
        - `diagnostics.seat_ownership_summary`：facts-only 席位归属摘要；最小建议包含 `owned_symbols / shared_symbols / legacy_unassigned_symbols / owner_assignment_method`。
        - 兼容期约束：在 seat 生产链路尚未全部切换前，最小契约校验允许上述字段缺失；但一旦字段出现，字段名与语义不得改写。
      - 成本口径一致性（Phase C3，强约束）：
        - `plan_metadata.cost_model` 必须记录本次计划生成所使用的成本口径快照（至少包含 `commission` 与 `slippage`）。
        - `runtime_data/trading_plan_offline_eval_last.json` 的回放/评估必须优先复用该 `cost_model`，避免“线上计划 vs 离线评估/回测”口径不一致的脑裂。
        - 若缺失 cost_model：允许回退默认费率，但必须在评估报告中记录 `cost_model_source`（例如 defaults）。
      - 计划输入版本指纹（2026-04-07 起，强约束）：
        - `plan_metadata.generated_at`：本次计划真正落盘时间（UTC ISO8601）。
        - `plan_metadata.plan_type`：当前固定只允许 `official / governed / held_add_experiment`；禁止把临时验证结果直接伪装成正式计划。
        - `plan_metadata.market_env`：必须记录 `feature_profile / model_version / pointer_generated_at / pointer_path`。
        - `plan_metadata.stock_selection`：必须记录 `stock_selector_version_id / manifest_path / design_version / feature_set_version / label_family_version / training_profile_id`；若来源于 `stock_selection_snapshot` 的快照事实，也应尽量补 `candidate_generation_version_id / stock_selector_version_id`。
        - 正式 replay 入口 `tools/replay_weekly_stock_selection_history.py` / `_replay_stock_selection_history_for_days` 必须复用 `load_effective_stock_selector_config` 的当前 selector registry 配置，并在 `runtime_data/stock_selection_history/{day}_stock_selection_by_trader.json` 顶层写入 `stock_selector_version_id`；禁止用基础配置重放后再让计划生成侧用 registry current “补版本号”。
        - 选股快照 schema 强约束：所有新生成的 `runtime_data/stock_selection_history/{day}_stock_selection_by_trader.json` 与 `runtime_data/stock_selection_by_trader.json` 顶层必须写 `snapshot_schema_version=v2`；每个 trader 的 `scores` 必须是与 `selected_symbols` 按索引对齐的数字列表，并写 `score_schema_version`。当前允许值为 `v2_float_aligned` 或已正式签出的 `selector_score_return_blend_v1`。禁止新生产 `{symbol, score, rank}` 旧行格式；历史旧快照只能通过 `tools/migrate_stock_selection_snapshots_to_v2.py` 迁移，不能让计划生成侧重新兼容旧格式。
        - 自 `2026-04-13` 起，`plan_metadata.stock_selection` 进入 `feature_scope_by_trader` 治理准备期：
          - 一旦 selector 正式进入按 trader 区分输入范围，计划元数据必须继续追加 `feature_scope_by_trader / feature_scope_signature_by_trader`；
          - 若当前仍是统一输入，必须显式写 `feature_scope_by_trader=shared_scope_all_traders`，禁止留空；
          - 自 `2026-04-23` 起，正式 selector registry / 因子矩阵必须按“共享底座 + trader 个性覆盖”表达：`shared_selector_base` 记录共同训练底座，`per_trader_overrides` 只记录发生个性覆盖的 trader，`selector_model_matrix_by_trader` 逐 trader 写清 `model_path / feature_scope_id / label_version / override_kinds`。
          - 单 trader 正向结果进入生产时，registry adopt 必须支持 `target_trader_types` 或等价 targeted manifest；非目标 trader 的 `model_path / feature_scope_by_trader / label_version_by_trader` 必须从当前生产版本继承，禁止被 candidate manifest 里的同名字段误覆盖。验收看 targeted adopt 单测和 registry history 回滚记录。
          - 若当前 selector / repair 实验进入正式公平配对口径，相关 manifest / repair 报告必须继续留痕 `paired_control_run_id / paired_control_role / stock_selection_quality_frozen_snapshot_path`，禁止只看会被覆盖的 `last.json`；
          - 自 `2026-04-14` 起，同批正式公平配对实验允许复用 `shared_dataset_build` 临时缓存；自 `2026-05-14` 起，允许升级为内容寻址全局缓存以复用跨批次相同训练窗口 / feature_set / feature_cols / label split 参数的训练集构建结果，但必须同时满足：
            - 统一入口仍是 `tools/run_stock_selector_quality_repair.py`；
            - 同一批 `Run A / Run B / Run B2...` 仍必须显式共用同一个 `paired_control_run_id`，用于 paired-control 身份留痕；缓存复用本身按内容 key 判断，不按实验名放行；
            - 复用允许命中 `STOCK_SELECTION_SHARED_DATASET_CACHE_ROOT/__global_content__/` 下的内容缓存，也允许读取旧批次目录作为兼容回退；命中必须记录 `cache_scope`、`cache_key`、`requested_cache_key`；
            - 若 `tmpfs` 空间不足，允许自动删掉旧 run 缓存目录后重试一次；不得碰正式留痕；全局内容缓存是可重建临时缓存，空间策略后续以 named volume / 显式 cache root 为主，不得把它当正式证据；
            - 正式读板 / adopt 判断仍只能看 manifest、`stock_selection_quality_frozen_snapshot_path`、repair history，禁止把临时 cache 目录当成正式证据；
            - 边界：只允许复用内容 key 完全兼容的旧数据；宽到窄投影允许，窄到宽不允许。
            - paired-control 失败或混合信号需要解释“为什么少赚钱”时，允许使用只读诊断入口 `tools/diagnostics/build_selector_pair_top10_symbol_diff.py` 比较两份 manifest 的同一 trader topK 差异；工具必须优先读取 paired-control 共享数据缓存里的 `group_symbols / parts_X / future_return_parts / future_max_drawdown_parts`，命中后不得重建 SSOT；缓存不存在或旧缓存缺 symbol 时才允许回退重建。同一报告输出只能落到 `temp/` 或显式 `--output` 指定路径，默认消费者是研究复盘 / 人工评审，不得作为正式 adopt 证据替代 `manifest / frozen quality snapshot / repair history`。
            - 该诊断报告可以列出 candidate 新增票、baseline 被挤出票的 `symbol / as_of_date / score / future_return / future_max_drawdown / profile_features`；它不写 selector registry，不更新 latest/history，不改变订单、Team Gate 权重或 held 主裁决。
            - 边界：正式上线仍看 manifest / frozen quality snapshot / repair history；该工具只服务只读差异解释。
          - 自 `2026-05-01` 起，selector 特征集候选允许进入“共享 feature set 公平配对实验”：
            - 统一入口仍是 `tools/run_stock_selector_quality_repair.py`；显式预设包括 `--retrain-feature-set-experiment v7_sector_resonance_candidate`（`feature_set_version=stock_selection_features_v7_sector_resonance_candidate`）、`--retrain-feature-set-experiment v9_structure_intent_candidate`（`feature_set_version=stock_selection_features_v9_structure_intent_candidate`）、`--retrain-feature-set-experiment v10_1_market_heat_plus_structure_candidate`（`feature_set_version=stock_selection_features_v10_1_market_heat_plus_structure_candidate`）、`--retrain-feature-set-experiment v10_2a_market_heat_candidate`、`--retrain-feature-set-experiment v10_2b_structure_candidate`、`--retrain-feature-set-experiment v11_structure_stable_heat_formal` 与 `--retrain-feature-set-experiment v11_1_energy_profile_trader_specific_formal`；
            - 这类实验只允许回答“在同一批考题里，新增候选事实是否改善 4 个 trader 的真钱前排质量”；不得同时混入 label preset、feature scope preset、正式 registry adopt、RL observation schema、订单或仓位变化；`sector_heat_resonance_level_code / sector_heat_trend_phase_code` 不得作为 v7 候选特征；
            - v9 只允许回答“同日结构意图 `structure_pullback_quality / structure_distribution_risk_score` 是否改善 4 个 trader 的真钱前排质量”；训练读取优先使用 `runtime_data/tmp/structure_intent_fullscope/` 下同日 `symbol_readout_map[*].structure_scores`，缺 fullscope 时才兼容旧 `runtime_data/tmp/structure_intent_report_last.json` 与 history；缺失保留 `NaN`，禁止用未来收益/回撤补值；用于训练覆盖率验证的结构意图历史必须显式 `symbol_scope=stock_daily_symbols`，默认 `snapshot_candidates` 只保留给 UI/解释层；
            - v10 只允许回答“共享股票级强弱/量能事实 `relative_strength_20d / volume_ratio_10d`，以及结构质量候选 `structure_pullback_quality / structure_distribution_risk_score`，是否改善同一批考题下的真钱前排质量”；市场级公共背景事实不得混入 v10 截面主排序层；缺失字段保留 `NaN`，禁止补假值；
            - v11.1 当前是正式 LGBM 特征集：四个 trader 共享 `structure_pullback_quality / structure_distribution_risk_score`，`stable` 额外启用 `relative_strength_20d / volume_ratio_10d` 并排除 energy profile，`trend/opportunistic/explorer` 启用 5 个 energy profile 字段并默认排除这两个 stable 热度字段；manifest / repair 报告必须留痕 `feature_set_version=stock_selection_features_v11_1_energy_profile_trader_specific`、`feature_scope_by_trader`、`feature_cols`、`paired_control_run_id`、`paired_control_role` 与 frozen quality snapshot；
            - 正式默认 LGBM 训练、正式 selector registry、正式推理 fallback 必须对齐 `stock_selection_features_v11_1_energy_profile_trader_specific`；v9/v10/v11 系列只保留为候选/历史对照，不得覆盖 v11.1 正式契约。
            - 边界：该入口验证或复现 selector feature set，不直接授权订单、仓位、RL observation 或 Team Gate 行为变化。
          - 自 `2026-04-14` 起，selector 共享基线允许进入“标签域公平配对实验”：
            - 统一入口仍是 `tools/run_stock_selector_quality_repair.py`；
            - 当前最小预设只允许 `l1_raw_return_all / l2_industry_neutral_off_all / l3_time_decay_half_life_42 / l4_raw_return_plus_no_industry_neutral`；
            - 这类实验仍必须留痕 `paired_control_run_id / paired_control_role / training_parameter_snapshot.label_spec_overrides_by_trader`；
            - 自 `2026-04-14 18:00` 起，这类实验的 manifest / repair 报告还必须补充两类老师信号体检字段：
              - `label_distribution_by_trader`：标签分布与极端样本风险；
              - `market_state_slice_diagnostics_by_trader`：收益改善是否集中在特定市场状态；
            - 这类实验默认只改“老师信号”（标签族 / 行业中性化 / 时间衰减），不得顺手混入因子删改；
            - 边界：标签域实验只验证标签变化，禁止同时混入因子删改。
          - 自 `2026-04-16` 起，selector 正式读板 / adopt 判断统一到 `selector_money_first_v2`：
            - 第一层：按 trader 风格加权看 `5d / 10d / 20d / 60d topk_avg_return` 和 `final_score_layer.by_trader[*].weighted_total_score`；
            - 因子晋级按 4 个 trader 分别判断：全部 trader 受益进入共享因子，`1~3` 个 trader 受益进入对应 trader 个性因子，负面 trader 禁止共享；
            - `profitability_gate.status` 与 `mean_cand_minus_eq_ret` 只做整体股票池健康提示，不再一票否决已通过正式配对验证的 per-trader 个性因子；
            - 自 `2026-04-14 20:30` 起，允许补充 `topk_avg_max_drawdown / topk_worst_max_drawdown` 作为低权重辅助验收：
              - 只允许做 tie-break / 轻微扣分，不得盖过第一层真钱结果；
              - 语义：先看真钱结果，再用回撤辅助排序；
            - 第二层辅助确认：看 `top20` 宽口径和核心窗口是否出现明显副作用，避免只靠少数运气股；
            - 第三层辅助解释：最后才看 `rank_ic / decile_spread`，禁止单独依靠排序指标支持 adopt；
            - `1d / 3d` 只允许作为异常观察窗口（例如刚改完后是否出现极端短期失真），禁止作为正式 adopt 主判断；
            - 固定账本：`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`；
            - 边界：per-trader 个性因子按各 trader 自身赚钱节奏验收，禁止用单一长周期硬门否定全部个性因子。
          - 计划元数据必须能回答该计划使用的选股模型版本和每个 trader 的实际因子范围。
        - `plan_metadata.rl_runtime`：至少记录本次计划实际依赖到的 RL 主线指纹；最小建议字段为 `registry_updated_at / incumbents_by_trader / observation_schema_version`。若当前路径拿不到，必须显式写 `unknown`，禁止留空让下游误判。
        - 验收：计划文件必须能回答本次使用的 market_env、stock_selection 与 RL runtime 版本指纹。
      - 计划输入一致性护栏（2026-04-07 起，强约束）：
        - `trading_plan_offline_eval` 必须把窗口终点计划的最小一致性诊断写入 `inputs.plan_input_consistency_window_end`。
        - 该诊断至少要比较：
          - 计划内 `market_env.feature_profile` vs 当前 active MarketEnv pointer；
          - 计划内 `stock_selection.stock_selector_version_id` vs 当前 selector registry；
          - 计划内版本指纹字段是否齐全。
        - 若关键字段缺失或与当前 active 主链不一致，必须显式标记 `stale_plan_inputs=true`，并把原因写入 `missing_metadata_keys / mismatch_fields`；禁止继续把这类结果静默当成“当前主链真实成绩”。
        - 历史计划允许缺旧字段，但离线评估/晋升证据必须把这类计划标记为“仅可做历史参考、不可直接代表当前主链”。
      - Ranker 分数语义（2026-04-07 起，强约束）：
        - `LGBM ranker` 原始 `scores` 是相对排序分数，不是“必须大于 0 才能买”的绝对收益阈值。
        - 计划生成侧若需要把 ranker 分数转成可执行强度，必须显式生成正向 `effective_selection_score`（例如 rank-based / shifted-positive）；同时保留 `selection_score_raw` 供审计。
        - 禁止再把 raw ranker score 的正负号直接当成候选是否可进入计划的硬门槛，否则会把“全负但排序仍有效”的候选池错误清空。
        - 语义：raw ranker 负分只表示批内相对排序，不表示股票绝对不可买。
      - Selector score-return 标定与正式 blend 边界（2026-05-26 起，强约束）：
        - `tools/diagnostics/build_selection_score_saturation_diagnostics.py --evaluate-score-returns` 是只读诊断入口，只允许评估 `open_interval_rank_score / zscore_sigmoid_score / rolling_zscore_sigmoid_score / rolling_score_return_expected_score` 与未来收益的历史分层关系；不得写 selector registry、模型 latest/history/manifest、订单、仓位或正式交易计划。
        - 同日 `open_interval_rank_score` 与同日 `zscore_sigmoid_score` 只能解决顶档去饱和或同日分布压缩，不得被解释成跨日可比的正式解法。
        - 纯 score-return 替换候选的历史评审版本名为 `selector_score_return_calibrated_v1`；它只能使用选股日之前已经发生的历史快照和 forward return 拟合，禁止偷看未来。该纯替换候选未正式签出，当前正式签出的是更保守的 `selector_score_return_blend_v1`。
        - 默认最小历史候选收益样本不少于 `2000`；不足、字段缺失、校准异常或窗口未成熟时，完整 4 trader 正式快照必须显式失败并停止写入，禁止静默回退当前正式 `raw_score / scores`，不得静默置零、清空候选池或改订单仓位。
        - 正式准入主看 `5d / 10d / 20d` 多窗口稳定性；`1d` 只作为短期噪音观察，不得作为单独放行或阻断依据。人话：隔日股票很难稳定预测，能在更稳的中短窗口持续优于 baseline 才有业务价值。
        - 除已正式签出的 `selector_score_return_blend_v1` 外，其他候选校准分在完成正式签出前只能进入 diagnostics / shadow / 隔离 candidate lane；当前只读入口固定输出 `candidate_lane_preview / formal_score_change_review / trading_plan_candidate_diff_precheck` 读板，不得替换 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json` 的正式 `scores`，不得回灌 RL reward、observation、action_space、training label，也不得影响 TradingPolicy、PositionSizing、Team Gate、scheduler 主循环或订单仓位。
        - `trading_plan_candidate_diff_precheck` 只允许做排序差异与既有正式计划重叠预检查；若候选 top10 与当前 raw top10 不一致，或候选 top10 不能覆盖当前正式计划信号 / 订单涉及股票，必须标记需要 bounded behavior diff，不能包装成 no-behavior 替换通过。该预检查不等于已验证 `target_position / action_hint / projection / seat_action_mode / orders / positions` 稳定。
        - 隔离候选计划 diff 只允许在显式请求下运行：输入为正式选股快照的临时副本，只替换副本内 `scores` 为候选 score-return 校准分；输出只能落入 `runtime_data/tmp/selector_score_return_candidate_plan_diff/` 或显式隔离根。该路径允许复用现有 `generate_trading_plan_for_date` 生成隔离 baseline 计划和候选计划，并且只能只读加载同日 `runtime_data/accounting` 账户快照作为计划上下文，避免空 `account_config` 把候选计划误打成 `rl_serving_no_actionable_signals`；多日抽样只能通过显式 `--candidate-plan-sample-days N` 请求。`--candidate-plan-score-policy expected_score_raw_score_blend` 是 `selector_score_return_blend_v1` 的只读前置验证口径：保留大部分原始 `scores`，按显式 `--candidate-plan-raw-score-blend-weight` 小权重叠加 score-return 校准读法，用来观察计划扰动是否低于纯候选分或 raw-rank tie-break；该隔离命令本身不构成正式分数替换许可，正式生效只能走 `scheduler_stock_selection` 的版本化接线。隔离 diff 比较口径固定为“同一当前生成器、同一账户上下文、同一隔离根下的 regenerated baseline vs candidate”，历史正式计划只作路径留痕，不得作为跨日期归因基线；不得覆盖 `reports/trader_plans`、不得写正式 `runtime_data/stock_selection_history`、不得写账本、不得接 scheduler、不得写 selector registry 或模型 latest/history/manifest。
        - 隔离候选计划 diff 的产物只能回答“如果候选分数进入计划生成，`signals / orders / target_position / action_hint / seat_action_mode` 会怎样变化”；同时允许只读输出 top-K 重叠、top-K 顺序错位、权重边界检查等维护观察字段。它不是正式接线许可。只要出现订单、仓位、动作或席位模式差异，必须继续停留在 bounded behavior diff / 研究评审，不能按零行为改动发布。
        - 正式接线口径（2026-05-27 起）：`selector_score_return_blend_v1` 是当前正式 `scores` 生产口径升级，接线点固定在 `scheduler_stock_selection` 写入 `stock_selection_history` 前；默认权重为 `raw_score=0.95 / rolling_score_return_expected_score=0.05`，主 horizon 为 `5d`，校准样本最低要求 `2000`。该口径只允许在完整 4 trader 快照且 4 个 trader 都可完成校准时原子生效；任一 trader 校准历史不足、行情缺失或字段异常时，完整正式快照必须显式失败并停止写入，禁止生成混合分数语义，禁止静默回退原始 `scores`，不得静默置零、清空候选池或改订单仓位。partial snapshot 不是正式 latest 快照，可保持 `v2_float_aligned` 并带 partial suffix 留档，不得伪装成 blend 生效。正式 latest 快照必须写出 `score_policy_version=selector_score_return_blend_v1`，per-trader `score_schema_version` 必须为 `selector_score_return_blend_v1`。
        - `score_return_blend_unavailable_for_complete_snapshot` 是完整正式快照的硬失败，不得被 StockSelector 状态快照、shadow 报告刷新或其他观测增强兜底降级成 warning；任务必须记录 error、写入失败 metadata，并停止继续写正式快照。
        - `selector_score_return_blend_v1` 的 `0.05` 权重是保守边界参数，不是可随手放大的自由调参项；任何把 score-return 权重调出 `[0.03, 0.07]`、改变主 horizon、校准样本门槛或 bucket 规则的修改，都必须另起评审并重新跑交易计划 bounded diff。
        - 若后续申请继续提高 score-return 权重、改 horizon、改 bucket 规则、迁移历史快照或退役原始 `scores` 语义，必须另起任务补版本留痕、生产者 / 消费者边界、交易计划 bounded diff、失败保底和 schema 兼容验证；历史快照不得迁移覆盖，不得在同一轮删除可解释原始分数来源。
      - 证据字段允许扩展 `diagnostics`（dict）：红线层（回测/离线评估/门禁/promotion_evidence）必须为本地 SSOT 可回放事实，不得触网取数；黄线层（计划生成中的 LLM 增强）允许触网，但触网结果必须先落盘为 SSOT 后才能被下游消费。
        - 推荐包含：`diagnostics.market_env`（MarketEnvJudge 概率输出摘要）与 `diagnostics.data_freshness`（本地 OHLCV 覆盖/最新日期）。
        - 行为变更只允许通过显式 policy 字段驱动（例如 `diagnostics.trading_policy`），并且必须落盘：`version` + 参数快照 + 触发原因；禁止隐式“兜底/猜测”改变 orders。
        - `diagnostics.market_env` 可以作为 TradingPolicy 的输入证据之一；其映射必须 deterministic 且可回放，避免“中性=缺数据”的误解。
        - 自 2026-05-14 起，若正式 `position_sizing.position_cap_4_state_read` 可用，TradingPolicy 的正式风险档推导必须优先复用该四档事实；若四档事实缺失，则只允许走 `market_env_behavior_gate` 的保守回退或 `market_regime_missing_conservative_default`，不得再把 `diagnostics.market_env.risk_level` 当正式回退来源。必须在 `diagnostics.trading_policy` 落盘 `risk_level_source` 与 `market_regime_position`，避免把低置信旧字段误读成真实中风险。人话：强/普通/弱/极端弱这条正式市场强弱线，优先级要高于旧 `risk_level`，缺正式事实时宁可保守，也不再信低置信风险标签。
        - TradingPolicy 仅允许作用于 default/team plan；各 trader 单独计划（per-trader artifacts）保持 evidence-only（避免重复换手/重复清仓）。任何非 canonical `default/team` 调用都必须 fail-closed 原样返回，不得把同一套账户层裁剪误接到 per-trader/evidence-only 计划。
        - `market_env` 的 `cap_factor` 仍保留为 governed artifacts 建议来源；当 TradingPolicy 启用时，风险预算以 `diagnostics.trading_policy` 的落盘参数快照为准（而非隐式推断）。
        - Phase 0/1 可观测（facts-only，强约束：禁止静默降级）
          - `diagnostics.degradation_events: list[str]`：当模块“请求 enforce”但实际未生效/回落 shadow/被跳过时，必须在此留痕。
            - `diagnostics.position_sizing`：仓位决策层，负责最终每只票仓位的可解释、可回放、可审计诊断。
              - 约束：必须 fail-closed（证据不足/SSOT 缺失 → 稳定回落到 `kelly_cap_only` 并写明原因；禁止 silent fallback）。
              - 当前正式允许：`kelly_cap_only / market_regime_position_overlay_v1`。
              - 当前正式不允许：因为 `posterior_scale>1`、overlay 看多或 successor 候选 target 更高，就把正式 `target_position` 往上放大。
              - `bayes_kelly / bayes_kelly_sizing_overlay_v0` 只有在隔离 compare/诊断显式打开 `position_sizing_candidate_behavior_allowed_override=true` 时，才允许候选行为真正改动目标仓位；正式主链若显式请求，必须 fail-closed 回到 `kelly_cap_only` 并写清阻断原因。
              - 正式边界透明化（2026-06-04 起；2026-06-10 更新）：`diagnostics.position_sizing.formal_boundary` 至少应包含 `target_owner_effective / behavior_scope_effective / no_amplify_above_baseline / target_owner_handoff_retired / posterior_scale_up_retired / candidate_behavior_allowed / candidate_mode_blocked / candidate_mode_blocked_output_policy`；当显式请求 `learning_intent_successor_v1` 时，还应稳定写出 `successor_target_candidate_used_for_behavior=false`。人话：读板必须能直接确认“正式 target owner 还是上游安全目标，PositionSizing 只做 cap / shrink / fail-closed”，以及“Bayes 候选有没有被正式主链拦住；若未放行，就返回原信号，不用别的模式伪造业务结果”。
              - `bayes_kelly` 仍可显式落盘 `posterior_scale / posterior_shrink / reason`，但当 `posterior_scale>1` 时只允许保留为候选证据，不得直接形成正式加仓。
              - Horizon 成熟口径（2026-05-11 起强约束）：`bayes_kelly` 只能消费已成熟、样本达标且未过期的 horizon；`60d` 证据缺失或未来收益未成熟不得阻断 `5d/20d` 的已成熟证据进入 shadow/paper 验证。若没有任何可用 horizon，必须 fail-closed 回落 `kelly_cap_only`。人话：不能偷看未来，但也不能因为 60 天结果今天还没有，就永远不让 5/20 天历史证据参与仓位缩放。
              - `bayes_kelly_sizing_overlay_v0` 只允许作为显式请求的仓位缩放候选模式：先复用 `bayes_kelly` 的后验/校准缩放，再用 `market_breadth_daily_history` 与 `stock_daily` 的当日及历史事实做 `scale_up / keep_or_cap / scale_down / cash_cap / watch_only` 解释和候选目标仓位。它不得输出买入、卖出、止盈、清仓等 Trader/RL 动作，不得进入 `auto` 默认选择；若市场宽度或个股价格事实缺失，必须回退到原 `bayes_kelly` 结果并写明 `sizing_overlay_skipped:*`。当前即使 overlay 或 posterior 给出 `scale_up` 候选，正式层也不得据此把 baseline target 往上放大。人话：它是资金分配官的候选增强，不是第 5 个交易员，也不是正式加仓开关。
              - 上限：总仓位仍受 `kelly_cap` 上限约束，禁止无限加仓。
              - schema：必须包含 `{apply_mode_requested, apply_mode_effective, status, reason, per_symbol}`（可扩展但不得改变既有字段含义）。
              - 自 `2026-04-05` 起，若 `mode_requested=auto` 或 `mode_requested=bayes_kelly`，建议继续稳定补充两组 facts-only 透明化摘要：
                - `auto_mode_resolution`：至少包含 `status / selected_mode_by_policy / selected_mode_applied / reason / policy_ready_for_governed_enforce / policy_window_end_max / policy_age_days_vs_as_of`
                - `bayes_gate`：至少包含 `status / reason / selected_mode`，并在 `calibration / posterior` 子块内补 `status / reason / ready_for_governed_enforce`；若上游 SSOT 已有样本统计，还应尽量补 `n_samples_total / samples_by_horizon / skipped`
              - 验收：读板必须能区分策略未放行、校准样本不足、分数字段缺失、后验文件过期或不新鲜等降级原因。
          - `diagnostics.rebalance_scheduler`：分批执行器（今日推进多少/为何被约束卡住），必须包含 `{apply_mode_requested, apply_mode_effective, status, reason, constraints, per_symbol}`。
            - 模式（最小稳定集合）：`off | static_urgency_v1 | learning_intent_successor_v1`；旧 `learned_urgency_v1` 已退役，不得作为正式或影子候选继续使用。当前正式默认固定为 `static_urgency_v1(enforce)`；`learning_intent_successor_v1` 只保留给隔离 compare / diagnostics 显式调用，不再作为正式默认主路径。
            - 当前正式语义（2026-05-02 收口）：学习层主读口为 `local_intended_target_position_before_position_sizing`（仓位器前的目标仓位）+ `local_urgency_before_rebalance_scheduler`（今天推进多快）+ `local_action_intent_before_h3_team_gate_orders`（H3/Team Gate 前局部动作意图）；旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback。上游仓位器/护栏先形成 `final_target_position`，执行层再派生 `desired_delta_position = final_target_position - current_position` 与 `scheduled_delta_today`；学习层 `intended_delta_position` 不得和执行层 `desired_delta_position` 混用。
            - 执行层职责边界（强约束）：Scheduler 只负责“把有效目标仓位拆成今天先做多少”，不得自行发明新的交易意图；无论是否存在 successor/local intent 候选，正式执行目标都必须继续读取上游 `final_target_position/target_position`，并显式写明 `target_position_source`。
            - `learning_intent_successor_v1` 职责收口（2026-06-04 更新）：RebalanceScheduler 若被显式用于隔离 compare / diagnostics，只消费 successor 的 `local_urgency_before_rebalance_scheduler` 作为推进速度；目标仓位必须读取上游 PositionSizing 已输出的 `final_target_position/target_position`。若 PositionSizing 的 `learning_intent_governed_apply_guard` 阻断了 successor 目标仓位，RebalanceScheduler 不得继续使用被挡目标，但允许继续使用 successor urgency 推进上游安全目标，并在 diagnostics 写 `learning_intent_target_guard_blocked_urgency_only`。当前正式默认主路径不再依赖该模式。
            - 优先级（防误解）：`local_intended_target_position_before_position_sizing` 是交易员学习层的意图；`final_target_position` 是经过上游仓位器/护栏后的有效目标；`scheduled_target_today` 是执行层今天实际推进到的位置。三者不得混用为同一概念。
            - `per_symbol` 最小字段（字段语义一旦发布不得改写；只允许新增字段）：
              - `current_position`
              - `local_intended_target_position_before_position_sizing`（可选；`learning_intent_successor_v1` 推荐必填；只代表学习层本地意图，不代表正式调度目标 owner）
              - `target_position_source`（当前正式读法固定为 `upstream_final_target_position`；人话：调度层今天推进的是上游已治理后的安全目标，不是 successor candidate target；历史 `upstream_final_target_position_fallback` 只作旧产物兼容）
              - `final_target_position`
              - `desired_delta_position`（规范口径：`final_target_position - current_position`；执行层真正推进的目标差额）
              - `local_urgency_before_rebalance_scheduler`
              - `local_urgency_source`（例如 `local_urgency_before_rebalance_scheduler` / `static_urgency_v1_baseline`）
              - `scheduled_delta_today`
              - `scheduled_target_today`
              - `blocked_reasons`
              - `notes`
            - 降级/待确认（强约束）：当隔离 compare 显式请求 `mode_requested=learning_intent_successor_v1` 但 urgency 输入证据不足、契约字段缺失或治理未放行时，必须 fail-closed 到 `shadow` 并返回原信号，显式记录 `status/reason/degradation_events`；禁止 silent fallback。正式 `static_urgency_v1` 买入/加仓只允许读取 `policy_entry_score` 作为推进强度，缺失或非法时该标的本轮不推进并写入 `policy_entry_score_missing_blocked` / `policy_entry_score_invalid_blocked`，禁止从 `confidence / signal_strength / default_full_urgency` 推导替代业务结果。若仅 successor 目标仓位被 `learning_intent_governed_apply_guard` 阻断，不得阻断本层 urgency-only 调度，但必须显式记录 `learning_intent_target_guard_blocked_urgency_only`。兼容期允许 `static_urgency_v1` 继续双写 legacy `desired_delta`，但新契约字段以 `desired_delta_position` 为准。
            - 离线 A/B 验证（facts-only）：`phase0_offline_compare` 可显式固定两侧 `position_sizing.mode_requested=market_regime_position_overlay_v1`，只切换 `rebalance_scheduler.mode_requested=static_urgency_v1 / learning_intent_successor_v1`；该入口只写 compare 报告与隔离计划根，不得写 `reports/trader_plans` 或 `runtime_data/accounting`，也不得把 backfill 结果冒充 governed-safe。研究扩窗可显式传隔离 `account_snapshot_root`，但快照必须包含有效资金或持仓上下文；空账户快照不得生成伪空仓计划。
            - 护栏优先级（强约束）：ExitPolicy / `trading_policy_stop_loss` 对目标仓位拥有“只减不增”的最终裁决权；Scheduler 不得绕过护栏放大仓位。
          - `diagnostics.exit_policy`：卖出/减仓证据（Phase 1 先 diagnostics-only），必须包含 `{apply_mode_requested, apply_mode_effective, status, reason, calibration_* , per_symbol}`。
        - `diagnostics.trading_policy`（schema_version=1，最小稳定口径建议）
          - `status`: success/skipped/error（必须受控；skipped 必须给出 reason）
          - `policy_version`: 例如 `tp_policy_v1_formal_20260522`
          - `turnover_definition`: `daily_turnover = trade_value / nav`（买入/卖出分别计入 budgets）
          - `inputs`: market_env 摘要 + 账户快照摘要（cash/total_value/positions_count）+ signals 摘要
          - `budgets`: `target_cash_ratio`, `max_daily_turnover_buy`, `max_daily_turnover_sell`（可选 `max_daily_turnover_total`）
            - 入场阈值只读留痕（2026-06-04 起）：`entry_delta_score / entry_threshold_effective` 只允许保留 diagnostics/readback。正式 `apply_trading_policy` 可以继续计算“按旧规则本会挡掉哪些新买入”，并把结果写入 `thresholds.entry_threshold_behavior` 与 `effects.entry_threshold_candidate_*`；但不得再据此把 upstream 已给出的新开仓 `target_position` 直接清零。人话：账户层可以旁观记录“旧规则会卡掉谁”，但不能继续替 RAW 二次决定“这只该不该买”。
            - 统一止盈分批卖只读留痕（2026-06-04 起）：`take_profit_ladder` 只允许保留 diagnostics/readback。正式 `apply_trading_policy` 可以继续计算“按旧规则本会对哪些浮盈持仓做统一减仓”，并把结果写入 `thresholds.take_profit_ladder_behavior` 与 `effects.take_profit_candidate_*`；但不得再据此改写 held winner 的正式 `target_position`。人话：账户层可以旁观记录“旧规则本会卖谁”，但不能继续替 RAW 提前卖赢家。
            - 现金闲置部署（2026-05-11 起）：TradingPolicy 允许在 `idle_cash_deployment.enabled=true`、账户现金显著高于目标留现且存在 upstream 已给出的买入意图时，把有效买入上限从基础 `max_daily_turnover_buy` 有界抬高到 `max_daily_turnover_buy_cap` 以内；必须在 `diagnostics.trading_policy.budgets/effects.cash_deployment` 落盘基础上限、有效上限、现金占比、目标现金占比、触发原因。它当前只允许放松当日买入换手，不得新增股票、不得提高单票 `target_position`、不得抬高 `target_gross_exposure_after_policy_cash`。人话：空仓且已有想买标的时，不应因为低换手规则长期只买一点点；但仍不能越过风险预算和单票上限，更不能因为现金多就让正式层自己变得更看多。
            - 防满仓安全线（2026-05-11 起）：`idle_cash_deployment.min_cash_buffer_ratio` 是最低留现金比例，`idle_cash_deployment.max_gross_exposure_by_risk` 是 low/medium/high 风险档总仓位上限，`idle_cash_deployment.max_daily_turnover_buy_cap_by_risk` 是分风险档的当日买入上限；必须在 `diagnostics.trading_policy.budgets` 落盘 `target_cash_ratio_effective / min_cash_buffer_ratio / max_gross_exposure_cap_by_risk / target_gross_exposure_after_policy_cash`，在 `budgets/effects.cash_deployment` 落盘分风险档有效买入 cap。人话：现金闲置时允许加仓，但不能连续自然推到满仓；高风险状态下即使有买入信号，也要降速扩仓。
            - 现金缓冲动态释放（2026-05-11 起；现已退出正式行为路径）：`idle_cash_deployment.reserve_release_extra_gross_exposure_by_risk` 曾用于在高质量买入信号出现时小幅释放额外总仓位；由于正式主链证据显示其性价比低、且最终订单贡献弱，当前已从 `config/system/trading_policy_config.json` 正式默认配置移除，`apply_trading_policy` 也不得再让它抬高正式 `target_gross_exposure_after_policy_cash`。现阶段只允许保留历史 diagnostics/readback 兼容；若未来重启，只能走隔离候选配置与独立验证任务。
            - 高仓位买入门槛曲线（2026-05-11 起；2026-05-22 退出正式行为路径）：`idle_cash_deployment.exposure_entry_score_curve_by_risk` 曾用于按仓位区间抬高新增买入的 `policy_entry_score` 门槛；由于正式主链证据显示它主要停留在中间层、对最终订单贡献弱，当前已从正式默认配置移除，`apply_trading_policy` 也不得再让它改写正式 `target_position`。现阶段只允许保留历史 diagnostics/readback 兼容；若未来重启，只能走隔离候选配置与独立验证任务。
            - 高置信市场事实 shadow（2026-05-14 起）：`diagnostics.trading_policy.market_fact_shadow_advice`、`market_fact_shadow_advice_v2` 与 `market_fact_attack_quality_shadow_v3` 只允许记录基于 `market_index_risk_facts` 的多指数收益、回撤、波动、成交额分位 facts-only 建议，不得消费低置信 MarketEnv 五轴语义标签，不得改变订单、正式仓位、RL observation、selector registry 或正式计划。`market_fact_shadow_advice_v2` 是更保守研究版：`caution` 只诊断，极端共振时才给轻量降低新增买入预算的 shadow 建议；`market_fact_attack_quality_shadow_v3` 从“弱势减风险”改为“进攻质量许可”，只评估高成交额确认下是否值得释放额外买入加速，`extreme_risk` 默认观察且不得直接抄底或减仓。50 周 pilot 已证明初版行为模拟收益与回撤均略差，禁止正式接线；V3.1 “短促许可 + 冷却 / 去追高”网格仍未通过，最佳候选平均收益约 `-0.1057pp`，因此禁止把市场事实直接接成买入加速；后续若继续，只能研究“持仓续航 / 止盈节奏 shadow”，并重新通过 50 周收益、回撤、闲置现金和换手综合验证。
            - `continuation_policy_v1`（2026-05-15 起；2026-05-22 命名收口）当前保留为 `diagnostics.trading_policy` 下的续航 / 止盈节奏候选证据；旧 `continuation_shadow_v1` 顶层别名自 2026-06-04 起不再新写，只保留给历史计划读板兼容；单票 `hold_extension_shadow / take_profit_slowdown_shadow / continuation_shadow_*` 旧字段继续兼容。当前业务版本统一定义为 `v3.2`：即 `v3.1` 的高置信字段从“买入加速”重定向到“仓位管理 / 持仓续航 / 止盈节奏”的收敛版。它固定读取 `runtime_data/tmp/structure_intent_fullscope/structure_intent_report_last.json` 的同日 `symbol_readout_map[*].structure_scores`、`runtime_data/market_breadth_daily_last.json` 的 breadth 事实，以及正式 `position_cap_4_state_read` 的四档上下文。当前采用双层稳定阈值；实现状态：自 `2026-06-04` 起，由于 `take_profit_ladder` 已退出正式行为路径，`continuation_policy_v1` 也同步退回 diagnostics-only，只保留“按旧行为本可正式生效”的候选读法，不再直接改变正式计划。新计划若要说明历史兼容边界，应读 `history_read_compatibility`，不得再把旧顶层 key/schema 元信息误读成当前正式输出契约。
              - `strong_confirmed_continuation`：`pullback_quality >= 0.45`、`distribution_risk_score <= 0.30`、`breadth >= 0.72`
              - `candidate_continuation_watch`：`pullback_quality >= 0.45`、`distribution_risk_score <= 0.30`、`breadth >= 0.70`
              - 当前两档都只允许作为 diagnostics/readback 候选读法，不得直接接正式行为；`strong_confirmed_continuation` 只是未来若重启“放慢过早止盈/减仓”专项行为时的高置信优先候选档，`candidate_continuation_watch` 仍只允许作为更弱的观察档。
              - 正式边界（强约束）：即使未来重启专项行为，`strong_confirmed_continuation` 也不得覆盖显式 `sell` 信号、`stop_loss_policy`、`risk_hard_limits`、`exit_policy` 或其他更高优先级正式减仓裁决；它只能在“原本会部分止盈/减仓”的情况下保留更多持仓续航，不得放大买入、不得提高仓位上限、不得直接变成市场 4 档参数开关。
              - 2026-05-15 只读统计复核（本地真实历史数据；来源：`runtime_data/tmp/structure_intent_report_last.json + market_breadth_daily_history + trad_data/unified/raw/stock/stock_daily/symbol`）：20 个 structure windows、全市场 `108,988` 条样本中，`strong_confirmed_continuation` 命中 `1,223` 条（约 `1.12%`），属于低频强过滤。5 日前瞻画像：`avg_return=+5.05% / avg_max_drawdown=-3.64% / win_rate=66.34%`，优于非命中样本的 `+1.52% / -3.76% / 54.38%`；10 日画像：`+3.17% / -6.95% / 55.58%`，收益优势收敛且回撤加深。更贴近真实候选/持仓语境的 `trader_hit` 子样本仅 `59` 条，但 5 日画像为 `+9.18% / -4.12% / 72.88%`。结论固定为：当前证据只说明若未来重启该专项行为，优先候选应是 `strong-only -> take_profit slowdown`；它不足以支持自动加仓、显著延长持仓，也不足以支持当前正式直接接线或按市场四档拆正式参数。
              允许输出 `hold_extension_policy_signal / take_profit_slowdown_policy_signal / continuation_policy_status / continuation_policy_tier / formal_behavior_eligible / formal_behavior_scope / structure_readout / market_breadth_read / market_regime_4state_context`，并允许继续保留旧 `*_shadow` 字段作为兼容读法。自 `2026-06-04` 起，顶层必须标明 `used_for_behavior=false / formal_use_allowed=false / formal_use_scope=diagnostic_only`；若要判断“按旧行为它本来能否正式生效”，统一读取每票 `candidate_formal_behavior_eligible / candidate_formal_behavior_scope`。正式四档 `strong / normal / short_risk / extreme_risk` 当前只允许作为上下文和后续参数分层候选证据，不得直接拆成四套不同阈值；若未来要做市场环境适配参数，必须重新证明跨年份收益、胜率、回撤和样本稳定性。
          - `thresholds`: `entry_delta_score`（当前只读留痕，不再正式阻断新买入）, `take_profit_ladder`（当前只读留痕，不再正式分批止盈）
          - `signals[*].policy_entry_score`（强约束，口径防脑裂）：
            - TradingPolicy 的入场阈值比较必须优先使用 `policy_entry_score`（可比较、稳定标尺；通常在 `[0,1]`）。
            - 禁止把 `selection_score/raw_strength/team_score` 这类 **量级约 1e-3~1e-2** 的分数直接用于入场阈值比较（会导致 default/team 计划长期 `no_signals`）。
          - `effects`: `turnover_estimated`, `gross_exposure_before/after`, `holdings_changed_symbols` 等 facts-only 汇总
      - 本地行情读取（强约束，D1/D2）
        - 回测/对照/离线评估链路禁止触发隐式下载；必须只读取本地落盘行情 SSOT（`trad_data/unified/raw/...`）。
        - 统一入口：`zinfra.persistence.unified_data_manager.get_local_unified_data_manager()`（不得在上述链路中使用默认 `get_unified_data_manager()`）。
        - 缺数据策略（强约束，先严格后可解释降级）：
          - 系统性缺失（缺文件 / 关键 SSOT 不存在）：必须 fail-fast（显式报错/显式失败），禁止“空数据继续跑”造成假评估。
          - 数据落后（单个 symbol 的 max_date < as_of/window_end）：允许“可解释剔除”继续跑，但仅限 **<=N 只**；超过阈值必须 fail-fast。
            - N 的 SSOT：`config/config.json::trading_plan_generation.local_market_data_max_behind_symbols`（默认 2）。
          - 个体短历史（新上市/历史不足，min_date 晚于所需窗口起点）：允许“可解释剔除”继续跑，但仅限 **<=N 只**；超过阈值必须 fail-fast（避免 Universe 变形导致评估无意义）。
            - N 的 SSOT：`config/config.json::trading_plan_generation.local_market_data_max_insufficient_history_symbols`（默认 2）。
          - 计划生成证据窗口口径（已确认）：`config/config.json::trading_plan_generation.candidate_ohlcv_lookback_days = 180`（日历天回看窗口，映射到本地开市日窗口）。
        - 预检事实 SSOT（monitoring-only，不改变交易行为）：
          - `runtime_data/local_market_data_preflight_last.json`（+ history）记录 window_start/window_end/缺失/落后/短历史剔除清单等 facts，用于审计与复现。
          - 回放修复（仅限“派生落盘未更新/日期格式混合”导致的 behind；禁止自造修复逻辑）：
            - 原则：只使用既有核心 `UnifiedDataDownloadCore.convert_date_snapshots_to_symbol_store(DataType.STOCK, start_date, end_date)`；通过选择 **最小必要日期范围** 补齐，不改变存储路径/字段/排序契约。
            - 命令模板（容器内，示例）：
              - `docker compose exec -T app sh -lc "cd /app && PYTHONDONTWRITEBYTECODE=1 python - <<'PY'\nfrom pathlib import Path\nfrom share.types.business.data_types import DataType\nfrom zservices.data.core.unified_download_core import UnifiedDataDownloadCore\ncore = UnifiedDataDownloadCore.__new__(UnifiedDataDownloadCore)\ncore.data_root = Path('trad_data/unified/raw')\nprint(core.convert_date_snapshots_to_symbol_store(DataType.STOCK, start_date='2026-01-01', end_date='2026-02-03'))\nPY"`
          - `excluded_symbols` 来源允许两类（都会在计划生成阶段合并并用于过滤 snapshot；不回写 plan_inputs）：
            - 上游显式输入：`plan_inputs.candidate_pool.excluded_symbols`（人工/运维剔除清单）。
            - 计划生成内部自动剔除：local-only preflight + tradability（停牌/不可交易）得出的 `auto_exclusions`（facts-only 写入 `diagnostics.candidate_pool_exclusions.auto_exclusions`）。
      - orders vs signals（强约束，避免 SSOT 脑裂）
        - `signals` 是回放/离线评估的 canonical 事实输入（RealDailyBacktestEngine 回放使用 signals）。
        - `trading_plan.orders` 仅作为“可执行性预览/汇总展示”的产物（例如 scheduler 导出汇总、UI 展示），不得被当作回放 SSOT。
        - 可执行性证据（facts-only，便于解释“为何无订单/订单金额偏小/为何资金利用率低”）：计划生成会在 `diagnostics.executable_orders` 写入
          `missing_price_count/missing_price_preview/transaction_cost_rate/cash_before/cash_after/decision_value`
          以及 `buy_order_count/sell_order_count/buy_value_total/sell_value_total/transaction_cost_estimate_total` 等字段（不改变交易行为）。
        - 另外会写入 `diagnostics.executable_orders.summary`（稳定分桶摘要；即使 skipped/error 也应存在）：`reason_code` + 关键比率（例如 `buy_value_ratio_of_decision_value`），用于 UI 快速展示与排障（facts-only）。
        - 默认计划订单层（2026-04-07 起，强约束）还允许消费 `plan_inputs.default.portfolio_context.seat_state_snapshot` 的只读席位预算事实：当 `approved_buying_power / deployable_cash` 明显不足时，订单层必须先裁小或阻断对应买单，避免把注定会触发 `Insufficient cash` 的买单继续下发到 paper/backtest 执行层。
          - 该裁剪只允许发生在 `trading_plan.orders` 生成阶段；不得反向改写 `signals`
          - 预算口径优先级：同一席位同时存在 `approved_buying_power` 与 `deployable_cash` 时，按更保守者执行
          - 卖单仍可先执行；若同席位先卖出释放资金，后续买单允许复用该席位释放的净现金
          - 边界：计划层必须先消费席位预算事实，避免生成注定因现金不足而被执行层拒绝的买单。
      - Production rule (Phase B): CandidatePool is NOT an order list.
      - Monitoring-only: `TRADING_PLAN_OFFLINE_EVAL` may read `runtime_data/trading_plan_offline_eval_last.json` and record a facts-only summary into `runtime_data/evolution_monitor_history.json` (no behavior change).
        Default generator MUST NOT convert candidate symbol lists into equal-weight orders.
        Per-trader plans MUST carry signals evidence derived from local SSOT snapshots when available (to avoid offline eval empty_universe).
        Default generator id is `zservices.trading.trading_plan_generation_service:tp_v2_team_pipeline`.
      - Phase B2 arbitration (contract-first, evidence-driven):
        - Contracts MUST live in `zservices/trading/contracts/*` (stable dataclasses + JSON mapping).
        - 业务计划本体 MUST 以 `trading_plan_baseline.json -> trading_plan_final.json` 两层表达。
        - `trading_plan_default.json` MUST 仅作为“当前正式计划入口文件”保留给主链消费者；它不是第三类业务计划。
        - Team fusion MUST be deterministic and based on local SSOT only:
          - Candidate/score SSOT: `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
          - Root latest contract（强约束，防止 smoke 污染正式快照）：
            - `runtime_data/candidate_symbols_by_trader.json`
            - `runtime_data/stock_selection_by_trader.json`
            - 以上两个 root latest 只允许“覆盖 stable/trend/opportunistic/explorer 全量 trader 的正式任务”刷新。
            - 单 trader / 部分 trader 的 smoke、排障、定向验证任务，只允许写对应 `*_history/` 的 partial 后缀历史快照，不得覆盖 root latest，也不得覆盖同日期 canonical history。
          - optional facts-only field: `universe_exclusions`（选股阶段“停牌/不可交易”过滤摘要；生产快照通常是全局摘要，replay/backfill 可能是按 trader 分桶；仅用于诊断/解释，不得改变交易语义；计划生成会在 `diagnostics.universe_exclusions` 中透传）
          - Weight evidence SSOT: `runtime_data/trading_plan_offline_eval_last.json` (+ history)
        - Weighting rule (minimal, stable):
          - Prefer horizon=60 metrics when available.
          - Use relative performance vs equal_weight baseline as the primary signal for trader weights.
          - Missing/invalid evaluation evidence MUST NOT silently trigger “candidate => equal-weight orders”; fallback is deterministic neutral trader weights + diagnostics (scores invalid => `no_signals`).
          - Staleness gate（强约束，facts-only safeguard）：若 `runtime_data/trading_plan_offline_eval_last.json.window_end`
            距离当前 `as_of_date` 超过 **10 个交易日**，必须忽略该权重证据（`arbitration_weights.reason=offline_eval_stale`），避免“过期评估”静默污染当日计划。
        - Long-only constraint (A股规则): generated signals MUST NOT contain negative `target_position`.
    - 离线评估证据（强约束，A+B 基线）：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
      - 正式业务评估字段口径固定为：`offline_eval.candidate.metrics.total_return / sharpe_ratio / max_drawdown / volatility / trade_count / win_rate / profit_factor` + `execution_diagnostics.cost.turnover`；缺失字段允许为 `None`，但禁止在 UI/证据层私自再重算第二套。
      - 历史 UI 指标工具已退出现役发布口径；任何发布级结论不得再依赖这类辅助脚本产物。
    - governed artifacts（版本演进规则，强约束）
      - `gate_v1_governed_artifacts` 阶段允许“默认消费者”发布级切换到 governed 口径，但不得通过运行时开关切换（必须代码发布级 + 可回滚）。
      - 输出文件口径（无歧义，供默认消费者使用）：
      - 默认消费的 per-trader 计划文件（行为口径）：`trading_plan_{trader_type}.json`
      - 团队 baseline 证据文件：`trading_plan_baseline.json`
      - 团队 final 证据文件：`trading_plan_final.json`
      - 团队正式入口文件：`trading_plan_default.json`（只做正式入口，不作为第三类业务计划解释）
      - governed 标记：`plan_metadata.governed=true` 且 `plan_metadata.generator_id` 标识为 `tp_v1_governed`。
    - 一致性约束（你已确认）：当同一工作流存在 `cap_factor` 治理建议时，默认消费者对全部 trader 采用一致的治理口径（缺失 per-trader governance 时回退到 default）。

2.0 认知层只读扩展产物（正式契约，强约束）

- 目标
  - 在不改正式交易主链的前提下，补充“相似环境 / 每日简报 / 复盘案卷 / 云端只读归因”这类认知层产物。
  - 这些产物的职责是“解释和汇总”，不是“新建第二套交易/评估系统”。
  - 若补长期记忆，只允许以 `review_case_pack` 为唯一上游，产出提醒与质量统计，不得直接自动改正式交易行为。

- 正式产物路径（规划口径，未实现时也不得改名）
  - `runtime_data/market_env_regime_similarity_last.json`（+ history）
  - `runtime_data/trading_plan_brief_last.json`（+ history）
  - `runtime_data/review/review_case_pack_last.json`（+ history）
  - `runtime_data/review/cloud_review_last.json`（+ history；可选；只读）
  - `runtime_data/review/review_memory_last.json`（+ history；可选；只读）
  - `runtime_data/review/strategy_quality_last.json`（+ history；可选；只读）

- 认知资产固定目录与命名纪律（强约束）
  - 正式财富根目录：`runtime_data/`
  - 正式复盘资产目录：`runtime_data/review/`
    - 固定文件：
      - `runtime_data/review/review_case_pack_last.json` + `runtime_data/review/review_case_pack_history/*.json`
      - `runtime_data/review/review_memory_last.json` + `runtime_data/review/review_memory_history/*.json`
      - `runtime_data/review/strategy_quality_last.json` + `runtime_data/review/strategy_quality_history/*.json`
      - `cloud_review_last.json` + `runtime_data/review/cloud_review_history/*.json`
  - 正式日级认知资产：
    - `runtime_data/market_env_regime_similarity_last.json`
    - `runtime_data/trading_plan_brief_last.json`
  - 测试态镜像根目录：`runtime_data/test/`
    - 规则：目录结构尽量镜像正式目录；测试/临时工具不得发明第二套命名风格
  - 命名纪律：
    - `*_last.json` = 最新正式快照
    - `*_history/*.json` = 历史快照
    - 禁止出现同义漂移文件名，例如“final / latest_v2 / backup_latest / review_memory_new”
  - 新窗口 AI 固定访问顺序：
    - 先读 `runtime_data/review/review_case_pack_last.json`
    - 再读 `runtime_data/review/review_memory_last.json`
    - 再读 `runtime_data/review/strategy_quality_last.json`
    - 再看 `runtime_data/review/cloud_review_last.json`
    - 最后补 `runtime_data/trading_plan_brief_last.json` 与 `runtime_data/market_env_regime_similarity_last.json`
  - 强约束：
    - `runtime_data/test/*` 只用于临时验证和新窗口分析输入，不得冒充正式财富
    - 若需追历史样本，只允许从对应 `*_history/*.json` 读取

  - 只读复用现有 SSOT（强约束）
  - `docs/archive/fix-menv-2-archive.md` 是 MarketEnv / SectorEnv 状态分类路线停止后的新设计入口：后续环境输入增强默认转向“原始准确事实喂给 RL”，优先复用指数 OHLCV、市场广度、板块行情、资金流、成分数量、组合/执行事实，以及 MarketEnv 概率分布和 entropy 这类连续不确定性事实；不得继续把 `MarketStateLayeredShadow`、趋势 override、SectorEnv governed-safe samples、五轴候选状态、板块生命周期状态或同类规则状态包装成正式 RL observation、reward、action、label、serving、订单、仓位、Team Gate 或 selector registry 输入。若要实现新 observation，必须先补版本契约、feature_set_id、manifest、消费者边界、失败回退和 Docker 测试。
  - `docs/archive/fix-menv-1-archive.md` 仅作为旧 MarketEnv / SectorEnv 状态路线停止证据的压缩归档：它不再承担执行计划，不得被用作恢复旧五轴、分层 shadow、趋势 override 或 SectorEnv 状态主链的依据。
  - `d1_observation_v10_raw_env_facts` 是 fix-menv-2 的 RL observation candidate：`d1_observation_v10_3_raw_env_sector_facts` 继续保持 formal/rollback；v10 只在显式 schema/profile 请求时启用，MarketEnv 输入为 9 维概率核心 + 6 维 raw index facts，不读取五轴 candidate、硬标签、板块生命周期状态或 UI 状态结论；market breadth 历史 reader 第一期暂缓时必须在 manifest/coverage 写明 `raw_breadth_deferred_reason`。2026-05-07 最小 smoke 只能证明 v10 raw facts 可被训练链路吃入、candidate lifecycle 护栏可阻断晋级，不得读作 v10 已经正式赚钱或可替换当前正式。v10.1 是否接入 raw breadth / sector raw facts，必须先读取 `runtime_data/raw_snapshot_coverage_last.json` 的 `market_breadth_history / sector_global_snapshots / rl_raw_env_facts_readiness` facts-only 覆盖证据；该证据只允许回答“覆盖是否足够”，不得改变训练、交易、仓位、Team Gate 或正式 registry。
  - `d1_observation_v10_1_raw_env_facts` 是 v10.1 raw breadth RL observation candidate：只在显式 schema/profile 请求时启用，MarketEnv 输入为 9 维概率核心 + 6 维 raw index facts + 5 维 market breadth raw facts；`market_breadth_ratio / market_breadth_5d_avg / market_breadth_up_count / market_breadth_down_count / market_breadth_missing_flag` 只能从 `runtime_data/market_breadth_daily_history/` 的 facts-only 历史按交易日读取，禁止 silent fallback 成 latest。2026-05-08 stable smoke（batch=`4edafd20ecec`）证明链路能吃 raw breadth 且 registry 护栏生效，但最低佣金费后收益仍为负；该 schema 生命周期仍为 `candidate`，不得写正式 registry/current/serving，不得直接影响 RL 正式 incumbent、订单、仓位或 Team Gate。
  - `d1_observation_v10_2_raw_env_sector_raw` 是 v10.2 sector raw no-state RL observation candidate：只在显式 schema/profile 请求时启用，MarketEnv 沿用 v10.1 `market21`，sector 从 v9/v10.1.1 的 `sector13` 收缩为 `sector7`，字段只允许来自 `ths_daily` 与 `SectorFeatureProvider` 既有连续事实：`sector_pct_change / sector_turnover_rate / sector_count / sector_heat_strength / sector_heat_persistence / sector_breadth_ratio / sector_concentration_hhi`；禁止读取 `sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code`，也禁止把 `moneyflow_ind_ths / moneyflow_cnt_ths` 的 2 年缺口字段强行接入 730 日训练。2026-05-08 四 trader 最小 smoke（stable/trend batch=`1a7aef1f3387`，opportunistic/explorer batch=`86dd3582c2fb`）已通过，manifest 写出 `sector7 / market21 / feature_count=565` 且 `learning_fields_shadow.status=success`；v10.2 继续保留为 candidate / 历史对照，长训产物仍必须过质量门禁和证据门禁后才允许写正式 registry/current/serving。
  - `sector_heat_resonance_score` 只允许作为连续事实候选读取：来源必须是 `sector_heat_strength -> rolling persistence -> 3/5/7/10/20d signal -> weighted score` 的单向链路；`sector_heat_level_code / sector_heat_resonance_level_code / sector_heat_trend_phase_code` 属于低置信度状态码，不得进入新 LGBM 训练默认特征、v7 候选特征、v10 RL observation、交易暗示、订单、仓位、Team Gate 或 selector registry，只能保留旧模型/历史诊断兼容。
  - 新增产物只能读取现有正式 SSOT，禁止自己再算一套 `offline_eval / promotion_evidence / market_env`。
  - `review_case_pack.market_plan_summary.market_env` 只允许保存“计划生成当时”的历史市场环境快照，禁止用后验治理结果回写覆盖。
  - `review_case_pack.governance_summary` 允许追加“当前治理市场环境摘要”这类只读后验事实，用来补充说明当前正式 profile、当前验证指标与治理结论；该摘要不得改写历史计划事实，不得反向改变交易计划或训练主链。
  - `runtime_data/market_env_daily_facts_last.json` 是 pointer 文件；真实逐日明细必须从 `files_by_index_symbol.*.path` 解引用到 CSV。
  - MarketEnv 状态表达当前主口径是逐行 `market_env_probability_distribution_json / probability_distribution`，用于保留市场状态不确定性；业务阅读必须拆成两轴：方向轴（`trend_up / trend_down / neutral`）和波动轴（`high_volatility / low_volatility`）。`market_env_confidence` 的当前正式语义是“两轴组合置信”：分别计算方向轴 Top1 置信与波动轴 Top1 置信，再取保守组合；两轴组合差距取方向轴/波动轴 Top2 margin 的保守组合。旧五标签 Top1 最大值不得再读作正式置信度，只能保留为 `market_env_legacy_cross_axis_confidence` / `legacy_cross_axis_five_label_compatibility` 兼容诊断。RL observation、LGBM / 选股特征、选股质量切片、交易计划读板、相似环境和复盘读板已迁移到概率主表达或概率摘要。validation 的单标签对照只允许由 `probability_top1_label` 只读列承载；旧数值契约和文本标签不得作为 daily facts、正式消费者、正式读板、训练、RL、交易、仓位或 Team Gate 输入恢复。
  - `MarketStateLayeredShadow v0` 分层脚本已退役删除：历史结论只保留为“P0/P0.5/P0.6/P1 未证明优于 KM Top1，P1 硬退出已触发”。不得恢复 `tools/diagnostics/build_market_state_layered_shadow.py` 或同类分层状态入口，不得把 `long_term_background / recent_tempo / trend_phase / resonance_level` 等分层字段改名后接入正式 schema、RL observation/reward/action/label/serving、训练 target、计划生成、订单、仓位、Team Gate 或 selector registry；防回流契约由 `tests/tools/test_market_state_layered_shadow_retirement_contract.py` 锁定。若未来重新研究市场状态表达，必须另起 facts-only 诊断设计、版本契约、manifest、回退、消费者边界和硬停止条件。
  - `score_ema3_ema5_raw_v1` 趋势 override writer 已退役删除：历史结论只保留为“组合平滑未证明可正式替换 `_analyze_trend`”，不得恢复 `--write-market-env-trend-override-candidate-pointer` tmp pointer writer，也不得把该失败候选改名后接入正式 `_analyze_trend`、daily facts、active pointer、latest/history/manifest、训练 target、RL observation/reward/action/label/serving、订单、仓位、Team Gate 或 selector registry。若未来重新研究趋势尖刺，必须另起 facts-only 诊断设计与停止条件。
  - `market_env_daily_facts` 正式生成链必须 fail-closed：模型未加载、模型未训练、`_predict_with_model` 失败或特征不可用时，不得调用规则 fallback 生成 `fallback_prediction / fallback_error_default` 行，不得把模型不可用包装成正常 MarketEnv 环境判断；允许写出 `insufficient_lookback_no_prediction` 这类非预测来源用于窗口不足的历史起始行，但不得读作模型置信或交易信号。既有 CSV 只有在模型特征列、逐行 `market_env_prediction_source` 与 `market_env_probability_distribution_json` 都完整时才允许按 up-to-date 复用；缺来源或概率向量必须重建，不得让旧 cache 冒充可校准模型输出。若后续要设计降级，必须另起正式消费者阻断/人工复核契约。
  - `runtime_data/market_breadth_daily_last.json`（+ history）允许作为市场涨跌家数广度 facts-only SSOT：只读复用 `trad_data/unified/raw/stock/stock_daily/daily/{YYYYMMDD}_stock_daily.csv::pct_chg`，回答“全市场上涨/下跌/平盘数量、breadth、rolling breadth、health_state”，并在 `market_state_crosscheck` 中只读合并 `market_env_daily_facts + ths_daily + stock_daily` 的 index/sector/stock 三源方向。第一阶段只允许人工复盘、周治理、三源交叉验证、`trading_plan_brief.market_breadth_crosscheck` 和 `weekly_governance_review.results.market_breadth_crosscheck` 摘要读取；禁止直接改写交易计划、真实 `cap_factor`、仲裁权重、selector registry、RL reward / observation / action / label / serving、订单或仓位。失败时不得清空上一版 latest，不得覆盖 `market_env_daily_facts_last.json`。
  - `tools/diagnostics/backfill_market_breadth_daily_history.py` 只允许作为 market breadth facts-only 历史回填包装：按交易日复用 `generate_market_breadth_daily_report`，输出仍限 `runtime_data/market_breadth_daily_history/` 与 `runtime_data/market_breadth_daily_last.json`；它只能为 `raw_snapshot_coverage_audit.market_breadth_history` 提供覆盖证据，不得直接接 RL、训练、交易、订单、仓位、Team Gate 或 selector registry。
  - `trading_plan_brief.market_breadth_crosscheck` 是只读展示字段，只允许复制 `market_breadth_daily` 的 `status / signal / risk_note / index_direction / sector_direction / stock_direction / breadth / health_state / source_path / no_behavior_change` 等摘要；系统概览只允许在“周评审一键治理产物”区展示同源的 signal / breadth / 三源方向。不得自行重算市场广度，不得把 `YELLOW/RED/DIVERGENT` 解释为硬门禁，不得改变 `orders_summary / team_weights / risk_boundary / RL Step C` 任何行为字段。
  - `market_env_validation.market_breadth_confirmation` 只允许作为 MarketEnv 判断的只读校验摘要，回答“MarketEnv 方向是否被个股上涨参与度确认”；不得写回 `market_env_daily_facts_last.json`，不得改 MarketEnv 训练特征、active pointer、RL observation 或交易计划。若未来要把 breadth 变成 MarketEnv / RL 输入，必须先以 shadow feature 形式做多窗口离线验证，并证明扣费后收益、回撤或方向语义验证有增益。
  - `review_case_pack.governance_summary.current_market_env_governance_summary.market_breadth_crosscheck` 与交易计划页市场环境区只允许展示同源摘要，服务人工复盘；不得把 `YELLOW/RED/DIVERGENT` 当作订单/仓位/权重硬阻断。
  - `stable_env_shadow_summary_v1` 只允许作为 S3 facts-only 影子摘要：生产者为 `zservices/preflight/stable_env_shadow_summary.py`，输入仅限 `market_breadth_crosscheck` 与 `sector_env_validation.resonance_shadow_summary`，输出 `stable_env_shadow_hint / market_breadth / sector_resonance / no_behavior_change / forbidden_uses`；其中 sector 只读 `sector_heat_resonance_score` 连续分，不再读 `sector_heat_resonance_level_code / sector_heat_trend_phase_code` 状态码。允许消费者为 `weekly_governance_review.results.stable_env_shadow_summary`、`trading_plan_brief.stable_env_shadow_summary`、`review_case_pack.governance_summary.current_market_env_governance_summary.stable_env_shadow_summary` 和 UI 只读展示；禁止改写 `cap_factor / arbitration_weights / selector_registry / RL reward / observation / action / label / serving / orders / positions`。若后续要变成正式环境 wrapper，必须先补 offline_eval、promotion_evidence、profit_path_diagnostics 和回退契约。
  - `SectorFeatureProvider` 可输出 `sector_heat_resonance_*` S2 影子字段：只允许从既有 `sector_heat_strength` 派生 3/5/7/10/20 日 persistence、方向信号和加权 `sector_heat_resonance_score`，用于只读稳定性验证；`sector_heat_resonance_level_code / sector_heat_trend_phase_code` 若仍由历史产物携带，只能作为兼容字段，不得注册进当前正式 selector feature set、v7 候选特征、RL observation schema、MarketEnv active pointer、交易计划 cap/weight/order/position。若未来进入正式 LGBM/RL 候选，必须另行补 model/version registry、manifest、回退和 paired/offline 证据。
  - `SectorEnv governed-safe samples v0` 只允许作为 tmp/no-write 样本积累：输入只能复用 `runtime_data/sector_env_validation_last.json` / history、`ths_daily`、`ths_member` 和 `SectorFeatureProvider` 既有 summary / resonance 输出；输出只能写 `runtime_data/tmp/sector_env_governed_safe_samples/`；必须显式写 `facts_only=true / formal_consumers=[] / formal_latest_written=false / formal_history_written=false / active_pointer_updated=false / must_not_read_as`。它只验证 `sector_heat_resonance_score / sector_heat_resonance_level_code / sector_heat_trend_phase_code / sector_breadth_ratio / sector_concentration_hhi` 对未来 5/10/20 日收益、胜率和最大回撤是否有分层。`2026-03-01` 前若无法证明成分股历史 governed-safe，必须 excluded 或 research-only；`moneyflow_ind_ths / moneyflow_cnt_ths` 覆盖不足时只能作为 research 附录，不得成为 v0 主验收。禁止把本样本直接接入 RL observation、计划生成、订单、仓位、Team Gate、selector registry 或正式训练。
  - `runtime_data/market_env_validation_last.json`（+ history）允许作为 MarketEnv 验证闭环 SSOT：只读复用 `market_env_daily_facts` 与本地指数日线，回答“长期 K 线语义一致率 / 转折点捕获率 / 未来 5/10/20 日收益回撤分层 / 多指数分歧率”；禁止直接改写训练、计划或自动回滚行为。
  - `runtime_data/sector_env_validation_last.json`（+ history）允许作为 SectorEnv 验证闭环 SSOT：只读复用 `runtime_data/sector_env_model_last.json`、`SectorFeatureProvider` 与本地板块 unified raw，回答“板块 summary facts 是否存在基础分层价值、当前 member 快照是不是近似历史窗口、能否作为 governed reference”；其中 `resonance_shadow_summary` 对正式/候选消费者只允许暴露 `sector_heat_resonance_score` 连续分，状态码切换次数只能留在历史诊断，不得进入训练、计划或 `sector_env_model_last.json`。
  - `tools/build_sector_moneyflow_feature_research.py` 允许作为“板块资金流候选字段”research-only 初筛入口：只读复用 `shared_scan` 截面、旧弱字段和新候选字段，回答“字段是否有信号、是否空壳、是否高度重复”；禁止直接改写正式 `RL / LGBM / sector_env` 主链。
  - 强提醒（新人 / 新 AI 必须知道）：
    - 若新增或替换板块资金流相关字段，必须跑一次 `tools/build_sector_moneyflow_feature_research.py`
    - 若上游板块 raw 数据补历史、修字段口径、修映射逻辑，必须跑一次 `tools/build_sector_moneyflow_feature_research.py`
    - 人话：只要字段本身变了，或者字段背后的原始事实变了，就不能继续直接相信旧研究结论。
  - `sector_env_validation` 必须显式写出 `member_snapshot_fallback_used / member_snapshot_earliest_anchor_used / member_snapshot_effective_date / member_snapshot_proxy_window_used / ready_for_governed_reference / claim_boundary`；若 `member_snapshot_effective_date > data_start_date`，必须降级为 `research_only_member_snapshot_proxy`，禁止伪装成正式高可信历史验证。
  - `sector_env_validation.summary.member_history_audit` 固定为板块成员历史可恢复性只读审计：至少写出 `snapshot_count / snapshot_oldest_date / snapshot_latest_date / date_like_columns / membership_effective_date_columns / historical_member_backfill_feasible / partial_snapshot_replay_feasible / pre_snapshot_history_governed_safe / governed_safe_start_date / historical_member_backfill_reason / no_behavior_change`。人话：如果 `ths_member` 只有周度全量快照、没有 `in_date/out_date`，只能说“从最早快照开始可做部分回放”，不能把更早历史补成真实当时成分。
  - `market_env_validation` 的低置信度治理必须贴近当前 5 类聚类真实概率分布，但正式置信读法必须先拆成方向轴与波动轴：
    - 当前默认 `low_confidence_threshold=0.35`
    - 禁止继续沿用会把几乎全部样本判成低置信度的固定阈值
    - 报告需补 `confidence_summary`（人话：把握度分布摘要），避免只看单阈值比例误判模型质量
    - 报告顶层与按指数摘要必须同时提供：
      - `low_confidence.rate` / `summary.low_confidence_rate_mean`
      - `low_confidence.harmful_rate` / `summary.low_confidence_harmful_rate_mean`
      - `low_confidence.turn_overlap_rate` / `summary.low_confidence_turn_overlap_rate_mean`
      - `low_confidence.proxy_mismatch_rate` / `summary.low_confidence_proxy_mismatch_rate_mean`
    - 解释纪律：
      - `low_confidence_rate_mean` 只能作为风险提示，不得单独作为 challenger 晋升否决主裁判
      - 更应优先看 `harmful_rate`（人话：不在转折附近、还明显看错盘面时的低把握样本）
  - `runtime_data/market_env_daily_facts/*.csv` 已允许附带 MarketEnv 模型真实 profile 特征列；自 `2026-04-07` 起，当前正式 active profile 为 `index_core_v5` 共 `16` 维；`P0` 必须优先复用这些列，并写出：
    - `feature_profile`
    - `feature_names`
    - `model_feature_count`
    - `scaler_source`
    - `feature_source_version`
  - `index_core_v5` 为当前正式 active profile：
    - 特征数：`16`
    - 定义：`index_core_v2 + ma20_ma60_cross + drawdown_from_60d_high + rally_from_60d_low + rsi_5d_change`
    - 转正依据：
      - 输入卫生修复后，`V5` 的语义一致率 / 转折点捕获率优于 `V2`
      - 低置信度治理升级后，`V5` 的校准后低置信度与过度自信率显著优于 `V2`
    - 当前撤出字段的历史原因：
      - `ma20_ma60_cross_recency`：与持续性/交叉方向语义重叠高，当前最像“重复表达”
      - `ma20_ma60_persistence_days`：可能把趋势切得过碎，在当前聚类 + 标签映射口径下容易放大噪音
      - `ma60_slope_20d`：业务上有价值，但现阶段更像“慢趋势斜率”与其他结构特征耦合过强，需要单独复核
    - 重新启用条件：
      - 输入卫生持续稳定：根因报告 `rows_with_nonfinite=0` 连续稳定
      - 验证口径改进后仍显示有增益：语义一致率/低置信度/转折点捕获至少一项明确改善
      - 训练语义改动：若未来 `label_mapping`、聚类骨架或验证代理规则发生版本升级，可重新纳入 challenger 对照
    - 强约束：正式 latest pointer 必须与 `index_core_v5` 对齐；若未来再试新候选实验，必须写独立 daily facts pointer，并优先用 `market_env_validation --pointer-path ... --no-write` 做只读验证；禁止候选覆盖正式 latest pointer / validation last
    - `index_core_v2 / v3 / v4` 只允许作为历史 artifact / 历史验证 / 旧计划复盘入口；正式 active 版本以 `docs/architecture/MODEL_VERSION_REGISTRY.md` 与当前 active pointer 为准。
    - 未来正式 profile 自动退出主链机制（强约束）：
      - 正式主链只认 active pointer，不认“代码里还有常量/模型文件所以也算正式”。
      - 当未来 `index_core_v6` 或更高版本转正时，退出旧主链的动作是“切 active pointer + 文档更新 + 验证留痕”，不是物理删除旧 profile 常量或历史文件。
      - 旧 profile 统一按 `deprecated_history_only` 理解；若新人/新 AI 需要复盘旧窗口，只能显式指定 pointer/manifest，不得默认吃到旧版本。
    - 复用机制（强约束）：当前正式训练链已经支持通过 `extra_metadata["model_feature_profile"]` 指定历史/候选 profile、通过 `extra_metadata["market_env_daily_facts_pointer_path"]` 指定独立 pointer；禁止为 profile 对照重做第二套训练框架
  - 长周期结构特征必须做稳健尺度治理：
    - `drawdown_from_60d_high` 可保留 `[-1, 0]` 自然边界
    - `rally_from_60d_low` 必须加上限裁剪，避免历史异常低点把特征放大到数百倍，污染聚类与验证解释
  - 计划侧输入必须遵守既有口径：
    - `trading_plan_default.json` / `trading_plan_governed_final.json` 的订单列表在 `trading_plan.orders`
    - `signals` 是并列证据字段，不得误当真实订单列表
    - 选股 trader 主数据来自 `runtime_data/stock_selection_history/*_stock_selection_by_trader.json -> stock_selection_by_trader`
  - `trading_plan_governed_final.json` 是当前 governed 对照主文件；历史 `trading_plan_governed_default.json` 只按兼容旧样本理解。实现时必须视为“可选输入”，禁止假设“永远存在”或“根本不存在”。
  - 当前正式调度接入位置：
    - `market_env_regime_similarity`：daily workflow 中 `market_env_daily_facts` 之后
    - `trading_plan_brief`：`TRADER_PLAN_EXPORT` 之后
  - `review_case_pack`：`TRADING_PLAN_OFFLINE_EVAL` 之后
  - `review_memory / strategy_quality`：`review_case_pack` 之后（可由同一认知层任务内串行生成，或以后再独立成 sidecar task；但上游不得改变）
  - `review_case_pack` 允许在 `governance_summary` 下追加只读 `analysis_appendix_references` / `analysis_appendix_missing`
    - 作用：给人和 AI 标记“哪些训练解释资产与本案卷相关、哪些当前缺失”
    - 允许字段：
      - `key`
      - `category`
      - `snapshot_path`
      - `as_of_date`
      - `summary`
      - `usage_boundary`
    - 强约束：
      - 只允许做路径引用与时间窗口说明
      - 不得把训练解释资产直接并成新的顶层案卷区块
      - 不得把训练解释资产直接写成 `local_hypothesis_candidates`
    - 当前允许的只读训练解释附录示例：
      - `runtime_data/tmp/rl_training_homogeneity_last.json`
      - `runtime_data/tmp/rl_learning_fields_shadow_report_last.json`
      - `runtime_data/tmp/style_fit_shadow_report_last.json`
      - `runtime_data/score_return_calibration_last.json`
      - `runtime_data/position_sizing_posterior_last.json`
    - `runtime_data/tmp/style_fit_shadow_report_last.json` 的最小追踪字段还必须包含：
      - `style_fit_source_mode=supervised`
      - `style_fit_shadow_version_id`
      - `stock_selector_version_id`
      - `source_manifest_path`
      - `producer_task_type`
      - `producer_trace_id`
    - 人话：以后读 `style_fit` 影子结论时，必须能一眼追到“它绑的是哪版正式 selector、是谁产的”，否则只算半成品解释。

- `trading_plan_brief_last.json` 的长期记忆提醒字段（最小稳定契约）
  - 固定字段名：`active_experience_warnings`
  - 固定定位：只读提醒，不影响订单生成
  - 允许字段：
    - `code`
    - `summary`
    - `scope`
    - `source_lane`
    - `hit_count`
    - `last_hit_date`
  - 强约束：
    - 只能读取 `review_memory / strategy_quality`
    - 禁止 `trading_plan_brief` 服务自行从 plan/eval 重新推导第二套经验结论

- RL 职责收口后的跨模块交互契约（2026-04-15，强约束）
  - 目标结构（当前先写契约，不代表今天立刻切生产默认）
    - 监督学习：更负责 `找机会 / style_fit / held_action_score / trader 风格适配`
    - Bayes/Kelly：更负责 `trader posterior / regime posterior / capital_scale_hint / 调仓可信度`
    - Team Gate：更负责 `team weight / 团队调权 / 市场状态下更该信谁`
    - RL 保留层：逐步收口到 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders` 这组局部学习意图主读口
    - OrderBuilder / PromotionEvidence：继续负责 `seat_budget / reentry / profitability_gate / 真钱门禁`
    - 认知层：继续负责 `cloud_review / review_case_pack / review_memory / strategy_quality / profit_path_diagnostics` 的只读解释

  - Step A-D 与 H0-H3 的推进关系（2026-04-21，强约束）
    - Step A-D 是 RL 减负的横向施工顺序：
      - Step A：先固定边界，不动 RL 行为。
      - Step B：先让非 RL 层稳定接手解释、排序、可信度、调权职责。
      - Step C：只做 RL 输入可见性、回灌边界、字段瘦身审计。
      - Step D：最后才评估 RL reward / observation / serving 专项收口。
    - H0-H3 只是 `held_action_score` 这条 held 职责的纵向权限阶梯：
      - H0/H1 只读；
      - H2 只允许同方向辅助；
      - H3 独立覆盖属于重大行为变更，当前禁止。
    - 推进五层职责迁移时，第一判断口径永远是“五层职责矩阵 + apply_path”；H0-H3 只回答 held 这条线当前最多能走到哪一档。
    - 人话：A-D 告诉你先后顺序，五层矩阵告诉你谁该接职责，H0-H3 只告诉你 held 这条能力有没有资格从解释走到辅助。

  - posterior enforce 分层（2026-04-21，强约束）
    - `position_sizing_posterior.ready_for_governed_enforce` 继续服务正式仓位主链；它可以保持严格，因为它影响真钱仓位放缩。
    - Step C / RL 减负评审不得直接复用这道真钱仓位严门，应该看独立的 `posterior_step_c_review_ready` 或同等轻量评审字段。
    - 若改动属于 `apply_path=readonly_or_zero_behavior`，posterior 正式 enforce 未通过不得阻止字段瘦身；若改动会改变仓位或资金暴露，才回到正式 enforce 与 Money Gate。
    - 人话：正式仓位要严，职责迁移评审要分层；不能用仓位真钱门槛把只读审计或零行为清理长期卡死。

  - 第 1 层当前阶段完成卡（2026-04-21，强约束）
    - 固定读板：`formal_evidence_summary.responsibility_layer_1_completion`、`trading_plan_brief_last.json.responsibility_layer_1_completion`、`review_case_pack_last.json.governance_summary.responsibility_layer_1_completion`。
    - 固定状态锚点：`complete_readonly_selector_responsibility_strict_money_split`。
    - 固定读法：该卡只表示 selector 候选质量、风格适配和修题优先级解释职责已只读承接，路径属于 `apply_path=bounded_responsibility_transfer`；具体状态值以 runtime 读板为准。
    - 完成含义：selector 已只读承担 `stock_selection_quality / supervised style_fit / upstream_selection_repair_priority` 的候选质量、角色适配和修题优先级解释职责；这不等于证明 selector 训练修法已经赚钱。
    - 严格边界：`formal_selector_model_change_allowed=false`、`formal_selector_registry_change_allowed=false`、`formal_selector_money_improvement_confirmed=false` 必须保留；正式模型/registry 切换和赚钱结论仍需 pair 对照、`selector_money_first_v2`、promotion / profit_path 证据放行。
    - 人话：这张卡证明“谁负责找票、谁负责按 trader 风格分票、先修哪条 trader 线”已经从 RL 身上拆出来；但真正说“这次修法更赚钱”仍要看独立训练对照。

  - 第 1 层能力交接推进卡（2026-04-22，强约束）
    - 固定读板：`formal_evidence_summary.responsibility_layer_1_capability_handoff`、`trading_plan_brief_last.json.responsibility_layer_1_capability_handoff`、`review_case_pack_last.json.governance_summary.responsibility_layer_1_capability_handoff`。
    - 固定状态锚点：`ready_for_selector_repair_plan_readonly`。
    - 固定读法：该卡只表示 selector 修题计划已具备只读交接材料，路径属于 `apply_path=bounded_responsibility_transfer`；不得读成正式模型、registry 或真钱放行。
    - 固定实现原则：不得新增脚本、不得新增独立 latest/history；只允许复用 `stock_selection_quality_last`、`style_fit_shadow_report_last`、`fix_jiaqiang_stage1_rootcause_last.quality_section.upstream_selection_repair_priority`、`stock_selector_factor_matrix.experiment_records` 和第 1 层完成卡。
    - 固定职责范围读板：必须输出 `responsibility_scope_validation.scope=layer_1_selector_candidate_quality_style_fit_repair_priority`，只验收 `candidate_quality_review / trader_style_matching_review / next_trader_repair_priority_order` 是否有承担方和证据；`final_portfolio_return / downstream_position_sizing / team_gate_formal_weight / execution_constraint_loss` 不得作为第 1 层职责迁移完成的硬阻断。人话：第 1 层看“谁负责找票、分票、排修题顺序”，不是拿仓位、团队融合、成交执行或最终组合收益来一票否定。
    - 第 1 层强弱解释供货读板：`responsibility_layer_1_capability_handoff.strength_explanation_supplier_review` 只聚合 Step C `effective_scores` 的有界评审状态，用来回答 selector / diagnostics 是否已有更窄强弱解释供货方候选；它不得改变 `responsibility_scope_validation` 的只读完成口径，不得把 `ready_for_bounded_transfer_review` 解释成允许删除 `effective_scores`，也不得改订单、仓位、reward、observation、action_space、RL training label 或正式 selector registry。人话：它只是告诉我们“强弱分将来可能由谁供货”，不是批准换主脑。
    - `responsibility_scope_validation` 必须区分两件事：`priority_handoff_claim=selected_repair_priority_is_covered` 只表示“系统知道先修谁和为什么修”；`paired_control_evidence_status` 只表示具体 trader 修法证据是否已跑、已 adopt 或仍需补跑。不得因为某个 selected trader 的 pair 证据未跑，就否定“修题优先级职责已被 selector 层接住”。
    - 完成含义：用于一眼列出第 1 层当前最该修的 1-2 个 trader、风格错配 trader、现有证据是否足够支撑下一步 selector 修题计划；若已有配对实验被证伪，必须写入 `tested_selector_repair_pair_reviews / rejected_selector_repair_hypotheses`，避免新人或新 AI 重复跑负向路线。
    - selector 修题 adopt 材料性口径（2026-04-22，强约束）：`tested_selector_repair_pair_reviews` 必须使用 `selector_repair_pair_materiality_v1`，并写出 `pair_review_materiality_policy / top10_delta_materiality / total_score_delta_materiality / materiality_thresholds`。`weighted_top10_avg_return` 的材料性阈值固定为 `0.002`，`weighted_total_score` 的材料性阈值固定为 `0.001`；小于阈值的正负波动只能视为 `noise_band`，不得直接写成 `do_not_adopt`，但也不得包装成已经通过 adopt。
      - 硬阻断：若 `weighted_top10_avg_return` 明显负向超过阈值，必须 `review_status=negative / adoption_recommendation=do_not_adopt`。
      - 人工复核：若 `weighted_top10_avg_return` 明显正向但 `weighted_total_score` 明显负向，或主指标未明显改善但综合分明显负向，只能 `manual_review_required_before_adopt`。
      - 观察区间：若主指标落在噪音带且综合分未明显负向，只能 `neutral_or_noise / design_next_hypothesis_or_keep_observing`。
      - 人话：门禁不是要求每次分数无限上涨；它要防的是“把更容易亏钱、回撤更深的票推到真钱前排”。小波动可以继续观察，明显拖坏真钱前排必须拦。
    - 下一假设字段（2026-04-22，强约束）：若最新已测路线为负，必须输出 `selector_repair_next_hypotheses`。若假设尚未落成训练入口，只能写成“候选假设”；若已落成训练 preset，只能写成 `implemented_preset_pending_paired_control`，不得伪装成已通过训练或可接入正式 registry。字段必须写清 `hypothesis_id / trader_type / target_failure / intended_behavior / proposed_change_kind / acceptance_checks / stop_conditions / forbidden_repeats / implementation_status`。
    - 研究正向生产候选简化口径（2026-04-23，强约束）：若 `research_only` 的 paired control 已出现正向结果，且对应正式 preset / label family 已补齐契约、产物留痕、消费者边界与回退说明，`formal_evidence_summary.responsibility_layer_1_capability_handoff` 与 `priority_repair_plan` 必须同步输出 `selector_repair_production_candidates` 或等价生产候选状态；不得强制重复跑同一口径 formal paired control。显式 adopt 仍必须人工触发，禁止静默写正式 registry。人话：研究链已经用同批窗口证明更会帮真钱前排选股时，下一步应推进生产候选，而不是重复消耗一轮同样训练。
    - selector 详细历史归属（2026-04-25，强约束）：
      - 固定账本：`docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md`；
      - 机器矩阵：`runtime_data/stock_selector_factor_matrix.json`；
      - 契约文档只保留材料性阈值、门禁规则、禁止静默 adopt、禁止重复原则和账本入口；
      - 任何 trader 的完整 paired-control 数值、换票解释、证伪原因、历史权重草案，不得继续在 `PROJECT_CONTRACTS.md` 扩写流水，必须落到账本。
      - 人话：契约文档回答“规则是什么、哪些事不准做”；实验账本回答“过去具体跑过什么、结果如何”。
    - selector 红线压缩摘要（2026-04-29，强约束）：
      - 正式生产仍以 `runtime_data/stock_selector_registry__global.json` 为准；详细版本、完整 paired-control 数值、换票解释和历史权重草案看 `docs/architecture/STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER.md` 与 `runtime_data/stock_selector_factor_matrix.json`，不得继续在本文件扩写流水。
      - 已验证正向可进入生产候选或 targeted adopt，但必须人工显式 adopt，不得静默写 registry；已证伪路线必须写入 `rejected_selector_repair_hypotheses / stock_selector_factor_matrix / STOCK_SELECTOR_FACTOR_EXPERIMENT_LEDGER`，不得重复作为默认下一候选。
      - `stable` 当前已证伪方向索引：`selector_stable_compounding_consistency_v1` 属于 `label_domain only` 历史假设，权重草案 `5d=0.10 / 10d=0.20 / 20d=0.35 / 60d=0.35` 不得继续作为默认下一候选；`stable_minus_crash_tail_v2` 也已证伪，禁止因其曾是 `formal_preset_trainable_by_default` 而重复运行或包装成待 adopt。S5/S6 负向、S7 targeted adopt、S8 保守备选、S9 缺 baseline 等运行细节只在实验账本保留，不在本契约继续展开。
      - paired-control candidate 启动重训或 manifest-only adopt 前，必须确认同 `paired_control_run_id` 的 `baseline_shared` 成功、manifest 可读、quality snapshot 可读且 final score 不为空；加速缓存只代表工程效率，不替代正式证据。
      - 已接入生产的正向路线只能写成 `adopted_in_current_production / already_adopted_in_current_production`；缺 baseline、final_score 或 frozen quality delta 的旧 pending 只能写成 `old_pending_evidence_insufficient`，噪音带弱证据只能写成 `label_domain_evidence_weak_observe`。
    - 严格边界：该卡不得改变正式 selector registry、不得训练新模型、不得改订单/仓位、不得把 `selector_money_first_v2` 或最终 promotion 结论回灌 RL。
    - 人话：这是“下一步先修哪条选股题、哪些修法已经失败”的施工卡，不是新模型，也不是赚钱放行单。

  - 第 3 层当前阶段完成卡（2026-04-21，2026-04-29 更新，强约束）
    - 固定读板：`formal_evidence_summary.responsibility_layer_3_completion`、`trading_plan_brief_last.json.responsibility_layer_3_completion`、`review_case_pack_last.json.governance_summary.responsibility_layer_3_completion`。
    - 固定状态锚点：`complete_readonly_posterior_confidence_strict_enforce_split`。
    - 固定读法：该卡只表示 posterior 已承接可信度、仓位可信度和调仓阈值解释职责，路径属于 `apply_path=bounded_responsibility_transfer`；正式仓位 enforce 仍看 posterior 自身真钱门禁。
    - 完成含义：posterior 已接住 `trader_credibility_summary / position_confidence / posterior_scale / rebalance_evidence_thresholds` 的可信度与调仓阈值解释职责，并已存在可由 `mode_requested=bayes_kelly` 或显式 `mode_requested=auto` 触发的真实接线能力；这不是“只有展示”，也不是“尚未承接”。但当前正式默认配置并不是 `auto/Bayes`，而是 `config/config.json::trading_plan_generation.position_sizing.mode_requested=market_regime_position_overlay_v1`。也就是说，第 3 层当前已经具备 Bayes/auto 的受治理接线能力；只是正式默认主路径仍先按市场风险四档 cap 运行，除非后续重新签出 `auto/Bayes`。这只服务第 3 层仓位缩放，不外推为 Team Gate、H3 held 主裁决或 RL reward / observation / action_space / serving 放权。
    - 承接完成度核查：第 3 层职责迁移第一验收是“posterior 是否接住 trader 可信度、仓位可信度、调仓阈值解释，且不污染 RL 输入/输出、失败可回退”。latest 样本数、窗口数、ready 状态等运行时快照应记录在当前阶段文档或正式读板中；本契约只规定这些字段如何解读：posterior 样本成熟度与只读可信度承接站稳，不得直接读成无边界全量真钱仓位放缩、不得读成允许继续削 RL 主线输出。
    - 第 3 层 RL I/O 审计固定读法（2026-05-02 修订）：position sizing 的学习意图主读口为 `local_intended_target_position_before_position_sizing`；旧 `trader_intended_target_position` 只属于 unsupported 历史字段，不给正式 position sizing 或正式读板兜底。`target_position` 继续作为稳定 signal 输出；`posterior_scale / posterior_shrink / capital_scale_hint` 属 posterior / sizing 或下游字段，禁止回灌 RL；`effective_scores / ranked_symbols` 未达删除条件前继续保留。
    - 第 3 层 posterior 回灌护栏固定读法（2026-04-29 更新）：`responsibility_layer_3_completion.rl_io_migration_audit.posterior_feedback_guard_review.status=posterior_outputs_downstream_only_no_rl_runtime_input_reduction` 表示 posterior 已接走可信度/仓位缩放解释职责，但本层不移除新的 RL runtime 输入。`posterior_scale / posterior_shrink / capital_scale_hint / ready_for_governed_enforce` 只能作为 position sizing 或下游发布证据，不得成为 RL observation、reward、training label 或 serving 默认输入；`effective_scores / ranked_symbols / portfolio_context.seat_state_snapshot` 继续按原契约保留。人话：posterior 可以帮仓位更稳，但不能把它的最终答案再喂回 RL。
    - unsupported 清单：`trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式 runtime 输出或正式读板 fallback；当前行为源已由 `local_*` learning-intent successor 接走。`held 微调 / target_position / orders / positions / Team Gate 正式权重 / H3 held 主裁决 / reward / observation / action_space / rl_training_label` 不得由第 3 层完成卡改变。
    - 严格边界：`formal_position_sizing_enforce_allowed` 只能跟随 `position_sizing_posterior.ready_for_governed_enforce`；第 3 层完成卡不得绕过真钱仓位主链门禁。
    - 人话：第 3 层已经能接班“谁更可信、仓位该不该更保守、调仓证据够不够”的判断；但当前正式默认仍不是 `auto/Bayes`，而是更保守的 `market_regime_position_overlay_v1`。Bayes/auto 代表“能力已具备、可被显式请求或未来重新签出”，不能误读成今天生产默认已经切过去。

  - 第 4 层当前阶段完成卡（2026-04-21，强约束）
    - 固定读板：`formal_evidence_summary.responsibility_layer_4_completion`、`trading_plan_brief_last.json.responsibility_layer_4_completion`、`review_case_pack_last.json.governance_summary.responsibility_layer_4_completion`。
    - 固定状态锚点：`complete_readonly_team_coordination_strict_apply_split`。
    - 固定读法：该卡表示 Team Gate 已承接团队协调、席位预算和风险边界解释职责，路径属于 `apply_path=bounded_responsibility_transfer`；历史上 `market_env_weight_policy_mode=apply` 曾有过受护栏的候选发布语义，但当前正式默认配置已降回 `shadow`，只允许记录“如果 apply 会怎样改权重”的 diagnostics/readback。若未来恢复 `apply`，仍必须满足证据新鲜、样本量和 clip 护栏，并重新完成正式签出。不得读成席位预算行为、风险硬线行为或无护栏订单/仓位变化已放行。
    - 完成含义：Team Gate 已承担 `market_env_trader_weight_policy / team_seat_budget / risk_hard_limits` 的团队协调解释职责；但当前正式默认并未放行 `market_env_trader_weight_policy` 权重 apply，而是保留 `shadow` 观察口径。这不等于允许席位预算行为或风险硬线行为变化。
    - Team Gate policy producer 质量契约（2026-05-01 更新）：`market_env_trader_weight_calibration_service.generate_market_env_trader_weight_policy_report()` 必须在 policy 产物输出 `quality` 区块，至少包含 `source_type=governed_safe_offline_eval_history / window_end_latest / window_count / sample_count_total / sample_count_by_environment / sample_count_by_trader / min_sample_count_by_trader / all_expected_traders_have_samples / producer_contract=market_env_trader_weight_policy_quality_v1`。人话：不是只在消费者侧“不确定就不动”，上游 producer 自己也要把样本来源、覆盖和新鲜度说清楚。
    - 风险边界口径：若 `risk_hard_limits.status=risk_capped`，仍可视为“风险边界已被 Team Gate 读到并纳入协调”，不得单独把第 4 层当前阶段完成卡打回未完成；若 seat budget 已给出 `risk_hard_limits.status=unknown` 但同时明确 `permission_mode=normal/capped_reentry*`、`allow_new_buy=true`、`global_risk_blocked=false`，只可视为“边界可读但状态需观察”，不得放行席位预算或风险硬线行为变化。真正继续冻结的，是 `formal_seat_budget_behavior_change_allowed=false` 与 `formal_risk_hard_limits_behavior_change_allowed=false`；当前默认团队权重仍停留在 `shadow` 观察口径，只有未来重新签出后才允许回到受 fail-safe 护栏约束的 apply。只有风险边界缺失、异常、权限摘要不可读、全局风险阻断或 seat budget/policy 证据本身未就绪，才阻断这张完成卡。
    - 第 4 层 RL I/O 审计固定读法（2026-05-02 修订）：Team Gate 接走的是下游团队协调职责，不是 RL 局部交易意图。正式学习意图主读口为 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders`；旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback。`market_env_trader_weight_policy / team_seat_budget / risk_hard_limits / performance_evidence_status / team_gate_loss_attribution` 不得回灌成 RL reward、observation、action_space、serving 默认输入或 training label；`held_keep / held_reduce / held_exit / held_add` 继续按 H3 owner handoff 与共享契约边界处理。
    - 严格边界：当前默认 Team Gate 权重模式固定为 `shadow`；只有显式恢复 `apply` 且仍使用新鲜、可解释、受 clip 限制的 `market_env_trader_weight_policy` 时，才允许真的改动 default/team 权重。`formal_seat_budget_behavior_change_allowed=false` 与 `formal_risk_hard_limits_behavior_change_allowed=false` 必须保留。席位预算行为、风险硬线行为和无护栏订单/仓位变化仍需另行签出。
    - 人话：这张卡证明“当前市场该更信谁、谁受席位限制、风险边界在哪里”已经有 Team Gate 承担；但当前正式默认只旁观，不自动微调团队权重，更不能顺手改席位、风控硬线或订单仓位。

  - 第 5 层当前阶段完成卡（2026-04-21，强约束）
    - 固定读板：`formal_evidence_summary.responsibility_layer_5_completion`、`trading_plan_brief_last.json.responsibility_layer_5_completion`、`review_case_pack_last.json.governance_summary.responsibility_layer_5_completion`。
    - 固定状态锚点：`complete_rl_retention_boundary_readonly`。
    - 固定读法：该卡只表示 RL 保留职责边界已写清，路径属于 `apply_path=bounded_responsibility_transfer`；不得读成允许扩张 RL 职责或改 RL 主线。
    - 完成含义：RL 保留层边界已写清，`local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders` 是学习意图主读口；旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback，历史计划若只有旧字段必须显示为 `legacy_learning_intent_unsupported` 或等价缺口；`held_keep / held_reduce / held_exit / held_add` 继续按 H3 owner handoff 与共享契约边界处理。
    - 输出 / 默认职责契约必须随第 5 层完成卡输出：`rl_output_default_responsibility_contract.status=current_phase_strength_explanation_supplier_wiring_landed_no_output_deletion`。当前只允许声明 `selection_scores_raw` 输入侧零行为 runtime 清理、`local_*` 学习意图主字段已接管读法；不得把它解释成旧字段可物理删除、`target_position / action_hint` 可改、或最终裁决可回灌 RL。
    - 输出分类固定读法：`retained_rl_outputs` 只包含 `local_*` 学习意图主字段与 held 微调；旧 `trader_intended_target_position / urgency / trader_local_action_intent` 只属于 legacy/unsupported 清单，不给正式读板兜底。`target_position / action_hint / confidence / raw_strength / effective_selection_score / effective_scores / ranked_symbols / signal_action` 等共享骨架字段未达删除条件前继续保留或冻结；`policy_entry_score / seat_action_mode / final_target_position / desired_delta_position / scheduled_target_today / orders / positions / reward / observation / action_space / serving_default_inputs / training_label` 不得扩成 RL 默认职责。
    - serving 默认输入瘦身审计固定读法（2026-04-29 更新）：该审计只表示当前输入瘦身边界已审计，不代表允许改 serving 默认输入。`selection_scores_raw` 可在进入 RL runtime 前清空但 signal 留痕保留；`portfolio_context` 仅允许白名单上下文如 `seat_state_snapshot`，禁止把终局订单/仓位、Team Gate 最终裁决或 posterior 最终资金缩放回灌 RL。`effective_scores / ranked_symbols` 继续保留或冻结，`reward / observation / action_space / training_label` 不属于当前候选。
    - learning-intent successor 固定读法（2026-06-04 更新；2026-06-08 补充正式来源命名）：`learning_intent_independent_producer_shadow_v1` 仍是 `position_sizing.learning_intent_successor_v1 / rebalance_scheduler.learning_intent_successor_v1` 的默认候选读数来源，但两层正式职责已分开：`position_sizing` 只把 `local_intended_target_position_before_position_sizing` 当作候选/diagnostics 读取，不再把它接成正式 `target_position` owner；`rebalance_scheduler` 的正式默认主路径已回到 `static_urgency_v1(enforce)`，`learning_intent_successor_v1` 只在隔离 compare / diagnostics 中显式读取 `local_urgency_before_rebalance_scheduler` 作为推进速度，H3/Team Gate 前局部动作只读 `local_action_intent_before_h3_team_gate_orders`。2026-06-04 起，independent shadow sample 内的 trader-style profile 也不得再改写 candidate target；它只允许在 shadow/compare 中缩放 urgency，并应显式写出 `trader_style_profile_effective_scope=urgency_shadow_only / trader_style_target_profile_retired=true`。2026-06-08 起，正式 RL serving signal 新生成的 `local_intended_target_position_source / local_urgency_source / local_action_intent_source / learning_intent_behavior_source` 统一主读为 `learning_intent_independent_producer_shadow_v1`；历史 `learning_intent_successor_v1` 只保留给旧计划兼容与隔离候选模式名，不再伪装成当前正式行为源。正式 RL serving signal 不再输出 `trader_intended_target_position / urgency / trader_local_action_intent / legacy_learning_intent_fields_source`；禁止从 `position_sizing_final_target_position / policy_entry_score / scheduled_target_today / desired_delta_position / orders / positions / H3 / Team Gate` 反推局部意图；`reward / observation / action_space / training_label` 不变。
    - learning-intent successor 规则护栏版固定读法（2026-06-04 更新）：`position_sizing.learning_intent_successor_v1` 仍可输出 `learning_intent_governed_apply_guard`，但该护栏当前服务于 diagnostics/readback，不再触发正式 target ownership handoff。护栏基准仍不得使用 TradingPolicy 已压缩后的目标仓位；若存在 `policy_original_target_position`，应以它作为 guard reference，否则退回当前 `target_position`。候选仓位先按 `max_position_size` 等单票上限裁剪，再检查 `abs(candidate_target_position_after_cap - guard_reference_target_position) <= 0.05`；候选缺失、越界或超过上限时保留当前有效目标并写 `learning_intent_governed_apply_allowed=false`。即便 guard 通过，`position_sizing` 当前正式也不得把 successor 候选 target 写成更高的正式仓位；放大总资金预算只能由 TradingPolicy 的显式预算字段负责，而当前 formal 也已不再允许这类放大。`rebalance_scheduler.learning_intent_successor_v1` 当前只保留给隔离 compare / diagnostics，在安全目标不变前提下读取 successor urgency；正式 default/mainline 不再依赖该模式。高级技术只允许作为后续 diagnostics / soft gate 增强，第一版不得绕过现金、席位预算、风控权限、订单整数手、费用和训练面冻结硬护栏。
    - held 主动作 I/O 边界固定读法（2026-04-29 更新；2026-05-01 修订）：H3 owner handoff 后，`held_action_same_direction_assist / held_action_score / held_reasoning_snapshot` 仍只是 H2 证据或解释字段；`target_position / action_hint / seat_action_mode / held_keep / held_reduce / held_exit / held_add` 继续保留为兼容 signal 或 adapter/downstream 字段，不得读成 RL 最终资金裁决，也不得停止输出。2026-05-01 起，H3 可按 SSOT 默认 `all_held_signals` 对 stable / trend / opportunistic / explorer 四个正式 trader 的 eligible held signal 接 held 行为源，并从 learning-intent successor 自动补候选动作/目标；只允许改已签出的 `seat_action_mode / signal_action / action_hint / target_position / target_pct / projection`，仍禁止改 `reward / observation / action_space / training_label / serving_default_inputs`。
    - held 主动作消费者审计固定读法（2026-04-29 更新）：最小静态消费者审计结论只能是保留字段，不允许改名、删除或停产；任何 `target_position / action_hint / seat_action_mode / held_keep/reduce/exit/add` 字段变化前，必须补 plan 级 fixture、消费者路径确认和真钱行为签出。
    - H3 后续 held 行为差异条件（2026-04-29 更新；2026-05-01 修订）：当前已放行的 H3 行为差异限 SSOT 默认 `all_held_signals` 的四个正式 trader held 候选；未来若要扩大到非 held 动作、订单/仓位无边界变化或新字段，必须重新写清允许/禁止字段、消费者契约、冲突解释、禁止回灌 RL 和用户手工备份恢复口径。赚钱/回撤/换手/费用只作发布级安全提醒；不得要求每次迁移都更赚钱，不得要求所有窗口同时改善，不得用单窗口 profit fail 阻断职责承接。只有无边界资金放权、缺 owner/scope、缺消费者契约、行为差异越界、无法手工恢复、或出现 H3 可归因明确新伤害时，才允许硬停止。
    - H3 最小职责承接卡字段（2026-04-29 更新）：未来若推进 H3 接手 held 主动作，必须先填 `minimal_responsibility_handoff_card_fields`，最小覆盖 `identity / responsibility_scope / contracts_and_consumers / behavior_delta_boundary / rl_io_boundary / safety_and_recovery / money_gate_readout`。其中 `money_gate_readout` 只记录 advisory 状态和可归因新伤害检查，不得替代职责边界评审；`rl_io_boundary` 必须说明 RL 输入输出哪些保留、哪些移除、哪些禁止回灌；`behavior_delta_boundary` 必须显式列出允许和禁止变化字段。人话：这张卡先证明“谁接、接什么、怎么不越界、坏了怎么退”，不是证明“每次都更赚钱”。
    - H3 最小职责承接卡缺口审计（2026-04-29 更新）：`held_action_h3_independent_override_readiness.minimal_responsibility_handoff_card_gap_audit` 只读对照现有 H3 readiness 与上述最小字段清单；材料齐只表示未来职责承接卡可评审，不代表 H3 可改变真钱行为。缺口审计不得新增 latest/history、不得把 Money Gate 变成职责迁移硬门。
    - H3 职责承接准入固定读法（2026-04-29 更新）：`held_action_h3_independent_override_readiness.responsibility_handoff_admission_review` 只表示 H3 的 held 主动作职责承接契约材料可进入评审，覆盖 `held_keep / held_reduce / held_exit / held_add` 和 4 个 trader；它不等于正式接线、真钱放权或 held 主裁决已迁走。正式 apply 前仍必须完成 H3 隔离 compare、人工资金行为签出、订单/仓位/target_position/action_hint 范围签出和可禁用/手动备份恢复确认。
    - H3 正式 apply 前最小缺口固定读法（2026-04-29 更新）：H3 held 主动作职责承接 checklist 关闭只表示职责承接材料齐备且 formal apply 仍冻结；这不是赚钱提升证明，不是长 compare，不授权 `orders / positions / target_position / action_hint` 变化。
    - H3 最小缺口关闭来源固定读法（2026-04-29 更新）：关闭来源只允许复用现有 H3 readiness、Team Gate held shadow、plan 级 fixture 或 cached isolation compare、人工资金行为签出、用户手工项目备份恢复、既有 profit path / promotion evidence advisory。该计划不得被读成新增读板、长 compare、自动赚钱硬门或 H3 行为差异授权；关闭标准是“行为范围清楚、消费者范围签出、可恢复、无 H3 可归因明确新伤害”，不是“每次职责迁移都更赚钱”。
    - H3 隔离对比口径固定读法（2026-04-29 更新）：H3 小批量真实 plan cache diff scan 只证明当前候选差异落在声明范围；这不是长 compare，也不授权真钱 apply。验收只看 `held_keep / held_reduce / held_exit / held_add` owner/诊断差异是否在声明范围内，`orders / positions / target_position / action_hint` 是否保持不变或另行签出，RL feedback 是否仍禁止，compare review 是否不新增 latest/history/manifest。
    - H3 apply-candidate dry-run / fixture diff 固定读法（2026-04-29 更新）：`build_h3_apply_candidate_dry_run_fixture_diff()` 是 H3 从材料说明推进到可执行差异验证的最小函数，只比较传入的 baseline/candidate fixture，不写 runtime_data、不新增 latest/history、不改变正式计划。通过条件是候选差异只落在 `h3_apply_candidate / h3_candidate_held_action / h3_candidate_owner / h3_candidate_diagnostics` 等诊断字段，且候选动作属于 `held_keep / held_reduce / held_exit / held_add`；`orders / positions / target_position / target_pct / action_hint / signal_action / projection / seat_action_mode` 任何未签出的变化都必须 blocked。该函数通过不代表 H3 正式 apply，只代表候选职责接管差异没有越界；赚钱提升不是验收条件。`generate_held_action_h3_independent_override_readiness()` 现已在同一张 H3 readiness 卡中输出 `apply_candidate_dry_run_fixture_diff` 最小样例结果，仍复用既有 latest/history，不新增读板。
    - H3 真实 plan cache diff 固定读法（2026-04-29 更新）：`build_h3_apply_candidate_real_plan_cache_diff()` 只读取既有 `trading_plan_default.json`，在内存中的 candidate 副本给真实持仓 signal 添加 H3 候选诊断，再复用 dry-run diff 检查保护字段；不写 runtime_data、不新增 latest/history、不改正式计划。通过只说明真实 plan cache 样本上的 H3 候选差异不越界，不代表正式 H3 apply。
    - H3 多真实 plan cache diff 扫描固定读法（2026-04-29 更新）：`build_h3_apply_candidate_real_plan_cache_diff_scan()` 只扫描既有 `reports/trader_plans/*/trading_plan_default.json`，聚合上述单样本 diff，不写 runtime_data、不新增 latest/history/manifest、不改正式计划；默认最多取 5 个有效持仓样本、最少 3 个有效样本才可读成范围检查通过。结果只允许关闭“小批量真实 plan cache 候选差异不越界”证据，不关闭人工资金行为签出、订单/仓位字段范围签出、备份路径签出或正式 apply。
    - H3 人工资金行为签出固定读法（2026-04-29 更新）：人工确认只限 H3 未来职责承接范围为 `held_keep / held_reduce / held_exit / held_add` 主动作职责；RL reward / observation / action_space / training label / serving 默认输入不变，Money Gate 只作 advisory 和 H3 可归因明确新伤害检查。该确认不授权 H3 正式 apply，不签出 `orders / positions / target_position / action_hint` 字段变化。
    - H3 订单/仓位字段范围签出固定读法（2026-04-29 更新）：本阶段 H3 字段范围按 no-change 签出，`orders / positions / target_position / action_hint / formal_holding_decision_override` 全部不允许变化；未来若申请让 H3 改这些字段，必须另立新契约和新签出，不能复用本次 no-change 签出。
    - H3 手动备份/恢复固定读法（2026-04-29 更新）：H3 职责承接阶段的备份/恢复由项目负责人手工负责，Codex 不再把生成 backup zip 或复杂 rollback drill 作为阻塞项；该读数不得解释为自动回滚已存在、H3 已允许正式 apply 或 latest/history/manifest 可被覆盖。
    - H3 可归因新伤害固定读法（2026-04-29 更新）：在 no-behavior-delta 且保护字段无差异的范围内，当前没有 H3 可归因的明确新增订单、仓位、`target_position`、`action_hint` 或执行损耗伤害；该字段不是赚钱提升证明，不要求每次职责迁移更赚钱，也不得授权未来扩大字段变化范围。
    - H3 held 主裁决 owner handoff 固定读法（2026-04-29 更新）：`trading_plan_generation_service_generate._attach_held_action_h3_formal_owner_handoff_to_signals()` 是 H3 从“职责承接 checklist 完成”推进到“正式 held 主裁决责任 owner 接手”的最小实现；只在 `formal_apply_precheck_minimal_checklist.all_required_items_closed=true` 且 `open_items=[]` 时，对正式 held signal 增加 `held_main_decision_owner=h3_independent_override`、`held_main_decision_source=h3_formal_owner_handoff_no_behavior_delta` 与 `h3_held_main_decision` 留痕。该实现固定 `behavior_changed=false / formal_behavior_delta_allowed=false / formal_holding_decision_override=false`，不得改变 `orders / positions / target_position / target_pct / action_hint / signal_action / projection / seat_action_mode`。回退要求由项目负责人手工备份/恢复承担，Codex 不新增 rollback drill、自动恢复系统或新门禁。人话：H3 先正式接“谁负责 held 主裁决”的责任，动作本身仍复用当前正式动作，避免为了迁移职责先制造真钱行为变化。
    - H3 候选字段自动生产固定读法（2026-05-01 更新；2026-06-08 补充来源命名）：H3 formal owner handoff 必须优先读取显式 `h3_candidate_held_action / h3_candidate_target_position`；若正式 held signal 缺候选字段，允许从本地学习意图的 `local_action_intent_before_h3_team_gate_orders / local_intended_target_position_before_position_sizing` 自动生成候选，并写 `h3_candidate_source=learning_intent_independent_producer_shadow_v1`。历史计划里若看到 `learning_intent_successor_v1`，应只按兼容/隔离候选名理解。候选仍缺失时 no-op 并输出缺失原因；不得用订单、持仓、Team Gate 或 H3 最终结果反推候选。
    - H3 owner handoff 正式证据摘要读法（2026-04-29 更新）：`formal_evidence_summary` 与 `responsibility_layers_completion_overview` 必须能读出 H3 已接 held 主裁决责任 owner，且仍是 no-behavior-delta；该读数不得解释为允许 H3 改 `target_position / action_hint / orders / positions`，也不得解释为 RL reward / observation / action_space / training_label 可删改。
    - 剩余缺口固定读法（2026-04-29 更新）：`rl_output_default_responsibility_contract.remaining_rl_burden_gap_summary` 只用于压缩回答“哪些职责已接走、哪些字段仍保留、哪些未来才可能降级、下一步看什么”；不得把部分零行为/强弱解释减负读成 RL 主线整体减负完成。
    - 强弱解释降级固定读法（2026-04-29 更新）：`rl_output_default_responsibility_contract.strength_explanation_downgrade_review.status=default_strength_explanation_responsibility_downgraded_fields_retained` 时，只表示 `confidence / raw_strength / effective_selection_score` 的默认供货职责已降级给 `effective_scores_rank_based`；字段本身仍作为稳定 signal 输出保留，`effective_scores` 原输入仍保留回退，`team_behavior_confidence / team_behavior_strength` 必须保留给 Team/default 行为侧回读。禁止据此删除 `effective_scores`、改 `ranked_symbols`、改 `target_position / action_hint / orders / positions / reward / observation / action_space / serving_default_inputs / training_label`。
    - 降级策略：`downgrade_policy=responsibility_can_move_before_field_deletion;formal_behavior_change_requires_separate_signout`。人话：职责可以先由外部模块接走，但字段可因正式行为、审计留痕、回退和消费者契约继续保留；涉及真钱行为或 RL 主线的删除/改默认，必须另走正式签出。
    - 严格边界：`formal_rl_mainline_change_allowed` 必须只跟随 `rl_closure_readiness.formal_mainline_change_allowed`；当 `rl_closure_readiness.status=not_ready` 时，禁止改默认 reward、observation、serving、训练 label 或动作空间。
    - 禁止回灌：最终上游候选裁决、最终 Team Gate 结论、最终 `promotion_evidence / profitability_gate` 结果、最终 `capital_scale_hint`、最终执行门禁、H3 independent override 裁决不得伪装成 RL reward / observation / training_label / serving 输入。
    - 人话：这张卡证明“RL 以后还应该保留哪一块局部交易判断”已经写清；不是说 RL 可以继续加职责，也不是说现在能改 RL 主脑。

  - 五层职责迁移总览卡（2026-04-21，强约束）
    - 固定读板：`formal_evidence_summary.responsibility_layers_completion_overview`、`trading_plan_brief_last.json.responsibility_layers_completion_overview`、`review_case_pack_last.json.governance_summary.responsibility_layers_completion_overview`。
    - 固定状态锚点：`complete_all_five_layers_current_phase_readonly_overview`。
    - 固定读法：第 1-5 层边界卡齐备时，只表示五层职责承接当前阶段可归档；不得解释为 H3 正式 apply、订单/仓位字段变化、RL serving/reward/observation/action_space 删除或真钱行为全量放权。
    - 当前阶段收口必须同步表达：正式资金行为未放权、RL 主线删改未放权、下一工作流另走正式资金行为增强项目。具体状态值以 runtime 读板为准，不在本契约固化。
    - 承接式减负契约必须内嵌在同一张总览卡，稳定规则是 `handoff_required_before_reduction=true` 且顺序为先非 RL 职责接班、再减少 RL 输入/输出或默认职责、真钱行为另走发布证据。人话：先有人接班，再让 RL 少干活；当前允许声明 `selection_scores_raw` 零行为 runtime 入参瘦身，以及 `effective_scores_rank_based` 最小强弱解释字段 wiring 已落地；仍不得包装成 RL 整体减负完成。
    - 职责迁移后的 RL I/O 复核必须内嵌在同一张总览卡。每层迁移完成后必须把相关 RL 输入输出逐项归为：保留给 RL 剩余职责、保留给正式消费者/审计/回退、降级只读留痕、从 RL runtime 入参移除、停止 RL 输出或改名区分 intent/final、禁止回灌 RL。不得因为字段还在就否定职责迁移，也不得因为职责迁走就默认删除字段。
    - 固定实现原则：不得新增脚本、不得新增独立 latest/history；只允许复用第 1-5 层完成卡与 `held_action_h3_stage_completion` 汇总。
    - `target_position` 语义契约（2026-04-29 更新；2026-05-02 修订）：五层总览必须表达 `target_position` 是稳定兼容 signal 字段，不是 RL 最终资金裁决；正式 signal 需区分 `target_position` 的兼容角色与 `local_intended_target_position_before_position_sizing` 的 successor 学习意图角色。未来若要改名、删除或拆分，必须先完成消费者审计。
    - 第 1 层 I/O 审计读法（2026-04-29 更新；2026-05-22 修订；2026-06-09 补充边界）：`responsibility_layer_1_completion.rl_io_migration_audit` 必须说明 selector 接走候选质量、风格适配参考和修题优先级后，相关 RL 输入输出如何处理。`selection_scores_raw` 可从 RL runtime 入参移除但保留 signal 留痕；`effective_scores` 只允许强弱解释供货 wiring，不允许删除；`ranked_symbols` 默认仍保留原输入，只有显式 `TradingPlanGenerationConfig.rl_serving_readonly_candidate_shadow_field=ranked_symbols` 时，才允许把候选顺序只读 trace owner 切到 `deterministic_candidate_order_successor`，且必须保护 `target_position / action_hint / signal_action / seat_action_mode / policy_entry_score / signal_strength / orders / positions / reward / observation / action_space / training_label` 不变。这里的 `deterministic_candidate_order_successor` 只是历史 candidate-order trace 名，表示候选顺序 trace 的 current behavior source，不代表今天正式 `learning_intent_behavior_source`、正式 target owner 或正式仓位 owner 仍由 successor 接管。`confidence / raw_strength / effective_selection_score` 只允许作为强弱解释字段，不得改变 `target_position`、订单或仓位。
    - 第 1 层字段收口固定读法（2026-04-29 更新）：`responsibility_layer_1_completion.rl_io_migration_audit.field_closure_review.status=layer_1_no_additional_runtime_input_removal_now` 表示第 1 层当前只完成 `selection_scores_raw` runtime 入参瘦身，以及 `confidence / raw_strength / effective_selection_score` 的强弱解释职责降级但字段保留；`effective_scores / ranked_symbols` 仍保留，新增可移除候选为空。任何继续删除前，必须先完成消费者审计、plan 级无差异 fixture，并确认订单、仓位、`target_position / action_hint` 不变。
    - 第 1/3/4 层有效 I/O 边界总览固定读法（2026-04-29 更新）：`responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary` 必须在第 1、3、4 层分别输出 `effective_rl_io_boundary`。第 1 层固定显示 `selection_scores_raw` 已从 RL runtime 入参移除、`effective_scores / ranked_symbols` 仍保留、`confidence / raw_strength / effective_selection_score` 仅作强弱解释兼容字段；第 3 层固定显示 posterior 字段只归 position sizing / 下游发布证据，禁止回灌 RL；第 4 层固定显示 Team Gate 字段只归团队协调、席位、风控和钱效归因，禁止作为 RL label。人话：总览里直接看清“谁接走、字段为何还在、什么不能再塞回 RL”，不再开新表。
    - 第 2 层 I/O 审计读法（2026-04-29 更新；2026-05-02 修订）：`responsibility_layer_2_completion.rl_io_migration_audit` 必须说明 H2/H3 与 RL held 字段的边界。H2 已正式同方向辅助，只允许使用 `held_action_same_direction_assist / held_action_score / held_reasoning_snapshot` 做辅助证据，不得覆盖正式 held 主裁决；学习意图主读口为 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders`，`action_hint / seat_action_mode / held_keep / held_reduce / held_exit / held_add` 仍按现有共享契约保留；H3 independent override、正式 held 主裁决、订单、仓位、Team Gate 正式权重、reward / observation / action_space / serving 默认输入 / training label 继续冻结。人话：H2 可以帮忙解释“原主链已经同方向”，但不能替主链决定该持有、减仓、清仓还是加仓。
    - Step C 三字段状态必须合并进已有总览卡的 `step_c_field_matrix`，不得新增第二张“五层矩阵读板”：
      - `selection_scores_raw`：只表示零行为清理已应用到 RL runtime 入参，正式 signal 的 `selection_score_raw` 留痕仍保留；
      - `effective_scores`：只表示有界职责迁移人工评审状态，不等于允许删除；
      - `ranked_symbols`：默认表示正式 runtime 输入保留；显式 `ranked_symbols` 开关允许候选顺序 owner handoff，但不允许删除、不允许改受保护正式输出。
    - `step_c_field_matrix` 必须在既有 `by_field` 行内增列字段复用说明，不得另起字段职责表：每行至少输出 `responsibility_layers / served_capabilities / retention_reasons / deletion_policy / field_reuse_human_read`；总表必须输出 `field_reuse_policy.rule=responsibility_handoff_does_not_imply_field_deletion`。人话：一个字段可能同时服务正式行为、只读诊断、审计留痕和回退；职责被 selector / held / posterior / Team Gate 接走，不代表字段立刻删除。
    - `step_c_field_matrix.final_status_summary` 必须固定三字段最终读法：`selection_scores_raw=runtime_input_removed_output_trace_preserved`、`effective_scores=bounded_strength_supplier_formal_wiring_landed_not_deletion`、`ranked_symbols=explicit_candidate_order_owner_handoff_guarded_not_deletion`；并必须带 `misread_guardrails`，防止把零行为清理、强弱解释字段最小 wiring、候选顺序 owner handoff 误读成 RL 主线放权或字段删除许可。
    - `step_c_field_matrix.current_phase_freeze_confirmation` 必须固定当前阶段冻结结论：`status=closed_current_phase_keep_effective_scores_and_ranked_symbols_frozen`，`effective_scores.deletion_allowed=false / formal_behavior_apply_allowed=false`，`ranked_symbols.deletion_allowed=false / bounded_transfer_allowed=false / protected_output_change_allowed=false / explicit_candidate_order_owner_handoff_allowed=true_only_when_config_ranked_symbols`。人话：本阶段到此停止扩表，`effective_scores` 和 `ranked_symbols` 都保留，不删；`ranked_symbols` 可在显式开关下接管候选顺序 owner，但不得改订单、仓位和受保护 signal 字段。
    - `step_c_field_matrix.next_readonly_review_plan` 当前不再作为 `ranked_symbols` 唯一读法；`effective_scores` 只作为已完成强弱解释字段 wiring 且继续禁止删除的上下文，`ranked_symbols` 已对齐为“默认保留原输入、显式开关下受控候选顺序 owner handoff”。两者都不得删除正式 runtime 输入，不得改订单、仓位、reward、observation、action_space 或 RL training label。
    - `responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary` 必须压缩展示第 1/2/3/4/5 层当前推进事实：第 1 层 selector 只读交接、第 2 层 style/held H2 只读或同方向辅助、第 3 层 posterior 可信度承接且 `position_sizing` 默认 auto + fail-safe、第 4 层 Team Gate/席位/风险协调且当前默认权重为 `shadow` 观察口径、第 5 层 RL 保留边界。第 3 层默认仓位缩放只限 `position_sizing_to_order_builder` 单 owner，证据不足退回 baseline/no-op；不得读成允许 Team Gate/H3/learning-intent 顺手接管订单仓位，也不得读成允许删除 `effective_scores / ranked_symbols`。
    - RL 迁移当前状态分类总表（2026-04-29 更新）：`rl_responsibility_migration_progress_summary.current_rl_migration_state_by_category` 是当前主线压缩读法，只服务职责迁移状态判断，不新增读板、不新增流程；H3 相关状态只能读成未来承接材料齐，不得读成 H3 正式接线。
    - 进度摘要必须同步透出 `remaining_rl_burden_gap_summary`：当前只能声明“承接地基与部分零行为/强弱解释减负已落地”，不得声明“RL 主线整体减负完成”；下一步最小审计只看既有 `rl_output_default_responsibility_contract` 与 `step_c_field_matrix`，不新增表。
    - `responsibility_layers_completion_overview.rl_responsibility_migration_progress_summary.final_acceptance_readout` 是本阶段唯一压缩验收读法；必须固定表达：当前职责承接可归档、停止继续扩表、不新增清单/读板/门禁；H3 已按 SSOT 默认 `all_held_signals` 有界发布，Team Gate 当前默认权重保持 `shadow` 观察口径、若未来恢复 `apply` 需另走正式签出，learning-intent 已发布为 `position_sizing / rebalance_scheduler` 的默认 governed 行为源；席位预算行为、风险硬线行为、旧字段删除/改名和 RL 训练面删改仍未放权。旧 `trader_intended_target_position / urgency / trader_local_action_intent` 不再作为正式读板 fallback。
    - 五层职责迁移后续流程必须执行流程复杂度自检：当前推进只允许复用 `responsibility_layers_completion_overview`、`rl_responsibility_migration_progress_summary`、`step_c_field_matrix` 与既有 Step C 卡；默认不新增证据包、读板、清单、长回放或新门禁。只有要改真钱行为或 RL 主线删改时，才另开明确范围的独立工作流。
    - `step_c_field_matrix.readonly_acceptance_sources` 只允许暴露压缩后的只读验收来源；不得据此允许删除字段、改订单仓位或改 RL reward / observation / action_space / serving。人话：这只是“推荐的只读下一步已经能在同一个总览里看见”，不是新审批表，也不是放权按钮。
    - 完成含义：用于一眼判断五层当前阶段是否都已有边界卡、哪些只读完成、哪些真钱行为仍冻结；不得包装成“RL 已整体减负完成”或“正式交易行为已全部放行”。
    - 严格边界：总览卡不得改变订单、仓位、Team Gate 权重、RL reward、RL observation、RL serving 或训练 label。
    - 人话：这是一张目录总表，不是一把新锤子；它帮新人先看全局，不再为每个小判断新写脚本。

  - 三类输出使用规则（字段语义一旦发布不得改写）
    - 第一类：项目直接使用，当前不回灌 RL
      - `team_weight`
      - `capital_scale_hint`
      - `seat_budget / reentry` 的最终执行门禁
      - `promotion_evidence` / `profitability_gate` 最终结论
      - 人话：这些是项目最后拍板的地方，不应再让 RL 学回去。
    - 第二类：项目先用，允许作为 RL 的只读参考输入
      - `style_fit`
      - `held_action_score`
      - 稳定版 `trader_posterior`
      - 稳定版 `regime_posterior`
      - 已验证有效的 `crowding / scarcity` 诊断字段
      - 人话：这些更像上下文提示，可以帮助 RL 在更清楚的语境里做局部动作。
    - 第三类：当前阶段禁止回灌 RL
      - `promotion_evidence` 最终建议
      - `profitability_gate` 最终通过 / 失败结论
      - 最终 replacement / execution enforce 结果

  - Step C 局部 shadow 固定入口（2026-04-19，强约束）
    - 当前正式开关只认：`TradingPlanGenerationConfig.rl_serving_readonly_candidate_shadow_field`
    - 当前正式允许值：`off | selection_scores_raw | effective_scores | effective_scores_rank_based | ranked_symbols`
    - 旧键 `rl_serving_selection_scores_raw_shadow_mode` 只允许兼容回读，不再作为正式写入口
    - 人话：以后继续做 RL 输入减负时，必须沿这一个入口往下推，不能再为每个字段临时加一套新开关。
    - 当前正式 RL serving 入口还必须先把 `portfolio_context` 收口成最小白名单，再下传 `predict_trader_rl_target_rows(...)`：
      - 当前白名单只允许：`seat_state_snapshot`
      - 当前不得借道混入：`team_gate`、`market_env_bias*`、`promotion*`、`capital_scale_hint`、最终执行门禁或其他终局裁决字段
      - 当前读板留痕：`rl_serving_summary.portfolio_context_guard`
        - 固定策略名：`seat_state_snapshot_only_v1`
        - 固定回答：这次输入原本带了哪些 key、实际保留了哪些 key、又挡掉了哪些终局/解释 key
        - 当前正式 UI 读板入口：`TradingPlanPage -> 📏 仓位原因解释 -> RL 输入边界护栏`
      - 当前 Step C 局部 shadow 读板留痕：`rl_serving_summary.step_c_shadow_summary`
        - 固定回答：当前测试字段、`row_contract_stable / projection_stable / action_counts_stable / seat_action_mode_counts_stable / local_shadow_passed`、以及 `attribution_hint`
        - 当前正式 UI 读板入口：`TradingPlanPage -> 📏 仓位原因解释 -> Step C 局部 shadow 验收`
      - 人话：以后哪怕外层 `plan_inputs.default.portfolio_context` 继续长字段，RL 入口也只能吃席位状态这块最小事实，不能顺手把系统终局答案一起喂进去。
    - `effective_scores_rank_based` 当前只允许走 `rank_based_effective_score_v1` 替代来源 shadow：
      - 字段归属仍固定为 `field_under_test=effective_scores`，只表示把完整 `effective_scores` 明细替换成由 `ranked_symbols` 顺序生成的 0-1 单调强弱分。
      - 验收重点固定看：`target_position / action_hint / projection / seat_action_mode` 是否稳定，且 `confidence / raw_strength / effective_selection_score` 的变化是否来自 `effective_scores_replacement_policy=rank_based_effective_score_v1`。
      - 当前正式 wiring 口径（2026-04-28，北京时间，用户签出后）：仍复用唯一入口 `TradingPlanGenerationConfig.rl_serving_readonly_candidate_shadow_field=effective_scores_rank_based`，不新增 `enable_effective_scores_rank_based_formal / use_rank_based_effective_scores / formal_effective_scores_source / effective_scores_source` 等第二开关；当该入口显式开启时，正式 per-trader signal 只允许把 `confidence / raw_strength / effective_selection_score` 改成 `rank_based_effective_score_v1` 候选值，并必须继续保留 `target_position / action_hint / projection / seat_action_mode / policy_entry_score / signal_strength / orders / positions / reward / observation / action_space / training_label` 不变；允许同步写出 `team_behavior_confidence / team_behavior_strength` 作为 Team/default 回读原始 `confidence / raw_strength` 的行为护栏字段。Team/default 融合层遇到 `effective_selection_score_source=rank_based_effective_score_v1` 时，资金分配与入场评分必须回读原始行为字段（当前为 `team_behavior_strength / team_behavior_confidence`），不得把 rank-based 解释分当成团队排序、分仓或 policy entry 的行为输入。人话：接的是“强弱解释供货方”，不是把 RL 主脑或订单仓位一起换掉。
      - 当前仍不得据此直接把 `effective_scores.ready_for_formal_deletion` 改成 true，也不得删除正式 `effective_scores` 输入。
      - 有界职责迁移准入：当 `effective_scores` 主 lane 与 `effective_scores_rank_based` 替代来源 lane 均证明 `target_position / action_hint / projection / seat_action_mode` 稳定、`unexpected_difference_symbol_count=0`，且替代来源明确为 `rank_based_effective_score_v1` 时，系统级复核可输出 `apply_path=bounded_responsibility_transfer / apply_path_status=ready_for_bounded_transfer_review / ready_for_formal_deletion=false`。这只表示“强弱解释供货方可以进入人工评审”，不得理解为允许删除正式 RL serving 输入。
      - 评审读板必须输出 `bounded_transfer_review`：固定写清 `owner_module / source_of_truth / behavior_delta_scope / risk_bounds / rollback_plan / system_evidence_status / supplier_stability_review / manual_review_closure_contract`；其中允许变化只能落在 `confidence / raw_strength / effective_selection_score`，禁止变化必须覆盖 `target_position / action_hint / projection / seat_action_mode / orders / positions / reward / observation / action_space / rl_training_label`。`supplier_stability_review` 只用于确认主 lane 与 `effective_scores_rank_based` 替代来源 lane 的强弱解释供货稳定性；即使状态为 `stable_for_manual_review_not_deletion`，也只能进入人工评审，不得删除 `effective_scores` 或改变订单、仓位、reward、observation、action_space、RL training label。
      - 人工审核中心必须把 `effective_scores` 的 `ready_for_bounded_transfer_review` 显示为“可人工评审但不可删除 / 不可改正式行为”的 pending 项；固定读取同一张 `runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json`，不得新增第二审批 SSOT，也不得把人工 ack 解释成正式删除或真钱放权。ack 的唯一收口语义是 `effective_scores_bounded_transfer_review_closed_not_deletion`：表示“人已看过强弱解释供货方评审”，不表示 `ready_for_formal_deletion=true`，也不允许改订单、仓位、reward、observation、action space 或 RL training label。
      - `formal_evidence_summary.responsibility_layer_1_capability_handoff.strength_explanation_supplier_review`、交易简报和复盘包必须读取 `runtime_data/manual_review_ack.json` 的同一 ack SSOT；ack 后只允许把状态从 `ready_for_manual_review_not_deletion` 推进为 `manual_review_closed_not_deletion`。`ranked_symbols` 的下一步读法已收口为“显式开关下受控候选顺序 owner handoff，不删除、不改受保护输出”。人话：这只是“人已读完强弱解释供货方评审”，不是批准删字段或让 RL 主线整体交权。
      - `strength_explanation_supplier_review.manual_review_closure_readout` 必须显式展示 `ack_state_source / acknowledged / required_ack_meaning / closes_only / does_not_unlock / formal_deletion_allowed_after_ack=false / formal_behavior_apply_allowed_after_ack=false`；它是人工评审闭环验收字段，不是删除许可字段。
      - `effective_scores` 下一阶段真实 RL 减负准入只允许作为有界职责迁移候选，不得直接删除字段：接手模块固定为 `StockSelector effective scoring + RL post-processing diagnostics`，候选替代来源固定为 `effective_scores_rank_based / rank_based_effective_score_v1`，SSOT 固定为 `runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json`；允许变化只限 `confidence / raw_strength / effective_selection_score`，禁止变化必须覆盖 `target_position / action_hint / projection / seat_action_mode / orders / positions / reward / observation / action_space / rl_training_label`。进入任何 runtime 输入降级或移除讨论前，必须先满足人工 ack 已闭环、`supplier_stability_review.status=stable_for_manual_review_not_deletion`，并确认 `ranked_symbols` 仍只允许显式候选顺序 owner handoff、不允许删除或改变受保护正式输出。人话：这是让更窄的强弱解释供货方准备接班，不是现在拔掉 RL 正式输入。
      - `bounded_transfer_review.candidate_lane_replay_admission` 是 `effective_scores` 下一步隔离回放准入字段：只能写在 `runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json` 这一张卡内，必须固定 `baseline_lane=effective_scores`、`candidate_lane=effective_scores_rank_based`、`replacement_policy=rank_based_effective_score_v1`、`ready_for_replay_admission`、稳定性检查、禁止动作和回滚口径；即使 `status=ready_for_candidate_lane_replay_design_not_deletion`，也只表示“可以设计隔离回放”，不得解释成允许删除 `effective_scores`、覆盖正式 latest、改订单仓位或宣称真实 RL 主线减负完成。
      - `bounded_transfer_review.candidate_lane_replay_evidence` 是 `effective_scores` 的隔离回放证据摘要字段：必须同时读取 baseline lane 与 candidate lane 的既有隔离产物，汇总 `traders_with_summary / local_shadow_passed_count / row_contract_stable_count / projection_stable_count / action_counts_stable_count / seat_action_mode_counts_stable_count / unexpected_difference_symbol_count_total`，并固定写出 `formal_latest_not_overwritten` 与 `orders_positions_reward_observation_action_space_label_unchanged`。即使 `status=complete_isolated_candidate_lane_evidence_not_deletion`，也只表示隔离证据完整，不允许删除字段、不允许正式行为 apply、不允许覆盖正式 latest。
      - 历史多窗口补证据必须优先复用 `tools/run_production_aligned_replay.py --replay-mode rebuild_all_with_current_incumbents --readonly-candidate-shadow-field effective_scores_rank_based --runtime-channel <research_channel>`；该入口只能生成隔离 replay 计划与研究证据，不得覆盖正式 `reports/trader_plans/*`、不得写官方账本、不得把 replay 结果当正式 Money Gate 结论。`candidate_lane_replay_evidence.historical_production_aligned_replay` 必须只读取 `production_aligned_replay_last__research_step_c_effective_scores_rank_based*.json`，汇总 `trading_days_count / rows_total / rows_with_summary / policy_matched_count / local_shadow_passed_count / row_contract_stable_count / projection_stable_count / action_counts_stable_count / seat_action_mode_counts_stable_count / unexpected_difference_symbol_count_total / generated_days / files_written / days_with_missing_account_snapshot / errors`，并固定写出 `formal_latest_not_overwritten=true` 与 `orders_positions_reward_observation_action_space_label_unchanged=true` 后才可标记 `complete_historical_isolated_replay_not_deletion`。人话：可以用历史数据加速验证“强弱分替代会不会带坏主链”，但如果账户快照缺口大，只能说明计划结构没被候选分数带坏，不能当完整资金/仓位历史仿真。
      - 系统级复核聚合口径固定为 `--field effective_scores`；`effective_scores_rank_based` 只能作为 `replacement_source_shadow` 子证据进入 `runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json`，不得新增 `rl_step_c_effective_scores_rank_based_system_review_last.json` 这类第二审批卡。
      - Step D 正式实现评审准备只允许读取 `runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json` 作为派生只读证据包，并且必须继续回看 `runtime_data/tmp/rl_step_c_effective_scores_system_review_last.json` 这一张审批 SSOT；`readonly_evidence_pack_ready=true` 只表示证据包可用于评审，不得解释成正式实现许可。进入任何代码实现前，评审清单必须同时写清：
        - 正式生产者：`StockSelector effective scoring + RL post-processing diagnostics` 继续生产 `effective_scores_rank_based / rank_based_effective_score_v1` 候选 lane；
        - 正式消费者：未来只可能影响 RL serving adapter 与 RL runtime，未实现前正式消费者仍继续读原 `effective_scores`；
        - 版本契约：必须新增或复用明确版本字段记录 `rank_based_effective_score_v1`，不得静默把 shadow lane 接入正式裁决；
        - 产物契约：不得覆盖 `reports/trader_plans/*`、正式 offline eval latest、官方账本、RL incumbent manifest 或 selector registry；
        - 回滚契约：失败时继续读取正式 `effective_scores` 输入，忽略 `effective_scores_rank_based` 正式接线，只保留 shadow 审计；
        - 发布级证据：必须补 `offline_eval / promotion_evidence / profit_path_diagnostics / trading_plan_brief / review_case_pack` 一致不反对；
        - 同窗口不反对证据：Step D 证据包必须在同一份 `runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json` 内输出 `same_window_release_evidence_review`，只读复用正式 `trading_plan_offline_eval_last.json`、`promotion_evidence_last.json` 与 `profit_path_diagnostics_last.json`，回答“当前赚钱阻断是否能归因到 `effective_scores_rank_based` candidate lane”。若 `promotion_evidence` 仍建议暂停、正式 paper 样本不足、`profit_path_diagnostics` 的主损耗来自上游选股 / Team Gate / 执行约束 / posterior 跟进，则只能写成 `candidate_lane_not_blamed_but_formal_release_still_blocked`，不得改成正式放行、不得清除 blocker、不得覆盖 latest/history/manifest。人话：这张卡只能说明“候选强弱分暂时不是亏钱主因”，不能说明“可以上真钱”。
        - 历史引擎补样本评估层：Step D 证据包必须在同一份 `runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json` 内输出 `historical_engine_supplement_review`，盘点并优先复用 `production_aligned_replay`、`trading_plan_offline_eval_history` 中 official-like 样本、`reset_archive_paper_backfill`。这些来源基于真实历史数据或正式语义产物，可作为 Step D 能力评估的有效证据，用于解除“评估本身必须等待自然 paper 天数”的误读；但该层不得写官方账本、不得覆盖正式 latest/history/manifest、不得自动改订单或仓位。人话：历史真数据可以证明能力，不必为了评估空等时间；但评估结论和真钱行为变更仍要分开。
        - 停止条件：任何一项会改变订单、仓位、`target_position`、`action_hint`、`projection`、`seat_action_mode`、reward、observation、action_space、RL training label，必须停止当前实现评审并改走发布级行为变更流程。
      - Step D 只读评审准备压缩口径（2026-05-01 起强约束）：所有 release review、formal gate design、signout gap、promotion release、consumer wiring、rollback、AI development preparation 等材料只允许写入同一份 `runtime_data/tmp/rl_step_d_candidate_lane_evidence_last.json`，不得新增第二张表、第二套读板或第二套门禁。默认仍是只读准备：`formal_behavior_apply_allowed=false`、`ready_for_formal_deletion=false`，不得改订单、仓位、`target_position / action_hint / projection / seat_action_mode`、reward、observation、action_space、RL training label、正式 latest/history/manifest、RL incumbent 或 selector registry。
      - Step D 发布判断固定读法：`trading_plan_offline_eval / promotion_evidence / profit_path_diagnostics / trading_plan_brief / review_case_pack / paper_equivalent_release_evidence` 只用于判断候选 lane 是否被赚钱证据明确反对、paper 缺口是否已由正式等价证据补足、以及当前为什么还不能上真钱。`profitability_gate.status=fail` 在 `decision_level=advisory` 且 `blocks_formal_capital_action=false` 时只能是软提醒；`formal_capital_action_allowed=false` 只阻塞正式资金行为，不否定只读职责承接。
      - Step D 最小开发切口：优先使用 `zservices.training.rl_serving_runtime.derive_effective_scores_rank_based_candidate_scores(...)` 把 `ranked_symbols` 转成 `rank_based_effective_score_v1` 候选强弱分；旧 adapter payload 不再作为新增依赖。只读消费者演示只能写诊断预览，正式 signal 仍来自 incumbent baseline，`candidate_effective_scores` 不得写回正式 signal。
      - Step D 流程冻结为四步：能力证明 -> 代码护栏 -> 最小实现 -> Docker 验证。不得新增正式接线开关，不得把 Docker 结果写成人工审批材料；能用测试和最终回复说明的，不再扩写 Step D 字段。人话：以后看一张证据包和测试结果即可，不靠继续造材料推进。
      - 不依赖真实时间刷新的推进方式：允许复用既有 `trading_plan_offline_eval_history/`、`promotion_evidence_history/`、`profit_path_diagnostics_scene_last/` 与 `production_aligned_replay_last__research_step_c_effective_scores_rank_based*.json` 做历史证据复核；该复核只能回答“当前阻断更像 Step D candidate lane 自身问题，还是正式赚钱主链仍弱”，不得直接覆盖 latest、不得自动改变正式输入、不得绕过 `promotion_evidence` 和 `profit_path_diagnostics`。
      - 人话：这一步是在试“强弱分的新供货方”，不是正式拔掉原来的强弱分。
    - `ranked_symbols` 当前代码级口径（2026-05-22 修订）：默认仍走原 `ranked_symbols` runtime 输入；当唯一开关 `TradingPlanGenerationConfig.rl_serving_readonly_candidate_shadow_field=ranked_symbols` 显式开启时，允许走“确定性候选顺序 owner handoff”：
      - 替代顺序固定来自 `effective_scores → selection_scores_raw → symbol`
      - 不得置空候选池，不得把有票可看的状态打成 `no_active_symbols_for_rl_serving`
      - 验收重点固定看：受保护字段是否稳定、`no_active_symbols_for_rl_serving` 是否恶化、差异是否仍可归因
      - 运行留痕必须包含 `ranked_symbols_candidate_order_owner=deterministic_candidate_order_successor`、`ranked_symbols_candidate_order_owner_status=formal_owner_handoff_applied_zero_behavior_guarded`、`ranked_symbols_formal_owner_handoff_applied=true`、`ranked_symbols_successor_order_source=effective_scores_then_selection_scores_raw_then_symbol`
      - 这组字段当前只表示 `ranked_symbols` 候选顺序 trace 的零行为 handoff，不表示正式 `learning_intent_behavior_source` 回退到 successor，也不表示正式 `target_position / orders / positions` owner 发生 handoff。当前正式 learning intent 行为来源仍按 `learning_intent_independent_producer_shadow_v1` 读。
      - 固定保护字段：`target_position / action_hint / signal_action / seat_action_mode / policy_entry_score / signal_strength / orders / positions / reward / observation / action_space / rl_training_label`
      - 固定停止条件：受保护字段变化、`no_active_symbols_for_rl_serving` 恶化、出现无法归因的意外差异、候选池为空、尝试删除 `ranked_symbols` runtime 输入、尝试修改订单/仓位/reward/observation/action_space/RL training label。
      - 人话：这一步不是直接把候选股票列表拔掉，也不是上真钱放权；只是把“候选顺序谁负责”从原始输入切到确定性 successor，并用测试保护正式动作不变。
      - 人话：这些属于后验裁决结果，喂回 RL 很容易变成“学系统怎么判我”，而不是“学更好的交易动作”。

  - Step C 系统级复核固定入口（零行为清理 / 有界评审 / 只读阻断，2026-04-20，强约束）
    - 兼容锚点：`Step C 正式删除前系统级复核固定入口` 继续表示“任何字段进入正式删除前必须完成系统级复核”；当前标题扩展为同时覆盖零行为清理、有界评审与只读阻断三类路径。
    - 目标：
      - 任何 `readonly_candidate_for_rl` 字段想进入“正式删除”前，必须先复用现有正式 SSOT 做同窗口系统级复核；但不是所有复核字段都处在删除路径。
    - 固定输入：
      - 当前复核字段与路径状态：
        - `selection_scores_raw`：零行为 runtime 入参清理已应用，正式 signal 留痕保留。
        - `effective_scores`：只允许有界职责迁移人工评审，固定 `ready_for_formal_deletion=false`。
        - `ranked_symbols`：只允许显式开关下的候选顺序 owner handoff，固定不可删除、不可改受保护正式输出。
      - 固定 latest 产物：
        - `runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_last.json`
        - 后续同类字段沿用同一命名规则：`runtime_data/tmp/rl_step_c_<field>_system_review_last.json`
      - 固定 history 目录：
        - `runtime_data/tmp/rl_step_c_selection_scores_raw_system_review_history/`
        - 后续同类字段沿用同一命名规则：`runtime_data/tmp/rl_step_c_<field>_system_review_history/`
      - 固定手动入口：
        - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_rl_step_c_system_review.py --field selection_scores_raw"`
        - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_rl_step_c_system_review.py --field effective_scores"`
        - `effective_scores_rank_based` 的替代来源证据仍通过上一条 `--field effective_scores` 聚合，不允许作为 `--field` 独立值。
      - 固定正式读板聚合键：
        - `formal_evidence_summary.rl_step_c_system_reviews.<field>`
        - `trading_plan_brief_last.json.rl_step_c_system_reviews.<field>`
        - `review_case_pack_last.json.governance_summary.rl_step_c_system_reviews.<field>`
        - `formal_evidence_summary.rl_step_c_next_apply_candidate`
        - `trading_plan_brief_last.json.rl_step_c_next_apply_candidate`
        - `review_case_pack_last.json.governance_summary.rl_step_c_next_apply_candidate`
      - `rl_step_c_next_apply_candidate` 固定最小字段：
        - `apply_path`
        - `apply_path_status`
        - `path_read`
        - `path_human_read`
        - `must_not_read_as`
        - `request_status`
        - `field`
        - `capability_scope`
        - `replacement_owner_module`
        - `field_weight`
        - `path_blockers`
        - `system_review_status`
        - `blocking_reason`
        - `next_action`
        - `same_window_evidence_preparation`
      - Step C 执行者只看 `apply_path`，旧四门公开字段退役：
        - `apply_path=readonly_or_zero_behavior`（只读或零行为路径，人话：读板、字段瘦身、诊断搬迁，不改正式信号、订单、仓位、动作提示、候选投影）：不需要 Money Gate。
        - `apply_path=bounded_responsibility_transfer`（有界职责迁移路径，人话：让新模块接走一段原 RL 职责，允许约定内的小范围输出变化）：必须补 `owner_module / source_of_truth / behavior_delta_scope / risk_bounds / rollback_plan / system_evidence_status`，不要求每次单独更赚钱。
        - `apply_path=capital_behavior_change`（真钱行为变化路径，人话：会改正式订单、仓位、资金暴露或执行裁决）：必须读取 Money Gate 软提醒、发布级正式证据和底层安全门。
        - 旧公开字段 `capability_migration_ready / zero_behavior_apply_allowed / formal_behavior_apply_allowed / money_gate_status` 不再出现在 `rl_step_c_next_apply_candidate` 正式摘要；需要排障时看底层 system review raw，不作为新人入口。
      - Step C 与五层职责迁移的关系（防误读）：
        - Step C 只负责“RL 输入可见性 / 回灌边界 / 字段瘦身”这一条子路径，不等于完整 RL 减负。
        - `apply_path=readonly_or_zero_behavior` 只代表输入瘦身或旧解释字段退场可推进，不代表 RL 职责已经完成迁移。
        - 真正的职责迁移必须另看 `apply_path=bounded_responsibility_transfer` 和 `RL_MAINLINE_GUIDE.md` 的五层职责矩阵。
        - 减负顺序必须是“职责先被非 RL 模块稳定承接，再减少 RL 输入、输出或默认职责”；禁止只清理输入字段却继续让 RL 背同一职责，再包装成真实减负。
        - 人话：少喂一个字段是清理输入；让上游候选池、`style_fit`、`held_action_score`、posterior、Team Gate 真正接走职责，才叫减轻 RL 的工作。
      - 当前固定语义：
        - `apply_path` 是第一判断字段；旧四门公开字段已从正式摘要退役。
        - `path_read / path_human_read / must_not_read_as` 是给人和 AI 的三分法防误读字段：`selection_scores_raw=zero_behavior_cleanup_runtime_input_removed_trace_preserved`、`effective_scores=bounded_transfer_manual_review_not_deletion`、`ranked_symbols=explicit_candidate_order_owner_handoff_guarded_no_deletion_no_protected_output_change`。
        - `selection_scores_raw` 是第一条最轻零行为清理候选；若局部 shadow 零意外差异且正式行为骨架不变，正式摘要只输出 `apply_path=readonly_or_zero_behavior / apply_path_status=ready_for_zero_behavior_cleanup`，五层总览可上翻译为 `field_status=zero_behavior_cleanup_applied / action_allowed=runtime_input_removed_output_trace_preserved`。
        - `effective_scores` 和 `ranked_symbols` 必须排在 `selection_scores_raw` 之后；当前不得把二者写成删除候选已放行。`effective_scores` 只能进入人工评审，`ranked_symbols` 只能做显式候选顺序 owner handoff，不能删除、不能改受保护正式输出。
        - `request_status=zero_behavior_ready_for_apply` 表示“允许做不改变正式交易结果的字段瘦身 / serving 清理”，不等于收益已改善，也不能误报为“RL 职责迁移完成”。`selection_scores_raw` 若进入 `system_review_status=passed_zero_behavior / ready_for_formal_deletion=true`，仍必须同时保留 `formal_behavior_apply_allowed=false`，只代表零行为字段清理准入；当前正式实现只允许在 RL runtime 入参清空该字段，正式 signal 的 `selection_score_raw` 留痕必须保留。
        - `selection_scores_raw` 的正式零行为清理实现点固定在 `trading_plan_generation_service_trader_rl_serving.build_trader_signals_from_rl_serving(...)`：传给 `predict_trader_rl_target_rows(...)` 的 `selection_scores_raw` 必须为空；正式 signal 上的 `selection_score_raw` 可继续由上游原始分数回填，作为输出留痕，不再作为 RL runtime 输入。
      - `same_window_evidence_preparation` 固定用途：
        - 只回答“对应路径继续推进前还缺哪些同窗口系统级证据”
        - 不新建第二套审批卡
        - 不替代 `rl_step_c_<field>_system_review`
      - `same_window_evidence_preparation.system_gate_snapshot` 允许补充“当前为什么没放行”的最小阻断细节，但必须继续复用现有正式 SSOT：
        - 允许透传 `rl_closure_current_evidence`
        - 允许透传 `rl_closure_must_hold_before_reward_project`
        - 允许透传 `profitability_gate_reason / profitability_gate_core_horizons`
        - 允许透传 `posterior_reason / posterior_windows_used / posterior_traders_ready_count`
        - 禁止为这些说明字段再造第二套门禁或第二套收益口径
      - 人话：Step C 以后不能只存在“文档模板”；至少要有一张系统真的会生成、AI 和人都能读的复核卡，明确写出现在是零行为清理、人工评审，还是只读阻断。
      - 人话：除了分别看 3 张卡，还必须有一张“下一步先推哪个字段”的正式摘要，避免新人或新 AI 每次都自己猜顺序。
      - 当前局部 shadow 证据：`rl_serving_summary.step_c_shadow_summary`
      - 当前边界护栏证据：`rl_serving_summary.portfolio_context_guard`
      - 当前系统级证据：`runtime_data/trading_plan_offline_eval_last.json`、`runtime_data/promotion_evidence_last.json`、`runtime_data/profit_path_diagnostics_last.json`
    - 固定禁止：
      - 不得新建第二套 `offline_eval / promotion_evidence / profit_path_diagnostics`
      - 上一条不包括“局部 shadow 已证明 `difference_symbol_count>0` 且 `unexpected_difference_symbol_count=0` 后，按固定隔离目录重放 `candidate_lane` 的审批专用隔离证据”；该隔离证据只允许服务当前字段审批，不得覆盖正式 latest
      - 不得覆盖正式 `reports/trader_plans/*` 历史产物来补证据
      - 不得仅凭 `local_shadow_passed=true` 正式删除 RL 输入字段
    - 固定判断：
      - `apply_path=readonly_or_zero_behavior` 代表只读或零行为清理，验收只看正式行为骨架不变和回滚明确，不要求 Money Gate。
      - `apply_path=bounded_responsibility_transfer` 代表有界职责迁移，验收看职责归属、SSOT、允许变化范围、风险边界、回滚和系统证据不强烈反对。
      - `apply_path=capital_behavior_change` 代表真钱行为变化，必须看 Money Gate 软提醒、`offline_eval / promotion_evidence / profit_path_diagnostics`、底层安全门和发布级正式证据。
      - `path_blockers=[]` 代表当前路径没有直接阻断；若非空，先修阻断，不要再从旧四门字段猜原因。
    - 人话：
      - 局部 shadow 只能证明“这项输入能力可能已有替代解释或更窄供货方”；若要进入正式字段清理或行为变更，还必须证明“整套交易系统扣费后仍然更稳、更会赚钱，或者至少没有被这次推进带坏”。
      - Money Gate 是赚钱健康仪表盘，不是能力迁移否决票或发布法官；它可以提示降级发布、小仓位观察或人工复核，但不能把 `selection_scores_raw` 这类零行为字段清理重新打回零进展，也不能单独阻断真钱行为变更。

  - 阶段 7 RL 职责收口准入固定入口（2026-04-20，强约束）
    - 固定读板：
      - `runtime_data/review/fix_jiaqiang_stage1_rootcause_last.json::rl_closure_readiness`
      - `runtime_data/trading_plan_offline_eval_last.json`
      - `runtime_data/promotion_evidence_last.json`
      - `runtime_data/profit_path_diagnostics_last.json`
    - 固定允许：
      - 当 `rl_closure_readiness.status=not_ready` 或 `formal_mainline_change_allowed=false` 时，只允许保留只读 shadow、读板和候选讨论。
      - `rl_feedback_policy=readonly_shadow_only` 时，不得把阶段 7 解释成 RL 正式缩责已经完成。
    - 固定禁止：
      - 不得改默认 `reward / observation / serving`。
      - 不得直接删除 `effective_scores / ranked_symbols`；`selection_scores_raw` 只有在 `system_review_status=passed_zero_behavior / ready_for_formal_deletion=true / formal_behavior_apply_allowed=false` 同时成立时，才允许按零行为字段清理流程推进到 RL runtime 入参移除，且不得删除正式 signal 留痕、不得改 reward / observation / action space / RL serving 主线行为。
      - 不得新建第二套 `promotion_evidence / profit_path_diagnostics / RL 评分中心` 来绕过正式 latest。
    - 人话：
      - 阶段 7 的目标是判断“RL 主脑还能不能继续减负”，不是为了把 RL 强行削弱；只有上游选股、trader 差异、posterior / Team Gate / seat 约束和正式赚钱证据都站稳后，才允许讨论正式缩责。

  - 云端 AI 复盘链（`cloud_review`）强约束
    - `training_post_eval` 场景必须固定按以下顺序判断：
      - 先看 `stock_selection_quality / stock_selection_quality_weekly_rollup / stock_selection_quality_regime_slice`
      - 再看 `signal_homogeneity / rl_training_homogeneity`
      - 再看 `score_return_calibration / position_sizing_posterior`
      - 再看 `Team Gate / promotion_evidence / profit_path_diagnostics`
      - 最后才看 RL 局部动作与训练参数
    - 不得把 `training_post_eval` 重新退化成“只看 RL 训练报告”
    - 发给云端的综合信息必须继续优先复用：
      - `review_case_pack`
      - `review_memory`
      - `strategy_quality`
      - `stock_selection_quality*`
      - `promotion_evidence`
      - `profit_path_diagnostics`
    - 人话：云端 AI 要看的是“这条赚钱链为什么赚钱/不赚钱”，不是只看“RL 这轮练得漂不漂亮”。

  - 案卷 / 长期记忆 / 简报链强约束
    - `review_case_pack` 后续若为职责收口补字段，只允许在既有案卷链内新增稳定字段，不得另起第二案卷：
      - `governance_summary.responsibility_split_summary`
      - `governance_summary.cloud_review_focus_order`
      - `governance_summary.analysis_appendix_references[*].owner_layer`
      - `governance_summary.analysis_appendix_references[*].owner_module`
      - `governance_summary.analysis_appendix_references[*].rl_feedback_policy`
    - `review_memory.pattern_memory[*]` 后续允许新增：
      - `responsibility_layer`
      - `owner_module`
      - `evidence_mode`
    - `strategy_quality.top_issue_codes[*]` 后续允许新增：
      - `responsibility_layer`
      - `owner_module`
      - `evidence_mode`
    - `trading_plan_brief.active_experience_warnings[*]` 继续只做提醒，不得直接给出第二裁决。
    - 人话：以后“日积月累”不只记住“哪里老出错”，还要记住“是哪一层老出错”。

  - 统一读板 / 新窗口 AI 入口强约束
    - `evaluation_asset_manifest / context_hub_manifest / cognitive_asset_manifest` 在训练后问题卡里，必须允许从“先看 RL”收口到“先分层、后归因”的阅读顺序。
    - `profit_path_diagnostics` 当前正式仍保持原 5 类问题不变；现已在只读层落地以下稳定观察维度，后续扩展也只能沿这条线前进，不得重造第二套赚钱评估：
      - `upstream_selection_loss`
      - `posterior_sizing_loss`
      - `team_gate_loss`
      - `execution_constraint_loss`
      - `results.loss_layer_summary`
    - `held_action_score shadow` 若同步到 `profit_path_diagnostics`，只允许作为 `results.held_action_shadow_watch` 和 `execution_constraint_loss` 的补充证据；不得单独生成第六套损耗裁决
    - 人话：赚钱诊断以后要能看出“利润到底死在票池、可信度、团队调权，还是执行约束”。

  - 最小字段与消费者清单（当前实施前先按这个补）
    - `cloud_review` 链
      - 推荐新增字段：
        - `review_request.rootcause_order`
        - `review_request.responsibility_split_hint`
        - `formal_evidence_summary.stock_selection_quality`
        - `formal_evidence_summary.position_sizing_posterior`
        - `formal_evidence_summary.team_gate_context`
        - `formal_evidence_summary.profit_path`
        - `formal_evidence_summary.rl_closure_readiness`
      - 生成方：
        - `zservices/preflight/cloud_review_payload_service.py`
      - 消费方：
        - `zservices/review/cloud_review_reasoning_service.py`
        - 外部云端 AI / 桥接层
        - `training_post_eval` 场景读板
      - 边界：
        - 这些字段是项目解释层输入，不是 RL 训练标签
        - 不得直接回灌 RL
        - `rl_closure_readiness` 只回答“当前能不能继续动 RL 主脑”，不得包装成“已经证明 RL 更赚钱”
    - `review_case_pack / review_memory / strategy_quality / trading_plan_brief` 链
      - 推荐新增字段：
        - `review_case_pack.governance_summary.responsibility_split_summary`
        - `review_case_pack.governance_summary.cloud_review_focus_order`
        - `review_case_pack.governance_summary.analysis_appendix_references[*].owner_layer`
        - `review_case_pack.governance_summary.analysis_appendix_references[*].owner_module`
        - `review_case_pack.governance_summary.analysis_appendix_references[*].rl_feedback_policy`
        - `review_memory.pattern_memory[*].responsibility_layer`
        - `review_memory.pattern_memory[*].owner_module`
        - `review_memory.pattern_memory[*].evidence_mode`
        - `strategy_quality.top_issue_codes[*].responsibility_layer`
        - `strategy_quality.top_issue_codes[*].owner_module`
        - `strategy_quality.top_issue_codes[*].evidence_mode`
        - `trading_plan_brief.active_experience_warnings[*].responsibility_layer`
      - 生成方：
        - `review_case_pack_service`
        - `review_memory_service`
        - `strategy_quality_service`
        - `trading_plan_briefing_service`
      - 消费方：
        - `cloud_review_payload_service`
        - Web 复盘 / 简报页面
        - 人工复盘 / 新窗口 AI
      - 边界：
        - 这些字段只用于复盘、提醒、解释，不得自动改正式交易或训练参数
    - `evaluation_asset_manifest / context_hub / cognitive_asset_manifest / profit_path_diagnostics` 链
      - 当前已落地的最小只读字段：
        - `evaluation_asset_manifest.question_cards[*].rootcause_layers`
        - `evaluation_asset_manifest.question_cards[*].recommended_read_order`
        - `profit_path_diagnostics.aggregate.upstream_selection_loss`
        - `profit_path_diagnostics.aggregate.posterior_sizing_loss`
        - `profit_path_diagnostics.aggregate.team_gate_loss`
        - `profit_path_diagnostics.aggregate.execution_constraint_loss`
        - `profit_path_diagnostics.results.loss_layer_summary`
      - 生成方：
        - `evaluation_asset_manifest_service`
        - `context_hub_manifest_service`
        - `cognitive_asset_manifest_service`
        - `profit_path_diagnostics_service`
      - 消费方：
        - Web `诊断` 页
        - 新窗口 AI
        - `cloud_review_payload_service`
      - 边界：
        - 这些字段属于只读读板资产，不得重算第二套正式收益事实
        - 若未来要给 RL 看，只能按“项目先用、RL 只读参考”的单独口径审批
    - 最小验证入口（实施时必须至少命中一条）
      - `cloud_review` 链：
        - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_cloud_review_payload.py"`
        - `tests/unit/zservices/test_scheduler_trader_plan_export_cloud_review.py`
        - `tests/unit/zui/test_cloud_review_settings_page.py`
      - `review_case_pack / review_memory / strategy_quality` 链：
        - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/cognitive_review_smoke.py"`
        - `tests/unit/test_trading_plan_page_cognitive_readout.py`
        - `tests/unit/test_system_overview_cognitive_readout.py`
        - `tests/unit/test_promotion_review_cognitive_readout.py`
      - `evaluation_asset_manifest / profit_path_diagnostics` 链：
        - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_evaluation_asset_manifest.py"`
        - `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/build_profit_path_diagnostics.py"`
        - `tests/unit/zui/test_icir_tools_and_quality_pages.py`
        - `tests/unit/zui/test_rl_training_data_service.py`
      - 人话：后续只要改这些链路，至少要用 1 条脚本或 1 组测试证明“字段没写歪、读板没变成第二套评估器”。

- 测试隔离（强约束）
  - 所有认知层新增测试/工具写盘，必须写入 `runtime_data/test/*`。
  - 禁止任何测试、smoke、临时脚本覆盖正式 `runtime_data/*_last.json`。
  - 小批量子集 pytest 验收，推荐统一入口：`docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' tests/unit/..."`
    - 若环境里装了 `make`，允许使用等价别名：`make unit-fast TESTS='tests/unit/...'`
    - 人话说明：这不是第二套测试框架，只是给“小改动快速验收”关闭覆盖率总账，避免被损坏/残留的 coverage sqlite 分片拖住。
    - 禁止误用：全量质量闸门、覆盖率基线、CI 总体验收仍使用默认 `pytest -q`
    - 自 `2026-04-19` 起，默认 `pytest -q` 若未显式设置 `COVERAGE_FILE`，会在 Python 启动层自动为每个 pytest 进程分配独立 coverage 基础文件：Docker 内默认落到 `/tmp/trad_coverage/.coverage.pytest.*`，宿主机 / 非 Docker 默认落到 `reports/coverage/.coverage.pytest.*`；人话：以后就算同时开两条 Docker pytest，也不会再因为共写一个 coverage sqlite 假失败。若 CI/人工明确设置了 `COVERAGE_FILE`，则显式值优先。
    - 页面认知层推荐样例：完整命令维护在 `README.md` 的 `2.0.1) 新人 / 新 AI 固定交接清单（5 分钟版）`，本文件只保留“小批量子集 pytest 必须写入 `runtime_data/test/*` 且不得覆盖正式 latest”的契约。
  - 推荐统一入口：`tools/diagnostics/cognitive_review_smoke.py`
    - 默认只读正式 SSOT，但输出根目录固定默认 `runtime_data/test`
    - 允许临时生成人类/AI 分析所需的 `review_case_pack / review_memory / strategy_quality / trading_plan_brief`
    - 不得被包装成第二套正式调度入口
  - 若只是想统一查看“正式赚钱结论 / 训练解释资产 / 长期记忆入口地图”，推荐统一入口：`tools/diagnostics/build_evaluation_asset_manifest.py`
    - 默认读取正式 `runtime_data/*`
    - 默认写入 `runtime_data/test/evaluation/evaluation_asset_manifest_last.json`
    - 只负责说明：
      - 正式赚钱结论看哪几份
      - 训练解释资产看哪几份
      - 长期记忆看哪几份
      - 每个问题卡片应按什么顺序阅读，以及为什么先看这层再看下一层
    - 不重算任何指标，不新增第二套评估事实
  - 若只是想先判断“当前赚钱证据链是不是同一批窗口”，推荐统一入口：`tools/diagnostics/build_evidence_chain_freshness.py`
    - 默认读取正式 `runtime_data/*` 与 `reports/trader_plans/*`
    - 默认写入 `runtime_data/test/evaluation/evidence_chain_freshness_last.json`
    - 固定回答：
      - 最新交易计划窗口是哪一天；
      - `trading_plan_offline_eval / promotion_evidence / profit_path_diagnostics / trading_plan_brief / review_case_pack / team_seat_budget` 分别对应哪一天；
      - 最新 `stock_selector_registry` 版本是否已经进入最新交易计划与最新 `stock_selection_history`；
      - 哪些资产是“新生成时间 + 旧 window_end”；
      - 下一步应先刷新哪一环。
    - 强约束：
      - 只做新鲜度读板，不重算 `offline_eval / promotion_evidence / profit_path_diagnostics`
      - 不覆盖任何正式 `runtime_data/*_last.json`
      - 不改变订单、仓位、Team Gate 权重、RL reward、RL observation、训练 label 或正式 selector registry
      - 若 `offline_eval_last.window_end` 落后于最新 `reports/trader_plans/<date>`，必须标记 `trading_plan_offline_eval_stale_vs_latest_plan`，并禁止据此宣称 post-adopt selector 已经改善或未改善真钱主链
      - 若最新交易计划或最新 `stock_selection_history` 的 `stock_selector_version_id` 落后于 `runtime_data/stock_selector_registry__global.json::current.version_id`，必须标记 `stale_vs_registry`，并禁止据此宣称最新 targeted adopt 已经改善或未改善真钱主链
  - 若只是想统一查看“谁在赚钱、谁在吃利润、team 是否真的增益、仓位/执行哪层在稀释 trader 意图”，推荐统一入口：`tools/diagnostics/build_profit_path_diagnostics.py`
    - 默认读取正式 `runtime_data/*` 与 `reports/trader_plans/*`
    - 默认写入 `runtime_data/profit_path_diagnostics_last.json`
    - 场景 latest 固定写入：
      - `runtime_data/profit_path_diagnostics_scene_last/official_offline_eval_latest.json`
      - `runtime_data/profit_path_diagnostics_scene_last/production_aligned_replay.json`
      - `runtime_data/profit_path_diagnostics_scene_last/team_gate_long_window_compare.json`
    - 固定回答 5 类只读问题：
      - `team_value_add`：`default/team` 相对 `best_single_trader / equal_weight / equal_weight_committee(研究占位)` 的赚钱差异；`best_single_trader` 只作事后诊断参照，不得作为“团队每个窗口必须超过事后最强单 trader”的硬门槛，也不得设计成“团队每个窗口必须超过事后最强单 trader”的硬门槛。`official_offline_eval_latest` 场景下，若只看到 `team_minus_best_single_total_return<0`，只能读作 `opportunity_cost_watch`（机会成本观察，人话：提示可能错过当期强势 trader，但不判 Team Gate 失败）；只有长期弱于 baseline / equal_weight，且没有更低回撤、更低换手、更稳收益等风险补偿时，才允许单独立项 Team Gate 钱效修复。
      - `trader_style_authenticity`：4 个 trader 是否真的跑出行为差异
      - `buy_path_dilution`：`local_intended_target_position_before_position_sizing -> final_target_position -> desired_delta_position -> scheduled_target_today`
      - `buy_path_compression_trace`（只读工具，2026-05-22 起）：允许 `tools/diagnostics/build_buy_path_compression_trace.py` 读取指定 `reports/trader_plans/<date>/trading_plan_default.json`，按单票输出 `local_intended_target_position_before_position_sizing / policy_original_target_position / final_target_position / desired_delta_position / scheduled_target_today / orders_preview`，并把结果写入 `runtime_data/test/review/buy_path_compression_trace_last.json`。它只回答“这只票在哪一层被压缩或没落成买单”，不得写正式 latest/history/manifest，不得改订单、仓位、Team Gate、PositionSizing、RebalanceScheduler 或 ExitPolicy。
      - `seat_capacity_pressure`：seat 是否被旧持仓与拥挤约束挤占
      - `behavior_quality_watch`：当前只是只读提醒，不得反向改正式 gate
    - 强约束：
      - 兼容 latest `runtime_data/profit_path_diagnostics_last.json` 只作为旧入口保留；正式 UI / 工具优先按场景 latest 读取
      - 当 `scene_type=production_aligned_replay` 时，必须优先读取 replay 结果中的 `effective_plan_root/<window_end>/trading_plan_default.json` 与对应 per-trader plans；不得静默退回 `reports/trader_plans/<window_end>/*`
      - `production_aligned_replay` 默认 `alignment_mode=historical-baseline`；只有显式请求 `alignment_mode=formal-current` 时，才允许用它来表达“按当前正式主链重放”。因此 `historical_artifacts_only` 默认可以直接读取历史真实计划证据，但若显式切到 `formal-current`，必须改走 `rebuild_missing_artifacts` 或 `rebuild_all_with_current_incumbents`，不得继续冒充 current-formal 对齐重放。
      - 当 `replay_mode=rebuild_all_with_current_incumbents` 时，计划重建必须优先复用同日历史账户快照：`runtime_data/accounting/account_snapshot_history/<date>_account_snapshot.json` 与 `runtime_data/accounting/seat_ledger_history/<date>_seat_ledger.json`；不得以 `account_config=None` 生成“空资金/空仓位”语义的伪回放。
      - `equal_weight_committee` 若没有研究对照器，只能显式写 `missing_research_comparator`
      - 若没有真实执行事实，`execution_gap` 只能显式写 `missing_execution_fact`
      - 不得新造近义字段替代 `local_intended_target_position_before_position_sizing / final_target_position / desired_delta_position / scheduled_target_today`
      - 不重算正式收益事实，不自动放行、不自动拦截
  - 若只是想给新人 / 新 AI 一份固定资产目录索引，推荐统一入口：`tools/diagnostics/build_cognitive_asset_manifest.py`
    - 默认读取正式 `runtime_data/*`
    - 默认写入 `runtime_data/test/review/cognitive_asset_manifest_last.json`
    - 只负责说明“哪些正式财富存在、该按什么顺序读取、当前缺哪份资产”
    - 该文件不是正式交易事实，不得冒充正式财富
  - 若只是准备云端 AI / 新窗口分析输入，推荐统一入口：`tools/diagnostics/build_cloud_review_payload.py`
    - 默认读取正式 `runtime_data/*`
    - 默认写入 `runtime_data/test/review/cloud_review_payload_last.json`
    - 默认复用 `config/prompts/cloud_review_reasoning_v1.json` 生成提示词契约
    - 不触网、不依赖 API key、不改变任何正式业务语义
  - 若要启用正式自动云端只读归因（阶段归档见 `docs/architecture/RL_DIAGNOSTICS_AND_TRADER_ARCHIVE.md`）
    - 正式结果固定入口：
      - `runtime_data/review/cloud_review_last.json`
      - `runtime_data/review/cloud_review_history/*.json`
    - 自动发送配置固定入口：
      - `runtime_data/system/cloud_review_provider_config.json`
    - 最小配置字段：
      - `active_profile`
      - `auto_send_enabled`
      - `history_keep_limit`
      - `profiles.<profile_id>.provider_kind`
      - `profiles.<profile_id>.base_url`
      - `profiles.<profile_id>.api_key_env`
      - `profiles.<profile_id>.model`
      - `profiles.<profile_id>.timeout_seconds`
    - 当前正式约束：
      - 允许多个 provider profile 共存，但正式自动发送只认 `active_profile`
      - 当前第一实现口径：`openai_responses`
      - 云端失败只写状态，不阻断 `review_case_pack / review_memory / strategy_quality`
      - history 默认保留最近 `100` 份
  - 云端桥接层最小契约（强约束）
    - 项目内固定输入：`runtime_data/test/review/cloud_review_payload_last.json`
    - 项目内固定输出验收入口：`tools/diagnostics/materialize_cloud_review_result.py`
    - 桥接层实现不限定 API / CLI
      - 允许未来接正式 HTTP API
      - 也允许未来接 `codex exec` / `claude -p` 这类非交互 CLI
    - 但项目正式契约不依赖人工登录终端
      - 人话：正式主链只认“给定 payload，桥接层返回结构化 JSON”，不把管理员怎么登录、CLI 怎么续期写进 scheduler 主链
    - 推荐边界：
      - 桥接层放项目外部系统或独立 worker
      - 本项目继续只负责事实打包、结果校验、安全落盘
      - 审计 / 费用控制继续由外部系统负责，不作为当前项目内前置
    - 正式验收标准：
      - 无人工交互
      - 输出可被 `materialize_cloud_review_result.py` 验收通过
      - 失败不污染正式 `runtime_data/*`
      - 任何返回都不得自动改正式交易计划 / 晋级 / 参数
      - Stage 3 默认不启动；只有主链稳定且用户再次明确确认，才允许从本地壳层推进到真正触网

  - Stage 3 云端只读归因最小契约（先 contract-first）
  - 最小字段：
    - `primary_cause`
    - `attribution_breakdown`
    - `guard_grade`
    - `read_only`
  - 约束：
    - `attribution_breakdown` 各项权重和必须为 `1.0`
    - `read_only=true`
    - 只能引用本地 `review_case_pack` 及其上游 SSOT，禁止直接写回配置/计划/晋级结果
  - 本地验收入口（推荐）
    - `tools/diagnostics/materialize_cloud_review_result.py`
    - 默认只写 `runtime_data/test/review/cloud_review_last.json`
    - 当前职责仅是“结果验收与安全落盘”，不是触网客户端
  - 当前边界：
    - 只读建议
    - 云端或 LLM 不可用时不影响主链
    - 不得长成第二套 SSOT（单一事实源，人话：第二套正式事实链）
  - 正式自动云端归因补充边界（阶段归档见 `docs/architecture/RL_DIAGNOSTICS_AND_TRADER_ARCHIVE.md`）
    - 允许 scheduler 在认知层产物就绪后自动调用云端 provider
    - 但调用结果只能写入：
      - `cloud_review_last.json`
      - `cloud_review_history/*.json`
      - `cloud_review_scene_last/<scene>.json`
      - `cloud_review_scene_history/<scene>/*.json`
      - 可选状态文件 `cloud_review_delivery_last.json`
    - 历史口径（兼容 + 易读）
      - `cloud_review_history/*.json`：统一总历史，兼容旧入口
      - `cloud_review_scene_history/<scene>/*.json`：按场景拆分后的历史，方便未来 AI 只回看某个场景的演化轨迹
    - 当前支持的归因场景：
      - `governance_case`
      - `live_plan_case`
      - `training_post_eval`
      - `paper_trading_window`
      - `live_trading_window`
    - 当前正式自动链默认场景：
      - `governance_case`
    - 禁止自动写回：
      - `review_case_pack`
      - `review_memory`
      - `strategy_quality`
      - 任意正式交易/训练/晋级 SSOT

- 长期记忆 / 历史回放加速（规划契约，强约束）
  - 目标：
    - 让复盘结果可以日积月累形成经验，但不得让“历史回放经验”直接越权改变正式交易行为
  - 最小分层：
    - `case memory`：单次 lesson 记录
    - `pattern memory`：多次重复后形成的长期模式
    - `strategy quality`：滚动窗口错误分布与主因趋势统计
  - 当前实施边界：
    - 当前已落地的轻量长期记忆：`review_memory / strategy_quality`
    - 更重的 `pattern memory / 自动经验写回 / 自动改参` 当前不进实施
    - 当前正式允许的经验落地位置，只允许进入 `experience_warnings` 提醒
    - `P4` 的正式定位是决策支持，不是自动调参
  - 来源 lane（字段语义一旦发布不得改写）：
    - `real`
    - `paper`
    - `backfill`
    - `replay`
  - 经验来源场景（推荐稳定集合；用于解释“经验最先从哪里冒出来”）
    - `plan_generation`
    - `offline_eval`
    - `paper_feedback`
    - `review`
    - `rl_training`
    - `cloud_review`
    - `human_review`
  - 约束：
    - `paper/backfill/replay` 只允许用于“经验积累 / 研究对照 / 人工复核”
    - 不得因为 `paper/backfill/replay` 样本变多，就自动写回正式生产配置
    - 若某条经验未来要影响正式行为，必须经过人工 ack 或发布级收口
    - `review_case_pack` 是 `review_memory / strategy_quality` 的唯一上游输入；禁止 `real / paper / backfill / replay` 直接各自写 memory
    - `review_memory` 至少要能回答“哪些 lesson 在重复出现”；`strategy_quality` 至少要能回答“最近窗口最该优先修的错误类型”
    - 当前允许的 `P4-lite` 只读增强，只能扩展 `review_memory.pattern_memory[*]`，不得新增第二套 memory/promotion SSOT
    - 若要把 `held_action_score shadow` 同步进长期记忆，只允许先经 `review_case_pack.local_hypothesis_candidates` 提炼统一问题码，再由 `review_memory` 正常吸收；禁止 `review_memory` 直接读取 `runtime_data/tmp/held_action_score_report_last.json`
    - `review_memory.pattern_memory[*]` 当前正式允许新增字段：
      - `first_hit_date`
      - `real_hit_count`
      - `paper_hit_count`
      - `research_hit_count`
      - `evidence_strength`
      - `promotion_status`
      - `responsibility_layer`
      - `owner_module`
      - `evidence_mode`
    - `evidence_strength` 合法值固定为：`research_only | paper_supported | real_supported`
    - `promotion_status` 合法值固定为：`candidate | paper_validated | real_validated | promoted_warning`
    - `promotion_status` 只允许进入提醒与分析，不得自动写回正式 `trading_plan` / 参数 / trader 配置
    - `source_lane` 与 `experience_origin` 不得混成一个字段；前者表示证据强弱，后者表示经验产生场景
    - RL 训练、云端归因、人工复核可以贡献研究线索，但若没有统一案卷或明确上游事实，不得直接写入正式 `review_memory / strategy_quality`
    - 正式长期记忆主链固定为：`facts -> review_case_pack -> review_memory / strategy_quality`
    - 允许存在 `paper_trading_last.json`、`paper_trading_feedback_last.json` 等上游事实文件，但它们默认是上游证据，不是平行长期记忆出口
    - 任一长期记忆条目若缺少时间窗口、来源 lane、上游事实路径三者之一，视为数据不完整，不得冒充正式经验结论
  - UI / AI 消费边界：
    - 可以展示在简报/复盘/监控页
    - 可以作为 AI 分析项目问题的输入
    - 不得直接成为 `trading_plan`、`offline_eval`、`promotion` 的自动 publish 输入
  - UI 最小可见要求：
    - 若展示记忆/经验，必须显式展示 `source_lane`
    - 最小值集合：`real | paper | backfill | replay`
    - 仅来自 `backfill/replay` 的经验，UI 必须标记为“研究候选”，禁止伪装成正式真实经验
  - AI 最小使用要求：
    - 默认证据优先级：`real > paper > backfill/replay`
    - 若某条经验只在 `backfill/replay` 成立，AI 只能建议“继续 paper/真实验证”，不得直接建议发布级上线
    - 若某条经验能明确定位到 `监督学习 / Bayes-Kelly / Team Gate / RL / 执行约束` 某一层，必须优先按该层汇报，不得偷懒统一写成“RL 问题”
    - 云端 AI 若做只读复盘分析，最小输入建议固定为：
      - `review_case_pack_last.json`
      - `review_memory_last.json`
      - `strategy_quality_last.json`
    - 若要补“次日如何行动/今天像哪种盘面”的上下文，可追加：
      - `trading_plan_brief_last.json`
      - `market_env_regime_similarity_last.json`
    - 上述输入只允许生成建议、归因、候选改进方向；不得直接自动落回正式交易/晋级/参数
    - 若需要统一输入载荷，允许使用 `runtime_data/test/review/cloud_review_payload_last.json` 作为提交前打包结果；该文件当前定位是临时打包产物，不是正式 scheduler SSOT
    - 当前项目内不强制内建云端审计/费用控制；若未来真实调用链路需要这两层，允许由项目外部系统负责

- 新人 / 新 AI 固定交接清单（强推荐）
  - 固定先读：
    - `README.md`
    - `docs/architecture/PROJECT_CONTRACTS.md`
    - `docs/architecture/COGNITIVE_LAYER_ENTRY_ARCHIVE.md`（认知层极短归档入口）
  - 先看 4 份事实：
    - `runtime_data/review/review_case_pack_last.json`
    - `runtime_data/review/review_memory_last.json`
    - `runtime_data/review/strategy_quality_last.json`
    - `runtime_data/review/cloud_review_last.json`
  - 固定理解顺序：
    - 先由本地正式事实回答“发生了什么、重复错在哪、最该修什么”
    - 再由 `cloud_review_last.json` 补“云端只读归因怎么看”
  - 若只是验证三张页面认知层显示是否仍符合当前契约：
    - 完整命令维护在 `README.md` 的 `2.0.1) 新人 / 新 AI 固定交接清单（5 分钟版）`。
    - 适用范围：`trading_plan_page`、`system_overview_page`、`promotion_review_page`
    - 说明：这是小改动快速验收入口；全量质量闸门仍使用默认 `pytest -q`
  - 若云端结论与本地正式事实冲突：
    - 以本地正式事实为准

2.1 账户资金 SSOT（PaperTrading 模拟盘，强约束）

目标：让“次日计划的金额/仓位”与“纸面交易回放的资金/持仓”统一使用同一套可回放 SSOT，避免 UI 默认值（例如 100000）造成误判。

- 事实来源（SSOT）
  - PaperTrading 回放报告（由调度器生成，facts-only，本地数据）：`runtime_data/paper_trading_last.json`（+ history）
  - PaperTrading 自反馈摘要（供治理链路消费，facts-only，小型 SSOT）：`runtime_data/paper_trading_feedback_last.json`
    - 门禁配置（paper-only；缺失是否阻断、覆盖/天数阈值）：`config/system/paper_feedback_gate_config.json`
      - `enforce_missing_feedback`: true 时“缺失即暂停晋升/进化”（仅 paper-only；不影响建议生成主链路）
    - 样本进度说明字段（只读，不改变交易行为）：`summary.min_portfolio_days / portfolio_days_remaining / portfolio_days_ready / blocker_source`，用于解释 `paper_trading_feedback_insufficient_days` 是“还差多少模拟交易天数”以及是否由 `account_epoch.reset_at` 触发的新纪元窗口造成。
  - 账户快照（供计划链路消费，facts-only）：`runtime_data/accounting/account_snapshot_last.json`（+ history）
    - 当快照主体来源是 `paper_trading_last.json` 时，兼容期允许从 `account_events.jsonl` 补挂 `positions[*].seat_holdings` 这类席位归属事实；禁止改写 paper 的现金/总资产估值口径
  - Phase A 席位账本（facts-only，席位制旁路 SSOT）：`runtime_data/accounting/seat_ledger_last.json`（+ history）
    - 最小结构：`seats.{seat_id}.cash / reserved_cash / deployable_cash / positions` 与 `symbol_ownership.{symbol}.{seat_id}`
    - 兼容期口径：总账户 `account_config.positions` 仍保留；seat ledger 先作为责任归属与 T+1 可卖数量的旁路事实输入
  - Phase B v1 总账户聚合暴露快照（facts-only，强约束）：`runtime_data/team_account_exposure_last.json`（+ history）
    - 最小结构：`exposure_version / inputs / same_symbol / industry_exposure / theme_exposure / summary`
    - 目标：先把“同票/行业/主题是否拥挤”变成可回放事实，再供团队席位预算器解释为什么限仓/冻结
    - 强约束：允许读取本地 `stock_basic` / `ths_member` SSOT 做 facts-only 聚合；不得直接改写 canonical `signals/orders`
  - Phase B v1 团队席位预算快照（facts-only，强约束）：`runtime_data/team_seat_budget_last.json`（+ history）
    - 最小结构：`budget_version / mode / apply_mode_requested / apply_mode_effective / inputs / global_budget / performance_evidence / seats.{seat_id}`
    - `performance_evidence` 语义：只读吸收 `runtime_data/trading_plan_offline_eval_last.json` 的 `5/20/60/120` 交易日表现摘要，供团队席位管理器读板/回放解释；不得直接改写 canonical `signals/orders`
    - `seats.{seat_id}` 最小建议包含：`status / nav_target_ratio / max_gross_exposure / max_new_risk_this_cycle / constraints_applied`
    - `max_new_risk_this_cycle` 当前只保证是治理读板字段（可为比例/预算提示），不保证直接等于现金金额；若消费者需要“今天还能买多少钱”，必须优先读取 `deployable_cash_limit_value` 或后续下游已换算好的 `approved_buying_power`
    - Phase B v1 口径写死：只允许 `equal_weight + hard_limits` 的 preview/facts-only 预算快照；不得直接改写 canonical `orders/signals`
  - 再入场治理（正式执行口径，强约束）
    - 当 `risk_hard_limits.status=risk_capped` 且 `risk_reentry_governance.stage=l1` 时，正式消费者读取的 `effective_position_limit` 必须解释为“单票最多可用总资产 5%，且不得高于 base effective_position_limit”。
    - 人话：微仓试探要足够小，避免一下子回到大仓；但也不能小到连 1 手都永远买不进，导致系统明明想买却长期出不了单。
  - 账户事件（仅用于“出入金/成交回执”）：`runtime_data/accounting/account_events.jsonl`
    - `fill` 事件兼容期允许附带 `owner_trader / seat_id / policy_scope / override_reason`；若缺失则统一归入 `legacy_unassigned`，禁止 snapshot/accounting 层二次猜 owner
    - 当来源是 `paper_trading_last.json` 的纸面交易回放成交时：只允许把 `trade_history` 的事实成交回写为 `fill` 事件，禁止把候选信号/目标仓位直接写成成交
    - 官方纸面账本只允许由 `reports/trader_plans/<date>/trading_plan_default.json` 这条 `default/team` 正式计划驱动；`per-trader` 计划、`production_aligned_replay`、`team_gate_long_window_compare`、其他 compare/实验目录默认只能生成证据，不得写入官方 `account_events.jsonl`
    - 纸面回放 `fill` 必须带明确来源身份：至少包含 `source_scope / source_plan_root / source_plan_identity / source_epoch_id`（人话：这笔纸面成交到底是哪个正式计划、哪次账户 epoch 写进去的身份证）
    - 纸面回放 `fill.event_id` 必须在同一 `source_scope + source_plan_identity + epoch_id + trader_type + trade_signature` 下稳定可复现，用于防止重复回放时重复入账；重复检测只允许按 `event_id` 去重，禁止按 snapshot 结果反推删除历史事件
  - 初始化/重置标记（清零持仓、重置初始资金）：`runtime_data/accounting/account_epoch.json`

- 时间对齐（防穿越，强约束）
  - 回放执行：T+1 open 成交；估值：当日 close（见 `RealDailyBacktestEngine`）
  - 计划生成（as_of_date=D）使用的资金/持仓快照：以 D 日收盘后的模拟盘状态为准（不会偷看 D+1 数据）

- 重置/出入金语义（强约束）
  - 重置（epoch）：以 `account_epoch.reset_at` 为新起点，忽略该日期之前的回放历史与出入金事件；持仓清零；现金=initial_capital
  - 重置冷启动席位预算：reset seed 账户快照在空仓现金场景必须按正式 4 个 Trader（`stable/trend/opportunistic/explorer`）和当前 `trading_plan_generation` 总暴露/单票/订单上限配置，写出 `seat_cash_by_id / seat_deployable_cash_by_id`，由 `seat_ledger_last.json` 自然形成 named seats；未分配现金保留在 `legacy_unassigned` 作为 reserve。人话：重置后可以没有持仓归属，但不能让正式计划靠计划层/订单层 fallback 猜每个席位今天能用多少钱。
  - 出入金事件：仅允许 `deposit/withdraw`（不允许通过 UI 手填仓位/总资产）；事件按日期生效并被回放/快照纳入

- 调度器行为（强约束）
  - `TRADER_PLAN_EXPORT` 在生成计划前必须确保 `account_config` 可用（默认优先使用 PaperTrading 派生快照）；缺失时 fail-fast，禁止静默回退为默认资金值。
  - scheduler 启动补洞必须尊重 `account_epoch.reset_at`：若近期缺口日期早于 reset_at，只能跳过并记录为旧纪元缺口，禁止尝试补旧纪元正式计划。
  - `TRADING_ACCOUNT_RESET` 是高危维护任务，只允许由 scheduler 消费 `trading_account_reset` request 执行；最小流程必须包含归档正式账户/正式计划核心资产、清理账户核心污染、写新 epoch、播种空仓账户、首批正式计划导出就绪检查、post-check 回写任务 metadata。首批正式计划只能在 `runtime_data/stock_selection_history/{day}_stock_selection_by_trader.json` 已覆盖 `account_epoch.reset_at` 当日或之后时，显式带 reset seed `account_config` 走 `TRADER_PLAN_EXPORT`；若最新真实选股快照早于 `reset_at`，reset 任务应成功完成账户播种并写入 `waiting_for_stock_selection_snapshot`，禁止用旧快照伪装 reset 当日计划，也禁止因预期内的数据未就绪把账户重置整体判失败。`review/context_hub/trading_plan_offline_eval_history` 等非账户核心证据必须走独立清理动作，不再绑在正式账户 reset 里。人话：UI 可以发起重置，但真正动账本只能由 scheduler 正式链做；辅助证据要不要下线，单独处理；当天收盘数据没出来前，宁可明确等待，也不能生成假“今天计划”。
  - reset seed `paper_trading_last` 只允许作为 `account_epoch.reset_at` 当日的空仓初始账户事实；新产物必须写 `purpose=formal_account_epoch_initial_state`、`account_source=account_epoch_initial_state`，不得再写 `paper_window_too_short_after_epoch_reset` / `account_seed_source` 这类降级口径。reset 后续日期若真实 paper replay 仍未接上，`AccountSnapshotService` 必须输出 `account_epoch_cold_start_seed_expired` / `no_data`，让 `TRADER_PLAN_EXPORT` 因 `account_config_missing` 显式失败。禁止把初始资金 seed 无限期当成正式账户状态。
  - 交易可执行性快照门禁（强约束，赚钱语义优先）
    - 目的：避免在“停牌/涨跌停证据缺失”时生成次日计划（否则会把不可成交机会当成可成交，污染离线评估与策略选择）。
    - required_keys SSOT：`config/config.json::trading_plan_generation.trade_executability_snapshot_gate.required_keys`
      - 默认：`["stk_limit_snapshot", "suspend_snapshot"]`
      - 校验：所有 key 必须来自 `zservices/preflight/raw_snapshot_coverage_audit_service.DATASETS_DEFAULT`（未知 key 必须 fail-fast）。
    - 硬阻断口径：只允许使用 `raw_snapshot_coverage_audit.summary.missing_required_latest_expected_total` / `datasets_missing_latest_expected` 判断当前 `as_of_date` 是否缺少可交易性快照；历史窗口总缺口 `missing_required_total` 只能作为治理/回补证据，不得直接阻断当日计划。
    - 近端观察口径：`missing_required_tail5_total` / `datasets_missing_tail5` 只用于提示最近 5 个开市日是否有尾端缺口；除非最新应开市日也缺失，否则不得把旧尾端缺口升级为当日硬阻断。


2.2 仲裁权重 SSOT（离线评估驱动 + carry-forward，强约束）

- 目标（赚钱语义优先）
  - default/team 计划的 trader 权重必须“证据驱动、可回放、可回退”，禁止把未经验证的映射表静默注入生产语义。

- 核心 SSOT
  - offline-eval（证据输入）：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
  - 仲裁权重（输出，供计划生成读取）：`runtime_data/trading_plan_arbitration_weights_last.json`（+ history）
    - history：`runtime_data/trading_plan_arbitration_weights_history/*.json`
  - MarketEnv→Trader 权重校准策略（monitoring-only；可用于 shadow/apply 门控）：`runtime_data/market_env_trader_weight_policy_last.json`（+ history）

- Team gate diagnostics（facts-only，防脑裂）
  - `trading_plan_default.json.diagnostics.team_gate`
    - 语义：解释“今天为什么更听谁/听多少”（仅解释，不强制改变行为）
    - scope 约束：只影响 default/team 的融合；不改写 `trading_plan_{trader}.json`（每个 trader 的独立计划作为原始观点/证据保留）

- MarketEnv 权重策略模式（SSOT 配置；不允许 UI 临时发明）
  - SSOT：`config/config.json`
    - `trading_plan_generation.max_position_size`：单票仓位上限（默认 `0.1`）
    - `trading_plan_generation.target_gross_exposure`：目标总暴露（默认 `1.0`）
    - `trading_plan_generation.exposure_cap`：总暴露硬上限（默认 `0.9`）
    - `trading_plan_generation.max_orders_per_trader`：每个 trader 的基础订单数上限（默认 `3`）
    - `trading_plan_generation.max_orders_per_trader_cap`：动态订单数膨胀上限（默认 `15`）
    - `trading_plan_generation.max_candidate_eval_per_trader`：每个 trader 的候选评估上限（默认 `60`）
    - `trading_plan_generation.candidate_ohlcv_lookback_days`：本地 OHLCV 证据窗口（日历天，默认 `180`）
    - `trading_plan_generation.enable_offline_eval_weights`：是否启用 offline-eval 权重链（默认 `true`）
    - `trading_plan_generation.offline_eval_horizon`：offline-eval 主窗口（默认 `60` 交易日）
    - `trading_plan_generation.offline_eval_max_staleness_trading_days`：offline-eval 新鲜度门禁（默认 `10` 交易日）
    - `trading_plan_generation.offline_eval_carry_forward_max_staleness_trading_days`：旧权重最多允许沿用多久（默认 `30` 交易日）
    - `trading_plan_generation.market_env_weight_policy_mode`: `off|shadow|apply`
      - `off`：不读取、不应用（仅 offline-eval 权重）
      - `shadow`：读取并落盘诊断“将如何调整”（不改变权重）
      - `apply`：在样本量门禁 + multiplier clip 后应用（会改变 default/team 的融合权重）
    - `trading_plan_generation.market_env_weight_policy_min_samples`：环境桶样本量门禁（默认 5）
    - `trading_plan_generation.market_env_weight_policy_clip`：multiplier 上下界（默认 0.25 → [0.75,1.25]）
    - `trading_plan_generation.market_env_weight_policy_max_window_end_lag_days`：新鲜度门禁（默认 21 天；policy 太旧则禁止 apply/不提示 apply_candidate）
  - 默认策略（防遗忘但不改语义）
    - 当 SSOT 未配置时，系统默认 `shadow`（只产生证据，不改交易行为）
  - 本仓库当前配置（已决策，紧贴赚钱业务）
    - `config/config.json::trading_plan_generation.max_position_size = 0.1`
    - `config/config.json::trading_plan_generation.target_gross_exposure = 1.0`
    - `config/config.json::trading_plan_generation.exposure_cap = 0.9`
    - `config/config.json::trading_plan_generation.max_orders_per_trader = 3`
    - `config/config.json::trading_plan_generation.max_orders_per_trader_cap = 15`
    - `config/config.json::trading_plan_generation.max_candidate_eval_per_trader = 60`
    - `config/config.json::trading_plan_generation.candidate_ohlcv_lookback_days = 180`
    - `config/config.json::trading_plan_generation.market_env_weight_policy_mode = shadow`（当前只做 diagnostics/readback，不改变 default/team 融合权重；若未来恢复 `apply`，必须重新正式签出）
    - `config/config.json::trading_plan_generation.enable_local_market_data_preflight = true`（当前视为生产底线护栏；缺数据宁可 fail-fast，也不生成误导性计划）
    - `config/config.json::trading_plan_generation.enable_offline_eval_weights = true`
    - `config/config.json::trading_plan_generation.offline_eval_horizon = 60`
    - `config/config.json::trading_plan_generation.offline_eval_max_staleness_trading_days = 10`
    - `config/config.json::trading_plan_generation.offline_eval_carry_forward_max_staleness_trading_days = 30`
  - 固定语义（防止把代码配置误解成“人工开关”）
    - `off|shadow|apply` 这类模式轴允许继续存在，但主要用于离线回放/测试/证据对照；不应被理解成生产运行时让人手动切换的入口。
    - Web `trade_switches` 页面只做 SSOT 只读展示，不提供写配置/改模式入口；若未来某个模式已不再需要，应通过文档+代码发布级收口，而不是继续保留人工切换心智。

目标：在“团队最终计划（default/team plan）”的信号融合中，使用**可回放的证据**驱动权重，
同时避免因离线评估缺失/过旧导致的“每天权重口径漂移或回退为等权”。

- 事实来源（SSOT）
  - 离线评估证据（输入）：`runtime_data/trading_plan_offline_eval_last.json`（+ history）
  - 仲裁权重（输出，供计划生成读取）：`runtime_data/trading_plan_arbitration_weights_last.json`（+ history）
    - history：`runtime_data/trading_plan_arbitration_weights_history/*.json`

- 使用规则（强约束，赚钱语义优先）
  - 若离线评估证据满足新鲜度门槛（默认：`<= 10` 交易日滞后）且质量门槛满足：从离线评估计算权重并写入 weights SSOT；
    - 质量门槛：evidence_quality / data_quality / plan_coverage；
    - 允许最多 `<= 1` 个 trader 质量不足不阻断更新（默认常见是 `explorer`），超过则视为质量不足。
  - 若离线评估缺失/过旧/质量不足：允许沿用上一期已生效权重（carry-forward），但必须满足“最大沿用期限”（默认：`<= 30` 交易日滞后）；
  - 若超过最大沿用期限或 staleness 无法判定：必须回退为等权，并在 diagnostics 中显式标记 `equal_weight_due_to_expired_weights` 或 `weights_staleness_unknown`（禁止静默）。


- 平滑与限幅（强约束，降低换手与成本）
  - EMA 平滑：`w = 0.2 * w_new + 0.8 * w_prev`（默认 alpha=0.2）
  - 单次更新限幅：每个 trader 权重变化绝对值 `<= 0.1`（默认 max_delta=0.1）
  - 平滑/限幅后必须归一化（sum=1.0），保证 deterministic。

- 影响范围（边界）
  - 仅影响“team plan 信号融合（arbitration_weights）”，不改变各 trader 自身计划的生成逻辑；
  - 任何权重生效/沿用/回退都必须写入计划 diagnostics（可读、可回放、可审计）。



3. 选股（CandidatePool）数据覆盖与降级规则（强约束）

目标：确保选股链路不会因“本地 SSOT 字段缺失”而产空，且禁止造假数据。

- 历史选股排序兼容参数（职责边界，强约束）
  - 历史协调组件只负责“单标的决策融合”（门控+专家→动作/置信度/收益/风险），不提供选股 API（避免脑裂）。
  - “从候选股票里选 TopK”的排序策略属于 `StockSelector`（选股层）的职责：
    - 历史键 `config/config.json -> stock_selector.moe_selection_score_strategy` 已退役删除；不得恢复为正式配置或 UI 展示开关。
    - 当前正式选股排序入口以 LGBM Ranker / selector registry 的有效配置为准；若未来需要新排序策略，必须先进入 selector registry 或对应模型/契约证据链，不得复用 MoE 历史键名。
    - 约束：排序策略仅影响“排序分数/TopK”，不得引入任何假数据字段；缺失数据必须丢弃/降级并在 diagnostics/facts-only 中显式暴露。

- 约束（必须）
  - StockSelector 的基本面筛选不得硬依赖“财报成长/健康”等字段，除非该口径已落盘为本地 SSOT 并可离线读取。
  - 当未注入 tushare_loader 且本地仅有 daily_basic 日频快照（trad_data/unified/raw/stock/fundamental/daily/*_fundamental.csv）时：
    - 允许启用 daily_basic-only 评分/评级（基于 pe/pb/ps/dv_ttm/市值 等子集）；
    - 允许复用本地行情 date snapshot 派生特征（avg_amount_60d/return_20d/volatility_20d/close_latest）；
    - 禁止生成随机/假字段作为兜底；
    - 必须在 diagnostics 中显式标记 fundamental_data_mode（例如 daily_basic/comprehensive）。
    - `strategies/moe/*` 旧训练残留已退出当前正式运行依赖；`strategies/stock_selector_moe.py` 与 `strategies/stock_selector_moe_modules/` 历史命名兼容层已退役删除，正式选股 canonical 入口为 `strategies/stock_selector.py` 与 `strategies/stock_selector_modules/`；历史路径只按背景理解，不得反向恢复为正式主链依赖，详细退役边界见本文件 RL 训练闭环与 `docs/architecture/MODEL_VERSION_REGISTRY.md`。
  - `StockSelector` 的 explorer 传统选股 lane 当前契约：
    - 必须服务 `explorer=structural_repair_v1` 语义，候选池/最终池配额以正式运行配置为准；
    - 截至 `2026-05-19`，正式 daily workflow 与 startup gap repair 已收口为 `50/20`，且 explorer 单独配置 `candidate_generation_buffer_multiplier=2.5`，避免被通用 guardrail 自动抬回 `60`；
    - 不得恢复旧 `200/20` 宽池口径冒充当前正式默认；
    - 允许使用“基本面先筛 + 轻量技术加减分”作为最小正式实现；
    - 轻量技术打分必须显式抑制“高位过热追涨”和“弱势继续下跌接飞刀”两类标的，避免 explorer 退化回宽撒网泛探索。
  - 基本面旧分析链路当前收口规则：
    - `DataUpdateTaskType.FUNDAMENTAL_ANALYSIS` 只允许作为历史 tombstone/noop 留痕，不得恢复为正式选股、RL 训练或交易计划前置主门。
    - `strategies/fundamental_analyzer.py` 不得再作为正式选股、RL 训练、交易计划生成或 scheduler 历史任务的运行依赖。
    - `ValuationDeviationDetector` 只消费调用方显式提供的 `valuation_data / fund_flow_data`，不得隐式初始化或要求 `FundamentalAnalyzer`。
    - `ai_role_registry` 不得注册 `FundamentalAnalyzer` 现役角色元数据；历史文档中的同名类只按背景理解。
    - 若未来确需恢复基本面分析主链，必须先更新 README / 契约文档，再补 Docker 验收；详细退役记录见 `docs/architecture/FUNDAMENTAL_BOUNDARY_ARCHIVE.md`。
  - 概念边界（必须，避免脑裂）：
    - `StockPoolManager` = Universe 垃圾股过滤（字段少、可本地稳定覆盖），其结果与诊断以 `runtime_data/stock_pool_last.json` 为准；
    - `StockSelector` = 在 Universe 内做候选评分/排序（可更丰富，但必须遵守本节的 SSOT 覆盖/降级规则）。

4. 交易日历(TradingCalendar) SSOT(强约束)

目标: 避免"交易日历窗口回退/多真值源"导致评估与计划链路脑裂。

- 唯一 SSOT: trad_data/unified/trading_calendar.csv
- 允许的 cache: trad_data/unified/calendar_cache/* (例如 trading_calendar.db)
  - cache 允许删除/重建; 不得被任何业务逻辑当作真值读取(真值永远以 CSV 为准)。
  - 若 cache 存在但为空/过期/与 CSV 不一致, 只能作为性能优化线索, 不得影响窗口切片结果。
- 覆盖要求: SSOT 必须覆盖"过去窗口 + 未来窗口(例如未来 2 个月)"; 覆盖不足时:
  - 非离线模式: 允许调用 tushare.trade_cal 补齐并覆盖写回 CSV (source=tushare.trade_cal)。
  - 离线模式: 必须 fail-fast 或返回空并由上游显式处理(不得静默回退为"工作日推断")。
- 生产服务不得再生成周一至周五工作日兜底结果；`TradingCalendarService` 覆盖缺失时只能返回空结果和明确错误，由上游 fail-fast 或标记不可发布。

5. 架构契约（Import Linter）

分层与训练域边界以 Import Linter 合约为准（配置位置：`pyproject.toml` 的 `[tool.importlinter]`）。


6. 依赖注入（DI）SSOT 与 share.di 退役完成（强约束）

目标：消除“多套 DI/注册机制并存”带来的真值不确定性与脑裂风险；保持可测试、可替换、可追踪。

- 主 DI（SSOT，强约束）
  - 主 DI = `zinfra.di.container.Container`（所有新能力优先注册/解析于 container）。

- 防脑裂硬门禁（强约束）
  - 禁止任何层 import `share.di`（见 `pyproject.toml`）。
  - 禁止 `strategies/*` 反向 import `zservices/*`（避免形成 `zservices -> strategies -> zservices` 环）。
    - 门禁：Import Linter 合约 `No Strategies Reverse Dependency`（见 `pyproject.toml`）。
  - 组合根（Composition Root）允许同时触达多层：`bootstrap_app_services.py`（在不破坏分层合约前提下，集中注册跨层能力）。

- 必须维持的核心契约（示例）
  - `Layered Architecture`：`zui -> zservices -> zcore -> zinfra` 的依赖方向不得反向；
  - `Training Layer Boundaries`：`strategies.ai_traders` 不得依赖 `zinfra/zcore/zservices/config/trad_data/news/zui`（训练域必须通过契约/类型层协作）。
- 失效策略（强约束）
  - 禁止静默降级：`lint-imports` 返回非 0 必须被健康检查或测试捕获（fail-fast）。


6. 配置治理（运行时 SSOT，强约束）

目标：把环境差异相关的关键配置（Mongo/Redis/路径）收敛为“单一事实源”，避免硬编码散落与静默回退。

- 允许的事实源（SSOT）
  - Mongo：`zinfra.config.mongo_settings`
  - Redis：`zinfra.config.redis_settings`
  - 路径（data_dir 等）：`zinfra.config.path_settings`
- 默认策略（强约束）
  - 默认行为必须保持不变（未提供 env 时按既定默认值运行）。
  - 仅当 env 显式提供且为空串时 fail-fast（禁止“空串当未设置”的静默降级）。
  - 生产链路如依赖缺失/导入失败必须被健康检查或测试捕获（fail-fast）。
 - 治理检测（强约束）
    - 必须检测 SSOT 漂移：除上述 SSOT 模块外，不得直接读取这些关键 env（`os.getenv` / `os.environ.get`）。
    - 必须有最小金丝雀：对“SSOT fail-fast”与关键指标计算做无外部依赖自检，捕获“算错但不崩/静默降级”。

7. 测试数据隔离（强约束）

- 测试/工具链路不得污染生产数据目录：当检测到测试环境（pytest/unittest/测试入口脚本）时，数据根必须写入 `test_unified/*`（例如 `/app/trad_data/test_unified/raw/...`），禁止写入 `/app/trad_data/unified/*`。
- 目的：避免“跑测/调试脚本”在宿主机挂载目录下生成或复活错误的 `trad_data/unified/unified/*` 目录结构。
- 运行期产物同样必须隔离：当检测到测试环境时，所有写入 `runtime_data/` 的逻辑必须写到 `runtime_data/test/*`，禁止覆盖 `runtime_data/*_last.json` 等生产快照文件（人话：跑测不允许把你平时看的“最新快照”悄悄改掉，避免你以为生产变差了其实是测试污染）。


8. 组合根（Composition Root）与跨层装配（强约束）

目标：在不破坏 Import Linter 分层合约的前提下，允许“跨层依赖”的唯一合法位置，用于
DI 注册/服务装配，避免把装配逻辑散落在 zinfra/zcore/zservices 等层内导致反向依赖。

- 唯一允许位置
  - 仓库根部组合根模块：`bootstrap_app_services.py`

  - 允许做的事（必须保持薄）
    - 仅做“注册/装配/委托”：
      - 向 `zinfra.di.container.Container` 注册当前正式主链仍需要的实现（例如 `market_env_judge`、`technical_indicators_service` 等）。
    - 允许 import `zservices` / `zcore` / `zinfra`，但只允许用于装配。

- 禁止做的事（硬约束）
  - 禁止在组合根里新增业务规则/策略逻辑/静默吞错；
  - 禁止在各层内部（尤其 zinfra）通过动态导入/字符串导入绕过 Import Linter，形成
    “门禁通过但代码仍可跨层”的暗门。

- 验收（必须）
  - `docker compose exec app sh -lc "cd /app && lint-imports --config pyproject.toml --debug"`


8.A 可插拔外挂能力发现契约（强约束）

目标：给 `Pandera / Optuna / QuantStats` 这类“可插拔、可关闭、默认不污染正式主链”的能力固定一个统一发现入口，防止新人或新 AI 再造第二套入口或误接正式链路。

- 当前允许的发现入口（强约束）
  - howto：`docs/howto/optional_capabilities_entrypoints.md`
  - 只读状态命令：`python tools/diagnostics/show_capability_status.py --json`
  - 只读状态产物：`runtime_data/tmp/capability_status_overview.json`
- 当前不允许的做法（强约束）
  - 不得先抽新的运行时 capability 平台
  - 不得把 discovery 文档或状态 JSON 误当正式 `latest/history/manifest`
  - 不得因为某能力出现在索引里，就把它误读成“已经正式接入完成”
- 当前边界（强约束）
  - `Pandera`：已接入，默认开启，但只负责 DataFrame 契约发现和统一报出
  - `Optuna`：当前只允许按 `research-only` 路线实施，默认关闭
  - `QuantStats`：当前只允许按 `只读增强报告` 路线实施，默认关闭
  - 旧 `--generate-strategy / --hpo-config` 入口应按“历史 HPO 审计对象”理解，不得当作当前正式 HPO 能力入口


9. 文件规模治理口径（强约束）

目标：用简单且有效的方式控制超大文件带来的长期维护成本。

- 口径
  - 超大文件：文件行数 > 800 行（必须纳入治理计划）

- 治理策略（最小集合）
  - 每批次只治理 TOP5（按行数降序）；
  - 仅允许同层内拆分（不跨层迁移），保持对外行为与契约不变；
  - 任何拆分必须附带最小回归验证（至少跑一次 lint-imports + 关键路径 pytest 子集）。


10. 选股官（监督学习 / 历史研究链）边界（强约束）

目标：让选股官逐步具备“可交易语义一致、可复现、可评估、可演进”的真实能力；同时严禁任何
“模拟/假数据/硬编码兜底”混入训练、评估与生产选股决策。

- 分层职责（强约束）
  - Layer-1（CandidateGeneration）：只负责 universe 尊重 + 低成本过滤/粗排序 + 按 trader_type
    分流；不得引入学习/模型推理。
  - Layer-2（StockSelection）：负责最终排序/选股决策；监督学习（SL）优先落在此层；历史研究链仅作为
    Layer-2 的可选实现细节（允许 shadow/灰度）。

- 选股配额契约（强约束，赚钱语义优先）
  - `top_k`（= `max_selections` / `max_selections_by_trader`）语义：目标上限/配额目标，不承诺“必须凑满”。
  - 当 `selection_count < top_k`（shortfall）时：允许继续产物链，但必须把原因与规模写入 SSOT（facts-only）以便回放/治理。
  - 候选上限契约：`max_candidates_by_trader` 不应明显小于 `top_k * buffer_multiplier`；若配置冲突，允许自动抬高候选上限（有 cap）并记录 `stock_selection_contract_checks` 证据。
  - SSOT 证据字段：`runtime_data/stock_selection_history/*_stock_selection_by_trader.json -> stock_selection_contract_checks`
  - 当前正式默认口径以运行配置/正式读板为准；`explorer` 已收口为“结构修复型探索 trader”，不得恢复旧超宽探索配额口径。

- 数据真实性红线（强约束）
  - 禁止：随机收益率/模拟基本面/默认值伪造特征（例如“缺数据就填 PE=15”）进入训练样本或生产选股。
  - 允许：`tests/` 中使用合成数据验证机制（不落盘、不进入训练/生产、不被 UI 展示）。
  - 缺数据策略：要么丢弃样本并计数，要么 fail-fast（明确错误），禁止静默降级为“看起来像真的”。

- 训练/落盘入口（强约束）
  - 选股训练相关的“定时训练入口”必须位于 `zservices/training/*`，并写入可回放事实（history/manifest）。
  - 调度器只允许调用 canonical 入口；不得从 UI/脚本层发明训练规则绕开契约。

11. TeamDecisionCoordinator (Phase B3, contract-first, strong constraint)

12. Evolution monitor（UI-only，non-blocking）

- 稳定口径：Evolution monitor 只提供 Web/UI 可回放监控事实，不影响 trading-plan 生产链。
- 正式入口：`zservices/governance/evolution_monitor_service.py`，SSOT 为 `runtime_data/evolution_monitor_history.json`，UI 只能只读 SSOT，不得展示 demo data 或改写交易语义。

目标: 把 "trader -> arbitration/fusion -> risk/position -> gate -> persist" 固化为唯一的 canonical 生产入口, 并与 SSOT/evidence 绑定, 避免 UI/脚本/调度器各自拼装交易语义导致脑裂。

- canonical 入口(强约束)
  - `zservices/trading/trading_plan_generation_service.py` 是唯一 production 计划生成入口（主链消费者默认读取 `trading_plan_default.json` 这份正式入口文件）。
  - Phase B3 的实现允许拆分到同层内部模块, 但对外入口必须保持在上述 canonical 入口（避免调度器/UI/脚本各自拼装交易语义导致脑裂）。
  - UI 只能做: 触发 canonical 入口 + 展示落盘事实; 禁止 UI 直接调用 `strategies/*` 生成 signals/plan。
  - 当前实现可拆分到 `zservices/trading/trading_plan_generation_service_modules/` 等同层内部模块；对外 canonical 入口不得改变。

- 输入契约(最小稳定口径)
  - candidate SSOT: `runtime_data/stock_selection_history/*_stock_selection_by_trader.json`
  - weight evidence SSOT: `runtime_data/trading_plan_offline_eval_last.json`(+ history)
  - trader signals: 必须来自本地行情/本地特征(OHLCV 等)；允许以候选池/选股分数做“候选预筛”，但禁止把候选列表直接等权变订单
  - market env: `zservices/market_env/market_env_judge_service.py` 输出(缺失允许空态, 但必须写入 diagnostics, 不得造假数据兜底)
  - portfolio/account snapshot: 本地 SSOT(缺失时允许以 deterministic default 生成 evidence-only artifacts, 但不得静默扩大下单语义)

- 输出契约(最小稳定口径)
  - `trading_plan_baseline.json`: 前夜基础计划（业务基线）
  - `trading_plan_final.json`: 当日最终交易计划（业务主读口）
  - `trading_plan_default.json`: 正式入口文件；当天无修订时 `default = final = baseline`，当天有修订时 `default = final`
  - `trading_plan_{trader}.json`: per-trader artifacts/evidence
    - `signals[*]` 可选学习字段（当前正式主读口；未放行前不得直接改变生产交易语义）
      - `local_intended_target_position_before_position_sizing`（学习层在仓位器前的理想目标仓位）
      - `local_urgency_before_rebalance_scheduler`（学习层建议的今日推进速度）
      - `local_action_intent_before_h3_team_gate_orders`（H3/Team Gate 前的局部动作意图）
      - `training_run_id` / `training_manifest_path`（必须至少能回指一个训练 run 证据）
      - `training_evidence`（facts-only 摘要；字段语义一旦发布不得改写；只允许新增字段）
        - `manifest_found` / `manifest_status`
        - `quality_gate_passed` / `quality_gate_reasons` / `evidence_gate_passed`
        - `eval_episodes` / `episode_metrics_count`
        - `stage1_timesteps` / `stage2_timesteps`
        - `observation_preflight_status` / `observation_preflight_reason`
        - `latest_complete_trade_date` / `latest_date_based_complete_trade_date`
        - `observation_latest_complete_trade_date_resolution_status`
        - `observation_required_sources` / `observation_source_latest_dates`
        - `observation_cyq_missing_symbols_count` / `observation_cyq_missing_symbols_sample` / `observation_cyq_missing_columns_by_symbol`
        - `observation_cyq_suspend_exempt_symbol_count` / `observation_cyq_suspend_exempt_symbols_sample`
        - `observation_cyq_tradability_context_missing_symbols_sample`
        - `observation_sector_mapping_status` / `observation_sector_mapping_missing_sector_codes_sample`
        - `observation_auto_repair_required_open_day_eligible` / `observation_auto_repair_required_open_day_dataset_keys` / `observation_auto_repair_required_open_day_source_names`
        - `observation_auto_repair_cyq_history_bootstrap_eligible` / `observation_auto_repair_cyq_history_bootstrap_symbols_count` / `observation_auto_repair_cyq_history_bootstrap_symbols_sample`
        - `observation_auto_repair_manual_investigation_required` / `observation_auto_repair_manual_investigation_reasons`
        - `observation_required_open_day_repair_alignment_status` / `observation_required_open_day_repair_last_status` / `observation_required_open_day_repair_last_end_day`
        - `observation_required_open_day_repair_relevant_dataset_keys` / `observation_required_open_day_repair_relevant_attempted_dataset_keys` / `observation_required_open_day_repair_relevant_pending_dataset_keys`
        - `observation_schema_version` / `feature_set_id`
        - `bucket_experiment_label` / `seat_target_bucket_count_effective` / `seat_target_position_buckets_effective` / `bucket_contract_summary_line`
        - `action_space_family` / `action_space_version` / `action_space_projection_mode`
        - `enable_sector_features_effective` / `enable_cyq_features_effective`
        - `bucket_action_usage_found / bucket_configured_count / bucket_distinct_bucket_count / bucket_edge_rate / bucket_non_edge_rate / bucket_avg_target_bucket_id / bucket_avg_target_position_ratio / bucket_dominant_bucket / bucket_saturation_suspected / bucket_action_usage_summary_line`
        - `action_space_summary_found / action_space_summary_line`
        - `risk_response_observed / risk_response_summary_line`
        - `risk_stop_loss_seen_count / risk_stop_loss_de_risk_rate / risk_stop_loss_adding_risk_rate / risk_stop_loss_avg_de_risk_ratio`
        - `risk_take_profit_seen_count / risk_take_profit_de_risk_rate / risk_take_profit_adding_risk_rate / risk_take_profit_avg_de_risk_ratio`
        - `buy_execution_observed / buy_reallocation_observed / buy_fill_ratio_total_mean / buy_reallocation_fill_count_mean / buy_reallocated_value_total_mean / buy_execution_summary_line`
        - `sell_execution_observed / sell_trade_count_mean / sell_stop_loss_count_mean / sell_take_profit_count_mean / sell_rebalance_count_mean / sell_realized_pnl_ratio_mean / sell_execution_summary_line`
        - `ready_for_learned_fields` / `blocked_reasons`
        - symbol 级 shadow 证据（若训练侧已产出 `learning_fields_shadow.json`）：`shadow_artifact_found` / `shadow_symbol_found` / `shadow_action_name` / `shadow_observation_builder_id`
        - 其中 `bucket_experiment_label` 只作为人类读板标签，canonical 仍是 `seat_target_position_buckets_effective`；bucket 身份与诊断字段只用于回答“这轮跑的是哪套动作桶、当前动作桶是否可能过粗”，不得直接触发 trader 行为切换或动作空间自动升级。
        - 其中 `action_space_*` 只用于回答“这轮训练内部到底采用了哪类动作表达、如何投影回统一目标仓位主链”；它们不得变成第二套对外学习字段名，也不得直接触发 trader 行为切换或动作空间自动升级。
        - 其中 `risk_response_*` 只用于回答“风险来了时模型是否在主动降仓还是逆势加仓”，不得反过来直接改 trader 动作或执行层卖出决策。
        - 其中 `buy_execution_*` 只用于回答“买入请求整体满足率怎样、碎现金有没有继续回填到仍有原始缺口的票上”，不得反过来替 RL 选票或改目标仓位语义。
        - 其中 `sell_execution_*` 只用于回答“这轮卖出主要来自止损/止盈还是普通调仓，以及大致是在亏着卖还是赚着卖”，不得反过来直接改卖出决策或替 RL 做止盈止损判断。
      - 最小训练接入 hook（内部契约；用于 Phase 2.5 Train，避免脑裂）
        - trader 类的 `generate_learning_fields(...)` 仅服务训练/诊断/兼容测试链；正式 per-trader 交易计划主链不得通过旧 prediction adapter 回退到规则 `generate_signals(...)`
        - 4 个 trader 应统一暴露同名 hook；若当前 trader 尚未接真实训练侧 shadow，必须显式 fail-closed 返回空 dict，而不是另起一套私有入口
        - 该 hook 只允许补充：`local_intended_target_position_before_position_sizing`、`local_urgency_before_rebalance_scheduler`、`local_action_intent_before_h3_team_gate_orders`、`training_run_id`、`training_manifest_path`
        - fail-closed：hook 缺失、异常、或返回非法结构时，必须退化为“不提供学习字段”，不得改变原有 `action/position/confidence`
        - 若训练侧提供 shadow 学习建议文件，默认路径为 `runtime_data/training_runs/<run_id>/learning_fields_shadow.json`
          - 最小稳定字段：`schema_version`、`mode=shadow`、`trader_type`、`run_id`、`symbols.{symbol}.local_intended_target_position_before_position_sizing`、`symbols.{symbol}.local_urgency_before_rebalance_scheduler`、`symbols.{symbol}.local_action_intent_before_h3_team_gate_orders`
          - 当前 facts-only 口径（必须讲清，防误读）：该 artifact 目前是训练结束后对每个 symbol 只取一次 `latest snapshot`，并由 `seat_portfolio_v1` 的最新窗口生成；因此它适合验证“最新时点的目标仓位意图读取是否打通”，不等价于“已有仓位时完整卖出决策的逐步回放”。
          - 强约束：只有对应 run 的 `manifest.json` 已 `completed` 且 `quality_gate/evidence_gate` 均通过，hook 才允许读取；否则必须忽略该文件
          - 验收解释边界（必须统一口径）：若 `eval` 已观察到 sell execution、但 `shadow_action_name` 仍未出现 `sell`，当前最多只能说明“latest flat snapshot 未观察到卖出分布”；不得单独据此宣称 RL 完全不会卖，必须结合 eval 证据一起解释。
  - diagnostics: 必须包含 arbitration weights/evidence reason, 以及 gate facts(参见 TradeGate 章节)
    - team/default 计划进入团队席位管理器语义后，可附带 `diagnostics.team_account_exposure`（facts-only）
      - 最小稳定字段：`exposure_version / inputs / same_symbol / industry_exposure / theme_exposure / summary`
      - 若存在 `artifacts.last_path`，必须指向 `runtime_data/team_account_exposure_last.json` 或其 history 产物
      - 强约束：该字段只用于读板、回放、解释，不得静默改写 canonical `signals/orders`
    - team/default 计划进入团队席位管理器语义后，可附带 `diagnostics.team_seat_budget`（facts-only）
      - 最小稳定字段：`budget_version / mode / apply_mode_effective / inputs / global_budget / seats`
      - 若存在 `artifacts.last_path`，必须指向 `runtime_data/team_seat_budget_last.json` 或其 history 产物
      - 强约束：该字段只用于读板、回放、解释，不得静默改写 canonical `signals/orders`
    - `diagnostics.learned_fields_summary` 最小透明化字段：`hook_present`（是否存在统一 learning-fields hook 插槽）、`learning_fields_emitted_symbol_count`（本次最终信号里有多少 symbol 真的带出了学习字段）
      - learning-fields hook 稳定契约：当前只允许补充 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders / training_run_id / training_manifest_path / technical_feature_snapshot`；`portfolio_context` 只提供统一席位/市场/板块只读事实，`technical_feature_snapshot` 仅作训练、回放、诊断复用，不得直接驱动订单语义。
    - 强约束：即使该 trader 本次没有买入信号、没有正分候选、或提前被评估过滤，也必须输出同 schema 的零值摘要，禁止字段忽有忽无
    - team/default diagnostics 应额外提供 `learned_fields_team_summary`，用于聚合 `per_trader.*.learned_fields_summary` 的总览事实；建议至少汇总 `hook / learning_fields_emitted / training_evidence_ready / shadow_symbol` 的 trader 数，以及 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / training_reference` 等计数总量；若已进入 D1-V2 桶位实验，也应继续汇总 `seat_target_bucket_count_counts / bucket_experiment_label_counts / dominant_seat_target_bucket_count / dominant_bucket_experiment_label`，避免把 5/6/7/8 档实验结果混读。该字段只做汇总展示，不得反向改写 trader 或执行层语义。当前它已纳入 `TradingPlanArtifact.validate_minimal()` 的最小契约校验，避免关键读板静默脑裂。
    - team/default diagnostics 建议继续给 `per_trader.{trader}.team_seat_budget_feedback` 提供只读席位回传摘要，至少包含 `seat_id / status / constraints_applied / deployable_cash / performance_evidence_status / evidence_source_summary.*`，用于回答“这个 trader 今天为什么受限、还能动多少、证据是否齐全”；该字段只做团队到席位的事实回传，不得直接驱动订单语义。
    - default/team 正式下单前（2026-04-19 起写死）：若订单层要消费 `seat_state_snapshot`，则该快照必须优先基于“当前最终团队信号”现算 live `team_account_exposure + team_seat_budget` 后生成；不得继续直接复用更早阶段为 RL/team build 预置的 preview 快照。
    - 订单层预算口径（2026-06-10 起）：`order_builder` 只能消费 `seat_state_snapshot.seats.{seat_id}.approved_buying_power / deployable_cash` 作为买入预算约束；不得再从 signal meta 反向补预算。若 seat snapshot 缺 named seat、预算为 0 或状态不可买，正式链应阻断该买单或在上游 fail-fast，而不是用 `approved_buying_power / deployable_cash` 的信号副本兜底。
    - `plan_inputs.default.portfolio_context.seat_state_snapshot`：团队席位与 trader 主链之间的唯一正式输入命名（文档先行，强约束）。
    - 历史规则消费契约已退役出正式 per-trader 主链：`generate_signals(ohlcv, **kwargs)` 仅保留在 trader 类自身测试、训练/诊断兼容链中；正式交易计划主链只允许 `RL incumbent serving` 成功输出，或显式 `rl_error + fallback_blocked=true` 阻断，禁止借别名字段恢复旧规则回退。
    - `diagnostics.trader.seat_state_action_summary` 与 `trader_evidence.diagnostics.trader.seat_state_action_summary` 只允许输出只读预算/持仓解释字段，用于回答“为什么没买/少买、是否已进入 held add、是否已有可卖仓位准备”；不得直接改订单执行。
    - 最小买入统一契约：当 trader 原始决策为 `action=buy` 且已提供 `seat_state_snapshot.seats.{trader}` 时，4 个 trader 都必须沿同一买入侧约束口径消费 `status / approved_buying_power / deployable_cash / reserved_cash / committed_capital / constraints_applied / positions_summary`，并输出 `seat_state_applied=true / seat_action_mode / approved_buying_power / cash_reserve_ratio_hint`；`seat_action_mode` 只允许 `blocked / limited_buy / active_buy`。
      - 当前业务边界：这层只负责把“团队席位管理器批准后的预算约束”落到买入动作，不改变各 trader 自己的选股/风格/触发阈值；也不意味着 `explorer` 已进入完整持仓交易员语义。
      - 当前最小验收：冻结或 `approved_buying_power<=0` 时，原始 `buy` 必须降级为 `hold + seat_action_mode=blocked`；状态非 `active` 或预算不足时，允许保留 `buy` 但必须把 `position` 缩到 `buy_power_ratio` 上限内，并标记 `seat_action_mode=limited_buy`；预算正常且未缩量时标记 `seat_action_mode=active_buy`。
      - trader 可见席位资金状态特征固定通过 `plan_inputs.default.portfolio_context.seat_state_snapshot.seats.{seat_id}.feature_snapshot` 暴露；市场上下文只允许稳定附带 `market_env_snapshot` 这组只读事实。`market_env_trader_suggestion` 仅保留在 team/default 治理与 diagnostics 内部，不再继续下发给 trader / RL 输入；`sector_*` 缺失时只允许统一通过 `SectorFeatureProvider` best-effort 补齐，禁止每个 trader 私下重算。
      - `technical_feature_snapshot` 当前允许继续 best-effort 暴露 `industry_net_amount / industry_flow_balance_ratio / industry_net_amount_per_company / concept_net_amount / concept_flow_balance_ratio` 五个只读字段；语义分别对应“所属行业板块平均净流入额 / 行业买卖额平衡比 / 行业单家公司平均净流入力度 / 所属概念板块平均净流入额 / 概念买卖额平衡比”。人话：让 trader 看见“有没有真钱在推、推得均不均匀、力度是不是落到单家公司层面”，但这些仍只是观察事实，不直接改订单语义。
      - `technical_feature_snapshot` 当前还允许 best-effort 暴露 `cyq_winner_rate / cyq_cost_50pct / cyq_cost_band_width / cyq_price_to_cost50` 四个只读字段；语义分别对应“当前获利盘比例 / 中位筹码成本 / 主要筹码成本带宽度 / 当前价格相对中位筹码成本的位置”。人话：让 trader 先看见“现在追进去更像顺风抬轿，还是更像给上方套牢盘接盘”，但这些仍只是观察事实，不直接改订单语义。
      - `cyq_perf` 当前允许在数据管理页 `initial_download` 中被显式勾选，但正式业务语义限定为“基础股票池（来自 `stock_pool_manager`）+ 用户所选时间范围”的初始化下载；禁止把该 UI 选项误解为全市场 `cyq_perf` 一键全量初始化。
      - 基础股票池 SSOT 必须来自 `stock_pool_manager` / `UnifiedSymbolService` 的真实数据；`UnifiedSymbolService` 遇到股票池异常或缺少符号字段必须返回 `source=error` 与空列表，不得返回占位符股票。scheduler 正式 `STOCK_SELECTION` 遇到空股票池、error source 或历史 fallback source 必须失败，不得用 4 个示例股票继续生成候选池。
      - `cyq_perf` 当前已纳入交易日当日增量更新主链，但范围仍限定为基础股票池（来自 `stock_pool_manager`），禁止把 daily update 误解为全市场 `cyq_perf` 日更。
      - 自 `2026-03-13` 起，`cyq_perf` daily 主链还需对“基础股票池里本地尚无 `cyq_perf` 文件的新标的”自动补一段历史窗口（默认近 `2` 年），随后再继续当日增量更新。人话：新进池股票不能只拿到当天一条筹码数据，否则训练会像刚看见这只股票就硬做判断。
      - 自 `2026-03-13` 起，RL 训练默认 `universe` 也正式收口到基础股票池；若调用方显式传入 `universe_symbols` 或复用旧 `selection_artifact`，也只能在基础股票池范围内再缩小，禁止再默认从本地全量日线目录直接放大 universe。人话：训练默认只看系统真正会交易的那批股票，不再把池外股票混进来白训练。
      - `moneyflow_ind_ths / moneyflow_cnt_ths` 当前已纳入交易日当日增量更新主链；语义分别是“行业板块资金流日快照 / 概念板块资金流日快照”，落盘范围是当日全量板块，不需要按 symbol 再拆第二层范围。
      - 自 `2026-03-13` 起，`required_open_day_snapshot_gap_repair` 的正式自动补齐口径扩大到：`stock_daily / stock_fundamental / share_capital / index_daily / moneyflow / enhanced_moneyflow / ths_daily / moneyflow_ind_ths / moneyflow_cnt_ths / stk_limit / suspend / adj_factor`。人话：这些数据如果前一交易日或最近几天该有却没落盘，系统应优先自动补齐，而不是等人盯盘后手工补。
      - `margin` 当前仍保留为 facts-only 审计，不纳入 `required_open_day_snapshot_gap_repair` 的强补齐名单；原因是本地事实显示它的更新节奏与其他交易日快照不同，若直接升为强门禁，容易把“源头节奏差异”误判成“系统故障”。
      - D1 observation 冻结清单（`2026-03-13` 起写死，防止训练输入偷偷漂移）
        - 当前版本总表入口固定为：`docs/architecture/MODEL_VERSION_REGISTRY.md`
          - 人话：以后模型版本规范先看这张总表，不要再靠零散 README 句子或旧记忆判断。
        - 统一总表与机器状态文件同步纪律（2026-04-23，强约束）
          - 人读总表固定为：`docs/architecture/MODEL_VERSION_REGISTRY.md`
          - selector / RL 等模型继续保留各自机器状态文件，不合并成一个跨模型大状态文件
          - 只要正式模型版本、manifest、per-trader scope、label family、training profile 或 registry current 发生变化，必须在同一次改动里同步更新：
            - 对应机器状态文件
            - `MODEL_VERSION_REGISTRY.md`
            - `README.md` 与本契约中引用到的正式入口
          - 禁止“机器状态已切换，但总表仍是旧版本”或“总表已写新版本，但机器状态仍未真正切换”。
          - selector current 若新增已审核 runtime override（例如 `stable_selector_rerank_v4` 这类不换模型的最终排序层修正），也视为正式 current 变化；必须同轮同步更新 registry current、`stock_selector_factor_matrix.json.current_production`、`MODEL_VERSION_REGISTRY.md`、`README.md` 与本契约入口。禁止只改代码或只改 registry，不改人读入口。
        - 训练入口的 canonical 选择器改为 `extra_metadata.observation_schema_version`
          - 当前正式允许值先只保留一个：`d1_observation_v10_3_raw_env_sector_facts`
          - 人话：以后要表达“训练到底吃哪套输入”，先看这个内部版本号，再看实际落盘的 `feature_set_id`，不再靠脚本名或零散开关猜。
        - `d1_observation_v10_3_raw_env_sector_facts` 当前正式含义写死为：`enable_fundamental=false`、`enable_sector_features=true`、`enable_sector_raw_facts=false`、`enable_cyq_features=true`、`enable_market_env_features=true`、`enable_market_env_raw_facts=true`、`enable_market_env_raw_breadth=false`、`enable_market_env_probe_features=false`、`enable_stock_behavior_features=true`
          - 人话：D1 正式主线现在统一成“股性 5 维 + sector13 主干 + market_env raw facts + 3 个新增统计字段”，不再让旧空壳板块资金流字段混入正式赚钱主链。
          - 兼容说明：`enable_sector_weak_moneyflow_features` 仅保留给历史 `d1_observation_v5 / v7` 的内部兼容映射；正式训练入口与调度不得再把它当作外显开关传入。
        - `d1_observation_v5` 当前降级为历史兼容版本：`enable_fundamental=false`、`enable_sector_features=true`、`enable_sector_weak_moneyflow_features=true`、`enable_cyq_features=true`、`enable_market_env_features=true`、`enable_market_env_probe_features=false`、`enable_stock_behavior_features=true`
          - 人话：旧 v5 还能解释历史 run，但不再作为新训练默认。
        - `d1_observation_v4` 当前保留为历史基础版本：`enable_fundamental=false`、`enable_sector_features=true`、`enable_cyq_features=true`、`enable_market_env_features=true`
          - 人话：这是旧正式主线，继续保留给历史 artifact 解释，不再作为新训练默认。
        - `d1_observation_v3 / v6_market4_probe / v7_behavior5_market4` 只保留为历史兼容或历史实验语义；具体版本来路看 `docs/architecture/MODEL_VERSION_REGISTRY.md` 与对应 archive，不得恢复为当前默认正式。
        - 兼容期规则（强约束）
          - `enable_fundamental / enable_sector_features / enable_cyq_features / enable_market_env_features` 暂时仍允许保留，但只作为测试/沙盒兼容字段。
          - 训练 manifest 中的 `metadata.fundamental.mode` 若出现 `legacy_*`，只允许解释为“历史命名兼容下的可选留痕”；不得把它误读成“正式训练主链默认依赖旧 analyzer”。
          - 正式训练 runtime 不再根据 `fundamental_config` 自动初始化旧 analyzer；若未显式注入旧 analyzer，则应按关闭处理并在 metadata 中留痕，避免后续误把历史兼容开关看成正式主链默认能力。
          - 如需判断正式主链是否真的依赖旧 analyzer，必须同时看 `metadata.fundamental.enabled_requested / enabled_effective / compatibility_boundary / formal_mainline_dependency`。
          - 正式训练入口、CLI、`config/training_schedule.json` 必须优先声明 `observation_schema_version`；`observation_profile` 仅作兼容别名，不得再把这三个布尔开关当成正式主语义。
          - 正式配置文件与调度任务 metadata 不再要求重复写 `observation_profile`；若历史配置仍只提供旧字段，统一由训练入口折算成 `observation_schema_version`，禁止在多个入口各自补一遍别名。
          - 若兼容字段与 `observation_schema_version / observation_profile` 不一致，训练 manifest 必须显式落盘 `observation_profile_status`、`observation_selector_source` 与覆盖明细，禁止静默漂移。
        - 技术特征固定 `23` 个：`open / high / low / close / volume / ma5 / ma10 / ma20 / ma60 / macd / macdsignal / macdhist / rsi14 / slowk / slowd / fastj / upperband / middleband / lowerband / volume_ma5 / volume_ma10 / volume_ratio_10d / relative_strength_20d`
        - 新 LGBM 训练默认板块特征固定 `12` 个，仅在 `enable_sector_features=true` 时追加：`sector_pct_change / sector_turnover_rate / sector_count / industry_net_amount / concept_net_amount / industry_flow_balance_ratio / concept_flow_balance_ratio / industry_net_amount_per_company / sector_heat_strength / sector_heat_persistence / sector_breadth_ratio / sector_concentration_hhi`；`sector_heat_level_code` 仅允许旧模型/历史诊断兼容读取，不得作为新训练默认特征。
          - 板块特征成熟度固定读法（`2026-04-07` 审计结论，防止脑裂）：`industry_net_amount_rate / concept_net_amount_rate / industry_moneyflow_strength / concept_moneyflow_strength` 只允许保留兼容或占位语义，不得宣称已成熟；`sector_count` 仅作低优先级结构事实；凡依赖 `ths_member` 历史映射的字段，都必须受 `member_snapshot_proxy_window_used / claim_boundary` 约束，禁止把近似历史表述成正式可回放历史。
          - 历史兼容说明：`d1_observation_v5 / v7` 仍保留旧 `14` 个板块字段语义，仅用于解释历史 artifact；不得再作为新正式 observation 默认。
        - 筹码特征固定 `4` 个，仅在 `enable_cyq_features=true` 时追加：`cyq_winner_rate / cyq_cost_50pct / cyq_cost_band_width / cyq_price_to_cost50`
        - MarketEnv 当前正式概率向量消费只允许概率核心 `9` 个字段：`market_env_prob_high_volatility / market_env_prob_low_volatility / market_env_prob_trend_up / market_env_prob_trend_down / market_env_prob_neutral / market_env_probability_top1 / market_env_probability_top2_margin / market_env_probability_entropy / market_env_probability_missing_flag`；其中 `market_env_probability_top1 / top2_margin` 只作五标签兼容诊断，不得读作正式置信。正式置信字段统一读取 `market_env_confidence`，其语义必须是两轴组合置信，并由 `market_env_confidence_semantics=direction_volatility_axis_combined` 留痕；旧五标签最大值只能读 `market_env_legacy_cross_axis_confidence`。`market_env_trend_axis_score_candidate / market_env_volatility_axis_score_candidate / market_env_location_axis_score_candidate / market_env_transition_axis_score_candidate / market_env_confidence_stability_axis_score_candidate` 已降级为 diagnostic-only，只允许出现在 MarketEnv validation 只读报告，正式消费者必须为 0
          - 口径说明：正式概率核心字段由 `market_env_daily_facts` 中 `market_env_probability_distribution_json` 按固定 label 顺序展开，并补充概率诊断；方向/波动两轴置信由同一概率向量派生，不允许另算第二套 MarketEnv。五轴候选字段只允许 validation 诊断专用。旧 6 个 `removed_legacy_market_env_numeric_field*` 数值字段不再作为 MarketEnv 主语义、正式输入或 rollback 输入保留。
          - v10 raw facts 候选口径：`d1_observation_v10_raw_env_facts` 不复用上述 14 维整包，而只读取 9 维概率核心字段，并追加 `market_index_ret_5d / market_index_ret_20d / market_index_vol_20d / market_index_above_ma20 / market_index_drawdown_60d / market_index_rally_60d` 6 个指数 raw facts，共 15 维 MarketEnv 组；五轴 candidate 字段禁止进入 v10。
        - MarketEnv 概率 observation 迁移契约（batch 2 最小接线）：
          - 候选契约 ID：`d1_observation_v10_marketprob5_axisfacts_candidate`
          - 目标消费者：RL observation、LGBM / stock-selection feature set、交易计划读板、选股质量切片；当前迁移只统一输入/读板口径，不启动新训练、不改变订单/仓位/Team Gate。
          - 候选输入必须来自既有 `market_env_daily_facts` 解引用 CSV，不得重新计算第二套 MarketEnv。
          - 概率主字段：`market_env_probability_distribution_json` 解包后的完整概率向量；后续落 observation 时必须按固定 label 顺序展开为数值列，并在 manifest 写入 `market_env_probability_label_order / probability_distribution_available_rate / probability_distribution_source_column`。
          - 五轴事实候选：趋势轴、波动轴、位置轴、转折风险轴、置信稳定轴只能读取同日或过去事实；任何使用 future return / future drawdown 的字段只能停留在 validation-only，不得进入 observation。
          - 删除纪律：旧 6 个 `removed_legacy_market_env_numeric_field*` 相关字段默认删除；如发现必须保留的单点，必须证明它只服务历史 artifact 解释且无概率替代，并在本文件记录退出条件。
          - 版本规则：如果候选真正进入 RL observation，必须新增 `observation_schema_version`；如果只在同一候选 schema 下调整概率展开顺序或五轴派生数量，至少更新 `feature_set_id`、`observation_contract` 和 manifest。
          - 晋级前验收：必须完成隔离离线对比，至少比较趋势、波动、转折、置信稳定 4 个较差轴；不能只用最终赚钱结果证明 MarketEnv 输入正确。
          - 禁止项：不得借本批次改 reward、action、label、订单、仓位或 Team Gate；不得覆盖正式 latest/history/manifest。
        - 市场/板块环境增强边界（`2026-03-18` 起写死，防止脑裂）
          - 允许后续继续增强的方向只有两类：`market summary facts`（大盘阶段/强弱/宽度/波动事实）与 `sector summary facts`（板块热度/强度/持续性/资金流事实）。
          - 这些增强项若进入 trader / RL observation，必须满足 3 条：`facts-only`、可回放、可写 manifest 覆盖率留痕。
          - 日频 / 周频时序也写死：市场与板块 `facts` 按交易日每日提供；`sector model` 默认先按双周刷新、证据充分后可升到单周；`market model` 默认按双周刷新；trader 生成策略前与 RL 训练运行时都只读取“最新已发布环境模型 + 当日 facts”，禁止在调用链里临时触发训练。
          - 以下字段或同语义字段禁止进入 trader / RL observation：`market_env_trader_suggestion`、`market_recommended_position_size`、`market_suggested_cap_factor`。
          - `trading_plan_generation_service_market_env.py`、`market_env_trader_weight_calibration_service.py`、`market_env_gating_adapter.py` 当前都不属于 trader RL 正式输入主线；它们只允许继续服务治理/计划/监控/MoE 适配，不得反向成为 RL 输入增强落点。
          - `MarketEnvJudgeService.analyze_sector_heat()` 与 `zservices/market_env/data_adapters.py::SectorHeatAnalyzer` 当前只属于兼容/展示入口，不属于 `sector_env` summary facts 或 RL 14 维正式生成主链；在仍被接口层引用前不得直接删除，但禁止继续扩散新正式消费者。
          - 若未来新增 `sector summary facts` 字段，必须先更新 `README.md / PROJECT_CONTRACTS.md / docs/architecture/RL_ENV_AND_PROBE_ARCHIVE.md`，再改训练代码与 Docker 测试；禁止先偷偷加 observation 字段再补文档。
          - 若删除历史市场/板块脚本或旧测试，必须同步删除旧引用与旧断言，禁止测试为了兼容旧实现把建议型字段或非主链脚本重新带回 trader / RL 主线。
        - 组合状态固定 `5` 个：`has_position / position_ratio / cash_ratio / max_position_size / position_room_ratio`
        - 训练 manifest 当前还必须同步留痕：`metadata.observation_schema_version / metadata.observation_schema_lifecycle / metadata.observation_schema_history_only / metadata.observation_selector_source / metadata.observation_profile / metadata.observation_profile_effective / metadata.observation_profile_status / metadata.observation_profile_expected_switches / metadata.observation_profile_effective_switches / metadata.observation_contract / metadata.feature_set_id / metadata.observation_builder_id`。人话：以后回看历史训练时，必须能直接知道“这轮模型声明想吃哪套输入的内部版本号、它是不是历史兼容线、兼容 profile 是什么、最后实际又吃了哪套输入”，不能只看到零散开关名。
        - observation 版本治理 / freeze 规则（`2026-03-15` 起写死）
          - 当前阶段默认进入 `observation_freeze`：除“文档补齐 / manifest 留痕补齐 / 测试补齐 / 真实语义错误修正”外，不默认继续新增 RL observation 维度。人话：先把这一版输入收口，不再看到一个想法就继续往模型里塞。
          - 只有同时满足以下 3 条，才允许新增 observation：
            - **高必要性**：不加它，会明显妨碍真钱语义学习；
            - **高业务价值**：它直接关系“更会赚钱 / 更少犯真钱错误”，不是只让训练看起来更复杂；
            - **不替 RL 决策**：它只能提供状态信息，不得变相把动作答案、执行层目标或规则结论直接喂给模型。
          - 以下类型默认禁止作为 observation 直接新增：
            - 直接表达执行层目标差额、调度结果、或“今天应该推进多少”的答案型字段；
            - 会把 `trader_intended_target_position / final_target_position / scheduled_target_today` 混成同一概念的字段；
            - 主要作用是替代 RL 做买卖决策的规则摘要。
          - `feature_set_id` 与 `observation_schema_version` 的分工写死：
            - `feature_set_id`：用于表达“同一 schema 大类下，这一轮实际吃到的具体 observation 配方”；只要 feature_names / feature_group_counts / 维度数量变化，就必须变化。
            - `observation_schema_version`：用于表达“正式 observation 主语义版本”；只有当输入主语义发生结构性变化时才升级，禁止因为小幅派生特征增减就频繁跳版本。
          - 出现以下任一情况，必须升级 `observation_schema_version`，不得只改 `feature_set_id`：
            - 引入新的外部数据源类别；
            - 改变已有 observation 字段的主语义；
            - 改变正式 feature group 定义或 preflight 必需源/齐日口径；
            - 改变 env family 对 observation 的正式解释边界；
            - 导致历史 run 无法按旧 observation 语义解释。
          - 若只是基于**已有本地事实**补充派生特征，且不改变外部数据源类别、不改变字段主语义、不改变 preflight 必需源，则允许：
            - 更新 `observation_contract`
            - 更新 `feature_set_id`
            - 保持 `observation_schema_version` 不变
            - 但仍必须同步更新 `README.md / PROJECT_CONTRACTS.md / 当前 RL 主线实施文档（当前为 docs/architecture/RL_MAINLINE_GUIDE.md）/ Docker 测试`
          - 训练结果的职责边界写死：
            - 训练结果可以用于评估“某个 observation 值不值得保留”；
            - 训练结果不得反向决定 observation 版本规则、freeze 纪律或 schema 升级规则。人话：效果好不好可以复盘，但版本规则不能靠事后拍脑袋改。
        - 自 `2026-03-15` 起，训练入口还必须显式声明 `env_family`；当前正式允许值为：
          - `seat_portfolio_v1`：正式席位级多资产环境。
          - 人话：以后说“这次 RL 训练升级了没有”，不能只看 observation，还要看是不是已经切到真钱语境更强的环境家族。
        - `seat_portfolio_v1` 当前正式最小语义（`2026-03-15` 起写死）：
          - 同一 observation 同时看到固定 `seat_symbol_count` 个候选槽位；
          - 每个槽位沿用同一套 D1 observation 特征块；
          - 每个槽位当前还允许补最小持仓风险上下文：`slot_sellable_position_ratio / slot_locked_position_ratio / slot_unrealized_pnl_ratio / slot_stop_loss_flag / slot_take_profit_flag / slot_stop_loss_progress_ratio / slot_take_profit_progress_ratio`。其中 `*_progress_ratio` 用于表达“离止损/止盈阈值还有多远”的连续进度，只做 observation，不得直接改订单语义。人话：让模型直接看见“这一票现在能卖多少、锁了多少、浮盈浮亏多少、是否已经触到止损/止盈压力、离压力线还差多远”，而不是只看席位总摘要。
          - 自 `2026-04-12` 起，`broad` 训练池里的 `20% holdout` 正式语义固定为：`broad` 内部切出的稳定考试集，不是第二套股票池，也不是额外研究旁路。训练产物至少必须稳定留痕：`holdout_ratio / holdout_strategy / broad_train_count / holdout_count`。人话：以后看到 holdout，只能理解成“这轮 broad 训练里留出来做考试的小块样本”，不能再脑补成别的入口。
          - 动作空间当前为“每槽位一个目标仓位桶决策”，第一版固定为 `0% / 25% / 50% / 75% / 100%` 的单票上限仓位桶；
          - 环境必须按“当前仓位 vs 目标仓位桶”的差值自动落成 `buy / sell / hold`，允许同一步多票联动；
          - 买入仍受 `max_position_size / 现金预算` 约束；卖出已支持按目标仓位桶部分减仓或减到 0，并继续受 T+1 约束；
          - T+1 当前必须按持仓批次生效：若同一 symbol 同时存在可卖老仓与当日新买仓，环境只能卖出可卖部分，不得因为“最早买入日已过 T+1”就把整笔持仓都当成可卖。人话：真钱里今天新补的仓不能跟着老仓一起当天卖掉，训练也不能学成这种假语义。
          - 环境当前还必须维护持仓 `avg_cost`，并 best-effort 复用 `RiskManager.check_stop_loss_take_profit(...)` 产出 `risk_pressure_summary`（facts-only）与轻量 reward 调整；禁止另起一套独立止盈止损阈值命名。
        - `risk_pressure_summary.per_symbol` 当前必须至少稳定包含：`signal / avg_cost / current_price / pnl_ratio / slot_action_kind / current_position_ratio / target_position_ratio / de_risk_ratio / response_quality`。人话：以后回看训练时，要能看懂模型在风险面前是“主动降仓”“硬扛不动”还是“逆势加仓”。
        - 环境当前还必须把止损/止盈压力下的动作反应以 facts-only 方式留在 `info.risk_response_summary` 与 `episode_metrics.risk_response_summary`：至少包含 `by_signal.stop_loss/take_profit.{seen_count,de_risking_count,holding_risk_count,adding_risk_count,de_risk_rate,adding_risk_rate,avg_de_risk_ratio}`。它只用于验收“风险来了时 RL 的动作质量”，不得反过来直接改动作语义或替 RL 做卖出决策。人话：以后不仅看“卖了几笔”，还要看“该保命时到底有没有保命、该锁利润时是不是还在乱冲”。
        - 训练 `manifest.metrics.eval` 当前还必须把上述 episode 级风险响应继续汇总为 `risk_response_diagnostics.by_signal.stop_loss/take_profit.{seen_count_total,de_risking_count_total,holding_risk_count_total,adding_risk_count_total,de_risk_rate,adding_risk_rate,avg_de_risk_ratio}`，用于 `shadow report -> learned_fields_verify_summary -> trading_plan` 的正式只读验收链。人话：以后不用翻逐 episode 明细，也能直接知道这一轮训练里模型在风险面前整体更像“会保命”还是“会硬冲”。
        - 当环境产生 `buy_side_risk_controls` 时，训练 `manifest.metrics.eval` 当前还必须把其中“风险期平均现金保留提示 / 目标留现 / 可动用现金提示”继续汇总为 `cash_reserve_diagnostics.{cash_reserve_step_count_mean,cash_reserve_pressured_step_count_mean,cash_reserve_ratio_mean,reserved_cash_target_mean,deployable_cash_target_hint_mean}`，并继续进入 `training_evidence -> shadow report -> learned_fields_verify_summary -> trading_plan` 的正式只读验收链。人话：以后不只知道“环境提示过保守买入”，还要能在正式读板里看见“平均建议留多少现金、实际还剩多少机动仓位”。
        - 当同一步存在多个卖出请求时，环境必须按 `stop_loss > take_profit > rebalance` 的顺序执行，并在 `info.sell_priority_summary` 留痕。人话：真钱里先处理最危险仓位，再谈普通调仓，避免卖错顺序。
        - 买入执行当前还必须对齐 A 股一手约束：实际成交股数按 `100` 股整手向下取整；若不足一手，则该笔买入不得成交，并按 facts-only 原因留痕。人话：训练里不能偷偷学会真钱里下不出来的碎股买入。
        - 买卖执行当前还必须复用正式 `tradability` 口径：停牌不可买卖、涨停不可买、跌停不可卖；优先基于本地 `suspend / stk_limit` 快照判断，若快照缺失则至少继续保留 `volume<=0` 的保守阻断。人话：训练里不能默认“模型一想买卖就一定能成交”，否则真钱里会被打回原形。
        - 环境当前还必须把买入资金分配质量以 facts-only 方式留在 `info.buy_execution_summary` 与 `episode_metrics.buy_execution_summary`：至少包含 `buy_request_count / buy_trade_count / buy_partial_fill_count / buy_lot_size_adjusted_count / buy_lot_size_blocked_count / buy_reallocation_fill_count / buy_reallocated_value_total / requested_value_total / executed_value_total / fill_ratio_total`。其中 `buy_reallocation_*` 只用于表达“第一轮按缺口比例分配并做 A 股一手取整后，剩余现金是否继续回填给仍有原始买入缺口的请求”；它属于执行语义补强，不得反过来改动作语义或替 RL 选票。人话：以后不只知道“模型想买哪些票”，还要能回答“这轮席位里的现金最后到底怎么分出去了、是不是整体被缩放、有没有因为一手取整留下碎片现金、以及这些碎片现金有没有被继续用掉”，但这些字段不得反过来直接改动作语义。
        - 环境当前还必须把卖出执行质量以 facts-only 方式留在 `info.sell_execution_summary` 与 `episode_metrics.sell_execution_summary`：至少包含 `sell_trade_count`、`by_signal.stop_loss/take_profit/rebalance`，以及对应 `realized_pnl_ratio_mean`。人话：以后不只知道“卖单排队顺序对不对”，还要能回答“这一轮止损卖出是不是主要在亏损时发生、止盈卖出是不是主要在盈利时发生”，但这些字段不得反过来直接改动作语义。
        - `seat_portfolio_v1` 当前还必须把目标仓位桶使用情况以 facts-only 方式留在 `info.bucket_action_summary / episode_metrics.bucket_action_summary / metrics.eval.action_diagnostics.bucket_action_usage`：至少包含 `configured_bucket_count / configured_target_position_buckets / bucket_action_counts / bucket_action_rates / zero_bucket_rate / top_bucket_rate / edge_bucket_rate / non_edge_bucket_rate / distinct_bucket_count / avg_target_bucket_id / avg_target_position_ratio / bucket_saturation_suspected`。该字段当前只允许在 `metadata.action_space_family=bucketed_target_position` 时产出；若动作空间已切到 `continuous_target_position`，这里必须留空，避免把连续目标仓位误包装成“桶位也正常工作”。当前 `bucket_saturation_suspected` 只允许作为“5 桶可能过粗”的保守提醒，不得直接触发训练语义切换或动作空间自动升级。人话：先看模型是不是已经经常撞在桶边界上，再决定要不要把动作做细，不能一边训练一边偷偷换赛道；一旦已经换成连续动作，也不能继续拿旧桶位摘要冒充证据。
        - `D2-action` 开工后，训练 `manifest` 当前还必须稳定留痕：`metadata.action_space_family / metadata.action_space_version / metadata.action_space_projection_mode`。当前正式支持的 `action_space_family` 取值只有：`bucketed_target_position`（固定几档目标仓位桶）与 `continuous_target_position`（每槽位直接输出 `0.00~1.00` 连续目标仓位比例）。最小语义分别是“当前内部动作属于哪一类表达”“当前动作方案是哪一版”“环境如何把内部动作投影回统一 `target_position_ratio` 主链”。人话：以后如果训练结果变了，必须先知道到底是桶位动作还是更接近连续动作，不然会把“工具换了”误看成“模型突然更会赚钱了”。
        - 自 `2026-03-16` 起，`config/training_schedule.json` 中 `stable / trend / opportunistic / explorer` 的默认训练入口统一使用 `continuous_target_position`；`bucketed_target_position` 仅保留为历史对照、实验回退与兼容旧 run 的辅助入口。人话：默认训练主路已经切到连续动作，但桶位实现短期仍保留做对照和兜底，不等于彻底删除旧代码。
        - 因此，正式默认训练、正式回测结论和正式信号生产语义都按 `seat_portfolio_v1 + continuous_target_position` 理解；正式生产信号看 trader 的 `generate_signals(...)`，不得按单票动作枚举解释当前赚钱主链。人话：现在赚钱主链按多资产席位和目标仓位调度，不按“只会买卖持有”的三按钮语境解释。
          - 自 `2026-05-26` 起，正式训练主链的默认优化状态改为“4 trader 按批准 pack 读取正式默认训练配方”：`stable -> reward_candidate + stable_reward_regression_v2`、`trend -> reward_candidate + trend_reward_regression_v1`、`opportunistic -> reward_candidate + opportunistic_reward_regression_v2a1`、`explorer -> reward_candidate + explorer_reward_regression_v1_1`。其共同语义是：这些配置不再视为临时研究 pack，而是已经并入正式默认训练入口；后续统一高预算训练时，应直接以该默认入口产出新模型。人话：不是额外开第二条研究主线，而是 4 个 trader 当前都已经升格到统一的正式默认训练配方。
          - 自 `2026-05-25` 起，正式 RL 候选的冠军替换契约收口为：
            - `promotion_decision.promoted = model_gate_passed`
            - `business_advisory` 只做只读解释，不阻断接班
            - 历史 `release_gate_*` 继续保留为 legacy 兼容字段，不再作为正式接班唯一依据
            - 默认 `model_gate_version = rl_model_gate_v2`
          - `V1` 当前正式口径：
            - 已按 `4 trader` 独立 `model_gate_profile` 做分层
          - `V2` 当前正式口径：
            - `model_gate` 主收益门优先消费完整 eval 交易路径上的 `rolling_20d_profitability_after_fee_p50 / mean`
            - `5d / 10d / 20d / 60d` 只保留为 trader 风格辅助解释，不再承担赚钱硬门
            - `120d recent market window` 只保留在 `business_advisory`，不再硬阻断 `current` 替换
            - `730d long horizon` 继续保留为训练窗口 / manifest metadata reference，不再进入正式 `model_gate`，也不再作为训练页主表字段
            - 但仍只允许使用现有稳定管线字段：
              - `rolling_20d_profitability_after_fee_p50`
              - `rolling_20d_profitability_after_fee.mean`
              - 最大回撤
              - 胜率
              - 风险调整收益
              - 交易成本 / 换手
            - 自 `2026-05-26` 起，`V3-card-1` 已并入该默认实现：
              - `primary / secondary / tertiary` 窗口收益改读 trader-aware `window_score_ranges`
              - `max_drawdown / win_rate / RAR / turnover_cost` 也按 trader `primary window` 读取，不再回退成根节点总窗口硬门
              - 回撤主门改为 `soft_tol + hard_cap + compensation`
              - `120d recent market window` 继续只保留在 `business_advisory`，不再以统一负向 floor 硬阻断 `model_gate`
              - 只读重判入口固定为 `tools/replay_model_gate_v3.py`
            - `V1` 还必须保留一条“急性塌方” hard floor，用于挡 recent 维度的塌方级退化，但不得把 recent 恢复成主裁决中心
          - `V2` 目标口径：
            - 待 `offline_eval / challenger_summary / promotion evidence` 的指标管线补齐后，再把 trader 主窗口正式落到 gate 中：
              - `stable`：`20d`
              - `trend`：`10d / 20d`
              - `opportunistic`：`10d`
              - `explorer`：`20d`
            - 自 `2026-05-26` 起，仓库统一补充一条更明确的跨年目标持有窗口读法，供 reward / 训练参数 / gate / advisory 共用：
              - `stable`：`20d > 10d > 5d`，`60d` 只做利润保留参考
              - `trend`：`20d ~= 10d > 5d`，`60d` 做趋势续航参考
              - `opportunistic`：`10d > 5d > 20d`
              - `explorer`：`20d > 10d > 5d`，`60d` 做修复续航参考
            - 上面这组窗口是正式设计目标，不是“固定持有 N 天规则”；后续若训练行为与其长期背离，优先解释为 reward / 参数表达仍未对齐，不允许反过来用统一长窗或统一短窗重写 trader 风格。
            - 在 `V2` 未正式开工前，任何 `10d / 20d / 60d` 门禁窗口都只能读作契约目标，不得冒充当前代码事实。
        - `stable/explorer` 的 D2 tuning 入口只允许作为人工研究入口，不自动触发、不属于正式 scheduler 默认任务；历史 probe / 一次性夜跑脚本不得恢复为允许入口。
        - `D2-action` 开工后，`metrics.eval.action_diagnostics` 还必须允许只读补 `action_space_summary`：建议至少回答“动作输出主要落在哪些目标仓位区间、是否频繁贴边、平均调整幅度大概多少”。其中：
          - `bucketed_target_position`：继续结合 `bucket_action_usage` 回答“用了几档桶、边缘桶占比多少、平均目标仓位多少”；
          - `continuous_target_position`：至少回答“平均目标仓位、边界贴边占比、贴 0 边占比、贴 1 边占比、中间仓位占比、平均调仓幅度”，且不得伪造 `bucket_action_usage`。
          - 人话：以后不仅看“用了哪类动作空间”，还要看“这类动作是不是被模型真实用起来了”，但仍不能让系统自动因为这个摘要切策略。
        - 当同一步仍存在风险压力、且同时有新的买入请求时，环境可以计算 `buy_side_risk_controls.cash_reserve_ratio / buy_scale_cap_hint` 作为只读诊断与学习提示，但当前不得硬性替 RL 收缩买入；正式强制约束仍只保留 `T+1 / 现金不透支 / 单票上限 / 外层风险预算`。人话：先把“该保守一点”的线索告诉模型，不直接替它下决定。
          - 人话：第一版先让模型学“这篮子票怎么配”，不是继续把组合管理伪装成单票重复训练。
        - `seat_portfolio_v1` 当前还必须稳定留痕：`metadata.env_family / metadata.env_family_effective / metadata.seat_symbol_count / metadata.seat_symbol_count_effective`；对应 `observation_contract` 也必须反映 `env_family / seat_symbol_count / seat_summary`。当前 `seat_summary` 至少包含：`seat_cash_ratio / seat_total_position_ratio / seat_holding_count_ratio / seat_tradable_slot_ratio / seat_sellable_position_ratio / seat_locked_position_ratio / seat_top_position_ratio / seat_position_concentration_hhi / seat_stop_loss_pressure_ratio / seat_take_profit_pressure_ratio / seat_cash_reserve_hint_ratio / seat_cash_reserve_surplus_ratio / seat_cash_reserve_gap_ratio`。其中 `seat_cash_reserve_surplus_ratio / seat_cash_reserve_gap_ratio` 只表达“当前现金相对保守留现提示是偏多还是偏少”的连续状态，不得直接改订单语义。人话：以后任何一次赚钱结果变化，都必须先知道模型到底有没有多看到这些组合风险线索，尤其是“今天真能卖的仓位有多少、被 T+1 锁住的仓位有多少、仓位是不是过度集中、以及当前现金是留多了还是留少了”。
        - 自 `2026-04-12` 起，`seat_portfolio_v1` 的持仓风格护栏正式收口为“训练弱引导 + 生产只读诊断”：训练可使用 `preferred_holding_count_min / preferred_holding_count_max / holding_count_penalty_coef` 做极轻 reward 提示；生产主链不得再据此新加第二层硬拦截或硬改单规则。人话：让 RL 自己学“更像真钱”的持仓数量节奏，但不要再让外层规则替模型下答案。
        - `seat_portfolio_v1` 当前还必须稳定留痕：`metadata.seat_target_position_buckets / metadata.seat_target_position_buckets_effective / metadata.seat_target_bucket_count_effective`；对应 `observation_contract` 也必须反映 `seat_target_position_buckets / seat_target_bucket_count`。人话：以后如果动作档位从 5 档变 7 档或 9 档，必须一眼看出来，不能把“动作空间变了”误读成“模型突然更会赚钱了”。
        - `D2-action` 的正式对外输出契约固定为：`local_intended_target_position_before_position_sizing + local_urgency_before_rebalance_scheduler`。训练内部可升级连续动作表达，但不得新增 `continuous_target_position / add_fraction / reduce_fraction / target_delta_fraction` 等第二套对外输出名；旧 `trader_intended_target_position / urgency` 只属于 legacy/unsupported 清单。人话：内部怎么学可以升级，但真钱主链和读板只能认同一种对外语言。
        - 当前训练 schedule 若显式传入 `algo_overrides`，正式允许的最小超参覆盖范围为：`gamma / ent_coef / learning_rate / gae_lambda / vf_coef / max_grad_norm / n_epochs / n_steps / batch_size`，以及 PPO 专属的 `clip_range`。其中 `n_epochs` 自当前 `Optuna research-only` 窄试点起，也已进入受控 allowlist。对应生效结果必须继续留痕到 `metadata.algo_cfg_effective`；未生效或非法值不得静默改训练语义。人话：以后白天调 RL，不需要到代码里偷改默认值；但也不能一口气乱开几十个参数，当前只允许调这几项最值钱的。
        - 自 `2026-03-18` 起，training runtime 还必须继续稳定留痕：`metadata.algo_override_contract / algo_overrides_requested / algo_overrides_effective`。其中 `algo_override_contract` 至少说明：`allowed_keys / requested_keys / accepted_keys / rejected_overrides / status / summary_line`。人话：以后看训练结果，不只知道“最后生效了什么参数”，还要知道“哪些参数因为不在正式白名单、类型不对或超范围而被拒绝”，避免晚上跑完后还要靠猜。
        - `reward_params_effective` 当前还必须显式留痕 `risk_pressure_reward_scale`。自 `2026-03-19` 起，正式默认口径改为允许很小的风险响应弱引导：`config/training_schedule.json` 默认 `risk_pressure_reward_scale=0.30`，training runtime 在 `formal` 下必须把该值限制在护栏上限 `0.30` 内；若请求值超过上限，manifest 还必须显式落盘 `risk_pressure_reward_scale_requested / risk_pressure_reward_scale_effective / reward_shaping_guardrail_status / reward_shaping_guardrail_reason / formal_risk_pressure_reward_scale_cap`，禁止静默放行。人话：正式训练现在允许“极轻的风险提醒”，帮助模型更快分辨风险信号前后的动作质量，但仍不允许把这类打分开大到替 RL 下答案。
        - 自 `2026-03-18` 起，RL reward 的正式长期边界也写死如下：
          - reward 的职责只允许围绕“赚钱 / 防大亏 / 控真实成本”给学习信号，不得替 RL 下交易答案。
          - 正式候选白名单当前只允许 3 类：
            - 多周期收益项：用于缓解“短亏长赚”被单步 reward 过早打压。
            - 防大亏轻量代理项：只允许做严重水下状态的轻量惩罚，不得把整段 `max_drawdown` 统计值直接塞进 step reward。
            - 真实成本代理项：围绕换手、无效动作、执行摩擦做轻量补强，不得扩成另一套交易规则。
          - 当前明确禁止进入 reward 的方向：
            - 固定买卖节奏奖励、固定持有天数奖励、目标仓位桶奖励、分批加减仓奖励。
            - 市场阶段奖励、选股提示奖励、显式仓位建议奖励。
            - 直接把 `win_rate / sharpe / max_drawdown` 这类整段统计指标硬塞进单步奖励。
          - `市场阶段/行情环境` 的正式归属是 observation，不是 reward。人话：让模型看见现在是顺风还是逆风，但不要系统直接告诉它“顺风就该加仓”。
          - 自 `2026-04-01` 起，`log_return_net_fee` 正式并入 baseline 默认口径；自 `2026-04-11` 起，它在 `log_return` 基础上显式扣除逐步 `broker_min5_v1` 费用（佣金万 `1.8` + 最低 `5` 元 + 卖出印花税 + 沪市过户费，不含滑点），用于让训练更早感受到更接近真实券商的成本；旧 `log_return` 仅保留给历史兼容可选口径。
          - 当前正式 baseline 不允许暴露“可切换滑点开关”作为训练入口参数；`slippage_model` 在 contract 中继续固定为 `none`，如需研究滑点，只能先扩展契约并走 `reward_candidate/regression` 证据链。人话：正式训练先只对齐你已知的真实手续费，不允许谁顺手又多开一层滑点，把训练结果搞乱。
          - 自 `2026-04-11` 起，baseline 训练条目的默认换手惩罚阶梯固定为：`stable=0.00050 / trend=0.00035 / opportunistic=0.00018 / explorer=0.00009`；`invalid_action_penalty` 继续统一固定 `0.001`。允许后续基于正式证据再调，但不得绕开 `config/training_schedule.json` 静默分叉第二套默认值。人话：正式训练谁更怕乱交易、谁能保留更多探索空间，都必须写在同一张表里，不能悄悄各跑各的。
          - 若未来新增 reward 候选，必须同步补 4 件事：`PROJECT_CONTRACTS.md` 长期边界、阶段实施文档状态、training runtime 留痕、Docker 正式回归验证；缺任一项都视为未正式接入。
          - 若某个训练条目显式标记为 `optimization_lane=reward_candidate`，且 `optimization_pack_id` 不在已批准正式 pack 白名单（`stable_reward_regression_v2 / trend_reward_regression_v1 / opportunistic_reward_regression_v2a1 / explorer_reward_regression_v1_1`）内，真实执行时必须走 `tools/run_rl_training_from_schedule.py --mode regression`；禁止直接用 `smoke/formal` 把新的 reward 变更当普通训练跑掉。`dry-run` 只做计划预览，可例外。例外说明：当前已经正式纳入 baseline 的 `risk_pressure_reward_scale<=0.30` 不再按 reward_candidate 分流。人话：新的奖励点子还是要先过证据链，但那 4 个已批准 pack 已经算正式默认训练入口，不再强制走 regression。
          - 若某类 reward 候选已被明确判定为“设计边界不允许”或“现阶段不再优先”，必须继续写回当前 reward 登记表（当前为 `docs/architecture/RL_MAINLINE_GUIDE.md`），避免后面换人后重复踩坑。人话：不是聊过就算记住，必须落到可查表的位置。
          - 若要把 reward 候选抬成项目更高优先级，必须先满足两层条件：
            - 前置稳定条件全部满足：正式默认主链稳定、`algo_tune` 已冻结/降级、`reward_candidate` 的 regression 纪律已接好。
            - 业务触发条件至少命中 1 条：学法新增价值变弱、短亏长赚信号被过早压制、或大亏控制问题持续存在且已排除执行/数据层原因。
          - 人话：不是“想到一个 reward 点子”就升优先级，而是先确认学法侧已暂时挖不出更高性价比空间，再让 reward 进入前排。
          - 正式赚钱验收仍只认 `formal training -> plan export -> offline_eval`；训练时 reward 变大本身，不得当作策略真的更会赚钱的证据。人话：训练分数变好不算数，只有正式回放里扣费后收益、回撤、换手一起更值钱才算数。
        - 强约束：`feature_names` 顺序必须与 `observation_space.shape` 一一对应；后续若要增减字段，必须先改 `README.md / PROJECT_CONTRACTS.md / 当前 RL 主线实施文档（当前为 docs/architecture/RL_MAINLINE_GUIDE.md）`，再改代码与 Docker 测试，禁止先改实现再补口径。
      - Tushare 低频接口（例如 `cyq_perf / ths_member / daily_basic / moneyflow / stk_factor / top_list / block_trade / index_daily`）必须在统一下载处理器中登记“接口级独立频控”；禁止只依赖共享 `450/min` 再凭记忆手工补睡眠。
      - 后续新增 Tushare 数据类型时，若真实/经验频次低于共享频控，必须同步补三件事：接口级频控登记、容器内正式回归测试、UI/文档对该数据类型的下载语义说明；漏任一项都视为未接完正式主链。
      - Tushare 密钥正式口径：主链消费者只能通过 `Secret Provider -> TUSHARE_TOKEN` 取值；`config/config.json::data_sources.tushare.token` 仅保留空位/兼容字段，不得作为正式密钥来源。
        - D1 observation preflight 当前正式职责：只读回答 `moneyflow / ths_daily / moneyflow_ind_ths / moneyflow_cnt_ths / cyq_perf` 是否能对齐到“多源都齐的最新交易日（latest_complete_trade_date）”；若不能对齐，训练必须 `blocked`，并写清缺失源、缺失日期、缺失 symbol/字段，禁止静默降级。
          - `cyq_perf` 的正式对齐口径（`2026-03-13` 起补写）：只在“该 symbol 当日理论上应有本地交易观察”的前提下，才强制要求 `cyq_perf` 对齐到该日。
          - 若该 symbol 当日命中本地 `suspend_snapshot`（人话：这只股票当天本来就停牌），允许 `cyq_perf` 不更新到该日，且不得因为这只停牌股把全局 `latest_complete_trade_date` 拖回更早日期。
          - 若该 symbol 当日有本地 `stock_daily` 但缺 `cyq_perf`，仍按正式缺口处理；人话：能交易却没筹码数据，才算真缺口。
          - 若 `stock_daily / suspend_snapshot / cyq_perf` 三者事实互相矛盾，必须保持 fail-closed，并在 preflight 结果里写明调查信号，禁止静默放过。
        - preflight / training_evidence 应继续稳定暴露 `observation_latest_complete_trade_date_resolution_status`、`observation_cyq_suspend_exempt_symbol_count/sample`、`observation_cyq_tradability_context_missing_symbols_sample`，供读板直接解释“这次齐日为什么落在这里、是否用了停牌豁免、是不是事实调查不足”；禁止再让人靠翻原始 CSV 猜原因。
      - 当前边界：这组特征是给 trader/训练/回放复用的只读事实，不直接替代买卖信号，也不允许在各 trader 内部再发明第二套近义字段。
    - 最小持仓管理契约：`portfolio_context.current_symbol_position` 只传当前评估 symbol 的最小持仓事实；4 个 trader 已统一进入最小 held 语义，正式共享字段仍是 `action / position / confidence / current_symbol_position / seat_state_applied / seat_action_mode / reasoning`。
      - `stable` 当前支持最小 `held_add / held_reduce / held_exit`；`trend / opportunistic / explorer` 当前只覆盖 `held_keep / held_reduce / held_exit`。这只是最小业务语义补全，不代表已进入成熟分批止盈、止损或完整仓位轮动体系。
      - 允许差异只体现在各 trader 的触发阈值、理由细节和仓位大小，不允许私自改字段名、删字段或发明私有近义字段。
      - 执行层最小保真约束：显式 `sell-to-zero` 仍不得再被 `RebalanceScheduler` 日内分批缩量；`reduce` 则继续走正常的目标仓位调度，避免把“保守减仓”和“今天必须立刻清仓”混成同一类动作。
      - 诊断/读板最小事实摘要：window_end/offline_eval 可只读产出 `diagnostics.explicit_sell_summary` 与 `diagnostics.reduce_summary`。其中 `explicit_sell_summary` 用于回答“显式清仓有没有真正落成卖单”，`reduce_summary` 用于回答“减仓建议有没有真正落成卖单”；两者都只允许保留 `*_signal_count / *_order_count / missing_*_order_count / execution_reason_code / execution_reason_human / owner_traders_preview` 这类 facts-only 字段；`reduce_summary` 还允许附带 `target_positions_preview`（`symbol + target_position` 的少量预览），用于回答“本来想减到多少”，不得借机引入新的交易语义。
      - 计数边界：`explicit_sell_summary.*_order_count` 只能统计与显式 `signal_action=sell` 同 symbol 匹配的卖单，`reduce_summary.*_order_count` 只能统计与 `signal_action=reduce` 同 symbol 匹配的卖单；禁止把减仓卖单并入显式清仓摘要，或把显式清仓卖单并入减仓摘要。
      - 目标：把“团队席位管理器批准后的席位状态”固定为下一轮 trader 计划的统一输入入口，避免再出现 `approved_state / seat_feedback_input / trader_budget_state` 等近义别名。
      - 当前边界：facts-only、read-only；允许先落文档与契约，不要求当前生产链路立即消费；在正式接入前不得静默改写 canonical `signals/orders`。
      - 最小字段建议：`as_of_date`、`source_versions.{seat_ledger_version,exposure_version,budget_version}`、`artifacts.{seat_ledger_last_path,team_account_exposure_last_path,team_seat_budget_last_path}`、`seats.{seat_id}.{owner_trader,status,deployable_cash,reserved_cash,committed_capital,approved_buying_power,constraints_applied,override_reason,performance_evidence_status,evidence_source_summary,positions_summary}`。
      - 与 `team_seat_budget_feedback` 的边界：前者是“下一轮正式输入”，后者是“给人看/给回放看的席位回传摘要”；两者都不得被误用为订单 enforce 结果。
      - 推荐消费口径固定为：`stable / trend / opportunistic / explorer` 分别读取对应命名 seat；4 个 trader 都必须沿用同一正式契约，禁止再发展私有输入字段。
    - `trader_evidence` 可只读附带 `seat_state_snapshot_summary / seat_state_snapshot_summary_by_trader`，其来源必须是同一份 `plan_inputs.default.portfolio_context.seat_state_snapshot` 的缩略摘要；该字段只做回放/晋升证据与读板解释，不得反向驱动交易语义。
    - team/default diagnostics 可只读接入 `learned_fields_verify_summary`（来源：最新 `rl_learning_fields_shadow_report_last.json` 的业务验收摘要）；建议至少补出 `business_readout.headline / business_readout.claim_boundary / business_readout.next_focus` 这类人话验收卡片字段，帮助非研发人员快速判断“当前最多能宣称到哪一步”；若 shadow 报告已识别动作桶疑似贴边，还应继续暴露 `traders_with_bucket_saturation_suspected / traders_with_bucket_saturation_suspected_count`，并在 `business_readout.note` 或 `by_trader.*.business_readout.note` 明确提示。该字段只做验收展示，不得驱动交易语义
      - 共用 UI 摘要（`promotion_review / system_overview / trading_plan`）建议继续在 `learned_fields_verify_summary.summary_line` 直通 `桶位贴边=<count>`，帮助业务先快速判断“当前动作桶是否可能已经过粗”；更细 bucket note 仍放在 `business_readout.note` 或 `by_trader.*.business_readout.note`，禁止把这类上游训练诊断混写进 `phase25` 赚钱验收字段。
    - team/default diagnostics 建议继续提供统一 `phase25_verify_summary`（facts-only）：至少整合 `training_sufficiency / shadow 验收 / offline_eval / promotion_evidence` 四类摘要与一张总 `business_readout`，用于回答“当前卡在训练证据、数据覆盖、赚钱性，还是治理建议”；其中 training sufficiency 建议至少包含 `ready_run_count / latest_eval_episodes / latest_shadow_symbol_count / cross_seed_check_status` 这类数字化证据；该字段只做验收展示，不得驱动交易语义。当前它已纳入 `TradingPlanArtifact.validate_minimal()` 的最小契约校验，至少要求四类摘要和 `business_readout.headline / claim_boundary / next_focus` 结构稳定。
      - `phase25_verify_summary.offline_eval_verify_summary.by_trader.{trader}.business_readout` 自 2026-03-10 起纳入稳定读板约定：至少补 `headline / claim_boundary / next_focus`，可选补 `note`（例如 `window_end / 计划覆盖 / candidate vs equal_weight delta`）；该字段只用于回答“这个 trader 当前窗口是否真的比 equal_weight 更赚钱”，不得反向改写交易语义。
      - 自 2026-03-16 起，`phase25_verify_summary.offline_eval_verify_summary.by_trader.{trader}.evidence_snapshot` 可只读附带 `bucket_contract_found / seat_target_bucket_count / bucket_experiment_label / bucket_contract_summary_line`，且对应 `business_readout.note` 可追加同一句桶位身份证明。人话：这是给赚钱验收结果补“这轮到底用了几档动作桶”的身份证，专门防止把 `5/6/7/8` 桶实验结果混读；它只做解释，不得改变赚钱判断逻辑。
      - `D2-action` 开工后，若该 trader 已带内部动作空间身份证，`phase25_verify_summary.offline_eval_verify_summary.by_trader.{trader}.evidence_snapshot` 还可只读附带 `action_space_family / action_space_version / action_space_projection_mode / action_space_summary_line`，且对应 `business_readout.note` 可追加同一句动作空间身份证明。人话：以后看到某个 trader 更赚钱，不仅能知道它用了几档桶，还能知道它是不是已经切到更接近连续动作；这仍只做解释，不得改变赚钱判断逻辑。
      - 自 2026-03-16 起，若该 trader 已带桶位身份证，`offline_eval_verify_summary.by_trader.{trader}` 还可只读附带 `d1_v2_gate_decision / d1_v2_gate_summary_line`，用于回答“当前这套桶位是值得继续观察，还是应停止继续细桶并转 `D2-action` 评估”。该字段只做阶段路线判断，不得直接改变交易行为或 promotion 判定。
      - D1 新 observation 与 `phase25_verify_summary` 的边界（2026-03-13 起写死）：`latest_complete_trade_date / observation_preflight_status / d1_sector_moneyflow_* / d1_cyq_feature_*` 这类字段属于“训练输入是否真实接通”的上游证据，默认应放在 `training_evidence / learned_fields_summary / learned_fields_team_summary`；`phase25_verify_summary` 只负责回答“这些输入最终有没有转化成正式赚钱验收事实”，禁止在 `phase25` 中再复制一套第二读板字段名。
      - 人话：`learned_fields_team_summary` 回答“今天模型有没有真正看到 D 阶段新增信息”，`learned_fields_verify_summary` 回答“影子链路是否最小跑通”，`phase25_verify_summary` 回答“这套东西现在有没有在正式回放里体现出赚钱价值”；三层必须各说各话，不能混。
    - `rl_learning_fields_shadow_report_last.json` 的默认报告范围应统一覆盖 `stable / trend / opportunistic / explorer`，但展示时必须区分 `ready_for_learned_fields=true` 的最小 shadow 验收与 `blocked_recent_runs` 的受阻 run，禁止把“链路已产出 shadow”误写成“已通过赚钱业务验收”
    - 若存在学习字段，`diagnostics.learned_fields_summary` 至少还包含：`local_intended_target_position_before_position_sizing_count`、`local_urgency_before_rebalance_scheduler_count`、`training_reference_count`、`training_evidence_ready_count`、`shadow_symbol_count`、`technical_feature_snapshot_count`、`sector_feature_snapshot_count`、`sector_feature_snapshot_missing_count`。人话：不仅要知道今天吐了多少技术快照，还要知道其中多少票真的带上了板块背景、还缺多少。
    - 自 `2026-03-13` 起，`diagnostics.learned_fields_summary / learned_fields_team_summary` 还应继续稳定暴露 D1 observation 透明化计数：`d1_sector_moneyflow_snapshot_count / d1_sector_moneyflow_snapshot_missing_count / d1_cyq_feature_snapshot_count / d1_cyq_feature_snapshot_missing_count / d1_observation_context_ready_count / d1_preflight_success_count / d1_preflight_blocked_count / d1_preflight_reason_counts`。人话：不仅要知道“板块背景有没有”，还要知道“D 阶段新增 observation 到底是顺利接通，还是主要卡在 cyq 对齐、日期不齐、板块映射这类哪一种原因上”。

- 硬约束(业务+安全)
  - A-share long-only: `target_position >= 0` 且不得产生做空语义
  - CandidatePool is NOT an order list: 禁止把候选 symbol 列表静默等权变订单
  - Default/team plan rebalance (execution semantics): order builder must not emit sell-to-zero orders merely because a holding is absent from the new target. Holding liquidation must come from explicit upstream sell/reduce intent, such as `signal_action=sell` or `target_position=0`; explicit sell-to-zero orders may use simulated sell proceeds for subsequent buy sizing. Per-trader artifacts keep this same explicit-intent boundary to avoid duplicated liquidation.
  - TradingPolicy explicit-exit boundary: when upstream has already given an explicit held exit target (for example `signal_action=sell` or a held symbol with `target_position=0`), TradingPolicy MUST NOT re-grow that position via account-level carry-forward. Carry-forward is only allowed for holdings that truly have no upstream exit target that day.
  - TradingPolicy explicit-exit owner/readout boundary: when the final sell-to-zero still exactly matches the upstream explicit exit and TradingPolicy did not add any extra account-level rewrite, keep the upstream owner/readout; do not force `policy_scope=global`, and do not fabricate a TradingPolicy `override_reason`. This also applies when the row still carries stale positive `target_position` metadata but the explicit upstream exit semantics are `signal_action=sell`. Human read: account-level logic may respect the sell, but should not抢成自己的判断.
  - TradingPolicy explicit-held-semantic owner/readout boundary: when upstream has already given an explicit non-exit held semantic for an existing holding (for example `signal_action=hold/keep/reduce` or `seat_action_mode=held_keep/held_reduce`) but does not repeat `target_position`, TradingPolicy must treat the current holding as the upstream reference target for readout purposes. Do not rewrite it into `policy_scope=global` or a TradingPolicy `override_reason` unless some real account-level constraint later changes the target. Human read: explicit hold/reduce without a repeated numeric target is still upstream owner intent, not formal re-adding the position.
  - TradingPolicy stale-readout cleanup boundary: if the current TradingPolicy pass does not actually change the final target, any leftover `policy_scope=global`, `override_reason=trading_policy_*`, or old `carry_forward_age_detail` inherited from an earlier pass must be cleared from the row. Human read: no new account-level rewrite today means the row should not keep wearing yesterday's TradingPolicy badge.
  - TradingPolicy carry-forward readout boundary: if a holding is kept only because upstream provided no exit target that day, `override_reason` should read `trading_policy_hold_carry_forward_without_exit_signal`; do not read this as account-level bullish re-judgment or generic target raise.
  - TradingPolicy carry-forward audit boundary: current plans should also surface `diagnostics.trading_policy.effects.carry_forward_without_exit_signal_symbols/count` so reviewers can tell which held symbols were preserved purely by the “no upstream exit target” rule.
  - TradingPolicy carry-forward priority boundary: missing-signal carry-forward is a soft compatibility bridge, not a higher-priority target owner. When account-level gross exposure is tight and there are explicit current-day raw targets, carry-forward holdings must yield room before those explicit targets are silently squeezed out. Human read: old holdings may be temporarily preserved, but they cannot keep crowding out today's signed raw plan.
  - TradingPolicy no-signals apply boundary: on the canonical `default/team` generation path, if `team_signals` is empty, the mainline must emit `status=no_signals` before calling TradingPolicy. This is an actionless no-op boundary, not an account-level forced exit or liquidation decision. Human read: no new plan action today does not mean TradingPolicy decided to clear positions.
  - TradingPolicy gross-exposure readout boundary: if a target is cut only because the account-level gross exposure hard cap was exceeded, `override_reason` should read `trading_policy_target_gross_exposure_cap`; do not read this as a second strategy judgment about symbol quality.
  - TradingPolicy gross-exposure apply boundary: the gross exposure hard cap must behave as a neutral limiter, not a symbol re-selector. Preserve already-signed sells/reductions first; then, if only the buy side is too large, proportionally compress buy deltas; if the post-sell base itself is still above cap, proportionally rescale that base. Do not use `policy_entry_score` ranking to decide which symbol gets cut first.
  - TradingPolicy turnover-budget readout boundary: as of `2026-06-10`, the daily buy turnover budget is diagnostics-only on the formal path. Reviewers should read `diagnostics.trading_policy.effects.turnover_buy_budget_capped_symbols` plus `diagnostics.trading_policy.budgets.turnover_buy_budget_behavior_boundary`, not a rewritten formal `override_reason`. The daily sell turnover budget may still emit `trading_policy_turnover_sell_budget_cap` when it slows ordinary non-forced reductions; reviewers should also read `diagnostics.trading_policy.budgets.turnover_sell_budget_behavior_boundary` as the current execution-boundary statement. Do not read either budget diagnostic as upstream buy/sell intent being reversed.
  - TradingPolicy forced-sell priority boundary: upstream explicit exits (`signal_action=sell` or held rows with explicit `target_position=0`) and stop-loss forced sells must be accounted into `sell_forced`, and must not be proportionally scaled down by the regular `max_daily_turnover_sell` budget. The sell budget only caps non-forced regular reductions. Human read: once upstream has clearly said “exit this holding”, account-level pacing may slow other ordinary trims, but it must not leave the explicit exit half-done just because the normal sell quota is tight.
  - TradingPolicy final-reason ownership boundary: if TradingPolicy rewrites the final `target_position`, the final `override_reason` must also be rewritten to the matching TradingPolicy formal reason instead of inheriting a stale upstream seat/local reason. Human read: the last layer that changed the target owns the last reason shown to reviewers.
  - TradingPolicy generic override retirement boundary: as of `2026-06-04`, new plans must no longer emit generic `trading_policy_target_reduced / trading_policy_target_raised`. If a new plan still cannot map a changed target to an approved formal reason, it must emit `trading_policy_reason_unclassified_reduced / trading_policy_reason_unclassified_raised` and surface the symbol in diagnostics for audit. Human read: generic “target up/down” is no longer an acceptable normal-form explanation for current formal behavior.
  - TradingPolicy idle-cash readout boundary: if `idle_cash_deployment` sees zero upstream buy delta, diagnostics should say `reason=no_upstream_buy_intent` rather than `base_buy_budget_sufficient`. Human read: the relaxer never entered because there was nothing to buy, not because it silently approved extra buying power.
  - Effective-generation-limits boundary: `generation_limits` / `_compute_effective_generation_config_for_day()` may derive only account-level budgets such as `target_gross_exposure_effective` and `max_orders_per_trader_effective` from `market_env + TradingPolicy params`; it must not directly rewrite symbol-level `target_position`, and must not become a second formal target-owner path that bypasses `apply_trading_policy`. Human read: this layer may answer “how much total risk/order capacity is allowed today”, but not “which exact symbol target should change”.
  - 影响交易行为的 gate enforce 必须先有离线对照证据(参见 TradeGate 进化路径); Phase B3 默认仍以 facts/preview 为主

- B3-2 实施约束(强约束, 防脑裂)
  - 本地数据优先: TeamDecisionCoordinator 生成 signals 时应优先尝试读取本地 OHLCV(通过 UnifiedDataManager 等本地数据层)
  - 可观测降级(当前约束, 以 tests/业务语义为准):
    - 若本地行情缺失/无法加载且无法得到可回放的 trader signals，必须 fail-fast 输出 `no_trader_signals`（或等价原因），不得从候选分数“合成看起来可交易”的 signals/订单。
    - 允许的降级仅限“facts-only/diagnostics 维度”（例如写入缺失原因、覆盖范围、证据字段），不得静默扩大交易行为。
  - 规模治理: 每个 trader 的最终可执行订单上限由配置约束(默认 0-3)；候选评估上限(例如 top-N 候选)仅用于控制本地读取成本, 不等价于“订单数量”
  - monkeypatch/导入面稳定性(工程约束):
    - tests 大量通过 `zservices.trading.trading_plan_generation_service` 进行 monkeypatch；因此该模块是唯一稳定 patch surface。
    - 下沉到 `trading_plan_generation_service_modules/` 的实现必须在函数体内 runtime-bind 依赖（从 canonical 模块取符号），避免 import-time 静态绑定导致 patch drift。

  - 双层仲裁语义(长期最优, 但必须渐进)
    - Layer-1(宏观/中观): 基于 market env + 历史离线评估证据推导 risk budget / trader weights
    - Layer-2(微观): 基于 portfolio/执行可达性做冲突解决与订单生成(复用 `zservices/trading` 正式计划生成、订单构建和仓位治理服务)
      - 说明: 允许复用历史 DoubleLayerArbitrator 的“分层仲裁思想”（legacy 代码已删除），但任何复用必须先对齐输入/输出契约并受测试保护。

13. 训练/优化/回测验证（Phase C, 强约束）

目标：补齐系统“自进化能力”的可落地闭环，但必须遵守：本地 SSOT、可回放证据、发布级晋升、
不污染生产交易语义。

- 分层边界（强约束）
  - 训练/优化/回测是“证据链路 + 产物链路”，默认不直接影响生产交易行为。
  - 任何会影响生产交易行为的变更，只允许通过 `preview -> governed_artifacts -> enforce`
    三阶段推进，并要求离线对照证据充分 + 人工 ack；禁止 UI/运行时开关自动晋升/回滚。
    - 例外（paper lane）：允许基于周末证据任务自动落地到 `runtime_data/paper_active/`（可审计/可回滚，且不改写 git 跟踪配置）。这些产物只属于 paper / 研究态；正式 `default/team` 不得自动消费该路径。

- 数据真实性与随机性政策（强约束）
  - 禁止：在训练/评估/回测中生成“合成行情/合成基本面/随机收益率”作为事实输入（`tests/` 里的合成
    数据仅限机制验证，不得落盘/不得被 UI 展示/不得进入训练样本与生产链路）。
  - 允许：训练算法内部使用随机性（采样/探索/初始化），但必须满足“可复现”：
    - seed/超参/数据窗口/特征版本/代码版本（git hash）必须写入训练 run 的 manifest（SSOT）。
    - 任何随机性不得渗透到生产计划生成链路（production plan 必须确定性，除非显式以 SSOT 记录的 governed 产物输入）。

  - 训练与评估 SSOT（强约束）
    - 训练历史：`runtime_data/training_history.json`；训练 run 产物：`runtime_data/training_runs/<run_id>/`。
    - `opportunistic` 正式口径：`PPO-only`；`A2C`、历史 `run_shadow_paper_window.py`、`runtime_data/tmp/opportunistic_algo_longcmp_*/` 一次性过程文件都不再是正式入口。
    - 研究回放必须用独立 `runtime_channel` 和独立输出目录，不能污染正式 `latest/history/manifest`。
  - RL 训练安排统一契约（自 `2026-03-17` 起）
    - `formal_repeat_runs / smoke_repeat_runs / repeat_seed_stride`、`formal_repeat_selection_mode / smoke_repeat_selection_mode` 仍是正式 repeat 契约。
    - `new_pool / same_pool` 只表示候选池复用方式；第 1 轮固定 `new_pool`，第 2 轮起才允许 `same_pool`，且正式推荐口径仍是 `formal_repeat_runs>=2` 时优先 `same_pool`。
    - `tools/run_rl_training_from_schedule.py` 与 scheduler 必须共用同一 repeat 语义，正式 batch 成功后只触发 1 次 `training_post_eval`；读取 `runtime_data/tmp/` 临时 schedule 需显式 `--allow-diagnostic-schedule`。
    - preflight 只允许修正同一个 `latest_window_end` 的正式 plan 输入，不得批量刷新历史窗口或写任何 latest/history/manifest 指针。
    - batch 结果保留旧 `result` 字段，同时允许补 `repeat_results / repeat_summary / rl_training_repeats / rl_training_repeat_summary`。
  - RL 晋级比较口径补充（自 `2026-04-12` 起）
    - `compare_score_weights.profitability` 当前正式优先读 `rolling_20d_profitability_after_fee_p50`，其次 `rolling_20d_profitability_after_fee.mean`；缺失再回退 `profitability_after_fee` 与 `profitability_mean`；可新增 `profitability_metric_used`。
  - 离线评估报告：`runtime_data/trading_plan_offline_eval_last.json`（+ history）。
    - 正式回放固定 `official`，研究回放必须用独立 `runtime_channel`；`trace_id / parent_trace_id` 原样保留，避免研究任务和正式任务混串。
    - A4 / Phase B / Raw snapshot 只保留事实摘要和硬门禁用途：`inputs.team_arbitration_weight_policy_compare`、`inputs.plan_diagnostics_window_end.by_trader.default.diagnostics.team_account_exposure_summary`、`runtime_data/raw_snapshot_coverage_last.json` 等字段只做读板与门禁，不回写交易语义。
  - TradingPolicy 调参报告：runtime_data/trading_policy_tuning_last.json（+ history，facts-only：综合评分网格扫描；不自动修改生产参数）。
    - 目标（人话）：把“更敢买/更少留现金/更容易入场”的候选参数做事实对照，输出 best 候选与 baseline(0,1,0) 的对照证据，供 Gate/灰度链路消费。
    - 必含字段（v1；字段语义一旦发布不得改写；只允许新增字段）
      - 元信息：`run_id`、`generated_at`、`window_end`、`facts_only`
      - 输入摘要（防口径分叉/可复盘复现）：`inputs.window_start`、`inputs.window_end`、`inputs.horizon_trading_days`、`inputs.universe_size`
      - 网格配置（避免“27 候选到底是什么”说不清）：`inputs.tuning_grid_options.*` 与 `inputs.tuning_grid_n_candidates_effective`
        - `inputs.tuning_grid_options.cash_shift_options`
        - `inputs.tuning_grid_options.turnover_scale_options`
        - `inputs.tuning_grid_options.entry_delta_shift_options`
        - `inputs.tuning_grid_options.drawdown_penalty`、`inputs.tuning_grid_options.turnover_penalty`
        - `inputs.tuning_grid_options.max_candidates`
      - 结果字段族：`results[]`（候选指标、换手、现金利用率）+ `best`（最佳候选）
  - TradingPolicy 调参预览门禁（fix-RL-1 Phase 1.6；monitoring-only）
    - SSOT：`runtime_data/trading_policy_tuning_gate_preview_last.json`（+ history，facts-only：把 tuning 结果 + RootCause 证据合并为“可决策预览”；不自动改写生产配置/参数）
    - 目标（人话）：回答“是否太保守导致不赚钱/是否值得更激进/是否能推进到更强但更贵的自动化方案”。
    - 必含字段（v1；字段语义一旦发布不得改写；只允许新增字段）
      - 元信息：`schema_id`、`generated_at`、`facts_only`、`monitoring_only`
      - 证据：`evidence.tuning.best_candidate.*`、`evidence.rootcause.policy_ratio_after_over_before_p50_b`
      - 决策：`decision.recommended_next_action`、`decision.gate.*`（包含阈值与布尔判断）
      - 解释：`reason_human`、`reason_metrics.*`（数字化）
  - TradingPolicy 链路证据：`runtime_data/trading_policy_chain_last.json`（+ history，facts-only：串联 offline_eval/tuning/auto_evolution/paper_active，确保参数落地可追溯、可回放）。
  - 周评审一键治理回执：`runtime_data/weekly_governance_review_last.json`（+ history，facts-only：聚合指向 MarketEnv 校准策略 / walk-forward 治理统计 / TradingPolicy tuning；不自动改写生产配置/权重）。
    - 市场广度三源交叉摘要（facts-only）：
      - `results.market_breadth_crosscheck`
      - source：`runtime_data/market_breadth_daily_last.json` 或同日 `runtime_data/market_breadth_daily_history/*.json`
      - 语义约束：只允许展示 `status / crosscheck_signal / risk_note / index_direction / sector_direction / stock_direction / breadth / health_state / source_path / no_behavior_change`；不得自行重算市场广度，不得把 `YELLOW/RED/DIVERGENT` 解释成硬门禁，不得改写 TradingPolicy tuning、Team/default 权重、PositionSizing、selector registry、RL 或订单仓位。
    - MarketEnv 验证闭环摘要（facts-only）：
      - `results.market_env_validation`
      - `artifacts.market_env_validation_last`
      - `summary` 当前除 `semantic_agreement_rate_mean / turn_capture_rate_mean / low_confidence_*` 外，还必须允许扩展 `calibrated_low_confidence_rate_mean / confidence_ece_proxy_mean / confidence_overconfidence_rate_mean / confidence_underconfidence_rate_mean`。
      - `by_index_symbol.{symbol}.confidence_calibration` 当前允许输出 `target_definition / sample_count / ece_proxy / brier_proxy / calibrated_low_confidence_rate / overconfidence_rate / underconfidence_rate / bins[]`。
      - 语义约束：这些字段只回答“分数有没有说真话、低置信度是不是被误伤”，不得反向改写训练置信度、交易计划或正式 latest pointer。
  - `market_env_validation.weak_supervision_label_candidate_review` 只允许作为第一性原理弱监督标签候选审计：候选版本固定写出 `market_env_weak_supervision_kline_rules_v1`、`first_principles_kline_weak_label_readonly`、`probability_top1_label_agreement_rate / probability_top1_label_mismatch_rate / probability_top1_label_top_mismatches / run_lengths / turn_capture / future_performance_by_environment / training_alignment_check / must_not_read_as`；`future_performance_by_environment` 的分组标签必须来自 `probability_top1_label`，不得恢复 `current_label_* / market_environment` validation-only 兼容别名；跨指数汇总也只输出 `probability_top1_label_*` 和 `top_probability_top1_vs_weak_label_mismatches`。人话：它只是回答“未来如果重建标签，K 线规则候选长什么样、和概率 Top1 单标签读法差多少”，不得改正式 `market_environment`、训练 target、RL observation/reward/action/label、订单、仓位或 Team Gate。
  - `market_env_validation.market_env_label_candidate_paired_review` 只允许作为标签候选配对 no-write 审计：固定比较 `probability_top1_label_current_readonly / first_principles_kline_weak_label_readonly / first_principles_kline_weak_label_turn_guarded_smoothing_readonly`，迁移期可保留 `current_market_env_label` 作为 validation-only 兼容候选别名；输出 `candidate_consensus / metric_delta_vs_current / turning_delta_vs_current / weak_label_turn_miss_rootcause_review / weak_turn_guarded_smoothing_summary / decision_read / must_not_read_as`。人话：它只回答“候选是否更准、更稳、更不漏拐点”；候选评审必须采用主目标 + 安全底线，若候选只是更平滑但转折捕获安全底线被打破，必须停止在只读评估层，不得进入训练或交易。
  - `weak_label_turn_miss_rootcause_review` 固定用于解释弱监督候选为什么漏拐点：至少输出 `rootcause_counts / top_rootcause / turn_rows / ai_read`。若主因集中在 `neutral_bucket_masks_transition` 或 `volatility_or_low_vol_bucket_masks_transition`，说明单一阶段标签正在遮蔽趋势转折，下一步只能拆 `transition_axis_weak_label_readonly` 做只读评估，禁止继续把拐点职责塞进单一 market_environment 标签后直接训练。
  - `market_env_validation.transition_axis_weak_label_review` 固定为变盘风险只读轴：版本固定 `transition_axis_weak_label_v1`，至少输出 `axis_id / axis_version / transition_risk_rate_mean / turn_capture_rate_mean / turn_false_positive_rate_mean / low_confidence_rate_within_transition_mean / component_counts / denoise_policy_review / by_index / must_not_read_as`。人话：它只回答“哪些日子像临近变盘或状态切换”，不得替换正式 `market_environment`，不得接训练 target、RL observation/reward/action/label、订单、仓位或 Team Gate；若误报率过高，只能继续只读降噪和解释。
    - `denoise_policy_review` 只能作为同一 transition 轴下的只读策略对照，不得新建第二套 MarketEnv 主链。至少比较 `raw_or_v1 / quorum_2_components / strong_or_confirmed_v1 / strict_3_components / trend_cross_or_quorum_3_v1`，输出每个策略的 `transition_risk_rate / turn_capture_rate / turn_false_positive_rate / missed_count / false_positive_count`；推荐策略只能写成 `recommended_readonly_policy`；`transition_confirmation_condition_read` 只能把原始早预警、推荐确认条件和更严格确认条件的炒股代价读出来，用于判断“减少无效报警会不会牺牲 1-3 日变盘捕捉”，其中 `formal_blocker_read` 只能复用同次策略指标和误报画像，说明阻断正式化的原因是误报仍高、转折捕捉损失、低波低置信边界、单组件噪音还是证据不足；不得改变正式标签、训练 target、RL、交易或仓位行为。
    - `denoise_policy_review.false_positive_profile` 固定为 P8.2 误报样本画像，只能基于当日/过去事实解释推荐只读策略误报来源；画像误报定义必须显式写成 `profile_false_positive_definition=predicted_transition_outside_actual_turn_tolerance_window`，并同时保留 `evaluation_false_positive_count` 以避免和 `_evaluate_turn_points` 的“一对一匹配后多余预测”口径混淆；至少输出 `profile_policy_id / false_positive_count / false_positive_rate_within_policy / top_component_combinations / component_counts / probability_top1_label_distribution / semantic_proxy_environment_distribution / market_volatility_state_distribution / low_confidence_rate / ma_gap_only_rate / rsi_shock_only_rate / no_strong_component_rate / ai_read / must_not_read_as`；不得恢复 `market_environment_distribution` validation-only 兼容别名。禁止用未来收益回撤反向定义当天转折，也禁止把画像结论接入训练、RL 或交易。
    - `denoise_policy_review.low_volatility_low_confidence_boundary_review` 固定为 P8.3 低波低置信边界只读复核：只允许基于推荐只读策略的误报样本，检查 `probability_top1_label=low_volatility`、`market_env_confidence < low_confidence_threshold`、`market_volatility_state=medium` 和语义代理分歧是否集中；至少输出 `review_version / source_policy_id / false_positive_scope / sample_count / low_volatility_share / low_confidence_share / medium_volatility_share / low_volatility_low_confidence_medium_count / low_volatility_low_confidence_medium_share / probability_top1_label_distribution_within_boundary / semantic_proxy_distribution_within_boundary / component_counts_within_boundary / axis_routing_read / recommended_next_step / must_not_read_as`；`axis_routing_read` 只能把该误报边界分流为置信稳定轴、波动轴、趋势语义边界或继续转折确认条件治理，不得直接改阈值、标签、训练、RL、交易或仓位；不得恢复 `market_environment_distribution_within_boundary` validation-only 兼容别名。人话：它只判断误报是否应回到概率 Top1 低波边界/置信度校准，不允许直接调仓、下单、训练或改变正式 MarketEnv 标签。
  - `market_env_validation.market_env_axis_accuracy_priority_review` 固定为五轴缺口优先级只读读板：来源只能复用同一次 validation 的 `summary / market_state_axis_review / multi_index_axis_consensus_review / transition_axis_weak_label_review / confidence_system_review / low_volatility_*`，至少输出 `review_version / apply_path / facts_only / axis_rows / priority_order / recommended_next_axis / formal_consumers / shadow_or_research_consumers / must_not_read_as`。人话：它只回答“趋势、波动、位置、转折、置信稳定这五个轴哪个最该先修、哪些只能 research-only”，不得新增正式 latest/history/manifest，不得接 RL observation/reward/action/label、订单、仓位或 Team Gate。
  - `market_env_validation.market_state_axis_review` 固定为五轴事实拆解只读读板：`trend_direction_axis` 只输出 `probability_top1_label / probability_top1_label_run_length_days`，不得恢复 `market_environment / current_label_run_length_days` validation-only 兼容别名；`trend_quality_axis` 只输出 `semantic_proxy_matches_probability_top1_label`，不得恢复 `semantic_proxy_matches_current_label` 兼容别名；`recent_probability_state_read` 只能复用逐行 `probability_distribution` 与当日/过去 1-3 日转折事实，输出近期概率均值、概率 Top1 持续性和 1-3 日转折风险读法，不得新增第二套市场状态字段；`probability_state_transition_responsibility_read` 必须固定职责分工：`probability_distribution / probability_top1_label` 只读主状态和持续性，`transition_axis` 只读 1-3 日变盘风险，不得互相替代。人话：它只把“最近一段时间主要是什么市场、最近 1-3 天是否开始变盘”读成概率市场的解释层，不得改 daily facts、训练 target、RL、交易、仓位或 Team Gate。
  - `market_env_validation.recent_probability_state_no_write_evaluation_review` 固定为近期概率市场读法的 no-write 汇总验收：来源只能复用同一次 validation 的 `by_index_symbol.*.market_state_axis_review.recent_probability_state_read / summary / transition_axis_weak_label_review / confidence_system_review`，至少输出 `review_version / apply_path / facts_only / status / metric_read / by_index / usefulness_read / formal_consumers / must_not_read_as`。人话：它只判断“近期概率状态 + 1-3 日转折风险”是否有助于解释短状态段、转折捕获、误报率和 ECE；不得新增第二套市场状态，不得生成训练样本、不得改模型、不得接 RL、交易、仓位或 Team Gate。
  - `market_env_validation.market_env_five_axis_acceptance_review` 固定为 MarketEnv 五轴准确率总验收只读读板：来源只能复用同一次 validation 的 `summary / market_env_axis_accuracy_priority_review / market_env_trend_transition_mainline_review / confidence_stability_axis_funnel_review / location_axis_standalone_validation_review / market_sector_state_framework_review`，至少输出 `review_version / apply_path / facts_only / status / acceptance_axis_rows / acceptance_summary / sector_env_boundary / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只回答“趋势、波动、位置、转折、置信稳定五个轴当前是否把市场状态说清楚、准不准、稳不稳”，不得用最终赚钱结果替代本层准确性验收，不得新增正式 latest/history/manifest，不得接 RL observation/reward/action/label、订单、仓位或 Team Gate；SectorEnv 只能作为 governed-safe 边界内的旁证，不能伪造旧历史板块状态。
  - `market_env_validation.market_sector_state_framework_review` 固定为市场/板块五轴旁证只读读板：`market_state_axes_by_index` 必须优先输出 `probability_top1_label`，迁移期可保留 `market_environment` 作为 validation-only 兼容别名；不得把 SectorEnv 旁证、市场宽度或旧文本标签接入正式训练、RL observation、交易、仓位或 Team Gate。
  - `market_env_validation.four_weak_axis_evaluation_method_review` 固定为趋势、波动、转折、置信稳定 4 个较差轴的评价口径只读复核：来源只能复用同一次 validation 的 `market_env_axis_accuracy_priority_review / market_env_five_axis_acceptance_review / confidence_probability_flatness_calibration_review / transition_axis_miss_false_positive_profile_review / market_env_four_axis_boundary_candidate_review`，至少输出 `review_version / apply_path / facts_only / status / axis_method_rows / confidence_uncertainty_read / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只判断当前 4 轴评价方式是否合理、哪些指标是在评价“错误”、哪些是在评价“合理不确定”，不得改变训练 target、标签、模型、RL observation、交易、仓位或 Team Gate。
  - `market_env_validation.market_env_input_probability_consistency_review` 固定为 MarketEnv 输入数据可靠性、概率市场状态和下游消费一致性只读复核：来源只能复用同一次 validation 的 `inputs / source_traceability_gap_review / confidence_system_review / axis_observation_candidate_spec_review / market_env_model_label_repair_design_review` 以及概率 14 字段契约，至少输出 `review_version / apply_path / facts_only / status / input_data_lineage / probability_state_contract_read / downstream_consumption_read / consistency_gaps / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只回答“原始历史数据、加工特征、概率分布、单标签、置信度、RL/LGBM 消费是否前后一致”；不得改变 daily facts、训练、标签、交易或仓位。
  - `market_env_validation.market_env_axis_probability_contract_design_review` 固定为 MarketEnv 概率状态与单标签状态统一方向的只读契约设计：来源只能复用同一次 validation 的 `market_env_input_probability_consistency_review / market_env_axis_accuracy_priority_review / axis_observation_candidate_spec_review / probability_top1_label_semantic_boundary_candidate_review`，至少输出 `review_version / apply_path / facts_only / status / current_dual_expression_read / canonical_contract_direction / migration_impact_read / phased_migration_plan / acceptance_before_any_formal_change / formal_consumers / must_not_read_as`。人话：它只回答“未来是否应统一为概率分布 + 五轴事实为主、单标签为派生兼容视图”，不得修改 daily facts schema、正式 RL observation、LGBM 特征、训练 target、标签映射、交易、仓位或 Team Gate。
  - `market_env_validation.market_env_probability_observation_candidate_rows_review` 固定为未来“概率市场为主、单标签仅兼容对照”的 observation 候选行只读读板：来源只能复用同一次 validation 已加载的 `frames_by_symbol`、逐行 `market_env_probability_distribution_json / probability_distribution`、当日或过去事实字段 `market_env_confidence / market_trend_direction / market_volatility_state / drawdown_from_60d_high / rally_from_60d_low` 以及只读契约 `market_env_axis_probability_contract_design_review / axis_observation_candidate_spec_review`，至少输出 `review_version / apply_path / facts_only / status / candidate_contract / coverage_read / sample_rows / legacy_label_usage / offline_ablation_plan / formal_consumers / must_not_read_as`；`legacy_label_usage` 必须写明 `probability_top1_label_used_for_validation_comparison=true`、旧标签文本不再输出到候选行；历史 `market_environment` 只能作为内部 validation-only 兼容对照来源，不得作为输出字段恢复。人话：它只展示未来若取消标签市场主入口，概率向量 + 五轴事实候选输入大概长什么样；不得改正式 observation、训练、LGBM、交易、仓位或 Team Gate。
  - `market_env_validation.market_env_probability_vs_label_offline_ablation_design_review` 固定为概率市场候选输入 vs 当前标签输入的轻量离线消融设计只读读板：来源只能复用同一次 validation 的 `market_env_probability_observation_candidate_rows_review / market_env_axis_probability_contract_design_review / four_weak_axis_evaluation_method_review / market_env_five_axis_acceptance_review / axis_observation_candidate_spec_review`，至少输出 `review_version / apply_path / facts_only / status / comparison_contracts / main_axis_goal / metric_plan / safety_floor / data_readiness / promotion_gate_read / formal_consumers / must_not_read_as`。人话：它只说明后续应如何比较当前 6 字段标签输入和“概率向量 + 五轴事实”候选输入；不得启动训练、不得导出训练数据、不得改正式 observation / LGBM schema / 标签映射 / 交易 / 仓位 / Team Gate。
  - `market_env_validation.market_env_probability_vs_label_offline_ablation_readout_review` 固定为概率市场候选输入 vs 当前标签输入的 no-write 代理消融读板：来源只能复用同一次 validation 已加载的 `frames_by_symbol`、逐行概率向量、`semantic_proxy_environment / market_volatility_state / market_env_confidence / probability_top1_label` 和设计读板 `market_env_probability_vs_label_offline_ablation_design_review`，至少输出 `review_version / apply_path / facts_only / status / baseline_probability_top1_metrics / candidate_probability_metrics / metric_delta_rows / verdict / formal_consumers / must_not_read_as`；迁移期可保留 `baseline_label_metrics` 作为兼容别名。人话：它只用现有 validation 数据计算轻量可比代理指标，判断概率市场候选是否值得进入隔离离线实验；不得把结果写成训练数据、不得启动训练、不得改正式 observation / LGBM schema / 标签映射 / 交易 / 仓位 / Team Gate。
  - `market_env_validation.probability_market_unification_migration_audit_review` 固定为“概率市场统一表达、标签市场退役”的迁移影响面只读审计：来源只能复用同一次 validation 的 `market_env_axis_probability_contract_design_review / market_env_probability_observation_candidate_rows_review / market_env_probability_vs_label_offline_ablation_readout_review` 和已冻结代码契约事实 `removed_legacy_market_env_numeric_contract`，至少输出 `review_version / apply_path / facts_only / status / target_contract / active_legacy_label_consumers / deletion_batches / migration_blockers / formal_consumer_migration_and_label_deletion_design / unification_closure_audit / recommended_next_step / formal_consumers / must_not_read_as`。`unification_closure_audit` 必须回答：概率字段生产是否已存在、字段顺序/缺失/fail-closed/manifest 留痕是否齐、仍有哪些消费者读标签、哪些旧字段必须保留、完成概率表达统一的最小验收清单；其中 `validation_only_legacy_alias_closure_checklist` 必须只读复核概率 Top1 主读法、旧字段 alias-only、正式消费者为空、无训练/交易行为变化、物理删除已执行。自 batch 1.1 起，`probability_label_order_contract` 固定当前 active MarketEnv 模型概率类顺序为 `high_volatility / low_volatility / trend_up / trend_down / neutral`，并要求未来 manifest 写入 `market_env_probability_label_order`；`probability_missing_policy_contract` 固定概率缺失后不得 silent fallback 成标签市场，迁移后消费者只能 fail-closed 或显式写 `probability_distribution_missing`；`probability_manifest_readout_trace_contract` 固定未来 manifest/readout 最小留痕为 `probability_distribution_source_column / probability_distribution_available_rate / market_env_probability_label_order / probability_missing_policy_id`，但当前只定义契约，不写正式 manifest/readout；`legacy_consumer_migration_audit` 必须列出 RL observation、LGBM/选股特征、选股质量切片、交易计划读板、测试/文档锁等仍读标签字段的消费者，并明确当前只允许标记 legacy compatibility，不得迁移正式消费者；`legacy_compatibility_marking_contract` 固定这 5 类消费者已只读标记为 `legacy_compatibility_marked_readonly`，该标记不改变行为、不迁移消费者、不允许删除字段。自 batch 1.2 起，读板必须区分 `expression_contract_unified=true` 与 `formal_consumers_migrated=false`：概率主表达契约完成后可恢复 MarketEnv 五轴准确性改善，但不得据此迁移 RL/LGBM/选股/交易计划消费者，也不得删除标签兼容字段。自 batch 2 design 起，`formal_consumer_migration_and_label_deletion_design` 必须输出 RL observation、LGBM/选股特征、选股质量切片、交易计划读板、测试/文档锁 5 个迁移批次，且所有批次默认 `can_execute_now=false`；物理删除旧标签字段必须等待所有正式消费者完成版本化迁移、manifest 留痕、rollback 到 `d1_observation_v9_sector13` 可用、主链 Docker 边界测试通过，并确认无 active formal consumer 导入 `removed_legacy_market_env_numeric_contract` 或读取 `removed_legacy_market_env_numeric_field`。`batch_2a_rl_observation_probability_schema` 必须先输出 `rl_observation_probability_schema_precheck`：候选 schema 暂定 `d1_observation_v10_marketprob5_axisfacts_candidate`，候选字段只允许来自 `market_env_probability_distribution_json` 展开的 5 类概率、概率诊断和 validation-only 五轴事实草案；该 precheck 只定义 schema/manifest/rollback，不得注册 runtime profile、不得启动训练、不得切正式 RL、不得删除 legacy 6 字段。`tools/diagnostics/build_market_env_validation.py --write-rl-observation-probability-candidate-export` 只允许显式写 `runtime_data/tmp/rl_observation_probability_candidate/*` 候选展开样本，输出 `rl_observation_probability_candidate_export_v1`；该样本不得读作训练数据、正式 observation、runtime profile、正式切换或字段删除证据。`market_env_validation.rl_observation_probability_vs_legacy_offline_ablation_design_review` 固定为 batch 2a 的隔离离线消融设计读板：来源只能复用同一次 validation 的 `probability_market_unification_migration_audit_review.formal_consumer_migration_and_label_deletion_design.rl_observation_probability_schema_precheck`、`market_env_probability_observation_candidate_rows_review.coverage_read` 和 exporter 契约 `rl_observation_probability_candidate_export_v1`，至少输出 `review_version / status / source_export_version / baseline_contract / candidate_contract / comparison_metrics / safety_floor / next_step / formal_consumers / ready_for_runtime_profile / ready_for_training_run / must_not_read_as`；它只比较旧 6 字段与概率 14 字段的覆盖率、缺失率、维度稳定、label 顺序、rollback 和四弱轴预期解释收益，不得读取为训练数据、runtime profile、正式 RL 切换、交易决策、仓位信号或 Team Gate。`market_env_validation.rl_observation_probability_vs_legacy_offline_ablation_readout_review` 固定为 batch 2a 的 no-write 代理结果读板：来源只能复用同一次 validation 的 RL 专用设计读板、通用 `market_env_probability_vs_label_offline_ablation_readout_review` 和候选 coverage，不新增训练数据集；至少输出 `review_version / status / baseline_contract / candidate_contract / observation_proxy_metrics / proxy_metric_delta_rows / verdict / safety_floor / formal_consumers / ready_for_runtime_profile / ready_for_training_run / must_not_read_as`，且 verdict 只能说明“是否值得进入隔离离线实验”，不得解释为正式 ablation 结果、训练数据已生成、正式 RL observation 已切换或旧字段可删除。人话：它只回答哪些标签市场契约/代码/测试/文档可以清、哪些仍被正式消费者阻塞、统一概率表达还差什么；不得在本读板内删除字段、改 schema、启动训练、迁移消费者或改变交易/仓位/Team Gate。
  - `market_env_validation.location_axis_standalone_validation_review` 固定为位置轴独立历史验证只读读板：来源只能复用同一次 validation 已合并的 `frames_by_symbol` 里的当日/过去事实字段 `drawdown_from_60d_high / rally_from_60d_low / probability_top1_label / market_environment / market_trend_direction / market_volatility_state`，以及仅用于历史验证的 `future_20d_return / future_20d_max_drawdown`；至少输出 `review_version / apply_path / facts_only / status / bucket_definition / bucket_rows / by_index / stability_read / formal_consumers / must_not_read_as`；`bucket_rows / by_index` 只输出 `probability_top1_label_distribution`，不得恢复 `market_environment_distribution` validation-only 兼容别名。人话：它只回答“高位、低位、深回撤、强反弹、中间位置这些分桶，后面 20 日收益和回撤有没有稳定分层”，future 字段必须标记为 `validation_only`，不得反向定义当天位置，不得新增正式 latest/history/manifest，不得接 RL observation/reward/action/label、订单、仓位或 Team Gate。
    - `stability_read` 必须包含年度/跨指数稳定性复核：至少输出 `target_bucket_id / cross_index_rows / calendar_year_rows / deep_drawdown_positive_delta_index_count / deep_drawdown_positive_delta_year_count / stable_across_index / stable_across_year / stable_enough_for_rl_observation / blocker_reasons`。人话：即使全样本里 `deep_drawdown` 看起来有收益优势，也必须确认不是单一年份或单一指数撑出来；未通过时只能 research-only。
  - `market_env_validation.market_env_trend_transition_mainline_review` 固定为五轴主线回收后的趋势轴与转折轴只读复核：来源只能复用同一次 validation 的 `summary / market_env_axis_accuracy_priority_review / transition_axis_weak_label_review / market_sector_state_framework_review / multi_index_axis_consensus_review`，至少输出 `review_version / apply_path / facts_only / status / focus_axis_rows / market_sector_boundary / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只回答“市场趋势方向是否准、转折是否漏报/误报、SectorEnv 能否作为 governed-safe 旁证”，不得继续扩写低波子桶，不得改正式标签、训练 target、RL、交易、仓位或 Team Gate。
  - `market_env_validation.trend_axis_semantic_mismatch_window_review` 固定为趋势轴语义错配按指数/窗口只读复核：来源只能复用同一次 validation 的 `by_index_symbol.*.market_state_axis_review.historical_window_stability / multi_index_axis_consensus_review / market_env_trend_transition_mainline_review`，至少输出 `review_version / apply_path / facts_only / status / window_focus_rows / top_mismatch_pairs / by_index / recommended_next_step / formal_consumers / must_not_read_as`；窗口与 `semantic_mismatch_fact_profile` 必须输出 `probability_top1_label_distribution`，不得恢复 `market_environment_distribution` validation-only 兼容别名。人话：它只回答“哪些指数、哪些 60/120/252 日窗口、哪些概率 Top1 与 K 线语义代理组合导致趋势轴不准”，不得修改正式标签、训练 target、RL、交易、仓位或 Team Gate。
  - `market_env_validation.trend_axis_top_mismatch_window_sample_review` 固定为趋势轴最高错配窗口样本只读复核：来源只能复用同一次 validation 的 `frames_by_symbol` 与 `trend_axis_semantic_mismatch_window_review.window_focus_rows`，至少输出 `review_version / apply_path / facts_only / status / focus_pair_rows / sample_rows / recommended_next_step / formal_consumers / must_not_read_as`；`focus_pair_rows / sample_rows` 只输出 `probability_top1_label`，不得恢复 `market_environment` validation-only 兼容别名。人话：它只抽样解释最高错配窗口内 `trend_down -> high_volatility`、`low_volatility -> neutral` 等组合的当天事实，不得用未来收益回撤反向定义标签，不得接训练、RL、交易、仓位或 Team Gate。
  - `market_env_validation.direction_axis_shadow_candidate_review` 固定为方向轴 K 线代理 shadow 候选只读读板：来源只能复用同一次 validation 的 `frames_by_symbol`、正式 `market_env_daily_facts` 概率方向轴字段和本地指数 K 线；候选 `direction_axis_kline_proxy_shadow_v1` 只能用当日及过去 K 线生成 `trend_up / trend_down / neutral`，规则为 MA20/60/120 排列、MA60 斜率、close 相对 MA20 与中性区间；至少输出 `review_version / apply_path / facts_only / status / candidate_definition / baseline_formal_direction_read / shadow_candidate_read / candidate_minus_formal / by_index / future_fields_usage / acceptance_before_any_training_change / recommended_next_step / formal_consumers / must_not_read_as`。`future_5d/10d/20d` 只能用于 validation-only 方向匹配复核，不得反向定义当天标签；该读板不得写正式 latest/history/manifest，不得改 label_mapping、训练 target、模型、采样、RL observation/reward/action/label、交易、仓位或 Team Gate。人话：它只回答“如果把方向轴先按明确 K 线事实读，会不会比当前聚类映射更像当前市场方向、是否值得进入 shadow-only 训练/标签对照”。
  - `market_env_validation.confidence_improvement_feasibility_review` 固定为“单独提高 MarketEnv 置信度是否可行”的只读复核：来源只能复用同一次 validation 的 `frames_by_symbol / direction_axis_shadow_candidate_review / market_env_daily_facts` 两轴置信与本地指数 K 线；至少输出 `review_version / apply_path / facts_only / status / current_read / correlation_read / bucket_review / route_assessment / direction_shadow_candidate_delta / verdict / recommended_next_step / formal_consumers / must_not_read_as`。它只能判断 `score_calibration_only / probability_sharpening_or_temperature_only / label_or_model_repair_then_calibration` 三条路线的证据强弱，不得修改置信阈值、行为门禁、模型、label_mapping、训练 target、RL、交易、仓位或 Team Gate。人话：它防止把“分数低”误读成“直接把分数调高就好”；置信度只能反映能力，不能替代能力。
  - `market_env_validation.probability_top1_label_semantic_boundary_candidate_review` 固定为概率 Top1 单标签语义边界只读候选：来源只能复用同一次 validation 的 `trend_axis_top_mismatch_window_sample_review / trend_axis_semantic_mismatch_window_review / market_env_axis_accuracy_priority_review`，至少输出 `review_version / apply_path / facts_only / status / boundary_candidate_rows / axis_responsibility_split / acceptance_checks_before_any_label_change / formal_consumers / must_not_read_as`；`boundary_candidate_rows` 只输出 `current_probability_top1_label`，不得恢复 `current_market_environment` 兼容别名；`axis_responsibility_split` 只写 `probability_top1_label_current_read`。人话：它只说明 `low_volatility / neutral / trend_down / high_volatility` 这些概率 Top1 单标签读法中哪些职责应拆到趋势轴、波动轴、置信轴，不得生成新正式标签、训练 target、RL observation、交易、仓位或 Team Gate 信号。
  - `market_env_validation.axis_observation_candidate_spec_review` 固定为五轴未来 RL observation 候选规格只读评审：来源只能复用同一次 validation 的 `probability_top1_label_semantic_boundary_candidate_review / market_env_axis_accuracy_priority_review / market_env_trend_transition_mainline_review / transition_axis_miss_false_positive_profile_review`，至少输出 `review_version / apply_path / facts_only / status / candidate_axis_rows / promotion_blockers / required_contracts_before_rl / formal_consumers / must_not_read_as`。人话：它只列“未来哪些五轴字段可能成为 RL 输入候选、当前还缺什么证据”，不得修改 `observation_space`、`feature_names`、训练 schedule、reward/action/label、交易、仓位或 Team Gate。
  - `market_env_validation.location_axis_rl_observation_contract_precheck_review` 固定为位置轴进入 RL observation 前的只读契约预评审：来源只能复用同一次 validation 的 `location_axis_standalone_validation_review / market_env_axis_accuracy_priority_review / axis_observation_candidate_spec_review`，至少输出 `review_version / apply_path / facts_only / status / candidate_observation_fields / proposed_contract_draft / offline_ablation_plan / rollback_policy / promotion_blockers / rl_readiness / formal_consumers / must_not_read_as`。人话：它只回答“位置轴如果未来要进 RL，哪些字段可以作为过去事实候选、还缺哪些契约和离线消融证据”，不得修改 `observation_space`、`feature_names`、训练 schedule、reward/action/label、latest/history/manifest、交易、仓位或 Team Gate；`future_20d_return / future_20d_max_drawdown` 永远只能是 `validation_only`，不得进入 observation。
  - `market_env_validation.transition_axis_miss_false_positive_profile_review` 固定为转折轴漏报/误报只读画像：来源只能复用同一次 validation 的 `transition_axis_weak_label_review / market_env_trend_transition_mainline_review`，至少输出 `review_version / apply_path / facts_only / status / missed_turn_summary / false_positive_summary / by_index / recommended_next_step / formal_consumers / must_not_read_as`；`missed_turn_summary` 只输出 `probability_top1_turn_capture_rate_mean / probability_top1_capture_read`，不得恢复 `formal_label_turn_capture_rate_mean / formal_label_capture_read` validation-only 兼容别名；`business_missed_turn_read` 只能把漏报按真实交易代价拆成状态切换滞后、转折雷达仍漏、降噪策略代价或只读观察，不得直接改阈值或交易行为；`false_positive_summary.false_positive_profile` 只输出 `probability_top1_label_distribution`，不得恢复 `market_environment_distribution` 兼容别名；`business_false_positive_read` 只能把误报按真实交易代价拆成噪音报警、合理观察或潜在过度降仓风险，不得直接改阈值或交易行为。人话：它只回答“转折轴漏了多少真实转折、误报主要来自哪些组件或环境分布，以及这些漏报/误报从炒股角度会不会导致反应慢、过早降仓或错过趋势”，不得改变正式转折标签、训练 target、RL、交易、仓位或 Team Gate。
  - `market_env_validation.confidence_stability_axis_funnel_review` 固定为置信与稳定轴只读漏斗：来源只能复用同一次 validation 的 `summary / confidence_system_review / market_env_axis_accuracy_priority_review`，至少输出 `review_version / apply_path / facts_only / source_axis / driver_rows / priority_order / recommended_next_probe / formal_consumers / shadow_or_research_consumers / must_not_read_as`；`confidence_system_review.bucket_review / low_confidence_profile` 的环境分布只输出 `probability_top1_label_distribution`，不得恢复 `market_environment_distribution` validation-only 兼容别名。人话：它只回答“低置信和短状态段主要来自 trace 缺口、概率压缩、语义错配、medium 波动、转折上下文还是短状态段”，不得新增正式 latest/history/manifest，不得接 RL observation/reward/action/label、订单、仓位或 Team Gate。
  - `market_env_validation.confidence_stability_axis_repair_strategy_review` 固定为置信与稳定轴低置信来源修复路线只读读板：来源只能复用同一次 validation 的 `confidence_stability_axis_funnel_review / confidence_system_review / source_traceability_gap_review / market_env_five_axis_acceptance_review / market_breadth_confirmation / market_sector_state_framework_review`，至少输出 `review_version / apply_path / facts_only / status / repair_dimension_rows / recommended_repair_sequence / auxiliary_data_policy / model_change_policy / formal_consumers / must_not_read_as`。人话：它只把低置信问题拆成数据追踪、概率校准、标签语义、波动边界、转折上下文、状态稳定和外部旁证几条修复路线；涨跌家数、板块、资金等只能先作辅助验证，不得未经契约直接塞进模型或 RL。
  - `market_env_validation.confidence_probability_trace_precheck_review` 固定为置信稳定轴 trace 与概率校准预检只读读板：来源只能复用同一次 validation 的 `source_traceability_gap_review / confidence_system_review / confidence_stability_axis_repair_strategy_review`，至少输出 `review_version / apply_path / facts_only / status / trace_gate / probability_calibration_read / non_model_prediction_source_policy_read / by_index / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只回答“当前是先补 daily facts 来源/概率向量，还是可以继续做概率过平校准复核”；非模型预测来源若出现只能视为能力不可靠或模型不可用证据，不得包装成正常 MarketEnv 能力，不得改模型、训练、RL、订单、仓位或 Team Gate。
  - `market_env_validation.confidence_probability_flatness_calibration_review` 固定为置信稳定轴概率过平校准只读复核：来源只能复用同一次 validation 的 `confidence_probability_trace_precheck_review / confidence_system_review / market_env_five_axis_acceptance_review / transition_axis_weak_label_review`，至少输出 `review_version / apply_path / facts_only / status / calibration_axis_read / dominant_flatness_drivers / top_flat_label_pair_rows / top_flat_semantic_pair_rows / flat_probability_top1_semantic_proxy_pair_consensus / transition_false_positive_probability_boundary_read / by_index / recommended_next_step / formal_consumers / must_not_read_as`；`transition_false_positive_probability_boundary_read` 只能把转折误报边界与 `probability_flat_distribution_rate / probability_top2_margin / normalized_entropy` 证据做只读归因，判断误报更像概率看不清还是转折确认条件不足，不得改变转折阈值、概率阈值、模型、标签、训练 target、RL observation/reward/action/label、交易阈值、订单、仓位或 Team Gate；语义 pair 只使用 `probability_top1_label`，不得恢复 `flat_probability_market_env_semantic_proxy_pair_consensus / flat_probability_market_env_semantic_proxy_pairs` 兼容别名。人话：它只回答“概率过平主要是 trace/fallback 问题、模型概率区分度弱、标签边界混淆，还是语义代理错配”，不得直接改模型、标签、训练 target、RL observation/reward/action/label、交易阈值、订单、仓位或 Team Gate。
  - `market_env_validation.market_env_four_axis_repair_focus_review` 固定为五轴主线防走偏只读复核：来源只能复用同一次 validation 的 `market_env_axis_accuracy_priority_review / confidence_probability_flatness_calibration_review / market_env_trend_transition_mainline_review / transition_axis_miss_false_positive_profile_review / market_sector_state_framework_review`，至少输出 `review_version / apply_path / facts_only / status / focus_axis_rows / boundary_pair_to_axis_map / excluded_axis_rows / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只回答“当前概率混淆应如何同时推动趋势、波动、转折、置信稳定这 4 个较差轴，而不是继续钻一个 low_volatility 子桶”；不得新增正式 latest/history/manifest，不得改模型、标签、训练 target、RL observation/reward/action/label、交易阈值、订单、仓位或 Team Gate。
  - `market_env_validation.market_env_four_axis_boundary_candidate_review` 固定为四轴边界候选实验只读读板：来源只能复用同一次 validation 已合并的 `frames_by_symbol`、`market_env_four_axis_repair_focus_review` 和 `confidence_probability_flatness_calibration_review`，至少输出 `review_version / apply_path / facts_only / status / candidate_scope / boundary_candidate_rows / by_index / four_axis_acceptance_read / minimal_four_axis_candidate_rule_draft / minimal_four_axis_candidate_shadow_replay_review / medium_volatility_semantic_mismatch_low_confidence_boundary_design_review / boundary_exclusion_or_split_review / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只用同一批 top 概率边界样本同时验收趋势语义、波动事实、转折上下文、置信稳定 4 组指标；`minimal_four_axis_candidate_rule_draft` 只能列只读候选规则、支持条件、停止条件和下一轮验收指标；`minimal_four_axis_candidate_shadow_replay_review` 只能做候选规则解释前后的四轴指标对照；`medium_volatility_semantic_mismatch_low_confidence_boundary_design_review` 只能围绕“中波 + 语义错配 + 低置信”最强边界判断应先归到波动轴、置信稳定轴、趋势轴或继续不可判定边界，必须输出支持证据、反对证据、跨指数分布、四轴画像、`bounded_axis_candidate_read_rows`、`auxiliary_crosscheck_read` 和停止条件；`bounded_axis_candidate_read_rows` 只能把同一批 914 类边界样本拆成波动边界、置信边界、趋势边界三类 validation-only 候选读法，并列下一轮 no-write 验收指标，不得生成训练样本、不得写候选模型、不得改变正式标签/采样/权重/阈值；`boundary_exclusion_or_split_review` 只能基于同一批边界样本、最小规则回放和当前失败 shadow 候选负例，判断哪些边界样本未来应排除、拆层或仅观察；排除/拆层/观察建议应复用 `design_read`，shadow spec 阻断原因、验收策略和所需全模型指标应复用 `shadow_spec_entry_gate_read`，不得再新增独立摘要字段重复表达同一结论；`validation_only_exclusion_candidate_readout` 只能比较“排除中波低置信边界前/后”的同批边界样本画像，不能读作全模型 flat rate/ECE、训练结果或晋级证据；`shadow_spec_entry_gate_read` 只能把局部边界画像与全模型缺口压缩成只读准入判断：局部指标改善不等于可训练，必须补齐全模型 `probability_flat_distribution_rate_mean / confidence_ece_proxy_mean / probability_top2_margin_mean / turn_capture_rate_mean` 对照后才可讨论 shadow spec；全模型 no-write 验收必须采用“主目标 + 安全底线”，即 `probability_flat_distribution_rate_mean` 下降或 `probability_top2_margin_mean` 上升作为主目标，`confidence_ece_proxy_mean` 不明显恶化、`turn_capture_rate_mean` 不明显下降且 `formal_consumers=[]` 作为安全底线，不得要求所有指标同一轮同时改善。不得生成训练样本、不得写候选模型、不得改变采样/权重/标签。`tools/diagnostics/build_market_env_validation.py` 不得为同一边界结论额外透出重复短摘要；需要人工快速定位时读取完整 `market_env_four_axis_boundary_candidate_review.boundary_exclusion_or_split_review`。`auxiliary_crosscheck_read` 只能只读摘录同次 `market_breadth_confirmation / market_sector_state_framework_review` 与当前 `sector_env_validation.resonance_shadow_summary` 边界，作为市场广度、板块方向和 SectorEnv governed-safe 边界旁证；不得做逐日板块历史 join，不得伪造旧历史板块成员，不得把旁证塞进模型、训练、RL、交易、仓位或 Team Gate。future 字段只能保留为 `validation_only`，不得用未来收益/回撤定义当天分类，不得把候选样本直接改成正式标签、训练 target、RL observation/reward/action/label、交易阈值、订单、仓位或 Team Gate。
  - `market_env_validation.market_env_model_label_repair_design_review` 固定为 MarketEnv 模型/标签层修复只读设计读板：来源只能复用同一次 validation 的 `confidence_probability_flatness_calibration_review / probability_top1_label_semantic_boundary_candidate_review / market_env_four_axis_boundary_candidate_review / low_volatility_rebuild_candidate_spec_review / axis_observation_candidate_spec_review`，至少输出 `review_version / apply_path / facts_only / status / model_governance_read / current_problem_statement / candidate_design / probability_flatness_confidence_small_repair_candidate / artifact_contract_draft / promotion_blockers / formal_consumers / must_not_read_as`。人话：它只回答“下一版 MarketEnv 模型或标签如果要修，应该学什么、谁生产、谁消费、坏了怎么退、版本怎么追”；`probability_flatness_confidence_small_repair_candidate` 只能把当前失败 shadow 候选作为负例，定义下一轮更小候选如何优先降低概率压平、提高 top2 margin、控制 ECE 和低置信；其中 `transition_false_positive_target_alignment_read` 只能复用同次 `transition_false_positive_probability_boundary_read`，确认小修复目标是否覆盖“转折误报来自概率边界看不清”这个业务根因，不得启动训练或写候选模型。小修复验收必须采用“主目标 + 安全底线 + 可接受权衡”，不得要求一次小幅因子/参数调整同时优化所有指标；flatness penalty 目标、负例约束、安全底线、停止条件、flat rate 噪音带、ECE/turn 明显恶化阈值和人工复核条件必须合并进 `acceptance_policy`，这些阈值是 shadow run 前设计参考，不是正式晋级门禁，不得改变训练代码或正式参数。不得训练模型，不得写正式 latest/history/manifest，不得替换正式 `market_environment`、训练 target、RL observation/reward/action/label、交易、仓位或 Team Gate。
  - `market_env_validation.market_env_shadow_training_spec_review` 固定为 MarketEnv 候选影子训练规格只读读板：来源只能复用同一次 validation 的 `market_env_model_label_repair_design_review / low_volatility_rebuild_candidate_spec_review / axis_observation_candidate_spec_review`，至少输出 `review_version / apply_path / facts_only / status / shadow_training_spec / data_isolation_policy / candidate_artifact_contract / shadow_validation_plan / shadow_run_preflight_readiness / readiness / formal_consumers / must_not_read_as`。人话：它只定义“如果下一步要开影子训练，训练窗口、候选版本、产物隔离、验证指标和回退边界是什么”；`shadow_run_preflight_readiness` 只能检查设计证据、`acceptance_policy` 里的阈值策略、负例对照、隔离路径、正式消费者边界、候选训练实现和 `transition_false_positive_target_alignment_read` 根因对齐是否齐备，根因对齐结果必须并入 `checks[]`，不能启动训练。若 flatness acceptance policy 仍只有只读设计、没有真实训练/采样/损失/权重实现，必须输出 `candidate_implementation_ready=false` 和阻断原因，且 `ready_for_training_run=false`；禁止把现有 dry-run 复跑包装成新概率压平候选。本字段本身不得启动训练、不得写 candidate artifact、不得写正式 latest/history/manifest、不得改变正式模型/标签/RL/交易/仓位/Team Gate。
    - `tools/diagnostics/build_market_env_validation.py --no-write --write-market-env-shadow-training-manifest` 只允许显式写入 `runtime_data/tmp/market_env_shadow_training/market_env_shadow_training_manifest_last.json` 和 `runtime_data/tmp/market_env_shadow_training/history/`。该 manifest 是影子训练前的隔离规格快照，必须写 `training_executed=false / model_artifact_written=false / formal_latest_written=false / formal_consumers=[]`；不得调用正式训练入口，不得写 `runtime_data/market_env_training_history.json` 或 active pointer。
    - `tools/diagnostics/train_market_env_shadow_dry_run.py` 只允许调用 `run_market_env_shadow_training_dry_run`，输出根固定默认 `runtime_data/tmp/market_env_shadow_training/`；它可以训练并写 shadow model / shadow manifest，但必须写 `formal_latest_written=false / formal_history_written=false / active_pointer_updated=false / daily_facts_written=false`。禁止注册正式 model registry，禁止刷新 daily facts，禁止写正式 training history，禁止接 RL、交易、仓位或 Team Gate。
      - 方向轴标签映射候选只能通过显式 `candidate_objective=direction_axis_kline_label_mapping_v1` 打开 shadow-only 实现：复用正式 active feature profile 与同一训练 runtime，但只在 shadow 模型的 label_mapping 派生阶段，用同日及过去 K 线方向代理重排 `trend_up / trend_down / neutral`；`high_volatility / low_volatility` 仍按波动极值派生。该候选必须在 manifest 记录 `candidate_implementation_ready=true / implementation_kind=shadow_only_direction_axis_label_mapping / classification_uses_future_data=false / proxy_label_distribution / baseline_assigned / candidate_assigned`，并仍保持 `formal_consumers=[]`。不得修改正式训练 loss、正式 label_mapping、正式 registry/history/daily facts、active pointer、RL observation/reward/action/label、交易、仓位或 Team Gate。
      - 概率压平小候选只能通过显式 `candidate_objective=probability_flatness_penalty_v1` 打开 shadow-only 代理实现：允许在 `run_market_env_shadow_training_dry_run` 内对中波/趋势边界代理样本做确定性重复采样，使 KMeans 与 Transformer 的候选训练输入发生可追踪变化；不得修改正式 `KMeansTransformerModel` 默认 loss，不得改变正式 `run_scheduled_market_env_training_job`，不得写正式 registry/history/daily facts。该代理实现必须在 manifest 记录 `candidate_implementation_ready=true / implementation_kind=shadow_only_boundary_resampling_proxy / original_sample_count / resampled_sample_count / emphasized_sample_count`，并仍保持 `formal_consumers=[]`。`rsi_5d_change` 瘦身候选只能通过显式 `candidate_objective=rsi_5d_change_feature_slimming_v1` 与 shadow-only profile `index_core_v5_no_rsi_5d_change_shadow` 打开；它只验证短期 RSI 冲击特征是否放大低置信 / 概率压平，不得替换正式 `index_core_v5`，不得写正式 registry/history/daily facts，不得接 RL、交易、仓位或 Team Gate。
    - `tools/diagnostics/read_market_env_shadow_training.py` 只允许只读比较 tmp shadow manifest/model 与当前正式 MarketEnv 上下文，输出 `market_env_shadow_training_readout_v1`。它不得加载 shadow model 到正式推理，不得刷新 daily facts，不得改 active pointer；只能回答是否具备进入 shadow validation no-write 对照的基本条件。
    - `tools/diagnostics/build_market_env_shadow_validation.py` 只允许在 readout 通过后调用 `build_market_env_shadow_validation_report`，生成 `market_env_shadow_validation_no_write_v1`。它可以加载 tmp shadow model 生成 tmp shadow daily facts 和 tmp pointer，默认只写 `runtime_data/tmp/market_env_shadow_training/validation/`；随后必须复用 `generate_market_env_validation_report(write=false, pointer_path=<shadow_tmp_pointer>)` 与正式 pointer no-write 摘要做指标对照。`metric_rows` 必须复用现有 summary 指标，覆盖 `semantic_agreement_rate_mean / turn_capture_rate_mean / low_confidence_rate_mean / calibrated_low_confidence_rate_mean / confidence_ece_proxy_mean / probability_top2_margin_mean / probability_flat_distribution_rate_mean`，不得新增正式 validation 字段来重复表达同一对照。它可以输出 `confidence_split_diagnosis` 解释 raw 低置信、校准低置信、ECE、语义一致性之间的差异来源，并输出 `result_record` 记录本轮进步/退步指标数、置信诊断和停止/继续建议；`result_record` 只能作为 tmp shadow validation 台账，默认写入 `runtime_data/tmp/market_env_shadow_training/validation/market_env_shadow_validation_last.json` 与 `runtime_data/tmp/market_env_shadow_training/validation/history/`，不得覆盖正式 `runtime_data/market_env_validation_last.json`。它还可以输出 `shadow_candidate_failure_rootcause_review`，只读解释“为什么语义一致性改善但概率压平/ECE 恶化”，来源只能是同次 `metric_rows / confidence_split_diagnosis / manifest.candidate_implementation_readiness / formal-shadow confidence_system_review`；该字段只能用于停止或设计下一轮 validation-only 候选，不得改训练、采样、标签、RL、交易、仓位或 Team Gate。该解释只能读取同次正式/影子 `confidence_system_review`，不得新增正式指标口径。它必须写 `formal_latest_written=false / formal_history_written=false / active_pointer_updated=false / ready_for_formal_promotion=false / formal_consumers=[]`；不得刷新正式 `runtime_data/market_env_daily_facts_last.json`，不得改 active pointer，不得注册正式模型，不得接训练、RL、交易、仓位或 Team Gate。
  - `market_env_validation.source_traceability_gap_review` 固定为 MarketEnv daily facts 来源追踪只读复核：来源只能复用同一次 validation 的各指数 `confidence_system_review.confidence_traceability_review / files.facts_csv`，至少输出 `review_version / apply_path / facts_only / status / index_count / complete_index_count / missing_trace_index_count / probability_distribution_available_rate_mean / by_index / recommended_next_step / formal_consumers / must_not_read_as`。人话：它只回答“当前正式 facts 是否已经带逐行 prediction_source 和 probability_distribution，能不能继续查概率过平”，不得刷新或覆盖正式 latest/history，不得改变模型、标签、训练、RL、订单、仓位或 Team Gate。
  - `market_env_validation.low_volatility_*` 与 `runtime_data/tmp/market_env_low_volatility_shadow_candidate_research_*` 统一压缩为一条稳定契约：这组低波/边界/置信度/影子候选/年度根因读板都只允许复用同次 validation 事实做只读研究，用于回答“边界为什么混、下一步先修哪里、候选是否值得继续验证”；不得直接改正式标签、训练 target、RL、订单、仓位或 Team Gate，不得覆盖正式 latest/history/manifest。详细阶段项（P9-P17）与年度案例保留在 runtime 研究产物，不再在长期契约里逐项展开。
    - SectorEnv 验证闭环摘要（facts-only）：
      - `results.sector_env_validation`
      - `artifacts.sector_env_validation_last`
      - `summary` 至少包含：`summary_rows / data_start_date / data_end_date / calibration_ready / member_snapshot_effective_date / member_snapshot_proxy_window_used / ready_for_governed_reference / claim_boundary / member_history_audit`
      - 语义约束：这些字段只回答“板块环境事实当前值不值得继续信、哪些边界还没补齐”，不得反向改写 RL observation、正式计划或 `sector_env` latest。
    - A4 对照摘要（facts-only）：
      - `results.team_arbitration_weight_policy_compare`
    - fix-RL-1 证据链摘要（facts-only）：
      - 仓位模式 A/B 对照批量汇总：`results.position_sizing_mode_offline_compare_batch`
      - source：`runtime_data/position_sizing_mode_offline_compare_batch_last.json`（由 canonical service/task 生成；周评审允许按统一契约自动周更 compare 证据）
      - 统一治理契约（禁止脑裂）：
        - 单一默认来源：`zservices/trading/position_sizing_mode_governance_contract.py`
        - compare 默认：周频（`cadence_weeks=1`）/ `window_ends_file=runtime_data/window_ends_position_sizing_52.txt` / `eval_horizon_trading_days=60`
        - policy 默认：`min_valid_windows=8`、`min_delta_total_return=0.001`、`max_drawdown_worsen_allowed=0.0025`、`max_age_days=21`
        - 当前放权范围（2026-04-29，强约束）：该回撤容忍只服务用户人工授权的第 3 层 `position_sizing / bayes_kelly` 小范围真钱仓位放权；它不得被外推为 Team Gate、H3 held 主裁决、RL reward / observation / action_space / serving 主线的放权依据。
        - 回滚策略：人工授权的小范围放权可复用 `tools/create_backup_v2.py` 的代码/关键模型备份；具体命令维护在 `docs/howto/project_backup_key_models.md`。只有无人值守自动切换、无法接受人工恢复窗口、或已有自动回滚 SLA 时，才需要另做复杂 rollback drill。
        - 人话：以后“多久复评一次、看哪批窗口、什么情况下算合格晋级”，只允许改这一处默认契约。
      - compare 成本治理（2026-04-29 起写死）：
        - 单窗口 apply_candidate 验证允许显式使用 `--skip-plan-generation` 复用既有隔离计划，只跑 offline_eval 对照；报告必须留痕 `inputs.skip_plan_generation=true` 与 `plan_generation_cost.guard_status=skipped_plan_generation`。
        - `--overwrite-plans` 仍受 `--max-plan-build-count` 护栏约束；超过默认 40 个隔离计划重建必须 fail-fast，除非显式传入 `--allow-long-plan-rebuild`。
        - 人话：先把已有计划拿来算清楚，不要为了一个窗口反复重建几十上百份计划；这降低 I/O 成本，但不改变真钱仓位、订单或正式裁决。
      - compare 公平性契约（2026-05-11 起写死）：
        - `position_sizing_mode_offline_compare` 的 A/B 隔离计划必须共享同一批 Trader/RL 信号和同一批原始目标仓位；B 组不得重新选股或重新生成 Trader 动作，只允许在 A 组同源信号上重算 `position_sizing` 后写入 B 组 `signals.target_position` 与 `diagnostics.position_sizing`。
        - 若 A 组当天无信号，B 组也必须保留无信号结果，并在报告中留痕，不得伪造信号。
        - 人话：这个对照只回答“同一批股票用另一种仓位算法会不会更赚钱/更少回撤”，不能把“换了一批股票”冒充仓位算法改进。
      - compare 成本治理（2026-05-11 起写死）：
        - `position_sizing_mode_offline_compare` 的 offline-eval 缓存允许按“单臂计划根 + 仓位模式 + apply_mode + horizon + max_trade_fraction_per_day”复用，不得按某一次 A/B 批次指纹绑定死。人话：三臂对比时，第一组已经算过的 `bayes_kelly` 可以被第二组复用，减少重复回测。
        - 若显式 `--overwrite-plans`，必须禁用该次 offline-eval 读缓存，避免覆盖计划后误读旧评估结果。
        - 提交入口和 scheduler 允许透传 `skip_plan_generation / max_plan_build_count / allow_long_plan_rebuild`，但这些开关只影响隔离计划成本，不得绕过正式根目录保护、同源信号公平性或 evidence fail-closed。
        - 只在 offline compare 的公平重放分支中，允许把 `score_return_calibration.ready_for_paper_enforce` 显式桥接为 `offline_compare_paper_evidence_bridge` 后供 `bayes_kelly` 计算使用；桥接产物必须写入诊断，且不得写回 `score_return_calibration_last.json`，不得让正式交易计划、`auto` 模式或 `position_sizing_mode_policy` 误认成 `ready_for_governed_enforce`。人话：研发对照可以先试算法，真钱接管不能因此放行。
        - 研究扩窗允许显式传入隔离 `account_snapshot_root`，只读研究沙盒下的 `account_snapshot_history`；默认正式 compare 仍读取 `runtime_data/accounting`。该能力只用于 research/offline compare，不得把隔离账本产物写回正式 `runtime_data/accounting/*`，也不得把研究 compare 冒充 governed-safe 晋级证据。
      - 仓位模式自动选择策略（Gate，门禁=最低合格线；facts-only）：`runtime_data/position_sizing_mode_policy_last.json`（+ history；默认目标：扣费后净收益最大化，且平均回撤不得更差）
        - 周评审摘要：`results.position_sizing_mode_policy`
        - 输入口径护栏：`position_sizing_mode_policy` 只能消费与自身 `mode_a/mode_b` 完全一致的 `position_sizing_mode_offline_compare_batch_last.json`；若 compare batch 的实际 A/B 模式不一致，必须输出 degraded/no_data 并 fail-closed 到 `mode_a`，不得把 overlay 或其他候选模式的对照结果冒充 `kelly_cap_only -> bayes_kelly` 结论。
        - 当前正式读法补充（2026-05-22）：若 `runtime_data/position_sizing_mode_policy_last.json` 处于 `degraded`，且原因是 `compare_batch_mode_mismatch`，该产物只能说明“本次自动模式证据无效”，不得被解释为“Bayes/Kelly 已可正式切回”或“正式默认应从 `market_regime_position_overlay_v1` 切回 `auto/bayes_kelly`”。在这种情况下，正式默认仍以 `config/config.json::trading_plan_generation.position_sizing.mode_requested=market_regime_position_overlay_v1` 为准，除非后续重新跑出模式一致、门槛达标的 compare 证据。
        - schema 摘要（v1；字段语义一旦发布不得改写；只允许新增字段）
          - 必含元信息：`schema_version`、`generated_at`、`objective.*`、`gate.*`、`facts_only`
          - 证据（数字化，便于 UI/复盘直接看可靠性）：`evidence.window_end_min/max`、`evidence.n_valid_metrics`、`evidence.mean_delta_total_return`、`evidence.mean_delta_max_drawdown`、`evidence.win_rate_by_total_return`
          - 决策（可审计，禁止 silent fallback）：`decision.mode_selected`、`decision.reason`、`decision.reason_human`、`decision.reason_metrics.*`
          - 诊断：`diagnostics.ready_for_governed_enforce`、`diagnostics.stale_by_as_of_date`、`diagnostics.reason`
      - 周评审自动复评结果（facts-only）：
        - `results.position_sizing_auto_review`
        - 必含：`compare_refresh.*`、`policy.*`、`promotion.changed`、`promotion.from_mode`、`promotion.to_mode`
        - 人话：回答“本周有没有重跑 Bayes/Kelly 对照、有没有自动晋级、为什么没晋级”。
      - UI 通知（facts-only）：
        - 周评审完成后允许写统一告警事实到 `runtime_data/alerts/YYYY-MM-DD/*.json`
        - source：`weekly_governance_review.position_sizing_auto_review`
        - 用途：Alert Center / 交易计划页读板展示“本周自动复评结果”；不需要人工确认即可生效。
      - Trader 风格快照（Phase 2 最小指标）：`results.trader_style_snapshot`（基于 `runtime_data/trading_plan_offline_eval_last.json`；仅监控）
  - Score→Return 校准报告：`runtime_data/score_return_calibration_last.json`（+ history，facts-only：基于 `trading_plan_offline_eval_history` 把“分数/特征”校准为“扣费后期望收益 + 不确定性”；供 `switch_value_gate` / `exit_policy` / `learned_urgency` 消费；不自动修改生产配置）。
      - schema 摘要（v1，字段语义一旦发布不得改写；只允许新增字段）
        - 必含元信息：`schema_version`、`generated_at`、`code_version`（git hash）、`window_end`、`evidence_mode`（real_weekly/replay_weekly/backfill）
          - `evidence_mode` 缺省规则（防脑裂）：离线评估 history 若未写 `inputs.evidence_mode`，默认视为 `real_weekly`；混合则为 `mixed`。
          - 证据跨度（便于人看“回测用了多久的数据”）：
            - governed 子集（生产可用）：`inputs.window_start`、`inputs.window_end_latest`、`inputs.window_ends_used`
            - paper 子集（研发/回填可用）：`inputs.paper_window_start`、`inputs.paper_window_end_latest`、`inputs.paper_window_ends_used`
        - 样本筛选纪律（2026-04-05 起写死）：
          - `default` 计划中的 `source_traders=["policy_hold_carry_forward"]` 且缺少任何稳定 score 字段（如 `policy_entry_score / team_score / score / confidence`）时，不得进入 score→return 校准样本。
          - 这类记录必须进入 `diagnostics.skipped.policy_carry_forward_without_score`，而不是混记到 `missing_score`。
          - 人话：这类记录表达的是“政策把原来没信号的仓位继续留着”，不是“模型给了一个入场分数”，硬塞进校准只会污染 Bayes 证据。
      - 口径：`horizons_days`（建议至少 5/20/60）与 `label_definition`（扣费后净收益口径；是否应用 TradingPolicy 必须写清）
      - 成本假设：`cost_assumptions`（commission/slippage proxy 的数值与来源）
      - 输入指针：`inputs.offline_eval_history_dir`（+ 可选 input_files 摘要/哈希），禁止 lookahead
        - `inputs.plan_root_resolution_policy.mode=governed_safe_history_plan_root_only`：Score→Return governed 样本只能读取 offline-eval history 中绑定的 official-like 计划根（`reports/trader_plans` 或 `runtime_data/reset_archives/**/reports__trader_plans`）；显式输入 `plan_root` 只作为运行参数留痕，不得在缺 history 绑定时回退读取。人话：缺正式计划根证据就报缺样本，不能拿调用方随手传入的沙盒目录凑真钱级校准。
      - 过期/样本不足策略：`stale_policy`（例如 max_age_days/min_samples）；必须 fail-closed（输出 `insufficient_calibration_data` 并要求消费者走降级路径）
        - `min_total_samples` 只控制 `ready_for_governed_enforce`（生产/真钱级接管）；`paper_min_total_samples` 只控制 `ready_for_paper_enforce`（研发/纸面对照）。禁止为了让 paper 对照先跑起来而降低 governed 门槛。
      - 结果字段族：`results` 按 `trader_type × horizon × bucket` 输出 `expected_net_return_* / uncertainty / n_samples`
      - 纸面扩展（safe extension；不改变生产语义）：`paper`（包含 `paper.results` 与 `paper.diagnostics`，允许包含 backfill 证据，用于研发对照/阈值校准）
      - 诊断：`diagnostics`（覆盖率/失败原因/禁用原因；facts-only）
        - 就绪标记（新增字段；用于避免“backfill 直接驱动生产 enforce”）
          - `diagnostics.ready_for_governed_enforce`：是否允许生产级 governed/enforce（要求样本充分 + 不过期 + **仅基于 governed-safe 子集** 计算；不因存在 backfill 证据而误判可用/不可用）
            - governed-safe 定义：`real_weekly` + `replay_weekly`（严格历史重放，连续周、不可挑窗口）
          - `diagnostics.ready_for_paper_enforce`：是否允许 paper/研发对照（仅要求样本充分 + 不过期；不要求 real_weekly）
          - `diagnostics.ready_horizons` / `diagnostics.samples_by_horizon`：必须显式标出哪些 horizon 的历史样本已成熟且达到当前样本门槛；全局 ready 可由任一成熟 horizon 达标触发，`60d` 未成熟只允许作为诊断原因，不得硬阻断 `5d/20d`。人话：今天做仓位决策只能用已经发生完的历史收益，不等于要求今天知道未来 60 天。
  - PositionSizing 后验报告：`runtime_data/position_sizing_posterior_last.json`（+ history，facts-only：基于 `trading_plan_offline_eval_history` 把“各 trader_type 的超额收益/胜率”汇总成后验；供 `position_sizing(bayes_kelly)` 消费；不自动修改生产配置）。
    - schema 摘要（v1，字段语义一旦发布不得改写；只允许新增字段）
      - 必含元信息：`schema_version`、`generated_at`、`inputs.*`、`governed.window_end_latest`、`governed.window_ends_used`、`inputs.evidence_mode_overall`
        - `evidence_mode` 缺省规则（防脑裂）：离线评估 history 若未写 `inputs.evidence_mode`，默认视为 `real_weekly`；混合则为 `mixed`。
      - 口径（必须唯一，贴近赚钱）：`edge = candidate.total_return - baseline.equal_weight.total_return`（扣费后；来自 offline_eval_history 的事实结果）
      - governed/paper 双通道（与校准层一致）
        - governed：只使用 governed-safe 子集（`real_weekly` + `replay_weekly`）计算，才允许驱动生产 enforce
        - paper：允许包含 backfill，用于研发对照/阈值校准
      - 正式来源隔离（2026-04-21 起强约束）：
        - `governed` 虽允许 `replay_weekly`，但只能消费 `official_like` 计划根：`reports/trader_plans` 与 `runtime_data/reset_archives/**/reports__trader_plans`。
        - `runtime_data/held_action_replay_sandboxes/**`、`runtime_data/test/**` 等研究 / smoke / 沙盒 plan root 只能进入诊断与研究附录，不得进入正式 latest 的 governed readiness、posterior 样本或 promotion gate。
        - 人话：可以用沙盒 replay 证明“链路能补样本”，但不能把沙盒计划的收益当成正式主链赚钱证据。
      - 过期/样本不足策略：`max_age_days` + `min_windows_per_trader`；必须 fail-closed（ready=false），并要求消费者走降级路径（例如回落到 `kelly_cap_only`）
        - Horizon 成熟口径：`ready_for_governed_enforce` 不再要求所有 `trader_type × horizon` 同时达标；只要存在至少一个 trader 在至少一个已成熟 horizon 上达到 `min_windows_per_trader`，即可作为可用后验证据。未达标 horizon 必须继续写入 `insufficient_windows` / `ready_horizons` 诊断，不得静默忽略。
        - 同一 `window_end` 若存在多份正式/重放报告，posterior 必须按 `trader_type × horizon` 优先选择能提取有效 edge 样本的报告；较新的薄 replay 不得覆盖同窗口较早但有效的正式样本。人话：不能让“新但空”的报告把“旧但有收益结果”的证据抹掉。
      - 顶层 `diagnostics` 至少继续稳定输出：`status / reason / ready_for_governed_enforce / ready_for_paper_enforce / windows_used / traders_ready_count / min_windows_per_trader`
        - 人话：正式消费者不只要知道“posterior 没准备好”，还要一眼看到“当前到底积累了多少窗口、已经有几个 trader 达标、离门槛还差多少”。
      - 结果字段族：`posteriors[trader_type][horizon].{edge,p_win}`，其中 `edge` 至少含 `mean_shrunk / se / lcb`，`p_win` 至少含 `alpha / beta / mean`
  - paper 自动进化（周频，paper-only）
    - paper-active TradingPolicy：`runtime_data/paper_active/trading_policy_config.json`
    - 回执/闸门/原因：`runtime_data/paper_active/paper_auto_evolution_last.json`（+ history）
    - 正式隔离约束（2026-05-22 起）：正式 `default/team` 计划默认只读取 `config/system/trading_policy_config.json`。若 paper 证据要晋升为正式参数，必须显式回写正式配置；不得依赖 `runtime_data/paper_active/trading_policy_config.json` 对正式计划做隐式切换。
  - 晋升证据：`runtime_data/promotion_evidence_last.json`（+ history），并记录人工 ack（例如 `runtime_data/promotion_ack_history.jsonl`）。
    - `profitability_gate` 当前正式语义（2026-04-23 起强约束）
      - 当前正式语义
        - `profitability_gate` 保留“候选/主链是否比等权基线更赚钱”的收益健康信号，但只作为软提醒。
        - 新人或 AI 看到 `runtime_data/promotion_evidence_last.json::profitability_gate.status=fail` 时，必须继续读取 `advisory_level / release_mode_guidance / attribution_status`；它只能指导发布方式和人工复核强度，不得单独写入 `recommendation.blockers / recommendation.capital_action_blockers`。
        - 最终收益会同时受候选池、模型、仓位、风控、执行约束、真实成交敞口影响；不得用单次或短窗 `profitability_gate_failed` 一票否决研发、诊断、H2 只读辅助或正式资金行为。
      - 稳定字段
        - `status`：原始收益门禁状态，允许值至少包含 `pass / fail / insufficient_data`；历史消费者可继续读取，但不得单独作为完整业务结论。
        - `reason`：原始收益门禁原因，例如 `candidate_worse_than_equal_weight: horizons=[60]`。
        - `decision_level`：兼容字段，当前赚钱失败只允许输出 `advisory`，不得再输出 `hard_block / capital_block` 作为硬阻断。
          - `advisory`：收益健康偏弱，只能作为软提醒和发布方式建议。
          - `pass`：收益门禁通过。
          - `no_block`：样本/数据不足，不允许冒充收益失败。
        - `attribution_status`：收益失败的归因状态，至少区分 `attributable_to_candidate_vs_baseline / insufficient_exposure / insufficient_data / not_applicable`。
        - `advisory_level`：软提醒等级，当前允许 `info / watch / warn / critical`。
        - `release_mode_guidance`：发布方式建议，例如观察、shadow、小步 canary、人工复核。
        - `blocks_formal_capital_action`：兼容字段，当前正式口径固定为 `false`；不得因为 `profitability_gate.status=fail` 单独阻止正式资金行为。
        - `blocks_readonly_diagnostics`：是否阻止只读诊断；当前正式口径固定为 `false`，除非未来另走重大契约变更。
      - 消费规则
        - `promotion_evidence.recommendation.blockers` 只承载数据完整性、执行异常、风控越线、回滚缺失、人工确认缺失等底层安全强阻断；不得写入 `profitability_gate_failed`。
        - `recommendation.capital_action_blockers` 不得由 `profitability_gate` 单独产生；真钱行为是否硬挡由模块自身门禁、底层安全门和发布级证据共同决定。
        - `formal_evidence_summary` 必须输出 `advisory_level / release_mode_guidance / readonly_diagnostics_allowed`，禁止只看 `status=fail` 得出系统全局失败或资金行为禁止。
        - 交易计划生成、H2 same-direction assist、Team Gate apply、自动 enforce 等会改变资金行为的消费者，必须读取 profitability 软提醒用于降级发布方式；硬阻断只接受自身 compare、安全门、风控门、执行门、回滚门、人工确认门。
      - 人话
        - 赚钱门禁是仪表盘，不是发布法官；它可以说“现在风险高，建议小步、shadow、canary 或人工复核”，但不能单靠一个 `fail` 就说“候选池、诊断链、H2 只读辅助或资金行为变更都不能做”。
  - 人工审核 ack（facts-only；强流程门禁输入）
    - SSOT：`runtime_data/manual_review_ack.json`
    - append-only 审计：`runtime_data/manual_review_ack_history.jsonl`（全量）；`runtime_data/promotion_ack_history.jsonl`（promotion 兼容）
  - 约束：ack 只记录“人已审核/已知悉”，不得触发任何自动切换/自动晋升/自动 enforce。
    - item_id 契约（稳定）：`promotion_evidence:{report_id}` / `paper_auto_evolution:{window_end}` / `distribution_t_track_formal_pre_review:{report_id}` / `distribution_d_track_formal_pre_review:{report_id}` / `distribution_r_track_isolated_training_result:{report_id}`
    - paper lane 例子：`paper_auto_evolution:{window_end}` 必须 ack 后才允许写入 `runtime_data/paper_active/trading_policy_config.json`。
  - 约束：任何 governed/enforce 的启用，必须能指向上述 SSOT 并可回放验证。

  - 治理门禁框架（Step 2/4/5 统一抽象；强约束）
    - 统一流程：`evidence -> decision -> ack -> publish`
      - evidence：facts-only SSOT（例如 offline_eval/promotion_evidence/market_env_policy 等）。
      - decision：在 evidence 内写入 `recommendation`/`approval_status` 等“待人工决策”字段（facts-only，不自动切换）。
      - ack：独立 SSOT（`runtime_data/manual_review_ack.json` + history），只记录“人已审核/已知悉”。
      - publish：仅允许发布级（代码+git）或 paper lane（写入 `runtime_data/paper_active/*`）动作；并必须可回滚、可审计、可回放。
    - 禁止：UI/运行时开关自动 publish；禁止把门禁规则藏在 UI；禁止 silent fallback 伪造“看起来像真的”收益/指标。
    - 必须提供：回放验证命令（容器内）与产物路径（SSOT）。

  - 周度证据积累（Step 1；允许加速回填，但不得扭曲语义）
    - “周度”定义：以 `runtime_data/trading_plan_offline_eval_history/*` 中唯一 `window_end` 作为周度样本轴（window_end 必须是交易日）。
    - Dev/验证加速（Backfill）：允许用历史 `reports/trader_plans/{YYYY-MM-DD}` 快速回填 offline_eval_history，
      以缩短等待真实周末的时间；必须满足：
      - 不覆盖 `trading_plan_offline_eval_last.json`（默认只追加 history）；
      - 每个回填报告必须显式标记 `inputs.evidence_mode=backfill`（便于审计）；
      - 回填只用于“证据积累/阈值校准/人工复核”，不直接触发生产 enforce。
      - 生产发布级决策口径（强约束）：涉及 governed/enforce 的“是否发布”讨论时，`min_weeks` 只认可 **非 backfill** 的周度样本（`inputs.evidence_mode != backfill`；缺省视为 real_weekly）；backfill 仅可用于加速排障与阈值校准。
    - 推荐命令（容器内）：
      - `python tools/backfill_weekly_offline_eval_history.py --weeks 12 --refresh-derived`
    - A1 严格加速（ReplayWeekly，governed-safe）：允许用历史计划做“连续周严格重放”生成 governed-safe 证据，
      以避免纯靠现实时间积累；必须满足：
      - start/end 范围内“交易周”（有交易日的 ISO week）连续覆盖（缺周默认 fail，避免挑窗口）
      - 每个报告显式标记 `inputs.evidence_mode=replay_weekly`
      - 不覆盖 `trading_plan_offline_eval_last.json`（默认只追加 history）
      - 正式 gate / posterior 只把 `reports/trader_plans` 与 `reset_archives` 中的历史官方计划视为 `official_like`；研究沙盒 plan root 即使标记为 `replay_weekly`，也只能做研究诊断，不能抢占同一 `window_end` 的正式证据。
    - 推荐命令（容器内）：
      - `python tools/replay_weekly_offline_eval_history.py --start-day 2025-10-31 --end-day 2026-03-02 --refresh-derived`

  - Trader RL 训练闭环（Phase C1，契约优先）
    - canonical 入口固定为 `zservices/training/rl_training_runtime.py`；只允许读取本地 SSOT，必须落盘可回放事实（manifest/history、模型产物指针、评估摘要）。
    - 正式主线固定为 `trader -> team fusion -> final plan`；`stable / trend / opportunistic / explorer` 只认 `generate_signals(...) + generate_learning_fields(...)`，`default` 永远表示 `team/default plan`，模型缺失或签名不兼容时只允许显式阻断，不得偷偷回退旧规则壳。
    - `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders` 是当前正式学习意图主读口；`trader_intended_target_position / urgency / trader_local_action_intent` 只属于 legacy/unsupported。
    - `strategies/moe`、历史随机演化训练壳、旧 RL adapter、trader 类内训练入口都已退出正式代码面；未来若恢复任何旧入口，必须先更新 README/契约文档并补 Docker 验收。
    - 向量环境若启用，也只允许服务 learn 阶段，不得扩成正式回测/验收/交易通道；正式开关、manifest 留痕、兼容性检查与续训/候选训练细则统一看 `docs/architecture/RL_TRAINING_GOVERNANCE.md` 与 `docs/architecture/RL_MAINLINE_GUIDE.md`，本文件不再重复展开阶段历史。
    - 历史调度 shim：`zservices/ai/rl_training_scheduler.py` 已退役删除；如未来确需恢复旧导入面，只允许纯委托/别名/最小包装，不得在 shim 内新增业务规则或吞错。
    - 计划来源（唯一）：`config/training_schedule.json`
      - 训练计划必须明确频率（weekly/daily）与 day_of_week；禁止在代码中硬编码 Trader 集合。
      - 训练元数据（seed/采样上限/阶段 timesteps 等）允许通过 task.metadata 透传并写入 manifest（用于可复现）。

- MarketEnv → 风险预算/仓位（强约束）
  - facts-only：必须写入 `trading_plan*.json` 的 `diagnostics.market_env`（本地指数 SSOT 推导，缺失则显式 `skipped/unknown`）。
  - consumer baseline（允许的确定性行为）：default/team plan 允许使用 MarketEnv 作为 TradingPolicy 输入之一，产生“现金比例/换手预算/入场阈值”等**显式**风险预算，并写入 `diagnostics.trading_policy` 参数快照（可回放、可审计）。
    - 注意：这不是 runtime 开关；属于发布级（代码+git）行为变更，且必须可用离线对照/回测复现其收益与成本。
  - governed_artifacts：可并行输出 `trading_plan_governed_*.json`，将 MarketEnv 建议转换为 `governance.cap_factor/position_size`（证据明细必须落盘）。
  - enforce：仅在离线对照证据充分且人工 ack 后，才允许发布级切换默认消费者到 governed 口径（例如自动替换 baseline 的 policy 参数来源）。

14. TradingPolicy StopLoss（Phase C2，强约束）

14.1 TradingPolicy（赚钱语义基线）— StopLoss 契约

目标：把“止损/减仓”从零散规则/孤岛代码，收敛为 default/team plan 的确定性基线，并把证据写入计划 diagnostics，便于回放/离线对照/调参。

- 唯一 SSOT（配置，git 跟踪）
  - `config/system/trading_policy_config.json`
- 消费入口（生产语义）
  - `zservices/trading/trading_policy_service.py::apply_trading_policy`
  - 计划生成默认仅对 `default/team plan` 生效（避免影响 per-trader evidence 口径）。

- StopLoss 口径（必须统一）
  - 基准价：`cost_price`（持仓加权平均成本价，来自 `account_snapshot_last.json` / plan generation account_config）
  - 触发依据：`loss_pct = (current_price - cost_price) / cost_price`
  - “趋势延续概率”在生产链路 **不允许返回模拟值**：只能使用本地 OHLCV 的确定性特征（例如 lookback 均线/斜率/回撤），并把计算证据落盘到 diagnostics。

- TradingPolicy.stop_loss_policy JSON schema（稳定字段；允许扩展但不得改语义）
  - `stop_loss_policy.enabled: bool`
  - `stop_loss_policy.baseline_price: "cost_price"`（固定枚举）
  - `stop_loss_policy.lookback_days: int`
  - `stop_loss_policy.min_bars: int`（历史不足时降级：只用 loss_pct；必须写 diagnostics）
  - `stop_loss_policy.severity_ladders: list[{"name": str, "loss_pct": float, "sell_fraction": float}]`
  - `stop_loss_policy.thresholds_by_context: dict`
    - key 维度（两层）：`{plan_context}/{market_env}`
    - `plan_context`：`team`（当前生产只消费 team；预留 future：`trend/stable/opportunistic/explorer`）
    - `market_env`：必须使用 `MarketEnvironment.value`（见 `share/types/market_environment_types.py`）

- 输出契约（计划 diagnostics，facts-only）
  - `diagnostics.trading_policy.stop_loss`
    - `status: success|skipped|partial`
    - `baseline_price: cost_price`
    - `applied_symbols: list[str]`
    - `per_symbol: {symbol: {loss_pct, severity, sell_fraction, trend_evidence, reason}}`
    - `data_warnings: list[str]`

14.2 历史 AutoGen champions/evidence lane：已从当前正式主链删除

- 当前契约只保留结论：AutoGen champions / gate_report / gate_calibration / warm-start / 研究诊断链已退出当前正式主链；RL 训练主路不再读取 AutoGen 老师/冠军，也不再生成 warm-start 数据集。
- 若需要追溯历史运行期文件、退役原因和清理标准，读取 `docs/archive/AUTOGEN_CACHE_RETIREMENT_ARCHIVE.md`；不要把历史 AutoGen 产物恢复为当前正式训练、读板或验收依据。

- Explorer held_add experiment SSOT（C2 证据 lane，按日落盘，facts-only）
  - 路径：`reports/trader_plans/{YYYY-MM-DD}/trading_plan_held_add_experiment_explorer.json`
  - 语义：只包含 explorer 最小 held_add 实验信号，只用于离线评估 `candidate vs candidate_held_add_experiment` 的收益/回撤/换手对照；缺失时必须显式视为 `baseline_compare_missing`，不得伪造通过。
  - 边界：若实验文件已存在但收益/回撤/换手对照字段缺项，必须显式落成 `baseline_compare_incomplete / compare_metrics_missing`，不得把“有文件”当成“已完成风险验证”。
- Offline Eval SSOT（周末对照报告扩展）
  - `runtime_data/trading_plan_offline_eval_last.json` 的 `results.explorer__{h}` 允许只读补 `candidate_held_add_experiment`（结构与 `candidate` 一致）与 `held_add_experiment_*` 覆盖摘要；该字段只服务 C2 证据，不得反向改变生产交易语义。

