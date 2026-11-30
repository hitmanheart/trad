# docs/quality/quality_gates.md

- 文件路径：docs/quality/quality_gates.md
- 文件名：quality_gates.md
- 文件职责：记录“质量门禁（Quality Gates）”的 SSOT（如覆盖率 baseline），避免拍脑袋阈值导致 CI 不可用。

## 覆盖率门禁（Coverage Gate）

- 背景：当前仓库覆盖率基线不高，但我们仍然需要一个“可落地”的质量门禁，避免覆盖率倒退。
- 统计范围 SSOT：`.coveragerc` 是唯一 coverage 配置入口；只统计 `aicommit`、`backtest`、`config`、`indicators`、`news`、`share`、`strategies`、`trad_data`、`zapi`、`zcore`、`zinfra`、`zservices`、`zui` 这 13 个正式包。根级启动脚本、备份、运行产物、历史快照与测试目录不纳入覆盖率总账。
- 配置纪律：`.coveragerc` 固定 `branch = true`，使 `COVERAGE_PROCESS_START` 启动的子进程与 pytest 的 `--cov-branch` 使用相同数据模式；`pytest.ini` 与 CI 只启用 `--cov` / `--cov-branch`，不得传 `--cov=.` 覆盖该范围；`pyproject.toml` 不得再声明第二份 coverage 配置。默认 pytest 使用 `--cov-report=` 只采集数据、不枚举全仓生成报告；CI 显式传 XML 与 terminal report，才执行完整覆盖率总账和 baseline 门禁。这样既保证全局统计口径唯一，也避免日常 pytest 退出时递归扫描运行产物或遍历全仓生成报告。
- CI 容器口径：主 CI 使用独立 compose project `trad-ci-test` + `docker-compose.test.yml` 的 `app-test / mongo-test / redis-test` 跑语法、ruff、mypy、contracts、e2e、pytest/coverage 与 import-linter；正式/开发运行仍使用 `docker-compose.yml` 的 `app / scheduler / api` 等服务。
- 本机可以在不同检出目录用不同的 Compose project 名运行默认测试服务。应用通过项目网络上的 `mongo-test` 和 `redis-test` 连接测试库。需要检查测试数据库时，从对应项目执行 `docker compose -p <project> -f docker-compose.test.yml exec` 并指定服务名。
- 测试隔离：CI 测试数据默认写入 `/app/temp/trad_data`，Mongo/Redis 使用测试服务与测试库；不得为跑测试启动正式 `scheduler` 或写正式 `trad_data/unified`、latest/history/manifest。
- 当前全仓硬门禁 SSOT：`docs/quality/coverage_baseline.json`。`pyproject.toml` 不再声明 `fail_under`，避免把长期目标误读成当前 CI 硬阻断。
- 做法：CI 读取 `reports/coverage/coverage.xml` 的 `line-rate/branch-rate`，并与 `docs/quality/coverage_baseline.json` 做对比：
  - 只允许“不低于 baseline”（no-regression）
  - 同时有一个保底下限（min_floor），防止意外大幅下降
  - 基线文件、行或分支阈值缺失时，覆盖率检查失败。
- 当前口径：
  - 全仓当前硬门禁：baseline no-regression；当前基线为行覆盖 `65%`、分支覆盖 `50%`，低于 2026-07-05 本地 Docker/app 全仓实测 `67.12%` / `51.21%`，保留少量运行抖动余量。
  - 核心正式链路长期目标：行覆盖 `85%`、分支覆盖 `70%`；分支覆盖天然更难，允许低于行覆盖，但必须覆盖关键分支、失败路径和回退路径。
  - 非核心链路：只补关键入口、空态、错误路径、契约和防回流测试，不为覆盖率数字硬补低价值用例。
- 分层推进：
  - 资金、订单、仓位、risk、正式交易计划、正式调度：长期按高覆盖目标推进，必须先补业务行为测试。
  - readout、diagnostics、tools：优先补契约测试和边界行为测试，完成一批再小幅 ratchet baseline。
  - UI、历史兼容、research/tmp：只测关键空态、入口契约和防回流，不追求全量高覆盖。
  - 低业务价值代码不为覆盖率硬补测试。
- 只读治理入口：`python tools/checks/quality_governance_gate.py --summary-only`。

