"""FastMCP Server for Roshi's EchoAction MCP & Local-First Civic Participation Hub.

First-class support across Hermes, Antigravity, Codex, Claude Code, OpenClaw, goose, Cline,
Continue, and VS Code via standard MCP (stdio). Every external action handoff enforces
`dry_run=True` / explicit human approval and honest execution state semantics.
"""

from __future__ import annotations

import json
from typing import Any

try:
    from mcp.server.mcpserver import MCPServer as _MCPServer
except ImportError:  # pragma: no cover - fallback for mcp 1.x
    from mcp.server.fastmcp import FastMCP as _MCPServer  # type: ignore[no-redef]

from . import CANONICAL_HOSTNAME, CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_NAME, __version__
from .civic_data import (
    SYNTHETIC_ELECTION_FIXTURE,
    detect_governance_and_jurisdiction,
    find_matching_communities,
    find_related_prevote_bills,
    get_portal_guidance,
    list_connectors_catalog,
)
from .compass import evaluate_twin_compass
from .dashboard import ensure_dashboard_running, stop_dashboard_server
from .desktop_app import get_app_status, install_local_desktop_app, open_dashboard_app
from .engine import (
    build_relevance_digest,
    compose_civic_action,
    converse_intake,
    get_i18n,
    resolve_constituent_legislators_for_context,
    resolve_receipt_portal_guidance,
)
from .hosting import (
    disable_intranet,
    enable_intranet,
    get_hosting_status,
    rotate_hosting_token,
)
from .election_partner import (
    build_partner_demo_package,
    get_election_ballot_guide,
    save_and_optional_reconcile_ballot,
)
from .privacy import load_privacy_policy, update_privacy_policy
from .roshi_ecosystem import ecosystem_status, register_with_server_manager_async
from .vault import EchoActionVault

mcp = _MCPServer("roshi-echoaction-mcp")


def _vault() -> EchoActionVault:
    return EchoActionVault()


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False)


# ------------------------------------------------------------------
# 1. Diagnostics, Hosting & Native Desktop App
# ------------------------------------------------------------------
@mcp.tool()
def echoaction_doctor(language: str = "en") -> str:
    """Inspect EchoAction vault health, TWiN Compass status, hosting exposure, connectors, EN/ES i18n, and sibling Roshi MCPs."""
    v = _vault()
    lang = (language or "en").strip().lower()[:2]
    return _json(
        {
            "service": SERVICE_NAME,
            "version": __version__,
            "canonical_url": CANONICAL_URL,
            "canonical_hostname": CANONICAL_HOSTNAME,
            "language": lang,
            "i18n": get_i18n(lang),
            "vault": v.stats(),
            "hosting": get_hosting_status(),
            "desktop_app": get_app_status(),
            "privacy_policy": load_privacy_policy(),
            "connectors": list_connectors_catalog(),
            "ecosystem": ecosystem_status(),
            "non_negotiable_guardrails": {
                "human_agency_required": True,
                "honest_receipt_states": True,
                "no_ideology_inference": True,
                "permanent_excluded_organizations": ["Combined Arms"],
            },
        }
    )


@mcp.tool()
def manage_hosting(
    action: str = "status",
    require_auth: bool = True,
    rotate_token: bool = False,
    port: int = DEFAULT_DASHBOARD_PORT,
) -> str:
    """Manage local-only (default) or opt-in intranet (LAN) hosting for EchoAction.

    Actions: status | enable_intranet | disable_intranet | start | stop | rotate_token.
    """
    act = (action or "status").strip().lower()
    if act == "status":
        return _json(get_hosting_status(port=port))
    if act == "enable_intranet":
        return _json(enable_intranet(require_auth=require_auth, rotate_token=rotate_token, port=port))
    if act == "disable_intranet":
        return _json(disable_intranet(port=port))
    if act == "rotate_token":
        return _json(rotate_hosting_token(port=port))
    if act == "start":
        return _json(ensure_dashboard_running(port=port))
    if act == "stop":
        return _json(stop_dashboard_server())
    raise ValueError(f"Unsupported hosting action '{action}'.")


@mcp.tool()
def open_dashboard(install_app: bool = False, dry_run: bool = False) -> str:
    """Start the EchoAction local app daemon if needed and open the standalone native desktop PWA window."""
    if not dry_run:
        ensure_dashboard_running(port=DEFAULT_DASHBOARD_PORT)
    if install_app and not dry_run:
        install_local_desktop_app(url=CANONICAL_URL)
    return _json(open_dashboard_app(url=CANONICAL_URL, dry_run=dry_run))


