"""Unified Local-Only / Intranet (LAN) Hosting configuration & helpers for Roshi's EchoAction.

Security contract:
  - Defaults strictly to ``local_only`` (``127.0.0.1``).
  - Opt-in ``intranet`` (LAN) mode enables private-network access and auto-generates a
    ``rsh_...`` Bearer token persisted at ``<state_dir>/hosting.json`` (atomic write, ``0600`` on POSIX).
  - Routine status calls NEVER return the raw ``bearer_token`` — only ``token_configured`` and
    a masked preview (``rsh_...abcd``).
  - Token reveal is strictly loopback-only.
"""

from __future__ import annotations

import datetime as dt
import hmac
import ipaddress
import json
import os
import secrets
import socket
import threading
from pathlib import Path
from typing import Any

from . import CANONICAL_HOSTNAME, DEFAULT_DASHBOARD_PORT, SERVICE_ID, SERVICE_NAME
from .roshi_ecosystem import register_with_server_manager

LOCAL_HOSTNAME = CANONICAL_HOSTNAME
CANONICAL_URL = f"https://{LOCAL_HOSTNAME}/"
DEFAULT_PORT = DEFAULT_DASHBOARD_PORT
TOKEN_ENV_VAR = "ECHOACTION_MCP_TOKEN"

_RFC1918_NETWORKS = (
    ipaddress.IPv4Network("10.0.0.0/8"),
    ipaddress.IPv4Network("172.16.0.0/12"),
    ipaddress.IPv4Network("192.168.0.0/16"),
)

_LOCK = threading.Lock()


def default_state_dir() -> Path:
    env_dir = os.environ.get("ECHOACTION_MCP_CONFIG_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path.home() / ".roshi-echoaction-mcp").resolve()


def default_vault_dir() -> Path:
    env_dir = os.environ.get("ECHOACTION_VAULT_DIR")
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path.home() / "RoshiEchoAction").resolve()


def hosting_config_path(state_dir: Path | None = None) -> Path:
    base = (state_dir or default_state_dir()).expanduser().resolve()
    return base / "hosting.json"


def generate_bearer_token() -> str:
    return f"rsh_{secrets.token_urlsafe(24)}"


def mask_token(token: str) -> str:
    clean = (token or "").strip()
    if not clean:
        return ""
    if len(clean) <= 8:
        return f"{clean[:4]}...****"
    return f"{clean[:4]}...{clean[-4:]}"


def is_rfc1918_ipv4(ip_str: str) -> bool:
    try:
        addr = ipaddress.IPv4Address((ip_str or "").strip())
    except ValueError:
        return False
    if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_unspecified:
        return False
    return any(addr in net for net in _RFC1918_NETWORKS)


