import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import seaborn as sns
from sklearn.cluster import KMeans
from sklearn.preprocessing import StandardScaler

from core.logging.log_config import get_logger

logger = get_logger(__name__)


def prepare_data(
    index_data: pd.DataFrame,
    macro_data: pd.DataFrame | None = None,
    industry_data: pd.DataFrame | None = None,
    concept_data: pd.DataFrame | None = None,
) -> tuple[pd.DataFrame, StandardScaler]:
    """
    准备用于KMeans聚类的数据，合并、清洗和标准化。
    """
    logger.info("Preparing data for K-Means clustering...")

    # 合并所有数据源
    all_data = [index_data]
    if macro_data is not None:
        all_data.append(macro_data)
    if industry_data is not None:
        all_data.append(industry_data)
    if concept_data is not None:
        all_data.append(concept_data)

    features = pd.concat(all_data, axis=1)

    # 处理缺失值（简单向前填充）
    features.fillna(method="ffill", inplace=True)
    features.dropna(inplace=True)

    if features.empty:
        raise ValueError("After merging and cleaning, the feature set is empty.")

    # 数据标准化
    scaler = StandardScaler()
    scaled_features = scaler.fit_transform(features)

    scaled_features_df = pd.DataFrame(
        scaled_features, index=features.index, columns=features.columns
    )

    logger.info(f"Data preparation complete. Shape of scaled features: {scaled_features_df.shape}")

    return scaled_features_df, scaler


def train_kmeans_model(features: pd.DataFrame, n_clusters: int = 4) -> tuple[KMeans, pd.DataFrame]:
    """
    训练KMeans模型。
    """
    logger.info(f"Training K-Means model with {n_clusters} clusters...")

    kmeans = KMeans(n_clusters=n_clusters, random_state=42, n_init=10)
    kmeans.fit(features)

    state_labels = kmeans.predict(features)

    features_with_state = features.copy()
    features_with_state["market_state"] = state_labels

    logger.info("K-Means model training complete.")

    return kmeans, features_with_state


def get_cluster_centers(kmeans_model: KMeans, feature_names: list[str]) -> pd.DataFrame:
    """
    获取聚类中心。
    """
    centers = kmeans_model.cluster_centers_
    centers_df = pd.DataFrame(centers, columns=feature_names)
    return centers_df


def get_market_state(kmeans_model: KMeans, data_point: pd.DataFrame, scaler: StandardScaler) -> int:
    """
    预测单个数据点的市场状态。
    """
    scaled_point = scaler.transform(data_point)
    state = kmeans_model.predict(scaled_point)
    return int(state[0])


def plot_market_states(features: pd.DataFrame, kmeans_model: KMeans) -> None:
    """
    可视化市场状态聚类结果。
    """
    if features.shape[1] < 2:
        logger.warning("Cannot plot market states with less than 2 features.")
        return

    labels = kmeans_model.labels_

    plt.figure(figsize=(12, 8))
    # Using first two features for plotting
    sns.scatterplot(
        x=features.iloc[:, 0],
        y=features.iloc[:, 1],
        hue=labels,
        palette="viridis",
        s=100,
        alpha=0.7,
    )

    centers = kmeans_model.cluster_centers_
    plt.scatter(centers[:, 0], centers[:, 1], c="red", s=200, alpha=0.9, marker="X")

    plt.title("Market States Clustering")
    plt.xlabel(features.columns[0])
    plt.ylabel(features.columns[1])
    plt.legend(title="Market State")
    plt.grid(True)
    save_path = "market_states_plot.png"
    plt.savefig(save_path)
    logger.info(f"Market states plot saved to {save_path}")
    plt.close()


def calculate_transition_matrix(
    kmeans_model: KMeans, data: pd.DataFrame, scaled_features: np.ndarray
) -> np.ndarray | None:
    """
    根据kmeans聚类结果计算状态转移矩阵
    :param kmeans_model: 已训练的KMeans模型
    :param data: 对应的原始特征DataFrame（包含时间顺序）
    :param scaled_features: 标准化后的特征数组，与data行对齐
    :return: 转移矩阵 (n_states x n_states) or None if failed
    """
    try:
        n_states = kmeans_model.n_clusters
        state_labels = kmeans_model.predict(scaled_features)

        transition_matrix = np.zeros((n_states, n_states))

        for i in range(len(state_labels) - 1):
            current_state = state_labels[i]
            next_state = state_labels[i + 1]
            transition_matrix[current_state, next_state] += 1

        # 归一化
        for i in range(n_states):
            total = np.sum(transition_matrix[i])
            if total > 0:
                transition_matrix[i] = transition_matrix[i] / total

        logger.info("Market state transition matrix calculated successfully.")
        return transition_matrix
    except Exception as e:
        logger.error(f"Failed to calculate transition matrix: {e}")
        return None


def calculate_state_probabilities(
    kmeans_model: KMeans,
    scaled_features: np.ndarray,
    current_state_label: int,
    state_mapping: dict[int, str],
    transition_matrix: np.ndarray | None = None,
) -> dict[str, float]:
    """
    基于kmeans中心距离与可选的转移矩阵，计算各市场状态概率
    :param kmeans_model: KMeans模型
    :param scaled_features: 标准化后的特征 (取最新一行)
    :param current_state_label: 当前市场状态的标签索引
    :param state_mapping: 聚类标签到状态名称的映射
    :param transition_matrix: 可选的转移矩阵
    :return: 概率分布字典
    """
    default_probabilities = {
        "trend_up": 0.2,
        "trend_down": 0.2,
        "volatile": 0.2,
        "range_bound": 0.2,
        "unknown": 0.2,
    }

    try:
        # 1. 基于到聚类中心的距离计算基础概率
        distances = kmeans_model.transform(scaled_features.reshape(1, -1))[0]
        # 距离越近，概率越高，所以取倒数
        inv_distances = 1.0 / (distances + 1e-9)  # 避免除以0
        base_probabilities = inv_distances / np.sum(inv_distances)

        state_probabilities = {
            state_mapping.get(i, f"unknown_{i}"): prob for i, prob in enumerate(base_probabilities)
        }

        # 2. 如果提供了转移矩阵，则用其调整概率
        if transition_matrix is not None and current_state_label < len(transition_matrix):
            transition_probs = transition_matrix[current_state_label]

            # 结合基础概率和转移概率 (这里简单相乘后归一化)
            combined_probs = base_probabilities * transition_probs
            total_prob = np.sum(combined_probs)

            if total_prob > 0:
                final_probs_array = combined_probs / total_prob
                state_probabilities = {
                    state_mapping.get(i, f"unknown_{i}"): prob
                    for i, prob in enumerate(final_probs_array)
                }
            # 如果乘积为0，则退回使用基础概率

        # 确保所有预定义状态都在字典中
        for state in default_probabilities:
            if state not in state_probabilities:
                state_probabilities[state] = 0.0

        return state_probabilities

    except Exception as e:
        logger.error(f"Failed to calculate state probabilities: {e}")
        return default_probabilities
