# 文件路径：fix-rl-7.md
# 文件名：fix-rl-7.md
# 文件职责：记录“RL 训练加速与工程优化”对 `112233.md` / `11223344.md` 建议的正式评估结论、项目现状、可借鉴项、不可直接纳入项、实施阶段与测试边界，避免后续围绕 RL 加速再次脑裂推进。

创建日期：2026-03-30
状态：🟨 Phase 1 已完成；Phase 2 暂不启动，待你确认是否继续

约束（最高优先级：`DESIGN.md`）：
- 本文档只讨论 RL 训练“工程加速与低风险优化”，不顺带改 reward 主逻辑、observation 正式版本、冠军晋升口径。
- 本文档必须坚持“扩展，不推翻重做”：
  - 正式训练主链仍是 `tools/run_rl_training_from_schedule.py`
  - 高预算入口仍是 `tools/run_rl_high_budget_training.py`
  - 正式长跑执行环境仍优先 `scheduler_iofast`
- 任何加速动作都必须满足：
  - 先证明**不改变训练业务语义**
  - 先证明**不会增加训练中断风险**
  - 先证明**不会让耗时对比口径失真**
- 禁止把“研究建议文档”直接当成 SSOT（唯一真源，人话：项目真正认账的正式口径）；`112233.md` / `11223344.md` 只能作为外部建议输入，必须结合当前代码与文档再判断。

---

## 0）结论小结（先给可决策版本）

- 我们想做什么（目标）
  - 把 `112233.md` 和 `11223344.md` 里关于 RL 加速/优化的建议，逐条对照项目现状，判断哪些真的能帮助项目赚钱能力进化，哪些只是通用建议但不适合当前主链。

- 为什么要做（贴近炒股赚钱）
  - RL 训练慢本身不是最致命的问题；最致命的是为了“看起来更快”去改主链，结果训练语义变了、夜跑中断了、冠军对比口径乱了，最后反而更难稳定迭代出赚钱模型。

- 做完如何判断有没有用（验收）
  - 至少要回答 4 件事：
    - 哪些建议已经被项目吸收，不需要重复开发
    - 哪些建议值得做，但必须隔离验证
    - 哪些建议当前不该做，避免误伤主链
    - 后续若实施，应该看哪些耗时、稳定性、训练质量指标来判断是否真的有价值

---

## 1）本轮评估结论（直接给结论）

### 1.1 推荐结论

- 推荐采纳方式
  - **推荐方案（最省心）**：先做“文档收口 + 基线测速 + 小范围低风险优化”，暂不把 `SubprocVecEnv` 直接并入正式主链。
  - **备选方案（更强但更复杂）**：做“隔离向量化 probe”，验证 `parallel_envs>1` 是否真的缩短总时长、且不影响冠军比较语义，再决定是否入主链。

### 1.2 逐条结论

- `112233.md` 的“CPU 比 GPU 更适合当前日频 RL”
  - **结论：可借鉴，且已基本符合项目现状**
  - 原因：
    - 项目已有正式文档：`docs/howto/rl_core_training_acceleration_norms.md`
    - 当前正式口径已明确：GPU 未证明提速前，不进入正式默认主线

- `112233.md` 的“默认奖励应从 legacy_sharpe_like 切换为 log_return”
  - **结论：该建议已被项目吸收，不属于待做项**
  - 当前事实：
    - `strategies/ai_traders/trader_stable.py`
    - `zservices/training/rl_training_runtime.py`
    - 已统一到正式默认 `log_return`

- `112233.md` / `11223344.md` 的“观测构建需要预计算”
  - **结论：建议有部分价值，但“当前完全没做预计算”的判断不准确**
  - 当前事实：
    - `strategies/ai_traders/trader_stable.py`
    - 已存在 `_build_feature_buffer()` / `_prepare_window_feature_buffers()`
    - `technical / sector / cyq / stock_behavior` 已做缓冲
  - 真正剩余空间：
    - `_get_state()` 里仍有 `window_data = self.data.iloc[start:end]`
    - `market_env / market_env_probe / portfolio` 仍存在小范围逐步读取开销
  - 当前优先级修订：
    - 经过 `444.md` 再核验后，`market_env / market_env_probe` 的切片减负应从“Phase 1 候选”提升为“Phase 1 首选”

