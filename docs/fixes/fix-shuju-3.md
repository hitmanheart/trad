# fix-shuju-3: 数据增强 — 涨跌停/停牌/复权/融资融券 + moneyflow验证

## 结论

- **已完成**: Phase 0-3, 5 全部完成；Phase 4 数据管线就绪，消费端需回测验证后接入
- **关键修正**: Phase 0 验证发现 `stk_limit` 无 pre_close 字段、`margin` 是交易所汇总级别 → 改用 `margin_detail`（个股级别，4317行）
- **moneyflow 仍可用**: 5174 行，无需移除

---

## Phase 0: API 验证结果（2026-02-09）

| API | 状态 | 行数 | 返回字段 |
|-----|------|------|---------|
| `pro.stk_limit()` | OK | 7467 | trade_date, ts_code, up_limit, down_limit |
| `pro.suspend_d()` | OK | 15 | ts_code, trade_date, suspend_timing, suspend_type |
| `pro.adj_factor()` | OK | 5480 | ts_code, trade_date, adj_factor |
| `pro.moneyflow()` | OK | 5174 | ts_code, trade_date, buy/sell_sm/md/lg/elg_vol/amount, net_mf_vol/amount |
| `pro.margin()` | OK | 3 | **交易所汇总级别**（BSE/SSE/SZSE），非个股 |
| `pro.margin_detail()` | OK | 4317 | ts_code, trade_date, rzye, rqye, rzmre, rqyl, rzche, rqchl, rqmcl, rzrqye |

**修正**: MARGIN 类型改用 `margin_detail`（个股级别）而非 `margin`（交易所汇总）。

## Phase 1: 下载管线 +4 数据类型 [已完成]

| 文件 | 改动 |
|------|------|
| `share/types/business/data_types.py` | +4 枚举: STK_LIMIT, SUSPEND, ADJ_FACTOR, MARGIN |
| `config/data_download_config.py` | DAILY_UPDATE + BATCH_API + STORAGE_MODE |
| `zservices/data/extensions/tushare_download_handler.py` | snapshot 集合 + _download_by_trade_date 4 分支 |
| `zservices/data/core/unified_download_core.py` | 快照路径 + 归一化 + 双存储(adj_factor) + 日期扫描 + 目录/后缀 |
| `zservices/data/data_download_web_service.py` | snapshot_first_types + dual_storage_types |

**下载验证通过**（20260209）:
- stk_limit: 7467 rows, 234KB
- suspend: 15 rows, 343B
- adj_factor: 5480 rows, 146KB
- margin: 4317 rows, 322KB

## Phase 2: 消费端集成 [已完成]

**2.1 涨跌停修复**: `_check_price_limit()` 优先真实数据，无数据降级 ±10%
**2.2 停牌过滤**: `_check_suspension()` + 选股排除停牌股
**2.3 复权因子**: `_apply_adj_factor()` 前复权价格调整，无数据时 graceful 降级

## Phase 3: Moneyflow [已完成]

验证结果: moneyflow 仍可用（5174 行），保持现状。

## Phase 4: 融资融券消费端 [管线就绪，消费端暂缓]

数据管线已完成（margin_detail 个股级别）。候选选股实验链的特征接入需独立回测实验验证。

## Phase 5: 死依赖清理 [已完成]

移除: backtrader, pyfolio, empyrical

---

## 后续工作

1. **adj_factor 双存储填充**: 当前只有日快照，需运行一次历史回填生成 symbol 文件（供回测 _apply_adj_factor 使用）
2. **融资融券回测实验**: 下载 N 天 margin_detail 历史 → 构造特征 → 对比有/无 margin 特征的选股效果 → 有证据后接入候选选股实验链
