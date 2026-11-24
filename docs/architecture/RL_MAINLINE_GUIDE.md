# 文件路径：docs/architecture/RL_MAINLINE_GUIDE.md
# 文件名：RL_MAINLINE_GUIDE.md
# 文件职责：统一承接原 `fix-rl-3.md` 与 `fix-rl-4.md` 的当前 RL 主线说明，作为新人与 AI 的单一正式入口。

# RL 当前主线总文档

> **当前晋级口径（2026-11-03）**：首次正式晋级允许使用合格、最新的 paired policy RAW `recent_fair25d`，并要求双 seed 与完整 selector、账户、费用/滑点、执行语义、PIT 和模型身份。recent 窗口最多滞后 3 个交易日，须有运行前冻结的 freshness facts 和预注册单候选。该窗口可以与候选训练数据相交，作为近期适应性证据；必须明确标记 `research_current_overlap`，不得称为独立 OOS 或未来泛化证据。训练输入预检仍按训练 cutoff；recent freshness 使用独立的同 universe 最新完整数据预检。freshness 或身份不合格时不得晋级。训练后 OOS 用于晋级后监测与回退，不作首次晋级前置条件。双 seed 降低随机初始化赢家风险，但不消除同窗过拟合或重复试选偏差。

> **执行覆盖**：本文较早要求 recent F25D 严格晚于训练 cutoff 的段落为历史口径。当前首次晋级只接受通过冻结 freshness、双 seed 和完整身份校验的 recent F25D；其 overlap 属性保留为事实标签，不单独取消资格。`overlap_diagnostic`（未声明为 recent lane）、缺 freshness facts 或身份不完整的结果仍不可晋级。

> 旧周末离线评估 cron 和全局 `trading_plan_offline_eval_last/history` 写入口已退役。`trading_plan_offline_eval` 任务类型仍由现有研究链使用。定时 `trading_plan_fair25d_baseline_refresh` 由 `scheduler` 送至 `scheduler_iofast`，刷新现任冠军的 `policy_raw_seat_local` 基线。挑战者取证沿本次训练的 paired policy RAW 入口，formal/downstream 用于生产接线检查和独立损耗归因。调度与晋级细则见 [RL 训练治理](RL_TRAINING_GOVERNANCE.md)。

## 1）结论小结
- 目标：收口 RL 当前正式主线为单一入口。
- 收益：减少把历史阶段、训练治理和正式验收看混的风险。
- 验收：`README.md`、`PROJECT_CONTRACTS.md`、howto 与归档文档都指向本文档。

### readiness 的含义（必须区分）

- `RL Optuna batch readiness=not_ready` 表示读板引用的历史批次不满足其完整性或兼容性检查，例如该批次不是四席完整批次，或训练产物与当前 incumbent 的 observation 签名不一致；不能据此判定本轮新研究训练不可启动。
- 该读板主要汇总最近已完成批次的兼容性证据和当前冲突资源；它不替代具体训练 schedule 的输入、日期、PIT、候选数据 preflight，也不等于授予启动许可。
- `run_rl_training_from_schedule.py --mode formal --dry-run` 返回 `success / not_started` 表示训练计划已生成供预览。配对窗口的数据覆盖由 `recent_fair25d_preflight` 给出，能否用于近期配对仍由原 policy RAW 入口按同一窗口核对双方冻结的模型和 PIT 身份。
- 它不表示 RL 训练入口失效，也不表示所有 research-only 实验都被禁止。满足明确假设、固定输入和隔离产物的单席研究仍可运行，但只能用于研究，不能据此替换 incumbent、写正式 registry 或宣称赚钱能力提升。
- 研究训练至少要核实本轮真实输入、日期和版本，并固定 selector、费用、账户、执行语义和窗口；只改变一个可反证因素、隔离产物并禁止 registry 写入。输入研究应显式留痕 schema 差异，不能伪装成兼容现有冠军的续训。正式晋级只允许满足预注册 freshness 的 recent F25D，并要求双 seed 与全部身份/PIT 条件。该门禁不得前移为所有研究启动条件。具体训练 schedule 数据预检未通过时暂停该实验，不能用旧批次 readiness 代替本轮预检。
- RL 高原只读诊断会把 `smoke_precheck`、`research_only` 与 `diagnostic_only` 记录保留为运行事实，但不计入“连续未晋升”或晋级率；它们只能说明链路预检/隔离研究，不构成正式 challenger 证据。没有晋级型证据时，headline 仅以“登记门记录主因”呈现已有 `registry_write_gate_reason`，不是训练阻断或晋级结论；有晋级型证据时才显示“晋级判定主原因”。`dominant_promotion_reason=unknown` 仍表示没有可比较的晋级理由。
- 读板或新 AI 若只看到 `not_ready`，必须同时说明三件事：训练入口是否可运行、研究实验是否允许、正式晋级是否允许；不得把三者合并成一个结论。
- seat 环境的模型 observation/action 保持固定槽数；step info 的 `slot_action_kinds`、bucket 与仓位诊断数组只描述当步真实 active symbols。空补位槽不得计入持有率、动作边界率或平均目标仓位。历史报告若统计了补位，只能作为旧口径审计，不据此判断模型塌缩或选择训练参数；收益、费用和成交结果不因此重算或改写。

