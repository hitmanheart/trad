# fix-trad 外部健康评估复核

日期：2026-08-25（北京时间）

## 结论

复核时读取到的 `fix-trad-1.md` 可作为一次外部审计输入，不能作为当前项目契约或当前运行状态快照；该原始文件当前已不在工作区。其架构、分层、测试护栏和数据源单点风险判断大体可靠；运行数字、文件数量、工作区状态和部分业务术语属于生成时快照，不能直接复用。根据用户此前说明，`fix-trad-2.md` 已删除；当前工作区和 Git 历史均无法读取原文，因此不能对其内容逐条背书或反驳。

本次复核不改变正式 selector、RL registry、latest/history/manifest、scheduler、订单、仓位或账户账本。已在备用数据源解析边界和 fair25d 研究窗口契约上做了局部修复，均不接入正式交易主链。

## 事实复核

## 原始材料可追溯性

- 当前工作区没有 `fix-trad-1.md`、`fix-trad-2.md` 原文；本复核稿只能引用此前已读取的 `fix-trad-1.md` 内容和当前项目证据。
- Git 历史中的 `docs/fix-trader-1.md`、`fix-trader-1.md`、`my/fix-trader-1.md` 是 2026 年初的“按 trader_type 定制候选池”设计稿，不是本次健康评估；`fix-traderrl.md` 是 RL 主链实施蓝图，也不是健康评估。它们不能替代缺失的 `fix-trad-2.md`。
- 因此，涉及 `fix-trad-2` 的判断只采用当前代码、契约、测试和运行产物重新验证，不把无法复核的原文主张写成已证实事实。

| 报告主题 | 复核结论 | 当前口径 |
| --- | --- | --- |
| 正式成交 | 术语不准确 | `runtime_data/accounting/account_events.jsonl` 的事件是正式模拟盘 `paper venue fill`，不是券商真实成交；当前事件含 `named_seat_t1_open_paper_venue_v1`。 |
| 运行隔离 | 基本属实但有状态边界 | scheduler 从 `/opt/trad_release` 加载；当前状态同时标记 `reload_required`，不能写成“完全无漂移”。 |
| 架构分层、import-linter、废弃入口护栏 | 基本属实 | 以当前代码、CI 和契约测试为准；报告中的评分不是项目指标。 |
| CI 全部容器化、7 服务 | 需收窄 | 主要质量命令在 Docker `app-test` 执行，但 strict mypy 命令由 runner 先生成；默认 compose 当前不是固定“7 个常驻服务”，profiles 和历史配置会改变数量。 |
| 文件数、提交数、文档数、工作区干净 | 仅历史快照 | 本工作区已有后续研究和未提交修改，不能继续引用报告数字。 |
| “全库无 bootstrap/t-test” | 过度概括 | 当前 fair25d / paired 晋级链没有统一的 block-bootstrap 置信区间；这是评估缺口，不等于全库没有任何统计或抽样工具。 |
| 五套正式平行主链 | 不准确 | 存在多个 research-only offline compare 入口；契约已禁止其写正式 latest/history 或接管正式行为，不应称为五套正式主链。 |
| akshare / baostock | 风险比报告更具体，且已修复一个解析缺陷 | source-priority 配置和部分 loader facade 存在，但统一下载 Core 当前只有 Tushare handler；复核时 `DataLoader` 的 akshare 路径引用了不存在的 `akshare_config`，Docker 实测会 `ModuleNotFoundError`，现已改为直接解析现有 `AkshareLoader` 并补测试；Baostock 的 index/minute 仍未实现。 |
| Bandit 空转 | 属实但不等于应立即硬门禁 | 配置存在且未进入 CI；Docker 全库扫描产生已知 pickle、内部哈希和 subprocess 等混合结果，需先分类和排除策略。 |
| RL 边界动作、平均目标仓位、滑点 | 方向性线索 | 可作为具体 manifest 的历史诊断；不能外推为当前四席普遍结论，也不能单凭此改 reward、action 或 serving。 |

## 建议采纳状态

| 外部建议 | 当前决定 | 理由与验收边界 |
| --- | --- | --- |
| 立即冻结全量依赖 lock 并切换正式镜像 | 暂缓 | 风险判断成立，但 GPU/CPU、TA-Lib 与多容器构建尚未完成独立重建验证；先生成并审阅 constraints，不改变当前正式镜像。 |
| 给 fair25d 晋级直接加 bootstrap/t-test 硬门 | 不采纳为硬门 | 统计区间可作为研究辅助证据，但 25 日样本不能要求所有指标同时单调改善；先复用现有 paired replay 做只读摘要。 |
| 立即把 akshare/baostock 接入正式降级链 | 暂缓 | provider 的复权、交易日、停牌/涨跌停和错误语义尚未与 Tushare 同口径；已先修复确定性解析缺陷，正式降级接线需另有对照与回滚证据。 |
| 立即全局拆分巨型文件/函数 | 不采纳 | 维护税判断成立，但一次性重构交易回放/训练编排会扩大回归面；仅在实际修改边界做局部、可回滚拆分。 |
| 用 reward、固定 H2/H3/H5 或滑点开关直接修 RL | 不采纳 | 当前尚无跨窗口单变量证据；固定持有期 OOS 对照反证，RL 训练目标与执行模型必须分开研究。 |
| 将 Bandit 直接加入正式硬门 | 暂缓 | 当前扫描含已知 pickle、哈希和 subprocess 混合项，先分类误报与真实风险，再决定是否提升为门禁。 |

本表是当前决策，不是永久承诺；只有出现新的、同口径、可回放证据时才改变状态。

## 报告遗漏与补充

- 报告主要评估工程卫生，没有把四席比较的核心业务口径作为独立审计项：四个 trader 必须在同一 selector 快照、同一账户种子、同一费用/执行和同一窗口下比较；单席、不同窗口或不同 selector 的收益不能互比。当前这条统一口径由 fair25d / paired policy RAW 契约承担，报告中的历史单项收益不能替代它。
- 报告没有充分区分 selector-only、RL policy RAW 和 formal/downstream 结果。`fair25d` 联合收益不能回写为 selector 质量，formal 兑现也不能反向替代模型能力证据；这是当前最容易导致错误优化方向的遗漏。
- 报告对 RL 边界动作、低平均仓位和短持仓的观察可作为诊断，但没有足够证据说明应改 reward、固定 H2/H3 或直接接入滑点模型。严格 OOS 的退出延迟对照不支持固定持有期，当前应继续让 RL 通过连续目标仓位学习退出。
- `fix-trad-2.md` 已删除，无法逐条复核；本节不是对其内容的推断，而是基于当前代码、契约和研究产物补充的独立缺口。

