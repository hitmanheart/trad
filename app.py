#!/usr/bin/env python3
"""AI Intelligent Trading System - Web entry point."""

import argparse
import os
import sys

from zinfra.bootstrap_seed_policy import resolve_bootstrap_seed
from zinfra.logging.log_config import configure_logging, get_logger

configure_logging()
logger = get_logger(__name__)
APP_ENTRYPOINT_EXCEPTIONS = (
    ImportError,
    ModuleNotFoundError,
    RuntimeError,
    OSError,
    TypeError,
    ValueError,
    AttributeError,
)


def start_web_interface() -> int:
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
        logger.info("Executing command: %s", " ".join(cmd))
        result = subprocess.run(cmd, check=True)

        if result.returncode == 0:
            logger.info("Web interface started successfully")
            return 0
        logger.error("Web interface startup failed, return code: %s", result.returncode)
        return 1
    except subprocess.CalledProcessError as e:
        logger.error("Web interface startup failed: %s", e)
        return 1
    except APP_ENTRYPOINT_EXCEPTIONS as e:
        logger.error("Unknown error occurred while starting Web interface: %s", e)
        return 1


def main() -> int:
    """Main entry function"""
    parser = argparse.ArgumentParser(
        description="AI Intelligent Trading System",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""Usage examples:
    %(prog)s                          # Start Web interface (default)
    %(prog)s --web                    # Explicitly start Web interface
        """,
    )
    parser.add_argument("--web", action="store_true", help="Start Web interface")

    # Parse arguments
    args = parser.parse_args()

    if not args.web:
        args.web = True

    from zcore.utils.random_utils import set_global_seed

    seed_value, seed_source = resolve_bootstrap_seed(args)
    used_seed = set_global_seed(seed_value)
    logger.info("Global seed set: %s (source=%s)", used_seed, seed_source)

    # Start based on mode
    if args.web:
        return start_web_interface()
    logger.error("No valid execution mode specified")
    return 1


if __name__ == "__main__":
    exit_code = main()
    sys.exit(exit_code)
