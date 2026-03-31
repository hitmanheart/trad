<!--
文件路径：fix-lgbm-1.MD
文件名：fix-lgbm-1.MD
文件职责：固化 `stock_selection_lgbm_ranker` 成为正式选股主链候选的实施方案，统一业务目标、现状事实、标签设计、评审口径、阶段任务与验收方式，避免后续脑裂开发。
-->

# fix-lgbm-1

## 1）结论小结

- 我们想做什么（目标）
  - 让 `stock_selection_lgbm_ranker` 从“理论上更适合选股”的候选，变成“能持续训练、能稳定评审、能逐步替代现役主链”的正式选股主链候选。
  - 第一阶段不追求花哨升级，先把“训练环境通车、标签更贴近赚钱、评审口径更公平”三件事做扎实。

- 为什么要做（贴近炒股赚钱）
  - 当前现役主链 `stock_selection_supervised` 只是 `Ridge + 4 个基础特征`，能做 baseline（人话：保底参考），但很难长期承担“选出更会赚钱股票”的主链任务。
  - `LGBMRanker` 更贴近真实业务：同一天候选股票里，谁更值得排前面；这比单纯做一个“未来涨跌回归”更像真实选股。
  - 当前项目证据仍不支持立刻切主链；虽然 `2026-03-25 10:30:55` 的正式训练已经成功跑通，但最新 6 个月周对照仍然是 `0 胜 4 负`。如果不把“训练正确性”和“赚钱能力”分开，就会继续把问题看错。

- 做完如何判断有没有用（可执行验收）
  - `scheduler_iofast` / 正式训练容器里，`lightgbm` 可用，周更训练事实不再出现 `lightgbm_unavailable`。
  - 周对照不再把“旧 LGBM + 新 SL + 坏环境”误判成路线失败，并且报告里能直接看到 `label_version_by_trader`、`feature_set_version`、`compare_scope_by_trader`、`compare_fairness_gate`。
  - `stable / trend / opportunistic / explorer` 的排序前列股票开始体现风格差异，而不是 4 个 trader 又学成同一套排序。
  - 报告里还能同时看到 `avg_forward_return / hit_rate / q10 / q90 / deep backtest`，避免再次被“命中率变好但赚钱变差”误导。

## 2）Step 1：需求理解

- 业务目标
  - 把 LGBM 做成真正能服务“股市赚钱”的选股主链，而不是只做一个学术上更高级、但对实际收益没有稳定帮助的模型。

- 影响模块
  - 训练入口：`zservices/training/lgbm_training_runtime.py`
  - LGBM 数据集构建：`zservices/training/stock_selection_lgbm_ranker_ssot_dataset_service.py`
  - 生产选股入口：`strategies/stock_selector_moe.py`
  - 周对照事实服务：`zservices/trading/stock_selection_moe_weekly_compare_service.py`
  - 运行时注册表：`runtime_data/stock_selector_registry__global.json`

- 输入输出
  - 输入：本地 SSOT 行情/基本面/行业/融资融券/财务 PIT 数据、训练历史、周对照事实、trader 风格契约。
  - 输出：更贴近交易目标的 LGBM 标签体系、清晰的评审门禁、稳定的主链化迁移动线。

- 与系统长期演化的关系
  - 本次是“扩展现有 LGBM 主线”，不是“另起一套新的选股框架”。
  - 原则：尽量复用现有训练核心，只补环境、标签、报告、晋升治理这层外壳与契约。

## 3）Step 2：方案对比

- 推荐方案（最省心）
  - 继续坚持“LGBM 成为未来正式主链”的方向。
  - 但实施顺序改为：
    - 先修通训练环境；
    - 再补最实用标签；
    - 再升级对照口径；
    - 最后才讨论自动晋升或正式切主链。
  - RL 训练入口也同步收敛：
    - 只保留 `周期性正式训练`
    - 只保留 `人工激活高预算训练`
    - 不再把 `semantic_rebase` 旁路训练当作正式主业务路径

