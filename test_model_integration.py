#!/usr/bin/env python3
"""KMeans+Transformer模型集成测试
验证模型训练、版本化和管理功能的完整流程
"""

import tempfile
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from zcore.market_env.ml_models import KMeansTransformerModel, ModelConfig
from zservices.market_env.data_adapters import MarketEnvironmentAnalyzer
from zservices.market_env.model_management import ModelManager


def create_comprehensive_test_data(n_samples: int = 1000) -> pd.DataFrame:
    """创建综合测试数据"""
    np.random.seed(42)

    # 生成时间序列
    start_date = datetime.now() - timedelta(days=n_samples)
    dates = [start_date + timedelta(days=i) for i in range(n_samples)]

    # 生成基础价格数据
    base_price = 100
    prices = []
    volumes = []

    for i in range(n_samples):
        # 模拟不同市场环境的价格行为
        if i < n_samples // 3:  # 上涨趋势
            trend = 0.001
            volatility = 0.01
        elif i < 2 * n_samples // 3:  # 震荡市场
            trend = 0
            volatility = 0.02
        else:  # 下跌趋势
            trend = -0.001
            volatility = 0.015

        # 价格变化
        change = np.random.normal(trend, volatility)
        base_price *= (1 + change)
        prices.append(base_price)

        # 成交量
        volume = np.random.lognormal(10, 1)
        volumes.append(volume)

    # 计算技术指标
    df = pd.DataFrame({
        "date": dates,
        "close": prices,
        "volume": volumes,
    })

    # 添加开高低价
    df["open"] = df["close"].shift(1).fillna(df["close"].iloc[0])
    df["high"] = df[["open", "close"]].max(axis=1) * (1 + np.random.uniform(0, 0.01, len(df)))
    df["low"] = df[["open", "close"]].min(axis=1) * (1 - np.random.uniform(0, 0.01, len(df)))

    # 计算收益率
    df["pct_chg"] = df["close"].pct_change().fillna(0)

    # 计算波动率
    df["volatility"] = df["pct_chg"].rolling(20).std().fillna(0.01)

    # 计算RSI
    delta = df["close"].diff()
    gain = (delta.where(delta > 0, 0)).rolling(14).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(14).mean()
    rs = gain / loss
    df["rsi"] = 100 - (100 / (1 + rs))
    df["rsi"] = df["rsi"].fillna(50)

    # 计算MACD
    ema12 = df["close"].ewm(span=12).mean()
    ema26 = df["close"].ewm(span=26).mean()
    df["macd"] = ema12 - ema26
    df["macd"] = df["macd"].fillna(0)

    return df


def test_model_training_pipeline():
    """测试模型训练流水线"""
    print("🧪 测试模型训练流水线...")

    # 创建测试数据
    data = create_comprehensive_test_data(800)
    print(f"   测试数据: {len(data)} 行")

    # 准备特征
    feature_cols = [
        "open", "high", "low", "close", "volume",
        "pct_chg", "volatility", "rsi", "macd",
    ]
    features = data[feature_cols].values

    # 配置模型
    config = ModelConfig(
        n_clusters=5,
        sequence_length=20,
        num_epochs=10,
        batch_size=32,
        learning_rate=0.001,
    )

    # 创建模型
    model = KMeansTransformerModel(config)

    try:
        # 训练模型
        print("   开始训练...")
        metrics = model.train(features)

        print("✅ 训练完成")
        print(f"   轮廓系数: {metrics.silhouette_score:.4f}")
        print(f"   准确率: {metrics.accuracy:.4f}")
        print(f"   训练时间: {metrics.training_time:.2f}秒")

        # 测试预测
        test_data = create_comprehensive_test_data(100)
        test_features = test_data[feature_cols].values

        kmeans_labels, transformer_probs = model.predict(test_features)
        print(f"   预测结果: KMeans标签 {len(np.unique(kmeans_labels))} 类")
        print(f"   Transformer概率形状: {transformer_probs.shape}")

        return model, metrics

    except Exception as e:
        print(f"❌ 训练失败: {e}")
        raise


