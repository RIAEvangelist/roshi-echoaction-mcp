---
name: roshi-echoaction-mcp
description: Nonpartisan, human-directed local-first civic participation app, dual-mode MCP server (stdio & Streamable HTTP), and EN/ES CLI (led by The Wizard Nexus / TWiN). Opens with a guided conversation on user interests and passions inside TWiN Compass ethical guardrails, resolves exact jurisdictions and verified official contacts, surfaces pre-vote bills, composes voice-preserving phone Call Mode scripts, printable mail letters, and emails behind a mandatory dry_run=True Approval Gate, discovers local-to-national communities, and tracks Follow the Echo receipts honestly.
---

# Roshi's EchoAction MCP

## Core Workflow
1. **Start Guided Conversation (Step 1, EN/ES)**: `start_guided_civic_conversation(message, location_text, personal_why, time_available, language="en"|"es")` — runs TWiN Compass + PreCrisis safety checks, resolves the Tier-0 Authority Map, surfaces pre-vote bills and local/national communities, and opens a persistent Civic Case.
2. **Compose Personalized Action**: `compose_civic_action_draft(case_id, channel="phone_call"|"printable_letter"|"email", language="en"|"es", ...)` — builds Call Mode scripts, formal printable mail letters, or email drafts with `[SOURCED_FACT]` / `[USER_EXPERIENCE]` separation and full Approval Gate preview.
3. **Explicit Human Approval Gate**: `approve_action_handoff(receipt_id, public_record_warning_ack=True, dry_run=True|False)` — always preview with `dry_run=True` (default) first; transitions honestly to `handoff_opened` (never falsely claiming submission).
4. **Follow the Echo**: `record_follow_the_echo_update(receipt_id, new_state, ...)` — tracks `submitted_user_confirmed`, `confirmed_by_portal`, `acknowledged`, `answered`, `committed`, `resolved`, `unresolved`, `escalated`, plus `export_civic_case` and `report_source_error`.
5. **Dual-Mode MCP, Web / Mobile PWA & Hosting**:
   - `stdio` (default via `python bootstrap_mcp.py` / `python run_mcp.py`) or Streamable HTTP (`python run_mcp.py --http --host 127.0.0.1 --port 8797` / `--transport streamable-http`).
   - `open_dashboard()` launches the standalone desktop PWA at `https://roshi.echoaction.local/` (port `8796`, `auto_start=False`).
   - `manage_hosting` controls `local_only` (default) vs. opt-in `intranet` (LAN + Bearer token + offline SVG QR pairing).
   - `manage_privacy_policy` enforces CLI-only unlock (`roshi-echoaction-cli privacy unlock`) when locked.

## Roshi / TWiN Ecosystem
- Canonical local URL: `https://roshi.echoaction.local/`
- First-class support across **Hermes**, **OpenClaw**, **goose**, **Cline**, **Continue**, **VS Code**, **Antigravity**, **Codex**, and **Claude Code**.
- Preferred sibling Roshi MCPs: `roshi-server-manager-mcp` (`https://roshi.servers.local/`), `roshi-environment-mcp` (`https://roshi.env.local/`), `roshi-model-manager-mcp` (`https://roshi.models.local/`), `roshi-agent-board-mcp` (`https://roshi.board.local/`), `roshi-speech-mcp` (`https://roshi.speech.local/`).
