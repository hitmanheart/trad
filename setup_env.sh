#!/bin/bash
set -e

# ----------------------------------------------------------------------------
# One-click environment initialization for this project (Linux/macOS)
# Usage:
#   1) Run in terminal:     bash setup_env.sh
#   2) With tests:          bash setup_env.sh --test
# ----------------------------------------------------------------------------

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$PROJECT_DIR"

echo "============================================================"
echo "Project root: $PROJECT_DIR"
echo "Initializing Python virtual environment and dependencies..."
echo "============================================================"

# Check Python exists
if ! command -v python3 &> /dev/null && ! command -v python &> /dev/null; then
    echo "[ERROR] Python not found. Please install Python 3.11.x"
    exit 1
fi

# Use python3 if available, otherwise python
if command -v python3 &> /dev/null; then
    PYTHON_CMD="python3"
else
    PYTHON_CMD="python"
fi

PY_VER=$($PYTHON_CMD --version 2>&1 | cut -d' ' -f2)
echo "Detected Python version: $PY_VER"

# Create venv if missing
if [ ! -f ".venv/bin/python" ]; then
    echo "Creating virtual environment at .venv ..."
    $PYTHON_CMD -m venv .venv
else
    echo "Virtual environment already exists: .venv"
fi

# Activate venv
source .venv/bin/activate

# Upgrade pip
python -m pip install --upgrade pip

echo "Installing dependencies from requirements.txt ..."
if [ -f "requirements.txt" ]; then
    pip install -r requirements.txt
else
    echo "[WARN] requirements.txt not found. Skipping -r installation."
fi

echo "Ensuring key optional dependencies are available (pymongo, redis) ..."
pip install pymongo redis || echo "[WARN] Failed to ensure pymongo/redis via pip. You can retry later: pip install pymongo redis"

# Prepare .env from example if missing
if [ ! -f ".env" ]; then
    if [ -f ".env.example" ]; then
        echo "Creating .env from .env.example ..."
        cp .env.example .env
        echo "[INFO] Please edit .env to set tokens, database URIs, and other secrets."
    else
        echo "[WARN] .env and .env.example not found. You may need to create .env manually."
    fi
else
    echo ".env already exists."
fi

# Summarize important notes about recent changes
echo
echo "------------------------------------------------------------"
echo "Important notes about recent updates:"
echo "1) MongoDB/Redis imports are now optional at import time to avoid crashes (for offline tests or light modules)."
echo "   - Full functionality STILL REQUIRES services. This script installed pymongo and redis packages for you."
echo "2) DataCache lazy-loading implemented in modules like data_processor and data_source_manager."
echo "   - No action needed from you; this improves import robustness."
echo "3) DataCleaner outlier handling switched to IQR-based method; tests updated and passing."
echo "4) Deprecated pandas fillna(method=...) usage replaced by ffill().bfill()."

# Optional smoke tests
if [ "$1" = "--test" ]; then
    echo "Running smoke tests ..."
    if [ -f "test_pymongo_fix.py" ]; then
        python test_pymongo_fix.py
    else
        echo "[INFO] test_pymongo_fix.py not found, skipping."
    fi
    if [ -f "tests/test_clean_transform.py" ]; then
        python -m pytest -q tests/test_clean_transform.py
    else
        echo "[INFO] tests/test_clean_transform.py not found, skipping."
    fi
fi

echo
echo "============================================================"
echo "Environment initialization completed."
echo "Next steps:"
echo " - Edit .env as needed (tokens, MongoDB/Redis URIs, etc.)"
if [ -f "docker-compose.yml" ]; then
    echo " - To start services with Docker:   docker-compose up -d"
fi
echo " - To run quick tests:                bash setup_env.sh --test"
if [ -f "start_app.bat" ]; then
    echo " - To start app:                     ./start_app.bat (or equivalent)"
fi
if [ -f "run_tests.py" ]; then
    echo " - To run project tests:              python run_tests.py"
fi

echo "Done."