### 0. 时间重叠与模型晋级字段的边界复核（2026-08-26）

全量只读扫描 `runtime_data/training_runs/rl_*/manifest.json` 后，发现历史记录中存在同一模式：`promotion_decision.promoted=true`、原因是 `policy_raw_challenger_wins`，但嵌套的 `fairness_window_qualification` 同时为 `research_current_overlap` 且 `can_be_used_for_replace_decision=false`。按 trader 统计为：`explorer` 3 个、`opportunistic` 4 个、`trend` 4 个、`stable` 0 个。

这不是可以直接改成“代码把重叠样本偷偷当 OOS”的单一结论。当前 policy RAW 契约明确把两类权限分开：

- `policy_raw_fairness_qualification.can_be_used_for_model_promotion=true` 表示同一冻结 selector、账户、费用、执行和窗口下的相对模型比较通过，并经双 seed 共识；
- `temporal_overlap_diagnostic` / `fairness_window_qualification.can_be_used_for_replace_decision=false` 表示该窗口不能证明训练后时间 OOS，也不能证明正式盈利能力；manifest 还留有 `formal_profitability_authority=false`。

因此，外部建议关于“不能把这类结果写成严格 OOS 或正式盈利证据”是正确的；但把所有 `promoted=true` 直接判为门禁绕过，会与当前明确的 `paired_policy_raw_fair25d` 模型晋级口径混淆。当前正式 registry 中的 `trend`（2026-08-04）和 `opportunistic`（2026-08-12）均应按“policy RAW 模型冠军身份”理解，不应按“独立时间 OOS 已证明”理解。

本轮不回写历史 manifest、不批量降级当前 registry、不回滚模型。实际维护改进是把读板和后续审计固定分成三列：现有 `promotion_authority`、`temporal_oos_status`、`formal_profitability_authority`；任何报告不得只看 `promotion_decision.promoted` 就宣称 OOS 胜出。若未来要把时间 OOS提升为硬晋级条件，应另开有明确迁移和回退的契约变更，不在健康复核中静默改变现役冠军。

### 0.1 style-fit 研究身份完整性

当前 style-fit v3 的部分研究产物也存在身份语义混合：`stylefit_v3_fullscope_current_20260823` 的摘要明确 `formal_use_allowed=false`，但 artifact 顶层 `as_of_date=2026-08-07`、`selector_manifest_path` 为空，而摘要同时记录训练截止 `2026-08-21` 和 selector 08-07。`stylefit_v3_oosprobe_20260810_20260824_20260825T0049Z` 的 production/challenger snapshot 还混用了全局 selector 版本与逐席旧模型路径（stable 2026-07-20、trend 2026-08-01、opportunistic 2026-08-09、explorer 2026-08-04）。

这些不是训练失败，但会让“当前 incumbent”“selector as-of”“style-fit training as-of”在读板中被误认为同一身份。当前正确处理是：不采纳该窗口为晋级证据；后续研究入口必须逐席冻结并记录 selector/style-fit model path、内容摘要、`selector_as_of_date` 与 `training_as_of_date`，并在窗口重叠时显式标记 `formal_use_allowed=false`。

### 1. 依赖锁定：延后，采用分阶段方案

报告指出 `requirements.txt` 的应用依赖主要是下限约束、没有 `uv.lock`/完整 constraints，这一点成立。但直接把当前环境冻结成生产 lock 会把 GPU/CPU、镜像平台、TA-Lib 和训练依赖一起绑定，未经重建验证会增加正式镜像风险。

推荐顺序：先在独立构建验证中生成并审阅 constraints，确认 `app`、`scheduler`、`scheduler_iofast` 和 CI 测试镜像均可构建，再考虑切换 Docker 构建入口。当前不改变正式镜像。

### 2. fair25d 统计区间：采纳为研究增强，不直接改晋级门

当前 paired policy RAW fair25d 已有同窗、同账户、同费用和时序约束，但晋级链仍主要依赖点估计和固定阈值。后续可在现有 replay 产物上增加 block bootstrap / paired permutation 的只读摘要，至少报告收益差的区间、日级配对样本数和窗口覆盖。

这项统计只能作为晋级辅助证据，不能要求所有指标同时单调改善，也不能用单个区间跨过零就自动替换 incumbent。实现应复用现有 fair25d resolver 和隔离研究根，不新增第二套评估主链。

### 3. akshare / baostock：先闭合解析边界，不直接接入正式降级链

备用源的价值成立，但当前 provider 的字段、复权、交易日、停牌/涨跌停和错误语义尚未证明与 Tushare 同口径；其中 akshare 直连入口本身还未闭合，Baostock 也不覆盖全部频率。直接接入会让正式特征、selector、回放和训练发生隐性数据漂移。

已采纳的最小动作是：修复 `DataLoader` 对现有 `AkshareLoader` 的解析，避免配置模块缺失造成确定性失败，并用 Docker 单测锁定入口；同时补齐 Baostock 统一 facade 的兼容测试。Baostock 尚未实现的 minute 频率目前只返回空结果并留 warning，这只是 capability facade 的 fail-closed 表示，不代表“没有行情数据”，任何正式降级消费者必须把它当作能力未实现并阻断/留原因。source-specific snapshot/schema/coverage 对照仍需先于任何正式降级接线；只有同口径、可追溯、可回滚且不改变默认 Tushare 行为后，才评估正式降级。

### 4. 巨型文件拆分：仅在实际修改点做局部拆分

长函数和大文件确实增加维护成本，但一次性重构交易回放或训练编排会扩大回归面。当前只在已有任务需要修改的边界抽取纯 readout/helper，并保持入口、落盘、异常和调用顺序不变；不为“文件看起来更小”启动全局拆分。

### 5. RL 行为与滑点：保留诊断，不改训练目标

边界动作、目标仓位偏小和成交模型简化是值得研究的风险，但它们属于 RL 行为或执行模型变量。当前 style-fit 证据尚未支持启动 RL；不能用固定 H2/H3/H5、reward 惩罚或 action 修补替代跨窗口 paired 归因。

### 6. Bandit：先做分类读板，不升为硬门禁

Bandit 扫描适合安全/代码卫生提示，不适合直接作为当前正式质量硬门。下一次若处理依赖或安全治理，应先建立最小排除/修复基线，并证明误报不会掩盖真实风险。

## 当前停止条件

