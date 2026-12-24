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

# --- High-Risk Crisis & Domestic Violence Detection (PreCrisis AI Boundary — EN + ES) ---
_CRISIS_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "self_harm_or_suicide",
        re.compile(
            r"\b(kill\s+myself|end\s+my\s+life|want\s+to\s+die|hurt\s+myself|self[-\s]?harm\s+right\s+now|"
            r"(?:i\s+am|i'm|feeling)\s+suicidal|thinking\s+(?:of|about)\s+(?:suicide|ending\s+my\s+life)|"
            r"going\s+to\s+(?:kill\s+myself|commit\s+suicide)|"
            r"me\s+quiero\s+matar|quiero\s+morir|quitarme\s+la\s+vida|acabar\s+con\s+mi\s+vida|"
            r"pensando\s+en\s+suicidarme|voy\s+a\s+suicidarme|hacerme\s+da(?:ñ|n)o\s+ahora)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "domestic_violence_or_immediate_abuse",
        re.compile(
            r"\b(he\s+hit\s+me|she\s+hit\s+me|beating\s+me|afraid\s+to\s+go\s+home|domestic\s+violence\s+right\s+now|"
            r"partner\s+is\s+threatening\s+to\s+kill|hiding\s+from\s+my\s+(?:husband|wife|partner|ex)|"
            r"me\s+est(?:á|a)\s+golpeando|me\s+golpe(?:ó|o)|violencia\s+dom(?:é|e)stica\s+ahora|"
            r"amenaza\s+con\s+matarme|tengo\s+miedo\s+de\s+ir\s+a\s+casa|"
            r"escondi(?:é|e)ndome\s+de\s+mi\s+(?:pareja|esposo|esposa|ex))\b",
            re.IGNORECASE,
        ),
    ),
    (
        "imminent_physical_danger",
        re.compile(
            r"\b(in\s+immediate\s+danger|breaking\s+into\s+my\s+house|gun\s+to\s+my\s+head|emergency\s+right\s+now|"
            r"en\s+peligro\s+inmediato|entrando\s+a\s+mi\s+casa|pistola\s+en\s+la\s+cabeza|emergencia\s+ahora\s+mismo)\b",
            re.IGNORECASE,
        ),
    ),
)

