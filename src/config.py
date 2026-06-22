"""集中管理实验配置：从 .env 读取模型/API 与迭代参数。"""
from __future__ import annotations

import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


def _f(name: str, default: float) -> float:
    v = os.getenv(name)
    return float(v) if v not in (None, "") else default


def _i(name: str, default: int) -> int:
    v = os.getenv(name)
    return int(v) if v not in (None, "") else default


def _s(name: str, default: str = "") -> str:
    v = os.getenv(name)
    return v if v not in (None, "") else default


@dataclass
class Config:
    # 模型 / API
    base_url: str = _s("GUIG_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1")
    api_key: str = _s("GUIG_API_KEY", "")
    model: str = _s("GUIG_MODEL", "qwen2.5-vl-72b-instruct")
    temperature: float = _f("GUIG_TEMPERATURE", 0.0)
    max_tokens: int = _i("GUIG_MAX_TOKENS", 512)
    request_timeout: float = _f("GUIG_REQUEST_TIMEOUT", 60.0)  # 单次请求超时(秒)，防卡死
    max_retries: int = _i("GUIG_MAX_RETRIES", 2)
    concurrency: int = _i("GUIG_CONCURRENCY", 4)  # compare.py 跨 case 并发数
    # 评测加速：GT 中心离开裁剪窗口即提前停（跳过后续模型调用）。属评测框架，不影响检测算法。
    eval_early_stop: bool = _s("GUIG_EVAL_EARLY_STOP", "1") not in ("0", "false", "False")
    eval_stop_margin: float = _f("GUIG_EVAL_STOP_MARGIN", 0.0)
    coord_space: str = _s("GUIG_COORD_SPACE", "pixel")  # pixel | norm1000 | norm1
    max_send_px: int = _i("GUIG_MAX_SEND_PX", 1568)  # 发送给模型的图最长边上限(降采样)，0=不限

    # 迭代闭环参数
    max_iters: int = _i("GUIG_MAX_ITERS", 4)
    shrink_factor: float = _f("GUIG_SHRINK_FACTOR", 0.5)
    min_crop_size: int = _i("GUIG_MIN_CROP_SIZE", 160)
    stop_move_frac: float = _f("GUIG_STOP_MOVE_FRAC", 0.04)
    init_crop_frac: float = _f("GUIG_INIT_CROP_FRAC", 1.0)

    # 裁剪策略：
    #   geometric -> 以落点为中心、按 shrink_factor 固定收缩（不看目标）
    #   mllm      -> 额外调一次 MLLM 预测目标包围框，据此自适应决定裁哪/裁多大
    crop_mode: str = _s("GUIG_CROP_MODE", "geometric")
    # mllm 模式：窗口 = (模型区域 ∪ 点预测) × 此倍数（额外 margin；模型本身已被要求留 margin）
    crop_context_factor: float = _f("GUIG_CROP_CONTEXT_FACTOR", 1.5)

    # 进度守卫（GT-free）：靠近则继续，预测点贴边(目标疑似裁出)或落点位移变大(越追越远)则停
    progress_guard: bool = _s("GUIG_PROGRESS_GUARD", "1") not in ("0", "false", "False")
    edge_bail_frac: float = _f("GUIG_EDGE_BAIL_FRAC", 0.9)   # 预测点离中心>此比例(贴边)判目标裁出
    diverge_slack: float = _f("GUIG_DIVERGE_SLACK", 0.25)    # 位移比上一步大>此比例判越追越远

    # 调试
    mock: bool = False

    def __post_init__(self):
        raw = _s("GUIG_MOCK", "")
        if raw:
            self.mock = raw not in ("0", "false", "False")
        elif not self.api_key:
            # 未配置 key 时自动回退 mock，方便先跑通流程
            self.mock = True


def load_config() -> Config:
    return Config()
