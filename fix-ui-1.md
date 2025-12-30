# fix-ui-1：Web UI（真实数据优先）修订记录

## 结论小结

- 本轮先按“方案A（最小入侵）”把**基础股票池（Universe）轻量/完整模式差异**做成“可观测事实”：在页面上可看到每一步过滤是否执行、为何跳过、前后数量变化。
- 当前 CandidateGeneration（候选预收敛）属于“最小实现”：本质是对 Universe 做排序+TopN 截断，**按 trader 的差异目前主要体现在 max_candidates_by_trader（数量）**，不是按 trader 特点做不同因子/策略的候选生成。
- 备份工具 tools/create_backup_v2.py --mode code 以 Git 跟踪文件为 SSOT；运行时缓存/下载数据（如 trad_data/metadata/*/cache.json）默认不纳入备份（符合“可重建项目但不备份可再生数据”的目标）。

## 背景

- 系统是炒股业务；Web UI **禁止展示假数据/模拟数据**，缺数据必须明确空态/提示，不允许“看起来像真数据”的误导。
- 用户关注“基础股票池/候选生成/交易计划”是否真实可用、是否能解释“为什么是这样”，而不是页面堆功能。

## 现状与关键事实（以代码为准）

- 轻量/完整股票池过滤逻辑：trad_data/stock_pool_manager.py 的 filter_junk_stocks(...)
  - 轻量：ST/退市风险（依赖字段存在）。
  - 完整：在轻量基础上增加（连续亏损/市值/日均成交额/最新价），依赖 data_loader 的多项能力与数据返回。
- CandidateGeneration（候选预收敛）逻辑：zservices/trading/candidate_generation_service.py
  - 评分字段默认 amount（缺列回退 float_mv，否则按 symbol 排序）。
  - 对每个 trader：按同一排序规则取 TopN；差异主要来自 request.max_candidates_by_trader。

## trad_data/metadata/*/cache.json 的定位（军师决策）

- 结论：视为**运行时缓存（不应跟踪、不进备份）**。
- 理由：
  - 内容包含 last_updated、文件扫描统计、文件列表与 modified_time，强依赖本机数据目录状态，无法作为跨机器可复现的“基线配置”。
  - 作用是**加速/记录本地数据目录扫描结果**；项目丢失后可通过重新下载/重新扫描重建。

## 工作项（P0–P2）

### P0（立刻可做，确保不误导业务）

- [x] 基础股票池页同时展示轻量/完整数量与预览（空态明确）。
- [x] 当“完整模式 == 轻量模式”时给出告警提示与排查方向。
- [x] 增加“数据能力诊断（data_loader 方法可用性）”展示。
- [x] 增加“过滤步骤诊断（可观测事实）”：逐步输出执行/跳过原因/数量变化。

### P1（解释清楚当前系统语义，避免误用）

- [x] 文档化 CandidateGeneration 的真实语义：排序+TopN（非严肃 alpha），并指出当前 per-trader 差异主要在数量上。
- [ ]（后续）若要“按 trader 特点推送不同候选池”，需要明确：每个 trader 的特征/约束、候选生成因子集合、以及落盘事实字段（用于回放与评估）。

### P2（体验与表达层优化）

- [ ]（后续）把“完整模式数据源要求”做成更易懂的中文说明（例如：需要哪些数据表/字段、缺失时哪些步骤会被跳过）。
