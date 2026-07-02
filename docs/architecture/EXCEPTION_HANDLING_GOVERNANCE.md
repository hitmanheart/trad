# 文件路径：docs/architecture/EXCEPTION_HANDLING_GOVERNANCE.md
# 文件名：EXCEPTION_HANDLING_GOVERNANCE.md
# 文件职责：定义异常处理策略的正式治理边界，并登记 `risk_manager` 当前使用面的风险分级。

# 异常处理治理（正式口径）

## 结论小结

- 目标：把"异常发生后到底是立刻报错、记录后继续、还是允许受控降级"写成统一规则，避免不同模块各自理解。
- 为什么要做：如果关键风控链路把异常悄悄吞掉，最直接的后果不是"代码不好看"，而是仓位、止损、风险评分可能继续沿用错误值，最后影响实盘是否该买、该减、该停。
- 做完如何判断有没有用：看 3 件事--关键链路不再允许 `SILENT`（静默处理，人话：系统自己吞掉异常不告诉你）、`fallback_value` 都有明确业务含义、`risk_manager` 的使用点已经分级登记并可在 Docker 内验证。

## 1）治理目标与范围

- 本文治理对象：
  - `zinfra.exception_handlers.exception_handler(...)`
  - `ExceptionHandlingStrategy.FAIL_FAST`
  - `ExceptionHandlingStrategy.RETRY`
  - `ExceptionHandlingStrategy.LOG_AND_CONTINUE`
  - `ExceptionHandlingStrategy.FALLBACK`
  - `ExceptionHandlingStrategy.SILENT`
- 本文不改变现有业务语义，只定义：
  - 哪些策略允许用于哪类链路
  - 使用前必须说明什么
  - 当前重点模块的风险盘点结果

## 2）策略边界（强约束）

- `FAIL_FAST`
  - 适用：正式交易、风控硬线、关键数据契约校验
  - 业务含义：一旦异常，立刻中断，让操作者明确知道"这次结果不能信"
- `RETRY`
  - 适用：临时网络抖动、短时外部依赖失败
  - 业务含义：先尽量自救，但最后一次失败仍必须抛出，不能伪装成功
- `LOG_AND_CONTINUE`
  - 适用：辅助更新、审计、观测、可丢失但不改变主决策语义的步骤
  - 强约束：只能用于"即使这一步失败，后续主决策仍然有清晰、可接受默认语义"的场景
- `FALLBACK`
  - 适用：确实存在"业务认可的稳定降级值"的场景
  - 强约束：`fallback_value` 必须能解释"为什么这个值不会把关键决策带偏"
- `SILENT`
  - 适用：仅限非关键观测路径、best-effort 证据统计、不会影响交易/风控结果的辅助动作
  - 禁止：正式交易决策、正式风控判断、仓位计算、止损止盈判断、关键状态更新
  - 额外要求：默认只允许记录 best-effort 证据；若链路对可观测性有硬要求，必须改用 `FAIL_FAST` 或至少 `LOG_AND_CONTINUE`

## 3）使用前确认清单（强约束）

- 每次新增异常装饰器前，必须先明确：
  - 这个函数是否会直接影响"买不买、买多少、何时止损"
  - 异常时返回的 `fallback_value` 是否会被后续正式链路继续消费
  - 如果降级值被使用，具体会影响哪个交易或风控决策
- 若答案属于以下任一情况，禁止使用 `SILENT`：
  - 会改变正式交易动作
  - 会改变风险评分、风险限制、仓位限制
  - 会改变止损止盈或退出判断
- 若选择 `FALLBACK`，必须至少写清：
  - 降级值的业务语义
  - 为什么该值不会放大风险
  - 验收方式是什么
- 若选择 `LOG_AND_CONTINUE`，必须至少写清：
  - 失败后哪些状态可能不更新
  - 下游是否允许使用旧状态继续工作

## 4）`risk_manager` 当前使用面风险清单

- 当前代码事实：
  - `strategies/risk/risk_manager.py` 未显式使用 `SILENT`
  - 该模块主要使用 `LOG_AND_CONTINUE` 与 `FALLBACK`
  - 风险不在"有没有 `except Exception`"本身，而在"异常后是否继续给主链返回值"

