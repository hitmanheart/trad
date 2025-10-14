# AI角色协作机制与数据流转分析

> 本文档分析系统中AI角色之间的协作机制、数据交互方式和Pipeline设计

## 一、当前协作流程

### 1.1 完整交易决策流程

```
┌─────────────────────────────────────────────────────────────┐
│  Stage 1: 数据准备与环境感知                                   │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
        ┌──────────────────────────────────────┐
        │  DataLoader / UnifiedDataManager      │
        │  - 从Tushare/AkShare获取原始数据        │
        │  - 数据标准化和清洗                     │
        │  - 缓存管理                            │
        └──────────────────────────────────────┘
                              │
                              ▼
        ┌──────────────────────────────────────┐
        │  MarketEnvJudge                      │
        │  - 识别市场环境                       │
        │  - 输出：{牛市/熊市/震荡/高波/低波}     │
        └──────────────────────────────────────┘
                              │
┌─────────────────────────────────────────────────────────────┐
│  Stage 2: 选股与信号生成                                      │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
        ┌──────────────────────────────────────┐
        │  StockSelector                       │
        │  - 基于市场环境筛选股票池               │
        │  - 基本面过滤                         │
        │  - 输出：候选股票列表[100-300只]       │
        └──────────────────────────────────────┘
                              │
              ┌───────────────┴───────────────┐
              │                               │
              ▼                               ▼
     ┌────────────────┐          ┌────────────────┐
     │ TrendTrader    │          │ StableTrader   │
     │ - 趋势信号     │          │ - 稳健信号     │
     │ - 买入/卖出    │          │ - 保守策略     │
     └────────────────┘          └────────────────┘
              │                               │
              └───────────────┬───────────────┘
                              │
                              ▼
                  ┌────────────────────────┐
                  │ OpportunisticTrader    │
                  │ - 结合新闻事件         │
                  │ - 高收益机会           │
                  └────────────────────────┘
                              │
┌─────────────────────────────────────────────────────────────┐
│  Stage 3: 信号融合与仲裁                                      │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
        ┌──────────────────────────────────────┐
        │  DoubleLayerArbitrator                │
        │  Layer 1: 环境+机会评估                │
        │  - 市场环境适配性                      │
        │  - 风险收益评估                        │
        │                                       │
        │  Layer 2: 选股+风险批准                │
        │  - 多策略信号融合                      │
        │  - 仓位分配决策                        │
        │  - 输出：最终交易计划                   │
        └──────────────────────────────────────┘
                              │
┌─────────────────────────────────────────────────────────────┐
│  Stage 4: 风险控制与执行                                      │
└─────────────────────────────────────────────────────────────┘
                              │
                              ▼
        ┌──────────────────────────────────────┐
        │  RiskManager                         │
        │  - 仓位检查（总仓位、单股仓位）        │
        │  - 止损止盈检查                       │
        │  - 杠杆控制                           │
        │  - 决策：PASS / WARN / BLOCK          │
        └──────────────────────────────────────┘
                              │
                   ┌──────────┴──────────┐
                   │                     │
                   ▼(PASS)              ▼(BLOCK)
        ┌──────────────────┐    ┌──────────────┐
        │ PaperTradingVenue│    │  记录并告警   │
        │ - 模拟交易执行    │    │  不执行交易  │
        │ - 订单管理        │    └──────────────┘
        │ - T+1规则        │
        │ - 涨跌停限制      │
        └──────────────────┘
                   │
                   ▼
        ┌──────────────────────────────────────┐
        │  持仓更新 & 绩效记录                   │
        │  - 更新账户状态                        │
        │  - 记录交易历史                        │
        │  - 计算收益指标                        │
        └──────────────────────────────────────┘
```

### 1.2 数据交互接口

#### 接口1：数据层 → 分析层
```python
# DataLoader提供标准化数据
class DataOutput:
    stock_daily: pd.DataFrame      # OHLCV + 技术指标
    index_daily: pd.DataFrame      # 指数数据
    fund_data: Dict[str, pd.DataFrame]  # 资金数据
    news_data: List[Dict]          # 新闻数据
    fundamental: pd.DataFrame      # 财务数据（如果有）
```

#### 接口2：环境判断 → 选股/策略
```python
# MarketEnvJudge输出
class MarketEnvironmentOutput:
    environment: MarketEnvironment  # 市场环境类型
    confidence: float               # 置信度 [0-1]
    trend_strength: float           # 趋势强度
    volatility_level: str           # 波动水平
    regime_probability: Dict[str, float]  # 各环境概率分布
```

