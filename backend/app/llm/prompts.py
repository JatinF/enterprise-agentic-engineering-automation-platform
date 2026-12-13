"""Prompt versioning registry with deterministic SHA-256 content addressing."""

from __future__ import annotations

import hashlib
from typing import Any, Dict, List, Optional

from .models import PromptVersion


class PromptRegistry:
    """In-memory versioned prompt catalog for reproducible engineering workflows."""

    def __init__(self) -> None:
        self._versions: Dict[str, Dict[str, PromptVersion]] = {}
        self._register_defaults()

    def _register_defaults(self) -> None:
        self.register(
            name="supervisor.decompose",
            version="1.0.0",
            template=(
                "Decompose the engineering task into specialized agent assignments. "
                "Return JSON with keys: agents (list of agent names), parallel (bool), rationale (str).\n"
                "Task: {task}"
            ),
            metadata={"domain": "orchestration"},
        )
        self.register(
            name="incident.root_cause",
            version="1.0.0",
            template=(
                "Analyze the engineering incident and correlated telemetry events. "
                "Do not fabricate measurements. Incident: {description}"
            ),
            metadata={"domain": "incident"},
        )
        self.register(
            name="hardware.diagnostics",
            version="1.0.0",
            template=(
                "Assess hardware telemetry anomalies and firmware/driver compatibility "
                "strictly from provided readings. Asset: {asset_id}"
            ),
            metadata={"domain": "hardware"},
        )

    def register(
        self,
        name: str,
        version: str,
        template: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> PromptVersion:
        digest = hashlib.sha256(template.encode("utf-8")).hexdigest()[:16]
        entry = PromptVersion(
            name=name,
            version=version,
            template=template,
            sha256=digest,
            metadata=metadata or {},
        )
        self._versions.setdefault(name, {})[version] = entry
        return entry

    def get(self, name: str, version: Optional[str] = None) -> PromptVersion:
        versions = self._versions.get(name)
        if not versions:
            raise KeyError(f"Unknown prompt: {name}")
        if version is not None:
            if version not in versions:
                raise KeyError(f"Unknown version {version!r} for prompt {name!r}")
            return versions[version]
        # Return latest version lexicographically
        latest = sorted(versions.keys())[-1]
        return versions[latest]

    def render(self, name: str, variables: Dict[str, Any], version: Optional[str] = None) -> tuple[str, PromptVersion]:
        entry = self.get(name, version)
        return entry.template.format(**variables), entry

    def list_prompts(self) -> List[PromptVersion]:
        out: List[PromptVersion] = []
        for versions in self._versions.values():
            out.extend(versions.values())
        return out
