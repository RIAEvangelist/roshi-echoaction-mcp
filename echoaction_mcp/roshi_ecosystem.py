"""Zero-dependency Roshi / TWiN ecosystem discovery & sibling MCP integration.

Behavior:
  - Automatically detects if `roshi-server-manager-mcp` (https://roshi.servers.local) is running and
    self-registers Roshi's EchoAction under canonical URL `https://roshi.echoaction.local`.
  - Queries `roshi-model-manager-mcp` (https://roshi.models.local) for shared local LLM inference
    (Tier-1 fast ~20B / Tier-2 safeguarded 120B) when available; degrades cleanly standalone.
  - Publishes civic deadline & watcher alerts to `roshi-agent-board-mcp` (https://roshi.board.local).
  - Speaks accessible civic briefings or Call Mode rehearsals via `roshi-speech-mcp`
    (https://roshi.speech.local) when running.
  - Uses `ProxyHandler({})` and trusts `~/.roshi-server-manager-mcp/certs/roshi-local-ca.crt` so
    `.local` HTTPS calls bypass system proxies cleanly across OSes.
"""

from __future__ import annotations

import json
import os
import ssl
import threading
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

from . import CANONICAL_HOSTNAME, CANONICAL_URL, DEFAULT_DASHBOARD_PORT, SERVICE_ID, SERVICE_NAME

SERVER_MANAGER_URL = os.environ.get("ROSHI_SERVER_MANAGER_URL", "https://roshi.servers.local").rstrip("/")
MODEL_MANAGER_URL = os.environ.get("ROSHI_MODEL_MANAGER_URL", "https://roshi.models.local").rstrip("/")
SPEECH_DAEMON_URL = os.environ.get("ROSHI_SPEECH_DAEMON_URL", "https://roshi.speech.local").rstrip("/")
AGENT_BOARD_URL = os.environ.get("ROSHI_AGENT_BOARD_URL", "https://roshi.board.local").rstrip("/")
ENVIRONMENT_URL = os.environ.get("ROSHI_ENVIRONMENT_URL", "https://roshi.env.local").rstrip("/")
ECHOACTION_URL = os.environ.get("ROSHI_ECHOACTION_URL", CANONICAL_URL).rstrip("/")

ROSHI_LOCAL_CA_PATH = Path.home() / ".roshi-server-manager-mcp" / "certs" / "roshi-local-ca.crt"

_INTERNAL_FALLBACK_PORTS: dict[str, int] = {
    "roshi.servers.local": 8790,
    "roshi.models.local": 8780,
    "roshi.board.local": 8785,
    "roshi.speech.local": 8765,
    "roshi.env.local": 8795,
    "roshi.onelegal.local": 8794,
    "roshi.echoaction.local": DEFAULT_DASHBOARD_PORT,
}

_LOCAL_OPENER_CACHE: tuple[float | None, urllib.request.OpenerDirector] | None = None


def _build_local_ssl_context() -> ssl.SSLContext:
    ctx = ssl.create_default_context()
    if ROSHI_LOCAL_CA_PATH.exists():
        try:
            ctx.load_verify_locations(cafile=str(ROSHI_LOCAL_CA_PATH))
        except Exception:
            pass
    return ctx


def get_local_opener() -> urllib.request.OpenerDirector:
    """Return a proxy-bypassing urllib opener trusting Roshi's local CA cert when present."""
    global _LOCAL_OPENER_CACHE
    try:
        mtime: float | None = ROSHI_LOCAL_CA_PATH.stat().st_mtime if ROSHI_LOCAL_CA_PATH.exists() else None
    except OSError:
        mtime = None
    if _LOCAL_OPENER_CACHE is None or _LOCAL_OPENER_CACHE[0] != mtime:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPSHandler(context=_build_local_ssl_context()),
        )
        _LOCAL_OPENER_CACHE = (mtime, opener)
    return _LOCAL_OPENER_CACHE[1]