## CI Runner 并行治理（CI Parallelism Governance）

- 当前事实：主 CI 只有一个 `quality-gates` job，运行在一个 `ubuntu-latest` runner 上；语法、ruff、mypy、contracts、e2e、pytest/coverage、import-linter 按顺序执行，没有 `strategy.matrix`。
- 当前判断：不立刻把主 CI 拆成复杂矩阵。原因是本项目 Docker build、pytest/coverage 和 runner 磁盘占用都偏重；如果没有 Docker layer cache 和步骤耗时证据，拆成多个 job 可能只是重复 build，反而更慢、更容易爆盘。
- 轻量治理口径：
  - 保留主 CI 作为最终总闸门；
  - 优先把最快失败的检查放前面；
  - 主 CI 通过 `tools/checks/ci_step_timer.sh` 把关键步骤耗时写入 GitHub job summary，再决定是否拆 job；
  - 只有当某一类检查长期明显拖慢反馈，才拆成独立 job。
- 允许优先拆出的候选：
  - `ruff` / syntax：可作为最快失败 job；
  - `mypy`：可作为类型 job；
  - `contracts + e2e`：可作为行为契约 job；
  - `pytest/coverage + coverage gate`：保留为覆盖率总账 job。
- 暂不推荐：
  - Python 版本矩阵；
  - Mongo/Redis 版本矩阵；
  - 全量 test profile 矩阵；
  - 未配置 Docker layer cache 前的一次性多 job 拆分。
- 通过标准：拆分后 CI 总时长下降或失败反馈更早，同时不降低 coverage baseline、import-linter、contracts/e2e 的总体验收口径。

## Mypy 类型门禁（Mypy Type Gate）

