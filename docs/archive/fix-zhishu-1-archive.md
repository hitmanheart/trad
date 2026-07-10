# 文件路径：docs/archive/fix-zhishu-1-archive.md
# 文件名：fix-zhishu-1-archive.md
# 文件职责：归档指数 30 分钟数据接入线的已完成实施结论与后续仍有参考价值的边界信息，供新人追溯历史与最终口径。

# fix-zhishu-1 归档压缩版

## 0. 文档边界

- 本文档是指数 30 分钟数据接入线的压缩归档版。
- 本文档只保留：
  - 已完成的最终实施结论；
  - 后续开发仍有价值的边界；
  - 新人追溯历史时最需要知道的关键信息。
- 本文档不再承担：
  - 逐批实施卡；
  - 早期接口探测过程；
  - 历次验证流水；
  - 阶段推进过程说明。
- 当前正式口径仍以以下入口为准：
  - `README.md`
  - `docs/architecture/PROJECT_CONTRACTS.md`
  - 代码事实

## 1. 最终结论

- `INDEX_MINUTE_30M` 指数 30 分钟数据接入工作已经完成数据基础设施闭环。
- 当前最终状态：
  - `DataType.INDEX_MINUTE_30M` 已注册；
  - 固定 4 个指数近 3 年历史已回填完成；
  - 已纳入既有 `DAILY_UPDATE_DATA_TYPES`；
  - 已复用统一下载链路、统一 raw 路径、统一 metadata；
  - 已接入只读风险事实和验证报告；
  - 仍严格禁止进入正式交易行为与 RL 主链。

## 2. 当前有效事实

- 数据类型：
  - `DataType.INDEX_MINUTE_30M = "index_minute_30m"`
- 固定指数：
  - `000300.SH`
  - `000905.SH`
  - `000852.SH`
  - `399006.SZ`
- SSOT 路径：
  - `trad_data/unified/raw/index/minute_30m/{symbol}_minute_30m.csv`
- metadata：
  - `trad_data/unified/metadata/index_minute_30m.meta.json`
- 当前历史覆盖：
  - `2023-05-23` 到 `2026-05-22`
- 当前更新方式：
  - 已纳入既有收盘后每日更新集合；
  - 也允许复用现有 `download_single_day()` 显式补缺口；
  - 不新增第二套下载主链。

## 3. 已完成的核心实施项

- 已完成数据类型注册。
- 已完成统一 raw 路径与 metadata 接线。
- 已完成统一下载核心接线。
- 已完成 Tushare `idx_mins` 下载适配。
- 已完成分钟线落盘规则：
  - `(ts_code, trade_time)` 去重；
  - 按 `trade_time` 升序；
  - 记录 `latest_trade_time / bars_per_day_min / bars_per_day_median / time_grid_version`。
- 已完成统一状态服务可见性。
- 已完成只读风险事实接线。
- 已完成 validation report 只读接线。
- 已完成既有每日更新接入。

## 4. 当前允许消费者

- `zservices/market_env/market_index_risk_facts_service.py`
- `zservices/market_env/validation_report_service.py`
- `zservices/market_env/validation_report_multi_index_axis.py`
- `zservices/market_env/daily_facts_runtime.py` 的 shadow / facts-only 附加路径

## 5. 当前禁止消费者

- 正式交易计划
- 资金
- 订单
- 仓位
- `Team Gate`
- RL observation
- RL reward
- RL action
- RL training label
- `MarketEnv` active model serving
- 任意模型 `latest/history/manifest`

## 6. 当前能力定位

- 统一定位：
  - `facts-only / validation / shadow`
- 当前只读能力：
  - 尾盘收益
  - 午后收益
  - 日内最大回撤
  - 收盘位置
  - 多指数日内分化
- 当前业务价值：
  - 补充日线看不到的日内结构风险；
  - 支持风险解释；
  - 支持只读验证；
  - 为后续 research-only 候选提供高置信原始事实底座。
- 当前未证明的事情：
  - 尚未证明它能直接提升正式交易收益；
  - 尚未证明它适合直接进入正式 `MarketEnv` 模型或 RL 正式 observation。

## 7. 后续开发真正有用的边界

- 自动更新只代表数据补齐，不代表业务有效性通过。
- 缺失分钟数据必须显式 `missing/skipped/degraded`，不得填 0。
- 只读消费者可以继续扩展，但必须保持：
  - 不改正式交易行为；
  - 不改正式模型产物；
  - 不新建第二套数据主链。
- 若未来要进入更强消费者，必须另起专项，不得沿用本归档文档直接越级接线。

## 8. 与后续方案的关系

- `fix-rl-5.md`：
  - 研究“30 分钟指数低维事实是否值得进入 RL 候选 observation”。
  - 它建立在本数据基础设施闭环之上，但不等于本数据线已经授权进入 RL。
- `docs/archive/fix-data-1-archive.md`：
  - 负责把 `INDEX_MINUTE_30M` 放入全项目模块级数据 IO 总账。
  - 它应把本数据线读作“已接入、已日更、仍只读”的数据链，而不是正式交易行为输入。

## 9. 归档说明

- 本文档是历史实施压缩版。
- 根目录历史实施原稿已退出；本归档文档作为历史追溯入口保留。