- 不因本报告启动四席 RL 训练或 selector registry adopt。
- 不把 research/replay/compare 产物写入正式 latest/history/manifest 或账户账本。
- 不把 `paper venue fill` 改称真实券商成交。
- 不在没有同口径 provider 对照和回滚方案时接入 akshare/baostock。
- 在研究快照与正式生产的 `stock_pool / stock_behavior / candidate_generation` 输入未完成同源对账前，不把近期 monitor trajectory 用作 selector 或 RL 归因，也不开 selector/RL 实验。
- 统计区间增强应等待当前 fair25d 研究主线的单变量需求，避免新增独立评估体系。

## 四席统一口径补充

当前四席主证据统一读取 `runtime_data/research/current_incumbents_policy_raw_fair25d_20260820_clean_20260825/` 的 policy RAW fair25d 回放：同一 selector、同一 RL incumbent、同一 20 万账户（四席各 5 万）、同一费用/滑点与 T close -> T+1 open，评价窗为 `2026-07-17` 至 `2026-08-20`，共 25 个评价日（首日使用 `2026-07-16` 预滚动）。四席结果如下，不能与不同窗口或 formal/downstream 结果混比：

| Trader | 费后收益 | MDD | Sharpe | 交易数 | 平均投入 | 费用 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| stable | +1.6852% | -4.4903% | 1.2481 | 93 | 72.34% | 112.98 |
| trend | -5.7974% | -15.1305% | -1.1428 | 72 | 64.23% | 119.75 |
| opportunistic | -1.5186% | -11.4115% | -0.1499 | 99 | 66.04% | 116.57 |
| explorer | +4.2389% | -2.6822% | 3.2649 | 60 | 63.24% | 106.30 |

事实边界：四席新进入 active 的标的均能在 selector Top20 供给中找到，当前没有“selector 没给机会”的证据；`trend` 的主要损失应先按 RL target/退出与持仓延续路径归因，订单目标到实际成交的整手/预算映射损耗是次级放大器。该结论来自上述回放的 `trajectories/<seat>__25__candidate.json`、计划文件和 selector snapshot，不等于 selector 已被证明无问题，也不授权启动 RL 训练或修改 registry。

持仓期也不能统一硬编码：同一窗口的事件后验显示，`trend` 退出后继续延长并未改善，而 `opportunistic`/`explorer` 的部分继续持有样本较好；这只是机制线索，不是固定 H2/H3/H5 的证据。后续若重开，应让 RL 在状态特征下学习退出，并用新的非重叠 paired RAW 窗口验证，不能把事后持有期统计直接写成 reward 或执行规则。

### 2026-08-26 独立 opportunistic 历史窗口反例

为检查“短持仓说明应该固定延长到 H2/H3/H5”的外部建议，补查了一个与当前 clean fair25d 完全不重叠的历史窗口：`runtime_data/held_action_replay_sandboxes/rl_goal_opportunistic_held_20260716_0140/paper/paper_trading_last.json`，评价期为 `2026-06-09..2026-07-14`，共 25 个交易日。该产物属于 held-action replay sandbox，不是 `research_codex_trajectory`，也不是正式 registry 或正式账户账本。

- 身份：selector 为 `lgbm_ranker__2026-07-10__weekly_lgbm__...lgbm_train_20260711_013744`；RL registry as-of 为 `2026-07-15`，artifact 为 `trader_rl_opportunistic_2026-07-14_rl_opportunistic_20260715_194054_123`；计划诊断为 incumbent serving，observation v10.3、continuous target position。
- 执行：25/25 计划日，107 笔全成交、0 拒单；turnover `2,637,444.74`，fees `316.4936`，slippage absolute `527.48`；净收益 `-2.26297%`，MDD `-13.421%`。
- episode：52 个（51 闭合、1 删失），持仓期 p50 `1` 日、均值 `1.078` 日，`d1=47`、`d2=4`、`d3+=0`。
- 退出后的简单开盘价后验（不是路径重演，也没有状态分层）：H1 `+0.525%`、H2 `-0.088%`、H3 `+0.531%`、H5 `-0.495%`。

这条独立反例只证明延长持有并非稳定收益来源，不能证明 H1 最优，也不能替代同源状态标签、费用和路径一致的 paired RAW 研究。当前决定保持“不固定 H2/H3/H5”，后续若研究持仓持续性，只允许在连续 `target_position` 框架下提出单一状态机制，并用非重叠同口径窗口验证。

## 研究主线补充复核

`canonical_lexicographic` 的首轮对照曾误把“snapshot 已换序”当成“RL 已换 slot”。实际调用链在 snapshot 读取后仍通过 `select_eval_candidates` 按 `effective_scores` 重排，因此首轮 11 个交易日的 canonical 与 off 产生相同 RL active symbols、target rows、signals 和账户结果，不能据此关闭 selector slot-order 假设。

已补充一个隔离控制：研究计划同时声明 `preserve_selector_candidate_order_v1=true` 与 `evaluation_target_source=policy_raw_seat_local`（或 after-budget 变体）时，才保留 snapshot 原顺序进入 RL；正式 `formal_current` 默认继续按有效分数排序。控制实际模式会写入 `candidate_order_mode` 与 `candidate_order_research_only` 诊断，并有单测证明顺序在 RL 调用前未被 score sort 覆盖。

该控制随后完成了一个 11 个交易日、单席位 `opportunistic`、horizon=10 的独立研究回放。canonical 与 `off` 的每日日完整候选集合一致，仅前 8 个 RL slot 顺序不同；slot 差异已进入 active symbols。结果却为 canonical `total_return=6.5351%`、`max_drawdown=-3.2369%`、`trade_count=37`，低于 `off` 的 `7.7963%`、`-3.1363%`、`27`。因此“保留 selector snapshot 顺序会改善当前收益”在该窗口被反证，状态应关闭；这不是四席、fair25d 或跨窗口的全局证明，后续不得训练、晋级或把该 flag 接入正式链。若未来重开，必须使用新的机制假设、非重叠窗口和同口径 paired fair25d。

## 已实际落地的局部修复

- `trad_data/loader/data_loader.py`：Akshare 解析不再引用不存在的配置模块；该入口仍是显式备用源，未改变默认 Tushare 或统一下载 Core。
- `trad_data/sources/baostock/baostock_loader.py`：补充共享 `load_stock_data` facade，过滤 Tushare 专属 `with_indicators` 参数；对尚未实现的分钟数据明确返回空结果并避免测试模式重新登录，避免统一入口把未实现能力变成异常或网络副作用。
- `zservices/trading/production_aligned_replay_service.py`：fair25d 在仅传入25个评价日时自动补充前一交易日预滚动；26日轴和缺失预滚动日均有明确测试，研究请求指纹包含评价轴与回放轴。
- `zservices/training/style_fit_shadow_training_service.py`：research-only style-fit artifact/model 现在同时写入 `selector_as_of_date` 与 `training_as_of_date`；保留旧 `as_of_date` 兼容字段，但读板不得再用它替代两者。训练入口同时要求非空 selector manifest 路径；缺失时 fail-closed、保留上一版 shadow 且不写新 artifact。该修复只澄清输入血缘，不改变训练样本、模型参数或正式消费者。
- `zservices/trading/trading_plan_offline_evaluation_service.py` 与其 report generator：订单级 policy RAW 回放在存在 rolling research account 时，使用评估窗口前一交易日的连续账户快照，避免从空仓 seed 错误拒绝窗口首日卖单；回执记录快照是否使用及其日期。该修复只改变 research 回放的账户初始状态，不改变正式账户、订单或模型。
- Docker 验证：相关单测全部通过，Ruff 检查通过，`git diff --check` 通过。

