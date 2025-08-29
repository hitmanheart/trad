from typing import Dict

import numpy as np

from core.logging.log_config import get_logger

logger = get_logger(__name__)


def calculate_transition_matrix(kmeans_model, data, scaled_features):
    """
    根据kmeans聚类结果计算状态转移矩阵
    :param kmeans_model: 已训练的KMeans模型
    :param data: 对应的原始特征DataFrame（包含时间顺序）
    :param scaled_features: 标准化后的特征数组，与data行对齐
    :return: 转移矩阵 (n_states x n_states)
    """
    try:
        states = kmeans_model.predict(scaled_features)
        data_with_states = data.copy()
        data_with_states["market_state"] = states

        n_states = len(np.unique(states))
        transition_matrix = np.zeros((n_states, n_states))
        for i in range(len(data_with_states) - 1):
            current_state = int(data_with_states.iloc[i]["market_state"])
            next_state = int(data_with_states.iloc[i + 1]["market_state"])
            transition_matrix[current_state][next_state] += 1

        for i in range(n_states):
            total = transition_matrix[i].sum()
            if total > 0:
                transition_matrix[i] = transition_matrix[i] / total

        logger.info("Market state transition matrix calculated")
        return transition_matrix
    except Exception as e:
        logger.error(f"Failed to calculate transition matrix: {e}")
        return None


def calculate_state_probabilities(
    kmeans_model, scaled_features, current_state: str, transition_matrix=None
) -> Dict[str, float]:
    """
    基于kmeans中心距离与可选的转移矩阵，计算各市场状态概率
    :param kmeans_model: KMeans模型
    :param scaled_features: 标准化后的特征 (取最新一行)
    :param current_state: 当前市场状态字符串
    :param transition_matrix: 可选的转移矩阵
    :return: 概率分布字典
    """
    try:
        distances = kmeans_model.transform(scaled_features)[0]
        probabilities = np.exp(-distances / np.max(distances))
        probabilities = probabilities / np.sum(probabilities)

        state_mapping = {0: "trend_up", 1: "trend_down", 2: "volatile", 3: "range_bound"}
        state_probabilities = {state_mapping[i]: float(probabilities[i]) for i in range(len(probabilities))}
        state_probabilities["unknown"] = 0.1

        total = sum(state_probabilities.values())
        state_probabilities = {k: v / total for k, v in state_probabilities.items()}

        if transition_matrix is not None:
            reverse_mapping = {v: k for k, v in state_mapping.items()}
            current_idx = reverse_mapping.get(current_state, 0)
            for i, state in state_mapping.items():
                state_probabilities[state] = state_probabilities[state] * float(transition_matrix[current_idx, i])
            total = sum(state_probabilities.values())
            state_probabilities = {k: v / total for k, v in state_probabilities.items()}

        return state_probabilities
    except Exception as e:
        logger.error(f"Failed to calculate state probabilities: {e}")
        return {"trend_up": 0.2, "trend_down": 0.2, "volatile": 0.2, "range_bound": 0.2, "unknown": 0.2}