def detect_lan_ipv4_addresses() -> list[str]:
    """Detect private RFC 1918 LAN IPv4 addresses cleanly using Python stdlib only."""
    found: list[str] = []

    def _add(candidate: str) -> None:
        ip = (candidate or "").strip()
        if ip and is_rfc1918_ipv4(ip) and ip not in found:
            found.append(ip)

    for target in (("192.0.2.1", 80), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.settimeout(0.2)
            sock.connect(target)
            _add(sock.getsockname()[0])
        except OSError:
            pass
        finally:
            try:
                sock.close()
            except OSError:
                pass

    try:
        hostname = socket.gethostname()
        for info in socket.getaddrinfo(hostname, None, socket.AF_INET):
            _add(str(info[4][0]))
    except OSError:
        pass

    return found


def is_loopback_address(ip: str | None) -> bool:
    raw = (ip or "").strip()
    if not raw:
        return False
    if raw.lower() == "localhost":
        return True
    if raw.startswith("::ffff:"):
        raw = raw[len("::ffff:") :]
    if "%" in raw:
        raw = raw.split("%", 1)[0]
    try:
        return ipaddress.ip_address(raw).is_loopback
    except ValueError:
        return False


def is_loopback_request(client_ip: str | None, headers: Any = None) -> bool:
    """Return True only if both the TCP peer and any proxy-forwarded client IP are loopback."""
    if not is_loopback_address(client_ip):
        return False
    if headers is not None:
        try:
            xff = str(headers.get("X-Forwarded-For") or "").strip()
            xri = str(headers.get("X-Real-IP") or "").strip()
        except Exception:
            xff = ""
            xri = ""
        if xff:
            first_hop = xff.split(",", 1)[0].strip()
            if first_hop and not is_loopback_address(first_hop):
                return False
        if xri and not is_loopback_address(xri):
            return False
    return True


def _default_config() -> dict[str, Any]:
    return {
        "mode": "local_only",
        "require_auth": True,
        "bearer_token": "",
        "server_manager_synced": False,
        "updated_at": "",
    }


def _atomic_write_hosting(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
    tmp = path.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    if os.name != "nt":
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, path)
    if os.name != "nt":
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass


def load_hosting_config(state_dir: Path | None = None) -> dict[str, Any]:
    path = hosting_config_path(state_dir)
    defaults = _default_config()
    with _LOCK:
        if not path.exists():
            return dict(defaults)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                merged = {**defaults, **{k: v for k, v in raw.items() if k in defaults}}
                if merged["mode"] not in ("local_only", "intranet"):
                    merged["mode"] = "local_only"
                merged["require_auth"] = bool(merged["require_auth"])
                merged["bearer_token"] = str(merged.get("bearer_token") or "")
                merged["server_manager_synced"] = bool(merged.get("server_manager_synced", False))
                return merged
        except Exception:
            pass
    return dict(defaults)


def save_hosting_config(cfg: dict[str, Any], state_dir: Path | None = None) -> dict[str, Any]:
    path = hosting_config_path(state_dir)
    defaults = _default_config()
    merged = {**defaults, **{k: v for k, v in cfg.items() if k in defaults}}
    if merged["mode"] not in ("local_only", "intranet"):
        raise ValueError(f"Invalid hosting mode '{merged['mode']}'. Must be 'local_only' or 'intranet'.")
    merged["require_auth"] = bool(merged["require_auth"])
    merged["bearer_token"] = str(merged.get("bearer_token") or "")
    merged["server_manager_synced"] = bool(merged.get("server_manager_synced", False))
    merged["updated_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    with _LOCK:
        _atomic_write_hosting(path, merged)
    return merged


def get_effective_bearer_token(state_dir: Path | None = None, explicit_token: str = "") -> str:
    if (explicit_token or "").strip():
        return explicit_token.strip()
    env_tok = os.environ.get(TOKEN_ENV_VAR, "").strip()
    if env_tok:
        return env_tok
    return str(load_hosting_config(state_dir).get("bearer_token") or "").strip()


def verify_bearer_token(auth_header: str, expected_token: str) -> bool:
    if not expected_token:
        return False
    hdr = (auth_header or "").strip()
    if not hdr.lower().startswith("bearer "):
        return False
    supplied = hdr[7:].strip()
    if not supplied:
        return False
    return hmac.compare_digest(supplied, expected_token)


def get_hosting_status(
    *,
    state_dir: Path | None = None,
    port: int = DEFAULT_PORT,
    running: bool | None = None,
    include_secret_token: bool = False,
) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    mode = cfg["mode"]
    bind_host = "0.0.0.0" if mode == "intranet" else "127.0.0.1"
    token = get_effective_bearer_token(state_dir)
    lan_ips = detect_lan_ipv4_addresses() if mode == "intranet" else []
    intranet_urls = [f"http://{ip}:{port}/" for ip in lan_ips]

    payload: dict[str, Any] = {
        "service_id": SERVICE_ID,
        "service_name": SERVICE_NAME,
        "mode": mode,
        "bind_host": bind_host,
        "port": port,
        "canonical_hostname": LOCAL_HOSTNAME,
        "canonical_url": CANONICAL_URL,
        "require_auth": bool(cfg["require_auth"]),
        "auth_required": mode == "intranet" and bool(cfg["require_auth"]),
        "token_configured": bool(token),
        "token_preview": mask_token(token),
        "lan_ips": lan_ips,
        "intranet_urls": intranet_urls,
        "running": running,
        "updated_at": cfg.get("updated_at") or "",
        "connect_snippets": {
            "antigravity_hermes_mcp_stdio": {
                "command": "python",
                "args": ["bootstrap_mcp.py"],
            },
            "cli_status": "roshi-echoaction-cli hosting status",
            "api_health": f"{CANONICAL_URL}api/v1/health",
        },
    }
    if include_secret_token:
        payload["bearer_token"] = token
    return payload


def enable_intranet(
    *,
    state_dir: Path | None = None,
    require_auth: bool = True,
    rotate_token: bool = False,
    port: int = DEFAULT_PORT,
    sync_server_manager: bool = True,
) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    token = cfg.get("bearer_token") or ""
    if require_auth and (not token or rotate_token):
        token = generate_bearer_token()
    cfg["mode"] = "intranet"
    cfg["require_auth"] = bool(require_auth)
    cfg["bearer_token"] = token
    if sync_server_manager:
        reg = register_with_server_manager(
            port=port,
            bind_host="0.0.0.0",
            expected_exposure="intranet",
        )
        cfg["server_manager_synced"] = bool(reg.get("registered"))
    save_hosting_config(cfg, state_dir=state_dir)
    return get_hosting_status(state_dir=state_dir, port=port)


def disable_intranet(
    *,
    state_dir: Path | None = None,
    port: int = DEFAULT_PORT,
    sync_server_manager: bool = True,
) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    cfg["mode"] = "local_only"
    if sync_server_manager:
        reg = register_with_server_manager(
            port=port,
            bind_host="127.0.0.1",
            expected_exposure="local_only",
        )
        cfg["server_manager_synced"] = bool(reg.get("registered"))
    save_hosting_config(cfg, state_dir=state_dir)
    return get_hosting_status(state_dir=state_dir, port=port)


def rotate_hosting_token(
    *,
    state_dir: Path | None = None,
    port: int = DEFAULT_PORT,
) -> dict[str, Any]:
    cfg = load_hosting_config(state_dir)
    cfg["bearer_token"] = generate_bearer_token()
    save_hosting_config(cfg, state_dir=state_dir)
    return get_hosting_status(state_dir=state_dir, port=port)
