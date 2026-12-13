"""Change Management Agent: change requests, dependency-based impact analysis, approval workflow."""

from __future__ import annotations

import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Dict, List, Set

# Valid state transitions for a change request.
TRANSITIONS = {
    "draft": {"submitted"},
    "submitted": {"approved", "rejected"},
    "approved": {"implemented", "rolled_back"},
    "implemented": {"rolled_back", "closed"},
    "rejected": set(), "rolled_back": {"closed"}, "closed": set(),
}


class ChangeManagementAgent:
    name = "change-management-agent"

    def __init__(self, dependency_graph: Dict[str, List[str]] | None = None):
        # component -> components that depend on it
        self.graph = dependency_graph or {}
        self.changes: Dict[str, Dict[str, Any]] = {}

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        op = context.get("operation", "create")
        if op == "create":
            return self.create(context["title"], context["components"], context.get("requester", "unknown"))
        if op == "impact":
            return self.impact(context["components"])
        if op == "transition":
            return self.transition(context["change_id"], context["to"], context.get("actor", "unknown"))
        raise ValueError(f"Unknown operation: {op}")

    def impact(self, components: List[str]) -> Dict[str, Any]:
        seen: Set[str] = set(components)
        queue = deque(components)
        while queue:
            for dep in self.graph.get(queue.popleft(), []):
                if dep not in seen:
                    seen.add(dep)
                    queue.append(dep)
        downstream = sorted(seen - set(components))
        risk = "high" if len(downstream) >= 5 else "medium" if downstream else "low"
        return {"direct": sorted(components), "downstream": downstream, "blast_radius": len(seen), "risk": risk}

    def create(self, title: str, components: List[str], requester: str) -> Dict[str, Any]:
        cid = f"CR-{uuid.uuid4().hex[:8]}"
        impact = self.impact(components)
        self.changes[cid] = {"id": cid, "title": title, "requester": requester, "state": "draft",
                             "impact": impact, "approvals_required": 2 if impact["risk"] == "high" else 1,
                             "history": [self._event("created", requester)]}
        return self.changes[cid]

    def transition(self, change_id: str, to: str, actor: str) -> Dict[str, Any]:
        cr = self.changes[change_id]
        if to not in TRANSITIONS[cr["state"]]:
            raise ValueError(f"invalid transition {cr['state']} -> {to}")
        if to == "approved" and actor == cr["requester"]:
            raise PermissionError("requester cannot approve their own change (separation of duties)")
        cr["state"] = to
        cr["history"].append(self._event(to, actor))
        return cr

    @staticmethod
    def _event(action: str, actor: str) -> Dict[str, str]:
        return {"action": action, "actor": actor, "at": datetime.now(timezone.utc).isoformat()}
