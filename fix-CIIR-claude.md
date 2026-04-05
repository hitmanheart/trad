# IC/IR 选股质量评估模块设计方案

> 生成日期：2026-04-04
> 状态：待用户确认后实施

---

## 一、业务目标

### 1.1 核心问题

当前项目 LGBM 选股层（v5 特征集、label_v7 标签族）有 60+ 特征，但缺乏系统性的因子有效性监控：
- 不知道哪些因子在最近 3 个月有效、哪些已失效
- 不知道模型排序分数是否真的能转化为未来收益排序优势
- RL 训练表现差时，无法区分"上游候选池没 alpha"还是"RL 决策差"

### 1.2 IC/IR 在本项目中的定位

**IC/IR 不是替代 offline_eval 的主 KPI，而是"上游预测质量解释层"。**

定位关系：
- `UnifiedTrainingEvaluator`：评估框架和总路由（不动）
- `IC/IR/AUC`：评估框架里的"预测解释子模块"（新增）
- `offline_eval / promotion_evidence`：最终业务验收层（不动）

### 1.3 三层落地目标

| 层级 | 职责 | 消费方 |
|------|------|--------|
| 第 1 层：训练产物截面排序有效性 | 按 trader、按 horizon 的 Rank IC / IR / decile spread / TopK tail risk | ML 训练 manifest、RL run manifest |
| 第 2 层：周度稳定性证据 | 滚动 4/12/24 周汇总，落盘为 SSOT | compare / promotion_evidence 只读引用 |
| 第 3 层：轻量输入（远期） | model_ic_regime / model_ic_confidence | MoE 权重微调、仓位器缩放（本期不做） |

### 1.4 本期必做 vs 不做

**必做（MVP）：**
1. 按 trader、按 horizon 的 Rank IC（Spearman）
2. IR = IC mean / IC std
3. Decile spread（十分位收益差）
4. TopK 平均收益 + 尾部亏损指标（q10 return）
5. IC positive rate（IC 为正的天数占比）
6. IC decay summary（跨 horizon 衰减特征判定）
7. 按特征族的 Rank IC（技术面/基本面/板块资金流/股票行为/市场环境，5 族）
8. 落盘为 `*_last.json` + `*_history/` SSOT
9. manifest 留痕

**应做（第二批）：**
10. 滚动 4/12/24 周稳定性汇总
11. compare / promotion_evidence 只读引用摘要
12. 人话 readout（business_readout）

**不做（明确排除）：**
- AUC 辅助诊断（第三批）
- 单特征级别 IC（60+ 特征逐个算，噪声大、成本高）
- IC 分层归因（行业中性/市值中性）
- IC/IR 直接驱动交易执行或 MoE 权重
- 把 IC/IR 塞进 PerformanceMetrics 主口径

---

## 二、关键信息（现状防脑裂）

### 2.1 已有代码盘点

| 项目 | 状态 | 位置 | 说明 |
|------|------|------|------|
| IR（信息比率） | ✅ 已实现 | `zservices/monitoring/performance/performance_utils.py` | 策略 vs 基准的超额收益/跟踪误差，非因子 IC 口径 |
| IR 字段 | ✅ 已定义 | `share/contracts/unified_evaluator_schema.py` | PerformanceMetrics 40 字段之一（`information_ratio`） |
| IC（信息系数） | ❌ 未实现 | — | 无 rank_ic / information_coefficient 代码 |
| Rank IC | ❌ 未实现 | — | 无 Spearman 截面相关计算 |
| Decile spread | ❌ 未实现 | — | 无十分位收益差计算 |
| TopK tail risk | ❌ 未实现 | — | 无 q10 return 计算 |
| stock_selection/ 子目录 | ❌ 不存在 | `zservices/` 下无此目录 | 选股代码分散在 `trading/` 和 `training/` |
| Forward return 标签 | ✅ 已实现 | `share/utils/stock_selection_supervised_features.py` | `build_forward_return_label()` / `build_open_to_open_return_label()` |
| 候选池生成 | ✅ 已实现 | `zservices/trading/candidate_generation_service.py` | `generate_candidates_by_trader()` |
| LGBM 打分 | ✅ 已实现 | `strategies/stock_selector_lgbm_ranker.py` | `score_candidates_with_lgbm_ranker()` |
| 版本锚点 SSOT | ✅ 已实现 | `share/contracts/model_version_contracts.py` | design_version / feature_set_version / label_version |

