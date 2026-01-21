# FIX-Download-Integrity-Checks：下载完整性检测说明（全局适用）

> 提示：本说明基于 2025-11 前后的实现撰写，整体思路仍适用于当前统一下载架构。
> 具体支持的数据类型与实现细节，请以 `DataDownloadWebService`、各 MetadataManager
> 与 gap 检测相关代码为准。如本文描述与代码有冲突，以代码为准。
>
> **重要更新（2026-01-21）：**
> - `DataDownloadWebService.check_missing_data()` / `fill_missing_data(...)` 已移除（避免引入第二套“缺口计算/补齐”语义导致复杂度与漂移风险）。
> - 缺口检测/覆盖审计：优先使用 `tools/diagnostics/raw_snapshot_coverage_audit.py`（基于交易日历 + 本地 SSOT 文件存在性）。
> - 缺口补齐：优先使用 UI 的「初始数据下载」选择很小时间范围；或使用 `tools/diagnostics/backfill_missing_date_snapshots.py` 做 missing-only 补齐（例如 `fund_data`）。
> - 如本文描述与代码有冲突，以代码为准；尤其以 `zservices/data/core/unified_download_core.py` 与相关 tools 的实现为准。

> 本说明用于指导后续 AI / 开发在 **不重新发起大规模下载任务** 的前提下，快速判断当前数据下载是否完整、哪些日期或数据类型存在缺失。
> 所有检查都基于现有的服务与工具，不引入新的业务逻辑。

---

## 一、适用场景与目标

- 适用于当前统一下载链路的主要数据类型（以 `share.types.DataType` 为准）：
  - 日级快照（date snapshot）：`stock`、`stock_fundamental`、`share_capital`、`index_daily`、`fund_data`、`enhanced_money_flow`、`dragon_tiger_list`、`institutional_flow`
  - 全局版本（global versioned）：`stock_basic`、`macro`
  - 说明：历史 `HSGT_FLOW/hsgt_flow` 已停服且在当前 `DataType` 中不存在；如遇残留引用，应按“已下线（fail-fast）”处理，避免“跳过继续”造成静默脑裂。
- 典型问题：
  - 某天某些 daily 类型从未成功下载（整日缺失）；
  - 某个 data_type 在一段时间内“中间缺一两天”；
  - 需要给用户一个“当前下载覆盖情况”的快速判断方法。

目标：

- 提供一套通用的“下载完整性检测方法”，后续 AI 只需按本文执行即可：
  1. 快速检测“整体缺失日期”（多 daily 类型同时缺失的日期）；
  2. 对单个 data_type 做按日期的文件存在性检查；
  3. 对有需要的类型增加简单的行数/字段完整性 sanity check。

---

## 二、整体缺失检测：`DataDownloadWebService.check_missing_data()`（已移除）

**入口：**

```python
from zservices.data.data_download_web_service import DataDownloadWebService

svc = DataDownloadWebService()
print(svc.check_missing_data())
```

**实现概要：**

- 使用 `DownloadStatusManager` + `TradingCalendarService`：
  - 找出对 `DAILY_UPDATE_DATA_TYPES`（不含停服类型）的 **最后一个“所有 daily 类型均成功”的日期**；
  - 基于交易日历计算从该日期到今天之间应有的交易日；
  - 对比 SQLite 中已标记成功的日期，返回缺失日期列表。

**返回结构示例：**

```python
{
  "status": "success",
  "missing_count": 0,
  "missing_dates": []
}
```

**优点：**

- 一行调用即可获得“整体缺失情况”的高层摘要；
- 不需要直接遍历文件系统；
- 已自动考虑了交易日历，而不是简单按自然日。

**局限与注意：**

- 当前逻辑以“最后一个所有 daily 类型都成功的日期”为基准：
  - 如果 **中间某天缺失，但后面又有完整成功的日期**，该中间日期不会被计为缺失；
  - 例如：11 月 1 日全成功、11 月 2 日缺少 `fund_data`、11 月 3 日再次全成功，则 `check_missing_data()` 视为“正常”。
- 只针对 daily 类型的组合视角，不提供 per-type 的细粒度结果。

> 建议：将此方法作为 **“第一道宏观检测”** 使用。若 `missing_count > 0`，应优先排查这些日期的下载重试或手工补数。

---

## 三、按数据类型的日期版本文件检查（推荐）

对于需要更精细控制的场景（例如确保某个 data_type 在某个日期区间内完全有日期快照文件），推荐使用 **`TradingCalendarService + UnifiedDataDownloadCore` 的快照路径映射** 做 per-type 检查。

### 3.1 检查某个 data_type 在日期区间内的文件覆盖情况

示例：检查 `stock` 在 `[start_date, end_date]` 区间是否每日都有 `YYYYMMDD_stock_daily.csv`：

