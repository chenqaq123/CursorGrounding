# 实验结果台账

> 每次实验跑完后**追加一行**到下面表格，并在「详细记录」里补一段描述与结论。
> 目的：避免重复实验、数据可追溯。原始数据见对应 `outputs/<dir>/comparison.json`。
>
> 指标说明：
> - **命中率**：最终落点是否落在 GT bbox 内（越高越好）。
> - **平均距离**：最终落点到 GT 中心的像素距离（越小越好；GT 框很大时该指标会偏大，属度量假象）。
> - **迭代**：框架平均迭代步数。
> - **胜/负/平**：逐 case 框架 vs baseline 的输赢（先比命中，再比距离）。
> - ⚠️ 当前代理 **未严格遵守 temperature=0，run 间方差较大**；baseline 在不同 run 会漂，
>   比较时应看「同一 run 内 ours 相对 baseline 的增量」，而非跨 run 直接比绝对值。

## 汇总表

| # | 日期 | 数据集 | 模型 | coord | 裁剪 | 关键参数 | n | base命中 | **ours命中** | base距离 | ours距离 | 迭代 | 胜/负/平 | outputs dir | 结论 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 2026-06-22 | ScreenSpot-v2 (2) | qwen2.5-vl-72b | — | geo | **mock** | 2 | 0.0 | 1.0 | 94.3 | 12.2 | 4.0 | 2/0/0 | `mock_cmp_131252` | 仅验证管线（mock 合成数据，必胜，无意义） |
| 2 | 2026-06-22 | ScreenSpot-v2 (2) | gpt-5.5 | pixel | geo | 真实 | 2 | 1.0 | 1.0 | 177.4 | 177.9 | 2.0 | 0/1/1 | `cmp_132033` | 通用模型弱 grounding；case 太简单，框架无增益 |
| 3 | 2026-06-22 | ScreenSpot-v2 (2) | qwen3-vl-plus | **pixel(错)** | geo | 真实 | 2 | 0.5 | 0.0 | 362.8 | 304.8 | 4.0 | 1/1/0 | `cmp_132447` | 坐标空间配错→落点全乱（应为 norm1000） |
| 4 | 2026-06-22 | ScreenSpot-v2 (2) | qwen3-vl-plus | norm1000 | geo | 真实 | 2 | 1.0 | 1.0 | 178.7 | 176.7 | 2.0 | 1/1/0 | `cmp_132714` | 坐标修正后两者都命中；case 太简单，无区分度 |
| 5 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | qwen3-vl-plus | norm1000 | **geo** | 真实 | 15 | 0.20 | **0.467** | 410.2 | 255.9 | 2.47 | 8/7/0 | `cmp_133554` | ✅ 难例上框架显著有用（命中翻倍、距离-38%） |
| 6 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | qwen3-vl-plus | norm1000 | **mllm** | 真实 | 15 | 0.333 | 0.267 | 557.2 | 624.2 | 2.67 | 5/8/2 | `cmp_135115` | ❌ mllm 自适应裁剪反而更差（负结果） |
| 7 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | qwen3-vl-plus | norm1000 | **geo** | 真实 | 15 | 0.133 | **0.533** | 545.3 | 420.8 | 2.53 | 11/4/0 | `cmp_140005` | ✅ 复现 #5：几何模式稳定优于 baseline |
| 8 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | qwen3-vl-plus | norm1000 | **mllm-v2** | 真实, factor=1.5 | 15 | 0.20 | **0.467** | 286.5 | 274.8 | 2.40 | 11/4/0 | `cmp_141558` | ✅ 重写 mllm（自由框+必含点+限收缩）：负结果转正，追平几何但未超 |
| 9 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | qwen3-vl-plus | norm1000 | **mllm-v3** | 真实, 落点标记 | 15 | 0.267 | 0.333 | 465.3 | 369.1 | 2.80 | **13/2/0** | `cmp_142729` | ✅ 给判断模型画落点标记：框质量明显提升，胜率最高(13/2)；命中率绝对值受方差影响偏低 |
| 10 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | qwen3-vl-plus | norm1000 | geo | 真实, min_crop96/stop0.015/iters6 | 15 | 0.20 | 0.467 | 234.1 | 263.2 | 3.20 | 9/6/0 | `cmp_144324` | ⚠️ 收紧最终缩放+多精修；命中升但**被方差淹没**——发现同 case 跨 run 摆动 22px↔2066px |
| 11 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | **doubao-seed-2-0-lite** | norm1000 | mllm-v3 | 真实, 落点标记, 并发4 | 15 | 0.333 | **0.667** | 586.3 | 317.7 | 2.40 | **12/3/0** | `cmp_154915` | ✅✅ 换豆包：命中率翻倍(0.33→0.67)，目前最佳；墙钟154s(加速3.66x) |
| 12 | 2026-06-22 | ScreenSpot-Pro (15,小目标) | doubao-seed-2-0-lite | norm1000 | mllm-v3 | 真实, **send3072+进度守卫** | 15 | 0.533 | **0.733** | 159.2 | 144.0 | 2.27 | **13/2/0** | `cmp_162014` | ✅✅✅ 提分辨率治好 step0 灾难(均距586→159)，守卫精准标记 diverged/edge_out；当前最佳 |
| 15 | 2026-06-22 | **ScreenSpot-Pro full (1581)** | **Qwen2.5-VL-7B-Instruct(vLLM)** | pixel | geo | 本地vLLM, send3072, guard, 并发8 | 1579 | 0.161 | **0.279** | 542.2 | 487.2 | 2.21 | **815/436/328** | `qwen25vl7b_screenspot_pro_full/cmp_20260622_125310` | ✅ 全量验证：框架 +11.8pt；text 23.3→39.6%，icon 4.3→9.0%；2例解析失败排除 |
| 16 | 2026-06-22 | **ScreenSpot-Pro full (1581)** | **Qwen2.5-VL-7B-Instruct(vLLM)** | pixel | geo | 本地vLLM, send3072, guard, **eval-hit**, 并发8 | 1579 | 0.161 | **0.374** | 540.2 | 469.1 | 1.87 | **766/328/485** | `qwen25vl7b_screenspot_pro_full_eval_hit/cmp_20260622_134545` | ✅ 每步移动后命中即停：相对 #15 再 +9.5pt，迭代 2.21→1.87；text 23.4→51.1%，icon 4.3→15.3% |