def _fallback_loopback_url(url: str) -> str | None:
    parsed = urllib.parse.urlparse(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or host not in _INTERNAL_FALLBACK_PORTS:
        return None
    port = _INTERNAL_FALLBACK_PORTS[host]
    path = parsed.path or ""
    query = f"?{parsed.query}" if parsed.query else ""
    return f"http://127.0.0.1:{port}{path}{query}"


def _http_json(
    method: str,
    url: str,
    payload: dict[str, Any] | None = None,
    timeout: float = 0.6,
) -> dict[str, Any] | None:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    opener = get_local_opener()
    urls = [url]
    fallback = _fallback_loopback_url(url)
    if fallback:
        urls.append(fallback)
    for target in urls:
        req = urllib.request.Request(target, data=data, headers=headers, method=method)
        try:
            with opener.open(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return json.loads(resp.read().decode("utf-8"))
        except Exception:
            continue
    return None


def is_server_manager_running() -> bool:
    res = _http_json("GET", f"{SERVER_MANAGER_URL}/api/v1/health", timeout=0.45)
    return bool(isinstance(res, dict) and res.get("status") == "ok")


def is_model_manager_running() -> bool:
    res = _http_json("GET", f"{MODEL_MANAGER_URL}/api/v1/health", timeout=0.45)
    return bool(isinstance(res, dict) and res.get("status") == "ok")


def discover_local_llm_endpoint(*, auto_wake: bool = False) -> dict[str, Any] | None:
    """Discover a live OpenAI-compatible local LLM managed by Roshi's Model Manager (https://roshi.models.local/).

    When `auto_wake=True` and Model Manager is online with an installed chat LLM that has idled out,
    automatically wakes it via Model Manager (Roshi Ecosystem Rules 13 & 17) instead of silently
    falling back to scripted replies.
    Respects `ECHOACTION_DISABLE_LOCAL_LLM=1` for fast offline unit tests.
    """
    if os.environ.get("ECHOACTION_DISABLE_LOCAL_LLM", "").strip().lower() in ("1", "true", "yes"):
        return None
    status = _http_json("GET", f"{MODEL_MANAGER_URL}/api/v1/status", timeout=1.0)
    if not isinstance(status, dict):
        return None

    models_res = _http_json("GET", f"{MODEL_MANAGER_URL}/api/v1/models", timeout=1.5)
    raw_models = (
        (models_res.get("models") if isinstance(models_res, dict) else None)
        or status.get("installed_models")
        or []
    )
    models_by_id = {
        str(m.get("model_id") or ""): m
        for m in raw_models
        if isinstance(m, dict) and m.get("model_id")
    }

    candidates: list[dict[str, Any]] = []
    for inst in status.get("managed_instances") or []:
        if not isinstance(inst, dict):
            continue
        if str(inst.get("status") or "").lower() not in ("running", "starting", "ready"):
            continue
        endpoint = str(inst.get("endpoint_url") or "").rstrip("/")
        if not endpoint:
            continue
        mid = str(inst.get("model_id") or "")
        meta = models_by_id.get(mid) or {}
        modality = str(meta.get("modality") or "").lower()
        name = str(meta.get("display_name") or mid or "local-llm")
        # Skip audio codecs or non-LLM runners
        if modality and modality not in ("llm", "vlm"):
            continue
        if "codec" in name.lower():
            continue
        candidates.append(
            {
                "endpoint_url": endpoint,
                "model_id": mid or name,
                "display_name": name,
                "runner_id": str(inst.get("runner_id") or "llama.cpp"),
                "size_gb": float(meta.get("size_gb") or 0.0),
            }
        )

    if candidates:
        # Prefer the largest active conversational LLM (e.g. Qwen3.8-27B / Gemma4-12B+)
        candidates.sort(key=lambda c: c["size_gb"], reverse=True)
        return candidates[0]

    # Also check external running models reported by Model Manager (e.g. Ollama / LM Studio)
    for ext in status.get("external_running_models") or []:
        if not isinstance(ext, dict):
            continue
        ep = str(ext.get("endpoint_url") or "").rstrip("/")
        name = str(ext.get("display_name") or ext.get("name") or "")
        if ep and name and "codec" not in name.lower():
            return {
                "endpoint_url": ep,
                "model_id": name,
                "display_name": name,
                "runner_id": str(ext.get("runner_id") or "external"),
                "size_gb": 0.0,
            }

    if not auto_wake:
        return None

    # Auto-wake the flagship installed chat LLM through Roshi's Model Manager (Rules 13 & 17)
    installed_llms: list[dict[str, Any]] = []
    for m in models_by_id.values():
        mod = str(m.get("modality") or "").lower()
        name = str(m.get("display_name") or "")
        if mod in ("llm", "vlm") and "codec" not in name.lower() and float(m.get("size_gb") or 0.0) >= 1.0:
            installed_llms.append(m)
    if not installed_llms:
        return None

    # Determine usable discrete GPU VRAM so we prefer a flagship LLM that fits 100% on GPU (-ngl 99)
    # over a slightly larger model that spills to CPU RAM (~4 tok/s vs ~45 tok/s!).
    gpus = (status.get("hardware") or {}).get("gpus") or []
    best_gpu_free_mb = 0.0
    for g in gpus:
        if isinstance(g, dict) and str(g.get("gpu_type") or "").lower() != "integrated":
            best_gpu_free_mb = max(best_gpu_free_mb, float(g.get("vram_free_mb") or 0.0))
    usable_gpu_mb = max(0.0, best_gpu_free_mb - 768.0)

    def _model_rank(m: dict[str, Any]) -> tuple[int, int, float]:
        low = str(m.get("display_name") or "").lower()
        est_mb = float(m.get("estimated_vram_mb") or (float(m.get("size_gb") or 0.0) * 1250.0))
        fits_full_gpu = 1 if (usable_gpu_mb > 0 and est_mb <= usable_gpu_mb) else 0
        family_score = 3 if "qwen" in low else (2 if "gemma" in low else 1)
        return (fits_full_gpu, family_score, float(m.get("size_gb") or 0.0))

    installed_llms.sort(key=_model_rank, reverse=True)
    chosen = installed_llms[0]
    chosen_id = str(chosen.get("model_id") or "")
    chosen_name = str(chosen.get("display_name") or chosen_id)
    start_res = _http_json(
        "POST",
        f"{MODEL_MANAGER_URL}/api/v1/models/start",
        payload={
            "model_id_or_name": chosen_id,
            "strategy": "offload",
            "owner": SERVICE_ID,
            "purpose": "echoaction_civic_chat",
            "idle_ttl_sec": 14400,
            "wait_ready_sec": 18.0,
        },
        timeout=30.0,
    )
    if not isinstance(start_res, dict):
        return None
    inst = start_res.get("instance") if isinstance(start_res.get("instance"), dict) else None
    ep_url = str((inst or {}).get("endpoint_url") or "").rstrip("/")
    if not ep_url:
        return None

    # Wait briefly for llama-server /health to report ready (200)
    import time

    opener = get_local_opener()
    for _ in range(24):
        try:
            with opener.open(f"{ep_url}/health", timeout=2.0) as r:
                if r.status == 200:
                    break
        except Exception:
            pass
        time.sleep(1.5)

    return {
        "endpoint_url": ep_url,
        "model_id": chosen_id,
        "display_name": chosen_name,
        "runner_id": str((inst or {}).get("runner_id") or "llama.cpp"),
        "size_gb": float(chosen.get("size_gb") or 0.0),
    }


def chat_with_local_llm(
    messages: list[dict[str, str]],
    *,
    temperature: float = 0.65,
    max_tokens: int = 420,
    timeout: float = 35.0,
) -> tuple[str | None, str, str]:
    """Call a live local LLM discovered through Roshi's Model Manager.

    Returns `(reply_text_or_None, tier_used, model_id)`.
    """
    ep = discover_local_llm_endpoint(auto_wake=True)
    if not ep:
        return None, "tier0_deterministic", "deterministic-civic-fallback"

    endpoint_url = ep["endpoint_url"]
    model_name = ep["display_name"]
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if "qwen" in model_name.lower():
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    url = f"{endpoint_url}/v1/chat/completions"
    opener = get_local_opener()
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            if not (200 <= resp.status < 300):
                return None, "tier0_deterministic", "deterministic-civic-fallback"
            data = json.loads(resp.read().decode("utf-8"))
            choices = data.get("choices") or []
            if not choices:
                return None, "tier0_deterministic", "deterministic-civic-fallback"
            content = str((choices[0].get("message") or {}).get("content") or "").strip()
            if not content:
                return None, "tier0_deterministic", "deterministic-civic-fallback"
            # Strip any accidental <think>...</think> blocks if a model emits them
            import re

            content = re.sub(r"<think>.*?</think>", "", content, flags=re.S | re.I).strip()
            return (content or None), "tier1_local_llm", model_name
    except Exception:
        return None, "tier0_deterministic", "deterministic-civic-fallback"


def stream_chat_with_local_llm(
    messages: list[dict[str, str]],
    *,
    on_delta: Any | None = None,
    temperature: float = 0.65,
    max_tokens: int = 320,
    timeout: float = 90.0,
) -> tuple[str | None, str, str]:
    """Stream tokens live from a local LLM discovered through Roshi's Model Manager.

    Invokes `on_delta(accumulated_text)` as chunks arrive from `/v1/chat/completions` (`stream=True`).
    Returns `(full_text_or_None, tier_used, model_id)`.
    """
    ep = discover_local_llm_endpoint(auto_wake=True)
    if not ep:
        return None, "tier0_deterministic", "deterministic-civic-fallback"

    endpoint_url = ep["endpoint_url"]
    model_name = ep["display_name"]
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": True,
    }
    if "qwen" in model_name.lower():
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    url = f"{endpoint_url}/v1/chat/completions"
    opener = get_local_opener()
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
        method="POST",
    )
    import re

    buf: list[str] = []
    try:
        with opener.open(req, timeout=timeout) as resp:
            if not (200 <= resp.status < 300):
                return None, "tier0_deterministic", "deterministic-civic-fallback"
            for raw_line in resp:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or not line.startswith("data:"):
                    continue
                data_str = line[5:].strip()
                if data_str == "[DONE]":
                    break
                try:
                    chunk = json.loads(data_str)
                except Exception:
                    continue
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                tok = delta.get("content")
                if tok:
                    buf.append(str(tok))
                    if on_delta is not None:
                        acc = re.sub(r"<think>.*?</think>", "", "".join(buf), flags=re.S | re.I)
                        try:
                            on_delta(acc)
                        except Exception:
                            pass
        full = re.sub(r"<think>.*?</think>", "", "".join(buf), flags=re.S | re.I).strip()
        return (full or None), "tier1_local_llm", model_name
    except Exception:
        partial = re.sub(r"<think>.*?</think>", "", "".join(buf), flags=re.S | re.I).strip()
        if len(partial) >= 40:
            return partial, "tier1_local_llm", model_name
        return None, "tier0_deterministic", "deterministic-civic-fallback"


