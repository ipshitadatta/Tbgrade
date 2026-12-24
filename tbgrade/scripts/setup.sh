#!/bin/bash
# One-shot setup + smoke test. Run from the tbgrade/ folder.   Usage: bash scripts/setup.sh [questa|verilator]
set -e
SIM=${1:-questa}
cd "$(dirname "$0")/.."
python3 --version
python3 ../rvagent/scripts/prep_rtl.py
python3 scripts/make_base.py
export PYTHONPATH="$PWD/../rvagent:$PWD"
export TBGRADE_SIM=$SIM
python3 run.py smoke
