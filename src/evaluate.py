"""评测框架（使用 GT；与检测框架 grounding.py 解耦）。

职责：
  - 计算命中 / 到中心距离等指标；
  - 提供"迭代提前停止"回调（用 GT 判定目标已被裁出窗口、无望恢复），
    注入到检测框架以**跳过后续模型调用、加快评测**——这是评测端的事，
    检测框架本身不含任何 GT 判定。
"""
from __future__ import annotations

import math
from typing import Tuple


def gt_center(bbox) -> Tuple[float, float]:
    x0, y0, x1, y1 = bbox
    return (x0 + x1) / 2, (y0 + y1) / 2


def score(point, bbox):
    """返回 (hit, dist_to_center)。"""
    x, y = point
    x0, y0, x1, y1 = bbox
    hit = (x0 <= x <= x1) and (y0 <= y <= y1)
    cx, cy = gt_center(bbox)
    return hit, math.hypot(x - cx, y - cy)


def gt_in_window(bbox, window, margin: float = 0.0) -> bool:
    """GT 中心是否仍在裁剪窗口内（可留 margin）。一旦离开，窗口只会越缩越偏，无望恢复。"""
    cx, cy = gt_center(bbox)
    x0, y0, x1, y1 = window
    mx = (x1 - x0) * margin
    my = (y1 - y0) * margin
    return (x0 - mx) <= cx <= (x1 + mx) and (y0 - my) <= cy <= (y1 + my)


def make_hit_stop_hook(bbox):
    """评测加速/判定：返回 on_landing(step)->bool，当前落点命中 GT 即停。"""
    def hook(step) -> bool:
        hit, _ = score(step.landing, bbox)
        return hit
    return hook


def make_early_stop_hook(bbox, margin: float = 0.0):
    """评测加速：返回一个 on_step(window)->bool，GT 中心离开窗口即停。"""
    def hook(window) -> bool:
        return not gt_in_window(bbox, window, margin)
    return hook
