"""可视化迭代轨迹：总览图 + 每步裁剪图。"""
from __future__ import annotations

import os
from typing import List

from PIL import Image, ImageDraw, ImageFont

from grounding import Result

GT_COLOR = (40, 200, 60)
WIN_COLORS = [(80, 140, 255), (120, 100, 255), (200, 80, 220), (255, 120, 80), (255, 200, 60)]
LAND_COLOR = (255, 60, 60)
FINAL_COLOR = (255, 0, 0)


def _font(size=16):
    try:
        return ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", size)
    except Exception:
        return ImageFont.load_default()


def _dot(draw, xy, color, r=6, outline=(255, 255, 255)):
    x, y = xy
    draw.ellipse([x - r, y - r, x + r, y + r], fill=color, outline=outline, width=2)


def draw_overview(image: Image.Image, res: Result, out_path: str):
    canvas = image.convert("RGB").copy()
    draw = ImageDraw.Draw(canvas)
    f = _font(16)

    if res.gt_bbox_px:
        draw.rectangle(res.gt_bbox_px, outline=GT_COLOR, width=4)
        draw.text((res.gt_bbox_px[0], max(0, res.gt_bbox_px[1] - 20)), "GT", fill=GT_COLOR, font=f)

    for i, step in enumerate(res.steps):
        c = WIN_COLORS[i % len(WIN_COLORS)]
        draw.rectangle(step.window, outline=c, width=2)
        draw.text((step.window[0] + 3, step.window[1] + 3), f"win{i}", fill=c, font=f)
        _dot(draw, step.landing, c, r=5)
        # mllm 模式：模型预测的目标包围框（虚线感：细橙框）
        if getattr(step, "crop_bbox", None):
            draw.rectangle([int(v) for v in step.crop_bbox], outline=(255, 170, 0), width=2)

    if res.final_point:
        _dot(draw, res.final_point, FINAL_COLOR, r=9)
        draw.text((res.final_point[0] + 10, res.final_point[1]), "FINAL", fill=FINAL_COLOR, font=f)

    canvas.save(out_path)


def draw_steps(crops: List[Image.Image], res: Result, out_dir: str):
    """每步裁剪图：标出左上角原点、位移向量箭头、预测落点。"""
    os.makedirs(out_dir, exist_ok=True)
    paths = []
    for i, (crop, step) in enumerate(zip(crops, res.steps)):
        im = crop.convert("RGB").copy()
        d = ImageDraw.Draw(im)
        f = _font(15)
        px, py = step.pred_in_crop
        # 原点(左上角=鼠标起点)
        _dot(d, (2, 2), (30, 30, 30), r=5)
        # 位移向量箭头 origin -> landing
        d.line([(0, 0), (px, py)], fill=(255, 160, 0), width=3)
        _dot(d, (px, py), LAND_COLOR, r=7)
        cap = f"step{i}  pred=({px:.0f},{py:.0f})"
        if step.move_from_prev is not None:
            cap += f"  move={step.move_from_prev:.0f}px"
        if step.stopped:
            cap += "  [STOP]"
        d.rectangle([0, 0, max(220, len(cap) * 7), 18], fill=(0, 0, 0))
        d.text((3, 2), cap, fill=(255, 255, 255), font=f)
        p = os.path.join(out_dir, f"step_{i}.png")
        im.save(p)
        paths.append(p)
    return paths
