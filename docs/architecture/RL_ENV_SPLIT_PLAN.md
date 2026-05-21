# 文件路径：docs/architecture/RL_ENV_SPLIT_PLAN.md
# 文件名：RL_ENV_SPLIT_PLAN.md
# 文件职责：为 `zservices/training/rl_training_runtime.py::_SeatPortfolioEnv` 提供只读拆分设计稿，统一当前结构、目标结构、迁移动线、兼容层和停止条件。

# RL Env 拆分设计稿

## 结论小结

- 目标：把 `_SeatPortfolioEnv` 的可拆范围、不可拆范围、兼容面和迁移动线写清楚。
- 为什么要做：这个类直接决定 RL 训练和 serving 的 observation、action、reward、交易执行和风控状态推进；如果只为了缩短主文件行数就直接搬类，最坏后果不是“代码不好看”，而是训练行为漂移，影响后续真钱冠军质量判断。
- 做完如何判断有没有用：
  - 新协作者能明确知道现在不能直接整类搬家；
  - 真要拆时知道先补什么测试、先迁什么 helper、哪些 import/patch 面不能断；
  - 后续治理不会因为“想缩短文件”而误碰正式训练主链。

## 1）当前结构

### 1.1 当前角色

- 当前正式宿主：`zservices/training/rl_training_runtime.py`
- 当前核心类：`_SeatPortfolioEnv`
- 当前核心事实：
  - 类体约 `2266` 行；
  - `step()` 约 `631` 行；
  - 方法约 `49` 个；
  - 它不是纯训练私有类，还被 serving 与测试直接依赖。

### 1.2 谁生产、谁消费

- 生产者
  - `zservices/training/rl_training_runtime.py`
    - 训练运行时创建 `_SeatPortfolioEnv`，供正式 RL 训练使用。
  - `zservices/training/rl_serving_runtime.py`
    - live serving 复用 `_SeatPortfolioEnv` 的 observation / action contract，构造当前席位推理环境。

- 消费者
  - 训练主链：
    - `tools/run_rl_training_from_schedule.py`
    - `zservices/training/rl_training_runtime.py`
  - serving 主链：
    - `zservices/training/rl_serving_runtime.py`
  - 测试：
    - `tests/zservices/training/test_rl_training_runtime_env.py` 直接实例化该类做行为验证；
    - `tests/unit/zservices/test_rl_serving_runtime.py` 会 patch `rl_serving_runtime._SeatPortfolioEnv`。

### 1.3 当前职责分组

- A. 初始化与契约装配
  - observation_space / action_space
  - feature 开关
  - risk manager runtime 绑定
  - seed / symbol universe / seat 大小

- B. 交易执行约束
  - T+1 可卖
  - A 股一手凑整
  - 涨跌停 / 停牌 / 可交易检查
  - 买卖记录、成交统计、费用口径

- C. 风控与资金状态
  - runtime risk params
  - risk pressure
  - cash reserve
  - holding count band
  - buy-side risk controls

- D. observation 状态构造
  - symbol block
  - slot position context
  - live risk pressure summary
  - state vector 拼装

- E. 训练 episode 生命周期
  - `reset()`
  - `step()`
  - performance / diagnostics summary

### 1.4 当前直接风险

- `step()` 同时处理动作归一、卖出、买入、risk response、reward、info、episode summary，耦合最重。
- serving 侧不是只读导入常量，而是直接依赖该类；整类移动会立刻影响线上推理构造。
- 测试不只是黑盒结果，还直接 patch / 直接实例化旧路径；简单移动文件会先炸 import 面，再炸行为面。

## 2）当前结构为什么不能直接整类拆分

- 我支持“治理大文件”，但**不支持现在直接把 `_SeatPortfolioEnv` 整类搬到新文件**。
- 支持点：
  - 主文件过大，长期维护成本高；
  - Env 语义已经足够重，继续在一个超大文件里迭代，出错面会扩大。
