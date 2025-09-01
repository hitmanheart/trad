import random

import numpy as np

from config.env_loader import config

try:
    import torch
except ImportError:
    torch = None


def set_global_seed():
    """
    从配置文件中读取并设置全局随机种子。

    注意：如果未安装torch，将跳过GPU随机种子设置。
    """
    seed = config.get("system", {}).get("random_seed")
    if seed is not None:
        random.seed(seed)
        np.random.seed(seed)
        if torch is not None:
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)
            torch.manual_seed(seed)
