import re


def main():
    readme_path = "g:\\\\gp\\\\trad\\\\README.md"

    with open(readme_path, encoding="utf-8") as f:
        content = f.read()

    # 1. 修正 3.2 章节标题，并将其内容移到文档末尾的“环境配置”部分
    # 删除旧的 3.2 章节
    content = re.sub(r"### 3.2 分钟级数据配置（todo）[\s\S]*?（2）在 `config.json` 中配置 `TUSHARE_TOKEN`", "", content)

    # 在文档末尾添加新的配置说明
    config_instructions = """
## 环境配置与依赖

### 分钟级数据配置

如需使用分钟级数据（主要用于 `DoubleLayerArbitrator` 的 `Planner` 模块进行精确择时），请遵循以下步骤：

1.  **数据下载**：执行 `python data/sources/tushare/downloader.py --freq 1min` 来下载分钟级数据。
2.  **配置 Token**：在 `config.json` 文件中，确保已设置有效的 `TUSHARE_TOKEN`。
"""
    content += config_instructions

    # 2. 保留并精确化 4.1.3 章节的描述
    old_4_1_3_section = r"""\*   \[L4.1.3\] 选股官智能化升级 \(MoE\)
    \*   \[✅ 已完成\] \[L4.1.3.1\] 门控网络 \(Gating Network\) 开发: 训练一个机器学习模型，根据市场环境和股票特征，动态判断股票最适合的交易员风格。
    \*   \[✅ 已完成\] \[L4.1.3.2\] 专家模型增强: 将各交易员风格的选股逻辑模型化，提升其自身的决策能力。\(调研已完成，进入实施阶段\)"""
    new_4_1_3_section = r"""*   [L4.1.3] 选股官智能化 (MoE - Mixture of Experts)
    *   **目标**: 提升选股环节的精准性和动态适应性，为不同市场环境和个股特征自动匹配最合适的分析模型（即“交易员风格”）。
    *   **实现**:
        *   [✅ 已完成] **[L4.1.3.1] 门控网络 (Gating Network) 实现**: 基于 `gating_network.py`，已开发一个神经网络，它接收市场环境、股票基本面和技术指标作为输入，输出一个权重分布，用于判断该股票最适合由哪种交易员（如稳定型、趋势型）进行分析。
        *   [✅ 已完成] **[L4.1.3.2] 选股逻辑集成**: 在 `stock_selector.py` 中，利用门控网络的输出，将股票动态路由到最匹配的选股逻辑模块。这并非直接生成交易信号，而是实现了上游的精准分发，确保后续的策略分析建立在正确的“专家”判断之上。"""
    content = content.replace(old_4_1_3_section, new_4_1_3_section)

    # 3. 合并 5.4.3 和 5.4.4 为新的 5.4.3
    old_5_4_3_and_5_4_4 = r"""\*   \[L4.5.3\] 策略灰度上线与自动生成
\*   \[L4.5.4\] 统一仓位 \+ 策略灰度 \+ 自动生成闭环系统"""
    new_5_4_3 = r"""*   [L4.5.3] 策略灰度上线与自动生成闭环
    *   **目标**: 建立一个从策略生成、评估、灰度上线到监控反馈的自动化闭环系统。
    *   **工作项**:
        *   [🚧 进行中] **[L4.5.3.1] 统一仓位管理与资金分配**: 为不同策略（特别是灰度策略）提供标准化的仓位建议和资金分配接口。
        *   [💡 待启动] **[L4.5.3.2] 策略自动上线模块**: 开发工具，将通过回测和评估的优质策略，自动部署到模拟盘或小仓位实盘进行灰度测试。
        *   [💡 待启动] **[L4.5.3.3] 绩效监控与反馈**: 实时跟踪灰度策略的表现，与基准进行对比，并将绩效数据反馈给策略生成和优化模块。"""
    content = content.replace(old_5_4_3_and_5_4_4, new_5_4_3)

    # 4. 新增 5.4.4 章节
    new_5_4_4_section = r"""*   [L4.5.4] 专家策略池与 AI 交易员集成
    *   **设计理念**: 将经过验证的、具有明确投资逻辑的策略（如海龟、网格、动量轮动）封装为“专家策略”。AI 交易员（如稳定型、趋势型）不再是单一模型的代称，而是作为一个“决策大脑”，根据当前市场环境和自身目标，从“专家策略池”中选择一个或多个策略进行组合，并由 `DoubleLayerArbitrator` 统一执行。
    *   **工作项**:
        *   [💡 待启动] **[L4.5.4.1] 专家策略库开发**:
            *   实现海龟交易法则 (Turtle Trading)
            *   实现网格交易策略 (Grid Trading)
            *   实现行业轮动策略 (Sector Rotation)
            *   实现多因子选股策略 (Multi-Factor Model)
        *   [💡 待启动] **[L4.5.4.2] AI 交易员决策逻辑升级**: 改造 `StableTrader`, `TrendTrader` 等，使其核心职责从“生成信号”转变为“选择和配置专家策略”。
        *   [💡 待启动] **[L4.5.4.3] 策略与仲裁器集成**: 确保 `DoubleLayerArbitrator` 能够理解并执行来自不同专家策略的信号，并进行统一的风险控制和资金管理。"""
    # 插入到 L4.5.3 之后
    content = re.sub(
        r"(\*   \[L4.5.3\] 策略灰度上线与自动生成闭环[\s\S]*?\[💡 待启动\] \[L4.5.3.3\] 绩效监控与反馈)",
        r"\\1\n" + new_5_4_4_section,
        content,
    )

    # 5. 整合 6.1 章节核心职责到 DoubleLayerArbitrator 描述中
    # 首先，找到 DoubleLayerArbitrator 的描述部分
    arbitrator_desc_pattern = re.compile(
        r"(DoubleLayerArbitrator（双层仲裁器）[\s\S]*?核心能力\*\*:\n)  - (评估并选择当前市场环境下的最优策略。)"
    )

    # 定义要插入的新职责
    new_responsibilities = """  - **AI 智能体矩阵核心**: 作为系统的“中枢神经”，协调包括数据、分析、风控、执行在内的所有 AI 智能体的工作流。
  - **统一决策与执行**: 整合来自不同交易员和专家策略的意图，通过内置的 `Planner` 和 `Gate` 机制，形成最终的、无冲突的交易计划。"""

    # 插入新职责
    content = arbitrator_desc_pattern.sub(r"\\1" + new_responsibilities + r"\n  - \\2", content)

    # 然后，删除旧的 6.1 章节
    content = re.sub(r"### 6.1 AI 智能体矩阵与协作工作流[\s\S]*?(\n## 7. 系统实施顺序)", r"\\1", content)

    with open(readme_path, "w", encoding="utf-8") as f:
        f.write(content)


if __name__ == "__main__":
    main()