### 高关注（直接影响正式风控/仓位/止损语义）

- `strategies/risk/risk_manager.py:258` `optimize_risk_params`
  - 当前策略：`FALLBACK`
  - 当前降级值：`{}`
  - 风险说明：若异常时返回空字典，下游若把它当成"没有需要调整"，可能错过应当收紧风险参数的时点
- `strategies/risk/risk_manager.py:422` `_update_portfolio_risk_score`
  - 当前策略：`FALLBACK`
  - 当前降级值：`0.5`
  - 风险说明：固定风险分数可能掩盖真实组合风险，过高会误杀机会，过低会低估回撤风险
- `strategies/risk/risk_manager.py:448` `_check_portfolio_risk_limits`
  - 当前策略：`FALLBACK`
  - 当前降级值：`is_compliant=False`
  - 风险说明：这是偏保守的 fail-closed（保守关闭，人话：宁可先不放行），方向较安全，但要确认不会造成长期"全部拦截"
- `strategies/risk/risk_manager.py:494` `_check_risk_limits`
  - 当前策略：`FALLBACK`
  - 当前降级值：`(False, "风险检查失败")`
  - 风险说明：同样偏保守，能避免超限开仓，但若异常过多，会让系统长期不给过，影响执行效率
- `strategies/risk/risk_manager.py` 历史 `check_stop_loss_take_profit`
  - 当前策略：`RETIRED`
  - 当前降级值：无；接口已退役删除
  - 风险说明：旧固定阈值止盈止损不再承担业务职责；后续不得为兼容历史研究链恢复该接口
- `strategies/risk/risk_manager.py:798` `size_positions`
  - 当前策略：`FALLBACK`
  - 当前降级值：`{}`
  - 风险说明：异常时返回空结果，可能导致计划仓位缺失或下游把"没有仓位建议"误解成"无需交易"

### 中关注（直接影响内部状态，但通常不是最终放行裁决）

- `strategies/risk/risk_manager.py:157` `update_risk_parameters`
  - 当前策略：`LOG_AND_CONTINUE`
  - 风险说明：更新失败后配置可能保持旧值，后续判断继续沿用陈旧阈值
- `strategies/risk/risk_manager.py:189` `update_trader_performance`
  - 当前策略：`LOG_AND_CONTINUE`
  - 风险说明：交易员表现未更新时，风险预算调整可能滞后
- `strategies/risk/risk_manager.py:234` `_adjust_risk_params_based_on_volatility`
  - 当前策略：`LOG_AND_CONTINUE`
  - 风险说明：波动率异常未被吸收进参数时，个股风险敞口可能保持旧状态
- `strategies/risk/risk_manager.py:320` `set_asset_specific_risk`
  - 当前策略：`LOG_AND_CONTINUE`
  - 风险说明：个股特定限制未写入时，下游只能退回全局默认限制
- `strategies/risk/risk_manager.py:762` `set_expected_return`
  - 当前策略：`LOG_AND_CONTINUE`
  - 风险说明：预期收益未写入会影响后续解释与辅助判断，但通常不应直接决定硬风控放行

### 当前结论

- 推荐保持本轮最小改动：
  - 先修线程安全与证据完整性
  - 先把关键边界写入正式文档
  - 暂不直接改 `risk_manager` 的运行语义，避免把真实业务口径一次改太多
- `2026-04-04` 第二轮最小落地口径：
  - `check_stop_loss_take_profit`：当时继续保留 best-effort，但异常时优先保住 `current_price`，不再把事实价格轻易回成 `0.0`；该历史业务语义已被 `2026-07-02` 退役口径覆盖
  - `size_positions`：异常时优先回退为"原目标仓位规范化 no-op"，避免空字典让仓位建议像是消失
  - `optimize_risk_params`：异常输入时优先沿用当前 `config` 快照，而不是返回空字典