## 2）当前正式主线
- 当前正式训练大脑：只有 `trader RL`，不恢复 AutoGen 交易指挥，不新增第二个训练大脑。
- 当前正式训练主链：`zservices/training/rl_training_runtime.py`，默认 `seat_portfolio_v1`、`continuous_target_position` 和 `reward_contract_version=causal_daily_mtm_net_fee_cash_accounted_v4`。四席统一按 `T` 日收盘 observation、`T+1` 开盘成交并扣除 `broker_min5_v1` 费用、`T+1` 收盘估值，学习费后账户 MTM 对数收益；止损事实只作输入、轻量奖惩和诊断，不替模型裁剪目标仓位。A 股一手舍入造成的买入未成交只保留诊断，不计为无效策略动作；真实不可交易、价格异常或资金不足仍处罚。旧 future-shaping pack 的配置、注册和执行入口已退役；旧冠军与 v2/v3 causal 产物继续 serving 或 paired RAW 对比，但不能按 v4 reward/动作语义合同续训，v4 challenger 必须 scratch。
- 训练日期解析：未显式传 `as_of_date` 时，训练批次入口优先读取真实 unified snapshot 刷新回执，再读取最新选股历史；带 `unit_test_refresh` 或 `pytest` 路径的测试回执不得参与自动日期解析。两者都缺失时必须阻断，不得用系统自然日猜测训练截止日；回执中留痕日期来源。
- 动作空间研究边界：`bucketed_target_position` 只能通过现有 `tools/run_rl_training_from_schedule.py` 的显式 research-only 覆盖发起，用于验证连续动作边界饱和或种子方差；该覆盖会强制 `training_release_lane=research_only`、`registry_write_enabled=false`、`disable_incumbent_continue=true`，可使用 smoke 或 formal 长度的研究预算，必须在 manifest 写明 `action_space_family_source=cli_research_override`。普通 formal 默认入口不接收该覆盖；研究产物不写入冠军 registry、正式 latest 或资金/订单/仓位链；正向研究结果仍须经独立 formal challenger、合格 paired policy RAW recent F25D 和双 seed 确认才可申请晋级。
- 算法 seed 拆因只允许通过同一 CLI 的 `--research-algorithm-seed` 发起：canonical `seed` 必须冻结 selection、数据、训练/评估环境，两臂都复用同一个既有 selection artifact，且只允许 `episode_static_v1`。该入口强制 research-only、单次 scratch、禁止 registry write；manifest 必须同时留 effective DataFrame 内容 digest、逐 episode 槽位 schedule digest 和 `training_seed_contract`。任一身份不一致即判实验无效，不得冒充 formal 双 seed 或补第三 seed。
- 当前正式生产接管：第二阶段默认由 `RL incumbent basket serving` 生成 4 个 trader 的正式建议；第一阶段 learning-fields 继续优先接管已持仓调仓动作。
- 当前模型能力验收链为 `formal training -> paired policy RAW recent_fair25d -> 双 seed 共识 -> registry`。recent F25D 必须 freshness lag 不超过 3 个交易日、单候选规则预注册并在开始时冻结输入；显式 recent lane 可接受同窗训练，但保留 `research_current_overlap` 事实标签，且不宣称独立 OOS。未声明的 `overlap_diagnostic` 与 `post_training_oos` 不得启动 seed2 或写 registry。晋级后的 OOS 用于持续监测和回退；formal/downstream 回放另行检查生产接线安全和量化下游损耗。
- `25d` 是 paired policy RAW 配对评价长度，不代表盈利保证。合格 recent F25D 可用于及时的首次适应性晋级，但不等于未来市场验证；双 seed 降低随机赢家风险，不能消除反复试选偏差。训练后 OOS 用于晋级后监测与回退。费后增量接近交易成本或样本噪声时保持 incumbent，不因综合分略高而替换。
- 正式 paired RAW compare 沿用该 run 的 `compare_cfg.min_improvement_threshold` 作为最小费后经济增量；低于阈值记为 `tie/observe`，不因微小噪声更换 incumbent。该阈值不替代双 seed、身份、PIT 或风险安全检查。
- challenger 训练日期与 fair25d 窗口重叠时必须显式标记 `research_current_overlap`，不能冒充独立验证；用户已选择 recent F25D 首次晋级，因此该标签本身不再阻断显式 recent lane。它仍须有成功 preflight 生成的 freshness facts、预注册单候选和完整冻结窗口，且通过双 seed、同 incumbent、同 selector/账户/费用/执行身份和既有安全底线。recent lane 说明近期适应性，不证明未来泛化；未声明的相交窗口仍只能诊断。
- policy-RAW compare 摘要必须声明 `promotion_metric_scope`。首次晋级只接受通过 freshness 与候选预注册校验的 `recent_fair25d`，并核验 paired identity、PIT、账户和执行条件；`post_training_oos` 只供晋级后的监测和回退。仅有独立状态字段、但评分摘要来自其他窗口的 payload，必须拒绝 registry 写入。
- formal-current 订单回放只接受 `execution_semantics=named_seat_t1_open_paper_venue_v1`：canonical order 的计划 `price` 仅用于 T 日估算数量，T+1 fill 必须由真实 open 和 `PaperTradingVenue` 生成。它用于执行安全、下游归因和未来资金公式研究，不得显示为当前冠军模型能力，也不驱动当前生产固定等权；current-incumbents 模型能力读板使用同源 `policy_raw_seat_local`，challenger 首次晋级使用双 seed paired policy RAW recent F25D；OOS 只用于晋级后监测与回退。
- 当前正式 `model_gate` 入口仍在 `zservices/training/rl_training_runtime_promotion.py`，默认 `model_gate_version=rl_model_gate_v2`；自 `2026-05-26` 起，该实现已吸收 `V3-card-1`：
  - trader-aware `window_score_ranges`
  - `max_drawdown / win_rate / RAR / turnover_cost` 也按 trader `primary window` 读取
  - `soft_tol + hard_cap + compensation` 回撤联动门
  - 双 seed 共识只能替代旧综合分，不能越过 PIT、身份、数据完整性或风险补偿失败等安全边界
  - 旧 `120d recent market window` 已退役为历史口径，只允许按 `business_advisory` 只读提示理解，不再作为正式硬门
  - 对外训练窗口统一按 `80+45+25` 理解：`80` 是 OHLCV loader 的 80 自然日取数范围，`45` 是最后 45 行近期适应课程（20 行 observation warmup 与 25 个决策步），`25` 是最新 F25D 的 25 交易日同窗比较；实际行数须经本轮预检，不把三者都称为交易日。配置预检没有加载市场日历时，既有 `effective_total_steps` 保持 `null`，不得用自然日数减观察行数伪造实际步骤；近期/兼容窗口的步骤只表达配置行数上限，实际可用长度仍由加载后的日历和环境确认。历史代码中的 `current_market_window_days=30` 不再是独立训练阶段或业务决策窗口，只作为现有训练内评估/最小样本兼容字段保留；新设计不得围绕它新增逻辑或报告。
  - 手动训练/评估启动时先解析最新完整共同数据日 `E`，固定 `[E-24, E]` 的连续 25 个交易日及其 selector、行情、MarketEnv/板块事实和身份指纹；运行开始后输入不可因新数据到达而改变。已完成报告距其 F25D 末日不超过 3 个交易日时可继续作为当前只读参考，超过 3 个交易日必须在下一次人工运行刷新；3 日阈值不触发自动训练，也不追改正在运行的批次。
  - 当前四席不启用每日/每周自动 RL 训练。每周只读检查 F25D；约每 20--25 个交易日且存在明确改进假设时，才考虑用同一 `E` 同步形成四席 challenger。
  - 历史 `730d long horizon` 只允许按旧 run 的 manifest metadata 追溯理解，不得再当成当前训练课程 reference
  - 对历史 run 的只读重判统一走 `tools/replay_model_gate_v3.py`