- 备选方案（更强但更复杂）
  - 直接大幅扩充特征、重写多目标训练、同时改 UI/注册表/自动晋升。

- 为什么当前不推荐备选方案
  - 现在最关键的问题不是“模型还不够复杂”，而是“最新周期里 LGBM 甚至没稳定训练成功 + 标签还不够贴合 trader 风格”。
  - 如果现在一口气做大改，后续一旦效果不好，就很难分清是环境问题、标签问题、还是特征问题。

## 4）Step 4：反脑裂调研摘要

- 使用的检索关键词
  - `stock_selection_lgbm_ranker`
  - `stock_selection_supervised`
  - `stock_selection_features_v4`
  - `risk_adjusted_label`
  - `industry_neutral_label`
  - `stock_selection_moe_weekly_compare_last`
  - `lgbm_underperforms_sl_on_multi_trader_vote`
  - `stock_selector_registry`
  - `MoESelector`
  - `role_contracts_and_style_divergence`

- 关键命中摘要
  - `config/config.json` 里 `stock_selector.lgbm_ranker_enabled=false`。
  - `runtime_data/stock_selector_registry__global.json` 当前仍是 `baseline`，没有主链晋升痕迹。
  - `stock_selection_supervised` 当前是 `StandardScaler + Ridge`，只用 `avg_amount_60d / avg_volume_60d / volatility_20d / return_20d`。
  - `stock_selection_lgbm_ranker` 当前默认训练窗口按 trader 区分：`stable=12 / trend=10 / opportunistic=5 / explorer=5`。
  - `LGBM` 当前默认标签仍是“open-to-open 收益”的扩展版：`risk_adjusted_label + industry_neutral_label`，还不是本文件推荐的新标签体系。
  - `stock_selection_features_v4` 当前默认特征列包含：量价、基本面日快照、行业、融资融券、财务 PIT。
  - 推理侧已支持 best-effort 板块特征 attach，但当前最新训练 manifest 的 `feature_cols` 还没有 `sector_*`，不能误写成“板块已进主训练”。
  - `runtime_data/stock_selection_moe_weekly_compare_last.json` 当前给出 `propose_deprecate`，原因是 `lgbm_underperforms_sl_on_multi_trader_vote`。
  - `runtime_data/moe_training_history.json` 最新成功条目（`moe_train_20260325_103055`）里，`lgbm_ranker_ssot.success=true`，4 个 trader 都已产模。
  - `runtime_data/stock_selection_moe_weekly_compare_last.json` 当前仍是 `propose_deprecate`，原因是 `lgbm_underperforms_sl_on_multi_trader_vote`。
  - `stock_basic` 本地快照实际存在，但此前 `<= as_of_date` 的死规则把 `2026-03-21` 归档文件排除在 `2026-03-20` 训练之外，导致行业特征被误判成“全缺失”。
  - `PIT` 只读问题的根因不是权限偶发，而是 `scheduler_iofast` 整个 `/app/trad_data/unified` 本来就挂成只读快照；因此长期正确方案应是把派生缓存移到可写区，而不是强行把只读快照改成可写。

- 当前判断
  - 本轮属于“扩展 + 修正现有 LGBM 主线”，不是替换，也不是重写。

## 5）当前现状（防脑裂事实）

- 当前正式选股主链
  - 生产默认仍偏向 `stock_selection_supervised`，不是 `LGBM`。
  - 证据：
    - `config/config.json::stock_selector.lgbm_ranker_enabled=false`
    - `runtime_data/stock_selector_registry__global.json::current.version_id=baseline`

- 当前 `stock_selection_supervised` 事实
  - 技术：`StandardScaler + Ridge`
  - 当前特征：`avg_amount_60d / avg_volume_60d / volatility_20d / return_20d`
  - 周期更新：`config/training_schedule.json::MoESelector.frequency=weekly`
  - 当前定位：现役 baseline（人话：能顶班，但不是长期主力）

