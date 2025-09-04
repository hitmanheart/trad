# Execution Abstraction Layer (EAL) package
# This package contains abstract interfaces for order execution, matching, and portfolio management

from .i_execution import IExecution
from .i_fee_model import IFeeModel
from .i_order import IOrder
from .i_portfolio import IPortfolio
from .i_reconciler import IReconciler
from .i_slippage_model import ISlippageModel
from .i_trade import ITrade

__all__ = [
    "IExecution",
    "IFeeModel",
    "IOrder",
    "IPortfolio",
    "IReconciler",
    "ISlippageModel",
    "ITrade",
]