## 3）当前结构与边界
- 现状：RL 已具备 self-bootstrap、shadow reset、incumbent/challenger 对照与晋升留痕。
- 边界：不恢复 AutoGen 建议，不新增第二交易大脑、第二套训练环境或 reward pack registry，不把桶位动作拉回正式默认主路；`algo_tune / reward_candidate` 只保留实验身份，未完成因果反例和 paired policy RAW 证据不得升成默认主线。
- 关系：本文档同时回答`今天正式 RL 主线是什么`和`RL 职责如何有界减负`；根目录专项施工文档不再作为当前入口。

## 3.1）已退役的阶段研发链

- “五层职责迁移”、Step C / Step D、H2/H3 阶段完成卡、independent override readiness 和 same-direction assist apply-candidate compare 均已退役。
- 这些内容没有正式交易、资金、订单、仓位、训练或晋级消费者；历史文档、报告和 runtime 文件不得作为当前契约、晋级证据或正式计划输入。
- 当前仍保留的业务证据只有：held-action 事实归因、Team Gate held-quality shadow、selector quality、paired policy RAW recent F25D 首次晋级与训练后 OOS 晋级后监测/回退证据、formal/downstream 独立归因、profit-path、RL manifest / registry / 晋级证据。
- selector quality 的 RL 归因按 trader 独立判断标签成熟度：某一席成熟时可用于该席只读归因，其他席位仍显示 unavailable；只有四席都成熟时，才可称为四席完整质量读板。部分席位可用不等于正式晋级证据，也不改变训练或 registry 门禁。
- 人话：不再维护“阶段做到了哪一步”的审批展示；只维护能解释真实计划、收益或模型晋级的证据。