- `11223344.md` 的“SubprocVecEnv 改动很小，约 75 行，可直接 4-8x 提速”
  - **结论：不支持把这句话当作当前项目可直接实施的结论**
  - 原因：
    - 它调研到的是 `zcore/evaluation/rl_environment_factory.py`
    - 但正式 RL 主链实际走的是 `zservices/training/rl_training_runtime.py::_build_training_env()`
    - `parallel_envs` 配置虽存在于 `config/unified_config_v2.py`，但当前未接入正式主链
    - 项目外层本就支持 `max_parallel_traders=2`；若再叠加 env 并发，CPU 争抢和耗时口径都要重算

- `11223344.md` 的“奖励函数增量化能提速 10-15%”
  - **结论：当前正式主链不成立**
  - 原因：
    - 当前正式默认奖励已是 `log_return`
    - `legacy_sharpe_like` 仅作为显式历史对照/兼容路径
    - 所以“把 legacy 改增量”不是主链加速重点

- `11223344.md` 的“pandas → numpy”
  - **结论：当前不建议**
  - 原因：
    - 改动面大
    - 容易连带破坏特征列口径、日志、调试可读性
    - 不符合当前“低风险、低复杂度、先跑通最小闭环”的阶段目标

---

## 2）反脑裂调研结果（必须写清现状）

### 2.1 使用的检索关键词

- `parallel_envs`
- `DummyVecEnv`
- `SubprocVecEnv`
- `_build_training_env`
- `_get_state`
- `log_return`
- `legacy_sharpe_like`
- `scheduler_iofast`
- `stage1_learn`
- `stage2_learn`

### 2.2 关键命中摘要

- `zservices/training/rl_training_runtime.py::_build_training_env()`
  - 正式 RL 训练环境由这里创建，不走 `zcore/evaluation/rl_environment_factory.py`

- `config/unified_config_v2.py`
  - `parallel_envs` 字段存在，但当前仅停留在统一配置层，未接入正式 RL 主链

- `strategies/ai_traders/trader_stable.py`
  - 正式默认奖励已是 `log_return`
  - `_get_state()` 已复用 `_window_feature_buffers`
  - 说明“奖励未切换 / 观测完全未预计算”的外部判断已部分过时

- `docs/howto/rl_core_training_acceleration_norms.md`
  - 当前正式加速口径已经收口为：
    - 跑前预热
    - `scheduler_iofast`
    - 报告/交接后置
    - GPU 不默认

- `tools/run_rl_training_from_schedule.py` / `tools/run_rl_high_budget_training.py`
  - 当前正式主链的“并发”主要体现在 trader 级并发，而不是 env 级并发

### 2.3 本轮判断：是复用、替换还是扩展

- 当前结论
  - **是扩展，不是替换**
- 人话
  - 不是把现有 RL 训练推翻重写
  - 而是在现有正式主链上，评估哪些小步优化值得纳入，哪些只适合先做隔离实验

---

## 3）对 `112233.md` / `11223344.md` 的逐项评估

### 3.1 建议 A：CPU 优先、GPU 不默认

- 是否准确
  - **基本准确**

- 是否符合项目现状
  - **符合**

- 是否值得做
  - **已做，不新增工作项**

- 收益
  - 避免把 GPU 当成“买了就一定更快”的错觉
  - 保持耗时口径稳定，方便比较夜跑结果

- 风险
  - 无新增风险

- 工作量
  - `0`

---

### 3.2 建议 B：奖励从 `legacy_sharpe_like` 切到 `log_return`

- 是否准确
  - **对历史现状曾经准确，但对当前代码已过时**

- 是否符合项目现状
  - **当前正式主链已符合**

- 是否值得做
  - **不再作为 fix-rl-7 工作项**

- 收益
  - 已经拿到：避免 `HOLD collapse`（长期什么都不做，人话：模型为了少犯错而学成“躺平”）

- 风险
  - 当前无需重复改动，避免把已经收口的口径又改乱

- 工作量
  - `0`

