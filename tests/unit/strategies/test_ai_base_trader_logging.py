"""
文件路径：tests/unit/strategies/test_ai_base_trader_logging.py
文件名：test_ai_base_trader_logging.py
文件职责：覆盖 strategies.ai_traders.ai_base_trader 中本轮 G004 日志位点，确保参数化日志替换后原有可观测语义保持稳定。
"""

from __future__ import annotations

import logging
from collections.abc import Iterator, Mapping
from typing import cast

import pytest
from stable_baselines3.common.base_class import BaseAlgorithm

import strategies.ai_traders.ai_base_trader as trader_module
from share.interfaces import IModelArtifactStore
from share.interfaces.i_model_artifact_store import ModelArtifactMetadata
from strategies.ai_traders.ai_base_trader import (
    BaseEnvTrader,
    EvaluationMetrics,
    ModelNotFoundError,
    ModelPersistenceError,
)
from strategies.ai_traders.expert_contracts import PerformanceFeedback


class _DummyTrader(BaseEnvTrader):
    def __init__(self, evaluations: dict[object, EvaluationMetrics | Exception] | None = None) -> None:
        super().__init__({"trader_id": "dummy", "version": "1.0.0"})
        self._evaluations = evaluations or {}

    def create_environment(self) -> object:
        return None

    def train_model(self, data: object | None = None) -> object:
        _ = data
        raise NotImplementedError

    def prepare_data(self) -> object:
        return None

    def evaluate_training_result(
        self,
        model: object,
        validation_data: object | None = None,
    ) -> EvaluationMetrics:
        _ = validation_data
        if model in self._evaluations:
            result = self._evaluations[model]
            if isinstance(result, Exception):
                raise result
            return result
        return super().evaluate_training_result(model, validation_data)


class _StoreStub(IModelArtifactStore):
    def __init__(self) -> None:
        self.saved: list[dict[str, object]] = []
        self.load_result: object = None
        self.list_result: list[ModelArtifactMetadata] = []
        self.save_error: Exception | None = None
        self.load_error: Exception | None = None
        self.list_error: Exception | None = None

    def save_model(
        self,
        *,
        model_key: str,
        model_obj: object,
        metadata: Mapping[str, object] | None = None,
    ) -> str:
        if self.save_error is not None:
            raise self.save_error
        self.saved.append({"model_key": model_key, "model_obj": model_obj, "metadata": metadata or {}})
        return f"saved:{model_key}"

    def load_model(self, *, artifact_id: str) -> object:
        _ = artifact_id
        if self.load_error is not None:
            raise self.load_error
        return self.load_result

    def list_models(self, *, prefix: str | None = None) -> list[ModelArtifactMetadata]:
        _ = prefix
        if self.list_error is not None:
            raise self.list_error
        return self.list_result


def _feedback() -> PerformanceFeedback:
    return PerformanceFeedback(
        prediction_id="pred-1",
        prediction_accuracy=0.8123,
        actual_return=0.05,
        risk_adjusted_return=0.03,
    )


def test_ai_base_trader_predict_and_weight_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    trader = _DummyTrader()

    caplog.set_level(logging.INFO)

    monkeypatch.setattr(trader, "_basic_predict", lambda features: (_ for _ in ()).throw(RuntimeError("predict boom")))
    out = trader.predict({"x": 1})
    assert getattr(out.action, "value", out.action) == "hold"
    assert "专家预测失败 dummy: predict boom" in caplog.text

    caplog.clear()
    assert trader.update_weights(_feedback()) is True
    assert "更新模型权重 dummy: 准确率=0.812" in caplog.text

    caplog.clear()
    class _BrokenPerformanceHistory:
        def append(self, item: object) -> None:
            _ = item
            raise RuntimeError("history boom")

    monkeypatch.setattr(trader, "_performance_history", _BrokenPerformanceHistory(), raising=False)
    assert trader.update_weights(_feedback()) is False
    assert "更新模型权重失败 dummy: history boom" in caplog.text