#### 接口3：选股 → 交易员
```python
# StockSelector输出
class StockSelectionOutput:
    symbols: List[str]              # 候选股票列表
    scores: Dict[str, float]        # 每只股票的评分
    categories: Dict[str, str]      # 股票分类（价值/成长等）
    market_cap: Dict[str, float]    # 市值信息
```

#### 接口4：交易员 → 仲裁器
```python
# Trader输出标准格式
class TraderSignal:
    symbol: str                     # 股票代码
    action: str                     # 'buy', 'sell', 'hold'
    target_position: float          # 目标仓位 [0-1]
    confidence: float               # 信号置信度
    reasoning: Dict[str, Any]       # 决策依据
    trader_type: str                # 'trend', 'stable', 'opportunistic'
```

#### 接口5：仲裁器 → 执行层
```python
# DoubleLayerArbitrator输出
class ArbitrationResult:
    final_signals: List[TradeOrder]  # 最终交易指令
    allocation: Dict[str, float]     # 资金分配
    risk_budget: Dict[str, float]    # 风险预算
    rejected_signals: List[str]      # 被拒绝的信号及原因
```

## 二、Pipeline设计分析

### 2.1 当前实现状态

#### 已实现的Pipeline组件
1. **UnifiedDataAccessService**
   - 位置：`zinfra/persistence/unified_data_access_service.py`
   - 功能：统一数据访问入口
   - 状态：✅ 已实现

2. **DataUpdateNotifier**（事件总线）
   - 位置：`core/events/data_update_notifier.py`
   - 功能：数据变更事件通知
   - 状态：✅ 已实现，但使用不充分

3. **UnifiedTrainingCoordinator**
   - 位置：`strategies/ai_traders/unified_training_coordinator.py`
   - 功能：训练任务调度
   - 状态：✅ 已实现

#### Pipeline数据流
```python
# 当前数据流动方式（直接调用）
def backtest_process():
    # 1. 数据获取
    data_manager = UnifiedDataAccessService()
    stock_data = data_manager.get_stock_data(symbols)

    # 2. 环境判断
    market_env = MarketEnvJudge().identify_market_environment(index_data)

    # 3. 选股
    candidates = StockSelector().select_stocks(
        stock_pool=all_stocks,
        market_env=market_env
    )

    # 4. 生成信号（直接调用）
    trend_signals = TrendTrader().generate_signals(candidates)
    stable_signals = StableTrader().generate_signals(candidates)
    opp_signals = OpportunisticTrader().generate_signals(candidates)

    # 5. 仲裁
    final_decision = DoubleLayerArbitrator().arbitrate(
        signals=[trend_signals, stable_signals, opp_signals],
        market_env=market_env
    )

    # 6. 风险控制
    approved = RiskManager().check(final_decision)

    # 7. 执行
    if approved:
        PaperTradingVenue().execute(final_decision)
```

### 2.2 Pipeline改进建议

> **架构决策**: 经评估，DataUpdateScheduler的DAG调度机制已满足需求，无需引入事件驱动Pipeline。详见：`docs/wanshan-20251014/TASK_9_SIMPLIFIED_ANALYSIS.md`

#### 建议1：实现数据共享缓存

```python
# 共享数据池
class SharedDataPool:
    """AI角色间共享的数据池"""

    def __init__(self):
        self._cache = {}
        self._lock = threading.RLock()

    def put(self, key: str, data: Any, ttl: int = 3600):
        """存入共享数据"""
        with self._lock:
            self._cache[key] = {
                'data': data,
                'timestamp': time.time(),
                'ttl': ttl
            }

    def get(self, key: str) -> Any:
        """获取共享数据"""
        with self._lock:
            if key in self._cache:
                item = self._cache[key]
                if time.time() - item['timestamp'] < item['ttl']:
                    return item['data']
        return None

# 使用示例
shared_pool = SharedDataPool()

# Trader A 贡献数据
shared_pool.put('market_signals', trend_signals)

# Trader B 使用数据
signals = shared_pool.get('market_signals')
```

## 三、各AI角色具体数据使用

### 3.1 TrendTrader数据使用详情

#### 输入数据
```python
{
    'stock_daily': {
        'required': ['date', 'open', 'high', 'low', 'close', 'volume'],
        'optional': ['amount', 'turnover_rate']
    },
    'index_daily': {
        'required': ['date', 'close'],
        'symbols': ['000001.SH', '399001.SZ', '399006.SZ']  # 上证、深证、创业板
    },
    'technical_indicators': {
        'computed': ['MA5', 'MA10', 'MA20', 'MA60', 'MACD', 'RSI',
                     'trend_consistency', 'trend_strength']
    }
}
```

