#!/usr/bin/env python3
"""AI Intelligent Trading System - Unified Entry Point
Support CLI mode and Web interface mode
"""

import argparse
import os
import sys

from zinfra.logging.log_config import get_logger

logger = get_logger(__name__)


def start_web_interface():
    """Start Web interface (Streamlit)"""
    logger.info("Starting Web interface...")
    try:
        import subprocess

        server_port = os.getenv("TRAD_WEB_PORT", "8501").strip()
        if not server_port.isdigit():
            raise ValueError(f"Invalid TRAD_WEB_PORT: {server_port!r}")

        server_address = os.getenv("TRAD_WEB_ADDRESS", "0.0.0.0").strip()
        if not server_address:
            raise ValueError("TRAD_WEB_ADDRESS must not be empty")

        # Use current Python environment to start Streamlit
        cmd = [
            sys.executable,
            "-m",
            "streamlit",
            "run",
            "web_ui.py",
            f"--server.port={server_port}",
            f"--server.address={server_address}",
        ]
        logger.info(f"Executing command: {' '.join(cmd)}")
        result = subprocess.run(cmd, check=True)

        if result.returncode == 0:
            logger.info("Web interface started successfully")
            return 0
        logger.error(f"Web interface startup failed, return code: {result.returncode}")
        return 1
    except subprocess.CalledProcessError as e:
        logger.error(f"Web interface startup failed: {e}")
        return 1
    except Exception as e:
        logger.error(f"Unknown error occurred while starting Web interface: {e}")
        return 1


def start_cli_mode(args):
    """Start CLI mode"""
    logger.info("Starting CLI mode...")
    success = False  # Initialize success flag
    session = None  # Initialize session variable

    try:
        from quant_cli import run_cli
        from zservices.session_manager import session_manager

        # Create new trading session
        session = session_manager.create_session(
            session_type="cli",
            description=f"CLI mode - {args.mode}",
        )

        try:
            # Call CLI core function
            success = run_cli(args, session)
            return 0 if success else 1
        except Exception as e:
            logger.error(f"CLI mode execution failed: {e}")
            if session:
                session.add_log(f"Error: {e}")
            return 1
        finally:
            # Robust finally block: ensure session completion even on failure
            if session:
                try:
                    session.complete(success=success)
                    logger.info(f"CLI session {session.session_id} completed")
                except Exception as e:
                    logger.error(f"Error completing session: {e}")
    except Exception as e:
        logger.error(f"CLI mode startup failed: {e}")
        return 1


def start_strategy_generation(args):
    """Start strategy generation workflow"""
    logger.info("Starting strategy generation workflow...")
    try:
        from zinfra.app_config import get_app_config
        from zinfra.interfaces import IStrategyService

        # Get application configuration and dependency injection container
        app_config = get_app_config()
        container = app_config.get_container()

        # B3: 入口层显式覆盖训练域 share 契约占位符（避免静默缺失）
        from zservices.bootstrap.training_contract_registration import (
            register_training_contract_services,
        )

        register_training_contract_services(container)

        # Get strategy service through dependency injection
        service = container.resolve(IStrategyService)

        # Configure service parameters
        service.strategy_config_name = args.strategy_config
        service.hpo_config_name = args.hpo_config
        service.population_size = args.population_size
        service.top_k = args.top_k

        service.run()
        logger.info("Strategy generation workflow completed")
        return 0
    except Exception as e:
        logger.error(f"Strategy generation workflow failed: {e}")
        return 1


