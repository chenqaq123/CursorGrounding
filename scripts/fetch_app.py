"""抓取 ScreenSpot-Pro 中**某个 app 的全部实例**到 data/ssp_<app>/，
用于跑一个完整类别、直接对标 leaderboard 的对应列（准确率=落点∈GT bbox）。

用法：
  python scripts/fetch_app.py illustrator
  python scripts/fetch_app.py autocad --out data/ssp_autocad
"""
from __future__ import annotations

import argparse
import io
import json
import os

from huggingface_hub import hf_hub_download
from PIL import Image
import pyarrow.parquet as pq


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("app", help="application 名，如 illustrator / autocad / powerpoint")
    ap.add_argument("--out", default=None)
    args = ap.parse_args()
    out = args.out or os.path.join(os.path.dirname(__file__), "..", "data", f"ssp_{args.app}")
    os.makedirs(out, exist_ok=True)

    rows = []
    for s in range(8):
        p = hf_hub_download("lmms-lab/ScreenSpot-Pro",
                            f"data/train-0000{s}-of-00008.parquet", repo_type="dataset")
        for r in pq.read_table(p).to_pylist():
            if r["application"] == args.app:
                rows.append(r)
    print(f"{args.app}: {len(rows)} 实例")

    meta = []
    for i, r in enumerate(rows):
        img = Image.open(io.BytesIO(r["image"]["bytes"])).convert("RGB")
        name = f"{i+1:03d}_{r['ui_type']}.png"
        img.save(os.path.join(out, name))
        x0, y0, x1, y1 = r["bbox"]
        meta.append({
            "id": i + 1, "image": name, "instruction": r["instruction"],
            "data_type": r["ui_type"], "data_source": r["application"],
            "platform": r["platform"], "group": r["group"],
            "width": img.width, "height": img.height,
            "bbox_px": [int(x0), int(y0), int(x1), int(y1)],
            "target_wh": [int(x1 - x0), int(y1 - y0)],
        })
    json.dump(meta, open(os.path.join(out, "metadata.json"), "w"), indent=2, ensure_ascii=False)
    print(f"wrote {out}/metadata.json ({len(meta)} cases)")


if __name__ == "__main__":
    main()
