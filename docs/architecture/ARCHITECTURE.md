# SiliconForge AI — Enterprise Agentic Engineering Intelligence Platform

*Intelligent Automation Across Hardware, Software and Infrastructure*

This document describes the verified reference architecture of **SiliconForge AI** (an independent open-source engineering platform built with test-driven and evaluation-driven development and evidence-based engineering verification).

---

## 1. End-to-End Platform Architecture

```mermaid
flowchart TD
    subgraph Clients["Clients & Operators"]
        UI["Engineering Console / CLI"]
        CI["CI/CD & Automation Triggers"]
        OPS["SRE / Approval Operators"]
    end

    subgraph API["FastAPI Control Plane (backend/app/main.py & api/v1.py)"]
        GW["FastAPI App + CORS + TrustedHost"]
        ROUTES["/api/v1/* Typed REST Endpoints"]
        PROBES["/health & /ready Probes"]
        PROM["/metrics (Prometheus Exposition)"]
    end

    subgraph ORCH["Framework-Independent Orchestration Layer"]
        FACTORY["create_orchestrator() & Capability Matrix"]
        LG["LangGraphOrchestrator (Native StateGraph)"]
        CREW["CrewAIOrchestrator (Sequential & Hierarchical)"]
        CKPT["Checkpointer (Memory / AsyncBridgeSqliteSaver / PostgresSaver)"]
    end

    subgraph AGENTS["12-Agent Registry (backend/app/agents/registry.py)"]
        SUP["1. Supervisor"]
        HW["2. Hardware Eng"]
        EDA["3. Semiconductor EDA"]
        SW["4. Software Eng"]
        CICD["5. CI/CD Diagnostic"]
        K8S["6. Kubernetes Infra"]
        RAG_A["7. Knowledge & RAG"]
        INC["8. Incident Response"]
        COMP["9. Compliance"]
        CHG["10. Change Mgmt"]
        EVAL["11. AI Evaluation"]
        MROUTE["12. Model Routing"]
    end

    subgraph DOMAINS["Core Engines & Gateways"]
        HW_ENG["HardwareAutomationEngine (Inventory, Telemetry, Compat, Blast Radius)"]
        RAG_PIPE["HybridRAGPipeline (Dense + BM25 + RRF + Rerank)"]
        LLM_GW["Unified ModelGateway (Routing, Fallback, Compaction, Token Ledger)"]
    end

    subgraph PROVIDERS["LLM Providers & Local Inference"]
        OFFLINE["OfflineDeterministicProvider (CI / Local)"]
        CLOUD["OpenAI / Anthropic Claude / Google Gemini"]
        LOCAL_LLM["Local Ollama / Self-Hosted vLLM"]
    end

    subgraph DATA["Persistence, Vector Stores & Observability"]
        PG["PostgreSQL + pgvector"]
        SQLITE["SQLite Durable Checkpoints"]
        VEC["Weaviate (gRPC) / Milvus / Pinecone / InMemory"]
        REDIS["Redis + Celery Worker"]
        OBS["Prometheus + Grafana Dashboards"]
    end

    UI --> GW
    CI --> GW
    OPS --> GW
    GW --> ROUTES
    GW --> PROBES
    GW --> PROM
    PROM --> OBS

    ROUTES --> FACTORY
    FACTORY --> LG
    FACTORY --> CREW
    LG --> CKPT
    CKPT --> SQLITE
    CKPT --> PG

    LG --> AGENTS
    CREW --> AGENTS

    HW --> HW_ENG
    RAG_A --> RAG_PIPE
    SUP --> LLM_GW
    MROUTE --> LLM_GW
    AGENTS --> LLM_GW

    RAG_PIPE --> VEC
    LLM_GW --> OFFLINE
    LLM_GW --> CLOUD
    LLM_GW --> LOCAL_LLM
    ROUTES --> REDIS
```

---

## 2. Native LangGraph Execution, Interrupt & Durable Resume Flow

```mermaid
sequenceDiagram
    autonumber
    participant Op as Operator / API Client
    participant API as FastAPI (/api/v1/workflows)
    participant LG as LangGraphOrchestrator (StateGraph)
    participant DB as SQLite / Postgres Checkpointer
    participant Agents as Specialist Agents (Parallel Pool)

    Op->>API: POST /workflows/execute (require_approval=true)
    API->>LG: execute(workflow, context)
    LG->>LG: Node: decompose (Supervisor + context compaction)
    LG->>DB: Persist checkpoint (thread_id = tenant:exec_id)
    LG->>LG: Node: human_approval -> interrupt(payload)
    LG-->>API: status="interrupted", execution_id, interrupt payload
    API-->>Op: 200 OK (awaiting human approval)

    Note over LG,DB: Process restart safe when using SQLite or Postgres checkpointer

    Op->>API: POST /workflows/{id}/resume (approved=true, approver)
    API->>LG: resume(execution_id, approval)
    LG->>DB: aget_state(thread_id) -> restore graph state
    LG->>LG: ainvoke(Command(resume=approval))
    LG->>Agents: Node: dispatch_agents (asyncio.gather parallel fan-out)
    Agents-->>LG: Structured results (with retry, timeout & idempotency)
    LG->>LG: Node: aggregate (fail workflow if any required agent failed)
    LG->>DB: Persist final checkpoint
    LG-->>API: status="completed" | "failed", results, trace_events
    API-->>Op: 200 OK (final workflow payload)
```

---

## 3. Semiconductor Hardware Automation & Blast-Radius Architecture

```mermaid
flowchart LR
    subgraph INV["6-Class Hardware Inventory"]
        SRV["Servers (DGX/HGX, BIOS, BMC, OS)"]
        GPU["GPUs (H100 SXM5, VBIOS, Driver, CUDA)"]
        CPU["CPUs (Xeon/EPYC, Microcode, TDP)"]
        NET["NICs & Switches (ConnectX-7, Quantum-2 IB)"]
        STO["Storage (NVMe, Wear Level, SMART)"]
    end

    subgraph ENGINE["HardwareAutomationEngine"]
        TEL["Telemetry Evaluator (Temp, Power, Fan RPM, GPU Util, ECC)"]
        FW["Firmware Compatibility Matrix"]
        DRV["Driver & OS/CUDA Compatibility Matrix"]
        DEP["Dependency Graph & Blast-Radius BFS"]
    end

    subgraph IMPACT["Downstream Software Stack"]
        L1["Firmware Layer (BIOS / VBIOS / NIC FW)"]
        L2["Driver Layer (NVIDIA R550+ / MLNX OFED)"]
        L3["Runtime Layer (CUDA 12.4 / NCCL)"]
        L4["Production Workloads (EDA STA Solver / vLLM Serving)"]
    end

    INV --> TEL
    INV --> FW
    INV --> DRV
    INV --> DEP

    DEP --> L1
    L1 --> L2
    L2 --> L3
    L3 --> L4
```