### 2.2 版本锚点当前值

```python
STOCK_SELECTION_LGBM_DESIGN_VERSION = "stock_selection_lgbm_fix_lgbm_2_v1"
STOCK_SELECTION_LGBM_FEATURE_SET_VERSION = "stock_selection_features_v5"
STOCK_SELECTION_LGBM_LABEL_FAMILY_VERSION = "label_v7"
STOCK_SELECTION_LGBM_TRAINING_PROFILE_ID = "stock_selection_lgbm_profile_18m_td84_msw_soft_v1"
```

### 2.3 分层架构约束

```
zui → zservices → zcore → zinfra
```

- 新模块放 `zservices/trading/`（与现有选股服务同层）
- 契约类型放 `share/contracts/`
- 禁止 `strategies.ai_traders` 导入核心层
- DI 注册通过 `zservices/bootstrap/service_registration.py` 或 `bootstrap_app_services.py`
- `share.di` 和 `zinfra.di.service_locator` 已退役，禁止使用

### 2.4 证据链现有模式

所有正式/半正式证据遵循：
- `runtime_data/*_last.json`：最新快照（SSOT）
- `runtime_data/*_history/`：历史记录
- manifest 留痕：训练产物写入 `runtime_data/training_runs/<run_id>/manifest.json`

### 2.5 RL 与 LGBM 的交互关系

```
LGBM 选股（截面排序）→ candidate_symbols_by_trader → RL 训练（时间序列决策）
                                                        ↓
                                                   trading_plan
```

- LGBM 负责"买卖哪些"（初筛），RL 负责"何时买卖"（动态决策）
- 两者通过 `candidate_symbols_by_trader` 解耦
- IC/IR 评估的是 LGBM 排序分数的预测力，不直接评估 RL

### 2.6 Trader 类型与推荐 Horizon

| Trader | 风格 | 标签族 | 主 Horizon | 辅 Horizon |
|--------|------|--------|-----------|-----------|
| stable | 质量守护 | quality_guard_v2 | 20d, 60d | 10d |
| trend | 趋势保留 | trend_retention_v2 | 10d, 20d | 60d |
| opportunistic | 非对称进攻 | asymmetric_offense_v2 | 5d, 10d | — |
| explorer | 结构修复 | structural_repair_v1 | 5d, 10d | — |

### 2.7 红线层约束

IC/IR 计算属于**离线评估**，必须遵守红线层规则：
- 必须只读本地落盘行情 SSOT
- 使用 `get_local_unified_data_manager()`
- 禁止触网
- 必须确定性可回放

---

## 三、架构设计

### 3.1 总体架构图

```
LGBM 打分/训练输出
  │
  ├── 候选池 + 分数快照（已有）
  │
  ▼
iter_ssot_cross_section_ranker_groups()（已有，主数据源）
  │
  ├── as_of_date + symbols + X（特征矩阵）+ y（forward return 标签）
  ├── model.predict(X) → scores
  │
  ▼
StockSelectionQualityService（新增）
  │
  ├── Rank IC / IR（按 trader × horizon）
  ├── Decile spread
  ├── TopK avg return + q10 return
  ├── IC positive rate
  ├── IC decay summary（跨 horizon 衰减判定）
  └── 特征族 IC（5 族：技术面/基本面/板块资金流/股票行为/市场环境）
  │
  ▼
runtime_data/stock_selection_quality_last.json（新增 SSOT）
  │
  ├── LGBM manifest 引用（新增字段）
  ├── RL manifest 引用（新增字段：upstream_candidate_quality_summary）
  ├── compare / promotion_evidence 摘要引用（第二批）
  └── UI 读板引用（第二批）
```