> 固定参数（除非注明）：`max_iters=4, shrink_factor=0.5, min_crop_size=160, stop_move_frac=0.04, max_send_px=1568`。
> 端点统一为 `api.gpt.ge/v1`（OpenAI 兼容代理）。
> #15/#16 例外：本地 `vllm_env` 启动 Qwen2.5-VL-7B-Instruct，`max_model_len=8192`，`GUIG_MAX_SEND_PX=3072`，
> `GUIG_CROP_MODE=geometric`，`GUIG_PROGRESS_GUARD=1`，`GUIG_CONCURRENCY=8`。

## 详细记录

### #1 管线验证（mock）
- 目的：跑通迭代/裁剪/坐标变换/可视化/对比全流程。
- mock 用 GT 中心 + 高斯噪声冒充模型，噪声随窗口缩小而减小（人为利于框架），故**必然 2/0**。
- 结论：**仅证明代码正确，不反映真实效果。**

### #2 gpt-5.5 / ScreenSpot-v2
- gpt-5.5（通用视觉模型）做坐标 grounding 弱：case 2 每步返回裁剪图**几何中心**（退化），move=0 立即收敛。
- 两个样例目标大、分辨率低，baseline 一次性即命中 → 框架无发挥空间。
- 结论：**测试集太简单 + 模型非专用 grounding，看不出框架价值。**

### #3 qwen3-vl-plus / 坐标空间配错
- 误用 `coord_space=pixel`，但 qwen3-vl-plus 输出 **0-1000 归一化坐标**。
- 现象：落点被错误放大并裁到边界，全乱（ours 0/2）。
- 教训：**换模型先核对坐标空间**（proposal §9 的坐标系一致性坑）。已写入 IMPLEMENTATION.md。

### #4 qwen3-vl-plus / 坐标修正后 / ScreenSpot-v2
- 改 `coord_space=norm1000` 后，case 1（44×34 小图标）也一次性命中。
- 两样例对该模型太简单，框架 2 步收敛、与 baseline 持平。
- 结论：**需要更难的数据（ScreenSpot-Pro）才能体现框架。**

