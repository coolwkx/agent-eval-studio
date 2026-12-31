# Agent 评测实战工坊（Agent Eval Studio）· 美团白皮书 × Langfuse 一体化平台

[![CI](https://github.com/coolwkx/agent-eval-studio/actions/workflows/ci.yml/badge.svg)](https://github.com/coolwkx/agent-eval-studio/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B%20stdlib%20only-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)

一套**零第三方依赖、完全离线可跑通、开箱即可分享**的 Agent 评测「**学 → 测 → 练 → 分享**」一体化本地平台。
融合美团技术团队《Agent 评测白皮书》全系列方法论与 Langfuse OpenTelemetry 工程范式，内置 SQLite 实验台、「左聊右画」多轮对话沙箱与 5 站因果评测闭环——**无需购买 API Key、无需安装 16GB Docker**，双击即可完整体验从白皮书精读、自动判分测验、多轮交互式调试、5 站因果归因、离线 `pass^k` 批量实验 Diff、盲标 Kappa 校准到 CI 质量门禁的全链路实战。

---

## 界面预览（零密钥离线实测）

> 以下全部截图均采集自内置「演示沙箱」零密钥离线运行环境，不包含任何个人学习记录或真实凭据。

### 1.「左聊右画」多轮实战工作台（商家广告预算助手 · 故障与间接注入联动）
![多轮实战工作台与实时业务画面](docs/screenshots/01-workbench-chat.png)

### 2. 核心评测闭环：因果透视 · 同句对比 · 批量统计 · 隐私脱敏
| 5 站因果评测透视（闪购 RAG 节点定位与双层归因） | 同句跨版本前后对比（节点灯由红/橙修复变绿） |
| :---: | :---: |
| ![5 站因果评测透视](docs/screenshots/02-causal-xray.png) | ![同句跨版本前后对比](docs/screenshots/03-before-after-diff.png) |

| 离线批量评测与版本横评（统计显著性 & 零退化放行） | 调用记录时间轴与 5 类 PII 自动脱敏（不误伤正常单号） |
| :---: | :---: |
| ![离线批量评测与版本横评](docs/screenshots/04-batch-eval-diff.png) | ![调用记录与 PII 自动脱敏对比](docs/screenshots/05-pii-masking-trace.png) |

---

## 核心特性（四大极简域）

| 核心域 | 解决什么问题 | 核心内置能力 |
| :--- | :--- | :--- |
| **1. 学习** | 告别外链白屏与被动刷文档 | 3 步单屏学习流 + 6 篇白皮书结构化精读（含流程架构图/误区对照/全屏沉浸阅读+边读边记笔记）+ **交互式 `pass@k`/`pass^k` 与 Wilson 95% CI 计算器** + **Judge 混淆矩阵演练器** + 13 篇企业级速查手册 |
| **2. 测试** | 告别自说自话的文本框 | **66 道原创结构化题库**（单选/多选/判断/量化计算/Trace 诊断/安全 JSON&正则校验，零 `eval`/`exec`）+ 每日微测 + 阶段通关考试（能力画像）+ 自动错题本 + 12 题架构师答辩要点自检 |
| **3. 实操台** | 零 Key 零 Docker 跑通企业级评测闭环 | **「左聊右画」固定视口多轮实战工作台**（SSE 实时流式执行、可展开三态步骤胶囊、3 大逼真业务画面联动：商家广告后台+7 日 ROI 曲线 / 闪购 RAG 4 文档架 / 外卖售后订单卡与转人工印章）+ **右侧 5 站因果评测透视**（结论与 100% 复现快照 → 分节点链路定位 → MECE 5 类双层归因与派单建议 → 对症处方 → 同句前后对比节点灯由红转绿 & 回归沉淀）+ 5 类 PII 脱敏对比 + 数据集 CRUD 与冻结 + 批量流式实验（`pass@k`/`pass^k`/Wilson CI/Diff 退化高亮）+ **真盲标队列与 Kappa 校准** + **上线把关演练与模拟线上巡检回流** + 可选 BYO-Key 真实大模型 `stream: true` 实时透传 |
| **4. 进度与分享** | 彻底解耦个人数据，一键分享给他人 | 多学习空间（正式进度 vs 演示沙箱）+ 自动剔除 API Key 与隐私的备份导入导出 + **一键生成零外链单文件战报 HTML** + **一键打包干净可分享源码 `.zip`** + 实时同步 `daily_checkin.md`（本地忽略不入库） |

---

## 1 分钟零依赖启动

- **环境要求**：Windows / macOS / Linux + **Python 3.10+**（推荐 Python 3.13，**无需 `pip install` 或 `npm install`**）。
- **Windows 一键启动**：双击根目录 [`启动学习系统.bat`](./启动学习系统.bat)，自动拉起本地服务并在浏览器打开 `http://127.0.0.1:8765`。
- **命令行启动**：
  ```bash
  python learning_system/server.py --host 127.0.0.1 --port 8765 --open-browser
  ```

### 高级启动选项（数据目录隔离 & 局域网安全共享）
- **指定独立数据目录**（同一套代码跑多套数据或干净演示）：
  ```bash
  python learning_system/server.py --data-dir "./my_agent_eval_data"
  ```
  或设置环境变量 `AGENT_EVAL_DATA_DIR`。
- **局域网临时共享给团队评审**（默认严守 `127.0.0.1` 仅本机可访问；显式开放局域网时必须携带访问口令 `--token`）：
  ```bash
  python learning_system/server.py --host 0.0.0.0 --port 8765 --token "my-team-secret-2026"
  ```
  访问时打开 `http://<你的局域网IP>:8765/?token=my-team-secret-2026` 即可通过 `HttpOnly Cookie` 完成鉴权并自动清除 URL 口令参数。

---

## 目录结构

```text
Agent eval/
├── README.md                          # 项目说明与分享指南
├── LICENSE                            # MIT 开源许可
├── .gitignore                         # 严格忽略个人 data/、uploads/、.env、*.zip
├── 启动学习系统.bat                    # Windows CRLF 一键启动器（毫秒健康探针）
├── docs/
│   └── screenshots/                   # 离线演示沙箱高清界面截图（供 README 预览）
├── scripts/
│   └── export_share_package.py        # 导出干净可分享源码 .zip（自动剔除个人数据）
├── tests/
│   └── test_studio_v4.py              # 标准库 unittest 全套自动化验收测试
└── learning_system/
    ├── curriculum.py                  # 30 天课程 + 12 题答辩 + 13 篇企业级速查
    ├── library_data.py                # 6 篇白皮书结构化精读 + 官方书签 + 逐日映射
    ├── quiz_bank.py                   # 66 道结构化题库与安全校验判分引擎
    ├── lab_db.py                      # SQLite (lab.db) 11 张表与离线种子数据
    ├── lab_engine.py                  # 沙箱仿真、Trace 瀑布、脱敏、评测统计、门禁、BYO-Key
    ├── share_report.py                # 独立分享战报 HTML 生成器与脱敏空间备份
    ├── server.py                      # 零依赖本地 HTTP 服务与安全边界
    ├── static/                        # 零构建模块化前端（index.html/styles.css/4 JS）
    ├── data/                          # [本地忽略] state.json、lab.db 与多空间数据
    └── uploads/                       # [本地忽略] 个人上传作业附件与 PDF 资料
```

---

## 可选：接入真实 LLM（BYO-Key）与 Langfuse 导出
- 实操台默认运行在**零 Key 离线仿真模式**，100% 可复现且免费；
- 如需接入真实大模型（OpenAI / DeepSeek / 通义千问 / 兼容接口），可在「实操台 → 单次调试」中填写 `base_url`、`api_key`、`model` 切换到真实模式（后端使用 Python 标准库 `urllib.request` 调用；**API Key 仅保存在本机浏览器内存/本地配置，绝不写入分享导出包与备份 JSON**）。

---

## 如何 3 步把这套系统干净分享给别人
1. 进入系统 **「进度与分享 → 分享与导出」**，点击 **「📦 导出干净可分享源码包 (.zip)」**（或终端运行 `python scripts/export_share_package.py`）；
2. 系统自动剔除你的 `state.json`、`lab.db`、`uploads/`、`daily_checkin.md` 与所有密钥，只打包纯净源码与种子数据；
3. 对方解压后双击 `启动学习系统.bat`，10 秒即可拥有一套全新独立的完整学习与评测实操平台！

---

## 运行自动化测试（20 项全量覆盖）

```bash
python -m unittest discover -s tests -v
```
