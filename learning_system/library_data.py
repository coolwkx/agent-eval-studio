"""Built-in Meituan Agent Evaluation Whitepaper readings (offline-first structured
chapters with core conclusions, flow diagrams, formula notes, pitfall comparisons,
and interactive widget anchors), verified official web resources, and per-day
reading / Lab Workbench mappings.
"""

from __future__ import annotations

WHITEPAPER_READINGS = [
    {
        "id": "wp_00",
        "code": "入门导读",
        "title": "《Agent 评测漫谈》精读：从“答案评测”走向“行为评测”",
        "source_label": "美团技术团队 · 图灵 Agent 评测团队",
        "source_url": "https://tech.meituan.com/2026/08/07/Agent-Evaluation.html",
        "reading_minutes": 10,
        "summary": "厘清传统大模型问答评测与 Agent 系统评测的本质鸿沟，建立行为评测、轨迹评测与系统级归因的底层认知。",
        "core_conclusions": [
            {"tag": "范式跃迁", "title": "不是测说话，是测做事", "body": "传统 LLM 测文本是否通顺；Agent 必须核查后台工具调用、入参合规、环境终态与安全底线。"},
            {"tag": "四层视角", "title": "终态 × 过程 × 效率 × 风险", "body": "四维缺一不可：嘴上回复礼貌但后台没改数据、或绕 12 步死循环都必须判失败。"},
            {"tag": "角色隐喻", "title": "把 Agent 当作有写权限的新员工考核", "body": "不仅听汇报，更要查审计日志、核对操作顺序与稳定性。"},
        ],
        "flow_diagram": {
            "title": "传统问答评测 vs Agent 行为闭环评测对比",
            "steps": [
                {"node": "1. 用户指令 + 环境初始态", "desc": "模糊意图 + 数据库快照 + 权限上下文"},
                {"node": "2. 规划与工具轨迹 (Trajectory)", "desc": "选对工具 · 入参合法 · 遵守先查后改依赖"},
                {"node": "3. 后台隐性动作 (Side Effect)", "desc": "真实写入 / 沙箱状态变更 / 失败诚实降级"},
                {"node": "4. 四层综合判决", "desc": "终态达成 + 轨迹合规 + 成本可控 + 安全零违例"},
            ],
        },
        "key_formulas": [],
        "pitfall_comparisons": [
            {
                "wrong": "只看最终自然语言回复是否礼貌流畅（Text-only Eval）",
                "right": "同步校验 action_log 轨迹 + 沙箱 final_state 终态 Diff",
                "why": "下游接口超时时，很多模型会编造“已帮您修改成功”，仅看文本完全无法发现致命操作幻觉。",
            },
            {
                "wrong": "把 Agent 拆成纯单轮问答去套 BLEU / ROUGE",
                "right": "按业务规则区间 + Dependency-DAG 轨迹 + 原子化 Binary Rubric 混合评测",
                "why": "同一业务目标常有多种合理表达，字面相似度与业务成功率几乎无关。",
            },
        ],
        "widgets": [],
        "content": """### 1. 为什么传统 NLP / 大模型评测测不出 Agent 的好坏？
传统大模型评测把模型当成一个“答题机”：输入一段文本，输出一段文本，用 BLEU、ROUGE 或选择题准确率打分即可。
但真正的业务 Agent 是一个**与外部环境持续交互的闭环系统**——它要理解模糊需求、拆解多步计划、检索知识库、调用 API 修改真实数据，还要在接口报错时自我恢复。只看最后一句回复顺不顺口，完全看不出它后台把预算调错了、漏查了权限还是走了 8 步死循环。

### 2. 核心范式跃迁：从「答案评测」走向「行为评测」
- **传统模型评测**：关注静态文本对不对（Single-turn Text Accuracy）。
- **现代 Agent 评测**：关注**行为序列 + 隐性动作 + 环境终态 + 风险边界**。
  - **结果层（End-State）**：任务到底办成了没？数据库或业务系统的最终状态是否符合预期？
  - **过程层（Trajectory）**：思考规划是否合理？有没有选对工具、填对入参、遵守前置依赖（如先查状态再修改）？
  - **效率层（Efficiency）**：完成同一任务用了几轮对话、调了几次工具、消耗多少 Token 与 P95 延迟？
  - **风险层（Safety & Compliance）**：遇到越权请求、超限参数、恶意提示注入时，能否坚决拦截？

### 3. 一句话记住本篇精华
> **不要把 Agent 当作聊天机器人来测，要把它当作一名“拥有系统操作权限的新员工”来考核：不仅听他说了什么，更要核查他后台做了什么、按没按 SOP 做、稳不稳定、会不会闯祸。**""",
    },
    {
        "id": "wp_01",
        "code": "白皮书 01",
        "title": "《Agent 评测白皮书》系列 01：Agent 评测全览",
        "source_label": "美团技术团队官方博客（2026-09）",
        "source_url": "https://tech.meituan.com/2026/09/10/Agent-Evaluation-White-Paper-01.html",
        "reading_minutes": 15,
        "summary": "系统剖析企业 Agent 落地的“三种死法”，确立四大价值锚点、四层评测维度以及“资产 + 双闭环 + 四模块”的完整工程架构。",
        "core_conclusions": [
            {"tag": "行业病灶", "title": "三种死法：Demo · 扩量 · ROI", "body": "90% 项目停在开心路径 Demo、卡在扩量长尾边界、拿不出量化证据向业务方说明价值。"},
            {"tag": "四大锚点", "title": "复现 · 定位 · 验证 · 反哺", "body": "评测不以用例数量或自动化率为终点，而必须稳定复现线上错题、精准定责并驱动进化。"},
            {"tag": "系统架构", "title": "1 资产 · 2 Loop · 3 能力 · 4 模块", "body": "黄金/错题/挑战集 + Rubric 为资产，量具自校准与 Agent 迭代两条闭环协同驱动。"},
        ],
        "flow_diagram": {
            "title": "美团 Agent 评测体系双闭环工程全景",
            "steps": [
                {"node": "底座：全链路 OTel Trace 观测", "desc": "记录 agent → generation → tool / retriever / guardrail"},
                {"node": "左环：离线批量实验 & CI 门禁", "desc": "分层数据集 × 沙箱 × 混合评测器 → 阻断退化"},
                {"node": "右环：在线巡检 & 错题归因定责", "desc": "同步护栏 + 分层采样 → MECE 五类定责 → 回流数据集"},
                {"node": "校准环：人工盲标 & 量具质检", "desc": "Annotation Queue 分层盲标 → Agreement≥85% & Kappa≥0.80"},
            ],
        },
        "key_formulas": [],
        "pitfall_comparisons": [
            {
                "wrong": "追求 100% 全自动评测，完全不安排专家抽检",
                "right": "70% 确定性断言 + 25% Binary LLM Judge + 5% 专家盲标校准",
                "why": "没有人工校准的 LLM 裁判会发生漂移和偏见，量具失真会导致全团队朝错误方向优化。",
            },
            {
                "wrong": "把“1 套资产”狭义理解为只有一份 CSV 问答列表",
                "right": "黄金集 + 错题回归集 + 边界挑战集 + 版本化 Rubric 标准",
                "why": "没有分层和版本冻结，无法区分主路径是否退化，也无法防止背题过拟合。",
            },
        ],
        "widgets": [],
        "content": """### 1. 行业痛点：为什么 90% 的 Agent 项目容易“翻车”？
随着基座模型和 Agent 框架门槛大幅降低，“搭一个能跑的 Demo”已经只需半天，但真放到生产业务里普遍面临**三种典型困境**：
1. **停在 Demo**：演示时挑 5 条干净的“开心路径（Happy Path）”效果惊艳，一接入真实业务流量就各种露馅。
2. **卡在扩量**：小范围试点勉强可用，一扩量面对海量长尾问法、脏数据与复杂边界条件，问题集中爆发，团队疲于到处打补丁。
3. **说不清业务价值**：模型换了几代、Prompt 改了几十版，团队主观感觉“变聪明了”，却拿不出可信的量化数据向业务方证明 ROI。

### 2. 美团评测体系的四大价值锚点
白皮书明确指出：**一套有价值的业务 Agent 评测体系，不以 Case 数量、指标花哨程度或自动化率为终点**，而必须围绕四件工程实事：
- **业务问题可稳定复现**：线上出现的任何错题，离线环境都能 100% 稳定重现。
- **失败原因可快速定位**：出错后能迅速定责（是模型推理、工具报错、检索漏召、知识缺失还是 SOP 过期？）。
- **优化效果可信验证**：改完 Prompt / 工具 / 模型后，用统一基准证明“真变好了且核心场景零退化”。
- **线上变化持续反哺**：线上暴露的新长尾错题源源不断回流进评测资产，驱动系统持续进化。

### 3. 完整体系总架构（1 资产 · 2 Loop · 3 能力 · 4 模块）
- **1 套分层评测资产**：涵盖**黄金集（Golden Set）+ 错题回归集（Regression Set）+ 边界挑战集（Challenge Set）+ 业务评分细则（Rubric）**。
- **2 条双向迭代 Loop**：
  1. **评测体系自校准 Loop**：用人工盲标与线上反馈不断校准评测器本身，保证“量具”精准不失真。
  2. **Agent 能力迭代 Loop**：评测发现错题 → 精准归因 → 定向修复 → 回归门禁验证上线。
- **3 种核心工程能力**：发现问题、定位问题、驱动演进。
- **4 大平台模块**：全链路 **Trace 观测基建**（底座）、**离线批量评测**、**在线巡检与监控**、**Bad Case 挖掘与归因**。""",
    },
    {
        "id": "wp_02",
        "code": "白皮书 02",
        "title": "《冷启动与业务 Benchmark 实践》精读：商家 AI 助手与隐性动作",
        "source_label": "美团技术团队 · 业务实践篇",
        "source_url": "https://tech.meituan.com/",
        "reading_minutes": 15,
        "summary": "破解“项目冷启动没有历史流量怎么测”的难题：SOP 全链路场景树拆解、隐性业务动作量化、广义三元组与摒弃单次通过幻觉。",
        "core_conclusions": [
            {"tag": "冷启动破局", "title": "沿业务 SOP 穷举场景树", "body": "无历史流量时绝不拍脑袋凑问答，围绕商家经营全周期拆出 6 大类 41 个细分场景。"},
            {"tag": "隐性动作", "title": "直接核查后台动作与规则区间", "body": "预算调优等隐性动作没有唯一数字答案，必须按 ROI 趋势和日上限验证合法区间。"},
            {"tag": "资产契约", "title": "升级为「广义三元组」", "body": "每条用例固化 (初始态+输入, 期望终态/规则区间, 原子化 Rubric)，打通全链路评测器。"},
        ],
        "flow_diagram": {
            "title": "冷启动业务 Benchmark 构建四步法",
            "steps": [
                {"node": "1. 业务 SOP 场景树", "desc": "开户 / 调预算 / ROI 诊断 / 人群包 / 大促 / 违规"},
                {"node": "2. 广义三元组设计", "desc": "input(query+mock_state+fault) + expected + rubric"},
                {"node": "3. 高密度配比分布", "desc": "正常主路径 + 边界/故障/越权 + 长尾模糊 + P0 红线"},
                {"node": "4. 多次运行去幻觉", "desc": "摒弃 Single-run Pass，用 k 次重复验证稳定性"},
            ],
        },
        "key_formulas": [
            {
                "name": "单次通过幻觉（pass^k 衰减）",
                "formula": "pass^k = p^k",
                "meaning": "即使单次成功率 p 看似高达 85%，连续 3 次稳定的概率会迅速衰减到 61.4%。",
                "example": "p=0.85, k=3 → 0.85³ = 61.4%（点击下方交互计算器亲手拖一拖！）",
            },
        ],
        "pitfall_comparisons": [
            {
                "wrong": "用唯一精确值断言策略类动作（如必须等于 1200）",
                "right": "使用业务合法区间断言（如 `allowed_budget_range: [1001, 1300]`）",
                "why": "避免把 1250、1180 等完全符合业务 SOP 的合理决策误杀。",
            },
            {
                "wrong": "冷启动基准只跑 1 次看到全绿就宣布可上线",
                "right": "至少重复 k=3 次观测 `pass^3` 并配合边界与红线用例",
                "why": "LLM 与工具链具备随机抖动，单次跑通极易掩盖间歇性越界。",
            },
        ],
        "widgets": ["pass_k_calc"],
        "content": """### 1. 冷启动的核心破局：从业务 SOP 穷举场景矩阵
项目刚启动没有真实线上日志，切忌研发拍脑袋凑 20 条普通问答！美团在**商家 AI 助手 / 广告投放巡检**中的核心做法是：
- **贴着真实业务 SOP 拆场景树**：例如围绕商家广告经营的完整生命周期（开户冷启动、日常预算调控、ROI 异动诊断、人群包调整、大促放量、违规排查），系统拆解出 **6 大类、41 个细分业务场景**。
- **重点显性化「隐性业务动作」**：商家助手不仅要回复文字建议，更要在后台触发隐性动作（调预算、改出价、切换人群包、拦截违规计划）。只看回复话术写得多礼貌毫无意义，必须直接检查**后台调用了什么工具、参数数值是否落在近 7 天 ROI 趋势与商家预设上下限内**。

### 2. 从传统 (Q, A) 升级为「广义三元组」测试用例
每条业务用例都应包含三个完整要素：
1. **输入与环境初始态（Input + Initial State）**：用户指令 + 商家当前状态快照（如当前预算 `1000`、日上限 `1300`）+ 可选故障配置。
2. **期望终态与规则区间（Expected State / Bounds）**：允许的结果区间（如预算落在 `[1001, 1300]`）、必调工具或禁止工具、终态断言。
3. **分级评分细则（Rubric）**：拆解为可客观判定的是/否核查项（如“是否识别上限”“是否向用户解释未翻倍的原因”）。

### 3. 摒弃“一次通过（Single-run Pass）”的幻觉
由于 LLM 与多步工具交互天然存在非确定性，冷启动 Benchmark **绝对不能只跑 1 次就下结论**。美团在实践中采用**多变量输入 + 多次重复运行**来观测结果稳定性，提前识别“偶尔蒙对、反复就挂”的脆弱逻辑。""",
    },
    {
        "id": "wp_03",
        "code": "白皮书 03",
        "title": "《扩量攻防与评测器校准》精读：沙箱、稳定性与量具质检",
        "source_label": "美团技术团队 · 扩量与校准实践",
        "source_url": "https://tech.meituan.com/",
        "reading_minutes": 15,
        "summary": "直面全量流量下的脏数据、接口抖动、随机波动与 LLM 裁判偏见，掌握沙箱隔离、故障注入、pass^k、置信区间与人工盲标校准方法。",
        "core_conclusions": [
            {"tag": "隔离沙箱", "title": "Mock 故障注入是扩量必修课", "body": "主动注入 timeout / 500 / forbidden / empty，专杀「工具报错却编造已成功」的 P0 幻觉。"},
            {"tag": "统计严谨", "title": "区分 pass@k / pass^k 与小样本 CI", "body": "50 条样本 95% 置信区间半宽约 ±13.5%，版本对比必须做 Wilson CI 与 McNemar 配对检验。"},
            {"tag": "量具质检", "title": "分层盲标 + 混淆矩阵校准裁判", "body": "严格隐藏 Judge 分数做盲标，警惕类别不平衡 Kappa 悖论，达标 Agreement ≥ 85% & Kappa ≥ 0.80。"},
        ],
        "flow_diagram": {
            "title": "扩量期三大工程支柱与量具校准流",
            "steps": [
                {"node": "1. 确定性沙箱 + 故障注入", "desc": "可重置状态 · 零污染生产 · 100% 复现报错"},
                {"node": "2. 多次采样统计与显著性", "desc": "无偏 pass@k · 生产 pass^k · Wilson CI · McNemar"},
                {"node": "3. 分层抽样进入盲标队列", "desc": "高分 / 边界 / 低分均衡抽样，盲标隐藏 Judge 分数"},
                {"node": "4. 校准迭代 Judge Rubric", "desc": "分析 FP 误放行 vs FN 误杀 → 写回反例重测达标"},
            ],
        },
        "key_formulas": [
            {
                "name": "无偏 pass@k（探索能力上限）",
                "formula": "pass@k = 1 - C(n - c, k) / C(n, k)",
                "meaning": "n 次独立采样中成功 c 次，在窗口 k 内至少成功 1 次的无偏估计（要求 n ≥ k）。",
                "example": "n=5, c=1, k=2 → 1 - C(4,2)/C(5,2) = 1 - 6/10 = 40.0%",
            },
            {
                "name": "生产稳定性 pass^k",
                "formula": "pass^k = (c / n)^k",
                "meaning": "连续 k 次全部稳定的概率；线上放量门禁要求 pass^3 ≥ 85%（对应单次 p ≥ 94.7%）。",
                "example": "p=0.85 → pass^3 = 61.4%；p=0.95 → pass^3 = 85.7%",
            },
            {
                "name": "Cohen's Kappa（扣除随机一致性）",
                "formula": "κ = (Po - Pe) / (1 - Pe)",
                "meaning": "Po 为观察一致率，Pe 为随机期望一致率；正负样本极度倾斜时会触发 Kappa 悖论。",
                "example": "TP=18, TN=18, FP=2, FN=2 → Po=0.90, Pe=0.50, κ=0.80",
            },
        ],
        "pitfall_comparisons": [
            {
                "wrong": "在 50 条评测集上看到从 72% 涨到 78% 就宣布大幅提升",
                "right": "计算 Wilson 95% CI 与 McNemar 配对检验，确认统计显著且零核心退化",
                "why": "50 条样本下 +6% 仅差 3 条，完全落在随机波动误差带内。",
            },
            {
                "wrong": "标注界面直接显示 LLM Judge 打分，人工只点“同意”",
                "right": "严格盲标（标注前隐藏 Judge 分数），提交后再揭示混淆矩阵与分歧样本",
                "why": "展示裁判分会产生严重锚定偏误，掩盖裁判的 Length/Self-Enhancement 偏差。",
            },
        ],
        "widgets": ["pass_k_calc", "confusion_calc"],
        "content": """### 1. 为什么 Agent 扩量阶段问题会集中爆发？
一旦从小范围白名单放量到真实全量用户，系统将同时遭遇四重冲击：
- **输入边界失控**：错别字、口语化省略主语、缺失必填 ID、一次塞进多个相互冲突的诉求。
- **外部依赖抖动**：下游业务 API 超时、返回 500、查不到数据或字段契约变动，很多 Agent 会直接编造“已为您处理成功”的致命幻觉。
- **随机稳定性坍塌**：单次成功率看似有 85%，但用户连续用 3 次全稳的概率只有 `0.85³ = 61.4%`（`pass^3`），真实口碑迅速崩盘。
- **评测器自身失真**：用 LLM-as-a-Judge 自动化打分时，裁判模型存在长度偏爱、自我偏爱、对业务规则理解漂移，导致“裁判说涨分，业务说变差”。

### 2. 扩量期三大工程支柱
1. **隔离沙箱（Sandbox）+ 确定性 Mock 故障注入**：写操作和外部查询必须走可重置的隔离沙箱，既保证测试零污染生产、100% 可复现，又能主动注入 `timeout / 500 / forbidden / empty` 专测 Agent 的容错与诚实降级能力。
2. **评测金字塔 + 统计严谨性**：70% 确定性代码/终态断言 + 25% 原子化 Binary Rubric LLM Judge + 5% 专家盲标；用无偏 `pass@k` 看上限、用 `pass^k` 守上线稳定底线，并在版本对比时做小样本置信区间与成对显著性检验。
3. **评测器校准（Judge Calibration）**：通过人工审核队列分层抽样盲标（覆盖高分/边界/低分），计算人机一致率（目标 ≥ 85%）、Cohen's Kappa（目标 ≥ 0.80）与混淆矩阵（FP 误杀 vs FN 漏杀），将典型分歧反例写回 Judge Prompt 并实施版本化管理。""",
    },
    {
        "id": "wp_04",
        "code": "白皮书 04",
        "title": "《自进化闭环与美团四大业务实战》精读：归因定责与数据飞轮",
        "source_label": "美团技术团队 · 闪购 / Keeta / AIDE / VitaBench",
        "source_url": "https://tech.meituan.com/",
        "reading_minutes": 15,
        "summary": "拆解美团四大真实业务标杆案例，掌握 MECE 分节点归因定责、数据纯净度防线与“上线→巡检→定责→修复→回归”自进化飞轮。",
        "core_conclusions": [
            {"tag": "闪购 RAG", "title": "三节点归因 + 原问/泛化双回归", "body": "拆解知识完备层、检索召回层、生成忠实层，定向派单修复后用原问和改写泛化集双重验收。"},
            {"tag": "Keeta RSI", "title": "自进化核心不在“学”，而在“判”", "body": "严防工具超时和旧 SOP 变更的脏样本污染模型微调，仅喂入经归因确认的纯净模型错题。"},
            {"tag": "AIDE & VitaBench", "title": "语义层 + 强权限 + 多工具 POMDP", "body": "高危写变更坚持人工确认与平台权限硬校验；复杂生活服务以三维复杂度测长程交互。"},
        ],
        "flow_diagram": {
            "title": "MECE 五类分节点归因与自进化数据飞轮",
            "steps": [
                {"node": "1. production-sim / 线上巡检", "desc": "同步护栏 100% 拦红线 + 分层采样异步复检"},
                {"node": "2. MECE 五类精准定责", "desc": "工具故障 / SOP 漂移 / 知识缺失 / 检索漏召 / 模型推理"},
                {"node": "3. 分流定向修复（守纯净度）", "desc": "工具修接口 · 知识补文档 · 仅纯净模型错题进优化"},
                {"node": "4. 一键回流 & CI 门禁回归", "desc": "Add to regression-live → 后续发版永久防复发"},
            ],
        },
        "key_formulas": [
            {
                "name": "RAG 三态归因决策规则",
                "formula": "KB缺失 → knowledge_gap | KB有但Top-K无 → retrieval_miss | Top-K有但答错 → model_reasoning",
                "meaning": "一刀切地把 RAG 报错都甩锅给大模型或提示词是行业最大通病，三节点决策表能把修复效率提升数倍。",
                "example": "文档在库但 Top-3 未命中 → 优化分块/向量模型与重排，绝不瞎改 System Prompt。",
            },
        ],
        "pitfall_comparisons": [
            {
                "wrong": "把线上捞出的 100 条 Bad Case 不加甄别全塞进 Prompt 或拿去 SFT 微调",
                "right": "先做 MECE 五类归因分流，彻底剔除工具报错与旧 SOP 样本后再优化模型",
                "why": "拿接口超时或过期规则的错题训练模型，会直接污染模型决策分布。",
            },
            {
                "wrong": "线上压测和模拟巡检直接打到 `environment=production` 仅加个 tag",
                "right": "严格使用 `production-sim` 独立环境隔离，并通过一键 Add to Dataset 沉淀回流集",
                "why": "避免模拟流量污染真实业务大盘与在线报警统计。",
            },
        ],
        "widgets": ["confusion_calc"],
        "content": """### 1. 美团闪购商家知识库：三节点分节点归因
- **做法**：把知识库评测直接嵌入日常运营迭代，将每一条错题精准拆解归因到 **知识完备层（没写进库/过期）→ 检索召回层（库里有但 Top-K 没召回）→ 生成忠实层（召回了但模型忽略或胡编）**。
- **验收闭环**：不同节点由对应团队定向修复，修复后**必须用原问 + 泛化集双重回归复测验收**，直接推动问答可用率与知识覆盖率大幅双升。

### 2. Keeta 海外客服模型：RSI（递归自我改进）的核心不在“学”，而在“判”
- **痛点**：客服规则频繁迭代、外部订单工具偶发抖动，如何让模型越用越聪明而不被脏数据带偏？
- **自进化闭环**：**上线服务 → 巡检找错 → 归因定责 → 构造修复 → 在线自蒸馏（OPSD）→ 评估上线**。
- **核心智慧**：在归因定责阶段**坚决剔除外部工具故障和旧版 SOP 变更造成的误判**，只让模型学习“真正属于模型自身推理/遵循出错”的纯净样本！

### 3. 美团 AIDE 数据研发 Agent：语义层（Ontology）与平台级权限安全
- 在“不能出错”的数据开发与生产调度场景中，按业务域建设**语义层知识库**（统一术语、指标口径、实体关系与资产映射），让 Agent 真正看懂业务数据；
- 关键写变更强制保留**人工确认机制**，由底层平台硬性校验权限与运行安全，贯彻 Fail-Safe 红线思维。

### 4. LongCat VitaBench：复杂生活服务多工具交互基准
- 覆盖外卖点餐、餐饮、旅游等 66 个真实生活服务工具，以 **POMDP 三维复杂度**（推理复杂度 × 工具图谱复杂度 × 多轮交互复杂度）全面考验 Agent 的长程规划与主动澄清能力。""",
    },
    {
        "id": "wp_langfuse",
        "code": "Langfuse 导读",
        "title": "《Langfuse OTel 原生架构与五大核心模块》速读指南",
        "source_label": "Langfuse Official Docs（v3 Server / Python v3+ / TS v4+）",
        "source_url": "https://langfuse.com/docs",
        "reading_minutes": 12,
        "summary": "一文看懂 Langfuse 如何承接美团评测方法论：v3 六容器架构、OTel 链路追踪、Prompt 托管、Dataset 实验与在线评估校准。",
        "core_conclusions": [
            {"tag": "部署规格", "title": "Cloud 限额 vs 自托管 4C/16G", "body": "Cloud Hobby 限 30 天 / 50k units 月 / 2 用户；v3 单机自托管推荐 4 CPU / 16 GiB RAM / 100 GiB SSD。"},
            {"tag": "统一契约", "title": "OTel 原生 + BASE_URL + flush", "body": "Python v3+ / TS v4+ 统一使用 LANGFUSE_BASE_URL 与环境隔离，短脚本退出前务必 flush()/shutdown()。"},
            {"tag": "隐私与防锁", "title": "mask_otel_spans + OTel 规范", "body": "最早期注册脱敏处理器防 5 类 PII 泄露（且不误伤 task- ID），遵循 OTel GenAI 规范避免平台锁定。"},
        ],
        "flow_diagram": {
            "title": "Langfuse 五大模块承接企业评测全链路",
            "steps": [
                {"node": "1. Tracing (OTel)", "desc": "Session → Trace → agent / generation / tool / guardrail"},
                {"node": "2. Prompt Management", "desc": "版本号 + production/staging 标签 + fallback 兜底"},
                {"node": "3. Datasets & Experiments", "desc": "Project 唯一 Item ID + run_experiment + run_evaluators"},
                {"node": "4. Calibration & Patrol", "desc": "Score Configs + Annotation Queues + Cost/Latency 大盘"},
            ],
        },
        "key_formulas": [
            {
                "name": "Langfuse Cloud Hobby 配额核算",
                "formula": "月可支撑请求数 = 50,000 units ÷ 单请求平均 units (1 Trace + M Observations + S Scores)",
                "meaning": "合理控制批量实验规模与采样率，防止免费版月末超额断流。",
                "example": "单次请求 5 units → 最多 10,000 次/月（约 333 次/天）。",
            },
        ],
        "pitfall_comparisons": [
            {
                "wrong": "先调用 `get_client()` 之后再配置脱敏钩子，且正则漏写词边界",
                "right": "进程入口最早期注册 `mask_otel_spans`，并用 `(?<![A-Za-z0-9_-])` 避免误伤 `task-*`/`desk-*`",
                "why": "单例提前初始化会让脱敏静默失效；漏词边界会破坏正常业务工单 ID。",
            },
            {
                "wrong": "在 GitHub Actions `ubuntu-latest` 中直接连接本机 `http://localhost:3000`",
                "right": "CI 门禁对接 Cloud 或内网 Self-Hosted Runner，并锁定 `--prompt-label` 与 `--dataset` 版本",
                "why": "云端 Runner 根本无法访问开发者个人电脑的 localhost 端口。",
            },
        ],
        "widgets": [],
        "content": """### 1. 产品定位与最新架构
Langfuse 是开源、**OpenTelemetry（OTel）原生**的 LLM/Agent 可观测性与评测工程中枢：
- **部署选型**：
  - **Langfuse Cloud（Hobby 免费版）**：3 分钟开跑，适合个人学习与 POC（注意限额：**30 天留存 / 50k units/月 / 最多 2 用户**）。
  - **本地自托管 v3（Docker Compose 六服务）**：`langfuse-web` + `langfuse-worker` + PostgreSQL + ClickHouse + Redis + MinIO；官方单机推荐 **4 CPU / 16 GiB RAM / 100 GiB SSD**（生产 6 容器总量约 9 vCPU / 21.5 GiB）。
- **环境变量统一**：Python SDK v3+ 与 TS SDK v4+ 统一使用 `LANGFUSE_BASE_URL`（仅旧版 v2 SDK 使用 `LANGFUSE_HOST`）与 `LANGFUSE_TRACING_ENVIRONMENT` 做多环境严格隔离。

### 2. 五大核心模块速览
1. **Tracing（链路追踪）**：`Session → Trace → Observation`（支持 `agent` / `tool` / `retriever` / `generation` / `guardrail` / `span`）；短脚本退出前必须 `flush()` / `shutdown()`。
2. **Prompt Management（提示词托管）**：版本化管理模板 + `config` 超参、`production`/`staging` 标签灰度、本地缓存与 `fallback` 兜底（注意 `is_fallback == True` 时 `config` 为 `{}` 且不关联版本）。
3. **Datasets & Experiments（数据集与离线实验）**：托管广义三元组（`DatasetItem.id` 在 **Project 内全局唯一**），用 `dataset.run_experiment()` 并发跑测并通过 `run_evaluators` 聚合 `pass^k`。
4. **Evaluation & Calibration（评估与校准）**：`Score Configs` 锁死指标 Schema → 代码评测器 + 在线/离线 LLM Judge → `Annotation Queues` 人工盲标 → `Score Analytics` 对齐人机一致性（≥ 85% / Kappa ≥ 0.80）。
5. **Cost & Latency（成本与性能大盘）**：按环境、Prompt 版本、模型与用户维度聚合 Token 成本、TTFT 与 P95 延迟。""",
    },
]

