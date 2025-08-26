import re

def get_new_content_2_2():
    return """
### 2.2 核心交易引擎：事件驱动回测框架

本部分专注于构建一个稳定、高效、可扩展的事件驱动回测框架，作为所有策略研究与实盘模拟的基础。

**工作项 (WIP):**

1.  **接口定义与核心循环:**
    -   定义 `Event` (事件)、`EventHandler` (事件处理器)、`EventQueue` (事件队列) 的核心抽象接口。
    -   实现驱动所有逻辑的 `BacktestEngine` (回测引擎) 主循环。

2.  **交易日历与时间模拟 (T+1):**
    -   集成 `trading_calendars` 库，确保所有模拟交易严格遵循国内市场的交易日历（含节假日休市）。
    -   模拟 T+1 交易结算规则，确保资金和持仓在下一个交易日才能完成交割。

3.  **滑点模型 (Slippage Model):**
    -   实现一个可配置的滑点模型 `SlippageModel` 接口。
    -   提供默认实现：固定比例滑点（例如，成交价 = 原始价 * (1 + 0.1%)）。
    -   默认参数：买入滑点 `slippage_buy=0.001`，卖出滑点 `slippage_sell=0.001`。

4.  **手续费与税费模型 (Fee Model):**
    -   实现 `FeeModel` 接口，用于计算交易成本。
    -   提供默认实现：包含佣金和印花税。
    -   默认参数：佣金 `commission_rate=0.00025` (万分之2.5)，印花税 `stamp_duty_rate=0.001` (千分之1，仅卖出时收取)。

5.  **订单类型支持 (Order Types):**
    -   至少支持 `MarketOrder` (市价单) 和 `LimitOrder` (限价单)。
    -   引擎需能正确处理不同订单类型的撮合逻辑。

6.  **涨跌停处理:**
    -   在数据层面和撮合引擎中，严格处理A股的10%（或科创板/创业板的20%）涨跌停限制。
    -   当日触及涨停价的买单无法成交，触及跌停价的卖单无法成交。

7.  **数据接入与 `DataHandler`:**
    -   设计 `DataHandler` 接口，负责向引擎提供市场数据 (OHLCV)。
    -   实现一个默认的 `InMemoryDataHandler`，用于从内存中的 `pandas.DataFrame` 读取数据。

8.  **投资组合管理 (`Portfolio`):**
    -   实现 `Portfolio` 类，负责跟踪和更新持仓 (`positions`)、现金 (`cash`)、市值 (`market_value`) 和总资产 (`total_value`)。
    -   提供 `update_fill` 方法，根据成交回报 (`FillEvent`) 更新持仓和现金。

9.  **策略接口 (`Strategy`):**
    -   定义 `Strategy` 基类，包含 `calculate_signals` 方法，该方法接收 `MarketEvent` 并生成 `SignalEvent`。
    -   策略逻辑与引擎核心逻辑解耦。

10. **执行撮合 (`ExecutionHandler`):**
    -   实现 `ExecutionHandler`，负责接收 `SignalEvent` (策略信号)，将其转换为 `OrderEvent` (订单)，并模拟订单撮合过程。
    -   撮合成功后，生成 `FillEvent` (成交回报)。
"""

def get_new_content_2_3():
    return """
### 2.3 模型评估与上线通道

建立标准化的模型评估流程与模拟盘/实盘的上线通道，确保策略的有效性和稳定性。

**工作项 (WIP):**

1.  **标准化回测报告:**
    -   实现 `BacktestReport` 生成器，输出关键绩效指标 (KPIs)。
    -   **验收标准:** 报告至少包含：年化收益率、夏普比率、最大回撤、Calmar 比率、胜率、盈亏比、持仓周期。

2.  **基准策略对比:**
    -   在回测报告中必须包含与基准策略（如沪深300指数）的对比。
    -   **验收标准:** 报告中需有策略收益曲线与基准收益曲线的对比图。

3.  **参数敏感性分析:**
    -   建立一个脚本或工具，用于运行多次回测，分析关键参数变化对策略表现的影响。
    -   **验收标准:** 能够生成参数敏感性分析报告，展示不同参数组合下的核心KPI。

4.  **样本外测试 (OOS):**
    -   标准化回测流程，必须包含样本内 (In-Sample) 训练/回测和样本外 (Out-of-Sample) 验证。
    -   **验收标准:** 能够指定任意时间段作为样本外测试区间，并生成独立的OOS回测报告。

5.  **模拟盘交易接口:**
    -   开发一个统一的模拟盘交易接口 `PaperTradingVenue`，用于接入不同券商的模拟盘系统（如XTP、LTS等）。
    -   **验收标准:** 能够通过该接口执行模拟盘的下单、撤单、查询持仓和资金。

6.  **实盘交易风控模块:**
    -   在实盘交易通道中，加入一个独立的风控模块 `LiveRiskManager`。
    -   **验收标准:** 风控模块至少能实现：单日最大亏损限制、最大持仓股数限制、黑名单股票过滤。

7.  **决策与交易分离:**
    -   系统架构上，策略决策逻辑 (`Strategy`) 与交易执行逻辑 (`Execution`) 必须分离。
    -   **验收标准:** 策略生成的信号通过消息队列或类似机制传递给执行端，而不是直接调用交易函数。
"""

