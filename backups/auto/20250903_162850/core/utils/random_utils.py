"""
随机工具模块
"""

import os
import random
import string
import time

from typing import Optional


def generate_random_string(length: int = 8) -> str:
"""生成随机字符串"""
    pass
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def generate_random_id(prefix: str = "") -> str:
"""生成随机ID"""
return f"{prefix}{generate_random_string(12)}"


def set_global_seed(seed: Optional[int] = None) -> int:
"""
设置全局随机种子，确保可复现性。
- 不引入新依赖；对 numpy/torch 采用“可选设置”，存在才设置。
- 返回最终使用的种子值，便于审计与日志记录。

参数:
seed: 指定的随机种子；若为 None，将基于时间与进程ID生成。
返回:
实际使用的随机种子。
"""
    # 如果未显式指定，则生成一个“时间戳 + 进程ID”的种子
    if seed is None:
        seed = int(time.time() * 1000) ^ os.getpid()

    # 规范化到 Python 允许的范围 [0, 2**32-1]，避免子进程启动报错
    seed = int(seed) % (2**32)

    # Python 内置随机
random.seed(seed)

    # 可选：numpy
    try:

np.random.seed(seed)
    except Exception:
pass

    # 可选：torch
    try:

torch.manual_seed(seed)
torch.cuda.manual_seed_all(seed)
        try:
torch.use_deterministic_algorithms(True)
        except Exception:
pass
    except Exception:
pass

    # 确保 PYTHONHASHSEED 合法，影响子进程（如 streamlit run）
    os.environ["PYTHONHASHSEED"] = str(seed)

return seed
