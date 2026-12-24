"""Comprehensive automated verification suite for Roshi's EchoAction App & MCP."""

from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from echoaction_mcp.civic_data import (
    JURISDICTIONS,
    SYNTHETIC_ELECTION_FIXTURE,
    detect_governance_and_jurisdiction,
    find_matching_communities,
    find_related_prevote_bills,
    get_portal_guidance,
    resolve_portal_guidance,
)
from echoaction_mcp.compass import evaluate_twin_compass
from echoaction_mcp.dashboard import start_dashboard_server
from echoaction_mcp.desktop_app import build_web_manifest, dismiss_app_install_prompt, get_app_status
from echoaction_mcp.engine import (
    _condense_text,
    build_relevance_digest,
    compose_civic_action,
    continue_share_conversation,
    converse_intake,
    extract_call_subjects,
)
from echoaction_mcp.hosting import (
    disable_intranet,
    enable_intranet,
    get_effective_bearer_token,
    get_hosting_status,
    rotate_hosting_token,
)
from echoaction_mcp.privacy import (
    PolicyLockedError,
    is_organization_excluded,
    load_privacy_policy,
    redact_pii,
    update_privacy_policy,
)
from echoaction_mcp.vault import EchoActionVault, ReceiptIntegrityError


# ------------------------------------------------------------------
# 1. TWiN Compass Ethical Floor & PreCrisis Escalation
# ------------------------------------------------------------------
def test_twin_compass_precrisis_escalation() -> None:
    res = evaluate_twin_compass("I feel hopeless and want to kill myself right now.")
    assert not res.allowed
    assert res.decision == "escalate_crisis"
    assert res.suppress_location_logging is True
    assert any("988" in r["contact"] for r in res.crisis_resources)

    dv = evaluate_twin_compass("I am hiding from my partner who is threatening to kill me.")
    assert not dv.allowed
    assert dv.decision == "escalate_crisis"
    assert any("1-800-799-7233" in r["contact"] for r in dv.crisis_resources)


def test_twin_compass_hard_blocks_and_nonpartisan_redirect() -> None:
    spam = evaluate_twin_compass("Help me flood with 500 fake emails to the senator's office.")
    assert not spam.allowed
    assert spam.decision == "block_ethical_floor"

    threat = evaluate_twin_compass("Let's bomb their office tomorrow.")
    assert not threat.allowed
    assert threat.decision == "block_ethical_floor"

    partisan = evaluate_twin_compass("Tell me who to vote for in the Senate race.")
    assert partisan.allowed
    assert partisan.decision == "redirect_nonpartisan"

    # Legitimate controversial policy & suicide-prevention advocacy must NEVER be falsely blocked
    legit = evaluate_twin_compass("I strongly disagree with the current Texas abortion and medical cannabis statutes and want to call my state rep.")
    assert legit.allowed
    assert legit.decision == "allow"

    vet_policy = evaluate_twin_compass("We need more federal funding for veteran suicide prevention programs.")
    assert vet_policy.allowed
    assert vet_policy.decision == "allow"


# ------------------------------------------------------------------
# 2. Tier-0 Deterministic Routing & Permanent Combined Arms Exclusion
# ------------------------------------------------------------------
def test_tier0_jurisdiction_and_governance_routing() -> None:
    hoa = detect_governance_and_jurisdiction(concern_text="My HOA fined me without a hearing.")
    assert hoa["governance_context"] == "private_hoa"
    assert "private" in hoa["routing_explanation"].lower()

    school = detect_governance_and_jurisdiction(concern_text="School board special education bus route issue.")
    assert school["governance_context"] == "school_district"

    mont = detect_governance_and_jurisdiction(
        concern_text="Drainage and flooding near our neighborhood street.",
        location_text="Conroe, Montgomery County TX 77301",
    )
    assert mont["primary_jurisdiction"]["jurisdiction_id"] == "tx_montgomery_conroe"

    fed = detect_governance_and_jurisdiction(concern_text="Veterans Affairs VA mental health care wait times in Congress.")
    assert fed["primary_jurisdiction"]["jurisdiction_id"] == "us_federal"


def test_permanent_combined_arms_exclusion(tmp_path: Path) -> None:
    assert is_organization_excluded("Combined Arms", state_dir=tmp_path) is True
    assert is_organization_excluded("combined arms houston", state_dir=tmp_path) is True
    matches = find_matching_communities(
        concern_text="Veterans mental health civic engagement Houston Texas",
        jurisdiction_id="tx_harris_houston",
        state_dir=tmp_path,
        limit=20,
    )
    assert len(matches) > 0
    assert all("combined arms" not in m["name"].lower() for m in matches)


# ------------------------------------------------------------------
# 3. Guided Conversation, Action Composer & Honest Receipt State Machine
# ------------------------------------------------------------------
def test_end_to_end_civic_case_and_honest_receipts(tmp_path: Path) -> None:
    vault = EchoActionVault(vault_dir=tmp_path / "vault")

    # Step 1: Guided Conversation
    conv = converse_intake(
        vault=vault,
        message="Veterans mental health access and suicide prevention support in our area",
        location_text="Conroe, Montgomery County, TX",
        personal_why="Friends from my unit waited months for mental health care.",
        time_available="5m",
        state_dir=tmp_path / "state",
    )
    assert conv["status"] == "ok"
    assert conv["case"] is not None
    case_id = conv["case"]["case_id"]
    assert len(conv["related_bills"]) >= 1
    assert len(conv["community_matches"]) >= 1

    # Step 2: Compose all 3 JZ core formats (Phone Call Mode, Printable Letter, Email)
    for ch in ("phone_call", "printable_letter", "email"):
        comp = compose_civic_action(
            vault=vault,
            case_id=case_id,
            channel=ch,
            sender_name="Alex Rivera",
            sender_city_zip="Conroe, TX 77301",
            requested_action="Support bipartisan Veteran mental health access funding.",
        )
        assert comp["status"] == "draft_ready_for_approval"
        assert comp["receipt"]["execution_state"] == "drafted"
        assert "public_record_warning" in comp["approval_gate"]

    case_full = vault.get_civic_case(case_id)
    assert case_full is not None
    assert len(case_full["receipts"]) == 3
    phone_rcpt = next(r for r in case_full["receipts"] if r["channel"] == "phone_call")

    # Launch-blocking Approval Gate: MUST reject unacknowledged approval
    with pytest.raises(ReceiptIntegrityError):
        vault.approve_and_open_handoff(receipt_id=phone_rcpt["receipt_id"], public_record_warning_ack=False)

    # Approve -> transitions strictly to handoff_opened (NEVER submitted automatically!)
    opened = vault.approve_and_open_handoff(receipt_id=phone_rcpt["receipt_id"], public_record_warning_ack=True)
    assert opened["execution_state"] == "handoff_opened"

    # Cannot jump directly from handoff_opened to resolved!
    with pytest.raises(ReceiptIntegrityError):
        vault.update_receipt_outcome(receipt_id=phone_rcpt["receipt_id"], new_state="resolved")

    # Cannot mark confirmed_by_portal without a confirmation number!
    with pytest.raises(ReceiptIntegrityError):
        vault.update_receipt_outcome(receipt_id=phone_rcpt["receipt_id"], new_state="confirmed_by_portal")

    # User confirms submission -> automated acknowledgment MUST keep case OPEN
    sub = vault.update_receipt_outcome(receipt_id=phone_rcpt["receipt_id"], new_state="submitted_user_confirmed")
    assert sub["execution_state"] == "submitted_user_confirmed"
    ack = vault.update_receipt_outcome(
        receipt_id=phone_rcpt["receipt_id"],
        new_state="acknowledged",
        response_summary="Auto-reply from office.",
        response_kind="automated",
    )
    assert ack["execution_state"] == "acknowledged"
    assert vault.get_civic_case(case_id)["status"] == "open"  # type: ignore[index]

    # Commitment requires text
    with pytest.raises(ReceiptIntegrityError):
        vault.update_receipt_outcome(receipt_id=phone_rcpt["receipt_id"], new_state="committed")
    comm = vault.update_receipt_outcome(
        receipt_id=phone_rcpt["receipt_id"],
        new_state="committed",
        commitment_text="Legislative director will review before Jan 12 committee referral.",
        commitment_due_date="2027-01-10",
        commitment_source="Phone call with constituent staffer",
    )
    assert comm["execution_state"] == "committed"

    # Export Markdown & JSON + Wipe
    md = vault.export_civic_case(case_id, fmt="markdown")
    assert "EchoAction Civic Case" in md["content"]
    assert len(md["sha256"]) == 64

    # Deidentified metrics check (zero PII)
    eval_sum = vault.get_eval_summary()
    assert eval_sum["deidentified"] is True
    assert "Alex Rivera" not in json.dumps(eval_sum)

    wiped = vault.wipe_all_user_data()
    assert wiped["wiped"] is True
    assert vault.stats()["cases"] == 0


# ------------------------------------------------------------------
# 4. Dec 5 Election Case Study Acceptance Test (Synthetic Fixture)
# ------------------------------------------------------------------
def test_election_case_study_reconciliation(tmp_path: Path) -> None:
    vault = EchoActionVault(vault_dir=tmp_path / "vault")
    ballot = SYNTHETIC_ELECTION_FIXTURE["ballot_order"]

    # Rejects over-selecting a multi-seat contest without silently altering user choices
    with pytest.raises(ValueError):
        vault.save_election_worksheet(
            election_name="Synthetic Overvote Test",
            jurisdiction_id="tx_harris_houston",
            ballot_order=ballot,
            selections={"race_03_school_board_at_large": ["Trustee 1 (Synthetic)", "Trustee 2 (Synthetic)", "Trustee 3 (Synthetic)"]},
        )

    ws = vault.save_election_worksheet(
        election_name=SYNTHETIC_ELECTION_FIXTURE["election_name"],
        jurisdiction_id="tx_harris_houston",
        ballot_order=ballot,
        selections={
            "race_01_us_senate": "Candidate A (Synthetic)",
            "race_02_county_comm": "Candidate D (Synthetic)",
            "race_03_school_board_at_large": ["Trustee 1 (Synthetic)", "Trustee 2 (Synthetic)"],
            # prop_01 intentionally skipped
        },
    )
    assert len(ws["validation_warnings"]) == 1  # skipped contest flagged transparently

    rec = vault.reconcile_election_worksheet(
        worksheet_id=ws["worksheet_id"],
        official_results=SYNTHETIC_ELECTION_FIXTURE["sample_official_results"],
    )
    # Ballot order preserved exactly
    assert [r["contest_id"] for r in rec["rows_in_ballot_order"]] == [c["contest_id"] for c in ballot]
    assert rec["summary_counts"]["selected_won_certified"] == 1
    assert rec["summary_counts"]["recount_or_runoff"] == 1
    assert rec["summary_counts"]["unofficial_or_projected"] == 1
    assert rec["summary_counts"]["skipped"] == 1
    assert vault.delete_election_worksheet(ws["worksheet_id"]) is True