## 验证依据

- 当前 Docker 服务健康；scheduler 心跳存在，但 `reload_required` 仍需按发布流程处理。
- `runtime_data/accounting/account_events.jsonl` 当前为正式模拟盘事件，最新可见事件仍携带 paper venue 语义。
- `config/config.json` 和 `config/unified_config_v2.py` 声明了备用源优先级；`zservices/data/core/unified_download_core.py` 当前实例化的是 `TushareDownloadHandler`；`DataLoader` 的 akshare 解析缺陷已修复，但统一下载 Core 仍只接入 Tushare，Baostock index/minute 仍未实现。
- Docker/app Bandit 只读扫描得到 98 个混合问题；没有把 Bandit 直接加入硬门禁，因为当前结果包含内部 pickle、缓存哈希和 subprocess 等需先分类的已知项。

## 2026-08-26 04:45 回放修复与输入同源复核

- 使用新隔离通道 `research_current_incumbents_policy_raw_monitor_20260826_rollfix`，同一 selector 快照、同一 RL registry、同一 12 日窗口和同一 `policy_raw` 口径重跑。四席首日均使用评估窗口前一交易日 rolling snapshot，`initial_account_snapshot_used=true`，`initial_account_snapshot_as_of_date=2026-08-11`，`blocked_order_count=0`。
- 修复后的 10 日诊断段（`2026-08-12..2026-08-25`）为：stable 费后收益 `-4.3840%`、MDD `-5.2397%`、Sharpe `-10.8290`、46 笔；trend `-8.8556%`、`-11.4191%`、`-5.0722`、33 笔；opportunistic `+8.3255%`、`-1.78297%`、`5.6538`、25 笔；explorer `-4.4131%`、`-5.0388%`、`-6.3033`、20 笔。仍是短窗 research 诊断，不是 fair25d 或时间 OOS 晋级证据；趋势亏损在清除回放拒单污染后仍存在，不能归结为 `Insufficient position`。
- 该回放在 `scheduler_iofast` 执行。该容器挂载的 `trad_data_unified_snapshot` 中没有 `20260825_stock_behavior.csv`，而 app 与 scheduler 的数据视图有该文件且 schema 完整；因此 monitor 8 月 25 日的 opportunistic/explorer CandidateGeneration 分别出现 `degraded=true`，缺失 `amount_ratio_10v10 / volume_ratio_10v10 / energy_confirm_uptrend / relative_strength_20d` 或 explorer 扩展列。正式 `runtime_data/candidate_history/2026-08-25_candidate_symbols_by_trader.json` 同日为 `degraded=false`，实际使用扩展字段。
- 同一 selector version 并不等于同一 selector 输入：8 月 25 日 monitor 与正式 `stock_selection_history` 的 Top20，stable/trend/opportunistic/explorer 分别重合 `6/20`、`7/20`、`1/20`、`14/20`；monitor 顶层还没有正式 candidate-generation version 与 feature-set 血缘字段，而正式 candidate history 有 `cg_explorer_volatility_cap_035_formal_20260802` 和 v11.1 记录。因此“各席新建仓都在 monitor Top20 内”只能说明 monitor 自身接线闭合，不能推出生产 selector 已被证明无问题。
- 处理决定：不改 selector 权重、不重训、不把 monitor 收益写入正式证据；先按 `tools/trad_data_unified_snapshot_refresh.py --force` 的既有快照流程完成只读数据卷刷新和 spot-check，再用同一输入重跑。快照重建会清空并重建 Docker 只读卷，属于独立运维动作，本轮未擅自执行。

## 2026-08-26 05:10 同源重放后的边界复核

- app 容器使用与 scheduler/app 相同的数据视图完成了 `2026-08-10..2026-08-25` 12 个交易日的四席 `formal-current + policy_raw_seat_local` 重放：四席均 `12/12` 覆盖，当前 RL/selector identity alignment 为 `ok`，订单回放 `blocked_buy_count=0`、`rejected_order_count=0`。该运行仍标记 `static_research_initial_cash_snapshots / requires_rolling_reconstruction`，所以只用于接线核验，不用于近期收益或晋级。
- 之前把研究 snapshot Top20 与正式 `candidate_history` Top20 直接比较的做法不成立：前者是 Layer-2 LGBM selector 结果，后者记录的是 Layer-1 CandidateGeneration policy score，层级不同，不能用该重合率判断 selector 质量。此前 scheduler_iofast 缺少 `20260825_stock_behavior.csv` 仍是真实输入污染，但不是一个可用于 selector 归因的重合率证据。
- 新的 app 同源重放已实际执行 point-in-time StockPool、正式 CandidateGeneration 和正式 LGBM selector，覆盖四席 `12/12`、`failed_days=0`，CandidateGeneration 均为 `degraded=false`；因此“研究回放没有走正式 CandidateGeneration”的旧判断应撤销。重放结果在评分语义上仍与正式历史存在一个独立差异：旧隔离 snapshot 未应用 formal `selector_score_return_blend_v1`，所以在该服务接线并重新生成前，不能把旧 snapshot 称为 formal-current selector evidence。
- 维护决定：保留 scheduler_iofast 旧产物作为污染诊断，不覆盖正式历史；已将 `selector_score_return_blend_v1` 抽为共享服务，由 scheduler 与 `formal-current` 隔离 replay 共用，校准严格读取 as-of 日之前的正式历史，四席不完整或样本不足时 fail-closed。完成新 snapshot 重放并做 bounded diff 后，再决定是否继续 selector/RL 归因；本轮不改 selector、RL reward、registry 或正式 latest/history/manifest。

## 2026-08-25 23:20 实时复核补记

