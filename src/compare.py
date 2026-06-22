"""对比实验：baseline(整图一次性预测) vs 迭代框架。

逐 case 记录两者落点、是否命中 GT、到 GT 中心距离、迭代步数，以及**每个 case 的用时**，
汇总到一个 JSON（默认 outputs/<时间戳>/comparison.json）。跨 case 多并发加速。

用法：
  python src/compare.py --dataset data/screenspot_pro/metadata.json [--concurrency 4]
"""
from __future__ import annotations

import argparse
import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from PIL import Image

import evaluate
from config import load_config
from grounding import iterative_ground
from model_client import CoordPredictor

_print_lock = threading.Lock()


def baseline_predict(image, instruction, bbox, cfg, predictor):
    """整图一次性预测（one-shot 绝对坐标基线）。"""
    if cfg.mock and bbox is not None:
        tx = (bbox[0] + bbox[2]) / 2
        ty = (bbox[1] + bbox[3]) / 2
        predictor.set_mock_context((tx, ty), (0, 0, image.width, image.height))
    px, py, raw = predictor.predict(image, instruction)
    return (px, py), raw


def run_case(item, base, cfg):
    """跑单个 case，捕获异常并返回（单 case 失败不拖垮整个 run）。"""
    try:
        return _run_case(item, base, cfg)
    except Exception as e:  # noqa: BLE001 — 超时/网络等任何异常都隔离到本 case
        with _print_lock:
            print(f"[case {item['id']:>2}] {item['instruction'][:32]:32} "
                  f"!! ERROR: {type(e).__name__}: {str(e)[:60]}", flush=True)
        return {"id": item["id"], "image": item["image"], "instruction": item["instruction"],
                "data_type": item.get("data_type"), "error": f"{type(e).__name__}: {e}"}


