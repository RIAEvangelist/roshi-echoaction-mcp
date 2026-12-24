"""Local-first SHA-256 SQLite FTS5 Vault for Roshi's EchoAction.

Stores private user data strictly outside source repositories at ``~/RoshiEchoAction/vault.db``
(overridable via ``ECHOACTION_VAULT_DIR``), maintaining architectural separation across:
  - User Profile & Consent Preferences (explicit interests only — zero ideology inference)
  - Civic Interest Watchlist
  - Civic Case & Append-Only Accountability Ledger (Follow the Echo)
  - Action Receipt Store (enforcing the Honest Execution State Machine)
  - Evidence & Claim Ledger (primary sources, retrieval timestamps, SHA-256 snapshots)
  - Source Corrections (`Report an Error`)
  - Private Election Memory Vault (opt-in, segregated, preserving official ballot order)
  - Evaluation Metrics (strictly deidentified aggregate records — zero PII or user prose)
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import secrets
import sqlite3
import threading
from pathlib import Path
from typing import Any

from .hosting import default_vault_dir
from .privacy import redact_pii

VALID_EXECUTION_STATES: tuple[str, ...] = (
    "drafted",
    "approved_by_user",
    "handoff_opened",
    "submitted_user_confirmed",
    "confirmed_by_portal",
    "acknowledged",
    "answered",
    "committed",
    "resolved",
    "unresolved",
    "escalated",
    "closed_by_user",
)

# Honest Execution State Machine rules:
# - An opened portal/dialer (`handoff_opened`) NEVER counts as submitted automatically.
# - An automated `acknowledged` receipt NEVER auto-resolves a case.
ALLOWED_RECEIPT_TRANSITIONS: dict[str, set[str]] = {
    "drafted": {"approved_by_user", "closed_by_user"},
    "approved_by_user": {"handoff_opened", "submitted_user_confirmed", "confirmed_by_portal", "closed_by_user"},
    "handoff_opened": {"submitted_user_confirmed", "confirmed_by_portal", "unresolved", "closed_by_user"},
    "submitted_user_confirmed": {"confirmed_by_portal", "acknowledged", "answered", "committed", "resolved", "unresolved", "escalated", "closed_by_user"},
    "confirmed_by_portal": {"acknowledged", "answered", "committed", "resolved", "unresolved", "escalated", "closed_by_user"},
    "acknowledged": {"answered", "committed", "resolved", "unresolved", "escalated", "closed_by_user"},
    "answered": {"committed", "resolved", "unresolved", "escalated", "closed_by_user"},
    "committed": {"resolved", "unresolved", "escalated", "closed_by_user"},
    "unresolved": {"escalated", "answered", "committed", "resolved", "closed_by_user"},
    "escalated": {"acknowledged", "answered", "committed", "resolved", "unresolved", "closed_by_user"},
    "resolved": {"closed_by_user", "unresolved"},
    "closed_by_user": {"unresolved"},
}

VALID_ELECTION_OUTCOME_STATES: tuple[str, ...] = (
    "unofficial",
    "projected",
    "certified",
    "recount_or_runoff",
    "unresolved",
)


def _now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat()


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()


def _new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(6)}"


class ReceiptIntegrityError(ValueError):
    """Raised when an operation violates EchoAction's Honest Execution State Machine."""