- Docker/app 账户健康检查仍为 `status=ok`：48 条正式模拟盘事件，四席齐全；重复事件、重复正式物理成交、超卖、负现金、历史重放不一致和 provenance 失败均为 0。这里的事件仍是 `paper venue fill`，不是券商真实成交。
- host 与 Docker snapshot 的 `stock_daily`、`index_daily` 共同截止日均为 `2026-08-25`；交易日历和 THS 全局维表同步，快照状态为 `ready`。
- 近期 research `run_status.json` 中的 `completed`、`aborted_invalid_evidence`、`failed_exception`、`interrupted` 均保留为可回放证据；没有因为“失败”字样批量删除研究产物。当前没有活动训练任务。
- `runtime_data/tmp/locks/` 中的 selector registry 与 unified snapshot refresh 文件是正常进程锁端点；它们在获取锁时由实现自动创建，不能按“0 字节/旧时间”当作垃圾删除。已用项目自身锁实现验证两者均可获取并释放，未发现持锁冲突。
- scheduler 心跳持续更新，但状态仍为 `reload_required`，加载根为 `/opt/trad_release`、工作区观察根为 `/app` 且指纹不同；本轮不重启、不发布、不覆盖正式镜像，避免把运行隔离问题混入健康报告修复。
- 本轮已改代码的 Docker 定向测试通过，`git diff --check` 通过；未改变 selector/RL registry、正式 latest/history/manifest、订单、仓位或账户账本。

## 2026-08-26 00:14 当前状态复核补记

- Docker/app 账户健康检查再次通过：`status=ok`，现金 `88103.57`，总资产 `194868.57`，持仓估值 `106765.00`，重复事件和超卖均为 0；这仍是正式模拟盘账本，不是券商真实成交。
- Docker 定向回归通过：文档治理、账户健康检查和健康监控契约共 `21 passed`；没有因为无法读取 `fix-trad-2.md` 而新增推测性代码或正式门禁。
- scheduler 心跳仍为 `reload_required=true`，加载根 `/opt/trad_release` 与观察根 `/app` 的源码指纹不同；本轮只记录状态，不重启、不发布、不覆盖正式镜像。

## 2026-08-26 01:31 当前验证补记

- Docker/app 定向回归（数据源解析、fair25d 回放、RL serving 切换相关单测）全部通过；同一批文件的 Ruff 检查通过，`git diff --check` 通过。
- `docker compose ps` 显示 app、api、scheduler、scheduler_iofast、mongo、redis 均在运行；`active_training_tasks.json` 仍为 `tasks={}`，没有训练或长回放任务。
- 本地行情 preflight 截止 `2026-08-25`：77 个标的，缺失、滞后、历史不足均为 0。scheduler 仍是 `reload_required`，加载根 `/opt/trad_release` 与观察根 `/app` 指纹不同；该运行隔离状态只记录，不在健康审计中擅自重启或发布。

## 2026-08-26 04:10 当前 selector 近期监控补记

- 严格 point-in-time selector 快照回放覆盖 `2026-08-10..2026-08-25` 的 12 个交易日，四席均 `12/12`，`failed_days=0`；selector registry 激活边界为 `2026-08-09`，所有计划日均严格晚于该边界。该窗口使用统一 `policy_raw`、四席各 5 万元、同一费用/滑点与 `named_seat_t1_open_paper_venue_v1`，不会写正式 registry、latest/history 或账户账本。
- 近期 10 日评估段为 `2026-08-12..2026-08-25`，结果仅作状态诊断，不能替代 25 日 fair25d 或时间 OOS 晋级证据：

| Trader | 费后收益 | MDD | Sharpe | 交易数 | 平均投入 | 费用 | 拒单 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stable | -4.3413% | -5.2307% | -10.6707 | 44 | 81.45% | 47.8301 | 2 |
| trend | -8.3701% | -11.0299% | -4.9441 | 30 | 67.88% | 46.6137 | 3 |
| opportunistic | +7.6882% | -1.7813% | 5.2883 | 24 | 37.68% | 36.0206 | 1 |
| explorer | -3.8320% | -5.0716% | -5.4389 | 18 | 56.29% | 27.7389 | 2 |

- 该回放的 `account_snapshot_temporal_integrity_guard` 仍标记 `requires_rolling_reconstruction/static_research_initial_cash_snapshots`；因此上表只能说明近期 policy RAW 行为与路径线索，不能宣称为独立正式盈利能力。所有席位均出现少量 `Insufficient position` 拒单，后续若要做成交/退出归因，应先使用滚动账户状态重建，避免把 seed 语义误当连续持仓。
- 与 `2026-07-17..08-20` clean fair25d 的排序不同，近期窗口只支持“市场状态与短窗结果变化明显”的判断，不支持改 reward、固定 H2/H3/H5、改 selector 或晋级任何模型。当前继续保持 RL 通过连续 `target_position` 学习持仓与退出，下一步应等待同源、无重叠且带完整状态快照的窗口。
- 依据用户已给出的失败尝试清理授权，已安全删除并复核不存在：`cash_200000_f25d20260825_monitor` 账户根、对应 25 日失败 history/last/runtime/lock，以及同一 12 日通道中被成功回放替代的失败 history；成功 12 日 history、trajectory、selector snapshot 和正式产物均保留。

## 2026-08-26 06:18 评分口径对齐后的 bounded diff

- 使用新代码在 Docker/app 隔离目录 `runtime_data/research/current_incumbents_selector_snapshots_same_source_blend_20260826` 重跑同一 `2026-08-10..2026-08-25` 四席窗口：`picked_days=12`、`written_sl=12`、`failed_days=0`；12 个快照均写出 `score_policy_version=selector_score_return_blend_v1`，四席 blend 状态均为 `applied`，CandidateGeneration diagnostics 的 `degraded` 均为 `false`。
- 这次修复消除了研究 replay 与 formal scheduler 之间的评分算法分叉，但没有让所有 Top20 变成逐项相同。与同日正式 `stock_selection_history` 做 48 个席位-日期集合对账，最低重合为 `9/20`，平均重合为 `17.90/20`；差异分布在多日多席，不能只归因于 8 月 25 日单日数据卷污染，也不能把该 replay 直接称为 formal-current selector evidence。
- 当前剩余问题已收窄为上游 selector 输入/运行身份或写盘时点差异（CandidateGeneration 候选集合、特征快照、selector 配置/模型加载或 scheduler 生成时的上下文），不是 score-return blend 算法重复实现。隔离 replay 现在同时记录 CandidateGeneration config/version 摘要，下一步应逐日逐席比较候选集合、raw selector scores、feature-set/manifest 和输入快照指纹；在 bounded diff 收敛前，不启动 selector/RL 训练，不改变正式 registry。

## 2026-08-26 07:05 PIT 标签边界修复后的最终对账

