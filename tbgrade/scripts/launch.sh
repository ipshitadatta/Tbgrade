#!/bin/bash
# Start grading in the background (2 shards, survives MobaXterm disconnects).   Usage: bash scripts/launch.sh [questa|verilator]
cd "$(dirname "$0")/.."
SIM=${1:-questa}
export PYTHONPATH="$PWD/../rvagent:$PWD"
export TBGRADE_SIM=$SIM
mkdir -p work
nohup python3 run.py grade --shard 0/2 --budget 100000 > work/g0.log 2>&1 &
nohup python3 run.py grade --shard 1/2 --budget 100000 > work/g1.log 2>&1 &
echo "started. check progress with:  ls work/res | wc -l     (done at 150)"
