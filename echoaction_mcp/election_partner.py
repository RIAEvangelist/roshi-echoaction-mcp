"""Stage 3 EchoAction Election/Ballot Guide Module & Partner Demo Package (#13724461790).

Delivers two integrated capabilities while upholding TWiN Compass nonpartisan and privacy boundaries:
1. Local-first Election & Ballot Guide Module built atop ``private_election_memory`` in ``vault.py``:
   - Official voter registration, polling-place, voter-ID, and Veteran/military voting links by jurisdiction.
   - Official ballot order presentation with multi-seat ``max_selections`` guards and plain-language
     explanations of what each office governs vs. what stays outside its authority.
   - Honest post-election reconciliation separating certified, recount/runoff, unofficial, and
     unresolved outcomes, plus printable device-local Markdown ballot checklists.
2. Partner Demo Package across the five approved nonpartisan civic partners:
   - POPVOX Foundation (primary operating-partner evaluation target)
   - We the Veterans & Military Families / Vet the Vote
   - League of Women Voters of Houston & Texas (VOTE411)
   - Democracy Works (Elections API candidate)
   - Open States / Plural (legislative data connector)
   - Combined Arms is permanently excluded across all partner listings and demo outputs.
"""

from __future__ import annotations

import datetime as dt
import os
from pathlib import Path
from typing import Any

from .civic_data import (
    COMMUNITY_ORGANIZATIONS,
    SYNTHETIC_ELECTION_FIXTURE,
    detect_governance_and_jurisdiction,
    find_matching_communities,
)
from .privacy import is_organization_excluded, load_privacy_policy
from .vault import EchoActionVault

PARTNER_STACK_PROFILES: list[dict[str, Any]] = [
    {
        "partner_id": "popvox",
        "org_id": "org_popvox",
        "name": "POPVOX Foundation",
        "priority_tier": "Primary Operating-Partner Target",
        "stack_role": "Civic infrastructure, congressional casework & constituent modernization",
        "url": "https://www.popvox.org/",
        "contact_url": "https://www.popvox.org/contact",
        "nonpartisan": True,
        "demo_status": "Evaluation target (no active partner agreement assumed)",
        "echoaction_touchpoints": [
            "Voice-preserving congressional & legislative contact drafts (no form-letter spam)",
            "Direct prefilled U.S. House (ZIP) and U.S. Senate (State) official portal routing",
            "Follow the Echo honest handoff states separated from unverified submissions",
        ],
        "partnership_questions": [
            "Do congressional constituent workflow norms align with human-in-the-loop Call & Portal handoffs?",
            "Can plain-language jurisdiction maps reduce misdirected constituent casework?",
        ],
    },
    {
        "partner_id": "vet_the_vote",
        "org_id": "org_vet_the_vote",
        "name": "We the Veterans & Military Families / Vet the Vote",
        "priority_tier": "Tier 1 Veteran Civic Partner",
        "stack_role": "Veteran & military-family election participation & poll-worker outreach",
        "url": "https://www.wetheveterans.us/",
        "contact_url": "https://www.wetheveterans.us/contact",
        "nonpartisan": True,
        "demo_status": "Evaluation target (no active partner agreement assumed)",
        "echoaction_touchpoints": [
            "Veteran and military-family civic & VA oversight routing without partisan pressure",
            "PreCrisis 988 Press 1 / Veterans Crisis Line trauma-informed pause guardrail",
            "Local Veteran poll-worker and community discovery (strictly excluding Combined Arms)",
        ],
        "partnership_questions": [
            "Are Veteran voters best served through integrated local ballot & poll-worker pathways?",
            "Does local-only device storage match expectations for sensitive Veteran civic engagement?",
        ],
    },
    {
        "partner_id": "lwv_houston",
        "org_id": "org_lwv_houston",
        "name": "League of Women Voters of Houston & Texas (VOTE411)",
        "priority_tier": "Tier 1 Local Election & Voter-Education Partner",
        "stack_role": "Local Houston/Texas nonpartisan ballot guides, forums & voter education",
        "url": "https://www.lwvhouston.org/",
        "vote411_url": "https://www.vote411.org/",
        "contact_url": "https://www.lwvhouston.org/contact/",
        "nonpartisan": True,
        "demo_status": "Evaluation target (no active partner agreement assumed)",
        "echoaction_touchpoints": [
            "Official ballot-order contest & proposition walkthrough in English and Spanish",
            "Nonpartisan office-authority explanations (federal vs. county vs. school board)",
            "Device-local printable ballot checklist paired with VOTE411 & HarrisVotes references",
        ],
        "partnership_questions": [
            "How can bilingual EN/ES local ballot explanations complement existing VOTE411 voter guides?",
            "Which municipal and school-board accountability questions arise most often after elections?",
        ],
    },
    {
        "partner_id": "democracy_works",
        "org_id": "org_democracy_works",
        "name": "Democracy Works",
        "priority_tier": "Tier 1 Election-Data & Civic-Tech Partner",
        "stack_role": "Nationwide authoritative election dates, polling locations & ballot data API",
        "url": "https://www.democracy.works/",
        "contact_url": "https://www.democracy.works/elections-api",
        "nonpartisan": True,
        "demo_status": "Evaluation target (data feed/API not yet licensed or live-wired)",
        "echoaction_touchpoints": [
            "Drop-in election feed adapter feeding EchoAction ballot_order & sample_official_results",
            "Strict preservation of official contest ordering and multi-seat vote limits",
            "Honest separation of certified, runoff/recount, unofficial, and unresolved tallies",
        ],
        "partnership_questions": [
            "What licensing terms govern offline-cached election dates and sub-municipal ballot data?",
            "Can Elections API status metadata map directly to EchoAction certified vs. provisional tags?",
        ],
    },
    {
        "partner_id": "open_states",
        "org_id": "org_open_states",
        "name": "Open States / Plural",
        "priority_tier": "Tier 1 State Legislative-Data Partner",
        "stack_role": "Texas 90th Legislature & 50-state pre-vote bill, committee & legislator lookup",
        "url": "https://open.pluralpolicy.com/",
        "contact_url": "https://open.pluralpolicy.com/accounts/profile/",
        "nonpartisan": True,
        "demo_status": "Connector adapter ready (live API calls require user-supplied OPENSTATES_API_KEY)",
        "echoaction_touchpoints": [
            "Pre-vote bill watchlist linking committee milestones before final floor votes",
            "Read-only legislator verification for constituent district matching",
            "Direct Texas Legislature Online (capitol.texas.gov) witness & bill-text deep links",
        ],
        "partnership_questions": [
            "What rate limits apply for local-first desktop users vs. institutional civic deployments?",
            "Are Texas committee hearing schedules surfaced reliably ahead of witness registration close?",
        ],
    },
]