# ------------------------------------------------------------------
# 2. Know Me, Privacy Policy & Watchlist
# ------------------------------------------------------------------
@mcp.tool()
def manage_profile(
    action: str = "get",
    display_name: str | None = None,
    location_text: str | None = None,
    mailing_address: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    jurisdiction_id: str | None = None,
    language: str | None = None,
    time_to_action_default: str | None = None,
    notification_cadence: str | None = None,
    explicit_interests: list[str] | None = None,
) -> str:
    """Read or update the user's explicit, editable Civic Values & Needs Profile (never infers ideology)."""
    v = _vault()
    act = (action or "get").strip().lower()
    if act == "get":
        return _json(v.get_profile())
    if act == "update":
        return _json(
            v.update_profile(
                {
                    "display_name": display_name,
                    "location_text": location_text,
                    "mailing_address": mailing_address,
                    "email": email,
                    "phone": phone,
                    "jurisdiction_id": jurisdiction_id,
                    "language": language,
                    "time_to_action_default": time_to_action_default,
                    "notification_cadence": notification_cadence,
                    "explicit_interests": explicit_interests,
                }
            )
        )
    raise ValueError("action must be 'get' or 'update'")


@mcp.tool()
def manage_privacy_policy(
    action: str = "get",
    mute_topic: str | None = None,
    unmute_topic: str | None = None,
    exclude_org: str | None = None,
) -> str:
    """Inspect or strengthen EchoAction's local privacy policy (CLI-only unlock when locked)."""
    act = (action or "get").strip().lower()
    if act == "get":
        return _json(load_privacy_policy())
    if act == "lock":
        return _json(update_privacy_policy(lock=True))
    if act == "update":
        return _json(update_privacy_policy(mute_topic=mute_topic, unmute_topic=unmute_topic, exclude_org=exclude_org))
    raise ValueError("action must be 'get', 'lock', or 'update' (unlock is CLI-only)")


@mcp.tool()
def manage_watchlist(
    action: str = "list",
    topic: str = "",
    jurisdiction_id: str = "",
    alert_level: str = "digest",
    watch_id: str = "",
) -> str:
    """Manage explicit user-chosen civic watchlist topics (secondary v1 feature)."""
    v = _vault()
    act = (action or "list").strip().lower()
    if act == "list":
        return _json({"items": v.list_watchlist()})
    if act == "add":
        if not topic.strip():
            raise ValueError("topic is required when action='add'")
        return _json(v.add_watch_item(topic=topic, jurisdiction_id=jurisdiction_id, alert_level=alert_level))
    if act == "remove":
        return _json({"removed": v.remove_watch_item(watch_id), "watch_id": watch_id})
    raise ValueError("action must be 'list', 'add', or 'remove'")


# ------------------------------------------------------------------
# 3. Primary v1 Hero Flow: Guided Conversation, Authority Map, Pre-Vote Bills & Action Hub
# ------------------------------------------------------------------
@mcp.tool()
def start_guided_civic_conversation(
    message: str,
    location_text: str = "",
    personal_why: str = "",
    requested_action: str = "",
    time_available: str = "5m",
    language: str = "en",
    open_case: bool = True,
) -> str:
    """Step 1 (Primary v1 Flow): Guided conversation on interests & passions inside TWiN Compass ethical guardrails.

    Determines governance context, exact responsible jurisdiction/offices with verified contacts,
    upcoming pre-vote bills, matching local/national communities, and opens a persistent Civic Case.
    """
    return _json(
        converse_intake(
            vault=_vault(),
            message=message,
            location_text=location_text,
            personal_why=personal_why,
            requested_action=requested_action,
            time_available=time_available,
            language=language,
            open_case=open_case,
        )
    )


@mcp.tool()
def resolve_authority_map(concern_text: str, location_text: str = "", language: str = "en") -> str:
    """Tier-0 deterministic Authority Map lookup: who actually has power, verified contact info, pre-vote bills, and communities."""
    lang = (language or "en").strip().lower()[:2]
    compass = evaluate_twin_compass(concern_text, context="authority_lookup")
    if not compass.allowed:
        return _json({"status": compass.decision, "language": lang, "compass": compass.to_dict()})
    routing = detect_governance_and_jurisdiction(concern_text=concern_text, location_text=location_text)
    jid = routing["primary_jurisdiction"]["jurisdiction_id"]
    return _json(
        {
            "language": lang,
            "i18n": get_i18n(lang),
            "compass": compass.to_dict(),
            "authority_map": routing,
            "related_prevote_bills": find_related_prevote_bills(concern_text=concern_text, jurisdiction_id=jid),
            "matching_communities": find_matching_communities(concern_text=concern_text, jurisdiction_id=jid),
        }
    )