- `runtime_data/research/current_incumbents_selector_snapshots_same_source_blend_pit_20260826` 已完成 `2026-08-10..2026-08-25` 的四席 point-in-time replay：`picked_days=12`、`written_sl=12`、`failed_days=0`。四席每天均有快照，覆盖 48 个 seat-day；研究目录没有写入正式 `stock_selection_history`、selector registry、账户或订单。
- PIT 标签边界修复生效：四席 12 个日期的 `score_return_blend.by_trader.*.sample_count` 与同日正式历史逐项相等。以 `2026-08-14` 为例，样本数为 stable/trend/opportunistic/explorer=`23024/24540/28058/34752`，不再出现修复前每席多出的 100 行未来 H5 标签。
- 与同日 `runtime_data/candidate_history` 对账，研究候选集合 48 个 seat-day 中 44 个完全相同；4 个 trend 日仅差 1 个候选（交集 199/200）。这说明 Layer-1 CandidateGeneration 大体同源，但仍存在少量历史写盘或输入身份差异。
- Layer-2 Top20 仍未达到逐项可复现：顺序完全相同 5/48，集合完全相同 16/48，Top20 交集均值 `17.896/20`、最低 `9/20`。研究与正式记录的 selector version、CandidateGeneration version、score-return blend 核心参数均一致，故不能继续把差异归咎于评分算法重复实现或 PIT 标签成熟边界。
- 研究与正式记录共有 859 个同名 Top20 score 可比较项，绝对差均值约 `0.0230`、最大约 `0.2234`；但正式历史的逐席诊断仍缺少 `price_adjustment_semantics`、`price_input_identity` 和部分 `style_fit_formal_blend_weight_source` 留痕（分别有 20、20、40 个 seat-day 不完整）。研究快照本身的顶层也没有完整的 feature-set/manifest 字段，虽然逐席 diagnostics 保留了部分身份。因此这批差异的正确状态是 `DO_NOT_ATTRIBUTE`，不能拿来判断 selector 好坏或训练收益。
- 根因边界现已收窄为“历史正式快照没有保存足够的特征/价格/style-fit 输入身份，重放时只能重新读取当前可见输入”，而不是“研究 replay 没走正式 CandidateGeneration”或“blend 仍有两套实现”。当前最小维护动作是保留本批隔离证据，要求后续正式/研究快照继续记录同一组 lineage 字段；不为追求逐项相同而回写历史或添加新的评分旁路。

### 外部健康建议的最终采纳状态

- 采纳：把架构分层、正式/研究隔离、四席同源同口径、PIT 标签成熟边界、历史 promotion 与时间 OOS 分离、备用数据源先闭合解析边界等作为当前治理重点。
- 部分采纳：fair25d 的 block bootstrap/paired permutation 可作为研究辅助摘要，但不升级为自动晋级硬门；依赖锁定、akshare/baostock 正式降级链、Bandit 硬门和全局巨型文件拆分均等待独立构建/对照证据。
- 不采纳：固定 H2/H3/H5、直接改 RL reward/gamma/GAE/PPO/action、用短窗盈利直接训练或替换 selector/RL、把 `promotion_decision.promoted=true` 直接解释成严格时间 OOS、把 `paper venue fill` 称为券商真实成交。
- `fix-trad-2.md` 原文仍不可读取，因此不能对其逐条背书；本复核只采纳当前代码、契约、测试和 runtime 证据能独立证明的部分。后续若要改变正式消费者、模型 registry 或评估门禁，必须另开高风险任务并提供可回滚的同口径证据。

## 2026-08-26 07:51 execution-history gate replay 收尾

- 第二轮隔离 replay 使用与 formal selector 相同的 180 日 facts-only execution short-history gate，覆盖 `2026-08-10..2026-08-25` 共 12 个交易日、四席 48 个 seat-day；结果为 `picked_days=12`、`written_sl=12`、`failed_days=0`。研究目录仍未写入正式 history/latest、registry、账户或订单。
- gate 已解决此前 stable/trend 的候选输入数量偏差。以 `2026-08-14` 为例，研究候选数为 stable/trend=`199/195`，与 formal gate 口径一致；四席快照均记录 `execution_history_gate`，包括窗口结束日、180 日回看、facts-only 状态和 top-k 回填诊断。
- 研究快照顶层现在记录 `feature_set_version`、逐席 `feature_scope_by_trader` 和 `stock_selector_manifest_path`。但当前 selector registry / formal history 没有可复用的 `price_adjustment_semantics_by_trader`、`price_input_identity_by_trader`，因此这些字段不能从旧历史猜测；按契约本批继续标记 `research-only / DO_NOT_ATTRIBUTE`。
- 用当前隔离快照与同日 formal `stock_selection_history` 做 Layer-2 Top20 有序/集合对账：48 个 seat-day 中顺序完全相同 `2/48`，集合完全相同 `12/48`，平均交集 `16.8125/20`，最低 `1/20`。这组数字与此前未带 gate 或不同输入视图的旧对账不能混用；差异仍足以阻断 selector/RL 收益归因。
- 当前剩余问题已收窄为正式历史缺少完整输入身份，以及历史生成时点与当前 point-in-time 重放之间的输入/运行上下文差异；不能再归因于“replay 没走正式 CandidateGeneration”、180 日 gate 缺失或 score-return blend 存在两套实现。下一步只保留 lineage 完整性修复和逐日输入指纹对账，不启动 selector/RL 训练，不改 registry。

## 2026-08-26 08:35 修复后同源 refresh replay

- 使用修复后的 fail-closed replay 在 Docker/app 隔离目录 `runtime_data/research/current_incumbents_selector_snapshots_same_source_blend_pit_gate_refresh_20260826` 重跑 `2026-08-10..2026-08-25`，结果为 `picked_days=12`、`written_sl=12`、`failed_days=0`；四席每天均写出完整快照，任一席位降级时不会写部分四席快照。
- 四席 CandidateGeneration 与同日正式 `runtime_data/candidate_history/*_candidate_symbols_by_trader.json` 对账：stable、opportunistic、explorer 为 `12/12` 同序；trend 为 `8/12` 同序，另外 4 日各只有 1 个标的替换（交集 `199/200`），且所有 48 个 seat-day 的研究与正式 CandidateGeneration 均为 `degraded=false`。因此“近期差异全部由缺失 stock_behavior 数据卷造成”不完整；此前 scheduler_iofast 的降级运行仍保留为数据污染诊断，不能与本次同源结果混用。
- Layer-2 LGBM Top20 与正式 `stock_selection_history` 对账：有序完全相同 `6/48`，集合完全相同 `12/48`，平均交集 `17.90/20`，最低 `9/20`。模型路径、feature set/scope、MarketEnv model identity、`selector_score_return_blend_v1` 版本及 48 个 seat-day 的 blend sample count 全部一致；因此剩余差异不再归因于 CandidateGeneration 降级、PIT 标签边界、180 日 facts-only gate 或评分算法重复实现。
- 研究快照已记录完整的 CandidateGeneration、execution-history gate、feature scope 与 selector manifest 血缘；正式历史的前 5 个日期（20 个 seat-day）嵌套 diagnostics 仍缺少 `price_adjustment_semantics`，历史记录也没有可复用的完整 `price_input_identity`。由于正式历史没有保存足够的特征/价格输入指纹，当前仍不能证明逐项 score/Top20 可复现，状态保持 `research-only / DO_NOT_ATTRIBUTE`，不据此判断 selector 质量、RL 质量或近期收益。
- 维护决定：保留 refresh replay 作为当前接线与输入身份证据；后续正式/研究快照继续沿用同一 lineage 字段，并把“候选集闭合”和“Layer-2 score 可复现”分开验收。未满足完整输入指纹前，不启动 selector/RL 训练、不修改正式 registry、不把该隔离目录写入 formal latest/history/manifest。

