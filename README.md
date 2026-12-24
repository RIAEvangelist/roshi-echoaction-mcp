<!-- mcp-name: io.github.RIAEvangelist/roshi-echoaction-mcp -->

<div align="center">
  <img src="assets/logo.png" alt="EchoAction Logo" width="160" />
  <h1>Roshi's EchoAction — Civic Participation App & MCP</h1>
  <p><strong>One Voice. Infinite Impact.</strong> Nonpartisan, human-directed civic participation infrastructure led by <strong>The Wizard Nexus (TWiN)</strong>.</p>
  <p>
    <img src="https://img.shields.io/badge/version-0.1.0-d4a853" alt="Version 0.1.0" />
    <img src="https://img.shields.io/badge/python-%3E%3D3.10-38bdf8" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/MCP-stdio%20%7C%20CLI%20%7C%20PWA-14b8a6" alt="MCP + CLI + PWA" />
    <img src="https://img.shields.io/badge/hosts-Hermes%20%7C%20Antigravity%20%7C%20Codex%20%7C%20Claude%20%7C%20VS%20Code-0f1b2e" alt="Multi-AI Hosts" />
    <img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-334155" alt="Cross-Platform" />
    <img src="https://img.shields.io/badge/license-MIT-34d399" alt="MIT License" />
  </p>
</div>

> **Local-First Notice:** EchoAction is designed to be **installed and run locally on your own machine, device, or private server** — never a cloud political-profiling SaaS. Your Civic Cases, interests, receipts, and optional election memory stay on hardware you control (`~/RoshiEchoAction/vault.db`). Optional Intranet (LAN) hosting is strictly opt-in and Bearer-token protected.

## What EchoAction v1 Does
- **Step 1 — Guided Conversation inside TWiN Compass Guardrails:** Start with what you care about in plain language (text or voice, EN/ES). TWiN Compass preserves human agency, nonpartisanship, source provenance, and immediate PreCrisis safety escalation.
- **Tier-0 Jurisdiction & Authority Map:** Deterministically identifies which public body (Federal, Texas 90th Legislature, Harris/Houston, Montgomery/Conroe, School District, or Private HOA) actually has authority — with verified phone numbers, mailing addresses, and official portals.
- **Pre-Vote Bill Awareness & Local-to-National Communities:** Surfaces active bills before fateful votes and helps you find local or national nonpartisan communities working on the same issue (without ever sharing your private profile).
- **Voice-Preserving Action Hub + Launch-Blocking Approval Gate:** Prepares **Phone Call Scripts (Call Mode front & center)**, **Printable Formal Letters to Mail**, and **Personalized Emails** — requiring explicit review of recipient, wording, sourced facts, PII, and public-record warnings before handoff.
- **Follow the Echo Accountability Ledger:** Honest execution states (`handoff_opened` never falsely marked submitted; `acknowledged` never auto-closes a case), commitment tracking, `Report an Error` corrections, and full Markdown/JSON export or wipe.
- **Dual-Mode App + MCP + CLI:** Launch the standalone desktop/mobile PWA at `https://roshi.echoaction.local/` OR connect from **Hermes, OpenClaw, goose, Cline, Continue, VS Code, Antigravity, Codex, or Claude Code**.

## Quick Start
```bash
# Run MCP stdio server (zero-touch bootstrap)
python bootstrap_mcp.py

# Or run the standalone CLI & local desktop PWA
python -m echoaction_mcp.cli doctor
python -m echoaction_mcp.cli hosting open-dashboard
```