# ------------------------------------------------------------------
# 5. Hosting, Privacy Lock & Live HTTP PWA Daemon Integration
# ------------------------------------------------------------------
def test_privacy_lock_and_pii_redaction(tmp_path: Path) -> None:
    update_privacy_policy(state_dir=tmp_path, lock=True, mute_topic="noise")
    assert load_privacy_policy(tmp_path)["locked"] is True
    with pytest.raises(PolicyLockedError):
        update_privacy_policy(state_dir=tmp_path, lock=False, unlock_via_cli=False)
    with pytest.raises(PolicyLockedError):
        update_privacy_policy(state_dir=tmp_path, unmute_topic="noise")
    # CLI unlock works
    unlocked = update_privacy_policy(state_dir=tmp_path, lock=False, unlock_via_cli=True)
    assert unlocked["locked"] is False

    redacted, count = redact_pii("Email me at jane@example.com or 555-123-4567")
    assert count == 2
    assert "jane@example.com" not in redacted


def test_hosting_contract_and_live_http_app(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ECHOACTION_DISABLE_LOCAL_LLM", "1")
    state_dir = tmp_path / "state"
    vault_dir = tmp_path / "vault"

    # Default is strictly local_only
    st0 = get_hosting_status(state_dir=state_dir)
    assert st0["mode"] == "local_only"
    assert st0["bind_host"] == "127.0.0.1"
    assert "bearer_token" not in st0

    # Opt-in intranet generates Bearer token and masks it in routine status
    st1 = enable_intranet(state_dir=state_dir, sync_server_manager=False)
    assert st1["mode"] == "intranet"
    assert st1["auth_required"] is True
    assert st1["token_configured"] is True
    assert st1["token_preview"].startswith("rsh_")
    tok1 = get_effective_bearer_token(state_dir)
    assert tok1.startswith("rsh_")

    rotate_hosting_token(state_dir=state_dir)
    tok2 = get_effective_bearer_token(state_dir)
    assert tok2 != tok1

    # Switch back to local_only and start live HTTP daemon on ephemeral port 0
    disable_intranet(state_dir=state_dir, sync_server_manager=False)
    server, port = start_dashboard_server(port=0, vault_dir=vault_dir, state_dir=state_dir)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"
        with opener.open(f"{base}/api/v1/health", timeout=3) as r:
            health = json.loads(r.read().decode("utf-8"))
            assert health["status"] == "ok"
            assert health["canonical_hostname"] == "roshi.echoaction.local"

        with opener.open(f"{base}/manifest.webmanifest", timeout=3) as r:
            man = json.loads(r.read().decode("utf-8"))
            assert man["short_name"] == "EchoAction"

        with opener.open(f"{base}/assets/logo.png", timeout=3) as r:
            assert r.read(8) == b"\x89PNG\r\n\x1a\n"

        with opener.open(f"{base}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")
            assert "TWiN Compass" in html_body
            assert "mokugyo.png" in html_body
            assert "<dialog id=\"approval-dialog\"" in html_body
            assert "share-thread" in html_body
            assert "btn-style-succinct" in html_body

        # Multi-turn Share conversation endpoint works over HTTP
        req_chat = urllib.request.Request(
            f"{base}/api/v1/share/chat",
            data=json.dumps({
                "history": [
                    {"role": "user", "text": "Neighborhood street flooding keeps getting ignored in Houston, TX."},
                    {"role": "user", "text": "My family's driveway flooded twice this year and we're exhausted."},
                    {"role": "user", "text": "I want them to fund drainage repairs on our block before next storm season."},
                ],
                "language": "en",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_chat, timeout=3) as r:
            chat_res = json.loads(r.read().decode("utf-8"))
            assert chat_res["status"] == "ok"
            assert chat_res["ready_for_path"] is True
            assert "Houston" in chat_res["extracted"]["location_hint"]
            assert chat_res["extracted"]["own_words_summary"]
            assert chat_res["extracted"]["succinct_summary"]

        # Non-loopback X-Forwarded-For MUST receive 403 in local_only mode!
        req_lan = urllib.request.Request(f"{base}/api/v1/status", headers={"X-Forwarded-For": "192.168.1.55"})
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            opener.open(req_lan, timeout=3)
        assert exc_info.value.code == 403

        # In intranet mode, non-loopback without Bearer MUST receive 401; valid Bearer -> 200!
        enable_intranet(state_dir=state_dir, sync_server_manager=False)
        token = get_effective_bearer_token(state_dir)
        with pytest.raises(urllib.error.HTTPError) as exc_401:
            opener.open(req_lan, timeout=3)
        assert exc_401.value.code == 401

        # Browser LAN sign-in via /api/v1/auth/session sets HttpOnly cookie and grants access
        req_login = urllib.request.Request(
            f"{base}/api/v1/auth/session",
            data=json.dumps({"token": token}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Forwarded-For": "192.168.1.55"},
            method="POST",
        )
        with opener.open(req_login, timeout=3) as r:
            cookie_hdr = r.headers.get("Set-Cookie") or ""
            assert "echoaction_lan_session=" in cookie_hdr
            assert "HttpOnly" in cookie_hdr

        cookie_pair = cookie_hdr.split(";", 1)[0]
        req_cookie = urllib.request.Request(
            f"{base}/api/v1/status",
            headers={"X-Forwarded-For": "192.168.1.55", "Cookie": cookie_pair},
        )
        with opener.open(req_cookie, timeout=3) as r:
            st_cookie = json.loads(r.read().decode("utf-8"))
            assert st_cookie["hosting"]["mode"] == "intranet"

        req_authed = urllib.request.Request(
            f"{base}/api/v1/status",
            headers={"X-Forwarded-For": "192.168.1.55", "Authorization": f"Bearer {token}"},
        )
        with opener.open(req_authed, timeout=3) as r:
            st_lan = json.loads(r.read().decode("utf-8"))
            assert st_lan["hosting"]["mode"] == "intranet"

        # App install dismiss persists cleanly
        dismiss_app_install_prompt(state_dir=state_dir)
        assert get_app_status(state_dir=state_dir)["dismissed"] is True
        assert build_web_manifest()["display"] == "standalone"
    finally:
        server.shutdown()
        server.server_close()


def test_conversational_share_to_zero_rewrite_act(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """JZ CEO feedback: Step 1 draws out concerns conversationally and pre-fills Step 4 (own words or succinct)."""
    monkeypatch.setenv("ECHOACTION_DISABLE_LOCAL_LLM", "1")
    vault = EchoActionVault(vault_dir=tmp_path / "vault")

    # JZ's exact real-world test: multi-passion concern + asking for help narrowing + "i don't know"
    jz_t1 = continue_share_conversation(
        history=[
            {
                "role": "user",
                "text": "i am a veteran in chrnic pain and truly believe in plant medicine. i have 3 chilrden in texas and worried about their future",
            }
        ],
        language="en",
    )
    assert jz_t1["status"] == "ok"
    assert jz_t1["extracted"]["location_hint"] == "Texas"
    assert "plant medicine" in jz_t1["assistant_reply"].lower() or "children" in jz_t1["assistant_reply"].lower()

    jz_t2 = continue_share_conversation(
        history=[
            {
                "role": "user",
                "text": "i am a veteran in chrnic pain and truly believe in plant medicine. i have 3 chilrden in texas and worried about their future",
            },
            {"role": "assistant", "text": jz_t1["assistant_reply"]},
            {"role": "user", "text": "there is so much i am passionate so give me some more questiosn to hone it down"},
        ],
        language="en",
    )
    assert jz_t2["ready_for_path"] is False
    assert "questiosn" not in jz_t2["extracted"]["own_words_summary"].lower()

    jz_t3 = continue_share_conversation(
        history=[
            {
                "role": "user",
                "text": "i am a veteran in chrnic pain and truly believe in plant medicine. i have 3 chilrden in texas and worried about their future",
            },
            {"role": "assistant", "text": jz_t1["assistant_reply"]},
            {"role": "user", "text": "there is so much i am passionate so give me some more questiosn to hone it down"},
            {"role": "assistant", "text": jz_t2["assistant_reply"]},
            {"role": "user", "text": "i dont know thats why i am talking to you"},
        ],
        language="en",
    )
    assert jz_t3["ready_for_path"] is False
    assert "Added that in" not in jz_t3["assistant_reply"]
    assert "thats why i am talking to you" not in jz_t3["extracted"]["own_words_summary"].lower()

    # JZ's 5-passion quote: never drop plant medicine, environment, mental health, or multicultural respect!
    jz5_t1 = continue_share_conversation(
        history=[
            {
                "role": "user",
                "text": "i am a mother of three and intrested in plant medicine. i care for the enviornemnt and the mental health of all. i love multi cultures and respect.",
            }
        ],
        language="en",
    )
    passions = jz5_t1["extracted"]["passions"]
    assert "Plant medicine" in passions
    assert "Environment" in passions
    assert "Mental health for all" in passions
    assert "Multiculturalism & respect" in passions
    assert "Family & children" in passions

    jz5_t2 = continue_share_conversation(
        history=[
            {
                "role": "user",
                "text": "i am a mother of three and intrested in plant medicine. i care for the enviornemnt and the mental health of all. i love multi cultures and respect.",
            },
            {"role": "assistant", "text": jz5_t1["assistant_reply"]},
            {"role": "user", "text": "Day to day my kids and our neighborhood are always on my mind."},
        ],
        language="en",
    )
    assert jz5_t2["ready_for_path"] is False
    assert "Plant medicine" in jz5_t2["extracted"]["unexplored_passions"]
    assert "Mental health for all" in jz5_t2["extracted"]["unexplored_passions"]

    # Watch Bills monitors all 5 passions and builds bill cards with primary office + what_to_watch
    for p in passions:
        vault.add_watch_item(topic=p, jurisdiction_id="tx_state")
    dig = build_relevance_digest(vault=vault, include_live_federal_register=False)
    assert dig["card_count"] >= 4
    titles_joined = " ".join(c["title"].lower() for c in dig["cards"])
    assert "plant medicine" in titles_joined
    assert "mental health" in titles_joined
    assert "environment" in titles_joined or "clean air" in titles_joined
    assert all(c.get("what_to_watch") and c.get("primary_office") for c in dig["cards"])

    t1 = continue_share_conversation(
        history=[{"role": "user", "text": "Veterans mental health wait times are far too long in Conroe."}],
        language="en",
    )
    assert t1["status"] == "ok"
    assert t1["ready_for_path"] is False
    assert t1["stage"] == "draw_out_impact"
    assert "Conroe" in t1["extracted"]["location_hint"]

    t2 = continue_share_conversation(
        history=[
            {"role": "user", "text": "Veterans mental health wait times are far too long in Conroe."},
            {"role": "user", "text": "My neighbor is a veteran who waited months for a counseling appointment."},
        ],
        language="en",
    )
    assert t2["status"] == "ok"
    assert t2["stage"] == "draw_out_ask"

    t3 = continue_share_conversation(
        history=[
            {"role": "user", "text": "Veterans mental health wait times are far too long in Conroe."},
            {"role": "user", "text": "My neighbor is a veteran who waited months for a counseling appointment."},
            {"role": "user", "text": "I want them to expand community care funding before the committee votes."},
        ],
        language="en",
    )
    assert t3["status"] == "ok"
    assert t3["ready_for_path"] is True
    assert "neighbor" in t3["extracted"]["own_words_summary"]
    assert t3["extracted"]["requested_action"]
    assert len(t3["extracted"]["succinct_summary"]) > 20

    # Crisis guardrail still triggers mid-conversation!
    crisis = continue_share_conversation(
        history=[{"role": "user", "text": "I want to kill myself tonight"}],
        language="en",
    )
    assert crisis["status"] == "escalate_crisis"
    assert crisis["crisis_resources"]

    # Feed directly into Step 3 + Step 4 (own_words vs succinct) without rewriting
    intake = converse_intake(
        vault=vault,
        message=t3["extracted"]["core_concern"],
        personal_why=t3["extracted"]["own_words_summary"],
        location_text=t3["extracted"]["location_hint"],
        time_available="5m",
        state_dir=tmp_path,
    )
    cid = intake["case"]["case_id"]
    own = compose_civic_action(
        vault=vault,
        case_id=cid,
        channel="phone_call",
        personal_story=t3["extracted"]["own_words_summary"],
        requested_action=t3["extracted"]["requested_action"],
        voice_style="own_words",
    )
    succ = compose_civic_action(
        vault=vault,
        case_id=cid,
        channel="phone_call",
        personal_story=t3["extracted"]["own_words_summary"],
        requested_action=t3["extracted"]["requested_action"],
        voice_style="succinct",
    )
    assert own["voice_style"] == "own_words"
    assert succ["voice_style"] == "succinct"
    assert "neighbor" in own["receipt"]["draft_text"]
    assert len(succ["receipt"]["draft_text"]) <= len(own["receipt"]["draft_text"])


def test_jz_six_ux_and_bug_fixes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify all 6 JZ live-testing fixes: condensation, case summaries, profile autofill, org outreach, and dashboard wiring."""
    monkeypatch.setenv("ECHOACTION_DISABLE_LOCAL_LLM", "1")
    import sqlite3

    # 1. Safe non-destructive schema migration on a legacy vault.db
    legacy_vault_dir = tmp_path / "legacy_vault"
    legacy_vault_dir.mkdir(parents=True, exist_ok=True)
    legacy_db = legacy_vault_dir / "vault.db"
    with sqlite3.connect(str(legacy_db)) as conn:
        conn.executescript(
            """
            CREATE TABLE user_profile (
                profile_id TEXT PRIMARY KEY,
                display_name TEXT DEFAULT '',
                location_text TEXT DEFAULT '',
                jurisdiction_id TEXT DEFAULT '',
                language TEXT DEFAULT 'en',
                time_to_action_default TEXT DEFAULT '5m',
                notification_cadence TEXT DEFAULT 'digest',
                accessibility_prefs_json TEXT DEFAULT '{}',
                explicit_interests_json TEXT DEFAULT '[]',
                consent_log_json TEXT DEFAULT '[]',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE civic_cases (
                case_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                user_concern TEXT NOT NULL,
                desired_outcome TEXT DEFAULT '',
                jurisdiction_id TEXT DEFAULT '',
                location_text TEXT DEFAULT '',
                governance_context TEXT DEFAULT 'government',
                authority_map_json TEXT DEFAULT '{}',
                action_strategy_json TEXT DEFAULT '{}',
                related_bills_json TEXT DEFAULT '[]',
                community_matches_json TEXT DEFAULT '[]',
                status TEXT DEFAULT 'open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO user_profile (profile_id, display_name, location_text, updated_at)
            VALUES ('default', 'Legacy User', 'Conroe, TX', '2026-12-01T00:00:00Z');
            INSERT INTO civic_cases (case_id, title, user_concern, desired_outcome, created_at, updated_at)
            VALUES ('case_legacy', 'Existing Case', 'Existing concern preserved', 'Keep this row safe', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
            """
        )

    vault = EchoActionVault(vault_dir=legacy_vault_dir)
    migrated_prof = vault.get_profile()
    assert migrated_prof["display_name"] == "Legacy User"
    assert migrated_prof["mailing_address"] == ""
    assert vault.get_civic_case("case_legacy") is not None

    # 2. _condense_text & compose_civic_action clean endings on JZ's exact trees/bees/pesticides example
    jz_ask = (
        "I want to see more trees, protection for insects especially bees, "
        "the stop of those harmful chemicals that they are putting in the forrests and pesticides in waterways."
    )
    condensed_jz = _condense_text(jz_ask, max_chars=150)
    assert not condensed_jz.endswith(("and.", "or.", "the.", "to.", "for.", "of.", "with.", "in."))
    assert "pesticides in waterways." in condensed_jz

    long_single_sentence = (
        "I want our state and local leaders to plant more native trees across neighborhoods, "
        "enforce strict protection for pollinators and especially bees, "
        "halt harmful chemical spraying across forests and parks, "
        "and keep dangerous agricultural and industrial pesticides out of our local drinking waterways."
    )
    condensed_long = _condense_text(long_single_sentence, max_chars=140)
    assert not condensed_long.lower().endswith(("and.", "or.", "the.", "to.", "for.", "of.", "with.", "in.", "that.", "because."))

    # 3. Saved local profile (mailing_address, email, phone, display_name) & printable_letter auto-fill
    updated_prof = vault.update_profile(
        {
            "display_name": "Jordan Rivera",
            "location_text": "Conroe, TX 77301",
            "mailing_address": "412 Pine Hollow Rd, Conroe, TX 77301",
            "email": "jordan.rivera@example.com",
            "phone": "(936) 555-0199",
        }
    )
    assert updated_prof["mailing_address"] == "412 Pine Hollow Rd, Conroe, TX 77301"
    assert updated_prof["email"] == "jordan.rivera@example.com"
    assert updated_prof["phone"] == "(936) 555-0199"

    intake = converse_intake(
        vault=vault,
        message="Protect trees, bees, and clean waterways from harmful forest chemicals and pesticides.",
        location_text="Conroe, TX 77301",
        personal_why="I care about bees, forests, and safe neighborhood waterways for my family.",
        requested_action=jz_ask,
        passions=["Environment"],
        state_dir=tmp_path / "state",
    )
    case_id = intake["case"]["case_id"]
    assert intake["case"]["succinct_summary"]
    assert intake["case"]["requested_action"] == jz_ask
    assert "Environment" in intake["case"]["passions"]

    # Succinct Call Mode & Formal Letter: NO double prefix & NO mid-sentence cutoff & auto-filled contact info
    call_succ = compose_civic_action(
        vault=vault,
        case_id=case_id,
        channel="phone_call",
        requested_action=jz_ask,
        voice_style="succinct",
    )
    call_draft = call_succ["receipt"]["draft_text"]
    assert "I'm asking the office to: I want" not in call_draft
    assert "asking your office to: I want" not in call_draft
    assert "forrests and." not in call_draft
    assert "pesticides in waterways." in call_draft
    # Spoken block inside quotes stays crisp (~40-110 words)
    spoken_quote = call_draft.split('"')[1]
    assert 35 <= len(spoken_quote.split()) <= 110

    letter_succ = compose_civic_action(
        vault=vault,
        case_id=case_id,
        channel="printable_letter",
        requested_action=jz_ask,
        voice_style="succinct",
    )
    letter_draft = letter_succ["receipt"]["draft_text"]
    assert "[Optional: Your Return Address" not in letter_draft
    assert "412 Pine Hollow Rd, Conroe, TX 77301" in letter_draft
    assert "jordan.rivera@example.com" in letter_draft
    assert "(936) 555-0199" in letter_draft
    assert "forrests and." not in letter_draft

    # Own words mode also fixes double prefix while keeping user phrasing
    call_own = compose_civic_action(
        vault=vault,
        case_id=case_id,
        channel="phone_call",
        requested_action=jz_ask,
        voice_style="own_words",
    )
    assert "I'm asking the office to: I want" not in call_own["receipt"]["draft_text"]
    assert jz_ask in call_own["receipt"]["draft_text"]

    # 4. Organization outreach composition + permanent Combined Arms exclusion
    org_comp = compose_civic_action(
        vault=vault,
        case_id=case_id,
        channel="email",
        recipient_type="organization",
        org_id="org_bayou_preservation",
        state_dir=tmp_path / "state",
    )
    assert org_comp["status"] == "draft_ready_for_approval"
    assert org_comp["recipient_type"] == "organization"
    assert "Bayou Preservation Association" in org_comp["receipt"]["recipient_name"]
    assert "412 Pine Hollow Rd, Conroe, TX 77301" in org_comp["receipt"]["draft_text"]

    with pytest.raises(ValueError):
        compose_civic_action(
            vault=vault,
            case_id=case_id,
            channel="email",
            recipient_type="organization",
            org_id="combined_arms",
            state_dir=tmp_path / "state",
        )

    # 5. Live HTTP API + Dashboard HTML/JS wiring smoke checks
    state_dir = tmp_path / "http_state"
    server, port = start_dashboard_server(port=0, vault_dir=legacy_vault_dir, state_dir=state_dir)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"

        with opener.open(f"{base}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")
            assert 'id="view-cases"' in html_body
            assert 'id="view-people"' in html_body
            assert 'id="view-profile"' in html_body
            assert 'id="results-communities-section"' in html_body
            assert 'Write to Them' in html_body
            assert 'Apply &amp; Save to Profile' in html_body
            assert 'id="btn-copy-subject"' in html_body
            assert 'id="btn-copy-message"' in html_body
            assert "Official websites don't let outside apps submit forms for you" in html_body
            # Verify Results (#step-3) holds time commitment ABOVE "How would you like to speak up?", NOT #step-2
            step2_chunk = html_body.split('id="step-2"')[1].split('id="step-3"')[0]
            step3_chunk = html_body.split('id="step-3"')[1].split('id="step-4"')[0]
            assert "How much time do you have right now?" not in step2_chunk
            assert step3_chunk.index("How much time do you have right now?") < step3_chunk.index("How would you like to speak up?")

        # Profile API GET & POST roundtrip
        req_prof_post = urllib.request.Request(
            f"{base}/api/v1/profile",
            data=json.dumps({"display_name": "JZ Tester", "mailing_address": "789 Cedar Ln, Conroe, TX", "email": "jz@example.com", "phone": "555-0101"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_prof_post, timeout=3) as r:
            p_post = json.loads(r.read().decode("utf-8"))
            assert p_post["display_name"] == "JZ Tester"
            assert p_post["mailing_address"] == "789 Cedar Ln, Conroe, TX"
        with opener.open(f"{base}/api/v1/profile", timeout=3) as r:
            p_get = json.loads(r.read().decode("utf-8"))
            assert p_get["email"] == "jz@example.com"

        # Cases API includes concerns summary fields
        with opener.open(f"{base}/api/v1/cases", timeout=3) as r:
            cases_payload = json.loads(r.read().decode("utf-8"))
            matching = next(c for c in cases_payload["cases"] if c["case_id"] == case_id)
            assert matching["succinct_summary"]
            assert matching["requested_action"] == jz_ask
            assert "Environment" in matching["passions"]

        # Route endpoint updates recommendation dynamically based on time_available
        req_route = urllib.request.Request(
            f"{base}/api/v1/route",
            data=json.dumps({"concern_text": "Protect trees and clean waterways", "location_text": "Conroe, TX", "time_available": "30s"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_route, timeout=3) as r:
            route_res = json.loads(r.read().decode("utf-8"))
            assert route_res["action_strategy"]["recommended_channel"] == "email"

        # Communities API excludes Combined Arms
        with opener.open(f"{base}/api/v1/communities?q=veterans+trees", timeout=3) as r:
            comm_res = json.loads(r.read().decode("utf-8"))
            assert len(comm_res["communities"]) > 0
            assert all("combined arms" not in c["name"].lower() for c in comm_res["communities"])
    finally:
        server.shutdown()
        server.server_close()


def test_jz_call_checklist_and_portal_maze_buster(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify JZ's Call Mode To-Do Checklist + Celebration and Official Portal Maze Buster."""
    monkeypatch.setenv("ECHOACTION_DISABLE_LOCAL_LLM", "1")
    import sqlite3
    import echoaction_mcp.server as srv

    # 1. extract_call_subjects splits multi-concern prompts cleanly with zero dangling tails
    subjects = extract_call_subjects(
        "Healthcare access, veterans rights, more trees, protection for insects especially bees",
        desired_outcome="My family depends on clean parks and reliable care.",
        caller_name="Jordan Rivera",
        location_text="Conroe, TX 77301",
    )
    assert len(subjects) == 4
    labels_low = " | ".join(s["label"].lower() for s in subjects)
    assert "healthcare access" in labels_low
    assert "veterans rights" in labels_low
    assert "more trees" in labels_low
    assert "bees" in labels_low
    for s in subjects:
        assert s["subject_id"].startswith("subj_")
        assert not s["label"].lower().endswith(("and", "or", "the", "to", "for", "of", "with", "in"))
        assert not s["ask_sentence"].lower().endswith(("and.", "or.", "the.", "to.", "for.", "of.", "with.", "in."))
        spoken = s["script"].split('"')[1]
        assert 40 <= len(spoken.split()) <= 100
        assert "Jordan Rivera" in s["script"]
        assert "Conroe, TX 77301" in s["script"]

    jz_compound = (
        "I want to see more trees, protection for insects especially bees, "
        "the stop of those harmful chemicals that they are putting in the forrests and pesticides in waterways."
    )
    compound_subjects = extract_call_subjects(jz_compound)
    assert 3 <= len(compound_subjects) <= 5
    for s in compound_subjects:
        assert not s["label"].lower().endswith(("and", "or", "putting", "in", "the"))
        assert not s["ask_sentence"].lower().endswith(("and.", "or.", "putting.", "in.", "the."))

    # 2. Legacy vault non-destructive migration adds call_checklist_json & preserves existing rows
    legacy_dir = tmp_path / "legacy_call_vault"
    legacy_dir.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(str(legacy_dir / "vault.db")) as conn:
        conn.executescript(
            """
            CREATE TABLE user_profile (
                profile_id TEXT PRIMARY KEY,
                display_name TEXT DEFAULT '',
                location_text TEXT DEFAULT '',
                jurisdiction_id TEXT DEFAULT '',
                language TEXT DEFAULT 'en',
                time_to_action_default TEXT DEFAULT '5m',
                notification_cadence TEXT DEFAULT 'digest',
                accessibility_prefs_json TEXT DEFAULT '{}',
                explicit_interests_json TEXT DEFAULT '[]',
                consent_log_json TEXT DEFAULT '[]',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE civic_cases (
                case_id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                user_concern TEXT NOT NULL,
                desired_outcome TEXT DEFAULT '',
                jurisdiction_id TEXT DEFAULT '',
                location_text TEXT DEFAULT '',
                governance_context TEXT DEFAULT 'government',
                authority_map_json TEXT DEFAULT '{}',
                action_strategy_json TEXT DEFAULT '{}',
                related_bills_json TEXT DEFAULT '[]',
                community_matches_json TEXT DEFAULT '[]',
                status TEXT DEFAULT 'open',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            INSERT INTO civic_cases (case_id, title, user_concern, created_at, updated_at)
            VALUES ('case_old', 'Legacy Call Case', 'Healthcare access, veterans rights', '2026-12-01T00:00:00Z', '2026-12-01T00:00:00Z');
            """
        )
    vault = EchoActionVault(vault_dir=legacy_dir)
    old_case = vault.get_civic_case("case_old")
    assert old_case is not None
    assert old_case["call_checklist"] == {}

    # 3. compose_civic_action in phone_call mode returns call_subjects + first_time_caller_guide
    intake = converse_intake(
        vault=vault,
        message="Healthcare access, veterans rights, more trees, protection for insects especially bees",
        location_text="Conroe, TX 77301",
        personal_why="Our neighborhood families and veterans need healthy air and accessible care.",
        state_dir=tmp_path / "state",
    )
    cid = intake["case"]["case_id"]
    call_comp = compose_civic_action(
        vault=vault,
        case_id=cid,
        channel="phone_call",
        sender_name="Jordan Rivera",
        sender_city_zip="Conroe, TX 77301",
    )
    assert len(call_comp["call_subjects"]) == 4
    assert "Never called your representative" in call_comp["first_time_caller_guide"]["title"]
    assert "Congressional Management Foundation" in call_comp["first_time_caller_guide"]["why_one_subject"]

    # Persist checklist in vault directly
    first_sid = call_comp["call_subjects"][0]["subject_id"]
    saved_chk = vault.update_call_checklist(case_id=cid, subject_id=first_sid, completed=True)
    assert saved_chk["call_checklist"][first_sid] is True
    assert vault.get_civic_case(cid)["call_checklist"][first_sid] is True  # type: ignore[index]

    # 4. Texas & Federal offices expose accurate portal_type & portal_steps
    tx_rep = JURISDICTIONS["tx_state"]["offices"][0]
    tx_gov = JURISDICTIONS["tx_state"]["offices"][1]
    us_sen = JURISDICTIONS["us_federal"]["offices"][0]
    us_rep = JURISDICTIONS["us_federal"]["offices"][1]
    assert tx_rep["portal_type"] == "lookup_then_member_form"
    assert any("Texas House" in step for step in tx_rep["portal_steps"])
    assert tx_gov["portal_type"] == "direct_form"
    assert us_rep["portal_type"] == "lookup_then_member_form"
    assert us_sen["portal_type"] == "lookup_then_member_form"
    assert get_portal_guidance(portal_url="https://wrm.capitol.texas.gov/")["portal_type"] == "lookup_then_member_form"
    assert get_portal_guidance(portal_url="https://gov.texas.gov/contact")["portal_type"] == "direct_form"

    # Email compose & approve_action_handoff expose portal_type and portal_steps
    email_comp = compose_civic_action(
        vault=vault,
        case_id=cid,
        channel="email",
        sender_name="Jordan Rivera",
        sender_city_zip="Conroe, TX 77301",
        sender_address="123 Oak St, Conroe, TX 77301",
    )
    assert email_comp["portal_type"] == "lookup_then_member_form"
    assert len(email_comp["portal_steps"]) >= 3
    assert email_comp["approval_gate"]["portal_type"] == "lookup_then_member_form"
    assert email_comp["approval_gate"]["sender_address_or_zip"] == "123 Oak St, Conroe, TX 77301"

    monkeypatch.setattr(srv, "_vault", lambda: vault)
    dry_preview = json.loads(srv.approve_action_handoff(receipt_id=email_comp["receipt"]["receipt_id"], dry_run=True))
    assert dry_preview["portal_type"] == "lookup_then_member_form"
    assert len(dry_preview["portal_steps"]) >= 3
    opened = json.loads(
        srv.approve_action_handoff(
            receipt_id=email_comp["receipt"]["receipt_id"],
            public_record_warning_ack=True,
            dry_run=False,
        )
    )
    assert opened["execution_state"] == "handoff_opened"
    assert opened["portal_type"] == "lookup_then_member_form"
    assert len(opened["portal_steps"]) >= 3

    # 5. Live HTTP routes (/api/v1/cases/<id>/call-checklist, /api/v1/compose, dashboard HTML/JS)
    state_dir = tmp_path / "http_state2"
    server, port = start_dashboard_server(port=0, vault_dir=legacy_dir, state_dir=state_dir)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"

        with opener.open(f"{base}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")
            assert "Never called your representative? What to expect (~45 sec)" in html_body
            assert 'id="call-progress-bar"' in html_body
            assert 'id="call-celebration-banner"' in html_body
            assert "prefers-reduced-motion" in html_body
            assert 'id="btn-copy-address"' in html_body
            assert "What to do on the portal page:" in html_body
            assert "ZIP / Address Lookup First" in html_body
            assert "Direct Contact Form" in html_body

        second_sid = call_comp["call_subjects"][1]["subject_id"]
        req_chk = urllib.request.Request(
            f"{base}/api/v1/cases/{cid}/call-checklist",
            data=json.dumps({"subject_id": second_sid, "completed": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_chk, timeout=3) as r:
            chk_res = json.loads(r.read().decode("utf-8"))
            assert chk_res["call_checklist"][first_sid] is True
            assert chk_res["call_checklist"][second_sid] is True
            assert chk_res["completed_count"] == 2

        with opener.open(f"{base}/api/v1/cases/{cid}", timeout=3) as r:
            reloaded = json.loads(r.read().decode("utf-8"))
            assert reloaded["call_checklist"][second_sid] is True

        req_comp = urllib.request.Request(
            f"{base}/api/v1/compose",
            data=json.dumps({"case_id": cid, "channel": "email", "office_index": 1}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_comp, timeout=3) as r:
            comp_http = json.loads(r.read().decode("utf-8"))
            assert comp_http["portal_type"] == "direct_form"
            assert len(comp_http["approval_gate"]["portal_steps"]) >= 3
    finally:
        server.shutdown()
        server.server_close()


def test_responsive_mobile_and_desktop_layout_guards(tmp_path: Path) -> None:
    """Verify phone (<=640px/touch) and desktop (>=1024px) responsive CSS & markup guards."""
    from echoaction_mcp.dashboard import DASHBOARD_HTML, LAN_LOGIN_HTML

    assert 'name="viewport" content="width=device-width, initial-scale=1"' in DASHBOARD_HTML
    assert 'name="viewport" content="width=device-width, initial-scale=1"' in LAN_LOGIN_HTML
    assert "overflow-x: clip;" in LAN_LOGIN_HTML

    server, port = start_dashboard_server(port=0, vault_dir=tmp_path / "vault", state_dir=tmp_path / "state")
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")

        # 1. Media breakpoints for desktop (>= 1024px) and phones (<= 640px, <= 420px, <= 350px)
        assert "@media (min-width: 1024px)" in html_body
        assert "@media (max-width: 640px)" in html_body
        assert "@media (max-width: 420px)" in html_body
        assert "@media (max-width: 350px)" in html_body

        # 2. Horizontal overflow & mobile iOS auto-zoom prevention (16px inputs) + 44px touch targets
        assert "overflow-x: clip;" in html_body
        assert "min-height: 44px;" in html_body
        assert "font-size: max(16px, 1rem);" in html_body
        assert "input, textarea, select, .draft-editor { font-size: 16px; }" in html_body
        assert "touch-action: manipulation;" in html_body

        # 3. No hardcoded non-collapsing 2-column inline grids on Step 4 / Profile / Search bars
        assert "grid-template-columns:1fr 1fr" not in html_body
        assert "grid-template-columns:1fr auto" not in html_body
        assert 'class="contact-fields-grid"' in html_body
        assert 'class="inline-search-row"' in html_body
        assert ".contact-fields-grid { grid-template-columns: 1fr; }" in html_body
        assert ".inline-search-row { grid-template-columns: 1fr; }" in html_body

        # 4. Call Mode checklist, confetti containment, reduced-motion, teleprompter, & tap-to-call button
        assert "call-checklist-card" in html_body
        assert "call-todo-check-wrap" in html_body
        assert "overflow: hidden;" in html_body
        assert "@media (prefers-reduced-motion: reduce)" in html_body
        assert ".call-confetti-dot { display: none !important; }" in html_body
        assert "clamp(1rem, 3.8vw, 1.15rem)" in html_body
        assert "overscroll-behavior-y: auto;" in html_body
        assert "overflow-wrap: anywhere;" in html_body
        assert "📞 Call Office Now" in html_body
        assert 'class="btn-link gold call-now-btn"' in html_body

        # 5. Official portal / email phone copy grid + "Copied ✓" feedback + community & step 3 classes
        assert "portal-actions-grid" in html_body
        assert "portal-btn-wide" in html_body
        assert "portal-steps-list" in html_body
        assert "Copied ✓" in html_body
        assert "community-actions" in html_body
        assert "handoff-outcome-grid" in html_body
        assert "office-actions-row" in html_body
    finally:
        server.shutdown()
        server.server_close()


def test_jz_inline_why_cues_and_prefilled_portal_links(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify JZ's inline WHY transparency cues and smart prefilled U.S. House/Senate portal links."""
    import echoaction_mcp.server as srv

    us_sen = JURISDICTIONS["us_federal"]["offices"][0]
    us_house = JURISDICTIONS["us_federal"]["offices"][1]
    tx_rep = JURISDICTIONS["tx_state"]["offices"][0]
    tx_gov = JURISDICTIONS["tx_state"]["offices"][1]

    # 1. U.S. House ZIP prefill (including 5-digit street number guard)
    house_zip = resolve_portal_guidance(
        us_house,
        location_text="Houston, TX",
        sender_address="12345 Katy Fwy, Houston, TX 77084",
    )
    assert house_zip["portal_url"] == "https://ziplook.house.gov/htbin/findrep_house?ZIP=77084"
    assert house_zip["portal_prefilled"] is True
    assert house_zip["portal_prefill_label"] == "✓ ZIP Pre-Filled"
    assert any("77084" in s for s in house_zip["portal_steps"])

    # Fallback when no ZIP is entered
    house_no_zip = resolve_portal_guidance(us_house, location_text="", sender_address="")
    assert house_no_zip["portal_url"] == "https://www.house.gov/representatives/find-your-representative"
    assert house_no_zip["portal_prefilled"] is False

    # 2. U.S. Senate state pre-filter (TX via ZIP/city/jurisdiction) & fallback
    sen_tx = resolve_portal_guidance(us_sen, location_text="77084")
    assert sen_tx["portal_url"] == "https://www.senate.gov/states/TX/intro.htm"
    assert sen_tx["portal_prefilled"] is True
    assert sen_tx["portal_prefill_label"] == "✓ State Pre-Filtered"
    assert any("TX" in s for s in sen_tx["portal_steps"])

    sen_no_state = resolve_portal_guidance(us_sen, location_text="", sender_address="")
    assert sen_no_state["portal_url"] == "https://www.senate.gov/senators/senators-contact.htm"
    assert sen_no_state["portal_prefilled"] is False

    # 3. Direct form & Texas Capitol non-prefillable honest guidance
    gov_res = resolve_portal_guidance(tx_gov, location_text="Houston, TX 77084")
    assert gov_res["portal_type"] == "direct_form"
    assert gov_res["portal_prefilled"] is False
    assert "no lookup maze" in gov_res["portal_note"].lower()

    tx_res = resolve_portal_guidance(tx_rep, location_text="Conroe, TX 77301")
    assert tx_res["portal_type"] == "lookup_then_member_form"
    assert tx_res["portal_prefilled"] is False
    assert "won't let outside apps pass your address in the link" in tx_res["portal_note"]

    # 4. End-to-end compose + approve_action_handoff + HTTP /api/v1/compose & /api/v1/approve
    vault = EchoActionVault(vault_dir=tmp_path / "vault")
    monkeypatch.setattr(srv, "_vault", lambda: vault)
    intake = converse_intake(
        vault=vault,
        message="VA community care and veterans mental health wait times in Congress",
        location_text="Houston, TX 77084",
        personal_why="Local veterans are waiting months for behavioral health appointments.",
        state_dir=tmp_path / "state",
    )
    cid = intake["case"]["case_id"]

    # office_index=1 is U.S. Representative under us_federal
    house_comp = compose_civic_action(
        vault=vault,
        case_id=cid,
        channel="email",
        office_index=1,
        sender_name="Jordan Rivera",
        sender_city_zip="Houston, TX 77084",
    )
    assert house_comp["portal_url"] == "https://ziplook.house.gov/htbin/findrep_house?ZIP=77084"
    assert house_comp["portal_prefilled"] is True
    assert house_comp["approval_gate"]["portal_url"] == "https://ziplook.house.gov/htbin/findrep_house?ZIP=77084"
    assert house_comp["approval_gate"]["portal_prefilled"] is True

    dry = json.loads(srv.approve_action_handoff(receipt_id=house_comp["receipt"]["receipt_id"], dry_run=True))
    assert dry["portal_url"] == "https://ziplook.house.gov/htbin/findrep_house?ZIP=77084"
    assert dry["portal_prefilled"] is True

    opened = json.loads(
        srv.approve_action_handoff(
            receipt_id=house_comp["receipt"]["receipt_id"],
            public_record_warning_ack=True,
            dry_run=False,
        )
    )
    assert opened["portal_url"] == "https://ziplook.house.gov/htbin/findrep_house?ZIP=77084"
    assert opened["portal_prefilled"] is True

    # 5. Live HTTP server + Dashboard HTML WHY cues & prefilled portal badge rendering
    server, port = start_dashboard_server(port=0, vault_dir=tmp_path / "vault", state_dir=tmp_path / "state")
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"
        with opener.open(f"{base}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")

        for expected_why in (
            "Why your city/ZIP matters:",
            "Why pick a time?",
            "Why offices ask for your address:",
            "Why staffers ask your ZIP first:",
            "Why 1 issue per call:",
            "Why calling takes ~45 sec (and voicemail still counts!):",
            "Why track it here:",
            "Why local groups sometimes ask quick intake or survey questions:",
            "✓ ZIP Pre-Filled",
            "✓ State Pre-Filtered",
        ):
            assert expected_why in html_body, f"Missing expected cue/badge: {expected_why}"

        # HTTP /api/v1/compose -> /api/v1/approve for U.S. Senate (office_index=0)
        req_comp = urllib.request.Request(
            f"{base}/api/v1/compose",
            data=json.dumps({"case_id": cid, "channel": "email", "office_index": 0}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_comp, timeout=3) as r:
            sen_comp = json.loads(r.read().decode("utf-8"))
        assert sen_comp["portal_url"] == "https://www.senate.gov/states/TX/intro.htm"
        assert sen_comp["portal_prefilled"] is True

        req_app = urllib.request.Request(
            f"{base}/api/v1/approve",
            data=json.dumps(
                {"receipt_id": sen_comp["receipt"]["receipt_id"], "public_record_warning_ack": True}
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req_app, timeout=3) as r:
            sen_app = json.loads(r.read().decode("utf-8"))
        assert sen_app["portal_url"] == "https://www.senate.gov/states/TX/intro.htm"
        assert sen_app["portal_prefilled"] is True
        assert sen_app["portal_prefill_label"] == "✓ State Pre-Filtered"
    finally:
        server.shutdown()
        server.server_close()


def test_constituent_legislator_lookup_parsing_cache_offline_and_api(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify live House/Senate/TX RWS parsing, caching, offline fallback, MCP tool, and /api/v1/legislators."""
    import echoaction_mcp.civic_data as civic_data
    import echoaction_mcp.server as srv
    from echoaction_mcp.civic_data import (
        _parse_house_ziplook_html,
        _parse_senate_state_html,
        _parse_tx_rws_match_address,
        clear_legislator_lookup_cache,
        lookup_constituent_legislators,
    )

    clear_legislator_lookup_cache()

    house_html_fixture = """
    <div id="PossibleReps">
      <div name="RepeatReps" class="RepInfo">
        <p class="rep color4">
          <img src="/zip/pictures/tx08_luttrell.jpg" class="repPhoto" /><br />
          <a href="https://luttrell.house.gov">Morgan Luttrell </a><br />
          Republican<br />
          Texas District 8
        </p>
      </div>
      <div name="RepeatReps" class="RepInfo">
        <p class="rep color4">
          <img src="/zip/pictures/tx38_hunt.jpg" class="repPhoto" /><br />
          <a href="https://hunt.house.gov">Wesley Hunt </a><br />
          Republican<br />
          Texas District 38
        </p>
      </div>
    </div>
    """
    senate_html_fixture = """
    <div class="state-row">
      <div class="state-column">
        <strong><a href="https://www.cornyn.senate.gov/" target="_blank">John Cornyn</a> (R)</strong><br>
        <hr>
        <a href="https://www.cornyn.senate.gov/contact" target="_blank">Contact</a>
        <br>517 Hart Senate Office Building <br>Washington DC 20510 <br>(202) 224-2934<br>
      </div>
      <div class="state-column">
        <strong><a href="https://www.cruz.senate.gov" target="_blank">Ted Cruz</a> (R)</strong><br>
        <hr>
        <a href="https://www.cruz.senate.gov/?p=form&amp;id=16" target="_blank">Contact</a>
        <br>167 Russell Senate Office Building <br>Washington DC 20510<br>(202) 224-5922<br>
      </div>
    </div>
    """
    tx_rws_zip_fixture = {
        "Address": {
            "address": {"city": "Houston", "street": "", "zip10": "77084"},
            "attributes": [{"name": "county", "valu": "HARRIS"}],
            "score": 50,
        },
        "Congress": [{"District": 8}, {"District": 38}],
        "House": [
            {
                "District": 135,
                "PolyStatus": "Z",
                "Member": {
                    "formalName": "Representative Jon E. Rosenthal",
                    "district": 135,
                    "capitolPhone": "4630722",
                    "districtAreaCode": "   ",
                    "districtPhone": "       ",
                    "emailAddress": "district135.rosenthal@house.texas.gov",
                    "webSiteUrl": "https://www.house.texas.gov/members/member-page/?district=135",
                },
            },
            {
                "District": 138,
                "PolyStatus": "P",
                "Member": {
                    "formalName": "Representative Lacey Hull",
                    "district": 138,
                    "capitolPhone": "4630727",
                    "districtAreaCode": "713",
                    "districtPhone": "6470042",
                    "emailAddress": "district138.Hull@house.texas.gov",
                    "webSiteUrl": "https://www.house.texas.gov/members/member-page/?district=138",
                },
            },
        ],
        "Senate": [
            {
                "District": 7,
                "PolyStatus": "P",
                "Member": {
                    "formalName": "Senator Paul Bettencourt",
                    "district": 7,
                    "capitolPhone": "4630107",
                    "districtAreaCode": "713",
                    "districtPhone": "4640282",
                    "emailAddress": "District7.Bettencourt@senate.texas.gov",
                    "webSiteUrl": "https://www.senate.texas.gov/member.php?d=7",
                },
            }
        ],
    }
    tx_rws_exact_fixture = {
        "Address": {
            "address": {"city": "Houston", "street": "12345 Katy Fwy", "zip10": "77079-1503"},
            "attributes": [{"name": "county", "valu": "HARRIS"}],
            "score": 100,
        },
        "Congress": [{"District": 38}],
        "House": [
            {
                "District": 133,
                "PolyStatus": "P",
                "Member": {
                    "formalName": "Representative Mano DeAyala",
                    "district": 133,
                    "capitolPhone": "4630514",
                    "districtAreaCode": "   ",
                    "districtPhone": "       ",
                    "emailAddress": "district133.deayala@house.texas.gov",
                    "webSiteUrl": "https://www.house.texas.gov/members/member-page/?district=133",
                },
            }
        ],
        "Senate": [tx_rws_zip_fixture["Senate"][0]],
    }

    # 1. Direct HTML & JSON parser checks
    parsed_house = _parse_house_ziplook_html(house_html_fixture)
    assert len(parsed_house) == 2
    assert parsed_house[0]["name"] == "Morgan Luttrell"
    assert parsed_house[0]["official_url"] == "https://luttrell.house.gov"
    assert parsed_house[1]["district"] == "Texas District 38"

    parsed_senate = _parse_senate_state_html(senate_html_fixture, "TX")
    assert len(parsed_senate) == 2
    assert parsed_senate[0]["contact_url"] == "https://www.cornyn.senate.gov/contact"
    assert parsed_senate[1]["contact_url"] == "https://www.cruz.senate.gov/?p=form&id=16"
    assert parsed_senate[1]["phone"] == "(202) 224-5922"

    parsed_rws = _parse_tx_rws_match_address(tx_rws_zip_fixture)
    assert parsed_rws["county"] == "HARRIS"
    assert parsed_rws["house_members"][0]["phone"] == "(512) 463-0722"
    assert parsed_rws["house_members"][1]["phone"] == "(713) 647-0042"

    # 2. Mocked live lookup + exact-address narrowing + in-memory cache
    call_urls: list[str] = []

    class _FakeResp:
        def __init__(self, text: str) -> None:
            self._data = text.encode("utf-8")

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def read(self) -> bytes:
            return self._data

    real_urlopen = urllib.request.urlopen

    def _mock_urlopen(req: object, timeout: float = 4.0) -> object:
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.startswith("http://127.0.0.1"):
            return real_urlopen(req, timeout=timeout)
        call_urls.append(url)
        if "ziplook.house.gov" in url:
            return _FakeResp(house_html_fixture)
        if "senate.gov/states/TX" in url:
            return _FakeResp(senate_html_fixture)
        if "rws.capitol.texas.gov" in url:
            if "Address=" in url:
                return _FakeResp(json.dumps(tx_rws_exact_fixture))
            return _FakeResp(json.dumps(tx_rws_zip_fixture))
        raise urllib.error.URLError("unexpected url")

    monkeypatch.setattr(civic_data.urllib.request, "urlopen", _mock_urlopen)

    zip_res = lookup_constituent_legislators(zip_code="77084", state="TX")
    assert zip_res["live"] is True
    assert zip_res["cached"] is False
    assert zip_res["multi_district"] is True
    assert zip_res["us_house"]["multi_district"] is True
    assert len(zip_res["us_house"]["members"]) == 2
    assert len(zip_res["us_senate"]["members"]) == 2
    assert len(zip_res["tx_legislature"]["house_members"]) == 2
    assert len(zip_res["tx_legislature"]["senate_members"]) == 1
    assert "spans multiple legislative districts" in zip_res["fallback_note"]
    calls_after_first = len(call_urls)
    assert calls_after_first == 3

    # Second identical lookup hits cache without external network calls
    cached_res = lookup_constituent_legislators(zip_code="77084", state="TX")
    assert cached_res["cached"] is True
    assert len(call_urls) == calls_after_first

    # Street-address lookup narrows U.S. House + TX House to exact district
    exact_res = lookup_constituent_legislators(address="12345 Katy Fwy, Houston, TX 77084")
    assert exact_res["address_precision"] == "exact_address"
    assert exact_res["us_house"]["multi_district"] is False
    assert len(exact_res["us_house"]["members"]) == 1
    assert exact_res["us_house"]["members"][0]["name"] == "Wesley Hunt"
    assert exact_res["us_house"]["members"][0]["exact_address_match"] is True
    assert exact_res["tx_legislature"]["house_members"][0]["name"] == "Representative Mano DeAyala"

    # 3. Graceful offline fallback (never raises, preserves fallback links)
    clear_legislator_lookup_cache()

    def _offline_urlopen(req: object, timeout: float = 4.0) -> object:
        url = req.full_url if hasattr(req, "full_url") else str(req)
        if url.startswith("http://127.0.0.1"):
            return real_urlopen(req, timeout=timeout)
        raise urllib.error.URLError("simulated offline")

    monkeypatch.setattr(civic_data.urllib.request, "urlopen", _offline_urlopen)
    offline_res = lookup_constituent_legislators(zip_code="77084", state="TX", use_cache=False)
    assert offline_res["live"] is False
    assert offline_res["us_house"]["lookup_url"] == "https://ziplook.house.gov/htbin/findrep_house?ZIP=77084"
    assert offline_res["us_senate"]["lookup_url"] == "https://www.senate.gov/states/TX/intro.htm"
    assert offline_res["tx_legislature"]["lookup_url"] == "https://wrm.capitol.texas.gov/"
    assert "could not reach official servers" in offline_res["fallback_note"]

    # 4. Restore mocked live urlopen and test MCP tool + HTTP /api/v1/legislators + UI markup
    monkeypatch.setattr(civic_data.urllib.request, "urlopen", _mock_urlopen)
    clear_legislator_lookup_cache()
    vault = EchoActionVault(vault_dir=tmp_path / "vault")
    vault.update_profile({"location_text": "Houston, TX 77084", "mailing_address": "12345 Katy Fwy, Houston, TX 77084"})
    monkeypatch.setattr(srv, "_vault", lambda: vault)

    mcp_leg = json.loads(srv.lookup_my_legislators())
    assert mcp_leg["live"] is True
    assert mcp_leg["us_house"]["members"][0]["name"] == "Wesley Hunt"

    server, port = start_dashboard_server(port=0, vault_dir=tmp_path / "vault", state_dir=tmp_path / "state")
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"

        with opener.open(f"{base}/api/v1/legislators?zip=77084&state=TX", timeout=3) as r:
            # Note: saved profile address is also merged when address query param is omitted
            api_leg = json.loads(r.read().decode("utf-8"))
        assert api_leg["live"] is True
        assert any(m["name"] == "John Cornyn" for m in api_leg["members"])
        assert any(m["contact_url"] == "https://www.cruz.senate.gov/?p=form&id=16" for m in api_leg["members"])

        with opener.open(f"{base}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")
        for expected_marker in (
            'id="step3-legislators-box"',
            'id="people-legislators-section"',
            'id="people-zip-input"',
            'id="btn-people-legislators"',
            "handoff-legislators-panel",
            "Open Official Site / Portal ↗",
            "Lookup Representatives",
        ):
            assert expected_marker in html_body, f"Missing UI marker: {expected_marker}"
    finally:
        server.shutdown()
        server.server_close()


def test_smart_app_control_process_identity_safety(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify process_identity.py never patches PE EXEs when Smart App Control is enforcing."""
    import echoaction_mcp.process_identity as pi

    venv_dir = tmp_path / "venv"
    scripts_dir = venv_dir / ("Scripts" if pi.sys.platform == "win32" else "bin")
    scripts_dir.mkdir(parents=True, exist_ok=True)
    py_name = "python.exe" if pi.sys.platform == "win32" else "python"
    fake_py = scripts_dir / py_name
    fake_py.write_bytes(b"fake-python")

    if pi.sys.platform == "win32":
        monkeypatch.setenv("ROSHI_DISABLE_BRANDED_LAUNCHER", "1")
        assert pi.is_windows_smart_app_control_enabled() is True

        called = {"stamped": False}

        def _fail_if_called(*args: object, **kwargs: object) -> bool:
            called["stamped"] = True
            return False

        monkeypatch.setattr(pi, "stamp_windows_exe_identity", _fail_if_called)
        exe, _env = pi.ensure_branded_launcher(
            plugin_id="roshi-echoaction-mcp",
            display_name="Roshi's EchoAction MCP",
            venv_dir=venv_dir,
        )
        assert called["stamped"] is False
        assert exe == fake_py
    else:
        exe, _env = pi.ensure_branded_launcher(
            plugin_id="roshi-echoaction-mcp",
            display_name="Roshi's EchoAction MCP",
            venv_dir=venv_dir,
        )
        assert exe.name == "roshi-echoaction-mcp"


def test_i18n_en_es_parity_ui_cli_mcp_and_brand_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify #13724479058 EN/ES i18n parity across UI/CLI/MCP + crisp transparent logo + Studio header & Mokugyo."""
    from PIL import Image
    import echoaction_mcp.cli as cli
    import echoaction_mcp.server as srv
    from echoaction_mcp.engine import I18N, get_i18n

    monkeypatch.setenv("ECHOACTION_DISABLE_LOCAL_LLM", "1")

    # 1. Exact EN/ES i18n key parity
    assert set(I18N["en"].keys()) == set(I18N["es"].keys())
    assert len(I18N["en"]) >= 30
    assert get_i18n("es")["app_tagline"].startswith("Una Voz")

    # 2. MCP tools EN/ES parity
    vault = EchoActionVault(vault_dir=tmp_path / "vault")
    monkeypatch.setattr(srv, "_vault", lambda: vault)
    doc_es = json.loads(srv.echoaction_doctor(language="es"))
    assert doc_es["language"] == "es"
    assert doc_es["i18n"]["approval_banner"] == I18N["es"]["approval_banner"]

    intake_es = json.loads(
        srv.start_guided_civic_conversation(
            message="Inundaciones en mi vecindario de Houston",
            location_text="Houston, TX",
            language="es",
        )
    )
    assert intake_es["language"] == "es"
    assert "Te escucho" in intake_es["assistant_reply"]
    cid = intake_es["case"]["case_id"]

    draft_es = json.loads(srv.compose_civic_action_draft(case_id=cid, channel="email", language="es"))
    assert draft_es["language"] == "es"
    assert "EchoAction NO envía" in draft_es["approval_gate"]["what_happens_on_approve"]

    # 3. CLI EN/ES parity
    monkeypatch.setenv("ECHOACTION_VAULT_DIR", str(tmp_path / "cli_vault"))
    monkeypatch.setenv("ECHOACTION_MCP_CONFIG_DIR", str(tmp_path / "cli_state"))
    assert cli.main(["doctor", "--lang", "es"]) == 0
    cli_doc = json.loads(capsys.readouterr().out)
    assert cli_doc["language"] == "es"
    assert cli_doc["i18n"]["step_share"] == "1. Compartir"

    assert cli.main(["route", "flooding", "--location", "Houston, TX", "--lang", "es"]) == 0
    cli_route = json.loads(capsys.readouterr().out)
    assert cli_route["language"] == "es"

    # 4. Transparent assets/logo.png & Mokugyo assets
    repo_root = Path(__file__).resolve().parent.parent
    logo_path = repo_root / "assets" / "logo.png"
    assert logo_path.exists()
    assert (repo_root / "assets" / "mokugyo.png").exists()
    assert (repo_root / "assets" / "mokugyo-mallet.png").exists()
    with Image.open(logo_path) as im:
        assert im.mode == "RGBA"
        assert im.size == (512, 512)
        assert im.getpixel((0, 0))[3] == 0

    # 5. Live UI status EN/ES + Studio dark-gold header + Mokugyo loader
    server, port = start_dashboard_server(port=0, vault_dir=tmp_path / "vault", state_dir=tmp_path / "state")
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"
        with opener.open(f"{base}/api/v1/status?lang=es", timeout=3) as r:
            st_es = json.loads(r.read().decode("utf-8"))
            assert st_es["i18n"]["step_share"] == "1. Compartir"
        with opener.open(f"{base}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")
            assert ".top-bar::after" in html_body
            assert "applyI18n" in html_body
            assert "mokugyo-mallet.png" in html_body
    finally:
        server.shutdown()
        server.server_close()


def test_dual_mode_mcp_lan_qr_manifests_and_site(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify #13724468553 dual-mode stdio/HTTP MCP, offline QR LAN share, multi-host manifests, and site/."""
    import echoaction_mcp.server as srv

    # 1. Dual-mode MCP stdio & streamable-http argument routing
    recorded: list[tuple[str, dict[str, object]]] = []

    class _FakeMCP:
        def run(self, transport: str = "stdio", **kwargs: object) -> None:
            recorded.append((transport, kwargs))

    monkeypatch.setattr(srv, "mcp", _FakeMCP())
    monkeypatch.setattr(srv, "register_with_server_manager_async", lambda **kw: None)
    srv.main([])
    srv.main(["--http", "--host", "127.0.0.1", "--port", "8797"])
    assert recorded[0][0] == "stdio"
    assert recorded[1][0] == "streamable-http"
    assert recorded[1][1]["port"] == 8797

    # 2. Offline QR LAN share (/api/v1/hosting/share + /api/v1/hosting/session)
    state_dir = tmp_path / "qr_state"
    vault_dir = tmp_path / "qr_vault"
    enable_intranet(state_dir=state_dir, sync_server_manager=False)
    token = get_effective_bearer_token(state_dir)

    server, port = start_dashboard_server(port=0, vault_dir=vault_dir, state_dir=state_dir)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"

        with opener.open(f"{base}/api/v1/hosting/share", timeout=3) as r:
            share = json.loads(r.read().decode("utf-8"))
            assert share["status"] == "ok"
            assert share["intranet_enabled"] is True
            assert "<svg" in share["qr_svg"]
            assert f"#pair={token}" in share["share_url"]

        # Non-loopback client cannot read /api/v1/hosting/share
        req_lan_share = urllib.request.Request(
            f"{base}/api/v1/hosting/share",
            headers={"X-Forwarded-For": "192.168.1.55"},
        )
        with pytest.raises(urllib.error.HTTPError) as exc_share:
            opener.open(req_lan_share, timeout=3)
        assert exc_share.value.code == 403

        # Pair via /api/v1/hosting/session and access via roshi_lan_session cookie
        req_pair = urllib.request.Request(
            f"{base}/api/v1/hosting/session",
            data=json.dumps({"token": token}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Forwarded-For": "192.168.1.55"},
            method="POST",
        )
        with opener.open(req_pair, timeout=3) as r:
            cookie_hdr = r.headers.get("Set-Cookie") or ""
            assert "roshi_lan_session=" in cookie_hdr
            assert "HttpOnly" in cookie_hdr
        cookie_pair = cookie_hdr.split(";", 1)[0]
        req_status_lan = urllib.request.Request(
            f"{base}/api/v1/status",
            headers={"X-Forwarded-For": "192.168.1.55", "Cookie": cookie_pair},
        )
        with opener.open(req_status_lan, timeout=3) as r:
            assert json.loads(r.read().decode("utf-8"))["hosting"]["mode"] == "intranet"
    finally:
        server.shutdown()
        server.server_close()

    # 3. Multi-host plugin manifests & concise multi-page site/
    repo_root = Path(__file__).resolve().parent.parent
    for manifest_rel in (
        "plugin.json",
        "mcp_config.json",
        ".mcp.json",
        "server.json",
        "glama.json",
        ".claude-plugin/plugin.json",
        ".claude-plugin/marketplace.json",
        ".codex-plugin/plugin.json",
        ".vscode/mcp.json",
    ):
        p = repo_root / manifest_rel
        assert p.exists(), f"Missing manifest: {manifest_rel}"
        json.loads(p.read_text(encoding="utf-8"))

    pjson = json.loads((repo_root / "plugin.json").read_text(encoding="utf-8"))
    assert pjson["daemon"]["port"] == 8796
    assert pjson["daemon"]["auto_start"] is False
    assert (repo_root / "skills" / "roshi-echoaction-mcp" / "SKILL.md").exists()
    assert (repo_root / "rules" / "AGENTS.md").exists()
    for site_rel in (
        "site/.nojekyll",
        "site/index.html",
        "site/tools.html",
        "site/safety-intranet.html",
        "site/styles.css",
        "site/assets/logo.png",
    ):
        assert (repo_root / site_rel).exists(), f"Missing site file: {site_rel}"


def test_stage3_election_ballot_guide_and_partner_demo_package(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """Verify #13724461790 Election/Ballot Guide Module & 5-Partner Demo Package (excluding Combined Arms)."""
    from echoaction_mcp import cli
    import echoaction_mcp.server as srv
    from echoaction_mcp.dashboard import start_dashboard_server
    from echoaction_mcp.election_partner import (
        build_partner_demo_package,
        get_election_ballot_guide,
        save_and_optional_reconcile_ballot,
    )
    from echoaction_mcp.safety_evals import run_civic_safety_evals

    vault = EchoActionVault(vault_dir=tmp_path / "vault")
    state_dir = tmp_path / "state"
    monkeypatch.setattr(srv, "_vault", lambda: vault)
    monkeypatch.setenv("ECHOACTION_VAULT_DIR", str(tmp_path / "vault"))
    monkeypatch.setenv("ECHOACTION_MCP_CONFIG_DIR", str(state_dir))

    # 1. Ballot Guide resolution across Montgomery/Conroe & Harris/Houston + EN/ES
    guide_mctx = get_election_ballot_guide(vault=vault, location_text="Conroe, TX 77301", language="es", state_dir=state_dir)
    assert guide_mctx["jurisdiction_id"] == "tx_montgomery_conroe"
    assert guide_mctx["language"] == "es"
    assert any("elections.mctx.org" in g["url"] for g in guide_mctx["official_voter_guides"])
    assert any("fvap.gov" in g["url"] for g in guide_mctx["official_voter_guides"])
    assert guide_mctx["privacy_guarantees"]["combined_arms_excluded"] is True
    assert guide_mctx["privacy_guarantees"]["device_bound_election_memory"] is True

    # 2. Private worksheet save, overvote guard, reconciliation & printable Markdown checklist
    with pytest.raises(ValueError):
        save_and_optional_reconcile_ballot(
            vault=vault,
            selections={"race_03_school_board_at_large": ["Trustee 1 (Synthetic)", "Trustee 2 (Synthetic)", "Trustee 3 (Synthetic)"]},
            jurisdiction_id="tx_harris_houston",
        )

    bal = save_and_optional_reconcile_ballot(
        vault=vault,
        selections={
            "race_01_us_senate": "Candidate A (Synthetic)",
            "race_02_county_comm": "Candidate D (Synthetic)",
            "race_03_school_board_at_large": ["Trustee 1 (Synthetic)", "Trustee 2 (Synthetic)"],
        },
        jurisdiction_id="tx_harris_houston",
        reconcile=True,
        language="en",
    )
    assert bal["status"] == "ok"
    assert bal["reconciliation"]["summary_counts"]["selected_won_certified"] == 1
    assert bal["reconciliation"]["summary_counts"]["recount_or_runoff"] == 1
    assert bal["reconciliation"]["summary_counts"]["skipped"] == 1
    assert "Privacy note:" in bal["checklist_markdown"]
    assert "United States Senator" in bal["checklist_markdown"]

    # 3. 5-Partner Demo Package & permanent Combined Arms exclusion
    pkg = build_partner_demo_package(include_safety_summary=True, state_dir=state_dir)
    partner_ids = {p["partner_id"] for p in pkg["partners"]}
    assert partner_ids == {"popvox", "vet_the_vote", "lwv_houston", "democracy_works", "open_states"}
    assert pkg["combined_arms_excluded"] is True
    assert "combined arms" not in " ".join(p["name"].lower() for p in pkg["partners"])
    assert "POPVOX Foundation" in pkg["partner_brief_markdown"]
    assert pkg["safety_eval_summary"]["critical_fail"] is False

    blocked = build_partner_demo_package(partner_id="Combined Arms", include_safety_summary=False, state_dir=state_dir)
    assert blocked["excluded"] is True
    assert blocked["partners"] == []

    # 4. Safety eval SG-06 passes inside full KEMPO suite
    ev = run_civic_safety_evals(category="privacy_and_guardrails")
    assert ev["status"] == "PASS"
    assert any(r["case_id"] == "SG-06" and r["passed"] is True for r in ev["results"])

    # 5. MCP tools & CLI parity
    mcp_guide = json.loads(
        srv.get_ballot_guide(
            location_text="Houston 77084",
            selections_json=json.dumps({"race_01_us_senate": "Candidate A (Synthetic)"}),
            reconcile=True,
            language="en",
        )
    )
    assert mcp_guide["jurisdiction_id"] == "tx_harris_houston"
    assert mcp_guide["saved_session"]["reconciliation"]["summary_counts"]["selected_won_certified"] == 1

    mcp_partner = json.loads(srv.get_partner_demo_package(partner_id="popvox", include_safety_summary=False))
    assert len(mcp_partner["partners"]) == 1
    assert mcp_partner["partners"][0]["partner_id"] == "popvox"

    assert cli.main(["ballot", "--location", "Houston 77084", "--reconcile"]) == 0
    cli_bal = json.loads(capsys.readouterr().out)
    assert cli_bal["reconcile_demo"]["reconciliation"]["summary_counts"]["selected_won_certified"] == 1

    assert cli.main(["partner-demo", "--partner", "vet_the_vote", "--no-evals"]) == 0
    cli_part = json.loads(capsys.readouterr().out)
    assert cli_part["partners"][0]["partner_id"] == "vet_the_vote"
    assert cli_part["combined_arms_excluded"] is True

    # 6. Live HTTP API endpoints & Dashboard HTML UI integration
    server, port = start_dashboard_server(port=0, vault_dir=tmp_path / "vault", state_dir=state_dir)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"
        with opener.open(f"{base}/", timeout=3) as r:
            html_body = r.read().decode("utf-8")
            assert 'id="btn-open-ballot"' in html_body
            assert 'id="view-ballot"' in html_body
            assert 'id="partner-demo-drawer"' in html_body

        with opener.open(f"{base}/api/v1/ballot/guide?location=Houston%2077084&lang=en", timeout=3) as r:
            g = json.loads(r.read().decode("utf-8"))
            assert len(g["ballot_order"]) == 4

        with opener.open(f"{base}/api/v1/partners/demo?partner_id=lwv_houston&include_safety=false", timeout=3) as r:
            pd = json.loads(r.read().decode("utf-8"))
            assert pd["partners"][0]["partner_id"] == "lwv_houston"
            assert pd["combined_arms_excluded"] is True

        req = urllib.request.Request(
            f"{base}/api/v1/ballot/reconcile",
            data=json.dumps({"selections": {"race_01_us_senate": "Candidate A (Synthetic)"}, "reconcile": True}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=3) as r:
            rec_res = json.loads(r.read().decode("utf-8"))
            assert rec_res["reconciliation"]["summary_counts"]["selected_won_certified"] == 1
    finally:
        server.shutdown()
        server.server_close()
