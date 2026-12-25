"""Local HTTP/REST Daemon & Calm Step-by-Step WCAG 2.1 AA Web/PWA App for Roshi's EchoAction.

Security & Hosting Contract:
  - Binds strictly to ``127.0.0.1`` by default (``local_only``); opt-in ``intranet`` (LAN) mode
    binds ``0.0.0.0`` and protects non-loopback requests with either:
      1. ``Authorization: Bearer <token>`` (for APIs, CLIs, and MCP clients), OR
      2. A signed ``HttpOnly; SameSite=Lax`` session cookie established via a one-tap
         ``/?access_token=<token>`` invite link (immediately 302-redirected to ``/`` to strip
         the token from browser history) or the calm branded LAN sign-in screen.
  - Token reveal & one-tap LAN invite link generation are strictly loopback-only.
  - Canonical URL: ``https://roshi.echoaction.local/`` (default internal port ``8796``).
  - Calm progressive-disclosure UX: single compact header, 4-step guided journey (one focused
    step at a time so overwhelmed citizens are never hit with a wall of cards), native
    ``<dialog>`` Approval Gate, native ``<details>`` drawers for deeper context, Call Mode
    teleprompter, printable formal letters, Follow the Echo, and Zen Mokugyo loader.
"""

from __future__ import annotations

import hashlib
import hmac
import http.cookies
import json
import mimetypes
import socket
import threading
import time
import urllib.parse
import uuid
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from . import CANONICAL_HOSTNAME, CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_ID, SERVICE_NAME, __version__
from .civic_data import (
    SYNTHETIC_ELECTION_FIXTURE,
    detect_governance_and_jurisdiction,
    find_matching_communities,
    find_related_prevote_bills,
    get_portal_guidance,
    list_connectors_catalog,
)
from .desktop_app import (
    SERVICE_WORKER_JS,
    build_web_manifest,
    dismiss_app_install_prompt,
    get_app_status,
    install_local_desktop_app,
    open_dashboard_app,
)
from .engine import (
    RTL_LOCALES,
    build_action_strategy,
    build_relevance_digest,
    compose_civic_action,
    continue_share_conversation,
    converse_intake,
    get_i18n,
    normalize_language,
    open_case_from_bill,
    resolve_constituent_legislators_for_context,
    resolve_receipt_portal_guidance,
)
from .hosting import (
    detect_lan_ipv4_addresses,
    disable_intranet,
    enable_intranet,
    get_effective_bearer_token,
    get_hosting_status,
    is_loopback_request,
    load_hosting_config,
    rotate_hosting_token,
    verify_bearer_token,
)
from .lan_share import bind_http_server_with_fallback, wrap_handler_with_lan_share
from .election_partner import (
    build_partner_demo_package,
    get_election_ballot_guide,
    save_and_optional_reconcile_ballot,
)
from .privacy import load_privacy_policy
from .roshi_ecosystem import ecosystem_status, notify_speech_daemon, register_with_server_manager_async
from .safety_evals import run_civic_safety_evals
from .vault import EchoActionVault, ReceiptIntegrityError

_ASSETS_DIR = Path(__file__).resolve().parent.parent / "assets"
_SESSION_COOKIE_NAME = "echoaction_lan_session"

_SERVER_LOCK = threading.Lock()
_ACTIVE_SERVER: ThreadingHTTPServer | None = None
_ACTIVE_THREAD: threading.Thread | None = None
_ACTIVE_PORT: int = DEFAULT_DASHBOARD_PORT

_SHARE_JOBS_LOCK = threading.Lock()
_SHARE_JOBS: dict[str, dict[str, Any]] = {}


def _prune_share_jobs() -> None:
    cutoff = time.time() - 600.0
    stale = [jid for jid, job in _SHARE_JOBS.items() if job.get("created_at", 0.0) < cutoff]
    for jid in stale:
        _SHARE_JOBS.pop(jid, None)


def _start_share_chat_job(history: list[dict[str, str]], language: str = "en") -> str:
    job_id = uuid.uuid4().hex[:16]
    with _SHARE_JOBS_LOCK:
        _prune_share_jobs()
        _SHARE_JOBS[job_id] = {
            "job_id": job_id,
            "status": "running",
            "partial_reply": "",
            "result": None,
            "error": "",
            "created_at": time.time(),
        }

    def _worker() -> None:
        def _on_partial(text: str) -> None:
            with _SHARE_JOBS_LOCK:
                job = _SHARE_JOBS.get(job_id)
                if job is not None:
                    job["partial_reply"] = text

        try:
            res = continue_share_conversation(
                history=history,
                language=language,
                on_partial=_on_partial,
            )
            with _SHARE_JOBS_LOCK:
                job = _SHARE_JOBS.get(job_id)
                if job is not None:
                    job["status"] = "done"
                    job["partial_reply"] = str(res.get("assistant_reply") or "")
                    job["result"] = res
        except Exception as exc:
            with _SHARE_JOBS_LOCK:
                job = _SHARE_JOBS.get(job_id)
                if job is not None:
                    job["status"] = "error"
                    job["error"] = str(exc)

    threading.Thread(target=_worker, daemon=True).start()
    return job_id


def _session_cookie_value(token: str) -> str:
    return hmac.new(token.encode("utf-8"), b"echoaction-lan-session-v1", hashlib.sha256).hexdigest()


def _verify_session_cookie(cookie_header: str, expected_token: str) -> bool:
    if not expected_token or not cookie_header:
        return False
    jar = http.cookies.SimpleCookie()
    try:
        jar.load(cookie_header)
    except Exception:
        return False
    morsel = jar.get(_SESSION_COOKIE_NAME)
    if not morsel or not morsel.value:
        return False
    return hmac.compare_digest(morsel.value.strip(), _session_cookie_value(expected_token))


def _is_port_open(port: int) -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.25)
    try:
        return s.connect_ex(("127.0.0.1", port)) == 0
    finally:
        s.close()


def _make_handler(vault: EchoActionVault, state_dir: Path | None = None) -> type[BaseHTTPRequestHandler]:
    class EchoActionHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _client_ip(self) -> str:
            return str(self.client_address[0]) if self.client_address else ""

        def _is_authenticated_lan(self) -> bool:
            expected = get_effective_bearer_token(state_dir)
            if not expected:
                return False
            auth_hdr = str(self.headers.get("Authorization") or "")
            if verify_bearer_token(auth_hdr, expected):
                return True
            cookie_hdr = str(self.headers.get("Cookie") or "")
            return _verify_session_cookie(cookie_hdr, expected)

        def _check_access(self, *, require_loopback_only: bool = False, allow_browser_login_page: bool = False) -> bool:
            loopback = is_loopback_request(self._client_ip(), self.headers)
            if require_loopback_only and not loopback:
                self._send_json(
                    {"error": "This endpoint is restricted to local loopback requests."},
                    status=HTTPStatus.FORBIDDEN,
                )
                return False
            cfg = load_hosting_config(state_dir)
            if cfg["mode"] == "local_only" and not loopback:
                self._send_json(
                    {"error": "EchoAction is in LOCAL ONLY mode. Enable intranet hosting to allow LAN clients."},
                    status=HTTPStatus.FORBIDDEN,
                )
                return False
            if cfg["mode"] == "intranet" and cfg["require_auth"] and not loopback:
                if not self._is_authenticated_lan():
                    if allow_browser_login_page:
                        self._send_bytes(LAN_LOGIN_HTML.encode("utf-8"), "text/html; charset=utf-8", status=HTTPStatus.UNAUTHORIZED)
                    else:
                        self._send_json(
                            {"error": "Bearer token or LAN session authentication required for intranet access."},
                            status=HTTPStatus.UNAUTHORIZED,
                        )
                    return False
            return True

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length") or "0")
            if length <= 0:
                return {}
            raw = self.rfile.read(min(length, 2_000_000))
            if not raw:
                return {}
            parsed = json.loads(raw.decode("utf-8"))
            return parsed if isinstance(parsed, dict) else {}

        def _send_bytes(
            self,
            body: bytes,
            content_type: str,
            status: int = 200,
            extra_headers: list[tuple[str, str]] | None = None,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for k, v in extra_headers or []:
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, obj: Any, status: int = 200, extra_headers: list[tuple[str, str]] | None = None) -> None:
            data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self._send_bytes(data, "application/json; charset=utf-8", status=status, extra_headers=extra_headers)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            qs = urllib.parse.parse_qs(parsed.query)

            if path == "/api/v1/health":
                self._send_json(
                    {
                        "status": "ok",
                        "service_id": SERVICE_ID,
                        "service_name": SERVICE_NAME,
                        "version": __version__,
                        "canonical_url": CANONICAL_URL,
                        "canonical_hostname": CANONICAL_HOSTNAME,
                    }
                )
                return

            # Allow public logo on the LAN sign-in screen without exposing any private data
            if path == "/assets/logo.png":
                asset = (_ASSETS_DIR / "logo.png").resolve()
                if asset.exists():
                    self._send_bytes(asset.read_bytes(), "image/png")
                    return

            # One-tap LAN magic invite link: /?access_token=<token> -> sets HttpOnly cookie & redirects cleanly to /
            if path in ("/", "/index.html") and "access_token" in qs:
                cfg = load_hosting_config(state_dir)
                expected = get_effective_bearer_token(state_dir)
                supplied = (qs.get("access_token") or [""])[0].strip()
                if cfg["mode"] == "intranet" and expected and supplied and hmac.compare_digest(supplied, expected):
                    cookie_val = _session_cookie_value(expected)
                    cookie_hdr = f"{_SESSION_COOKIE_NAME}={cookie_val}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800"
                    self.send_response(HTTPStatus.FOUND)
                    self.send_header("Location", "/")
                    self.send_header("Set-Cookie", cookie_hdr)
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    return
                if not is_loopback_request(self._client_ip(), self.headers):
                    self._send_bytes(LAN_LOGIN_HTML.encode("utf-8"), "text/html; charset=utf-8", status=HTTPStatus.UNAUTHORIZED)
                    return

            is_html_page = path in ("/", "/index.html")
            if not self._check_access(allow_browser_login_page=is_html_page):
                return

            if is_html_page:
                req_lang = normalize_language((qs.get("lang") or qs.get("hl") or ["en"])[0])
                html_open = f'<html lang="{req_lang}" dir="rtl">' if req_lang in RTL_LOCALES else f'<html lang="{req_lang}">'
                rendered = DASHBOARD_HTML.replace('<html lang="en">', html_open, 1)
                self._send_bytes(rendered.encode("utf-8"), "text/html; charset=utf-8")
                return

            if path == "/manifest.webmanifest":
                self._send_bytes(
                    json.dumps(build_web_manifest(), indent=2).encode("utf-8"),
                    "application/manifest+json; charset=utf-8",
                )
                return

            if path == "/sw.js":
                self._send_bytes(SERVICE_WORKER_JS.encode("utf-8"), "application/javascript; charset=utf-8")
                return

            if path.startswith("/assets/"):
                fname = Path(path).name
                asset = (_ASSETS_DIR / fname).resolve()
                if asset.parent == _ASSETS_DIR.resolve() and asset.exists() and asset.is_file():
                    ctype, _ = mimetypes.guess_type(str(asset))
                    self._send_bytes(asset.read_bytes(), ctype or "application/octet-stream")
                    return
                self._send_json({"error": "Asset not found"}, status=404)
                return

            if path == "/api/v1/status":
                lang_raw = (qs.get("lang") or qs.get("hl") or ["en"])[0]
                lang_norm = normalize_language(str(lang_raw))
                self._send_json(
                    {
                        "service": SERVICE_NAME,
                        "version": __version__,
                        "canonical_url": CANONICAL_URL,
                        "language": lang_norm,
                        "is_loopback_client": is_loopback_request(self._client_ip(), self.headers),
                        "vault": vault.stats(),
                        "profile": vault.get_profile(),
                        "hosting": get_hosting_status(state_dir=state_dir, port=_ACTIVE_PORT, running=True),
                        "app": get_app_status(state_dir=state_dir),
                        "privacy": load_privacy_policy(state_dir=state_dir),
                        "connectors": list_connectors_catalog(),
                        "ecosystem": ecosystem_status(),
                        "i18n": get_i18n(lang_norm),
                    }
                )
                return

            if path == "/api/v1/evals/safety":
                cat = (qs.get("category") or [""])[0]
                self._send_json(run_civic_safety_evals(category=cat))
                return

            if path == "/api/v1/hosting":
                self._send_json(get_hosting_status(state_dir=state_dir, port=_ACTIVE_PORT, running=True))
                return

            if path == "/api/v1/app/status":
                self._send_json(get_app_status(state_dir=state_dir))
                return

            if path == "/api/v1/profile":
                self._send_json(vault.get_profile())
                return

            if path == "/api/v1/communities":
                q = (qs.get("q") or [""])[0]
                jid = (qs.get("jurisdiction_id") or [""])[0]
                limit = int((qs.get("limit") or ["15"])[0] or 15)
                self._send_json(
                    {
                        "communities": find_matching_communities(
                            concern_text=q,
                            jurisdiction_id=jid,
                            state_dir=state_dir,
                            limit=max(1, min(limit, 30)),
                        )
                    }
                )
                return

            if path == "/api/v1/legislators":
                zip_param = (qs.get("zip") or [""])[0]
                addr_param = (qs.get("address") or [""])[0]
                state_param = (qs.get("state") or [""])[0]
                loc_param = (qs.get("location") or [""])[0]
                self._send_json(
                    resolve_constituent_legislators_for_context(
                        vault=vault,
                        zip_code=zip_param,
                        address=addr_param,
                        state=state_param,
                        location_text=loc_param,
                    )
                )
                return

            if path == "/api/v1/cases":
                q = (qs.get("q") or [""])[0]
                self._send_json({"cases": vault.list_civic_cases(query=q)})
                return

            if path.startswith("/api/v1/cases/"):
                parts = [p for p in path.split("/") if p]
                if len(parts) == 4:
                    case = vault.get_civic_case(parts[3])
                    if not case:
                        self._send_json({"error": "Case not found"}, status=404)
                        return
                    self._send_json(case)
                    return
                if len(parts) == 5 and parts[4] == "export":
                    fmt = (qs.get("format") or ["markdown"])[0]
                    try:
                        self._send_json(vault.export_civic_case(parts[3], fmt=fmt))
                    except KeyError as exc:
                        self._send_json({"error": str(exc)}, status=404)
                    return

            if path == "/api/v1/digest":
                live = ((qs.get("live") or ["false"])[0]).lower() in ("1", "true", "yes")
                self._send_json(build_relevance_digest(vault=vault, include_live_federal_register=live))
                return

            if path == "/api/v1/election/reference":
                self._send_json(SYNTHETIC_ELECTION_FIXTURE)
                return

            if path == "/api/v1/ballot/guide":
                jid = (qs.get("jurisdiction_id") or [""])[0]
                loc = (qs.get("location") or [""])[0]
                zc = (qs.get("zip_code") or [""])[0]
                lang = (qs.get("lang") or ["en"])[0]
                self._send_json(
                    get_election_ballot_guide(
                        vault=vault,
                        jurisdiction_id=jid,
                        location_text=loc,
                        zip_code=zc,
                        language=lang,
                        state_dir=state_dir,
                    )
                )
                return

            if path == "/api/v1/partners/demo":
                pid = (qs.get("partner_id") or [""])[0]
                lang = (qs.get("lang") or ["en"])[0]
                inc = ((qs.get("include_safety") or ["true"])[0]).lower() not in ("0", "false", "no")
                self._send_json(
                    build_partner_demo_package(
                        partner_id=pid,
                        include_safety_summary=inc,
                        language=lang,
                        state_dir=state_dir,
                    )
                )
                return

            if path.startswith("/api/v1/share/chat/job/"):
                job_id = path.rsplit("/", 1)[-1].strip()
                with _SHARE_JOBS_LOCK:
                    job = _SHARE_JOBS.get(job_id)
                    snapshot = dict(job) if job else None
                if not snapshot:
                    self._send_json({"error": "Chat job not found"}, status=404)
                    return
                self._send_json(snapshot)
                return

            self._send_json({"error": f"Not found: {path}"}, status=404)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            # Browser LAN sign-in endpoint (accepts access code, sets HttpOnly session cookie)
            if path == "/api/v1/auth/session":
                cfg = load_hosting_config(state_dir)
                if cfg["mode"] == "local_only" and not is_loopback_request(self._client_ip(), self.headers):
                    self._send_json({"error": "Intranet access is currently disabled."}, status=HTTPStatus.FORBIDDEN)
                    return
                body = self._read_json()
                supplied = str(body.get("token") or "").strip()
                expected = get_effective_bearer_token(state_dir)
                if expected and supplied and hmac.compare_digest(supplied, expected):
                    cookie_val = _session_cookie_value(expected)
                    cookie_hdr = f"{_SESSION_COOKIE_NAME}={cookie_val}; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800"
                    self._send_json({"authenticated": True}, extra_headers=[("Set-Cookie", cookie_hdr)])
                    return
                self._send_json({"error": "Invalid access code. Please check the invite link or token."}, status=HTTPStatus.UNAUTHORIZED)
                return

            loopback_only_paths = (
                "/api/v1/app/open",
                "/api/v1/app/install",
                "/api/v1/app/dismiss-install",
                "/api/v1/hosting/invite-link",
            )
            if path in loopback_only_paths:
                if not self._check_access(require_loopback_only=True):
                    return
            elif not self._check_access():
                return

            try:
                body = self._read_json()

                if path == "/api/v1/hosting/invite-link":
                    # Strictly loopback-only helper so the local owner can copy a one-tap LAN invite link
                    st = get_hosting_status(state_dir=state_dir, port=_ACTIVE_PORT, running=True, include_secret_token=True)
                    tok = str(st.get("bearer_token") or "")
                    lan_ips = detect_lan_ipv4_addresses()
                    # Prefer primary home LAN (10.x / 192.168.x) over virtual WSL 172.x adapters
                    preferred_ips = [ip for ip in lan_ips if ip.startswith(("10.", "192.168."))] or lan_ips
                    primary_ip = preferred_ips[0] if preferred_ips else ""
                    port = int(self.server.server_address[1])  # type: ignore[attr-defined]
                    invite_url = (
                        f"http://{primary_ip}:{port}/?access_token={urllib.parse.quote(tok)}"
                        if (primary_ip and tok)
                        else ""
                    )
                    self._send_json(
                        {
                            "mode": st["mode"],
                            "primary_lan_ip": primary_ip,
                            "port": port,
                            "invite_url": invite_url,
                            "access_code": tok,
                            "note": "Opening the one-tap invite link signs the browser in via an HttpOnly cookie and strips the token from the URL bar.",
                        }
                    )
                    return

                if path == "/api/v1/share/chat/start":
                    raw_hist = body.get("history")
                    hist = raw_hist if isinstance(raw_hist, list) else []
                    job_id = _start_share_chat_job(
                        history=hist,
                        language=str(body.get("language") or "en"),
                    )
                    self._send_json({"job_id": job_id, "status": "running"}, status=HTTPStatus.ACCEPTED)
                    return

                if path == "/api/v1/share/chat":
                    raw_hist = body.get("history")
                    hist = raw_hist if isinstance(raw_hist, list) else []
                    res = continue_share_conversation(
                        history=hist,
                        language=str(body.get("language") or "en"),
                    )
                    self._send_json(res)
                    return

                if path == "/api/v1/converse":
                    raw_passions = body.get("passions")
                    passions = (
                        [str(p).strip() for p in raw_passions if str(p).strip()]
                        if isinstance(raw_passions, list)
                        else None
                    )
                    res = converse_intake(
                        vault=vault,
                        message=str(body.get("message") or ""),
                        location_text=str(body.get("location_text") or ""),
                        personal_why=str(body.get("personal_why") or ""),
                        succinct_summary=str(body.get("succinct_summary") or ""),
                        requested_action=str(body.get("requested_action") or ""),
                        passions=passions,
                        time_available=str(body.get("time_available") or "5m"),
                        language=str(body.get("language") or "en"),
                        open_case=bool(body.get("open_case", True)),
                        state_dir=state_dir,
                        include_live_legislators=bool(body.get("include_live_legislators", False)),
                    )
                    self._send_json(res)
                    return

                if path == "/api/v1/route":
                    concern = str(body.get("concern_text") or "")
                    loc = str(body.get("location_text") or "")
                    time_avail = str(body.get("time_available") or "5m")
                    routing = detect_governance_and_jurisdiction(concern_text=concern, location_text=loc)
                    jid = routing["primary_jurisdiction"]["jurisdiction_id"]
                    bills = find_related_prevote_bills(concern_text=concern, jurisdiction_id=jid)
                    strategy = build_action_strategy(
                        routing=routing,
                        time_available=time_avail,
                        related_bills=bills,
                    )
                    self._send_json(
                        {
                            "authority_map": routing,
                            "action_strategy": strategy,
                            "related_bills": bills,
                            "community_matches": find_matching_communities(
                                concern_text=concern, jurisdiction_id=jid, state_dir=state_dir
                            ),
                        }
                    )
                    return

                if path == "/api/v1/compose":
                    res = compose_civic_action(
                        vault=vault,
                        case_id=str(body.get("case_id") or ""),
                        channel=str(body.get("channel") or "phone_call"),
                        sender_name=str(body.get("sender_name") or ""),
                        sender_city_zip=str(body.get("sender_city_zip") or ""),
                        sender_address=str(body.get("sender_address") or ""),
                        sender_email=str(body.get("sender_email") or ""),
                        sender_phone=str(body.get("sender_phone") or ""),
                        personal_story=str(body.get("personal_story") or ""),
                        requested_action=str(body.get("requested_action") or ""),
                        voice_style=str(body.get("voice_style") or "own_words"),
                        office_index=int(body.get("office_index") or 0),
                        recipient_type=str(body.get("recipient_type") or "office"),
                        org_id=str(body.get("org_id") or ""),
                        state_dir=state_dir,
                        language=str(body.get("language") or "en"),
                    )
                    self._send_json(res)
                    return

                if path == "/api/v1/approve":
                    res = vault.approve_and_open_handoff(
                        receipt_id=str(body.get("receipt_id") or ""),
                        final_draft_text=body.get("final_draft_text"),
                        public_record_warning_ack=bool(body.get("public_record_warning_ack", False)),
                        open_handoff=True,
                    )
                    guidance = resolve_receipt_portal_guidance(vault, res)
                    self._send_json(res | guidance)
                    return

                if path.startswith("/api/v1/cases/") and path.endswith("/call-checklist"):
                    parts = [p for p in path.split("/") if p]
                    if len(parts) == 5 and parts[0] == "api" and parts[1] == "v1" and parts[2] == "cases" and parts[4] == "call-checklist":
                        cid = urllib.parse.unquote(parts[3])
                        raw_map = body.get("checklist") if isinstance(body.get("checklist"), dict) else None
                        res = vault.update_call_checklist(
                            case_id=cid,
                            checklist=raw_map,
                            subject_id=str(body.get("subject_id") or ""),
                            completed=body.get("completed") if "completed" in body and raw_map is None else None,
                        )
                        self._send_json(res)
                        return

                if path == "/api/v1/receipts/outcome":
                    res = vault.update_receipt_outcome(
                        receipt_id=str(body.get("receipt_id") or ""),
                        new_state=str(body.get("new_state") or ""),
                        confirmation_number=str(body.get("confirmation_number") or ""),
                        response_summary=str(body.get("response_summary") or ""),
                        response_kind=str(body.get("response_kind") or ""),
                        commitment_text=str(body.get("commitment_text") or ""),
                        commitment_due_date=str(body.get("commitment_due_date") or ""),
                        commitment_source=str(body.get("commitment_source") or ""),
                    )
                    self._send_json(res)
                    return

                if path == "/api/v1/corrections":
                    res = vault.report_source_error(
                        case_id=str(body.get("case_id") or ""),
                        source_url=str(body.get("source_url") or ""),
                        claim_or_field=str(body.get("claim_or_field") or ""),
                        reported_issue=str(body.get("reported_issue") or ""),
                        suggested_source=str(body.get("suggested_source") or ""),
                    )
                    self._send_json(res)
                    return

                if path == "/api/v1/profile":
                    self._send_json(vault.update_profile(body))
                    return

                if path == "/api/v1/watchlist/sync-passions":
                    raw_passions = body.get("passions")
                    passions = [str(p or "").strip() for p in (raw_passions or []) if str(p or "").strip()]
                    existing = {w["topic"].strip().lower() for w in vault.list_watchlist()}
                    added: list[dict[str, Any]] = []
                    jid = str(body.get("jurisdiction_id") or "")
                    for p in passions:
                        if p.lower() not in existing:
                            added.append(vault.add_watch_item(topic=p, jurisdiction_id=jid, alert_level="digest"))
                            existing.add(p.lower())
                    self._send_json({"added": added, "watchlist": vault.list_watchlist()})
                    return

                if path == "/api/v1/bills/act":
                    res = open_case_from_bill(
                        vault=vault,
                        bill_title=str(body.get("bill_title") or ""),
                        bill_summary=str(body.get("bill_summary") or ""),
                        jurisdiction_id=str(body.get("jurisdiction_id") or "tx_state"),
                        matched_passion=str(body.get("matched_passion") or ""),
                        personal_words=str(body.get("personal_words") or ""),
                        location_text=str(body.get("location_text") or ""),
                        state_dir=state_dir,
                    )
                    self._send_json(res)
                    return

                if path == "/api/v1/watchlist":
                    act = str(body.get("action") or "add")
                    if act == "remove":
                        self._send_json({"removed": vault.remove_watch_item(str(body.get("watch_id") or ""))})
                    else:
                        self._send_json(
                            vault.add_watch_item(
                                topic=str(body.get("topic") or ""),
                                jurisdiction_id=str(body.get("jurisdiction_id") or ""),
                                alert_level=str(body.get("alert_level") or "digest"),
                            )
                        )
                    return

                if path == "/api/v1/speak":
                    text = str(body.get("text") or "").strip()
                    self._send_json(notify_speech_daemon(text[:400], title="Roshi's EchoAction"))
                    return

                if path == "/api/v1/wipe":
                    if not body.get("confirm"):
                        self._send_json({"error": "Pass confirm=true to wipe local user data."}, status=400)
                        return
                    self._send_json(vault.wipe_all_user_data())
                    return

                if path == "/api/v1/hosting":
                    act = str(body.get("action") or "status").strip().lower()
                    if act == "enable_intranet":
                        self._send_json(
                            enable_intranet(
                                state_dir=state_dir,
                                require_auth=bool(body.get("require_auth", True)),
                                rotate_token=bool(body.get("rotate_token", False)),
                                port=_ACTIVE_PORT,
                            )
                        )
                    elif act == "disable_intranet":
                        self._send_json(disable_intranet(state_dir=state_dir, port=_ACTIVE_PORT))
                    elif act == "rotate_token":
                        self._send_json(rotate_hosting_token(state_dir=state_dir, port=_ACTIVE_PORT))
                    else:
                        self._send_json(get_hosting_status(state_dir=state_dir, port=_ACTIVE_PORT, running=True))
                    return

                if path == "/api/v1/app/install":
                    self._send_json(install_local_desktop_app(state_dir=state_dir, url=CANONICAL_URL))
                    return

                if path == "/api/v1/app/dismiss-install":
                    self._send_json(dismiss_app_install_prompt(state_dir=state_dir))
                    return

                if path == "/api/v1/app/open":
                    self._send_json(open_dashboard_app(url=CANONICAL_URL, state_dir=state_dir))
                    return

                if path == "/api/v1/election/reconcile-demo":
                    selections = body.get("selections") or {
                        "race_01_us_senate": "Candidate A (Synthetic)",
                        "race_02_county_comm": "Candidate D (Synthetic)",
                        "race_03_school_board_at_large": ["Trustee 1 (Synthetic)", "Trustee 2 (Synthetic)"],
                    }
                    ws = vault.save_election_worksheet(
                        election_name=SYNTHETIC_ELECTION_FIXTURE["election_name"],
                        jurisdiction_id=SYNTHETIC_ELECTION_FIXTURE["jurisdiction_id"],
                        ballot_order=SYNTHETIC_ELECTION_FIXTURE["ballot_order"],
                        selections=selections,
                    )
                    rec = vault.reconcile_election_worksheet(
                        worksheet_id=ws["worksheet_id"],
                        official_results=SYNTHETIC_ELECTION_FIXTURE["sample_official_results"],
                    )
                    self._send_json(
                        {
                            "worksheet_id": ws["worksheet_id"],
                            "validation_warnings": ws["validation_warnings"],
                            "reconciliation": rec,
                        }
                    )
                    return

                if path == "/api/v1/ballot/reconcile":
                    selections = body.get("selections")
                    if not isinstance(selections, dict):
                        selections = {}
                    res = save_and_optional_reconcile_ballot(
                        vault=vault,
                        selections=selections,
                        jurisdiction_id=str(body.get("jurisdiction_id") or ""),
                        location_text=str(body.get("location_text") or ""),
                        zip_code=str(body.get("zip_code") or ""),
                        election_name=str(body.get("election_name") or ""),
                        opt_in_post_election_follow=bool(body.get("opt_in_post_election_follow", False)),
                        reconcile=bool(body.get("reconcile", True)),
                        language=str(body.get("language") or "en"),
                    )
                    self._send_json(res)
                    return

                self._send_json({"error": f"Unknown endpoint: {path}"}, status=404)
            except ReceiptIntegrityError as exc:
                self._send_json({"error": str(exc), "kind": "receipt_integrity_error"}, status=400)
            except KeyError as exc:
                self._send_json({"error": str(exc)}, status=404)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:
                self._send_json({"error": str(exc)}, status=500)

    return EchoActionHandler