- `2026-04-04` 第三轮质量收紧口径：
  - `_update_portfolio_risk_score`：取消装饰器默认降级，不再使用固定 `0.5` 伪装风险分数
  - `_check_portfolio_risk_limits`：取消装饰器默认降级，改为显式 `is_compliant=False` + `details.error`
  - `_check_risk_limits`：取消装饰器默认降级，改为显式 fail-closed 返回，直接说明是哪类输入/配置非法
- `2026-04-04` 第四轮质量收紧口径：
  - `optimize_risk_params`：取消装饰器默认降级，仅保留函数内部"非法输入 -> 当前配置快照"的显式语义
  - `check_stop_loss_take_profit`：当时取消装饰器默认降级，仅保留函数内部"尽量保住真实价格事实"的 best-effort 语义；该历史业务语义已被 `2026-07-02` 退役口径覆盖
  - `size_positions`：取消装饰器默认降级，仅保留函数内部"失败时回退为原目标仓位"的显式 no-op 语义
- `2026-06-16` 现状复核：
  - 上述 3 个高关注函数当前已按"去外层隐式 fallback、保留函数内显式降级"落地。
  - 本轮只补残余尾差：`optimize_risk_params` 遇到非法 `market_volatility` 时，也应回到当前配置快照，避免把脏输入继续带进正式风控解释。
- `2026-07-02` RL 止盈止损语义收口：
  - `check_stop_loss_take_profit` 固定阈值止盈止损接口已退役删除，不再保留兼容桩。
  - 业务原因：正式 / research 训练风险压力统一走 `TradingPolicy.stop_loss_policy` 的 `formal_trading_policy_v1` 口径；旧固定止盈会干扰赚钱质量与后续判断。隔离研究链历史数据可按当前口径重建，不保留旧固定止盈业务兼容。
- `2026-04-04` 第五轮质量收紧口径：
  - `update_risk_parameters`：取消 `LOG_AND_CONTINUE`，非法参数直接报错，避免继续沿用旧阈值却没有明确信号
  - `update_trader_performance`：取消 `LOG_AND_CONTINUE`，因为真实调用方已经有外层 `try/except`，无需再在函数内隐式吞错
  - `_adjust_risk_params_based_on_volatility`：取消 `LOG_AND_CONTINUE`，并修复其对 `asset_specific_risk` 结构处理错误、以及"高波动反而放大仓位上限"的方向性 bug
  - `set_asset_specific_risk` / `set_expected_return`：取消 `LOG_AND_CONTINUE`，配置写入失败必须显式暴露
- `2026-04-04` 第六轮外围边界治理：
  - 正式交易计划生成：移除对 `RiskManager.get_hard_risk_limits / size_positions` 的局部吞错，改由计划生成顶层统一兜底为 `status=error`
  - 训练 runtime 的风控状态刷新：保留外层保护，但必须把失败事实写入显式状态字段，避免训练链路看起来正常、实际风控状态已失真
- `2026-04-04` 第七轮 runtime 风控边界治理：
  - `_SeatPortfolioEnv / _MultiSymbolTradingEnv` 的 `_refresh_symbol_env_runtime_state(...)`：保留训练保护，但显式写入 `risk_manager_runtime_state_status/error`
  - `risk_pressure_summary` 构建链路：移除对 `check_stop_loss_take_profit` 的重复包裹式吞错，统一改为显式参数解析与单一事实来源
- `2026-04-04` 第八轮训练诊断显式状态治理：
  - `action_diagnostics`：新增 `status/errors/notes/diagnostics_state`，不再让"部分统计失败"伪装成完整诊断
  - `bucket_action_usage / continuous_action_usage / action_space_summary`：改为组件级状态登记；不适用的组件显式标记 `not_applicable`
  - `compare_summary`：新增 `status/errors/notes/diagnostics_state` 与 `turnover_cost_ratio_source`，明确换手成本比到底来自真实诊断还是默认补位
  - `reward_decomposition_report`：沿用现有显式 `status`，并补充上游动作/成本诊断状态，避免奖励拆解报告看起来"ready"但上游其实已失真