- 当前 `stock_selection_lgbm_ranker` 事实
  - 技术：`LightGBM LGBMRanker`
  - 当前默认训练特征版本：`stock_selection_features_v4`
  - 当前默认已接入的本地数据：
    - OHLCV / 成交量 / 成交额
    - 基本面日快照
    - 行业映射
    - 融资融券
    - 财务 PIT
  - 当前默认还未进入主训练列的数据：
    - 板块特征
    - 题材热度
    - 盘口/资金流/情绪类外延数据
  - 当前标签体系判断
    - 不是“随便写了几个标签敷衍”，而是第一版已按 4 类 trader 做了不同 `label_family`：
      - `stable=efficiency_v1`
      - `trend=trend_keep_v1`
      - `opportunistic=controlled_offensive_v1`
      - `explorer=exploration_balance_v1`
    - 但它仍属于“基于 OHLCV / MAE / MFE / 尾部风险的第一版单标量权重方案”，还没有把 `888.md` 里“共用标签池 + P0/P1 分层 + 多目标组合治理”完整落到契约和报告里。

- 当前关键阻塞
  - 现在已经不是 “lightgbm 不可用” 的问题。
  - 当前关键阻塞已切换成两类：
    - 行业特征此前因 `stock_basic` 版本匹配过死而被误伤；
    - 训练正确性修通后，`LGBM` 赚钱能力依然输给现主链，说明标签/特征/排序目标还要继续打磨。
  - 业务含义：
    - 后续讨论重点应该从“环境有没有通”转到“行业特征是否真的进训练了、标签是否真的更贴近赚钱”。

## 6）对 `lgbm_underperforms_sl_on_multi_trader_vote` 的判断

- 我是否支持继续使用这条对比
  - 支持继续保留，但只把它当作 `Gate V1`（人话：当前不能切主链的拦截门禁），不把它当作“LGBM 路线失败”的最终判决。

- 支持点
  - 它看的是实际收益/回撤/多 trader 投票，而不是只看模型分数。
  - `stable` 已经用了 deep backtest 证据，不是纯纸面打分。
  - 对“现在能不能切主链”这个问题，它足够谨慎。

- 反对点
  - `trend / opportunistic` 当前还是 `signal-only`，不是完整组合层 deep backtest。
  - 当前报告虽然已经有 `label_version_by_trader`、`feature_set_version`，但还缺 `compare_scope_by_trader` 和公平性门禁，仍然不够解释“到底输在模型、标签、还是环境/新鲜度”。
  - 当前最新一轮正式训练里 `LGBM` 甚至没成功训练，说明旧报告不适合被解释成“最新状态下的 LGBM 已被全面证伪”。

- 业务结论
  - 这条对比方式对“当前不要切主链”是客观且有价值的。
  - 但它不够科学到可以直接推出“LGBM 未来不适合做主链”。

- `compare_v2` 升级方向
  - 报告必须显式展示：
    - `label_version_by_trader`
    - `feature_set_version`
    - `compare_scope_by_trader`（`signal-only / sticky-topk / deep-backtest`）
    - `compare_fairness_gate`（人话：这次对照能不能当真）
    - `training_env_ready`
    - `lgbm_model_as_of_date`
    - `lgbm_model_stale_days`
  - 每个 trader 分开看两件事：
    - 是否符合角色身份
    - 是否真的更赚钱或同收益下更稳
  - `signal-only` 证据必须补充：
    - `forward_return_q10_mean`（人话：大亏尾巴有多重）
    - `forward_return_q90_mean`（人话：抓大肉能力够不够）
  - `signal-only` 的 promote gate 必须升级为：
    - 平均收益不能更差
    - 左尾风险不能明显更差
    - 趋势/机会型至少要有一项“命中率或右尾弹性”不弱于对照
  - 增加市场阶段拆分：
    - 顺风
    - 震荡
    - 承压

## 7）架构设计：当前结构 → 目标结构