### 3.1.1 数据输入路径

**主路径（推荐）**：通过 `iter_ssot_cross_section_ranker_groups()` 从本地 SSOT 重建历史截面。该函数已能 yield 每个交易日的 `X`（特征矩阵）、`y`（forward return 标签）、`symbols`（候选池），只需 `model.predict(X)` 即可得到分数。优势：数据完整、口径一致、不依赖历史快照是否落盘。

**辅助路径**：从 `runtime_data/stock_selection_history/` 读取已落盘的历史选股分数快照。优势：速度快、无需重新推理。劣势：快照可能不完整、分数口径可能跨模型版本。

**版本一致性约束**：评估窗口内只使用同一 `design_version` 的数据。如果窗口跨越模型版本变更，在输出 metadata 中标注 `version_change_dates` 列表，并在 business_readout 中提示。

### 3.2 新增文件清单

| 文件路径 | 层级 | 职责 |
|---------|------|------|
| `share/contracts/stock_selection_quality_contracts.py` | share | IC/IR 数据契约（dataclass 定义） |
| `zservices/trading/stock_selection_quality_service.py` | zservices | 核心计算服务：Rank IC、IR、decile spread、TopK 指标 |
| `zservices/trading/stock_selection_quality_readout.py` | zservices | 人话摘要生成（第二批） |
| `tools/run_stock_selection_quality_once.py` | tools | CLI 单次计算入口 |
| `tests/unit/test_stock_selection_quality_service.py` | tests | 单元测试 |
| `tests/unit/test_stock_selection_quality_contracts.py` | tests | 契约测试 |
| `tests/integration/test_stock_selection_quality_integration.py` | tests | 集成测试（读真实 SSOT 数据） |

### 3.3 不修改的文件（明确边界）

| 文件 | 原因 |
|------|------|
| `share/contracts/unified_evaluator_schema.py` | 不污染 PerformanceMetrics 主口径 |
| `zservices/trading/trading_plan_offline_evaluation_service.py` | 不改真钱验收链路 |
| `strategies/stock_selector_lgbm_ranker.py` | 不改打分逻辑，仅在 manifest 层引用 |
| `zservices/trading/trading_plan_generation_service.py` | 不改计划生成主链 |

### 3.4 轻量修改的文件

| 文件 | 修改内容 |
|------|---------|
| `zservices/training/lgbm_training_runtime.py` | 训练完成后调用 quality service，将 IC/IR 摘要写入 manifest.metadata |
| `zservices/training/rl_training_runtime.py` | manifest 中新增 `upstream_candidate_quality_summary` 字段（引用已落盘的 quality SSOT） |
| `zservices/bootstrap/service_registration.py` | 注册 StockSelectionQualityService 到 DI 容器 |
| `share/contracts/model_version_contracts.py` | 新增 `STOCK_SELECTION_QUALITY_SCHEMA_VERSION` 常量 |

---

## 四、数据契约设计

### 4.1 核心数据结构

