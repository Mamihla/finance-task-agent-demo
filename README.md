# Finance Research Agent

[中文](README.md) | [English](README.en.md)

![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/Web-React-61DAFB?logo=react&logoColor=0A192F)
![RAG](https://img.shields.io/badge/Capability-RAG-0F766E)

一个面向上市公司公告、年报、结构化财务指标和多智能体专业研报的金融研究 Agent。

项目结合了原生工具调用 Agent、金融 RAG 检索、在线公告搜索、A 股行情与财务数据接入，以及 FastAPI + React Web 界面。

## 项目亮点

- 原生工具调用 Agent：支持流式推理、工具轨迹、引用来源和结构化答案卡片。
- 金融 RAG：面向公司年报、公告和本地知识库进行检索增强问答。
- 在线公告与定期报告搜索：支持从公开披露信息中定位关键材料。
- A 股数据增强研究：支持市场状态分析与专业研报生成。
- 多智能体专业研报链路：包含多位分析师、主稿综合、冲突裁决和 Markdown 研报导出。
- React 产品界面：支持聊天、引用、事件卡片、市场状态摘要和专业研报阅读布局。

## 演示材料

- [多智能体专业研报演示视频](https://github.com/Mamihla/finance-task-agent-demo/releases/download/demo-videos/finance-task-agent-multi-agent-research-demo.mp4)

  [![多智能体专业研报界面快照](docs/demo/assets/professional-research-video-snapshot.png)](https://github.com/Mamihla/finance-task-agent-demo/releases/download/demo-videos/finance-task-agent-multi-agent-research-demo.mp4)

- [专业研报功能说明](docs/demo/professional_research_demo.md)
- [基础功能说明](docs/demo/basic_features_demo.md)
- [本地运行手册](docs/demo/runbook.md)

## 架构

```mermaid
flowchart LR
    A["公司年报与公告"] --> B["本地金融知识库"]
    C["在线官方披露搜索"] --> F["Agent 运行时"]
    D["A 股数据源"] --> F
    B --> F
    F --> G["工具层"]
    G --> F
    F --> H["FastAPI"]
    H --> I["React Web UI"]
```

## 核心能力

- 公司公告与年报问答
- 财务指标查询与趋势分析
- 市场状态研究
- 多智能体专业研报生成
- 事件与关联交易查询
- 金融术语解释
- 表格指标抽取
- 计算工具
- 带引用和执行轨迹的流式 Web 对话

## 工具矩阵

- `finance_kb_search`
- `metric_lookup`
- `metric_trend_lookup`
- `market_state_research`
- `a_share_mcp_research`
- `event_lookup`
- `glossary_lookup`
- `table_metric_lookup`
- `calc`

## 仓库结构

```text
.
├─ agent.py                 # Agent 主循环与原生工具调用编排
├─ agent_pre_router.py      # 查询路由与任务分类
├─ agent_online_policy.py   # 在线检索策略
├─ webapp.py                # FastAPI 入口
├─ chat_presenter.py        # 答案卡片与 UI payload 规范化
├─ finance/                 # 金融数据、RAG、市场状态、A 股工作流
├─ rag/                     # RAG 索引与检索基础模块
├─ tools/                   # 工具调度器与工具实现
├─ tests/                   # Python 测试
├─ web/                     # React 前端
├─ dataset/                 # 小型评测样例
└─ docs/demo/               # 公开演示材料
```

## 数据边界

本仓库只包含代码、测试、文档和小型样例数据，不包含私有运行数据或生成产物。

以下内容应保留在本地，不应提交到仓库：

- `.env`
- `data/`
- `results/`
- `deploy/`
- `tmp/`
- `PDF/`
- `venv/`
- `web/node_modules/`
- `web/dist/`
- 生成的检索快照

如需完整运行 RAG 相关能力，请在本地自行准备数据并放入 `data/`。

## 快速开始

### 1. 安装 Python 依赖

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. 配置环境变量

复制 `.env.example` 为 `.env`，并填写所需密钥。

```env
KIMI_API_KEY=your_kimi_api_key
# or
# MOONSHOT_API_KEY=your_moonshot_api_key

DEEPSEEK_API_KEY=your_deepseek_api_key
```

不要提交 `.env` 或任何 API key。

### 3. 构建前端

```powershell
cd .\web
npm install
npm run build
```

### 4. 启动 Web 应用

```powershell
cd ..
.\venv\Scripts\python.exe .\webapp.py
```

默认访问地址：

```text
http://127.0.0.1:8000
```

前端开发模式：

```powershell
cd .\web
npm run dev
```

## 测试

Python：

```powershell
.\venv\Scripts\python.exe -m pytest
```

前端：

```powershell
cd .\web
npm test
npm run build
```