### 学习意图主读口

- 当前正式主读字段是 `local_intended_target_position_before_position_sizing / local_urgency_before_rebalance_scheduler / local_action_intent_before_h3_team_gate_orders`。
- 旧字段 `trader_intended_target_position / urgency / trader_local_action_intent` 只做历史事实留痕，不再作为正式 runtime 输出或读板 fallback。
- 历史计划若只有旧字段，必须显示为 `legacy_learning_intent_unsupported` 或等价缺口。
- 不得恢复 legacy fallback。
- 人话：学习意图已经换成 `local_*`，旧字段不能再当兜底答案。

### 冻结字段和禁止误读

- 不删除或停输：`effective_scores`、`ranked_symbols`、`target_position`、`action_hint`、`signal_action`、`held_keep / held_reduce / held_exit / held_add`。
- 不改变：`orders`、`positions`、`reward`、`observation`、`action_space`、`training_label`、`serving_default_inputs`。
- 不允许把下游最终结果回灌成 RL 局部意图：`position_sizing_final_target_position`、`scheduled_target_today`、`desired_delta_position`、`orders / positions`、H3 final decision、Team Gate final weight。
- 人话：职责接班不等于所有旧字段都能拔，也不等于把仓位器、订单、Team Gate 的最终答案倒灌回 RL。