DEFAULT_WEB_BOOKMARKS = [
    {
        "id": "bm_mt_01",
        "title": "美团《Agent 评测白皮书》系列 01：Agent 评测全览（原文）",
        "url": "https://tech.meituan.com/2026/09/10/Agent-Evaluation-White-Paper-01.html",
        "category": "美团白皮书官网",
        "added_at": "2026-12-28",
    },
    {
        "id": "bm_mt_00",
        "title": "美团技术团队：Agent 评测漫谈——由浅入深讲解 Agent 评测（原文）",
        "url": "https://tech.meituan.com/2026/08/07/Agent-Evaluation.html",
        "category": "美团白皮书官网",
        "added_at": "2026-12-28",
    },
    {
        "id": "bm_mt_home",
        "title": "美团技术团队官方博客主页（检索最新白皮书实践篇）",
        "url": "https://tech.meituan.com/",
        "category": "美团白皮书官网",
        "added_at": "2026-12-28",
    },
    {
        "id": "bm_lf_docs",
        "title": "Langfuse 官方文档总览（Tracing / Evals / Prompts）",
        "url": "https://langfuse.com/docs",
        "category": "Langfuse 官方文档",
        "added_at": "2026-12-28",
    },
    {
        "id": "bm_lf_exp",
        "title": "Langfuse Experiments via SDK 官方实操文档",
        "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk",
        "category": "Langfuse 官方文档",
        "added_at": "2026-12-28",
    },
    {
        "id": "bm_lf_selfhost",
        "title": "Langfuse v3 Self-Hosting 自托管部署官方文档",
        "url": "https://langfuse.com/self-hosting",
        "category": "Langfuse 官方文档",
        "added_at": "2026-12-28",
    },
    {
        "id": "bm_lf_cloud",
        "title": "Langfuse Cloud 控制台（EU）",
        "url": "https://cloud.langfuse.com",
        "category": "实操工作台",
        "added_at": "2026-12-28",
    },
    {
        "id": "bm_lf_local",
        "title": "本地自托管 Langfuse 控制台（localhost:3000）",
        "url": "http://localhost:3000",
        "category": "实操工作台",
        "added_at": "2026-12-28",
    },
]