#### 特征工程
```python
# indicators/training_adapter.py
def prepare_trend_features(data):
    """TrendTrader特征准备"""
    features = {
        # 价格特征
        'price_change': (data['close'] - data['open']) / data['open'],
        'high_low_range': (data['high'] - data['low']) / data['low'],

        # 趋势特征
        'ma_cross': (data['MA5'] > data['MA20']).astype(int),
        'trend_strength': calculate_trend_strength(data),
        'trend_consistency': calculate_trend_consistency(data),

        # 动量特征
        'rsi': calculate_rsi(data),
        'macd': calculate_macd(data),

        # 市场环境
        'market_trend': get_index_trend()
    }
    return features
```

### 3.2 StableTrader数据使用详情

#### 输入数据
```python
{
    'stock_daily': ['完整OHLCV'],
    'financial_data': {
        'required': ['roe', 'debt_ratio', 'current_ratio'],
        'optional': ['revenue_growth', 'profit_growth']
    },
    'fund_data': {
        'margin': ['融资余额', '融券余额'],
        'moneyflow': ['主力净流入']
    },
    'news_data': {
        'sentiment': ['正面/负面/中性'],
        'importance': [0-1]
    }
}
```

#### 特征工程
```python
def prepare_stable_features(data, financial, fund_data, news):
    """StableTrader特征准备"""
    features = {
        # 基本面特征
        'roe_score': normalize(financial['roe']),
        'debt_health': 1 - financial['debt_ratio'],
        'liquidity': financial['current_ratio'],

        # 稳定性特征
        'volatility': data['close'].rolling(20).std(),
        'drawdown': calculate_max_drawdown(data),
        'beta': calculate_beta(data, index_data),

        # 资金面特征
        'margin_stability': check_margin_stability(fund_data),
        'fund_flow_stable': check_fund_flow(fund_data),

        # 情绪特征
        'news_sentiment': aggregate_sentiment(news),
        'news_risk': detect_risk_news(news)
    }
    return features
```

### 3.3 OpportunisticTrader数据使用详情

#### 输入数据
```python
{
    'stock_daily': ['完整OHLCV + 高频特征'],
    'news_data': {
        'real_time': True,
        'fields': ['title', 'content', 'timestamp', 'sentiment']
    },
    'policy_data': {
        'government': ['政策发布', '行业政策'],
        'regulatory': ['监管公告']
    },
    'fund_data': {
        'moneyflow': ['实时资金流向'],
        'hsgt_flow': ['北向资金'],
        'dragon_tiger': ['龙虎榜']  # 如果可用
    },
    'market_hotspots': {
        'sector_rotation': ['板块轮动'],
        'concept_hotspot': ['概念炒作']
    }
}
```

#### 特征工程
```python
def prepare_opportunistic_features(data, news, policy, fund_data):
    """OpportunisticTrader特征准备"""
    features = {
        # 事件特征
        'news_突发': detect_breaking_news(news),
        'news_情绪突变': detect_sentiment_change(news),
        'policy_影响': evaluate_policy_impact(policy),

        # 资金特征
        'fund_surge': detect_fund_surge(fund_data),
        'smart_money': track_smart_money(fund_data),
        'retail_sentiment': estimate_retail_sentiment(fund_data),

        # 市场特征
        'volume_spike': detect_volume_anomaly(data),
        'price_momentum': calculate_momentum(data),
        'sector_strength': get_sector_relative_strength(),

        # 机会评分
        'opportunity_score': calculate_opportunity_score()
    }
    return features
```

### 3.4 数据计算与分析数据

#### 直接获取的数据
```python
DIRECT_DATA = {
    'stock_daily': 'Tushare/AkShare直接获取',
    'stock_basic': 'Tushare直接获取',
    'index_daily': 'Tushare直接获取',
    'fund_margin': 'Tushare直接获取',
    'fund_block_trade': 'Tushare直接获取',
    'fund_moneyflow': 'Tushare直接获取',
    'fund_hsgt': 'Tushare直接获取',
    'news': 'AkShare/NBS获取',
    'policy': 'NBS/政府网站获取'
}
```