- 当前结构
  - `SL baseline` 仍承担默认生产主链。
  - `LGBM` 已有训练框架，但标签过于单一，环境也未稳定。
  - 周对照存在，但标签版本、风格匹配度、环境就绪状态没有进入主报告。
  - RL 机会型曾引入 `semantic_rebase` 旁路，适合研究诊断，不适合当前正式持续进化主线。

- 目标结构
  - `SL`：保留为 baseline / 回退参考，不再作为主要研发投入对象。
  - `LGBM`：成为正式主链候选，按 trader 风格使用不同标签组合。
  - `Compare`：从“只给一句 promote/deprecate”升级成“带公平性门禁的可解释晋升门禁”，并默认给 4 类 trader 都跑 `deep backtest`（人话：看真实账户周调仓后怎么涨跌）。
  - `Registry`：先补“人工 adopt + 固定模型路径”闭环，自动晋升以后再讨论。
  - RL 训练：正式入口只保留两类
    - 周期性正式训练
    - 人工激活高预算训练
  - 参数家族/候选池主链发生大变化时：
    - 允许人工指定某次首轮合格结果成为新的 `incumbent`
    - 后续训练沿这个新 `incumbent` 继续
    - 旧冠军降为历史参考，不再跨语义担任 active gate（现役门禁）

- 迁移动线
  - 第 0 段：先修 `lightgbm` 环境，恢复 LGBM 周期性训练。
  - 第 1 段：保留现有训练核心，只补训练 manifest 的环境/标签事实字段。
  - 第 2 段：升级 `compare_v2`，补公平性/新鲜度门禁和 `compare_scope_by_trader`。
  - 第 3 段：补 `registry` 的人工 adopt 闭环，并固定到明确模型路径。
  - 第 4 段：只有在连续证据支持后，才讨论自动晋升与正式切主链。
  - RL 机会型补充迁移动线：
    - 退出 `semantic_rebase` 主路径
    - 高预算训练改为“首轮合格即新 incumbent，后续轮次沿其续训”
    - 必要时提供人工 adopt（人工确认接管）能力，但不保留多套长期并行真值源

## 8）本地数据边界与优先级

- P0：现在就建议做
  - OHLCV / 成交量 / 成交额
  - 换手率
  - 基本面日快照
  - 行业
  - 融资融券
  - 财务 PIT
  - 原因：这些已在本地 SSOT 范围内，最容易稳定滚动重训。

- P1：建议尽快补到 LGBM 主训练列
  - 板块特征
  - 原因：它有助于回答“个股强，是自己强，还是只跟着板块抬轿”；这对 trend / opportunistic 很重要。
  - 当前防脑裂说明：板块特征现在不是默认 `feature_cols`，不要误写成“已经启用”。

- P2：后续增强
  - 资金流
  - 盘口
  - 题材热度
  - 龙虎榜
  - 市场情绪
  - 原因：理论价值高，但第一版如果数据不稳，容易把训练做重、把口径做脏。

## 9）共用基础标签池（LGBM 第一版）

- P0（必须先做）
  - `ret_open_h`
    - 含义：`open(t+1) -> open(t+1+h)` 扣成本收益
    - 窗口：按 trader 当前持有语义走 `12 / 10 / 5 / 5`
    - 类型：回归 / 排序
    - 解决问题：这笔交易终点赚不赚钱
  - `mae_open_h`
    - 含义：持有窗口内最大不利波动（人话：最深会亏到哪里）
    - 类型：回归
    - 解决问题：过程会不会太难拿、尾部风险会不会先来
  - `mfe_open_h`
    - 含义：持有窗口内最大有利波动
    - 类型：回归
    - 解决问题：这票到底有没有足够弹性
  - `eff_open_h`
    - 含义：`ret_open_h / max(abs(mae_open_h), epsilon)`
    - 类型：回归 / 排序
    - 解决问题：收益效率，而不是只看终点收益