```python
# share/contracts/stock_selection_quality_contracts.py

@dataclass
class HorizonICMetrics:
    """单个 horizon 的 IC 指标"""
    horizon_days: int           # 5 / 10 / 20 / 60
    ic_mean: float              # Rank IC 均值
    ic_std: float               # Rank IC 标准差
    ic_ir: float                # IC IR = ic_mean / ic_std
    ic_positive_rate: float     # IC > 0 的天数占比
    ic_nonzero_coverage: float  # 有效计算天数占比（排除候选池过小的天）
    sample_days: int            # 参与计算的天数

@dataclass
class DecileSpreadMetrics:
    """十分位收益差指标"""
    horizon_days: int
    top_decile_avg_return: float    # 第 1 十分位平均收益
    bottom_decile_avg_return: float # 第 10 十分位平均收益
    spread: float                   # top - bottom
    monotonicity_score: float       # 十分位收益单调性（Spearman of decile rank vs avg return）

@dataclass
class TopKQualityMetrics:
    """TopK 命中质量指标"""
    horizon_days: int
    k: int                          # TopK 的 K 值
    avg_return: float               # TopK 平均收益
    positive_rate: float            # TopK 中正收益占比
    q10_return: float               # TopK 中第 10 百分位收益（尾部亏损）
    max_loss: float                 # TopK 中最大单票亏损

@dataclass
class CandidatePoolStats:
    """候选池统计"""
    avg_candidate_count: float      # 平均每日候选数量
    min_candidate_count: int        # 最小单日候选数量
    max_candidate_count: int        # 最大单日候选数量
    coverage_days: int              # 有效覆盖天数
    total_window_days: int          # 窗口总交易日数

@dataclass
class FeatureGroupICMetrics:
    """特征族 IC 指标（按特征族分组的预测力）"""
    group_name: str                 # "technical" / "fundamental" / "sector_flow" / "stock_behavior" / "market_env"
    feature_count: int              # 该族包含的特征数量
    horizon_days: int
    ic_mean: float                  # 该族特征子集的 Rank IC 均值
    ic_ir: float                    # 该族特征子集的 IC IR
    ic_positive_rate: float         # IC > 0 的天数占比

@dataclass
class TraderQualitySnapshot:
    """单个 trader 的质量快照"""
    trader_type: str                                    # stable / trend / opportunistic / explorer
    candidate_pool_stats: CandidatePoolStats            # 候选池统计（强类型）
    rank_ic: dict[str, HorizonICMetrics]                # key = "5d" / "10d" / "20d" / "60d"
    decile_spread: dict[str, DecileSpreadMetrics]
    topk_quality: dict[str, TopKQualityMetrics]
    feature_group_ic: dict[str, FeatureGroupICMetrics]  # key = "technical" / "fundamental" / ...
    ic_decay_summary: str                               # "short_term_dominant" / "mid_term_dominant" / "flat" / "no_signal"
    regime: str                                         # "strong" / "usable" / "weak" / "broken"

@dataclass
class StockSelectionQualitySnapshot:
    """选股质量评估完整快照（SSOT 落盘单元）"""
    schema_version: str             # "stock_selection_quality_v1"
    run_id: str
    generated_at: str               # ISO 8601 UTC
    as_of_date: str                 # 评估基准日
    window_start: str               # 评估窗口起始
    window_end: str                 # 评估窗口结束
    design_version: str             # 对齐 LGBM 版本锚点
    feature_set_version: str
    label_family_version: str
    training_profile_id: str
    by_trader: dict[str, TraderQualitySnapshot]
    business_readout: str           # 人话摘要（第二批填充，初期为空）
    metadata: dict                  # 扩展字段（含 version_change_dates 等）
```

### 4.2 落盘路径

```
runtime_data/
├── stock_selection_quality_last.json                    # 最新快照 SSOT
├── stock_selection_quality_history/                     # 历史记录
│   ├── 2026-04-04_<run_id>_stock_selection_quality.json
│   └── ...
└── stock_selection_quality_rollup_last.json             # 滚动汇总（第二批）
```

### 4.3 Manifest 扩展字段

LGBM 训练 manifest 新增：
```json
{
  "metadata": {
    "ic_ir_summary": {
      "schema_version": "stock_selection_quality_v1",
      "source_run_id": "sq_20260404_xxxx",
      "stable": {
        "rank_ic_20d_mean": 0.034,
        "rank_ic_20d_ir": 0.41,
        "decile_spread_20d": 0.057,
        "topk10_avg_return_20d": 0.031,
        "ic_decay_summary": "mid_term_dominant",
        "feature_group_ic_20d": {
          "technical": 0.028,
          "fundamental": 0.015,
          "sector_flow": 0.022,
          "stock_behavior": 0.009,
          "market_env": 0.018
        },
        "regime": "usable"
      }
    }
  }
}
```