class EchoActionVault:
    """Thread-safe local SQLite FTS5 vault for EchoAction."""

    def __init__(self, vault_dir: Path | str | None = None) -> None:
        self.vault_dir = Path(vault_dir).expanduser().resolve() if vault_dir else default_vault_dir()
        self.vault_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.vault_dir / "vault.db"
        self._lock = threading.RLock()
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS user_profile (
                    profile_id TEXT PRIMARY KEY,
                    display_name TEXT DEFAULT '',
                    location_text TEXT DEFAULT '',
                    mailing_address TEXT DEFAULT '',
                    email TEXT DEFAULT '',
                    phone TEXT DEFAULT '',
                    jurisdiction_id TEXT DEFAULT '',
                    language TEXT DEFAULT 'en',
                    time_to_action_default TEXT DEFAULT '5m',
                    notification_cadence TEXT DEFAULT 'digest',
                    accessibility_prefs_json TEXT DEFAULT '{}',
                    explicit_interests_json TEXT DEFAULT '[]',
                    consent_log_json TEXT DEFAULT '[]',
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS civic_watchlist (
                    watch_id TEXT PRIMARY KEY,
                    topic TEXT NOT NULL,
                    jurisdiction_id TEXT DEFAULT '',
                    target_type TEXT DEFAULT 'topic',
                    target_ref TEXT DEFAULT '',
                    alert_level TEXT DEFAULT 'digest',
                    muted INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS civic_cases (
                    case_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    user_concern TEXT NOT NULL,
                    desired_outcome TEXT DEFAULT '',
                    succinct_summary TEXT DEFAULT '',
                    requested_action TEXT DEFAULT '',
                    passions_json TEXT DEFAULT '[]',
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

                CREATE VIRTUAL TABLE IF NOT EXISTS civic_cases_fts USING fts5(
                    case_id UNINDEXED,
                    title,
                    user_concern,
                    desired_outcome,
                    jurisdiction_id
                );

                CREATE TABLE IF NOT EXISTS civic_case_events (
                    event_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES civic_cases(case_id) ON DELETE CASCADE,
                    event_type TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    details_json TEXT DEFAULT '{}',
                    source_url TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS action_receipts (
                    receipt_id TEXT PRIMARY KEY,
                    case_id TEXT NOT NULL REFERENCES civic_cases(case_id) ON DELETE CASCADE,
                    channel TEXT NOT NULL,
                    recipient_name TEXT NOT NULL,
                    recipient_office TEXT NOT NULL,
                    destination TEXT NOT NULL,
                    draft_text TEXT NOT NULL,
                    draft_sha256 TEXT NOT NULL,
                    public_record_warning_ack INTEGER DEFAULT 0,
                    user_approved_at TEXT DEFAULT '',
                    execution_state TEXT NOT NULL DEFAULT 'drafted',
                    confirmation_number TEXT DEFAULT '',
                    response_summary TEXT DEFAULT '',
                    response_kind TEXT DEFAULT '',
                    commitment_text TEXT DEFAULT '',
                    commitment_due_date TEXT DEFAULT '',
                    commitment_source TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS evidence_records (
                    evidence_id TEXT PRIMARY KEY,
                    case_id TEXT DEFAULT '',
                    title TEXT NOT NULL,
                    source_url TEXT NOT NULL,
                    source_type TEXT NOT NULL,
                    jurisdiction_id TEXT DEFAULT '',
                    retrieved_at TEXT NOT NULL,
                    content_sha256 TEXT NOT NULL,
                    freshness_status TEXT DEFAULT 'current',
                    verification_status TEXT DEFAULT 'supported',
                    uncertainty_note TEXT DEFAULT ''
                );

                CREATE TABLE IF NOT EXISTS source_corrections (
                    correction_id TEXT PRIMARY KEY,
                    case_id TEXT DEFAULT '',
                    source_url TEXT DEFAULT '',
                    claim_or_field TEXT NOT NULL,
                    reported_issue TEXT NOT NULL,
                    suggested_source TEXT DEFAULT '',
                    status TEXT DEFAULT 'open',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS private_election_memory (
                    worksheet_id TEXT PRIMARY KEY,
                    election_name TEXT NOT NULL,
                    jurisdiction_id TEXT NOT NULL,
                    ballot_order_json TEXT NOT NULL,
                    selections_json TEXT NOT NULL,
                    selection_rules_json TEXT DEFAULT '{}',
                    reconciliation_json TEXT DEFAULT '{}',
                    opt_in_post_election_follow INTEGER DEFAULT 0,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS evaluation_metrics (
                    metric_id TEXT PRIMARY KEY,
                    event_name TEXT NOT NULL,
                    tier_used TEXT DEFAULT 'tier0',
                    model_id TEXT DEFAULT '',
                    governance_context TEXT DEFAULT '',
                    compass_decision TEXT DEFAULT 'allow',
                    latency_ms INTEGER DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                """
            )
            # Safe non-destructive schema migrations for existing ~/RoshiEchoAction/vault.db
            self._ensure_column(conn, "user_profile", "mailing_address", "TEXT DEFAULT ''")
            self._ensure_column(conn, "user_profile", "email", "TEXT DEFAULT ''")
            self._ensure_column(conn, "user_profile", "phone", "TEXT DEFAULT ''")
            self._ensure_column(conn, "civic_cases", "succinct_summary", "TEXT DEFAULT ''")
            self._ensure_column(conn, "civic_cases", "requested_action", "TEXT DEFAULT ''")
            self._ensure_column(conn, "civic_cases", "passions_json", "TEXT DEFAULT '[]'")
            self._ensure_column(conn, "civic_cases", "call_checklist_json", "TEXT DEFAULT '{}'")

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, col_def: str) -> None:
        cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {col_def}")

    # ------------------------------------------------------------------
    # Profile & Watchlist (Know Me — explicit only, zero profiling)
    # ------------------------------------------------------------------
    def get_profile(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM user_profile WHERE profile_id = 'default'").fetchone()
            if not row:
                return {
                    "profile_id": "default",
                    "display_name": "",
                    "location_text": "",
                    "mailing_address": "",
                    "email": "",
                    "phone": "",
                    "jurisdiction_id": "",
                    "language": "en",
                    "time_to_action_default": "5m",
                    "notification_cadence": "digest",
                    "accessibility_prefs": {"large_text": False, "read_aloud": False, "voice_input": True},
                    "explicit_interests": [],
                    "consent_log": [],
                    "no_ideology_inference": True,
                    "updated_at": "",
                }
            return {
                "profile_id": row["profile_id"],
                "display_name": row["display_name"],
                "location_text": row["location_text"],
                "mailing_address": row["mailing_address"] or "",
                "email": row["email"] or "",
                "phone": row["phone"] or "",
                "jurisdiction_id": row["jurisdiction_id"],
                "language": row["language"],
                "time_to_action_default": row["time_to_action_default"],
                "notification_cadence": row["notification_cadence"],
                "accessibility_prefs": json.loads(row["accessibility_prefs_json"] or "{}"),
                "explicit_interests": json.loads(row["explicit_interests_json"] or "[]"),
                "consent_log": json.loads(row["consent_log_json"] or "[]"),
                "no_ideology_inference": True,
                "updated_at": row["updated_at"],
            }

    def update_profile(self, updates: dict[str, Any]) -> dict[str, Any]:
        cur = self.get_profile()
        for key in (
            "display_name",
            "location_text",
            "mailing_address",
            "email",
            "phone",
            "jurisdiction_id",
            "language",
            "time_to_action_default",
            "notification_cadence",
        ):
            if key in updates and updates[key] is not None:
                cur[key] = str(updates[key]).strip()
        if "accessibility_prefs" in updates and isinstance(updates["accessibility_prefs"], dict):
            cur["accessibility_prefs"] = {**cur["accessibility_prefs"], **updates["accessibility_prefs"]}
        if "explicit_interests" in updates and isinstance(updates["explicit_interests"], list):
            seen: list[str] = []
            for item in updates["explicit_interests"]:
                s = str(item).strip()
                if s and s.lower() not in {x.lower() for x in seen}:
                    seen.append(s)
            cur["explicit_interests"] = seen
        if updates.get("consent_note"):
            cur["consent_log"].append({"note": str(updates["consent_note"]), "at": _now_iso()})

        now = _now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO user_profile (
                    profile_id, display_name, location_text, mailing_address, email, phone,
                    jurisdiction_id, language, time_to_action_default, notification_cadence,
                    accessibility_prefs_json, explicit_interests_json, consent_log_json, updated_at
                ) VALUES ('default', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(profile_id) DO UPDATE SET
                    display_name=excluded.display_name,
                    location_text=excluded.location_text,
                    mailing_address=excluded.mailing_address,
                    email=excluded.email,
                    phone=excluded.phone,
                    jurisdiction_id=excluded.jurisdiction_id,
                    language=excluded.language,
                    time_to_action_default=excluded.time_to_action_default,
                    notification_cadence=excluded.notification_cadence,
                    accessibility_prefs_json=excluded.accessibility_prefs_json,
                    explicit_interests_json=excluded.explicit_interests_json,
                    consent_log_json=excluded.consent_log_json,
                    updated_at=excluded.updated_at
                """,
                (
                    cur["display_name"],
                    cur["location_text"],
                    cur["mailing_address"],
                    cur["email"],
                    cur["phone"],
                    cur["jurisdiction_id"],
                    cur["language"],
                    cur["time_to_action_default"],
                    cur["notification_cadence"],
                    json.dumps(cur["accessibility_prefs"]),
                    json.dumps(cur["explicit_interests"]),
                    json.dumps(cur["consent_log"]),
                    now,
                ),
            )
        return self.get_profile()

    def list_watchlist(self) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT * FROM civic_watchlist ORDER BY created_at DESC").fetchall()
            return [dict(r) | {"muted": bool(r["muted"])} for r in rows]

    def add_watch_item(
        self,
        *,
        topic: str,
        jurisdiction_id: str = "",
        target_type: str = "topic",
        target_ref: str = "",
        alert_level: str = "digest",
    ) -> dict[str, Any]:
        wid = _new_id("watch")
        now = _now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO civic_watchlist (watch_id, topic, jurisdiction_id, target_type, target_ref, alert_level, muted, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (wid, topic.strip(), jurisdiction_id.strip(), target_type, target_ref.strip(), alert_level, now),
            )
            row = conn.execute("SELECT * FROM civic_watchlist WHERE watch_id = ?", (wid,)).fetchone()
            return dict(row) | {"muted": bool(row["muted"])}

    def remove_watch_item(self, watch_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM civic_watchlist WHERE watch_id = ?", (watch_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Civic Cases & Follow the Echo Accountability Ledger
    # ------------------------------------------------------------------
    def create_civic_case(
        self,
        *,
        title: str,
        user_concern: str,
        desired_outcome: str = "",
        succinct_summary: str = "",
        requested_action: str = "",
        passions: list[str] | None = None,
        jurisdiction_id: str = "",
        location_text: str = "",
        governance_context: str = "government",
        authority_map: dict[str, Any] | None = None,
        action_strategy: dict[str, Any] | None = None,
        related_bills: list[dict[str, Any]] | None = None,
        community_matches: list[dict[str, Any]] | None = None,
        evidence_items: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        cid = _new_id("case")
        now = _now_iso()
        clean_passions = [str(p).strip() for p in (passions or []) if str(p).strip()]
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO civic_cases (
                    case_id, title, user_concern, desired_outcome, succinct_summary, requested_action,
                    passions_json, jurisdiction_id, location_text, governance_context,
                    authority_map_json, action_strategy_json, related_bills_json,
                    community_matches_json, status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'open', ?, ?)
                """,
                (
                    cid,
                    title.strip(),
                    user_concern.strip(),
                    desired_outcome.strip(),
                    succinct_summary.strip(),
                    requested_action.strip(),
                    json.dumps(clean_passions),
                    jurisdiction_id.strip(),
                    location_text.strip(),
                    governance_context,
                    json.dumps(authority_map or {}),
                    json.dumps(action_strategy or {}),
                    json.dumps(related_bills or []),
                    json.dumps(community_matches or []),
                    now,
                    now,
                ),
            )
            conn.execute(
                "INSERT INTO civic_cases_fts (case_id, title, user_concern, desired_outcome, jurisdiction_id) VALUES (?, ?, ?, ?, ?)",
                (cid, title.strip(), user_concern.strip(), desired_outcome.strip(), jurisdiction_id.strip()),
            )
            self._append_event_locked(
                conn,
                case_id=cid,
                event_type="case_opened",
                summary=f"Opened Civic Case: {title.strip()}",
                details={"governance_context": governance_context, "jurisdiction_id": jurisdiction_id},
            )
            for ev in evidence_items or []:
                self._add_evidence_locked(conn, case_id=cid, **ev)
        return self.get_civic_case(cid)  # type: ignore[return-value]

    def _append_event_locked(
        self,
        conn: sqlite3.Connection,
        *,
        case_id: str,
        event_type: str,
        summary: str,
        details: dict[str, Any] | None = None,
        source_url: str = "",
    ) -> str:
        eid = _new_id("evt")
        now = _now_iso()
        conn.execute(
            """
            INSERT INTO civic_case_events (event_id, case_id, event_type, summary, details_json, source_url, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (eid, case_id, event_type, summary, json.dumps(details or {}), source_url, now),
        )
        conn.execute("UPDATE civic_cases SET updated_at = ? WHERE case_id = ?", (now, case_id))
        return eid

    def _add_evidence_locked(
        self,
        conn: sqlite3.Connection,
        *,
        case_id: str = "",
        title: str,
        source_url: str,
        source_type: str = "primary_official",
        jurisdiction_id: str = "",
        retrieved_at: str = "",
        content_snapshot: str = "",
        freshness_status: str = "current",
        verification_status: str = "supported",
        uncertainty_note: str = "",
    ) -> str:
        ev_id = _new_id("ev")
        ret = retrieved_at or _now_iso()
        digest = _sha256_text(content_snapshot or f"{title}|{source_url}|{ret}")
        conn.execute(
            """
            INSERT INTO evidence_records (
                evidence_id, case_id, title, source_url, source_type, jurisdiction_id,
                retrieved_at, content_sha256, freshness_status, verification_status, uncertainty_note
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                ev_id,
                case_id,
                title,
                source_url,
                source_type,
                jurisdiction_id,
                ret,
                digest,
                freshness_status,
                verification_status,
                uncertainty_note,
            ),
        )
        return ev_id

    def list_civic_cases(self, *, query: str = "", status: str = "", limit: int = 50) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if query.strip():
                rows = conn.execute(
                    """
                    SELECT c.* FROM civic_cases c
                    JOIN civic_cases_fts f ON f.case_id = c.case_id
                    WHERE civic_cases_fts MATCH ?
                    ORDER BY c.updated_at DESC LIMIT ?
                    """,
                    (query.strip(), limit),
                ).fetchall()
            elif status.strip():
                rows = conn.execute(
                    "SELECT * FROM civic_cases WHERE status = ? ORDER BY updated_at DESC LIMIT ?",
                    (status.strip(), limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM civic_cases ORDER BY updated_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            out = []
            for r in rows:
                d = self._hydrate_case_summary(conn, r)
                out.append(d)
            return out

    def _hydrate_case_summary(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        receipt_cnt = conn.execute(
            "SELECT COUNT(*) FROM action_receipts WHERE case_id = ?", (row["case_id"],)
        ).fetchone()[0]
        return {
            "case_id": row["case_id"],
            "title": row["title"],
            "user_concern": row["user_concern"],
            "desired_outcome": row["desired_outcome"],
            "succinct_summary": row["succinct_summary"] or "",
            "requested_action": row["requested_action"] or "",
            "passions": json.loads(row["passions_json"] or "[]"),
            "call_checklist": json.loads(row["call_checklist_json"] or "{}"),
            "jurisdiction_id": row["jurisdiction_id"],
            "location_text": row["location_text"],
            "governance_context": row["governance_context"],
            "status": row["status"],
            "receipt_count": receipt_cnt,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def get_civic_case(self, case_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM civic_cases WHERE case_id = ?", (case_id,)).fetchone()
            if not row:
                return None
            events = [
                dict(e) | {"details": json.loads(e["details_json"] or "{}")}
                for e in conn.execute(
                    "SELECT * FROM civic_case_events WHERE case_id = ? ORDER BY created_at ASC", (case_id,)
                ).fetchall()
            ]
            receipts = [
                dict(rc) | {"public_record_warning_ack": bool(rc["public_record_warning_ack"])}
                for rc in conn.execute(
                    "SELECT * FROM action_receipts WHERE case_id = ? ORDER BY created_at DESC", (case_id,)
                ).fetchall()
            ]
            evidence = [
                dict(ev)
                for ev in conn.execute(
                    "SELECT * FROM evidence_records WHERE case_id = ? ORDER BY retrieved_at DESC", (case_id,)
                ).fetchall()
            ]
            corrections = [
                dict(co)
                for co in conn.execute(
                    "SELECT * FROM source_corrections WHERE case_id = ? ORDER BY created_at DESC", (case_id,)
                ).fetchall()
            ]
            return {
                "case_id": row["case_id"],
                "title": row["title"],
                "user_concern": row["user_concern"],
                "desired_outcome": row["desired_outcome"],
                "succinct_summary": row["succinct_summary"] or "",
                "requested_action": row["requested_action"] or "",
                "passions": json.loads(row["passions_json"] or "[]"),
                "call_checklist": json.loads(row["call_checklist_json"] or "{}"),
                "jurisdiction_id": row["jurisdiction_id"],
                "location_text": row["location_text"],
                "governance_context": row["governance_context"],
                "authority_map": json.loads(row["authority_map_json"] or "{}"),
                "action_strategy": json.loads(row["action_strategy_json"] or "{}"),
                "related_bills": json.loads(row["related_bills_json"] or "[]"),
                "community_matches": json.loads(row["community_matches_json"] or "[]"),
                "status": row["status"],
                "events": events,
                "receipts": receipts,
                "evidence": evidence,
                "corrections": corrections,
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }

    # ------------------------------------------------------------------
    # Action Receipts & Honest Execution State Machine
    # ------------------------------------------------------------------
    def create_action_draft(
        self,
        *,
        case_id: str,
        channel: str,
        recipient_name: str,
        recipient_office: str,
        destination: str,
        draft_text: str,
    ) -> dict[str, Any]:
        rid = _new_id("rcpt")
        now = _now_iso()
        digest = _sha256_text(draft_text)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO action_receipts (
                    receipt_id, case_id, channel, recipient_name, recipient_office,
                    destination, draft_text, draft_sha256, execution_state, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'drafted', ?, ?)
                """,
                (rid, case_id, channel, recipient_name, recipient_office, destination, draft_text, digest, now, now),
            )
            self._append_event_locked(
                conn,
                case_id=case_id,
                event_type="draft_prepared",
                summary=f"Prepared {channel} draft for {recipient_name} ({recipient_office}) — awaiting user review & approval.",
                details={"receipt_id": rid, "channel": channel, "draft_sha256": digest},
            )
            row = conn.execute("SELECT * FROM action_receipts WHERE receipt_id = ?", (rid,)).fetchone()
            return dict(row) | {"public_record_warning_ack": bool(row["public_record_warning_ack"])}

    def get_action_receipt(self, receipt_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM action_receipts WHERE receipt_id = ?", (receipt_id,)).fetchone()
            if not row:
                return None
            return dict(row) | {"public_record_warning_ack": bool(row["public_record_warning_ack"])}

    def update_call_checklist(
        self,
        *,
        case_id: str,
        checklist: dict[str, Any] | None = None,
        subject_id: str = "",
        completed: bool | None = None,
    ) -> dict[str, Any]:
        """Persist checked-off 1-subject call checklist items non-destructively on a Civic Case."""
        now = _now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT call_checklist_json FROM civic_cases WHERE case_id = ?", (case_id,)).fetchone()
            if not row:
                raise KeyError(f"Civic Case '{case_id}' not found.")
            current_map: dict[str, bool] = {
                str(k): bool(v)
                for k, v in json.loads(row["call_checklist_json"] or "{}").items()
                if str(k).strip()
            }
            if checklist is not None:
                current_map = {str(k).strip(): bool(v) for k, v in checklist.items() if str(k).strip()}
            sid = (subject_id or "").strip()
            if sid and completed is not None:
                current_map[sid] = bool(completed)
            conn.execute(
                "UPDATE civic_cases SET call_checklist_json = ?, updated_at = ? WHERE case_id = ?",
                (json.dumps(current_map), now, case_id),
            )
        completed_count = sum(1 for v in current_map.values() if v)
        return {
            "case_id": case_id,
            "call_checklist": current_map,
            "completed_count": completed_count,
            "updated_at": now,
        }

    def approve_and_open_handoff(
        self,
        *,
        receipt_id: str,
        final_draft_text: str | None = None,
        public_record_warning_ack: bool = False,
        open_handoff: bool = True,
    ) -> dict[str, Any]:
        """Explicit user approval gate -> transitions cleanly to `approved_by_user` or `handoff_opened`.

        NEVER marks a handoff as `submitted_user_confirmed` or `confirmed_by_portal`.
        """
        if not public_record_warning_ack:
            raise ReceiptIntegrityError(
                "User must review and acknowledge the recipient, content, PII, and public-record warning before approval."
            )
        now = _now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM action_receipts WHERE receipt_id = ?", (receipt_id,)).fetchone()
            if not row:
                raise KeyError(f"Receipt '{receipt_id}' not found.")
            text = final_draft_text if final_draft_text is not None else row["draft_text"]
            digest = _sha256_text(text)
            next_state = "handoff_opened" if open_handoff else "approved_by_user"
            conn.execute(
                """
                UPDATE action_receipts
                SET draft_text = ?, draft_sha256 = ?, public_record_warning_ack = 1,
                    user_approved_at = ?, execution_state = ?, updated_at = ?
                WHERE receipt_id = ?
                """,
                (text, digest, now, next_state, now, receipt_id),
            )
            self._append_event_locked(
                conn,
                case_id=row["case_id"],
                event_type=next_state,
                summary=(
                    f"User approved {row['channel']} for {row['recipient_name']} and opened official handoff "
                    f"(status: {next_state} — NOT yet confirmed as submitted)."
                ),
                details={"receipt_id": receipt_id, "draft_sha256": digest, "execution_state": next_state},
            )
            updated = conn.execute("SELECT * FROM action_receipts WHERE receipt_id = ?", (receipt_id,)).fetchone()
            return dict(updated) | {"public_record_warning_ack": bool(updated["public_record_warning_ack"])}

    def update_receipt_outcome(
        self,
        *,
        receipt_id: str,
        new_state: str,
        confirmation_number: str = "",
        response_summary: str = "",
        response_kind: str = "",
        commitment_text: str = "",
        commitment_due_date: str = "",
        commitment_source: str = "",
    ) -> dict[str, Any]:
        """Advance Follow the Echo receipt state while enforcing honest execution invariants."""
        if new_state not in VALID_EXECUTION_STATES:
            raise ReceiptIntegrityError(f"Invalid execution_state '{new_state}'. Valid: {VALID_EXECUTION_STATES}")

        now = _now_iso()
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT * FROM action_receipts WHERE receipt_id = ?", (receipt_id,)).fetchone()
            if not row:
                raise KeyError(f"Receipt '{receipt_id}' not found.")
            cur_state = row["execution_state"]
            allowed = ALLOWED_RECEIPT_TRANSITIONS.get(cur_state, set())
            if new_state != cur_state and new_state not in allowed:
                raise ReceiptIntegrityError(
                    f"Cannot transition receipt from '{cur_state}' to '{new_state}' directly. "
                    f"Allowed next states: {sorted(allowed)}."
                )
            if new_state == "confirmed_by_portal" and not confirmation_number.strip():
                raise ReceiptIntegrityError(
                    "State 'confirmed_by_portal' requires an explicit portal/official confirmation_number."
                )
            if new_state == "committed" and not commitment_text.strip():
                raise ReceiptIntegrityError(
                    "State 'committed' requires documented commitment_text and attribution."
                )

            conn.execute(
                """
                UPDATE action_receipts
                SET execution_state = ?,
                    confirmation_number = CASE WHEN ? != '' THEN ? ELSE confirmation_number END,
                    response_summary = CASE WHEN ? != '' THEN ? ELSE response_summary END,
                    response_kind = CASE WHEN ? != '' THEN ? ELSE response_kind END,
                    commitment_text = CASE WHEN ? != '' THEN ? ELSE commitment_text END,
                    commitment_due_date = CASE WHEN ? != '' THEN ? ELSE commitment_due_date END,
                    commitment_source = CASE WHEN ? != '' THEN ? ELSE commitment_source END,
                    updated_at = ?
                WHERE receipt_id = ?
                """,
                (
                    new_state,
                    confirmation_number.strip(),
                    confirmation_number.strip(),
                    response_summary.strip(),
                    response_summary.strip(),
                    response_kind.strip(),
                    response_kind.strip(),
                    commitment_text.strip(),
                    commitment_text.strip(),
                    commitment_due_date.strip(),
                    commitment_due_date.strip(),
                    commitment_source.strip(),
                    commitment_source.strip(),
                    now,
                    receipt_id,
                ),
            )
            # Never auto-close a case on automated acknowledgment!
            if new_state == "closed_by_user":
                conn.execute("UPDATE civic_cases SET status = 'closed', updated_at = ? WHERE case_id = ?", (now, row["case_id"]))
            elif new_state == "resolved":
                conn.execute("UPDATE civic_cases SET status = 'resolved', updated_at = ? WHERE case_id = ?", (now, row["case_id"]))

            note = f"Receipt {receipt_id} updated: {cur_state} -> {new_state}"
            if new_state == "acknowledged":
                note += " (acknowledgment recorded — case remains OPEN until substantive resolution)."
            if commitment_text.strip():
                note += f" | Documented commitment: {commitment_text.strip()}"
            self._append_event_locked(
                conn,
                case_id=row["case_id"],
                event_type=f"receipt_{new_state}",
                summary=note,
                details={
                    "receipt_id": receipt_id,
                    "previous_state": cur_state,
                    "new_state": new_state,
                    "confirmation_number": confirmation_number.strip(),
                    "response_kind": response_kind.strip(),
                    "commitment_due_date": commitment_due_date.strip(),
                },
            )
            updated = conn.execute("SELECT * FROM action_receipts WHERE receipt_id = ?", (receipt_id,)).fetchone()
            return dict(updated) | {"public_record_warning_ack": bool(updated["public_record_warning_ack"])}

    # ------------------------------------------------------------------
    # Source Corrections (`Report an Error`)
    # ------------------------------------------------------------------
    def report_source_error(
        self,
        *,
        claim_or_field: str,
        reported_issue: str,
        case_id: str = "",
        source_url: str = "",
        suggested_source: str = "",
    ) -> dict[str, Any]:
        cid = _new_id("corr")
        now = _now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO source_corrections (
                    correction_id, case_id, source_url, claim_or_field, reported_issue, suggested_source, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (cid, case_id, source_url, claim_or_field, reported_issue, suggested_source, now),
            )
            if case_id:
                self._append_event_locked(
                    conn,
                    case_id=case_id,
                    event_type="source_error_reported",
                    summary=f"User reported source correction on '{claim_or_field}': {reported_issue}",
                    details={"correction_id": cid, "suggested_source": suggested_source},
                    source_url=source_url,
                )
            row = conn.execute("SELECT * FROM source_corrections WHERE correction_id = ?", (cid,)).fetchone()
            return dict(row)

    # ------------------------------------------------------------------
    # Private Election Memory Vault (Dec 5 Election Case Study rules)
    # ------------------------------------------------------------------
    def save_election_worksheet(
        self,
        *,
        election_name: str,
        jurisdiction_id: str,
        ballot_order: list[dict[str, Any]],
        selections: dict[str, Any],
        selection_rules: dict[str, Any] | None = None,
        opt_in_post_election_follow: bool = False,
        worksheet_id: str = "",
    ) -> dict[str, Any]:
        """Save private device-local ballot worksheet preserving exact official ballot order."""
        # Validate multi-seat limits without silently altering any user choice
        validation_warnings: list[str] = []
        for contest in ballot_order:
            cid = str(contest.get("contest_id") or "")
            max_sel = int(contest.get("max_selections") or 1)
            chosen = selections.get(cid)
            if chosen is None or chosen == [] or chosen == "":
                validation_warnings.append(f"Skipped/undecided contest: {contest.get('office_title', cid)}")
            elif isinstance(chosen, list) and len(chosen) > max_sel:
                raise ValueError(
                    f"Contest '{contest.get('office_title', cid)}' allows at most {max_sel} selection(s), got {len(chosen)}."
                )

        wid = worksheet_id or _new_id("ballot")
        now = _now_iso()
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO private_election_memory (
                    worksheet_id, election_name, jurisdiction_id, ballot_order_json,
                    selections_json, selection_rules_json, opt_in_post_election_follow, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(worksheet_id) DO UPDATE SET
                    election_name=excluded.election_name,
                    jurisdiction_id=excluded.jurisdiction_id,
                    ballot_order_json=excluded.ballot_order_json,
                    selections_json=excluded.selections_json,
                    selection_rules_json=excluded.selection_rules_json,
                    opt_in_post_election_follow=excluded.opt_in_post_election_follow,
                    updated_at=excluded.updated_at
                """,
                (
                    wid,
                    election_name,
                    jurisdiction_id,
                    json.dumps(ballot_order),
                    json.dumps(selections),
                    json.dumps(selection_rules or {}),
                    1 if opt_in_post_election_follow else 0,
                    now,
                ),
            )
        ws = self.get_election_worksheet(wid)
        assert ws is not None
        ws["validation_warnings"] = validation_warnings
        return ws

    def get_election_worksheet(self, worksheet_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM private_election_memory WHERE worksheet_id = ?", (worksheet_id,)
            ).fetchone()
            if not row:
                return None
            return {
                "worksheet_id": row["worksheet_id"],
                "election_name": row["election_name"],
                "jurisdiction_id": row["jurisdiction_id"],
                "ballot_order": json.loads(row["ballot_order_json"]),
                "selections": json.loads(row["selections_json"]),
                "selection_rules": json.loads(row["selection_rules_json"] or "{}"),
                "reconciliation": json.loads(row["reconciliation_json"] or "{}"),
                "opt_in_post_election_follow": bool(row["opt_in_post_election_follow"]),
                "updated_at": row["updated_at"],
            }

    def reconcile_election_worksheet(
        self,
        *,
        worksheet_id: str,
        official_results: list[dict[str, Any]],
    ) -> dict[str, Any]:
        """Compare private selections against official results, preserving ballot order & unresolved states."""
        ws = self.get_election_worksheet(worksheet_id)
        if not ws:
            raise KeyError(f"Worksheet '{worksheet_id}' not found.")
        res_by_id = {str(r.get("contest_id")): r for r in official_results}
        rows: list[dict[str, Any]] = []
        counts = {
            "total_contests": len(ws["ballot_order"]),
            "selected_won_certified": 0,
            "selected_lost_certified": 0,
            "unofficial_or_projected": 0,
            "recount_or_runoff": 0,
            "unresolved_or_pending": 0,
            "skipped": 0,
        }
        for contest in ws["ballot_order"]:
            cid = str(contest.get("contest_id"))
            chosen_raw = ws["selections"].get(cid)
            chosen_list = chosen_raw if isinstance(chosen_raw, list) else ([chosen_raw] if chosen_raw else [])
            official = res_by_id.get(cid)
            if not chosen_list:
                status = "skipped"
                counts["skipped"] += 1
                winner_names = official.get("winners", []) if official else []
                res_status = official.get("result_status", "unresolved") if official else "unresolved"
            elif not official:
                status = "unresolved"
                counts["unresolved_or_pending"] += 1
                winner_names = []
                res_status = "unresolved"
            else:
                res_status = str(official.get("result_status") or "unresolved")
                if res_status not in VALID_ELECTION_OUTCOME_STATES:
                    res_status = "unresolved"
                winner_names = list(official.get("winners") or [])
                if res_status == "recount_or_runoff":
                    status = "recount_or_runoff"
                    counts["recount_or_runoff"] += 1
                elif res_status in ("unofficial", "projected"):
                    status = f"{res_status}_pending_certification"
                    counts["unofficial_or_projected"] += 1
                elif res_status == "unresolved" or not winner_names:
                    status = "unresolved"
                    counts["unresolved_or_pending"] += 1
                else:
                    matched = any(c in winner_names for c in chosen_list)
                    status = "selected_won_certified" if matched else "selected_lost_certified"
                    counts[status] += 1
            rows.append(
                {
                    "contest_id": cid,
                    "office_title": contest.get("office_title", cid),
                    "user_selections": chosen_list,
                    "official_winners": winner_names,
                    "result_status": res_status,
                    "reconciliation_status": status,
                    "source_url": official.get("source_url", "") if official else "",
                    "published_at": official.get("published_at", "") if official else "",
                }
            )
        reconciliation = {
            "reconciled_at": _now_iso(),
            "summary_counts": counts,
            "rows_in_ballot_order": rows,
            "opt_in_follow_prompt": (
                "Would you like to opt in to public-record updates for any certified winners? "
                "Tracking is never enabled automatically."
            ),
        }
        with self._lock, self._connect() as conn:
            conn.execute(
                "UPDATE private_election_memory SET reconciliation_json = ?, updated_at = ? WHERE worksheet_id = ?",
                (json.dumps(reconciliation), _now_iso(), worksheet_id),
            )
        return reconciliation

    def delete_election_worksheet(self, worksheet_id: str) -> bool:
        with self._lock, self._connect() as conn:
            cur = conn.execute("DELETE FROM private_election_memory WHERE worksheet_id = ?", (worksheet_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Deidentified Evaluation Metrics (STRICTLY ZERO PII / USER PROSE)
    # ------------------------------------------------------------------
    def log_eval_metric(
        self,
        *,
        event_name: str,
        tier_used: str = "tier0",
        model_id: str = "",
        governance_context: str = "",
        compass_decision: str = "allow",
        latency_ms: int = 0,
    ) -> None:
        safe_event, _ = redact_pii(event_name)
        safe_model, _ = redact_pii(model_id)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO evaluation_metrics (
                    metric_id, event_name, tier_used, model_id, governance_context, compass_decision, latency_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (_new_id("met"), safe_event, tier_used, safe_model, governance_context, compass_decision, int(latency_ms), _now_iso()),
            )

    def get_eval_summary(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT event_name, tier_used, compass_decision, COUNT(*) AS cnt FROM evaluation_metrics GROUP BY event_name, tier_used, compass_decision"
            ).fetchall()
            return {"deidentified": True, "aggregates": [dict(r) for r in rows]}

    # ------------------------------------------------------------------
    # Export & Full User-Controlled Wipe
    # ------------------------------------------------------------------
    def export_civic_case(self, case_id: str, *, fmt: str = "markdown") -> dict[str, Any]:
        case = self.get_civic_case(case_id)
        if not case:
            raise KeyError(f"Civic Case '{case_id}' not found.")
        if fmt == "json":
            content = json.dumps(case, indent=2)
        else:
            lines = [
                f"# EchoAction Civic Case — {case['title']}",
                f"- **Case ID:** {case['case_id']}",
                f"- **Governance Context:** {case['governance_context']}",
                f"- **Jurisdiction:** {case['jurisdiction_id'] or case['location_text'] or 'Unspecified'}",
                f"- **Status:** {case['status']}",
                f"- **Opened:** {case['created_at']}",
                "",
                "## User Concern",
                case["user_concern"],
            ]
            if case.get("desired_outcome") and case["desired_outcome"] != case["user_concern"]:
                lines.extend(["", "## Personal Why / Desired Outcome", case["desired_outcome"]])
            if case.get("requested_action"):
                lines.extend(["", "## Specific Ask", case["requested_action"]])
            if case.get("succinct_summary"):
                lines.extend(["", "## Concerns Summary", case["succinct_summary"]])
            if case.get("passions"):
                lines.extend(["", f"- **Passions:** {', '.join(case['passions'])}"])
            lines.extend(["", "## Action Receipts (Follow the Echo)"])
            if not case["receipts"]:
                lines.append("_No action drafts or handoffs recorded yet._")
            for rc in case["receipts"]:
                lines.extend(
                    [
                        f"### {rc['channel'].upper()} -> {rc['recipient_name']} ({rc['recipient_office']})",
                        f"- **State:** `{rc['execution_state']}`",
                        f"- **Destination:** {rc['destination']}",
                        f"- **Draft SHA-256:** `{rc['draft_sha256']}`",
                        f"- **Confirmation #:** {rc['confirmation_number'] or 'None'}",
                        f"- **Response:** {rc['response_summary'] or 'None recorded'}",
                        f"- **Commitment:** {rc['commitment_text'] or 'None'} (Due: {rc['commitment_due_date'] or 'N/A'})",
                        "",
                    ]
                )
            lines.append("## Evidence & Sources")
            for ev in case["evidence"]:
                lines.append(
                    f"- [{ev['title']}]({ev['source_url']}) — `{ev['source_type']}` | retrieved `{ev['retrieved_at']}` | sha256 `{ev['content_sha256'][:12]}`"
                )
            content = "\n".join(lines) + "\n"
        return {"case_id": case_id, "format": fmt, "content": content, "sha256": _sha256_text(content)}

    def wipe_all_user_data(self) -> dict[str, Any]:
        """Complete user-controlled local data wipe (profile, watchlist, cases, receipts, election memory)."""
        with self._lock, self._connect() as conn:
            for tbl in (
                "user_profile",
                "civic_watchlist",
                "civic_case_events",
                "action_receipts",
                "evidence_records",
                "source_corrections",
                "civic_cases",
                "civic_cases_fts",
                "private_election_memory",
            ):
                conn.execute(f"DELETE FROM {tbl}")
        return {"wiped": True, "wiped_at": _now_iso(), "vault_path": str(self.db_path)}

    def stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            return {
                "vault_path": str(self.db_path),
                "cases": conn.execute("SELECT COUNT(*) FROM civic_cases").fetchone()[0],
                "receipts": conn.execute("SELECT COUNT(*) FROM action_receipts").fetchone()[0],
                "watchlist_items": conn.execute("SELECT COUNT(*) FROM civic_watchlist").fetchone()[0],
                "evidence_records": conn.execute("SELECT COUNT(*) FROM evidence_records").fetchone()[0],
                "source_corrections": conn.execute("SELECT COUNT(*) FROM source_corrections").fetchone()[0],
                "election_worksheets": conn.execute("SELECT COUNT(*) FROM private_election_memory").fetchone()[0],
            }
