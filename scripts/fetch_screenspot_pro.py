"""抓取 ScreenSpot-Pro 难样例到 data/screenspot_pro/（偏小目标，最能体现迭代精修增益）。

来源: HuggingFace `lmms-lab/ScreenSpot-Pro`（parquet，含图像字节 + 像素 bbox）。
策略: 扫描若干分片，按 GT 框面积占整图比例升序，挑最小的 N 条，并尽量跨应用多样。
"""
from __future__ import annotations

import io
import json
import os

from huggingface_hub import hf_hub_download
from PIL import Image
import pyarrow.parquet as pq

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "screenspot_pro")
N = 15            # 目标条数
N_SHARDS = 3      # 扫描分片数
MIN_AREA_FRAC = 2e-5   # 太小的(可能标注噪声)排除
MAX_PER_APP = 3        # 每个应用最多取几条，保证多样


def main():
    os.makedirs(OUT, exist_ok=True)
    cands = []
    for s in range(N_SHARDS):
        p = hf_hub_download("lmms-lab/ScreenSpot-Pro",
                            f"data/train-0000{s}-of-00008.parquet", repo_type="dataset")
        for row in pq.read_table(p).to_pylist():
            x0, y0, x1, y1 = row["bbox"]
            W, H = row["img_size"]
            area_frac = ((x1 - x0) * (y1 - y0)) / (W * H)
            if area_frac < MIN_AREA_FRAC:
                continue
            cands.append((area_frac, row))
    cands.sort(key=lambda t: t[0])

    picks, per_app = [], {}
    for area_frac, row in cands:
        app = row["application"]
        if per_app.get(app, 0) >= MAX_PER_APP:
            continue
        per_app[app] = per_app.get(app, 0) + 1
        picks.append((area_frac, row))
        if len(picks) >= N:
            break

    meta = []
    for i, (area_frac, row) in enumerate(picks):
        img = Image.open(io.BytesIO(row["image"]["bytes"])).convert("RGB")
        name = f"pro_{i+1:02d}_{row['application']}.png"
        img.save(os.path.join(OUT, name))
        x0, y0, x1, y1 = row["bbox"]
        meta.append({
            "id": i + 1, "image": name,
            "instruction": row["instruction"],
            "data_type": row["ui_type"], "data_source": row["application"],
            "platform": row["platform"], "group": row["group"],
            "width": img.width, "height": img.height,
            "bbox_px": [int(x0), int(y0), int(x1), int(y1)],
            "target_wh": [int(x1 - x0), int(y1 - y0)],
            "area_frac": round(area_frac, 6),
        })
        print(f"saved {name} {img.size} | target {meta[-1]['target_wh']} "
              f"({area_frac*100:.4f}%) | instr={row['instruction']!r}")
    json.dump(meta, open(os.path.join(OUT, "metadata.json"), "w"), indent=2, ensure_ascii=False)
    print(f"\nwrote metadata.json ({len(meta)} cases)")


if __name__ == "__main__":
    main()