### 后续开发入口与停止条件

- 推荐方案：把当前阶段归档为完成；后续若要提升真钱能力，单独看 `upstream_selection_loss / team_gate_loss`。
- 字段删除只能按`单字段组 replacement contract + 全消费者迁移 + 同轮测试和文档更新`推进。
- 改 `reward / observation / action_space / training_label / serving` 必须走 `model_contract_first_workflow`。
- H3 扩大行为和 Team Gate 席位 / 风险硬线，都只能另开独立真钱工作流。
- 旧流水追溯看 Git 历史、runtime JSON、正式 brief/review 和已落盘 reports；本文档不保存逐轮 Docker 命令和单次窗口数字。
- 若说不清`谁生产、谁消费、谁受影响`，停止高影响编码。
- `d1_observation_v11_global_market_env_candidate` 只压缩 v10.3 在 8 个 slot 重复的同日 16 个 raw MarketEnv facts，固定从第一个非补位 active slot 读取一次，维度由 597 降至 485。真实冻结输入已完成同日对齐审计与共同特征等价验证；普通 MLP 第一层的确定性权重折叠进一步证明，完整 8 槽输入上的 v10 action/value 可在浮点精度内迁移到 v11。2026-07-30 stable、trend、explorer 完成一次性确定性冠军迁移，当时四席统一到 v11，104 份同源计划业务字段与 fair25d 指标完全等价。各席当前允许的训练与 serving schema 以 [项目契约](PROJECT_CONTRACTS.md) 所指向的共享映射为准。实际在席模型从正式 registry 和对应 manifest 核对。
- `d1_observation_v12_holding_age_candidate` 只在 v11 每槽增加 `slot_holding_age_ratio_20d`，把可信剩余 lots 的数量加权交易日年龄以 20 日封顶归一化，8 槽维度为 493。它仅用于 trend research-only 单变量验证；serving 的 T+1 兼容伪日期不能进入年龄，缺真实日期即为 0。v12 不改 reward、PPO、selector、风控、资金或执行，smoke 未证明正向行为前不得进入 paired policy RAW compare。
- v11 的前提不是“字段来自同一市场表”，而是每个 active slot 在同一 `current_step` 真正处于同一交易日。训练侧已在 MarketEnv 接合点按真实市场日历统一各 slot：停牌/缺失日只前填过去已知价格用于估值，强制 `volume=0` 并复用既有可交易性检查阻断成交；不得后填、伪造价格或用未来缺失筛股。每次变更后须以冻结真实输入及确定性 seat 抽样复验同日一致。v10.3 已退出正式 serving 白名单；源 artifact 只作历史审计，误写 registry 必须 fail-closed，不得自动或静默回退。
- 每个正式 RL run 在启动时必须把 `market_env_model_version_id` 固化进既有 manifest，训练与同 run 评估优先只读该版本的 `market_env_daily_facts__{index}__{version}.csv`。绑定文件缺失，或其版本身份已通过校验但结束日期覆盖不足时，允许沿同一 canonical builder 在当前进程内按原绑定版本重建；模型版本、PIT 截止、日期范围与内容摘要必须进入既有训练输入身份，且不得写全局 facts 或 pointer。缺版本、空/损坏文件、版本不一致、PIT 不合格、起始范围不足或重建后日期覆盖仍不足都必须失败；不得改读 active 指针。显式指定旧版本只用于对冻结 incumbent 做单变量比较，不能把旧版本重新设为 MarketEnv active。
- 正式 `RL incumbent serving` 同样只按 incumbent manifest 的 `market_env_model_version_id / index_symbol / lookback_days` 复用同源 MarketEnv facts，并通过既有 raw-facts 接合 helper 补齐模型声明的字段；绑定版本、日期覆盖、字段接入或数据管理器缺失时必须 `fail-closed`，不得以全零 observation 静默推理。该规则不改变 reward、selector、资金、订单或仓位语义。
- 若只是在补说明、补清单、补读板，却不能产生代码行为、消费者迁移、输入输出调整、配置契约切换或测试验证，停止扩写材料。
- 若要删除共享字段，必须先证明所有正式消费者已迁移，且 `target_position / action_hint / orders / positions` 等无差异 fixture 通过。