RL 训练 manifest 新增：
```json
{
  "metadata": {
    "upstream_candidate_quality_summary": {
      "source": "stock_selection_quality_last.json",
      "source_run_id": "sq_20260404_xxxx",
      "stable_20d_ir": 0.41,
      "stable_regime": "usable"
    }
  }
}
```

---

## 五、核心算法设计

### 5.1 Rank IC 计算

```python
def compute_daily_rank_ic(
    scores: pd.Series,          # 模型打分（截面）
    forward_returns: pd.Series, # 未来 h 天收益（截面）
) -> float:
    """单日截面 Rank IC = Spearman(score, forward_return_h)"""
    # 要求：同一 as_of_date 的候选池截面
    # 最小样本量：>= 20 只股票，否则返回 NaN
    return scores.rank().corr(forward_returns.rank(), method='spearman')
```

计算范围：基于**真实候选池**（candidate_pool），不是全市场。

### 5.2 IR 计算

```python
ic_mean = daily_ic_series.mean()
ic_std = daily_ic_series.std()
ic_ir = ic_mean / ic_std if ic_std > 0 else 0.0
ic_positive_rate = (daily_ic_series > 0).mean()
```

### 5.3 Decile Spread 计算

```python
def compute_decile_spread(scores, forward_returns, n_quantiles=10):
    """十分位收益差"""
    quantile_labels = pd.qcut(scores, n_quantiles, labels=False, duplicates='drop')
    decile_returns = forward_returns.groupby(quantile_labels).mean()
    spread = decile_returns.iloc[-1] - decile_returns.iloc[0]  # top - bottom
    # 单调性：decile rank vs avg return 的 Spearman
    monotonicity = decile_returns.rank().corr(pd.Series(range(len(decile_returns))).rank())
    return spread, monotonicity
```

### 5.4 TopK 质量计算

```python
def compute_topk_quality(scores, forward_returns, k=10):
    """TopK 命中质量"""
    topk_mask = scores.rank(ascending=False) <= k
    topk_returns = forward_returns[topk_mask]
    return {
        'avg_return': topk_returns.mean(),
        'positive_rate': (topk_returns > 0).mean(),
        'q10_return': topk_returns.quantile(0.10),
        'max_loss': topk_returns.min(),
    }
```

### 5.5 Regime 判定

```python
def judge_regime(ic_ir_20d: float) -> str:
    if ic_ir_20d >= 0.5:
        return "strong"
    elif ic_ir_20d >= 0.2:
        return "usable"
    elif ic_ir_20d >= 0.0:
        return "weak"
    else:
        return "broken"
```

### 5.6 IC Decay Summary 判定

```python
def judge_ic_decay(rank_ic_by_horizon: dict[str, HorizonICMetrics]) -> str:
    """根据不同 horizon 的 IC 衰减特征判定模型预测力的时间结构"""
    ics = {}
    for key, m in rank_ic_by_horizon.items():
        if m.sample_days >= 20:
            ics[m.horizon_days] = m.ic_mean

    if not ics:
        return "no_signal"

    short = max(ics.get(5, 0), ics.get(10, 0))   # 短期最强
    mid = max(ics.get(20, 0), ics.get(60, 0))     # 中期最强

    if short <= 0 and mid <= 0:
        return "no_signal"
    elif short > mid * 1.5:
        return "short_term_dominant"   # 短期灵、长期塌
    elif mid > short * 1.5:
        return "mid_term_dominant"     # 短期一般、中期更稳
    else:
        return "flat"                  # 各 horizon 差不多
```

### 5.7 特征族 IC 计算