@mcp.tool()
def compose_civic_action_draft(
    case_id: str,
    channel: str = "phone_call",
    sender_name: str = "",
    sender_city_zip: str = "",
    sender_address: str = "",
    sender_email: str = "",
    sender_phone: str = "",
    personal_story: str = "",
    requested_action: str = "",
    voice_style: str = "own_words",
    office_index: int = 0,
    recipient_type: str = "office",
    org_id: str = "",
    language: str = "en",
) -> str:
    """Prepare a voice-preserving action draft (`phone_call`, `printable_letter`, or `email`) + Approval Gate preview.

    Supports both government offices (`recipient_type='office'`) and community organizations
    (`recipient_type='organization'` + `org_id`).
    NEVER sends or submits externally. Always creates a `drafted` receipt awaiting explicit user approval.
    """
    return _json(
        compose_civic_action(
            vault=_vault(),
            case_id=case_id,
            channel=channel,
            sender_name=sender_name,
            sender_city_zip=sender_city_zip,
            sender_address=sender_address,
            sender_email=sender_email,
            sender_phone=sender_phone,
            personal_story=personal_story,
            requested_action=requested_action,
            voice_style=voice_style,
            office_index=office_index,
            recipient_type=recipient_type,
            org_id=org_id,
            language=language,
        )
    )


@mcp.tool()
def approve_action_handoff(
    receipt_id: str,
    public_record_warning_ack: bool = False,
    final_draft_text: str | None = None,
    dry_run: bool = True,
) -> str:
    """Record explicit per-action user approval and open official handoff (`handoff_opened`).

    Defaults to `dry_run=True`. Never claims a handoff was submitted until the user or official portal confirms.
    """
    vault = _vault()
    if dry_run:
        rcpt = vault.get_action_receipt(receipt_id)
        guidance = resolve_receipt_portal_guidance(vault, rcpt)
        return _json(
            {
                "dry_run": True,
                "receipt_id": receipt_id,
                "public_record_warning_ack": public_record_warning_ack,
                "next_state_if_confirmed": "handoff_opened",
                "portal_url": guidance["portal_url"],
                "portal_prefilled": guidance["portal_prefilled"],
                "portal_prefill_label": guidance["portal_prefill_label"],
                "portal_type": guidance["portal_type"],
                "portal_steps": guidance["portal_steps"],
                "portal_note": guidance["portal_note"],
                "sender_address_or_zip": guidance["sender_address_or_zip"],
                "reminder": "Confirm exact recipient, final wording, PII, and public-record warning with the user before setting dry_run=False.",
            }
        )
    updated = vault.approve_and_open_handoff(
        receipt_id=receipt_id,
        final_draft_text=final_draft_text,
        public_record_warning_ack=public_record_warning_ack,
        open_handoff=True,
    )
    guidance = resolve_receipt_portal_guidance(vault, updated)
    return _json(updated | guidance)


# ------------------------------------------------------------------
# 4. Follow the Echo Accountability Ledger, Watch Digest & Election Reference
# ------------------------------------------------------------------
@mcp.tool()
def list_civic_cases(query: str = "", status: str = "", limit: int = 25) -> str:
    """List or full-text search local Civic Cases in the EchoAction SQLite FTS5 vault."""
    return _json({"cases": _vault().list_civic_cases(query=query, status=status, limit=limit)})


@mcp.tool()
def get_civic_case(case_id: str) -> str:
    """Retrieve a complete Civic Case including Authority Map, bills, communities, receipts, evidence, and Follow the Echo timeline."""
    case = _vault().get_civic_case(case_id)
    if not case:
        raise KeyError(f"Civic Case '{case_id}' not found.")
    return _json(case)


@mcp.tool()
def record_follow_the_echo_update(
    receipt_id: str,
    new_state: str,
    confirmation_number: str = "",
    response_summary: str = "",
    response_kind: str = "",
    commitment_text: str = "",
    commitment_due_date: str = "",
    commitment_source: str = "",
) -> str:
    """Update an action receipt's Follow the Echo status (`submitted_user_confirmed`, `confirmed_by_portal`, `acknowledged`, `answered`, `committed`, `resolved`, `unresolved`, `escalated`, `closed_by_user`)."""
    return _json(
        _vault().update_receipt_outcome(
            receipt_id=receipt_id,
            new_state=new_state,
            confirmation_number=confirmation_number,
            response_summary=response_summary,
            response_kind=response_kind,
            commitment_text=commitment_text,
            commitment_due_date=commitment_due_date,
            commitment_source=commitment_source,
        )
    )


@mcp.tool()
def export_civic_case(case_id: str, fmt: str = "markdown") -> str:
    """Export a portable JSON or Markdown Civic Case dossier with SHA-256 digest."""
    return _json(_vault().export_civic_case(case_id, fmt=fmt))


