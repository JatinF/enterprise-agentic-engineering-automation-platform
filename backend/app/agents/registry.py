"""Central registry for all 12 SiliconForge AI engineering agents."""

from __future__ import annotations

from typing import Dict, List, Optional

from ..llm.gateway import ModelGateway, get_default_gateway
from .base import AgentCapabilitySpec, ManagedAgentAdapter, ToolContract
from .change_management.agent import ChangeManagementAgent
from .cicd.agent import CICDAgent
from .compliance.agent import ComplianceAgent
from .evaluation.agent import EvaluationAgent
from .hardware.agent import HardwareEngineeringAgent
from .incident.agent import IncidentResponseAgent
from .infrastructure.agent import InfrastructureAgent
from .knowledge.agent import KnowledgeAgent
from .model_routing.agent import ModelRoutingAgent
from .semiconductor.agent import SemiconductorEDAAgent
from .software.agent import SoftwareEngineeringAgent
from .supervisor.agent import SupervisorDomainAgent


class AgentRegistry:
    """Typed registry for discovering, inspecting, and invoking all 12 engineering agents."""

    def __init__(self, gateway: Optional[ModelGateway] = None) -> None:
        self.gateway = gateway or get_default_gateway()
        self._agents: Dict[str, ManagedAgentAdapter] = {}
        self._register_all()

    def _register_all(self) -> None:
        entries = [
            (
                SupervisorDomainAgent(gateway=self.gateway),
                AgentCapabilitySpec(
                    agent_name="supervisor-agent",
                    display_name="Supervisor Agent",
                    domain="orchestration",
                    description="Decomposes multi-domain engineering tasks and routes them to specialized agents.",
                    supported_operations=["decompose"],
                    tools=[ToolContract(name="decompose_task", description="Decompose task into specialist assignments", required_inputs=["task"])],
                    required_roles=["engineer", "operator", "admin"],
                    supports_llm_reasoning=True,
                    limitations=["Offline mode uses deterministic routing unless live LLM mode is enabled."],
                ),
            ),
            (
                HardwareEngineeringAgent(),
                AgentCapabilitySpec(
                    agent_name="hardware-engineering-agent",
                    display_name="Hardware Engineering Agent",
                    domain="hardware",
                    description="Manages server/GPU/CPU/NIC/switch/storage inventory, telemetry anomalies, firmware/driver compatibility, and dependency mapping.",
                    supported_operations=[
                        "inventory", "diagnostics", "telemetry", "health_check",
                        "fleet_summary", "query_inventory", "record_telemetry",
                        "check_firmware", "check_drivers", "dependency_blast_radius",
                    ],
                    tools=[
                        ToolContract(name="query_inventory", description="Query hardware inventory across all 6 classes"),
                        ToolContract(name="record_telemetry", description="Ingest and evaluate physical telemetry sample", required_inputs=["sample"]),
                        ToolContract(name="check_firmware", description="Validate firmware compatibility matrix"),
                        ToolContract(name="check_drivers", description="Validate driver compatibility matrix"),
                        ToolContract(name="dependency_blast_radius", description="Map hardware/software dependency blast radius", required_inputs=["root_id"]),
                    ],
                    required_roles=["engineer", "hardware_engineer", "operator"],
                    requires_human_approval_for=["firmware_upgrade", "node_cordon"],
                    supports_llm_reasoning=True,
                    limitations=["Operates strictly on registered inventory and ingested/synthetic telemetry; never polls live BMC/IPMI without external collectors."],
                ),
            ),
            (
                SemiconductorEDAAgent(),
                AgentCapabilitySpec(
                    agent_name="semiconductor-eda-agent",
                    display_name="Semiconductor EDA Agent",
                    domain="semiconductor",
                    description="Analyzes synthesis logs, static timing violations (setup/hold), RTL docs, and verification reports.",
                    supported_operations=["analyze_synthesis", "timing_analysis", "rtl_docs", "verification"],
                    tools=[
                        ToolContract(name="analyze_synthesis", description="Parse synthesis logs for timing/area/power issues", required_inputs=["log_content"]),
                        ToolContract(name="timing_analysis", description="Classify setup/hold violations and suggest closure fixes"),
                    ],
                    required_roles=["engineer", "silicon_engineer"],
                    supports_llm_reasoning=True,
                    limitations=["Parses text logs and structured STA reports; does not invoke proprietary EDA binaries (PrimeTime/Innovus)."],
                ),
            ),
            (
                SoftwareEngineeringAgent(),
                AgentCapabilitySpec(
                    agent_name="software-engineering-agent",
                    display_name="Software Engineering Agent",
                    domain="software",
                    description="Performs repository AST analysis, dependency inspection, and code quality/security checks.",
                    supported_operations=["analyze_repository", "code_review", "dependency_analysis"],
                    tools=[
                        ToolContract(name="analyze_repository", description="Scan repository files and AST complexity", required_inputs=["repository_path"]),
                        ToolContract(name="code_review", description="Static AST and pattern review of source code"),
                    ],
                    required_roles=["engineer", "developer"],
                    supports_llm_reasoning=True,
                    limitations=["Read-only static analysis; does not push commits or execute untrusted code."],
                ),
            ),
            (
                CICDAgent(),
                AgentCapabilitySpec(
                    agent_name="cicd-agent",
                    display_name="CI/CD Diagnostic Agent",
                    domain="cicd",
                    description="Diagnoses CI/CD pipeline stage failures, test regressions, timeouts, and build errors.",
                    supported_operations=["diagnose_pipeline", "analyze_tests", "recommend_fixes"],
                    tools=[
                        ToolContract(name="diagnose_pipeline", description="Diagnose failed CI/CD pipeline by ID or payload", required_inputs=["pipeline_id"]),
                    ],
                    required_roles=["engineer", "developer", "sre"],
                    supports_llm_reasoning=True,
                    limitations=["Analyzes supplied pipeline/test payloads; requires external webhook integration for live CI polling."],
                ),
            ),
            (
                InfrastructureAgent(),
                AgentCapabilitySpec(
                    agent_name="infrastructure-agent",
                    display_name="Kubernetes Infrastructure Agent",
                    domain="kubernetes",
                    description="Performs Kubernetes cluster diagnostics, pod/node health analysis, and capacity recommendations.",
                    supported_operations=["cluster_health", "pod_diagnostics", "capacity_planning", "node_status"],
                    tools=[
                        ToolContract(name="cluster_health", description="Evaluate cluster and node health metrics"),
                        ToolContract(name="capacity_planning", description="Generate CPU/memory right-sizing recommendations"),
                    ],
                    required_roles=["engineer", "sre", "platform_admin"],
                    requires_human_approval_for=["node_drain", "scale_deployment"],
                    supports_llm_reasoning=True,
                    limitations=["Safe read-only analysis by default; cluster mutations require explicit approval and kubeconfig."],
                ),
            ),
            (
                KnowledgeAgent(),
                AgentCapabilitySpec(
                    agent_name="knowledge-agent",
                    display_name="Knowledge and RAG Agent",
                    domain="knowledge",
                    description="Hybrid dense+BM25+RRF RAG over engineering runbooks with grounded, cited answers and refusal on insufficient context.",
                    supported_operations=["ingest", "retrieve", "answer"],
                    tools=[
                        ToolContract(name="ingest", description="Chunk, embed, and index engineering document", required_inputs=["text", "source"], side_effects=True),
                        ToolContract(name="answer", description="Retrieve and synthesize cited answer", required_inputs=["query"]),
                    ],
                    required_roles=["engineer", "viewer", "operator"],
                    supports_llm_reasoning=True,
                    limitations=["Default local store uses deterministic hashing embeddings; external vector DBs require running Weaviate/Milvus/Pinecone."],
                ),
            ),
            (
                IncidentResponseAgent(),
                AgentCapabilitySpec(
                    agent_name="incident-agent",
                    display_name="Incident Response Agent",
                    domain="incident",
                    description="Classifies incidents, correlates precursor telemetry events, and proposes root-cause hypotheses with approval gating for Sev1/Sev2.",
                    supported_operations=["classify", "correlate", "triage"],
                    tools=[
                        ToolContract(name="triage", description="Classify incident severity and correlate precursor events", required_inputs=["description", "incident_time"]),
                    ],
                    required_roles=["engineer", "sre", "incident_commander"],
                    requires_human_approval_for=["sev1_remediation", "sev2_remediation"],
                    supports_llm_reasoning=True,
                    limitations=["Correlation depends on synchronized ISO-8601 timestamps across event sources."],
                ),
            ),
            (
                ComplianceAgent(),
                AgentCapabilitySpec(
                    agent_name="compliance-agent",
                    display_name="Compliance Agent",
                    domain="compliance",
                    description="Validates resources against declarative security, operational, and AI-governance policies and scores audit readiness.",
                    supported_operations=["validate", "audit_readiness"],
                    tools=[
                        ToolContract(name="validate", description="Validate a single resource against policy rules", required_inputs=["resource"]),
                        ToolContract(name="audit_readiness", description="Score compliance readiness across a set of resources", required_inputs=["resources"]),
                    ],
                    required_roles=["engineer", "security", "auditor"],
                    supports_llm_reasoning=False,
                    limitations=["Deterministic policy engine; custom enterprise policies must be registered explicitly."],
                ),
            ),
            (
                ChangeManagementAgent(),
                AgentCapabilitySpec(
                    agent_name="change-management-agent",
                    display_name="Engineering Change Management Agent",
                    domain="change_management",
                    description="Manages change requests, dependency-graph blast-radius impact analysis, and separation-of-duties approval state machines.",
                    supported_operations=["create", "impact", "transition"],
                    tools=[
                        ToolContract(name="create", description="Create change request with impact analysis", required_inputs=["title", "components"], side_effects=True),
                        ToolContract(name="transition", description="Advance change request state with SoD enforcement", required_inputs=["change_id", "to"], side_effects=True),
                    ],
                    required_roles=["engineer", "approver", "change_manager"],
                    requires_human_approval_for=["approve_production_change"],
                    supports_llm_reasoning=False,
                    limitations=["In-memory change store by default unless backed by persistent DB."],
                ),
            ),
            (
                EvaluationAgent(),
                AgentCapabilitySpec(
                    agent_name="evaluation-agent",
                    display_name="AI Evaluation Agent",
                    domain="evaluation",
                    description="Computes deterministic groundedness, citation validity, tool-call correctness, and IR retrieval metrics (Recall@K, MRR, NDCG@K).",
                    supported_operations=["evaluate_answer", "evaluate_tools", "evaluate_retrieval"],
                    tools=[
                        ToolContract(name="evaluate_answer", description="Score groundedness and citation validity", required_inputs=["answer", "contexts"]),
                        ToolContract(name="evaluate_retrieval", description="Compute Recall@K, MRR, and NDCG@K", required_inputs=["retrieved", "relevant"]),
                    ],
                    required_roles=["engineer", "qa", "ml_engineer"],
                    supports_llm_reasoning=True,
                    limitations=["Deterministic lexical groundedness is fast and CI-safe; semantic nuance benefits from an additional live LLM judge."],
                ),
            ),
            (
                ModelRoutingAgent(),
                AgentCapabilitySpec(
                    agent_name="model-routing-agent",
                    display_name="Model Routing Agent",
                    domain="model_routing",
                    description="Selects optimal LLM tier based on task complexity, latency SLA, context window, tool support, and local data-residency constraints.",
                    supported_operations=["route"],
                    tools=[
                        ToolContract(name="route", description="Select optimal model profile and fallback chain", required_inputs=["task"]),
                    ],
                    required_roles=["engineer", "ml_engineer", "operator"],
                    supports_llm_reasoning=False,
                    limitations=["Cost and latency figures in static profiles should be calibrated periodically against live provider telemetry."],
                ),
            ),
        ]

        for agent, spec in entries:
            self._agents[spec.agent_name] = ManagedAgentAdapter(agent=agent, spec=spec, gateway=self.gateway)

    def get(self, name: str) -> Optional[ManagedAgentAdapter]:
        return self._agents.get(name)

    def list_agents(self) -> List[str]:
        return list(self._agents.keys())

    def list_capabilities(self) -> List[AgentCapabilitySpec]:
        return [adapter.spec for adapter in self._agents.values()]

    def as_dict(self) -> Dict[str, ManagedAgentAdapter]:
        return dict(self._agents)


_DEFAULT_REGISTRY: Optional[AgentRegistry] = None


def get_default_registry() -> AgentRegistry:
    global _DEFAULT_REGISTRY
    if _DEFAULT_REGISTRY is None:
        _DEFAULT_REGISTRY = AgentRegistry()
    return _DEFAULT_REGISTRY


def reset_default_registry() -> None:
    global _DEFAULT_REGISTRY
    _DEFAULT_REGISTRY = None