def start_dashboard_server(
    *,
    port: int = DEFAULT_DASHBOARD_PORT,
    vault_dir: Path | str | None = None,
    state_dir: Path | None = None,
) -> tuple[ThreadingHTTPServer, int]:
    """Start an EchoAction HTTP server instance cleanly (also used by automated tests)."""
    cfg = load_hosting_config(state_dir)
    bind_host = "0.0.0.0" if cfg["mode"] == "intranet" else "127.0.0.1"
    vault = EchoActionVault(vault_dir=vault_dir)
    base_handler_cls = _make_handler(vault, state_dir=state_dir)

    def _get_lan_state(_handler: Any) -> dict[str, Any]:
        cur = load_hosting_config(state_dir)
        return {
            "intranet_enabled": cur["mode"] == "intranet",
            "require_auth": bool(cur.get("require_auth", True)),
            "bearer_token": get_effective_bearer_token(state_dir),
            "port": port,
            "lan_ips": detect_lan_ipv4_addresses(),
        }

    wrapped_cls = wrap_handler_with_lan_share(
        base_handler_cls,
        service_name=SERVICE_NAME,
        local_hostname=CANONICAL_HOSTNAME,
        get_state_fn=_get_lan_state,
    )
    server, actual_port, _ = bind_http_server_with_fallback(
        ThreadingHTTPServer,
        bind_host,
        port,
        wrapped_cls,
    )
    return server, actual_port


def ensure_dashboard_running(*, port: int = DEFAULT_DASHBOARD_PORT) -> dict[str, Any]:
    global _ACTIVE_SERVER, _ACTIVE_THREAD, _ACTIVE_PORT
    with _SERVER_LOCK:
        if _ACTIVE_SERVER is not None or _is_port_open(port):
            return get_hosting_status(port=port, running=True)
        server, actual_port = start_dashboard_server(port=port)
        _ACTIVE_SERVER = server
        _ACTIVE_PORT = actual_port
        _ACTIVE_THREAD = threading.Thread(target=server.serve_forever, daemon=True)
        _ACTIVE_THREAD.start()
        register_with_server_manager_async(
            port=actual_port,
            bind_host="0.0.0.0" if load_hosting_config()["mode"] == "intranet" else "127.0.0.1",
            expected_exposure=load_hosting_config()["mode"],
        )
        time.sleep(0.05)
        return get_hosting_status(port=actual_port, running=True)


def stop_dashboard_server() -> dict[str, Any]:
    global _ACTIVE_SERVER, _ACTIVE_THREAD
    with _SERVER_LOCK:
        if _ACTIVE_SERVER is not None:
            _ACTIVE_SERVER.shutdown()
            _ACTIVE_SERVER.server_close()
            _ACTIVE_SERVER = None
            _ACTIVE_THREAD = None
        return get_hosting_status(port=_ACTIVE_PORT, running=False)