```python
# 特征族定义（与 v5 特征集对齐）
FEATURE_GROUPS = {
    "technical": ["ma5", "ma10", "ma20", "ma60", "macd", "rsi14", ...],      # 量价/技术指标
    "fundamental": ["pe_ttm", "pb", "ps_ttm", "roe", "gross_margin", ...],   # 基本面/估值
    "sector_flow": ["sector_pct_change", "industry_net_amount", ...],         # 板块/资金流
    "stock_behavior": ["amplitude_mean_20d", "crash_tail_ratio_20d", ...],    # 股票行为
    "market_env": ["market_environment_code", "market_env_confidence", ...],  # 市场环境
}

def compute_feature_group_ic(
    X: pd.DataFrame,           # 特征矩阵（截面）
    forward_returns: pd.Series,
    feature_groups: dict[str, list[str]],
    horizon_days: int,
) -> dict[str, FeatureGroupICMetrics]:
    """按特征族计算 Rank IC：对每族特征取均值作为该族的综合信号"""
    results = {}
    for group_name, cols in feature_groups.items():
        available_cols = [c for c in cols if c in X.columns]
        if len(available_cols) < 2:
            continue
        # 族内特征标准化后取均值作为综合信号
        group_signal = X[available_cols].apply(lambda s: s.rank()).mean(axis=1)
        ic = group_signal.corr(forward_returns.rank(), method='spearman')
        results[group_name] = FeatureGroupICMetrics(
            group_name=group_name,
            feature_count=len(available_cols),
            horizon_days=horizon_days,
            ic_mean=ic,  # 单日 IC，汇总时再算 mean/ir
            ic_ir=0.0,   # 汇总时填充
            ic_positive_rate=0.0,  # 汇总时填充
        )
    return results
```

### 5.8 数据来源

| 数据 | 来源 | 说明 |
|------|------|------|
| 模型分数 | `model.predict(X)` via SSOT 数据集服务 | 主路径：`iter_ssot_cross_section_ranker_groups()` yield 的 X 矩阵 |
| Forward return | `y` via SSOT 数据集服务 | 已按 open-to-open 含成本口径计算 |
| 候选池 | `symbols` via SSOT 数据集服务 | 已过滤可交易性 |
| 特征矩阵 | `X` via SSOT 数据集服务 | 用于特征族 IC 计算 |
| 交易日历 | `trad_data/unified/trading_calendar.csv` | SSOT |
| 市场环境 | `market_env_daily_facts_last.json` | 用于 regime 切片（第二批） |

---

## 六、工作阶段与工作项

### 阶段 1：契约与基础设施（预计 1-2 个工作项）

| # | 工作项 | 状态 | 说明 |
|---|--------|------|------|
| 1.1 | 创建 `share/contracts/stock_selection_quality_contracts.py` | ⬜ 待做 | 定义所有 dataclass |
| 1.2 | 在 `share/contracts/model_version_contracts.py` 新增 `STOCK_SELECTION_QUALITY_SCHEMA_VERSION = "stock_selection_quality_v1"` | ⬜ 待做 | 版本锚点 |
| 1.3 | 创建 `tests/unit/test_stock_selection_quality_contracts.py` | ⬜ 待做 | 契约序列化/反序列化测试 |

### 阶段 2：核心计算服务（主体工作）

| # | 工作项 | 状态 | 说明 |
|---|--------|------|------|
| 2.1 | 创建 `zservices/trading/stock_selection_quality_service.py` | ⬜ 待做 | 核心服务：IC/IR/decile/TopK/特征族 IC 计算 |
| 2.2 | 实现 `compute_daily_rank_ic()` | ⬜ 待做 | Spearman 截面相关 |
| 2.3 | 实现 `compute_horizon_ic_summary()` | ⬜ 待做 | 按 horizon 汇总 IC mean/std/IR/positive_rate |
| 2.4 | 实现 `compute_decile_spread()` | ⬜ 待做 | 十分位收益差 + 单调性 |
| 2.5 | 实现 `compute_topk_quality()` | ⬜ 待做 | TopK avg return / positive rate / q10 / max loss |
| 2.6 | 实现 `compute_feature_group_ic()` | ⬜ 待做 | 按 5 个特征族分别算 Rank IC（技术面/基本面/板块资金流/股票行为/市场环境） |
| 2.7 | 实现 `judge_ic_decay()` | ⬜ 待做 | 跨 horizon IC 衰减特征判定 |
| 2.8 | 实现 `evaluate_trader_quality()` | ⬜ 待做 | 单 trader 全 horizon 评估，输出 TraderQualitySnapshot |
| 2.9 | 实现 `evaluate_all_traders()` | ⬜ 待做 | 遍历所有 trader，输出 StockSelectionQualitySnapshot |
| 2.10 | 实现 SSOT 落盘（`*_last.json` + `*_history/`） | ⬜ 待做 | 遵循项目现有证据链模式 |
| 2.11 | 创建 `tests/unit/test_stock_selection_quality_service.py` | ⬜ 待做 | 用合成数据测试所有计算函数（含特征族 IC、IC decay） |