## 2026-08-26 09:28 快照血缘留痕补强

- 在正式快照写盘边界补充了一个最小回收逻辑：当 registry/task 元数据没有逐席价格语义时，优先使用 selector 已在本次评分中产生的 `diagnostics.price_adjustment_semantics`，并在 diagnostics 已提供时保留 `price_input_identity`。显式 registry 元数据仍优先，因而不会覆盖已绑定的身份。
- 研究 replay 的既有 lineage 读取器同时兼容 `feature_set_version*`、`price_*_by_trader` 与正式 runtime config 中的 `lgbm_ranker_*` 前缀键，避免冻结 selector override 已有身份却在 replay 边界丢失。
- 该改动不改变候选集合、分数、模型、订单或仓位，只减少“模型实际已知道但快照没有记录”的血缘缺口；历史快照不回写，仍按 `research-only / DO_NOT_ATTRIBUTE` 处理。
- Docker 定向验证：replay lineage `22 passed`，LGBM ranker `32 passed`，新增快照留痕场景通过，Ruff 与 `git diff --check` 通过。相关快照测试文件整组为 `8 passed, 1 failed`；失败项是既有 score-return blend 小样本校准不足，不由本次快照留痕改动触发。

### plain key 与 `lgbm_ranker_*` 的清理判断

- 当前不能删除任一组：plain key 是正式/研究 snapshot 的 lineage 契约，`lgbm_ranker_*` 是 selector registry/config 的内部配置契约；两者处在不同边界，不是同一字段的两份正式主链。
- 后续若要收敛，推荐只保留一个已有的“配置归一化入口”：内部 config 继续使用 `lgbm_ranker_*`，快照/计划/读板继续使用 plain key；新代码禁止在业务层自行猜测别名。历史快照不批量重写，待所有消费者完成迁移且有完整回放验证后，再评估是否减少读取兼容。

## 2026-08-26 10:40 现状治理与 max_orders 对照结论

- scheduler 运行态 JSON 快照统一复用既有 `AtomicFileWriter` 写入；该改动只改变写入安全性，不改变字段、路径、schema、正式计划生成或账户/订单语义。Docker/app 原子写入定向测试通过；相关 selector/style-fit 整组回归仍保留一个既有的小样本 score-return blend 失败（校准样本不足触发 fail-fast），不能记为整组全绿。
- 对照索引 `production_aligned_replay_last__research_current_incumbents_formal_current_max_orders3_fair25d_2.json` 与 `...max_orders8..._2.json` 均显示同一窗口 `2026-06-30..2026-08-04`、同一 selector digest `642af652bd709b1c`、同一 account digest `a12e1e7e21010ed8`；两份策略 override 的意图分别是 `max_orders=3` 与 `max_orders=8`，其 policy digest 也确实不同。两者都包含五席旧口径（含 `default`），不是当前四席正式主线的直接证据。
- 但两份 `last` 引用的 history 主报告、offline-eval 报告和生成计划目录均已不存在。当前仍能确认配置差异与 25 日有效证据门状态，不能复核费后收益、Sharpe、最大回撤、换手、成本、拒单或逐 trader 归因。
- 因此关闭“直接放宽 opportunistic `max_orders`”假设：不把这两份索引摘要当成收益改善证据，不改正式上限，不启动由该对照驱动的 RL/selector 训练。若以后重做，应使用当前四席、同一滚动研究账户、同一 selector/RL identity，并保留可复核的 `last + history + offline_eval + generated_plans` 整组产物。

### AGENTS.md 修订评估

- 当前不修订 `AGENTS.md`。现有条款已经要求复用优先、一次性分析 no-write、无消费者/退出条件不得新增、研究与正式隔离，以及连续堆材料而无状态变化时停止（见相关流程复杂度、反臃肿、反停滞条款）。
- 本轮暴露的是研究产物生命周期和索引孤儿问题，不是执行规范缺少原则。新增规则会重复现有要求，增加维护面；后续若同类问题再次发生，再考虑最小补充 `owner / channel / consumer / expiry-or-exit` 四项研究产物元数据，而不是扩写整份代理规范。

## 2026-08-26 11:15 fix-trad-3 只读复核

- `fix-trad-3.md` 中关于“重复工具与并行体系真实存在”的核心事实基本成立：当前仓库扫描得到 `_utc_now_iso` 99 个定义、`_safe_write_json` 69 个定义、`_dict_or_empty` 128 个定义、`_as_dict` 125 个定义；`ValidationLevel`、`CacheLevel`、`ErrorSeverity`、`ErrorCategory` 和 `IServiceOrchestrator` 确有重复声明；offline compare 也确有 `trade_gate / position_sizing_mode / max_position_size / exit_policy / phase0` 五个服务入口。该结果说明维护成本和口径漂移风险真实存在，但不等于这些入口都能立即删除或合并。
- “关键产物原子写不统一”也属实，但不能把 69 个同名 helper 一概判为正式交易主链风险：部分实现已有临时文件后替换或仅服务 research-only 产物，必须按生产者、消费者、路径和可回滚性逐项收口。本轮已先把 scheduler 运行态快照统一到既有 `AtomicFileWriter`，未对全仓做高风险批改。
- 体量判断基本属实：`production_aligned_replay_service.py` 约 3,488 行，`runtime_data` 当前约 268,647 个文件、`*_last.json` 约 1,738 个；这证明生命周期治理需要加强，但不能用文件数直接推导“旁路代码不应存在”。研究/诊断产物只有在无消费者、无审计价值且满足退役条件时才可清理。
- `fix-trad-3.md` 的根因判断不完整：现行 `AGENTS.md`/`DESIGN.md` 已明确“一次性分析优先 no-write”“无消费者、验收指标和退出条件不得新增”“研究与正式隔离”“连续堆材料而无状态变化时停止”。因此问题主要是历史批次未持续执行这些已有约束，以及缺少统一的研究产物索引/生命周期回收，而不是规范原则缺失。
- 处理决定：不修改 `AGENTS.md`，不启动全局微工具合并、巨型文件重构或五套 compare 一刀切删除。后续只在当前主线触及的边界做单一职责收口；研究产物继续使用隔离根，并以现有 `last + history + offline_eval + generated_plans + trajectories` 组作为可复核单位。只有完成消费者清零、入口迁移、历史审计替代和 Docker 定向回归后，才允许退役具体旧入口。

