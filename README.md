<!-- mcp-name: io.github.RIAEvangelist/roshi-echoaction-mcp -->

<div align="center">
  <a href="https://riaevangelist.github.io/roshi-echoaction-mcp/">
    <img src="assets/roshi-echoaction-mcp-header.png" alt="Roshi's EchoAction MCP — One Voice. Infinite Impact." width="860" />
  </a>
  <p>
    <a href="https://riaevangelist.github.io/roshi-echoaction-mcp/">
      <img src="assets/logo.png" alt="Roshi's EchoAction Logo" width="96" />
    </a>
  </p>
  <h1>Roshi's EchoAction MCP</h1>
  <p><strong>One Voice. Infinite Impact.</strong> Nonpartisan, human-directed civic participation Web/Mobile PWA, dual-mode MCP server (<code>stdio</code> &amp; Streamable HTTP), and EN/ES CLI led by <strong>The Wizard Nexus (TWiN)</strong>.</p>
  <p>
    <a href="https://riaevangelist.github.io/roshi-echoaction-mcp/"><strong>Documentation Site</strong></a> &middot;
    <a href="https://riaevangelist.github.io/roshi-echoaction-mcp/tools.html">MCP Tools &amp; CLI</a> &middot;
    <a href="https://riaevangelist.github.io/roshi-echoaction-mcp/safety-intranet.html">TWiN Compass &amp; Intranet</a> &middot;
    <a href="https://riaevangelist.github.io/roshi-echoaction-mcp/setup.html">Install &amp; Multi-AI</a> &middot;
    <a href="https://roshi.thewizardnexus.com/"><strong>Roshi Storefront</strong></a> &middot;
    <a href="https://thewizardnexus.com/"><strong>The Wizard Nexus</strong></a> &middot;
    <a href="https://github.com/RIAEvangelist/roshi-echoaction-mcp">GitHub Repository</a>
  </p>
  <p>
    <img src="https://img.shields.io/badge/version-0.1.0-d4a853" alt="Version 0.1.0" />
    <img src="https://img.shields.io/badge/python-%3E%3D3.10-38bdf8" alt="Python 3.10+" />
    <img src="https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP%20%7C%20CLI%20%7C%20PWA-14b8a6" alt="MCP + HTTP + CLI + PWA" />
    <img src="https://img.shields.io/badge/i18n-EN%20%7C%20ES-d4a853" alt="EN / ES i18n" />
    <img src="https://img.shields.io/badge/hosts-Hermes%20%7C%20Antigravity%20%7C%20Codex%20%7C%20Claude%20%7C%20VS%20Code-0f1b2e" alt="Multi-AI Hosts" />
    <img src="https://img.shields.io/badge/platforms-Windows%20%7C%20macOS%20%7C%20Linux-334155" alt="Cross-Platform" />
    <img src="https://img.shields.io/badge/license-MIT-34d399" alt="MIT License" />
  </p>
  <p>
    <strong>Available On:</strong>
    <a href="https://pypi.org/project/roshi-echoaction-mcp/">PyPI</a> &middot;
    <a href="https://registry.modelcontextprotocol.io/v0.1/servers?search=io.github.RIAEvangelist/roshi-echoaction-mcp">Official MCP Registry</a> &middot;
    <a href="https://glama.ai/mcp/servers/@RIAEvangelist/roshi-echoaction-mcp">Glama Directory</a>
  </p>
</div>

> **Local-First Notice:** EchoAction is designed to be **installed and run locally on your own machine, device, or private server** — never a cloud political-profiling SaaS. Your Civic Cases, interests, receipts, and optional election memory stay on hardware you control (`~/RoshiEchoAction/vault.db` and `~/.roshi-echoaction-mcp/`). Optional Intranet (LAN) hosting is strictly opt-in, Bearer-token protected, and pairs via 100% offline SVG QR codes (`#pair=...` → `HttpOnly` cookie).

