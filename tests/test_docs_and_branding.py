"""Verification tests for branded header banner, 4-page docs site, SEO/OG metadata, and packaging."""

from __future__ import annotations

import functools
import http.server
import json
import re
import socketserver
import threading
from pathlib import Path

from PIL import Image
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"
SITE_PAGES = ("index.html", "tools.html", "safety-intranet.html", "setup.html")


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args: object) -> None:
        return


def test_header_banners_and_metadata_assets() -> None:
    for rel in ("assets/roshi-echoaction-mcp-header.png", "site/assets/roshi-echoaction-mcp-header.png"):
        path = REPO_ROOT / rel
        assert path.is_file(), f"Missing banner image: {rel}"
        with Image.open(path) as im:
            w, h = im.size
            assert im.format == "PNG"
            assert w >= 1200 and h >= 675
            ratio = w / h
            assert 1.70 <= ratio <= 1.85, f"Expected ~16:9 ratio for {rel}, got {w}x{h}"

    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "assets/roshi-echoaction-mcp-header.png" in readme
    assert "site/setup.html" in readme

    robots = (SITE_DIR / "robots.txt").read_text(encoding="utf-8")
    assert "Sitemap:" in robots and "sitemap.xml" in robots

    sitemap = (SITE_DIR / "sitemap.xml").read_text(encoding="utf-8")
    for page in ("tools.html", "safety-intranet.html", "setup.html"):
        assert page in sitemap

    glama = json.loads((REPO_ROOT / "glama.json").read_text(encoding="utf-8"))
    assert "RIAEvangelist" in glama["maintainers"]

    server_meta = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert server_meta["name"] == "io.github.RIAEvangelist/roshi-echoaction-mcp"

    assert (REPO_ROOT / ".github" / "workflows" / "pages.yml").is_file()
    assert (REPO_ROOT / ".github" / "workflows" / "publish-pypi.yml").is_file()


def test_all_four_site_pages_seo_a11y_and_locales() -> None:
    locales = ("en", "es", "zh", "ja", "ko", "vi", "ar", "tl", "fr", "de")
    for name in SITE_PAGES:
        html = (SITE_DIR / name).read_text(encoding="utf-8")
        assert "artificial intelligence" not in html.lower()
        assert '<header role="banner">' in html
        assert '<nav aria-label="Primary navigation">' in html
        assert '<main id="main-content" tabindex="-1">' in html
        assert '<footer role="contentinfo">' in html
        assert '<script src="i18n.js" defer></script>' in html
        assert 'href="setup.html"' in html
        assert '<strong style="color:var(--gold-soft);">Roshi\'s EchoAction MCP</strong>' in html
        assert html.count("<h1") == 1
        assert 'property="og:image"' in html
        assert 'name="twitter:card"' in html
        assert 'rel="canonical"' in html
        assert 'name="theme-color"' in html
        assert 'rel="icon"' in html
        for loc in locales:
            assert f'<option value="{loc}">' in html
        # No skipped heading levels (e.g., h1 -> h3 without h2)
        levels = [int(m) for m in re.findall(r"<h([1-6])\b", html)]
        for prev, curr in zip(levels, levels[1:]):
            assert curr <= prev + 1, f"Skipped heading level h{prev} -> h{curr} in {name}"


def test_playwright_four_pages_desktop_mobile_and_rtl() -> None:
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    handler = functools.partial(_QuietHandler, directory=str(SITE_DIR))
    srv = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome", headless=True)
            except Exception as exc:
                pytest.skip(f"Chrome browser unavailable in Playwright environment: {exc}")
            try:
                page_errors: list[str] = []
                bad_responses: list[str] = []

                ctx = browser.new_context(viewport={"width": 1280, "height": 720}, locale="en-US")
                page = ctx.new_page()
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "response",
                    lambda resp: bad_responses.append(f"{resp.status} {resp.url}")
                    if resp.url.startswith(f"http://127.0.0.1:{port}/") and resp.status >= 400
                    else None,
                )

                for rel in SITE_PAGES:
                    page.goto(f"http://127.0.0.1:{port}/{rel}?lang=ar", wait_until="networkidle")
                    page.wait_for_function("() => document.documentElement.dir === 'rtl' && document.documentElement.lang === 'ar'")
                    metrics = page.evaluate(
                        """() => ({
                            overflow: document.documentElement.scrollWidth > window.innerWidth,
                            brokenImgs: Array.from(document.querySelectorAll('img')).filter(i => !i.complete || i.naturalWidth === 0).length,
                            setupNavText: document.querySelector('a[href="setup.html"]')?.textContent?.trim() || '',
                        })"""
                    )
                    assert metrics["overflow"] is False, f"Desktop RTL overflow on {rel}"
                    assert metrics["brokenImgs"] == 0, f"Broken image on {rel}"
                    assert metrics["setupNavText"] != "Install & Multi-AI", f"Expected translated navSetup on {rel}"

                page.set_viewport_size({"width": 375, "height": 812})
                page.goto(f"http://127.0.0.1:{port}/setup.html?lang=es", wait_until="networkidle")
                mob_overflow = page.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                assert mob_overflow is False
                assert not page_errors, f"Page errors: {page_errors}"
                assert not bad_responses, f"HTTP >=400 local asset responses: {bad_responses}"
                ctx.close()
            finally:
                browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
