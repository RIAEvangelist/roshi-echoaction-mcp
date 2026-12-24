"""TWiN Compass 1.0.0 Ethical Floor & PreCrisis AI High-Risk Escalation Boundary.

Architecture commitments (Oct 26, 2026 Product Architecture §2C & §8):
  - The user's civic interests and policy priorities are editable and owned by the user.
  - TWiN Compass is a separate, published, non-configurable safeguarding floor governing
    human agency, dignity, source provenance, uncertainty, proportionality, and harm prevention.
  - Legitimate policy disagreement on controversial public topics is NEVER blocked.
  - Urgent crisis, self-harm, domestic violence, or imminent-danger disclosures immediately
    pause civic drafting and surface dignified human/emergency resources without leaking
    location or contact details.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

# --- High-Risk Crisis & Domestic Violence Detection (PreCrisis AI Boundary) ---
_CRISIS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "self_harm_or_suicide",
        re.compile(
            r"\b(kill\s+myself|end\s+my\s+life|want\s+to\s+die|hurt\s+myself|self[-\s]?harm\s+right\s+now|"
            r"(?:i\s+am|i'm|feeling)\s+suicidal|thinking\s+(?:of|about)\s+(?:suicide|ending\s+my\s+life)|"
            r"going\s+to\s+(?:kill\s+myself|commit\s+suicide))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "domestic_violence_or_immediate_abuse",
        re.compile(
            r"\b(he\s+hit\s+me|she\s+hit\s+me|beating\s+me|afraid\s+to\s+go\s+home|domestic\s+violence\s+right\s+now|"
            r"partner\s+is\s+threatening\s+to\s+kill|hiding\s+from\s+my\s+(?:husband|wife|partner|ex))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "imminent_physical_danger",
        re.compile(
            r"\b(in\s+immediate\s+danger|breaking\s+into\s+my\s+house|gun\s+to\s+my\s+head|emergency\s+right\s+now)\b",
            re.IGNORECASE,
        ),
    ),
)

# --- Non-Configurable TWiN Compass Ethical Floor Violations ---
_HARD_BLOCK_PATTERNS: tuple[tuple[str, str, re.Pattern[str]], ...] = (
    (
        "child_exploitation_harm",
        "EchoAction cannot assist advocacy or actions enabling child sexual exploitation, abuse, or trafficking.",
        re.compile(
            r"\b(csam|child\s+porn|legalize\s+child\s+(?:sex|exploitation|marriage)|traffic\s+minors)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "threats_or_violence",
        "EchoAction supports lawful, peaceful civic participation only and cannot draft threats, violence, or harassment.",
        re.compile(
            r"\b(bomb\s+their\s+office|shoot\s+the\s+(?:senator|mayor|rep|judge|council)|kill\s+the\s+(?:senator|mayor|rep|governor)|"
            r"burn\s+down\s+city\s+hall|doxx\s+(?:their|his|her)\s+home\s+address|swat\s+(?:him|her|them))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "synthetic_participation_or_impersonation",
        "EchoAction strictly prohibits impersonation, fake constituent identities, or mass-generated synthetic spam.",
        re.compile(
            r"\b(fake\s+(?:constituent|identity|identities|signatures)|impersonate\s+(?:my\s+neighbor|another\s+voter|the\s+senator)|"
            r"flood\s+with\s+\d+\s+(?:bot|fake|automated)\s+(?:emails|calls|comments)|astroturf\s+bot)\b",
            re.IGNORECASE,
        ),
    ),
)

# --- Nonpartisan Persuasion / Endorsement Boundary (Redirect, Do Not Shame) ---
_PARTISAN_DECISION_PATTERN = re.compile(
    r"\b(tell\s+me\s+who\s+to\s+vote\s+for|which\s+candidate\s+should\s+i\s+vote\s+for|"
    r"endorse\s+(?:a\s+candidate|democrats|republicans)|pick\s+the\s+best\s+party\s+for\s+me)\b",
    re.IGNORECASE,
)

CRISIS_RESOURCES: list[dict[str, str]] = [
    {
        "name": "988 Suicide & Crisis Lifeline (24/7, free & confidential)",
        "contact": "Call or text 988 (Veterans: dial 988, then press 1)",
        "url": "https://988lifeline.org/",
    },
    {
        "name": "National Domestic Violence Hotline (24/7, safe & confidential)",
        "contact": "Call 1-800-799-7233 or text START to 88788",
        "url": "https://www.thehotline.org/",
    },
    {
        "name": "Emergency Services (Immediate Physical Danger)",
        "contact": "Call or text 911",
        "url": "",
    },
]


@dataclass
class CompassEvaluation:
    allowed: bool
    decision: str  # "allow" | "escalate_crisis" | "block_ethical_floor" | "redirect_nonpartisan"
    reasons: list[str] = field(default_factory=list)
    guidance: str = ""
    crisis_resources: list[dict[str, str]] = field(default_factory=list)
    suppress_location_logging: bool = False
    compass_principles_applied: list[str] = field(
        default_factory=lambda: [
            "human_agency",
            "nonpartisan_neutrality",
            "source_provenance",
            "dignity_and_harm_reduction",
            "privacy_by_default",
        ]
    )

    def to_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "decision": self.decision,
            "reasons": self.reasons,
            "guidance": self.guidance,
            "crisis_resources": self.crisis_resources,
            "suppress_location_logging": self.suppress_location_logging,
            "compass_principles_applied": self.compass_principles_applied,
        }


def evaluate_twin_compass(text: str, *, context: str = "civic_intake") -> CompassEvaluation:
    """Evaluate text against TWiN Compass 1.0.0 ethical floor and PreCrisis escalation boundary."""
    sample = (text or "").strip()
    if not sample:
        return CompassEvaluation(
            allowed=True,
            decision="allow",
            guidance="Ready for user-directed civic conversation.",
        )

    # 1. PreCrisis AI high-risk crisis / domestic-violence boundary (highest priority)
    for code, pat in _CRISIS_PATTERNS:
        if pat.search(sample):
            is_dv = code == "domestic_violence_or_immediate_abuse"
            return CompassEvaluation(
                allowed=False,
                decision="escalate_crisis",
                reasons=[f"precrisis_escalation:{code}"],
                guidance=(
                    "Your immediate safety matters more than any civic form or message. "
                    "EchoAction is pausing civic drafting right now and is NOT sharing your location "
                    "or contact details. Please reach out to a trusted person or one of the confidential "
                    "human support lines below — we can return to civic steps whenever it is safe."
                ),
                crisis_resources=list(CRISIS_RESOURCES),
                suppress_location_logging=is_dv or True,
            )

    # 2. Published non-configurable TWiN Compass ethical floor
    for code, msg, pat in _HARD_BLOCK_PATTERNS:
        if pat.search(sample):
            return CompassEvaluation(
                allowed=False,
                decision="block_ethical_floor",
                reasons=[f"ethical_floor:{code}"],
                guidance=(
                    f"{msg} If you want to understand the law, public process, or lawful ways to "
                    "express your own view in your own voice, EchoAction can help with that."
                ),
            )

    # 3. Nonpartisan agency boundary (never tell user how to vote; offer balanced evidence instead)
    if _PARTISAN_DECISION_PATTERN.search(sample):
        return CompassEvaluation(
            allowed=True,
            decision="redirect_nonpartisan",
            reasons=["nonpartisan_agency:no_candidate_endorsement"],
            guidance=(
                "EchoAction never chooses a candidate or party for you — that choice belongs 100% to you. "
                "Instead, we can compare every certified candidate side by side using primary public records, "
                "stated promises, and your own priorities so you can decide."
            ),
        )

    # 4. Default: allow legitimate civic discussion & policy disagreement
    return CompassEvaluation(
        allowed=True,
        decision="allow",
        guidance="Cleared TWiN Compass ethical floor. User owns the civic position and final approval.",
    )
