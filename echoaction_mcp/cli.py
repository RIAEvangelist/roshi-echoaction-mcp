"""Standalone CLI for Roshi's EchoAction MCP & Local-First Civic App.

Provides zero-lock-in CLI parity for Hermes, OpenClaw, Codex, Claude Code, and shell scripts.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from . import CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_NAME, __version__
from .civic_data import detect_governance_and_jurisdiction, find_matching_communities, find_related_prevote_bills
from .dashboard import ensure_dashboard_running, run_dashboard_foreground, stop_dashboard_server
from .desktop_app import get_app_status, install_local_desktop_app, open_dashboard_app
from .engine import build_relevance_digest, compose_civic_action, converse_intake, get_i18n
from .hosting import disable_intranet, enable_intranet, get_hosting_status, rotate_hosting_token
from .privacy import load_privacy_policy, update_privacy_policy
from .election_partner import build_partner_demo_package, get_election_ballot_guide, save_and_optional_reconcile_ballot
from .roshi_ecosystem import ecosystem_status
from .safety_evals import run_civic_safety_evals
from .vault import EchoActionVault


def _out(obj: Any) -> None:
    print(json.dumps(obj, indent=2, ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="roshi-echoaction-cli",
        description=f"{SERVICE_NAME} v{__version__} — Local-first civic participation app, vault & MCP CLI.",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_doc = sub.add_parser("doctor", help="Check vault, hosting, connectors, and sibling Roshi MCP health.")
    p_doc.add_argument("--lang", choices=["en", "es"], default="en", help="Language code (en, es).")

    p_talk = sub.add_parser("talk", help="Start a guided civic conversation inside TWiN Compass guardrails.")
    p_talk.add_argument("message", help="Describe what issue or concern matters to you.")
    p_talk.add_argument("--location", default="", help="City, county, or ZIP code.")
    p_talk.add_argument("--why", default="", help="Why this matters to you personally.")
    p_talk.add_argument("--time", default="5m", help="Available time: 30s, 2m, 5m, 15m+.")
    p_talk.add_argument("--lang", choices=["en", "es"], default="en", help="Language code (en, es).")

    p_route = sub.add_parser("route", help="Tier-0 Authority Map, pre-vote bills, and community lookup.")
    p_route.add_argument("concern", help="Civic issue or topic.")
    p_route.add_argument("--location", default="", help="City, county, or ZIP.")
    p_route.add_argument("--lang", choices=["en", "es"], default="en", help="Language code (en, es).")

    p_comp = sub.add_parser("compose", help="Compose a phone call script, printable letter, or email draft.")
    p_comp.add_argument("case_id", help="Civic Case ID.")
    p_comp.add_argument("--channel", choices=["phone_call", "printable_letter", "email"], default="phone_call")
    p_comp.add_argument("--name", default="")
    p_comp.add_argument("--city", default="")
    p_comp.add_argument("--story", default="")
    p_comp.add_argument("--ask", default="")
    p_comp.add_argument("--lang", choices=["en", "es"], default="en", help="Language code (en, es).")

    p_cases = sub.add_parser("cases", help="List or search local Civic Cases.")
    p_cases.add_argument("--query", default="")

    p_exp = sub.add_parser("export", help="Export a Civic Case as Markdown or JSON.")
    p_exp.add_argument("case_id")
    p_exp.add_argument("--format", choices=["markdown", "json"], default="markdown")

    p_dig = sub.add_parser("digest", help="Show Relevance Cards for explicit watchlist topics.")
    p_dig.add_argument("--live", action="store_true", help="Include live Federal Register API notices.")
    p_dig.add_argument("--lang", choices=["en", "es"], default="en", help="Language code (en, es).")

    p_host = sub.add_parser("hosting", help="Manage local-only / intranet hosting and desktop PWA app.")
    p_host.add_argument(
        "action",
        choices=["status", "enable-intranet", "disable-intranet", "rotate-token", "start", "serve", "stop", "open-dashboard", "install-app"],
    )
    p_host.add_argument("--port", type=int, default=DEFAULT_DASHBOARD_PORT)

    p_priv = sub.add_parser("privacy", help="Inspect, lock, or unlock (CLI-only) local privacy policy.")
    p_priv.add_argument("action", choices=["status", "lock", "unlock"])

    p_eval = sub.add_parser("eval-safety", help="Run KEMPO Civic Safety & Nonpartisan Neutrality evaluation suite.")
    p_eval.add_argument("--category", default="", help="Optional eval category filter.")

    p_bal = sub.add_parser("ballot", help="Show local-first Election & Ballot Guide and optional private worksheet reconciliation.")
    p_bal.add_argument("--location", default="", help="City, county, or ZIP code (e.g., Houston 77084 or Conroe 77301).")
    p_bal.add_argument("--zip", default="", dest="zip_code", help="Optional ZIP code.")
    p_bal.add_argument("--lang", choices=["en", "es"], default="en", help="Language code (en, es).")
    p_bal.add_argument("--reconcile", action="store_true", help="Run synthetic private worksheet & official result reconciliation.")

    p_part = sub.add_parser("partner-demo", help="Generate the Stage 3 Partner Demo Package (POPVOX, Vet the Vote, LWV, Democracy Works, Open States).")
    p_part.add_argument("--partner", default="", help="Optional partner filter (popvox, vet_the_vote, lwv_houston, democracy_works, open_states).")
    p_part.add_argument("--lang", choices=["en", "es"], default="en", help="Language code (en, es).")
    p_part.add_argument("--no-evals", action="store_true", help="Skip embedded safety eval score summary.")

    args = parser.parse_args(argv)
    vault = EchoActionVault()

    if args.cmd == "doctor":
        _out(
            {
                "service": SERVICE_NAME,
                "version": __version__,
                "canonical_url": CANONICAL_URL,
                "language": args.lang,
                "i18n": get_i18n(args.lang),
                "vault": vault.stats(),
                "hosting": get_hosting_status(),
                "desktop_app": get_app_status(),
                "privacy": load_privacy_policy(),
                "ecosystem": ecosystem_status(),
            }
        )
        return 0

    if args.cmd == "talk":
        _out(
            converse_intake(
                vault=vault,
                message=args.message,
                location_text=args.location,
                personal_why=args.why,
                time_available=args.time,
                language=args.lang,
                open_case=True,
            )
        )
        return 0

    if args.cmd == "route":
        routing = detect_governance_and_jurisdiction(concern_text=args.concern, location_text=args.location)
        jid = routing["primary_jurisdiction"]["jurisdiction_id"]
        _out(
            {
                "language": args.lang,
                "i18n": get_i18n(args.lang),
                "authority_map": routing,
                "related_prevote_bills": find_related_prevote_bills(concern_text=args.concern, jurisdiction_id=jid),
                "matching_communities": find_matching_communities(concern_text=args.concern, jurisdiction_id=jid),
            }
        )
        return 0

    if args.cmd == "compose":
        _out(
            compose_civic_action(
                vault=vault,
                case_id=args.case_id,
                channel=args.channel,
                sender_name=args.name,
                sender_city_zip=args.city,
                personal_story=args.story,
                requested_action=args.ask,
                language=args.lang,
            )
        )
        return 0

    if args.cmd == "cases":
        _out({"cases": vault.list_civic_cases(query=args.query)})
        return 0

    if args.cmd == "export":
        res = vault.export_civic_case(args.case_id, fmt=args.format)
        print(res["content"])
        return 0

    if args.cmd == "digest":
        dig = build_relevance_digest(vault=vault, include_live_federal_register=args.live)
        dig["language"] = args.lang
        dig["i18n"] = get_i18n(args.lang)
        _out(dig)
        return 0

    if args.cmd == "hosting":
        a = args.action
        if a == "status":
            _out(get_hosting_status(port=args.port))
        elif a == "enable-intranet":
            _out(enable_intranet(port=args.port))
        elif a == "disable-intranet":
            _out(disable_intranet(port=args.port))
        elif a == "rotate-token":
            _out(rotate_hosting_token(port=args.port))
        elif a == "start":
            _out(ensure_dashboard_running(port=args.port))
        elif a == "serve":
            run_dashboard_foreground(port=args.port)
        elif a == "stop":
            _out(stop_dashboard_server())
        elif a == "open-dashboard":
            ensure_dashboard_running(port=args.port)
            _out(open_dashboard_app(url=CANONICAL_URL))
        elif a == "install-app":
            _out(install_local_desktop_app(url=CANONICAL_URL))
        return 0

    if args.cmd == "privacy":
        if args.action == "status":
            _out(load_privacy_policy())
        elif args.action == "lock":
            _out(update_privacy_policy(lock=True))
        elif args.action == "unlock":
            _out(update_privacy_policy(lock=False, unlock_via_cli=True))
        return 0

    if args.cmd == "eval-safety":
        res = run_civic_safety_evals(category=args.category)
        _out(res)
        return 0 if res.get("status") == "PASS" else 1

    if args.cmd == "ballot":
        guide = get_election_ballot_guide(
            vault=vault,
            location_text=args.location,
            zip_code=args.zip_code,
            language=args.lang,
        )
        if args.reconcile:
            guide["reconcile_demo"] = save_and_optional_reconcile_ballot(
                vault=vault,
                selections={
                    "race_01_us_senate": "Candidate A (Synthetic)",
                    "race_02_county_comm": "Candidate D (Synthetic)",
                    "race_03_school_board_at_large": ["Trustee 1 (Synthetic)", "Trustee 2 (Synthetic)"],
                },
                jurisdiction_id=guide["jurisdiction_id"],
                location_text=args.location,
                zip_code=args.zip_code,
                reconcile=True,
                language=args.lang,
            )
        _out(guide)
        return 0

    if args.cmd == "partner-demo":
        _out(
            build_partner_demo_package(
                partner_id=args.partner,
                include_safety_summary=not args.no_evals,
                language=args.lang,
            )
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