- P1（建议尽快补充）
  - `holdability_flag_h`
    - 含义：终点收益为正且过程回撤不过深
    - 类型：二分类
    - 解决问题：这票是否“拿得住”
  - `tail_risk_flag_h`
    - 含义：窗口内是否出现超过阈值的快速恶化
    - 类型：二分类
    - 解决问题：阻止高风险票靠终点收益伪装成好票
  - `trend_keep_score_h`
    - 含义：`ret_open_h - 回撤惩罚 - 趋势失效惩罚`
    - 类型：回归 / 排序
    - 解决问题：减少假突破和短命趋势

- P2（后续增强）
  - `sector_relative_ret_h`
  - `breakout_failure_flag_h`
  - `post_entry_vol_crash_flag_h`
  - 原因：这些很有价值，但应在 P0/P1 跑顺后再上。

## 10）4 个 Trader 的个性标签建议

- `stable`
  - 主标签：`eff_open_12d`
  - 次标签：`mae_open_12d`、`holdability_flag_12d`
  - 为什么适合：它想赚的是稳健持续的钱，不是短期漂亮但过程难拿的钱。
  - 最不适合单独使用：纯 `ret_open_5d`
  - 推荐方式：多目标组合，主抓收益效率，强惩罚深回撤。

- `trend`
  - 主标签：`trend_keep_score_10d`
  - 次标签：`ret_open_10d`、`mae_open_10d`
  - 为什么适合：它想吃趋势中段，不能把大量“冲高即死”的票排前面。
  - 最不适合单独使用：纯 `mfe_open_5d`
  - 推荐方式：主抓趋势延续，辅抓趋势失效惩罚。

- `opportunistic`
  - 主标签：`ret_open_5d`
  - 次标签：`mfe_open_5d`、`tail_risk_flag_5d`、`mae_open_5d`
  - 为什么适合：它允许更强进攻，但不能靠失控回撤换收益。
  - 最不适合单独使用：纯 `mfe_open_5d`
  - 推荐方式：先保持 `controlled_offensive_v1`，即“有弹性，但带尾部约束”。

- `explorer`
  - 主标签：`eff_open_5d`
  - 次标签：`ret_open_5d`、`holdability_flag_5d`
  - 为什么适合：允许探索，但要保留最低质量底线。
  - 最不适合单独使用：人为的“必须和别人不同”惩罚
  - 推荐方式：不强行追求差异，先保证探索结果不劣质；若最后自然不同，更好。

## 11）第一版最实用落地方案

- 推荐先落地的共用标签
  - `ret_open_h`
  - `mae_open_h`
  - `mfe_open_h`
  - `eff_open_h`

- 推荐先绑定的 trader 标签
  - `stable`：`eff_open_12d + mae_open_12d`
  - `trend`：`trend_keep_score_10d + ret_open_10d`
  - `opportunistic`：`ret_open_5d + tail_risk_flag_5d`
  - `explorer`：`eff_open_5d + holdability_flag_5d`

- 当前先不做的事
  - 不强上复杂外部数据
  - 不为 `explorer` 增加“复制 trend 过多”的人为惩罚
  - 不直接把 `SL` 做成复杂增强版后再跟 `LGBM` 继续缠斗

## 11.5）`label_v5` 设计与自检

- 我们想做什么（目标）
  - 把 `label_v4` 从“第一版可用”升级到“更贴近真钱排序”的 `label_v5`，重点解决“命中率提升但平均赚钱变差”的问题。

- 为什么要做（贴近炒股赚钱）
  - 最新 6 个月证据显示：
    - `trend / opportunistic` 的 `LGBM` 命中率并不差，甚至比 `SL` 更高；
    - 但平均 forward return（未来平均收益）仍然更低。
  - 这说明当前标签更像在奖励“更常猜对小波动”，而不是“把最值钱的大肉机会排到前面”。

- 做完如何判断有没有用（可执行验收）
  - `stable`：平均收益回升，且高换手 warning 不恶化；
  - `trend`：平均收益更接近或超过 `SL`，不再只有 hit_rate 好看；
  - `opportunistic`：大肉机会的终点收益提升，而不是只提高小胜率；
  - `explorer`：允许探索，但不再明显落后 `SL`。