def test_model_persistence():
    """测试模型持久化"""
    print("\n💾 测试模型持久化...")

    # 创建临时目录
    with tempfile.TemporaryDirectory() as temp_dir:
        model_path = Path(temp_dir) / "test_model.pkl"

        # 训练模型
        model, _ = test_model_training_pipeline()

        try:
            # 保存模型
            model.save_model(str(model_path))
            print(f"   模型已保存: {model_path}")

            # 创建新模型实例并加载
            new_model = KMeansTransformerModel(model.config)
            new_model.load_model(str(model_path))
            print("   模型加载成功")

            # 验证模型信息
            info = new_model.get_model_info()
            print(f"   模型信息: {info['model_type']}")
            print(f"   特征数量: {info['feature_count']}")
            print(f"   聚类数量: {info['cluster_count']}")

            return True

        except Exception as e:
            print(f"❌ 持久化测试失败: {e}")
            return False


def test_model_management_service():
    """测试模型管理服务"""
    print("\n🏗️ 测试模型管理服务...")

    # 创建临时目录
    with tempfile.TemporaryDirectory() as temp_dir:
        try:
            # 创建模型管理器
            manager = ModelManager(temp_dir)
            print("   模型管理器创建成功")

            # 准备训练数据
            data = create_comprehensive_test_data(500)
            feature_cols = [
                "open", "high", "low", "close", "volume",
                "pct_chg", "volatility", "rsi", "macd",
            ]
            training_data = data[feature_cols]

            # 配置模型
            config = ModelConfig(
                n_clusters=3,
                sequence_length=15,
                num_epochs=5,
                batch_size=16,
            )

            # 通过管理器训练模型
            print("   开始通过管理器训练模型...")
            version_id = manager.train_model(
                config,
                training_data,
                description="集成测试模型",
                tags=["test", "integration"],
            )
            print(f"   训练完成，版本ID: {version_id}")

            # 加载模型
            loaded_model = manager.load_model(version_id)
            print("   模型加载成功")

            # 获取模型信息
            info = loaded_model.get_model_info()
            print(f"   模型类型: {info['model_type']}")

            return True

        except Exception as e:
            print(f"❌ 模型管理服务测试失败: {e}")
            return False


def test_data_adapter_integration():
    """测试数据适配器集成"""
    print("\n🔗 测试数据适配器集成...")

    try:
        # 创建市场环境分析器
        analyzer = MarketEnvironmentAnalyzer()
        print("   市场环境分析器创建成功")

        # 创建测试数据
        data = create_comprehensive_test_data(200)

        # 分析市场环境
        result = analyzer.analyze_market_environment(data)
        print(f"   市场环境分析结果: {result.environment}")
        print(f"   置信度: {result.confidence:.4f}")
        print(f"   波动率状态: {result.volatility_state}")
        print(f"   趋势方向: {result.trend_direction}")

        return True

    except Exception as e:
        print(f"❌ 数据适配器集成测试失败: {e}")
        return False


def main():
    """主测试函数"""
    print("=" * 60)
    print("🚀 KMeans+Transformer模型集成测试")
    print("=" * 60)

    test_results = []

    # 测试1: 模型训练流水线
    try:
        test_model_training_pipeline()
        test_results.append(("模型训练流水线", True))
    except Exception as e:
        print(f"❌ 模型训练流水线测试失败: {e}")
        test_results.append(("模型训练流水线", False))

    # 测试2: 模型持久化
    try:
        result = test_model_persistence()
        test_results.append(("模型持久化", result))
    except Exception as e:
        print(f"❌ 模型持久化测试异常: {e}")
        test_results.append(("模型持久化", False))

    # 测试3: 模型管理服务
    try:
        result = test_model_management_service()
        test_results.append(("模型管理服务", result))
    except Exception as e:
        print(f"❌ 模型管理服务测试异常: {e}")
        test_results.append(("模型管理服务", False))

    # 测试4: 数据适配器集成
    try:
        result = test_data_adapter_integration()
        test_results.append(("数据适配器集成", result))
    except Exception as e:
        print(f"❌ 数据适配器集成测试异常: {e}")
        test_results.append(("数据适配器集成", False))

    # 输出测试结果
    print("\n" + "=" * 60)
    print("📊 测试结果汇总")
    print("=" * 60)

    passed = 0
    total = len(test_results)

    for test_name, result in test_results:
        status = "✅ 通过" if result else "❌ 失败"
        print(f"   {test_name}: {status}")
        if result:
            passed += 1

    print(f"\n总计: {passed}/{total} 测试通过")

    if passed == total:
        print("🎉 所有测试通过！模型集成功能正常")
        return 0
    print("💥 部分测试失败，请检查错误信息")
    return 1


if __name__ == "__main__":
    exit(main())