def get_new_content_2_4():
    return """
### 2.4 动态仓位学习

开发基于市场环境判断的动态仓位管理模块，旨在替代静态或固定比例的仓位配置。

**工作项 (WIP):**

1.  **市场环境定义与划分:**
    -   研究并定义不同的市场环境状态（如趋势、震荡、高波动、低波动）。
    -   **验收标准:** 至少实现一种基于技术指标（如均线、布林带、ATR）的划分方法。

2.  **环境状态识别模型:**
    -   开发一个模型 `MarketEnvJudge`，用于在每个交易日判断当前的市场环境状态。
    -   **验收标准:** 模型能输出当前日期对应的环境状态标签（如 `TREND_UP`, `SHOCK`, `CRASH`）。

3.  **仓位-环境映射模块:**
    -   建立一个可配置的映射模块 `PositionEnvMapper`，定义不同市场环境下建议的仓位水平。
    -   **验收标准:** 可以通过配置文件（如JSON）定义 `{ "TREND_UP": 0.8, "SHOCK": 0.3, "CRASH": 0.0 }` 这样的映射规则。

4.  **动态仓位调整策略:**
    -   实现一个顶层策略 `DynamicPositionStrategy`，它包裹底层选股策略。
    -   该策略根据 `MarketEnvJudge` 的判断和 `PositionEnvMapper` 的规则，动态调整 `Portfolio` 的目标总仓位。
    -   **验收标准:** 在回测中，总仓位能根据市场环境的变化而自动调整。

5.  **集成与回测验证:**
    -   将动态仓位模块与核心回测引擎集成。
    -   **验收标准:** 运行回测，证明相比于固定仓位策略，动态仓位策略能够在特定市场环境下（如市场大跌时）有效降低回撤。
"""

def replace_section(content, start_marker, end_marker, new_section_content):
    # 使用 re.DOTALL 让 . 匹配包括换行在内的所有字符
    pattern = re.compile(f"({re.escape(start_marker)}.*?)(?={re.escape(end_marker)})", re.DOTALL)
    
    # 检查是否能找到匹配项
    if not pattern.search(content):
        print(f"Warning: Could not find section between '{start_marker}' and '{end_marker}'. Skipping replacement.")
        return content, False

    # 替换找到的第一个匹配项
    new_content, num_replacements = pattern.subn(new_section_content.strip(), content, count=1)
    
    if num_replacements == 0:
        print(f"Warning: Section between '{start_marker}' and '{end_marker}' was found but replacement failed.")
        return content, False
        
    return new_content, True

def main():
    readme_path = 'README.md'
    try:
        with open(readme_path, 'r', encoding='utf-8') as f:
            content = f.read()
    except FileNotFoundError:
        print(f"Error: {readme_path} not found.")
        return

    original_content = content
    
    # 替换 2.2
    content, success_2_2 = replace_section(
        content, 
        "### 2.2 核心交易引擎：事件驱动回测框架", 
        "### 2.3 模型评估与上线通道",
        get_new_content_2_2()
    )

    # 替换 2.3
    content, success_2_3 = replace_section(
        content,
        "### 2.3 模型评估与上线通道",
        "### 2.4 动态仓位学习",
        get_new_content_2_3()
    )

    # 替换 2.4
    # For the last section, we need a reliable end marker. 
    # Let's assume the next section is "## 3. 系统架构与核心模块". If not, this will need adjustment.
    content, success_2_4 = replace_section(
        content,
        "### 2.4 动态仓位学习",
        "## 3. 系统架构与核心模块",
        get_new_content_2_4()
    )

    if success_2_2 or success_2_3 or success_2_4:
        with open(readme_path, 'w', encoding='utf-8') as f:
            f.write(content)
        print("README.md updated successfully.")
    else:
        print("No sections were updated in README.md.")

if __name__ == "__main__":
    main()