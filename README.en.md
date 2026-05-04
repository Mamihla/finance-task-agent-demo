# Finance Research Agent

[English](README.en.md) | [中文](README.md)

![Python](https://img.shields.io/badge/Python-3.10-3776AB?logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/API-FastAPI-009688?logo=fastapi&logoColor=white)
![React](https://img.shields.io/badge/Web-React-61DAFB?logo=react&logoColor=0A192F)
![RAG](https://img.shields.io/badge/Capability-RAG-0F766E)

A finance research assistant for listed-company announcements, annual reports, structured financial metrics, and multi-agent professional research reports.

The project combines a native tool-calling agent, financial RAG retrieval, online announcement search, A-share market data integration, and a FastAPI + React web interface.

## Highlights

- Native tool-calling agent with streamed reasoning, tool traces, citations, and structured answer blocks.
- Financial RAG over company reports and announcements.
- Online official announcement and periodic report search.
- A-share data enhanced research workflows for market state and professional research reports.
- Multi-agent professional research pipeline with analyst roles, chief-editor synthesis, conflict adjudication, and Markdown report export.
- React interface for chat, references, event cards, market state summaries, and professional report layouts.

## Demo Materials

- [Multi-agent professional research video](https://github.com/Mamihla/finance-task-agent-demo/releases/download/demo-videos/finance-task-agent-multi-agent-research-demo.mp4)

  [![Multi-agent professional research UI snapshot](docs/demo/assets/professional-research-video-snapshot.png)](https://github.com/Mamihla/finance-task-agent-demo/releases/download/demo-videos/finance-task-agent-multi-agent-research-demo.mp4)

- [Professional research demo](docs/demo/professional_research_demo.md)
- [Basic feature demo](docs/demo/basic_features_demo.md)
- [Local runbook](docs/demo/runbook.md)

## Architecture

```mermaid
flowchart LR
    A["Company reports and announcements"] --> B["Local financial knowledge base"]
    C["Online official disclosure search"] --> F["Agent runtime"]
    D["A-share data providers"] --> F
    B --> F
    F --> G["Tool layer"]
    G --> F
    F --> H["FastAPI"]
    H --> I["React web UI"]
```

## Core Capabilities

- Company announcement and annual-report Q&A
- Financial metric lookup and trend lookup
- Market state research
- Professional multi-agent research report generation
- Event and related-party transaction lookup
- Glossary lookup
- Table metric extraction
- Calculation tool
- Streaming web chat with references and execution traces

## Tool Matrix

- `finance_kb_search`
- `metric_lookup`
- `metric_trend_lookup`
- `market_state_research`
- `a_share_mcp_research`
- `event_lookup`
- `glossary_lookup`
- `table_metric_lookup`
- `calc`

## Repository Layout

```text
.
├─ agent.py                 # Agent loop and native tool-call orchestration
├─ agent_pre_router.py      # Query routing and task classification
├─ agent_online_policy.py   # Online retrieval policy
├─ webapp.py                # FastAPI entrypoint
├─ chat_presenter.py        # Answer block and UI payload normalization
├─ finance/                 # Financial data, RAG, market state, A-share workflows
├─ rag/                     # RAG indexing and retrieval primitives
├─ tools/                   # Tool dispatcher and tool implementations
├─ tests/                   # Python tests
├─ web/                     # React frontend
├─ dataset/                 # Small evaluation fixtures
└─ docs/demo/               # Public demo material
```

## Data Boundary

The repository contains code, tests, documentation, and small fixtures. It does not include private runtime data or generated artifacts.

Excluded local assets include:

- `.env`
- `data/`
- `results/`
- `deploy/`
- `tmp/`
- `PDF/`
- `venv/`
- `web/node_modules/`
- `web/dist/`
- generated retrieval snapshots

Prepare your own local data under `data/` if you want to run all RAG-backed capabilities end to end.

## Quick Start

### 1. Install Python Dependencies

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and fill in the required keys.

```env
KIMI_API_KEY=your_kimi_api_key
# or
# MOONSHOT_API_KEY=your_moonshot_api_key

DEEPSEEK_API_KEY=your_deepseek_api_key
```

Do not commit `.env` or any API key.

### 3. Build the Frontend

```powershell
cd .\web
npm install
npm run build
```

### 4. Start the Web App

```powershell
cd ..
.\venv\Scripts\python.exe .\webapp.py
```

Default URL:

```text
http://127.0.0.1:8000
```

For frontend development:

```powershell
cd .\web
npm run dev
```

## Tests

Python:

```powershell
.\venv\Scripts\python.exe -m pytest
```

Frontend:

```powershell
cd .\web
npm test
npm run build
```
