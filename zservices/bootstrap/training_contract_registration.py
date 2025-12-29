"""训练域 Share 契约的 zservices 侧装配入口（B2）。

说明：
- zinfra 层不允许依赖 zservices，因此 zinfra 只能注册占位符；
- zservices 提供“可选的覆盖注册”函数，供上层（B3 consumers / app entrypoint）
  在启动时显式调用，完成真实实现的注入；
- 本模块不在 import 时执行注册，避免隐式副作用。
"""

from __future__ import annotations

from zinfra.di.container import Container, LifecycleScope


def register_training_contract_services(container: Container) -> None:
    """将训练域依赖的 Share 接口实现注册到容器中（允许覆盖占位符）。"""
    from share.interfaces import INewsFeatureProvider
    from zservices.training.news_feature_provider_impl import NewsFeatureProvider

    container.register(
        INewsFeatureProvider,
        lambda: NewsFeatureProvider(),
        scope=LifecycleScope.SINGLETON,
        allow_override=True,
    )
