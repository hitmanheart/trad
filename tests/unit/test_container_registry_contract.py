"""
文件路径: tests/unit/test_container_registry_contract.py
文件名: test_container_registry_contract.py
文件职责: 主 DI 容器（SSOT: zinfra.di.container.Container）的最小契约测试。
"""

from __future__ import annotations

from typing import get_type_hints

import pytest

from zinfra.di.container import (
    Container,
    ContainerDiagnostics,
    DependencyResolutionError,
    LifecycleScope,
    RegistrationInfo,
)


class _Dummy:
    def __init__(self, value: int = 1) -> None:
        self.value = value


def test_try_resolve_returns_none_when_missing() -> None:
    Container.clear_instance()
    c = Container.get_instance()

    assert c.try_resolve("missing_service") is None


def test_resolve_raises_when_missing() -> None:
    Container.clear_instance()
    c = Container.get_instance()

    with pytest.raises(DependencyResolutionError):
        c.resolve("missing_service")


def test_register_instance_and_resolve_by_string_key() -> None:
    Container.clear_instance()
    c = Container.get_instance()

    inst = _Dummy(7)
    c.register_instance("dummy", inst, allow_override=True)
    assert c.is_registered("dummy") is True
    got: _Dummy = c.resolve("dummy")
    assert got is inst
    assert got.value == 7


def test_register_factory_singleton_returns_same_instance() -> None:
    Container.clear_instance()
    c = Container.get_instance()

    c.register_factory(
        _Dummy,
        lambda _c: _Dummy(3),  # noqa: ARG005
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )

    assert c.is_registered(_Dummy) is True
    a: _Dummy = c.resolve(_Dummy)
    b: _Dummy = c.resolve(_Dummy)
    assert a is b
    assert a.value == 3


def test_register_callable_by_string_key_singleton_returns_same_instance() -> None:
    """For string keys, use `register(..., implementation=callable)` instead of `register_factory`."""
    Container.clear_instance()
    c = Container.get_instance()

    c.register(
        "dummy_string_singleton",
        lambda: _Dummy(9),
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )

    a: _Dummy = c.resolve("dummy_string_singleton")
    b: _Dummy = c.resolve("dummy_string_singleton")
    assert a is b
    assert a.value == 9


def test_container_diagnostics_annotations_do_not_regress() -> None:
    registration_hints = get_type_hints(Container.get_registrations)
    diagnostics_hints = get_type_hints(Container.get_diagnostics)

    assert registration_hints["return"] == list[RegistrationInfo]
    assert diagnostics_hints["return"] is ContainerDiagnostics

    container = Container()
    container.register_instance("demo", _Dummy(), allow_override=True)

    diagnostics = container.get_diagnostics()
    assert diagnostics["registrations_count"] == 1
    assert diagnostics["singletons_count"] == 1