## What EchoAction v0.1.0 Does
- **Step 1 — Guided Conversation inside TWiN Compass Guardrails (EN / ES):** Start with what you care about in plain language (text or voice, English &amp; Spanish). TWiN Compass preserves human agency, nonpartisanship, source provenance, and immediate PreCrisis safety escalation (`988` / Domestic Violence Hotline / `911`).
- **Tier-0 Jurisdiction & Authority Map:** Deterministically identifies which public body (Federal, Texas 90th Legislature, Harris/Houston, Montgomery/Conroe, School District, or Private HOA) actually has authority — with verified phone numbers, mailing addresses, and live constituent legislator lookups.
- **Pre-Vote Bill Awareness & Local-to-National Communities:** Surfaces active bills before fateful votes and helps you connect with nonpartisan communities working on the same issue (without ever sharing your private profile; permanently excludes Combined Arms).
- **Voice-Preserving Action Hub + Launch-Blocking Approval Gate:** Prepares **Phone Call Scripts (1-subject Call Mode checklist front &amp; center)**, **Printable Formal Letters to Mail**, and **Personalized Emails** — requiring explicit `dry_run=True` preview and human acknowledgment before opening any handoff.
- **Follow the Echo Accountability Ledger:** Honest execution states (`handoff_opened` never falsely marked submitted; `acknowledged` never auto-closes a case), commitment tracking, `Report an Error` corrections, and full Markdown/JSON export or wipe.
- **Dual-Mode MCP (`stdio` &amp; Streamable HTTP) + CLI + Local PWA:** Launch the standalone dark-gold desktop/mobile PWA at `https://roshi.echoaction.local/` (port `8796`, `auto_start=False`) OR connect from **Hermes, OpenClaw, goose, Cline, Continue, VS Code, Antigravity, Codex, or Claude Code**.

## Quick Start
```bash
# Run MCP stdio server (zero-touch bootstrap)
python bootstrap_mcp.py

# Or run dual-mode Streamable HTTP MCP server
python run_mcp.py --http --host 127.0.0.1 --port 8797

# Or run the standalone EN/ES CLI & local desktop PWA
python run_cli.py doctor --lang en
python run_cli.py talk "Street flooding in Houston" --lang es
python run_cli.py hosting open-dashboard
```

## Accessibility & Internationalization (WAI-ARIA 1.2 + 10 Locales)

Both the documentation site ([`site/i18n.js`](site/i18n.js)) and the local EchoAction PWA / Intranet sign-in experience ([`echoaction_mcp/dashboard.py`](echoaction_mcp/dashboard.py), [`echoaction_mcp/hosting.py`](echoaction_mcp/hosting.py), [`echoaction_mcp/lan_share.py`](echoaction_mcp/lan_share.py)) support standards-based accessibility and browser locale detection:

- **WAI-ARIA 1.2 & Keyboard Ergonomics:** Semantic landmarks, skip-to-content navigation, accessible labels/live status announcements, responsive mobile navigation, and keyboard focus management.
- **10 Languages with RTL Support (`Intl.Locale`):** Browser auto-detection and switcher support for `en`, `es`, `zh`, `ja`, `ko`, `vi`, `ar` (RTL `dir="rtl"`), `tl`, `fr`, and `de`.

## The Wizard Nexus & Roshi Ecosystem

**Roshi's EchoAction MCP** (`v0.1.0`) is built by **RIAEvangelist (Roshi)** as part of **The Wizard Nexus (TWiN)** local-first AI & civic accountability ecosystem:

- **The Wizard Nexus:** [https://thewizardnexus.com/](https://thewizardnexus.com/) · **Technology & Architecture:** [https://thewizardnexus.com/technology.html](https://thewizardnexus.com/technology.html)
- **Roshi MCP Environment & Storefront:** [https://roshi.thewizardnexus.com/](https://roshi.thewizardnexus.com/)
- **Companion TWiN Platforms:** **Redress** ([https://redress.thewizardnexus.com/](https://redress.thewizardnexus.com/)) · **Sentinel** ([https://sentinel.thewizardnexus.com/](https://sentinel.thewizardnexus.com/)) · **PreCrisis** ([https://precrisis.ai/](https://precrisis.ai/))
- **Documentation Site:** [https://riaevangelist.github.io/roshi-echoaction-mcp/](https://riaevangelist.github.io/roshi-echoaction-mcp/) (source: [site/index.html](site/index.html) · [site/setup.html](site/setup.html) · `https://roshi.echoaction.local/` PWA)

## License

MIT © [RIAEvangelist (Roshi)](LICENSE) — see [LICENSE](LICENSE). Commercial storefront & ecosystem information: [https://roshi.thewizardnexus.com/](https://roshi.thewizardnexus.com/).
