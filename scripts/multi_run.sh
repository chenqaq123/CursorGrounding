#!/usr/bin/env bash
# 对若干模型各跑 N 次同一数据集，结果落到 outputs/mr_<model>_<i>/，便于取均值。
# 用法: scripts/multi_run.sh <dataset> <N> <model1> [model2 ...]
set -u
cd "$(dirname "$0")/.."
source .venv/bin/activate

DATASET="$1"; N="$2"; shift 2
export GUIG_REQUEST_TIMEOUT=120
for MODEL in "$@"; do
  for i in $(seq 1 "$N"); do
    echo ">>> $MODEL run $i  $(date +%H:%M:%S)"
    GUIG_MODEL="$MODEL" python -u src/compare.py --dataset "$DATASET" \
      --concurrency 10 --out "outputs/mr_${MODEL}_${i}" > "outputs/mr_${MODEL}_${i}.log" 2>&1
    echo "    done -> $(grep -h 命中率 outputs/mr_${MODEL}_${i}.log | tail -1)"
  done
done
echo "ALL DONE $(date +%H:%M:%S)"