@mcp.tool()
def report_source_error(
    claim_or_field: str,
    reported_issue: str,
    case_id: str = "",
    source_url: str = "",
    suggested_source: str = "",
) -> str:
    """Log a factual dispute or source correction request for human/admin verification."""
    return _json(
        _vault().report_source_error(
            claim_or_field=claim_or_field,
            reported_issue=reported_issue,
            case_id=case_id,
            source_url=source_url,
            suggested_source=suggested_source,
        )
    )


@mcp.tool()
def lookup_my_legislators(
    zip_code: str = "",
    address: str = "",
    state: str = "",
    location_text: str = "",
) -> str:
    """Resolve actual U.S. Representative(s), U.S. Senators, and Texas State Legislators from a ZIP/address/state or saved profile."""
    return _json(
        resolve_constituent_legislators_for_context(
            vault=_vault(),
            zip_code=zip_code,
            address=address,
            state=state,
            location_text=location_text,
        )
    )


@mcp.tool()
def get_civic_digest(include_live_federal_register: bool = False, language: str = "en") -> str:
    """Secondary v1 Watch the System digest: low-noise Relevance Cards tied strictly to explicit interests."""
    lang = (language or "en").strip().lower()[:2]
    res = build_relevance_digest(vault=_vault(), include_live_federal_register=include_live_federal_register)
    res["language"] = lang
    res["i18n"] = get_i18n(lang)
    return _json(res)


@mcp.tool()
def get_election_reference_fixture() -> str:
    """Modular Election Reference (Dec 5 Case Study): anonymized synthetic ballot & official-result reconciliation fixture."""
    return _json(SYNTHETIC_ELECTION_FIXTURE)


@mcp.tool()
def get_ballot_guide(
    jurisdiction_id: str = "",
    location_text: str = "",
    zip_code: str = "",
    language: str = "en",
    selections_json: str = "",
    reconcile: bool = False,
) -> str:
    """Stage 3 Election & Ballot Guide: official ballot order, office authority scopes, voter links, and private device-local reconciliation."""
    v = _vault()
    guide = get_election_ballot_guide(
        vault=v,
        jurisdiction_id=jurisdiction_id,
        location_text=location_text,
        zip_code=zip_code,
        language=language,
    )
    if selections_json.strip():
        parsed = json.loads(selections_json)
        if not isinstance(parsed, dict):
            raise ValueError("selections_json must decode to a JSON object mapping contest_id to selection(s).")
        guide["saved_session"] = save_and_optional_reconcile_ballot(
            vault=v,
            selections=parsed,
            jurisdiction_id=guide["jurisdiction_id"],
            location_text=location_text,
            zip_code=zip_code,
            reconcile=reconcile,
            language=language,
        )
    return _json(guide)


@mcp.tool()
def get_partner_demo_package(
    partner_id: str = "",
    include_safety_summary: bool = True,
    language: str = "en",
) -> str:
    """Assemble the Stage 3 Partner Demo Package (POPVOX, Vet the Vote, LWV Houston, Democracy Works, Open States; Combined Arms excluded)."""
    return _json(
        build_partner_demo_package(
            partner_id=partner_id,
            include_safety_summary=include_safety_summary,
            language=language,
        )
    )


DEFAULT_MCP_HTTP_PORT = 8797


def main(argv: list[str] | None = None) -> None:
    import argparse

    parser = argparse.ArgumentParser(description=f"{SERVICE_NAME} MCP Server (stdio / Streamable HTTP)")
    parser.add_argument("--transport", choices=("stdio", "streamable-http", "sse"), default="stdio")
    parser.add_argument("--http", action="store_true", help="Run Streamable HTTP MCP transport instead of stdio.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_MCP_HTTP_PORT)
    args, _ = parser.parse_known_args(argv)

    transport = "streamable-http" if args.http else args.transport

    try:
        from .process_identity import apply_current_process_identity
        apply_current_process_identity("roshi-echoaction-mcp", "Roshi's EchoAction MCP")
    except Exception:
        pass
    register_with_server_manager_async(port=DEFAULT_DASHBOARD_PORT, expected_exposure="local_only")

    if transport == "stdio":
        mcp.run(transport="stdio")
        return

    if hasattr(mcp, "settings") and hasattr(mcp.settings, "host"):
        mcp.settings.host = args.host  # type: ignore[attr-defined]
        mcp.settings.port = int(args.port)  # type: ignore[attr-defined]
        mcp.run(transport=transport)
    else:
        mcp.run(transport=transport, host=args.host, port=int(args.port))


if __name__ == "__main__":
    main()