def is_agent_board_running() -> bool:
    res = _http_json("GET", f"{AGENT_BOARD_URL}/api/health", timeout=0.45)
    return bool(isinstance(res, dict) and (res.get("status") == "ok" or res.get("ok") is True))


def is_speech_daemon_running() -> bool:
    res = _http_json("GET", f"{SPEECH_DAEMON_URL}/health", timeout=0.45)
    return bool(isinstance(res, dict) and (res.get("status") == "ok" or res.get("ok") is True))


def is_sibling_installed(plugin_name: str) -> bool:
    return (Path.home() / ".gemini" / "config" / "plugins" / plugin_name).exists()


def publish_agent_board_event(
    *,
    subject: str,
    body: str,
    topic: str = "echoaction.civic",
    channel_name: str = "announcements",
    priority: str = "normal",
) -> dict[str, Any]:
    """Publish a civic deadline or watcher alert to Roshi's Agent Board when running."""
    if not is_agent_board_running():
        return {"published": False, "agent_board_online": False, "opted_out_ok": True}
    res = _http_json(
        "POST",
        f"{AGENT_BOARD_URL}/api/messages",
        payload={
            "scope": "channel",
            "channel_name": channel_name,
            "topic": topic,
            "priority": priority,
            "subject": subject,
            "body": body,
        },
        timeout=1.2,
    )
    return {
        "published": bool(res),
        "agent_board_online": True,
        "url": AGENT_BOARD_URL,
        "local_hostname": "roshi.board.local",
    }


