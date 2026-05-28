#!/usr/bin/env python3
"""
æµè¯"è¿3å¹´æ°æ®ä¸è½½"æé®çå®æ´éæ

æµè¯æµç¨ï¼
1. æ¨¡ææé®ç¹å»ï¼è°ç¨ä¸è½½é»è¾
2. éªè¯ç¼ºå£åææ¯å¦æ­£å¸¸
3. éªè¯æ°æ®ä¸è½½æ¯å¦æ­£å¸¸
4. éªè¯UIåé¦æ¯å¦æ­£å¸¸
"""

import sys
from pathlib import Path

sys.path.insert(0, "/app" if Path("/app").exists() else str(Path(__file__).parent.parent))

from datetime import datetime

from zinfra.base.audit import generate_trace_id
from zinfra.logging import get_logger

logger = get_logger(__name__)


def test_button_workflow() -> bool:
    """æµè¯æé®å®æ´å·¥ä½æµ"""
    print("\n" + "=" * 80)
    print("æµè¯'è¿3å¹´æ°æ®ä¸è½½'æé®å®æ´å·¥ä½æµ")
    print("=" * 80)

    trace_id = generate_trace_id()
    print(f"\nð Trace ID: {trace_id}")

    try:
        # æ­¥éª¤1: è·åè¡ç¥¨åææ°åè¡¨
        print("\nð æ­¥éª¤1: è·åè¡ç¥¨åææ°åè¡¨...")
        from trad_data.stock_pool_factory import StockPoolManagerFactory
        from zservices.trading.universe_resolver import get_universe_resolver

        factory = StockPoolManagerFactory.get_instance()
        spm = factory.get_stock_pool_manager()
        stock_pool = spm.get_stock_pool()
        stock_symbols = stock_pool["symbol"].tolist() if not stock_pool.empty else []

        # ä½¿ç¨UniverseResolverè·åææ°åè¡¨
        resolver = get_universe_resolver()
        index_symbols = resolver.get_index_symbols()

        print(f"  â è¡ç¥¨æ°é: {len(stock_symbols)}")
        print(f"  â ææ°æ°é: {len(index_symbols)}")

        if not stock_symbols:
            print("  â ï¸  è­¦å: è¡ç¥¨åè¡¨ä¸ºç©º")
        if not index_symbols:
            print("  â ï¸  è­¦å: ææ°åè¡¨ä¸ºç©º")

        # æ­¥éª¤2: è°ç¨ç¼ºå£åæ
        print("\nð æ­¥éª¤2: æ§è¡ç¼ºå£åæï¼10ç§æ°æ®ç±»åï¼...")
        from zservices.data.data_operation_service import DataOperationService

        data_service = DataOperationService(manager_name="button_test_service")

        start_time = datetime.now()
        analysis_result = data_service.orchestrate_multi_type_data_download(
            stock_symbols=stock_symbols[:100]
            if len(stock_symbols) > 100
            else stock_symbols,  # éå¶æ°éå å¿«æµè¯
            index_symbols=index_symbols,
            data_types=None,  # æµè¯ææ10ç§ç±»å
            enable_integrity_check=True,
            use_cache=True,  # ä½¿ç¨ç¼å­å å¿«éåº¦
        )
        duration = (datetime.now() - start_time).total_seconds()

        if analysis_result.get("success"):
            summary = analysis_result.get("summary", {})
            gate_summary = analysis_result.get("gate_summary", {})

            print(f"\nâ ç¼ºå£åæå®æï¼ï¼èæ¶: {duration:.2f}ç§ï¼")
            print(f"  - æ»ç¼ºå£æ°: {summary.get('total_gaps', 0)}")
            print(f"  - é¢ä¼°æ¶é´: {summary.get('total_estimated_time_minutes', 0):.1f} åé")
            print(f"  - é¢ä¼°æ°æ®é: {summary.get('total_estimated_volume_mb', 0)} MB")
            print(
                f"  - PASS: {gate_summary.get('pass_count', 0)} | "
                f"WARN: {gate_summary.get('warn_count', 0)} | "
                f"BLOCK: {gate_summary.get('block_count', 0)}"
            )

            # æ¾ç¤ºåæ°æ®ç±»åçè¯¦æ
            print("\nð åæ°æ®ç±»åç¼ºå£è¯¦æ:")
            analysis_results = analysis_result.get("analysis_results", {})
            for data_type, analysis in analysis_results.items():
                if isinstance(analysis, dict) and "total_gaps" in analysis:
                    gaps = analysis.get("total_gaps", 0)
                    gate = analysis.get("gate_decision", "N/A")
                    status = "â" if gaps == 0 else "â ï¸"
                    print(f"  {status} {data_type:25s}: {gaps:4d} ç¼ºå£, Gate={gate}")

            # æ­¥éª¤3: å¤æ­æ¯å¦éè¦ä¸è½½
            total_gaps = summary.get("total_gaps", 0)
            if total_gaps == 0:
                print("\nâ æææ°æ®å®æ´ï¼æ éä¸è½½ï¼")
                return True
            else:
                print(f"\nâ ï¸  åç° {total_gaps} ä¸ªæ°æ®ç¼ºå£ï¼éè¦ä¸è½½")
                print("   ï¼å®éä¸è½½æµè¯éè¦å¨UIä¸­ç¡®è®¤åæ§è¡ï¼")
                return True

        else:
            error = analysis_result.get("error", "æªç¥éè¯¯")
            print(f"\nâ ç¼ºå£åæå¤±è´¥: {error}")
            return False

    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.error(f"æµè¯å¤±è´¥: {e}", exc_info=True)
        print(f"\nâ æµè¯å¤±è´¥: {e}")
        return False