#### 需要计算的数据
```python
COMPUTED_DATA = {
    # 技术指标（indicators/technical_indicators.py）
    'MA系列': 'pandas rolling mean',
    'MACD': 'EMA计算',
    'RSI': 'relative strength index',
    'Bollinger Bands': '标准差计算',
    '趋势一致性': 'calculate_trend_consistency',
    '趋势强度': 'calculate_trend_strength',

    # 财务指标（需要从财报计算）
    'ROE': '净利润 / 净资产',
    'ROA': '净利润 / 总资产',
    '负债率': '总负债 / 总资产',
    '流动比率': '流动资产 / 流动负债',
    '速动比率': '(流动资产-存货) / 流动负债',

    # 市场指标
    'Beta': '个股收益率对市场收益率的回归系数',
    '波动率': '收益率标准差',
    '最大回撤': 'max(累计收益峰值 - 当前收益)',
    '夏普比率': '(年化收益 - 无风险利率) / 年化波动率',

    # 情绪指标
    '新闻情感': 'NLP情感分析',
    '市场情绪': '涨跌家数、成交量等综合',
    '恐慌指数': 'VIX类似指标'
}
```

#### 分析输出数据
```python
ANALYSIS_OUTPUT = {
    # 环境判断输出
    'market_environment': {
        'type': 'bull/bear/sideways/high_vol/low_vol',
        'confidence': float,
        'duration': int  # 预期持续天数
    },

    # 选股输出
    'selected_stocks': {
        'symbols': List[str],
        'scores': Dict[str, float],
        'reasons': Dict[str, str]
    },

    # 信号输出
    'trading_signals': {
        'buy': List[Dict],  # [{symbol, confidence, target_pos}]
        'sell': List[Dict],
        'hold': List[Dict]
    },

    # 风险评估输出
    'risk_metrics': {
        'portfolio_risk': float,
        'var': float,  # Value at Risk
        'position_limits': Dict[str, float]
    }
}
```

## 四、数据依赖关系图

```
┌─────────────────────────────────────────────────────────────┐
│  底层数据源                                                   │
├─────────────────────────────────────────────────────────────┤
│  Tushare: 股票日线、指数、资金、财务                          │
│  AkShare: 新闻、补充数据                                      │
│  NBS: 政策数据                                                │
└──────────────┬──────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────┐
│  数据处理层                                                   │
├─────────────────────────────────────────────────────────────┤
│  DataLoader: 数据获取与标准化                                 │
│  DataProcessor: 数据清洗与质量控制                            │
│  FeatureEngineering: 技术指标计算                            │
└──────────────┬──────────────────────────────────────────────┘
               │
               ▼
┌─────────────────────────────────────────────────────────────┐
│  共享数据池 (SharedDataPool)                                 │
├─────────────────────────────────────────────────────────────┤
│  - 标准化的OHLCV数据                                          │
│  - 技术指标                                                   │
│  - 资金数据                                                   │
│  - 新闻政策数据                                               │
│  - 市场环境标签                                               │
└──────────────┬──────────────────────────────────────────────┘
               │
       ┌───────┼────────┬───────────┐
       │       │        │           │
       ▼       ▼        ▼           ▼
 ┌─────────┐ ┌──────┐ ┌──────┐ ┌─────────┐
 │ Trend   │ │Stable│ │ Opp  │ │ Market  │
 │ Trader  │ │Trader│ │Trader│ │ Env     │
 └─────────┘ └──────┘ └──────┘ └─────────┘
       │       │        │           │
       └───────┼────────┴───────────┘
               │
               ▼
      ┌─────────────────┐
      │ Arbitrator      │
      └─────────────────┘
               │
               ▼
      ┌─────────────────┐
      │ Risk Manager    │
      └─────────────────┘
               │
               ▼
      ┌─────────────────┐
      │ Execution       │
      └─────────────────┘
```

## 五、改进建议总结

### 5.1 短期改进（P0）
1. ✅ **优化数据缓存**：提升元数据缓存命中率
2. ✅ **补充财务数据**：完善财务数据元数据管理
3. ⚠️ **实现SharedDataPool**：避免重复计算
4. ✅ **DAG任务调度**：DataUpdateScheduler已实现任务依赖和自动触发

### 5.2 中期改进（P1）
1. ✅ **新增OpponentAnalyzer**：资金博弈分析（已完成）
2. ⚠️ **完善FundamentalAnalyzer**：基本面深度分析
3. ⚠️ **增强监控**：实时数据流监控

### 5.3 长期规划（P2）
1. ⚠️ **分布式Pipeline**：支持多进程并行
2. ⚠️ **实时数据流**：接入实时行情（如需要）
3. ⚠️ **ML升级**：规则系统改为ML模型
4. ⚠️ **策略组合优化**：自动化策略权重调整

---

## 参考文档
- 系统架构：`README.md`
- 数据流程：`docs/system_analysis_report.md`
- AI角色实现：`strategies/ai_traders/`
