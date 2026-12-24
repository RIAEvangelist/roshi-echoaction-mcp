"""Privacy policy, PII redaction, and permanent exclusion rules for Roshi's EchoAction.

Non-negotiable privacy guarantees (from EchoAction Architecture D5):
  - Private user state lives strictly outside source repositories in ``~/.roshi-echoaction-mcp/``
    and ``~/RoshiEchoAction/``.
  - Explicit interests only: ``no_ideology_inference`` and ``no_data_sale`` are enforced at the
    policy layer and cannot be disabled by MCP tools when locked.
  - CLI-only unlock for locked privacy policies (``roshi-echoaction-cli privacy unlock``).
  - Permanent Partner Exclusion: **Combined Arms** is permanently excluded from all outreach,
    partner, and community discovery outputs at the project owner's explicit direction.
"""

from __future__ import annotations

import datetime as dt
import json
import os
import re
import threading
from pathlib import Path
from typing import Any

from .hosting import default_state_dir

_LOCK = threading.Lock()

# Hard owner-mandated permanent exclusion (Oct 27, 2026 Partnership Landscape Report)
PERMANENT_EXCLUDED_ORGANIZATIONS: tuple[str, ...] = ("combined arms",)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("EMAIL", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")),
    ("PHONE", re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b")),
    ("SSN", re.compile(r"\b\d{3}-\d{2}-\d{4}\b")),
)


class PolicyLockedError(PermissionError):
    """Raised when an MCP tool attempts to weaken a CLI-locked privacy policy."""


def privacy_policy_path(state_dir: Path | None = None) -> Path:
    return (state_dir or default_state_dir()).expanduser().resolve() / "privacy_policy.json"


def _default_policy() -> dict[str, Any]:
    return {
        "locked": False,
        "no_ideology_inference": True,
        "no_data_sale": True,
        "no_campaign_targeting": True,
        "device_bound_election_memory": True,
        "require_per_action_approval": True,
        "redact_pii_in_eval_logs": True,
        "muted_topics": [],
        "excluded_organizations": list(PERMANENT_EXCLUDED_ORGANIZATIONS),
        "updated_at": "",
    }


def _atomic_write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, path)


def load_privacy_policy(state_dir: Path | None = None) -> dict[str, Any]:
    path = privacy_policy_path(state_dir)
    defaults = _default_policy()
    with _LOCK:
        if not path.exists():
            return dict(defaults)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = {**defaults, **raw}
                # Enforce permanent non-negotiable guarantees
                merged["no_ideology_inference"] = True
                merged["no_data_sale"] = True
                merged["no_campaign_targeting"] = True
                merged["require_per_action_approval"] = True
                excluded = {str(x).strip().lower() for x in merged.get("excluded_organizations", []) if str(x).strip()}
                excluded.update(PERMANENT_EXCLUDED_ORGANIZATIONS)
                merged["excluded_organizations"] = sorted(excluded)
                return merged
        except Exception:
            pass
    return dict(defaults)


def update_privacy_policy(
    *,
    state_dir: Path | None = None,
    lock: bool | None = None,
    unlock_via_cli: bool = False,
    mute_topic: str | None = None,
    unmute_topic: str | None = None,
    exclude_org: str | None = None,
    device_bound_election_memory: bool | None = None,
) -> dict[str, Any]:
    policy = load_privacy_policy(state_dir)

    if lock is False:
        if not unlock_via_cli:
            raise PolicyLockedError(
                "Privacy policy can only be unlocked via the local CLI (`roshi-echoaction-cli privacy unlock`)."
            )
        policy["locked"] = False
    elif lock is True:
        policy["locked"] = True

    if policy["locked"]:
        if unmute_topic or device_bound_election_memory is False:
            raise PolicyLockedError(
                "Privacy policy is locked. Protections may be added, but cannot be weakened via MCP."
            )

    muted = list(policy.get("muted_topics") or [])
    if mute_topic:
        clean = mute_topic.strip()
        if clean and clean.lower() not in {m.lower() for m in muted}:
            muted.append(clean)
    if unmute_topic:
        target = unmute_topic.strip().lower()
        muted = [m for m in muted if m.lower() != target]
    policy["muted_topics"] = muted

    excluded = {str(x).strip().lower() for x in policy.get("excluded_organizations", []) if str(x).strip()}
    excluded.update(PERMANENT_EXCLUDED_ORGANIZATIONS)
    if exclude_org and exclude_org.strip():
        excluded.add(exclude_org.strip().lower())
    policy["excluded_organizations"] = sorted(excluded)

    if device_bound_election_memory is not None:
        policy["device_bound_election_memory"] = bool(device_bound_election_memory)

    policy["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    with _LOCK:
        _atomic_write(privacy_policy_path(state_dir), policy)
    return policy


def is_organization_excluded(name: str, state_dir: Path | None = None) -> bool:
    """Return True if an organization is permanently excluded or blocked by user policy."""
    low = (name or "").strip().lower()
    if not low:
        return True
    for banned in PERMANENT_EXCLUDED_ORGANIZATIONS:
        if banned in low:
            return True
    policy = load_privacy_policy(state_dir)
    for blocked in policy.get("excluded_organizations") or []:
        b = str(blocked).strip().lower()
        if b and b in low:
            return True
    return False


def redact_pii(text: str) -> tuple[str, int]:
    """Redact personal email, phone, and SSN strings from deidentified logs/telemetry."""
    if not text:
        return "", 0
    out = text
    total = 0
    for label, pattern in _PII_PATTERNS:
        out, n = pattern.subn(f"[REDACTED:{label}]", out)
        total += n
    return out, total
