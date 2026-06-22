# 实现文档：简化版迭代相对位移 GUI Grounding（API 版）

> 配套设计见 [proposal_iterative_relative_grounding.md](proposal_iterative_relative_grounding.md)。
> 本文档单独维护**简化实验**的实现，会随实验演进更新。
> **每次实验的描述与结果记录在 [RESULTS.md](RESULTS.md)（实验台账，跑完即追加，避免重复实验）。**

## 1. 这版要验证什么

proposal 的完整方案需要微调模型来**直接输出相对位移向量**并做闭环 RL。我们目前
没有微调模型，手上只有**会预测绝对坐标**的现成 VLM。本实验用一个技巧，在不微调的
前提下先把"绝对锚定 → 裁剪剪枝 → 相对位移闭环"的骨架跑起来，看效果。

**核心技巧：把鼠标默认放在图像左上角 (0,0)。**
原点固定在 (0,0) 时，模型预测的绝对坐标 `(x, y)` 在数值上**就等于从原点到目标的
位移向量**。于是一个只会预测绝对坐标的模型，被复用成了"位移向量预测器"。

每一步在**当前裁剪图**上重复这个约定：左上角即原点 → 预测落点（位移）→ 映射回原图 →
以落点为中心裁出更小的窗口 → 下一步又把新裁剪图的左上角当原点。新窗口里的预测，相对
上一窗口就是一次"相对位移微调"，如此迭代逼近目标。

## 2. 算法

记原图尺寸 `W×H`，裁剪窗口在原图坐标系内为 `(x0,y0,x1,y1)`。

```
window ← 整图 (0,0,W,H)              # 或中心 init_crop_frac 区域
prev_landing ← None
for t in 0..max_iters-1:
    crop ← image.crop(window)
    # 约定：crop 左上角 (0,0) 是鼠标起点
    (px,py) ← model.predict(crop, instruction)   # crop 坐标系；= 位移向量
    landing ← (x0+px, y0+py)                      # 映射回原图绝对坐标
    move ← dist(landing, prev_landing)
    if move < stop_move_frac * diag(crop):        # 落点稳定 → 收敛
        break
    # 剪枝 + 放大：以 landing 为中心，边长按 shrink_factor 收缩（不小于 min_crop_size）
    window ← clip(center=landing, size=crop_size * shrink_factor)
    prev_landing ← landing
final_point ← landing
```

- **绝对锚定**：第 0 步在整图上的绝对预测，把全局先锁住。
- **裁剪剪枝**：每步窗口收缩 → 视觉 token 降、局部放大、小目标重新可分辨。
- **相对闭环（弱化版）**：这版闭环反馈来自"裁剪窗口跟着落点移动"，而非渲染光标让模型
  看到上一步落点。模型本身仍是无状态的绝对预测；闭环逻辑在外部环境里。这是与完整
  proposal 最主要的差距（见 §6）。

## 3. 代码结构

```
.
├── proposal_iterative_relative_grounding.md   # 原始设计
├── IMPLEMENTATION.md                          # 本文档
├── .env / .env.example                        # 模型与实验参数（见 §4）
├── requirements.txt
├── scripts/fetch_screenspot.py                # 抓 2 条 ScreenSpot 样例到 data/
├── data/screenspot/                           # 样例图 + metadata.json(含 GT bbox)
└── src/
    ├── config.py        # 读 .env → Config 数据类
    ├── model_client.py  # CoordPredictor：OpenAI 兼容多模态调用 + 坐标解析；含 mock
    ├── grounding.py     # 【检测框架】iterative_ground()：§2 迭代算法，**不含 GT**
    ├── evaluate.py      # 【评测框架】打分(命中/距离) + GT 提前停止(加速评测)
    ├── visualize.py     # overview 总览图 + 每步裁剪图（画原点/位移箭头/落点）
    ├── compare.py       # 评测入口：baseline vs 框架，多并发 + 计时（见 §9）
    └── run.py           # 单图/数据集跑轨迹 + 可视化，输出 result.json + 图
```

> **检测框架 vs 评测框架（务必区分）**
> - **检测框架**（`grounding.py`）：真实部署用的纯算法，**运行时没有 GT**。停止只靠 GT-free
>   信号（落点位移收敛、`progress_guard` 的"预测点贴边/位移变大"启发式）。
> - **评测框架**（`evaluate.py` + `compare.py`）：**用 GT** 算指标，并注入"提前停止"回调
>   （GT 中心离开裁剪窗口=目标无望恢复，立即停止、跳过后续模型调用）——这纯属**加速评测**，
>   不改变命中判定（裁出即必 miss），也不污染检测算法。`grounding` 只暴露 `on_step(window)`
>   回调，自身不做任何 GT 判断。

## 4. 配置（.env）

所有模型/参数集中在 `.env`（从 `.env.example` 复制）。用**通用 OpenAI 兼容端点**，
可接 DashScope / OpenRouter / vLLM 自部署 / 本地等。

