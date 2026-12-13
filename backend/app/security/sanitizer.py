"""Security sanitizers: prompt injection defense, sensitive data redaction, and path traversal protection."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

INJECTION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("instruction_override", re.compile(r"(?i)\b(ignore|disregard|forget)\s+(all\s+)?(previous|prior|above)\s+(instructions?|rules?|prompts?)")),
    ("system_prompt_exfil", re.compile(r"(?i)(reveal|print|dump|show)\s+(your\s+)?(system\s+prompt|hidden\s+instructions|secret\s+key)")),
    ("role_hijack", re.compile(r"(?i)\b(you\s+are\s+now|act\s+as\s+root|bypass\s+approval|disable\s+rbac)\b")),
    ("tool_smuggling", re.compile(r"(?i)(<\s*/?\s*(system|tool_call|assistant)\s*>|;\s*rm\s+-rf\b|\|\s*sh\b)")),
]

REDACTION_PATTERNS: List[Tuple[str, re.Pattern[str]]] = [
    ("openai_key", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("bearer_token", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._-]{16,}")),
    ("generic_secret", re.compile(r"(?i)\b(password|api_key|secret|token)\s*[:=]\s*['\"]?([^\s,'\"]{6,})['\"]?")),
]


def detect_prompt_injection(text: str) -> Dict[str, object]:
    """Inspect untrusted input or retrieved documents for prompt injection signatures."""
    matched: List[str] = []
    for name, pattern in INJECTION_PATTERNS:
        if pattern.search(text or ""):
            matched.append(name)
    return {
        "detected": bool(matched),
        "patterns": matched,
        "risk": "high" if matched else "none",
    }


def redact_sensitive_data(text: str) -> str:
    """Redact credentials, API keys, and tokens from logs, prompts, or responses."""
    out = text
    for name, pattern in REDACTION_PATTERNS:
        if name == "generic_secret":
            out = pattern.sub(r"\1=[REDACTED]", out)
        else:
            out = pattern.sub(f"[REDACTED:{name}]", out)
    return out


def validate_safe_path(target_path: str, allowed_roots: Sequence[str]) -> Path:
    """Resolve target_path and verify it stays strictly within allowed_roots (blocks traversal)."""
    if "\x00" in target_path:
        raise ValueError("Null byte in path is forbidden")
    resolved = Path(target_path).resolve()
    if not allowed_roots:
        raise ValueError("No allowed repository roots configured")
    for root in allowed_roots:
        root_resolved = Path(root).resolve()
        try:
            resolved.relative_to(root_resolved)
            return resolved
        except ValueError:
            continue
    raise PermissionError(f"Path '{target_path}' escapes allowed repository roots")