- 推荐方案（最省心）
  - 保持单标量 ranker 标签，不上多任务模型；
  - 但把单标量内部从“只看 ret/mae/mfe 的粗组合”升级成更明确的真钱语义：
    - `stable`：`quality_guard_v1`
    - `trend`：`trend_retention_v1`
    - `opportunistic`：`conviction_offense_v1`
    - `explorer`：`exploration_quality_v1`

- 备选方案（更强但更复杂）
  - 同时把标签做成“主标签 + 辅标签 + 二阶段重排”；
  - 当前不推荐：会明显扩大实现面，且不利于把本轮收益变化归因到标签本身。

- `label_v5` 具体设计
  - `stable=quality_guard_v1`
    - 公式方向：`终点收益 - 深回撤惩罚 - 尾部风险惩罚 - 冲高回落惩罚 + 轻微正收益保留奖励`
    - 业务意图：不再像 `efficiency_v1` 那样容易过度偏爱“小赚但几乎不波动”的票，而是更重视“最终赚到的钱 + 拿住的质量”。
  - `trend=trend_retention_v1`
    - 公式方向：`终点收益 + 适度趋势弹性奖励 - 回撤惩罚 - 假突破回吐惩罚 - 尾部风险惩罚`
    - 业务意图：趋势票不怕盘中有波动，但怕“看起来很强，最后没留下多少收益”。
  - `opportunistic=conviction_offense_v1`
    - 公式方向：`终点收益 + 大肉奖励 + 适度弹性奖励 - 回撤惩罚 - 尾部风险惩罚 - 一部分回吐惩罚`
    - 业务意图：机会型优先抓真正能赚钱的高赔率机会，不把大量“小赚高频票”误排太前。
  - `explorer=exploration_quality_v1`
    - 公式方向：`终点收益 + 新机会弹性奖励 + 轻度大肉奖励 - 质量底线惩罚`
    - 业务意图：允许发现新模式，但不能为了探索把明显难拿、收益差的票长期推前。

- 当前本地数据是否够用
  - 够做 `label_v5` 第一版。
  - 原因：
    - `ret / mae / mfe / tail risk / retrace` 都可由现有 OHLCV 窗口稳定生成；
    - 不需要额外引入新下载依赖，就能先验证“真钱语义是否更好”。

- 是否需要新增 Tushare 数据
  - 当前第一版：不需要新增，先把标签做对。
  - 后续高价值候选（仅在 `label_v5` 仍明显落后时再考虑）：
    - 更可靠的板块热度/强度事实；
    - 少量能表达“机会股是否真有承接”的资金类字段。
  - 当前不建议前置引入：
    - 龙虎榜
    - 情绪/题材热度大杂烩
    - 盘口细粒度字段
  - 原因：这些数据理论上有用，但第一版极易把系统做重、做脏，反而难判断是否真的更会赚钱。

- 自检结果（避免设计错误/遗漏）
  - `P0-无额外数据依赖`：通过
    - `label_v5` 只依赖训练窗口里已有的 `open/high/low`
  - `P1-贴近 trader 风格`：通过
    - `stable` 不再用纯效率比值做唯一目标
    - `trend` 明确惩罚“冲高回吐”
    - `opportunistic` 明确奖励“大肉终点收益”
    - `explorer` 不强行做人为差异惩罚
  - `P2-与 888.md 一致`：基本通过
    - 已继续坚持“4 类 trader 用不同标签家族”
    - 仍保留“先少而精，不上过重多目标”的第一阶段原则
  - `P3-高必要高价值优化点`
    - 高必要：加入 `retrace`（回吐，人话就是“盘中赚到的涨幅最后掉回去了多少”）惩罚
    - 高价值：为 `opportunistic` 增加“大肉奖励”，解决“命中率高但收益小”的错位
    - 高价值：让 `stable` 从“效率比值优先”改成“收益质量优先”

## 11.6）`label_v6` 设计与本轮实施