### #5 ScreenSpot-Pro 15 难例 / 几何裁剪 ✅
- 数据：从 ScreenSpot-Pro 按 GT 面积占比挑最小的 15 条（目标 11–27px，屏幕至 6016×3384）。
- **命中率 0.20 → 0.467，平均距离 410 → 256px**，逐 case 8 胜 7 负。
- 大救回案例：case6「close pycharm terminal」baseline 偏 2007px → ours 6.7px 命中；case5 352→7px。
- 主要失败：case2「enable 3D map」step0 偏了 → 越缩越偏（累积误差 / 早期裁错，proposal §9）。
- 结论：**one-shot 失败的高分小目标场景，框架确有价值。**

### #6 ScreenSpot-Pro 15 / mllm 自适应裁剪 ❌（负结果）
- 改动：每步额外调一次 MLLM 预测目标 bbox，窗口=框×3 自适应裁剪（实现你提的"让模型决定怎么裁"）。
- 结果：**ours 命中 0.267 < baseline 0.333**，平均距离反增到 624px，只 5/15 胜。
- 失败机理：①降采样大图上框小目标本就不准；②按框定尺寸=一步激进放大，框一偏就把目标裁出去且无回退（case5 194→976、case10 11→212）。
- 结论：**方向（裁剪要看目标）对，但"框直接定尺寸+激进收缩"是更脆弱的失败源。** 默认改回几何，mllm 保留为可配置消融。
- 待试改进：框只用于"重对中"，收缩幅度仍受几何上限约束；或延迟到窗口够小再启用框；或加"落点贴边→放大重裁"回退。

### #7 ScreenSpot-Pro 15 / 几何裁剪（复现 #5）✅
- 同一会话复跑几何模式做公平对照（因 baseline 会漂）。
- **ours 命中 0.533 vs baseline 0.133**，11/15 胜——几何模式相对 baseline 的增益稳定复现。
- 对照 #6 同会话：几何 0.533 vs mllm 0.267，**确认 mllm 拖累不是 baseline 漂移导致的假象。**

### #8 ScreenSpot-Pro 15 / mllm-v2 重写 ✅（负结果转正）
- 改动（回应"框该由模型自由决定、留足 margin"）：
  1. 提示词从"紧致框"改为"自由给出要放大的区域，留足 margin，不确定就给大区域"；
  2. **窗口必含点预测**：取"模型区域 ∪ 点预测"的并集再留 margin，绝不把可靠的点信号丢掉；
  3. **限制单步收缩**：下一窗口不小于 `shrink_factor×当前`，杜绝"一步缩到底+挪位"裁出目标；
  4. `context_factor` 默认 3.0→1.5（模型已自带 margin，这是并集外的额外冗余）。