def _run_case(item, base, cfg):
    """跑单个 case（自带独立 predictor，线程安全），返回 case 结果字典。"""
    predictor = CoordPredictor(cfg)  # 每 case 独立实例：last_sent/mock 上下文不跨线程串台
    img = Image.open(os.path.join(base, item["image"])).convert("RGB")
    bbox = item["bbox_px"]
    instr = item["instruction"]

    t0 = time.perf_counter()
    b_point, _ = baseline_predict(img, instr, bbox, cfg, predictor)
    b_time = time.perf_counter() - t0
    b_hit, b_dist = evaluate.score(b_point, bbox)

    # 评测框架注入 GT 提前停止；检测算法本身不知 GT。
    hit_hook = evaluate.make_hit_stop_hook(bbox)
    window_hook = evaluate.make_early_stop_hook(bbox, cfg.eval_stop_margin) if cfg.eval_early_stop else None
    t1 = time.perf_counter()
    res, _ = iterative_ground(img, instr, cfg, predictor,
                              mock_target_bbox=tuple(bbox), on_landing=hit_hook, on_step=window_hook)
    o_time = time.perf_counter() - t1
    o_point = res.final_point
    o_hit, o_dist = evaluate.score(o_point, bbox)
    n_iters = len(res.steps)

    if b_hit != o_hit:
        winner = "ours" if o_hit else "baseline"
    elif o_dist < b_dist:
        winner = "ours"
    elif b_dist < o_dist:
        winner = "baseline"
    else:
        winner = "tie"

    case = {
        "id": item["id"],
        "image": item["image"],
        "instruction": instr,
        "data_type": item["data_type"],
        "gt_bbox_px": bbox,
        "gt_center": [(bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2],
        "baseline": {"point": list(b_point), "hit": b_hit, "dist_to_center": round(b_dist, 1)},
        "ours": {"point": list(o_point), "hit": o_hit, "dist_to_center": round(o_dist, 1),
                 "n_iters": n_iters, "status": res.status},
        "dist_improvement": round(b_dist - o_dist, 1),  # >0 表示框架更近
        "winner": winner,
        "time_s": {"baseline": round(b_time, 1), "ours": round(o_time, 1),
                   "total": round(b_time + o_time, 1),
                   "ours_per_iter": round(o_time / max(1, n_iters), 1)},
    }

    with _print_lock:
        print(f"[case {item['id']:>2}] {instr[:32]:32} "
              f"base {'✅' if b_hit else '❌'}{b_dist:6.0f}px | "
              f"ours {'✅' if o_hit else '❌'}{o_dist:6.0f}px i{n_iters} | "
              f"{winner:8} | {case['time_s']['total']:5.1f}s", flush=True)
    return case


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", default="data/screenspot/metadata.json")
    ap.add_argument("--out", default="outputs")
    ap.add_argument("--concurrency", type=int, default=None, help="覆盖 env 的并发数")
    args = ap.parse_args()

    cfg = load_config()
    workers = args.concurrency or cfg.concurrency
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_root = os.path.join(args.out, ("mock_" if cfg.mock else "") + "cmp_" + stamp)
    os.makedirs(out_root, exist_ok=True)

    base = os.path.dirname(args.dataset)
    meta = json.load(open(args.dataset))

    print(f"model={cfg.model} crop={cfg.crop_mode} coord={cfg.coord_space} mock={cfg.mock} "
          f"| n={len(meta)} concurrency={workers}", flush=True)

    wall0 = time.perf_counter()
    cases = []
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(run_case, item, base, cfg) for item in meta]
        for fu in as_completed(futs):
            cases.append(fu.result())
    wall = time.perf_counter() - wall0
    cases.sort(key=lambda c: c["id"])

    errors = [c for c in cases if "error" in c]
    ok = [c for c in cases if "error" not in c]
    n = len(ok)
    if n == 0:
        json.dump({"error": "all cases failed", "cases": cases},
                  open(os.path.join(out_root, "comparison.json"), "w"), indent=2, ensure_ascii=False)
        print("所有 case 都失败，见 comparison.json")
        return
    times = [c["time_s"]["total"] for c in ok]
    summary = {
        "model": cfg.model, "mock": cfg.mock, "dataset": args.dataset,
        "config": {"coord_space": cfg.coord_space, "crop_mode": cfg.crop_mode,
                   "crop_context_factor": cfg.crop_context_factor, "max_send_px": cfg.max_send_px,
                   "max_iters": cfg.max_iters, "shrink_factor": cfg.shrink_factor,
                   "min_crop_size": cfg.min_crop_size, "stop_move_frac": cfg.stop_move_frac,
                   "concurrency": workers},
        "n_cases": n, "n_errors": len(errors),
        "baseline_hit_rate": round(sum(c["baseline"]["hit"] for c in ok) / n, 3),
        "ours_hit_rate": round(sum(c["ours"]["hit"] for c in ok) / n, 3),
        "baseline_mean_dist": round(sum(c["baseline"]["dist_to_center"] for c in ok) / n, 1),
        "ours_mean_dist": round(sum(c["ours"]["dist_to_center"] for c in ok) / n, 1),
        "ours_mean_iters": round(sum(c["ours"]["n_iters"] for c in ok) / n, 2),
        "wins": {w: sum(1 for c in ok if c["winner"] == w) for w in ("ours", "baseline", "tie")},
        "ours_status": {s: sum(1 for c in ok if c["ours"]["status"] == s)
                        for s in ("converged", "diverged", "edge_out", "eval_hit", "eval_stop", "max_iters")},
        "timing": {"wall_s": round(wall, 1),
                   "mean_case_s": round(sum(times) / n, 1),
                   "max_case_s": round(max(times), 1),
                   "sum_case_s": round(sum(times), 1),  # 串行预计总耗时
                   "speedup": round(sum(times) / wall, 2)},
        "cases": cases,
    }
    out_path = os.path.join(out_root, "comparison.json")
    json.dump(summary, open(out_path, "w"), indent=2, ensure_ascii=False)

    print("\n===== 汇总 =====")
    if errors:
        print(f"⚠️ {len(errors)} 个 case 失败(已排除): {[c['id'] for c in errors]}")
    print(f"命中率   baseline={summary['baseline_hit_rate']}  ours={summary['ours_hit_rate']}  (n={n})")
    print(f"平均距离 baseline={summary['baseline_mean_dist']}px  ours={summary['ours_mean_dist']}px")
    print(f"框架平均迭代次数 = {summary['ours_mean_iters']}  胜负 = {summary['wins']}")
    print(f"终止状态 = {summary['ours_status']}")
    print(f"用时: 墙钟 {summary['timing']['wall_s']}s | 单case均 {summary['timing']['mean_case_s']}s "
          f"| 最慢 {summary['timing']['max_case_s']}s | 串行预计 {summary['timing']['sum_case_s']}s "
          f"| 加速比 {summary['timing']['speedup']}x")
    print(f"\n写入: {out_path}")


if __name__ == "__main__":
    main()
