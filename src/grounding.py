"""简化版「绝对粗定位 + 裁剪剪枝 + 相对位移闭环」迭代 grounding。

流程（每一步）：
  1. 把当前裁剪窗口喂给模型；约定鼠标在裁剪图左上角 (0,0)。
  2. 模型预测落点 (px, py)（裁剪坐标系）——因原点在左上角，这就是位移向量。
  3. 把落点映射回原图绝对坐标，得到本步 landing。
  4. 以 landing 为中心、按收缩比例裁出更小的新窗口（剪枝 + 放大）。
  5. 直到收敛 / 窗口到最小 / 到最大步数。

下一步在新裁剪图上又把左上角当原点，于是新预测的绝对坐标相对上一窗口
就是一次"相对位移微调"。如此把只会预测绝对坐标的模型，变成相对位移闭环。
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from PIL import Image

from config import Config
from model_client import CoordPredictor


@dataclass
class Step:
    idx: int
    window: Tuple[int, int, int, int]          # 原图坐标系下的裁剪窗口 (x0,y0,x1,y1)
    crop_size: Tuple[int, int]                 # 裁剪图尺寸 (w,h)
    pred_in_crop: Tuple[float, float]          # 模型在裁剪图内预测的落点(=位移向量)
    landing: Tuple[float, float]               # 映射回原图的落点
    move_from_prev: Optional[float]            # 相对上一步 landing 的位移(原图像素)
    sent_size: Optional[Tuple[int, int]] = None  # 实际发送给模型的图尺寸
    scale: float = 1.0                         # 降采样比例(1=原分辨率发送)
    downscaled: bool = False                   # 本步是否降采样
    crop_bbox: Optional[Tuple[float, float, float, float]] = None  # mllm 模式预测的目标框(原图系)
    crop_decision: str = "geometric"           # 本步下一窗口怎么定的
    center_offset: float = 0.0                  # 预测点离裁剪中心的归一化距离[0,1]，~0=收敛 ~1=贴边
    elapsed_s: float = 0.0                      # 本步模型调用耗时(秒，含点预测+可能的框预测)
    raw: str = ""                              # 模型原始输出
    stopped: bool = False
    stop_reason: str = ""


@dataclass
class Result:
    instruction: str
    image_size: Tuple[int, int]
    steps: List[Step] = field(default_factory=list)
    final_point: Optional[Tuple[float, float]] = None
    status: str = "max_iters"  # converged | diverged | edge_out | eval_hit | eval_stop | max_iters
    # 评测（若提供 GT bbox）
    gt_bbox_px: Optional[Tuple[int, int, int, int]] = None
    hit: Optional[bool] = None
    dist_to_center: Optional[float] = None


def _clip_window(cx, cy, w, h, W, H):
    """以 (cx,cy) 为中心、尺寸 (w,h) 的窗口，夹到 [0,W]x[0,H] 内并保持尺寸。"""
    w = min(w, W)
    h = min(h, H)
    x0 = cx - w / 2
    y0 = cy - h / 2
    x0 = min(max(x0, 0), W - w)
    y0 = min(max(y0, 0), H - h)
    return (int(round(x0)), int(round(y0)), int(round(x0 + w)), int(round(y0 + h)))


def iterative_ground(
    image: Image.Image,
    instruction: str,
    cfg: Config,
    predictor: CoordPredictor,
    mock_target_bbox: Optional[Tuple[int, int, int, int]] = None,
    on_landing=None,
    on_step=None,
) -> Tuple[Result, List[Image.Image]]:
    """检测框架（纯推理算法，部署时无 GT）。返回 (Result, 每步裁剪图列表)。

    - `mock_target_bbox`：仅 mock 模式用，给"伪模型"注入目标，**不参与真实推理**。
    - `on_landing(step) -> bool`：评测框架可注入的回调，在每步产生 landing 后调用；
      返回 True 则提前停止（评测端可借此用 GT 判定"当前落点已命中"）。
    - `on_step(window) -> bool`：评测框架可注入的回调，在每步算出下一窗口后调用；
      返回 True 则提前停止（评测端可借此用 GT 判定"目标已裁出/无望"，跳过后续调用以加速评测）。
      检测框架本身不含任何 GT 判定。
    """
    W, H = image.size
    res = Result(instruction=instruction, image_size=(W, H))
    crops: List[Image.Image] = []

    # 初始窗口：整图，或中心 init_crop_frac 区域
    if cfg.init_crop_frac >= 1.0:
        window = (0, 0, W, H)
    else:
        window = _clip_window(W / 2, H / 2, W * cfg.init_crop_frac, H * cfg.init_crop_frac, W, H)

    prev_landing: Optional[Tuple[float, float]] = None
    prev_move: Optional[float] = None
    best_landing: Optional[Tuple[float, float]] = None  # 最可信落点(预测点最贴中心)
    best_offset = float("inf")

    for t in range(cfg.max_iters):
        crop = image.crop(window)
        cw, ch = crop.size

        # mock 模式注入上下文，让"伪模型"知道目标与窗口（仅测试用）
        if cfg.mock and mock_target_bbox is not None:
            tx = (mock_target_bbox[0] + mock_target_bbox[2]) / 2
            ty = (mock_target_bbox[1] + mock_target_bbox[3]) / 2
            predictor.set_mock_context((tx, ty), window)

        _t0 = time.perf_counter()
        px, py, raw = predictor.predict(crop, instruction)
        sent = predictor.last_sent
        landing = (window[0] + px, window[1] + py)

        move = None
        if prev_landing is not None:
            move = math.hypot(landing[0] - prev_landing[0], landing[1] - prev_landing[1])

        # 预测点离裁剪中心的归一化距离：新窗口以上一步落点为中心，
        # 故此值反映"上一步落点是否在目标上"。~0=收敛，~1=贴边(目标可能被裁出去)
        center_offset = max(abs(px - cw / 2) / (cw / 2), abs(py - ch / 2) / (ch / 2))

        step = Step(
            idx=t, window=window, crop_size=(cw, ch),
            pred_in_crop=(px, py), landing=landing, move_from_prev=move,
            sent_size=sent.get("sent_size"), scale=sent.get("scale", 1.0),
            downscaled=sent.get("downscaled", False), center_offset=round(center_offset, 3), raw=raw,
        )
        step.elapsed_s = time.perf_counter() - _t0

        crops.append(crop)
        res.steps.append(step)
        # 每一步移动后先把当前落点暴露为最终候选；评测框架可立即判定是否已命中。
        res.final_point = landing

        if on_landing is not None and on_landing(step):
            step.stopped = True
            step.stop_reason = "eval_hit: landing inside GT bbox"
            res.status = "eval_hit"

        # 记录"最可信"落点：除 step0 外，预测点最贴近裁剪中心者（模型最认同此处即目标）
        if t >= 1 and center_offset < best_offset:
            best_offset, best_landing = center_offset, landing

        # ---- 收敛判定 ----
        diag = math.hypot(cw, ch)
        if not step.stopped and move is not None and move < cfg.stop_move_frac * diag:
            step.stopped = True
            step.stop_reason = f"converged: move {move:.1f}px < {cfg.stop_move_frac}*diag({diag:.0f})"
            res.status = "converged"

        # ---- 进度守卫（GT-free，靠近则继续，变远/裁出则停）----
        if not step.stopped and cfg.progress_guard and t >= 1:
            if center_offset >= cfg.edge_bail_frac:
                # 预测点贴到窗口边缘 → 目标多半已被裁到窗外
                step.stopped = True
                step.stop_reason = f"edge_out: center_offset {center_offset:.2f} ≥ {cfg.edge_bail_frac}"
                res.status = "edge_out"
            elif (move is not None and prev_move is not None
                  and move > prev_move * (1 + cfg.diverge_slack)):
                # 落点位移反而变大 → 越追越远
                step.stopped = True
                step.stop_reason = f"diverged: move {move:.0f} > prev {prev_move:.0f}"
                res.status = "diverged"

        prev_landing = landing
        prev_move = move

        if step.stopped:
            break

        # 计算下一窗口
        next_window = None
        if cfg.crop_mode == "mllm":
            # 额外调一次 MLLM：让模型自由给出"要放大的区域"（不要求紧致、鼓励留 margin）
            _tb = time.perf_counter()
            bb = predictor.predict_bbox(crop, instruction, point_hint=(px, py))
            step.elapsed_s += time.perf_counter() - _tb
            if bb is not None:
                bx0, by0, bx1, by1, braw = bb
                # 映射到原图坐标系
                ox0, oy0 = window[0] + bx0, window[1] + by0
                ox1, oy1 = window[0] + bx1, window[1] + by1
                if (ox1 - ox0) > 1 and (oy1 - oy0) > 1:
                    step.crop_bbox = (ox0, oy0, ox1, oy1)
                    step.crop_decision = "mllm_bbox"
                    # 保险①：窗口必须同时覆盖"模型区域"和"本步点预测"——取二者并集，绝不丢点
                    rx0 = min(ox0, landing[0]); ry0 = min(oy0, landing[1])
                    rx1 = max(ox1, landing[0]); ry1 = max(oy1, landing[1])
                    need_w, need_h = rx1 - rx0, ry1 - ry0
                    cx, cy = (rx0 + rx1) / 2, (ry0 + ry1) / 2
                    # 在并集外再留一圈 margin（context_factor）
                    win_w = need_w * cfg.crop_context_factor
                    win_h = need_h * cfg.crop_context_factor
                    # 保险②：限制单步收缩幅度——不小于 shrink_factor×当前，杜绝"一步缩到底+挪位"裁出目标
                    win_w = min(max(win_w, cw * cfg.shrink_factor, cfg.min_crop_size), cw)
                    win_h = min(max(win_h, ch * cfg.shrink_factor, cfg.min_crop_size), ch)
                    next_window = _clip_window(cx, cy, win_w, win_h, W, H)
        if next_window is None:
            # 几何回退：以 landing 为中心、固定比例收缩
            new_w = max(cfg.min_crop_size, cw * cfg.shrink_factor)
            new_h = max(cfg.min_crop_size, ch * cfg.shrink_factor)
            next_window = _clip_window(landing[0], landing[1], new_w, new_h, W, H)

        window = next_window

        # 评测框架可注入的提前停止（用 GT 判定目标已无望，跳过后续调用加速评测）
        if on_step is not None and on_step(window):
            res.status = "eval_stop"
            break

    # 最终落点选择：
    #   发散/裁出 -> 回退到"出问题前一步"的落点（发散后的点不可信）
    #   否则      -> 用最可信点（预测点最贴中心者），再否则用最后一步
    if res.status == "eval_hit":
        pass
    elif cfg.progress_guard and res.status in ("diverged", "edge_out") and len(res.steps) >= 2:
        res.final_point = res.steps[-2].landing
    elif cfg.progress_guard and best_landing is not None:
        res.final_point = best_landing
    else:
        res.final_point = prev_landing

    return res, crops
