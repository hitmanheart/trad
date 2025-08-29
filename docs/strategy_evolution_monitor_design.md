# 策略进化监察官 (Strategy Evolution Monitor) 设计文档

## 1. 概述

“策略进化监察官” (以下简称“监察官”) 是策略自动生成 (Auto-Gen) 模块的核心组成部分，其定位是一个独立的、可插拔的监控与干预系统。它旨在解决遗传算法在长时间运行中可能出现的常见问题，如早熟收敛 (Premature Convergence)、进化停滞 (Stagnation) 和种群多样性丧失，从而确保进化过程的健康、高效和可持续。

监察官通过观察 `AutogenService` 中每一代进化的状态，诊断潜在问题，并根据预设规则或动态决策执行干预措施，以引导进化走向更优的解决方案空间。

## 2. 核心职责

### 2.1. 监控 (Monitoring)

监察官在每一代进化完成后，收集并记录以下关键绩效指标 (KPIs)：

*   **种群级指标**:
    *   **适应度分布 (Fitness Distribution)**:
        *   `best_fitness`: 每个部落当前代的最高适应度。
        *   `average_fitness`: 每个部落的平均适应度。
        *   `fitness_std_dev`: 适应度的标准差，反映种群的收敛程度。
    *   **种群多样性 (Population Diversity)**:
        *   **基因型多样性 (Genotypic Diversity)**: 计算策略参数（基因）的差异性。例如，使用策略配置字符串之间的平均Jaccard距离或编辑距离。
        *   **表现型多样性 (Phenotypic Diversity)**: 计算策略在回测中表现（如总回报、夏普比率）的差异性。
    *   **进化效率 (Evolution Efficiency)**:
        *   `improvement_rate`: 最佳适应度相比上一代的提升率。
        *   `stagnation_counter`: 最佳适应度连续未提升的代数。

*   **策略级指标**:
    *   **最佳策略稳定性 (Best Strategy Stability)**: 跟踪每个部落的最佳策略是否频繁变动。
    *   **无效操作率 (Ineffective Operation Rate)**:
        *   `ineffective_crossover_rate`: 交叉后产生的子代适应度低于父代的比例。
        *   `ineffective_mutation_rate`: 变异后产生的个体适应度低于变异前的比例。

### 2.2. 诊断 (Diagnostics)

监察官根据收集到的KPIs，诊断进化过程中的潜在问题：

*   **早熟收敛 (Premature Convergence)**:
    *   **症状**: `fitness_std_dev` 持续处于低位，同时 `best_fitness` 提升缓慢或停滞，且种群多样性 (`Genotypic Diversity`) 低。
    *   **诊断**: 种群已陷入局部最优，探索能力不足。

*   **进化停滞 (Stagnation)**:
    *   **症状**: `stagnation_counter` 超过预设阈值（例如，连续10代无提升）。
    *   **诊断**: 算法可能无法在当前搜索空间内找到更好的解，或者进化算子（交叉、变异）已失效。

*   **种群多样性过低 (Low Diversity)**:
    *   **症状**: `Genotypic Diversity` 和 `Phenotypic Diversity` 指标低于阈值。
    *   **诊断**: 种群基因过于相似，容易导致早熟收敛，缺乏探索新策略的能力。

### 2.3. 干预 (Intervention)

当诊断出问题时，监察官将触发相应的干预措施。所有干预措施都应被记录，并能灵活配置其触发条件和强度。

*   **针对早熟收-   **针对早熟收敛/多样性过低**:
    *   **动态调整进化参数 (Dynamic Parameter Adjustment)**:
        *   **提高变异率**: 临时提高 `mutation_rate`，鼓励更多的探索。可以采用自适应变异率策略，例如，当多样性低时增加变异率，反之则降低。
        *   **调整交叉策略**: 切换到更具探索性的交叉算子（如多点交叉、均匀交叉）。
    *   **触发“大灾变” (Cataclysm)**:
        *   **机制**: 当种群多样性极低且长期停滞时，淘汰掉一部分适应度较低的个体（例如，50%），并用全新的随机个体替换它们。
        *   **目的**: 强制引入新的基因，打破进化僵局。