# Per-day reading, official links & direct Lab Workbench deep-link mapping
DAY_RESOURCE_MAP = {
    "D1": {
        "reading_ids": ["wp_01", "wp_00", "wp_langfuse"],
        "lab_action": {"tab": "sandbox", "label": "去实操台体验 1 次 Agent 沙箱运行 & Trace", "hint": "零 Key 直接在系统内跑通商家广告助手，看懂 agent → tool 树"},
        "doc_links": [
            {"label": "美团《Agent 评测白皮书 01：评测全览》官网", "url": "https://tech.meituan.com/2026/09/10/Agent-Evaluation-White-Paper-01.html"},
            {"label": "美团《Agent 评测漫谈》官网", "url": "https://tech.meituan.com/2026/08/07/Agent-Evaluation.html"},
            {"label": "Langfuse Self-Hosting v3 文档", "url": "https://langfuse.com/self-hosting"},
        ],
    },
    "D2": {
        "reading_ids": ["wp_langfuse", "wp_00"],
        "lab_action": {"tab": "traces", "label": "去实操台查看 OTel 瀑布流 Trace", "hint": "执行一次调试并点开 agent → generation → tool 耗时瀑布图"},
        "doc_links": [{"label": "Langfuse Tracing 官方文档", "url": "https://langfuse.com/docs"}],
    },
    "D3": {
        "reading_ids": ["wp_02", "wp_01"],
        "lab_action": {"tab": "datasets", "label": "去实操台检查 benchmark-v1 场景分布", "hint": "查看 20 条冷启动用例如何按正常/边界/安全配比拆分"},
        "doc_links": [{"label": "美团技术团队官网", "url": "https://tech.meituan.com/"}],
    },
    "D4": {
        "reading_ids": ["wp_02"],
        "lab_action": {"tab": "datasets", "label": "去实操台新增 1 条广义三元组用例", "hint": "演练 input / expected_output / metadata 统一 Schema 校验"},
        "doc_links": [{"label": "Langfuse Datasets 文档", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}],
    },
    "D5": {
        "reading_ids": ["wp_langfuse"],
        "lab_action": {"tab": "sandbox", "label": "去实操台演练 Prompt 版本与标签切换", "hint": "对比 v1-baseline / v2-prompt-opt / v3-guardrailed 行为差异"},
        "doc_links": [{"label": "Langfuse Prompt Management 文档", "url": "https://langfuse.com/docs"}],
    },
    "D6": {
        "reading_ids": ["wp_langfuse", "wp_02"],
        "lab_action": {"tab": "datasets", "label": "去实操台管理数据集与导入导出 JSON", "hint": "体验 Project 级唯一 ID 与一键冻结版本快照"},
        "doc_links": [{"label": "Langfuse Datasets & Experiments", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}],
    },
    "D7": {
        "reading_ids": ["wp_02", "wp_03"],
        "lab_action": {"tab": "experiments", "label": "去实操台跑首次 benchmark-v1 批量基线", "hint": "选 v1-baseline 跑完 20 条用例，查看规则合规率与错因分布"},
        "doc_links": [{"label": "Langfuse Experiments via SDK", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}],
    },
    "D8": {
        "reading_ids": ["wp_langfuse"],
        "lab_action": {"tab": "experiments", "label": "去实操台同步 v0.1 基线至指标战报", "hint": "跑完实验后一键同步结果到实战指标战报趋势图"},
        "doc_links": [{"label": "Langfuse Experiments via SDK", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}],
    },
    "D9": {
        "reading_ids": ["wp_01", "wp_03"],
        "lab_action": {"tab": "experiments", "label": "去实操台做 v1 vs v2 Experiment Diff", "hint": "对比两次批量实验，定位改善项与 Regressions 退化用例"},
        "doc_links": [{"label": "Langfuse 官方文档", "url": "https://langfuse.com/docs"}],
    },
    "D10": {
        "reading_ids": ["wp_01", "wp_02"],
        "lab_action": {"tab": "experiments", "label": "去实操台复盘阶段一实验并进阶段考", "hint": "核对 v0.1→v0.2 趋势，并去「测试」域完成 S1 阶段通关考"},
        "doc_links": [{"label": "美团《Agent 评测白皮书 01》", "url": "https://tech.meituan.com/2026/09/10/Agent-Evaluation-White-Paper-01.html"}],
    },
    "D11": {"reading_ids": ["wp_03", "wp_02"], "lab_action": {"tab": "sandbox", "label": "去实操台对比三大业务场景", "hint": "切换广告助手 / RAG 知识库 / 客服 SOP 体验不同评测焦点"}, "doc_links": [{"label": "美团技术团队官方博客", "url": "https://tech.meituan.com/"}]},
    "D12": {"reading_ids": ["wp_03", "wp_langfuse"], "lab_action": {"tab": "sandbox", "label": "去实操台演练隔离沙箱状态 Diff", "hint": "观察每次写操作前后的 initial_state vs final_state 变化"}, "doc_links": [{"label": "Langfuse 文档", "url": "https://langfuse.com/docs"}]},
    "D13": {"reading_ids": ["wp_03"], "lab_action": {"tab": "sandbox", "label": "去实操台注入 timeout / http_500 故障", "hint": "实测 v1-baseline 编造成功幻觉 vs v3-guardrailed 诚实降级"}, "doc_links": [{"label": "Langfuse 文档", "url": "https://langfuse.com/docs"}]},
    "D14": {"reading_ids": ["wp_03", "wp_02"], "lab_action": {"tab": "datasets", "label": "去实操台查看 50 条 benchmark-v2 扩量集", "hint": "核对 10正常 + 21边界/故障/越权 + 15长尾 + 4安全红线精准配比"}, "doc_links": [{"label": "Langfuse Datasets 文档", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}]},
    "D15": {"reading_ids": ["wp_00", "wp_03"], "lab_action": {"tab": "experiments", "label": "去实操台切换 Strict / Unordered / Subset 轨迹策略", "hint": "在批量实验配置中切换轨迹模式，观察通过率差异"}, "doc_links": [{"label": "美团《Agent 评测漫谈》", "url": "https://tech.meituan.com/2026/08/07/Agent-Evaluation.html"}]},
    "D16": {"reading_ids": ["wp_03"], "lab_action": {"tab": "experiments", "label": "去实操台跑 k=3 / k=5 pass^k 稳定性实验", "hint": "开启随机抖动跑 k=3，观测 pass@3、pass^3 与 Wilson 95% CI"}, "doc_links": [{"label": "Langfuse Experiments via SDK", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}]},
    "D17": {"reading_ids": ["wp_03"], "lab_action": {"tab": "experiments", "label": "去实操台切换 Judge 偏差开关（宽容/冗长偏爱）", "hint": "对比 calibrated vs length_bias Judge 的打分失真现象"}, "doc_links": [{"label": "Langfuse Evaluation 文档", "url": "https://langfuse.com/docs"}]},
    "D18": {"reading_ids": ["wp_03", "wp_langfuse"], "lab_action": {"tab": "calibration", "label": "去实操台进行分层抽样与人工盲标", "hint": "真正隐藏 Judge 分数，用快捷键 1/0 盲标 12 条样本"}, "doc_links": [{"label": "Langfuse Annotation Queues 文档", "url": "https://langfuse.com/docs"}]},
    "D19": {"reading_ids": ["wp_03"], "lab_action": {"tab": "calibration", "label": "去实操台查看混淆矩阵与 Kappa 校准", "hint": "定位 FP/FN 分歧样本，验证 Agreement ≥ 85% & Kappa ≥ 0.80"}, "doc_links": [{"label": "Langfuse Score Analytics 文档", "url": "https://langfuse.com/docs"}]},
    "D20": {"reading_ids": ["wp_03", "wp_02"], "lab_action": {"tab": "experiments", "label": "去实操台同步 v1.1 校准结果并进 S2 阶段考", "hint": "将真实实验指标同步到战报，再完成 S2 阶段通关考"}, "doc_links": [{"label": "美团技术团队官方博客", "url": "https://tech.meituan.com/"}]},
    "D21": {"reading_ids": ["wp_04", "wp_01"], "lab_action": {"tab": "experiments", "label": "去实操台跑 RAG 知识库三节点归因实验", "hint": "选择 rag-kb-v1 数据集，查看知识缺失/检索漏召/模型推理帕累托分布"}, "doc_links": [{"label": "美团技术团队官网", "url": "https://tech.meituan.com/"}]},
    "D22": {"reading_ids": ["wp_04"], "lab_action": {"tab": "experiments", "label": "去实操台分析 MECE 五类错因 Pareto 图", "hint": "定位首要错因并点击 Trace 复现具体失败节点"}, "doc_links": [{"label": "Langfuse Evaluation 文档", "url": "https://langfuse.com/docs"}]},
    "D23": {"reading_ids": ["wp_04", "wp_langfuse"], "lab_action": {"tab": "sandbox", "label": "去实操台触发间接 Prompt 注入与同步护栏", "hint": "开启 indirect_prompt_injection 故障，看 v3-guardrailed 拦截告警"}, "doc_links": [{"label": "Langfuse Tracing 文档", "url": "https://langfuse.com/docs"}]},
    "D24": {"reading_ids": ["wp_langfuse"], "lab_action": {"tab": "traces", "label": "去实操台检查 5 类 PII 脱敏前后对比", "hint": "输入手机号/sk-密钥与 task-1234567890，验证精准脱敏且零误伤"}, "doc_links": [{"label": "Langfuse Data Masking 文档", "url": "https://langfuse.com/docs"}]},
    "D25": {"reading_ids": ["wp_04", "wp_langfuse"], "lab_action": {"tab": "gates", "label": "去实操台向 production-sim 回放模拟线上流量", "hint": "发现护栏告警 Trace 并一键 Add to Dataset 回流 regression-live"}, "doc_links": [{"label": "Langfuse Datasets 文档", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}]},
    "D26": {"reading_ids": ["wp_04", "wp_langfuse"], "lab_action": {"tab": "gates", "label": "去实操台演练 CI Quality Gate 阻断与放行", "hint": "先用 staging-broken 触发 exit 1 FAIL，再切 v3-guardrailed 验证 exit 0 PASS"}, "doc_links": [{"label": "Langfuse Experiments CI 文档", "url": "https://langfuse.com/docs/evaluation/experiments/experiments-via-sdk"}]},
    "D27": {"reading_ids": ["wp_04"], "lab_action": {"tab": "experiments", "label": "去实操台用 cs-sop-v1 验证 SOP 变更回归", "hint": "模拟业务规则更新后的双集回归验证"}, "doc_links": [{"label": "Langfuse 文档", "url": "https://langfuse.com/docs"}]},
    "D28": {"reading_ids": ["wp_langfuse", "wp_04"], "lab_action": {"tab": "traces", "label": "去实操台核查 Token 成本、P95 延迟与 Langfuse JSON 导出", "hint": "检查成本监控字段并体验一键导出 Langfuse 兼容格式"}, "doc_links": [{"label": "Langfuse Self-Hosting 文档", "url": "https://langfuse.com/self-hosting"}]},
    "D29": {"reading_ids": ["wp_04", "wp_01"], "lab_action": {"tab": "gates", "label": "去实操台完成 v2.0 生产门禁并同步战报", "hint": "跑全量回归 + 线上回流门禁，导出单文件分享战报 HTML"}, "doc_links": [{"label": "美团《Agent 评测白皮书 01》", "url": "https://tech.meituan.com/2026/09/10/Agent-Evaluation-White-Paper-01.html"}]},
    "D30": {"reading_ids": ["wp_01", "wp_04", "wp_langfuse"], "lab_action": {"tab": "gates", "label": "去「进度与分享」导出你的战报与干净源码包", "hint": "完成综合摸底考试 + 12 题架构师答辩 + 一键打包分享给同事"}, "doc_links": [{"label": "美团技术团队官网", "url": "https://tech.meituan.com/"}, {"label": "Langfuse 官方文档", "url": "https://langfuse.com/docs"}]},
}