## 2026-08-26 11:36 current-selector refresh 失败日核验

## 2026-08-26 12:40 同源 app refresh 验收

- 同源 `Docker/app` 重跑已完成：`picked_days=26`、`written_sl=26`、`failed_days=0`；26 个快照共 104 个席位行，四席齐全，CandidateGeneration `degraded=false` 为 `104/104`，score-return blend `applied` 为 `104/104`，selector version 全部与当前 registry 一致。
- 该隔离快照现在具备进入 current-incumbents policy RAW fair25d 的输入条件；仍不写正式 registry、订单、仓位或账户账本。
- Docker/app 定向回归结果为 `31 passed, 1 failed`：失败仍是既有小样本 score-return blend 夹具的校准样本不足 fail-fast；真实 26 日重放已用完整样本通过，不放宽该门槛。`fix-trad-3.md` 与孤立 `0.01` 均已安全删除，删除前确认均为未追踪且无代码消费者；核验结论保留在本文件。

- `2026-07-21..2026-08-25` 的 formal-current refresh 运行结束：`picked_days=26`、`written_sl=25`、`failed_days=1`。缺失日为 `2026-08-25`，不是未来行情窗口问题。
- 该日的 fail-closed 错误已由 Docker/app 只读包装复核：`opportunistic` 因 `amount_ratio_10v10`、`volume_ratio_10v10`、`energy_confirm_uptrend`、`relative_strength_20d` 等字段缺失而触发 `candidate_generation_degraded_for_replay`；`explorer` 因 `energy_confirm_uptrend`、`amount_ratio_10v10`、`volume_ratio_10v10`、`energy_stall_risk`、`quiet_pullback_quality` 等字段缺失而触发同一降级。系统因此拒绝写入该日部分四席快照，未伪造完整证据。
- 结论：本地最新特征供应仍未达到四席统一 CandidateGeneration 契约。不能用 25 个成功日冒充完整 26 日 fair25d，也不能把该失败归因于 selector、RL 或持仓周期。下一步先补齐该日特征列并做同日四席重放；若暂不补齐，只能把窗口安全截止到 `2026-08-24`，并明确这是 25 日窗口之外的缺口处理，不修改正式 registry。
- 进一步核验发现，字段并非宿主数据缺失，而是容器挂载分叉：`scheduler` 与 `app` 绑定当前 `G:\\gp\\trad`，可读到该日 `5546` 行、`22` 列的 ready 文件；`scheduler_iofast` 使用只读 `trad_trad_data_unified_snapshot` 卷，该卷没有 `20260825_stock_behavior.csv`。因此本轮不在 stale 的 `scheduler_iofast` 上补造字段，也不把容器差异误诊为业务数据缺口。
- 运行决定：当前 refresh 目录只保留 25 个成功日作为失败证据，不进入 fair25d。后续改用同源当前数据的 Docker `app` 容器重跑隔离快照；完成后仍需检查 26/26、四席齐全、`degraded=false` 和 selector identity，再启动 fair25d replay。

## 2026-08-26 13:52 current-selector policy RAW fair25d

- Docker/app 已完成同源 `2026-07-21..2026-08-25` 隔离回放：26 个计划日、25 个评价日，四席均 `25/25` 有效决策；统一使用当前 selector 快照、当前 RL registry、四席各 5 万元连续研究账户、同一费用/滑点与 `named_seat_t1_open_paper_venue_v1`。研究通道为 `research_current_incumbents_policy_raw_fair25d_20260826`，不写正式 registry、账户、订单或仓位。

| Trader | policy RAW 费后收益 | MDD | Sharpe | 成交数 | 平均投入 | 费用 | 拒单 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| stable | -1.6624% | -5.7880% | -1.3124 | 102 | 74.54% | 115.86 | 0 |
| trend | -4.4705% | -15.9613% | -0.8961 | 68 | 66.08% | 112.88 | 0 |
| opportunistic | +14.9604% | -3.8809% | 4.8127 | 89 | 55.03% | 122.93 | 1（涨跌停价约束） |
| explorer | -5.5035% | -6.9866% | -2.8041 | 62 | 67.73% | 91.41 | 0 |

- 同窗 `000300.SH` 无成本基准收益为 `-3.5023%`、MDD `-3.9877%`、Sharpe `-1.8643`。该基准只作市场环境参照，不能替代四席 equal-seat 账户比较。
- 研究-only 机会边界（stable H12、trend H10、opportunistic/explorer H5）显示 selector 事后候选边界收益分别为 `+2.561%/+11.304%/+27.657%/+11.953%`；同日 RL 可达槽位边界分别为 `+3.152%/+7.219%/+14.362%/+8.847%`。因此四席候选池均存在正向事后机会，不能把本窗负收益直接归因于 selector 没有供给机会。
- policy RAW 与 RL 可达边界的差值分别为 stable `-4.815`、trend `-11.689`、opportunistic `+0.598`、explorer `-14.351` 个百分点；这只是同窗机制定位，不是晋级门禁。下一研究优先级收窄为 stable/trend/explorer 的 RL 入场筛选、连续目标仓位与退出/持仓路径；opportunistic 当前不具备立即重训理由。
- `rl_selected_fixed_hold` 仅用于损失定位，不能解释为推荐固定 H2/H3/H5：其收益分别为 stable `-0.584%`、trend `-0.170%`、opportunistic `-3.395%`、explorer `+3.286%`，再次说明固定持有期不是稳定修复方案。四席持仓期应继续由连续 `target_position` 在状态条件下学习。
- 机会边界报告因工具语义不提供完整 `valid_decision` 证据，均标记为 `insufficient_effective_25d_evidence`；它们只作 selector/RL 损失定位，正式 fair25d 主裁决仍以上述 policy RAW 回放为准。