*   **针对进化停滞**:
    *   **引入外部基因 (Gene Injection)**:
        *   **机制**: 从一个预先准备好的、高质量的“策略基因库”中，随机挑选一些策略，替换掉当前种群中表现最差的个体。
        *   **目的**: 引入已被验证的优秀基因片段，为进化提供新的方向。
    *   **调整适应度函数 (Fitness Function Reshaping)**:
        *   **机制**: 临时改变 `evaluator` 中适应度计算的权重，例如，增加对“新颖性” (`novelty_score`) 的权重，鼓励生成与现有种群差异大的策略。
        *   **目的**: 改变选择压力，引导进化朝不同方向探索。

## 3. 接口与集成设计

### 3.1. `StrategyEvolutionMonitor` 类定义

```python
# autogen/monitor.py

from typing import Dict, Any

class StrategyEvolutionMonitor:
    """
    策略进化监察官，负责监控、诊断和干预进化过程。
    """

    def __init__(self, config: Dict[str, Any]):
        """
        初始化监察官。
        :param config: 监察官的配置，包括各模块的阈值和干预措施的参数。
        """
        self.config = config
        self.history = []  # 存储每一代的监控数据

    def observe(self, generation: int, autogen_service: "AutogenService"):
        """
        观察并记录当前代的状态。
        在 AutogenService 的每一代进化循环末尾被调用。
        """
        # 1. 从 autogen_service 中提取所需数据
        #    - populations, best_strategies, etc.
        
        # 2. 计算所有监控指标 (KPIs)
        
        # 3. 存储KPIs到 self.history
        pass

    def diagnose(self) -> Dict[str, Any]:
        """
        根据历史数据诊断当前进化状态。
        """
        # 分析 self.history 中的趋势，识别问题
        # 返回一个包含诊断结果的字典
        pass

    def recommend_interventions(self, diagnosis: Dict[str, Any]) -> Dict[str, Any]:
        """
        根据诊断结果，推荐干预措施。
        """
        # 基于诊断，生成一个干预动作列表
        # 例如: {"action": "increase_mutation_rate", "trader_type": "Trend", "value": 0.2}
        pass

```

### 3.2. 与 `AutogenService` 的集成

`AutogenService` 将在其初始化时创建 `StrategyEvolutionMonitor` 的实例，并在进化循环中调用它。

```python
# autogen/autogen_service.py

from .monitor import StrategyEvolutionMonitor

class AutogenService:
    def __init__(self, ..., monitor_config: dict):
        # ...
        self.monitor = StrategyEvolutionMonitor(monitor_config)

    def run_evolution(self, ...):
        # ...
        for gen in range(generations):
            # ... (执行一代进化) ...

            # --- 集成点 ---
            # 1. 监察官观察
            self.monitor.observe(gen, self)

            # 2. 监察官诊断
            diagnosis = self.monitor.diagnose()

            # 3. 监察官推荐干预措施
            interventions = self.monitor.recommend_interventions(diagnosis)

            # 4. 应用干预措施
            self._apply_interventions(interventions)
            # ---------------

            # ... (汇报结果) ...

    def _apply_interventions(self, interventions: Dict[str, Any]):
        """
        应用监察官推荐的干预措施。
        """
        # 根据 interventions 的内容，修改下一次循环的参数
        # 例如: self.mutation_rate = new_rate
        # 或者: self._trigger_cataclysm("Conservative")
        pass
```

## 4. 下一步工作

1.  **细化配置**: 定义 `monitor_config.json` 的详细结构，包含所有阈值和干预参数。
2.  **实现KPI计算**: 在 `observe` 方法中完成所有监控指标的具体计算逻辑。
3.  **实现诊断规则**: 在 `diagnose` 方法中将诊断逻辑代码化。
4.  **实现干预动作**: 在 `recommend_interventions` 和 `_apply_interventions` 中实现所有干预措施。
5.  **编写单元测试**: 为监察官的各个模块编写独立的单元测试。
6.  **更新 `README.md`**: 将上述任务分解为具体的待办项，并更新到项目文档中。