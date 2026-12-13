# SiliconForge AI

**Enterprise Agentic Engineering Intelligence Platform**  
*Intelligent Automation Across Hardware, Software and Infrastructure*

- **Repository:** `siliconforge-ai`
- **Classification:** Independent Open-Source Engineering Platform
- **Quality Standard:** Evidence-based engineering verification
- **Development Methodology:** Test-driven and evaluation-driven development

SiliconForge AI combines native stateful orchestration (LangGraph and CrewAI), a 12-agent engineering registry, a unified multi-provider LLM gateway, hybrid RAG over pluggable vector databases, deterministic semiconductor hardware automation, RBAC/JWT security with append-only audit logging, and a React/TypeScript operator console.

---

## Architecture

![SiliconForge AI 7-Plane Enterprise Architecture](docs/architecture/platform-architecture.svg)

- **Scalable SVG:** [docs/architecture/platform-architecture.svg](docs/architecture/platform-architecture.svg)
- **High-Resolution PNG:** [docs/architecture/platform-architecture.png](docs/architecture/platform-architecture.png)
- **Editable Excalidraw Source:** [docs/architecture/platform-architecture.excalidraw](docs/architecture/platform-architecture.excalidraw)
- **Mermaid Source:** [docs/architecture/platform-architecture.mmd](docs/architecture/platform-architecture.mmd)
- **Detailed Architecture Notes:** [docs/architecture/ARCHITECTURE.md](docs/architecture/ARCHITECTURE.md)

---

## Core Capabilities

| Layer | Implementation | Key Modules |
|-------|---------------|-------------|
| **API & Observability** | FastAPI v1 REST API, OpenAPI schema, Prometheus `/metrics`, liveness/readiness probes | `backend/app/main.py`, `backend/app/api/v1.py` |
| **Security & Governance** | API-key & HS256 JWT auth, role-based access control (RBAC), sliding-window rate limiting, SQLite append-only audit trail | `backend/app/security/` |
| **LangGraph Orchestration** | Native `StateGraph`, parallel specialist fan-out, conditional edges, `interrupt()` / `Command(resume=...)` human approval gates, durable SQLite/PostgreSQL checkpointing | `backend/app/orchestration/langgraph_adapter/` |
| **CrewAI Orchestration** | Sequential and hierarchical crew processes sharing domain tool contracts and explicit capability discovery | `backend/app/orchestration/crewai_adapter/` |
| **Unified LLM Gateway** | Async adapters for OpenAI, Anthropic Claude, Google Gemini, Ollama, vLLM + offline deterministic testing adapter, fallback chains, prompt versioning, token accounting | `backend/app/llm/` |
| **12 Engineering Agents** | Typed capability specs, tool contracts, authorization enforcement, trace IDs, timeout controls, documented limitations | `backend/app/agents/` |
| **Semiconductor Hardware Engine** | 6-class inventory (servers, GPUs, CPUs, NICs/switches, storage), thermal/power/fan/GPU/ECC anomaly detection, firmware & driver compatibility matrices, hardware-to-software blast-radius BFS | `backend/app/domain/hardware/` |
| **Hybrid RAG & Vector Stores** | Chunking, hashing embeddings, BM25 + vector RRF fusion, reranking, grounded citations, Weaviate/Milvus/Pinecone/InMemory adapters | `backend/app/rag/`, `backend/app/vectorstores/` |
| **Engineering Console** | React 18 + TypeScript + Vite + Tailwind UI for overview, workflow execution/approval, agents, hardware telemetry, RAG, and audit logs | `frontend/src/` |

---

## Quick Start

### Local Backend + Offline Test Suite

```bash
pip install -r requirements.txt
pytest backend/tests/ -m "not live_llm" -v
python -m uvicorn backend.app.main:app --reload --port 8000
```

### Frontend Console

```bash
cd frontend
npm ci
npm run dev
```

### Full Containerized Stack

```bash
cp .env.example .env
docker compose up -d --build
```

### Comparative Orchestration Benchmark

```bash
python -m backend.app.orchestration.benchmarks
```

---

## Verification & Limitations

See [docs/VERIFICATION_REPORT.md](docs/VERIFICATION_REPORT.md) and [docs/audit/INITIAL_GAP_ANALYSIS.md](docs/audit/INITIAL_GAP_ANALYSIS.md) for objective, reproducible verification status differentiating local offline validation, simulated integrations, and live hosted/containerized environments.

## License

Apache 2.0 — see [LICENSE](LICENSE).