- 反对点：
  - 现在缺的是行为等价证据，不是“文件位置”本身；
  - 一次移动同时触发训练、serving、patch、测试路径变化，风险过大；
  - 直接拆类并不会自动缩短 `step()` 的业务复杂度，只会把复杂度换个位置。

### 2.1 不拆会有什么后果

- 短期后果：主文件仍然偏大，阅读成本高。
- 长期后果：如果一直不做任何准备，未来想拆时还是得重新做一遍消费者盘点和行为护栏。
- 概率和影响判断：
  - “继续保持现状”是中等维护压力；
  - “贸然整类拆分”是高概率引入训练/serving 漂移的高影响风险；
  - 因此当前更省心方案是先补拆分设计和 golden 行为护栏，再决定是否进入代码迁移。

## 3）目标结构

## 3.1 推荐目标结构（最小入侵方案）

- 对外接口先不变：
  - `zservices/training/rl_training_runtime.py` 继续作为 `_SeatPortfolioEnv` 的正式导出入口。
- 内部逐步解耦：
  - 阶段 A：只把纯函数、纯 summary builder、纯诊断 helper 移到强关联子模块；
  - 阶段 B：若 golden 行为对比稳定，再考虑整类移动；
  - 阶段 C：整类移动后仍在 `rl_training_runtime.py` 保留极薄 re-export。

### 3.2 推荐命名

- 第一阶段纯 helper 模块：
  - `zservices/training/rl_training_runtime_seat_env_support.py`
  - 职责：只承接 `_SeatPortfolioEnv` 使用的纯函数、纯诊断、无状态拼装逻辑。

- 第二阶段整类宿主模块（仅在 golden 行为充分后再考虑）：
  - `zservices/training/rl_training_runtime_seat_env.py`
  - 职责：承接 `_SeatPortfolioEnv` 类定义与紧耦合私有方法。

- 保持主入口：
  - `zservices/training/rl_training_runtime.py`
  - 职责：继续保留正式训练 runtime 入口，并对外 re-export `_SeatPortfolioEnv`。

### 3.3 不推荐的目标结构

- 不推荐直接把 `step()` 拆成多个跨文件业务对象后一次性接回。
- 不推荐新建第二套 Env 抽象层、interface 层、adapter 层。
- 不推荐先改 serving 去读新路径，再回头补训练。
- 不推荐把 `_SeatPortfolioEnv` 迁到现有 `rl_training_runtime_env.py`，因为该文件已承担 env family / observation profile 解析语义，继续塞入完整席位环境会加重歧义。

## 4）迁移动线

### 4.1 当前结构 -> 目标结构

- 当前结构：
  - `_SeatPortfolioEnv` 位于 `rl_training_runtime.py`；
  - 训练与 serving 共用这个类；
  - 测试直接 import / patch 旧路径。

- 目标结构：
  - 正式导出路径短期保持不变；
  - 内部纯 helper 先外提；
  - 只有在 golden 行为一致后，才把整类移动到 `rl_training_runtime_seat_env.py`；
  - `rl_training_runtime.py` 仅保留极薄 re-export 和调用入口。

### 4.2 推荐四阶段

- 阶段 0：只读盘点
  - 完成消费者清单、patch 面、golden 对比项清单。
  - 当前文档即承担这个阶段产物。

- 阶段 1：golden 行为护栏先行
  - 新增或补强以下对比，不改业务语义：
    - 同一固定输入下 observation shape 一致；
    - observation 数值一致；
    - action_space 类型/shape 一致；
    - reward 一致；
    - `info.trades / invalid_action_count / turnover_value / fee` 一致；
    - T+1 可卖、一手凑整、涨跌停/停牌阻断一致；
    - `get_performance_metrics()` 与 runtime risk summary 一致。

- 阶段 2：只抽纯 helper
  - 候选对象：
    - summary builder；
    - 纯诊断 payload builder；
    - 不读写 `self` 状态、只依赖入参的拼装逻辑。
  - 禁止对象：
    - `step()` 主状态推进；
    - `reset()`；
    - 交易执行落仓逻辑；
    - reward 主计算；
    - observation contract 维度决策。

