"""聚合 multi_run 的多次结果：按模型给出命中率均值±范围（总/text/icon）。

用法: python scripts/aggregate_mr.py
"""
from __future__ import annotations

import glob
import json
import os
from collections import defaultdict


def rates(cases):
    def acc(sub):
        return sum(c["ours"]["hit"] for c in sub) / len(sub) if sub else float("nan")
    t = [c for c in cases if c["data_type"] == "text"]
    i = [c for c in cases if c["data_type"] == "icon"]
    bacc = sum(c["baseline"]["hit"] for c in cases) / len(cases)
    return bacc, acc(cases), acc(t), acc(i)


def fmt(vals):
    vals = [v for v in vals if v == v]  # drop nan
    if not vals:
        return "  -  "
    m = sum(vals) / len(vals)
    return f"{m*100:4.1f}% [{min(vals)*100:.0f}-{max(vals)*100:.0f}] (n={len(vals)})"


def main():
    by_model = defaultdict(list)
    for f in sorted(glob.glob("outputs/mr_*/**/comparison.json", recursive=True)):
        d = json.load(open(f))
        by_model[d["model"]].append(d["cases"])

    print(f"{'model':32} {'baseline':22} {'ours(all)':22} {'ours text':22} ours icon")
    for model, runs in by_model.items():
        b = [rates(c)[0] for c in runs]
        oa = [rates(c)[1] for c in runs]
        ot = [rates(c)[2] for c in runs]
        oi = [rates(c)[3] for c in runs]
        print(f"{model:32} {fmt(b):22} {fmt(oa):22} {fmt(ot):22} {fmt(oi)}")
    print("\n(每格: 均值 [最小-最大] (run数); 区间宽=方差)")


if __name__ == "__main__":
    main()