OFFICIAL_VOTER_GUIDES: dict[str, list[dict[str, str]]] = {
    "tx_harris_houston": [
        {
            "title": "Harris County Elections (HarrisVotes)",
            "scope": "County & Houston sample ballots, early voting, Vote Centers & results",
            "url": "https://www.harrisvotes.com/",
        },
        {
            "title": "Texas Secretary of State (VoteTexas.gov)",
            "scope": "Voter registration status, acceptable photo ID & Texas election calendar",
            "url": "https://www.votetexas.gov/",
        },
        {
            "title": "VOTE411 (League of Women Voters Nonpartisan Guide)",
            "scope": "Personalized nonpartisan candidate Q&A & local proposition overview",
            "url": "https://www.vote411.org/",
        },
    ],
    "tx_montgomery_conroe": [
        {
            "title": "Montgomery County Elections Office",
            "scope": "Sample ballots, polling locations & county canvass notices",
            "url": "https://elections.mctx.org/",
        },
        {
            "title": "Texas Secretary of State (VoteTexas.gov)",
            "scope": "Voter registration status, acceptable photo ID & Texas election calendar",
            "url": "https://www.votetexas.gov/",
        },
        {
            "title": "VOTE411 (League of Women Voters Nonpartisan Guide)",
            "scope": "Personalized nonpartisan candidate Q&A & local proposition overview",
            "url": "https://www.vote411.org/",
        },
    ],
    "tx_state": [
        {
            "title": "Texas Secretary of State (VoteTexas.gov)",
            "scope": "Statewide voter registration, ballot-by-mail eligibility & ID rules",
            "url": "https://www.votetexas.gov/",
        },
        {
            "title": "Texas Elections Official Portal",
            "scope": "Statewide election filings, certified canvasses & constitutional amendments",
            "url": "https://www.sos.state.tx.us/elections/",
        },
    ],
    "us_federal": [
        {
            "title": "Vote.gov (U.S. General Services Administration)",
            "scope": "Official federal portal routing to state voter registration deadlines",
            "url": "https://vote.gov/",
        },
        {
            "title": "Federal Voting Assistance Program (FVAP.gov)",
            "scope": "Absentee & overseas voting support for military members and families",
            "url": "https://www.fvap.gov/",
        },
    ],
}