## 4）当前正式契约（最小必记版）
- 核心语义：`incumbent`、`challenger`、`training_mode=scratch / self_bootstrap_continue / shadow_reset_candidate`。
- 硬约束：续训只允许同 trader 内部；`model_compatibility_signature` 不兼容时必须显式降级为 `scratch` 或影子候选；observation / env / action 语义变化后不允许硬续旧模型。仅删除可证明同值重复字段的一次性确定性迁移属于结构等价转换，不是续训；它不得改变任何学习参数或借机调整模型行为。
- 优化身份证：`optimization_lane=baseline / algo_tune / reward_candidate`，只做 facts-only 留痕与读板解释。
- 正式验收字段：`total_return / max_drawdown / win_rate / profit_factor / execution_diagnostics.cost.turnover / promote / keep_incumbent`。
- 生产接管阶段：第一阶段保留 learning-fields 优先接管持仓后的 `held_add / held_reduce / held_exit`；第二阶段默认在 `trader snapshot` 层接入 `per-trader RL incumbent basket serving`，正式路径只认冠军注册表。

## 5）reward 边界
- 正式 step reward 只读取 T+1 时已经发生或可知的逐日费后账户净值、换手、真实无效动作、持仓数与风险事实；成交费用已进入现金和购买力，不再从 reward 重复扣除。`buy:lot_size_blocked` 属于一手舍入后的执行未成交，只保留诊断，不计入无效动作惩罚。多日价值由 `gamma + GAE` 累积。
- H5/H10/H20/H60 未来收益、未来峰值和未来回撤只用于 research-only 后验、机会边界和参数假设，不得进入 observation、reward、action 或 serving。
- 可优先进入候选白名单：使用当时已知事实的防大亏轻量代理项、真实成本代理项。
- 明确不进 reward：固定买卖节奏、固定持有天数、目标仓位桶、分批买卖、市况阶段、选股提示/显式仓位建议、直接把整体统计值硬塞进 step reward。
- 升级条件：单变量、scratch、因果反例通过，并在合格的 recent F25D 中，经双 seed 共识战胜同一冻结 incumbent；训练 reward 变大或晋级后的 OOS 监测都不能替代首次晋级证据。
- 已关闭候选：`explorer_short_horizon_capture_candidate_v1` 的同池 smoke 虽提高费后收益和持有持续性，但扩大回撤与费用且未改善平均仓位，已退出可执行 pack；不得原样重跑或枚举相邻时域权重。

## 6）当前入口与历史关系
- 当前入口：`README.md`、`docs/architecture/PROJECT_CONTRACTS.md`、本文档及相关 howto。
- challenger 研究 / 挑战阶段的方法入口：`docs/architecture/RL_CHALLENGER_TRAINING_PLAYBOOK.md`。
- 正式训练与验收入口：实现主入口为 `tools/run_rl_training_from_schedule.py`、运行时为 `zservices/training/rl_training_runtime.py`；`scheduler` 的 `TRAINING_SCHEDULE_RUNNER` 只是批量 CLI 编排适配器，历史兼容的 `RL_TRAINING` 是单席叶子任务，不是第二个环境、reward、评估或 registry 主链。两者最终都调用同一 runtime，并复用 `runtime_data/tmp/locks/rl_training_batch__{trader}.lock` 做运行期互斥；当前默认 cron/训练 schedule 关闭时不会自动启动。模型冠军比较使用冻结同窗 paired policy RAW compare，formal 结果单独检查生产接线安全和下游损耗。
- “静态路径 / 动态任务”术语只描述执行层：schedule 配置和候选参数是静态输入，scheduler 可以动态创建任务，stage2 也可以按决策日使用已冻结的逐日 selector 快照；它们不代表第二个 RL 模型、第二套环境或第二个正式评估契约。首次正式晋级只使用现有 paired policy RAW 的 recent F25D、双 seed 和同一冻结 incumbent；训练后 OOS 留作晋级后监测/回退。
- 历史文档：`fix-rl-3.md / fix-rl-4.md` 只作历史背景，不再作为根目录活跃主线。