- 当前口径：`mypy.ini` 已取消全局 `ignore_errors=True`，也不再全局禁用 `no-untyped-def/no-untyped-call/type-arg/no-any-return/var-annotated` 等迁移期错误码；全仓检查统一执行 `mypy --config-file mypy.ini`，以 `files` 覆盖声明的正式源码与测试范围，并排除根目录的 `codex-*` 临时运行目录。
- 当前 CI strict island：`mypy --strict tools/checks/quality_governance_gate.py tools/checks/run_mutation_profile.py`。
- 生产核心 no-regression：`quality_governance_gate` 会单独统计生产代码 strict island，当前最低线为 `66` 个生产模块，避免只用 tests/tools strict 数量冒充生产类型治理进展。
- 生产核心 true-strict：当前硬门禁范围为 594 个现有且唯一的接口、契约、生产模块与治理工具文件。CI 通过 `python tools/checks/quality_governance_gate.py --mypy-production-strict-command` 生成可执行命令，并沿用 `mypy.ini` 的项目级配置；删除文件时必须同步清单并验证没有缺失路径，门禁不得靠缩小有效范围、`Any` 或无解释 ignore 维持通过。数量减少 1 是因 S1/S3 临时探针整链已退役，不是放宽门禁。
- 局部目录默认 strict：`share.contracts.*`、`zservices.preflight.*`、`zservices.training.*` 已在 `mypy.ini` 中显式保持 `ignore_errors=False`，目录级 mypy 会真实检查这些生产包，不再只依赖逐文件白名单。
- 正式账户健康检查：`python tools/checks/accounting_health_check.py --json` 只读检查 `account_epoch` 初始资金、`account_events` 正式物理成交去重，以及 `account_snapshot_last` 的现金/总资产/持仓市值和内嵌 `seats` 自洽。该门禁还会按日仅用 `account_epoch + account_events` 确定性重放正式 `account_snapshot_history`，硬校验总账户与 4 个 named seats 的现金守恒、持仓数量、lots 归属和席位持仓数量；新 schema 的 latest 和每份 history 还必须与 reducer 计算的同日账本前缀一致（`epoch_id`、`source_event_count`、`source_events_sha256`）。reset 至首个事件前必须是初始资金空仓、正式四席等分。不得读取 paper、旧 snapshot carry-forward、默认资金或独立 seat ledger 修复差异。历史价格估值、峰值、日初净值和无盘中采样时的日内峰值不参与账本一致性判定，避免把不可独立重建字段误报为账本漂移。
- 研究现金隔离检查：paper/replay/compare/RL 入口默认不得读取正式 `account_events.jsonl` 的 `deposit/withdraw`；只有正式团队计划监控显式授权后才能读取。测试必须覆盖默认空事件和显式授权两种结果，防止正式现金隐式混入研究收益。
- 正式计划执行覆盖：账户健康检查只能证明账本内部可重建，不能单独证明每个 `trading_plan_final.json` 已以前一日正式账户完整执行。迁移/历史对账使用 `tools/diagnostics/audit_formal_daily_execution.py --no-write` 逐日比较 final orders 与 official fills；当日开盘数据尚未进入本地SSOT时标记`pending_market_data`，不得误报成计划丢失；计划费用契约缺失标记`unverifiable`，禁止回退当前配置重算。无冻结计划哈希或独立身份佐证时必须标记不可证明，不得自动补账。重算与账本均为零成交时，必须有唯一的正式执行完成回执，且账户 epoch、计划日、执行日、计划摘要与订单、成交、拒单计数一致，才可标为 matched。有订单的 F 计划若在开盘时或之后生成，或缺少可信生成时间，按同一份计划结转账户。审计复核 V2 回执、结转原因及三项零计数后标为 settled_without_execution，汇总单独计数。回执缺失、冲突或重复标为 unverifiable。正式成交或执行回执所声明的执行日与账本事件日期不一致时，两个受影响的交易日均标为 unverifiable，不能列入补账候选。存在 V1 或 V2 正式执行回执时，审计使用回执冻结的行情重算，按各自版本校验执行输入身份及订单、成交、拒单计数。V1 只用于历史对账，不具备补账资格。计数缺失或与重算不一致标为 `unverifiable`。该日账本成交的六项来源字段及执行输入摘要必须与同一回执一致；即使价格和数量一致，来源不符或缺失也标为 `unverifiable`，不可补账。V2 逐笔核对重算与账本手续费：明确的零费用有效，缺失或非有效金额标为 `unverifiable`；已证实的费用差异标为 `mismatch`，仅作账务差异诊断，不列入补账候选。原行情身份不可证明的差异只作诊断，补账资格要求同槽唯一回执、同一计划摘要和重算输入身份都一致。正式运行由`formal_daily_execution_service.execute_formal_plan_for_date`在生成当日计划前执行前一交易日final，并以计划哈希冲突、旧事件无哈希和history reconciliation fail-closed；paper/replay报告不得写正式账本。
- 推进方式：继续治理 `annotation-unchecked`、第三方边界、可空 JSON / dict 读取和未声明接口；strict island 仍用于跟踪更高强度 `--strict` 覆盖面，但不再作为默认 mypy 是否真实检查的替代。
- 禁止事项：不得为了 mypy 通过而改业务语义、滥用 `Any`、新增无解释 ignore，或把全仓 strict 直接升级为当前硬门禁。

## Mutation Profile 门禁（Mutation Profile Gate）

- 当前口径：mutation 只对明确 profile 生效，不冒充全仓质量结论。
- 可复现 profile 由 `tools/checks/quality_governance_gate.py` 输出，至少包含 `smoke`、`tools`、`readout`、`core` 四类候选范围。
- 安全执行入口：`python tools/checks/run_mutation_profile.py --profile <name>`。该入口会在运行前快照 profile 目标源码，运行后若 mutmut 留下源码变异则自动恢复并返回非零结果。
- 超时或收到 Ctrl+C 后，Linux 测试容器先停止本次 mutmut 进程组，再恢复目标源码。超时返回 124，Ctrl+C 继续按中断退出。
- `60%` kill-rate 只适用于已声明 profile；不允许直接把全仓 mutmut 强阻断接入 PR 主流程。
- Mutation CI 在一次性 `app-test` 容器中运行 `micro` profile。该 profile 只变异 `normalize_symbol_format` 中判断证券代码是否缺少市场后缀的分支，使用 `--no-deps` 跳过 Mongo 和 Redis。门禁读取安全执行器回执中的 `kill_rate`，最低为 `60%`。该比率按回执记录的全部变异计算，执行器非零退出时工作流直接失败。

## Logging 测试治理（Logging Test Governance）