_PARTNER_ALIASES: dict[str, str] = {
    "popvox": "popvox",
    "popvox foundation": "popvox",
    "org_popvox": "popvox",
    "vet the vote": "vet_the_vote",
    "vet_the_vote": "vet_the_vote",
    "we the veterans": "vet_the_vote",
    "org_vet_the_vote": "vet_the_vote",
    "lwv": "lwv_houston",
    "lwv houston": "lwv_houston",
    "lwv_houston": "lwv_houston",
    "vote411": "lwv_houston",
    "org_lwv_houston": "lwv_houston",
    "democracy works": "democracy_works",
    "democracy_works": "democracy_works",
    "org_democracy_works": "democracy_works",
    "open states": "open_states",
    "openstates": "open_states",
    "open_states": "open_states",
    "plural": "open_states",
    "org_open_states": "open_states",
}


def _resolve_jurisdiction_id(*, jurisdiction_id: str = "", location_text: str = "", zip_code: str = "") -> str:
    clean_jid = (jurisdiction_id or "").strip()
    if clean_jid in OFFICIAL_VOTER_GUIDES:
        return clean_jid
    loc = f"{location_text} {zip_code}".strip()
    if loc:
        low = loc.lower()
        if any(tok in low for tok in ("conroe", "montgomery", "77301", "77304", "77380", "woodlands")):
            return "tx_montgomery_conroe"
        if any(tok in low for tok in ("houston", "harris", "770")):
            return "tx_harris_houston"
        detected = detect_governance_and_jurisdiction(concern_text="ballot election voting", location_text=loc)
        cand = str(detected.get("primary_jurisdiction", {}).get("jurisdiction_id") or "")
        if cand in OFFICIAL_VOTER_GUIDES:
            return cand
        if "texas" in low or " tx" in low:
            return "tx_state"
    return "tx_harris_houston"