```python
from datetime import datetime
from zservices.trading.calendar_service import get_calendar_service
from zservices.data.unified_download_service import UnifiedDataDownloadService
from share.types import DataType

def check_date_coverage_for_type(data_type: DataType, start: str, end: str) -> dict:
    """
    data_type: 如 DataType.STOCK、DataType.INDEX_DAILY 等
    start, end: 'YYYY-MM-DD'
    """
    cal = get_calendar_service()
    trading_days = cal.get_trading_dates(start, end)
    if not trading_days:
        return {"status": "error", "error": "no_trading_days", "missing_dates": []}

    # 复用当前下载核心的“快照路径映射”，避免文档自建路径规则造成脑裂。
    # 注意：core._get_snapshot_rel_path 属于内部方法，但其映射与落盘口径强绑定，适合作为 runbook 的单点依据。
    service = UnifiedDataDownloadService()
    core = service.core

    missing = []
    for day in trading_days:
        yyyymmdd = day.replace("-", "")
        try:
            rel = core._get_snapshot_rel_path(data_type=data_type, trade_date=yyyymmdd)
        except Exception as e:
            return {"status": "error", "error": f"unsupported_data_type: {data_type} ({e})", "missing_dates": []}

        path = core.data_root / rel
        if not path.exists():
            missing.append(day)

    return {
        "status": "ok" if not missing else "missing",
        "data_type": data_type.value,
        "start": start,
        "end": end,
        "missing_dates": missing,
    }


if __name__ == "__main__":
    # 示例：检查最近 1 年的股票日线文件覆盖情况
    end_dt = datetime.now()
    start_dt = end_dt.replace(year=end_dt.year - 1)
    start_str = start_dt.strftime("%Y-%m-%d")
    end_str = end_dt.strftime("%Y-%m-%d")

    result = check_date_coverage_for_type(DataType.STOCK, start_str, end_str)
    print(result)
```

**说明：**

- 这个方法直接基于 **交易日列表 + 文件存在性** 来判断是否缺失某天的日级文件；
- 适用于：
  - `stock` → `stock/stock_daily/daily/<YYYYMMDD>_stock_daily.csv`
  - `index_daily` → `index/daily/<YYYYMMDD>_index_daily.csv`
  - `stock_fundamental` → `stock/fundamental/daily/<YYYYMMDD>_fundamental.csv`
  - `share_capital` → `stock/share_capital/daily/<YYYYMMDD>_share_capital.csv`
  - `fund_data` → `fund/flow/fund_flow_<YYYYMMDD>.csv`
  - `enhanced_money_flow` → `fund/moneyflow/<YYYYMMDD>_moneyflow.csv`
  - `dragon_tiger_list` → `dragon_tiger/<YYYYMMDD>_dragon_tiger.csv`
  - `institutional_flow` → `fund/institutional_flow/daily/<YYYYMMDD>_institutional_flow.csv`

> 注意：请始终通过 `UnifiedDataDownloadService().core._get_snapshot_rel_path(...)` 获取快照相对路径，不要在文档中复制/硬编码路径映射，避免与未来命名规范演进产生偏差。

---

## 四、基于下载历史（SQLite）的失败记录扫描

`DownloadStatusManager` 中还维护了 per-date+data_type 的下载历史，可以用于快速查看某段时间内是否存在失败记录。

示例：列出最近 30 天所有失败记录：

```python
from zservices.data.download_status_manager import DownloadStatusManager

mgr = DownloadStatusManager()
history = mgr.get_download_history(days=30)

failed = [h for h in history if h.get("status") == "failed"]
for rec in failed:
    print(
        rec.get("date"),
        rec.get("data_type"),
        rec.get("error_msg"),
    )
```

用途：

- 快速发现特定 data_type 在某段时间内持续失败的模式（例如 `fund_data` 连续失败多日）；
- 结合 `check_missing_data()` 的结果，可以定位“缺失是由于下载失败导致”，还是“压根没有触发行”。

---

## 五、per-symbol/行级 sanity check（可选）

对于像股票日线这种体量较大的数据，完全逐行对比显然不现实，但可以增加一些简单的 sanity check 来辅助判断，比如：

- 检查 symbol 文件中日期序列是否连续（按交易日列表）；
- 检查每天的记录数是否在合理范围（例如 `2000 <= 行数 <= 6000`）；
- 检查关键字段是否存在大量空值（例如收盘价为空的比例过高）。

这些检查属于“业务级质量控制”，具体规则应根据消费方需求定义。这里不强行给出实现，只建议：

- 插件式地放在 `tools/`（例如 `tools/checks/` / `tools/diagnostics/`） 或 `tests/e2e/` 中；
- 不要与下载主链路耦合，避免为通过检查而修改真实业务逻辑。

---

## 六、推荐使用顺序（给后续 AI 的操作指南）

当你需要评估下载完整性时，建议按以下顺序执行：

1. **调用 `DataDownloadWebService.check_missing_data()`**
   - 作为宏观检查，快速获知是否存在“整体缺失日期”；
   - 如果 `missing_count > 0`，优先针对这些日期做补下载或进一步分析。

2. **对关键 data_type 使用“按日期版本文件检查”**
   - 对核心 5 类日线：`stock`、`index_daily`、`stock_fundamental`、`institutional_flow`、`share_capital`；
   - 对补充类型：`fund_data`、`enhanced_money_flow`、`dragon_tiger_list`；
   - 使用 `TradingCalendarService + UnifiedDataDownloadService().core._get_snapshot_rel_path()` 检查指定区间内的每天文件是否存在。

3. **使用下载历史扫描失败记录**
   - 通过 `DownloadStatusManager.get_download_history(days=N)` 查出近 N 天所有 `status='failed'` 的记录；
   - 对这些错误集中的 data_type 和日期做重点排查。

4. **如有需要，再做 per-symbol/行级 sanity check**
   - 只针对消费敏感、对数据质量要求极高的场景；
   - 建议独立脚本实现，避免影响下载主流程。

> 只要你按本文执行这几步，通常无需重新发起大规模下载任务，就能较高信心地判断当前数据是否在预期区间内完成覆盖，并定位潜在的遗漏点。