- 当前口径：`tests/unit/**/*_logging.py` 先分类再治理，不批量删除。
- 保留：防止生产 `print`、敏感日志、错误路径可观测性退化的测试。
- 迁移：只验证 logger 被调用、缺少业务断言的测试，应优先迁到行为测试。
- 待删除：无消费者、无业务风险、且已有行为测试替代的测试。
- 防回流：新测试不得只验证 logging 调用，除非能说明它保护了真实业务可观测风险。

## Shadow 离线评估门禁（Shadow Offline-Eval Gate）

- 背景：为了避免“上线后才发现 no_signals/no_orders 或指标倒退”，我们需要一个不依赖拍脑袋阈值的门禁口径。
- 做法：对一段固定的 shadow window 回放产物做 no-regression 对比：
  - 输入：`runtime_data/shadow_runs/.../summary.json` + `offline_eval_shadow.json`
  - SSOT baseline：`docs/quality/shadow_baseline.json`
  - 主指标：C（风险调整后收益，这里以 `sharpe_ratio` 为准）
  - 约束：稳定性/胜率代理（`empty_plan_days` + `max_drawdown` + `daily_win_rate`）
- CLI：
  - 生成/更新 baseline（仅在明确“提高门槛”时做）：`python tools/diagnostics/shadow_quality_gate.py --mode init-baseline --summary <...> --offline-eval <...>`
  - 检查是否回退：`python tools/diagnostics/shadow_quality_gate.py --mode check --baseline docs/quality/shadow_baseline.json --summary <...> --offline-eval <...>`

## 晋升/淘汰治理窗口（建议，不自动 enforce）

- 背景：README 中的“晋升/淘汰窗口”属于治理流程建议；为避免拍脑袋与误读为系统自动 enforce，需要把窗口口径和门禁口径放在同一个母文档。
- 原则：证据优先（offline_eval / promotion_evidence / trade_gate），人工审核/ack 优先，paper-only apply 不等于生产切换。
- 日级窗口
  - 推荐 horizon：20 个交易日
  - 用途：快速发现 `no_signals / no_orders / 指标倒退`
  - 口径：只做 baseline no-regression，不要求拍脑袋绝对阈值
- 周级窗口
  - 推荐观察：最近 6 个周窗口
  - 用途：给“是否晋升 / 是否淘汰”提供稳定性证据，避免单周偶然性
  - 口径：主指标看 `sharpe_ratio`，同时约束 `max_drawdown / empty_plan_days / daily_win_rate / turnover`
- 证据 SSOT
  - 日级：
    - `runtime_data/shadow_runs/.../summary.json`
    - `offline_eval_shadow.json`
    - `docs/quality/shadow_baseline.json`
  - 周级：
    - current-incumbents fair25d resolver 返回的隔离 offline-eval 报告
    - `runtime_data/trade_gate_offline_compare_last.json`
    - `runtime_data/promotion_evidence_last.json`
    - `runtime_data/manual_review_ack.json`
- 停止条件
  - 如果周窗口样本不足，就只给“观察中”，不强行下晋升或淘汰结论
  - 如果只是只读诊断或影子实验，不允许被赚钱类硬门禁一票否决

## 多 Trader 公平竞争/投票权重口径（facts-only）

- 背景：用户心智常把系统理解成“交易团队投票/仲裁官”。为避免误以为在重设计，我们把“当前已落地的代码事实 → 产物字段 → SSOT”对齐固化。
- 入口：`docs/quality/fair_competition_team_arbitration.md`
- 要点：混合融合（ensemble）+ 正式四席固定等权 + TradingPolicy 抑制换手；fair25d 只用于隔离研究能力与下游归因，不改写生产资金。
- 周评审一键产物（facts-only，monitoring-only，不自动改生产）：默认 cron 已停止；需要人工/研究复核时显式运行 `docker compose exec -T app sh -lc "cd /app && python tools/diagnostics/weekly_governance_review.py"`
- 新人/新 AI 的评估、回放与治理入口索引（防脑裂 SSOT）：`docs/howto/evaluation_entrypoints.md`

## 如何提高覆盖率

- 原则：优先补“赚钱关键链路”与“易回归链路”的测试（数据→评估→计划→执行），而不是为了数字写无意义用例。
- 提升方式：
  - 先新增/补齐 contracts + unit（接口/契约先行）
  - 再补关键路径 e2e（最小可验证闭环）
  - 每次显著提升后，更新 baseline 文件（作为下一阶段的新门槛）
