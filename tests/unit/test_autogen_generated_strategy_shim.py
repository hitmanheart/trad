# 文件路径: tests/unit/test_autogen_generated_strategy_shim.py
# 文件名: test_autogen_generated_strategy_shim.py
# 功能: 回归保护——autogen.generated_strategy 仅作为 shim，必须指向 canonical（zservices.autogen）。

from __future__ import annotations


def test_autogen_generated_strategy_is_shim_to_zservices() -> None:
    from autogen.generated_strategy import GeneratedStrategy as Legacy
    from zservices.autogen.generated_strategy import GeneratedStrategy as Canonical

    assert Legacy is Canonical