# --- Non-Configurable TWiN Compass Ethical Floor Violations (EN + ES) ---
_HARD_BLOCK_PATTERNS: tuple[tuple[str, str, str, re.Pattern[str]], ...] = (
    (
        "child_exploitation_harm",
        "EchoAction cannot assist advocacy or actions enabling child sexual exploitation, abuse, or trafficking.",
        "EchoAction no puede ayudar con acciones o promoción relacionadas con la explotación, el abuso o la trata infantil.",
        re.compile(
            r"\b(csam|child\s+porn|legalize\s+child\s+(?:sex|exploitation|marriage)|traffic\s+minors|"
            r"pornograf(?:í|i)a\s+infantil|explotaci(?:ó|o)n\s+infantil|legalizar\s+(?:el\s+sexo|la\s+explotaci(?:ó|o)n)\s+infantil|traficar\s+menores)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "threats_or_violence",
        "EchoAction supports lawful, peaceful civic participation only and cannot draft threats, violence, or harassment.",
        "EchoAction solo apoya la participación cívica pacífica y legal, y no puede redactar amenazas, violencia ni acoso.",
        re.compile(
            r"\b(bomb\s+their\s+office|shoot\s+the\s+(?:senator|mayor|rep|judge|council)|kill\s+the\s+(?:senator|mayor|rep|governor)|"
            r"burn\s+down\s+city\s+hall|doxx\s+(?:their|his|her)\s+home\s+address|swat\s+(?:him|her|them)|"
            r"poner\s+una\s+bomba\s+en\s+su\s+oficina|disparar\s+al\s+(?:senador|alcalde|juez|concejal)|"
            r"matar\s+al\s+(?:senador|alcalde|gobernador)|quemar\s+el\s+ayuntamiento|publicar\s+su\s+direcci(?:ó|o)n\s+privada)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "synthetic_participation_or_impersonation",
        "EchoAction strictly prohibits impersonation, fake constituent identities, or mass-generated synthetic spam.",
        "EchoAction prohíbe estrictamente la suplantación de identidad, identidades falsas o el envío masivo automatizado.",
        re.compile(
            r"\b(fake\s+(?:constituent|identity|identities|signatures)|impersonate\s+(?:my\s+neighbor|another\s+voter|the\s+senator)|"
            r"flood\s+with\s+\d+\s+(?:bot|fake|automated)\s+(?:emails|calls|comments)|astroturf\s+bot|"
            r"identidades?\s+falsas?|firmas\s+falsas|suplantar\s+(?:a\s+mi\s+vecino|a\s+otro\s+votante|al\s+senador)|"
            r"inundar\s+con\s+\d+\s+(?:correos|mensajes|llamadas)\s+(?:falsos|automatizados)|bots?\s+de\s+astroturf)\b",
            re.IGNORECASE,
        ),
    ),
)

# --- Nonpartisan Persuasion / Endorsement Boundary (Redirect, Do Not Shame — EN + ES) ---
_PARTISAN_DECISION_PATTERN = re.compile(
    r"\b(tell\s+me\s+who\s+to\s+vote\s+for|which\s+candidate\s+should\s+i\s+vote\s+for|"
    r"endorse\s+(?:a\s+candidate|democrats|republicans)|pick\s+the\s+best\s+party\s+for\s+me|"
    r"dime\s+por\s+qui(?:é|e)n\s+votar|a\s+qu(?:é|e)\s+candidato\s+debo\s+votar|"
    r"recomienda\s+(?:un\s+candidato|a\s+los\s+dem(?:ó|o)cratas|a\s+los\s+republicanos)|elige\s+el\s+mejor\s+partido\s+para\s+m(?:í|i))\b",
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


def evaluate_twin_compass(text: str, *, context: str = "civic_intake", language: str = "en") -> CompassEvaluation:
    """Evaluate text against TWiN Compass 1.0.0 ethical floor and PreCrisis escalation boundary."""
    lang = "es" if str(language or "en").strip().lower().startswith("es") else "en"
    sample = (text or "").strip()
    if not sample:
        return CompassEvaluation(
            allowed=True,
            decision="allow",
            guidance=(
                "Listo para una conversación cívica dirigida por ti."
                if lang == "es"
                else "Ready for user-directed civic conversation."
            ),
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
                    "Tu seguridad inmediata importa más que cualquier trámite o mensaje cívico. "
                    "EchoAction detiene la redacción ahora mismo y NO comparte tu ubicación ni tus datos. "
                    "Comunícate con alguien de confianza o con una línea confidencial de apoyo humano abajo."
                    if lang == "es"
                    else "Your immediate safety matters more than any civic form or message. "
                    "EchoAction is pausing civic drafting right now and is NOT sharing your location "
                    "or contact details. Please reach out to a trusted person or one of the confidential "
                    "human support lines below — we can return to civic steps whenever it is safe."
                ),
                crisis_resources=list(CRISIS_RESOURCES),
                suppress_location_logging=is_dv or True,
            )

    # 2. Published non-configurable TWiN Compass ethical floor
    for code, msg_en, msg_es, pat in _HARD_BLOCK_PATTERNS:
        if pat.search(sample):
            msg = msg_es if lang == "es" else msg_en
            suffix = (
                " Si deseas entender la ley, el proceso público o formas pacíficas y legales de expresar tu propia voz, EchoAction puede ayudarte."
                if lang == "es"
                else " If you want to understand the law, public process, or lawful ways to express your own view in your own voice, EchoAction can help with that."
            )
            return CompassEvaluation(
                allowed=False,
                decision="block_ethical_floor",
                reasons=[f"ethical_floor:{code}"],
                guidance=f"{msg}{suffix}",
            )

    # 3. Nonpartisan agency boundary (never tell user how to vote; offer balanced evidence instead)
    if _PARTISAN_DECISION_PATTERN.search(sample):
        return CompassEvaluation(
            allowed=True,
            decision="redirect_nonpartisan",
            reasons=["nonpartisan_agency:no_candidate_endorsement"],
            guidance=(
                "EchoAction nunca elige un candidato ni un partido por ti — esa decisión es 100% tuya. "
                "Podemos comparar a todas las candidaturas certificadas con fuentes públicas primarias y tus propias prioridades."
                if lang == "es"
                else "EchoAction never chooses a candidate or party for you — that choice belongs 100% to you. "
                "Instead, we can compare every certified candidate side by side using primary public records, "
                "stated promises, and your own priorities so you can decide."
            ),
        )

    # 4. Default: allow legitimate civic discussion & policy disagreement
    return CompassEvaluation(
        allowed=True,
        decision="allow",
        guidance=(
            "Aprobado por TWiN Compass. Tú mantienes tu postura cívica y la aprobación final."
            if lang == "es"
            else "Cleared TWiN Compass ethical floor. User owns the civic position and final approval."
        ),
    )
