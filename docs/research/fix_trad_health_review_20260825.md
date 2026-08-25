# fix-trad 外部健康评估复核

日期：2026-08-25（北京时间）

## 结论

`fix-trad-1.md` 可作为一次外部审计输入，不能作为当前项目契约或当前运行状态快照。其架构、分层、测试护栏和数据源单点风险判断大体可靠；运行数字、文件数量、工作区状态和部分业务术语属于生成时快照，不能直接复用。`fix-trad-2` 已按授权删除，不再作为证据来源。

本次复核不改变正式 selector、RL registry、latest/history/manifest、scheduler、订单、仓位或账户账本。已在备用数据源解析边界和 fair25d 研究窗口契约上做了局部修复，均不接入正式交易主链。

## 事实复核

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

### 1. 依赖锁定：延后，采用分阶段方案

报告指出 `requirements.txt` 的应用依赖主要是下限约束、没有 `uv.lock`/完整 constraints，这一点成立。但直接把当前环境冻结成生产 lock 会把 GPU/CPU、镜像平台、TA-Lib 和训练依赖一起绑定，未经重建验证会增加正式镜像风险。

推荐顺序：先在独立构建验证中生成并审阅 constraints，确认 `app`、`scheduler`、`scheduler_iofast` 和 CI 测试镜像均可构建，再考虑切换 Docker 构建入口。当前不改变正式镜像。

### 2. fair25d 统计区间：采纳为研究增强，不直接改晋级门

当前 paired policy RAW fair25d 已有同窗、同账户、同费用和时序约束，但晋级链仍主要依赖点估计和固定阈值。后续可在现有 replay 产物上增加 block bootstrap / paired permutation 的只读摘要，至少报告收益差的区间、日级配对样本数和窗口覆盖。

这项统计只能作为晋级辅助证据，不能要求所有指标同时单调改善，也不能用单个区间跨过零就自动替换 incumbent。实现应复用现有 fair25d resolver 和隔离研究根，不新增第二套评估主链。

### 3. akshare / baostock：先闭合解析边界，不直接接入正式降级链

备用源的价值成立，但当前 provider 的字段、复权、交易日、停牌/涨跌停和错误语义尚未证明与 Tushare 同口径；其中 akshare 直连入口本身还未闭合，Baostock 也不覆盖全部频率。直接接入会让正式特征、selector、回放和训练发生隐性数据漂移。

已采纳的最小动作是：修复 `DataLoader` 对现有 `AkshareLoader` 的解析，避免配置模块缺失造成确定性失败，并用 Docker 单测锁定入口；同时补齐 Baostock 统一 facade 的兼容测试。source-specific snapshot/schema/coverage 对照仍需先于任何正式降级接线；只有同口径、可追溯、可回滚且不改变默认 Tushare 行为后，才评估正式降级。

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
- 统计区间增强应等待当前 fair25d 研究主线的单变量需求，避免新增独立评估体系。

## 四席统一口径补充

当前四席主证据统一读取 `research_current_incumbents_policy_raw_fair25d_20260820_clean_20` 的 policy RAW fair25d 回放：同一 selector、同一 RL incumbent、同一 20 万账户（四席各 5 万）、同一费用/滑点与 T close -> T+1 open，评价窗为 `2026-07-17` 至 `2026-08-20`，共 25 个评价日（首日使用 `2026-07-16` 预滚动）。四席结果如下，不能与不同窗口或 formal/downstream 结果混比：

| Trader | 费后收益 | MDD | Sharpe | 交易数 | 平均投入 | 费用 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| stable | +1.6852% | -4.4903% | 1.2481 | 93 | 72.34% | 112.98 |
| trend | -5.7974% | -15.1305% | -1.1428 | 72 | 64.23% | 119.75 |
| opportunistic | -1.5186% | -11.4115% | -0.1499 | 99 | 66.04% | 116.57 |
| explorer | +4.2389% | -2.6822% | 3.2649 | 60 | 63.24% | 106.30 |

事实边界：四席新进入 active 的标的均能在 selector Top20 供给中找到，当前没有“selector 没给机会”的证据；`trend` 的主要损失应先按 RL target/退出与持仓延续路径归因，订单目标到实际成交的整手/预算映射损耗是次级放大器。该结论来自上述回放的 `trajectories/<seat>__25__candidate.json`、计划文件和 selector snapshot，不等于 selector 已被证明无问题，也不授权启动 RL 训练或修改 registry。

持仓期也不能统一硬编码：同一窗口的事件后验显示，`trend` 退出后继续延长并未改善，而 `opportunistic`/`explorer` 的部分继续持有样本较好；这只是机制线索，不是固定 H2/H3/H5 的证据。后续若重开，应让 RL 在状态特征下学习退出，并用新的非重叠 paired RAW 窗口验证，不能把事后持有期统计直接写成 reward 或执行规则。

