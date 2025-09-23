from abc import ABC, abstractmethod
from collections.abc import Callable
from inspect import signature as _mutmut_signature
from typing import Annotated, Any, ClassVar

import pandas as pd

MutantDict = Annotated[dict[str, Callable], "Mutant"]


def _mutmut_trampoline(orig, mutants, call_args, call_kwargs, self_arg = None):
    """Forward call to original or mutated function, depending on the environment"""
    import os
    mutant_under_test = os.environ['MUTANT_UNDER_TEST']
    if mutant_under_test == 'fail':
        from mutmut.__main__ import MutmutProgrammaticFailException
        raise MutmutProgrammaticFailException('Failed programmatically')
    elif mutant_under_test == 'stats':
        from mutmut.__main__ import record_trampoline_hit
        record_trampoline_hit(orig.__module__ + '.' + orig.__name__)
        result = orig(*call_args, **call_kwargs)
        return result
    prefix = orig.__module__ + '.' + orig.__name__ + '__mutmut_'
    if not mutant_under_test.startswith(prefix):
        result = orig(*call_args, **call_kwargs)
        return result
    mutant_name = mutant_under_test.rpartition('.')[-1]
    if self_arg:
        # call to a class method where self is not bound
        result = mutants[mutant_name](self_arg, *call_args, **call_kwargs)
    else:
        result = mutants[mutant_name](*call_args, **call_kwargs)
    return result


class DataInterface(ABC):
    """
    数据源接口，定义了所有数据加载器必须遵循的通用方法。
    统一使用symbol参数，支持股票和指数代码格式（如：000001.SZ, 000001.SH）
    """

    def xǁDataInterfaceǁ__init____mutmut_orig(self, cfg: Any = None) -> None:
        self.cfg = cfg

    def xǁDataInterfaceǁ__init____mutmut_1(self, cfg: Any = None) -> None:
        self.cfg = None

    xǁDataInterfaceǁ__init____mutmut_mutants : ClassVar[MutantDict] = {
    'xǁDataInterfaceǁ__init____mutmut_1': xǁDataInterfaceǁ__init____mutmut_1
    }

    def __init__(self, *args, **kwargs):
        result = _mutmut_trampoline(
            object.__getattribute__(self, "xǁDataInterfaceǁ__init____mutmut_orig"),
            object.__getattribute__(self, "xǁDataInterfaceǁ__init____mutmut_mutants"),
            args, kwargs, self)
        return result

    __init__.__signature__ = _mutmut_signature(xǁDataInterfaceǁ__init____mutmut_orig)
    xǁDataInterfaceǁ__init____mutmut_orig.__name__ = 'xǁDataInterfaceǁ__init__'

    @abstractmethod
    def load_stock_daily(
        self, symbol: str, start_date: str, end_date: str, **kwargs: Any
    ) -> pd.DataFrame | None:
        """
        加载股票日线数据。

        Args:
            symbol: 股票代码，支持格式：000001.SZ, 000001.SH 或 6位数字
            start_date: 开始日期，格式：YYYY-MM-DD
            end_date: 结束日期，格式：YYYY-MM-DD
            **kwargs: 其他参数

        Returns:
            包含symbol字段的DataFrame或None
        """
        raise NotImplementedError

    @abstractmethod
    def load_stock_minute(self, symbol: str, **kwargs: Any) -> pd.DataFrame | None:
        """
        加载股票分钟线数据。

        Args:
            symbol: 股票代码，支持格式：000001.SZ, 000001.SH 或 6位数字
            **kwargs: 其他参数

        Returns:
            包含symbol字段的DataFrame或None
        """
        raise NotImplementedError

    @abstractmethod
    def load_index_daily(
        self, symbol: str, start_date: str, end_date: str, **kwargs: Any
    ) -> pd.DataFrame | None:
        """
        加载指数日线数据。

        Args:
            symbol: 指数代码，支持格式：000001.SH, 399001.SZ 等
            start_date: 开始日期，格式：YYYY-MM-DD
            end_date: 结束日期，格式：YYYY-MM-DD
            **kwargs: 其他参数

        Returns:
            包含symbol字段的DataFrame或None
        """
        raise NotImplementedError
