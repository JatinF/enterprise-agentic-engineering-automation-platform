"""Incident Response Agent: classification, telemetry correlation and root-cause hypotheses."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List

CATEGORY_KEYWORDS = {
    "thermal": ["overheat", "temperature", "thermal", "fan", "throttl"],
    "power": ["psu", "power", "voltage", "brownout"],
    "network": ["packet", "latency", "link down", "nic", "dns", "timeout"],
    "storage": ["disk", "ssd", "iops", "raid", "filesystem"],
    "memory": ["ecc", "oom", "memory", "dimm"],
    "software": ["exception", "crash", "segfault", "deploy", "regression"],
}
SEVERITY_RANK = {"sev4": 0, "sev3": 1, "sev2": 2, "sev1": 3}


class IncidentResponseAgent:
    name = "incident-agent"

    async def execute(self, context: Dict[str, Any]) -> Dict[str, Any]:
        op = context.get("operation", "triage")
        if op == "classify":
            return self.classify(context["description"])
        if op == "correlate":
            return self.correlate(context["incident_time"], context.get("events", []),
                                  context.get("window_minutes", 30))
        if op == "triage":
            cls = self.classify(context["description"])
            corr = self.correlate(context["incident_time"], context.get("events", []),
                                  context.get("window_minutes", 30))
            return {"status": "completed", "classification": cls, "correlation": corr,
                    "root_cause_hypotheses": self._hypotheses(cls, corr),
                    "requires_human_approval": cls["severity"] in ("sev1", "sev2")}
        raise ValueError(f"Unknown operation: {op}")

    def classify(self, description: str) -> Dict[str, Any]:
        text = description.lower()
        scores = {cat: sum(kw in text for kw in kws) for cat, kws in CATEGORY_KEYWORDS.items()}
        category = max(scores, key=scores.get) if any(scores.values()) else "unknown"
        if any(w in text for w in ("outage", "down for all", "data loss", "production down")):
            severity = "sev1"
        elif any(w in text for w in ("degraded", "critical", "shutdown", "failing")):
            severity = "sev2"
        elif scores.get(category, 0):
            severity = "sev3"
        else:
            severity = "sev4"
        return {"category": category, "severity": severity, "keyword_scores": scores}

    def correlate(self, incident_time: str, events: List[Dict[str, Any]], window_minutes: int) -> Dict[str, Any]:
        t0 = datetime.fromisoformat(incident_time)
        related = []
        for e in events:
            delta = (datetime.fromisoformat(e["timestamp"]) - t0).total_seconds() / 60
            if -window_minutes <= delta <= 5:  # precursors, plus a small trailing window
                related.append({**e, "minutes_before_incident": round(-delta, 1)})
        related.sort(key=lambda e: e["minutes_before_incident"], reverse=True)
        return {"window_minutes": window_minutes, "related_events": related,
                "earliest_signal": related[0] if related else None}

    @staticmethod
    def _hypotheses(cls: Dict[str, Any], corr: Dict[str, Any]) -> List[Dict[str, Any]]:
        out = []
        if corr["earliest_signal"]:
            e = corr["earliest_signal"]
            out.append({"hypothesis": f"{e.get('type', 'event')} on {e.get('source', 'unknown')} preceded the incident "
                                      f"by {e['minutes_before_incident']} min",
                        "confidence": 0.6, "evidence": [e]})
        if cls["category"] != "unknown":
            out.append({"hypothesis": f"Failure in {cls['category']} subsystem (keyword evidence)",
                        "confidence": 0.4, "evidence": [cls["keyword_scores"]]})
        return out
