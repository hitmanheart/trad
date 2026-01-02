# 文件路径: tests/autogen/test_generator_legacy_aliases.py
# 文件名: test_generator_legacy_aliases.py
# 功能: autogen.generator 迁移期 legacy alias 契约测试（EvolutionGenerator）

from __future__ import annotations

import importlib
import warnings as pywarnings

import pytest

import autogen.generator as generator_module


def test_generator_module_import_does_not_warn_on_legacy_alias():
    with pywarnings.catch_warnings(record=True) as captured:
        pywarnings.simplefilter("always", DeprecationWarning)
        importlib.reload(generator_module)

    assert not any(isinstance(w.message, DeprecationWarning) for w in captured)


def test_evolution_generator_alias_emits_deprecation_warning_on_access():
    with pytest.warns(DeprecationWarning):
        alias = getattr(generator_module, "EvolutionGenerator")

    assert alias is getattr(generator_module, "StrategyGenerator")