## 6.1）恢复 `/goal` 的当前统一口径

- 可以恢复 `/goal` 推进，但不应原样沿用旧提示词。
- 当前恢复 `/goal` 时，至少要同步 6 条事实：
  - 主研究目标先收口到“先做出同窗、同语义、相对 incumbent 结构性更优、可晋级的 challenger”，`3.5%` 仍保留为中期 research 目标，不再压过 challenger-first 主目标。
  - 现任冠军与 challenger 的模型能力 compare，统一使用最近连续交易日 `25d`、同一冻结 selector / 账户 / 费用 / 滑点的 `policy_raw_seat_local` 动态策略回放。
  - 晋级主指标是显式 scope 下 policy RAW `profitability_after_fee` challenger-incumbent 差值；recent F25D 需 freshness facts 与双 seed，OOS 保留为晋级后监测和回退。回撤、formal 收益与未声明的 overlap 只作独立诊断。PIT、身份、账户和数据完整性仍是安全阻断；绝对风险、成本和流动性只有在已有风险预算/执行契约提供可验证上限时才阻断。双 seed 降低随机赢家风险，但不能证明未来收益。
  - rolling20 整体已退役，不再生产、展示或参与 Optuna、诊断、门禁、双种子和晋级；旧产物中的相关字段只作历史审计。
  - `20d total_return` 已退出主读法，不再把 incumbent 历史 `20d` 结果当永久公平基线。
  - 不预设哪一席是当前最弱项；研究优先级须按最新同身份、同窗的 current-incumbents policy RAW fair25d 和选股/动作/执行归因重新确定。单个窗口的落后只形成诊断线索，不足以直接启动 RL challenger 长训。
- 当前 active run 若已处于 `stale_running_without_active_task` 或等价悬挂状态，只能作为中断事实，不得再当作有效进行中的 active evidence。
- 训练运行已创建 manifest 后，如收到 Python 可处理的 `KeyboardInterrupt` 或 `SystemExit`，runtime 必须先将该 manifest 收敛为 `failed`，写明 `training_interrupted:<interrupt_type>`，随后继续向调用方抛出原中断；`SIGKILL`、宿主机断电等不可处理终止仍可能留下 `running` 残留，只能按上述中断事实处置，不能作为可晋级产物。
- `selector_daily_held_first_v1` 的 PIT 逐日候选并集必须以 `stage2_candidate_scope_semantics=pit_daily_union_v1` 进入 compatibility signature，缺字段的旧 artifact 只能 compare、不得 continuation。新 artifact 先以 `provisional_fail_closed` 保存；policy RAW request 缺失、未执行、未 ready 或证据不完整时必须保持 `keep_incumbent` 且 gate 为 false，但不阻止完整运行在 learning-fields shadow 成功、completed manifest 已落盘后转为 `final`。这里的 `final` 只表示产物结构完整，不表示具备晋级资格；只有正式 RAW 晋级证据通过后才允许发布 registry/serving。失败 artifact 标记 `failed_run_ineligible`，不得进入 best-incumbent fallback。
- 恢复 `/goal` 时，若仍要开长跑，开跑前必须先说明：
  - 本轮目的；
  - 为什么现在跑；
  - 训练量为何合适；
  - 通过标准；
  - 失败标准。
- 人话：
  - 现在可以继续 `/goal`，但要先把目标词从“直接冲 3.5%”改成“先做出能在当前同窗公平 compare 下打赢 incumbent 的 challenger，再看它能不能继续逼近 3.5%”。

## 7）停止条件
- 若 README / PROJECT_CONTRACTS / howto / 归档文档都已指向本文档，则视为接班完成。
- 若后续要重开更大 RL 方案，必须先说明改什么、为什么更贴近赚钱、正式怎么验收，再进入当前主线。
