"""实验入口。

用法：
  # 跑 data/screenspot/metadata.json 里的全部样例
  python src/run.py --dataset data/screenspot/metadata.json

  # 跑单张图
  python src/run.py --image path.png --instruction "close" [--bbox x0 y0 x1 y1]
"""
from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from datetime import datetime

from PIL import Image

import evaluate
from config import load_config
from grounding import iterative_ground
from model_client import CoordPredictor
from visualize import draw_overview, draw_steps


def run_one(image_path, instruction, bbox, cfg, predictor, out_root, tag):
    image = Image.open(image_path).convert("RGB")
    # run.py 用于查看完整轨迹：跑满检测算法（不注入评测提前停止），评测在事后用 GT 算
    res, crops = iterative_ground(image, instruction, cfg, predictor,
                                  mock_target_bbox=tuple(bbox) if bbox else None)
    if bbox:
        res.gt_bbox_px = tuple(bbox)
        res.hit, res.dist_to_center = evaluate.score(res.final_point, bbox)

    out_dir = os.path.join(out_root, tag)
    os.makedirs(out_dir, exist_ok=True)
    draw_overview(image, res, os.path.join(out_dir, "overview.png"))
    draw_steps(crops, res, os.path.join(out_dir, "steps"))

    summary = {
        "instruction": instruction,
        "image": os.path.basename(image_path),
        "image_size": res.image_size,
        "final_point": res.final_point,
        "gt_bbox_px": res.gt_bbox_px,
        "hit": res.hit,
        "dist_to_center": res.dist_to_center,
        "n_steps": len(res.steps),
        "steps": [asdict(s) for s in res.steps],
    }
    json.dump(summary, open(os.path.join(out_dir, "result.json"), "w"), indent=2, ensure_ascii=False)

    # 控制台简报
    print(f"\n=== {tag} ===")
    print(f"指令: {instruction}  | 图: {os.path.basename(image_path)} {res.image_size}")
    for s in res.steps:
        mv = f"{s.move_from_prev:.0f}px" if s.move_from_prev is not None else "-"
        flag = " [STOP]" if s.stopped else ""
        print(f"  step{s.idx}: win={s.window} crop={s.crop_size} "
              f"pred_in_crop=({s.pred_in_crop[0]:.0f},{s.pred_in_crop[1]:.0f}) "
              f"-> landing=({s.landing[0]:.0f},{s.landing[1]:.0f}) move={mv}{flag}")
    fp = res.final_point
    print(f"  最终落点: ({fp[0]:.0f},{fp[1]:.0f})" if fp else "  无落点")
    if res.hit is not None:
        print(f"  命中GT: {'✅' if res.hit else '❌'}  到中心距离: {res.dist_to_center:.1f}px")
    print(f"  输出目录: {out_dir}")
    return summary


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", help="metadata.json 路径")
    ap.add_argument("--image")
    ap.add_argument("--instruction")
    ap.add_argument("--bbox", nargs=4, type=int, help="x0 y0 x1 y1 (像素)")
    ap.add_argument("--out", default="outputs")
    args = ap.parse_args()

    cfg = load_config()
    predictor = CoordPredictor(cfg)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_root = os.path.join(args.out, ("mock_" if cfg.mock else "") + stamp)
    os.makedirs(out_root, exist_ok=True)

    print(f"模型: {cfg.model} | 端点: {cfg.base_url} | mock={cfg.mock} | "
          f"max_iters={cfg.max_iters} shrink={cfg.shrink_factor} min_crop={cfg.min_crop_size}")

    results = []
    if args.dataset:
        base = os.path.dirname(args.dataset)
        meta = json.load(open(args.dataset))
        for item in meta:
            img_path = os.path.join(base, item["image"])
            results.append(run_one(
                img_path, item["instruction"], item.get("bbox_px"),
                cfg, predictor, out_root, tag=f"sample{item['id']}_{item['data_type']}"))
    elif args.image and args.instruction:
        results.append(run_one(
            args.image, args.instruction, args.bbox, cfg, predictor, out_root,
            tag=os.path.splitext(os.path.basename(args.image))[0]))
    else:
        ap.error("需要 --dataset 或 (--image 且 --instruction)")

    json.dump(results, open(os.path.join(out_root, "summary.json"), "w"), indent=2, ensure_ascii=False)
    hits = [r["hit"] for r in results if r["hit"] is not None]
    if hits:
        print(f"\n总命中率: {sum(hits)}/{len(hits)}")
    print(f"全部结果: {out_root}")


if __name__ == "__main__":
    main()