- 我们想做什么（目标）
  - 在 `label_v5` 的基础上，继续把 LGBM 排序目标修到更贴近“长期盈利”：少吃大亏、普通机会能小赚、关键机会能抓大肉。

- 为什么要做（贴近炒股赚钱）
  - 本轮正式周对照已经证明：`label_v5` 虽然让部分 trader 命中率更高，但 4 类 trader 的平均收益仍都输给 `SL`。
  - 这说明当前标签还偏向“更容易挑中小涨票”，不够偏向“避开大亏票、把高赔率大肉票排前面”。
  - 炒股长期盈利的核心不是每次都猜对，而是“大亏少发生，大肉别错过”。

- 做完如何判断有没有用（可执行验收）
  - 默认训练标签版本切到 `label_v6_*`。
  - 周对照里可以直接看到 `q10 / q90` 指标，并参与解释为什么赢或输。
  - 下一轮正式周对照至少要打破“命中率升、平均收益降”的结构性矛盾。

- `label_v6` 标签族
  - `stable=quality_guard_v2`
    - 重点：终点亏损惩罚更强、深回撤更重、冲高回落更重。
  - `trend=trend_retention_v2`
    - 重点：奖励趋势保留到终点，惩罚假突破、回吐、终点转负。
  - `opportunistic=asymmetric_offense_v2`
    - 重点：奖励高赔率大肉，同时对终点大亏施加强惩罚，避免“高波动换低质量”。
  - `explorer=discovery_balance_v2`
    - 重点：允许探索非人类经验型机会，但不接受长期低质量或大亏失控。

- 本轮测试与回归要求
  - 默认标签绑定测试必须同步升级到 `label_v6`
  - 周对照 recommendation 必须增加测试，护住：
    - `signal-only` 不只看 hit_rate
    - `q10` 左尾风险参与 promote 判断
    - 4 类 trader 默认都进入 `deep backtest`

## 12）Step 5：契约优先（Contract First）

- 训练产物最少新增字段
  - `label_version_by_trader`
  - `label_family_by_trader`
  - `feature_set_version`
  - `training_env_ready`
  - `compare_scope_by_trader`

- 字段人话解释
  - `label_version_by_trader`：这轮每个 trader 到底按哪版标签训练
  - `label_family_by_trader`：它偏稳健、偏趋势、偏机会、还是偏探索
  - `training_env_ready`：这轮正式环境是否真的具备训练 LGBM 的条件
  - `compare_scope_by_trader`：这个 trader 的结论是基于 signal-only，还是已到 deep backtest

- 调用方 / 被调用方对齐
  - 数据集服务负责生成事实标签，不负责脑补策略含义。
  - 训练运行时负责写 manifest 和模型产物。
  - 周对照负责展示证据，不直接切换生产主链。

## 13）Step 6：集成设计

- 优先修改范围
  - `fix-lgbm-1.MD`
  - `zservices/training/lgbm_training_runtime.py`
  - `zservices/trading/stock_selection_moe_weekly_compare_service.py`
  - `zservices/trading/stock_selector_config_registry.py`
  - `tools/adopt_stock_selector_lgbm_candidate.py`
  - 本批不直接改 `zui/pages/stock_selection_moe_weekly_compare_page.py`，先把事实层做对

- 测试同步修订（必须纳入实施）
  - 标签语义一旦变化，必须同步修订相关测试，避免“代码符合新业务，旧测试却按旧语义误报失败”。
  - 第一批优先同步的测试范围：
    - `tests/strategies/test_stock_selector_lgbm_ranker.py`
    - `tests/unit/share/utils/test_industry_neutral_label.py`
    - `tests/unit/share/utils/test_risk_adjusted_label.py`
    - `tests/unit/zservices/training/test_feature_coverage_gate.py`
    - `tests/unit/zservices/trading/test_stock_selection_weekly_compare_recommend.py`
    - `tests/zservices/training/test_stock_selection_lgbm_ranker_ssot_dataset_service_v3.py`
    - `tests/zservices/trading/test_stock_selection_moe_weekly_compare_*`
  - 原则：
    - 先补新标签/新对照口径测试；
    - 再删除已被新契约明确替代的旧测试；
    - 禁止为了让旧测试通过而扭曲新业务语义。