- 阶段 3：整类文件移动（可选，不是默认）
  - 仅当阶段 1-2 完成且 golden 行为稳定后，才考虑：
    - 新建 `rl_training_runtime_seat_env.py`
    - 将 `_SeatPortfolioEnv` 移入新文件
    - 在 `rl_training_runtime.py` 中保留：
      - `from zservices.training.rl_training_runtime_seat_env import _SeatPortfolioEnv as _SeatPortfolioEnv`
  - serving 和测试先不强制改 import；先靠兼容 re-export 过渡。

- 阶段 4：消费者迁移（可选）
  - 当 re-export 稳定跨过至少 2 个有效开发窗口后，再考虑把 serving / 测试逐步改到新路径。
  - 若旧 patch 路径仍广泛存在，可继续保留兼容层，不强行删。

## 5）兼容层设计

### 5.1 兼容 re-export 原则

- 只允许极薄兼容层：
  - re-export；
  - alias；
  - 简单委托。
- 不允许在兼容层加新业务规则、吞异常、做静默 fallback。

### 5.2 为什么必须保留兼容层

- `rl_serving_runtime.py` 当前直接导入 `_SeatPortfolioEnv`。
- `tests/unit/zservices/test_rl_serving_runtime.py` 当前 patch 的就是 `rl_serving_runtime._SeatPortfolioEnv`。
- `tests/zservices/training/test_rl_training_runtime_env.py` 当前直接 import 旧训练 runtime 路径。
- 如果不保留兼容层，第一轮改动就会把“结构治理”放大成“训练 + serving + patch 面一起动”，风险过高。

## 6）验证与验收

### 6.1 最小验收

- 文档验收：
  - 能说清当前结构、目标结构、迁移动线、兼容层和停止条件。
- 代码前置验收：
  - 没有 golden 行为对比前，不进入整类移动。

### 6.2 Golden 行为对比清单

- 同一固定输入下：
  - `observation_space.shape` 一致；
  - `action_space` 类型一致；
  - `action_space.shape / nvec` 一致；
  - `reset(seed, options)` 返回的首帧 observation 一致；
  - `step(action)` 返回的 observation 一致；
  - `reward` 一致；
  - `terminated / truncated` 一致；
  - `info` 关键字段一致。
- 交易语义一致：
  - T+1 可卖规则一致；
  - A 股一手凑整一致；
  - 涨跌停 / 停牌阻断一致；
  - 买卖成交与费用口径一致；
  - `invalid_action_count / turnover_value / trade_count` 一致。
- 风控语义一致：
  - `risk_pressure` 及其派生摘要一致；
  - `cash reserve` / 可用资金摘要一致；
  - `holding_count` band 一致；
  - `risk_manager_runtime_state_status/error` 一致。
- 观测语义一致：
  - 同一 symbol block 的特征顺序一致；
  - `state` 拼装长度一致；
  - 开关项（fundamental / sector / cyq / market_env / stock_behavior）开启后的字段增减一致。
- 诊断语义一致：
  - `get_performance_metrics()` 输出键集合一致；
  - episode summary 字段一致；
  - serving 侧构造 live state 的输入输出一致。

### 6.3 现有测试映射

