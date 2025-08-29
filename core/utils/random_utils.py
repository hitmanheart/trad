import random

import numpy as np
import torch

from config.env_loader import config


def set_global_seed():
    """
    从配置文件中读取并设置全局随机种子。
    """
    seed = config.get("system", {}).get("random_seed")
    if seed is not None:
        random.seed(seed)
        np.random.seed(seed)
        if torch.cuda.is_available():
            torch.cuda.manual_seed_all(seed)
        torch.manual_seed(seed)
