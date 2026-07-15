"""Factory testing object contract tests."""

# 文件路径：tests/unit/zinfra/test_factory_testing_object_contract.py
# 文件名：test_factory_testing_object_contract.py
# 文件职责：验证工厂测试辅助工具类型边界收窄后仍保持 mock 与上下文恢复契约。

from __future__ import annotations

from collections.abc import Mapping
from inspect import signature

import zinfra.base as zinfra_base
import zinfra.base.factory_base as factory_base
from zinfra.base.factory_base import BaseFactory, FactoryRegistration
from zinfra.base.factory_testing import MockFactory, TestFactoryHelper, create_factory_test_suite


class SampleService:
    def run(self) -> str:
        return "real"


class SampleFactory(BaseFactory[object]):
    def _validate_type(self, cls: type[object]) -> None:
        return None


def test_mock_factory_creates_registered_mock_instance() -> None:
    factory: MockFactory[object] = MockFactory(config={"mode": "unit"})
    mock = factory.register_mock("sample", SampleService)

    factory.set_mock_behavior("sample", "run", return_value="ok")

    assert factory.create("sample") is mock
    assert factory.get_mock_instance("sample") is mock


def test_base_factory_config_and_registration_contracts_do_not_regress() -> None:
    init_sig = signature(BaseFactory.__init__)
    config_property = vars(BaseFactory)["config"]
    assert isinstance(config_property, property)
    config_getter = config_property.fget
    assert config_getter is not None
    config_sig = signature(config_getter)
    update_config_sig = signature(BaseFactory.update_config)

    assert init_sig.parameters["config"].annotation == Mapping[str, object] | None
    assert config_sig.return_annotation == dict[str, object]
    assert update_config_sig.parameters["config"].annotation == Mapping[str, object]

    registration = FactoryRegistration(cls=SampleService, args=("x",), kwargs={"mode": "unit"})
    assert registration.cls is SampleService
    assert registration.args == ("x",)
    assert registration.kwargs == {"mode": "unit"}


def test_test_factory_helper_restores_factory_state() -> None:
    factory = SampleFactory("sample")
    factory.register("before", SampleService)

    with TestFactoryHelper(factory) as helper:
        factory.register("inside", SampleService)
        helper.assert_registered("inside")

    assert factory.has_type("before") is True
    assert factory.has_type("inside") is False


def test_create_factory_test_suite_returns_stable_payload() -> None:
    suite = create_factory_test_suite(SampleFactory)

    test_cases = suite["test_cases"]
    mock_classes = suite["mock_classes"]

    assert suite["factory_class"] is SampleFactory
    assert isinstance(test_cases, list)
    assert "test_creation" in test_cases
    assert isinstance(mock_classes, list)
    assert len(mock_classes) == 2
    assert suite["helper_class"] is TestFactoryHelper


def test_global_factory_registry_surface_is_retired() -> None:
    assert not hasattr(zinfra_base, "FactoryRegistry")
    assert not hasattr(factory_base, "FactoryRegistry")
