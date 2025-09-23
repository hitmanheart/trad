"""
StrategyEvaluator 辅助函数模块

提供策略评估过程中需要的各种辅助计算函数
"""

import logging

logger = logging.getLogger(__name__)


def calculate_numeric_similarity(params1: dict[str, float], params2: dict[str, float]) -> float:
    """
    计算数值参数的相似度

    :param params1: 参数集合1
    :param params2: 参数集合2
    :return: 相似度 (0-1)
    """
    if not params1 and not params2:
        return 1.0

    if not params1 or not params2:
        return 0.0

    # 获取所有参数键的并集
    all_keys = set(params1.keys()) | set(params2.keys())

    if not all_keys:
        return 1.0

    similarities = []
    for key in all_keys:
        val1 = params1.get(key, 0.0)
        val2 = params2.get(key, 0.0)

        # 如果两个值都为0，认为相似度为1
        if val1 == 0.0 and val2 == 0.0:
            similarities.append(1.0)
        else:
            # 使用相对差异计算相似度
            max_val = max(abs(val1), abs(val2))
            if max_val > 0:
                diff = abs(val1 - val2) / max_val
                similarity = max(0.0, 1.0 - diff)
            else:
                similarity = 1.0
            similarities.append(similarity)

    return sum(similarities) / len(similarities)


def calculate_categorical_similarity(params1: dict[str, str], params2: dict[str, str]) -> float:
    """
    计算分类参数的相似度

    :param params1: 参数集合1
    :param params2: 参数集合2
    :return: 相似度 (0-1)
    """
    if not params1 and not params2:
        return 1.0

    if not params1 or not params2:
        return 0.0

    # 获取所有参数键的并集
    all_keys = set(params1.keys()) | set(params2.keys())

    if not all_keys:
        return 1.0

    matches = 0
    for key in all_keys:
        val1 = params1.get(key, "")
        val2 = params2.get(key, "")

        if val1 == val2:
            matches += 1

    return matches / len(all_keys)


def calculate_list_similarity(list1: list[str], list2: list[str]) -> float:
    """
    计算列表的相似度（基于Jaccard相似度）

    :param list1: 列表1
    :param list2: 列表2
    :return: 相似度 (0-1)
    """
    if not list1 and not list2:
        return 1.0

    set1 = set(list1)
    set2 = set(list2)

    if not set1 and not set2:
        return 1.0

    # Jaccard相似度 = 交集大小 / 并集大小
    intersection = len(set1 & set2)
    union = len(set1 | set2)

    if union == 0:
        return 1.0

    return intersection / union


def normalize_performance_metrics(metrics: dict[str, float]) -> dict[str, float]:
    """
    标准化性能指标到0-1范围

    :param metrics: 原始指标字典
    :return: 标准化后的指标字典
    """
    normalized = {}

    # 收益率标准化（假设合理范围为-100%到+200%）
    if "return" in metrics:
        return_val = metrics["return"]
        normalized["return"] = max(0.0, min(1.0, (return_val + 1.0) / 3.0))

    # 最大回撤标准化（0%回撤=1.0，100%回撤=0.0）
    if "max_drawdown" in metrics:
        drawdown = abs(metrics["max_drawdown"])
        normalized["max_drawdown"] = max(0.0, 1.0 - drawdown)

    # 胜率已经在0-1范围内
    if "win_rate" in metrics:
        normalized["win_rate"] = max(0.0, min(1.0, metrics["win_rate"]))

    # 夏普比率标准化（假设合理范围为-2到+3）
    if "sharpe" in metrics:
        sharpe = metrics["sharpe"]
        normalized["sharpe"] = max(0.0, min(1.0, (sharpe + 2.0) / 5.0))

    # Alpha标准化（假设合理范围为-50%到+100%）
    if "alpha" in metrics:
        alpha = metrics["alpha"]
        normalized["alpha"] = max(0.0, min(1.0, (alpha + 0.5) / 1.5))

    # 其他指标直接复制（假设已经在0-1范围内）
    for key, value in metrics.items():
        if key not in normalized:
            normalized[key] = max(0.0, min(1.0, value))

    return normalized


def calculate_composite_fitness(
    performance_metrics: dict[str, float], novelty_score: float, weights: dict[str, float] = None
) -> float:
    """
    计算综合适应度得分

    :param performance_metrics: 性能指标字典
    :param novelty_score: 新颖性得分
    :param weights: 权重字典
    :return: 综合适应度得分 (0-1)
    """
    if weights is None:
        weights = {
            "return": 0.25,
            "max_drawdown": 0.20,
            "sharpe": 0.20,
            "win_rate": 0.15,
            "alpha": 0.10,
            "novelty": 0.10,
        }

    # 标准化性能指标
    normalized_metrics = normalize_performance_metrics(performance_metrics)

    # 计算加权得分
    total_score = 0.0
    total_weight = 0.0

    for metric, value in normalized_metrics.items():
        weight = weights.get(metric, 0.0)
        total_score += value * weight
        total_weight += weight

    # 添加新颖性得分
    novelty_weight = weights.get("novelty", 0.0)
    total_score += novelty_score * novelty_weight
    total_weight += novelty_weight

    # 归一化最终得分
    if total_weight > 0:
        final_score = total_score / total_weight
    else:
        final_score = 0.0

    return max(0.0, min(1.0, final_score))
