"""随机工具模块"""

import os
import random
import string
import time


def generate_random_string(length: int = 8) -> str:
    """生成随机字符串"""
    return "".join(random.choices(string.ascii_letters + string.digits, k=length))


def generate_random_id(prefix: str = "") -> str:
    """生成随机ID"""
    return f"{prefix}{generate_random_string(12)}"


def set_global_seed(seed: int | None = None) -> int:
    """设置全局随机种子, 确保可复现性.
    - 不引入新依赖; 对 numpy/torch 采用“可选设置”, 存在才设置.
    - 返回最终使用的种子值, 便于审计与日志记录.

    参数:
    seed: 指定的随机种子; 若为 None, 将基于时间与进程ID生成.
    返回:
    实际使用的随机种子.
    """
    if seed is None:
        seed = int(time.time() * 1000) ^ os.getpid()

    seed = int(seed) % (2**32)

    random.seed(seed)

    try:
        import numpy as np

        np.random.seed(seed)
    except ImportError:
        pass

    try:
        import torch

        # 检查torch是否已经被正确初始化
        if hasattr(torch, "manual_seed"):
            torch.manual_seed(seed)
            if torch.cuda.is_available():
                torch.cuda.manual_seed_all(seed)
            try:
                # CUDA + deterministic mode may require CUBLAS_WORKSPACE_CONFIG,
                # otherwise some ops hard-fail (common in training runtimes/tests).
                if torch.cuda.is_available():
                    os.environ.setdefault("CUBLAS_WORKSPACE_CONFIG", ":4096:8")
                torch.use_deterministic_algorithms(True)
            except (AttributeError, RuntimeError):
                # 忽略不支持的操作或运行时错误
                pass
    except (ImportError, RuntimeError):
        # 忽略导入错误或torch初始化错误
        pass

    os.environ["PYTHONHASHSEED"] = str(seed)

    return seed
