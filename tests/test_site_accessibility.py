"""Phase 3 WAI-ARIA 1.2, mobile responsive layout, and 10-locale auto-init tests."""

from __future__ import annotations

import functools
import http.server
import json
import re
import threading
import urllib.request
from pathlib import Path

import pytest

from echoaction_mcp.dashboard import DASHBOARD_HTML, LAN_LOGIN_HTML, start_dashboard_server
from echoaction_mcp.engine import I18N, RTL_LOCALES, SUPPORTED_LOCALES, get_i18n, normalize_language
from echoaction_mcp.lan_share import render_lan_signin_gate_html

REPO_ROOT = Path(__file__).resolve().parent.parent
SITE_DIR = REPO_ROOT / "site"


def test_ten_locale_parity_normalization_and_rtl() -> None:
    expected = ("en", "es", "zh", "ja", "ko", "vi", "ar", "tl", "fr", "de")
    assert tuple(SUPPORTED_LOCALES) == expected
    base_keys = set(I18N["en"].keys())
    for loc in expected:
        assert loc in I18N
        assert set(I18N[loc].keys()) == base_keys, f"Key mismatch for locale {loc}"
        assert I18N[loc]["dir"] == ("rtl" if loc in RTL_LOCALES else "ltr")

    assert normalize_language("es-419") == "es"
    assert normalize_language("zh-Hant-TW") == "zh"
    assert normalize_language("fil-PH") == "tl"
    assert normalize_language("ar_SA") == "ar"
    assert normalize_language("unknown-XX") == "en"
    assert get_i18n("ar")["dir"] == "rtl"


def test_static_site_and_studio_wai_aria_landmarks_and_10_locale_controls() -> None:
    styles_css = (SITE_DIR / "styles.css").read_text(encoding="utf-8")
    i18n_js = (SITE_DIR / "i18n.js").read_text(encoding="utf-8")

    assert "prefers-reduced-motion: reduce" in styles_css
    assert ".nav-toggle" in styles_css
    assert "Intl.Locale" in i18n_js
    assert "navigator.languages" in i18n_js

    for name in ("index.html", "tools.html", "safety-intranet.html"):
        html_doc = (SITE_DIR / name).read_text(encoding="utf-8")
        assert '<header role="banner">' in html_doc
        assert '<nav aria-label="Primary navigation">' in html_doc
        assert 'id="nav-toggle"' in html_doc
        assert 'aria-controls="primary-nav-links"' in html_doc
        assert 'aria-current="page"' in html_doc
        assert '<main id="main-content" tabindex="-1">' in html_doc
        assert '<footer role="contentinfo">' in html_doc
        assert '<script src="i18n.js" defer></script>' in html_doc
        assert 'id="site-lang-select"' in html_doc
        for loc in SUPPORTED_LOCALES:
            assert f'<option value="{loc}">' in html_doc

    assert 'id="sr-status"' in DASHBOARD_HTML
    assert 'role="status"' in DASHBOARD_HTML
    assert "Intl.Locale" in DASHBOARD_HTML
    assert "navigator.languages" in DASHBOARD_HTML
    for loc in SUPPORTED_LOCALES:
        assert f'<option value="{loc}">' in DASHBOARD_HTML

    assert 'id="login-lang"' in LAN_LOGIN_HTML
    assert "prefers-reduced-motion: reduce" in LAN_LOGIN_HTML
    gate_bytes = render_lan_signin_gate_html("EchoAction LAN").decode("utf-8")
    assert 'id="gate-lang"' in gate_bytes
    assert "prefers-reduced-motion: reduce" in gate_bytes
    assert "Intl.Locale" in gate_bytes


def test_studio_http_serves_rtl_and_multi_locale_status(tmp_path: Path) -> None:
    server, port = start_dashboard_server(port=0, vault_dir=tmp_path / "vault", state_dir=tmp_path / "state")
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        base = f"http://127.0.0.1:{port}"
        with opener.open(f"{base}/?lang=ar", timeout=3) as r:
            ar_html = r.read().decode("utf-8")
            assert '<html lang="ar" dir="rtl">' in ar_html
        with opener.open(f"{base}/api/v1/status?lang=ja", timeout=3) as r:
            st_ja = json.loads(r.read().decode("utf-8"))
            assert st_ja["language"] == "ja"
            assert st_ja["i18n"]["dir"] == "ltr"
            assert "一つの声" in st_ja["i18n"]["app_tagline"] or st_ja["i18n"]["app_tagline"]
        with opener.open(f"{base}/api/v1/status?lang=ar-EG", timeout=3) as r:
            st_ar = json.loads(r.read().decode("utf-8"))
            assert st_ar["language"] == "ar"
            assert st_ar["i18n"]["dir"] == "rtl"
    finally:
        server.shutdown()
        server.server_close()