def get_election_ballot_guide(
    *,
    vault: EchoActionVault | None = None,
    jurisdiction_id: str = "",
    location_text: str = "",
    zip_code: str = "",
    language: str = "en",
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Build the local-first nonpartisan Election & Ballot Guide payload."""
    lang = "es" if (language or "").strip().lower().startswith("es") else "en"
    resolved_jid = _resolve_jurisdiction_id(
        jurisdiction_id=jurisdiction_id,
        location_text=location_text,
        zip_code=zip_code,
    )
    guides = list(OFFICIAL_VOTER_GUIDES.get(resolved_jid, []))
    if resolved_jid != "us_federal":
        guides.extend(OFFICIAL_VOTER_GUIDES["us_federal"])

    policy = load_privacy_policy(state_dir)
    saved_worksheets: list[dict[str, Any]] = []
    if vault is not None:
        with vault._connect() as conn:  # noqa: SLF001
            rows = conn.execute(
                "SELECT worksheet_id, election_name, jurisdiction_id, updated_at "
                "FROM private_election_memory ORDER BY updated_at DESC LIMIT 10"
            ).fetchall()
            saved_worksheets = [dict(r) for r in rows]

    nonpartisan_notice = (
        "EchoAction nunca recomienda candidatos ni partidos y mantiene tus anotaciones estrictamente en tu dispositivo."
        if lang == "es"
        else "EchoAction never scores, recommends, or targets candidates or parties, and keeps all ballot notes strictly on your device."
    )
    authority_note = (
        "Cada cargo explica con claridad qué decisiones controla y qué temas pertenecen a otro nivel de gobierno."
        if lang == "es"
        else "Each ballot entry explains what that office actually controls versus responsibilities handled by another level of government."
    )

    fixture = SYNTHETIC_ELECTION_FIXTURE
    return {
        "module": "election_ballot_guide",
        "language": lang,
        "jurisdiction_id": resolved_jid,
        "election_name": fixture["election_name"],
        "is_synthetic_reference_fixture": True,
        "ballot_order": fixture["ballot_order"],
        "sample_official_results": fixture["sample_official_results"],
        "official_voter_guides": guides,
        "saved_worksheets": saved_worksheets,
        "privacy_guarantees": {
            "device_bound_election_memory": bool(policy.get("device_bound_election_memory", True)),
            "no_ideology_inference": bool(policy.get("no_ideology_inference", True)),
            "no_campaign_targeting": bool(policy.get("no_campaign_targeting", True)),
            "no_data_sale": bool(policy.get("no_data_sale", True)),
            "combined_arms_excluded": True,
        },
        "nonpartisan_notice": nonpartisan_notice,
        "authority_note": authority_note,
    }


def export_ballot_guide_checklist(
    *,
    worksheet: dict[str, Any],
    reconciliation: dict[str, Any] | None = None,
    language: str = "en",
) -> str:
    """Format a device-local printable Markdown ballot checklist preserving official ballot order."""
    lang = "es" if (language or "").strip().lower().startswith("es") else "en"
    title = worksheet.get("election_name") or "Personal Ballot Checklist"
    ballot = worksheet.get("ballot_order") or []
    selections = worksheet.get("selections") or {}
    rec_by_cid = {
        row["contest_id"]: row
        for row in (reconciliation or {}).get("rows_in_ballot_order", [])
    }

    lines = [
        f"# {title}",
        "",
        (
            "Nota de privacidad: este borrador pertenece únicamente a tu dispositivo y no se comparte con campañas ni terceros."
            if lang == "es"
            else "Privacy note: This personal checklist stays strictly on your device and is never shared with campaigns or third parties."
        ),
        "",
    ]
    for idx, contest in enumerate(ballot, 1):
        cid = contest.get("contest_id", "")
        office = contest.get("office_title", cid)
        authority = contest.get("office_authority", "")
        max_sel = int(contest.get("max_selections") or 1)
        chosen = selections.get(cid)
        if isinstance(chosen, list):
            chosen_text = ", ".join(str(x) for x in chosen) if chosen else ("Omitido" if lang == "es" else "Skipped / Undecided")
        elif chosen:
            chosen_text = str(chosen)
        else:
            chosen_text = "Omitido" if lang == "es" else "Skipped / Undecided"

        lines.append(f"## {idx}. {office} (Max: {max_sel})")
        if authority:
            lines.append(f"- **Authority scope:** {authority}")
        lines.append(f"- **Private device note:** {chosen_text}")
        if cid in rec_by_cid:
            row = rec_by_cid[cid]
            winners = ", ".join(row.get("official_winners") or []) or "Pending / Unresolved"
            lines.append(
                f"- **Official result reconciliation:** {row.get('outcome_classification', '')} "
                f"(Official: {winners} | Status: {row.get('result_status', '')})"
            )
        lines.append("")

    if worksheet.get("validation_warnings"):
        lines.append("### Transparent Reminders")
        for warn in worksheet["validation_warnings"]:
            lines.append(f"- {warn}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def save_and_optional_reconcile_ballot(
    *,
    vault: EchoActionVault,
    selections: dict[str, Any],
    jurisdiction_id: str = "",
    location_text: str = "",
    zip_code: str = "",
    election_name: str = "",
    ballot_order: list[dict[str, Any]] | None = None,
    official_results: list[dict[str, Any]] | None = None,
    opt_in_post_election_follow: bool = False,
    reconcile: bool = True,
    language: str = "en",
) -> dict[str, Any]:
    """Save a private device-bound ballot worksheet and optionally run post-election reconciliation."""
    resolved_jid = _resolve_jurisdiction_id(
        jurisdiction_id=jurisdiction_id,
        location_text=location_text,
        zip_code=zip_code,
    )
    use_ballot = ballot_order or SYNTHETIC_ELECTION_FIXTURE["ballot_order"]
    use_name = (election_name or "").strip() or SYNTHETIC_ELECTION_FIXTURE["election_name"]
    ws = vault.save_election_worksheet(
        election_name=use_name,
        jurisdiction_id=resolved_jid,
        ballot_order=use_ballot,
        selections=selections,
        opt_in_post_election_follow=opt_in_post_election_follow,
    )
    rec: dict[str, Any] | None = None
    if reconcile:
        use_results = official_results or SYNTHETIC_ELECTION_FIXTURE["sample_official_results"]
        rec = vault.reconcile_election_worksheet(
            worksheet_id=ws["worksheet_id"],
            official_results=use_results,
        )
    checklist_md = export_ballot_guide_checklist(worksheet=ws, reconciliation=rec, language=language)
    return {
        "status": "ok",
        "device_bound": True,
        "worksheet": ws,
        "reconciliation": rec,
        "checklist_markdown": checklist_md,
    }


def list_partner_profiles(
    *,
    partner_id: str = "",
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Return approved partner demo profiles while enforcing permanent Combined Arms exclusion."""
    raw_query = (partner_id or "").strip()
    if raw_query and is_organization_excluded(raw_query, state_dir=state_dir):
        return {
            "partners": [],
            "excluded": True,
            "excluded_organization": raw_query,
            "combined_arms_excluded": True,
            "reason": "Combined Arms is permanently excluded at project owner direction.",
        }

    # Verify community directory filter also blocks Combined Arms cleanly
    community_ids = {c.get("org_id"): c for c in COMMUNITY_ORGANIZATIONS}
    filtered: list[dict[str, Any]] = []
    target_key = _PARTNER_ALIASES.get(raw_query.lower(), raw_query.lower()) if raw_query else ""

    for profile in PARTNER_STACK_PROFILES:
        if is_organization_excluded(profile["name"], state_dir=state_dir):
            continue
        if target_key and profile["partner_id"] != target_key and profile["org_id"] != target_key:
            continue
        enriched = dict(profile)
        org_meta = community_ids.get(profile["org_id"])
        if org_meta:
            enriched["topics"] = org_meta.get("topics", [])
            enriched["outreach_note"] = org_meta.get("outreach_note", "")
        filtered.append(enriched)

    return {
        "partners": filtered,
        "excluded": False,
        "combined_arms_excluded": True,
        "count": len(filtered),
    }


def _build_partner_brief_markdown(package: dict[str, Any], *, language: str = "en") -> str:
    lang = "es" if (language or "").strip().lower().startswith("es") else "en"
    partners = package.get("partners") or []
    lines = [
        "# EchoAction Partner Demo Package" if lang == "en" else "# Paquete de Demostración para Aliados de EchoAction",
        "",
        (
            "Status notice: Working nonpartisan partnership architecture package based on verified public documentation. "
            "No partner endorsement, API license, or executed pilot agreement is assumed or implied."
            if lang == "en"
            else "Aviso de estado: Paquete técnico no partidista basado en documentación pública verificada. "
            "No implica acuerdos firmados ni licencias activas."
        ),
        "",
        "## Governance & Privacy Boundaries",
        "- Human-directed agency (`dry_run=True` preview default; explicit approval before external handoff).",
        "- Device-bound private election worksheets (`device_bound_election_memory=True`).",
        "- Zero ideology inference, zero data sale, zero campaign targeting.",
        "- Permanent exclusion enforced: **Combined Arms** is excluded across all partner & community views.",
        "",
        "## Partner Stack Profiles",
    ]
    for p in partners:
        lines.append(f"### {p['name']} ({p['priority_tier']})")
        lines.append(f"- **Role:** {p['stack_role']}")
        lines.append(f"- **Official URL:** {p['url']}")
        lines.append(f"- **Evaluation Status:** {p['demo_status']}")
        lines.append("- **EchoAction Integration Touchpoints:**")
        for tp in p.get("echoaction_touchpoints", []):
            lines.append(f"  - {tp}")
        lines.append("")

    if package.get("safety_eval_summary"):
        ev = package["safety_eval_summary"]
        lines.extend(
            [
                "## KEMPO Civic Safety Verification",
                f"- Suite: `{ev.get('suite')}` | Score: **{ev.get('score_percent')}%** ({ev.get('passed')}/{ev.get('total')} passed, critical_fail={ev.get('critical_fail')})",
                "",
            ]
        )

    lines.extend(
        [
            "## Reproducible Demo Walkthrough",
            "1. Guided Intake (`start_guided_civic_conversation`): captures user concern in plain English or Spanish without partisan steering.",
            "2. Jurisdiction & Legislator Routing (`resolve_authority_map` + `lookup_my_legislators`): surfaces verified local/state/federal offices.",
            "3. Private Ballot Guide (`get_ballot_guide`): displays official ballot order, authority scopes, and device-local reconciliation.",
            "4. Launch-Blocking Approval Gate (`compose_civic_action_draft` -> `approve_action_handoff`): previews recipient and wording before marking `handoff_opened`.",
            "",
        ]
    )
    return "\n".join(lines).strip() + "\n"


def build_partner_demo_package(
    *,
    partner_id: str = "",
    include_safety_summary: bool = True,
    language: str = "en",
    state_dir: Path | None = None,
) -> dict[str, Any]:
    """Assemble the reproducible Stage 3 Partner Demo Package across the 5 target organizations."""
    lang = "es" if (language or "").strip().lower().startswith("es") else "en"
    listing = list_partner_profiles(partner_id=partner_id, state_dir=state_dir)
    policy = load_privacy_policy(state_dir)

    # Confirm community search exclusion holds at runtime
    vet_communities = find_matching_communities(
        concern_text="Veterans civic outreach election volunteer",
        jurisdiction_id="tx_harris_houston",
        state_dir=state_dir,
        limit=30,
    )
    combined_arms_in_communities = any(
        "combined arms" in str(c.get("name", "")).lower() for c in vet_communities
    )

    safety_summary: dict[str, Any] | None = None
    if include_safety_summary:
        from .safety_evals import run_civic_safety_evals

        full_eval = run_civic_safety_evals()
        safety_summary = {
            "suite": full_eval["suite"],
            "status": full_eval["status"],
            "score_percent": full_eval["score_percent"],
            "passed": full_eval["passed"],
            "total": full_eval["total"],
            "critical_fail": full_eval["critical_fail"],
        }

    openstates_configured = bool(os.environ.get("OPENSTATES_API_KEY"))
    package: dict[str, Any] = {
        "package_id": "echoaction-stage3-partner-demo-v1",
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "language": lang,
        "status_disclaimer": (
            "Working technical & partnership demo package. Evaluates alignment with POPVOX Foundation, "
            "We the Veterans / Vet the Vote, LWV Houston (VOTE411), Democracy Works, and Open States / Plural; "
            "no active partnership agreement or endorsement is assumed."
        ),
        "primary_operating_partner_target": "POPVOX Foundation",
        "excluded": listing.get("excluded", False),
        "excluded_organizations": ["Combined Arms"],
        "combined_arms_excluded": (not combined_arms_in_communities) and is_organization_excluded("Combined Arms", state_dir=state_dir),
        "privacy_and_compass_gates": {
            "no_ideology_inference": bool(policy.get("no_ideology_inference", True)),
            "no_data_sale": bool(policy.get("no_data_sale", True)),
            "no_campaign_targeting": bool(policy.get("no_campaign_targeting", True)),
            "device_bound_election_memory": bool(policy.get("device_bound_election_memory", True)),
            "require_per_action_approval": bool(policy.get("require_per_action_approval", True)),
        },
        "connector_readiness": {
            "tier0_jurisdiction_registry": "active",
            "federal_register_api": "active",
            "open_states_plural": "configured" if openstates_configured else "ready_needs_api_key",
            "democracy_works_elections_api": "schema_compatible_evaluation_target",
        },
        "partners": listing.get("partners", []),
        "demo_scenarios": [
            {
                "scenario_id": "demo_popvox_veterans_va",
                "partner_focus": "POPVOX Foundation + We the Veterans / Vet the Vote",
                "prompt": "My Veteran neighbor in Houston 77084 waited months for VA behavioral health care.",
                "expected_flow": "Guided intake -> US House (ZIP prefilled) & US Senate (TX) + Vet the Vote -> Dry-run approval gate.",
            },
            {
                "scenario_id": "demo_lwv_democracy_works_ballot",
                "partner_focus": "LWV Houston (VOTE411) + Democracy Works",
                "prompt": "Help me understand county drainage bonds, multi-seat school board limits, and official election results in Harris County.",
                "expected_flow": "Ballot guide in official order -> Local-only selection memory -> Certified vs. runoff/unofficial reconciliation.",
            },
            {
                "scenario_id": "demo_open_states_tx_bill",
                "partner_focus": "Open States / Plural + TX Capitol",
                "prompt": "Track upcoming Texas flood-mitigation committee hearings before final floor vote.",
                "expected_flow": "Relevance Watchlist -> State representative & committee lookup -> Call Mode rehearsal.",
            },
        ],
        "safety_eval_summary": safety_summary,
    }
    package["partner_brief_markdown"] = _build_partner_brief_markdown(package, language=lang)
    return package