- 复核补充
  - `444.md` 提到“代码里可能仍有两处不同默认值残留”，本轮已再次复核：
    - `strategies/ai_traders/trader_stable.py::_normalize_reward_mode()` 的空值回退是 `RL_REWARD_MODE_FORMAL`
    - `TradingEnv.__init__(..., reward_mode=RL_REWARD_MODE_FORMAL)`
  - 结论：
    - **当前正式默认值并不存在新的 legacy 残留**
    - 这条提醒可视为一次有效复核，但当前无需为此调整方案

---

### 3.3 建议 C：观测预计算 / `_get_state()` 继续减负

- 是否准确
  - **部分准确**

- 当前真实情况
  - 已完成：
    - 技术特征缓冲
    - 部分窗口标准化缓冲
  - 尚未完全完成：
    - `_get_state()` 仍要切 `window_data`
    - `market_env / market_env_probe / portfolio` 仍有逐步读取

- 是否值得做
  - **值得做，但应先做小步微优化，不做大重写**

- 推荐动作
  - 优先评估：
    - 直接缓存当前步所需的 `close` 数组
    - 直接缓存 `market_env_features / market_env_probe_features` raw 数组
    - 减少每步 `iloc[start:end]` 的 DataFrame 切片次数

- 预估收益
  - **低到中**
  - 更现实的期望：
    - `5%~15%`
  - 不支持直接认领 `20%~30%`

- 预估工作量
  - **中**
  - 约 `0.5~1.5` 天

- 风险
  - 中低
  - 主要风险不是逻辑错误，而是：
    - 不小心引入未来数据穿越（人话：让模型偷看未来）
    - 改坏 state 维度 / 顺序，导致冠军兼容性出问题

- 是否可直接实施
  - **可作为 Phase 1 候选，但应先补测速基线**

---

### 3.4 建议 D：`SubprocVecEnv` / 多环境向量化

- 是否准确
  - **方向有价值，但对项目落地难度明显低估**

- 当前真实阻碍
  - 正式主链不走 `rl_environment_factory.py`
  - `parallel_envs` 未接正式训练入口
  - 训练预算 `total_timesteps` 在多 env 下会改变“每个 env 实际看到多少 step”的语义
  - 当前外层已有 `2 trader` 并发；内外层并发叠加会改变 CPU 争用和耗时比较口径
  - `SubprocVecEnv` 还要额外验证：
    - pickle 序列化
    - seed 可复现
    - stage2 `model.set_env(env2)` 切换语义
    - 训练进度 / timing / compare 报告是否仍可对比

- 是否值得做
  - **值得做隔离验证**
  - **不值得直接入正式主链**

- 推荐实施方式
  - 先做“隔离 probe”
  - 默认先从 `DummyVecEnv(parallel_envs>1)` 或主进程轻量 vec 语义验证
  - `SubprocVecEnv` 作为第二步，不是第一步

- 预估收益
  - **潜在中到高**
  - 但当前不接受 `4x~8x` 作为承诺值
  - 更可信的工程预期：
    - 先把“是否有 15%~50%”提速证据跑出来

- 预估工作量
  - **中到高**
  - 约 `2~4` 天

- 风险
  - **中到高**
  - 核心风险：
    - 训练语义漂移
    - CPU 过度并发反而变慢
    - pickle / 资源抢占 / 进度回写干扰稳定性

- 是否可直接实施
  - **当前不建议**

---

### 3.5 建议 E：PPO 超参数联动优化

- 是否准确
  - **原则上准确**

- 是否符合项目现状
  - **可借鉴，但不能脱离是否做 env 向量化而单独下结论**

- 为什么不能现在直接改
  - `n_steps / batch_size / n_epochs` 的最佳值和：
    - `parallel_envs`
    - observation 口径
    - trader 风格
    - 训练预算
    强相关

- 是否值得做
  - **值得作为向量化 probe 的联动子项**

- 预估收益
  - 中

- 预估工作量
  - 中
  - 约 `1~2` 天（不含长跑验证）

- 风险
  - 中
  - 容易把“采样方式变化”与“超参数变化”混在一起，最后看不懂到底谁有用

- 是否可直接实施
  - **不建议脱离 Phase 2 单独实施**

---

### 3.6 建议 F：`pandas -> numpy`

- 是否准确
  - **工程上可能有帮助，但不适合当前阶段**

- 是否值得做
  - **当前不建议**

- 原因
  - 对正式主链侵入太大
  - 回归范围过大
  - 和当前“低风险、快速验证最小闭环”的目标不匹配

