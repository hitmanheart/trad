#!/usr/bin/env python3
"""
验证AkShare新闻接口的真实可用性
基于用户提供的接口：news_cctv、stock_news_em、index_news_sentiment_scope
"""


def test_news_cctv():
    """测试CCTV新闻联播文本数据"""
    print("=== 测试CCTV新闻联播接口 ===")

    try:
        import akshare as ak

        # CCTV新闻联播文本数据
        news_cctv_df = ak.news_cctv(date="20241230")

        if not news_cctv_df.empty:
            print(f"✅ CCTV新闻联播 - 成功获取 {len(news_cctv_df)} 条")
            print("数据字段:", list(news_cctv_df.columns))

            # 查看样本数据
            sample = news_cctv_df.iloc[0]
            print("示例数据:")
            print(f"  日期: {sample.get('date', 'N/A')}")
            print(f"  标题: {sample.get('title', 'N/A')[:50]}...")
            print(f"  内容: {sample.get('content', 'N/A')[:100]}...")

            return {
                "interface": "news_cctv",
                "status": "working",
                "count": len(news_cctv_df),
                "fields": list(news_cctv_df.columns),
                "sample": news_cctv_df.head(3).to_dict("records"),
            }
        else:
            print("❌ CCTV新闻联播 - 无数据")
            return {"interface": "news_cctv", "status": "empty"}

    except Exception as e:
        print(f"❌ CCTV新闻联播 - 错误: {e}")
        return {"interface": "news_cctv", "status": "error", "error": str(e)}


def test_stock_news_em():
    """测试东方财富个股新闻"""
    print("\n=== 测试东方财富个股新闻 ===")

    try:
        import akshare as ak

        # 东方财富个股新闻
        stock_news_df = ak.stock_news_em(symbol="000001")

        if not stock_news_df.empty:
            print(f"✅ 东方财富个股新闻 - 成功获取 {len(stock_news_df)} 条")
            print("数据字段:", list(stock_news_df.columns))

            # 查看样本数据
            sample = stock_news_df.iloc[0]
            print("示例数据:")
            print(f"  新闻标题: {sample.get('新闻标题', 'N/A')}")
            print(f"  发布时间: {sample.get('发布时间', 'N/A')}")
            print(f"  新闻内容: {sample.get('新闻内容', 'N/A')[:100]}...")
            print(f"  来源: {sample.get('文章来源', 'N/A')}")

            return {
                "interface": "stock_news_em",
                "status": "working",
                "count": len(stock_news_df),
                "fields": list(stock_news_df.columns),
                "sample": stock_news_df.head(3).to_dict("records"),
            }
        else:
            print("❌ 东方财富个股新闻 - 无数据")
            return {"interface": "stock_news_em", "status": "empty"}

    except Exception as e:
        print(f"❌ 东方财富个股新闻 - 错误: {e}")
        return {"interface": "stock_news_em", "status": "error", "error": str(e)}


def test_index_news_sentiment_scope():
    """测试指数新闻情绪"""
    print("\n=== 测试指数新闻情绪接口 ===")

    try:
        import akshare as ak

        # 指数新闻情绪
        sentiment_df = ak.index_news_sentiment_scope(symbol="000001")

        if not sentiment_df.empty:
            print(f"✅ 指数新闻情绪 - 成功获取 {len(sentiment_df)} 条")
            print("数据字段:", list(sentiment_df.columns))

            # 查看样本数据
            sample = sentiment_df.iloc[0]
            print("示例数据:")
            print(f"  字段: {list(sentiment_df.columns)}")
            print(f"  样本: {sample.to_dict()}")

            return {
                "interface": "index_news_sentiment_scope",
                "status": "working",
                "count": len(sentiment_df),
                "fields": list(sentiment_df.columns),
                "sample": sentiment_df.head(3).to_dict("records"),
            }
        else:
            print("❌ 指数新闻情绪 - 无数据")
            return {"interface": "index_news_sentiment_scope", "status": "empty"}

    except Exception as e:
        print(f"❌ 指数新闻情绪 - 错误: {e}")
        return {"interface": "index_news_sentiment_scope", "status": "error", "error": str(e)}


def test_additional_akshare_news():
    """测试其他AkShare新闻接口"""
    print("\n=== 测试其他AkShare新闻接口 ===")

    interfaces = [
        ("stock_news_sina", "新浪财经新闻"),
        ("stock_news_finance_sina", "新浪财经财经新闻"),
        ("news_economic_baidu", "百度经济热点"),
    ]

    results = []

    for func_name, desc in interfaces:
        try:
            import akshare as ak

            func = getattr(ak, func_name, None)
            if func:
                if func_name == "stock_news_sina":
                    df = func(symbol="000001", page=1)
                elif func_name == "stock_news_finance_sina" or func_name == "news_economic_baidu":
                    df = func()
                else:
                    df = func()

                if not df.empty:
                    print(f"✅ {desc} - 成功获取 {len(df)} 条")
                    results.append(
                        {
                            "interface": func_name,
                            "description": desc,
                            "status": "working",
                            "count": len(df),
                            "fields": list(df.columns),
                        }
                    )
                else:
                    print(f"⚠️ {desc} - 无数据")
                    results.append({"interface": func_name, "description": desc, "status": "empty"})
            else:
                print(f"⚠️ {desc} - 接口不存在")
                results.append({"interface": func_name, "description": desc, "status": "not_found"})

        except Exception as e:
            print(f"❌ {desc} - 错误: {e}")
            results.append({"interface": func_name, "description": desc, "status": "error", "error": str(e)})

    return results


def evaluate_for_project():
    """评估接口对项目的适用性"""
    print("\n" + "=" * 60)
    print("🎯 接口适用性评估")
    print("=" * 60)

    # 运行所有测试
    results = []

    results.append(test_news_cctv())
    results.append(test_stock_news_em())
    results.append(test_index_news_sentiment_scope())
    results.extend(test_additional_akshare_news())

    # 分类总结
    working = [r for r in results if r.get("status") == "working"]
    errors = [r for r in results if r.get("status") in ["error", "empty", "not_found"]]

    print("\n📊 测试结果汇总:")
    print(f"✅ 可用接口: {len(working)} 个")
    print(f"❌ 不可用接口: {len(errors)} 个")

    # 推荐用于项目的接口
    print("\n🚀 推荐用于项目的接口:")

    for interface in working:
        print(f"\n{interface.get('interface', 'Unknown')}:")
        print(f"  状态: {interface['status']}")
        print(f"  数据量: {interface['count']} 条")
        print(f"  字段: {interface['fields']}")

        # 适用性分析
        if "新闻标题" in str(interface.get("fields", [])):
            print("  ✅ 适用：包含新闻标题字段")
        if "发布时间" in str(interface.get("fields", [])):
            print("  ✅ 适用：包含时间字段")
        if "新闻内容" in str(interface.get("fields", [])):
            print("  ✅ 适用：包含内容字段")

    return working


if __name__ == "__main__":
    working_interfaces = evaluate_for_project()