- 已覆盖的核心语义：
  - reward 口径：
    - `test_seat_portfolio_env_net_fee_reward_subtracts_rate_only_fee`
    - `test_seat_portfolio_env_log_return_reward_is_zero_when_value_unchanged`
    - `test_seat_portfolio_env_turnover_penalty_scales_with_executed_value`
  - 持仓 / 风控 / summary：
    - `test_seat_portfolio_env_applies_light_holding_count_penalty_and_records_summary`
    - `test_seat_portfolio_env_tracks_avg_cost_and_stop_loss_pressure`
    - `test_seat_portfolio_env_summarizes_sellable_and_locked_position_ratios`
    - `test_seat_portfolio_env_summarizes_position_concentration`
    - `test_seat_portfolio_env_summarizes_cash_reserve_surplus_and_gap`
    - `test_seat_portfolio_env_reports_cash_reserve_hint_when_stop_loss_pressure_blocks_exit`
  - 交易约束：
    - `test_seat_portfolio_env_buy_rounds_down_to_a_share_lot_size`
    - `test_seat_portfolio_env_blocks_buy_when_less_than_one_a_share_lot`
    - `test_seat_portfolio_env_reallocates_leftover_cash_after_lot_rounding`
    - `test_seat_portfolio_env_blocks_buy_when_limit_up`
    - `test_seat_portfolio_env_blocks_sell_when_suspended`
    - `test_seat_portfolio_env_only_sells_preexisting_lot_under_t_plus_1`
  - observation / cache / state：
    - `test_seat_portfolio_env_reuses_market_state_cache_within_same_step`
    - `test_seat_portfolio_env_price_date_fast_view_preserves_offsets_and_cache`
    - `test_seat_portfolio_env_symbol_block_keeps_legacy_market_state_boundary`
    - `test_symbol_market_observation_view_matches_legacy_probe_and_missing_columns`
    - `test_seat_portfolio_build_state_uses_seat_native_market_state_full_vector`
    - `test_seat_portfolio_env_build_state_reuses_symbol_runtime_view_within_single_call`
  - action / policy contract：
    - `test_seat_portfolio_env_supports_multi_asset_observation_and_actions`
    - `test_seat_portfolio_env_supports_configurable_target_buckets`
    - `test_seat_portfolio_env_supports_continuous_target_position_actions`
    - `test_build_action_space_identity_surfaces_continuous_edge_breakdown`
  - runtime risk metadata：
    - `test_seat_portfolio_env_runtime_risk_meta_preserves_override_and_error_trace`
    - `test_seat_portfolio_env_continuous_target_ratio_uses_runtime_max_position_size`
    - `test_learning_fields_shadow_intended_target_uses_runtime_risk_metadata`
  - serving 侧兼容：
    - `test_rl_serving_runtime_fail_closed_when_held_symbols_exceed_seat_capacity`
    - `test_rl_serving_runtime_builds_live_target_rows`
    - `test_rl_serving_runtime_records_projection_loss_diagnostics`
    - `test_rl_serving_runtime_explains_budget_block_reason`
    - `test_rl_serving_runtime_does_not_mutate_input_symbol_frames`
    - `test_rl_serving_runtime_sanitizes_portfolio_context_before_live_state`
    - `test_rl_serving_runtime_emits_portfolio_context_guard_summary`
    - `test_build_runtime_env_applies_schema_profile_switches_without_explicit_enable_keys`
    - `test_predict_live_target_position_ratios_uses_runtime_max_position_size`
    - `test_build_runtime_env_observation_uses_seat_native_market_state_full_vector`
    - `test_load_serving_bundle_fail_closed_on_signature_mismatch`
    - `test_load_serving_bundle_fail_closed_on_non_current_formal_observation_schema`

- 仍建议补的缺口：
  - 统一黄金快照测试：
    - 同一输入下同时对比训练 env 和 serving env 的首帧 observation / action_space / reward / info。
  - 兼容层测试：
    - 未来若引入 `rl_training_runtime_seat_env.py`，需要补旧路径 re-export 测试。
  - 整类移动前置测试：
    - `rl_training_runtime.py` 与新宿主模块之间的 import / patch 面一致性测试。
  - 文档化快照：
    - 把“训练语义、serving 语义、测试语义”三者共用的字段清单写成一页对照表，避免未来拆分时重复推断。

### 6.4 统一黄金快照测试设计

- 测试目标：
  - 用同一组最小输入，证明训练 env 和 serving env 对同一席位世界的理解一致。
  - 人话：训练看到的盘面，推理侧拿到的盘面，不要各自算成两套世界。