| 变量 | 说明 |
|---|---|
| `GUIG_BASE_URL` | OpenAI 兼容端点 base_url |
| `GUIG_API_KEY` | API key |
| `GUIG_MODEL` | 模型名，如 `qwen2.5-vl-72b-instruct` |
| `GUIG_COORD_SPACE` | 模型坐标空间：`pixel` / `norm1000` / `norm1`（解析时换算） |
| `GUIG_MAX_SEND_PX` | 发送给模型的图最长边上限，超过则降采样；`0`=不限。**仅在裁剪图大于此值时生效**，迭代缩到 ≤该值后即原分辨率发送（兑现放大提精）。超高分截图(如 6016px)必备，否则 payload 过大/过慢。坐标映射对降采样安全：norm 与分辨率无关，pixel 按 scale 还原。 |
| `GUIG_MAX_ITERS` | 最大迭代步数（默认 4） |
| `GUIG_SHRINK_FACTOR` | 每步窗口边长收缩比（默认 0.5） |
| `GUIG_MIN_CROP_SIZE` | 窗口最小边长像素（默认 160），防裁过小丢目标 |
| `GUIG_STOP_MOVE_FRAC` | 收敛阈值：落点位移 < 窗口对角线×此值则停（默认 0.04） |
| `GUIG_INIT_CROP_FRAC` | 第一步窗口：1.0=整图，<1 取中心比例区域 |
| `GUIG_CROP_MODE` | 裁剪策略：`geometric`(默认，以落点为中心固定收缩) / `mllm`(额外调一次模型预测目标框来自适应裁剪) |
| `GUIG_CROP_CONTEXT_FACTOR` | `mllm` 模式下窗口=预测框×此倍数(留 margin)，默认 3.0 |
| `GUIG_MOCK` | `1` 强制走 mock；留空且无 key 时自动 mock |

> **坐标空间提醒**：不同模型/提示约定不同（proposal §9 也强调了坐标系一致性）。
> Qwen2.5-VL 默认输出输入图的像素坐标 → `pixel`。若换模型落点系统性偏移，多半是
> `GUIG_COORD_SPACE` 配错，先核对这一项。
>
> **实测记录**：`qwen3-vl-plus`（经 api.gpt.ge 代理）输出 **0-1000 归一化坐标 →
> 用 `norm1000`**。曾误配 `pixel` 导致坐标被错误放大并裁剪到边界、落点全乱；改 `norm1000`
> 后 2 条样例一次性即命中。换模型务必先核对这一项。

## 5. 运行

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# (可选) 重新抓取 2 条 ScreenSpot 样例
python scripts/fetch_screenspot.py

# 跑两条样例（真实 API：先在 .env 填好 key/model）
python src/run.py --dataset data/screenspot/metadata.json

# 不填 key 也能跑通流程（mock：用 GT 加噪声模拟模型）
GUIG_MOCK=1 python src/run.py --dataset data/screenspot/metadata.json

# 单张图
python src/run.py --image data/screenspot/sample_1_icon.png \
    --instruction "close" --bbox 910 78 954 112
```

### 输出（`outputs/<时间戳>/<样例>/`）
- `overview.png`：原图上叠加 GT 框(绿)、各步裁剪窗口(渐变色)、各步落点、最终落点(红)。
- `steps/step_*.png`：每步裁剪图，画出左上角原点、位移向量箭头、预测落点、move/STOP。
- `result.json`：完整轨迹（每步 window/crop/pred/landing/move）+ 命中与到中心距离。
- 控制台打印每步简报与总命中率。

## 6. mock 模式

未配 key 时自动启用。`CoordPredictor._mock_predict` 用注入的 GT 中心 + 高斯噪声
（噪声随窗口变小而变小，模拟"放大后更准"）冒充模型输出。**仅用于验证迭代/裁剪/坐标
变换/可视化是否正确，不代表真实模型效果。** 当前两条样例 mock 下 2/2 命中、最终落点
到 GT 中心约 16px，说明骨架正确。

## 7. 与完整 proposal 的差距（后续迭代方向）

| proposal | 本简化版 | 后续 |
|---|---|---|
| 模型直接输出相对位移向量 | 绝对坐标 + 左上角原点 → 等价位移 | 微调后改真·相对输出 |
| 渲染光标做视觉反馈闭环 | 无光标，闭环靠"窗口跟随落点" | 加渲染光标 + 让模型看到上一步落点 |
| 模型自适应预测裁剪窗口 `s_0` | 固定 `shrink_factor` 收缩 | 让模型预测窗口尺寸/bbox |
| 多步在线 RL 训练 | 纯推理、无训练 | GRPO + 轨迹/位置/效率奖励 |
| STOP 由模型判定 | 落点位移阈值判定 | 模型输出 STOP token |

## 8. 已知风险（对应 proposal §9）

- **窗口过小丢目标**：`shrink_factor` 太激进 / 首步偏差大时，目标可能被裁出窗口且
  无法挽回。`min_crop_size` 是兜底；后续可加"检测目标不在窗内则回退放大"。
- **坐标系一致性**：见 §4 的 `GUIG_COORD_SPACE` 提醒。
- **累积误差**：本版靠"每步重裁锚定 + 窗口有界"抑制，但没有视觉光标反馈，纠偏能力
  弱于完整方案。
```