---

## 4）当前业务结论（军师结论）

### 4.1 是否支持把这些建议纳入项目

- 支持点
  - 支持把“CPU 优先 / GPU 不默认”继续作为正式口径
  - 支持把“观测微优化”纳入后续低风险优化项
  - 支持把“env 向量化”纳入隔离 probe 方案，但不支持直接入主链

- 反对点
  - 反对把 `11223344.md` 的 `4-8x`、`75 行改完` 当成当前项目的可靠预估
  - 反对把 `SubprocVecEnv` 直接写进正式 RL 主链
  - 反对为了追求更快，重新改 reward / pandas 全量重构

### 4.2 风险清单

- 短期风险
  - 如果直接改主链并发方式，最直接后果是训练口径不可比，夜跑结果会失去参考价值
  - 如果边训练边增加新的进度/测速写盘，可能重复踩到历史上的 I/O 拥挤问题

- 长期风险
  - 如果把“加速”误当成“收益提升”，会长期在错误方向上消耗算力
  - 如果向量化环境和主链 reward / observation / compare 一起混改，后面将很难知道到底哪一项真正帮助赚钱

### 4.3 可落地替代方案

- 替代方案 A（推荐）
  - 先做“测速基线 + 观测微优化 + 文档收口”

- 替代方案 B（更强但更复杂）
  - 隔离做 `parallel_envs_probe`
  - 用现有正式入口 + 独立 schedule / registry_write_enabled=false 验证
  - 通过后再考虑入主链

---

## 5）阶段计划（工作项含状态）

### Phase 1：收口当前低风险可做项

- [x] 工作项 1：固化 RL 加速评估文档（本文件）
- [x] 工作项 2：建立最小测速基线口径
  - 统一看：
    - `manifest.metadata.runtime_timing.segments`
    - `stage1_learn`
    - `stage2_learn`
    - `duration_sec`
- [x] 工作项 3：优先实施 `market_env / market_env_probe / portfolio` 相关的 `_get_state()` 剩余切片减负
  - 约束：
    - 只减少 DataFrame 切片/逐步取值
    - 不改 state 字段顺序
    - 不改 reward / observation 正式语义
- [x] 工作项 4：确定是否需要补一条只读测速 howto，避免新窗口不会看 timing

### Phase 1 验收事实（北京时间 `2026-03-30`）

- 已完成代码收口
  - `strategies/ai_traders/trader_stable.py`
    - `_get_state()` 去掉每步 `window_data = self.data.iloc[start:end]`
    - `market_env / market_env_probe` 改走预缓存 raw numpy 数组
    - `portfolio` 改走预缓存 `close` 数组
    - `step()` 的 `current_price / current_date` 改走预缓存数组

- 已完成文档收口
  - `docs/howto/rl_core_training_acceleration_norms.md`
    - 新增 Phase 1 测速基线读法
    - 新增当前首选优化项说明

- 已完成测试补强
  - `tests/unit/strategies/test_trading_env_anti_peek_get_state.py`
    - 新增 `market_env_probe` 语义防回归测试

- Docker 回归结果
  - `tests/unit/strategies/test_trading_env_anti_peek_get_state.py`
  - `tests/unit/strategies/test_trading_env_reward_mode_log_return.py`
  - `tests/unit/strategies/test_trading_env_trade_info.py`
  - `tests/strategies/ai_traders/test_trading_env_buy_action.py`
  - 结果：`14 passed`
  - `tests/zservices/training/test_rl_training_runtime.py -k 'normalize_reward_mode_defaults_to_formal_and_rejects_unknown or rl_training_runtime_writes_manifest_and_history or multi_symbol_trading_env_reuses_cached_symbol_envs'`
  - 结果：`3 passed`

- micro-benchmark 结果（只代表 `_get_state()` 热点片段，不代表整轮训练总耗时）
  - 测试口径：
    - `market_env + market_env_probe` 同时开启
    - `5000` 次调用 × `5` 轮
  - 中位耗时：
    - 旧实现重建：`2.425535s`
    - 新实现：`0.142534s`
  - 热点片段加速：
    - `94.12%`
  - 业务解释：
    - 这说明“状态构建热点”已显著变快
    - 但整轮 RL 训练总时长还会受到 `stage1/stage2 learn`、评估、写盘等影响，因此不能把 `94.12%` 直接当成整轮训练总提速