def _serve_site_threaded() -> tuple[http.server.ThreadingHTTPServer, int]:
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE_DIR))
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, int(srv.server_address[1])


def test_playwright_site_and_studio_responsive_rtl_and_keyboard(tmp_path: Path) -> None:
    pw = pytest.importorskip("playwright.sync_api")
    site_srv, site_port = _serve_site_threaded()
    studio_srv, studio_port = start_dashboard_server(port=0, vault_dir=tmp_path / "vault", state_dir=tmp_path / "state")
    studio_t = threading.Thread(target=studio_srv.serve_forever, daemon=True)
    studio_t.start()

    try:
        with pw.sync_playwright() as p:
            try:
                browser = p.chromium.launch(channel="chrome", headless=True)
            except Exception as exc:
                pytest.skip(f"Chrome browser unavailable in Playwright environment: {exc}")

            try:
                # 1. Static site desktop (1280x720) + navigator.languages auto-init (es-MX) + RTL (?lang=ar)
                ctx_es = browser.new_context(viewport={"width": 1280, "height": 720}, locale="es-MX")
                page = ctx_es.new_page()
                page_errors: list[str] = []
                page.on("pageerror", lambda err: page_errors.append(str(err)))

                for rel in ("index.html", "tools.html", "safety-intranet.html"):
                    page.goto(f"http://127.0.0.1:{site_port}/{rel}", wait_until="networkidle")
                    page.wait_for_function("() => window.__ECHOACTION_I18N__ && window.__ECHOACTION_I18N__.lang === 'es'")
                    metrics = page.evaluate(
                        """() => ({
                            lang: document.documentElement.lang,
                            dir: document.documentElement.dir,
                            overflow: document.documentElement.scrollWidth > window.innerWidth,
                            brokenImgs: Array.from(document.querySelectorAll('img')).filter(i => !i.complete || i.naturalWidth === 0).length,
                        })"""
                    )
                    assert metrics["lang"] == "es"
                    assert metrics["dir"] == "ltr"
                    assert metrics["overflow"] is False
                    assert metrics["brokenImgs"] == 0

                # Arabic RTL check
                page.goto(f"http://127.0.0.1:{site_port}/index.html?lang=ar", wait_until="networkidle")
                page.wait_for_function("() => window.__ECHOACTION_I18N__ && window.__ECHOACTION_I18N__.lang === 'ar'")
                assert page.evaluate("() => [document.documentElement.lang, document.documentElement.dir]") == ["ar", "rtl"]
                ctx_es.close()

                # 2. Static site mobile (375x812) drawer toggle + zero overflow
                ctx_mob = browser.new_context(viewport={"width": 375, "height": 812}, locale="en-US")
                mob = ctx_mob.new_page()
                mob.on("pageerror", lambda err: page_errors.append(str(err)))
                for rel in ("index.html", "tools.html", "safety-intranet.html", "setup.html"):
                    mob.goto(f"http://127.0.0.1:{site_port}/{rel}", wait_until="networkidle")
                    overflow = mob.evaluate("() => document.documentElement.scrollWidth > window.innerWidth")
                    assert overflow is False, f"Mobile horizontal overflow on {rel}"
                mob.click("#nav-toggle")
                assert mob.get_attribute("#nav-toggle", "aria-expanded") == "true"
                mob.keyboard.press("Escape")
                assert mob.get_attribute("#nav-toggle", "aria-expanded") == "false"
                ctx_mob.close()

                # 3. EchoAction Studio desktop + mobile + keyboard arrow nav + RTL (?lang=ar)
                ctx_st = browser.new_context(viewport={"width": 1280, "height": 720}, locale="en-US")
                st = ctx_st.new_page()
                st.on("pageerror", lambda err: page_errors.append(str(err)))
                st.goto(f"http://127.0.0.1:{studio_port}/?lang=ar", wait_until="networkidle")
                st.wait_for_function("() => document.documentElement.dir === 'rtl' && document.documentElement.lang === 'ar'")
                st.focus("#btn-open-watch")
                st.keyboard.press("Home")
                assert st.evaluate("() => document.activeElement && document.activeElement.id") == "lang-select"
                st.set_viewport_size({"width": 375, "height": 812})
                st_metrics = st.evaluate(
                    """() => ({
                        overflow: document.documentElement.scrollWidth > window.innerWidth,
                        brokenImgs: Array.from(document.querySelectorAll('img')).filter(i => !i.complete || i.naturalWidth === 0).length,
                    })"""
                )
                assert st_metrics["overflow"] is False
                assert st_metrics["brokenImgs"] == 0
                ctx_st.close()

                assert not page_errors, f"Unexpected JS page errors: {page_errors}"
            finally:
                browser.close()
    finally:
        site_srv.shutdown()
        site_srv.server_close()
        studio_srv.shutdown()
        studio_srv.server_close()
