# Tushare数据字段匹配情况报告

## 概述
本报告对比了各AI角色代码中使用的数据字段与`tushare_data_allocation_plan.md`中计划的一致性情况。

## 详细匹配情况

### 1. 市场环境判断器 (market_env_judge.py)
**计划中指定的API及字段**：
- index_daily: ts_code, trade_date, open, high, low, close, vol, amount
- concept: code, name, src
- daily: ts_code, trade_date, close, pct_chg

**代码中实际使用的字段**：
- trade_date, pct_chg, vol, heat_score, ma_short, ma_long, macd等
- 使用了index_daily、concept、macro、industry等类型数据

**匹配情况**：
- 基本匹配计划中的index_daily和concept数据
- 额外使用了macro和industry数据，计划中未明确提及
- 字段使用合理，符合计划要求

### 2. 趋势交易员 (trader_trend.py)
**计划中指定的API及字段**：
- daily: ts_code, trade_date, open, high, low, close, vol, amount
- 技术指标：sma_20, bb_mid, bb_std, bb_upper, bb_lower, ema12, ema26, macd, rsi

**代码中实际使用的字段**：
- 通过akshare获取open, high, low, close, volume字段
- 计算技术指标：sma_20, bb_upper, bb_lower, macd, rsi等

**匹配情况**：
- 数据字段基本匹配，但使用了akshare而非Tushare API
- 技术指标计算符合计划要求
- **问题**：未使用Tushare API，与计划不符

### 3. 机会型交易员 (trader_opportunistic.py)
**计划中指定的API及字段**：
- 基础数据：daily字段
- 市场情绪数据：市场环境判断器结果
- 资金流数据：ggt_daily, hsgt_top10

**代码中实际使用的字段**：
- close, volume, pct_chg, in_flow, out_flow, market_cap等
- 通过DataLoader获取数据

**匹配情况**：
- 字段使用与计划部分匹配
- **问题**：未明确使用Tushare API，而是通过DataLoader获取数据
- 资金流相关字段使用符合计划要求

### 4. 稳定型交易员 (trader_stable.py)
**计划中指定的API及字段**：
- 计划中未明确提及该交易员

**代码中实际使用的字段**：
- 通过akshare获取open, high, low, close, volume字段
- 计算技术指标：ma5, ma10, ma20, ma60, macd, rsi14等

**匹配情况**：
- **问题**：未使用Tushare API，与整体计划不符
- 技术指标计算丰富，但数据源不符合要求

## 共性问题
1. 部分交易员使用akshare而非Tushare API获取数据，与计划不符
2. 部分代码中使用的数据类型(如macro、industry)在计划中未明确提及
3. 计划中提到的一些API接口和字段在代码中未充分利用
