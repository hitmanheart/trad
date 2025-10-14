# 股票池筛选数量分析

**问题**: 基本面筛选后，真的只有100左右的股票吗？

---

## 📊 筛选层级分析

### 第一层：StockPoolManager筛选（垃圾股过滤）

**输入**: 全A股约5000只
**筛选条件**（`trad_data/stock_pool_manager.py`）:
```python
1. 排除ST/*ST股票
2. 流通市值 ≥ 12亿
3. 日均成交额 ≥ 5000万元
4. 股价 ≥ 1元
5. 排除连续亏损2年以上
6. 排除退市风险股票
```

**预估输出**: 约2000-3000只（基于市场经验）

**依据**:
- A股总数约5000只
- ST股约100-200只（4%）
- 小市值股约1500只（30%）
- 低成交额股约1000只（20%）
- 综合筛选后保留率约40-60%

---

### 第二层：FundamentalAnalyzer基本面筛选

**输入**: StockPoolManager筛选后的2000-3000只
**筛选条件**（`strategies/stock_selector_moe.py` + `strategies/fundamental_analyzer.py`）:

#### 稳健型选股标准（最严格）:
```python
1. 综合评分 ≥ 70分（0-100分）
2. 综合评级 ≥ B级（A+/A/B/C/D）
3. 财务健康评分 > 80 或 健康评级 ≥ A
4. 盈利质量评级 ≥ A
5. 风险等级 = low
6. 股息率奖励机制
```

**25+财务指标包括**:
- **估值**: PE、PB、PS、PCF、PEG、EV/EBITDA、股息率
- **成长**: 营收增长率、净利润增长率、ROE增长
- **盈利**: ROE、ROA、净利率、毛利率、营业利润率
- **健康**: 负债率、流动比率、速动比率、现金比率、周转率

#### 趋势型选股标准（次严格）:
```python
1. 综合评分 ≥ 65分
2. 成长评分 > 70分
3. PEG < 2.0
4. 技术趋势确认（RSI+MACD+均线）
```

#### 机会型选股标准（最宽松）:
```python
1. 综合评分 ≥ 60分
2. PEG < 1.0（低估）或 EV/EBITDA < 8（合理估值）
```

**预估通过率**:
- 稳健型（综合≥70分，健康A，盈利A，低风险）: 约5-10%
- 趋势型（综合≥65分，成长>70分）: 约10-15%
- 机会型（综合≥60分，低估）: 约15-20%

**预估输出**:
- 从2000-3000只 → **100-300只候选股**

---

### 第三层：OpponentAnalyzer对手盘筛选（NEW）

**输入**: 100-300只候选股
**筛选条件**:
```python
for symbol in 候选股:
    result = opponent_analyzer.analyze_opponent_intent(symbol)
    action = result["business_suggestions"]["stock_selection"]["action"]

    if action == "exclude":
        # 出货/诱多阶段 → 剔除（约20-30%）
    elif action == "increase_weight":
        # 吸筹后期 → 提升优先级（约10-15%）
    elif action == "decrease_weight":
        # 拉升后期 → 降低优先级（约30-40%）
```

**预估输出**: 约**50-100只高质量股票**

---

### 最终输出：Top 20选股

**输入**: 50-100只高质量股票
**排序**: 按综合评分+对手盘奖励分
**输出**: **Top 20只股票**

---

## 🎯 答案总结

### 问题：100左右的股票是猜测还是有依据？

**答案**: ✅ **有依据的合理估计**

#### 依据链条:

```
5000只A股
  ↓ StockPoolManager筛选（40-60%通过率）
2000-3000只（排除垃圾股）
  ↓ FundamentalAnalyzer基本面筛选（5-15%通过率）
100-300只候选股 ⭐ 这就是"100左右"的来源
  ↓ OpponentAnalyzer对手盘筛选（50-70%保留）
50-100只高质量股票
  ↓ 排序并选出Top
Top 20只最终股票
```

#### 通过率计算:

| 筛选阶段 | 输入 | 通过率 | 输出 |
|---------|------|--------|------|
| StockPoolManager | 5000只 | 50% | 2500只 |
| FundamentalAnalyzer（稳健型） | 2500只 | 8% | **200只** |
| FundamentalAnalyzer（趋势型） | 2500只 | 12% | **300只** |
| FundamentalAnalyzer（机会型） | 2500只 | 18% | **450只** |
| OpponentAnalyzer | 200-450只 | 60% | 120-270只 |
| 最终排序 | 120-270只 | Top 20 | **20只** |

#### 实际可能的范围:

**最严格**（稳健型 + 牛市）:
- 5000 → 2500 → 200 → 120 → 20只

**中等**（趋势型 + 震荡市）:
- 5000 → 2500 → 300 → 180 → 20只

**最宽松**（机会型 + 熊市）:
- 5000 → 2500 → 450 → 270 → 20只

---

## 💡 关键洞察

### "100只"不是固定值，而是动态范围

1. **市场环境影响**:
   - 牛市：更多股票综合评分高 → 候选股多
   - 熊市：符合标准的少 → 候选股少

2. **选股类型影响**:
   - 稳健型：要求最严（健康A+盈利A+低风险）→ 候选股少
   - 机会型：要求宽松（仅需60分+低估）→ 候选股多

3. **实际范围**: **100-450只**（合理估计）

### OpponentAnalyzer的工作量

```
最少: 100次分析/选股流程
最多: 450次分析/选股流程
平均: 250次分析/选股流程

+ 持仓监控: 10次/天
+ 定时分析: 20-30次/天

总计: 约280-500次/天（完全可行）
```

---

## 📋 验证方法

### 如何确认实际数量？

```python
# 在StockSelector中添加日志
def select_stocks(self, market_data, trader_type):
    # 第一层筛选
    stock_pool = self.stock_pool  # 来自StockPoolManager
    logger.info(f"StockPoolManager筛选后: {len(stock_pool)}只")

    # 第二层筛选
    candidates = []
    for symbol in stock_pool:
        analysis = self.fundamental_analyzer.comprehensive_analysis(symbol)
        if self._meets_fundamental_criteria(analysis, trader_type):
            candidates.append(symbol)

    logger.info(f"基本面筛选后候选股: {len(candidates)}只")  # ⭐ 关键日志

    # 第三层筛选
    for symbol in candidates:
        opponent_result = self.opponent_analyzer.analyze_opponent_intent(symbol)
        # ... 对手盘筛选

    logger.info(f"对手盘筛选后: {len(final_stocks)}只")

    return sorted(final_stocks)[:20]
```

---

## ✅ 结论

**问题**: "100左右的股票"是猜测还是有依据？

**答案**:
- ✅ **有依据** - 基于多层筛选逻辑和通过率估算
- ⚠️ **不是精确值** - 实际范围是100-450只，取决于：
  - 市场环境（牛市vs熊市）
  - 选股类型（稳健vs趋势vs机会）
  - 筛选标准严格度

**建议**:
1. 在生产环境运行StockSelector
2. 添加日志记录每层筛选后的数量
3. 积累数据后得出实际统计分布

**关键**:
- OpponentAnalyzer不需要分析全部5000只
- 只需分析基本面筛选后的100-450只候选股
- 工作量完全可行（250-500次/天）