### 阶段 3：DI 注册与集成

| # | 工作项 | 状态 | 说明 |
|---|--------|------|------|
| 3.1 | 在 `zservices/bootstrap/service_registration.py` 注册服务 | ⬜ 待做 | SINGLETON 作用域 |
| 3.2 | 创建 `tools/run_stock_selection_quality_once.py` | ⬜ 待做 | CLI 单次计算入口 |
| 3.3 | 集成测试 `tests/integration/test_stock_selection_quality_integration.py` | ⬜ 待做 | 读真实 SSOT 数据端到端验证 |

### 阶段 4：Manifest 集成

| # | 工作项 | 状态 | 说明 |
|---|--------|------|------|
| 4.1 | 修改 `lgbm_training_runtime.py`：训练完成后写入 `ic_ir_summary` | ⬜ 待做 | 轻量修改，仅在 manifest metadata 追加 |
| 4.2 | 修改 `rl_training_runtime.py`：manifest 引用 `upstream_candidate_quality_summary` | ⬜ 待做 | 只读引用已落盘 SSOT |
| 4.3 | 补充相关测试 | ⬜ 待做 | 验证 manifest 新字段不破坏现有结构 |

### 阶段 5：第二批增强（可选，独立迭代）

| # | 工作项 | 状态 | 说明 |
|---|--------|------|------|
| 5.1 | 实现滚动 4/12/24 周汇总 → `stock_selection_quality_rollup_last.json` | ⬜ 待做 | — |
| 5.2 | 创建 `stock_selection_quality_readout.py`：人话摘要 | ⬜ 待做 | — |
| 5.3 | compare / promotion_evidence 引用 `upstream_signal_quality_summary` | ⬜ 待做 | 只读引用，不重算 |
| 5.4 | 按 market_regime 切片的 IC（牛/熊/震荡） | ⬜ 待做 | — |

---

## 七、测试策略

### 7.1 单元测试

**`tests/unit/test_stock_selection_quality_contracts.py`：**
- 所有 dataclass 的序列化/反序列化
- schema_version 一致性
- 边界值（空 trader、零样本）

**`tests/unit/test_stock_selection_quality_service.py`：**
- `compute_daily_rank_ic()`：用已知相关性的合成数据验证
  - 完美正相关 → IC ≈ 1.0
  - 完美负相关 → IC ≈ -1.0
  - 随机数据 → IC ≈ 0.0
  - 样本量 < 20 → 返回 NaN
- `compute_decile_spread()`：用线性分数验证 spread > 0、monotonicity ≈ 1.0
- `compute_topk_quality()`：用已知排序验证 avg_return、q10
- `compute_feature_group_ic()`：
  - 某族特征与 forward return 强相关 → 该族 IC 显著 > 0
  - 某族特征为纯噪声 → 该族 IC ≈ 0
  - 特征列缺失 < 2 → 该族跳过不报错
- `judge_ic_decay()`：
  - 短期 IC 远大于中期 → "short_term_dominant"
  - 中期 IC 远大于短期 → "mid_term_dominant"
  - 各 horizon 接近 → "flat"
  - 全部无效 → "no_signal"
- `judge_regime()`：边界值测试
- SSOT 落盘：验证文件路径、JSON 结构