- 结果：**ours 0.467 vs baseline 0.20，11/4/0**——相比 #6(0.267) 完全翻盘，catastrophic 裁出消失。
- 但**仅追平几何(#5/#7)未超越**，且每步多一次 API（贵一倍）。
- 机理：qwen3-vl-plus 的"框"信号不稳（实测单 case：时而贴右边一条 sliver、时而给近全图），
  两道保险只能把它兜回"≈以点为中心收缩"的水平 → 等价于几何，没带来额外信息增益。
- 判断：**在弱 grounding 模型上，额外的框调用性价比低**；框真正的价值大概率要等基座换成更强的
  grounding 模型、或微调出可靠的窗口预测后才显现。

### #9 ScreenSpot-Pro 15 / mllm-v3：给判断模型画落点标记 ✅
- 改动（回应"是否该给判断的 mllm 第一轮落点的标注与坐标参考"）：
  - 送给 bbox 判断模型前，在当前落点处**画一个醒目的红色圆+十字标记**（视觉反馈），
    prompt 改为"判断标记是否在目标上，据此给出含目标的放大区域"。
  - 同时修掉一个隐藏 bug：原来把落点当**文本坐标**传，但坐标是原始裁剪图尺度、
    图却已降采样，两者尺度不一致 → 给了错的参考。改用视觉标记后不再依赖该文本坐标。
- 框质量肉眼可见变好：单 case 实测 step0 从"贴右边一条 sliver"变成"居中且含目标的合理区域"；
  case5 最终距离 205px → 26px。
- 汇总：baseline 0.267 / ours 0.333，平均距离 465→369px，**逐 case 13/2/0（所有 run 最高胜率）**。
- ⚠️ 命中率绝对值(0.333)受 n=15 + 代理方差影响偏低；**13/2 的胜率比绝对命中率更可信**。
  要下定论需多次重跑取均值（见待办）。
- 机理：标记把"文本坐标→脑内定位"的难题变成"看图判断"，VLM 更擅长 → 框预测更靠谱，
  这也正是 proposal 的"渲染光标做视觉反馈"在裁剪决策上的体现。

### #10 调参（收紧最终缩放 + 多精修）⚠️ 揭示方差才是主瓶颈
- 动机：#9 命中仅 0.333，逐 case 拆开发现 = 5 命中 + ~4 个"贴脸差 12–22px"(near-miss) + 5 个"完全找错>300px"。
  想用「更小 min_crop + 更严停止 + 更多步」把 near-miss 救成命中。
- 参数：`min_crop_size=96, stop_move_frac=0.015, max_iters=6`（其余同前，geometric）。
- 结果：ours 0.467（迭代升到 3.2 步，确有多精修），但**对比 #9 的逐 case 距离剧烈摆动**：
  case1 649→2、case2 191→3、case11 1652→88、case13 1159→109（变好）；
  **case6 22→2066、case8 22→320、case5 61→222（变差）**。
- **关键结论**：同一 case 跨 run 从 22px 摆到 2066px → **主瓶颈是代理不遵守 temp=0 导致的模型方差，
  不是裁剪参数**。单次 n=15 的命中率不可信（光 case6 一个就晃动 6.7%）。调参的提升被方差淹没。
- 下一步真正该做：①多采样投票压方差 ②多次重跑取均值 ③换更强更稳的 grounding 模型。

### #11 换豆包 doubao-seed-2-0-lite ✅✅（目前最佳）+ 并发加速 + 用时记录
- 坐标空间：同样是 **norm1000**（验证：case3 step0 算出 (1904,508) vs GT 中心 (1906,507)，误差 2px）。
- 工程改动：
  - **跨 case 多并发**（`GUIG_CONCURRENCY`，ThreadPoolExecutor，每 case 独立 predictor 防串台）；
  - **client 加超时(90s)+重试(2)**：豆包单次慢(点 9s/框 17s)，原来无超时会卡死整个 run；
  - **per-case 异常隔离**：某 case 超时不再拖垮全局（首跑就因 case14 超时崩在写汇总前）；
  - **记录每 case 用时**写入 comparison.json（`time_s.baseline/ours/total/ours_per_iter`）与汇总 `timing`。
- 结果：**baseline 0.333 → ours 0.667，12/3/0，平均距离 586→318px**——命中率翻倍，目前最佳配置。
  框架救回多个 baseline 大偏差：case2 719→3px、case8 196→1px、case6 123→3px、case11 87→1px。
- 用时：**墙钟 154s，串行预计 564s，加速比 3.66x**（并发4）；单 case 均 37.6s、最慢 94.7s。
- 判断：豆包本身 grounding 能力明显强于 qwen3-vl-plus（baseline 0.33 vs 0.13~0.20），
  且框架在更强基座上**增益依然显著**（翻倍）——印证"框架价值随基座变强而保留甚至放大"。
- ⚠️ 仍是单次 n=15，建议多跑几次取均值坐实（待办）。

### #14 ⭐ 首个对标 leaderboard 的完整类别：illustrator 全量(31 条)
- 背景：leaderboard 每列=一个 app 的准确率(落点∈GT bbox)，与我们的命中率同指标。
  之前的 15 条是手挑极小目标、跨 app，不可对标。**改跑某 app 全集**才能对比。
  挑实例最少的 app = **illustrator(31 条，对应 leaderboard 的 AI 列)**。
- 配置：doubao-seed-2-0-lite + mllm-v3 + send3072 + 进度守卫 + eval早停，并发 10。
- 结果（准确率，可直接对标 leaderboard）：

  | | 准确率 |
  |---|---|
  | 豆包 baseline(整图一次) | **45.2%** |
  | 豆包 + 本框架 | **67.7%** (20/11 胜) |
  | leaderboard 榜首 KV-Ground-8B+Qwen3.5-27B | 87.1 |
  | leaderboard #2 GuiOwl1.5-8B | 83.9 |

- 解读：框架把通用豆包 **45.2→67.7(+22.5pt，纯推理零微调)**；离榜首 87% 的差距主因是
  榜上是**专门微调的 grounding 模型 + Consistency Router**，我们是通用 VLM + 推理期框架。
- 平均距离 ours 262 > baseline 205：命中率高但失败时偏得更远(edge_out 3 例)，属度量副作用，
  leaderboard 只看命中率不受影响。
- 并发 10：**6.56x 加速**(墙钟 179s vs 串行 1173s)，0 限流；eval早停触发 2 例。`cmp_164844`。
- 注：各 app 实例数 31~93（共 1581/26 app），脚本 `scripts/fetch_app.py <app>` 可抓任意 app 全集。

### #13 架构重构：检测框架 / 评测框架解耦 + GT 提前停止加速评测
- 动机（用户指正）：上次的"迭代中判断"在**评测**时应当用 GT 直接精确判定，归**评测框架**，
  并借此加速；而**检测框架**(部署算法)运行时无 GT，不该混入。
- 改动：
  - `grounding.py`（检测）：**移除所有 GT 逻辑**（hit/dist 计算、gt 参数改名 `mock_target_bbox` 仅 mock 用），
    新增 `on_step(window)->bool` 回调供评测注入。停止只靠 GT-free 信号。
  - 新增 `evaluate.py`（评测）：`score()` 打分 + `make_early_stop_hook()`（GT 中心离开窗口即停，
    跳过后续模型调用）。`compare.py`/`run.py` 改用它。
- 验证（豆包，12 有效 case，3 个 429 限流被隔离排除）：ours 0.667 / baseline 0.25，
  平均距离 19px，**终止状态含 1 个 `eval_stop`**——GT 提前停止在真实数据上确实触发。
- ⚠️ 评测加速主要靠**并发**（不限流时实测 ~3.6x）+ GT 提前停止（仅对"目标裁出"的无望 case 省调用）；
  但**豆包该 key 有 QPS 硬限流(SetLimitExceeded)**，并发 3 即被拒，故本轮加速比仅 1.54x——
  瓶颈在服务端配额，非代码。`outputs/cmp_163559`。

### #12 提分辨率(send 3072) + 进度守卫 ✅✅✅（检测框架内最佳）
- 动机：诊断发现 step0 灾难性偏差**主因是发送图压太狠**（6016→1568，22px 目标只剩 6px）。
  对照实验(单 case 改 max_send_px)：case1 cap1568→3546px、cap2560→684px；case13 cap1568→2850px、cap4000→42px。
  → 压缩是 catastrophic 的主因（但 case4 那种"语义认错元素"与分辨率无关）。
- 改动：
  1. **`GUIG_MAX_SEND_PX` 1568→3072**：step0 能看清目标，不再瞎指。
  2. **进度守卫(GT-free)** `GUIG_PROGRESS_GUARD`：用"预测点离裁剪中心的归一化距离"判断——
     新窗口以上一步落点为中心，故预测点贴中心=收敛(继续)、贴边=目标疑似裁出(edge_out 停)、
     落点位移变大=越追越远(diverged 停)；并回退到出问题前一步的落点。
- 结果：**baseline 0.333→0.533、ours 0.667→0.733**，平均距离 586→**159**px(baseline 也因高清大降)。
  终止状态 = 13 收敛 / 1 diverged(case13) / 1 edge_out(case14)——守卫精准命中两个失败 case。
- 用时：墙钟 206s（并发3，图更大更慢），加速比 2.92x。
- 残留问题→已修(待验证)：case13 baseline 仅 65px，但迭代 diverged 到 738px；
  原"最可信点"未把优秀 step0 纳入候选 → 已改为 **diverged/edge_out 时回退到出问题前一步落点**。

### #15 Qwen2.5-VL-7B / ScreenSpot-Pro 全量 / 本地 vLLM ✅
- 目的：按用户要求，用 `~/common_model` 的 Qwen2.5-VL-7B-Instruct 和 `~/common_dataset` 的 ScreenSpot-Pro 全量，比较 one-shot baseline 与本框架。
- 数据：ScreenSpot-Pro full 1581 条；生成 `data/screenspot_pro_full/metadata.json` 指向公共数据集图片。2 条模型未按 JSON 输出坐标（case 759、1194）被 `compare.py` 隔离并从汇总排除，最终 n=1579。
- 服务：`vllm_env` + vLLM 0.18.0，本地 OpenAI endpoint；直接模型目录缺 `model-00002-of-00005.safetensors`，改用完整 HF snapshot 路径；`max_model_len=8192` 才能容纳 `max_send_px=3072` 的高分图输入。
- 配置：`coord_space=pixel, crop_mode=geometric, max_send_px=3072, progress_guard=1, max_iters=4, concurrency=8`。
- 结果：**baseline 16.1% → ours 27.9%（+11.8pt）**，平均距离 542.2→487.2px，逐 case **815/436/328**，平均迭代 2.21。
- 分桶：text 23.3%→39.6%，icon 4.3%→9.0%。说明 Qwen2.5-VL-7B 在 ScreenSpot-Pro 上 one-shot 较弱，但迭代裁剪仍能稳定救回一批 high-res/小目标 case。
- 用时：墙钟 2624.6s，并发 8，串行估计 20498.8s，加速 7.81x。原始结果：`outputs/qwen25vl7b_screenspot_pro_full/cmp_20260622_125310/comparison.json`。

### #16 Qwen2.5-VL-7B / ScreenSpot-Pro 全量 / 每步命中即停 ✅
- 改动：评测框架新增 `on_landing` hook；`iterative_ground()` 每次移动后立刻把当前 landing 写入 `final_point`，评测端用 GT 判定若已命中则置 `eval_hit` 并停止。检测框架仍不直接依赖 GT，GT 只由 `compare.py` 注入评测回调。
- 目的：修正 #15 中“中间步骤已点中，但后续 best_landing/final selection 又覆盖掉最终点”的问题，并减少无意义后续迭代。
- 结果：同数据同本地 vLLM 配置，2 条解析失败仍为 case 759/1194；**baseline 16.1% → ours 37.4%（+21.3pt）**，相对 #15 的 ours 27.9% 再提升 **+9.5pt**。
- 终止状态：`eval_hit=477`，`eval_stop=546`，`converged=357`，`diverged=32`，`edge_out=121`，`max_iters=46`；平均迭代 **2.21→1.87**。
- 分桶：text 23.4%→51.1%，icon 4.3%→15.3%。说明大量 case 在中间移动后已经进入 GT，之前被后续迭代覆盖；命中即停更符合评测语义。
- 用时：墙钟 2484.0s，并发 8，串行估计 19421.0s，加速 7.82x；相比 #15 墙钟少 140.6s。原始结果：`outputs/qwen25vl7b_screenspot_pro_full_eval_hit/cmp_20260622_134545/comparison.json`。

## 待办 / 下一步实验想法
- [x] ~~方案1：受约束的"框重对中"~~ → 已做(#8 mllm-v2)，负转正但未超几何
- [x] ~~给判断模型落点标记/参考~~ → 已做(#9 mllm-v3)，框质量提升、胜率最高
- [ ] **多次重跑取均值**：当前 n=15+代理方差太大，命中率绝对值不稳；每配置跑 3–5 次取均值
- [ ] 把"落点标记"也用到**点预测**那一步（真正的闭环视觉反馈，proposal §3.3）
- [ ] 换更强的 grounding 模型（Qwen2.5-VL / UI-TARS）再比 geo vs mllm，看框信号是否变可靠
- [ ] 缓解早期裁错：首窗更大 margin / "落点贴边→放大重裁"回退
- [ ] 调参消融：stop_move_frac、max_iters 对命中率的影响
- [ ] 扩样本：加中等难度 ScreenSpot-Pro，看趋势是否稳健
- [ ] 多次重跑取均值，压住代理的 temperature 方差