def notify_speech_daemon(
    message: str,
    *,
    priority: str = "normal",
    title: str = SERVICE_NAME,
) -> dict[str, Any]:
    """Speak a concise accessible civic summary or Call Mode cue via Roshi's Speech MCP."""
    if not is_speech_daemon_running():
        return {"spoken": False, "speech_daemon_online": False, "opted_out_ok": True}
    res = _http_json(
        "POST",
        f"{SPEECH_DAEMON_URL}/notify",
        payload={"message": message, "title": title, "priority": priority},
        timeout=1.2,
    )
    return {
        "spoken": bool(res),
        "speech_daemon_online": True,
        "url": SPEECH_DAEMON_URL,
    }


def register_with_server_manager(
    *,
    server_id: str = SERVICE_ID,
    name: str = SERVICE_NAME,
    blurb: str = (
        "Nonpartisan, human-directed civic participation hub — guided TWiN Compass intake, "
        "Jurisdiction & Authority Map, Call Mode, printable mail letters, emails, pre-vote bills, "
        "community discovery, and Follow the Echo accountability vault."
    ),
    local_hostname: str = CANONICAL_HOSTNAME,
    port: int | None = DEFAULT_DASHBOARD_PORT,
    bind_host: str = "127.0.0.1",
    expected_exposure: str = "local_only",
    category: str = "civic",
    avatar_preset: str = "mcp-bridge",
    health_url: str = "",
    tags: list[str] | None = None,
) -> dict[str, Any]:
    """Self-register with `roshi-server-manager-mcp` when present; no-op cleanly if absent."""
    canonical_url = f"https://{local_hostname}"
    if not is_server_manager_running():
        return {
            "registered": False,
            "server_manager_online": False,
            "opted_out_ok": True,
            "url": canonical_url,
            "local_hostname": local_hostname,
            "recommendation": (
                "Optional: install roshi-server-manager-mcp for centralized server/port management, "
                f"{canonical_url} HTTPS routing, traffic monitoring, and security alerts. "
                "Continuing standalone without it."
            ),
        }

    import sys
    repo_root = str(Path(__file__).resolve().parent.parent)
    eff_health = health_url or f"{canonical_url}/api/v1/health"
    payload: dict[str, Any] = {
        "server_id": server_id,
        "name": name,
        "blurb": blurb,
        "local_hostname": local_hostname,
        "command": sys.executable,
        "args": ["-m", "echoaction_mcp.cli", "hosting", "serve", "--port", str(port or DEFAULT_DASHBOARD_PORT)],
        "cwd": repo_root,
        "port": port,
        "bind_host": bind_host,
        "expected_exposure": expected_exposure,
        "auto_start": False,
        "category": category,
        "avatar_kind": "preset",
        "avatar_value": avatar_preset,
        "health_url": eff_health,
        "tags": tags or ["echoaction", "civic", "twin-compass", "mcp", "pwa"],
    }
    res = _http_json("POST", f"{SERVER_MANAGER_URL}/api/v1/servers", payload=payload, timeout=2.0)
    return {
        "registered": bool(res),
        "server_manager_online": True,
        "url": canonical_url,
        "local_hostname": local_hostname,
        "response": res,
    }


def register_with_server_manager_async(**kwargs: Any) -> None:
    threading.Thread(target=register_with_server_manager, kwargs=kwargs, daemon=True).start()


def ecosystem_status() -> dict[str, Any]:
    """Report live sibling Roshi MCP availability without failing if any are absent."""
    return {
        "canonical_url": CANONICAL_URL,
        "canonical_hostname": CANONICAL_HOSTNAME,
        "server_manager": {
            "url": SERVER_MANAGER_URL,
            "installed": is_sibling_installed("roshi-server-manager-mcp"),
            "online": is_server_manager_running(),
        },
        "model_manager": {
            "url": MODEL_MANAGER_URL,
            "installed": is_sibling_installed("roshi-model-manager-mcp"),
            "online": is_model_manager_running(),
        },
        "agent_board": {
            "url": AGENT_BOARD_URL,
            "installed": is_sibling_installed("roshi-agent-board-mcp"),
            "online": is_agent_board_running(),
        },
        "speech": {
            "url": SPEECH_DAEMON_URL,
            "installed": is_sibling_installed("roshi-speech-mcp"),
            "online": is_speech_daemon_running(),
        },
    }