### 7.2 集成测试

**`tests/integration/test_stock_selection_quality_integration.py`：**
- 从真实 SSOT 数据集重建候选池 + 分数
- 端到端计算 IC/IR
- 验证落盘文件可被后续流程读取
- 标记 `@pytest.mark.integration`

### 7.3 回归防护

- 现有测试不应因新增模块而失败
- `lgbm_training_runtime.py` 的修改需验证：manifest 新字段为可选，旧 manifest 仍可解析
- `rl_training_runtime.py` 的修改需验证：缺少 quality SSOT 时优雅降级（记录 warning，不阻塞训练）

---

## 八、废弃代码与清理

### 8.1 本次无需废弃的代码

经调研，当前项目中：
- `performance_utils.py` 中的 `calculate_information_ratio()` 是策略级 IR（超额收益/跟踪误差），与因子 IC/IR 是不同口径，**不冲突、不废弃**
- `PerformanceMetrics.information_ratio` 字段保持不变
- 无已有的 IC 相关代码需要清理

### 8.2 需要关注的潜在冗余

| 文件 | 状态 | 建议 |
|------|------|------|
| `strategies/ai_traders/fund_data_training_engine.py` 中的 `calculate_dynamic_ir_target()` | 历史遗留，不在正式主链 | 本次不动，但标记为潜在清理对象 |
| `indicators/training_utils_adapter.py` 中的 `calculate_information_ratio()` | 适配器，与 performance_utils 重复 | 本次不动，后续统一清理 |

### 8.3 123ICIR 对话文档

实施完成后，以下文件可安全删除（纯对话记录，设计已固化到本文档）：
- `123ICIR-0.md`
- `123ICIR-1.md`
- `123ICIR-2.md`
- `123ICIR-3.md`
- `123ICIR-4.md`

> ⚠ 删除需用户确认

---

## 九、风险与注意事项

### 9.1 数据可用性风险

- IC 计算需要历史选股分数 + 对应的 forward return
- 如果历史选股快照不完整，需从 SSOT 数据集重建（通过 `stock_selection_lgbm_ranker_ssot_dataset_service.py`）
- 首次运行可能需要较长时间重建历史窗口

### 9.2 最小样本量

- 单日截面：候选池 < 20 只股票时，IC 不可靠，标记为 NaN
- 时间窗口：< 20 个有效交易日时，IR 不可靠，标记为 NaN
- Decile spread：候选池 < 30 只时，十分位划分不稳定

### 9.3 前视偏差防护

- Forward return 必须使用 T+1 open 口径（与现有标签一致）
- IC 计算的 as_of_date 必须严格对齐选股日期
- 禁止使用未来数据构造特征或分数

### 9.4 性能考量

- IC 计算是纯 pandas 操作，单次评估（6 个月窗口 × 4 trader × 4 horizon）预计 < 30 秒
- 不需要 GPU 或大内存
- 可在容器内运行

---

## 十、实施顺序建议

```
阶段 1（契约）→ 阶段 2（核心服务）→ 阶段 3（DI + CLI）→ 阶段 4（Manifest 集成）
                                                                    ↓
                                                              首次端到端验证
                                                                    ↓
                                                         阶段 5（第二批增强，独立迭代）
```

每个阶段完成后运行 `make smoke` 确认不破坏现有功能，阶段 2 完成后运行完整 `pytest -q` 确认覆盖率。

---

## 十一、设计原则（与对话文档一致）

1. **不替代统一评估模块**：只做扩展层
2. **不替代 offline_eval**：真钱验收仍看收益/回撤/换手等正式链路
3. **不新建第二套证据体系**：复用 `*_last.json` + `*_history/` + manifest
4. **解释优先于控制**：先回答"为什么好/为什么差"，再考虑接入训练控制
5. **基于真实候选池**：IC 在候选池上算，不是全市场
6. **按 trader 分开算**：不混成一个总 IC
7. **Facts-only**：缺数据 fail-fast，不模拟不假设