def run_dashboard_foreground(*, port: int = DEFAULT_DASHBOARD_PORT) -> None:
    server, actual_port = start_dashboard_server(port=port)
    cfg = load_hosting_config()
    bind_host = "0.0.0.0" if cfg["mode"] == "intranet" else "127.0.0.1"
    register_with_server_manager_async(
        port=actual_port,
        bind_host=bind_host,
        expected_exposure=cfg["mode"],
    )
    print(f"[Roshi's EchoAction] Serving {CANONICAL_URL} (bound {bind_host}:{actual_port}, mode={cfg['mode']})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


# ------------------------------------------------------------------
# Branded Calm LAN Sign-In Screen (for Phone/Tablet Intranet Browsers)
# ------------------------------------------------------------------
LAN_LOGIN_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>EchoAction — Private Home Network Access</title>
  <link rel="icon" type="image/png" href="/assets/logo.png" />
  <style>
    * { box-sizing: border-box; }
    html, body { overflow-x: clip; max-width: 100%; }
    body {
      margin: 0; min-height: 100vh; display: grid; place-items: center; padding: 1.25rem;
      background-color: #08101c;
      background: radial-gradient(circle at top, #10243d 0%, #08101c 65%);
      color: #f1f5f9; font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
    }
    .sr-only {
      position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
      overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
    }
    .box {
      width: 100%; max-width: 420px; background: #0f1b2e; border: 1px solid rgba(212, 168, 83, 0.3);
      border-radius: 18px; padding: 1.75rem; text-align: center; box-shadow: 0 24px 60px rgba(0,0,0,0.45);
    }
    img { width: 76px; height: 76px; margin-bottom: 0.6rem; }
    h1 { margin: 0.2rem 0 0.4rem; font-size: 1.35rem; color: #f2cf83; }
    p { color: #a6bbd4; font-size: 0.94rem; line-height: 1.5; margin-bottom: 1.25rem; }
    input {
      width: 100%; box-sizing: border-box; padding: 0.8rem 0.9rem; border-radius: 12px;
      border: 1px solid rgba(56, 189, 248, 0.35); background: #08101c; color: #f1f5f9;
      font: inherit; font-size: max(16px, 1rem); margin-bottom: 0.85rem; min-height: 44px;
    }
    input:focus-visible, button:focus-visible { outline: 2px solid #38bdf8; outline-offset: 2px; }
    button {
      width: 100%; min-height: 44px; padding: 0.8rem; border-radius: 12px; border: 1px solid #d4a853;
      background-color: #0284c7;
      background: linear-gradient(135deg, #0f766e, #0284c7); color: #fff; font-weight: 700;
      font-size: 1rem; cursor: pointer; touch-action: manipulation;
    }
    .err { color: #fca5a5; font-size: 0.88rem; margin-top: 0.75rem; min-height: 1.2rem; }
    @media (max-width: 480px) {
      body { padding: 0.85rem; }
      .box { padding: 1.35rem 1.1rem; }
    }
    @media (prefers-reduced-motion: reduce) {
      *, *::before, *::after { transition: none !important; animation: none !important; }
    }
    .skip-link {
      position: absolute; left: 0.75rem; top: -4rem; z-index: 9999;
      padding: 0.65rem 1rem; min-height: 44px; border-radius: 10px;
      background: #08101c; color: #f2cf83; border: 2px solid #38bdf8; font-weight: 700; text-decoration: none;
      display: inline-flex; align-items: center;
    }
    .skip-link:focus { top: 0.75rem; }
    .gate-lang-row { display: flex; justify-content: flex-end; margin-bottom: 0.5rem; }
    .gate-lang-select { width: auto; min-height: 44px; margin-bottom: 0; font-size: 0.9rem; padding: 0.35rem 0.65rem; }
  </style>
</head>
<body>
  <a id="login-skip" class="skip-link" href="#code">Skip to access form</a>
  <main class="box">
    <div class="gate-lang-row">
      <select id="login-lang" class="gate-lang-select" aria-label="Language">
        <option value="en">EN</option>
        <option value="es">ES</option>
        <option value="zh">中文</option>
        <option value="ja">日本語</option>
        <option value="ko">한국어</option>
        <option value="vi">Tiếng Việt</option>
        <option value="ar">العربية</option>
        <option value="tl">Tagalog</option>
        <option value="fr">FR</option>
        <option value="de">DE</option>
      </select>
    </div>
    <img src="/assets/logo.png" alt="EchoAction" width="76" height="76" />
    <h1>EchoAction</h1>
    <p id="login-desc">This private home-network session is protected so your civic notes stay yours. Enter your access code (or open your one-tap invite link).</p>
    <form id="login-form">
      <label for="code" class="sr-only">Access code</label>
      <input id="code" type="password" placeholder="Access code (rsh_...)" autocomplete="current-password" required autofocus />
      <button id="login-submit" type="submit">Enter EchoAction</button>
      <div id="err" class="err" role="alert" aria-live="assertive"></div>
    </form>
  </main>
  <script>
    (function initGateLocale() {
      const supported = ['en', 'es', 'zh', 'ja', 'ko', 'vi', 'ar', 'tl', 'fr', 'de'];
      const aliases = { fil: 'tl' };
      const copy = {
        en: { dir: 'ltr', skip: 'Skip to access form', desc: 'This private home-network session is protected so your civic notes stay yours. Enter your access code (or open your one-tap invite link).', label: 'Access code', btn: 'Enter EchoAction' },
        es: { dir: 'ltr', skip: 'Ir al formulario', desc: 'Esta sesión privada de red local protege tus notas cívicas. Ingresa tu código de acceso.', label: 'Código de acceso', btn: 'Entrar a EchoAction' },
        zh: { dir: 'ltr', skip: '跳至访问表单', desc: '此家庭内网会话受保护以确保您的公民笔记仅属于您。请输入访问码。', label: '访问码', btn: '进入 EchoAction' },
        ja: { dir: 'ltr', skip: '入力フォームへスキップ', desc: 'この自宅ネットワークセッションは保護されています。アクセスコードを入力してください。', label: 'アクセスコード', btn: 'EchoAction に入る' },
        ko: { dir: 'ltr', skip: '입력 양식으로 건너뛰기', desc: '이 홈 네트워크 세션은 시민 메모 보호를 위해 잠겨 있습니다. 액세스 코드를 입력하세요.', label: '액세스 코드', btn: 'EchoAction 시작' },
        vi: { dir: 'ltr', skip: 'Chuyển tới biểu mẫu', desc: 'Phiên mạng nội bộ này được bảo vệ để giữ riêng tư ghi chú của bạn. Hãy nhập mã truy cập.', label: 'Mã truy cập', btn: 'Vào EchoAction' },
        ar: { dir: 'rtl', skip: 'التخطي إلى نموذج الدخول', desc: 'هذه الجلسة المنزلية محمية للحفاظ على خصوصية ملاحظاتك المدنية. أدخل رمز الوصول.', label: 'رمز الوصول', btn: 'الدخول إلى EchoAction' },
        tl: { dir: 'ltr', skip: 'Lumaktaw sa form', desc: 'Protektado ang pribadong sesyong ito para manatiling sa iyo ang iyong mga tala. Ilagay ang access code.', label: 'Access code', btn: 'Pumasok sa EchoAction' },
        fr: { dir: 'ltr', skip: 'Aller au formulaire', desc: 'Cette session réseau privée protège vos notes civiques. Entrez votre code d’accès.', label: 'Code d’accès', btn: 'Entrer dans EchoAction' },
        de: { dir: 'ltr', skip: 'Zum Anmeldeformular', desc: 'Diese private Heimnetzwerk-Sitzung schützt Ihre Notizen. Geben Sie Ihren Zugangscode ein.', label: 'Zugangscode', btn: 'EchoAction öffnen' }
      };
      function norm(t) {
        if (!t || typeof t !== 'string') return '';
        try {
          if (typeof Intl !== 'undefined' && typeof Intl.Locale === 'function') {
            const p = (new Intl.Locale(t.trim()).language || '').toLowerCase();
            const m = aliases[p] || p;
            if (supported.includes(m)) return m;
          }
        } catch (_) {}
        const b = t.trim().toLowerCase().split(/[-_]/)[0];
        const m = aliases[b] || b;
        return supported.includes(m) ? m : '';
      }
      let lang = '';
      try { const p = new URLSearchParams(location.search); lang = norm(p.get('lang') || p.get('hl') || ''); } catch (_) {}
      if (!lang) { try { lang = norm(localStorage.getItem('roshi_echoaction_lang') || ''); } catch (_) {} }
      if (!lang) {
        const list = Array.isArray(navigator.languages) && navigator.languages.length ? navigator.languages : [navigator.language || 'en'];
        for (const t of list) { const m = norm(t); if (m) { lang = m; break; } }
      }
      lang = lang || 'en';
      function apply(l) {
        const c = copy[l] || copy.en;
        document.documentElement.lang = l;
        document.documentElement.dir = c.dir;
        const sel = document.getElementById('login-lang');
        if (sel) sel.value = l;
        document.getElementById('login-skip').textContent = c.skip;
        document.getElementById('login-desc').textContent = c.desc;
        const lbl = document.querySelector('label[for="code"]'); if (lbl) lbl.textContent = c.label;
        document.getElementById('login-submit').textContent = c.btn;
      }
      apply(lang);
      const sel = document.getElementById('login-lang');
      if (sel) sel.addEventListener('change', () => {
        const next = norm(sel.value) || 'en';
        try { localStorage.setItem('roshi_echoaction_lang', next); } catch (_) {}
        apply(next);
      });
    })();
    document.getElementById('login-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const err = document.getElementById('err');
      err.textContent = '';
      const token = document.getElementById('code').value.trim();
      const res = await fetch('/api/v1/auth/session', {
        method: 'POST', headers: {'Content-Type': 'application/json'},
        body: JSON.stringify({ token }),
      });
      if (res.ok) { location.href = '/'; }
      else {
        const d = await res.json().catch(() => ({}));
        err.textContent = d.error || 'Access code did not match.';
      }
    });
  </script>
</body>
</html>
"""


# ------------------------------------------------------------------
# Calm, Progressive-Disclosure, Zero-Overwhelm EchoAction UI
# ------------------------------------------------------------------
DASHBOARD_HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>EchoAction — One Calm Step at a Time</title>
  <link rel="manifest" href="/manifest.webmanifest" />
  <link rel="icon" type="image/png" href="/assets/logo.png" />
  <meta name="theme-color" content="#08101c" />
  <style>
    :root {
      --bg: #08101c;
      --surface: #0e1a2d;
      --surface-soft: #132238;
      --surface-hover: #192d4a;
      --border: rgba(212, 168, 83, 0.22);
      --border-soft: rgba(148, 163, 184, 0.18);
      --text: #f1f5f9;
      --text-soft: #cbd5e1;
      --muted: #a6bbd4;
      --gold: #e6bf6d;
      --gold-soft: #f2cf83;
      --teal: #14b8a6;
      --cyan: #38bdf8;
      --ok: #34d399;
      --warn: #fbbf24;
      --danger: #f87171;
      --radius: 18px;
    }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; overflow-x: clip; max-width: 100%; }
    body {
      margin: 0;
      font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      background: radial-gradient(ellipse at top, #10233d 0%, var(--bg) 62%);
      background-color: var(--bg);
      color: var(--text);
      font-size: 16px;
      line-height: 1.65;
      min-height: 100vh;
      overflow-x: clip;
      max-width: 100%;
    }
    .sr-only {
      position: absolute; width: 1px; height: 1px; padding: 0; margin: -1px;
      overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; border: 0;
    }
    .skip-link {
      position: absolute; left: 0.75rem; top: -4rem; z-index: 9999;
      padding: 0.65rem 1.05rem; min-height: 44px; border-radius: 10px;
      background: #08101c; color: #f2cf83; border: 2px solid var(--cyan);
      font-weight: 700; text-decoration: none; display: inline-flex; align-items: center;
    }
    .skip-link:focus { top: 0.75rem; }
    a { color: var(--cyan); text-decoration-thickness: 1px; text-underline-offset: 3px; overflow-wrap: anywhere; }
    button, .btn-link {
      font: inherit;
      cursor: pointer;
      border-radius: 12px;
      border: 1px solid var(--border-soft);
      background: var(--surface-soft);
      color: var(--text);
      padding: 0.65rem 1.05rem;
      min-height: 44px;
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 0.4rem;
      text-decoration: none;
      text-align: center;
      line-height: 1.3;
      touch-action: manipulation;
      transition: background 0.15s ease, border-color 0.15s ease, transform 0.1s ease;
    }
    button:hover, .btn-link:hover { background: var(--surface-hover); border-color: var(--gold); }
    button:focus-visible, .btn-link:focus-visible, input:focus-visible, textarea:focus-visible, select:focus-visible, summary:focus-visible {
      outline: 2px solid var(--cyan);
      outline-offset: 2px;
    }
    button.primary, .btn-link.primary {
      background: linear-gradient(135deg, #0d9488, #0284c7);
      border-color: rgba(56, 189, 248, 0.55);
      color: #fff;
      font-weight: 600;
    }
    button.primary:hover, .btn-link.primary:hover { filter: brightness(1.07); }
    button.gold, .btn-link.gold {
      background: linear-gradient(135deg, #b8872d, #d4a853);
      border-color: var(--gold);
      color: #08101c;
      font-weight: 700;
    }
    button.ghost, .btn-link.ghost {
      background: transparent;
      border-color: transparent;
      color: var(--muted);
    }
    button.ghost:hover, .btn-link.ghost:hover { color: var(--text); background: rgba(255,255,255,0.05); border-color: transparent; }
    button.danger {
      border-color: rgba(248, 113, 113, 0.45);
      color: #fecaca;
      background: rgba(127, 29, 29, 0.28);
    }
    button.is-copied {
      border-color: var(--ok) !important;
      background: rgba(16, 185, 129, 0.22) !important;
      color: #ecfdf5 !important;
    }
    input, textarea, select {
      width: 100%;
      font: inherit;
      font-size: max(16px, 1rem);
      background: #091323;
      color: var(--text);
      border: 1px solid rgba(148, 163, 184, 0.28);
      border-radius: 12px;
      padding: 0.78rem 0.95rem;
      min-height: 44px;
    }
    input[type="checkbox"] {
      width: 22px;
      height: 22px;
      min-height: 22px;
      padding: 0;
      accent-color: var(--teal);
      flex-shrink: 0;
      cursor: pointer;
    }
    textarea { min-height: 112px; resize: vertical; }
    .draft-editor {
      min-height: 220px;
      font-family: ui-monospace, Consolas, monospace;
      font-size: 0.92rem;
      line-height: 1.55;
    }

    /* Compact single-row top bar on desktop; clean wrapping on phones */
    .top-bar {
      position: sticky; top: 0; z-index: 15;
      background: rgba(8, 16, 28, 0.92);
      backdrop-filter: blur(12px);
      border-bottom: 1px solid rgba(212, 168, 83, 0.22);
      padding: 0.65rem 1.2rem;
      display: flex; align-items: center; justify-content: space-between; gap: 0.75rem;
    }
    .top-bar::after {
      content: "";
      position: absolute; left: 0; right: 0; bottom: -1px; height: 2px; pointer-events: none;
      background: linear-gradient(90deg, transparent 0%, rgba(56, 189, 248, 0.42) 22%, rgba(242, 207, 131, 0.88) 50%, rgba(56, 189, 248, 0.42) 78%, transparent 100%);
    }
    .brand { display: flex; align-items: center; gap: 0.7rem; text-decoration: none; color: inherit; min-width: 0; }
    .brand img { width: 38px; height: 38px; object-fit: contain; flex-shrink: 0; }
    .brand-title { font-size: 1.08rem; font-weight: 700; color: var(--gold); letter-spacing: 0.01em; line-height: 1.2; }
    .brand-sub { font-size: 0.76rem; color: var(--muted); }
    .top-actions { display: flex; align-items: center; gap: 0.45rem; flex-wrap: wrap; justify-content: flex-end; min-width: 0; }
    .icon-btn { padding: 0.45rem 0.78rem; font-size: 0.88rem; border-radius: 999px; min-height: 44px; white-space: nowrap; }
    select.icon-btn { width: auto; padding: 0.4rem 0.65rem; min-height: 44px; }

    /* Centered calm reading sanctuary */
    main {
      max-width: 740px;
      margin: 0 auto;
      padding: 1.6rem 1.15rem 3.5rem;
    }

    /* Responsive field & action layouts */
    .contact-fields-grid {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 0.65rem;
      margin-bottom: 0.65rem;
    }
    .inline-search-row {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      gap: 0.5rem;
      align-items: center;
    }
    .office-actions-row,
    .community-actions,
    .call-action-bar,
    .portal-actions-grid,
    .handoff-outcome-grid,
    .step1-actions,
    .step4-actions {
      display: flex;
      gap: 0.55rem;
      flex-wrap: wrap;
      align-items: center;
    }
    .office-actions-row { margin-top: 0.55rem; }
    .office-link-pill {
      padding: 0.48rem 0.85rem;
      border-radius: 10px;
      font-size: 0.9rem;
    }

    /* Gentle Step Progress Indicator */
    .stepper {
      display: flex; align-items: center; justify-content: center; gap: 0.5rem;
      margin-bottom: 1.4rem; font-size: 0.82rem; color: var(--muted); flex-wrap: wrap;
    }
    .step-dot {
      display: inline-flex; align-items: center; gap: 0.35rem;
      padding: 0.25rem 0.65rem; border-radius: 999px;
      border: 1px solid transparent; transition: all 0.2s ease;
    }
    .step-dot.active {
      color: var(--gold-soft); border-color: rgba(212, 168, 83, 0.48);
      background: rgba(212, 168, 83, 0.14); font-weight: 600;
    }
    .step-dot.done { color: var(--teal); cursor: pointer; }
    .step-sep { opacity: 0.3; }

    .sanctuary-card {
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius);
      padding: 1.6rem;
      box-shadow: 0 18px 48px rgba(0, 0, 0, 0.28);
      margin-bottom: 1.1rem;
    }
    .sanctuary-card h2 {
      margin: 0 0 0.5rem;
      font-size: 1.45rem;
      line-height: 1.3;
      font-weight: 700;
      letter-spacing: -0.01em;
    }
    .lead { color: var(--text-soft); margin: 0 0 1.25rem; font-size: 1.02rem; }
    .muted { color: var(--muted); font-size: 0.9rem; }

    .chips { display: flex; flex-wrap: wrap; gap: 0.45rem; margin: 0.85rem 0 1.1rem; }
    .chip {
      font-size: 0.88rem; padding: 0.48rem 0.9rem; border-radius: 999px; min-height: 44px;
      background: rgba(20, 184, 166, 0.08); border-color: rgba(20, 184, 166, 0.28); color: #ccfbf1;
    }
    .chip:hover { background: rgba(20, 184, 166, 0.2); border-color: var(--teal); }

    /* Calm Step 1 Guided Conversation Thread */
    .chat-thread {
      display: flex; flex-direction: column; gap: 0.7rem;
      margin: 0.5rem 0 1rem;
      max-height: 460px; overflow-y: auto; padding-right: 0.25rem;
    }
    .chat-msg {
      max-width: 90%; padding: 0.8rem 1.05rem; border-radius: 16px;
      font-size: 0.96rem; line-height: 1.55;
    }
    .chat-body { white-space: pre-wrap; }
    .chat-msg.ai {
      align-self: flex-start;
      background: rgba(15, 29, 51, 0.95);
      border: 1px solid rgba(212, 168, 83, 0.26);
      color: var(--text);
      border-bottom-left-radius: 5px;
    }
    .chat-msg.user {
      align-self: flex-end;
      background: rgba(20, 184, 166, 0.16);
      border: 1px solid rgba(20, 184, 166, 0.42);
      color: #f0fdfa;
      border-bottom-right-radius: 5px;
    }
    .chat-msg.typing {
      opacity: 0.82;
      font-style: italic;
      color: var(--text-soft);
    }
    .chat-role {
      font-size: 0.72rem; font-weight: 700; letter-spacing: 0.03em;
      text-transform: uppercase; margin-bottom: 0.25rem; opacity: 0.85;
    }
    .chat-msg.ai .chat-role { color: var(--gold); }
    .chat-msg.user .chat-role { color: #5eead4; }
    .captured-strip {
      background: rgba(10, 21, 39, 0.75);
      border: 1px solid rgba(20, 184, 166, 0.28);
      border-radius: 14px; padding: 0.85rem 1rem; margin: 0.85rem 0;
      font-size: 0.88rem;
    }
    .captured-item { margin: 0.28rem 0; color: var(--text-soft); }
    .captured-item strong { color: var(--gold); }

    /* Segmented Voice Style Switch (My Own Words vs More Succinct) */
    .voice-toggle {
      display: inline-flex; padding: 0.24rem; border-radius: 999px;
      background: #091323; border: 1px solid var(--border-soft); gap: 0.25rem;
      max-width: 100%;
    }
    .voice-pill {
      padding: 0.42rem 0.92rem; border-radius: 999px; border: 1px solid transparent;
      background: transparent; color: var(--muted); font-size: 0.86rem; font-weight: 600;
      min-height: 40px;
    }
    .voice-pill.active {
      background: rgba(20, 184, 166, 0.22);
      border-color: rgba(20, 184, 166, 0.55);
      color: #f0fdfa;
    }

    /* Friendly tap-cards for Time & Action choices */
    .choice-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 0.65rem; margin: 0.65rem 0 1.2rem; }
    .choice-tile {
      text-align: left; align-items: flex-start; justify-content: center;
      padding: 0.85rem; border-radius: 14px; min-width: 0; min-height: 44px;
      background: #0a1425; border: 1px solid var(--border-soft);
      display: flex; flex-direction: column; gap: 0.2rem;
    }
    .choice-tile.selected {
      border-color: var(--teal);
      background: rgba(20, 184, 166, 0.14);
      box-shadow: 0 0 0 1px rgba(20, 184, 166, 0.35);
    }
    .choice-tile strong { font-size: 0.98rem; color: var(--text); }
    .choice-tile span { font-size: 0.8rem; color: var(--muted); text-align: left; }

    .action-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 0.75rem; margin-top: 0.9rem; }
    .action-card {
      text-align: left; align-items: flex-start; justify-content: flex-start;
      padding: 1rem; border-radius: 14px; min-width: 0; min-height: 44px; width: 100%;
      background: #0a1527; border: 1px solid var(--border-soft);
      display: flex; flex-direction: column; gap: 0.35rem;
    }
    .action-card .muted { text-align: left; }
    .action-card.recommended {
      border-color: rgba(212, 168, 83, 0.55);
      background: linear-gradient(160deg, rgba(20, 184, 166, 0.12), rgba(212, 168, 83, 0.09));
    }
    .badge {
      display: inline-flex; align-items: center; gap: 0.3rem; width: fit-content;
      padding: 0.18rem 0.55rem; border-radius: 999px; font-size: 0.72rem; font-weight: 700;
      border: 1px solid var(--border); background: rgba(20, 36, 61, 0.9); color: var(--gold);
    }
    .badge.teal { color: #5eead4; border-color: rgba(20, 184, 166, 0.45); background: rgba(20, 184, 166, 0.12); }
    .badge.ok { color: var(--ok); border-color: rgba(52, 211, 153, 0.45); }
    .badge.warn { color: var(--warn); border-color: rgba(251, 191, 36, 0.45); }

    .spotlight-box {
      background: #0a1527; border: 1px solid rgba(56, 189, 248, 0.28);
      border-radius: 14px; padding: 1.15rem; margin: 1rem 0;
    }
    .heads-up {
      display: flex; gap: 0.65rem; align-items: flex-start;
      background: rgba(212, 168, 83, 0.1); border: 1px solid rgba(212, 168, 83, 0.32);
      border-radius: 12px; padding: 0.8rem 0.95rem; margin: 0.9rem 0; font-size: 0.92rem;
    }

    /* Native accessible <details> disclosures (Modern Web Guidance) */
    details.calm-drawer {
      background: rgba(10, 21, 39, 0.72);
      border: 1px solid var(--border-soft);
      border-radius: 14px;
      margin-bottom: 0.65rem;
      overflow: hidden;
    }
    details.calm-drawer > summary {
      list-style: none;
      display: flex; align-items: center; gap: 0.6rem;
      padding: 0.9rem 1.05rem;
      cursor: pointer; font-weight: 600; color: var(--text-soft);
    }
    details.calm-drawer > summary::-webkit-details-marker { display: none; }
    details.calm-drawer > summary::before {
      content: "▸"; display: inline-block; color: var(--gold);
      transition: transform 0.2s ease;
    }
    details.calm-drawer[open] > summary::before { transform: rotate(90deg); }
    details.calm-drawer > .drawer-body {
      padding: 0 1.05rem 1rem;
      border-top: 1px solid rgba(148, 163, 184, 0.12);
    }
    details.calm-drawer::details-content {
      interpolate-size: allow-keywords;
      contain: layout;
    }

    .crisis-box {
      background: rgba(127, 29, 29, 0.34); border: 2px solid var(--danger);
      border-radius: var(--radius); padding: 1.35rem; margin-bottom: 1rem;
    }
    .call-teleprompter {
      font-size: clamp(1rem, 3.8vw, 1.15rem);
      line-height: 1.7;
      background: #071220;
      border: 1px solid var(--teal);
      border-radius: 14px;
      padding: 1.2rem;
      white-space: pre-wrap;
      overflow-wrap: anywhere;
      max-height: 56vh;
      overflow-y: auto;
      overscroll-behavior-y: auto;
      -webkit-overflow-scrolling: touch;
    }
    .letter-paper {
      background: #ffffff; color: #111827;
      font-family: Georgia, "Times New Roman", serif;
      padding: 1.8rem; border-radius: 10px; white-space: pre-wrap; line-height: 1.65;
      overflow-wrap: anywhere;
    }

    /* Native <dialog> (Modern Web Guidance) */
    dialog {
      background: var(--surface);
      color: var(--text);
      border: 1px solid var(--gold);
      border-radius: 18px;
      max-width: 660px;
      width: calc(100% - 2rem);
      max-height: 90vh;
      padding: 1.45rem;
      box-shadow: 0 28px 70px rgba(0, 0, 0, 0.65);
    }
    dialog:modal { overscroll-behavior: contain; }
    dialog::backdrop {
      background: rgba(4, 9, 18, 0.8);
      backdrop-filter: blur(4px);
      overflow: hidden;
      overscroll-behavior: contain;
    }
    dialog h1 { margin: 0 0 0.5rem; font-size: 1.3rem; color: var(--gold); }

    /* Zen Mokugyo & Mallet Loader (Roshi Ecosystem Rule 9) */
    .mokugyo-overlay {
      display: flex; flex-direction: column; align-items: center; justify-content: center;
      gap: 0.7rem; padding: 2rem 1.2rem; border-radius: var(--radius);
      background: var(--surface); border: 1px solid var(--border);
      margin-bottom: 1rem; text-align: center;
    }
    .mokugyo-stage { position: relative; width: 112px; height: 92px; }
    .mokugyo-body {
      position: absolute; bottom: 4px; left: 16px; width: 76px; height: 76px; object-fit: contain;
      animation: mokugyoPulse 1.1s ease-in-out infinite;
    }
    .mokugyo-mallet {
      position: absolute; top: 0; right: 6px; width: 64px; height: 64px; object-fit: contain;
      transform-origin: 82% 82%;
      animation: malletTap 1.1s ease-in-out infinite;
    }
    .mokugyo-ripple {
      position: absolute; top: 18px; left: 32px; width: 44px; height: 44px;
      border-radius: 50%; border: 2px solid var(--gold); opacity: 0;
      animation: rippleRing 1.1s ease-out infinite;
    }
    @keyframes malletTap {
      0%, 100% { transform: rotate(18deg); }
      35% { transform: rotate(-16deg); }
      55% { transform: rotate(10deg); }
    }
    @keyframes mokugyoPulse {
      0%, 30%, 100% { transform: scale(1); }
      40% { transform: scale(1.04, 0.96); }
    }
    @keyframes rippleRing {
      0%, 32% { transform: scale(0.4); opacity: 0; }
      42% { opacity: 0.85; border-color: var(--gold); }
      100% { transform: scale(2.1); opacity: 0; border-color: var(--cyan); }
    }

    .seg-badge {
      display: inline-block; font-size: 0.7rem; font-weight: 700; padding: 0.14rem 0.48rem;
      border-radius: 6px; margin-right: 0.35rem; background: rgba(56, 189, 248, 0.16); color: var(--cyan);
    }

    /* Call Mode: First-Time Caller Explainer + Interactive 1-Subject Checklist + Celebration */
    .caller-guide-card {
      border-color: rgba(20, 184, 166, 0.35);
      background: rgba(13, 148, 136, 0.08);
      margin-bottom: 0.85rem;
    }
    .call-todo-card,
    .call-checklist-card {
      position: relative;
      overflow: hidden;
      background: #0a1527;
      border: 1px solid rgba(212, 168, 83, 0.32);
      border-radius: 14px;
      padding: 1rem 1.1rem;
    }
    .call-progress-track {
      width: 100%; height: 10px; border-radius: 999px;
      background: rgba(148, 163, 184, 0.18); overflow: hidden;
    }
    .call-progress-fill {
      height: 100%; border-radius: 999px;
      background: linear-gradient(90deg, var(--teal), var(--gold));
      transition: width 0.3s ease;
    }
    .call-todo-row {
      display: flex; align-items: center; gap: 0.45rem;
      min-height: 48px;
      padding: 0.4rem 0.65rem; border-radius: 11px;
      border: 1px solid var(--border-soft);
      background: rgba(15, 29, 51, 0.72);
      transition: border-color 0.15s ease, background 0.15s ease;
    }
    .call-todo-row.active-subject {
      border-color: var(--cyan);
      background: rgba(56, 189, 248, 0.11);
    }
    .call-todo-row.is-done {
      border-color: rgba(52, 211, 153, 0.4);
      background: rgba(52, 211, 153, 0.08);
    }
    .call-todo-check-wrap {
      min-width: 44px; min-height: 44px;
      display: inline-flex; align-items: center; justify-content: center;
      flex-shrink: 0; cursor: pointer;
      margin: -0.2rem 0 -0.2rem -0.35rem;
    }
    .call-todo-check {
      width: 22px; height: 22px; min-height: 22px; flex-shrink: 0; accent-color: var(--teal); cursor: pointer;
    }
    .call-todo-btn {
      flex: 1; min-width: 0; min-height: 44px;
      justify-content: flex-start; text-align: left;
      padding: 0.35rem 0.25rem;
      border: none; background: transparent; color: var(--text); font-size: 0.94rem;
      overflow-wrap: anywhere;
    }
    .call-todo-btn:hover { background: transparent; border-color: transparent; color: var(--cyan); }
    .call-todo-row.is-done .call-todo-btn { text-decoration: line-through; color: var(--muted); }
    .call-todo-status { flex-shrink: 0; white-space: nowrap; }
    .portal-steps-list {
      margin: 0.35rem 0 0;
      padding-left: 1.2rem;
      font-size: 0.9rem;
      line-height: 1.5;
    }
    .portal-steps-list li + li { margin-top: 0.25rem; }
    .call-celebration {
      position: relative; overflow: hidden;
      margin-top: 0.7rem; padding: 0.65rem 0.9rem; border-radius: 12px;
      border: 1px solid rgba(52, 211, 153, 0.5);
      background: linear-gradient(135deg, rgba(20, 184, 166, 0.18), rgba(212, 168, 83, 0.14));
      color: #ecfdf5; font-size: 0.9rem; font-weight: 600;
    }
    .call-confetti-stage {
      position: absolute; inset: 0; pointer-events: none; overflow: hidden;
    }
    .call-confetti-dot {
      position: absolute; width: 7px; height: 7px; border-radius: 2px;
      animation: confettiPop 0.95s ease-out forwards;
    }
    @keyframes confettiPop {
      0% { transform: translateY(8px) scale(0.5) rotate(0deg); opacity: 1; }
      100% { transform: translateY(-28px) translateX(var(--dx, 14px)) scale(1) rotate(220deg); opacity: 0; }
    }

    /* Official Portal Maze Buster type badges */
    .portal-type-pill {
      display: inline-flex; align-items: center; gap: 0.35rem;
      padding: 0.22rem 0.65rem; border-radius: 999px;
      font-size: 0.78rem; font-weight: 700; margin-bottom: 0.45rem;
    }
    .portal-type-pill.lookup {
      background: rgba(251, 191, 36, 0.16); color: #fde68a; border: 1px solid rgba(251, 191, 36, 0.45);
    }
    .portal-type-pill.direct {
      background: rgba(52, 211, 153, 0.16); color: #a7f3d0; border: 1px solid rgba(52, 211, 153, 0.45);
    }
    .portal-type-pill.locator {
      background: rgba(56, 189, 248, 0.16); color: #bae6fd; border: 1px solid rgba(56, 189, 248, 0.45);
    }
    .portal-prefill-badge {
      vertical-align: middle;
    }
    .why-cue {
      display: flex; gap: 0.45rem; align-items: flex-start;
      margin: 0.45rem 0 0.65rem; padding: 0.5rem 0.75rem;
      border-radius: 10px;
      background: rgba(20, 184, 166, 0.08);
      border-left: 3px solid var(--teal);
      font-size: 0.85rem; line-height: 1.45; color: var(--text-soft);
    }
    .why-cue strong { color: #5eead4; }
    .legislators-panel {
      background: #0a1527;
      border: 1px solid rgba(20, 184, 166, 0.32);
      border-radius: 14px;
      padding: 1rem 1.1rem;
      margin: 0.9rem 0;
    }
    .legislators-grid {
      display: grid;
      grid-template-columns: 1fr;
      gap: 0.7rem;
      margin-top: 0.65rem;
    }
    .legislator-card {
      background: rgba(15, 29, 51, 0.88);
      border: 1px solid var(--border-soft);
      border-radius: 12px;
      padding: 0.85rem 0.95rem;
    }
    .legislator-card.exact-match {
      border-color: rgba(52, 211, 153, 0.55);
      background: rgba(13, 148, 136, 0.12);
    }

    @media (min-width: 1024px) {
      .top-bar { padding: 0.7rem 1.75rem; }
      main { max-width: 820px; padding: 2rem 1.5rem 4rem; }
      .choice-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }
      .action-grid { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    }

    @media (max-width: 640px) {
      .top-bar {
        flex-wrap: wrap;
        padding: 0.55rem 0.75rem;
        gap: 0.5rem;
      }
      .top-actions {
        width: 100%;
        justify-content: stretch;
        gap: 0.4rem;
      }
      .top-actions > button.icon-btn {
        flex: 1 1 auto;
        min-height: 44px;
        padding: 0.45rem 0.65rem;
        font-size: 0.86rem;
      }
      .top-actions > select.icon-btn {
        flex: 0 0 auto;
        min-height: 44px;
        font-size: 16px;
      }
      main { padding: 0.95rem 0.75rem 2.75rem; }
      .sanctuary-card { padding: 1.05rem; border-radius: 15px; }
      .sanctuary-card h2 { font-size: 1.25rem; }
      input, textarea, select, .draft-editor { font-size: 16px; }
      .chip { min-height: 44px; padding: 0.45rem 0.85rem; }
      .voice-toggle { width: 100%; }
      .voice-pill { flex: 1 1 0; min-height: 44px; padding: 0.45rem 0.65rem; font-size: 0.85rem; }
      .contact-fields-grid { grid-template-columns: 1fr; }
      .inline-search-row { grid-template-columns: 1fr; }
      .inline-search-row > button { width: 100%; }
      .choice-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 0.55rem; }
      .action-grid { grid-template-columns: 1fr; }
      .chat-thread { max-height: 52vh; }
      .chat-msg { max-width: 94%; }
      .step1-actions,
      .step4-actions,
      .call-action-bar { flex-direction: column; align-items: stretch; }
      .step1-actions > div { display: flex; gap: 0.45rem; width: 100%; }
      .step1-actions > div > button { flex: 1 1 0; }
      .step1-actions > #btn-step1-next,
      .step4-actions > button,
      .call-action-bar > .btn-link,
      .call-action-bar > button,
      .call-now-btn { width: 100%; min-height: 46px; }
      .office-actions-row { flex-direction: column; align-items: stretch; }
      .office-actions-row > .office-link-pill { width: 100%; }
      .community-actions {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 0.5rem;
      }
      .community-actions > button,
      .community-actions > .btn-link { width: 100%; min-height: 44px; }
      .portal-actions-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 0.5rem;
      }
      .portal-actions-grid > .portal-btn-wide { grid-column: 1 / -1; }
      .portal-actions-grid > button,
      .portal-actions-grid > .btn-link { width: 100%; min-height: 44px; font-size: 0.92rem; padding: 0.6rem 0.7rem; }
      .handoff-outcome-grid {
        display: grid;
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 0.5rem;
      }
      .handoff-outcome-grid > button:first-child { grid-column: 1 / -1; }
      .handoff-outcome-grid > button { width: 100%; min-height: 44px; }
      .call-todo-card,
      .call-checklist-card { padding: 0.85rem; }
      .call-todo-row { padding: 0.4rem 0.5rem; gap: 0.35rem; }
      .call-teleprompter { padding: 0.95rem; max-height: 50vh; }
      .letter-paper { padding: 1.05rem; }
      dialog {
        width: calc(100% - 1rem);
        max-height: 92dvh;
        overflow-y: auto;
        padding: 1.05rem;
      }
    }

    @media (max-width: 420px) {
      .brand-sub { display: none; }
      .stepper { gap: 0.3rem; justify-content: flex-start; }
      .step-sep { display: none; }
      .step-dot { font-size: 0.78rem; padding: 0.25rem 0.55rem; }
      .call-todo-row { flex-wrap: wrap; }
      .call-todo-status { margin-left: auto; }
    }

    @media (max-width: 350px) {
      .choice-grid,
      .community-actions,
      .portal-actions-grid,
      .handoff-outcome-grid { grid-template-columns: 1fr; }
    }

    @media (prefers-reduced-motion: reduce) {
      html { scroll-behavior: auto; }
      .call-progress-fill, .mokugyo-body, .mokugyo-mallet, .mokugyo-ripple {
        transition: none !important; animation: none !important;
      }
      .call-confetti-dot { display: none !important; }
    }
    [dir="rtl"] .why-cue { border-left: none; border-right: 3px solid var(--teal); }
    [dir="rtl"] .chat-msg.user { align-self: flex-start; border-bottom-right-radius: 14px; border-bottom-left-radius: 4px; }
    [dir="rtl"] .chat-msg.ai { align-self: flex-end; border-bottom-left-radius: 14px; border-bottom-right-radius: 4px; }
    .top-actions button[aria-current="page"] { border-color: var(--gold); color: var(--gold-soft); }
    .row-between { display: flex; align-items: center; justify-content: space-between; gap: 0.65rem; flex-wrap: wrap; }
    .hidden { display: none !important; }
    .trust-foot {
      text-align: center; font-size: 0.82rem; color: var(--muted); margin-top: 1.25rem;
    }
    @media print {
      .top-bar, .stepper, .no-print, dialog { display: none !important; }
      body { background: #fff !important; color: #000 !important; }
      main { max-width: 100%; padding: 0; }
      .sanctuary-card { border: none; box-shadow: none; background: #fff; padding: 0; }
      .letter-paper { padding: 0; }
    }
  </style>
</head>
<body>
  <a class="skip-link no-print" href="#top" id="skip-to-main">Skip to main content</a>
  <header class="top-bar no-print">
    <a class="brand" href="#top" id="brand-home">
      <img src="/assets/logo.png" alt="EchoAction" width="38" height="38" />
      <div>
        <div class="brand-title">EchoAction</div>
        <div class="brand-sub" id="tagline">One calm step at a time.</div>
      </div>
    </a>
    <nav class="top-actions" aria-label="Main navigation">
      <select id="lang-select" aria-label="Language" class="icon-btn">
        <option value="en">EN</option>
        <option value="es">ES</option>
        <option value="zh">中文</option>
        <option value="ja">日本語</option>
        <option value="ko">한국어</option>
        <option value="vi">Tiếng Việt</option>
        <option value="ar">العربية</option>
        <option value="tl">Tagalog</option>
        <option value="fr">FR</option>
        <option value="de">DE</option>
      </select>
      <button id="btn-open-watch" type="button" class="icon-btn"><span id="lbl-nav-watch">Watch Bills</span> <span id="watch-count-badge" class="badge" style="margin-left:0.2rem;">0</span></button>
      <button id="btn-open-people" type="button" class="icon-btn">People &amp; Groups</button>
      <button id="btn-open-ballot" type="button" class="icon-btn">Ballot Guide</button>
      <button id="btn-open-cases" type="button" class="icon-btn"><span id="lbl-nav-cases">My Cases</span> <span id="cases-count-badge" class="badge teal" style="margin-left:0.2rem;">0</span></button>
      <button id="btn-open-profile" type="button" class="icon-btn">Profile</button>
      <button id="btn-open-settings" type="button" class="icon-btn" aria-label="Settings, Sharing, and More">⚙ More</button>
    </nav>
  </header>

  <main id="top" tabindex="-1">
    <h1 id="page-h1" class="sr-only">EchoAction — Local-First Civic Participation</h1>
    <div id="sr-status" class="sr-only" role="status" aria-live="polite" aria-atomic="true"></div>
    <!-- Calm 4-Step Progress Bar (Guided Mode) -->
    <div id="journey-stepper" class="stepper no-print" aria-label="Progress">
      <span id="dot-1" class="step-dot active">1. Share</span>
      <span class="step-sep" aria-hidden="true">·</span>
      <span id="dot-2" class="step-dot">2. Location</span>
      <span class="step-sep" aria-hidden="true">·</span>
      <span id="dot-3" class="step-dot">3. Your Path</span>
      <span class="step-sep" aria-hidden="true">·</span>
      <span id="dot-4" class="step-dot">4. Act & Follow</span>
    </div>

    <!-- Zen Mokugyo Loader -->
    <div id="loader" class="mokugyo-overlay hidden" role="status" aria-live="polite">
      <div class="mokugyo-stage">
        <div class="mokugyo-ripple"></div>
        <img class="mokugyo-body" src="/assets/mokugyo.png" alt="" width="76" height="76" />
        <img class="mokugyo-mallet" src="/assets/mokugyo-mallet.png" alt="" width="64" height="64" />
      </div>
      <div id="loader-text" class="muted">Finding who has authority & checking verified sources...</div>
    </div>

    <!-- PreCrisis High-Risk Pause Panel -->
    <div id="crisis-panel" class="crisis-box hidden" role="alert"></div>

    <!-- ===================== STEP 1: SHARE (GUIDED CONVERSATION) ===================== -->
    <section id="step-1" class="sanctuary-card">
      <div class="row-between" style="margin-bottom:0.25rem;">
        <h2 id="step1-heading" style="margin:0;">Let's talk through what's on your mind</h2>
        <button id="btn-share-reset" type="button" class="ghost hidden" style="font-size:0.84rem;padding:0.3rem 0.6rem;">Start over</button>
      </div>
      <p id="intake-welcome" class="lead" style="margin-bottom:0.85rem;">
        We'll go one question at a time so nothing feels overwhelming — and everything you share carries straight into your call, letter, or email without rewriting.
      </p>

      <!-- Live Guided Conversation Thread -->
      <div id="share-thread" class="chat-thread" aria-live="polite">
        <div class="chat-msg ai">
          <div class="chat-role">EchoAction</div>
          <div id="share-opening-msg">What's something you care about that feels hard to act on? You don't need to know which official, bill, or board handles it — just tell me in plain words and we'll talk through it together.</div>
        </div>
      </div>

      <!-- Quick Topic Starters (hide gently once chat is underway) -->
      <div id="starter-chips" class="chips" aria-label="Quick topic starters">
        <button type="button" class="chip" data-example="Veterans in my area are struggling to access timely VA mental health care and suicide prevention programs, and I don't know which representative to call before votes happen." data-loc="Conroe, Montgomery County, TX">Veterans care</button>
        <button type="button" class="chip" data-example="Severe neighborhood street flooding and drainage issues keep getting ignored and I don't know if this is city council, county commissioners, or 311." data-loc="Houston, Harris County, TX">Flooding &amp; roads</button>
        <button type="button" class="chip" data-example="Property taxes and appraisals jumped sharply and I want to reach the right state lawmakers before the 90th Texas legislative session votes." data-loc="Harris County, TX">Property taxes</button>
        <button type="button" class="chip" data-example="Our school district transportation and special education support need attention and I'm not sure how to speak to the school board properly." data-loc="Conroe ISD, TX">School board</button>
        <button type="button" class="chip" data-example="My HOA fined me without a hearing and won't respond to my maintenance request." data-loc="Montgomery County, TX">HOA issue</button>
      </div>

      <!-- Conversation Input Box -->
      <label id="lbl-reply-input" for="concern-input" class="muted" style="display:block;margin-bottom:0.35rem;">Reply in your own words:</label>
      <textarea id="concern-input" style="min-height:84px;" placeholder="Share what's happening, how it affects you, or what you wish would change..."></textarea>

      <div class="row-between step1-actions" style="margin-top:0.65rem;">
        <div style="display:flex;gap:0.45rem;flex-wrap:wrap;">
          <button id="btn-voice-in" type="button">🎙 Speak</button>
          <button id="btn-share-send" type="button" class="primary">Send Reply</button>
        </div>
        <button id="btn-step1-next" type="button" class="ghost">I'm ready — Find My Path →</button>
      </div>

      <!-- Live Captured Summary (shows transparently what carries to Step 4) -->
      <div id="captured-strip" class="captured-strip hidden">
        <div class="row-between" style="margin-bottom:0.35rem;">
          <span class="badge teal">Captured for Act &amp; Follow (no rewriting needed)</span>
        </div>
        <div id="captured-body"></div>
      </div>

      <div class="trust-foot">
        <details class="calm-drawer" style="margin-top:1.1rem;text-align:left;">
          <summary>How EchoAction keeps you safe and in control (TWiN Compass)</summary>
          <div class="drawer-body muted">
            <p><strong>Your voice, never ours:</strong> EchoAction never tells you what to believe or who to vote for, and nothing is ever sent or dialed without your explicit review.</p>
            <p><strong>Private by default:</strong> Your notes stay on your own device — never sold, never profiled for political targeting.</p>
          </div>
        </details>
      </div>
    </section>

    <!-- ===================== STEP 2: SUPER-FAST OPTIONAL LOCATION ===================== -->
    <section id="step-2" class="sanctuary-card hidden">
      <button type="button" class="ghost" id="btn-back-1" style="padding-left:0;margin-bottom:0.4rem;">← Back</button>
      <h2>Where does this affect you? <span class="muted" style="font-size:0.9rem;font-weight:400;">(optional)</span></h2>
      <p id="step2-reflection" class="lead"></p>

      <label for="location-input" style="display:block;margin-bottom:0.35rem;"><strong>City, county, or ZIP code</strong> <span class="muted">(so we point you to the exact right offices)</span></label>
      <input id="location-input" placeholder="e.g., Conroe, Montgomery County, Houston 77002" />
      <div class="why-cue" id="why-location-cue"><span><strong>Why your city/ZIP matters:</strong> Laws, budgets, and school/county boundaries stop at district lines — matching your area avoids calling the wrong office.</span></div>

      <div class="row-between" style="margin-top:1.15rem;">
        <span class="muted">You'll see who can help and every action option right away.</span>
        <button id="btn-step2-go" type="button" class="primary">Find Who Can Help →</button>
      </div>
    </section>

    <!-- ===================== STEP 3: RESULTS FIRST, THEN TIME & ACTION ===================== -->
    <section id="step-3" class="hidden">
      <div class="sanctuary-card">
        <div class="row-between" style="margin-bottom:0.4rem;">
          <button type="button" class="ghost" id="btn-back-2" style="padding-left:0;">← Edit location</button>
          <div style="display:flex;gap:0.4rem;flex-wrap:wrap;align-items:center;">
            <span id="step3-location-chip" class="badge hidden"></span>
            <span id="gov-context-badge" class="badge teal"></span>
          </div>
        </div>

        <h2 id="step3-headline">Here is who actually has the power on this</h2>
        <p id="step3-explanation" class="lead" style="margin-bottom:0.9rem;"></p>

        <!-- ONE clear #1 Spotlight Office -->
        <div id="spotlight-office" class="spotlight-box"></div>

        <!-- Resolved Constituent Legislators (Direct Member Links) -->
        <div id="step3-legislators-box" class="hidden"></div>

        <!-- Single compact Pre-Vote Heads-Up (only if relevant) -->
        <div id="prevote-headsup" class="heads-up hidden"></div>

        <!-- Time Commitment RIGHT ABOVE Action Choices (Results First!) -->
        <div style="margin:1.35rem 0 0.85rem;">
          <h3 style="margin:0 0 0.2rem;font-size:1.06rem;">How much time do you have right now?</h3>
          <div class="why-cue" id="why-time-cue"><span><strong>Why pick a time?</strong> Every office is already shown above — picking 30s to 15m+ just highlights the single method most likely to land on your schedule.</span></div>
          <p id="time-strategy-note" class="muted" style="margin:0 0 0.5rem;">Pick a time window to highlight the best channel for right now.</p>
          <div class="choice-grid" role="radiogroup" aria-label="Available time" style="margin-bottom:0.4rem;">
            <button type="button" class="choice-tile" data-time="30s"><strong>30 seconds</strong><span>Quick email or portal note</span></button>
            <button type="button" class="choice-tile" data-time="2m"><strong>2 minutes</strong><span>Fast call or brief email</span></button>
            <button type="button" class="choice-tile selected" data-time="5m"><strong>5 minutes</strong><span>Phone call (highest impact)</span></button>
            <button type="button" class="choice-tile" data-time="15m+"><strong>15+ minutes</strong><span>Call + printed mail letter</span></button>
          </div>
        </div>

        <!-- 3 Clear, Uncrowded Ways to Speak -->
        <h3 style="margin:1.1rem 0 0.25rem;font-size:1.08rem;">How would you like to speak up?</h3>
        <p class="muted" style="margin-top:0;">Pick one — we'll help you put it in your own words and review everything before you act.</p>

        <div class="action-grid">
          <button type="button" class="action-card recommended" data-pick-channel="phone_call">
            <span class="badge">Recommended · Highest Impact</span>
            <strong>📞 Phone Call Guide</strong>
            <span class="muted">Large readable script + verified office number</span>
          </button>
          <button type="button" class="action-card" data-pick-channel="printable_letter">
            <span class="badge teal">Tangible Paper Trail</span>
            <strong>✉️ Letter to Print &amp; Mail</strong>
            <span class="muted">Clean formatted letter + official mailing address</span>
          </button>
          <button type="button" class="action-card" data-pick-channel="email">
            <span class="badge teal">Quick Digital</span>
            <strong>💻 Email / Official Portal</strong>
            <span class="muted">Personalized draft + direct official link</span>
          </button>
        </div>
      </div>

      <!-- Promoted Dedicated Actionable Section: Local & National People Working On This -->
      <div id="results-communities-section" class="sanctuary-card">
        <div class="row-between" style="margin-bottom:0.35rem;">
          <div>
            <h3 style="margin:0;font-size:1.12rem;color:var(--gold);">Local &amp; National People Working On This</h3>
            <p class="muted" style="margin:0.2rem 0 0;">Connect directly with nonpartisan groups working on these issues — EchoAction never shares your info unless you reach out.</p>
          </div>
          <button type="button" class="ghost" style="font-size:0.84rem;color:var(--cyan);" onclick="openPeopleView()">Browse All Groups →</button>
        </div>
        <div class="why-cue" id="why-community-surveys-cue"><span><strong>Why local groups sometimes ask quick intake or survey questions:</strong> Nonprofits use anonymized stats to secure grants and prove which programs actually serve families best — EchoAction itself never shares your info unless you choose to reach out.</span></div>
        <div id="communities-body" style="margin-top:0.75rem;"></div>
      </div>

      <!-- Progressive Disclosure Drawers (Secondary Depth on Demand) -->
      <details id="drawer-other-offices" class="calm-drawer">
        <summary id="sum-other-offices">Other offices that can help</summary>
        <div id="other-offices-body" class="drawer-body"></div>
      </details>

      <details id="drawer-bills" class="calm-drawer">
        <summary id="sum-bills">Upcoming bills &amp; vote timing</summary>
        <div id="bills-body" class="drawer-body"></div>
      </details>

      <details id="drawer-sources" class="calm-drawer">
        <summary>Verify our sources or report an error</summary>
        <div id="sources-body" class="drawer-body"></div>
      </details>
    </section>

    <!-- ===================== STEP 4: AUTO-FILLED ACT & FOLLOW (ZERO REWRITING) ===================== -->
    <section id="step-4" class="hidden">
      <div id="personalize-card" class="sanctuary-card">
        <button type="button" class="ghost" id="btn-back-3" style="padding-left:0;margin-bottom:0.4rem;">← Choose a different way to act</button>
        <div class="row-between" style="margin-bottom:0.35rem;">
          <h2 id="step4-title" style="margin:0;">Your draft is ready from what you shared</h2>
          <div class="voice-toggle" role="group" aria-label="Message voice style">
            <button type="button" id="btn-style-own" class="voice-pill active" data-style="own_words">My Own Words</button>
            <button type="button" id="btn-style-succinct" class="voice-pill" data-style="succinct">More Succinct</button>
          </div>
        </div>
        <p class="lead" style="margin-bottom:0.9rem;">
          We carried everything from our conversation straight into this draft — no need to rewrite anything. Switch between your full words or a shorter version, or tweak any line directly below.
        </p>

        <div class="contact-fields-grid">
          <div>
            <label for="sender-name" class="muted">Your Name (optional)</label>
            <input id="sender-name" autocomplete="name" placeholder="e.g., Jordan Rivera" />
          </div>
          <div>
            <label for="sender-phone" class="muted">Phone (optional)</label>
            <input id="sender-phone" type="tel" autocomplete="tel" placeholder="e.g., (936) 555-0142" />
          </div>
          <div>
            <label for="sender-email" class="muted">Email (optional)</label>
            <input id="sender-email" type="email" autocomplete="email" placeholder="e.g., jordan@example.com" />
          </div>
          <div>
            <label for="sender-address" class="muted">Mailing Address (optional, for letters)</label>
            <input id="sender-address" autocomplete="street-address" placeholder="e.g., 123 Oak St, Conroe, TX 77301" />
          </div>
        </div>
        <div class="why-cue" id="why-address-cue"><span><strong>Why offices ask for your address:</strong> Congressional &amp; state offices only log a comment in their constituent tally after verifying you live in their district.</span></div>
        <div class="step4-actions" style="margin-bottom:0.9rem;">
          <button id="btn-refresh-draft" type="button" class="primary">Apply &amp; Save to Profile</button>
          <button id="btn-apply-only" type="button">Apply to Draft Only</button>
          <span id="profile-inline-status" class="muted" style="font-size:0.84rem;"></span>
        </div>

        <div id="call-mode-assistant" class="hidden" style="margin-bottom:1rem;">
          <details class="calm-drawer caller-guide-card" open>
            <summary>📞 Never called your representative? What to expect (~45 sec)</summary>
            <div class="drawer-body" style="padding-top:0.65rem;">
              <ul style="margin:0;padding-left:1.2rem;font-size:0.88rem;color:var(--text-soft);display:grid;gap:0.3rem;">
                <li><strong>Why staffers ask your ZIP first:</strong> Offices only count comments in their constituent tally after verifying you live in their district.</li>
                <li><strong>Why 1 issue per call:</strong> Congressional Management Foundation (CMF) research shows staff databases log one topic per call — keeping calls focused makes them log accurately instead of dropping extra topics.</li>
                <li><strong>Why calling takes ~45 sec (and voicemail still counts!):</strong> There&rsquo;s zero debate — a polite staffer thanks you and logs your stance, and after-hours voicemails with your name &amp; ZIP are tallied too.</li>
              </ul>
            </div>
          </details>

          <div class="call-todo-card call-checklist-card">
            <div class="row-between" style="margin-bottom:0.45rem;">
              <div>
                <strong style="color:var(--gold);font-size:1.02rem;">1-Subject Call To-Do Checklist</strong>
                <div class="muted" style="font-size:0.84rem;">Click any subject to load its dedicated 1-subject script below; check it off once you call.</div>
              </div>
              <span id="call-progress-label" class="badge teal">0 of 0 calls complete · 0%</span>
            </div>
            <div class="call-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="call-progress-bar">
              <div class="call-progress-fill" id="call-progress-fill" style="width:0%;"></div>
            </div>
            <div id="call-celebration-banner" class="call-celebration hidden" aria-live="polite">
              <div id="call-confetti-stage" class="call-confetti-stage" aria-hidden="true"></div>
              <span id="call-celebration-text"></span>
            </div>
            <div id="call-checklist-rows" style="margin-top:0.7rem;display:flex;flex-direction:column;gap:0.45rem;"></div>
          </div>
        </div>

        <label for="step4-draft-preview" style="display:block;margin-bottom:0.35rem;"><strong>Ready-to-Use Draft (editable):</strong></label>
        <textarea id="step4-draft-preview" class="draft-editor"></textarea>

        <details class="calm-drawer" style="margin-top:0.85rem;">
          <summary>Adjust details captured from our Share conversation (optional)</summary>
          <div class="drawer-body" style="padding-top:0.75rem;">
            <label for="why-input" class="muted" style="display:block;margin-bottom:0.3rem;">Personal story / why it matters (auto-filled from Share):</label>
            <textarea id="why-input" style="min-height:72px;"></textarea>
            <label for="sender-ask" class="muted" style="display:block;margin:0.65rem 0 0.3rem;">Specific ask (auto-filled from Share):</label>
            <input id="sender-ask" />
            <div style="margin-top:0.65rem;">
              <button id="btn-rebuild-from-details" type="button">Update Draft From Edits</button>
            </div>
          </div>
        </details>

        <div class="row-between step4-actions" style="margin-top:1.1rem;">
          <span class="muted">Next: final safety &amp; recipient check before anything opens.</span>
          <button id="btn-prepare-draft" type="button" class="gold">Review &amp; Approve →</button>
        </div>
      </div>

      <!-- Active Handoff View (Call Mode / Printable Letter / Email) -->
      <div id="handoff-card" class="sanctuary-card hidden"></div>
    </section>

    <!-- ===================== VIEW: WATCH BILLS (MONITOR MY PASSIONS) ===================== -->
    <section id="view-watch" class="hidden">
      <div class="sanctuary-card">
        <div class="row-between" style="margin-bottom:0.4rem;">
          <div>
            <h2 style="margin-bottom:0.2rem;">Watch Bills for Everything You Care About</h2>
            <p class="muted" style="margin:0;">Track upcoming Texas &amp; Federal bills or rules that could support or go against your values — and call, mail, or email the right representative in one click.</p>
          </div>
          <button id="btn-watch-back" type="button">← Back to Share</button>
        </div>

        <div style="margin:1rem 0 0.85rem;">
          <strong style="font-size:0.92rem;color:var(--gold);">Your Watched Passions &amp; Values:</strong>
          <div id="watch-passions-chips" class="chips" style="margin:0.5rem 0 0.65rem;"></div>
          <div class="inline-search-row">
            <input id="watch-add-input" aria-label="Add a civic topic or bill keyword to watch" placeholder="Add another passion to watch (e.g., plant medicine, environment, mental health, schools)..." />
            <button id="btn-watch-add" type="button" class="primary">+ Watch Topic</button>
          </div>
        </div>

        <div class="row-between" style="margin:0.9rem 0;">
          <span id="watch-summary-note" class="muted">Showing upcoming bills &amp; comment windows matching your passions.</span>
          <button id="btn-watch-live-fr" type="button">Check Live Federal Register</button>
        </div>

        <div id="watch-bills-feed"></div>
      </div>
    </section>

    <!-- ===================== VIEW: PEOPLE & GROUPS ===================== -->
    <section id="view-people" class="hidden">
      <div class="sanctuary-card">
        <div class="row-between" style="margin-bottom:0.4rem;">
          <div>
            <h2 style="margin-bottom:0.2rem;">Local &amp; National People Working On This</h2>
            <p class="muted" style="margin:0;">Nonpartisan civic, environmental, veteran, legal-aid, and mental-health organizations matched to your passions. Combined Arms is permanently excluded.</p>
          </div>
          <button id="btn-people-back" type="button">← Back</button>
        </div>

        <div class="heads-up" style="margin:0.85rem 0;">
          <div><strong>Privacy Guarantee:</strong> EchoAction never shares your profile or civic case with any organization unless you choose to write or reach out yourself.</div>
        </div>
        <div class="why-cue" id="why-people-surveys-cue"><span><strong>Why local groups sometimes ask quick intake or survey questions:</strong> Nonprofits use anonymized stats to secure grants and prove which programs actually serve families best — EchoAction itself never shares your info unless you choose to reach out.</span></div>

        <div id="people-legislators-section" class="legislators-panel">
          <div class="row-between" style="margin-bottom:0.3rem;">
            <div>
              <h3 style="margin:0;font-size:1.06rem;color:var(--gold);">Your Elected Representatives</h3>
              <p class="muted" style="margin:0.15rem 0 0;font-size:0.86rem;">See your actual U.S. Representative(s), U.S. Senators, and Texas State Legislators with direct official website &amp; Contact links.</p>
            </div>
          </div>
          <div class="inline-search-row" style="margin:0.65rem 0;">
            <input id="people-zip-input" aria-label="ZIP code or street address for representative lookup" placeholder="ZIP or street address (e.g., 77084 or 123 Oak St, Conroe, TX 77301)" />
            <button id="btn-people-legislators" type="button" class="gold">Lookup Representatives</button>
          </div>
          <div id="people-legislators-list"></div>
        </div>

        <div class="inline-search-row" style="margin-bottom:0.9rem;">
          <input id="people-filter-input" aria-label="Filter civic organizations by topic" placeholder="Filter by topic (e.g., trees, bees, mental health, veterans, education)..." />
          <button id="btn-people-search" type="button" class="primary">Find Groups</button>
        </div>

        <div id="people-list"></div>
      </div>
    </section>

    <!-- ===================== VIEW: NONPARTISAN BALLOT GUIDE & PARTNER DEMO ===================== -->
    <section id="view-ballot" class="hidden">
      <div class="sanctuary-card">
        <div class="row-between" style="margin-bottom:0.4rem;">
          <div>
            <h2 id="ballot-view-heading" style="margin-bottom:0.2rem;">Nonpartisan Ballot Guide &amp; Partner Demo</h2>
            <p id="ballot-view-subtitle" class="muted" style="margin:0;">Review offices in official ballot order, understand what each office controls, and keep personal ballot notes strictly on your device.</p>
          </div>
          <button id="btn-ballot-back" type="button">← Back</button>
        </div>

        <div class="heads-up" style="margin:0.85rem 0;">
          <div><strong>Device-Only Election Memory:</strong> Your private ballot selections never leave this device, never infer ideology, and never go to campaigns or third parties. Combined Arms is permanently excluded.</div>
        </div>

        <div class="inline-search-row" style="margin:0.75rem 0;">
          <select id="ballot-jurisdiction-select" aria-label="Choose jurisdiction for official voter guides">
            <option value="tx_harris_houston">Harris County / Houston, TX</option>
            <option value="tx_montgomery_conroe">Montgomery County / Conroe, TX</option>
            <option value="tx_state">Texas Statewide</option>
            <option value="us_federal">Federal / Military &amp; Overseas Voters</option>
          </select>
          <button id="btn-ballot-load" type="button" class="primary">Refresh Ballot Guide</button>
        </div>

        <div id="ballot-guides-box" class="legislators-panel" style="margin-top:0.85rem;">
          <h3 style="margin:0 0 0.4rem;color:var(--gold);font-size:1.02rem;">Official Nonpartisan Voter Resources</h3>
          <div id="ballot-guides-list"></div>
        </div>

        <div style="margin-top:1rem;">
          <h3 style="margin:0 0 0.35rem;font-size:1.04rem;">Reference Ballot Contests (Official Order &amp; Authority Scope)</h3>
          <p id="ballot-fixture-note" class="muted" style="margin:0 0 0.65rem;"></p>
          <div id="ballot-contests-list" style="display:grid;gap:0.7rem;"></div>
        </div>

        <div class="step4-actions" style="margin-top:1rem;display:flex;gap:0.6rem;flex-wrap:wrap;">
          <button id="btn-ballot-reconcile" type="button" class="gold">Save Notes &amp; Reconcile Official Results</button>
          <button id="btn-ballot-download" type="button">Download Device Checklist (.md)</button>
        </div>
        <div id="ballot-reconcile-out" style="margin-top:0.85rem;"></div>
      </div>

      <div class="sanctuary-card">
        <details id="partner-demo-drawer" class="calm-drawer" open>
          <summary id="partner-demo-heading">Partner Demo Package (POPVOX, Vet the Vote, LWV, Democracy Works, Open States)</summary>
          <div class="drawer-body" style="padding-top:0.85rem;">
            <p class="muted" style="margin-top:0;">Working nonpartisan partnership architecture package (no endorsement or executed agreement assumed; Combined Arms permanently excluded).</p>
            <div class="inline-search-row" style="margin:0.65rem 0;">
              <select id="partner-demo-select" aria-label="Filter partner demo package">
                <option value="">All 5 Approved Partners</option>
                <option value="popvox">POPVOX Foundation</option>
                <option value="vet_the_vote">We the Veterans / Vet the Vote</option>
                <option value="lwv_houston">League of Women Voters Houston (VOTE411)</option>
                <option value="democracy_works">Democracy Works</option>
                <option value="open_states">Open States / Plural</option>
              </select>
              <button id="btn-load-partner-demo" type="button" class="primary">Load Partner Demo</button>
            </div>
            <div style="margin-bottom:0.75rem;">
              <button id="btn-download-partner-brief" type="button">Download Partner Demo Brief (.md)</button>
            </div>
            <div id="partner-demo-out"></div>
          </div>
        </details>
      </div>
    </section>

    <!-- ===================== VIEW: SAVED LOCAL PROFILE ===================== -->
    <section id="view-profile" class="hidden">
      <div class="sanctuary-card">
        <div class="row-between" style="margin-bottom:0.4rem;">
          <div>
            <h2 style="margin-bottom:0.2rem;">My Local Constituent Profile</h2>
            <p class="muted" style="margin:0;">Saved strictly on your own device so your letters, calls, and emails auto-fill without retyping.</p>
          </div>
          <button id="btn-profile-back" type="button">← Back</button>
        </div>

        <div style="display:grid;gap:0.75rem;margin-top:1rem;">
          <div>
            <label for="prof-name" class="muted">Full Name</label>
            <input id="prof-name" autocomplete="name" placeholder="e.g., Jordan Rivera" />
          </div>
          <div>
            <label for="prof-location" class="muted">City, County, or ZIP Code</label>
            <input id="prof-location" placeholder="e.g., Conroe, Montgomery County, TX 77301" />
          </div>
          <div>
            <label for="prof-address" class="muted">Mailing Address (for formal letters)</label>
            <input id="prof-address" autocomplete="street-address" placeholder="e.g., 123 Oak St, Conroe, TX 77301" />
            <div class="why-cue" style="margin-bottom:0;"><span><strong>Why offices ask for your address:</strong> Congressional &amp; state offices only log a comment in their constituent tally after verifying you live in their district.</span></div>
          </div>
          <div class="contact-fields-grid" style="margin-bottom:0;">
            <div>
              <label for="prof-email" class="muted">Email Address</label>
              <input id="prof-email" type="email" autocomplete="email" placeholder="e.g., jordan@example.com" />
            </div>
            <div>
              <label for="prof-phone" class="muted">Phone Number</label>
              <input id="prof-phone" type="tel" autocomplete="tel" placeholder="e.g., (936) 555-0142" />
            </div>
          </div>
        </div>

        <div class="row-between step4-actions" style="margin-top:1.1rem;">
          <button id="btn-profile-clear" type="button" class="danger">Clear Saved Profile</button>
          <div style="display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap;justify-content:flex-end;">
            <span id="profile-save-status" class="muted" style="font-size:0.86rem;"></span>
            <button id="btn-profile-save" type="button" class="gold">Save Profile</button>
          </div>
        </div>
      </div>
    </section>

    <!-- ===================== VIEW: MY CASES (FOLLOW THE ECHO) ===================== -->
    <section id="view-cases" class="hidden">
      <div class="sanctuary-card">
        <div class="row-between">
          <div>
            <h2 style="margin-bottom:0.2rem;">My Civic Cases (Follow the Echo)</h2>
            <p class="muted" style="margin:0;">Private timeline of what you prepared, what you actually sent, and what happened next.</p>
          </div>
          <button id="btn-cases-back" type="button" class="primary">+ New Issue</button>
        </div>
        <div id="cases-list" style="margin-top:1rem;"></div>
      </div>
      <div id="case-detail-card" class="sanctuary-card hidden"></div>
    </section>

    <!-- ===================== VIEW: MORE / SETTINGS / HOSTING / WATCH ===================== -->
    <section id="view-settings" class="hidden">
      <div class="sanctuary-card">
        <div class="row-between" style="margin-bottom:0.75rem;">
          <h2 style="margin:0;">More Tools &amp; Private Settings</h2>
          <button id="btn-settings-back" type="button">← Back to Guided Flow</button>
        </div>

        <details id="hosting-card" class="calm-drawer" open>
          <summary>Home Network Sharing (Intranet Access &amp; Offline QR)</summary>
          <div class="drawer-body" style="padding-top:0.85rem;">
            <div class="row-between" style="margin-bottom:0.6rem;">
              <span id="hosting-badge" class="badge ok">LOCAL ONLY</span>
              <span class="muted">Canonical URL: <a href="https://roshi.echoaction.local/">https://roshi.echoaction.local/</a></span>
            </div>
            <div id="hosting-details" class="muted" style="margin-bottom:0.8rem;"></div>

            <!-- Loopback-Only One-Tap Invite Box -->
            <div id="invite-box" class="spotlight-box hidden" style="margin:0.75rem 0;">
              <strong style="color:var(--gold);">Share with Family / Teammates on Home Wi-Fi</strong>
              <p class="muted" style="margin:0.25rem 0 0.7rem;">
                This one-tap link signs a family member's or teammate's phone or laptop in automatically with a secure cookie and hides the code from the address bar.
              </p>
              <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
                <button id="btn-copy-invite" type="button" class="gold">Copy One-Tap Home Wi-Fi Invite Link</button>
                <button id="btn-reveal-code" type="button">Show Access Code (Local Only)</button>
              </div>
              <div id="invite-status" class="muted" style="margin-top:0.55rem;word-break:break-all;"></div>
            </div>

            <div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-top:0.65rem;">
              <button id="btn-toggle-intranet" type="button" class="primary">Toggle Intranet (Home Wi-Fi)</button>
              <button id="btn-rotate-token" type="button">Rotate Access Code</button>
              <button id="btn-install-desktop" type="button">Install Local Desktop App</button>
            </div>
          </div>
        </details>

        <details class="calm-drawer">
          <summary>Watch the System (Bill &amp; Federal Register Digest)</summary>
          <div class="drawer-body" style="padding-top:0.85rem;">
            <div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-bottom:0.75rem;">
              <button id="btn-load-digest" type="button">Load Local Digest</button>
              <button id="btn-load-live-fr" type="button" class="primary">Fetch Live Federal Register</button>
            </div>
            <div id="digest-list"></div>
          </div>
        </details>

        <details class="calm-drawer">
          <summary>Modular Election Reference (Dec 5 Case Study Fixture)</summary>
          <div class="drawer-body" style="padding-top:0.85rem;">
            <p class="muted">Tests preserved ballot order, multi-seat rules, and honest separation of certified, runoff, unofficial, and unresolved results.</p>
            <button id="btn-run-election-demo" type="button" class="primary">Run Synthetic Reconciliation Test</button>
            <div id="election-demo-out" style="margin-top:0.75rem;"></div>
          </div>
        </details>

        <details class="calm-drawer">
          <summary>Privacy, MCP Connect &amp; Roshi Ecosystem</summary>
          <div class="drawer-body" style="padding-top:0.85rem;">
            <div id="privacy-details" class="muted" style="margin-bottom:0.85rem;"></div>
            <div id="ecosystem-details" class="muted" style="margin-bottom:0.85rem;"></div>
            <button id="btn-wipe-data" type="button" class="danger">Wipe All Local User Data</button>
          </div>
        </details>
      </div>
    </section>
  </main>

  <!-- NATIVE <dialog> LAUNCH-BLOCKING APPROVAL GATE (Modern Web Guidance) -->
  <dialog id="approval-dialog" aria-labelledby="approval-title">
    <h2 id="approval-title">Review &amp; Approve Before Opening</h2>
    <div id="approval-meta" class="muted" style="margin-bottom:0.75rem;"></div>
    <div id="approval-segments" style="margin-bottom:0.75rem;"></div>
    <label for="approval-draft-edit"><strong>Final Wording (edit anything you like):</strong></label>
    <textarea id="approval-draft-edit" class="draft-editor" style="min-height:175px;margin-top:0.35rem;"></textarea>
    <div id="approval-warning" class="heads-up" style="margin:0.85rem 0;"></div>
    <label style="display:flex;align-items:flex-start;gap:0.65rem;cursor:pointer;margin-bottom:1rem;font-size:0.92rem;min-height:44px;">
      <input id="approval-ack" type="checkbox" style="margin-top:0.15rem;" />
      <span>I reviewed the recipient, my wording, personal info, and public-record note, and I'm ready to open this handoff myself.</span>
    </label>
    <div style="display:flex;gap:0.6rem;justify-content:flex-end;flex-wrap:wrap;">
      <button id="btn-approval-cancel" type="button">Cancel</button>
      <button id="btn-approval-confirm" type="button" class="gold">Approve &amp; Open Handoff</button>
    </div>
  </dialog>

  <script>
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js').catch(() => {});
    }

    let currentStep = 1;
    let selectedTime = '5m';
    let selectedChannel = 'phone_call';
    let selectedVoiceStyle = 'own_words';
    let activeRecipientType = 'office';
    let activeOrgId = '';
    let whyEditedManually = false;
    let askEditedManually = false;
    let savedProfile = {};
    let shareHistory = [];
    let shareExtracted = {
      core_concern: '',
      personal_story: '',
      requested_action: '',
      location_hint: '',
      passions: [],
      own_words_summary: '',
      succinct_summary: '',
    };
    let currentIntake = null;
    let currentCase = null;
    let pendingCompose = null;
    let callSubjectsList = [];
    let callChecklistState = {};
    let callChecklistCaseId = '';
    let activeCallSubjectId = '';
    let currentHostingMode = 'local_only';
    let deferredPwaPrompt = null;
    let resolvedLegislators = null;
    let resolvedLegislatorsKey = '';
    let lastI18nShareOpening = '';
    let lastFocusedBeforeApproval = null;

    function announceStatus(text) {
      const sr = $('sr-status');
      if (sr && text) sr.textContent = String(text);
    }

    window.addEventListener('beforeinstallprompt', (e) => {
      e.preventDefault();
      deferredPwaPrompt = e;
    });

    const $ = (id) => document.getElementById(id);
    const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
    const fmtChat = (s) => esc(s)
      .replace(/^\s*[\*\-]\s+/gm, '• ')
      .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');

    function setLoading(on, msg) {
      $('loader-text').textContent = msg || 'Checking verified authorities & sources...';
      $('loader').classList.toggle('hidden', !on);
    }

    async function api(url, opts) {
      const res = await fetch(url, {
        headers: { 'Content-Type': 'application/json' },
        ...opts,
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
      return data;
    }

    function showView(mode, stepNum) {
      ['step-1', 'step-2', 'step-3', 'step-4', 'view-watch', 'view-people', 'view-ballot', 'view-cases', 'view-profile', 'view-settings'].forEach((id) => $(id).classList.add('hidden'));
      $('crisis-panel').classList.add('hidden');
      const navMap = {
        'view-watch': 'btn-open-watch',
        'view-people': 'btn-open-people',
        'view-ballot': 'btn-open-ballot',
        'view-cases': 'btn-open-cases',
        'view-profile': 'btn-open-profile',
        'view-settings': 'btn-open-settings',
      };
      Object.values(navMap).forEach((btnId) => $(btnId)?.removeAttribute('aria-current'));
      const isGuided = mode === 'guided';
      $('journey-stepper').classList.toggle('hidden', !isGuided);
      if (isGuided) {
        currentStep = stepNum || 1;
        $('step-' + currentStep).classList.remove('hidden');
        [1, 2, 3, 4].forEach((n) => {
          const d = $('dot-' + n);
          d.classList.toggle('active', n === currentStep);
          d.classList.toggle('done', n < currentStep);
          if (n === currentStep) d.setAttribute('aria-current', 'step');
          else d.removeAttribute('aria-current');
        });
        announceStatus($('dot-' + currentStep)?.textContent || ('Step ' + currentStep));
      } else {
        $(mode).classList.remove('hidden');
        if (navMap[mode]) $(navMap[mode])?.setAttribute('aria-current', 'page');
        [1, 2, 3, 4].forEach((n) => $('dot-' + n)?.removeAttribute('aria-current'));
        const heading = $(mode).querySelector('h2');
        announceStatus(heading ? heading.textContent : mode);
      }
      const reduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      window.scrollTo({ top: 0, behavior: reduced ? 'auto' : 'smooth' });
    }

    function trimSummary(text, maxLen = 155) {
      const clean = String(text || '').replace(/\s+/g, ' ').trim();
      if (!clean || clean.length <= maxLen) return clean;
      const cut = clean.slice(0, maxLen).replace(/\s+\S*$/, '').replace(/[,;:\-—]+$/, '');
      return (cut || clean.slice(0, maxLen)) + '...';
    }

    function hydrateProfileInputs(prof) {
      if (!prof) return;
      savedProfile = prof;
      $('prof-name').value = prof.display_name || '';
      $('prof-location').value = prof.location_text || '';
      $('prof-address').value = prof.mailing_address || '';
      $('prof-email').value = prof.email || '';
      $('prof-phone').value = prof.phone || '';
      if (!$('sender-name').value.trim() && prof.display_name) $('sender-name').value = prof.display_name;
      if (!$('sender-address').value.trim() && prof.mailing_address) $('sender-address').value = prof.mailing_address;
      if (!$('sender-email').value.trim() && prof.email) $('sender-email').value = prof.email;
      if (!$('sender-phone').value.trim() && prof.phone) $('sender-phone').value = prof.phone;
      if (!$('location-input').value.trim() && prof.location_text) $('location-input').value = prof.location_text;
    }

    $('brand-home').addEventListener('click', (e) => { e.preventDefault(); showView('guided', 1); });
    $('btn-open-watch').addEventListener('click', async () => {
      if ((shareExtracted.passions || []).length) {
        await api('/api/v1/watchlist/sync-passions', {
          method: 'POST',
          body: JSON.stringify({ passions: shareExtracted.passions }),
        }).catch(() => {});
      }
      showView('view-watch');
      loadWatchView(false);
    });
    $('btn-watch-back').addEventListener('click', () => showView('guided', currentStep || 1));
    $('btn-open-people').addEventListener('click', () => openPeopleView());
    $('btn-people-back').addEventListener('click', () => showView('guided', currentStep || 1));
    $('btn-open-ballot').addEventListener('click', () => openBallotView());
    $('btn-ballot-back').addEventListener('click', () => showView('guided', currentStep || 1));
    $('btn-open-cases').addEventListener('click', () => { showView('view-cases'); loadCases(); });
    $('btn-open-profile').addEventListener('click', async () => {
      showView('view-profile');
      $('profile-save-status').textContent = '';
      await loadStatus().catch(() => {});
    });
    $('btn-profile-back').addEventListener('click', () => showView('guided', currentStep || 1));
    $('btn-open-settings').addEventListener('click', () => { showView('view-settings'); loadStatus(); });
    $('btn-cases-back').addEventListener('click', () => showView('guided', 1));
    $('btn-settings-back').addEventListener('click', () => showView('guided', currentStep));
    $('btn-back-1').addEventListener('click', () => showView('guided', 1));
    $('btn-back-2').addEventListener('click', () => showView('guided', 2));
    $('btn-back-3').addEventListener('click', () => {
      activeRecipientType = 'office';
      activeOrgId = '';
      $('personalize-card').classList.remove('hidden');
      $('handoff-card').classList.add('hidden');
      showView('guided', 3);
    });

    let isShareSending = false;

    function renderShareThread(showTyping = false, streamingText = '') {
      const opening = lastI18nShareOpening || ($('lang-select').value === 'es'
        ? 'Cuéntame qué asunto o preocupación tienes en mente hoy. No necesitas saber qué oficina o ley se encarga — lo vamos conversando con calma hasta encontrar el primer paso claro.'
        : "What's something you care about that feels hard to act on? You don't need to know which official, bill, or board handles it — even if it's a mix of things, just share what's on your mind and we'll sort through it together.");
      const msgs = [{ role: 'ai', text: opening }, ...shareHistory];
      let html = msgs.map((m) =>
        `<div class="chat-msg ${m.role === 'user' ? 'user' : 'ai'}"><div class="chat-role">${m.role === 'user' ? 'You' : 'EchoAction'}</div><div class="chat-body">${fmtChat(m.text)}</div></div>`
      ).join('');
      if (showTyping) {
        if (streamingText) {
          html += `<div class="chat-msg ai"><div class="chat-role">EchoAction</div><div class="chat-body">${fmtChat(streamingText)}</div></div>`;
        } else {
          html += `<div class="chat-msg ai typing"><div class="chat-role">EchoAction</div><div class="chat-body">Listening and thinking through this with you...</div></div>`;
        }
      }
      $('share-thread').innerHTML = html;
      $('share-thread').scrollTop = $('share-thread').scrollHeight;
      const hasUserTurns = shareHistory.some((m) => m.role === 'user');
      $('starter-chips').classList.toggle('hidden', hasUserTurns);
      $('btn-share-reset').classList.toggle('hidden', !hasUserTurns);
    }

    function renderCapturedStrip(ready) {
      const passions = shareExtracted.passions || [];
      const unexplored = new Set(shareExtracted.unexplored_passions || []);
      const hasAny = !!(shareExtracted.core_concern || shareExtracted.personal_story || shareExtracted.requested_action || passions.length);
      $('captured-strip').classList.toggle('hidden', !hasAny);
      if (!hasAny) return;
      const parts = [];
      if (passions.length) {
        const chipsHtml = passions.map((p) => {
          const isUn = unexplored.has(p);
          return `<button type="button" class="chip" style="margin:0;${isUn ? 'border-color:rgba(212,168,83,0.55);color:#fde68a;' : ''}" onclick="explorePassion('${esc(p).replace(/'/g, "\\'")}')">${esc(p)}${isUn ? ' · explore next' : ' ✓'}</button>`;
        }).join('');
        parts.push(`
          <div class="captured-item" style="margin-bottom:0.55rem;">
            <div class="row-between" style="margin-bottom:0.35rem;">
              <strong>Passions we're tracking (${passions.length}):</strong>
              <button type="button" class="ghost" style="font-size:0.8rem;padding:0.2rem 0.5rem;color:var(--cyan);" onclick="openWatchWithPassions()">Watch Bills for All ${passions.length} →</button>
            </div>
            <div class="chips" style="margin:0;">${chipsHtml}</div>
          </div>
        `);
      }
      if (shareExtracted.core_concern) {
        parts.push(`<div class="captured-item"><strong>Concern:</strong> ${esc(shareExtracted.core_concern)}</div>`);
      }
      if (shareExtracted.personal_story && shareExtracted.personal_story !== shareExtracted.core_concern) {
        parts.push(`<div class="captured-item"><strong>Why it matters:</strong> ${esc(shareExtracted.personal_story)}</div>`);
      }
      if (shareExtracted.requested_action) {
        parts.push(`<div class="captured-item"><strong>What you want changed:</strong> ${esc(shareExtracted.requested_action)}</div>`);
      }
      $('captured-body').innerHTML = parts.join('');

      const nextBtn = $('btn-step1-next');
      if (ready) {
        nextBtn.className = 'gold';
        nextBtn.textContent = $('location-input').value.trim() ? 'See Who Can Help →' : 'Continue to Location →';
      } else {
        nextBtn.className = 'primary';
        nextBtn.textContent = "I'm ready — Find My Path →";
      }
    }

    function explorePassion(passionName) {
      sendShareTurn(`Let's also talk about ${passionName} so it doesn't get missed.`);
    }
    window.explorePassion = explorePassion;

    async function openWatchWithPassions() {
      if ((shareExtracted.passions || []).length) {
        await api('/api/v1/watchlist/sync-passions', {
          method: 'POST',
          body: JSON.stringify({ passions: shareExtracted.passions }),
        }).catch(() => {});
      }
      showView('view-watch');
      loadWatchView(false);
    }
    window.openWatchWithPassions = openWatchWithPassions;

    async function sendShareTurn(overrideText) {
      if (isShareSending) return null;
      const raw = (overrideText !== undefined ? overrideText : $('concern-input').value).trim();
      if (!raw) { $('concern-input').focus(); return null; }
      isShareSending = true;
      $('btn-share-send').disabled = true;
      $('concern-input').value = '';
      shareHistory.push({ role: 'user', text: raw });
      renderShareThread(true);
      try {
        const started = await api('/api/v1/share/chat/start', {
          method: 'POST',
          body: JSON.stringify({
            history: shareHistory,
            language: $('lang-select').value,
          }),
        });
        let res = null;
        const jobId = started.job_id;
        for (let attempt = 0; attempt < 240; attempt++) {
          await new Promise((r) => setTimeout(r, 350));
          const job = await api('/api/v1/share/chat/job/' + encodeURIComponent(jobId));
          if (job.status === 'running') {
            if (job.partial_reply) renderShareThread(true, job.partial_reply);
            continue;
          }
          if (job.status === 'error') {
            throw new Error(job.error || 'Conversation error');
          }
          res = job.result;
          break;
        }
        if (!res) throw new Error('EchoAction took too long to reply — please try again.');
        if (res.status === 'escalate_crisis' || res.status === 'block_ethical_floor') {
          const resourcesHtml = (res.crisis_resources || []).map((r) =>
            `<li><strong>${esc(r.name)}</strong>: ${esc(r.contact)} ${r.url ? `(<a href="${esc(r.url)}" target="_blank" rel="noopener">website</a>)` : ''}</li>`
          ).join('');
          $('crisis-panel').innerHTML = `
            <h2 style="margin-top:0;color:#fecaca;">Pause — Your Safety Comes First</h2>
            <p>${esc(res.assistant_reply)}</p>
            ${resourcesHtml ? `<ul>${resourcesHtml}</ul>` : ''}
          `;
          $('crisis-panel').classList.remove('hidden');
          renderShareThread(false);
          return res;
        }
        shareHistory.push({ role: 'ai', text: res.assistant_reply });
        shareExtracted = res.extracted || shareExtracted;
        if (shareExtracted.location_hint && !$('location-input').value.trim()) {
          $('location-input').value = shareExtracted.location_hint;
        }
        renderShareThread(false);
        renderCapturedStrip(!!res.ready_for_path);
        $('concern-input').focus();
        return res;
      } catch (e) {
        renderShareThread(false);
        alert(e.message);
        return null;
      } finally {
        isShareSending = false;
        $('btn-share-send').disabled = false;
      }
    }

    $('btn-share-send').addEventListener('click', () => sendShareTurn());
    $('concern-input').addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendShareTurn();
      }
    });
    $('btn-share-reset').addEventListener('click', () => {
      shareHistory = [];
      shareExtracted = { core_concern: '', personal_story: '', requested_action: '', location_hint: '', passions: [], own_words_summary: '', succinct_summary: '' };
      whyEditedManually = false;
      askEditedManually = false;
      activeRecipientType = 'office';
      activeOrgId = '';
      $('concern-input').value = '';
      $('captured-strip').classList.add('hidden');
      $('btn-step1-next').className = 'ghost';
      $('btn-step1-next').textContent = "I'm ready — Find My Path →";
      renderShareThread();
    });

    // Starter chips (Step 1) — immediately start the guided conversation
    document.querySelectorAll('.chip[data-example]').forEach((btn) => {
      btn.addEventListener('click', () => {
        if (btn.dataset.loc) $('location-input').value = btn.dataset.loc;
        sendShareTurn(btn.dataset.example);
      });
    });

    // Voice Input
    $('btn-voice-in').addEventListener('click', () => {
      const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
      if (!SR) { alert('Voice input is not supported in this browser — you can type directly.'); return; }
      const rec = new SR();
      rec.lang = $('lang-select').value === 'es' ? 'es-US' : 'en-US';
      rec.onresult = (ev) => {
        const text = ev.results[0][0].transcript;
        $('concern-input').value = ($('concern-input').value ? $('concern-input').value + ' ' : '') + text;
      };
      rec.start();
    });

    async function runConverseAndShowResults() {
      const message = (shareExtracted.core_concern || $('concern-input').value).trim();
      if (!message) { showView('guided', 1); return; }
      setLoading(true, 'Finding who actually has authority & checking upcoming votes...');
      try {
        const res = await api('/api/v1/converse', {
          method: 'POST',
          body: JSON.stringify({
            message,
            personal_why: (shareExtracted.own_words_summary || shareExtracted.personal_story || '').trim(),
            succinct_summary: (shareExtracted.succinct_summary || '').trim(),
            requested_action: (shareExtracted.requested_action || '').trim(),
            passions: shareExtracted.passions || [],
            location_text: $('location-input').value.trim(),
            time_available: selectedTime,
            language: $('lang-select').value,
            open_case: true,
          }),
        });
        if (res.status === 'escalate_crisis' || res.status === 'block_ethical_floor') {
          const resourcesHtml = (res.crisis_resources || []).map((r) =>
            `<li><strong>${esc(r.name)}</strong>: ${esc(r.contact)} ${r.url ? `(<a href="${esc(r.url)}" target="_blank" rel="noopener">website</a>)` : ''}</li>`
          ).join('');
          $('crisis-panel').innerHTML = `
            <h2 style="margin-top:0;color:#fecaca;">Pause — Your Safety Comes First</h2>
            <p>${esc(res.assistant_reply)}</p>
            ${resourcesHtml ? `<ul>${resourcesHtml}</ul>` : ''}
          `;
          $('crisis-panel').classList.remove('hidden');
          return;
        }
        currentIntake = res;
        currentCase = res.case;
        whyEditedManually = false;
        askEditedManually = false;
        if ((shareExtracted.passions || []).length) {
          api('/api/v1/watchlist/sync-passions', {
            method: 'POST',
            body: JSON.stringify({
              passions: shareExtracted.passions,
              jurisdiction_id: res.authority_map?.primary_jurisdiction?.jurisdiction_id || '',
            }),
          }).catch(() => {});
        }
        renderStep3(res);
        showView('guided', 3);
        loadStatus();
      } catch (e) {
        alert(e.message);
      } finally {
        setLoading(false);
      }
    }

    // Step 1 -> Results directly if location already saved/entered, otherwise fast Location step
    $('btn-step1-next').addEventListener('click', async () => {
      const pendingText = $('concern-input').value.trim();
      if (pendingText) {
        const r = await sendShareTurn(pendingText);
        if (r && (r.status === 'escalate_crisis' || r.status === 'block_ethical_floor')) return;
      }
      if (!shareExtracted.core_concern) {
        $('concern-input').focus();
        return;
      }
      whyEditedManually = false;
      askEditedManually = false;
      $('why-input').value = selectedVoiceStyle === 'succinct'
        ? (shareExtracted.succinct_summary || shareExtracted.personal_story || shareExtracted.core_concern)
        : (shareExtracted.own_words_summary || shareExtracted.personal_story || shareExtracted.core_concern);
      $('sender-ask').value = shareExtracted.requested_action || '';
      if ($('location-input').value.trim()) {
        await runConverseAndShowResults();
        return;
      }
      const preview = shareExtracted.core_concern.length > 110
        ? shareExtracted.core_concern.slice(0, 107) + '...'
        : shareExtracted.core_concern;
      $('step2-reflection').textContent = `Got it — "${preview}". Everything you shared is already saved for your draft. Add an optional city or ZIP, or jump straight to results:`;
      showView('guided', 2);
    });

    function applyRecommendedChannel(recCh, whyText) {
      document.querySelectorAll('.action-card[data-pick-channel]').forEach((card) => {
        const isRec = card.dataset.pickChannel === recCh;
        card.classList.toggle('recommended', isRec);
        const badge = card.querySelector('.badge');
        if (badge) {
          if (isRec) {
            badge.className = 'badge';
            badge.textContent = 'Recommended for Your Time';
          } else {
            badge.className = 'badge teal';
            badge.textContent = card.dataset.pickChannel === 'phone_call'
              ? 'Highest Direct Impact'
              : card.dataset.pickChannel === 'printable_letter'
                ? 'Tangible Paper Trail'
                : 'Quick Digital';
          }
        }
      });
      if (whyText) {
        $('time-strategy-note').textContent = whyText;
      }
    }

    // Step 3 Time tiles — immediately highlights/updates recommended channel in context!
    document.querySelectorAll('.choice-tile[data-time]').forEach((tile) => {
      tile.addEventListener('click', async () => {
        document.querySelectorAll('.choice-tile[data-time]').forEach((t) => t.classList.remove('selected'));
        tile.classList.add('selected');
        selectedTime = tile.dataset.time;
        const concern = (currentCase?.user_concern || shareExtracted.core_concern || '').trim();
        const loc = ($('location-input').value || currentCase?.location_text || '').trim();
        try {
          const routed = await api('/api/v1/route', {
            method: 'POST',
            body: JSON.stringify({
              concern_text: concern,
              location_text: loc,
              time_available: selectedTime,
            }),
          });
          if (routed.action_strategy) {
            applyRecommendedChannel(
              routed.action_strategy.recommended_channel,
              routed.action_strategy.why_this_channel
            );
            return;
          }
        } catch (_) {}
        const fallbackRec = selectedTime === '30s' ? 'email' : (selectedTime === '15m+' ? 'printable_letter' : 'phone_call');
        applyRecommendedChannel(fallbackRec, '');
      });
    });

    function getActiveLocationInputs(overrides = {}) {
      const address = (overrides.address !== undefined ? overrides.address : ($('sender-address')?.value || savedProfile?.mailing_address || '')).trim();
      const location = (overrides.location !== undefined ? overrides.location : ($('location-input')?.value || currentCase?.location_text || savedProfile?.location_text || '')).trim();
      const explicitZip = (overrides.zip !== undefined ? overrides.zip : '').trim();
      const zipMatch = (explicitZip || address || location).match(/\b(\d{5})(?:-\d{4})?\b/);
      const zip = explicitZip || (zipMatch ? zipMatch[1] : '');
      const state = (overrides.state !== undefined ? overrides.state : '').trim();
      return { zip, address, state, location };
    }

    async function fetchConstituentLegislators(overrides = {}) {
      const q = getActiveLocationInputs(overrides);
      const key = `${q.zip}|${q.address}|${q.state}|${q.location}`;
      if (resolvedLegislators && resolvedLegislatorsKey === key) {
        return resolvedLegislators;
      }
      const params = new URLSearchParams();
      if (q.zip) params.set('zip', q.zip);
      if (q.address) params.set('address', q.address);
      if (q.state) params.set('state', q.state);
      if (q.location) params.set('location', q.location);
      try {
        const res = await api('/api/v1/legislators?' + params.toString());
        resolvedLegislators = res;
        resolvedLegislatorsKey = key;
        return res;
      } catch (err) {
        return {
          live: false,
          zip5: q.zip,
          state: q.state,
          members: [],
          fallback_note: 'Could not reach legislator directory right now — use the official lookup links below.',
          us_house: { lookup_url: q.zip ? `https://ziplook.house.gov/htbin/findrep_house?ZIP=${encodeURIComponent(q.zip)}` : 'https://www.house.gov/representatives/find-your-representative', phone_fallback: '(202) 224-3121', members: [] },
          us_senate: { lookup_url: 'https://www.senate.gov/senators/senators-contact.htm', phone_fallback: '(202) 224-3121', members: [] },
          tx_legislature: { applicable: true, lookup_url: 'https://wrm.capitol.texas.gov/', phone_fallback: '(512) 463-4630', house_members: [], senate_members: [] },
        };
      }
    }

    function detectRecipientChamberFilter(recipientLabel) {
      const low = String(recipientLabel || '').toLowerCase();
      if (low.includes('u.s. representative') || low.includes('house of representatives')) return ['us_house'];
      if (low.includes('u.s. senator') || low.includes('united states senate')) return ['us_senate'];
      if (low.includes('governor of texas')) return ['tx_governor'];
      if (low.includes('texas state') || low.includes('texas legislature')) return ['tx_house', 'tx_senate'];
      return null;
    }

    function renderLegislatorCardsHtml(data, opts = {}) {
      if (!data) return '';
      const allMembers = Array.isArray(data.members) ? data.members : [];
      const filterChambers = Array.isArray(opts.chambers) && opts.chambers.length ? opts.chambers : null;
      const shownMembers = filterChambers ? allMembers.filter((m) => filterChambers.includes(m.chamber)) : allMembers;
      const list = shownMembers.length ? shownMembers : allMembers;
      const heading = opts.heading || (data.zip5 ? `Your Representatives for ZIP ${data.zip5}${data.state ? ' (' + data.state + ')' : ''}` : 'Your Elected Representatives');
      const showToggle = !!(filterChambers && shownMembers.length && allMembers.length > shownMembers.length && opts.toggleId);

      const noteHtml = data.fallback_note
        ? `<div class="why-cue" style="margin:0.45rem 0 0.6rem;"><span>${esc(data.fallback_note)}</span></div>`
        : '';

      const cardsHtml = list.length
        ? `<div class="legislators-grid">${list.map((m) => {
            const targetUrl = m.contact_url || m.official_url || '';
            const partyBadge = m.party ? `<span class="badge teal">${esc(m.party)}</span>` : '';
            const exactBadge = (m.exact_address_match && data.address_precision === 'exact_address' && m.chamber !== 'us_senate' && m.chamber !== 'tx_governor')
              ? `<span class="badge ok">✓ Street Match</span>`
              : '';
            return `
              <div class="legislator-card ${m.exact_address_match && data.address_precision === 'exact_address' ? 'exact-match' : ''}">
                <div class="row-between" style="margin-bottom:0.25rem;">
                  <strong style="color:var(--gold);font-size:1rem;">${esc(m.name)}</strong>
                  <div style="display:flex;gap:0.35rem;flex-wrap:wrap;">${partyBadge}${exactBadge}</div>
                </div>
                <div class="muted" style="font-size:0.86rem;">${esc(m.office)}${m.district ? ' · ' + esc(m.district) : ''}</div>
                ${m.contact_hint ? `<div class="muted" style="font-size:0.8rem;margin-top:0.25rem;">${esc(m.contact_hint)}</div>` : ''}
                ${m.email ? `<div class="muted" style="font-size:0.8rem;margin-top:0.15rem;">Email: ${esc(m.email)}</div>` : ''}
                <div class="office-actions-row">
                  ${targetUrl ? `<a class="btn-link gold office-link-pill" href="${esc(targetUrl)}" target="_blank" rel="noopener">Open Official Site / Portal ↗</a>` : ''}
                  ${m.phone ? `<a class="btn-link primary office-link-pill" href="tel:${esc(m.phone)}">📞 ${esc(m.phone)}</a>` : ''}
                </div>
              </div>
            `;
          }).join('')}</div>`
        : `<div class="legislators-grid">
             <div class="legislator-card">
               <strong style="color:var(--gold);">Official Lookup &amp; Switchboard Fallbacks</strong>
               <div class="muted" style="font-size:0.85rem;margin-top:0.25rem;">Enter a 5-digit ZIP code or street address above, or open the official directory directly:</div>
               <div class="office-actions-row">
                 <a class="btn-link gold office-link-pill" href="${esc(data.us_house?.lookup_url || 'https://www.house.gov/representatives/find-your-representative')}" target="_blank" rel="noopener">Open Official Site / Portal (U.S. House) ↗</a>
                 <a class="btn-link office-link-pill" href="${esc(data.us_senate?.lookup_url || 'https://www.senate.gov/senators/senators-contact.htm')}" target="_blank" rel="noopener">U.S. Senate ↗</a>
                 <a class="btn-link office-link-pill" href="${esc(data.tx_legislature?.lookup_url || 'https://wrm.capitol.texas.gov/')}" target="_blank" rel="noopener">Texas WRM ↗</a>
                 <a class="btn-link primary office-link-pill" href="tel:(202) 224-3121">📞 Capitol Switchboard (202) 224-3121</a>
               </div>
             </div>
           </div>`;

      const toggleHtml = showToggle
        ? `<button type="button" class="ghost" id="${esc(opts.toggleId)}" style="font-size:0.82rem;color:var(--cyan);padding:0.2rem 0.5rem;">Show all ${allMembers.length} federal &amp; state reps →</button>`
        : '';

      return `
        <div class="legislators-panel">
          <div class="row-between">
            <strong style="color:var(--cyan);font-size:0.98rem;">${esc(heading)}</strong>
            ${toggleHtml}
          </div>
          ${noteHtml}
          ${cardsHtml}
        </div>
      `;
    }

    function mountStep3Legislators(locText) {
      const box = $('step3-legislators-box');
      if (!box) return;
      const q = getActiveLocationInputs({ location: locText || '' });
      if (!q.zip && !q.address && !q.state && !q.location) {
        box.classList.add('hidden');
        box.innerHTML = '';
        return;
      }
      box.classList.remove('hidden');
      box.innerHTML = '<div class="legislators-panel"><span class="muted">Resolving your specific U.S. &amp; state representatives...</span></div>';
      fetchConstituentLegislators({ location: locText || '' }).then((data) => {
        if (!box) return;
        box.innerHTML = renderLegislatorCardsHtml(data, {
          heading: data.zip5 ? `Resolved Representatives for ZIP ${data.zip5}` : 'Resolved Representatives for Your Area',
        });
      });
    }

    // Step 2 -> Step 3 (Call /api/v1/converse with Zen Mokugyo loader)
    $('btn-step2-go').addEventListener('click', () => runConverseAndShowResults());

    function renderStep3(res) {
      const auth = res.authority_map;
      const offices = auth?.primary_jurisdiction?.offices || [];
      const lead = offices[0];
      const others = offices.slice(1);
      const bills = res.related_bills || [];
      const comms = res.community_matches || [];

      $('gov-context-badge').textContent = (auth?.governance_context || 'government').replace(/_/g, ' ').toUpperCase();
      const locText = (res.case?.location_text || $('location-input').value || '').trim();
      $('step3-location-chip').textContent = locText ? `Location: ${locText}` : 'Location: Optional';
      $('step3-location-chip').classList.remove('hidden');
      $('step3-explanation').textContent = auth?.routing_explanation || '';

      if (lead) {
        $('spotlight-office').innerHTML = `
          <div class="badge" style="margin-bottom:0.45rem;">Best First Office to Reach</div>
          <div style="font-size:1.15rem;font-weight:700;color:var(--gold);">${esc(lead.title)}</div>
          <div class="muted">${esc(lead.body)}</div>
          <div style="margin-top:0.6rem;display:grid;gap:0.35rem;font-size:0.94rem;">
            ${lead.phone ? `<div><strong>Phone:</strong> ${esc(lead.phone)} <span class="muted">(${esc(lead.phone_note)})</span></div>` : ''}
            ${lead.mailing_address ? `<div><strong>Mail:</strong> ${esc(lead.mailing_address)}</div>` : ''}
            <div><strong>Why this works:</strong> ${esc(lead.formal_channel)}</div>
            <div class="office-actions-row">
              ${lead.phone ? `<a class="btn-link primary office-link-pill" href="tel:${esc(lead.phone)}">📞 Call ${esc(lead.phone)}</a>` : ''}
              <a class="btn-link office-link-pill" href="${esc(lead.source_url)}" target="_blank" rel="noopener">Official source &amp; portal ↗</a>
            </div>
          </div>
        `;
      }

      if (bills.length) {
        const b0 = bills[0];
        const pCount = (shareExtracted.passions || []).length;
        $('prevote-headsup').innerHTML = `
          <div style="width:100%;">
            <div class="row-between">
              <strong>Timing heads-up before votes:</strong>
              <button type="button" class="ghost" style="padding:0.2rem 0.55rem;font-size:0.82rem;color:var(--cyan);" onclick="openWatchWithPassions()">
                ${pCount > 1 ? `Monitor Bills for All ${pCount} Passions →` : 'Open Bill Monitor →'}
              </button>
            </div>
            <div>${esc(b0.title)}</div>
            <div class="muted" style="font-size:0.84rem;margin-top:0.15rem;">Next milestone: ${esc(b0.next_deadline)}</div>
          </div>
        `;
        $('prevote-headsup').classList.remove('hidden');
      } else {
        $('prevote-headsup').classList.add('hidden');
      }

      // Highlight recommended action card based on strategy
      const recCh = res.action_strategy?.recommended_channel || 'phone_call';
      applyRecommendedChannel(recCh, res.action_strategy?.why_this_channel || '');
      document.querySelectorAll('.choice-tile[data-time]').forEach((t) => {
        t.classList.toggle('selected', t.dataset.time === (res.action_strategy?.time_available || selectedTime));
      });

      // Progressive disclosure drawers (closed by default!)
      $('drawer-other-offices').open = false;
      $('drawer-other-offices').classList.toggle('hidden', others.length === 0);
      $('sum-other-offices').textContent = `Other offices you can reach (${others.length})`;
      $('other-offices-body').innerHTML = others.map((o) => `
        <div style="padding:0.75rem 0;border-bottom:1px solid rgba(148,163,184,0.12);">
          <strong style="color:var(--gold);">${esc(o.title)}</strong> <span class="muted">— ${esc(o.body)}</span>
          <div class="muted" style="margin-top:0.2rem;">${esc(o.formal_channel)}</div>
          <div class="office-actions-row">
            ${o.phone ? `<a class="btn-link office-link-pill" href="tel:${esc(o.phone)}">📞 ${esc(o.phone)}</a>` : ''}
            <a class="btn-link office-link-pill" href="${esc(o.source_url)}" target="_blank" rel="noopener">Official link ↗</a>
          </div>
        </div>
      `).join('');

      $('drawer-bills').open = false;
      $('sum-bills').textContent = `Upcoming bills & vote timing (${bills.length})`;
      $('bills-body').innerHTML = bills.map((b) => `
        <div style="padding:0.75rem 0;border-bottom:1px solid rgba(148,163,184,0.12);">
          <div style="font-weight:600;color:var(--cyan);">${esc(b.title)}</div>
          <div class="muted" style="font-size:0.82rem;">${esc(b.stage)} · Deadline: ${esc(b.next_deadline)}</div>
          <p style="margin:0.3rem 0;font-size:0.9rem;">${esc(b.plain_language_summary)}</p>
          <div class="muted" style="font-size:0.8rem;"><a href="${esc(b.source_url)}" target="_blank" rel="noopener">Primary source ↗</a> · ${esc(b.uncertainty_note)}</div>
        </div>
      `).join('');

      $('communities-body').innerHTML = comms.map((c) => renderCommunityCard(c)).join('') || '<p class="muted">No matched organizations yet — browse all groups above.</p>';

      mountStep3Legislators(locText);

      $('drawer-sources').open = false;
      const ev = currentCase?.evidence || [];
      $('sources-body').innerHTML = `
        <ul style="padding-left:1.1rem;font-size:0.86rem;margin-top:0.65rem;">
          ${ev.map((e) => `<li><a href="${esc(e.source_url)}" target="_blank" rel="noopener">${esc(e.title)}</a> <span class="muted">(${esc(e.source_type)}, retrieved ${esc(e.retrieved_at.slice(0,10))})</span></li>`).join('')}
        </ul>
        <button type="button" onclick="reportErrorPrompt('${esc(currentCase?.case_id || '')}')">Report an Inaccurate Source or Deadline</button>
      `;
    }

    function renderCommunityCard(c) {
      return `
        <div class="spotlight-box" style="margin:0.65rem 0;">
          <div class="row-between" style="margin-bottom:0.35rem;">
            <strong style="color:var(--gold);font-size:1.02rem;">${esc(c.name)}</strong>
            <span class="badge teal">${esc((c.scope || '').replace(/_/g, ' '))}</span>
          </div>
          <p style="margin:0.25rem 0;font-size:0.9rem;">${esc(c.description)}</p>
          <div class="muted" style="font-size:0.84rem;margin-bottom:0.6rem;">${esc(c.outreach_note || c.participation)}</div>
          <div class="community-actions">
            <button type="button" class="primary" onclick="startOrgOutreach('${esc(c.org_id)}')">Write to Them</button>
            <a class="btn-link" href="${esc(c.contact_url || c.url)}" target="_blank" rel="noopener">Visit Website ↗</a>
          </div>
        </div>
      `;
    }

    async function loadPeopleLegislators(customInput) {
      const listEl = $('people-legislators-list');
      if (!listEl) return;
      const raw = (customInput !== undefined ? customInput : ($('people-zip-input')?.value || '')).trim();
      const q = getActiveLocationInputs(raw ? { location: raw, address: raw.includes(',') || /\d+\s+[A-Za-z]/.test(raw) ? raw : '' } : {});
      if ($('people-zip-input') && !$('people-zip-input').value.trim()) {
        $('people-zip-input').value = q.address || q.location || q.zip || '';
      }
      listEl.innerHTML = '<p class="muted">Looking up your elected representatives...</p>';
      const data = await fetchConstituentLegislators(q);
      listEl.innerHTML = renderLegislatorCardsHtml(data, {
        heading: data.zip5 ? `Elected Representatives for ZIP ${data.zip5}` : 'Elected Representatives & Official Portals',
      });
    }

    async function openPeopleView(queryOverride) {
      showView('view-people');
      const q = (queryOverride !== undefined ? queryOverride : ($('people-filter-input').value || shareExtracted.core_concern || currentCase?.user_concern || (shareExtracted.passions || []).join(' '))).trim();
      if (q && !$('people-filter-input').value.trim()) {
        $('people-filter-input').value = q;
      }
      loadPeopleLegislators().catch(() => {});
      const jid = currentCase?.jurisdiction_id || savedProfile?.jurisdiction_id || '';
      const res = await api(`/api/v1/communities?q=${encodeURIComponent(q)}&jurisdiction_id=${encodeURIComponent(jid)}&limit=15`);
      const list = res.communities || [];
      $('people-list').innerHTML = list.map((c) => renderCommunityCard(c)).join('') || '<p class="muted">No matching groups found.</p>';
    }
    window.openPeopleView = openPeopleView;

    $('btn-people-legislators').addEventListener('click', () => {
      resolvedLegislatorsKey = '';
      loadPeopleLegislators($('people-zip-input').value);
    });
    $('people-zip-input').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        resolvedLegislatorsKey = '';
        loadPeopleLegislators($('people-zip-input').value);
      }
    });
    $('btn-people-search').addEventListener('click', () => openPeopleView($('people-filter-input').value));
    $('people-filter-input').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); openPeopleView($('people-filter-input').value); }
    });

    async function startOrgOutreach(orgId) {
      if (!currentCase) {
        const seedConcern = (shareExtracted.core_concern || $('people-filter-input').value || 'Community civic participation and local outreach').trim();
        const intake = await api('/api/v1/converse', {
          method: 'POST',
          body: JSON.stringify({
            message: seedConcern,
            personal_why: (shareExtracted.own_words_summary || shareExtracted.personal_story || '').trim(),
            succinct_summary: (shareExtracted.succinct_summary || '').trim(),
            requested_action: (shareExtracted.requested_action || '').trim(),
            passions: shareExtracted.passions || [],
            location_text: ($('location-input').value || savedProfile?.location_text || '').trim(),
            time_available: selectedTime,
            language: $('lang-select').value,
            open_case: true,
          }),
        });
        currentCase = intake.case;
      }
      if (!currentCase) return;
      activeRecipientType = 'organization';
      activeOrgId = orgId;
      selectedChannel = 'email';
      whyEditedManually = false;
      askEditedManually = false;
      $('why-input').value = selectedVoiceStyle === 'succinct'
        ? (currentCase.succinct_summary || shareExtracted.succinct_summary || currentCase.desired_outcome || currentCase.user_concern)
        : (shareExtracted.own_words_summary || currentCase.desired_outcome || currentCase.user_concern);
      $('sender-ask').value = currentCase.requested_action || shareExtracted.requested_action || 'I would love to learn how to get involved, volunteer, or attend upcoming local meetings.';
      $('step4-title').textContent = 'Your Community Outreach Draft is ready';
      $('personalize-card').classList.remove('hidden');
      $('handoff-card').classList.add('hidden');
      showView('guided', 4);
      await autoComposeStep4();
    }
    window.startOrgOutreach = startOrgOutreach;

    $('why-input').addEventListener('input', () => { whyEditedManually = true; });
    $('sender-ask').addEventListener('input', () => { askEditedManually = true; });

    function syncCallChecklistTarget(rowsId, labelId, fillId, barId, bannerId, stageId, textId, onSelectSubject) {
      const rowsEl = $(rowsId);
      const labelEl = $(labelId);
      const fillEl = $(fillId);
      const barEl = $(barId);
      if (!rowsEl || !labelEl || !fillEl || !barEl) return;

      const total = callSubjectsList.length;
      const doneCount = callSubjectsList.filter((s) => !!callChecklistState[s.subject_id]).length;
      const pct = total ? Math.round((doneCount / total) * 100) : 0;
      labelEl.textContent = `${doneCount} of ${total} calls complete · ${pct}%`;
      fillEl.style.width = `${pct}%`;
      barEl.setAttribute('aria-valuenow', String(pct));

      rowsEl.innerHTML = callSubjectsList.map((s, idx) => {
        const isDone = !!callChecklistState[s.subject_id];
        const isActive = activeCallSubjectId === s.subject_id;
        return `
          <div class="call-todo-row ${isDone ? 'is-done' : ''} ${isActive ? 'active-subject' : ''}">
            <label class="call-todo-check-wrap">
              <input type="checkbox" class="call-todo-check" data-subj-check="${esc(s.subject_id)}" aria-label="Mark call ${idx + 1}: ${esc(s.label)} complete" ${isDone ? 'checked' : ''} />
            </label>
            <button type="button" class="call-todo-btn" data-subj-select="${esc(s.subject_id)}">
              <span><strong>#${idx + 1}:</strong> ${esc(s.label)}</span>
            </button>
            <span class="badge call-todo-status ${isDone ? 'ok' : 'teal'}" style="font-size:0.72rem;">${isDone ? 'Called ✓' : 'Load script'}</span>
          </div>
        `;
      }).join('');

      rowsEl.querySelectorAll('[data-subj-select]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const sid = btn.getAttribute('data-subj-select');
          const subj = callSubjectsList.find((x) => x.subject_id === sid);
          if (!subj) return;
          activeCallSubjectId = sid;
          onSelectSubject(subj);
          refreshAllCallChecklists();
        });
      });

      rowsEl.querySelectorAll('[data-subj-check]').forEach((cb) => {
        cb.addEventListener('change', async () => {
          const sid = cb.getAttribute('data-subj-check');
          const checked = !!cb.checked;
          callChecklistState[sid] = checked;
          const newDone = callSubjectsList.filter((s) => !!callChecklistState[s.subject_id]).length;
          refreshAllCallChecklists();
          if (checked) {
            triggerCallCelebration(newDone, callSubjectsList.length);
          }
          const cid = currentCase && currentCase.case_id ? currentCase.case_id : '';
          if (cid) {
            try {
              const saved = await api(`/api/v1/cases/${encodeURIComponent(cid)}/call-checklist`, {
                method: 'POST',
                body: JSON.stringify({ subject_id: sid, completed: checked }),
              });
              if (saved && saved.call_checklist) {
                callChecklistState = { ...callChecklistState, ...saved.call_checklist };
                currentCase.call_checklist = callChecklistState;
              }
            } catch (_) {
              // Keep optimistic local state if offline/unsaved
            }
          }
        });
      });
    }

    function refreshAllCallChecklists() {
      syncCallChecklistTarget(
        'call-checklist-rows',
        'call-progress-label',
        'call-progress-fill',
        'call-progress-bar',
        'call-celebration-banner',
        'call-confetti-stage',
        'call-celebration-text',
        (subj) => {
          $('step4-draft-preview').value = subj.script;
          if (pendingCompose && pendingCompose.receipt) {
            pendingCompose.receipt.draft_text = subj.script;
          }
        }
      );
      syncCallChecklistTarget(
        'handoff-call-checklist-rows',
        'handoff-call-progress-label',
        'handoff-call-progress-fill',
        'handoff-call-progress-bar',
        'handoff-call-celebration-banner',
        'handoff-call-confetti-stage',
        'handoff-call-celebration-text',
        (subj) => {
          const tp = $('handoff-call-teleprompter');
          if (tp) tp.textContent = subj.script;
          if (pendingCompose && pendingCompose.receipt) {
            pendingCompose.receipt.draft_text = subj.script;
          }
        }
      );
    }

    function triggerCallCelebration(doneCount, totalCount) {
      const msg = doneCount >= totalCount && totalCount > 0
        ? 'All calls checked off! Every single-subject concern has been voiced on the record.'
        : `Nice work! Call #${doneCount} is on the constituent tally.`;
      const reducedMotion = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      const palette = ['#14b8a6', '#d4a853', '#38bdf8', '#34d399', '#fde68a'];
      [
        ['call-celebration-banner', 'call-confetti-stage', 'call-celebration-text'],
        ['handoff-call-celebration-banner', 'handoff-call-confetti-stage', 'handoff-call-celebration-text'],
      ].forEach(([bId, sId, tId]) => {
        const banner = $(bId);
        const stage = $(sId);
        const txt = $(tId);
        if (!banner || !txt) return;
        txt.textContent = msg;
        banner.classList.remove('hidden');
        if (stage) {
          stage.innerHTML = '';
          if (!reducedMotion) {
            for (let i = 0; i < 12; i += 1) {
              const dot = document.createElement('span');
              dot.className = 'call-confetti-dot';
              dot.style.left = `${8 + (i * 7.5)}%`;
              dot.style.bottom = '4px';
              dot.style.background = palette[i % palette.length];
              dot.style.setProperty('--dx', `${((i % 2 === 0 ? 1 : -1) * (8 + (i % 4) * 6))}px`);
              stage.appendChild(dot);
            }
          }
        }
      });
    }

    async function autoComposeStep4() {
      if (!currentCase) return;
      setLoading(true, selectedVoiceStyle === 'succinct'
        ? 'Shaping a clear, succinct draft from your conversation...'
        : 'Shaping your draft in your own words from our conversation...');
      try {
        if (!whyEditedManually) {
          const syncedWhy = selectedVoiceStyle === 'succinct'
            ? (shareExtracted.succinct_summary || currentCase.succinct_summary || shareExtracted.personal_story || currentCase.desired_outcome || currentCase.user_concern)
            : (shareExtracted.own_words_summary || shareExtracted.personal_story || currentCase.desired_outcome || currentCase.user_concern);
          if (syncedWhy) $('why-input').value = syncedWhy;
        }
        const storyText = $('why-input').value.trim()
          || (selectedVoiceStyle === 'succinct'
            ? (shareExtracted.succinct_summary || currentCase.succinct_summary)
            : (shareExtracted.own_words_summary || currentCase.desired_outcome))
          || shareExtracted.personal_story
          || shareExtracted.core_concern
          || currentCase.user_concern;
        const askText = $('sender-ask').value.trim() || currentCase.requested_action || shareExtracted.requested_action || '';
        const res = await api('/api/v1/compose', {
          method: 'POST',
          body: JSON.stringify({
            case_id: currentCase.case_id,
            channel: selectedChannel,
            sender_name: $('sender-name').value.trim(),
            sender_city_zip: $('location-input').value.trim(),
            sender_address: $('sender-address').value.trim(),
            sender_email: $('sender-email').value.trim(),
            sender_phone: $('sender-phone').value.trim(),
            personal_story: storyText,
            requested_action: askText,
            voice_style: selectedVoiceStyle,
            recipient_type: activeRecipientType,
            org_id: activeOrgId,
            language: $('lang-select').value,
          }),
        });
        if (!res.receipt) {
          alert(res.assistant_reply || 'Paused by TWiN Compass.');
          return;
        }
        pendingCompose = res;
        $('step4-draft-preview').value = res.receipt.draft_text;

        const isCallMode = selectedChannel === 'phone_call' && Array.isArray(res.call_subjects) && res.call_subjects.length > 0;
        $('call-mode-assistant').classList.toggle('hidden', !isCallMode);
        if (isCallMode) {
          callSubjectsList = res.call_subjects;
          const cid = currentCase.case_id || '__draft__';
          if (callChecklistCaseId !== cid) {
            callChecklistCaseId = cid;
            callChecklistState = { ...(res.call_checklist || currentCase.call_checklist || {}) };
            activeCallSubjectId = callSubjectsList[0].subject_id;
          } else if (res.call_checklist && Object.keys(res.call_checklist).length) {
            callChecklistState = { ...callChecklistState, ...res.call_checklist };
          }
          if (!callSubjectsList.some((s) => s.subject_id === activeCallSubjectId)) {
            activeCallSubjectId = callSubjectsList[0].subject_id;
          }
          $('call-celebration-banner').classList.add('hidden');
          refreshAllCallChecklists();
        } else {
          callSubjectsList = [];
        }
      } catch (e) {
        alert(e.message);
      } finally {
        setLoading(false);
      }
    }

    // Step 3 -> Step 4 (Pick channel -> auto-compose immediately, zero rewriting!)
    document.querySelectorAll('.action-card[data-pick-channel]').forEach((btn) => {
      btn.addEventListener('click', async () => {
        activeRecipientType = 'office';
        activeOrgId = '';
        selectedChannel = btn.dataset.pickChannel;
        const titles = {
          phone_call: 'Your Phone Call Guide is ready',
          printable_letter: 'Your Formal Letter to Mail is ready',
          email: 'Your Email / Portal Note is ready',
        };
        $('step4-title').textContent = titles[selectedChannel] || 'Your draft is ready from what you shared';
        $('personalize-card').classList.remove('hidden');
        $('handoff-card').classList.add('hidden');
        showView('guided', 4);
        await autoComposeStep4();
      });
    });

    // Voice Style Toggle (My Own Words vs More Succinct)
    document.querySelectorAll('.voice-pill[data-style]').forEach((pill) => {
      pill.addEventListener('click', async () => {
        selectedVoiceStyle = pill.dataset.style;
        document.querySelectorAll('.voice-pill[data-style]').forEach((p) => p.classList.toggle('active', p === pill));
        await autoComposeStep4();
      });
    });
    $('btn-refresh-draft').addEventListener('click', async () => {
      resolvedLegislatorsKey = '';
      $('profile-inline-status').textContent = 'Saving...';
      try {
        const updated = await api('/api/v1/profile', {
          method: 'POST',
          body: JSON.stringify({
            display_name: $('sender-name').value.trim(),
            location_text: $('location-input').value.trim(),
            mailing_address: $('sender-address').value.trim(),
            email: $('sender-email').value.trim(),
            phone: $('sender-phone').value.trim(),
          }),
        });
        hydrateProfileInputs(updated);
        $('profile-inline-status').textContent = 'Saved to local profile & updated draft.';
      } catch (e) {
        $('profile-inline-status').textContent = e.message;
      }
      await autoComposeStep4();
    });
    $('btn-apply-only').addEventListener('click', () => {
      resolvedLegislatorsKey = '';
      autoComposeStep4();
    });
    $('btn-rebuild-from-details').addEventListener('click', () => autoComposeStep4());

    // Saved Local Profile View Actions
    $('btn-profile-save').addEventListener('click', async () => {
      resolvedLegislatorsKey = '';
      const updated = await api('/api/v1/profile', {
        method: 'POST',
        body: JSON.stringify({
          display_name: $('prof-name').value.trim(),
          location_text: $('prof-location').value.trim(),
          mailing_address: $('prof-address').value.trim(),
          email: $('prof-email').value.trim(),
          phone: $('prof-phone').value.trim(),
        }),
      });
      $('sender-name').value = updated.display_name || '';
      $('location-input').value = updated.location_text || '';
      $('sender-address').value = updated.mailing_address || '';
      $('sender-email').value = updated.email || '';
      $('sender-phone').value = updated.phone || '';
      hydrateProfileInputs(updated);
      $('profile-save-status').textContent = 'Profile saved locally!';
    });
    $('btn-profile-clear').addEventListener('click', async () => {
      const cleared = await api('/api/v1/profile', {
        method: 'POST',
        body: JSON.stringify({
          display_name: '',
          location_text: '',
          mailing_address: '',
          email: '',
          phone: '',
        }),
      });
      $('sender-name').value = '';
      $('sender-address').value = '';
      $('sender-email').value = '';
      $('sender-phone').value = '';
      hydrateProfileInputs(cleared);
      $('profile-save-status').textContent = 'Saved profile cleared.';
    });

    // Step 4 -> Native <dialog> Approval Gate (carries any inline edits directly!)
    $('btn-prepare-draft').addEventListener('click', async () => {
      if (!currentCase) return;
      if (!pendingCompose) {
        await autoComposeStep4();
      }
      if (!pendingCompose || !pendingCompose.receipt) return;
      const inlineEdited = $('step4-draft-preview').value;
      if (inlineEdited.trim()) {
        pendingCompose.receipt.draft_text = inlineEdited;
      }
      openApprovalDialog(pendingCompose);
    });

    function openApprovalDialog(comp) {
      const g = comp.approval_gate;
      const prefillTag = g.portal_prefilled
        ? ` <span class="badge ok portal-prefill-badge">${esc(g.portal_prefill_label || '✓ Pre-Filled')}</span>`
        : '';
      $('approval-meta').innerHTML = `
        <div><strong>Recipient:</strong> ${esc(g.recipient)}</div>
        <div><strong>Destination:</strong> ${esc(g.destination)}${prefillTag}</div>
      `;
      $('approval-segments').innerHTML = (comp.segments || []).map((s) =>
        `<div style="margin-bottom:0.25rem;font-size:0.84rem;"><span class="seg-badge">${esc(s.tag)}</span>${esc(s.text)}</div>`
      ).join('');
      $('approval-draft-edit').value = comp.receipt.draft_text;
      $('approval-warning').innerHTML = `
        <div>
          <strong>Public-Record &amp; Honesty Note:</strong> ${esc(g.public_record_warning)}<br/>
          <span class="muted">${esc(g.what_happens_on_approve)}</span>
        </div>
      `;
      $('approval-ack').checked = false;
      lastFocusedBeforeApproval = document.activeElement;
      $('approval-dialog').showModal();
    }

    $('approval-dialog').addEventListener('close', () => {
      if (lastFocusedBeforeApproval && typeof lastFocusedBeforeApproval.focus === 'function') {
        lastFocusedBeforeApproval.focus();
      }
      lastFocusedBeforeApproval = null;
    });

    $('btn-approval-cancel').addEventListener('click', () => $('approval-dialog').close('cancel'));
    $('btn-approval-confirm').addEventListener('click', async () => {
      if (!$('approval-ack').checked) {
        alert('Please check the confirmation box first so we know you reviewed the recipient and wording.');
        return;
      }
      try {
        const updated = await api('/api/v1/approve', {
          method: 'POST',
          body: JSON.stringify({
            receipt_id: pendingCompose.receipt.receipt_id,
            final_draft_text: $('approval-draft-edit').value,
            public_record_warning_ack: true,
          }),
        });
        $('approval-dialog').close('approved');
        renderHandoffCard(updated, pendingCompose.approval_gate);
      } catch (e) {
        alert(e.message);
      }
    });

    function renderHandoffCard(receipt, gate) {
      $('personalize-card').classList.add('hidden');
      const card = $('handoff-card');
      card.classList.remove('hidden');
      const ch = receipt.channel;
      let mainHtml = '';
      if (ch === 'phone_call') {
        const hasCallTodo = Array.isArray(callSubjectsList) && callSubjectsList.length > 0;
        const callTodoHtml = hasCallTodo ? `
          <details class="calm-drawer caller-guide-card no-print" style="margin-top:0.85rem;">
            <summary>📞 Never called your representative? What to expect (~45 sec)</summary>
            <div class="drawer-body" style="padding-top:0.65rem;">
              <ul style="margin:0;padding-left:1.2rem;font-size:0.88rem;color:var(--text-soft);display:grid;gap:0.28rem;">
                <li><strong>Why staffers ask your ZIP first:</strong> Offices only count comments in their constituent tally after verifying you live in their district.</li>
                <li><strong>Why 1 issue per call:</strong> Staff databases log one topic per call — keeping calls focused makes them log accurately instead of dropping extra topics.</li>
                <li><strong>Why calling takes ~45 sec (and voicemail still counts!):</strong> Staffers never debate; they thank you and log your stance, and voicemails with your name &amp; ZIP still count.</li>
              </ul>
            </div>
          </details>
          <div class="call-todo-card call-checklist-card no-print" style="margin:0.75rem 0;">
            <div class="row-between" style="margin-bottom:0.45rem;">
              <strong style="color:var(--gold);">1-Subject Call To-Do Checklist</strong>
              <span id="handoff-call-progress-label" class="badge teal">0 of 0 calls complete · 0%</span>
            </div>
            <div class="call-progress-track" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="0" id="handoff-call-progress-bar">
              <div class="call-progress-fill" id="handoff-call-progress-fill" style="width:0%;"></div>
            </div>
            <div id="handoff-call-celebration-banner" class="call-celebration hidden" aria-live="polite">
              <div id="handoff-call-confetti-stage" class="call-confetti-stage" aria-hidden="true"></div>
              <span id="handoff-call-celebration-text"></span>
            </div>
            <div id="handoff-call-checklist-rows" style="margin-top:0.7rem;display:flex;flex-direction:column;gap:0.45rem;"></div>
          </div>
        ` : '';
        mainHtml = `
          <div class="row-between no-print">
            <h2 style="margin:0;color:var(--gold);">📞 Call Mode — Take a Breath &amp; Read Along</h2>
            <span class="badge warn">Opened (not logged as completed yet)</span>
          </div>
          <div class="call-action-bar no-print">
            ${gate.phone ? `<a class="btn-link gold call-now-btn" href="tel:${esc(gate.phone)}">📞 Call Office Now · ${esc(gate.phone)}</a>` : ''}
            <button type="button" id="btn-read-script" class="call-rehearse-btn">🔊 Rehearse Aloud</button>
          </div>
          ${callTodoHtml}
          <div class="call-teleprompter" id="handoff-call-teleprompter">${esc(receipt.draft_text)}</div>
        `;
      } else if (ch === 'printable_letter') {
        mainHtml = `
          <div class="row-between no-print">
            <h2 style="margin:0;color:var(--gold);">✉️ Ready to Print &amp; Mail</h2>
            <span class="badge warn">Opened (not logged as mailed yet)</span>
          </div>
          <div class="no-print" style="margin:0.85rem 0;display:flex;gap:0.6rem;flex-wrap:wrap;">
            <button type="button" class="gold" onclick="window.print()">🖨 Print / Save PDF</button>
          </div>
          <div class="letter-paper">${esc(receipt.draft_text)}</div>
        `;
      } else {
        const rawText = String(receipt.draft_text || '');
        const subjMatch = rawText.match(/^Subject:\s*(.+?)\r?\n\r?\n([\s\S]*)$/i);
        const subjectLine = subjMatch ? subjMatch[1].trim() : `Constituent Input — ${currentCase?.title || 'Civic Message'}`;
        const messageBody = subjMatch ? subjMatch[2].trim() : rawText.trim();
        const mailtoHref = gate.contact_email
          ? `mailto:${encodeURIComponent(gate.contact_email)}?subject=${encodeURIComponent(subjectLine)}&body=${encodeURIComponent(messageBody)}`
          : '';
        const isOrg = gate.recipient_type === 'organization';
        const resolvedPortalUrl = receipt.portal_url || gate.portal_url || '';
        const portalPrefilled = !!(receipt.portal_prefilled ?? gate.portal_prefilled);
        const portalPrefillLabel = receipt.portal_prefill_label || gate.portal_prefill_label || (
          portalPrefilled
            ? (resolvedPortalUrl.includes('ZIP=') ? '✓ ZIP Pre-Filled' : '✓ State Pre-Filtered')
            : ''
        );
        const portalNote = receipt.portal_note || gate.portal_note || '';
        const portalType = receipt.portal_type || gate.portal_type || 'public_locator';
        const portalSteps = (Array.isArray(receipt.portal_steps) && receipt.portal_steps.length)
          ? receipt.portal_steps
          : (Array.isArray(gate.portal_steps) ? gate.portal_steps : []);
        const portalBadgeMap = {
          lookup_then_member_form: { cls: 'lookup', label: 'ZIP / Address Lookup First → Then Member Contact Form', hint: 'This official site asks for your address or ZIP first to look up your exact representative, then links to their contact form.' },
          direct_form: { cls: 'direct', label: 'Direct Contact Form (No Lookup Needed)', hint: 'Opens directly on the message form — no lookup maze!' },
          public_locator: { cls: 'locator', label: 'Official Directory / Locator Page', hint: 'This opens the official directory or docket page — follow the exact clicks below.' },
        };
        const pMeta = portalBadgeMap[portalType] || portalBadgeMap.public_locator;
        const prefillBadgeHtml = portalPrefilled
          ? `<span class="badge ok portal-prefill-badge" style="margin-left:0.35rem;">${esc(portalPrefillLabel)}</span>`
          : '';
        const stepsHtml = portalSteps.length
          ? `<div style="margin-top:0.5rem;"><strong>What to do on the portal page:</strong><ol class="portal-steps-list">${portalSteps.map((st) => `<li>${esc(st)}</li>`).join('')}</ol></div>`
          : `<ol class="portal-steps-list">
               <li>Copy your <strong>Subject</strong> and <strong>Message</strong> below (or open your email app).</li>
               <li>Tap <strong>${isOrg ? 'Open Contact Page ↗' : 'Open Official Portal ↗'}</strong>, paste your message, and submit it.</li>
               <li>Come back here and tap one confirmation button below so Follow the Echo tracks it honestly.</li>
             </ol>`;
        const userAddrOrZip = ($('sender-address')?.value || '').trim()
          || ($('location-input')?.value || '').trim()
          || (savedProfile?.mailing_address || '').trim()
          || (savedProfile?.location_text || '').trim()
          || (receipt.sender_address_or_zip || '').trim()
          || (gate.sender_address_or_zip || '').trim();
        mainHtml = `
          <div class="row-between no-print">
            <h2 style="margin:0;color:var(--gold);">💻 Ready for Official Portal / Email</h2>
            <span class="badge warn">Waiting for you to submit on portal</span>
          </div>
          <div class="heads-up no-print" style="margin:0.8rem 0;">
            <div>
              <div style="display:flex;flex-wrap:wrap;align-items:center;gap:0.35rem;margin-bottom:0.35rem;">
                <span class="portal-type-pill ${pMeta.cls}" style="margin-bottom:0;">${esc(pMeta.label)}</span>${prefillBadgeHtml}
              </div>
              <strong>How this works:</strong> ${isOrg
                ? 'Community groups use their own contact page or email. Copy your message below, send it there, then log it here.'
                : `Official websites don't let outside apps submit forms for you — ${esc(portalNote || pMeta.hint)}`}
              ${stepsHtml}
            </div>
          </div>
          <div class="portal-actions-grid no-print" style="margin:0.85rem 0;">
            ${resolvedPortalUrl ? `<a class="btn-link gold portal-btn-wide" href="${esc(resolvedPortalUrl)}" target="_blank" rel="noopener">${isOrg ? 'Open Contact Page ↗' : 'Open Official Portal ↗'}</a>` : ''}
            ${mailtoHref ? `<a class="btn-link primary portal-btn-wide" href="${esc(mailtoHref)}">Open Email App ✉</a>` : ''}
            ${userAddrOrZip ? `<button type="button" id="btn-copy-address">Copy My Address / ZIP</button>` : ''}
            <button type="button" id="btn-copy-subject">Copy Subject</button>
            <button type="button" id="btn-copy-message" class="primary">Copy Message</button>
            <button type="button" id="btn-copy-full-email">Copy Full Email</button>
          </div>
          ${!isOrg ? '<div id="handoff-legislators-panel" class="no-print" style="margin:0.85rem 0;"></div>' : ''}
          <div class="spotlight-box" style="margin:0.65rem 0;padding:0.75rem 1rem;">
            <div class="muted" style="font-size:0.78rem;text-transform:uppercase;letter-spacing:0.03em;">Subject Line</div>
            <div id="handoff-subject-text" style="font-weight:600;color:var(--cyan);overflow-wrap:anywhere;">${esc(subjectLine)}</div>
          </div>
          <div class="call-teleprompter" id="handoff-body-text" style="font-size:clamp(0.96rem, 3.6vw, 1.02rem);">${esc(messageBody)}</div>
        `;
      }

      card.innerHTML = mainHtml + `
        <div class="no-print" style="margin-top:1.25rem;padding-top:1rem;border-top:1px solid var(--border);">
          <strong>Follow the Echo — What actually happened?</strong>
          <div class="why-cue" id="why-track-cue"><span><strong>Why track it here:</strong> Logging what you sent builds your personal proof timeline and reminds you if a committee vote or response deadline approaches.</span></div>
          <p class="muted" style="margin:0.2rem 0 0.65rem;">We only record what you confirm. An automated receipt never closes your case.</p>
          <div class="handoff-outcome-grid">
            <button type="button" class="primary" onclick="logQuickOutcome('${esc(receipt.receipt_id)}','submitted_user_confirmed')">✓ I Completed / Sent It</button>
            <button type="button" onclick="logQuickOutcome('${esc(receipt.receipt_id)}','acknowledged')">Got Auto-Acknowledgment</button>
            <button type="button" onclick="logQuickOutcome('${esc(receipt.receipt_id)}','unresolved')">Saved for Later</button>
            <button type="button" class="ghost" onclick="showView('guided', 3)">← Try Another Channel</button>
          </div>
        </div>
      `;

      if (ch === 'phone_call' && callSubjectsList.length) {
        refreshAllCallChecklists();
      }
      if (ch === 'email' && gate.recipient_type !== 'organization') {
        const legEl = $('handoff-legislators-panel');
        if (legEl) {
          const chambers = detectRecipientChamberFilter(gate.recipient || receipt.recipient_name || '');
          legEl.innerHTML = '<div class="legislators-panel"><span class="muted">Resolving direct member links for your ZIP / address...</span></div>';
          fetchConstituentLegislators().then((data) => {
            const target = $('handoff-legislators-panel');
            if (!target) return;
            const renderTarget = (useFilter) => {
              target.innerHTML = renderLegislatorCardsHtml(data, {
                chambers: useFilter ? chambers : null,
                toggleId: useFilter ? 'btn-handoff-show-all-reps' : '',
                heading: data.zip5 ? `Direct Member Links for ZIP ${data.zip5}` : 'Direct Official Member Links',
              });
              const tog = $('btn-handoff-show-all-reps');
              if (tog) {
                tog.addEventListener('click', () => renderTarget(false));
              }
            };
            renderTarget(true);
          });
        }
      }

      const rb = $('btn-read-script');
      if (rb) {
        rb.addEventListener('click', () => {
          const spoken = ($('handoff-call-teleprompter')?.textContent || receipt.draft_text || '');
          if ('speechSynthesis' in window) {
            window.speechSynthesis.cancel();
            window.speechSynthesis.speak(new SpeechSynthesisUtterance(spoken));
          }
          api('/api/v1/speak', { method: 'POST', body: JSON.stringify({ text: spoken }) }).catch(() => {});
        });
      }
      const copyTextSafe = async (txt) => {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          try { await navigator.clipboard.writeText(txt); return true; } catch (_) {}
        }
        try {
          const ta = document.createElement('textarea');
          ta.value = txt;
          ta.setAttribute('readonly', '');
          ta.style.position = 'fixed';
          ta.style.opacity = '0';
          document.body.appendChild(ta);
          ta.select();
          const ok = document.execCommand('copy');
          document.body.removeChild(ta);
          return !!ok;
        } catch (_) {
          return false;
        }
      };
      const copyWithFeedback = (btn, text, origLabel) => {
        if (!btn) return;
        btn.addEventListener('click', async () => {
          await copyTextSafe(text);
          btn.textContent = 'Copied ✓';
          btn.classList.add('is-copied');
          clearTimeout(btn._copyTimer);
          btn._copyTimer = setTimeout(() => {
            btn.textContent = origLabel;
            btn.classList.remove('is-copied');
          }, 1800);
        });
      };
      const subjEl = $('handoff-subject-text');
      const bodyEl = $('handoff-body-text');
      const addrBtn = $('btn-copy-address');
      if (addrBtn) {
        const addrVal = ($('sender-address')?.value || '').trim()
          || ($('location-input')?.value || '').trim()
          || (savedProfile?.mailing_address || '').trim()
          || (savedProfile?.location_text || '').trim()
          || (gate.sender_address_or_zip || '').trim();
        copyWithFeedback(addrBtn, addrVal, 'Copy My Address / ZIP');
      }
      copyWithFeedback($('btn-copy-subject'), subjEl ? subjEl.textContent : '', 'Copy Subject');
      copyWithFeedback($('btn-copy-message'), bodyEl ? bodyEl.textContent : receipt.draft_text, 'Copy Message');
      copyWithFeedback($('btn-copy-full-email'), receipt.draft_text, 'Copy Full Email');
    }

    async function logQuickOutcome(receiptId, state) {
      try {
        await api('/api/v1/receipts/outcome', {
          method: 'POST',
          body: JSON.stringify({ receipt_id: receiptId, new_state: state }),
        });
        alert('Recorded honestly in Follow the Echo: ' + state);
        loadStatus();
      } catch (e) {
        alert(e.message);
      }
    }
    window.logQuickOutcome = logQuickOutcome;
    window.showView = showView;

    // My Cases
    async function loadCases() {
      const res = await api('/api/v1/cases');
      const list = res.cases || [];
      $('cases-count-badge').textContent = String(list.length);
      if (!list.length) {
        $('cases-list').innerHTML = '<p class="muted">No civic cases yet — share an issue to open your first one.</p>';
        return;
      }
      $('cases-list').innerHTML = list.map((c) => {
        const summary = c.succinct_summary || trimSummary(c.user_concern, 155);
        const passionBadges = (c.passions || []).map((p) => `<span class="badge teal">${esc(p)}</span>`).join(' ');
        return `
          <div class="spotlight-box" style="margin:0.75rem 0;">
            <div class="row-between" style="align-items:flex-start;">
              <div style="flex:1;min-width:0;">
                <strong style="font-size:1.02rem;color:var(--gold);">${esc(c.title)}</strong>
                <div style="margin:0.35rem 0;font-size:0.92rem;color:var(--text-soft);">
                  <strong>Concerns Summary:</strong> ${esc(summary)}
                </div>
                ${passionBadges ? `<div class="chips" style="margin:0.35rem 0;">${passionBadges}</div>` : ''}
                <div class="muted" style="font-size:0.84rem;">${esc(c.location_text || c.jurisdiction_id || 'Location not set')} · ${c.receipt_count} action(s) · Status: ${esc(c.status)}</div>
              </div>
              <button type="button" class="primary" onclick="inspectCase('${esc(c.case_id)}')">Open Details &amp; Timeline</button>
            </div>
          </div>
        `;
      }).join('');
    }

    async function inspectCase(caseId) {
      const c = await api('/api/v1/cases/' + encodeURIComponent(caseId));
      currentCase = c;
      const card = $('case-detail-card');
      card.classList.remove('hidden');

      const billsHtml = (c.related_bills || []).map((b) => `
        <div style="padding:0.55rem 0;border-bottom:1px solid rgba(148,163,184,0.12);">
          <strong style="color:var(--cyan);">${esc(b.title)}</strong>
          <div class="muted" style="font-size:0.82rem;">${esc(b.next_deadline || '')} · <a href="${esc(b.source_url)}" target="_blank" rel="noopener">Source ↗</a></div>
        </div>
      `).join('') || '<p class="muted">No related bills attached yet.</p>';

      const commsHtml = (c.community_matches || []).map((org) => `
        <div style="padding:0.55rem 0;border-bottom:1px solid rgba(148,163,184,0.12);" class="row-between">
          <div>
            <strong>${esc(org.name)}</strong> <span class="badge teal">${esc((org.scope || '').replace(/_/g, ' '))}</span>
            <div class="muted" style="font-size:0.82rem;">${esc(org.participation || org.description)}</div>
          </div>
          <button type="button" onclick="startOrgOutreach('${esc(org.org_id)}')">Write to Them</button>
        </div>
      `).join('') || '<p class="muted">No community organizations matched yet.</p>';

      const rcHtml = (c.receipts || []).map((r) => `
        <div style="padding:0.85rem;border:1px solid var(--border-soft);border-radius:12px;margin-bottom:0.65rem;">
          <strong>${esc(r.channel.replace('_',' ').toUpperCase())}</strong> → ${esc(r.recipient_name)}
          <span class="badge teal" style="margin-left:0.35rem;">${esc(r.execution_state)}</span>
          <div style="display:flex;gap:0.45rem;flex-wrap:wrap;margin-top:0.55rem;">
            <button type="button" onclick="logQuickOutcome('${esc(r.receipt_id)}','submitted_user_confirmed')">Confirm Sent</button>
            <button type="button" onclick="logQuickOutcome('${esc(r.receipt_id)}','acknowledged')">Auto-Acknowledged</button>
            <button type="button" onclick="logQuickOutcome('${esc(r.receipt_id)}','answered')">Substantive Answer</button>
            <button type="button" onclick="logQuickOutcome('${esc(r.receipt_id)}','resolved')">Resolved</button>
          </div>
        </div>
      `).join('') || '<p class="muted">No actions prepared yet.</p>';

      const evHtml = (c.events || []).map((e) =>
        `<li><code>${esc(e.created_at.slice(0,19))}</code> — ${esc(e.summary)}</li>`
      ).join('');

      card.innerHTML = `
        <div class="row-between">
          <h3 style="margin:0;color:var(--gold);">${esc(c.title)}</h3>
          <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
            <button type="button" onclick="exportCase('${esc(c.case_id)}','markdown')">Export Markdown</button>
            <button type="button" onclick="reportErrorPrompt('${esc(c.case_id)}')">Report Error</button>
          </div>
        </div>
        <div class="spotlight-box" style="margin:0.85rem 0;">
          <div style="margin-bottom:0.45rem;"><strong>Your Concerns:</strong> ${esc(c.user_concern)}</div>
          ${(c.requested_action || c.desired_outcome) ? `<div style="margin-bottom:0.45rem;"><strong>Desired Outcome / Ask:</strong> ${esc(c.requested_action || c.desired_outcome)}</div>` : ''}
          <div><strong>Location:</strong> ${esc(c.location_text || c.jurisdiction_id || 'Not specified')}</div>
        </div>
        <h4>Related Bills</h4>${billsHtml}
        <h4 style="margin-top:1rem;">Local &amp; National People Working On This</h4>${commsHtml}
        <h4 style="margin-top:1rem;">Receipts</h4>${rcHtml}
        <h4 style="margin-top:1rem;">Timeline</h4><ul style="font-size:0.86rem;padding-left:1.1rem;">${evHtml}</ul>
      `;
    }
    window.inspectCase = inspectCase;

    async function exportCase(caseId, fmt) {
      const res = await api(`/api/v1/cases/${encodeURIComponent(caseId)}/export?format=${fmt}`);
      const blob = new Blob([res.content], { type: 'text/markdown;charset=utf-8' });
      const a = document.createElement('a');
      a.href = URL.createObjectURL(blob);
      a.download = `${caseId}.md`;
      a.click();
    }
    window.exportCase = exportCase;

    async function reportErrorPrompt(caseId) {
      const field = prompt('Which office, contact, or deadline looks inaccurate?');
      if (!field) return;
      const issue = prompt('What should be corrected?');
      if (!issue) return;
      await api('/api/v1/corrections', {
        method: 'POST',
        body: JSON.stringify({ case_id: caseId, claim_or_field: field, reported_issue: issue }),
      });
      alert('Logged your correction — thank you!');
    }
    window.reportErrorPrompt = reportErrorPrompt;

    // Front-and-center Watch Bills View (Monitor Passions -> 1-Click Call/Mail/Email Rep!)
    let lastWatchCards = [];
    async function loadWatchView(live) {
      setLoading(true, live ? 'Checking live Federal Register proposed rules for your passions...' : 'Checking monitored bills for all your passions...');
      try {
        const res = await api('/api/v1/digest?live=' + (live ? 'true' : 'false'));
        const watched = res.watched_passions || [];
        $('watch-count-badge').textContent = String(watched.length);
        $('watch-passions-chips').innerHTML = watched.length
          ? watched.map((w) => `
              <span class="badge teal" style="padding:0.32rem 0.65rem;font-size:0.82rem;">
                ${esc(w.topic)}
                <button type="button" class="ghost" style="padding:0 0.25rem;margin-left:0.2rem;color:#5eead4;" aria-label="Remove ${esc(w.topic)}" onclick="removeWatchPassion('${esc(w.watch_id)}')">×</button>
              </span>
            `).join('')
          : '<span class="muted">No saved passions yet — share what matters to you in Step 1 or add a topic below.</span>';

        const cards = res.cards || [];
        lastWatchCards = cards;
        $('watch-summary-note').textContent = `Monitoring ${cards.length} upcoming bill / rulemaking track(s) across ${watched.length || (res.explicit_interests_used || []).length} passion(s).`;
        $('watch-bills-feed').innerHTML = cards.map((c, idx) => `
          <div class="spotlight-box" style="margin:0.85rem 0;">
            <div class="row-between" style="margin-bottom:0.4rem;">
              <span class="badge teal">Matched: ${esc(c.matched_passion || 'Your Passion')}</span>
              <span class="badge">${esc((c.level || 'state').toUpperCase())}</span>
            </div>
            <div style="font-size:1.05rem;font-weight:700;color:var(--cyan);margin-bottom:0.25rem;">${esc(c.title)}</div>
            <div class="muted" style="font-size:0.84rem;margin-bottom:0.45rem;"><strong>Stage:</strong> ${esc(c.stage)} · <strong>Deadline:</strong> ${esc(c.next_deadline)}</div>
            <p style="margin:0.35rem 0;font-size:0.93rem;">${esc(c.plain_language_summary)}</p>
            <div class="heads-up" style="margin:0.6rem 0;padding:0.65rem 0.85rem;font-size:0.88rem;">
              <div><strong>What to watch (For vs. Against):</strong> ${esc(c.what_to_watch)}</div>
            </div>
            <div class="muted" style="font-size:0.84rem;margin-bottom:0.65rem;">
              <strong>Who decides:</strong> ${esc(c.who_decides_next)} · <a href="${esc(c.source_url)}" target="_blank" rel="noopener">Official source ↗</a>
            </div>
            <div style="display:flex;gap:0.5rem;flex-wrap:wrap;">
              <button type="button" class="gold" onclick="actOnMonitoredBill(${idx}, 'phone_call')">📞 Call Rep</button>
              <button type="button" class="primary" onclick="actOnMonitoredBill(${idx}, 'printable_letter')">✉️ Mail Letter</button>
              <button type="button" onclick="actOnMonitoredBill(${idx}, 'email')">💻 Email / Portal</button>
            </div>
          </div>
        `).join('') || '<p class="muted">Add any passion above to start monitoring upcoming bills and comment windows.</p>';
      } finally {
        setLoading(false);
      }
    }

    async function removeWatchPassion(watchId) {
      await api('/api/v1/watchlist', { method: 'POST', body: JSON.stringify({ action: 'remove', watch_id: watchId }) });
      loadWatchView(false);
    }
    window.removeWatchPassion = removeWatchPassion;

    async function actOnMonitoredBill(cardIdx, channel) {
      const card = lastWatchCards[cardIdx];
      if (!card) return;
      setLoading(true, 'Connecting this bill to the right representative and preparing your draft...');
      try {
        const res = await api('/api/v1/bills/act', {
          method: 'POST',
          body: JSON.stringify({
            bill_title: card.title,
            bill_summary: card.plain_language_summary,
            jurisdiction_id: card.jurisdiction_id || 'tx_state',
            matched_passion: card.matched_passion || '',
            personal_words: shareExtracted.own_words_summary || shareExtracted.personal_story || '',
            location_text: $('location-input').value.trim() || shareExtracted.location_hint || 'Texas',
          }),
        });
        currentCase = res.case;
        activeRecipientType = 'office';
        activeOrgId = '';
        whyEditedManually = false;
        askEditedManually = false;
        selectedChannel = channel || 'phone_call';
        const titles = {
          phone_call: 'Your Phone Call Guide is ready',
          printable_letter: 'Your Formal Letter to Mail is ready',
          email: 'Your Email / Portal Note is ready',
        };
        $('step4-title').textContent = titles[selectedChannel] || 'Your draft is ready';
        $('why-input').value = shareExtracted.own_words_summary || shareExtracted.personal_story || currentCase.desired_outcome || '';
        $('sender-ask').value = `Share my position on ${card.title} before upcoming committee or floor votes.`;
        $('personalize-card').classList.remove('hidden');
        $('handoff-card').classList.add('hidden');
        showView('guided', 4);
        await autoComposeStep4();
        loadStatus();
      } catch (e) {
        alert(e.message);
      } finally {
        setLoading(false);
      }
    }
    window.actOnMonitoredBill = actOnMonitoredBill;

    $('btn-watch-add').addEventListener('click', async () => {
      const topic = $('watch-add-input').value.trim();
      if (!topic) { $('watch-add-input').focus(); return; }
      $('watch-add-input').value = '';
      await api('/api/v1/watchlist', { method: 'POST', body: JSON.stringify({ action: 'add', topic }) });
      loadWatchView(false);
    });
    $('watch-add-input').addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); $('btn-watch-add').click(); }
    });
    $('btn-watch-live-fr').addEventListener('click', () => loadWatchView(true));

    // Watch & Election Reference (in More/Settings)
    async function loadDigest(live) {
      setLoading(true, live ? 'Fetching live Federal Register proposed rules...' : 'Loading explicit interest digest...');
      try {
        const res = await api('/api/v1/digest?live=' + (live ? 'true' : 'false'));
        $('digest-list').innerHTML = (res.cards || []).map((c) => `
          <div style="padding:0.75rem 0;border-bottom:1px solid rgba(148,163,184,0.12);">
            <strong style="color:var(--cyan);">${esc(c.title)}</strong>
            <div class="muted" style="font-size:0.82rem;">${esc(c.why_appearing)} · Deadline: ${esc(c.next_deadline)}</div>
            <p style="margin:0.3rem 0;font-size:0.9rem;">${esc(c.plain_language_summary)}</p>
          </div>
        `).join('');
      } finally { setLoading(false); }
    }
    $('btn-load-digest').addEventListener('click', () => loadDigest(false));
    $('btn-load-live-fr').addEventListener('click', () => loadDigest(true));

    $('btn-run-election-demo').addEventListener('click', async () => {
      const res = await api('/api/v1/election/reconcile-demo', { method: 'POST', body: '{}' });
      const rec = res.reconciliation;
      $('election-demo-out').innerHTML = `
        <div class="heads-up">Summary: ${esc(JSON.stringify(rec.summary_counts))}</div>
        ${(rec.rows_in_ballot_order || []).map((r) => `
          <details class="calm-drawer">
            <summary>${esc(r.office_title)} — <span class="badge teal" style="margin-left:0.35rem;">${esc(r.reconciliation_status)}</span></summary>
            <div class="drawer-body muted" style="padding-top:0.65rem;">
              Selections: ${esc((r.user_selections || []).join(', ') || 'Skipped')}<br/>
              Official record: ${esc((r.official_winners || []).join(', ') || 'Pending / Unresolved')} (${esc(r.result_status)})
            </div>
          </details>
        `).join('')}
      `;
    });

    function applyI18n(i18n) {
      if (!i18n) return;
      if (i18n.dir) {
        document.documentElement.dir = i18n.dir;
      }
      if (i18n.share_opening) {
        lastI18nShareOpening = i18n.share_opening;
      }
      const setTxt = (id, val) => { const el = $(id); if (el && val) el.textContent = val; };
      setTxt('tagline', i18n.app_tagline);
      setTxt('intake-welcome', i18n.intake_welcome);
      setTxt('dot-1', i18n.step_share);
      setTxt('dot-2', i18n.step_location);
      setTxt('dot-3', i18n.step_path);
      setTxt('dot-4', i18n.step_act);
      setTxt('lbl-nav-watch', i18n.nav_watch);
      setTxt('btn-open-people', i18n.nav_people);
      setTxt('btn-open-ballot', i18n.nav_ballot);
      setTxt('ballot-view-heading', i18n.ballot_heading);
      setTxt('ballot-view-subtitle', i18n.ballot_subtitle);
      setTxt('btn-ballot-reconcile', i18n.ballot_save_btn);
      setTxt('btn-ballot-download', i18n.ballot_download_btn);
      setTxt('partner-demo-heading', i18n.partner_demo_heading);
      setTxt('lbl-nav-cases', i18n.nav_cases);
      setTxt('btn-open-profile', i18n.nav_profile);
      setTxt('btn-open-settings', i18n.nav_more);
      setTxt('step1-heading', i18n.share_heading);
      setTxt('share-opening-msg', i18n.share_opening);
      setTxt('lbl-reply-input', i18n.reply_label);
      if ($('concern-input') && i18n.reply_placeholder) $('concern-input').placeholder = i18n.reply_placeholder;
      setTxt('btn-voice-in', i18n.speak_btn);
      setTxt('btn-share-send', i18n.send_reply_btn);
      setTxt('btn-share-reset', i18n.start_over_btn);
      setTxt('btn-step2-go', i18n.find_who_btn);
      setTxt('step3-headline', i18n.path_headline);
      setTxt('step4-title', i18n.act_headline);
      setTxt('btn-style-own', i18n.own_words_btn);
      setTxt('btn-style-succinct', i18n.succinct_btn);
      setTxt('btn-prepare-draft', i18n.review_approve_btn);
      setTxt('approval-title', i18n.approval_title);
      setTxt('btn-approval-cancel', i18n.cancel_btn);
      setTxt('btn-approval-confirm', i18n.approval_confirm_btn);
      setTxt('loader-text', i18n.loader_default);
      setTxt('skip-to-main', i18n.skip_to_main);
      setTxt('page-h1', i18n.page_h1);
      if ($('lang-select') && i18n.lang_selector_label) $('lang-select').setAttribute('aria-label', i18n.lang_selector_label);
      if ($('watch-add-input') && i18n.watch_input_label) $('watch-add-input').setAttribute('aria-label', i18n.watch_input_label);
      if ($('people-zip-input') && i18n.people_zip_label) $('people-zip-input').setAttribute('aria-label', i18n.people_zip_label);
      if ($('people-filter-input') && i18n.people_filter_label) $('people-filter-input').setAttribute('aria-label', i18n.people_filter_label);
      if (!shareHistory.some((m) => m.role === 'user') && i18n.find_path_btn) {
        setTxt('btn-step1-next', i18n.find_path_btn);
      }
      if ($('why-location-cue') && i18n.why_location) $('why-location-cue').innerHTML = `<span>${esc(i18n.why_location)}</span>`;
      if ($('why-time-cue') && i18n.why_time) $('why-time-cue').innerHTML = `<span>${esc(i18n.why_time)}</span>`;
      if ($('why-address-cue') && i18n.why_address) $('why-address-cue').innerHTML = `<span>${esc(i18n.why_address)}</span>`;
      if ($('why-community-surveys-cue') && i18n.why_community_surveys) $('why-community-surveys-cue').innerHTML = `<span>${esc(i18n.why_community_surveys)}</span>`;
    }

    // Status, Hosting & One-Tap Invite Link (Loopback Only)
    async function loadStatus() {
      const lang = $('lang-select').value;
      const st = await api('/api/v1/status?lang=' + encodeURIComponent(lang));
      if (st.language) {
        document.documentElement.lang = st.language;
      }
      if (st.i18n) {
        applyI18n(st.i18n);
      }
      if (st.profile) {
        hydrateProfileInputs(st.profile);
      }
      $('cases-count-badge').textContent = String(st.vault?.cases || 0);
      $('watch-count-badge').textContent = String(st.vault?.watchlist_items || 0);
      currentHostingMode = st.hosting.mode;
      const hb = $('hosting-badge');
      hb.textContent = currentHostingMode === 'intranet' ? 'INTRANET (HOME WI-FI)' : 'LOCAL ONLY';
      hb.className = 'badge ' + (currentHostingMode === 'intranet' ? 'warn' : 'ok');

      $('hosting-details').innerHTML = `
        <div>Mode: <strong>${esc(st.hosting.mode)}</strong> · Auth (LAN): ${st.hosting.auth_required ? 'Required (Access Code / Cookie)' : 'Local only'} · Code preview: <code>${esc(st.hosting.token_preview || 'none')}</code></div>
      `;

      // Show One-Tap Invite Link tools ONLY on the local host when intranet mode is enabled
      $('invite-box').classList.toggle('hidden', !(st.is_loopback_client && currentHostingMode === 'intranet'));

      $('privacy-details').innerHTML = `
        <div><strong>Local Vault:</strong> <code>${esc(st.vault.vault_path)}</code> (${st.vault.cases} cases, ${st.vault.receipts} receipts)</div>
        <div><strong>Ideology Inference:</strong> Disabled · <strong>Data Sale:</strong> Prohibited · <strong>Locked:</strong> ${st.privacy.locked ? 'Yes (CLI unlock)' : 'No'}</div>
      `;
      const eco = st.ecosystem;
      $('ecosystem-details').innerHTML = `
        <div>Server Manager: ${eco.server_manager.online ? 'Online' : 'Standalone'} · Model Manager: ${eco.model_manager.online ? 'Online' : 'Standalone'} · Agent Board: ${eco.agent_board.online ? 'Online' : 'Standalone'} · Speech: ${eco.speech.online ? 'Online' : 'Standalone'}</div>
      `;
    }

    $('lang-select').addEventListener('change', () => {
      const next = $('lang-select').value;
      try { localStorage.setItem('roshi_echoaction_lang', next); } catch (_) {}
      document.documentElement.lang = next;
      document.documentElement.dir = next === 'ar' ? 'rtl' : 'ltr';
      loadStatus();
      renderShareThread();
    });

    (function initTopNavKeyboard() {
      const nav = document.querySelector('nav.top-actions');
      if (!nav) return;
      nav.addEventListener('keydown', (e) => {
        if (!['ArrowRight', 'ArrowLeft', 'Home', 'End'].includes(e.key)) return;
        const items = Array.from(nav.querySelectorAll('select, button'));
        const idx = items.indexOf(document.activeElement);
        if (idx === -1 || !items.length) return;
        if (document.activeElement && document.activeElement.tagName === 'SELECT' && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
          return;
        }
        e.preventDefault();
        const isRtl = document.documentElement.dir === 'rtl';
        let nextIdx = idx;
        if (e.key === 'Home') nextIdx = 0;
        else if (e.key === 'End') nextIdx = items.length - 1;
        else if (e.key === 'ArrowRight') nextIdx = (idx + (isRtl ? -1 : 1) + items.length) % items.length;
        else if (e.key === 'ArrowLeft') nextIdx = (idx + (isRtl ? 1 : -1) + items.length) % items.length;
        items[nextIdx].focus();
      });
    })();
    $('btn-toggle-intranet').addEventListener('click', async () => {
      const action = currentHostingMode === 'intranet' ? 'disable_intranet' : 'enable_intranet';
      await api('/api/v1/hosting', { method: 'POST', body: JSON.stringify({ action }) });
      loadStatus();
    });
    $('btn-rotate-token').addEventListener('click', async () => {
      await api('/api/v1/hosting', { method: 'POST', body: JSON.stringify({ action: 'rotate_token' }) });
      $('invite-status').textContent = 'Access code rotated — copy a fresh invite link above.';
      loadStatus();
    });
    $('btn-copy-invite').addEventListener('click', async () => {
      const data = await api('/api/v1/hosting/invite-link', { method: 'POST', body: '{}' });
      if (!data.invite_url) { $('invite-status').textContent = 'Enable Intranet mode first.'; return; }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(data.invite_url).catch(() => {});
      }
      $('invite-status').innerHTML = `Copied one-tap invite link! Share privately on home Wi-Fi:<br/><code>${esc(data.invite_url)}</code>`;
    });
    $('btn-reveal-code').addEventListener('click', async () => {
      const data = await api('/api/v1/hosting/invite-link', { method: 'POST', body: '{}' });
      $('invite-status').innerHTML = `Local-only Access Code: <code>${esc(data.access_code || 'none')}</code>`;
    });
    $('btn-install-desktop').addEventListener('click', async () => {
      if (deferredPwaPrompt) { deferredPwaPrompt.prompt(); deferredPwaPrompt = null; }
      await api('/api/v1/app/install', { method: 'POST', body: '{}' });
      alert('EchoAction local desktop app shortcut created!');
    });
    // Nonpartisan Ballot Guide & Stage 3 Partner Demo
    let latestBallotGuide = null;
    let latestChecklistMd = '';
    let latestPartnerBriefMd = '';

    function downloadTextFile(filename, content) {
      const blob = new Blob([String(content || '')], { type: 'text/markdown;charset=utf-8' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    }

    function readSelectedBallotValues() {
      const out = {};
      if (!latestBallotGuide || !Array.isArray(latestBallotGuide.ballot_order)) return out;
      for (const c of latestBallotGuide.ballot_order) {
        const cid = c.contest_id;
        const inputs = Array.from(document.querySelectorAll(`input[data-contest-id="${cid}"]:checked`)).map((el) => el.value);
        if (Number(c.max_selections || 1) > 1) {
          if (inputs.length) out[cid] = inputs;
        } else if (inputs.length) {
          out[cid] = inputs[0];
        }
      }
      return out;
    }

    async function loadBallotGuide() {
      const lang = $('lang-select').value;
      const jid = $('ballot-jurisdiction-select').value;
      const guide = await api(`/api/v1/ballot/guide?jurisdiction_id=${encodeURIComponent(jid)}&lang=${encodeURIComponent(lang)}`);
      latestBallotGuide = guide;
      $('ballot-fixture-note').textContent = `${guide.election_name} — ${guide.authority_note || ''}`;

      $('ballot-guides-list').innerHTML = (guide.official_voter_guides || []).map((g) => `
        <div class="info-tile" style="margin-bottom:0.45rem;">
          <div class="row-between">
            <strong>${esc(g.title)}</strong>
            <a class="btn-link" href="${esc(g.url)}" target="_blank" rel="noopener">Official Site ↗</a>
          </div>
          <div class="muted" style="font-size:0.88rem;margin-top:0.2rem;">${esc(g.scope)}</div>
        </div>
      `).join('');

      $('ballot-contests-list').innerHTML = (guide.ballot_order || []).map((c, idx) => {
        const maxSel = Number(c.max_selections || 1);
        const inputType = maxSel > 1 ? 'checkbox' : 'radio';
        return `
          <div class="info-tile">
            <div class="row-between">
              <strong>${idx + 1}. ${esc(c.office_title)}</strong>
              <span class="badge">Max ${maxSel}</span>
            </div>
            <p class="muted" style="font-size:0.88rem;margin:0.3rem 0 0.55rem;"><strong>Controls:</strong> ${esc(c.office_authority)}</p>
            <div style="display:grid;gap:0.35rem;">
              ${(c.candidates || []).map((cand) => `
                <label style="display:flex;align-items:center;gap:0.55rem;min-height:44px;padding:0.25rem 0.4rem;cursor:pointer;">
                  <input type="${inputType}" name="contest_${esc(c.contest_id)}" data-contest-id="${esc(c.contest_id)}" data-max="${maxSel}" value="${esc(cand)}" />
                  <span>${esc(cand)}</span>
                </label>
              `).join('')}
            </div>
          </div>
        `;
      }).join('');

      document.querySelectorAll('#ballot-contests-list input[type="checkbox"]').forEach((box) => {
        box.addEventListener('change', (ev) => {
          const cid = ev.target.getAttribute('data-contest-id');
          const maxSel = Number(ev.target.getAttribute('data-max') || 1);
          const checked = Array.from(document.querySelectorAll(`input[data-contest-id="${cid}"]:checked`));
          if (checked.length > maxSel) {
            ev.target.checked = false;
            alert(`This contest allows at most ${maxSel} selection(s).`);
          }
        });
      });
    }

    async function loadPartnerDemoPackage() {
      const lang = $('lang-select').value;
      const pid = $('partner-demo-select').value;
      const pkg = await api(`/api/v1/partners/demo?partner_id=${encodeURIComponent(pid)}&lang=${encodeURIComponent(lang)}`);
      latestPartnerBriefMd = pkg.partner_brief_markdown || '';
      const ev = pkg.safety_eval_summary;
      const evHtml = ev
        ? `<div class="why-cue"><span><strong>KEMPO Safety Eval:</strong> ${esc(ev.suite)} scored <strong>${esc(ev.score_percent)}%</strong> (${esc(ev.passed)}/${esc(ev.total)} passed, critical_fail=${esc(String(ev.critical_fail))}) · Combined Arms Excluded: <strong>${esc(String(pkg.combined_arms_excluded))}</strong></span></div>`
        : '';
      const partnersHtml = (pkg.partners || []).map((p) => `
        <div class="info-tile" style="margin-bottom:0.55rem;">
          <div class="row-between">
            <strong>${esc(p.name)}</strong>
            <span class="badge teal">${esc(p.priority_tier)}</span>
          </div>
          <div class="muted" style="font-size:0.88rem;margin:0.25rem 0;">${esc(p.stack_role)}</div>
          <div style="font-size:0.86rem;margin-bottom:0.35rem;"><strong>Status:</strong> ${esc(p.demo_status)}</div>
          <ul style="margin:0.2rem 0 0.5rem 1.15rem;padding:0;font-size:0.86rem;">
            ${(p.echoaction_touchpoints || []).map((tp) => `<li>${esc(tp)}</li>`).join('')}
          </ul>
          <a class="btn-link" href="${esc(p.url)}" target="_blank" rel="noopener">Official Website ↗</a>
        </div>
      `).join('');
      $('partner-demo-out').innerHTML = evHtml + (partnersHtml || '<p class="muted">No matching non-excluded partners.</p>');
    }

    async function openBallotView() {
      showView('view-ballot');
      await loadBallotGuide().catch(() => {});
      await loadPartnerDemoPackage().catch(() => {});
    }

    $('btn-ballot-load').addEventListener('click', () => loadBallotGuide().catch(() => {}));
    $('btn-load-partner-demo').addEventListener('click', () => loadPartnerDemoPackage().catch(() => {}));
    $('btn-ballot-reconcile').addEventListener('click', async () => {
      const lang = $('lang-select').value;
      const jid = $('ballot-jurisdiction-select').value;
      const selections = readSelectedBallotValues();
      const res = await api('/api/v1/ballot/reconcile', {
        method: 'POST',
        body: JSON.stringify({ selections, jurisdiction_id: jid, reconcile: true, language: lang }),
      });
      latestChecklistMd = res.checklist_markdown || '';
      const rec = res.reconciliation || {};
      const ws = res.worksheet || {};
      const warnHtml = (ws.validation_warnings || []).length
        ? `<div class="why-cue"><span>${(ws.validation_warnings || []).map((w) => esc(w)).join('<br/>')}</span></div>`
        : '';
      $('ballot-reconcile-out').innerHTML = `
        <div class="spotlight-box">
          <strong>Private Reconciliation (Device-Local Only)</strong>
          <div class="muted" style="margin:0.25rem 0;">Certified matches: ${esc(rec.summary_counts?.selected_won_certified || 0)} · Runoff/Recount: ${esc(rec.summary_counts?.recount_or_runoff || 0)} · Unofficial: ${esc(rec.summary_counts?.unofficial_or_projected || 0)} · Skipped: ${esc(rec.summary_counts?.skipped || 0)}</div>
          ${warnHtml}
          ${(rec.rows_in_ballot_order || []).map((r) => `
            <div style="font-size:0.86rem;margin-top:0.35rem;border-top:1px solid var(--border-soft);padding-top:0.35rem;">
              <strong>${esc(r.office_title)}</strong>: ${esc((r.user_selections || []).join(', ') || 'Skipped')} &rarr; <em>${esc(r.outcome_classification)}</em> (${esc(r.result_status)})
            </div>
          `).join('')}
        </div>
      `;
    });
    $('btn-ballot-download').addEventListener('click', async () => {
      if (!latestChecklistMd) {
        const lang = $('lang-select').value;
        const jid = $('ballot-jurisdiction-select').value;
        const res = await api('/api/v1/ballot/reconcile', {
          method: 'POST',
          body: JSON.stringify({ selections: readSelectedBallotValues(), jurisdiction_id: jid, reconcile: false, language: lang }),
        });
        latestChecklistMd = res.checklist_markdown || '';
      }
      downloadTextFile('echoaction-ballot-checklist.md', latestChecklistMd);
    });
    $('btn-download-partner-brief').addEventListener('click', async () => {
      if (!latestPartnerBriefMd) await loadPartnerDemoPackage();
      downloadTextFile('echoaction-partner-demo-brief.md', latestPartnerBriefMd);
    });

    $('btn-wipe-data').addEventListener('click', async () => {
      if (!confirm('Permanently wipe all local EchoAction cases, profile, and election memory?')) return;
      await api('/api/v1/wipe', { method: 'POST', body: JSON.stringify({ confirm: true }) });
      currentCase = null;
      showView('guided', 1);
      loadStatus();
    });

    (function initAutoLocale() {
      const supported = ['en', 'es', 'zh', 'ja', 'ko', 'vi', 'ar', 'tl', 'fr', 'de'];
      const aliases = { fil: 'tl' };
      function normTag(tag) {
        if (!tag || typeof tag !== 'string') return '';
        try {
          if (typeof Intl !== 'undefined' && typeof Intl.Locale === 'function') {
            const lang = (new Intl.Locale(tag.trim()).language || '').toLowerCase();
            const mapped = aliases[lang] || lang;
            if (supported.includes(mapped)) return mapped;
          }
        } catch (_) {}
        const base = tag.trim().toLowerCase().split(/[-_]/)[0];
        const mapped = aliases[base] || base;
        return supported.includes(mapped) ? mapped : '';
      }
      let resolved = '';
      try {
        const params = new URLSearchParams(window.location.search);
        resolved = normTag(params.get('lang') || params.get('hl') || '');
      } catch (_) {}
      if (!resolved) {
        try {
          resolved = normTag(window.localStorage.getItem('roshi_echoaction_lang') || '');
        } catch (_) {}
      }
      if (!resolved) {
        const candidates = Array.isArray(navigator.languages) && navigator.languages.length
          ? navigator.languages
          : [navigator.language || 'en'];
        for (const cand of candidates) {
          const match = normTag(cand);
          if (match) { resolved = match; break; }
        }
      }
      resolved = resolved || 'en';
      if ($('lang-select')) $('lang-select').value = resolved;
      document.documentElement.lang = resolved;
      document.documentElement.dir = resolved === 'ar' ? 'rtl' : 'ltr';
    })();

    loadStatus().catch(() => {});
  </script>
</body>
</html>
"""