- 复用 / 替换 / 扩展判断
  - 训练核心：复用
  - 标签生成：扩展
  - 周对照报告：扩展
  - 生产主链：先不替换

- 不做的事
  - 不新开第二套 LGBM 训练框架
  - 不把数据同步机制塞回训练逻辑里
  - 不在本阶段引入自动主链切换
  - 不继续把 `tools/run_rl_semantic_rebase_training.py` 作为当前主业务推荐入口

- 废弃脚本 / 代码 / 模型清理纪律
  - 本方案允许清理，但必须后置到“新实现已通过正式 Docker 验证”之后执行。
  - 优先清理对象：
    - 已被新标签契约替代、且确认不再引用的旧测试
    - 已被新报告字段替代、且确认无人使用的旧辅助脚本
    - 未进入正式 registry、仅保留 metadata 的实验性模型残留
    - 已退出正式业务主路径的 `semantic_rebase` 相关脚本与说明文档
  - 暂不前置清理对象：
    - 仍被正式周更链路引用的脚本
    - 尚未完成替代验证的旧实现
  - 清理目标：
    - 保持项目整洁；
    - 降低后续 AI/人工误读旧实现的概率；
    - 避免旧模型、旧测试、旧脚本继续污染主链判断。

## 14）Step 7：验证、阶段任务与停止条件

- 阶段任务（状态）
- `P0-环境通车`：实施中
    - 目标：`scheduler_iofast` 与正式训练容器具备 `lightgbm`
    - 当前状态：已完成
  - `P1-事实字段补齐`：实施中
    - 目标：训练 manifest / 周对照补齐 `training_env_ready`、`compare_scope_by_trader`、`compare_fairness_gate`
  - `P1.5-stock_basic / PIT 取数语义修正`：实施中
    - 目标：行业快照支持近未来 global_versioned fallback，PIT 缓存迁移到可写区
  - `P2-人工 adopt 闭环`：实施中
    - 目标：主链切换先走人工 adopt，并固定到明确模型路径
  - `P3-测试同步与清理收尾`：实施中
    - 目标：同步修订测试，删除已明确废弃的测试/脚本/实验模型残留
  - `P4-标签池升级`：实施中
    - 目标：把 `ret / mae / mfe / eff` 的组合语义按 trader 绑定到正式训练
  - `P5-主链评审`：后续阶段
    - 目标：连续多周证据支持后，再讨论自动晋升与正式切换

- Docker 内正式验证清单
  - 环境验证：
    - `docker compose exec -T scheduler_iofast sh -lc "cd /app && python - <<'PY'\nimport importlib.util\nprint(bool(importlib.util.find_spec('lightgbm')))\nPY"`
  - 训练验证：
    - 正式周更训练完成后，`runtime_data/moe_training_history.json` 最新条目里 `lgbm_ranker.success=true`
  - 对照验证：
    - `runtime_data/stock_selection_moe_weekly_compare_last.json` 能看到新标签版本与完整 compare scope
  - 测试验证：
    - 新标签与新报告相关测试在 Docker 内通过
    - 旧测试若删除，必须能说明“被哪条新契约替代”
  - 清理验证：
    - 被删除的旧脚本/旧模型/旧测试不再被正式入口引用
    - Git 工作区不留下孤立引用或半废弃文件
    - `semantic_rebase` 若被删除，对应入口、文档、枚举与说明必须同步清理，不留下“看起来还能用”的假入口

- 停止条件
  - 在以下任一情况出现前，不讨论切主链：
    - 正式训练环境仍缺 `lightgbm`
    - `LGBM` 周更训练仍不稳定
    - 周对照仍无法区分“模型输”还是“标签/环境/证据范围不足”
  - 只有当“环境通车 + 标签落地 + compare_v2 可解释 + 连续证据改善”同时满足，才进入主链切换讨论。