- 推荐测试分层：
  - 第 1 层：训练 env 快照
    - 用 `tests/zservices/training/test_rl_training_runtime_env.py` 中现有 fixture 构造 `_SeatPortfolioEnv`
    - 取 `reset()` 首帧、`step()` 一步、`info`、`reward`
  - 第 2 层：serving env 快照
    - 用 `tests/unit/zservices/test_rl_serving_runtime.py` 中现有 `_build_runtime_env / build_live_seat_runtime_state / apply_live_state_to_seat_env`
    - 取相同输入下的 live state、env 注入结果、预测前观测
  - 第 3 层：交叉对比
    - 同一 `symbol_to_df / seat_symbol_count / active_symbols / owned_symbol_positions / portfolio_context` 下，比较训练 env 与 serving env 的首帧 observation 结构、action_space、reward 相关 info、风险摘要。

- 建议固定输入：
  - 1 个 symbol 的最小盘面
  - 1 个多 symbol 的席位盘面
  - 1 个带持仓、1 个无持仓
  - 1 个触发 T+1 / 一手凑整 / 涨跌停 / 停牌 的边界样本
  - 1 个触发 stop-loss pressure / cash reserve 的边界样本

- 建议输出快照：
  - observation shape
  - action_space 类型与 shape
  - reward
  - `info` 的关键字段
  - `risk_manager_runtime_state_status/error`
  - `trade_count / invalid_action_count / turnover_value`
  - live state 里的 `active_symbols / positions / avg_costs / purchase_dates`

- 验收方式：
  - 先做只读 snapshot 比较，不引入新训练；
  - 所有关键字段一致或按白名单解释差异；
  - 若出现差异，必须能说明它是“训练/serving 职责差异”还是“意外漂移”。

- 停止条件：
  - 如果无法把训练 env 和 serving env 放到同一输入口径下对比，先别拆类；
  - 如果快照测试需要新增第二套运行时入口，也先停，回到兼容层设计。

### 6.5 最小样例矩阵

| 样例 | 目标语义 | 已有覆盖 | 备注 |
| --- | --- | --- | --- |
| 单 symbol 平盘 | reward / observation 基线 | `test_seat_portfolio_env_log_return_reward_is_zero_when_value_unchanged` | 适合做首帧快照 |
| 单 symbol 交易 | fee / turnover / reward | `test_seat_portfolio_env_net_fee_reward_subtracts_rate_only_fee` | 可对齐训练和 serving 的基础 fee 口径 |
| 单 symbol 买入后再约束 | 一手凑整 / 现金重分配 | `test_seat_portfolio_env_buy_rounds_down_to_a_share_lot_size`、`test_seat_portfolio_env_reallocates_leftover_cash_after_lot_rounding` | 适合验证 action->trade 语义 |
| 单 symbol 边界阻断 | limit_up / suspended / T+1 | `test_seat_portfolio_env_blocks_buy_when_limit_up`、`test_seat_portfolio_env_blocks_sell_when_suspended`、`test_seat_portfolio_env_only_sells_preexisting_lot_under_t_plus_1` | 这组是正式交易约束核心 |
| 多 symbol 席位盘面 | observation shape / action space | `test_seat_portfolio_env_supports_multi_asset_observation_and_actions`、`test_seat_portfolio_env_supports_continuous_target_position_actions` | 用来锁定训练/serving 同一席位定义 |
| 持仓 + stop-loss 压力 | 风控摘要 / risk pressure | `test_seat_portfolio_env_tracks_avg_cost_and_stop_loss_pressure`、`test_seat_portfolio_env_rewards_de_risking_under_stop_loss_pressure` | 用来对照 serving 注入后的风险状态 |
| cash reserve 压力 | reserve hint / episode metrics | `test_seat_portfolio_env_summarizes_cash_reserve_surplus_and_gap`、`test_seat_portfolio_env_reports_cash_reserve_hint_when_stop_loss_pressure_blocks_exit` | 适合验证资金约束口径 |
| runtime risk meta | 运行时风险参数透传 | `test_seat_portfolio_env_runtime_risk_meta_preserves_override_and_error_trace`、`test_seat_portfolio_env_continuous_target_ratio_uses_runtime_max_position_size` | 适合验证 serving 注入一致性 |
| serving live state 投影 | active symbols / positions / purchase_dates | `test_rl_serving_runtime_builds_live_target_rows`、`test_rl_serving_runtime_sanitizes_portfolio_context_before_live_state` | 适合交叉对比训练/推理态 |

