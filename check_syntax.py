import os
import py_compile
import sys
import traceback

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
files = [
    os.path.join(BASE_DIR, "quant_cli.py"),
    os.path.join(BASE_DIR, "long_term_backtest.py"),
    os.path.join(BASE_DIR, "core", "backtest_training_control_center.py"),
    os.path.join(BASE_DIR, "core", "system_status.py"),
    os.path.join(BASE_DIR, "strategies", "adaptive_threshold_system.py"),
    os.path.join(BASE_DIR, "tushare_api_discovery.py"),
    os.path.join(BASE_DIR, "backtest", "engine", "backtest_engine.py"),
]

failed = False
log_path = os.path.join(BASE_DIR, "check_syntax.log")

with open(log_path, "w", encoding="utf-8") as log:
    for f in files:
        try:
            py_compile.compile(f, doraise=True)
            msg = f"OK: {f}\n"
            log.write(msg)
            print(msg, end="")
        except Exception:
            failed = True
            log.write(f"ERROR in {f}:\n")
            print(f"ERROR in {f}:")
            traceback.print_exc(file=log)
    if not failed:
        log.write("ALL FILES COMPILED SUCCESSFULLY\n")
        print("ALL FILES COMPILED SUCCESSFULLY")
    else:
        log.write("COMPILATION FAILED\n")
        print("COMPILATION FAILED")

sys.exit(1 if failed else 0)
