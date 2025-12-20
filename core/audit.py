"""Legacy audit import surface (compat shim).

Historically some code/tests referenced `core.audit.*`. The canonical audit
utilities live in `zinfra.base.audit`.
"""

from zinfra.base.audit import audit_logger, generate_trace_id

__all__ = ["audit_logger", "generate_trace_id"]