### Phase 2：隔离验证 env 向量化（不入主链）

- [ ] 工作项 5：设计 `parallel_envs_probe` 契约
  - 要求：
    - 默认值仍为 `1`
    - 不改现有正式 schedule 默认行为
    - 仅在 probe schedule 中显式启用
- [ ] 工作项 6：验证 env 并发对 `total_timesteps` 业务语义的影响
- [ ] 工作项 7：验证 `DummyVecEnv(parallel_envs>1)` 是否在当前主链真实生效
- [ ] 工作项 8：验证是否需要 `n_steps / batch_size` 联动修订
- [ ] 工作项 9：验证 CPU 占用是否与外层 `max_parallel_traders=2` 冲突

### Phase 3：决定是否入正式主链

- [ ] 工作项 10：若 probe 仅提升耗时、且不恶化 compare/promotion 口径，再讨论入主链
- [ ] 工作项 11：若收益不稳定或语义变动过大，则保留为研究能力，不入正式默认
- [ ] 工作项 12：若入主链，同步修订 README / docs / 测试，删除临时 probe 入口

---

## 6）契约优先（Contract First）

### 6.1 若后续实施 `parallel_envs_probe`，必须先定义的契约

- 契约字段候选
  - `parallel_envs`
  - `vector_env_backend`
  - `vector_env_probe_enabled`

- 契约要求
  - 默认值必须保持当前正式行为不变（`parallel_envs=1`）
  - 任何 `parallel_envs>1` 的运行都必须在 manifest / runtime report 留痕
  - compare / promotion 侧必须能识别“这是 probe 结果，不是正式默认训练结果”

### 6.2 不允许含糊的地方

- 不允许“把 env 并发和 trader 并发混成一个概念”
- 不允许“只看总耗时，不看训练质量”
- 不允许“probe 结果直接顶正式冠军”

---

## 7）测试与验证要求（后续实施必须遵守）

### 7.1 单元测试

- 必测项
  - `parallel_envs=1` 时，行为与当前主链完全一致
  - 若后续接入 vec env：
    - manifest 留痕正确
    - stage1/stage2 切换不报错
    - registry_write_enabled=false 时不污染冠军账本

### 7.2 关键路径测试

- Docker 正式命令口径
  - 必须在容器里验证，不接受宿主机直跑当正式结论

- 至少验证
  - smoke / formal 各 1 轮
  - `runtime_timing` 是否产出
  - `promotion_evidence` / compare 是否仍可解释

### 7.3 测试脚本修订/删除纪律

- 当前结论
  - **本轮仅评估与立项，不新增、不删除测试脚本**

- 后续要求
  - 若将来新增 `parallel_envs_probe` 测试：
    - 必须明确标注为 probe，不得伪装正式默认
  - 若出现一次性测速脚本：
    - 任务结束后要么收口进正式入口，要么删除，避免像历史临时脚本那样干扰项目判断

---

## 8）是否需要纳入自动周期性工作

- 当前结论
  - **不需要**

- 原因
  - 加速优化是工程治理问题，不是日常生产任务
  - 自动周期性加入“预训练 / benchmark / 向量化 compare”，只会消耗固定算力，还可能把临时研究逻辑混进正式工作流

- 当前建议
  - 继续保持：
    - 正式周期训练走现有主链
    - 加速验证属于人工触发/专项研究

- 未来唯一可能的例外
  - 如果后续已证明某条“只读测速回归”非常稳定，且不会影响训练主链，可以考虑纳入低频手工验收清单，而不是自动调度任务

---

## 9）本文件对 `112233.md` / `11223344.md` 的最终态度

- 结论
  - **可借鉴，但不能照抄照做**

- 可以直接吸收的
  - CPU 优先
  - 不迷信 GPU
  - 先盯环境/采样与 I/O 瓶颈

- 可以作为下一阶段研究输入的
  - env 向量化
  - `n_steps / batch_size / n_epochs` 联动
  - 观测剩余切片优化

- 明确不按其原话执行的
  - “现在主链几乎已经 ready，只要几十行就能拿 4-8x”
  - “观测预计算当前基本没做”
  - “奖励函数优化仍是当前主链最关键加速点”
