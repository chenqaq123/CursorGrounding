"""坐标预测客户端：封装 OpenAI 兼容的多模态调用。

核心约定（简化版相对位移实验）：
  我们把"鼠标默认在图像左上角 (0,0)"作为隐含原点，让模型预测目标的绝对坐标 (x, y)。
  由于原点固定在 (0,0)，这个绝对坐标在数值上就等价于"从原点到目标的位移向量"。
  因此一个只会预测绝对坐标的现成模型，可以被复用来产生位移向量。
"""
from __future__ import annotations

import base64
import io
import json
import re
from typing import Optional, Tuple

from PIL import Image

from config import Config

# 提示模型把当前图左上角当作鼠标起点，输出落点（即位移向量）。
SYSTEM_PROMPT = (
    "You are a precise GUI grounding model. The mouse cursor currently sits at the "
    "top-left corner (0, 0) of the image. Given an instruction, predict the pixel "
    "coordinate where the cursor should land to perform it. Because the origin is the "
    "top-left corner, this coordinate is exactly the displacement vector from the cursor "
    "to the target. Respond with ONLY a JSON object: {\"x\": <int>, \"y\": <int>}."
)

USER_TEMPLATE = (
    "Instruction: {instruction}\n"
    "Image size: width={w}, height={h}.\n"
    "Return the landing coordinate as JSON {{\"x\": int, \"y\": int}}."
)

# 让模型自由决定"下一步要放大的区域"——不要求紧致，鼓励留足 margin，
# 宁可框大一圈也不要把目标切到边缘/框外。据此自适应决定裁哪/裁多大。
SYSTEM_PROMPT_BBOX = (
    "You are a GUI grounding model deciding which region to ZOOM INTO next. "
    "Given an instruction, return a rectangular region (in pixel coordinates of THIS "
    "image) that we should crop and magnify to locate the target precisely. "
    "Do NOT make it tight: leave a comfortable margin so the target sits well inside "
    "the region, never near its edge. When unsure of the exact location or size, "
    "return a LARGER region rather than risk cropping the target out. "
    "Respond with ONLY a JSON object: {\"bbox\": [x0, y0, x1, y1]}."
)

USER_TEMPLATE_BBOX = (
    "Instruction: {instruction}\n"
    "Image size: width={w}, height={h}.\n"
    "A red circle-and-crosshair MARKER is drawn on the image at our current best guess "
    "for the target. Judge it: if the marker is on (or near) the correct target, return "
    "a region that comfortably contains the target around the marker (with margin). If "
    "the marker is wrong, return a region covering wherever the true target actually is. "
    "Either way leave a comfortable margin; when unsure, return a LARGER region.\n"
    "Return the region to zoom into as JSON {{\"bbox\": [x0, y0, x1, y1]}}."
)