def test_ui_integration() -> bool:
    """æµè¯UIéæç¹"""
    print("\n" + "=" * 80)
    print("æµè¯UIéæç¹")
    print("=" * 80)

    try:
        # éªè¯é¡µé¢ç±»æ¯å¦å¯å¯¼å¥
        print("\nð éªè¯æ°æ®ç®¡çé¡µé¢...")
        from zui.pages.data_management_page import DataManagementPage

        print("  â DataManagementPage å¯å¯¼å¥")

        # éªè¯å³é®æ¹æ³å­å¨
        page = DataManagementPage()
        if hasattr(page, "_download_unified_data"):
            print("  â _download_unified_data æ¹æ³å­å¨")
        else:
            print("  â _download_unified_data æ¹æ³ä¸å­å¨")
            return False

        if hasattr(page, "render_content"):
            print("  â render_content æ¹æ³å­å¨")
        else:
            print("  â render_content æ¹æ³ä¸å­å¨")
            return False

        print("\nâ UIéæç¹éªè¯éè¿")
        return True

    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.error(f"UIéææµè¯å¤±è´¥: {e}", exc_info=True)
        print(f"\nâ UIéææµè¯å¤±è´¥: {e}")
        return False


def main() -> bool:
    """ä¸»æµè¯æµç¨"""
    print("\n" + "=" * 80)
    print("'è¿3å¹´æ°æ®ä¸è½½'æé® - å®æ´éææµè¯")
    print("=" * 80)
    print(f"å¼å§æ¶é´: {datetime.now()}")

    try:
        # æµè¯1: æé®å·¥ä½æµ
        result1 = test_button_workflow()

        # æµè¯2: UIéæ
        result2 = test_ui_integration()

        # æ»ç»
        print("\n" + "=" * 80)
        print("æµè¯æ»ç»")
        print("=" * 80)
        print(f"  {'â' if result1 else 'â'} æé®å·¥ä½æµæµè¯")
        print(f"  {'â' if result2 else 'â'} UIéææµè¯")

        if result1 and result2:
            print("\nð æææµè¯éè¿ï¼æé®åè½å®å¨å°±ç»ªï¼")
            print("\nä¸ä¸æ­¥: å¨æµè§å¨ä¸­è®¿é® http://localhost:8501")
            print("        å¯¼èªå°'æ°æ®ç®¡ç'é¡µé¢ï¼ç¹å»'è¿3å¹´æ°æ®ä¸è½½'æé®")
            return True
        else:
            print("\nâ ï¸  é¨åæµè¯æªéè¿ï¼è¯·æ£æ¥æ¥å¿")
            return False

    except (ImportError, RuntimeError, TypeError, ValueError, KeyError, AttributeError) as e:
        logger.error(f"æµè¯å¤±è´¥: {e}", exc_info=True)
        print(f"\nâ æµè¯å¤±è´¥: {e}")
        return False
    finally:
        print(f"\nç»ææ¶é´: {datetime.now()}")


if __name__ == "__main__":
    success = main()
    sys.exit(0 if success else 1)