## 研究主线补充复核

`canonical_lexicographic` 的首轮对照曾误把“snapshot 已换序”当成“RL 已换 slot”。实际调用链在 snapshot 读取后仍通过 `select_eval_candidates` 按 `effective_scores` 重排，因此首轮 11 个交易日的 canonical 与 off 产生相同 RL active symbols、target rows、signals 和账户结果，不能据此关闭 selector slot-order 假设。

已补充一个隔离控制：研究计划同时声明 `preserve_selector_candidate_order_v1=true` 与 `evaluation_target_source=policy_raw_seat_local`（或 after-budget 变体）时，才保留 snapshot 原顺序进入 RL；正式 `formal_current` 默认继续按有效分数排序。控制实际模式会写入 `candidate_order_mode` 与 `candidate_order_research_only` 诊断，并有单测证明顺序在 RL 调用前未被 score sort 覆盖。

该控制随后完成了一个 11 个交易日、单席位 `opportunistic`、horizon=10 的独立研究回放。canonical 与 `off` 的每日日完整候选集合一致，仅前 8 个 RL slot 顺序不同；slot 差异已进入 active symbols。结果却为 canonical `total_return=6.5351%`、`max_drawdown=-3.2369%`、`trade_count=37`，低于 `off` 的 `7.7963%`、`-3.1363%`、`27`。因此“保留 selector snapshot 顺序会改善当前收益”在该窗口被反证，状态应关闭；这不是四席、fair25d 或跨窗口的全局证明，后续不得训练、晋级或把该 flag 接入正式链。若未来重开，必须使用新的机制假设、非重叠窗口和同口径 paired fair25d。

## 已实际落地的局部修复

- `trad_data/loader/data_loader.py`：Akshare 解析不再引用不存在的配置模块；该入口仍是显式备用源，未改变默认 Tushare 或统一下载 Core。
- `trad_data/sources/baostock/baostock_loader.py`：补充共享 `load_stock_data` facade，过滤 Tushare 专属 `with_indicators` 参数；对尚未实现的分钟数据明确返回空结果并避免测试模式重新登录，避免统一入口把未实现能力变成异常或网络副作用。
- `zservices/trading/production_aligned_replay_service.py`：fair25d 在仅传入25个评价日时自动补充前一交易日预滚动；26日轴和缺失预滚动日均有明确测试，研究请求指纹包含评价轴与回放轴。
- Docker 验证：相关单测全部通过，Ruff 检查通过，`git diff --check` 通过。

## 验证依据

- 当前 Docker 服务健康；scheduler 心跳存在，但 `reload_required` 仍需按发布流程处理。
- `runtime_data/accounting/account_events.jsonl` 当前为正式模拟盘事件，最新可见事件仍携带 paper venue 语义。
- `config/config.json` 和 `config/unified_config_v2.py` 声明了备用源优先级；`zservices/data/core/unified_download_core.py` 当前实例化的是 `TushareDownloadHandler`；`DataLoader` 的 akshare 解析缺陷已修复，但统一下载 Core 仍只接入 Tushare，Baostock index/minute 仍未实现。
- Docker/app Bandit 只读扫描得到 98 个混合问题；没有把 Bandit 直接加入硬门禁，因为当前结果包含内部 pickle、缓存哈希和 subprocess 等需先分类的已知项。

## 2026-08-25 23:20 实时复核补记

- Docker/app 账户健康检查仍为 `status=ok`：48 条正式模拟盘事件，四席齐全；重复事件、重复正式物理成交、超卖、负现金、历史重放不一致和 provenance 失败均为 0。这里的事件仍是 `paper venue fill`，不是券商真实成交。
- host 与 Docker snapshot 的 `stock_daily`、`index_daily` 共同截止日均为 `2026-08-25`；交易日历和 THS 全局维表同步，快照状态为 `ready`。
- 近期 research `run_status.json` 中的 `completed`、`aborted_invalid_evidence`、`failed_exception`、`interrupted` 均保留为可回放证据；没有因为“失败”字样批量删除研究产物。当前没有活动训练任务。
- `runtime_data/tmp/locks/` 中的 selector registry 与 unified snapshot refresh 文件是正常进程锁端点；它们在获取锁时由实现自动创建，不能按“0 字节/旧时间”当作垃圾删除。已用项目自身锁实现验证两者均可获取并释放，未发现持锁冲突。
- scheduler 心跳持续更新，但状态仍为 `reload_required`，加载根为 `/opt/trad_release`、工作区观察根为 `/app` 且指纹不同；本轮不重启、不发布、不覆盖正式镜像，避免把运行隔离问题混入健康报告修复。
- 本轮已改代码的 Docker 定向测试通过，`git diff --check` 通过；未改变 selector/RL registry、正式 latest/history/manifest、订单、仓位或账户账本。