def test_ai_base_trader_evaluation_and_selection_logging(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)

    trader = _DummyTrader()
    metrics = trader.evaluate_training_result(object(), validation_data=[1, 2, 3])
    assert metrics.metadata["status"] == "no_data"
    assert "开始历史残留训练结果评估: dummy" in caplog.text
    assert "历史残留训练评估未接入真实评估管线: dummy (status=no_data)" in caplog.text

    caplog.clear()
    none_model, details = trader.select_best_model([])
    assert none_model is None
    assert details["selection_method"] == "none"
    assert "开始历史残留模型选择: dummy, 候选模型数量: 0" in caplog.text
    assert "历史残留模型选择时没有候选模型: dummy" in caplog.text

    caplog.clear()
    only_model = object()
    best_model, details = trader.select_best_model([only_model])
    assert best_model is only_model
    assert details["selection_method"] == "single_candidate"
    assert "历史残留模型选择只有一个候选模型，直接选择: dummy" in caplog.text

    caplog.clear()
    m1 = object()
    m2 = object()
    trader = _DummyTrader(
        {
            m1: EvaluationMetrics(
                accuracy=0.2,
                sharpe_ratio=1.5,
                max_drawdown=-0.1,
                total_return=0.12,
                win_rate=0.55,
            ),
            m2: RuntimeError("eval boom"),
        }
    )
    best_model, details = trader.select_best_model([m1, m2])
    assert best_model is m1
    assert details["selection_method"] == "fitness_score"
    assert "历史残留候选模型 0 评估完成: 综合评分" in caplog.text
    assert "历史残留候选模型 1 评估失败: eval boom" in caplog.text
    assert "历史残留模型选择完成: dummy, 选择模型 0, method=fitness_score" in caplog.text

    caplog.clear()
    class _BrokenModelList(list[object]):
        def __iter__(self) -> Iterator[object]:
            raise RuntimeError("iterate boom")

    best_model, details = trader.select_best_model(_BrokenModelList([m1, m2]))
    assert best_model is None
    assert details["selection_method"] == "failed_selection_error"
    assert "历史残留模型选择异常: dummy - iterate boom" in caplog.text


def test_ai_base_trader_artifact_logging(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)

    trader = _DummyTrader()
    trader.auto_save_after_training()
    assert "交易器 dummy 未注入 IModelArtifactStore，跳过训练后自动保存" in caplog.text

    caplog.clear()
    store = _StoreStub()
    trader.set_model_artifact_store(store)
    monkeypatch.setattr(trader, "save_model", lambda metadata=None: (_ for _ in ()).throw(RuntimeError("auto save boom")))
    trader.auto_save_after_training()
    assert "交易器 dummy 训练后自动保存失败: auto save boom" in caplog.text

    caplog.clear()
    trader = _DummyTrader()
    trader.model = cast(BaseAlgorithm, object())
    store = _StoreStub()
    trader.set_model_artifact_store(store)
    result = trader.save_model()
    assert result == "saved:dummy_1.0.0"
    assert "交易器 dummy 模型保存成功: dummy_1.0.0" in caplog.text

    caplog.clear()
    store.save_error = RuntimeError("save boom")
    with pytest.raises(ModelPersistenceError):
        trader.save_model()
    assert "交易器 dummy 模型保存失败: save boom" in caplog.text

    caplog.clear()
    trader = _DummyTrader()
    assert trader.load_model() is False
    assert "交易器 dummy 未注入 IModelArtifactStore，跳过模型加载" in caplog.text

    caplog.clear()
    trader.set_model_artifact_store(store := _StoreStub())
    store.load_result = "not-an-int"
    assert trader.load_model(model_cls=int) is True
    assert "模型 dummy_1.0.0 的类型与期望不一致: str" in caplog.text
    assert "交易器 dummy 模型加载成功: dummy_1.0.0" in caplog.text

    caplog.clear()
    store.load_error = ModelNotFoundError("missing")
    assert trader.load_model() is False
    assert "交易器 dummy 的模型 dummy_1.0.0 未找到" in caplog.text

    caplog.clear()
    store.load_error = RuntimeError("load boom")
    assert trader.load_model() is False
    assert "交易器 dummy 模型加载失败: load boom" in caplog.text

    caplog.clear()
    trader = _DummyTrader()
    assert trader.get_model_metadata() is None
    assert "交易器 dummy 未注入 IModelArtifactStore，无法获取元数据" in caplog.text

    caplog.clear()
    trader.set_model_artifact_store(store := _StoreStub())
    store.list_error = RuntimeError("meta boom")
    assert trader.get_model_metadata() is None
    assert "获取模型元数据失败: meta boom" in caplog.text

    caplog.clear()
    store.list_error = None
    store.list_result = [{"model_key": "dummy_1.0.0"}]
    assert trader.get_model_metadata() == {"model_key": "dummy_1.0.0"}

    caplog.clear()
    store.list_error = RuntimeError("list boom")
    assert trader.list_saved_models() == {}
    assert "列出已保存模型失败: list boom" in caplog.text

    caplog.clear()
    assert trader.delete_model() is False
    assert "delete_model 未实现（需要 IModelArtifactStore 扩展 delete 接口）: dummy_1.0.0" in caplog.text

    caplog.clear()
    original_warning = trader_module.logger.warning

    def _boom_warning(message: str, *args: object, **kwargs: object) -> None:
        _ = message, args, kwargs
        raise RuntimeError("delete boom")

    monkeypatch.setattr(trader_module.logger, "warning", _boom_warning)
    assert trader.delete_model() is False
    monkeypatch.setattr(trader_module.logger, "warning", original_warning)
    assert "交易器 dummy 模型删除失败: delete boom" in caplog.text
