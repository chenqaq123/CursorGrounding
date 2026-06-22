"""从 (截图, 指令, GT框) 合成「迭代相对位移」SFT 训练样本（行为克隆专家轨迹）。

思路：数据集只有单步 GT，没有多步轨迹。我们用 GT 当"专家"，造出两类样本：
  1. coarse_locate（粗定位/绝对）：整图(降采样) → 目标绝对坐标 + 自适应裁剪框。
  2. refine_move（相对精修/位移，新范式）：在 GT 周围按不同缩放裁剪、把光标渲染在
     不同(含扰动)位置 → 输出"光标→目标"的相对位移 Δ；光标已在 GT 框内则输出 STOP。

坐标统一用 **0-1000 归一化**（相对当前所看图像），与推理端一致、且分辨率无关。
输出 sharegpt/ms-swift 风格 JSONL + 渲染好的图像，可直接喂 Qwen2.5-VL 微调框架。
"""
from __future__ import annotations

import argparse
import json
import os
import random
from typing import List, Tuple

from PIL import Image, ImageDraw

# ---- 提示词（训练/推理需一致）----
SYS_COARSE = (
    "You are a GUI grounding model. Locate the target element for the instruction. "
    "Output JSON {\"point\":[x,y],\"box\":[x0,y0,x1,y1]} in 0-1000 normalized coords: "
    "point=click location, box=a tight region to zoom into (with margin)."
)
SYS_REFINE = (
    "You are a GUI grounding model doing closed-loop refinement. A red cursor marker is "
    "drawn on the image. Output the relative displacement to move the cursor onto the "
    "target as JSON {\"dx\":..,\"dy\":..} in 0-1000 normalized coords, or \"STOP\" if the "
    "cursor is already on the target."
)


def _norm(x, y, w, h):
    return round(x / w * 1000, 1), round(y / h * 1000, 1)


def _draw_cursor(img: Image.Image, x: float, y: float) -> Image.Image:
    im = img.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    r = max(8, int(max(w, h) * 0.012)); lw = max(2, r // 4)
    for color, off in (((255, 255, 255), lw + 2), ((255, 30, 30), 0)):
        d.ellipse([x - r - off, y - r - off, x + r + off, y + r + off], outline=color, width=lw)
        d.line([x - 2 * r - off, y, x + 2 * r + off, y], fill=color, width=lw)
        d.line([x, y - 2 * r - off, x, y + 2 * r + off], fill=color, width=lw)
    return im


def _clip_win(cx, cy, w, h, W, H):
    w = min(w, W); h = min(h, H)
    x0 = min(max(cx - w / 2, 0), W - w); y0 = min(max(cy - h / 2, 0), H - h)
    return int(x0), int(y0), int(x0 + w), int(y0 + h)


def synth_one(img: Image.Image, instruction: str, bbox, out_dir: str, stem: str,
              max_send=3072, zoom_factors=(6, 3), perturb_per_zoom=2, seed=0) -> List[dict]:
    """对单个样本，生成 1 条 coarse + 若干 refine 训练样本。返回 sharegpt 样本列表。"""
    rng = random.Random(hash((stem, seed)) & 0xffffffff)
    W, H = img.size
    gx, gy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    samples = []

    def _save(im, tag):
        # 降采样到 max_send，控制体积
        s = max(im.size) / max_send if max(im.size) > max_send else 1.0
        if s > 1.0:
            im = im.resize((max(1, round(im.size[0] / s)), max(1, round(im.size[1] / s))))
        p = os.path.join(out_dir, f"{stem}_{tag}.png")
        im.save(p)
        return p

    # ---- 1) coarse_locate：整图 → 绝对点 + 裁剪框 ----
    px, py = _norm(gx, gy, W, H)
    margin = 1.5
    cb = _clip_win(gx, gy, max(bw * (1 + 2 * margin), 64), max(bh * (1 + 2 * margin), 64), W, H)
    bx0, by0 = _norm(cb[0], cb[1], W, H); bx1, by1 = _norm(cb[2], cb[3], W, H)
    img_p = _save(img, "full")
    samples.append({
        "image": img_p, "task": "coarse",
        "conversations": [
            {"from": "system", "value": SYS_COARSE},
            {"from": "human", "value": f"<image>\nInstruction: {instruction}"},
            {"from": "gpt", "value": json.dumps({"point": [px, py], "box": [bx0, by0, bx1, by1]})},
        ],
    })

    # ---- 2) refine_move：多缩放 × 多光标位置 → 位移 / STOP ----
    for zi, zf in enumerate(zoom_factors):
        ww = min(max(bw * zf, 80), W); hh = min(max(bh * zf, 80), H)
        # 裁剪窗中心：GT 附近带扰动（模拟上一步落点不准）
        for pi in range(perturb_per_zoom):
            jx = rng.uniform(-0.25, 0.25) * ww; jy = rng.uniform(-0.25, 0.25) * hh
            win = _clip_win(gx + jx, gy + jy, ww, hh, W, H)
            crop = img.crop(win); cw, ch = crop.size
            # 目标在裁剪内坐标
            tgx, tgy = gx - win[0], gy - win[1]
            # 光标位置：裁剪中心 + 扰动
            cur_x = min(max(cw / 2 + rng.uniform(-0.2, 0.2) * cw, 0), cw - 1)
            cur_y = min(max(ch / 2 + rng.uniform(-0.2, 0.2) * ch, 0), ch - 1)
            marked = _draw_cursor(crop, cur_x, cur_y)
            mp = _save(marked, f"z{zi}p{pi}")
            on_target = bbox[0] <= win[0] + cur_x <= bbox[2] and bbox[1] <= win[1] + cur_y <= bbox[3]
            if on_target:
                label = "STOP"
            else:
                dx, dy = _norm(tgx - cur_x, tgy - cur_y, cw, ch)  # 位移可正可负
                label = json.dumps({"dx": dx, "dy": dy})
            samples.append({
                "image": mp, "task": "refine",
                "conversations": [
                    {"from": "system", "value": SYS_REFINE},
                    {"from": "human", "value": f"<image>\nInstruction: {instruction}"},
                    {"from": "gpt", "value": label},
                ],
            })
    return samples


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dataset", required=True, help="metadata.json (含 image/instruction/bbox_px)")
    ap.add_argument("--out", required=True, help="输出目录")
    ap.add_argument("--max-send", type=int, default=3072)
    args = ap.parse_args()
    base = os.path.dirname(args.dataset)
    os.makedirs(args.out, exist_ok=True)
    meta = json.load(open(args.dataset))

    all_samples = []
    for it in meta:
        img = Image.open(os.path.join(base, it["image"])).convert("RGB")
        all_samples += synth_one(img, it["instruction"], it["bbox_px"], args.out,
                                 stem=f"{it['id']:04d}", max_send=args.max_send)
    jl = os.path.join(args.out, "train.jsonl")
    with open(jl, "w") as f:
        for s in all_samples:
            f.write(json.dumps(s, ensure_ascii=False) + "\n")
    n_c = sum(1 for s in all_samples if s["task"] == "coarse")
    n_r = sum(1 for s in all_samples if s["task"] == "refine")
    n_stop = sum(1 for s in all_samples if s["conversations"][-1]["value"] == "STOP")
    print(f"{len(meta)} 图 -> {len(all_samples)} 样本 (coarse={n_c}, refine={n_r}, 其中STOP={n_stop})")
    print(f"写入 {jl}")


if __name__ == "__main__":
    main()