def main():
    """Main entry function"""
    parser = argparse.ArgumentParser(
        description="AI Intelligent Trading System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Usage examples:
    %(prog)s                          # Start Web interface (default)
    %(prog)s --web                    # Explicitly start Web interface
    %(prog)s --cli                    # Start CLI mode
    %(prog)s --cli --mode backtest    # Run backtest
    %(prog)s --cli --mode training    # Run model training
    %(prog)s --cli --mode auto        # Run automatic trading
    %(prog)s --generate-strategy --strategy-config default --hpo-config default
        """,
    )
    # Main mode selection
    mode_group = parser.add_mutually_exclusive_group()
    mode_group.add_argument("--web", action="store_true", help="Start Web interface")
    mode_group.add_argument("--cli", action="store_true", help="Start CLI command line mode")
    mode_group.add_argument(
        "--generate-strategy",
        action="store_true",
        help="Start automatic strategy generation",
    )

    # CLI mode parameters
    cli_group = parser.add_argument_group("CLI mode options")
    cli_group.add_argument(
        "--mode",
        choices=["backtest", "training", "auto", "all"],
        default="backtest",
        help="CLI execution mode",
    )
    cli_group.add_argument("--config", type=str, help="Configuration file name")
    cli_group.add_argument("--start_date", type=str, help="Start date (YYYY-MM-DD)")
    cli_group.add_argument("--end_date", type=str, help="End date (YYYY-MM-DD)")
    cli_group.add_argument("--symbols", type=str, help="Stock code list, comma separated")
    cli_group.add_argument(
        "--require-services",
        action="store_true",
        help="Force check service health status",
    )

    # Strategy generation parameters
    gen_group = parser.add_argument_group("Strategy generation options")
    gen_group.add_argument(
        "--strategy-config",
        type=str,
        default="default",
        help="Strategy configuration file",
    )
    gen_group.add_argument(
        "--hpo-config",
        type=str,
        default="default",
        help="Hyperparameter optimization configuration",
    )
    gen_group.add_argument(
        "--population-size",
        type=int,
        default=20,
        help="Number of strategies per generation",
    )
    gen_group.add_argument("--top-k", type=int, default=3, help="Number of top strategies")

    # Parse arguments
    args = parser.parse_args()

    # Default to Web interface
    if not any([args.web, args.cli, args.generate_strategy]):
        args.web = True

    # Seed policy (B-line):
    # - Training/experimental paths may use randomness, but it must be
    #   reproducible (seeded) and isolated from the trading evidence chain.
    # - Production/backtest paths should avoid randomness entirely; we still set
    #   a deterministic seed to prevent time-based non-reproducibility from
    #   leaking in via dependencies.
    from zcore.utils.random_utils import set_global_seed

    seed_source = "unknown"
    seed_value: int | None = None
    env_seed = os.getenv("TRAD_GLOBAL_SEED")
    if env_seed:
        try:
            seed_value = int(env_seed)
            seed_source = "env:TRAD_GLOBAL_SEED"
        except Exception:
            logger.warning("Invalid TRAD_GLOBAL_SEED=%r; falling back to config", env_seed)
            seed_value = None

    if seed_value is None:
        try:
            from config.unified_config_v2 import get_system_config, get_training_config

            if args.cli and str(args.mode) == "training":
                tcfg = get_training_config()
                seed_raw = (tcfg.environment or {}).get("seed")
                if seed_raw is None:
                    seed_value = int(get_system_config().random_seed)
                    seed_source = "config.system.random_seed"
                else:
                    seed_value = int(seed_raw)
                    seed_source = "config.training.environment.seed"
            else:
                seed_value = int(get_system_config().random_seed)
                seed_source = "config.system.random_seed"
        except Exception as e:
            # Fail-safe: avoid time-based seeds for reproducibility.
            seed_value = 42
            seed_source = f"fallback:42 ({e!s})"
            logger.warning("Failed to load seed from unified config; using fallback seed=42: %s", e)

    used_seed = set_global_seed(seed_value)
    logger.info("Global seed set: %s (source=%s)", used_seed, seed_source)

    # Start based on mode
    if args.web:
        return start_web_interface()
    if args.cli:
        return start_cli_mode(args)
    if args.generate_strategy:
        return start_strategy_generation(args)
    logger.error("No valid execution mode specified")
    return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