### 6.6 推荐执行顺序

1. 先跑单 symbol 平盘样例
   - 先确认 `reset()` 首帧和 `info` 基线不变。
2. 再跑单 symbol 交易样例
   - 先确认 fee、reward、turnover、trade_count。
3. 再跑交易约束边界样例
   - 先确认 T+1、一手、涨跌停、停牌。
4. 再跑多 symbol 席位样例
   - 先确认 observation shape、action space、slot 语义。
5. 最后跑 serving live state 投影样例
   - 先确认训练 env 和 serving env 对同一输入的首帧语义一致。

### 6.7 失败解释规则

- 如果单 symbol 平盘都不一致：
  - 先停，不拆类，先查 reward / observation 基线。
- 如果交易约束样例不一致：
  - 先停，不拆类，先查 T+1 / 一手 / 限价 / 停牌语义。
- 如果 serving live state 不一致但训练 env 一致：
  - 优先查 `build_live_seat_runtime_state` 和 `apply_live_state_to_seat_env`，不是先改训练 env。
- 如果只有 import / patch 路径不一致但行为一致：
  - 这是兼容层问题，不是业务语义问题，先补 re-export 和测试路径。

### 6.8 共享字段清单

- 训练 env / serving env / 快照测试都应共同关注：
  - `active_symbols`
  - `positions`
  - `avg_costs`
  - `purchase_dates`
  - `balance_cash`
  - `risk_manager_runtime_state_status`
  - `risk_manager_runtime_state_error`
  - `action_space_family`
  - `seat_symbol_count`
  - `slot_target_position_ratios`
  - `slot_target_position_ratio_raws`
  - `slot_target_bucket_ids`
  - `turnover_value`
  - `invalid_action_count`
  - `trade_count`
  - `episode_metrics`

- 只属于训练 env、不能拿去要求 serving 完全一致的字段：
  - `reward`
  - `terminated`
  - `truncated`
  - `performance_history`
  - step 内部即时 buy/sell 执行诊断

- 只属于 serving、不能反向要求训练 env 原样具备的字段：
  - `projection`
  - `portfolio_context_guard_summary`
  - formal bundle signature / current formal schema fail-closed 诊断

- 人话：
  - 共有字段拿来做“同一世界是否一致”的对照；
  - 训练专有字段看训练是否稳定；
  - serving 专有字段看正式推理边界是否稳定。

### 6.2 未来代码阶段的 Docker 验证口径

- 环境行为：
  - `docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' tests/zservices/training/test_rl_training_runtime_env.py"`
- serving 兼容：
  - `docker compose exec -T app sh -lc "cd /app && pytest -q -o addopts='' tests/unit/zservices/test_rl_serving_runtime.py"`
- 若未来真的进入代码迁移，再补：
  - `docker compose exec -T app sh -lc "cd /app && ruff check zservices/training/rl_training_runtime.py zservices/training/rl_training_runtime_seat_env.py tests/zservices/training/test_rl_training_runtime_env.py tests/unit/zservices/test_rl_serving_runtime.py"`

## 7）流程复杂度自检

- 当前流程最重处：
  - `_SeatPortfolioEnv.step()` 状态推进与交易执行耦合重；
  - serving / 测试直接依赖旧路径；
  - 行为正确性比“行数变少”更重要。

- 新流程增加了什么：
  - 只增加一份设计稿；
  - 未来若进入代码阶段，只增加 golden 行为对比与兼容 re-export；
  - 不新增第二套训练入口、不新增新门禁、不新增新 runtime latest/history/manifest。

- 新流程防止什么真实风险：
  - 防止为了缩短文件行数，误改 observation / reward / action / T+1 / 涨跌停阻断语义；
  - 防止训练和 serving 各自走不同 Env 实现。

- 是否能用现有机制替代：
  - 当前阶段可以；所以本轮只做文档，不做代码拆分。