def _draw_marker(img: Image.Image, x: float, y: float) -> Image.Image:
    """在 (x,y) 处画一个醒目标记（空心圆+十字），用于把"当前落点"可视化给模型。

    画在原始分辨率上、半径随图大小自适应，确保降采样后仍清晰可见。
    """
    from PIL import ImageDraw

    im = img.convert("RGB").copy()
    d = ImageDraw.Draw(im)
    w, h = im.size
    r = max(10, int(max(w, h) * 0.012))
    lw = max(2, r // 4)
    # 白底描边 + 红色，保证任意背景下都可见
    for color, off in ((( 255, 255, 255), lw + 2), ((255, 30, 30), 0)):
        d.ellipse([x - r - off, y - r - off, x + r + off, y + r + off], outline=color, width=lw)
        d.line([x - 2 * r - off, y, x + 2 * r + off, y], fill=color, width=lw)
        d.line([x, y - 2 * r - off, x, y + 2 * r + off], fill=color, width=lw)
    return im


def _img_to_data_url(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/png;base64,{b64}"


def _extract_raw(text: str) -> Tuple[float, float]:
    """从模型文本里鲁棒地抽出原始 (x, y)（尚未按坐标空间换算）。"""
    x = y = None
    # 1) 优先 JSON
    m = re.search(r"\{[^{}]*\}", text, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            for kx in ("x", "X"):
                if kx in d:
                    x = float(d[kx])
            for ky in ("y", "Y"):
                if ky in d:
                    y = float(d[ky])
            if "point" in d and isinstance(d["point"], (list, tuple)) and len(d["point"]) >= 2:
                x, y = float(d["point"][0]), float(d["point"][1])
            if "bbox" in d and isinstance(d["bbox"], (list, tuple)) and len(d["bbox"]) >= 4:
                b = [float(v) for v in d["bbox"][:4]]
                x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        except Exception:
            pass
    # 2) 回退：抓前两个数字
    if x is None or y is None:
        nums = re.findall(r"-?\d+\.?\d*", text)
        if len(nums) >= 2:
            x, y = float(nums[0]), float(nums[1])
    if x is None or y is None:
        raise ValueError(f"无法从模型输出解析坐标: {text!r}")
    return x, y


def _extract_bbox(text: str):
    """从模型文本抽出原始 bbox [x0,y0,x1,y1]（未换算）。失败返回 None。"""
    m = re.search(r"\{[^{}]*\}", text, re.S)
    if m:
        try:
            d = json.loads(m.group(0))
            for k in ("bbox", "box", "bounding_box"):
                if k in d and isinstance(d[k], (list, tuple)) and len(d[k]) >= 4:
                    return [float(v) for v in d[k][:4]]
        except Exception:
            pass
    nums = re.findall(r"-?\d+\.?\d*", text)
    if len(nums) >= 4:
        return [float(n) for n in nums[:4]]
    return None


def _map_to_orig(rx: float, ry: float, coord_space: str, ow: int, oh: int, scale: float):
    """把模型输出的原始坐标换算成『原始裁剪图』的像素坐标。

    ow,oh: 原始裁剪图尺寸；scale = 原始尺寸 / 发送给模型的尺寸（>=1，因可能降采样）。
    - norm1000 / norm1: 归一化与分辨率无关，直接乘原始尺寸。
    - pixel:     模型在『发送图』像素系内作答，需乘 scale 还原到原始尺寸。
    """
    if coord_space == "norm1000":
        x, y = rx / 1000.0 * ow, ry / 1000.0 * oh
    elif coord_space == "norm1":
        x, y = rx * ow, ry * oh
    else:  # pixel
        x, y = rx * scale, ry * scale
    x = min(max(x, 0.0), ow - 1)
    y = min(max(y, 0.0), oh - 1)
    return x, y


class CoordPredictor:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        self._client = None
        # 记录最近一次发送的图像信息（供轨迹观测：是否降采样/发送多大）
        self.last_sent = {"sent_size": None, "scale": 1.0, "downscaled": False}
        if not cfg.mock:
            from openai import OpenAI

            self._client = OpenAI(base_url=cfg.base_url, api_key=cfg.api_key,
                                  timeout=cfg.request_timeout, max_retries=cfg.max_retries)

    def _chat(self, img: Image.Image, system_prompt: str, user_text_tmpl: str, **kw):
        """发送一次多模态请求（含降采样）。返回 (text, ow, oh, scale)。"""
        ow, oh = img.size  # 原始裁剪图尺寸
        # 发送前降采样：超高分截图(如 6016px)直接发会太大/太慢
        send_img = img
        scale = 1.0
        cap = self.cfg.max_send_px
        if cap and max(ow, oh) > cap:
            scale = max(ow, oh) / cap
            send_img = img.resize((max(1, round(ow / scale)), max(1, round(oh / scale))))
        sw, sh = send_img.size
        self.last_sent = {"sent_size": [sw, sh], "scale": round(scale, 3), "downscaled": scale > 1.0}

        resp = self._client.chat.completions.create(
            model=self.cfg.model,
            temperature=self.cfg.temperature,
            max_tokens=self.cfg.max_tokens,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text_tmpl.format(w=sw, h=sh, **kw)},
                        {"type": "image_url", "image_url": {"url": _img_to_data_url(send_img)}},
                    ],
                },
            ],
        )
        return resp.choices[0].message.content or "", ow, oh, scale

    def predict(self, img: Image.Image, instruction: str) -> Tuple[float, float, str]:
        """返回 (x, y, raw_text)，坐标在 img 的像素系内。"""
        if self.cfg.mock:
            self.last_sent = {"sent_size": list(img.size), "scale": 1.0, "downscaled": False}
            return self._mock_predict(img, instruction)

        text, ow, oh, scale = self._chat(img, SYSTEM_PROMPT, USER_TEMPLATE, instruction=instruction)
        rx, ry = _extract_raw(text)
        x, y = _map_to_orig(rx, ry, self.cfg.coord_space, ow, oh, scale)
        return x, y, text

    def predict_bbox(self, img: Image.Image, instruction: str, point_hint=None):
        """让模型预测目标的紧致包围框，用于自适应裁剪。

        返回 (x0, y0, x1, y1, raw_text)，坐标在 img 的像素系内；失败时返回 None。
        """
        hx, hy = point_hint if point_hint else (img.size[0] // 2, img.size[1] // 2)
        if self.cfg.mock:
            self.last_sent = {"sent_size": list(img.size), "scale": 1.0, "downscaled": False}
            return self._mock_bbox(img)

        # 把"当前落点"画成醒目标记给判断模型看（视觉反馈，且避免文本坐标与降采样尺度不一致）
        marked = _draw_marker(img, hx, hy)
        text, ow, oh, scale = self._chat(
            marked, SYSTEM_PROMPT_BBOX, USER_TEMPLATE_BBOX, instruction=instruction)
        b = _extract_bbox(text)
        if b is None:
            return None
        rx0, ry0, rx1, ry1 = b
        x0, y0 = _map_to_orig(rx0, ry0, self.cfg.coord_space, ow, oh, scale)
        x1, y1 = _map_to_orig(rx1, ry1, self.cfg.coord_space, ow, oh, scale)
        x0, x1 = sorted((x0, x1))
        y0, y1 = sorted((y0, y1))
        return x0, y0, x1, y1, text

    # ---- mock：用注入的 GT 加噪声模拟"只会预测绝对坐标的模型" ----
    _mock_target: Optional[Tuple[float, float]] = None  # 原图绝对像素
    _mock_window = None  # 当前裁剪窗口在原图中的 (x0,y0,x1,y1)

    def set_mock_context(self, target_xy, window):
        self._mock_target = target_xy
        self._mock_window = window

    def _mock_predict(self, img: Image.Image, instruction: str):
        import random

        w, h = img.size
        if self._mock_target is None or self._mock_window is None:
            # 没有上下文就随机
            return random.uniform(0, w), random.uniform(0, h), "mock:random"
        x0, y0, _, _ = self._mock_window
        tx = self._mock_target[0] - x0
        ty = self._mock_target[1] - y0
        # 噪声随窗口越小越小，模拟"放大后更准"
        noise = 0.06 * max(w, h)
        px = min(max(tx + random.gauss(0, noise), 0), w - 1)
        py = min(max(ty + random.gauss(0, noise), 0), h - 1)
        return px, py, f"mock target_in_crop=({tx:.0f},{ty:.0f}) noise={noise:.0f}"

    def _mock_bbox(self, img: Image.Image):
        """mock：围绕 GT 中心给一个带噪声的框，框宽随窗口收缩而收紧。"""
        import random

        w, h = img.size
        if self._mock_target is None or self._mock_window is None:
            return 0.0, 0.0, w - 1.0, h - 1.0, "mock:full"
        x0w, y0w, _, _ = self._mock_window
        tx = self._mock_target[0] - x0w
        ty = self._mock_target[1] - y0w
        half = 0.05 * max(w, h) + random.uniform(0, 0.02 * max(w, h))
        bx0 = min(max(tx - half, 0), w - 1)
        by0 = min(max(ty - half, 0), h - 1)
        bx1 = min(max(tx + half, 0), w - 1)
        by1 = min(max(ty + half, 0), h - 1)
        return bx0, by0, bx1, by1, f"mock bbox half={half:.0f}"
