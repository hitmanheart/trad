# 文件路径：docs/archive/FORMAL_DAILY_EXECUTION_MIGRATION.md
# 文件名：FORMAL_DAILY_EXECUTION_MIGRATION.md
# 文件职责：已完成的正式单日执行迁移决策与验收记录；仅供历史追溯，不是现行契约。

# 已归档：正式交易计划单日增量执行迁移

状态：historical only。迁移于 2026-08-12 完成；现行规则以
`docs/architecture/PROJECT_CONTRACTS.md`、README、运行代码和测试为准。

## 背景与根因

本项目没有券商实盘接口。正式交易事实应由系统将唯一团队正式计划按
T+1 开盘规则模拟执行后写入账户。迁移前，正式计划生成与整窗 paper
回放使用过不同的账户起点，可能使同一计划出现“计划有买卖、正式持仓
和资金没有相应变化”的不一致。

## 最终架构

```text
D 日正式 snapshot/seat projection
  -> D 日 trading_plan_final.json
  -> D+1 单日执行
  -> account_events.jsonl（fills + execution_receipt）
  -> D+1 snapshot/seat projection
  -> D+1 正式计划
```

- `account_epoch.json` 加 `account_events.jsonl` 是唯一正式可回放事实；
- snapshot 和 seat ledger 都是派生读模型，可重建，不可反写；
- `paper_trading_last.json`、研究、compare、replay 只产生隔离证据；
- canonical final 只由 final-only resolver 解析；同一执行槽同 hash 幂等，
  不同 hash fail-closed；
- 空计划或全拒单也写 execution receipt，确保执行槽具备完成事实；
- 入金四席等额分配，出金按席位现金比例扣减；无调拨事件不得跨席挪钱。

## 账户重置完成事实

- epoch：`trading_reset_20260812_143540`；
- reset_at：`2026-08-12`；
- 初始资金：200,000；空仓；四个正式席位各 50,000；
- reset request：`3833e6a20991484887589a791354f0d5`；
- reset archive：`runtime_data/reset_archives/trading_reset_20260812_143540`。

重置后尚无覆盖 2026-08-12 的真实选股快照，故首批计划状态为
`waiting_for_stock_selection_snapshot`；没有伪造当日计划或成交。

## 本次收口

2026-08-12 的最终审计补齐了：席位现金守恒、正式订单/来源身份严格校验、
数值有限性检查、执行回执原子写入、canonical 账户配置优先级、研究根
账户隔离，以及历史重放中的席位现金比对。

## 当前入口

- 正式账户契约：`docs/architecture/PROJECT_CONTRACTS.md`；
- 操作入口：`docs/howto/trading_account_reset.md`、
  `docs/howto/evaluation_entrypoints.md`；
- 健康检查：`tools/checks/accounting_health_check.py`；
- 人工 no-write 诊断：`tools/diagnostics/audit_formal_daily_execution.py`。

旧版完整实施草案已由 Git 历史保留。本记录取代其作为最小历史说明，
避免迁移过程材料继续被当成现行架构。