- 什么时候删除或降级这份流程：
  - 如果未来决定完全不拆 `_SeatPortfolioEnv`，且治理目标转为“仅做文件内 helper 清理”，则本文档可降级为历史记录；
  - 如果未来完成整类移动且所有消费者都迁稳，可把本文档压缩进 RL 训练治理母文档。

## 8）停止条件

- 如果说不清哪个 helper 只是纯函数、哪个 helper 会推进 `self` 状态，停止拆分。
- 如果不能证明 reward、observation、action、交易执行、risk pressure、cash reserve、T+1 可卖行为一致，停止整类移动。
- 如果只能证明 import 成功，不能证明行为一致，停止宣称“已安全拆分”。
- 如果拆分方案需要新增第二套 Env 抽象层、第二套训练入口或第二套 serving 路径，停止，回退到最小方案。

## 9）下一步建议

- 推荐方案（最省心）：
  - 先保持 `_SeatPortfolioEnv` 不搬家；
  - 下一批只做 golden 行为护栏设计与最小测试补齐；
  - 真正确认稳定后，再考虑阶段 2 的纯 helper 外提。

- 备选方案（更强但更复杂）：
  - 直接进入阶段 2，尝试外提纯 helper；
  - 代价是需要更细的 helper 分类和更多 Docker 验证，推进速度会慢于当前文档方案。

## 10）阶段 2 当前进展

- 已完成两批低风险外提：
  - 执行摘要类：
    - sell / buy / bucket / risk_response / cash_reserve 的 empty summary 与 payload builder
  - 状态摘要类：
    - `live_risk_pressure`
    - `holding_style`

- 当前正式落点：
  - 新 support 模块：`zservices/training/rl_training_runtime_seat_env_support.py`
  - `_SeatPortfolioEnv` 主体仍留在 `rl_training_runtime.py`
  - 统一快照测试已覆盖：
    - 空仓 world
    - 带持仓 world

- 当前判断：
  - Env 侧最安全、最值得拆的纯摘要层，已经基本收口。
  - 阶段 1 golden 行为护栏已补强到 `step()` 最小 no-op 对照，覆盖训练 env 与 serving env 的 observation、reward、terminated/truncated、turnover、invalid action、trade count、fee 与 trades 关键字段一致性。

## 11）剩余候选分级

- A 类：继续可做，但收益开始变小
  - 少量纯 payload / 纯只读拼装 helper
  - 特征：
    - 不推进 `self` 状态
    - 不改 `step()` 输入输出
    - 不改 reward / observation / action
  - 当前判断：
    - 剩余数量已经不多，继续推进的边际收益明显下降

- B 类：中风险，若要推进必须单开专项
  - `post-eval / gate / compare` 相关：
    - `_build_quality_gate_payload`
    - `_build_sector_evidence_gate_payload`
    - `_build_post_eval_gate_and_compare_payloads`
    - `_build_promotion_compare_window_payload`
    - `_build_reward_decomposition_report_payload`
    - `_build_reward_knob_influence_audit_payload`
    - `_build_post_eval_reward_diagnostic_payloads`
  - 风险原因：
    - 已经贴近正式晋级、compare 分数、训练后解释口径
    - 虽然很多函数也是“拼 payload”，但它们影响的是“怎么判断模型是否合格”
  - 当前判断：
    - 不建议继续按 `readonly_or_zero_behavior` 的同样节奏推进

- C 类：当前禁止继续轻拆
  - `step()`
  - `_build_state`
  - `_collect_state_symbol_views`
  - `_build_risk_pressure_summary`
  - 任意会推进：
    - `_positions`
    - `_balance`
    - `_purchase_dates`
    - `_episode_*_diagnostics`
  - 风险原因：
    - 已经是 Env 真正的业务运转核心
    - 一旦拆坏，后果不是“文档难看”，而是训练语义、真钱约束或 serving 一致性漂移

## 12）当前推荐读法

- Env 这条低风险治理线先在当前阶段收口；
- 若未来要继续，只能在 B 类里按单对象重新做影响面审计，不再默认继续轻量治理；
- 若只是为了把 `rl_training_runtime.py` 再缩短几百行，不值得再继续推进。 
