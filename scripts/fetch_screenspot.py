"""抓取 2 条 ScreenSpot 样例到 data/screenspot/（含图像 + GT bbox + 指令）。

数据来源: HuggingFace dataset `rootsautomation/ScreenSpot`（parquet，含图像字节）。
默认挑 1 个 icon + 1 个 text（desktop 来源），便于演示迭代精修。
"""
from __future__ import annotations

import ast
import io
import json
import os

from huggingface_hub import hf_hub_download
from PIL import Image
import pyarrow.parquet as pq

OUT = os.path.join(os.path.dirname(__file__), "..", "data", "screenspot")


def tobbox(b):
    return b if isinstance(b, list) else ast.literal_eval(b)


def main():
    os.makedirs(OUT, exist_ok=True)
    p = hf_hub_download("rootsautomation/ScreenSpot",
                        "data/test-00000-of-00003.parquet", repo_type="dataset")
    rows = pq.read_table(p).to_pylist()

    want = [("icon", None), ("text", None)]
    picks = []
    for row in rows:
        for i, (dt, got) in enumerate(want):
            if got is None and row["data_type"] == dt and row["data_source"] in ("windows", "macos"):
                want[i] = (dt, row); picks.append(row); break
        if all(g is not None for _, g in want):
            break

    meta = []
    for i, row in enumerate(picks):
        img = Image.open(io.BytesIO(row["image"]["bytes"])).convert("RGB")
        name = f"sample_{i+1}_{row['data_type']}.png"
        img.save(os.path.join(OUT, name))
        bbox = tobbox(row["bbox"])  # 归一化 [x0,y0,x1,y1]
        meta.append({
            "id": i + 1, "image": name, "instruction": row["instruction"],
            "data_type": row["data_type"], "data_source": row["data_source"],
            "bbox_norm": bbox, "width": img.width, "height": img.height,
            "bbox_px": [round(bbox[0] * img.width), round(bbox[1] * img.height),
                        round(bbox[2] * img.width), round(bbox[3] * img.height)],
        })
        print("saved", name, img.size, "| instr=", repr(row["instruction"]))
    json.dump(meta, open(os.path.join(OUT, "metadata.json"), "w"), indent=2, ensure_ascii=False)
    print("wrote metadata.json")


if __name__ == "__main__":
    main()
