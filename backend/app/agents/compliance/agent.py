"""Compliance Agent: declarative policy validation and audit-readiness reporting."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List


@dataclass
class Policy:
    id: str
    description: str
    severity: str
    check: Callable[[Dict[str, Any]], bool]


DEFAULT_POLICIES: List[Policy] = [
    Policy("SEC-001", "Production changes require an approver", "high",
           lambda r: r.get("environment") != "production" or bool(r.get("approved_by"))),
    Policy("SEC-002", "Containers must not run as root", "high", lambda r: not r.get("runs_as_root", False)),
    Policy("SEC-003", "No plaintext secrets in configuration", "critical",
           lambda r: not any(k.lower() in ("password", "api_key", "secret") for k in r.get("config", {}))),
    Policy("OPS-001", "Resources must declare an owner", "medium", lambda r: bool(r.get("owner"))),
    Policy("AI-001", "Agent actions with side effects must be audited", "high",
           lambda r: not r.get("side_effects") or bool(r.get("audit_log_id"))),
]


class ComplianceAgent:
    name = "compliance-agent"

    def __init__(self, policies: List[Policy] | None = None):
        self.policies = policies or DEFAULT_POLICIES

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        op = context.get("operation", "validate")
        if op == "validate":
            return self.validate(context["resource"])
        if op == "audit_readiness":
            return self.audit_readiness(context["resources"])
        raise ValueError(f"Unknown operation: {op}")

    def validate(self, resource: Dict[str, Any]) -> Dict[str, Any]:
        violations = [{"policy_id": p.id, "description": p.description, "severity": p.severity}
                      for p in self.policies if not p.check(resource)]
        return {"status": "completed", "resource": resource.get("name", "unnamed"),
                "compliant": not violations, "violations": violations}

    def audit_readiness(self, resources: List[Dict[str, Any]]) -> Dict[str, Any]:
        results = [self.validate(r) for r in resources]
        compliant = sum(r["compliant"] for r in results)
        blocking = [v for r in results for v in r["violations"] if v["severity"] in ("critical", "high")]
        return {"status": "completed", "total": len(results), "compliant": compliant,
                "score": round(100 * compliant / len(results), 1) if results else 100.0,
                "audit_ready": not blocking, "blocking_violations": blocking, "details": results}