- `2026-04-04` 第九轮晋升门禁收紧：
  - `_evaluate_promotion_decision(...)`：新增 `challenger_compare_summary.status` 正式门禁
  - 业务口径：只要 `compare_summary.status != ready`，即使当前没有 incumbent（现任正式模型，人话：还没人上岗），也不允许把 challenger（挑战者模型，人话：本次新训练模型）晋升为正式模型
  - 原因：诊断已明确失真时，继续写入正式 registry（正式注册表，人话：会被后续系统当成可用正式模型）比"暂时没有正式模型"更危险
- `2026-04-04` 第十轮 registry 写入层二次保险：
  - 正式 registry 写入前，再独立检查一次 `promotion_decision.promoted` 与 `compare_summary.status`
  - 业务口径：只有"决策层允许晋升 + compare_summary.status=ready"同时成立，才允许写入正式 registry
  - 防护目的：即使将来有人误改前面的晋升判断，写入层也不会把诊断失真的模型放进正式模型池
- `2026-04-04` 第十一轮 promotion evidence / handoff 同步透传：
  - `tools/write_rl_training_handoff.py`：补充每个 trader 的 `registry_write_gate` 人话摘要
  - `zservices/trading/promotion_evidence_service.py`：补充最近 RL batch 的正式上岗门禁 facts-only 快照，并把摘要附到 `recommendation`
  - 业务口径：训练批次一旦出现"compare_summary 未就绪导致正式上岗被拦"，交接文档和晋升证据都必须直接看得到
  - 防护目的：避免"训练看起来结束了"被误读成"已经具备正式上岗质量"，从而把不能实盘的模型误当成可发布模型
- 业务判断：
  - 这 3 处可以取消默认降级，原因是它们调用面集中、都属于正式风控判断，继续保留"像是真的 fallback"比直接失败更危险
  - 取消的不是"所有错误都抛异常到最外层"，而是取消"装饰器把异常偷偷变成固定默认值"；正式链路改为显式失败、显式原因，更利于保业务质量
  - 对 `optimize_risk_params / size_positions`，当前更合适的做法是"去掉外层隐式 fallback，保留函数内部显式降级"，因为这些函数仍承担计划/训练辅助职责；这样既不伪装结果，也不粗暴掐断主链
  - `check_stop_loss_take_profit` 不再承担计划/训练辅助止盈止损职责；旧函数接口已删除，避免旧固定阈值误触发业务信号
  - 对剩余 `LOG_AND_CONTINUE`，当前更合适的做法是"把隐式吞错移到更靠外、已经有上下文的调用方"，不要在风控更新函数内部悄悄失败
  - 对外围调用方也要分层：正式计划入口不应在局部悄悄跳过风险步骤；训练 runtime 可以保留最外层保护，但必须把失败事实显式暴露出来
  - 对 runtime 内部辅助链路，当前更合适的做法是"保留一层训练保护，但把失败事实挂到 env/info 上"，避免训练数据看起来正常、实际风控状态已经失真
- 后续若继续治理，优先顺序建议：
  - 第一优先：复核 `_update_portfolio_risk_score` 的固定 `0.5` 是否应替换成显式失败事实
  - 第二优先：复核 `size_positions` / `optimize_risk_params` 的空结果是否需要更强的调用方保护

## 5）本轮代码修订契约

- 本轮允许的代码修订：
  - 给 `SILENT` 证据计数增加线程锁
  - 锁内只做计数与快照
  - 锁外再落盘 best-effort 证据
- 本轮不做：
  - 不改 `risk_manager` 各函数的正式业务返回值
  - 不把 `LOG_AND_CONTINUE` / `FALLBACK` 大规模改成 `FAIL_FAST`
  - 不新增新的异常策略

## 6）验收方式

- 文档验收：
  - `docs/architecture/PROJECT_CONTRACTS.md` 已登记本文入口
  - 本文已明确 `SILENT` 禁用范围和 `risk_manager` 风险清单
- 代码验收：
  - 并发调用 `SILENT` 计数时，计数不再丢失
  - 证据写入使用快照，不直接把共享全局字典传给 writer
- Docker 验收：
  - 在容器内运行异常处理相关测试
  - 至少覆盖：证据写入、并发计数、`silent_strict`、环境变量 strict 开关
